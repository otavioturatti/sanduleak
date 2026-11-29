"""Clientes HTTP da caixa e da leitura: a única peça do módulo que fala com os dois serviços.

Nada do que volta é confiável. Os dois clientes:
- abrem uma conexão nova por chamada (http.client, sem proxy e sem seguir redirecionamento),
  direto ao IPv4 configurado, sem resolver nome; prazo de 5 s para conectar e, depois, o
  prazo de leitura do Limites para cada operação no soquete;
- têm também um prazo total por chamada, no relógio monotônico, sobre o tempo esperando o
  serviço (conectar, enviar e receber): caixa, limites.CAIXA_PRAZO_TOTAL_S; leitura,
  leitura_prazo_s; /saude e /versao da caixa, PRAZO_CONSULTA_S. Quem goteja um byte por vez,
  sempre dentro do prazo por operação, é cortado no total. O tempo que quem consome o fluxo da
  caixa passa entre uma leitura e outra (gravar o quadro, montar o PNG) é do módulo e não conta;
- mandam o código de acesso só em Authorization: Bearer, e nunca para /saude;
- limitam cada tamanho antes de ler: corpo de erro até 4 KiB, resposta da leitura até
  leitura_resposta_max_bytes, corpo da caixa até caixa_resposta_max_bytes pelo Content-Length;
- traduzem cada desfecho numa exceção de vocabulário fechado, levantada fora de qualquer bloco
  except: nenhuma exceção daqui carrega outra em __context__, e assim nenhum byte recebido
  fica pendurado nela (o IncompleteRead guarda o pedaço lido; o JSONDecodeError, o texto todo).

Caixa: no 200, X-Isolamento tem de ser exatamente microvm e os cabeçalhos têm de estar no
formato antes de qualquer byte do corpo ser lido. O corpo chega como um fluxo que nunca passa
do Content-Length, calcula o SHA-256 enquanto entrega e, antes de entregar o último pedaço,
compara com X-Quadros-Sha256. Quem consome passa o fluxo por ia.comum.pontos.ler_quadros e
esgota o iterador antes de usar qualquer quadro (o comandante, Tarefa 9). Erro de transporte
ou SHA-256 diferente no meio do fluxo vira RecusaDaCaixa("nao_abriu", <motivo interno>). Um 422
só é recusa com um dos oito motivos da caixa (RECUSAS_DA_CAIXA); qualquer outro corpo é
RespostaInvalida (decisão do coordenador).

Leitura: só um quadro de "pontos crus v1" sai para /ler-pagina; o que não é exatamente um
quadro é recusado aqui, sem rede. O JSON que volta é decodificado em UTF-8 estrito, sem NaN,
sem infinito e sem chave repetida; o esquema fechado é conferido depois, por esquema_leitura.

Só biblioteca padrão, ia.comum.pontos, ia.contrato.esquema e o próprio ia.modulo.
"""
from __future__ import annotations

import contextlib
import errno
import hashlib
import http.client
import ipaddress
import json
import math
import re
import socket
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import BinaryIO

from ia.comum import pontos
from ia.contrato.esquema import codigo_valido
from ia.modulo import ConfiguracaoInvalida, limites
from ia.modulo.limites import LIMITES, Limites

PRAZO_CONEXAO_S = 5.0
PRAZO_CONSULTA_S = 10.0  # total de /saude e /versao (5 s por operação)
CORPO_DE_ERRO_MAX = 4096  # 422 da caixa, 503 e /saude da leitura
VERSAO_DA_CAIXA_MAX = 65_536
ISOLAMENTO = "microvm"
# Os motivos que a própria caixa dá num 422 (todos em ia.contrato.esquema.RECUSAS). Os outros do
# contrato (limite_diario, fora_da_lista_de_ficticios) são da porta do módulo, nunca da caixa.
RECUSAS_DA_CAIXA = ("tipo_nao_aceito", "grande_demais", "senha_de_abertura", "paginas_demais",
                    "pagina_grande_demais", "tempo_esgotado", "memoria_esgotada", "nao_abriu")

