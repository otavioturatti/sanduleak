"""Servidor HTTP do painel da demonstração (só biblioteca padrão).

Rotas:
    GET  /demo/                     explica a demonstração e tem o botão para começar
    POST /demo/acessos              reserva um acesso pronto e redireciona para a página dele
    GET  /demo/a/<token>            contatos da mãe, da profissional e da escola, laudos e avisos
    GET  /demo/a/<token>/codigos    os avisos desse acesso (link de entrada e códigos), em JSON
    GET  /demo/entrar/<papel>       reserva um acesso e já abre o app na conta do papel (mae, profissional, escola)
    GET  /demo/laudos/<arquivo>.pdf um dos laudos fictícios que o jurado envia
    GET  /demo/guia/                escolha do papel para o guia da demonstração
    GET  /demo/guia/<papel>         os passos do papel, com o botão da entrada direta, e o formulário de opinião
    GET  /demo/painel.css, /demo/painel.js, /demo/guia.css, /demo/guia.js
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
from painel import entrada
from painel import guia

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


def _lista_de_laudos(laudos):
    return "\n".join(f'<li><a href="/demo/laudos/{html.escape(nome)}">{html.escape(nome)}</a></li>'
                     for nome in sorted(laudos))


def _modelo(nome):
    return string.Template((PAGINAS / nome).read_text(encoding="utf-8"))


class ServidorDoPainel(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, endereco, estoque, caixa, acervo, endereco_do_app, reservas_por_hora, api=None, origem=None):
        super().__init__(endereco, Tratador)
        self.estoque = estoque
        self.caixa = Path(caixa)
        self.acervo = Path(acervo)
        self.endereco_do_app = endereco_do_app
        self.reservas_por_hora = reservas_por_hora
        self.api = api  # sem o endereço da API e a origem do app, o painel não tem a entrada direta
        self.origem = origem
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

    def reservar_para(self, endereco):
        """Um acesso para quem pediu, pelo "Começar" ou pela entrada direta: o mesmo limite e o mesmo estoque.

        Devolve ("limite", None), ("vazio", None) ou ("ok", (token, acesso))."""
        if not self.pode_reservar(endereco):
            return "limite", None
        reservado = self.estoque.reservar()
        return ("vazio", None) if reservado is None else ("ok", reservado)


class Tratador(BaseHTTPRequestHandler):
    server_version = "painel"
    sys_version = ""

    def log_message(self, formato, *args):
        # só método, rota sem token e status: nada de contato nem de token no registro
        rota = self.path.split("?")[0]
        if rota.startswith("/demo/a/"):
            rota = "/demo/a/<token>" + ("/codigos" if rota.endswith("/codigos") else "")
        print(f"{self.command} {rota} {args[1] if len(args) > 1 else ''}", flush=True)

    def _enviar(self, status, corpo, tipo="text/html; charset=utf-8", extra=None, cookies=()):
        dados = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
        self.send_response(status)
        for chave, valor in {**CABECALHOS_DE_SEGURANCA, **(extra or {})}.items():
            self.send_header(chave, valor)
        for cookie in cookies:
            self.send_header("Set-Cookie", cookie)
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

    def _sem_entrada(self, status, titulo, motivo, token=None):
        """A entrada direta não aconteceu: o motivo, o acesso reservado (se houve) e a volta ao início."""
        acesso = ""
        if token is not None:
            acesso = ("  <p>O seu acesso foi reservado mesmo assim. Dá para entrar pelo caminho normal, com o link e "
                      f'o código: <a href="/demo/a/{html.escape(token)}">abrir a página do seu acesso</a>.</p>')
        self._pagina(status, "sem-entrada.html", titulo=html.escape(titulo), motivo=html.escape(motivo), acesso=acesso)

    def _entrar(self, papel):
        """Entrada direta, só na demonstração: reserva um acesso e abre a sessão da conta do papel nele.

        Segurança: só dado fictício, só conta do acesso reservado neste mesmo pedido (nada do pedido escolhe a
        conta) e o mesmo limite por endereço do "Começar". O back de produção não tem nada parecido; os
        detalhes estão em painel/entrada.py."""
        servidor = self.server
        if papel not in entrada.PAPEIS or servidor.api is None or servidor.origem is None:
            return self._enviar(404, "não encontrado", "text/plain; charset=utf-8")
        # Página de outro site não gasta acesso por baixo do pano (imagem, script, fetch): só navegação, ou
        # cliente sem navegador, que não manda Sec-Fetch-Site.
        if self.headers.get("Sec-Fetch-Site") == "cross-site" and self.headers.get("Sec-Fetch-Mode") != "navigate":
            return self._enviar(403, "pedido recusado", "text/plain; charset=utf-8")
        resultado, reservado = servidor.reservar_para(self._endereco_do_cliente())
        if resultado == "limite":
            return self._sem_entrada(429, "Muitos acessos pedidos daqui",
                                     "Este endereço já pediu muitos acessos na última hora. Use um dos que você já "
                                     "abriu ou tente mais tarde.")
        if resultado == "vazio":
            return self._sem_entrada(503, "Estamos preparando novos acessos",
                                     "Todos os acessos prontos já foram usados. Um novo fica pronto em cerca de um "
                                     "minuto. Tente de novo em seguida.")
        token, acesso = reservado
        try:
            cookies = entrada.entrar(servidor.api, servidor.origem, servidor.caixa, acesso, papel)
        except entrada.FalhaNaEntrada as falha:
            return self._sem_entrada(502, "Não deu para entrar direto", str(falha), token)
        except Exception as erro:  # o motivo vai ao registro, sem contato nem token
            print(f"falha na entrada direta: {type(erro).__name__}", flush=True)
            return self._sem_entrada(502, "Não deu para entrar direto", "O painel falhou ao abrir a sessão.", token)
        # O app fica na raiz do mesmo endereço que atende o painel, e o cookie vale só para esse endereço.
        self._enviar(303, "", extra={"Location": "/"}, cookies=cookies)

    def do_GET(self):
        caminho = urllib.parse.unquote(self.path.split("?")[0])
        servidor = self.server
        if caminho in ("/demo", "/demo/"):
            # quem entra direto não passa pela página do acesso: os laudos de exemplo ficam também aqui
            return self._pagina(200, "inicio.html", app=html.escape(servidor.endereco_do_app),
                                laudos=_lista_de_laudos(servidor.laudos))
        if caminho in ("/demo/guia", "/demo/guia/"):
            return self._pagina(200, "guia-escolha.html")
        if caminho.startswith("/demo/guia/"):
            valores = guia.pagina(caminho[len("/demo/guia/"):], servidor.laudos)
            if valores is None:
                return self._enviar(404, "não encontrado", "text/plain; charset=utf-8")
            return self._pagina(200, "guia.html", **valores)
        if caminho in ("/demo/painel.css", "/demo/painel.js", "/demo/guia.css", "/demo/guia.js"):
            nome = caminho.rsplit("/", 1)[1]
            tipo = "text/css; charset=utf-8" if nome.endswith(".css") else "text/javascript; charset=utf-8"
            return self._enviar(200, (PAGINAS / nome).read_bytes(), tipo)
        if caminho.startswith("/demo/entrar/"):
            return self._entrar(caminho[len("/demo/entrar/"):])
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
            laudos = _lista_de_laudos(servidor.laudos)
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
        resultado, reservado = self.server.reservar_para(self._endereco_do_cliente())
        if resultado == "limite":
            return self._pagina(429, "limite.html")
        if resultado == "vazio":
            return self._pagina(503, "preparando.html")
        token, _ = reservado
        self._enviar(303, "", extra={"Location": f"/demo/a/{token}"})


def criar(endereco, estoque, caixa, acervo, endereco_do_app, reservas_por_hora=10, api=None, origem=None):
    return ServidorDoPainel(endereco, estoque, caixa, acervo, endereco_do_app, reservas_por_hora, api, origem)
