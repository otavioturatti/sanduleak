"""Caixa falsa e leitura falsa: servidores HTTP de verdade, em processo, para os testes do módulo.

Imitam o contrato da caixa (POST /abrir, GET /saude, GET /versao) e o da leitura
(POST /ler-pagina, POST /conferir-documento, GET /catalogo, GET /versao, GET /saude), com o
código de acesso em Authorization: Bearer. Sobem em 127.0.0.1 numa porta sorteada;
`desligar()` fecha a porta e `ligar()` reabre a mesma. Um pedido segurado por `segura`
espera `liberar` (um threading.Event) e, se o falso for desligado antes, cai sem resposta.

Cada pedido consome o primeiro item de `comportamentos` (lista vazia: o caminho normal).
A caixa falsa nunca interpreta o PDF: decide só pelo SHA-256 do corpo, que diz quantas
páginas devolver (`paginas_por_sha`, padrão 1), e devolve quadros sintéticos com os pontos
sorteados a partir desse SHA-256. Tudo aqui é fictício e gerado por código. Nenhum falso
escreve na saída de erros: o que der errado dentro dele fica em `erros_internos`.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import hmac
import json
import re
import secrets
import socketserver
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ia.comum import pontos

PADRAO_DE_PONTOS = b"PADRAO-FICTICIO-PONTOS24"  # 24 bytes no corpo de toda página sintética
VERSAO_DA_CAIXA_FALSA = hashlib.sha256(b"caixa falsa").hexdigest()[:16]
EXEMPLO_DO_CATALOGO = Path(__file__).resolve().parents[2] / "contrato" / "exemplos" / "catalogo.json"
ESTRAGOS = ("lado_6000", "total_101", "truncado", "sobra", "sequencia", "sha_errado", "isolamento_processo",
            "total_paginas_diferente")
CASOS_FORA_DO_ESQUEMA = ("aceitar_sem_padrao", "motivo_inventado", "chave_a_mais")

_PEDIDO = re.compile(r"[A-Za-z0-9-]{1,64}")
_TAMANHO = re.compile(r"0|[1-9][0-9]{0,11}")
_DATA_LIDA = re.compile(r"([0-9]{2})/([0-9]{2})/([0-9]{4})")
_ENTRADA_MAX = 52_428_800
_QUADRO_MAX = pontos.TAMANHO_CABECALHO + 48_000_000
_DOCUMENTO_MAX = 262_144
_CAMPOS_DO_CABECALHO = ("laboratorio", "paciente", "data_coleta", "data_liberacao")
_PRAZO_DO_SOQUETE_S = 10.0
_ESPERA_S = 0.05
_DESCARTE_S = 2.0


# Quadros sintéticos.

def _corpo_sintetico(largura: int, altura: int, chave: str) -> bytes:
    """Pontos variados e determinísticos, com a faixa PADRAO_DE_PONTOS no meio do corpo."""
    bytes_da_linha = largura * pontos.CANAIS
    base = hashlib.sha256(chave.encode("utf-8")).digest()
    linha = (base * (bytes_da_linha // len(base) + 1))[:bytes_da_linha]
    corpo = bytearray()
    for y in range(altura):
        giro = (y * 7) % bytes_da_linha
        corpo += linha[giro:] + linha[:giro]
    meio = len(corpo) // 2
    inicio = max(0, min(meio - meio % pontos.CANAIS, len(corpo) - len(PADRAO_DE_PONTOS)))
    faixa = PADRAO_DE_PONTOS[: len(corpo) - inicio]
    corpo[inicio:inicio + len(faixa)] = faixa
    return bytes(corpo)


def quadros_sinteticos(n: int, largura: int = 40, altura: int = 56, dpi: int = 50, *, semente: str = "") -> list[bytes]:
    """Os quadros das páginas 1 a n de um documento de n páginas, cada um com um padrão de pontos próprio.

    `semente` muda os pontos de todas as páginas (a caixa falsa usa o SHA-256 do PDF), sem mudar a faixa.
    """
    return [pontos.montar_cabecalho(largura, altura, pagina, n, dpi)
            + _corpo_sintetico(largura, altura, f"{semente}:{pagina}") for pagina in range(1, n + 1)]


def _com_cabecalho(quadro: bytes, **campos: int) -> bytes:
    """O mesmo quadro com campos do cabeçalho trocados, sem conferir os tetos: para estragar de propósito."""
    valores = pontos.ler_cabecalho(quadro)._asdict()
    valores.update(campos)
    cabecalho = struct.pack("<8sIIBBHIII", pontos.MAGICA, valores["largura"], valores["altura"], pontos.CANAIS,
                            pontos.BITS, 0, valores["pagina"], valores["total_paginas"], valores["dpi"])
    return cabecalho + quadro[pontos.TAMANHO_CABECALHO:]


def _motivo_se_nao_for_um_quadro(corpo: bytes) -> str | None:
    try:
        cab = pontos.ler_cabecalho(corpo)
    except pontos.FormatoInvalido as erro:
        return erro.motivo
    esperado = pontos.TAMANHO_CABECALHO + pontos.tamanho_do_corpo(cab)
    if len(corpo) != esperado:
        return "truncado" if len(corpo) < esperado else "sobra"
    return None


# Respostas da leitura, na forma da decisão do coordenador: o "impresso" é a entrada crua do modelo.

_TEMPOS = {"total_s": 1.25, "preparo_s": 0.1, "espera_s": 0.0, "modelo_s": 1.0, "primeiro_token_s": 0.2,
           "conferencia_s": 0.01, "tokens_entrada": 1830, "tokens_saida": 412, "raciocinio_caracteres": 0,
           "imagem_largura": 40, "imagem_altura": 56, "imagem_bytes": 1234}
_VERSOES = {"leitura": "0.1.0", "modelo": "Qwen/Qwen3.5-4B", "servidor_do_modelo": "vLLM 0.11.0", "pedido": "3",
            "regras": "2", "catalogo": "0.1.0", "endireitar": "1"}
_PAGINA_PRONTA = {
    "estado": "pronta",
    "cabecalho": {"laboratorio": "Laboratorio Ficticio", "paciente": "Paciente Ficticia Zyxw",
                  "data_coleta": "14/03/2026", "data_liberacao": "15/03/2026"},
    "endireitada": False,
    "itens": [
        {"ordem": 1, "impresso": {"exame": "EXAME QWJZ", "valor": "987,654", "unidade": "g/dL", "referencia": None},
         "exame_id": "hemoglobina", "valor": 987.654, "unidade": "g/dL", "valor_padrao": 987.654,
         "unidade_padrao": "g/dL", "situacao": "aceitar", "motivos": [], "ajustes": []},
        {"ordem": 2, "impresso": {"exame": "EXAME QWJZ SEM CATALOGO", "valor": "12", "unidade": "mg/dL",
                                  "referencia": None},
         "exame_id": None, "valor": 12.0, "unidade": "mg/dL", "valor_padrao": None, "unidade_padrao": None,
         "situacao": "confirmar", "motivos": ["nome_nao_reconhecido"], "ajustes": []},
    ],
    "descartados": [{"ordem": 3, "impresso": {"exame": "BIOQUIMICA", "valor": None}, "motivos": ["titulo_de_secao"]}],
    "tempos": _TEMPOS,
    "versoes": _VERSOES,
}
_PAGINA_FALHOU = {
    "estado": "falhou", "cabecalho": dict.fromkeys(_CAMPOS_DO_CABECALHO), "endireitada": False, "itens": [],
    "descartados": [], "tempos": _TEMPOS, "versoes": _VERSOES,
}


def pagina_pronta() -> dict:
    """A página que a leitura falsa devolve no caminho normal (uma cópia nova a cada chamada)."""
    return copy.deepcopy(_PAGINA_PRONTA)


def pagina_falhou() -> dict:
    return copy.deepcopy(_PAGINA_FALHOU)


def pagina_fora_do_esquema(caso: str) -> dict:
    """JSON bem formado, mas fora do esquema fechado da leitura (esquema_leitura)."""
    pagina = pagina_pronta()
    if caso == "aceitar_sem_padrao":
        pagina["itens"][0]["valor_padrao"] = None
    elif caso == "motivo_inventado":
        pagina["itens"][1]["motivos"] = ["motivo_inventado"]
    elif caso == "chave_a_mais":
        pagina["lido"] = {"paciente": "Paciente Ficticia Zyxw", "exame": "EXAME QWJZ", "valor": "987,654"}
    else:
        raise ValueError("caso desconhecido")
    return pagina


def _data(texto: str) -> str | None:
    casou = _DATA_LIDA.fullmatch(texto)
    if casou is None:
        return None
    dia, mes, ano = (int(g) for g in casou.groups())
    try:
        return datetime.date(ano, mes, dia).isoformat()
    except ValueError:
        return None


def documento_conferido(cabecalhos: list[dict]) -> dict:
    """Uma conferência simples e válida no esquema: o primeiro texto de cada campo; data dd/mm/aaaa."""
    def primeiro(chave: str) -> str | None:
        for cabecalho in cabecalhos:
            valor = cabecalho.get(chave)
            if isinstance(valor, str) and valor.strip():
                return valor
        return None

    coleta_lida = primeiro("data_coleta")
    coleta = _data(coleta_lida) if coleta_lida is not None else None
    liberacao_lida = primeiro("data_liberacao")
    if coleta is not None:
        data = {"valor": coleta, "situacao": "aceitar", "motivos": [], "ajustes": ["data_normalizada"]}
    else:
        motivo = "sem_data_de_coleta" if coleta_lida is None else "data_invalida"
        data = {"valor": None, "situacao": "confirmar", "motivos": [motivo], "ajustes": []}
    return {"laboratorio": primeiro("laboratorio"), "paciente": primeiro("paciente"), "data_coleta": data,
            "data_liberacao": _data(liberacao_lida) if liberacao_lida is not None else None}


def _cabecalhos_do_pedido(corpo: bytes | None) -> list[dict] | None:
    """O que /conferir-documento aceita: {"cabecalhos": [1 a 100 objetos]}, valores escalares."""
    if corpo is None:
        return None
    try:
        dado = json.loads(corpo.decode("utf-8"))
    except ValueError:  # UnicodeDecodeError e JSONDecodeError
        return None
    if not (isinstance(dado, dict) and set(dado) == {"cabecalhos"}):
        return None
    lista = dado["cabecalhos"]
    if not (isinstance(lista, list) and 1 <= len(lista) <= 100):
        return None
    for cabecalho in lista:
        if not (isinstance(cabecalho, dict) and set(cabecalho) <= set(_CAMPOS_DO_CABECALHO)):
            return None
        for valor in cabecalho.values():
            if not (valor is None or isinstance(valor, (bool, int, float)) or
                    (isinstance(valor, str) and len(valor) <= 500)):
                return None
    return lista


def _impressao(nome: str) -> str:
    return hashlib.sha256(f"leitura falsa: {nome}".encode("utf-8")).hexdigest()


def _versao_da_leitura() -> dict:
    catalogo = EXEMPLO_DO_CATALOGO.read_bytes()
    return {
        "leitura": "0.1.0", "modelo": "Qwen/Qwen3.5-4B",
        "servidor_do_modelo": {"programa": "vLLM", "versao": "0.11.0"},
        "pedido": {"versao": "3", "sha256": _impressao("pedido")},
        "regras": {"versao": "2", "sha256": _impressao("regras")},
        "catalogo": {"versao": json.loads(catalogo)["versao"], "sha256": hashlib.sha256(catalogo).hexdigest()},
        "conferencia_de_datas": {"sha256": _impressao("conferencia_de_datas")},
        "endireitar": {"versao": "1", "sha256": _impressao("endireitar")},
        "teto_de_chamadas": 16,
    }


# Servidor e manipulador comuns.

class _Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True  # ligar() reabre a mesma porta logo depois de desligar()

    def __init__(self, endereco: tuple[str, int], manipulador: type, falso: _Falso):
        self.falso = falso
        super().__init__(endereco, manipulador)

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)  # sem o getfqdn do HTTPServer, que pode consultar DNS
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address) -> None:
        erro = sys.exc_info()[1]
        if not isinstance(erro, OSError):  # cliente que fecha no meio faz parte dos testes
            self.falso.erros_internos.append(type(erro).__name__)


class _Falso:
    _manipulador: type

    def __init__(self, codigo: str):
        self._codigo = codigo
        self.comportamentos: list[str] = []
        self.liberar = threading.Event()
        self.erros_internos: list[str] = []
        self.intervalo_de_gotejar_s = 0.02  # pausa entre os bytes do corpo em `goteja`
        self._trava = threading.Lock()
        self._geracao = 0  # sobe a cada desligar(): pedidos segurados de antes caem
        self._servidor: _Servidor | None = None
        self._linha: threading.Thread | None = None
        self._porta = 0

    @property
    def endereco(self) -> tuple[str, int]:
        return ("127.0.0.1", self._porta)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._porta}"

    def ligar(self) -> None:
        if self._servidor is not None:
            return
        servidor = _Servidor(("127.0.0.1", self._porta), self._manipulador, self)
        self._porta = servidor.server_address[1]
        linha = threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": _ESPERA_S}, daemon=True)
        linha.start()
        self._servidor, self._linha = servidor, linha

    def desligar(self) -> None:
        servidor, linha = self._servidor, self._linha
        if servidor is None:
            return
        self._servidor = self._linha = None
        with self._trava:
            self._geracao += 1
        servidor.shutdown()
        servidor.server_close()
        if linha is not None:
            linha.join(5)

    def __enter__(self):
        self.ligar()
        return self

    def __exit__(self, *_exc) -> None:
        self.desligar()

    def _autorizado(self, valor: str | None) -> bool:
        if valor is None:
            return False
        esperado = ("Bearer " + self._codigo).encode("latin-1")
        return hmac.compare_digest(valor.encode("latin-1", "replace"), esperado)

    def _proximo(self, lista: list[str], padrao: str) -> str:
        with self._trava:
            return lista.pop(0) if lista else padrao

    def _esperar_liberar(self, geracao: int) -> bool:
        """Espera `liberar`. False se o falso foi desligado nesse meio tempo (o pedido cai sem resposta)."""
        while not self.liberar.wait(_ESPERA_S):
            if self._geracao != geracao:
                return False
        return self._geracao == geracao


class _Manipulador(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"  # uma resposta por conexão, que fecha em seguida
    timeout = _PRAZO_DO_SOQUETE_S
    server: _Servidor

    def log_message(self, formato, *args) -> None:  # nada na saída de erros
        pass

    @property
    def falso(self):
        return self.server.falso

    def _responder(self, status: int, corpo: bytes, tipo: str = "application/json", extras=(),
                   parcial: bool = False, gotejar_na_geracao: int | None = None) -> None:
        """Responde com Content-Length do corpo inteiro; `parcial` manda só a metade e fecha.

        Com `gotejar_na_geracao`, os cabeçalhos saem de uma vez e o corpo um byte por vez, até
        acabar, o cliente fechar ou o falso ser desligado.
        """
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        for nome, valor in extras:
            self.send_header(nome, valor)
        self.end_headers()
        if gotejar_na_geracao is None:
            self.wfile.write(corpo[: len(corpo) // 2] if parcial else corpo)
            return
        for i in range(len(corpo)):
            if self.falso._geracao != gotejar_na_geracao:
                return
            self.wfile.write(corpo[i:i + 1])  # erro de escrita (cliente fechou) acaba o pedido
            time.sleep(self.falso.intervalo_de_gotejar_s)

    def _json(self, status: int, dado: object, extras=(), parcial: bool = False,
              gotejar_na_geracao: int | None = None) -> None:
        self._responder(status, json.dumps(dado, ensure_ascii=False).encode("utf-8"), extras=extras, parcial=parcial,
                        gotejar_na_geracao=gotejar_na_geracao)

    def _tamanho(self) -> int | None:
        if self.headers.get("Transfer-Encoding") is not None:
            return None
        valor = self.headers.get("Content-Length")
        return int(valor) if valor is not None and _TAMANHO.fullmatch(valor) else None

    def _ler(self, tamanho: int) -> bytes | None:
        try:
            corpo = self.rfile.read(tamanho)
        except OSError:
            return None
        return corpo if len(corpo) == tamanho else None

    def _recusar_sem_ler(self, status: int, dado: object, extras=()) -> None:
        """Responde sem ler o corpo e descarta o que vier, com teto, para o fechamento não virar RST."""
        self._json(status, dado, extras)
        falta = min(self._tamanho() or 0, _ENTRADA_MAX)
        try:
            self.wfile.flush()
            self.connection.settimeout(_DESCARTE_S)
            while falta > 0:
                parte = self.rfile.read(min(65536, falta))
                if not parte:
                    break
                falta -= len(parte)
        except OSError:
            pass

    def _nao_autorizado(self) -> None:
        self._recusar_sem_ler(401, {"erro": "nao_autorizado"}, [("WWW-Authenticate", "Bearer")])


# Caixa falsa.

class _ManipuladorDaCaixa(_Manipulador):
    def do_GET(self) -> None:
        falso = self.falso
        if self.path == "/saude":
            self._json(200, {"estado": "ok", "em_uso": 0, "na_fila": 0})
        elif self.path == "/versao":
            if not falso._autorizado(self.headers.get("Authorization")):
                self._nao_autorizado()
            else:
                self._json(200, {"versao": VERSAO_DA_CAIXA_FALSA, "isolamento": "microvm", "formato": "SDLKPX01",
                                 "envelope": 1})
        elif self.path == "/abrir":
            self._json(405, {"erro": "metodo_nao_permitido"})
        else:
            self._json(404, {"erro": "rota_desconhecida"})

    def do_POST(self) -> None:
        if self.path == "/abrir":
            self._abrir()
        elif self.path in ("/saude", "/versao"):
            self._recusar_sem_ler(405, {"erro": "metodo_nao_permitido"})
        else:
            self._recusar_sem_ler(404, {"erro": "rota_desconhecida"})

    def _abrir(self) -> None:
        falso: CaixaFalsa = self.falso
        geracao = falso._geracao
        cabecalhos = {nome.lower(): valor for nome, valor in self.headers.items()}
        if not falso._autorizado(self.headers.get("Authorization")):
            falso._anotar(dict(cabecalhos, sha256=None))
            self._nao_autorizado()
            return
        tamanho = self._tamanho()
        if tamanho is None:
            self._recusar_sem_ler(411, {"erro": "content_length"})
            return
        if tamanho > _ENTRADA_MAX:
            self._recusar_sem_ler(422, {"recusa": "grande_demais"})
            return
        corpo = self._ler(tamanho)
        if corpo is None:
            self._json(400, {"erro": "corpo_curto"})
            return
        sha = hashlib.sha256(corpo).hexdigest()
        del corpo  # só o SHA-256 decide; o PDF nunca é interpretado
        falso._anotar(dict(cabecalhos, sha256=sha))
        pedido = self.headers.get("X-Pedido") or ""
        if not _PEDIDO.fullmatch(pedido):
            pedido = secrets.token_hex(16)
        comportamento = falso._proximo(falso.comportamentos, "pronto")
        tipo, _, argumento = comportamento.partition(":")
        if comportamento == "pronto":
            self._entregar(sha, pedido)
        elif tipo == "recusa" and argumento:
            self._json(422, {"recusa": argumento})
        elif comportamento == "cheia":
            self._json(503, {"erro": "fila_cheia"})
        elif comportamento == "cai_antes":
            return  # fecha sem resposta
        elif comportamento == "cai_no_meio":
            self._entregar(sha, pedido, cortar=True)
        elif comportamento == "segura":
            if falso._esperar_liberar(geracao):
                self._entregar(sha, pedido)
        elif comportamento == "goteja":
            self._entregar(sha, pedido, gotejar_na_geracao=geracao)
        elif tipo == "quadro" and argumento in ESTRAGOS:
            self._entregar(sha, pedido, estrago=argumento)
        else:
            falso.erros_internos.append("comportamento_desconhecido")
            self._json(500, {"erro": "interno"})

    def _entregar(self, sha: str, pedido: str, estrago: str | None = None, cortar: bool = False,
                  gotejar_na_geracao: int | None = None) -> None:
        falso: CaixaFalsa = self.falso
        n = falso.paginas_por_sha.get(sha, 1)
        quadros = quadros_sinteticos(n, semente=sha)
        with falso._trava:
            falso._enviados[pedido] = list(quadros)
        total, isolamento = n, "microvm"
        if estrago == "lado_6000":
            quadros[-1] = _com_cabecalho(quadros[-1], largura=6000)
        elif estrago == "total_101":
            quadros[-1] = _com_cabecalho(quadros[-1], total_paginas=101)
        elif estrago == "sequencia":
            quadros[0] = _com_cabecalho(quadros[0], pagina=2, total_paginas=max(n, 2))
        elif estrago == "isolamento_processo":
            isolamento = "processo"
        elif estrago == "total_paginas_diferente":
            total = n + 1 if n < pontos.PAGINAS_MAXIMAS else n - 1
        corpo = b"".join(quadros)
        if estrago == "truncado":
            corpo = corpo[:-1]
        elif estrago == "sobra":
            corpo += b"\x00"
        sha_dos_quadros = hashlib.sha256(corpo + (b"\x00" if estrago == "sha_errado" else b"")).hexdigest()
        self._responder(200, corpo, "application/octet-stream", [
            ("X-Total-Paginas", str(total)), ("X-Pedido", pedido), ("X-Quadros-Sha256", sha_dos_quadros),
            ("X-Versao-Caixa", VERSAO_DA_CAIXA_FALSA), ("X-Isolamento", isolamento)], parcial=cortar,
            gotejar_na_geracao=gotejar_na_geracao)


class CaixaFalsa(_Falso):
    """A caixa (POST /abrir) num servidor em processo. Comportamentos, um por pedido de /abrir:
    pronto, recusa:<m>, cheia, cai_antes, cai_no_meio, segura, goteja (cabeçalhos de uma vez e
    os quadros um byte a cada `intervalo_de_gotejar_s`) e quadro:<estrago> (ver ESTRAGOS).

    `pedidos` guarda os cabeçalhos de cada POST /abrir (nomes em minúsculas) e o `sha256` do corpo
    (None quando o código foi recusado e o corpo não foi lido).
    """

    _manipulador = _ManipuladorDaCaixa

    def __init__(self, codigo: str):
        super().__init__(codigo)
        self.pedidos: list[dict] = []
        self.paginas_por_sha: dict[str, int] = {}
        self._enviados: dict[str, list[bytes]] = {}

    def quadros_enviados(self, pedido: str) -> list[bytes]:
        """Os quadros, um por página, da última resposta 200 para aquele X-Pedido, antes de qualquer estrago."""
        with self._trava:
            return list(self._enviados.get(pedido, []))

    def _anotar(self, registro: dict) -> None:
        with self._trava:
            self.pedidos.append(registro)


# Leitura falsa.

class _ManipuladorDaLeitura(_Manipulador):
    def do_GET(self) -> None:
        falso: LeituraFalsa = self.falso
        if self.path == "/saude":
            if falso.carregando:
                self._json(503, {"leitura": "pronta", "modelo": "fora_do_ar"})
            else:
                self._json(200, {"leitura": "pronta", "modelo": "pronto"})
        elif not falso._autorizado(self.headers.get("Authorization")):
            self._nao_autorizado()
        elif self.path == "/catalogo":
            self._responder(200, EXEMPLO_DO_CATALOGO.read_bytes())
        elif self.path == "/versao":
            self._json(200, _versao_da_leitura())
        elif self.path in ("/ler-pagina", "/conferir-documento"):
            self._json(405, {"erro": "metodo_nao_permitido"})
        else:
            self._json(404, {"erro": "rota_desconhecida"})

    def do_POST(self) -> None:
        falso: LeituraFalsa = self.falso
        if self.path != "/saude" and not falso._autorizado(self.headers.get("Authorization")):
            self._nao_autorizado()
        elif self.path == "/ler-pagina":
            geracao = falso._geracao
            with falso._trava:
                falso._em_curso += 1
                falso.maximo_simultaneo = max(falso.maximo_simultaneo, falso._em_curso)
            try:
                self._ler_pagina(geracao)
            finally:
                with falso._trava:
                    falso._em_curso -= 1
        elif self.path == "/conferir-documento":
            self._conferir()
        elif self.path in ("/saude", "/catalogo", "/versao"):
            self._recusar_sem_ler(405, {"erro": "metodo_nao_permitido"})
        else:
            self._recusar_sem_ler(404, {"erro": "rota_desconhecida"})

    def _ler_pagina(self, geracao: int) -> None:
        falso: LeituraFalsa = self.falso
        # A ordem da leitura de verdade: tipo, tamanho, teto e fila cheia antes de ler o corpo.
        if self.headers.get("Content-Type") != "application/octet-stream":
            falso._nao_e_quadro()
            self._recusar_sem_ler(400, {"erro": "tipo_de_conteudo"})
            return
        tamanho = self._tamanho()
        if tamanho is None or tamanho > _QUADRO_MAX:
            falso._nao_e_quadro()
            self._recusar_sem_ler(400, {"erro": "sem_tamanho" if tamanho is None else "corpo_grande_demais"})
            return
        # Com o modelo carregando, a página volta 503 sem consumir comportamento.
        comportamento = None if falso.carregando else falso._proximo(falso.comportamentos, "pronta")
        if comportamento == "fila_cheia":
            self._recusar_sem_ler(503, {"erro": "fila_cheia"})
            return
        corpo = self._ler(tamanho)
        motivo = "truncado" if corpo is None else _motivo_se_nao_for_um_quadro(corpo)
        if motivo is not None:
            falso._nao_e_quadro()
            self._json(400, {"erro": "formato_invalido", "motivo": motivo})
            return
        with falso._trava:
            falso.quadros_recebidos.append(corpo)
        if comportamento is None:
            self._json(503, {"erro": "modelo_fora_do_ar"})
            return
        extras = [("X-Pedido", secrets.token_hex(16))]
        tipo, _, argumento = comportamento.partition(":")
        if comportamento == "pronta":
            self._json(200, pagina_pronta(), extras)
        elif comportamento == "falhou":
            self._json(200, pagina_falhou(), extras)
        elif comportamento == "fora_do_ar":
            self._json(503, {"erro": "modelo_fora_do_ar"}, extras)
        elif comportamento == "quadro_recusado":
            self._json(400, {"erro": "formato_invalido", "motivo": "assinatura"}, extras)
        elif comportamento == "corta":
            self._json(200, pagina_pronta(), extras, parcial=True)
        elif comportamento == "segura":
            if falso._esperar_liberar(geracao):
                self._json(200, pagina_pronta(), extras)
        elif comportamento == "goteja":
            self._json(200, pagina_pronta(), extras, gotejar_na_geracao=geracao)
        elif comportamento == "nao_json":
            self._responder(200, b"isto nao e json", extras=extras)
        elif tipo == "fora_do_esquema" and argumento in CASOS_FORA_DO_ESQUEMA:
            self._json(200, pagina_fora_do_esquema(argumento), extras)
        else:
            falso.erros_internos.append("comportamento_desconhecido")
            self._json(500, {})

    def _conferir(self) -> None:
        falso: LeituraFalsa = self.falso
        tipo = (self.headers.get("Content-Type") or "").split(";")[0].strip()
        tamanho = self._tamanho()
        if tipo != "application/json" or tamanho is None or tamanho > _DOCUMENTO_MAX:
            self._recusar_sem_ler(400, {"erro": "tipo_de_conteudo" if tipo != "application/json" else "sem_tamanho"})
            return
        cabecalhos = _cabecalhos_do_pedido(self._ler(tamanho))
        if cabecalhos is None:
            self._json(400, {"erro": "cabecalho_invalido"})
            return
        with falso._trava:
            falso.conferencias.append(cabecalhos)
        comportamento = falso._proximo(falso.comportamentos_conferencia, "valida")
        if comportamento == "valida":
            self._json(200, documento_conferido(cabecalhos))
        elif comportamento == "fora_do_esquema":
            documento = documento_conferido(cabecalhos)
            documento["data_coleta"] = {"valor": None, "situacao": "aceitar", "motivos": [], "ajustes": []}
            self._json(200, documento)
        elif comportamento == "fila_cheia":
            self._json(503, {"erro": "fila_cheia"})
        elif comportamento == "fora_do_ar":
            self._json(503, {"erro": "modelo_fora_do_ar"})
        elif comportamento == "corta":
            self._json(200, documento_conferido(cabecalhos), parcial=True)
        else:
            falso.erros_internos.append("comportamento_desconhecido")
            self._json(500, {})


class LeituraFalsa(_Falso):
    """A leitura num servidor em processo. Comportamentos, um por pedido de /ler-pagina: pronta,
    falhou, fora_do_ar, fila_cheia, quadro_recusado, corta, segura, goteja (a página pronta um
    byte a cada `intervalo_de_gotejar_s`), nao_json e fora_do_esquema:<caso> (ver
    CASOS_FORA_DO_ESQUEMA). `comportamentos_conferencia`, um por
    pedido de /conferir-documento: valida, fora_do_esquema, fila_cheia, fora_do_ar e corta.

    Com `carregando`, /saude dá 503 e /ler-pagina dá 503 modelo_fora_do_ar sem consumir
    comportamento. `quadros_recebidos` guarda cada quadro válido que chegou; o que não é
    exatamente um quadro (tipo, tamanho ou formato) liga `recebeu_algo_que_nao_e_quadro`.
    """

    _manipulador = _ManipuladorDaLeitura

    def __init__(self, codigo: str):
        super().__init__(codigo)
        self.quadros_recebidos: list[bytes] = []
        self.recebeu_algo_que_nao_e_quadro = False
        self.maximo_simultaneo = 0
        self.conferencias: list[list[dict]] = []
        self.comportamentos_conferencia: list[str] = []
        self.carregando = False
        self._em_curso = 0

    @property
    def em_curso(self) -> int:
        """Pedidos de /ler-pagina sendo atendidos agora."""
        with self._trava:
            return self._em_curso

    def _nao_e_quadro(self) -> None:
        with self._trava:
            self.recebeu_algo_que_nao_e_quadro = True