# Sempre com fullmatch e classes ASCII explícitas: com "$" uma quebra de linha no fim passaria,
# e \d aceita dígitos de outros alfabetos.
_IPV4 = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,3}){3}")
_PEDIDO = re.compile(r"[A-Za-z0-9-]{1,64}")
_TOTAL = re.compile(r"[1-9][0-9]{0,19}")
_TAMANHO = re.compile(r"[1-9][0-9]{0,19}")  # positivo: um 200 da caixa traz pelo menos um quadro
_VERSAO_DA_CAIXA = re.compile(r"[0-9a-f]{16}")
_SHA256 = re.compile(r"[0-9a-f]{64}")

# O que o http.client e o soquete levantam quando a conversa quebra (ValueError: arquivo fechado).
_ERROS_DE_TRANSPORTE = (OSError, http.client.HTTPException, ValueError)


def _numeros_de_erro(*nomes: str) -> frozenset[int]:
    """Os errno dos nomes, na forma POSIX e na WSA do Windows (as duas, quando existirem)."""
    numeros = set()
    for nome in nomes:
        for prefixo in ("", "WSA"):
            numero = getattr(errno, prefixo + nome, None)
            if isinstance(numero, int):
                numeros.add(numero)
    return frozenset(numeros)


# Na conexão, só isto quer dizer "o serviço não atende": recusa, prazo e rede ou máquina fora
# de alcance. Qualquer outro OSError (sem descritor, sem memória, endereço local, permissão)
# é do próprio módulo e sobe como ErroDoModulo.
_ERROS_DE_REDE = _numeros_de_erro("ECONNREFUSED", "ECONNRESET", "ECONNABORTED", "ETIMEDOUT", "ENETUNREACH",
                                  "EHOSTUNREACH", "ENETDOWN", "EHOSTDOWN", "ENETRESET")


def _e_de_rede(erro: OSError) -> bool:
    return isinstance(erro, (ConnectionError, TimeoutError)) or erro.errno in _ERROS_DE_REDE

# No Windows, uma conexão recusada só falha depois de o sistema repetir o SYN por cerca de 2 s.
# TCP_MAXRTMS (14, sem constante no módulo socket) limita essa espera só durante o connect e
# volta a 0 (o padrão do sistema) logo depois. Nos outros sistemas a recusa já é imediata.
_NO_WINDOWS = sys.platform == "win32"
_TCP_MAXRTMS = 14
_ESPERA_DO_SYN_MS = 1000


# Exceções. A mensagem é sempre uma palavra do vocabulário, nunca algo recebido.

class CaixaIndisponivel(Exception):
    """A caixa não atendeu: `motivo` em caixa_desligada, caixa_cheia ou codigo_recusado_pela_caixa."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


class QuedaDaCaixa(Exception):
    """A caixa caiu antes da linha de status, ou respondeu 400, 411, 500 ou outro status fora do contrato."""

    def __init__(self, status: int | None = None):
        super().__init__("queda_da_caixa" if status is None else f"queda_da_caixa: status {status}")
        self.status = status


class RecusaDaCaixa(Exception):
    """Recusa do documento. `recusa` está em RECUSAS_DA_CAIXA; `motivo_interno` só vai ao registro."""

    def __init__(self, recusa: str, motivo_interno: str | None = None):
        super().__init__(recusa if motivo_interno is None else f"{recusa}: {motivo_interno}")
        self.recusa = recusa
        self.motivo_interno = motivo_interno


class LeituraIndisponivel(Exception):
    """A leitura não atendeu: `motivo` em leitura_desligada, modelo_fora_do_ar ou codigo_recusado_pela_leitura."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


class LeituraOcupada(Exception):
    """A leitura respondeu 503 fila_cheia: tentar de novo depois."""


class QuadroRecusado(Exception):
    """A leitura recusou o quadro (400), ou o que ia sair não era exatamente um quadro."""


class FalhaDeTransporte(Exception):
    """A conversa com a leitura quebrou depois de enviar: corte, prazo ou status fora do contrato."""


class RespostaInvalida(Exception):
    """Resposta da leitura acima do teto, que não é JSON, ou 400 na conferência do documento; e 422
    da caixa sem um dos oito motivos dela."""


