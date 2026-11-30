"""Servidor HTTP do painel da demonstração (só biblioteca padrão).

Rotas:
    GET  /demo/                     explica a demonstração e tem o botão para começar
    POST /demo/acessos              reserva um acesso pronto e redireciona para a página dele
    GET  /demo/a/<token>            contatos da mãe, da profissional e da escola, laudos e avisos
    GET  /demo/a/<token>/codigos    os avisos desse acesso (link de entrada e códigos), em JSON
    GET  /demo/laudos/<arquivo>.pdf um dos laudos fictícios que o jurado envia
    GET  /demo/painel.css, /demo/painel.js
"""
import html
import json
import string
import threading
import time
import urllib.parse
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from painel import caixa as caixa_de_saida

PAGINAS = Path(__file__).with_name("paginas")
REPOSITORIO = "https://github.com/otavioturatti/sanduleak"
CABECALHOS_DE_SEGURANCA = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
                               "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def _bloco_da_escola(acesso):
    """A terceira conta; acessos preparados antes da escola entrar na demonstração não têm."""
    if not acesso.escola_email:
        return ""
    return "\n".join([
        "    <article>",
        "      <h2>Escola</h2>",
        "      <dl>",
        f"        <dt>E-mail</dt><dd><code>{html.escape(acesso.escola_email)}</code></dd>",
        f"        <dt>Celular</dt><dd><code>{html.escape(acesso.escola_celular)}</code></dd>",
        "      </dl>",
        "    </article>",
    ])


def _modelo(nome):
    return string.Template((PAGINAS / nome).read_text(encoding="utf-8"))


class ServidorDoPainel(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, endereco, estoque, caixa, acervo, endereco_do_app, reservas_por_hora):
        super().__init__(endereco, Tratador)
        self.estoque = estoque
        self.caixa = Path(caixa)
        self.acervo = Path(acervo)
        self.endereco_do_app = endereco_do_app
        self.reservas_por_hora = reservas_por_hora
        roteiro = json.loads((self.acervo / "roteiro.json").read_text(encoding="utf-8"))
        self.laudos = {Path(rel).name: self.acervo / "para-enviar" / rel for rel in roteiro["para_o_jurado"]}
        self._reservas = defaultdict(deque)
        self._trava = threading.Lock()

    def pode_reservar(self, endereco):
        agora = time.time()
        with self._trava:
            fila = self._reservas[endereco]
            while fila and fila[0] < agora - 3600:
                fila.popleft()
            if len(fila) >= self.reservas_por_hora:
                return False
            fila.append(agora)
            return True


class Tratador(BaseHTTPRequestHandler):
    server_version = "painel"
    sys_version = ""

    def log_message(self, formato, *args):
        # só método, rota sem token e status: nada de contato nem de token no registro
        rota = self.path.split("?")[0]
        if rota.startswith("/demo/a/"):
            rota = "/demo/a/<token>" + ("/codigos" if rota.endswith("/codigos") else "")
        print(f"{self.command} {rota} {args[1] if len(args) > 1 else ''}", flush=True)

    def _enviar(self, status, corpo, tipo="text/html; charset=utf-8", extra=None):
        dados = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
        self.send_response(status)
        for chave, valor in {**CABECALHOS_DE_SEGURANCA, **(extra or {})}.items():
            self.send_header(chave, valor)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(dados)

    def _pagina(self, status, nome, **valores):
        valores.setdefault("repositorio", REPOSITORIO)
        self._enviar(status, _modelo(nome).substitute(valores))

    def _endereco_do_cliente(self):
        # o painel só é alcançado pelo Caddy, que põe o endereço de quem pediu em X-Forwarded-For
        encaminhado = self.headers.get("X-Forwarded-For", "")
        return encaminhado.split(",")[0].strip() or self.client_address[0]

    def do_GET(self):
        caminho = urllib.parse.unquote(self.path.split("?")[0])
        servidor = self.server
        if caminho in ("/demo", "/demo/"):
            return self._pagina(200, "inicio.html", app=html.escape(servidor.endereco_do_app))
        if caminho in ("/demo/painel.css", "/demo/painel.js"):
            nome = caminho.rsplit("/", 1)[1]
            tipo = "text/css; charset=utf-8" if nome.endswith(".css") else "text/javascript; charset=utf-8"
            return self._enviar(200, (PAGINAS / nome).read_bytes(), tipo)
        if caminho.startswith("/demo/laudos/"):
            arquivo = servidor.laudos.get(caminho[len("/demo/laudos/"):])
            if arquivo is None or not arquivo.is_file():
                return self._enviar(404, "não encontrado", "text/plain; charset=utf-8")
            return self._enviar(200, arquivo.read_bytes(), "application/pdf",
                                {"Content-Disposition": f'attachment; filename="{arquivo.name}"'})
        if caminho.startswith("/demo/a/"):
            resto = caminho[len("/demo/a/"):]
            token, _, sufixo = resto.partition("/")
            acesso = servidor.estoque.buscar(token)
            if acesso is None or sufixo not in ("", "codigos"):
                return self._enviar(404, "não encontrado", "text/plain; charset=utf-8")
            if sufixo == "codigos":
                contatos = {acesso.mae_email, acesso.mae_celular, acesso.prof_email, acesso.prof_celular,
                            acesso.escola_email, acesso.escola_celular} - {""}
                avisos = caixa_de_saida.mensagens(servidor.caixa, contatos, desde=acesso.criado_em)
                return self._enviar(200, json.dumps({"mensagens": avisos}, ensure_ascii=False),
                                    "application/json; charset=utf-8")
            laudos = "\n".join(f'<li><a href="/demo/laudos/{html.escape(nome)}">{html.escape(nome)}</a></li>'
                               for nome in sorted(servidor.laudos))
            return self._pagina(200, "acesso.html", token=html.escape(token), app=html.escape(servidor.endereco_do_app),
                                mae_email=html.escape(acesso.mae_email), mae_celular=html.escape(acesso.mae_celular),
                                prof_email=html.escape(acesso.prof_email), prof_celular=html.escape(acesso.prof_celular),
                                escola=_bloco_da_escola(acesso),
                                laudos=laudos)
        return self._enviar(404, "não encontrado", "text/plain; charset=utf-8")

    def do_POST(self):
        caminho = self.path.split("?")[0]
        tamanho = int(self.headers.get("Content-Length") or 0)
        if tamanho:
            self.rfile.read(min(tamanho, 4096))
        if caminho != "/demo/acessos":
            return self._enviar(404, "não encontrado", "text/plain; charset=utf-8")
        if not self.server.pode_reservar(self._endereco_do_cliente()):
            return self._pagina(429, "limite.html")
        reservado = self.server.estoque.reservar()
        if reservado is None:
            return self._pagina(503, "preparando.html")
        token, _ = reservado
        self._enviar(303, "", extra={"Location": f"/demo/a/{token}"})


def criar(endereco, estoque, caixa, acervo, endereco_do_app, reservas_por_hora=10):
    return ServidorDoPainel(endereco, estoque, caixa, acervo, endereco_do_app, reservas_por_hora)
