"""Back falso para os testes do painel: só as rotas que o semear usa, no formato do back do Kristen.

Grava as mensagens na caixa de saída no mesmo formato do FileNotificationSender
("canal: email|sms\\npara: <contato>\\n\\n<texto>\\n"). Registra cada chamada em `chamadas`.
"""
import json
import secrets
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Estado:
    def __init__(self, caixa: Path):
        self.caixa = caixa
        self.chamadas = []
        self.recusar_proximo_login = 0
        self.tokens_link = {}
        self.codigos_aparelho = {}
        self.convites = {}
        self.fila = []
        self.decisoes = []
        self.vinculo_por_crianca = {}
        # um pedido antigo de outra família, que o painel não pode aprovar
        self.fila.append({"itemId": "antigo", "tipo": "vinculo", "subjectId": str(uuid.uuid4()), "nome": None,
                          "criadoEm": "2026-11-01T00:00:00+00:00", "provas": []})
        self.confirmacoes = []
        self.convites_pedidos = []
        self.sobre = []
        self.alertas = []
        self.trava = threading.Lock()

    def mensagem(self, canal, para, texto):
        nome = f"{time.time_ns()}-{uuid.uuid4().hex}.txt"
        (self.caixa / nome).write_text(f"canal: {canal}\npara: {para}\n\n{texto}\n", encoding="utf-8")


def _agora_iso():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _codigo():
    return f"{secrets.randbelow(900000) + 100000}"


def criar(caixa: Path):
    estado = Estado(caixa)

    class Tratador(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _corpo(self):
            n = int(self.headers.get("Content-Length") or 0)
            dados = self.rfile.read(n) if n else b""
            if self.headers.get("Content-Type", "").startswith("application/json") and dados:
                return json.loads(dados)
            return dados

        def _responder(self, status, corpo=None, cookie=None):
            dados = json.dumps(corpo).encode() if corpo is not None else b""
            self.send_response(status)
            if corpo is not None:
                self.send_header("Content-Type", "application/json")
            if cookie:
                self.send_header("Set-Cookie", f"sessao={cookie}; Path=/; HttpOnly; Secure")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def do_GET(self):
            self._tratar("GET")

        def do_POST(self):
            self._tratar("POST")

        def _tratar(self, metodo):
            caminho = self.path.split("/api/v1", 1)[-1]
            corpo = self._corpo() if metodo == "POST" else None
            with estado.trava:
                estado.chamadas.append((metodo, caminho.split("?")[0]))
            if self.headers.get("Origin") != "https://demo.exemplo":
                return self._responder(403, {"erro": "origem"})
            partes = caminho.split("?")[0].strip("/").split("/")
            if caminho == "/auth/link":
                if estado.recusar_proximo_login:
                    estado.recusar_proximo_login -= 1
                    return self._responder(429)
                token = secrets.token_hex(8)
                estado.tokens_link[token] = corpo["celular"]
                estado.mensagem("email", corpo["email"], f"Entre: https://demo.exemplo/entrar#t={token}")
                return self._responder(202)
            if caminho == "/auth/link/confirm":
                codigo = _codigo()
                estado.codigos_aparelho[corpo["token"]] = codigo
                estado.mensagem("sms", estado.tokens_link[corpo["token"]], f"Código do aparelho: {codigo}")
                return self._responder(202)
            if caminho == "/auth/device/confirm":
                ok = estado.codigos_aparelho.get(corpo["token"]) == corpo["codigo"]
                return self._responder(204 if ok else 400, cookie=secrets.token_hex(8) if ok else None)
            if caminho == "/children" and metodo == "POST":
                # como no back real: o pedido de vínculo tem o id do vínculo (não o da criança) e nome vazio
                crianca = str(uuid.uuid4())
                item = {"itemId": str(uuid.uuid4()), "tipo": "vinculo", "subjectId": str(uuid.uuid4()),
                        "nome": None, "criadoEm": _agora_iso(), "provas": []}
                estado.fila.append(item)
                estado.vinculo_por_crianca[crianca] = item["itemId"]
                return self._responder(201, {"childId": crianca, "vinculo": "pendente"})
            if partes[:2] == ["review", "queue"]:
                tipo = caminho.split("tipo=")[1].split("&")[0]
                return self._responder(200, {"items": [i for i in estado.fila if i["tipo"] == tipo], "nextCursor": None})
            if partes[0] == "review" and partes[-1] == "decision":
                estado.decisoes.append((partes[1], corpo))
                return self._responder(204)
            if partes[0] == "children" and partes[-1] == "invites":
                estado.convites_pedidos.append(corpo)
                token = secrets.token_hex(8)
                estado.convites[token] = {"contato": corpo["contato"], "passo": 0}
                estado.mensagem("email", corpo["contato"], f"Convite: https://demo.exemplo/convite#c={token}")
                return self._responder(201, {"inviteId": token})
            if partes[0] == "invites" and partes[-1] == "accept":
                convite = estado.convites[partes[1]]
                if "codigoDoOutroContato" in corpo:
                    estado.fila.append({"itemId": str(uuid.uuid4()), "tipo": "selo", "subjectId": str(uuid.uuid4()),
                                        "nome": corpo["nome"], "criadoEm": _agora_iso(), "provas": []})
                    return self._responder(204, cookie=secrets.token_hex(8))
                if "codigo" in corpo:
                    estado.mensagem("sms", corpo["celular"], f"Código: {_codigo()}")
                    return self._responder(202, {"precisaCodigo": True, "canal": "sms"})
                estado.mensagem("email", convite["contato"], f"Código: {_codigo()}")
                return self._responder(202)
            if partes[0] == "children" and partes[-1] == "about" and metodo == "POST":
                estado.sobre.append((partes[1], corpo))
                return self._responder(201, {"versaoId": str(uuid.uuid4())})
            if partes[0] == "children" and partes[-1] == "alerts" and metodo == "POST":
                estado.alertas.append((partes[1], corpo))
                return self._responder(201, {"alertId": str(uuid.uuid4())})
            if partes[0] == "children" and partes[-1] == "documents":
                return self._responder(202, {"documentId": str(uuid.uuid4())})
            if partes[0] == "documents" and len(partes) == 2:
                return self._responder(200, {"status": "aguardando_conferencia"})
            if partes[0] == "documents" and partes[-1] == "readings":
                return self._responder(200, {"paginas": [{"numero": 1, "estado": "pronta", "itens": [
                    {"ordem": 1, "situacao": "aceitar", "exameId": "glicose_jejum", "valor": 79.0, "readingId": "r1"},
                    {"ordem": 2, "situacao": "confirmar", "exameId": "hdl", "valor": 51.0, "readingId": "r2"},
                    {"ordem": 3, "situacao": "confirmar", "exameId": None, "valor": 5.4, "readingId": "r3"}]}]})
            if partes[0] == "readings" and partes[-1] == "decision":
                estado.decisoes.append((partes[1], corpo))
                return self._responder(204)
            if partes[0] == "documents" and partes[-1] == "confirm":
                estado.confirmacoes.append((partes[1], corpo))
                return self._responder(201, {})
            return self._responder(404, {"erro": caminho})

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Tratador)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor, estado
