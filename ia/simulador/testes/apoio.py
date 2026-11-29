"""Apoio dos testes do simulador: acervo de teste, edição de JSON por caminho, relógio falso,
servidor de teste e pedidos HTTP.

Tudo fictício e criado pelo próprio teste, na pasta temporária. Nenhum teste lê
poc/, quadros/ nem ia/simulador/acervo/. Os PNG e as cópias limpas são bytes
falsos: só os primeiros bytes imitam o formato.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import http.client
import json
import secrets
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from ia.contrato.testes.ajuda import exemplo, por
from ia.simulador.material import carregar_acervo
from ia.simulador.servidor import criar_servidor
from ia.simulador.simulacao import Simulacao

# Para a montagem das leituras (Tarefa 8), no fim do arquivo.
from collections.abc import Callable
from dataclasses import field

# Para a conformidade (Tarefa 7): relógio de verdade no servidor de teste e o procurador, no fim do arquivo.
import http.server
import socketserver
import time

VERSOES_DAS_IMAGENS ={"modulo": "0.1.0", "imagem_da_caixa": "0.1.0", "isolamento": "microvm"}
DATA_COLETA = {"valor": "2026-03-14", "situacao": "aceitar", "motivos": [], "ajustes": []}


def gravar_json(arquivo: Path, dados) -> None:
    """Grava como o montar_dados grava: UTF-8 sem escapar acento, recuo 2 e quebra de linha no fim."""
    arquivo = Path(arquivo)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def editar(arquivo: Path, caminho: str, valor) -> None:
    """Carrega o JSON, põe `valor` no caminho (com ajuda.por, índice de lista em dígitos) e grava."""
    dados = json.loads(Path(arquivo).read_text(encoding="utf-8"))
    por(caminho, valor)(dados)
    gravar_json(arquivo, dados)


def png_falso(nome: str, numero: int) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + f"{nome} pagina {numero}".encode()


def copia_limpa_falsa(nome: str) -> bytes:
    return b"%PDF-1.4\n% copia limpa " + nome.encode()


@dataclass(frozen=True)
class AcervoDeTeste:
    """O acervo de teste: `laudos` e `sha` por nome ("um", "dois", "tres"); `lista` são os SHA-256 dos três."""

    pasta: Path
    laudos: dict[str, bytes]
    sha: dict[str, str]
    lista: frozenset[str]

    def png(self, nome: str, n: int) -> bytes:
        """O PNG falso da página `n` do laudo `nome`, igual ao gravado no acervo."""
        return png_falso(nome, n)


class RelogioFalso:
    """Relógio que só anda quando o teste manda. Começa em 24/11/2026 00:00 em UTC-3."""

    def __init__(self, agora: float = 1_795_489_200.0):
        self.agora = agora

    def __call__(self) -> float:
        return self.agora

    def avancar(self, segundos: float) -> None:
        self.agora += segundos


def _versoes_da_leitura(pedido: str) -> dict:
    return {"leitura": "0.1.0", "modelo": "Qwen/Qwen3.5-4B", "servidor_do_modelo": "vLLM 0.34.0",
            "pedido": pedido, "regras": "2", "catalogo": "0.1.0"}


def _documento(data_liberacao: str | None) -> dict:
    return {"laboratorio": "Laboratório Aurora", "paciente": "Criança Fictícia Ação",
            "data_coleta": copy.deepcopy(DATA_COLETA), "data_liberacao": data_liberacao}


def _itens_da_secao_8_3() -> list:
    """Os dois itens da página 1 do exemplo da seção 8.3 (hemoglobina aceita, TGO a confirmar)."""
    return exemplo("consulta_lendo.json")["paginas"][0]["itens"]


def _hemoglobina(valor: float) -> dict:
    item = _itens_da_secao_8_3()[0]
    item["impresso"]["valor"] = str(valor).replace(".", ",")
    item["valor"] = item["valor_padrao"] = valor
    return item


def _pagina(numero: int, itens: list, tempo_total_s: float) -> dict:
    return {"numero": numero, "estado": "pronta", "endireitada": False, "itens": itens, "tempo_total_s": tempo_total_s}


def _leitura(rodada: str, pedido: str, data_liberacao: str | None, paginas: list) -> dict:
    return {"rodada": rodada, "versoes": _versoes_da_leitura(pedido), "documento": _documento(data_liberacao),
            "paginas": paginas}


def _laudos_de_teste() -> dict:
    """nome: (corpo, lote, documento, leituras, com cópia limpa). As páginas saem do tamanho das leituras."""
    def leitura_do_um():
        return [_leitura("R-TESTE-3", "3", "2026-03-15", [_pagina(1, _itens_da_secao_8_3(), 2.0)])]

    return {
        "um": (b"%PDF-1.4\n% laudo de teste um\n", "L-TESTE-04", "crianca01_laudo01", leitura_do_um(), True),
        "dois": (b"%PDF-1.4\n% laudo de teste dois\n", "L-TESTE-01", "crianca01_laudo02", [
            _leitura("R-TESTE-1A", "1", None, [_pagina(1, [_hemoglobina(13.2)], 3.0), _pagina(2, [], 5.0)]),
            _leitura("R-TESTE-1B", "1", None, [_pagina(1, [_hemoglobina(13.3)], 3.0), _pagina(2, [], 5.0)]),
        ], True),
        # Como o "um", mas sem a cópia limpa: fica incompleto.
        "tres": (b"%PDF-1.4\n% laudo de teste tres\n", "L-TESTE-04", "crianca01_laudo03", leitura_do_um(), False),
    }


def criar_acervo_de_teste(pasta: Path) -> AcervoDeTeste:
    """Cria o acervo de teste em `pasta`/acervo: "um" (1 página), "dois" (2 páginas, duas leituras) e "tres" (incompleto)."""
    acervo = Path(pasta) / "acervo"
    corpos, shas, indice = {}, {}, {}
    for nome, (corpo, lote, documento, leituras, com_copia_limpa) in _laudos_de_teste().items():
        sha = hashlib.sha256(corpo).hexdigest()
        paginas = len(leituras[0]["paginas"])
        pasta_do_laudo = acervo / "laudos" / sha
        gravar_json(pasta_do_laudo / "leituras.json", leituras)
        gravar_json(pasta_do_laudo / "imagens.json", {"versoes": dict(VERSOES_DAS_IMAGENS)})
        (pasta_do_laudo / "paginas").mkdir(parents=True, exist_ok=True)
        for numero in range(1, paginas + 1):
            (pasta_do_laudo / "paginas" / f"{numero}.png").write_bytes(png_falso(nome, numero))
        if com_copia_limpa:
            (pasta_do_laudo / "copia-limpa.pdf").write_bytes(copia_limpa_falsa(nome))
        corpos[nome], shas[nome] = corpo, sha
        indice[sha] = {"lote": lote, "documento": documento, "paginas": paginas}
    gravar_json(acervo / "indice.json", {"formato": 1, "versao": exemplo("versao.json"), "laudos": indice})
    gravar_json(acervo / "catalogo.json", exemplo("catalogo.json"))
    return AcervoDeTeste(pasta=acervo, laudos=corpos, sha=shas, lista=frozenset(shas.values()))


@dataclass
class ServidorDeTeste:
    """Um simulador de pé em 127.0.0.1, numa porta sorteada.

    `caminhos` guarda cada (método, caminho) recebido, na ordem de chegada, antes de
    conferir o código: serve para ver o que a aplicação (ou a conformidade) pediu.
    """

    url: str
    codigo: str
    simulacao: Simulacao
    relogio: object
    acervo: AcervoDeTeste
    caminhos: list


@contextlib.contextmanager
def servidor_de_teste(tmp_path: Path, **kw_da_simulacao) -> Iterator[ServidorDeTeste]:
    """Cria o acervo de teste, sobe o servidor numa linha de execução e o derruba no fim.

    Por padrão a simulação usa um RelogioFalso e a trava de fictícios do acervo de teste
    (os três laudos); `kw_da_simulacao` troca esses ou passa os outros argumentos da Simulacao.
    `relogio=None` usa o relógio de verdade (time.time), como a conformidade precisa.
    """
    acervo = criar_acervo_de_teste(tmp_path)
    kw = {"relogio": RelogioFalso(), "na_lista": acervo.lista.__contains__, **kw_da_simulacao}
    if kw["relogio"] is None:
        kw["relogio"] = time.time
    simulacao = Simulacao(carregar_acervo(acervo.pasta), **kw)
    codigo = secrets.token_hex(32)
    caminhos: list = []
    servidor = criar_servidor("127.0.0.1", 0, codigo, simulacao,
                              ao_receber=lambda metodo, caminho: caminhos.append((metodo, caminho)))
    linha = threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    linha.start()
    try:
        yield ServidorDeTeste(url=f"http://127.0.0.1:{servidor.server_address[1]}", codigo=codigo, simulacao=simulacao,
                              relogio=kw["relogio"], acervo=acervo, caminhos=caminhos)
    finally:
        servidor.shutdown()
        servidor.server_close()
        linha.join(timeout=10)


def pedir(url: str, metodo: str, caminho: str, corpo: bytes | None = None,
          cabecalhos: dict | None = None) -> tuple[int, dict, bytes]:
    """Um pedido HTTP numa conexão nova: (situação, cabeçalhos da resposta, corpo)."""
    partes = urlsplit(url)
    conexao = http.client.HTTPConnection(partes.hostname, partes.port, timeout=60)
    try:
        conexao.request(metodo, caminho, body=corpo, headers=dict(cabecalhos or {}))
        resposta = conexao.getresponse()
        return resposta.status, dict(resposta.getheaders()), resposta.read()
    finally:
        conexao.close()


# Montagem das leituras (Tarefa 8; a Tarefa 10 também usa): rodadas gravadas, registros de
# lote, PDFs falsos e um catálogo no formato do catalogo_exames.json, tudo no tmp_path.
# As funções da leitura (montar_pagina, conferir_documento) são falsas e registram as chamadas.

CAMPOS_DO_CABECALHO = ("laboratorio", "paciente", "data_coleta", "data_liberacao")

# No formato do catalogo_exames.json: a resposta de /catalogo sai daqui por lista branca.
BRUTO_DO_CATALOGO = {
    "versao": "0.1.0",
    "aviso": "Catálogo fictício de teste.",
    "grupos": {"hematologia": "Hematologia", "bioquimica": "Bioquímica"},
    "paineis": {"hemograma": "Hemograma"},
    "exames": [
        {"id": "hemoglobina", "nome_canonico": "Hemoglobina", "sinonimos": ["Hb", "HGB"], "grupo": "hematologia",
         "painel": "hemograma", "material": "sangue", "metodos": ["teste"], "unidade_canonica": "g/dL",
         "unidades_alternativas": [{"unidade": "g/L", "fator": 0.1}], "casas_decimais": 1,
         "faixa_plausivel_crianca": {"min": 3.0, "max": 25.0}, "faixa_tipica_crianca": {"min": 10.0, "max": 15.0},
         "referencias": [{"idade": "teste", "texto": "11,5 a 15,5"}], "variacao_entre_coletas": 0.05},
        {"id": "glicose_jejum", "nome_canonico": "Glicose de jejum", "sinonimos": ["Glicemia de jejum"],
         "grupo": "bioquimica", "painel": None, "material": "soro", "metodos": ["teste"], "unidade_canonica": "mg/dL",
         "unidades_alternativas": [{"unidade": "mmol/L", "fator": 18.0}], "casas_decimais": 0,
         "faixa_plausivel_crianca": {"min": 20, "max": 600}, "faixa_tipica_crianca": {"min": 60, "max": 100},
         "referencias": [{"idade": "teste", "texto": "70 a 99"}], "variacao_entre_coletas": 0.1},
    ],
}

# lote: (versão do pedido, pasta dos PDFs, {documento: páginas}). Um documento por lote.
_LOTES_DA_MONTAGEM = {
    "L-T-04": ("v3", "lote_t_04", {"d1": 1}),
    "L-T-01": ("v1", "lotes_t/lote_t_01", {"d2": 2}),
}
_RODADAS_DA_MONTAGEM = {"R-T-3": "L-T-04", "R-T-1": "L-T-01"}
_TEMPOS_DA_MONTAGEM = {("d1", 1): 2.5, ("d2", 1): 41.09, ("d2", 2): 12.0}


@dataclass(frozen=True)
class CatalogoFalso:
    """O que montar_leituras usa do Catalogo do plano da leitura: `versao` e `bruto`."""

    versao: str
    bruto: dict


def ler(caminho: Path):
    """Lê um JSON gravado (UTF-8)."""
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


def _lido_da_montagem(documento: str, numero: int, pedido: str) -> dict | None:
    """O lido gravado de cada página. A página 2 de d2 falhou na rodada (lido nulo); só o pedido 3 traz data_liberacao."""
    if (documento, numero) == ("d2", 2):
        return None
    lido = {"laboratorio": "Laboratório Aurora" if documento == "d1" else "Laboratório Boreal",
            "paciente": "Criança Fictícia Ação", "data_coleta": "2026-03-14",
            "itens": [{"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL", "referencia": "11,5 a 15,5"}]}
    if pedido == "v3":
        lido["data_liberacao"] = "2026-03-15"
    return lido


def _rodada_da_montagem(nome: str, lote: str, shas: dict) -> dict:
    """Uma rodada no formato de poc/testes/rodadas (só as chaves que a montagem lê, mais algumas)."""
    pedido, _, documentos = _LOTES_DA_MONTAGEM[lote]
    paginas = []
    for documento, n in documentos.items():
        for numero in range(n, 0, -1):  # de trás para a frente: a montagem ordena pelo número do nome
            paginas.append({"pagina": f"{documento}-{numero}.png", "documento": documento,
                            "tempo_total_s": _TEMPOS_DA_MONTAGEM[(documento, numero)],
                            "lido": _lido_da_montagem(documento, numero, pedido)})
    return {
        "rodada": nome,
        "entradas": {
            "lote": lote,
            "arquivos": [{"nome": f"{documento}.pdf", "sha256": shas[(lote, documento)]} for documento in documentos],
            "pedido": {"versao": pedido, "sha256": "0" * 64, "texto": "pedido de teste"},
            "modelo": {"nome": "Qwen/Qwen3.5-4B", "identificador": "teste"},
            "servidor": {"programa": "vllm", "versao": "0.34.0"},
        },
        "conversao": {documento: {"segundos": 0.5, "paginas": n} for documento, n in documentos.items()},
        "paginas": paginas,
    }


@dataclass
class Montagem:
    """O cenário da montagem. `sha`, `pdf` e `caminho_do_pdf` são por lote (um documento por lote).

    `montar(**troca)` chama montar_leituras com o cenário; `troca` muda qualquer argumento.
    """

    raiz: Path
    rodadas: Path
    lotes: Path
    laudos: Path
    acervo: Path
    sha: dict[str, str]
    pdf: dict[str, bytes]
    caminho_do_pdf: dict[str, Path]
    catalogo: CatalogoFalso
    nomes: tuple[str, ...]
    na_lista: Callable[[str], bool]
    montar_pagina: Callable
    conferir_documento: Callable
    chamadas_montar: list = field(default_factory=list)
    chamadas_conferir: list = field(default_factory=list)

    def montar(self, **troca) -> list[str]:
        # Importado aqui: só os testes da montagem dependem do montar_dados.
        from ia.simulador.montar_dados import montar_leituras
        argumentos = {"rodadas": self.rodadas, "lotes": self.lotes, "laudos": self.laudos, "acervo": self.acervo,
                      "catalogo": self.catalogo, "versao_leitura": "0.1.0", "versao_regras": "2",
                      "montar_pagina": self.montar_pagina, "conferir_documento": self.conferir_documento,
                      "na_lista": self.na_lista, "nomes_das_rodadas": self.nomes}
        argumentos.update(troca)
        return montar_leituras(**argumentos)


def preparar_montagem(tmp_path: Path, *, rodadas_extra: dict | None = None, nomes: tuple[str, ...] = ("R-T-3", "R-T-1"),
                      item: dict | None = None) -> Montagem:
    """Grava o cenário (rodadas, registros, PDFs) e devolve a Montagem, sem montar.

    `rodadas_extra` acrescenta rodadas (nome: lote) iguais às do lote; `item` troca campos do
    item que a montar_pagina falsa devolve (o item aceito do exemplo da 8.3).
    """
    raiz = Path(tmp_path)
    rodadas, lotes, laudos, acervo = raiz / "rodadas", raiz / "lotes", raiz / "laudos", raiz / "acervo"
    shas, sha, pdf, caminho_do_pdf = {}, {}, {}, {}
    for lote, (_, pasta, documentos) in _LOTES_DA_MONTAGEM.items():
        registro = {"lote": lote, "aviso": "Dados fictícios para teste de software.", "pasta": pasta, "documentos": []}
        for documento in documentos:
            corpo = f"%PDF-1.4\n% laudo de teste {lote} {documento}\n".encode()
            caminho = laudos / pasta / "laudos" / f"{documento}.pdf"
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_bytes(corpo)
            shas[(lote, documento)] = sha[lote] = hashlib.sha256(corpo).hexdigest()
            pdf[lote], caminho_do_pdf[lote] = corpo, caminho
            registro["documentos"].append({"id": documento, "pdf_sha256": sha[lote]})
        gravar_json(lotes / f"{lote}.json", registro)
    for nome, lote in {**_RODADAS_DA_MONTAGEM, **(rodadas_extra or {})}.items():
        gravar_json(rodadas / nome / "rodada.json", _rodada_da_montagem(nome, lote, shas))

    chamadas_montar: list = []
    chamadas_conferir: list = []

    def montar_pagina(lido, catalogo):
        chamadas_montar.append((copy.deepcopy(lido), catalogo))
        if not isinstance(lido, dict):
            return {"estado": "falhou", "cabecalho": dict.fromkeys(CAMPOS_DO_CABECALHO), "itens": [], "descartados": []}
        aceito = _itens_da_secao_8_3()[0]
        aceito.update(copy.deepcopy(item or {}))
        return {"estado": "pronta", "cabecalho": {k: lido.get(k) for k in CAMPOS_DO_CABECALHO}, "itens": [aceito],
                "descartados": []}

    def conferir_documento(cabecalhos):
        chamadas_conferir.append(copy.deepcopy(list(cabecalhos)))
        primeiro = cabecalhos[0]
        return {"laboratorio": primeiro["laboratorio"], "paciente": primeiro["paciente"],
                "data_coleta": {"valor": primeiro["data_coleta"], "situacao": "aceitar", "motivos": [], "ajustes": []},
                "data_liberacao": primeiro["data_liberacao"]}

    return Montagem(raiz=raiz, rodadas=rodadas, lotes=lotes, laudos=laudos, acervo=acervo, sha=sha, pdf=pdf,
                    caminho_do_pdf=caminho_do_pdf,
                    catalogo=CatalogoFalso(versao="0.1.0", bruto=copy.deepcopy(BRUTO_DO_CATALOGO)),
                    nomes=tuple(nomes), na_lista=frozenset(sha.values()).__contains__,
                    montar_pagina=montar_pagina, conferir_documento=conferir_documento,
                    chamadas_montar=chamadas_montar, chamadas_conferir=chamadas_conferir)


def montagem(tmp_path: Path, *, estrago: str | None = None, rodadas_extra: dict | None = None,
             nomes: tuple[str, ...] = ("R-T-3", "R-T-1"), item: dict | None = None) -> Montagem:
    """Grava o cenário, aplica o `estrago` e chama montar_leituras. Devolve a Montagem.

    Estragos: `fora_da_lista` (a trava não tem o SHA-256 de d1), `pdf_diferente` (o PDF de d1
    no disco com outros bytes), `pagina_faltando` (a conversão de R-T-1 diz 3 páginas para d2),
    `modelos_diferentes` (outro modelo em R-T-1).
    """
    m = preparar_montagem(tmp_path, rodadas_extra=rodadas_extra, nomes=nomes, item=item)
    if estrago == "fora_da_lista":
        m.na_lista = frozenset({m.sha["L-T-01"]}).__contains__
    elif estrago == "pdf_diferente":
        m.caminho_do_pdf["L-T-04"].write_bytes(b"%PDF-1.4\n% bytes trocados\n")
    elif estrago == "pagina_faltando":
        editar(m.rodadas / "R-T-1" / "rodada.json", "conversao.d2.paginas", 3)
    elif estrago == "modelos_diferentes":
        editar(m.rodadas / "R-T-1" / "rodada.json", "entradas.modelo.nome", "Outro/Modelo-1B")
    elif estrago is not None:
        raise ValueError(f"estrago desconhecido: {estrago}")
    m.montar()
    return m


# Procurador (Tarefa 7): um servidor no meio do caminho que repassa cada pedido ao simulador e
# pode estragar o pedido ou a resposta, para provar que a conformidade acusa servidor quebrado.

# Cabeçalhos que valem só para uma conexão: o procurador não repassa, e põe os dele.
_SO_DESTA_CONEXAO = frozenset({"connection", "keep-alive", "proxy-connection", "transfer-encoding", "te", "trailer",
                               "upgrade", "host", "content-length", "expect"})
# Na resposta, também os que o próprio http.server escreve, para não saírem repetidos.
_ESCRITOS_PELO_PROCURADOR = _SO_DESTA_CONEXAO | {"server", "date"}


def _sem_repetir(cabecalhos: dict) -> dict:
    """Junta os cabeçalhos sem diferenciar maiúsculas de minúsculas: vale o último valor de cada nome."""
    juntos: dict = {}
    for nome, valor in cabecalhos.items():
        for igual in [n for n in juntos if n.lower() == nome.lower()]:
            del juntos[igual]
        juntos[nome] = valor
    return juntos


class _ServidorDoProcurador(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # no Windows, deixaria dois servidores na mesma porta

    def server_bind(self) -> None:
        # Sem o socket.getfqdn do HTTPServer, que pode demorar segundos no Windows.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def iniciar_procurador(destino: str, mudar_pedido=None, mudar_resposta=None) -> tuple[str, Callable[[], None]]:
    """Sobe em 127.0.0.1, numa porta sorteada, um servidor que repassa cada pedido ao `destino`.

    `mudar_pedido(metodo, caminho, cabecalhos: dict) -> dict` devolve os cabeçalhos a repassar;
    `mudar_resposta(metodo, caminho, status, cabecalhos, corpo) -> (status, cabecalhos, corpo)` pode
    trocar a resposta. O caminho é o do pedido, como chegou. O corpo do pedido é lido inteiro antes de
    repassar; a resposta sai com o Content-Length do corpo que de fato vai, e a conexão fecha.
    Devolve a URL e a função que para o procurador.
    """
    partes = urlsplit(destino)

    class Procurador(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60

        def _repassar(self) -> None:
            tamanho = int(self.headers.get("Content-Length") or 0)
            corpo = self.rfile.read(tamanho) if tamanho else b""
            cabecalhos = {n: v for n, v in self.headers.items() if n.lower() not in _SO_DESTA_CONEXAO}
            if mudar_pedido is not None:
                cabecalhos = mudar_pedido(self.command, self.path, dict(cabecalhos))
            conexao = http.client.HTTPConnection(partes.hostname, partes.port, timeout=60)
            try:
                com_corpo = bool(corpo) or self.command in ("POST", "PUT", "PATCH")
                conexao.request(self.command, self.path, body=corpo if com_corpo else None,
                                headers=_sem_repetir(cabecalhos))
                resposta = conexao.getresponse()
                status, cabecalhos_da_resposta, dados = resposta.status, dict(resposta.getheaders()), resposta.read()
            except (OSError, http.client.HTTPException):
                status, cabecalhos_da_resposta, dados = 502, {"Content-Type": "application/json"}, b'{"erro": "procurador"}'
            finally:
                conexao.close()
            if mudar_resposta is not None:
                status, cabecalhos_da_resposta, dados = mudar_resposta(self.command, self.path, status,
                                                                       cabecalhos_da_resposta, dados)
            self.send_response(status)
            for nome, valor in cabecalhos_da_resposta.items():
                if nome.lower() not in _ESCRITOS_PELO_PROCURADOR:
                    self.send_header(nome, valor)
            self.send_header("Content-Length", str(len(dados)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(dados)
            self.close_connection = True

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _repassar

        def log_message(self, format, *args) -> None:
            """Sem registro: o simulador por trás já registra cada pedido."""

    servidor = _ServidorDoProcurador(("127.0.0.1", 0), Procurador)
    linha = threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    linha.start()

    def parar() -> None:
        servidor.shutdown()
        servidor.server_close()
        linha.join(timeout=10)

    return f"http://127.0.0.1:{servidor.server_address[1]}", parar
