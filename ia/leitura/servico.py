"""O serviço HTTP de leitura: uma página em pontos crus entra, os itens lidos e conferidos saem.

Roda na máquina com placa, ao lado do vLLM. Não tem como aceitar um arquivo: a única
entrada de página é exatamente um quadro "pontos crus v1" (ia/comum/pontos.py), com
Content-Type application/octet-stream e Content-Length igual a 32 mais o corpo que o
cabeçalho declara. PDF, PNG, JPEG, multipart, quadro truncado, bytes a mais e
cabeçalho fora dos tetos voltam 400 antes de qualquer chamada ao modelo.

Rotas (todas com "Authorization: Bearer <código>", menos /saude):
    POST /ler-pagina          um quadro; devolve a página montada por pos_modelo.montar_pagina
    POST /conferir-documento  {"cabecalhos": [...]}; devolve pos_modelo.conferir_documento
    GET  /catalogo            o catálogo sem faixa plausível e sem referências
    GET  /versao              versões e impressões digitais do que está rodando
    GET  /saude               sem código: se a leitura e o modelo estão prontos

Caminho de /ler-pagina: lê e confere o quadro; espera a vaga de preparo (no máximo
`teto_preparo` ao mesmo tempo, porque uma página no teto chega a centenas de MB);
quadro para matriz, endireitar, reduzir, PNG e corpo do pedido; espera a vaga do teto
de chamadas ao modelo; chama o modelo; confere com pos_modelo.montar_pagina.

Sem estado: nada é gravado em disco. Cada chamada deixa uma linha de registro
(ia/leitura/registro.py) com identificador, tamanhos, tempos, contagens e motivos,
nunca conteúdo; o log do http.server fica em silêncio. Não existe modo de teste:
nenhuma variável muda o que a resposta contém.

O serviço só chama o servidor do modelo, em http://127.0.0.1:<porta>, e não inicia
nenhuma outra conexão (nem a consulta de nome que o http.server faz ao subir).
"""
from __future__ import annotations

import io
import ipaddress
import json
import math
import os
import re
import secrets
import selectors
import socket
import socketserver
import sys
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Mapping

from ia.comum.pontos import (
    CANAIS,
    MAGICA,
    PONTOS_MAXIMOS,
    TAMANHO_CABECALHO,
    Cabecalho,
    FormatoInvalido,
    ler_cabecalho,
    tamanho_do_corpo,
)
# Primeiro as regras: importar regras confere as impressões dos arquivos congelados, e um
# arquivo alterado levanta CongelamentoViolado aqui, antes de o serviço existir.
from ia.leitura import regras  # noqa: I001
from ia.leitura import VERSAO, ConfiguracaoInvalida, acesso, imagem, modelo, pos_modelo, registro
from ia.leitura.pos_modelo import CAMPOS_CABECALHO
from ia.leitura.regras import Catalogo

# Rotas e métodos.
ROTA_LER = "/ler-pagina"
ROTA_DOCUMENTO = "/conferir-documento"
ROTA_CATALOGO = "/catalogo"
ROTA_VERSAO = "/versao"
ROTA_SAUDE = "/saude"
_METODOS = {ROTA_LER: "POST", ROTA_DOCUMENTO: "POST", ROTA_CATALOGO: "GET", ROTA_VERSAO: "GET", ROTA_SAUDE: "GET"}

TIPO_QUADRO = "application/octet-stream"
TIPOS_JSON = ("application/json", "application/json; charset=utf-8")
TETO_QUADRO = TAMANHO_CABECALHO + PONTOS_MAXIMOS * CANAIS  # 32 + 48.000.000
TETO_DOCUMENTO = 262_144
MAX_CABECALHOS = 100
MAX_TEXTO = 500

VERSAO_REGRAS = regras.VERSAO_REGRAS
PROGRAMA_DO_MODELO = "vLLM"

TETO_CABECALHOS = 16 * 1024  # linha do pedido e cabeçalhos, juntos: o único cliente é o módulo
MAX_CONEXOES_TETO = 1024
INTERVALO_RECUSAS_S = 1.0  # no máximo uma linha de registro por segundo para as conexões recusadas no teto
# Conexões sendo escoadas ao mesmo tempo. Acima disso, a conexão fecha na hora e o RST volta:
# a R28 (a resposta chega mesmo com o corpo ainda vindo) vale até 128 respostas simultâneas
# sem ler o pedido inteiro. O limite também mantém o select do Windows (até 512) longe do teto.
_MAX_ESCOANDO = 128

_PEDACO = 1 << 20          # leitura do corpo em pedaços de até 1 MiB
_DRENO_S = 2.0             # depois de uma recusa sem ler o corpo, descarta o que o cliente ainda manda por até 2 s
_DRENO_BYTES = 1 << 20     # ou até 1 MiB, e fecha
_DIGITOS = re.compile(r"[0-9]+")
_FIM_DA_CABECA = re.compile(rb"\n\r?\n")
_URL_MODELO = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})")
_VERSAO_DO_SERVIDOR = re.compile(r"[0-9A-Za-z.+_-]{1,64}")
_INTEIRO_AMBIENTE = re.compile(r"[0-9]{1,9}")
_NUMERO_AMBIENTE = re.compile(r"[0-9]{1,9}(\.[0-9]{1,9})?")

_JSON = "application/json; charset=utf-8"


# Configuração

def _inteiro(valor) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _numero_positivo(valor) -> bool:
    return (isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor)
            and valor > 0)


def _qualquer_endereco(ip) -> bool:
    """0.0.0.0 ou :: em qualquer grafia, inclusive o IPv4 mapeado em IPv6 (::ffff:0.0.0.0)."""
    if ip.is_unspecified:
        return True
    mapeado = getattr(ip, "ipv4_mapped", None)
    return mapeado is not None and mapeado.is_unspecified


def _endereco_valido(endereco) -> bool:
    """Um endereço IP literal que não seja o "qualquer endereço"."""
    if not isinstance(endereco, str) or not endereco:
        return False
    try:
        ip = ipaddress.ip_address(endereco)
    except ValueError:
        return False
    return not _qualquer_endereco(ip)


def _url_modelo_valida(url) -> bool:
    """Exatamente http://127.0.0.1:<porta>, na grafia canônica (sem zero à esquerda, sem nada depois).

    Confere também a URL que modelo.py vai de fato montar: o mesmo hospedeiro e a mesma porta.
    """
    if not isinstance(url, str):
        return False
    achado = _URL_MODELO.fullmatch(url)
    if achado is None:
        return False
    porta = int(achado.group(1))
    if not 1 <= porta <= 65535 or url != "http://127.0.0.1:%d" % porta:
        return False
    try:
        partes = urllib.parse.urlsplit(modelo._url(url, modelo.CAMINHO_CHAMADA))
        return (partes.scheme, partes.hostname, partes.port, partes.path) == (
            "http", "127.0.0.1", porta, modelo.CAMINHO_CHAMADA)
    except ValueError:
        return False


