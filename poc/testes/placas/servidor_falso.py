"""Servidor falso do vLLM, para testar o leitor v4 e o programa de carga sem placa.

Imita só o que os testes usam:
- POST /v1/chat/completions em fluxo SSE no formato da OpenAI. Devolve um JSON válido
  com itens de exemplo, em pedaços. Espera --atraso-s por pedido: metade antes do
  primeiro pedaço (fila e entrada), metade espalhada entre os pedaços (saída).
  Confere que veio uma imagem PNG. Aceita priority e cache_salt e conta os pedidos com
  cada um. Como o vLLM, recusa priority diferente de zero se --politica não for priority
  (o vLLM recusa com erro 400).
- GET /metrics no formato Prometheus, com os nomes do vLLM 0.34.0
  (vllm:prefix_cache_queries_total, vllm:prefix_cache_hits_total, vllm:mm_cache_*),
  com as séries _created que o cliente Prometheus publica. Simula o reaproveitamento:
  conta acerto de prefixo quando o mesmo par (cache_salt, imagem) volta, e acerto de
  cache multimodal quando a mesma imagem volta, com ou sem salt.
- GET /health, GET /v1/models, GET /version.
- GET /estatisticas: o que foi recebido (pedidos, priority, cache_salt), em JSON.

Atende vários pedidos ao mesmo tempo (ThreadingHTTPServer). Só biblioteca padrão.

Exemplo:
    python servidor_falso.py --porta 8000 --atraso-s 1.5 --modelo Qwen/Qwen3-VL-8B-Instruct
"""
import argparse
import base64
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ASSINATURA_PNG = b"\x89PNG\r\n\x1a\n"
TOKENS_DE_ENTRADA_POR_PAGINA = 1800   # ordem de grandeza de uma página de laudo a 150 dpi
TOKENS_DE_PREFIXO_REAPROVEITAVEIS = 1792  # o que um acerto de prefixo pouparia (blocos de 16)

RESPOSTA_V1 = {
    "laboratorio": "Laboratório de Exemplo", "paciente": "Paciente Fictício", "data_coleta": "2026-11-20",
    "itens": [
        {"exame": "Hemoglobina", "valor": "13,5", "unidade": "g/dL", "referencia": "12,0 a 16,0"},
        {"exame": "Hematócrito", "valor": "40,1", "unidade": "%", "referencia": "36,0 a 46,0"},
        {"exame": "Leucócitos", "valor": "7.200", "unidade": "/mm³", "referencia": "4.000 a 11.000"},
        {"exame": "Plaquetas", "valor": "250.000", "unidade": "/mm³", "referencia": "150.000 a 450.000"},
        {"exame": "Glicose", "valor": "92", "unidade": "mg/dL", "referencia": "70 a 99"},
    ],
}


class Estado:
    def __init__(self):
        self.trava = threading.Lock()
        self.pedidos = 0
        self.em_voo = 0
        self.pico_em_voo = 0
        self.recusados = 0
        self.com_priority = {}      # valor -> quantidade
        self.sem_priority = 0
        self.com_cache_salt = 0
        self.sem_cache_salt = 0
        self.salts = set()
        self.salts_repetidos = 0
        self.prefixos_vistos = set()
        self.imagens_vistas = set()
        self.consultas_prefixo = 0
        self.acertos_prefixo = 0
        self.consultas_mm = 0
        self.acertos_mm = 0
        self.criado = time.time()

    def estatisticas(self):
        with self.trava:
            return {"pedidos": self.pedidos, "em_voo": self.em_voo, "pico_em_voo": self.pico_em_voo,
                    "recusados": self.recusados,
                    "com_priority": {str(k): v for k, v in sorted(self.com_priority.items())},
                    "sem_priority": self.sem_priority, "com_cache_salt": self.com_cache_salt,
                    "sem_cache_salt": self.sem_cache_salt, "salts_distintos": len(self.salts),
                    "salts_repetidos": self.salts_repetidos,
                    "prefix_cache": {"consultas": self.consultas_prefixo, "acertos": self.acertos_prefixo},
                    "mm_cache": {"consultas": self.consultas_mm, "acertos": self.acertos_mm}}


