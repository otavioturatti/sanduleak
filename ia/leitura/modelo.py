"""O modelo: monta o pedido na versão 3 e chama o vLLM local.

O corpo da chamada e a leitura do fluxo são os mesmos de `chamar_vllm` em
`poc/testes/maquina/ler_laudos.py`, o programa das rodadas registradas, para que os
números daquelas rodadas continuem valendo para o serviço. Mesmo pedido, mesmos
parâmetros, mesmos bytes no corpo; a leitura junta `delta.content`, conta o
raciocínio (`reasoning_content` ou `reasoning`) sem pô-lo no texto e pega `usage`.

Diferenças em relação ao `chamar_vllm`, todas fora do corpo e do texto lido:
- o pedido é conferido pela impressão digital registrada na importação e a cada corpo
  montado; alterado, o módulo não sobe e nenhum corpo sai;
- o prazo é o do serviço e vale para a chamada inteira: uma guarda desliga o soquete
  em `inicio + prazo_s`, esteja a chamada mandando, esperando os cabeçalhos ou lendo;
- os tempos são medidos com relógio monotônico e devolvidos em segundos;
- só `http://127.0.0.1:<porta>`, com um abridor que só fala HTTP: sem proxy do
  ambiente, sem redirecionamento, sem file, ftp, data nem https;
- fluxo fora do protocolo ou sem `data: [DONE]` vira `FalhaDoModelo`, nunca uma
  exceção solta.

Só biblioteca padrão. O cliente HTTP é o `urllib`; `http.client` entra só para a
guarda receber o soquete da conexão que o próprio `urllib` abre, e `socket` só para
desligá-lo. Nenhuma outra conexão é iniciada.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple, Optional

# Cópia exata de PEDIDO_V3 de poc/testes/maquina/ler_laudos.py (21/11/2026).
PEDIDO = (
    "A imagem é uma página de um laudo de exames laboratoriais em português. "
    "Extraia todas as linhas de resultado que aparecem na página. "
    "Responda somente com JSON neste formato: "
    '{"laboratorio": texto ou null, "paciente": texto ou null, "data_coleta": "AAAA-MM-DD" ou null, '
    '"data_liberacao": "AAAA-MM-DD" ou null, '
    '"itens": [{"exame": nome como impresso, "valor": valor como impresso, '
    '"unidade": unidade como impressa ou null, "referencia": faixa de referência como impressa ou null}]}. '
    "As datas do laudo estão impressas como dia/mês/ano: ao converter, o primeiro número é o dia e o segundo é o mês. "
    "data_coleta é só a data impressa como data da coleta. data_liberacao é a data de liberação ou de emissão do laudo. "
    "Se a página não imprimir a data da coleta, devolva null em data_coleta: não ponha no lugar a data de liberação, "
    "a de nascimento nem nenhuma outra. "
    "Copie os textos exatamente como estão impressos. Não invente nada, não interprete e não comente os resultados. "
    "Se a página não tiver resultados, devolva a lista de itens vazia."
)
VERSAO_PEDIDO = "3"
# Impressão digital registrada na rodada R-20261121-340. Nunca calculada a partir de PEDIDO.
SHA256_PEDIDO = "03957624c87f14ecdcef8ccabfa366ede75fae75ca7eadad38e29346ffdecdf7"
TEMPERATURA = 0
LIMITE_SAIDA = 6000

HOST_DO_MODELO = "127.0.0.1"
CAMINHO_CHAMADA = "/v1/chat/completions"
PRAZO_CONSULTA_S = 3.0
_TETO_CONSULTA_BYTES = 65536


class PedidoAlterado(Exception):
    """O texto de PEDIDO não tem a impressão digital registrada: o serviço não sobe."""


def conferir_pedido() -> None:
    """Recalcula o SHA-256 de PEDIDO e recusa se não for o registrado."""
    calculado = hashlib.sha256(PEDIDO.encode("utf-8")).hexdigest()
    if calculado != SHA256_PEDIDO:
        raise PedidoAlterado("pedido ao modelo alterado: sha256 %s, registrado %s" % (calculado, SHA256_PEDIDO))


conferir_pedido()


class Resposta(NamedTuple):
    texto: str
    tokens_entrada: Optional[int]
    tokens_saida: Optional[int]
    primeiro_token_s: float
    total_s: float
    raciocinio_caracteres: int


class ModeloForaDoAr(Exception):
    """Não houve resposta: conexão recusada ou outro erro de rede antes de qualquer resposta."""


class FalhaDoModelo(Exception):
    """O servidor respondeu, mas a resposta não serve.

    `categoria`: `tempo_esgotado`, `http_<código>` ou `resposta_interrompida`.
    """

    def __init__(self, categoria: str) -> None:
        super().__init__(categoria)
        self.categoria = categoria


class EnderecoInvalido(ValueError):
    """O endereço do modelo não é `http://127.0.0.1:<porta>`."""


def _url(url_base: str, caminho: str) -> str:
    """Só `http://127.0.0.1:<porta>` (com ou sem barra no fim). A URL é remontada das partes."""
    recusa = EnderecoInvalido("o endereço do modelo tem de ser http://%s:<porta>" % HOST_DO_MODELO)
    if not isinstance(url_base, str):
        raise recusa
    try:
        partes = urllib.parse.urlsplit(url_base)
        porta = partes.port
    except ValueError:
        raise recusa from None
    if (partes.scheme != "http" or porta is None or not 1 <= porta <= 65535
            or partes.netloc != "%s:%d" % (HOST_DO_MODELO, porta)
            or partes.path not in ("", "/") or partes.query or partes.fragment):
        raise recusa
    return "http://%s:%d%s" % (HOST_DO_MODELO, porta, caminho)


# Como acordar uma leitura já bloqueada depende do sistema:
# - Linux (onde o serviço roda): `shutdown` acorda o poll, e a leitura volta com fim de
#   fluxo. A guarda desliga uma cópia própria do soquete (`dup`, mesma conexão) e fecha só
#   essa cópia. O descritor do leitor nunca é fechado por outra linha, porque fechá-lo no
#   meio da leitura arriscaria o número ser reaproveitado por outra conexão.
# - Windows: `shutdown` não acorda o select de uma leitura já bloqueada. Só fechar de
#   verdade acorda, então a guarda fecha o soquete do urllib.
_FECHAR_DE_VERDADE = sys.platform == "win32"


def _desligar(alvo, fechar: bool) -> None:
    try:
        alvo.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    if fechar and alvo.fileno() != -1:
        try:
            socket.close(alvo.detach())
        except OSError:
            pass


class _Guarda:
    """Temporizador que corta a conexão da chamada em `inicio + prazo_s`.

    O `timeout` do soquete vale para cada leitura, e um servidor que goteja um byte por
    vez nunca o estoura. A guarda corta a conexão no prazo, esteja ela onde estiver,
    inclusive numa leitura já bloqueada à espera de um byte que não vem.
    `cortou` só fica verdadeiro quando a guarda cortou um soquete: se o prazo acaba
    durante a conexão e ela é recusada, o erro continua sendo de modelo fora do ar.
    Quem usa a guarda a encerra antes de fechar a resposta, para ela nunca mexer num
    soquete que outro está fechando.
    """

    def __init__(self, prazo_s: float) -> None:
        self._trava = threading.Lock()
        # Pares (alvo, da_guarda): no Linux, o alvo é uma cópia que a guarda fecha no fim.
        self._vigiados: list = []
        self._encerrada = False
        self._disparou = False
        self.cortou = False
        self._temporizador = threading.Timer(max(prazo_s, 0.0), self._disparar)
        self._temporizador.daemon = True
        self._temporizador.start()

    def vigiar(self, soquete) -> None:
        with self._trava:
            if self._encerrada:
                return
            alvo, da_guarda = soquete, False
            if not _FECHAR_DE_VERDADE:
                try:
                    alvo, da_guarda = soquete.dup(), True
                except OSError:
                    pass
            self._vigiados.append((alvo, da_guarda))
            if self._disparou:
                self._cortar()

    def _disparar(self) -> None:
        with self._trava:
            if self._encerrada:
                return
            self._disparou = True
            self._cortar()

    def _cortar(self) -> None:
        for alvo, da_guarda in self._vigiados:
            self.cortou = True
            _desligar(alvo, fechar=_FECHAR_DE_VERDADE and not da_guarda)

    def encerrar(self) -> None:
        self._temporizador.cancel()
        with self._trava:
            self._encerrada = True
            for alvo, da_guarda in self._vigiados:
                if da_guarda:
                    alvo.close()
            self._vigiados.clear()


class _ConexaoVigiada(http.client.HTTPConnection):
    """A mesma conexão HTTP do urllib, que entrega o soquete à guarda assim que conecta."""

    def __init__(self, *args, guarda: _Guarda, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._guarda = guarda

    def connect(self) -> None:
        super().connect()
        self._guarda.vigiar(self.sock)


class _HTTPVigiado(urllib.request.HTTPHandler):
    def __init__(self, guarda: _Guarda) -> None:
        super().__init__()
        self._guarda = guarda

    def http_open(self, req):
        return self.do_open(_ConexaoVigiada, req, guarda=self._guarda)


def _abridor(guarda: _Guarda) -> urllib.request.OpenerDirector:
    """Abridor só com HTTP: sem proxy, sem redirecionamento (o 3xx vira HTTPError), sem
    file, ftp, data nem https (qualquer outro esquema vira URLError)."""
    abridor = urllib.request.OpenerDirector()
    for manipulador in (_HTTPVigiado(guarda), urllib.request.HTTPDefaultErrorHandler(),
                        urllib.request.HTTPErrorProcessor(), urllib.request.UnknownHandler()):
        abridor.add_handler(manipulador)
    return abridor


def _abrir(pedido: urllib.request.Request, prazo_s: float, guarda: _Guarda):
    return _abridor(guarda).open(pedido, timeout=prazo_s)


def montar_corpo(nome_modelo: str, imagem_b64: str) -> dict:
    """O corpo de `chamar_vllm` em ler_laudos.py, com o pedido v3, temperatura 0 e limite 6000."""
    conferir_pedido()
    return {"model": nome_modelo, "stream": True, "stream_options": {"include_usage": True},
            "temperature": TEMPERATURA, "max_tokens": LIMITE_SAIDA,
            "response_format": {"type": "json_object"},
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + imagem_b64}},
                {"type": "text", "text": PEDIDO}]}]}


def _inteiro(valor) -> Optional[int]:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) else None


def _interrompida() -> FalhaDoModelo:
    return FalhaDoModelo("resposta_interrompida")


def chamar(url_base: str, corpo: dict, prazo_s: float) -> Resposta:
    """Manda `corpo` ao vLLM em `url_base` e lê o fluxo como `chamar_vllm`.

    `ModeloForaDoAr` quando não há resposta nenhuma; `FalhaDoModelo` quando há, mas
    não serve (HTTP de erro, prazo esgotado, fluxo fora do protocolo ou cortado).
    `EnderecoInvalido` antes de qualquer conexão se o endereço não for o permitido.
    """
    url = _url(url_base, CAMINHO_CHAMADA)
    pedido = urllib.request.Request(url, data=json.dumps(corpo).encode("utf-8"),
                                    headers={"Content-Type": "application/json"})
    inicio = time.monotonic()
    guarda = _Guarda(prazo_s)
    try:
        return _ler_resposta(pedido, prazo_s, inicio, guarda)
    except (ModeloForaDoAr, FalhaDoModelo):
        if guarda.cortou:
            raise FalhaDoModelo("tempo_esgotado") from None
        raise
    finally:
        guarda.encerrar()


def _ler_resposta(pedido: urllib.request.Request, prazo_s: float, inicio: float, guarda: _Guarda) -> Resposta:
    try:
        resposta = _abrir(pedido, prazo_s, guarda)
    except urllib.error.HTTPError as erro:
        guarda.encerrar()  # solta o soquete antes de fechá-lo
        erro.close()
        raise FalhaDoModelo("http_%d" % erro.code) from None
    except urllib.error.URLError as erro:
        raise ModeloForaDoAr(type(erro.reason).__name__) from None
    except TimeoutError:
        raise FalhaDoModelo("tempo_esgotado") from None
    except OSError as erro:
        raise ModeloForaDoAr(type(erro).__name__) from None
    except Exception:
        # Resposta que nem chega a ser HTTP (linha de estado ou cabeçalho estragado).
        raise _interrompida() from None

    with resposta:
        try:
            primeiro, texto, raciocinio, uso, terminou = _ler_fluxo(resposta, prazo_s, inicio)
        finally:
            guarda.encerrar()  # solta o soquete antes que a saída do with feche a resposta
    if not terminou:
        raise _interrompida()
    fim = time.monotonic()
    primeiro = primeiro or fim
    return Resposta(
        texto="".join(texto),
        tokens_entrada=_inteiro(uso.get("prompt_tokens")),
        tokens_saida=_inteiro(uso.get("completion_tokens")),
        primeiro_token_s=primeiro - inicio,
        total_s=fim - inicio,
        raciocinio_caracteres=raciocinio,
    )


def _ler_fluxo(resposta, prazo_s: float, inicio: float):
    """O laço de `chamar_vllm`: (primeiro, texto, raciocinio, uso, terminou)."""
    primeiro: Optional[float] = None
    texto = []
    raciocinio = 0
    uso: dict = {}
    terminou = False
    linhas = iter(resposta)
    while True:
        if time.monotonic() - inicio > prazo_s:
            raise FalhaDoModelo("tempo_esgotado")
        try:
            bruto = next(linhas)
        except StopIteration:
            break
        except TimeoutError:
            raise FalhaDoModelo("tempo_esgotado") from None
        except Exception:
            raise _interrompida() from None
        linha = bruto.decode("utf-8", "replace").strip()
        if not linha.startswith("data:"):
            continue
        dado = linha[5:].strip()
        if dado == "[DONE]":
            terminou = True
            break
        try:
            parte = json.loads(dado)
        except ValueError:
            raise _interrompida() from None
        if not isinstance(parte, dict):
            raise _interrompida()
        if parte.get("usage"):
            if not isinstance(parte["usage"], dict):
                raise _interrompida()
            uso = parte["usage"]
        escolhas = parte.get("choices") or []
        if not isinstance(escolhas, list):
            raise _interrompida()
        for escolha in escolhas:
            if not isinstance(escolha, dict):
                raise _interrompida()
            delta = escolha.get("delta") or {}
            if not isinstance(delta, dict):
                raise _interrompida()
            pensado = delta.get("reasoning_content") or delta.get("reasoning") or ""
            conteudo = delta.get("content")
            if not isinstance(pensado, str) or not (conteudo is None or isinstance(conteudo, str)):
                raise _interrompida()
            raciocinio += len(pensado)
            if (conteudo or pensado) and primeiro is None:
                primeiro = time.monotonic()
            if conteudo:
                texto.append(conteudo)
    return primeiro, texto, raciocinio, uso, terminou


def _consultar(url_base: str, caminho: str, prazo_s: float):
    """GET simples ao servidor do modelo: (código, corpo), ou None sem resposta útil no prazo."""
    url = _url(url_base, caminho)
    guarda = _Guarda(prazo_s)
    try:
        with _abrir(urllib.request.Request(url), prazo_s, guarda) as r:
            try:
                resultado = (r.status, r.read(_TETO_CONSULTA_BYTES))
            finally:
                guarda.encerrar()  # solta o soquete antes que a saída do with feche a resposta
    except urllib.error.HTTPError as erro:
        guarda.encerrar()  # solta o soquete antes de fechá-lo
        erro.close()
        resultado = (erro.code, b"")
    except Exception:
        resultado = None
    finally:
        guarda.encerrar()
    return None if guarda.cortou else resultado


def modelo_pronto(url_base: str, prazo_s: float = PRAZO_CONSULTA_S) -> bool:
    """True só se `GET /health` responde 200 dentro do prazo."""
    resultado = _consultar(url_base, "/health", prazo_s)
    return resultado is not None and resultado[0] == 200


def versao_do_servidor(url_base: str, prazo_s: float = PRAZO_CONSULTA_S) -> Optional[str]:
    """A versão que `GET /version` informa, ou None se não houver resposta útil no prazo."""
    resultado = _consultar(url_base, "/version", prazo_s)
    if resultado is None or resultado[0] != 200:
        return None
    try:
        dado = json.loads(resultado[1].decode("utf-8"))
    except ValueError:
        return None
    versao = dado.get("version") if isinstance(dado, dict) else None
    return versao if isinstance(versao, str) else None