class ErroDoModulo(Exception):
    """Falha do próprio módulo, não do serviço: `motivo` em conexao_local (OSError ao criar o
    soquete ou conectar que não é de rede, como falta de descritores) ou pedido_invalido (o
    http.client recusou o pedido montado). `numero_do_erro` é o errno, quando houver. Nunca
    leva o valor de cabeçalho nem a exceção de origem."""

    def __init__(self, motivo: str, numero_do_erro: int | None = None):
        super().__init__(motivo if numero_do_erro is None else f"{motivo}: errno {numero_do_erro}")
        self.motivo = motivo
        self.numero_do_erro = numero_do_erro


# Falhas internas, sem conteúdo, sempre levantadas fora de blocos except.

class _Grande(Exception):
    pass


class _Corte(Exception):
    pass


class _NaoJson(Exception):
    pass


@dataclass
class RespostaDaCaixa:
    total_paginas: int
    versao_caixa: str
    quadros_sha256: str
    fluxo: BinaryIO

    @property
    def verificado(self) -> bool:
        """O `verificado` do fluxo: o fluxo terminou e o SHA-256 de tudo bateu com X-Quadros-Sha256."""
        return getattr(self.fluxo, "verificado", False) is True


# Conferências da configuração.

def _casa(formato: re.Pattern, texto: object) -> bool:
    return type(texto) is str and formato.fullmatch(texto) is not None


def _endereco(endereco: object, erro: str) -> tuple[str, int]:
    """Só (IPv4 numérico na forma canônica, porta de 1 a 65535): sem nome de máquina para resolver."""
    if type(endereco) is tuple and len(endereco) == 2:
        host, porta = endereco
        ip: ipaddress.IPv4Address | None = None
        if _casa(_IPV4, host):
            try:
                ip = ipaddress.IPv4Address(host)
            except ValueError:
                ip = None
        if ip is not None and str(ip) == host and type(porta) is int and 1 <= porta <= 65535:
            return host, porta
    raise ConfiguracaoInvalida(erro)


def _autorizacao(codigo: object, erro: str) -> str:
    """O valor do cabeçalho Authorization. Código fora do formato é recusado sem aparecer na mensagem."""
    if not (type(codigo) is str and codigo_valido(codigo)):
        raise ConfiguracaoInvalida(erro)
    return "Bearer " + codigo


# Conexão e pedido.

def _limitar_espera_do_syn(sock: socket.socket, ms: int) -> None:
    if not _NO_WINDOWS:
        return
    try:
        sock.setsockopt(socket.IPPROTO_TCP, _TCP_MAXRTMS, ms)
    except OSError:
        pass  # Windows antigo sem a opção: a recusa só demora mais


class _Soquete(socket.socket):
    """Soquete TCP com dois prazos: um por operação e um total para a chamada inteira.

    O total é um saldo, no relógio monotônico, gasto só enquanto o cliente espera o serviço
    (connect, send, sendall, recv e recv_into, que é por onde o http.client lê a linha de
    status, os cabeçalhos e o corpo). Cada operação espera no máximo o menor entre o prazo por
    operação e o saldo; saldo zerado, TimeoutError sem nem tentar. Quem goteja um byte por vez
    gasta o saldo a cada byte esperado. O tempo de quem consome os dados entre uma operação e
    outra não gasta o saldo: os bytes já estão no soquete e a operação volta na hora.
    """

    def __init__(self, por_operacao_s: float, total_s: float):
        super().__init__(socket.AF_INET, socket.SOCK_STREAM)
        self.por_operacao_s = por_operacao_s
        self._saldo_s = total_s

    def _esperar(self, operacao: Callable, *argumentos: object) -> object:
        if self._saldo_s <= 0:
            raise TimeoutError("prazo total esgotado")
        self.settimeout(min(self.por_operacao_s, self._saldo_s))
        inicio = time.monotonic()
        try:
            return operacao(*argumentos)
        finally:
            self._saldo_s -= time.monotonic() - inicio

    def connect(self, endereco) -> None:
        self._esperar(super().connect, endereco)

    def send(self, dados, flags: int = 0) -> int:
        return self._esperar(super().send, dados, flags)  # type: ignore[return-value]

    def sendall(self, dados, flags: int = 0) -> None:
        self._esperar(super().sendall, dados, flags)

    def recv(self, tamanho: int, flags: int = 0) -> bytes:
        return self._esperar(super().recv, tamanho, flags)  # type: ignore[return-value]

    def recv_into(self, destino, tamanho: int = 0, flags: int = 0) -> int:
        return self._esperar(super().recv_into, destino, tamanho, flags)  # type: ignore[return-value]