def metricas_prometheus(e, modelo):
    rot = 'engine="0",model_name="%s"' % modelo.replace('"', '\\"')
    linhas = []
    with e.trava:
        valores = (("vllm:prefix_cache_queries", "Prefix cache queries, in terms of number of queried tokens.", e.consultas_prefixo),
                   ("vllm:prefix_cache_hits", "Prefix cache hits, in terms of number of cached tokens.", e.acertos_prefixo),
                   ("vllm:mm_cache_queries", "Multi-modal cache queries, in terms of number of queried items.", e.consultas_mm),
                   ("vllm:mm_cache_hits", "Multi-modal cache hits, in terms of number of cached items.", e.acertos_mm))
        for nome, ajuda, valor in valores:
            linhas += [f"# HELP {nome}_total {ajuda}", f"# TYPE {nome}_total counter",
                       f"{nome}_total{{{rot}}} {float(valor)}",
                       f"# HELP {nome}_created {ajuda}", f"# TYPE {nome}_created gauge",
                       f"{nome}_created{{{rot}}} {e.criado}"]
        linhas += ["# HELP vllm:num_requests_running Number of requests in model execution batches.",
                   "# TYPE vllm:num_requests_running gauge", f"vllm:num_requests_running{{{rot}}} {float(e.em_voo)}"]
    return "\n".join(linhas) + "\n"


def resposta_para(texto_pedido):
    if "lista com exatamente quatro posições" in (texto_pedido or ""):
        r = dict(RESPOSTA_V1, itens=[[i["exame"], i["valor"], i["unidade"], i["referencia"]] for i in RESPOSTA_V1["itens"]])
    else:
        r = dict(RESPOSTA_V1)
    if "data_liberacao" in (texto_pedido or ""):
        r["data_liberacao"] = "2026-11-21"
    return json.dumps(r, ensure_ascii=False)