def _codigo_valido(codigo) -> bool:
    if not isinstance(codigo, bytes) or not acesso.TAMANHO_MINIMO <= len(codigo) <= acesso.TAMANHO_MAXIMO:
        return False
    return acesso.ALFABETO.fullmatch(codigo.decode("ascii", errors="replace")) is not None


@dataclass(frozen=True)
class Configuracao:
    """A configuração do serviço. Valor fora das regras levanta ConfiguracaoInvalida.

    O código de acesso fica fora do repr e da comparação.
    """

    endereco: str
    porta: int = 8100
    url_modelo: str = "http://127.0.0.1:8000"
    nome_modelo: str = "Qwen/Qwen3.5-4B"
    teto_modelo: int = 16
    max_em_curso: int = 32
    prazo_modelo_s: float = 600.0
    prazo_leitura_s: float = 60.0
    teto_preparo: int = 4
    max_conexoes: int = 64
    prazo_cabecalho_s: float = 5.0
    codigo: bytes = field(repr=False, compare=False, kw_only=True)

    def __post_init__(self) -> None:
        if not _endereco_valido(self.endereco):
            raise ConfiguracaoInvalida("leitura_endereco")
        if not _inteiro(self.porta) or not 1 <= self.porta <= 65535:
            raise ConfiguracaoInvalida("leitura_porta")
        if not _url_modelo_valida(self.url_modelo):
            raise ConfiguracaoInvalida("leitura_url_modelo")
        if not isinstance(self.nome_modelo, str) or not self.nome_modelo.strip():
            raise ConfiguracaoInvalida("leitura_nome_modelo")
        if not _inteiro(self.teto_modelo) or not 1 <= self.teto_modelo <= 64:
            raise ConfiguracaoInvalida("leitura_teto_modelo")
        if not _inteiro(self.max_em_curso) or self.max_em_curso < self.teto_modelo:
            raise ConfiguracaoInvalida("leitura_max_em_curso")
        if not _numero_positivo(self.prazo_modelo_s):
            raise ConfiguracaoInvalida("leitura_prazo_modelo_s")
        if not _numero_positivo(self.prazo_leitura_s):
            raise ConfiguracaoInvalida("leitura_prazo_leitura_s")
        if not _numero_positivo(self.prazo_cabecalho_s):
            raise ConfiguracaoInvalida("leitura_prazo_cabecalho_s")
        if not _inteiro(self.teto_preparo) or not 1 <= self.teto_preparo <= 64:
            raise ConfiguracaoInvalida("leitura_teto_preparo")
        # Acima das vagas de /ler-pagina, para a fila cheia responder 503 e sobrar conexão para /saude.
        if not _inteiro(self.max_conexoes) or not self.max_em_curso < self.max_conexoes <= MAX_CONEXOES_TETO:
            raise ConfiguracaoInvalida("leitura_max_conexoes")
        if not _codigo_valido(self.codigo):
            raise ConfiguracaoInvalida("codigo_de_acesso")

    @classmethod
    def do_ambiente(cls, env: Mapping[str, str]) -> "Configuracao":
        """Lê as variáveis LEITURA_*. O código vem de LEITURA_CODIGO ou de LEITURA_CODIGO_ARQUIVO."""
        codigo = acesso.carregar_codigo(env)

        def texto(nome: str, padrao: str) -> str:
            return env[nome] if nome in env else padrao

        def inteiro(nome: str, padrao: int) -> int:
            if nome not in env:
                return padrao
            valor = env[nome]
            if not isinstance(valor, str) or not _INTEIRO_AMBIENTE.fullmatch(valor):
                raise ConfiguracaoInvalida(nome.lower())
            return int(valor)

        def numero(nome: str, padrao: float) -> float:
            if nome not in env:
                return padrao
            valor = env[nome]
            if not isinstance(valor, str) or not _NUMERO_AMBIENTE.fullmatch(valor):
                raise ConfiguracaoInvalida(nome.lower())
            return float(valor)

        return cls(
            endereco=texto("LEITURA_ENDERECO", ""),
            porta=inteiro("LEITURA_PORTA", 8100),
            url_modelo=texto("LEITURA_URL_MODELO", "http://127.0.0.1:8000"),
            nome_modelo=texto("LEITURA_NOME_MODELO", "Qwen/Qwen3.5-4B"),
            teto_modelo=inteiro("LEITURA_TETO_MODELO", 16),
            max_em_curso=inteiro("LEITURA_MAX_EM_CURSO", 32),
            prazo_modelo_s=numero("LEITURA_PRAZO_MODELO_S", 600.0),
            prazo_leitura_s=numero("LEITURA_PRAZO_LEITURA_S", 60.0),
            teto_preparo=inteiro("LEITURA_TETO_PREPARO", 4),
            max_conexoes=inteiro("LEITURA_MAX_CONEXOES", 64),
            prazo_cabecalho_s=numero("LEITURA_PRAZO_CABECALHO_S", 5.0),
            codigo=codigo,
        )


# JSON

_NAO_JSON = object()


def _recusar_constante(nome: str):
    raise ValueError("NaN e Infinity não são JSON")


def _float_finito(texto: str) -> float:
    valor = float(texto)
    if not math.isfinite(valor):
        raise ValueError("número que não cabe num float")
    return valor


def _ler_json(texto: str):
    """JSON estrito (sem NaN, Infinity nem número que estoura o float), ou _NAO_JSON."""
    try:
        return json.loads(texto, parse_constant=_recusar_constante, parse_float=_float_finito)
    except MemoryError:  # falta de memória não é defeito da resposta: sobe para virar 503
        raise
    except Exception:  # ValueError, RecursionError: não é JSON que sirva
        return _NAO_JSON


def _bytes_json(dado) -> bytes:
    return json.dumps(dado, ensure_ascii=False, allow_nan=False).encode("utf-8")


def _segundos(valor):
    return None if valor is None else round(float(valor), 3)


def _int_ou_none(valor):
    """Número do numpy (ou outro inteiro) para int do Python; None fica None."""
    return None if valor is None else int(valor)


def _pagina_falhou() -> dict:
    return {"estado": "falhou", "cabecalho": dict.fromkeys(CAMPOS_CABECALHO), "itens": [], "descartados": []}


def _ler_cabecalho_do_quadro(bloco: bytes) -> Cabecalho:
    """A assinatura primeiro: um PDF de 25 bytes é "assinatura", não "truncado"."""
    inicio = bytes(bloco[:len(MAGICA)])
    if inicio != MAGICA[:len(inicio)]:
        raise FormatoInvalido("assinatura")
    return ler_cabecalho(bloco)


