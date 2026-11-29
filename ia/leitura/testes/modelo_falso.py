"""Modelo falso: um servidor HTTP local que imita o vLLM, para os testes sem placa.

Fala o mesmo protocolo que `ia/leitura/modelo.py` usa com o vLLM:
`POST /v1/chat/completions` com a resposta em fluxo (linhas `data:`), `GET /health`
e `GET /version`. Escuta só em 127.0.0.1, numa porta livre escolhida pelo sistema.
Todo conteúdo que devolve vem da função `responder` do teste e é fictício.

Uso:
    with ModeloFalso(lambda corpo: '{"itens": []}') as falso:
        chamar(falso.url, corpo, 5.0)
        falso.pedidos  # os corpos recebidos, já como dict
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, List, Optional, Union

TOKENS_ENTRADA = 2429
VERSAO = "0.34.0-falso"
# Teto de segurança para `liberar`: um teste quebrado que nunca liga o evento não trava
# a linha do servidor para sempre.
ESPERA_MAXIMA_S = 60.0


class ModeloFalso:
    """Gerenciador de contexto que sobe o servidor falso e o derruba na saída.

    `responder(corpo)` devolve o conteúdo da resposta (texto, mandado em três pedaços,
    mais um pedaço de `usage` e `data: [DONE]`) ou um código HTTP de erro (int).
    `liberar`, se dado, segura cada chamada antes de qualquer resposta até ser ligado.
    `atraso_s` é a espera entre os cabeçalhos e o primeiro pedaço do fluxo.
    """

    def __init__(
        self,
        responder: Callable[[dict], Union[str, int]],
        pronto: bool = True,
        liberar: Optional[threading.Event] = None,
        atraso_s: float = 0.0,
    ) -> None:
        self.responder = responder
        self.pronto = pronto
        self.liberar = liberar
        self.atraso_s = atraso_s
        self.pedidos: List[dict] = []
        self.em_curso = 0
        self.maximo_simultaneo = 0
        self.url = ""
        self._trava = threading.Lock()
        self._servidor: Optional[_Servidor] = None
        self._linha: Optional[threading.Thread] = None

    def __enter__(self) -> "ModeloFalso":
        falso = self

        class Manipulador(_Manipulador):
            modelo = falso

        self._servidor = _Servidor(("127.0.0.1", 0), Manipulador)
        self.url = "http://127.0.0.1:%d" % self._servidor.server_address[1]
        self._linha = threading.Thread(
            target=self._servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._linha.start()
        return self

    def __exit__(self, *excecao) -> bool:
        if self._servidor is not None:
            self._servidor.shutdown()
            self._servidor.server_close()
        if self._linha is not None:
            self._linha.join(timeout=5)
        return False

    def _entrou(self, corpo: dict) -> None:
        with self._trava:
            self.pedidos.append(corpo)
            self.em_curso += 1
            self.maximo_simultaneo = max(self.maximo_simultaneo, self.em_curso)

    def _saiu(self) -> None:
        with self._trava:
            self.em_curso -= 1


class _Servidor(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        # Cliente que desiste no meio (prazo esgotado) não é erro do falso.
        pass


class _Manipulador(BaseHTTPRequestHandler):
    modelo: ModeloFalso
    protocol_version = "HTTP/1.0"

    def log_message(self, formato, *args) -> None:
        pass

    def do_GET(self) -> None:
        if self.path == "/health":
            self._enviar(200 if self.modelo.pronto else 503, b"", "application/json")
        elif self.path == "/version":
            self._json(200, {"version": VERSAO})
        else:
            self._json(404, {"erro": "rota_desconhecida"})

    def do_POST(self) -> None:
        if self.path != "/v1/chat/completions":
            self._json(404, {"erro": "rota_desconhecida"})
            return
        tamanho = int(self.headers.get("Content-Length") or 0)
        try:
            corpo = json.loads(self.rfile.read(tamanho).decode("utf-8"))
        except ValueError:
            self._json(400, {"erro": "corpo_nao_e_json"})
            return
        falso = self.modelo
        falso._entrou(corpo)
        try:
            if falso.liberar is not None:
                falso.liberar.wait(ESPERA_MAXIMA_S)
            resposta = falso.responder(corpo)
            if isinstance(resposta, int) and not isinstance(resposta, bool):
                self._json(resposta, {"object": "error", "message": "erro fictício do modelo falso", "code": resposta})
            else:
                self._fluxo(str(resposta), corpo)
        except OSError:
            # O cliente fechou a conexão antes do fim (por exemplo, prazo esgotado).
            pass
        finally:
            falso._saiu()

    def _fluxo(self, conteudo: str, corpo: dict) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.end_headers()
        self.wfile.flush()
        if self.modelo.atraso_s:
            time.sleep(self.modelo.atraso_s)
        modelo = corpo.get("model") if isinstance(corpo, dict) else None
        terco = len(conteudo) // 3
        pedacos = [conteudo[:terco], conteudo[terco:2 * terco], conteudo[2 * terco:]]
        for i, pedaco in enumerate(pedacos):
            self._evento({
                "id": "chatcmpl-falso", "object": "chat.completion.chunk", "created": 0, "model": modelo,
                "choices": [{"index": 0, "delta": {"content": pedaco},
                             "finish_reason": "stop" if i == len(pedacos) - 1 else None}],
            })
        saida = len(conteudo)
        self._evento({
            "id": "chatcmpl-falso", "object": "chat.completion.chunk", "created": 0, "model": modelo,
            "choices": [],
            "usage": {"prompt_tokens": TOKENS_ENTRADA, "completion_tokens": saida,
                      "total_tokens": TOKENS_ENTRADA + saida},
        })
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    def _evento(self, dado: dict) -> None:
        self.wfile.write(b"data: " + json.dumps(dado, ensure_ascii=False).encode("utf-8") + b"\n\n")
        self.wfile.flush()

    def _json(self, codigo: int, dado: dict) -> None:
        self._enviar(codigo, json.dumps(dado, ensure_ascii=False).encode("utf-8"), "application/json")

    def _enviar(self, codigo: int, corpo: bytes, tipo: str) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)
        self.wfile.flush()