def fabricar(estado, config):
    class Atendente(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"  # fecha a conexão no fim; o cliente lê o fluxo até acabar

        def log_message(self, formato, *args):
            if config.verboso:
                super().log_message(formato, *args)

        def _json(self, codigo, dado):
            corpo = json.dumps(dado, ensure_ascii=False).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def _erro(self, codigo, mensagem):
            with estado.trava:
                estado.recusados += 1
            self._json(codigo, {"object": "error", "message": mensagem, "type": "BadRequestError", "code": codigo})

        def do_GET(self):
            if self.path == "/health":
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif self.path == "/metrics":
                corpo = metricas_prometheus(estado, config.modelo).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
            elif self.path == "/v1/models":
                self._json(200, {"object": "list", "data": [{"id": config.modelo, "object": "model", "root": config.modelo,
                                                              "max_model_len": 16384, "owned_by": "servidor_falso"}]})
            elif self.path == "/version":
                self._json(200, {"version": "servidor-falso"})
            elif self.path == "/estatisticas":
                self._json(200, estado.estatisticas())
            else:
                self._json(404, {"erro": "caminho desconhecido"})

        def do_POST(self):
            if self.path != "/v1/chat/completions":
                return self._json(404, {"erro": "caminho desconhecido"})
            try:
                corpo = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8"))
            except Exception as e:
                return self._erro(400, f"corpo ilegível: {e}")
            if corpo.get("model") != config.modelo:
                return self._erro(404, f"The model `{corpo.get('model')}` does not exist.")
            imagem, texto = None, ""
            for m in corpo.get("messages") or []:
                for parte in m.get("content") or []:
                    if isinstance(parte, dict) and parte.get("type") == "image_url":
                        imagem = (parte.get("image_url") or {}).get("url", "")
                    elif isinstance(parte, dict) and parte.get("type") == "text":
                        texto = parte.get("text", "")
            if not imagem or not imagem.startswith("data:image/png;base64,"):
                return self._erro(400, "esperava uma imagem PNG em data:image/png;base64")
            try:
                bruto = base64.b64decode(imagem.split(",", 1)[1])
            except Exception:
                return self._erro(400, "base64 inválido")
            if bruto[:8] != ASSINATURA_PNG:
                return self._erro(400, "a imagem não é PNG")
            prioridade = corpo.get("priority")
            if prioridade not in (None, 0) and config.politica != "priority":
                return self._erro(400, f"Got priority {prioridade} but Priority scheduling is not enabled.")
            salt = corpo.get("cache_salt")
            img_hash = hashlib.sha256(bruto).hexdigest()

            with estado.trava:
                estado.pedidos += 1
                estado.em_voo += 1
                estado.pico_em_voo = max(estado.pico_em_voo, estado.em_voo)
                if prioridade is None:
                    estado.sem_priority += 1
                else:
                    estado.com_priority[prioridade] = estado.com_priority.get(prioridade, 0) + 1
                if salt is None:
                    estado.sem_cache_salt += 1
                else:
                    estado.com_cache_salt += 1
                    if salt in estado.salts:
                        estado.salts_repetidos += 1
                    estado.salts.add(salt)
                estado.consultas_prefixo += TOKENS_DE_ENTRADA_POR_PAGINA
                if (salt, img_hash) in estado.prefixos_vistos:
                    estado.acertos_prefixo += TOKENS_DE_PREFIXO_REAPROVEITAVEIS
                estado.prefixos_vistos.add((salt, img_hash))
                estado.consultas_mm += 1
                if img_hash in estado.imagens_vistas:
                    estado.acertos_mm += 1
                estado.imagens_vistas.add(img_hash)

            try:
                self._fluxo(corpo, texto)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            finally:
                with estado.trava:
                    estado.em_voo -= 1

        def _fluxo(self, corpo, texto_pedido):
            conteudo = resposta_para(texto_pedido)
            n = max(1, config.pedacos)
            tam = -(-len(conteudo) // n)
            pedacos = [conteudo[i:i + tam] for i in range(0, len(conteudo), tam)]
            ident, criado = "chatcmpl-falso-%d" % time.time_ns(), int(time.time())

            def envia(dado):
                self.wfile.write(("data: " + json.dumps(dado, ensure_ascii=False) + "\n\n").encode("utf-8"))
                self.wfile.flush()

            def pedaco(delta, fim=None):
                return {"id": ident, "object": "chat.completion.chunk", "created": criado, "model": config.modelo,
                        "choices": [{"index": 0, "delta": delta, "finish_reason": fim}]}

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            envia(pedaco({"role": "assistant", "content": ""}))
            time.sleep(config.atraso_s / 2)
            for p in pedacos:
                envia(pedaco({"content": p}))
                time.sleep(config.atraso_s / 2 / len(pedacos))
            envia(pedaco({}, "stop"))
            if (corpo.get("stream_options") or {}).get("include_usage"):
                saida = max(1, len(conteudo) // 3)
                envia({"id": ident, "object": "chat.completion.chunk", "created": criado, "model": config.modelo,
                       "choices": [], "usage": {"prompt_tokens": TOKENS_DE_ENTRADA_POR_PAGINA, "completion_tokens": saida,
                                                "total_tokens": TOKENS_DE_ENTRADA_POR_PAGINA + saida}})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    return Atendente


def main():
    a = argparse.ArgumentParser(description="Servidor falso do vLLM para testes sem placa.")
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--porta", type=int, default=8000)
    a.add_argument("--atraso-s", type=float, default=1.0, help="tempo de cada pedido, metade até o primeiro pedaço")
    a.add_argument("--pedacos", type=int, default=12, help="em quantos pedaços a resposta sai")
    a.add_argument("--modelo", default="modelo-falso")
    a.add_argument("--politica", default="fcfs", choices=["fcfs", "priority"],
                   help="como o --scheduling-policy do vLLM: com fcfs, priority diferente de zero é recusada")
    a.add_argument("--verboso", action="store_true")
    config = a.parse_args()
    estado = Estado()
    # A fila de conexões padrão do Python é de 5. Com a pasta inteira mandada de uma
    # vez, o Windows recusava conexões; o vLLM de verdade aceita centenas.
    ThreadingHTTPServer.request_queue_size = 1024
    servidor = ThreadingHTTPServer((config.host, config.porta), fabricar(estado, config))
    servidor.daemon_threads = True
    print(f"servidor falso em http://{config.host}:{config.porta}, modelo {config.modelo}, "
          f"atraso {config.atraso_s} s, política {config.politica}", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        print(json.dumps(estado.estatisticas(), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