class _Conexao(http.client.HTTPConnection):
    """Conexão direta ao IPv4 configurado: 5 s para conectar, depois o prazo por operação, e o total."""

    def __init__(self, endereco: tuple[str, int], por_operacao_s: float, total_s: float):
        super().__init__(endereco[0], endereco[1], timeout=PRAZO_CONEXAO_S)
        self._por_operacao_s = por_operacao_s
        self._total_s = total_s
        self.resposta: http.client.HTTPResponse | None = None

    def close(self) -> None:
        """Fecha também a resposta: com Connection: close, o getresponse passa o soquete para ela,
        e o close do http.client sozinho deixaria o soquete aberto até o coletor de lixo."""
        resposta, self.resposta = self.resposta, None
        if resposta is not None:
            try:
                resposta.close()
            except _ERROS_DE_TRANSPORTE:
                pass
        super().close()

    def connect(self) -> None:
        sock = _Soquete(PRAZO_CONEXAO_S, self._total_s)
        try:
            _limitar_espera_do_syn(sock, _ESPERA_DO_SYN_MS)
            sock.connect((self.host, self.port))
            _limitar_espera_do_syn(sock, 0)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.por_operacao_s = self._por_operacao_s
        except BaseException:
            sock.close()
            raise
        self.sock = sock


def _conectar(endereco: tuple[str, int], por_operacao_s: float, total_s: float) -> _Conexao | None:
    """A conexão aberta, ou None se o serviço não atende (recusa, prazo, rede fora de alcance).

    OSError que não é de rede (sem descritor, sem memória, endereço local, permissão) é do
    próprio módulo: ErroDoModulo("conexao_local", errno), levantado fora do except.
    """
    conexao = _Conexao(endereco, por_operacao_s, total_s)
    desligado = False
    local: int | None = None
    try:
        conexao.connect()
    except OSError as erro:
        if _e_de_rede(erro):
            desligado = True
        else:
            local = erro.errno if isinstance(erro.errno, int) else -1
    if desligado or local is not None:
        conexao.close()
    if local is not None:
        raise ErroDoModulo("conexao_local", local)
    return None if desligado else conexao


def _enviar(conexao: _Conexao, metodo: str, caminho: str, cabecalhos: list[tuple[str, str]],
            corpo: bytes | None) -> http.client.HTTPResponse | None:
    """Manda o pedido e lê a linha de status e os cabeçalhos. None: caiu antes da linha de status.

    Se o http.client recusa o pedido montado (método, caminho ou cabeçalho), é erro do módulo:
    ErroDoModulo("pedido_invalido"), fora do except, porque a mensagem do ValueError do
    putheader repete o valor do cabeçalho, que pode ser o código de acesso.
    """
    invalido = False
    try:
        conexao.putrequest(metodo, caminho, skip_accept_encoding=True)
        for nome, valor in cabecalhos:
            conexao.putheader(nome, valor)
    except (ValueError, http.client.HTTPException):
        invalido = True
    if invalido:
        raise ErroDoModulo("pedido_invalido")
    try:
        conexao.endheaders(corpo)
    except OSError:
        # O serviço pode ter respondido sem ler o corpo (401, 503) e fechado no meio do envio:
        # a resposta pode já estar no soquete, então tenta lê-la mesmo assim.
        pass
    resposta: http.client.HTTPResponse | None = None
    try:
        resposta = conexao.getresponse()
    except _ERROS_DE_TRANSPORTE:
        resposta = None
    conexao.resposta = resposta  # fechada junto com a conexão
    return resposta