def _catalogo_publico(catalogo: Catalogo) -> dict:
    """O que o catálogo pode mostrar: nunca a faixa plausível nem as referências."""
    bruto = catalogo.bruto
    return {
        "versao": catalogo.versao,
        "grupos": dict(bruto["grupos"]),
        "exames": [{"id": e["id"], "nome": e["nome_canonico"], "grupo": e["grupo"],
                    "unidade_padrao": e["unidade_canonica"], "casas_decimais": e["casas_decimais"]}
                   for e in bruto["exames"]],
    }


def _cabecalho_serve(cabecalho) -> bool:
    """Objeto com chaves de CAMPOS_CABECALHO e valores escalares (texto de até MAX_TEXTO)."""
    if not isinstance(cabecalho, dict) or not set(cabecalho) <= set(CAMPOS_CABECALHO):
        return False
    for valor in cabecalho.values():
        if isinstance(valor, str):
            if len(valor) > MAX_TEXTO:
                return False
        elif not (valor is None or isinstance(valor, (bool, int, float))):
            return False
    return True


def _recusa_do_documento(dado) -> dict | None:
    """A resposta de recusa para o corpo de /conferir-documento, ou None se ele serve."""
    if dado is _NAO_JSON:
        return {"erro": "json_invalido"}
    if not isinstance(dado, dict) or set(dado) != {"cabecalhos"} or not isinstance(dado["cabecalhos"], list):
        return {"erro": "json_invalido"}
    cabecalhos = dado["cabecalhos"]
    if not 1 <= len(cabecalhos) <= MAX_CABECALHOS or not all(_cabecalho_serve(c) for c in cabecalhos):
        return {"erro": "cabecalho_invalido"}
    return None


def _fundo_demais(lido) -> bool:
    """O lido passa do teto de profundidade de pos_modelo (a mesma conta, sem recursão)?"""
    return (isinstance(lido, dict) and isinstance(lido.get("itens"), list)
            and pos_modelo._fundo_demais(lido, pos_modelo.PROFUNDIDADE_MAXIMA))


def _contar_motivos(pagina: dict) -> dict:
    contagem: dict = {}
    for entrada in [*pagina.get("itens", []), *pagina.get("descartados", [])]:
        for motivo in entrada.get("motivos", []):
            if isinstance(motivo, str):
                contagem[motivo] = contagem.get(motivo, 0) + 1
    return contagem


# Servidor

class _Escoadouro:
    """Descarta, sem guardar nem interpretar, o que ainda chega numa conexão já respondida, e fecha.

    Recebe as conexões recusadas no teto (o 503 já saiu) e as que o manipulador respondeu sem
    ler o pedido inteiro (401, 404, 405, 408, 400 e as outras recusas). A escrita já foi
    fechada. Fechar com dados não lidos viraria RST, e o cliente perderia a resposta (R28).
    Uma thread só cuida de todas, com selectors (epoll no Linux): cada conexão fica no máximo
    _DRENO_S segundos ou até _DRENO_BYTES bytes descartados, e fecha. Não ocupa vaga de
    conexão nem cria thread por conexão. Acima de _MAX_ESCOANDO, a conexão fecha na hora.

    Robustez: uma exceção no laço fecha a conexão que deu erro (ou todas, se o erro não for de
    uma conexão) e o laço segue. Se a thread não sobe ou morre, cada conexão nova fecha na hora,
    nada fica preso em `ativos`, e `avisar` é chamado para um aviso só com contagem.
    """

    def __init__(self, avisar=None) -> None:
        self._trava = threading.Lock()
        self._novas: list = []
        self._ha_nova = threading.Event()
        self._parar = threading.Event()
        self._thread = None
        self._estado = "parada"  # parada, iniciando, rodando, morta
        self._avisar = avisar
        self.ativos = 0
        self.maior_descarte = 0
        self.fechadas_sem_escoar = 0  # por thread que não subiu ou morreu

    def _criar_thread(self, alvo):
        return threading.Thread(target=alvo, name="escoadouro", daemon=True)

    def viva(self) -> bool:
        return self._estado == "rodando" and self._thread is not None and self._thread.is_alive()

    def pendentes(self) -> int:
        with self._trava:
            return len(self._novas)

    def tirar_avisos(self) -> int:
        """Quantas conexões fecharam sem escoar desde a última chamada (e zera)."""
        with self._trava:
            quantas, self.fechadas_sem_escoar = self.fechadas_sem_escoar, 0
        return quantas

    def receber(self, conexao: socket.socket) -> None:
        try:
            conexao.setblocking(False)
        except OSError:
            _fechar_soquete(conexao)
            return
        iniciar = sem_thread = False
        orfas: list = []
        with self._trava:
            # A thread morreu sem passar pelo finally (não deveria acontecer): o escoadouro fica
            # morto e o que esperava por ela fecha agora, sem ficar preso na contagem.
            if (not self._parar.is_set() and self._estado == "rodando"
                    and not (self._thread is not None and self._thread.is_alive())):
                self._estado = "morta"
                orfas, self._novas = self._novas, []
                self.ativos -= len(orfas)
                self.fechadas_sem_escoar += len(orfas)
            if self._parar.is_set() or self.ativos >= _MAX_ESCOANDO:
                aceita = False
            elif self._estado == "morta":
                aceita, sem_thread = False, True
                self.fechadas_sem_escoar += 1
            else:
                aceita = True
                self.ativos += 1
                self._novas.append((conexao, time.monotonic() + _DRENO_S))
                if self._estado == "parada":
                    self._estado = "iniciando"
                    iniciar = True
        for orfa, _ in orfas:
            _fechar_soquete(orfa)
        if not aceita:
            _fechar_soquete(conexao)
            if sem_thread or orfas:
                self._chamar_aviso()
            return
        if orfas:
            self._chamar_aviso()
        if iniciar:
            self._iniciar()
        self._ha_nova.set()

    def _iniciar(self) -> None:
        try:
            thread = self._criar_thread(self._rodar)
            self._thread = thread
            thread.start()
        except Exception:
            # A thread não subiu: o que esperava fecha na hora, e nada fica preso na contagem.
            self._thread = None
            with self._trava:
                self._estado = "morta"
                novas, self._novas = self._novas, []
                self.ativos -= len(novas)
                self.fechadas_sem_escoar += len(novas)
            for conexao, _ in novas:
                _fechar_soquete(conexao)
            self._chamar_aviso()
            return
        with self._trava:
            if self._estado == "iniciando":
                self._estado = "rodando"

    def _chamar_aviso(self) -> None:
        if self._avisar is not None:
            try:
                self._avisar()
            except Exception:
                pass

    def parar(self) -> None:
        self._parar.set()
        self._ha_nova.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)

    def _soltar(self, ativas: dict, seletor, conexao: socket.socket) -> None:
        """Tira do seletor, fecha e desconta da contagem, uma vez só por conexão."""
        estava = conexao in ativas
        ativas.pop(conexao, None)
        if seletor is not None:
            try:
                seletor.unregister(conexao)
            except (KeyError, ValueError, OSError):
                pass
        _fechar_soquete(conexao)
        if estava:
            with self._trava:
                self.ativos -= 1

    def _rodar(self) -> None:
        ativas: dict = {}  # conexão -> [fim, bytes que ainda podem ser descartados]
        seletor = None
        try:
            # Dentro do try: se o seletor não pode ser criado (EMFILE, por exemplo), o finally
            # marca o escoadouro como morto e fecha tudo.
            seletor = selectors.DefaultSelector()
            while not self._parar.is_set():
                try:
                    self._passo(ativas, seletor)
                except Exception:
                    # Erro fora de uma conexão (no seletor, por exemplo): fecha as que estavam e segue.
                    for conexao in list(ativas):
                        self._soltar(ativas, seletor, conexao)
        finally:
            morreu = False
            with self._trava:
                if not self._parar.is_set():
                    self._estado = "morta"
                    morreu = True
                novas, self._novas = self._novas, []
            for conexao, _ in novas:
                ativas.setdefault(conexao, None)
            # Morrendo (e não parando), o que ainda estava aqui fecha sem escoar: conta para o aviso.
            sem_escoar = len(ativas) if morreu else 0
            if sem_escoar:
                with self._trava:
                    self.fechadas_sem_escoar += sem_escoar
            for conexao in list(ativas):
                self._soltar(ativas, seletor, conexao)
            if seletor is not None:
                try:
                    seletor.close()
                except Exception:
                    pass
            if sem_escoar:
                self._chamar_aviso()

    def _passo(self, ativas: dict, seletor) -> None:
        with self._trava:
            novas, self._novas = self._novas, []
        for conexao, fim in novas:
            ativas[conexao] = [fim, _DRENO_BYTES]
            try:
                seletor.register(conexao, selectors.EVENT_READ)
            except Exception:
                self._soltar(ativas, seletor, conexao)
        if not ativas:
            self._ha_nova.wait(0.5)
            self._ha_nova.clear()
            return
        agora = time.monotonic()
        for conexao in [c for c, (fim, _) in ativas.items() if fim <= agora]:
            self._soltar(ativas, seletor, conexao)
        if not ativas:
            return
        for chave, _ in seletor.select(timeout=0.05):
            conexao = chave.fileobj
            if conexao not in ativas:
                continue
            try:
                self._escoar(ativas, seletor, conexao)
            except Exception:
                self._soltar(ativas, seletor, conexao)  # a conexão que deu erro fecha; o laço segue

    def _escoar(self, ativas: dict, seletor, conexao: socket.socket) -> None:
        estado = ativas[conexao]
        try:
            pedaco = conexao.recv(min(65536, estado[1]))
        except BlockingIOError:
            return
        except OSError:
            self._soltar(ativas, seletor, conexao)
            return
        if not pedaco:
            self._soltar(ativas, seletor, conexao)
            return
        estado[1] -= len(pedaco)
        del pedaco  # descartado: nada é guardado nem interpretado
        self.maior_descarte = max(self.maior_descarte, _DRENO_BYTES - estado[1])
        if estado[1] <= 0:
            self._soltar(ativas, seletor, conexao)