def _ler_limitado(resposta: http.client.HTTPResponse, limite: int, pedaco: int) -> bytes:
    """O corpo inteiro, se couber em `limite`. Declarado acima do limite: _Grande sem ler nada.

    Sem Content-Length (ou em pedaços), lê no máximo `limite` + 1 bytes. Corte, prazo ou menos
    bytes que o declarado: _Corte.
    """
    declarado = resposta.length  # None sem Content-Length ou em pedaços
    if declarado is not None and declarado > limite:
        raise _Grande()
    partes: list[bytes] = []
    total = 0
    cortou = False
    while True:
        try:
            parte = resposta.read(min(pedaco, limite + 1 - total))
        except _ERROS_DE_TRANSPORTE:
            cortou = True
            break
        if not parte:
            break
        total += len(parte)
        if total > limite:
            raise _Grande()
        partes.append(parte)
    if cortou or (declarado is not None and total != declarado):
        raise _Corte()
    return b"".join(partes)


def _sem_chave_repetida(pares: list[tuple[str, object]]) -> dict:
    objeto: dict = {}
    for chave, valor in pares:
        if chave in objeto:
            raise ValueError("chave repetida")
        objeto[chave] = valor
    return objeto


def _sem_constante(_nome: str) -> object:
    raise ValueError("NaN e infinito não são JSON")


def _numero_finito(texto: str) -> float:
    """parse_float do json: 1e999 e -1E400 viram infinito no float(), e infinito não é JSON."""
    valor = float(texto)
    if not math.isfinite(valor):
        raise ValueError("número fora do float")
    return valor


def _decodificar(dados: bytes) -> object:
    """JSON estrito: UTF-8 sem erro, sem BOM, sem NaN nem infinito (nem escrito, nem por estouro
    como 1e999), sem chave repetida. Senão _NaoJson."""
    texto: str | None = None
    try:
        texto = dados.decode("utf-8")
    except UnicodeDecodeError:
        texto = None
    if texto is None:
        raise _NaoJson()
    certo = True
    valor: object = None
    try:
        valor = json.loads(texto, object_pairs_hook=_sem_chave_repetida, parse_constant=_sem_constante,
                           parse_float=_numero_finito)
    except (ValueError, RecursionError):
        certo = False
    if not certo:
        raise _NaoJson()
    return valor


def _json_pequeno(resposta: http.client.HTTPResponse, limite: int = CORPO_DE_ERRO_MAX) -> object:
    """O JSON de um corpo curto, ou None se for grande, cortado ou não for JSON."""
    dado: object = None
    try:
        dado = _decodificar(_ler_limitado(resposta, limite, limite))
    except (_Grande, _Corte, _NaoJson):
        dado = None
    return dado


# Caixa.

class _FluxoDaCaixa:
    """O corpo da resposta 200 da caixa, em pedaços, nunca além do Content-Length.

    O SHA-256 é calculado sobre tudo o que passa; quando chega o último byte, é comparado com
    X-Quadros-Sha256 antes de o último pedaço ser entregue. Corte, prazo ou erro de transporte:
    RecusaDaCaixa("nao_abriu", "falha_de_transporte"). SHA-256 diferente:
    RecusaDaCaixa("nao_abriu", "quadros_nao_conferem"). A falha é permanente: toda leitura
    seguinte, mesmo depois de fechar, relança a mesma recusa (um objeto novo, com a mesma recusa
    e o mesmo motivo interno), e nunca devolve b"" como fim limpo. `verificado` só fica
    verdadeiro quando o fluxo terminou e o SHA-256 de tudo bateu. Fechado junto com o contexto
    de abrir.
    """

    def __init__(self, resposta: http.client.HTTPResponse, tamanho: int, sha_esperado: str, pedaco: int):
        self._resposta = resposta
        self._falta = tamanho
        self._esperado = sha_esperado
        self._sha = hashlib.sha256()
        self._pedaco = pedaco
        self._fechado = False
        self._falha: str | None = None  # o motivo interno da recusa, depois da primeira falha
        self._verificado = False

    @property
    def verificado(self) -> bool:
        """Verdadeiro só quando o último byte chegou e o SHA-256 de tudo bateu com X-Quadros-Sha256.

        Atesta os bytes, não o formato: o comandante precisa também do iterador de ler_quadros
        esgotado sem FormatoInvalido.
        """
        return self._verificado

    def readable(self) -> bool:
        return True

    def close(self) -> None:
        self._fechado = True

    @property
    def closed(self) -> bool:
        return self._fechado

    def read(self, n: int | None = -1) -> bytes:
        if self._falha is not None:
            raise RecusaDaCaixa("nao_abriu", self._falha)
        if self._fechado:
            raise ValueError("fluxo da caixa fechado")
        if n is not None and n >= 0:
            return self._ler(n)
        partes = []
        while True:
            parte = self._ler(self._pedaco)
            if not parte:
                return b"".join(partes)
            partes.append(parte)

    def _falhar(self, motivo_interno: str) -> RecusaDaCaixa:
        self._falha = motivo_interno
        return RecusaDaCaixa("nao_abriu", motivo_interno)

    def _ler(self, n: int) -> bytes:
        """Só chamado por read, que já relançou uma falha anterior."""
        if n == 0 or self._falta == 0:
            return b""
        quanto = min(n, self._falta)
        dados = b""
        cortou = False
        try:
            dados = self._resposta.read(quanto)
        except _ERROS_DE_TRANSPORTE:
            cortou = True
        # read(n) do http.client devolve b"" no fim da conexão, sem levantar, mesmo antes do Content-Length.
        if cortou or not dados or len(dados) > quanto:
            raise self._falhar("falha_de_transporte")
        self._sha.update(dados)
        self._falta -= len(dados)
        if self._falta == 0:
            if self._sha.hexdigest() != self._esperado:
                raise self._falhar("quadros_nao_conferem")
            self._verificado = True
        return dados


def _recusa_do_422(resposta: http.client.HTTPResponse) -> str | None:
    """A recusa de um 422 com JSON de até 4 KiB e um dos oito motivos da caixa; qualquer outra coisa, None."""
    dado = _json_pequeno(resposta)
    recusa = dado.get("recusa") if isinstance(dado, dict) else None
    return recusa if type(recusa) is str and recusa in RECUSAS_DA_CAIXA else None


class ClienteCaixa:
    """Cliente da caixa (porta 8090): POST /abrir, GET /saude, GET /versao."""

    def __init__(self, endereco: tuple[str, int], codigo: str, lim: Limites = LIMITES):
        self._endereco = _endereco(endereco, "endereco_da_caixa")
        self._autorizacao = _autorizacao(codigo, "codigo_da_caixa")
        self._lim = lim

    @contextlib.contextmanager
    def abrir(self, pdf: bytes, pedido: str, *,
              ao_conectar: Callable[[], None] | None = None) -> Iterator[RespostaDaCaixa]:
        """Manda o PDF e entrega a resposta 200 conferida; ao sair do contexto, fecha a conexão.

        `pedido` vai em X-Pedido (`^[A-Za-z0-9-]{1,64}$`). `ao_conectar`, se dado, é chamado uma
        vez logo que a caixa aceita a conexão, antes de mandar o pedido (o evento `abrindo`).
        """
        if type(pdf) is not bytes:
            raise TypeError("o pdf vai como bytes")
        if not _casa(_PEDIDO, pedido):
            raise ValueError("pedido fora do formato")
        # Dois prazos: caixa_prazo_s (420 s) limita cada espera no soquete, e CAIXA_PRAZO_TOTAL_S
        # (180 s) a chamada inteira. O total corta primeiro: os 420 s vinham da pior resposta com
        # espera na fila da caixa (360 s), que não acontece com o módulo como único cliente.
        conexao = _conectar(self._endereco, self._lim.caixa_prazo_s, limites.CAIXA_PRAZO_TOTAL_S)
        if conexao is None:
            raise CaixaIndisponivel("caixa_desligada")
        fluxo: _FluxoDaCaixa | None = None
        try:
            if ao_conectar is not None:
                ao_conectar()
            resposta = _enviar(conexao, "POST", "/abrir", [
                ("Authorization", self._autorizacao), ("Content-Type", "application/pdf"),
                ("Content-Length", str(len(pdf))), ("X-Pedido", pedido), ("Connection", "close"),
            ], pdf)
            if resposta is None:
                raise QuedaDaCaixa()
            r = self._interpretar(resposta)
            fluxo = r.fluxo  # type: ignore[assignment]
            yield r
        finally:
            if fluxo is not None:
                fluxo.close()
            conexao.close()

    def _interpretar(self, resposta: http.client.HTTPResponse) -> RespostaDaCaixa:
        status = resposta.status
        if status == 401:
            raise CaixaIndisponivel("codigo_recusado_pela_caixa")
        if status == 503:
            raise CaixaIndisponivel("caixa_cheia")
        if status == 422:
            recusa = _recusa_do_422(resposta)
            if recusa is None:
                raise RespostaInvalida()
            raise RecusaDaCaixa(recusa)
        if status != 200:
            raise QuedaDaCaixa(status)
        return self._resposta_200(resposta)

    def _resposta_200(self, resposta: http.client.HTTPResponse) -> RespostaDaCaixa:
        """Confere os cabeçalhos antes de ler qualquer byte do corpo.

        getheader junta cabeçalhos repetidos com ", ", e assim um repetido nunca passa no formato.
        """
        cabecalho = resposta.getheader
        if cabecalho("X-Isolamento") != ISOLAMENTO:
            raise RecusaDaCaixa("nao_abriu", "isolamento_inesperado")
        total = cabecalho("X-Total-Paginas")
        if not _casa(_TOTAL, total):
            raise RecusaDaCaixa("nao_abriu", "cabecalho_da_caixa_invalido")
        if int(total) > pontos.PAGINAS_MAXIMAS:  # type: ignore[arg-type]
            raise RecusaDaCaixa("paginas_demais")
        versao = cabecalho("X-Versao-Caixa")
        sha = cabecalho("X-Quadros-Sha256")
        tamanho = cabecalho("Content-Length")
        if (not _casa(_VERSAO_DA_CAIXA, versao) or not _casa(_SHA256, sha) or not _casa(_TAMANHO, tamanho)
                or cabecalho("Transfer-Encoding") is not None
                or int(tamanho) > self._lim.caixa_resposta_max_bytes):  # type: ignore[arg-type]
            raise RecusaDaCaixa("nao_abriu", "cabecalho_da_caixa_invalido")
        fluxo = _FluxoDaCaixa(resposta, int(tamanho), sha, self._lim.pedaco_bytes)  # type: ignore[arg-type]
        return RespostaDaCaixa(int(total), versao, sha, fluxo)  # type: ignore[arg-type]

    def saude(self) -> bool:
        """GET /saude, sem código: True só com 200."""
        conexao = _conectar(self._endereco, PRAZO_CONEXAO_S, PRAZO_CONSULTA_S)
        if conexao is None:
            return False
        try:
            resposta = _enviar(conexao, "GET", "/saude", [("Connection", "close")], None)
            return resposta is not None and resposta.status == 200
        finally:
            conexao.close()

    def versao(self) -> dict | None:
        """GET /versao, com código: o objeto, se for JSON de até 64 KiB com `versao` de 16 hexadecimais."""
        conexao = _conectar(self._endereco, PRAZO_CONEXAO_S, PRAZO_CONSULTA_S)
        if conexao is None:
            return None
        try:
            resposta = _enviar(conexao, "GET", "/versao",
                               [("Authorization", self._autorizacao), ("Connection", "close")], None)
            if resposta is None or resposta.status != 200:
                return None
            dado = _json_pequeno(resposta, VERSAO_DA_CAIXA_MAX)
        finally:
            conexao.close()
        if isinstance(dado, dict) and _casa(_VERSAO_DA_CAIXA, dado.get("versao")):
            return dado
        return None