def _fechar_soquete(conexao: socket.socket) -> None:
    try:
        conexao.close()
    except OSError:
        pass


def _resposta_crua(status: int, frase: str, dado: dict, pedido: str) -> bytes:
    """Uma resposta HTTP inteira, para quando não há manipulador (conexão recusada no teto)."""
    corpo = _bytes_json(dado)
    cabeca = (f"HTTP/1.0 {status} {frase}\r\nContent-Type: {_JSON}\r\nContent-Length: {len(corpo)}\r\n"
              f"X-Pedido: {pedido}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n")
    return cabeca.encode("ascii") + corpo


class ServidorLeitura(ThreadingHTTPServer):
    """O servidor HTTP do serviço.

    `em_curso` conta só /ler-pagina, sob trava. `conexoes` conta as conexões com thread,
    no máximo `max_conexoes`: acima disso a conexão é recusada na hora, sem thread.
    """

    daemon_threads = True
    request_queue_size = 128
    # No Windows, SO_REUSEADDR deixa outro processo escutar na mesma porta; SO_REUSEPORT nunca.
    allow_reuse_address = sys.platform != "win32"
    allow_reuse_port = False

    def __init__(self, config: Configuracao, catalogo: Catalogo) -> None:
        if not isinstance(config, Configuracao):
            raise TypeError("config tem de ser uma Configuracao")
        self.config = config
        self.catalogo = catalogo
        self.em_curso = 0
        self.conexoes = 0
        self.maximo_conexoes = 0
        self._recusadas = 0
        self._relator: threading.Thread | None = None
        self._parar_relator = threading.Event()
        self.escoadouro = _Escoadouro(avisar=self._garantir_relator)
        self._trava = threading.Lock()
        self._semaforo_conexoes = threading.BoundedSemaphore(config.max_conexoes)
        self.semaforo_modelo = threading.BoundedSemaphore(config.teto_modelo)
        self.semaforo_preparo = threading.BoundedSemaphore(config.teto_preparo)
        self._versao_servidor: str | None = None
        self.resposta_catalogo = _bytes_json(_catalogo_publico(catalogo))
        if ipaddress.ip_address(config.endereco).version == 6:
            self.address_family = socket.AF_INET6
        super().__init__((config.endereco, config.porta), _Manipulador)

    def server_bind(self) -> None:
        # Sem socket.getfqdn do HTTPServer: nenhuma consulta de nome ao subir.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]
        # Segunda conferência, no endereço de fato ligado: nunca o "qualquer endereço".
        if _qualquer_endereco(ipaddress.ip_address(str(self.server_name).split("%")[0])):
            raise ConfiguracaoInvalida("leitura_endereco")

    def handle_error(self, request, client_address) -> None:
        # Nenhum traceback no stderr: ele poderia levar conteúdo. O manipulador já responde e registra.
        pass

    # Teto de conexões: cada conexão aceita vira uma thread; acima do teto, nem thread.

    def process_request(self, request, client_address) -> None:
        if not self._semaforo_conexoes.acquire(blocking=False):
            self._recusar_conexao(request)
            return
        with self._trava:
            self.conexoes += 1
            self.maximo_conexoes = max(self.maximo_conexoes, self.conexoes)
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._soltar_conexao()
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._soltar_conexao()

    def _soltar_conexao(self) -> None:
        with self._trava:
            self.conexoes -= 1
        self._semaforo_conexoes.release()

    def _recusar_conexao(self, request) -> None:
        """503 fila_cheia sem ler nada e sem thread para a conexão.

        Um envio só, sem esperar; fecha a escrita; e entrega a conexão ao escoadouro, que
        descarta o que ainda chegar (até 2 s ou 1 MiB) e fecha. A thread que aceita só conta
        a recusa: a linha de registro sai agregada, por outra thread (_relatar_recusas), e
        um stderr entupido nunca trava a aceitação.
        """
        with self._trava:
            self._recusadas += 1
        self._garantir_relator()
        try:
            request.setblocking(False)
            request.send(_resposta_crua(503, "Service Unavailable", {"erro": "fila_cheia"}, secrets.token_hex(16)))
            request.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        self.escoadouro.receber(request)

    def _garantir_relator(self) -> None:
        """Sobe o relator na primeira vez. Se a thread não subir, a contagem espera a próxima vez."""
        with self._trava:
            if self._relator is not None:
                return
            self._relator = threading.Thread(target=self._relatar_recusas, name="relator-de-recusas", daemon=True)
            relator = self._relator
        try:
            relator.start()
        except Exception:
            with self._trava:
                self._relator = None

    def _relatar_recusas(self) -> None:
        """No máximo uma linha por INTERVALO_RECUSAS_S para as recusas e outra para os avisos do escoadouro."""
        while not self._parar_relator.wait(INTERVALO_RECUSAS_S):
            self._emitir_recusas()
        self._emitir_recusas()

    def _emitir_recusas(self) -> None:
        with self._trava:
            contagem, self._recusadas = self._recusadas, 0
        if contagem:
            registro.emitir({"status": 503, "erro": "fila_cheia", "conexoes_recusadas": contagem})
        # Aviso, só com contagem: conexões que fecharam sem escoar porque a thread do escoadouro
        # não subiu ou morreu.
        sem_escoar = self.escoadouro.tirar_avisos()
        if sem_escoar:
            registro.emitir({"status": 500, "erro": "erro_interno", "conexoes_recusadas": sem_escoar})

    def server_close(self) -> None:
        """Para o escoadouro e o relator (que escreve a contagem que faltar) e fecha a escuta."""
        self.escoadouro.parar()
        self._parar_relator.set()
        relator = self._relator
        if relator is not None and relator.is_alive():
            relator.join(timeout=INTERVALO_RECUSAS_S * 2)
        super().server_close()

    def ocupar_vaga(self) -> bool:
        with self._trava:
            if self.em_curso >= self.config.max_em_curso:
                return False
            self.em_curso += 1
            return True

    def liberar_vaga(self) -> None:
        with self._trava:
            self.em_curso -= 1

    def versao_do_modelo(self) -> str | None:
        """A versão do vLLM, lida de /version e guardada na primeira vez que vier."""
        if self._versao_servidor is None:
            versao = modelo.versao_do_servidor(self.config.url_modelo)
            if isinstance(versao, str) and _VERSAO_DO_SERVIDOR.fullmatch(versao):
                self._versao_servidor = versao
        return self._versao_servidor


def criar_servidor(config: Configuracao, catalogo: Catalogo) -> ServidorLeitura:
    """Cria o servidor já escutando em config.endereco:config.porta (sem atender ainda)."""
    return ServidorLeitura(config, catalogo)


class _Interrompido(Exception):
    """O corpo não chegou inteiro: o cliente fechou (fim) ou passou do prazo (tempo)."""

    def __init__(self, tempo: bool) -> None:
        super().__init__("tempo" if tempo else "fim")
        self.tempo = tempo


class _Manipulador(BaseHTTPRequestHandler):
    server: ServidorLeitura
    protocol_version = "HTTP/1.0"  # uma chamada por conexão
    # Sem isto, a resposta a uma linha de pedido estragada sairia sem linha de status (HTTP/0.9).
    default_request_version = "HTTP/1.0"
    server_version = "leitura"
    sys_version = ""

    def setup(self) -> None:
        self.timeout = self.server.config.prazo_leitura_s
        super().setup()

    def log_message(self, formato, *args) -> None:
        pass

    # Recepção

    def handle_one_request(self) -> None:
        """Como o do http.server, mas com prazo total e teto de tamanho antes do código de acesso.

        A linha do pedido e os cabeçalhos chegam inteiros em até prazo_cabecalho_s (prazo total
        e próprio, curto: antes do código de acesso, uma conexão calada não segura a vaga de
        conexão por muito tempo) e com até TETO_CABECALHOS bytes; só então o http.server os
        interpreta.
        Todo método vai para _atender (nada de 501 em HTML). O descarte depois de uma recusa
        sem ler o corpo fica para o fim, já fora da vaga.
        """
        self._respondeu = False
        self._drenar_depois = False
        # O pedido foi lido inteiro? Enquanto não, toda resposta descarta o resto antes de fechar.
        self._pedido_consumido = False
        self.request_version = self.default_request_version
        self.requestline = ""
        self.command = ""
        try:
            cabeca, estado = self._ler_cabeca()
            if estado != "completa":
                self.close_connection = True
                if not cabeca and estado != "grande":
                    return  # conexão calada ou fechada sem mandar nada: não é chamada, nada a registrar
                evento = {"pedido": secrets.token_hex(16)}
                if estado == "grande":
                    self._responder(431, {"erro": "pedido_invalido"}, evento, fechar_sem_ler=True)
                elif estado == "tempo":
                    self._responder(408, {"erro": "prazo_esgotado"}, evento)
                else:
                    self._responder(400, {"erro": "pedido_invalido"}, evento)
                return
            real = self.rfile
            self.rfile = io.BytesIO(cabeca)
            try:
                self.raw_requestline = self.rfile.readline(TETO_CABECALHOS + 1)
                interpretou = self.parse_request()
            finally:
                self.rfile = real
            if not interpretou:
                if not self._respondeu:  # linha do pedido vazia: o http.server desiste sem responder
                    self.close_connection = True
                    self._responder(400, {"erro": "pedido_invalido"}, {"pedido": secrets.token_hex(16)},
                                    fechar_sem_ler=True)
                return
            self._pedido_consumido = not self._declara_corpo()
            self._atender()
            self.wfile.flush()
        except OSError:  # inclui TimeoutError: o cliente sumiu ou parou; a conexão é descartada
            self.close_connection = True
        finally:
            if self._drenar_depois:
                self._entregar_ao_escoadouro()

    def _ler_cabeca(self) -> tuple[bytes, str]:
        """Lê a linha do pedido e os cabeçalhos até a linha vazia. Devolve (bytes, estado).

        Estado "completa", "tempo" (passou do prazo total), "fim" (o cliente fechou antes) ou
        "grande" (passou de TETO_CABECALHOS). Cada leitura espera no máximo o que falta do
        prazo e pega o que já chegou (peek), então gotejar não estica o prazo. Só consome até
        a linha vazia: o começo do corpo fica no buffer para a leitura do corpo.
        """
        prazo = self.server.config.prazo_cabecalho_s
        fim = time.monotonic() + prazo
        cabeca = b""
        try:
            while True:
                restante = fim - time.monotonic()
                if restante <= 0:
                    return cabeca, "tempo"
                self.connection.settimeout(min(prazo, restante))
                visto = self.rfile.peek(1)
                if not visto:
                    return cabeca, "fim"
                juntos = cabeca + visto
                achado = _FIM_DA_CABECA.search(juntos, max(0, len(cabeca) - 3))
                if achado is not None:
                    if achado.end() > TETO_CABECALHOS:
                        return cabeca, "grande"
                    cabeca += self.rfile.read(achado.end() - len(cabeca))
                    return cabeca, "completa"
                if len(juntos) > TETO_CABECALHOS:
                    return cabeca, "grande"
                cabeca += self.rfile.read(len(visto))
        except TimeoutError:
            return cabeca, "tempo"
        except OSError:
            return cabeca, "fim"

    def send_error(self, code, message=None, explain=None) -> None:
        """Pedido que nem chega a ser HTTP válido: JSON como as outras respostas, sem eco do pedido."""
        evento = {"pedido": secrets.token_hex(16)}
        self._responder(int(code), {"erro": "pedido_invalido"}, evento, fechar_sem_ler=True)

    def _um(self, nome: str) -> str | None:
        """O valor do cabeçalho, se veio exatamente uma vez."""
        valores = self.headers.get_all(nome) or []
        return valores[0] if len(valores) == 1 else None

    def _autorizado(self) -> bool:
        return acesso.autorizado(self._um("Authorization"), self.server.config.codigo)

    def _declara_corpo(self) -> bool:
        """O pedido diz que traz corpo (Transfer-Encoding, ou Content-Length que não é zero)?"""
        if self.headers.get_all("Transfer-Encoding"):
            return True
        return any((valor.strip().lstrip("0") or "0") != "0" for valor in self.headers.get_all("Content-Length") or [])

    def _tamanho_declarado(self) -> int | None:
        """Content-Length em algarismos, uma vez só, sem Transfer-Encoding. Senão None."""
        if self.headers.get_all("Transfer-Encoding"):
            return None
        valor = self._um("Content-Length")
        if valor is None or not _DIGITOS.fullmatch(valor):
            return None
        valor = valor.lstrip("0") or "0"
        return int(valor) if len(valor) <= 18 else 10 ** 18

    def _ler_exato(self, n: int, fim: float) -> bytearray:
        """Lê exatamente n bytes do corpo até o instante `fim`. Levanta _Interrompido.

        Cada leitura pega o que já chegou (readinto1), então um cliente que goteja
        também para no prazo do corpo inteiro.
        """
        buf = bytearray(n)
        vista = memoryview(buf)
        lidos = 0
        prazo_cada = self.server.config.prazo_leitura_s
        try:
            while lidos < n:
                restante = fim - time.monotonic()
                if restante <= 0:
                    raise _Interrompido(tempo=True)
                self.connection.settimeout(min(prazo_cada, restante))
                k = self.rfile.readinto1(vista[lidos:lidos + min(n - lidos, _PEDACO)])
                if not k:
                    raise _Interrompido(tempo=False)
                lidos += k
        except TimeoutError:
            raise _Interrompido(tempo=True) from None
        except OSError:
            raise _Interrompido(tempo=False) from None
        return buf

    # Resposta

    def _responder(self, status: int, dado, evento: dict, extras=(), fechar_sem_ler: bool = False) -> None:
        """Registra (uma linha por chamada) e responde em JSON. `dado` é dict ou bytes já em JSON."""
        evento["status"] = status
        if isinstance(dado, dict):
            if "erro" in dado:
                evento["erro"] = dado["erro"]
            if "motivo" in dado:
                evento["motivo_formato"] = dado["motivo"]
            corpo = _bytes_json(dado)
        else:
            corpo = dado
        registro.emitir(evento)
        self._respondeu = True
        self.close_connection = True
        try:
            # A leitura deixa no soquete só o que sobrava do prazo; para escrever, o prazo volta inteiro.
            self.connection.settimeout(self.server.config.prazo_leitura_s)
            self.send_response(status)
            self.send_header("Content-Type", _JSON)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("X-Pedido", evento["pedido"])
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            for nome, valor in extras:
                self.send_header(nome, valor)
            self.end_headers()
            self.wfile.write(corpo)
            self.wfile.flush()
        except OSError:
            return
        # Descarta o resto antes de fechar quando a recusa não leu o corpo, e sempre que o pedido
        # não foi lido inteiro (408, cabeçalho cortado, GET com corpo): fechar com dados não lidos
        # viraria RST, e o cliente perderia a resposta.
        self._drenar_depois = fechar_sem_ler or not self._pedido_consumido

    def _entregar_ao_escoadouro(self) -> None:
        """Depois de responder sem ler o pedido inteiro: fecha a escrita e entrega ao escoadouro.

        Sem o descarte, fechar com bytes não lidos manda RST e o cliente pode perder a
        resposta. O escoadouro descarta (até 2 s ou 1 MiB, nada é usado) numa thread só e não
        ocupa a vaga de conexão: o manipulador termina na hora. Ele recebe uma cópia do
        descritor, porque o socketserver fecha o original quando o manipulador termina; a
        conexão só fecha de fato quando o escoadouro fecha a cópia.
        """
        conexao = self.connection
        try:
            conexao.shutdown(socket.SHUT_WR)
            copia = conexao.dup()
        except OSError:
            return
        self.server.escoadouro.receber(copia)

    # Rotas

    def _atender(self) -> None:
        evento = {"pedido": secrets.token_hex(16), "rota": self.path}
        try:
            rota = self.path
            if rota != ROTA_SAUDE and not self._autorizado():
                # R28: o 401 sai sem ler nada do corpo; depois, o resto é descartado sem guardar nem
                # interpretar (no máximo 2 s ou 1 MiB) e a conexão fecha. Fechar com o corpo ainda
                # chegando viraria RST, e o cliente perderia o 401.
                self._responder(401, {"erro": "nao_autorizado"}, evento, extras=[("WWW-Authenticate", "Bearer")],
                                fechar_sem_ler=True)
                return
            metodo = _METODOS.get(rota)
            if metodo is None:
                self._responder(404, {"erro": "rota_desconhecida"}, evento, fechar_sem_ler=True)
                return
            if self.command != metodo:
                self._responder(405, {"erro": "metodo_nao_permitido"}, evento, extras=[("Allow", metodo)],
                                fechar_sem_ler=True)
                return
            if rota == ROTA_LER:
                self._ler_pagina(evento)
            elif rota == ROTA_DOCUMENTO:
                self._conferir_documento(evento)
            elif rota == ROTA_CATALOGO:
                self._responder(200, self.server.resposta_catalogo, evento)
            elif rota == ROTA_VERSAO:
                self._responder(200, self._versao(), evento)
            else:
                self._saude(evento)
        except MemoryError:
            # Falta de memória não é defeito do pedido: 503, para o cliente tentar de novo depois.
            if not self._respondeu:
                self._responder(503, {"erro": "sem_memoria"}, evento, fechar_sem_ler=True)
        except Exception:
            # Último recurso: nada de traceback nem de conteúdo.
            if not self._respondeu:
                self._responder(500, {"erro": "erro_interno"}, evento, fechar_sem_ler=True)

    def _saude(self, evento: dict) -> None:
        if modelo.modelo_pronto(self.server.config.url_modelo):
            self._responder(200, {"leitura": "pronta", "modelo": "pronto"}, evento)
        else:
            self._responder(503, {"leitura": "pronta", "modelo": "fora_do_ar"}, evento)

    def _versao(self) -> dict:
        servidor = self.server
        impressoes = regras.hashes()
        return {
            "leitura": VERSAO,
            "modelo": servidor.config.nome_modelo,
            "servidor_do_modelo": {"programa": PROGRAMA_DO_MODELO, "versao": servidor.versao_do_modelo()},
            "pedido": {"versao": modelo.VERSAO_PEDIDO, "sha256": modelo.SHA256_PEDIDO},
            "regras": {"versao": VERSAO_REGRAS, "sha256": impressoes["regras"]},
            "catalogo": {"versao": servidor.catalogo.versao, "sha256": servidor.catalogo.sha256},
            "conferencia_de_datas": {"sha256": impressoes["conferencia_de_datas"]},
            "endireitar": {"versao": imagem.VERSAO_ENDIREITAR, "sha256": imagem.SHA256_ENDIREITAR},
            "teto_de_chamadas": servidor.config.teto_modelo,
        }

    def _conferir_documento(self, evento: dict) -> None:
        if self._um("Content-Type") not in TIPOS_JSON:
            self._responder(400, {"erro": "tipo_de_conteudo"}, evento, fechar_sem_ler=True)
            return
        tamanho = self._tamanho_declarado()
        if tamanho is None:
            self._responder(400, {"erro": "sem_tamanho"}, evento, fechar_sem_ler=True)
            return
        evento["bytes"] = tamanho
        if tamanho > TETO_DOCUMENTO:
            self._responder(400, {"erro": "corpo_grande_demais"}, evento, fechar_sem_ler=True)
            return
        try:
            corpo = self._ler_exato(tamanho, time.monotonic() + self.server.config.prazo_leitura_s)
            self._pedido_consumido = True
        except _Interrompido as interrompido:
            if interrompido.tempo:
                self._responder(408, {"erro": "prazo_esgotado"}, evento)
            else:
                self._responder(400, {"erro": "json_invalido"}, evento, fechar_sem_ler=True)
            return
        try:
            texto = corpo.decode("utf-8")
        except UnicodeDecodeError:
            texto = None
        dado = _NAO_JSON if texto is None else _ler_json(texto)
        recusa = _recusa_do_documento(dado)
        if recusa is not None:
            self._responder(400, recusa, evento)
            return
        cabecalhos = dado["cabecalhos"]
        evento["paginas"] = len(cabecalhos)
        resultado = pos_modelo.conferir_documento(cabecalhos)
        motivos = resultado.get("data_coleta", {}).get("motivos", [])
        evento["motivos"] = {m: motivos.count(m) for m in motivos if isinstance(m, str)}
        self._responder(200, resultado, evento)

    def _ler_pagina(self, evento: dict) -> None:
        if self._um("Content-Type") != TIPO_QUADRO:
            self._responder(400, {"erro": "tipo_de_conteudo"}, evento, fechar_sem_ler=True)
            return
        tamanho = self._tamanho_declarado()
        if tamanho is None:
            self._responder(400, {"erro": "sem_tamanho"}, evento, fechar_sem_ler=True)
            return
        evento["bytes"] = tamanho
        if tamanho > TETO_QUADRO:
            self._responder(400, {"erro": "corpo_grande_demais"}, evento, fechar_sem_ler=True)
            return
        servidor = self.server
        if not servidor.ocupar_vaga():
            self._responder(503, {"erro": "fila_cheia"}, evento, fechar_sem_ler=True)
            return
        try:
            self._ler_pagina_na_vaga(evento, tamanho)
        finally:
            servidor.liberar_vaga()

    def _ler_pagina_na_vaga(self, evento: dict, tamanho: int) -> None:
        servidor = self.server
        config = servidor.config
        inicio = time.monotonic()
        fim_leitura = inicio + config.prazo_leitura_s

        # 1. O quadro: cabeçalho, tamanho declarado e corpo.
        try:
            bloco = self._ler_exato(min(TAMANHO_CABECALHO, tamanho), fim_leitura)
            self._pedido_consumido = tamanho <= TAMANHO_CABECALHO
            cab = _ler_cabecalho_do_quadro(bloco)
        except _Interrompido as interrompido:
            self._corpo_interrompido(evento, interrompido)
            return
        except FormatoInvalido as erro:
            self._recusar_formato(evento, erro.motivo)
            return
        evento.update(largura=int(cab.largura), altura=int(cab.altura), pagina=int(cab.pagina),
                      total_paginas=int(cab.total_paginas), dpi=int(cab.dpi))
        esperado = TAMANHO_CABECALHO + tamanho_do_corpo(cab)
        if tamanho != esperado:
            self._recusar_formato(evento, "truncado" if tamanho < esperado else "sobra")
            return
        try:
            corpo = self._ler_exato(tamanho - TAMANHO_CABECALHO, fim_leitura)
            self._pedido_consumido = True
        except _Interrompido as interrompido:
            self._corpo_interrompido(evento, interrompido)
            return

        tempos = dict.fromkeys(("total_s", "preparo_s", "espera_s", "modelo_s", "primeiro_token_s", "conferencia_s",
                                "tokens_entrada", "tokens_saida", "raciocinio_caracteres", "imagem_largura",
                                "imagem_altura", "imagem_bytes"))
        espera = 0.0
        estado_endireitar = "erro"
        falha = None
        corpo_modelo = None

        # 2. Preparo, no máximo teto_preparo ao mesmo tempo (memória).
        t = time.monotonic()
        with servidor.semaforo_preparo:
            espera += time.monotonic() - t
            t = time.monotonic()
            try:
                bgr = imagem.quadro_para_bgr(cab, corpo)
                del corpo
                bgr, estado_endireitar = imagem.endireitar_pagina(bgr)
                bgr = imagem.reduzir(bgr)
                altura, largura = (int(x) for x in bgr.shape[:2])
                texto_b64, tamanho_png = imagem.png_base64(bgr)
                del bgr
                tempos.update(imagem_largura=largura, imagem_altura=altura, imagem_bytes=int(tamanho_png))
                corpo_modelo = modelo.montar_corpo(config.nome_modelo, texto_b64)
                del texto_b64
            except MemoryError:  # falta de memória não é defeito da página: 503 em _atender
                raise
            except Exception:
                corpo = bgr = texto_b64 = None
                falha = "preparo"
            tempos["preparo_s"] = time.monotonic() - t
        endireitada = estado_endireitar == "endireitou"

        # 3. O modelo, no máximo teto_modelo chamadas ao mesmo tempo.
        resposta = None
        fora_do_ar = False
        if corpo_modelo is not None:
            t = time.monotonic()
            with servidor.semaforo_modelo:
                espera += time.monotonic() - t
                t = time.monotonic()
                try:
                    resposta = modelo.chamar(config.url_modelo, corpo_modelo, config.prazo_modelo_s)
                except modelo.ModeloForaDoAr:
                    fora_do_ar = True
                except modelo.FalhaDoModelo as erro:
                    falha = erro.categoria
                tempos["modelo_s"] = time.monotonic() - t
            del corpo_modelo
        tempos["espera_s"] = espera
        if resposta is not None:
            tempos.update(primeiro_token_s=resposta.primeiro_token_s, tokens_entrada=resposta.tokens_entrada,
                          tokens_saida=resposta.tokens_saida, raciocinio_caracteres=resposta.raciocinio_caracteres)
        evento.update(endireitar=estado_endireitar, endireitada=endireitada)

        if fora_do_ar:
            self._registrar_tempos(evento, tempos, inicio)
            self._responder(503, {"erro": "modelo_fora_do_ar"}, evento)
            return

        # 4. A conferência: montar_pagina com o JSON do modelo, ou None.
        t = time.monotonic()
        lido = None
        if resposta is not None:
            lido = _ler_json(resposta.texto)
            if lido is _NAO_JSON:
                lido = None
                falha = "resposta_nao_json"
            resposta = None  # o texto cru do modelo não vai a lugar nenhum
        try:
            pagina = pos_modelo.montar_pagina(lido, servidor.catalogo)
        except MemoryError:
            raise
        except Exception:
            pagina, falha = _pagina_falhou(), "pos_modelo"
        if pagina.get("estado") == "falhou" and falha is None:
            falha = "profundidade_excedida" if _fundo_demais(lido) else "sem_itens"
        del lido
        tempos["conferencia_s"] = time.monotonic() - t

        versao_servidor = servidor.versao_do_modelo() if falha != "preparo" else servidor._versao_servidor
        versoes = {
            "leitura": VERSAO,
            "modelo": config.nome_modelo,
            "servidor_do_modelo": f"{PROGRAMA_DO_MODELO} {versao_servidor}" if versao_servidor else None,
            "pedido": modelo.VERSAO_PEDIDO,
            "regras": VERSAO_REGRAS,
            "catalogo": servidor.catalogo.versao,
            "endireitar": imagem.VERSAO_ENDIREITAR,
        }
        self._registrar_tempos(evento, tempos, inicio)
        saida = self._tempos_da_resposta(tempos)

        def montar(p: dict) -> bytes:
            return _bytes_json({"estado": p["estado"], "cabecalho": p["cabecalho"], "endireitada": endireitada,
                                "itens": p["itens"], "descartados": p["descartados"], "tempos": saida,
                                "versoes": versoes})

        try:
            corpo_resposta = montar(pagina)
        except MemoryError:
            raise
        except Exception:  # por exemplo, texto com substituto solto, que não vira UTF-8
            pagina, falha = _pagina_falhou(), "pos_modelo"
            corpo_resposta = montar(pagina)

        itens = pagina["itens"]
        evento.update(estado=pagina["estado"], itens=len(itens), descartados=len(pagina["descartados"]),
                      aceitar=sum(1 for i in itens if i.get("situacao") == "aceitar"),
                      confirmar=sum(1 for i in itens if i.get("situacao") == "confirmar"),
                      motivos=_contar_motivos(pagina))
        if falha is not None:
            evento["falha"] = falha
        self._responder(200, corpo_resposta, evento)

    def _recusar_formato(self, evento: dict, motivo: str) -> None:
        self._responder(400, {"erro": "formato_invalido", "motivo": motivo}, evento, fechar_sem_ler=True)

    def _corpo_interrompido(self, evento: dict, interrompido: _Interrompido) -> None:
        """Corpo que não chegou: no prazo, 408 prazo_esgotado; fechado pelo cliente, 400 quadro truncado.

        Nos dois casos o pedido não foi lido inteiro: o resto vai para o escoadouro antes de fechar.
        """
        if interrompido.tempo:
            self._responder(408, {"erro": "prazo_esgotado"}, evento)
        else:
            self._recusar_formato(evento, "truncado")

    @staticmethod
    def _tempos_da_resposta(tempos: dict) -> dict:
        saida = {}
        for chave, valor in tempos.items():
            if chave.endswith("_s"):
                saida[chave] = _segundos(valor)
            else:
                saida[chave] = _int_ou_none(valor)
        return saida

    @staticmethod
    def _registrar_tempos(evento: dict, tempos: dict, inicio: float) -> None:
        tempos["total_s"] = time.monotonic() - inicio
        for chave, valor in _Manipulador._tempos_da_resposta(tempos).items():
            if valor is not None and chave != "raciocinio_caracteres":
                evento[chave] = valor


def main(argv: list[str] | None = None) -> int:
    """Sobe o serviço com a configuração do ambiente. Saída 2 se não puder subir."""
    args = sys.argv[1:] if argv is None else list(argv)
    if args:
        print("uso: python -m ia.leitura (a configuração vem das variáveis LEITURA_*)", file=sys.stderr)
        return 2
    try:
        config = Configuracao.do_ambiente(os.environ)
    except ConfiguracaoInvalida as erro:
        print(f"configuração inválida: {erro}", file=sys.stderr)
        return 2
    try:
        catalogo = regras.carregar()
    except regras.CongelamentoViolado as erro:
        print(f"arquivo congelado violado: {erro.arquivo}", file=sys.stderr)
        return 2
    try:
        servidor = criar_servidor(config, catalogo)
    except OSError as erro:
        print(f"não foi possível escutar em {config.endereco}:{config.porta} ({type(erro).__name__})",
              file=sys.stderr)
        return 2
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
    return 0