# Leitura.

def _e_um_quadro(quadro: object) -> bool:
    """Exatamente um quadro de "pontos crus v1": cabeçalho válido e corpo do tamanho que ele diz."""
    if type(quadro) is not bytes:
        return False
    cab: pontos.Cabecalho | None = None
    try:
        cab = pontos.ler_cabecalho(quadro)
    except pontos.FormatoInvalido:
        cab = None
    return cab is not None and len(quadro) == pontos.TAMANHO_CABECALHO + pontos.tamanho_do_corpo(cab)


def _indisponivel(resposta: http.client.HTTPResponse) -> Exception:
    """A exceção de um 503: fila_cheia é LeituraOcupada; qualquer outro, modelo_fora_do_ar."""
    dado = _json_pequeno(resposta)
    if isinstance(dado, dict) and dado.get("erro") == "fila_cheia":
        return LeituraOcupada()
    return LeituraIndisponivel("modelo_fora_do_ar")


class ClienteLeitura:
    """Cliente da leitura (porta 8100): /ler-pagina, /conferir-documento, /catalogo, /versao, /saude."""

    def __init__(self, endereco: tuple[str, int], codigo: str, lim: Limites = LIMITES):
        self._endereco = _endereco(endereco, "endereco_da_leitura")
        self._autorizacao = _autorizacao(codigo, "codigo_da_leitura")
        self._lim = lim

    def ler_pagina(self, quadro: bytes) -> object:
        """POST /ler-pagina com exatamente um quadro. Devolve o JSON decodificado, sem conferir o esquema."""
        if not _e_um_quadro(quadro):
            raise QuadroRecusado()
        return self._chamar("POST", "/ler-pagina", quadro, "application/octet-stream", QuadroRecusado)

    def conferir_documento(self, cabecalhos: list[dict]) -> object:
        """POST /conferir-documento com {"cabecalhos": [...]}. Um 400 aqui é RespostaInvalida."""
        corpo = json.dumps({"cabecalhos": cabecalhos}, ensure_ascii=True, allow_nan=False,
                           separators=(",", ":")).encode("ascii")
        return self._chamar("POST", "/conferir-documento", corpo, "application/json", RespostaInvalida)

    def catalogo(self) -> object:
        return self._chamar("GET", "/catalogo")

    def versao(self) -> object:
        return self._chamar("GET", "/versao")

    def saude(self) -> tuple[bool, bool]:
        """GET /saude, sem código: (responde, modelo pronto).

        Responde: 200 ou 503 com um objeto JSON em que leitura é "pronta". Modelo pronto: além
        disso, 200 com modelo "pronto". Qualquer outra coisa é (False, False).
        """
        conexao = _conectar(self._endereco, PRAZO_CONEXAO_S, PRAZO_CONSULTA_S)
        if conexao is None:
            return (False, False)
        try:
            resposta = _enviar(conexao, "GET", "/saude", [("Connection", "close")], None)
            if resposta is None or resposta.status not in (200, 503):
                return (False, False)
            status = resposta.status
            dado = _json_pequeno(resposta)
        finally:
            conexao.close()
        if not (isinstance(dado, dict) and dado.get("leitura") == "pronta"):
            return (False, False)
        return (True, status == 200 and dado.get("modelo") == "pronto")

    def _chamar(self, metodo: str, caminho: str, corpo: bytes | None = None, tipo: str | None = None,
                no_400: type[Exception] = RespostaInvalida) -> object:
        """Uma chamada com código. Conexão recusada: leitura_desligada; 401: codigo_recusado_pela_leitura;
        400: `no_400`; 503: _indisponivel; corte, prazo ou outro status depois de enviar: FalhaDeTransporte.
        O prazo da página (leitura_prazo_s) vale por operação e como total da chamada.
        """
        conexao = _conectar(self._endereco, self._lim.leitura_prazo_s, self._lim.leitura_prazo_s)
        if conexao is None:
            raise LeituraIndisponivel("leitura_desligada")
        try:
            cabecalhos = [("Authorization", self._autorizacao)]
            if corpo is not None:
                cabecalhos += [("Content-Type", tipo or ""), ("Content-Length", str(len(corpo)))]
            cabecalhos.append(("Connection", "close"))
            resposta = _enviar(conexao, metodo, caminho, cabecalhos, corpo)
            if resposta is None:
                raise FalhaDeTransporte()
            status = resposta.status
            if status == 401:
                raise LeituraIndisponivel("codigo_recusado_pela_leitura")
            if status == 400:
                raise no_400()
            if status == 503:
                raise _indisponivel(resposta)
            if status != 200:
                raise FalhaDeTransporte()
            return self._json(resposta)
        finally:
            conexao.close()

    def _json(self, resposta: http.client.HTTPResponse) -> object:
        falha: type[Exception] | None = None
        dados = b""
        try:
            dados = _ler_limitado(resposta, self._lim.leitura_resposta_max_bytes, self._lim.pedaco_bytes)
        except _Grande:
            falha = RespostaInvalida
        except _Corte:
            falha = FalhaDeTransporte
        if falha is not None:
            raise falha()
        certo = True
        valor: object = None
        try:
            valor = _decodificar(dados)
        except _NaoJson:
            certo = False
        if not certo:
            raise RespostaInvalida()
        return valor
