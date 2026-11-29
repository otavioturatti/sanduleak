"""Testes do modelo (ia/leitura/modelo.py), sem placa.

O centro é a paridade com `poc/testes/maquina/ler_laudos.py`: o corpo da chamada e a
leitura do fluxo têm de ser os mesmos das rodadas registradas, para que os números
delas continuem valendo. `ler_laudos.py` é só lido, nunca alterado, e é carregado sem
gravar bytecode dentro de `poc/`.

Só dado fictício: a imagem é um texto qualquer em base64 e as respostas são inventadas.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import ia.leitura.modelo as modelo
from ia.leitura.modelo import (
    LIMITE_SAIDA,
    PEDIDO,
    SHA256_PEDIDO,
    TEMPERATURA,
    VERSAO_PEDIDO,
    FalhaDoModelo,
    ModeloForaDoAr,
    Resposta,
    chamar,
    modelo_pronto,
    montar_corpo,
    versao_do_servidor,
)
from ia.leitura.testes.modelo_falso import TOKENS_ENTRADA, ModeloFalso

RAIZ = Path(__file__).resolve().parents[3]
POC = RAIZ / "poc"
LER_LAUDOS = POC / "testes" / "maquina" / "ler_laudos.py"
RODADA_340 = POC / "testes" / "rodadas" / "R-20261121-340" / "rodada.json"
NOME_MODELO = "Qwen/Qwen3.5-4B"
B64 = base64.b64encode(b"imagem ficticia").decode("ascii")
PARAMETROS_340 = {"temperature": 0, "num_predict": 6000, "num_ctx": 16384}
RESPOSTA_FICTICIA = (
    '{"laboratorio": "Laboratório Fictício", "paciente": "Criança Fictícia", '
    '"data_coleta": "2026-01-02", "data_liberacao": null, '
    '"itens": [{"exame": "Hemoglobina", "valor": "13,1", "unidade": "g/dL", "referencia": "11,5 a 15,5"}]}'
)


def ler_laudos():
    """Carrega ler_laudos.py como módulo novo, sem gravar bytecode em `poc/` (só leitura)."""
    spec = importlib.util.spec_from_file_location("ler_laudos_somente_leitura", LER_LAUDOS)
    ll = importlib.util.module_from_spec(spec)
    antes = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(ll)
    finally:
        sys.dont_write_bytecode = antes
    return ll


def capturar(capturado, req, fluxo=b"data: [DONE]\n\n"):
    """Guarda o pedido e devolve uma resposta fingida (linhas de bytes, usável em `with`)."""
    capturado["req"] = req
    return io.BytesIO(fluxo)


def evento(dado) -> bytes:
    return b"data: " + json.dumps(dado, ensure_ascii=False).encode("utf-8") + b"\n\n"


def delta(**campos) -> bytes:
    return evento({"choices": [{"index": 0, "delta": campos}]})


class FluxoFingido:
    """Resposta fingida que entrega as linhas com pausa e pode cair no fim."""

    def __init__(self, linhas, pausa_s=0.0, erro=None):
        self.linhas, self.pausa_s, self.erro = linhas, pausa_s, erro

    def __enter__(self):
        return self

    def __exit__(self, *excecao):
        return False

    def __iter__(self):
        for linha in self.linhas:
            if self.pausa_s:
                time.sleep(self.pausa_s)
            yield linha
        if self.erro is not None:
            raise self.erro


def porta_fechada() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    porta = s.getsockname()[1]
    s.close()
    return porta


# ---------------------------------------------------------------- paridade com ler_laudos.py


def test_corpo_igual_ao_de_ler_laudos(monkeypatch):  # exigência 5
    ll = ler_laudos()
    ll.PEDIDO = ll.PEDIDO_V3
    capturado = {}
    monkeypatch.setattr(ll.urllib.request, "urlopen", lambda req, timeout: capturar(capturado, req))
    ll.chamar_vllm(NOME_MODELO, B64, PARAMETROS_340)
    assert json.loads(capturado["req"].data) == montar_corpo(NOME_MODELO, B64)
    assert capturado["req"].full_url == "http://127.0.0.1:8000/v1/chat/completions"


def test_chamar_manda_os_mesmos_bytes_que_ler_laudos(monkeypatch):
    ll = ler_laudos()
    ll.PEDIDO = ll.PEDIDO_V3
    dele, nosso = {}, {}
    prazos = []
    monkeypatch.setattr(ll.urllib.request, "urlopen", lambda req, timeout: capturar(dele, req))
    monkeypatch.setattr(modelo, "_abrir", lambda req, prazo_s, guarda=None: prazos.append(prazo_s) or capturar(nosso, req))
    ll.chamar_vllm(NOME_MODELO, B64, PARAMETROS_340)
    chamar(ll.VLLM, montar_corpo(NOME_MODELO, B64), 7.5)
    a, b = dele["req"], nosso["req"]
    assert b.data == a.data
    assert b.full_url == a.full_url
    assert b.get_method() == a.get_method() == "POST"
    assert b.header_items() == a.header_items()
    assert prazos == [7.5]


def test_pedido_e_o_da_rodada_340():
    with open(RODADA_340, encoding="utf-8") as f:
        entradas = json.load(f)["entradas"]
    registrado = entradas["pedido"]["sha256"]
    assert PEDIDO == ler_laudos().PEDIDO_V3
    assert hashlib.sha256(PEDIDO.encode("utf-8")).hexdigest() == SHA256_PEDIDO == registrado
    assert VERSAO_PEDIDO == "3" and entradas["pedido"]["versao"] == "v3"
    assert (TEMPERATURA, LIMITE_SAIDA) == (0, 6000)
    assert (TEMPERATURA, LIMITE_SAIDA) == (entradas["parametros"]["temperature"], entradas["parametros"]["num_predict"])


def test_corpo_tem_os_valores_do_plano():
    corpo = montar_corpo(NOME_MODELO, B64)
    assert corpo["model"] == NOME_MODELO
    assert corpo["temperature"] == 0 and corpo["max_tokens"] == 6000
    assert corpo["stream"] is True and corpo["stream_options"] == {"include_usage": True}
    assert corpo["response_format"] == {"type": "json_object"}
    assert corpo["chat_template_kwargs"] == {"enable_thinking": False}
    conteudo = corpo["messages"][0]["content"]
    assert conteudo[0] == {"type": "image_url", "image_url": {"url": "data:image/png;base64," + B64}}
    assert conteudo[1] == {"type": "text", "text": PEDIDO}


FLUXO_VARIADO = b"".join([
    b": ping\n\n",
    delta(role="assistant", content=""),
    evento({"choices": [{"index": 0, "delta": {"reasoning_content": "pensando em silêncio"}}], "usage": None}),
    delta(reasoning="mais um pouco"),
    delta(reasoning_content="os dois", reasoning="só o primeiro conta"),
    delta(content='{"laboratorio": "Laboratório Fictício", '),
    b"\n",
    delta(content=None),
    evento({"choices": [{"index": 0, "delta": {"content": '"itens": []}'}, "finish_reason": "stop"}]}),
    evento({"choices": [], "usage": {"prompt_tokens": 2429, "completion_tokens": 17, "total_tokens": 2446}}),
    b"data: [DONE]\n\n",
    delta(content="depois do fim, ignorado"),
])


def test_le_o_fluxo_como_ler_laudos(monkeypatch):
    ll = ler_laudos()
    ll.PEDIDO = ll.PEDIDO_V3
    monkeypatch.setattr(ll.urllib.request, "urlopen", lambda req, timeout: io.BytesIO(FLUXO_VARIADO))
    monkeypatch.setattr(modelo, "_abrir", lambda req, prazo_s, guarda=None: io.BytesIO(FLUXO_VARIADO))
    dele = ll.chamar_vllm(NOME_MODELO, B64, PARAMETROS_340)
    nosso = chamar("http://127.0.0.1:8000", montar_corpo(NOME_MODELO, B64), 5.0)
    assert nosso.texto == dele["message"]["content"] == '{"laboratorio": "Laboratório Fictício", "itens": []}'
    assert nosso.tokens_entrada == dele["prompt_eval_count"] == 2429
    assert nosso.tokens_saida == dele["eval_count"] == 17
    assert nosso.raciocinio_caracteres == dele["raciocinio_caracteres"] == (
        len("pensando em silêncio") + len("mais um pouco") + len("os dois")
    )


# ---------------------------------------------------------------- chamada pelo modelo falso


def test_chamar_junta_o_fluxo():
    with ModeloFalso(lambda corpo: RESPOSTA_FICTICIA) as falso:
        corpo = montar_corpo(NOME_MODELO, B64)
        r = chamar(falso.url, corpo, 5.0)
    assert isinstance(r, Resposta)
    assert r.texto == RESPOSTA_FICTICIA
    assert r.tokens_entrada == TOKENS_ENTRADA == 2429
    assert r.tokens_saida == len(RESPOSTA_FICTICIA)
    assert r.raciocinio_caracteres == 0
    assert 0 <= r.primeiro_token_s <= r.total_s
    assert falso.pedidos == [corpo]
    assert falso.maximo_simultaneo == 1


def test_raciocinio_fica_fora_do_texto(monkeypatch):
    pensado = "raciocínio fictício que não pode ir para o texto"
    fluxo = b"".join([
        delta(reasoning_content=pensado),
        delta(content='{"itens": []}'),
        b"data: [DONE]\n\n",
    ])
    monkeypatch.setattr(modelo, "_abrir", lambda req, prazo_s, guarda=None: io.BytesIO(fluxo))
    r = chamar("http://127.0.0.1:8000", montar_corpo(NOME_MODELO, B64), 5.0)
    assert r.texto == '{"itens": []}'
    assert pensado not in r.texto
    assert r.raciocinio_caracteres == len(pensado)
    assert r.tokens_entrada is None and r.tokens_saida is None


@pytest.mark.parametrize("prazo_s", [0.3, 0.5, 2.0, 5.0])
def test_conexao_recusada(prazo_s):
    # No Windows a recusa em 127.0.0.1 leva cerca de 2 s. Mesmo quando o prazo acaba antes,
    # a guarda não tem soquete para cortar, e o erro continua sendo de modelo fora do ar.
    url = "http://127.0.0.1:%d" % porta_fechada()
    with pytest.raises(ModeloForaDoAr):
        chamar(url, montar_corpo(NOME_MODELO, B64), prazo_s)
    assert modelo_pronto(url, prazo_s=prazo_s) is False
    assert versao_do_servidor(url, prazo_s=prazo_s) is None


@pytest.mark.parametrize("codigo", [400, 500, 503])
def test_erro_http(codigo):
    with ModeloFalso(lambda corpo: codigo) as falso:
        with pytest.raises(FalhaDoModelo) as erro:
            chamar(falso.url, montar_corpo(NOME_MODELO, B64), 5.0)
    assert erro.value.categoria == "http_%d" % codigo
    assert len(falso.pedidos) == 1


def test_prazo_esgotado():
    with ModeloFalso(lambda corpo: RESPOSTA_FICTICIA, atraso_s=2) as falso:
        inicio = time.monotonic()
        with pytest.raises(FalhaDoModelo) as erro:
            chamar(falso.url, montar_corpo(NOME_MODELO, B64), 0.5)
        gasto = time.monotonic() - inicio
    assert erro.value.categoria == "tempo_esgotado"
    assert gasto < 1.8


def test_prazo_esgotado_antes_dos_cabecalhos():
    segura = threading.Event()
    try:
        with ModeloFalso(lambda corpo: RESPOSTA_FICTICIA, liberar=segura) as falso:
            with pytest.raises(FalhaDoModelo) as erro:
                chamar(falso.url, montar_corpo(NOME_MODELO, B64), 0.5)
    finally:
        segura.set()
    assert erro.value.categoria == "tempo_esgotado"


def test_prazo_vale_para_a_chamada_inteira(monkeypatch):
    # Servidor que pinga um pedaço a cada 0,2 s nunca estoura o prazo de uma leitura só,
    # mas a chamada inteira não pode passar do prazo.
    linhas = [delta(content="x")] * 30 + [b"data: [DONE]\n\n"]
    monkeypatch.setattr(modelo, "_abrir", lambda req, prazo_s, guarda=None: FluxoFingido(linhas, pausa_s=0.2))
    inicio = time.monotonic()
    with pytest.raises(FalhaDoModelo) as erro:
        chamar("http://127.0.0.1:8000", montar_corpo(NOME_MODELO, B64), 0.5)
    assert erro.value.categoria == "tempo_esgotado"
    assert time.monotonic() - inicio < 1.5


def test_pronto_e_versao():
    with ModeloFalso(lambda corpo: "{}", pronto=False) as falso:
        assert modelo_pronto(falso.url) is False
        assert versao_do_servidor(falso.url) == "0.34.0-falso"
    with ModeloFalso(lambda corpo: "{}") as falso:
        assert modelo_pronto(falso.url) is True
        assert versao_do_servidor(falso.url) == "0.34.0-falso"


# ---------------------------------------------------------------- fluxo quebrado


@pytest.mark.parametrize("fluxo", [
    pytest.param(delta(content='{"itens": ') + delta(content="[]"), id="sem_done"),
    pytest.param(b"data: {nao e json\n\n" + b"data: [DONE]\n\n", id="linha_que_nao_e_json"),
    pytest.param(b"data: [1, 2]\n\n" + b"data: [DONE]\n\n", id="parte_que_nao_e_objeto"),
    pytest.param(b"data: 7\n\n" + b"data: [DONE]\n\n", id="parte_numero"),
    pytest.param(evento({"choices": "abc"}) + b"data: [DONE]\n\n", id="choices_texto"),
    pytest.param(evento({"choices": [3]}) + b"data: [DONE]\n\n", id="escolha_numero"),
    pytest.param(evento({"choices": [{"delta": [1]}]}) + b"data: [DONE]\n\n", id="delta_lista"),
    pytest.param(delta(content=5) + b"data: [DONE]\n\n", id="conteudo_numero"),
    pytest.param(delta(content={"a": 1}) + b"data: [DONE]\n\n", id="conteudo_objeto"),
    pytest.param(delta(reasoning_content=["x"]) + b"data: [DONE]\n\n", id="raciocinio_lista"),
    pytest.param(evento({"choices": [], "usage": "muito"}) + b"data: [DONE]\n\n", id="usage_texto"),
    pytest.param(b"", id="vazio"),
])
def test_fluxo_fora_do_protocolo_e_resposta_interrompida(monkeypatch, fluxo):
    monkeypatch.setattr(modelo, "_abrir", lambda req, prazo_s, guarda=None: io.BytesIO(fluxo))
    with pytest.raises(FalhaDoModelo) as erro:
        chamar("http://127.0.0.1:8000", montar_corpo(NOME_MODELO, B64), 5.0)
    assert erro.value.categoria == "resposta_interrompida"


def test_conexao_cai_no_meio_do_fluxo(monkeypatch):
    linhas = [delta(content='{"itens": ')]
    monkeypatch.setattr(modelo, "_abrir",
                        lambda req, prazo_s, guarda=None: FluxoFingido(linhas, erro=ConnectionResetError("caiu")))
    with pytest.raises(FalhaDoModelo) as erro:
        chamar("http://127.0.0.1:8000", montar_corpo(NOME_MODELO, B64), 5.0)
    assert erro.value.categoria == "resposta_interrompida"


def test_tokens_que_nao_sao_inteiros_viram_none(monkeypatch):
    fluxo = b"".join([
        delta(content="{}"),
        evento({"choices": [], "usage": {"prompt_tokens": "2429", "completion_tokens": True}}),
        b"data: [DONE]\n\n",
    ])
    monkeypatch.setattr(modelo, "_abrir", lambda req, prazo_s, guarda=None: io.BytesIO(fluxo))
    r = chamar("http://127.0.0.1:8000", montar_corpo(NOME_MODELO, B64), 5.0)
    assert r.texto == "{}"
    assert r.tokens_entrada is None and r.tokens_saida is None


# ---------------------------------------------------------------- só o endereço dado, nenhuma outra conexão


PROGRAMA_COM_PROXY = """
import json, sys
import ia.leitura.modelo as m
url = sys.argv[1]
r = m.chamar(url, m.montar_corpo("Qwen/Qwen3.5-4B", "aW1hZ2Vt"), 5.0)
print(json.dumps([r.texto, m.modelo_pronto(url), m.versao_do_servidor(url)]))
"""


def test_ignora_proxy_do_ambiente():
    # Num processo novo, que já nasce com proxy no ambiente: um abridor padrão do urllib
    # mandaria tudo para o proxy (porta fechada) e a chamada cairia.
    proxy = "http://127.0.0.1:%d" % porta_fechada()
    ambiente = {k: v for k, v in os.environ.items() if k.lower() != "no_proxy"}
    for nome in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        ambiente[nome] = proxy
    with ModeloFalso(lambda corpo: RESPOSTA_FICTICIA) as falso:
        feito = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", PROGRAMA_COM_PROXY, falso.url],
            # stdin explícito: no Windows, a entrada herdada pode ser um identificador inválido.
            cwd=str(RAIZ), env=ambiente, stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
        )
    assert feito.returncode == 0, feito.stderr.decode("utf-8", "replace")[-2000:]
    assert json.loads(feito.stdout.decode("utf-8")) == [RESPOSTA_FICTICIA, True, "0.34.0-falso"]
    assert len(falso.pedidos) == 1


class _Redireciona(BaseHTTPRequestHandler):
    """Servidor que manda o cliente para outro caminho e conta quem seguiu."""

    protocol_version = "HTTP/1.0"
    codigo = 302
    seguiu = 0

    def log_message(self, formato, *args):
        pass

    def _redirecionar(self):
        self.send_response(type(self).codigo)
        self.send_header("Location", "/seguiu")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self._redirecionar()

    def do_GET(self):
        if self.path == "/seguiu":
            type(self).seguiu += 1
            corpo = b'{"version": "outro"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
        else:
            self._redirecionar()


@pytest.mark.parametrize("codigo", [301, 302, 303, 307, 308])
def test_nao_segue_redirecionamento(codigo):
    class Manipulador(_Redireciona):
        pass

    Manipulador.codigo = codigo
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manipulador)
    servidor.daemon_threads = True
    linha = threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    linha.start()
    url = "http://127.0.0.1:%d" % servidor.server_address[1]
    try:
        with pytest.raises(FalhaDoModelo) as erro:
            chamar(url, montar_corpo(NOME_MODELO, B64), 5.0)
        assert erro.value.categoria == "http_%d" % codigo
        assert versao_do_servidor(url) is None
        assert modelo_pronto(url) is False
    finally:
        servidor.shutdown()
        servidor.server_close()
        linha.join(timeout=5)
    assert Manipulador.seguiu == 0


def test_modelo_so_importa_biblioteca_padrao_sem_rede_extra():
    import ast

    arvore = ast.parse((RAIZ / "ia" / "leitura" / "modelo.py").read_text(encoding="utf-8"))
    importados = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            importados.update(a.name for a in no.names)
        elif isinstance(no, ast.ImportFrom):
            importados.add(no.module or "")
    # Só biblioteca padrão. O cliente HTTP é o urllib; `http.client` (a conexão que o
    # urllib usa, estendida para a guarda do prazo) e `socket` (só para desligar o
    # soquete dela) não abrem nenhuma outra conexão.
    permitidos = {"__future__", "hashlib", "http.client", "json", "socket", "sys", "threading", "time",
                  "typing", "urllib.error", "urllib.parse", "urllib.request"}
    assert importados <= permitidos, importados - permitidos
    assert "urllib.request" in importados


# ---------------------------------------------------------------- revisão: guarda do prazo, pedido conferido, só HTTP


CABECALHOS_DO_FLUXO = b"HTTP/1.0 200 OK\r\nContent-Type: text/event-stream\r\n\r\n"


class Gotejador:
    """Servidor lento: manda `inicio` logo, depois um byte por vez, sem nunca terminar a
    linha, e depois se cala até o fim do teste.

    `inicio` vazio: os bytes são da própria linha de estado (a espera é nos cabeçalhos).
    `inicio` com os cabeçalhos: os bytes são do corpo do fluxo.
    `esperas_s`: quanto esperar antes de cada byte.
    """

    def __init__(self, inicio, esperas_s):
        self.inicio, self.esperas_s = inicio, esperas_s
        self.parar = threading.Event()

    def __enter__(self):
        self.ouvinte = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.ouvinte.bind(("127.0.0.1", 0))
        self.ouvinte.listen(8)
        self.ouvinte.settimeout(0.1)
        self.url = "http://127.0.0.1:%d" % self.ouvinte.getsockname()[1]
        threading.Thread(target=self._aceitar, daemon=True).start()
        return self

    def __exit__(self, *excecao):
        self.parar.set()
        self.ouvinte.close()
        return False

    def _aceitar(self):
        while not self.parar.is_set():
            try:
                conexao, _ = self.ouvinte.accept()
            except OSError:
                continue
            threading.Thread(target=self._gotejar, args=(conexao,), daemon=True).start()

    def _gotejar(self, conexao):
        conexao.settimeout(5)
        try:
            conexao.recv(65536)
            if self.inicio:
                conexao.sendall(self.inicio)
            for espera in self.esperas_s:
                if self.parar.wait(espera):
                    return
                conexao.sendall(b"d")
            self.parar.wait(20)
        except OSError:
            pass
        finally:
            conexao.close()


# Prazo de 1 s. Cortada pela guarda, a chamada termina perto de 1 s. Sem guarda que acorde a
# leitura já bloqueada, ela só termina no próximo byte (gotejo a cada 0,9 s: perto de 1,8 s)
# ou no timeout da leitura que começou com o último byte (byte aos 0,7 s: perto de 1,7 s).
PRAZO_LENTO_S = 1.0
LIMITE_LENTO_S = 1.4


@pytest.mark.parametrize("inicio,esperas_s", [
    pytest.param(b"", [0.0] + [0.9] * 8, id="goteja_cabecalhos"),
    pytest.param(CABECALHOS_DO_FLUXO, [0.0] + [0.9] * 8, id="goteja_corpo"),
    pytest.param(b"", [0.7], id="um_byte_e_silencio_nos_cabecalhos"),
    pytest.param(CABECALHOS_DO_FLUXO, [0.7], id="um_byte_e_silencio_no_corpo"),
])
def test_servidor_lento_e_cortado_no_prazo(inicio, esperas_s):
    with Gotejador(inicio, esperas_s) as servidor:
        t = time.monotonic()
        with pytest.raises(FalhaDoModelo) as erro:
            chamar(servidor.url, montar_corpo(NOME_MODELO, B64), PRAZO_LENTO_S)
        gasto_chamada = time.monotonic() - t
        t = time.monotonic()
        pronto = modelo_pronto(servidor.url, prazo_s=PRAZO_LENTO_S)
        gasto_saude = time.monotonic() - t
        t = time.monotonic()
        versao = versao_do_servidor(servidor.url, prazo_s=PRAZO_LENTO_S)
        gasto_versao = time.monotonic() - t
    assert erro.value.categoria == "tempo_esgotado"
    assert pronto is False and versao is None
    for gasto in (gasto_chamada, gasto_saude, gasto_versao):
        assert PRAZO_LENTO_S - 0.05 <= gasto < LIMITE_LENTO_S, (gasto_chamada, gasto_saude, gasto_versao)


def test_guarda_acorda_leitura_ja_bloqueada():
    # A situação do urllib: leitura pelo arquivo do soquete (makefile), já bloqueada, sem
    # nenhum byte por vir. Roda nos dois sistemas, cada um pelo seu caminho:
    # no Linux a guarda desliga uma cópia própria do soquete, o que acorda a leitura, e o
    # descritor do leitor continua aberto e só dele (fechá-lo de outra linha arriscaria o
    # número ser reaproveitado por outra conexão no meio da leitura); no Windows o
    # shutdown não acorda o select, e a guarda fecha o soquete de verdade.
    ouvinte = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    ouvinte.bind(("127.0.0.1", 0))
    ouvinte.listen(1)
    cliente = socket.create_connection(ouvinte.getsockname(), timeout=5)
    outro_lado, _ = ouvinte.accept()
    arquivo = cliente.makefile("rb")
    saida = {}

    def ler():
        t = time.monotonic()
        try:
            saida["lido"] = arquivo.read(1)
        except Exception as erro:
            saida["lido"] = type(erro).__name__
        saida["s"] = time.monotonic() - t

    guarda = modelo._Guarda(0.3)
    try:
        guarda.vigiar(cliente)
        leitor = threading.Thread(target=ler, daemon=True)
        leitor.start()
        leitor.join(3)
        assert not leitor.is_alive(), "a guarda não acordou a leitura"
        assert saida["s"] < 1.0, saida
        assert guarda.cortou
        if sys.platform == "win32":
            assert cliente.fileno() == -1
        else:
            assert cliente.fileno() != -1
    finally:
        guarda.encerrar()
        for coisa in (arquivo, cliente, outro_lado, ouvinte):
            coisa.close()


class _GuardaQueOlha:
    """Fábrica de guardas que anota o descritor de cada soquete vigiado no momento em que a
    guarda o solta: tem de estar aberto, porque o código solta a guarda antes de fechar a
    resposta. No Linux os vigiados são cópias da própria guarda (sempre abertas até ela as
    fechar); no Windows são os soquetes do urllib, e é aí que a ordem importa."""

    def __init__(self):
        self.vistos = vistos = []

        # Herda da classe de verdade, lida aqui, antes de o teste trocar modelo._Guarda.
        class Guarda(modelo._Guarda):
            def encerrar(self):
                with self._trava:
                    vistos.extend(alvo.fileno() for alvo, _ in self._vigiados)
                super().encerrar()

        self.classe = Guarda

    def __call__(self, prazo_s):
        return self.classe(prazo_s)


_SO_FORA_DO_WINDOWS = pytest.mark.skipif(
    sys.platform == "win32",
    reason="no Windows a guarda vigia o soquete do urllib, e o http.client o fecha sozinho ao "
           "esgotar o Content-Length, antes de a guarda ser solta; no Linux ela só vigia a própria cópia",
)


@pytest.mark.parametrize("caso", [
    "chamada_ok",
    "http_400",
    pytest.param("saude", marks=_SO_FORA_DO_WINDOWS),
    pytest.param("versao", marks=_SO_FORA_DO_WINDOWS),
])
def test_guarda_solta_o_soquete_antes_de_ele_fechar(monkeypatch, caso):
    olho = _GuardaQueOlha()
    monkeypatch.setattr(modelo, "_Guarda", olho)
    with ModeloFalso(lambda corpo: 400 if caso == "http_400" else RESPOSTA_FICTICIA) as falso:
        if caso == "chamada_ok":
            chamar(falso.url, montar_corpo(NOME_MODELO, B64), 5.0)
        elif caso == "http_400":
            with pytest.raises(FalhaDoModelo):
                chamar(falso.url, montar_corpo(NOME_MODELO, B64), 5.0)
        elif caso == "saude":
            assert modelo_pronto(falso.url) is True
        else:
            assert versao_do_servidor(falso.url) == "0.34.0-falso"
    assert olho.vistos, "a guarda não chegou a vigiar nenhum soquete"
    assert -1 not in olho.vistos, olho.vistos


def test_pedido_alterado_em_memoria_impede_subir(monkeypatch):
    modelo.conferir_pedido()
    monkeypatch.setattr(modelo, "PEDIDO", modelo.PEDIDO + " ")
    with pytest.raises(modelo.PedidoAlterado):
        modelo.conferir_pedido()
    with pytest.raises(modelo.PedidoAlterado):
        montar_corpo(NOME_MODELO, B64)


def test_pedido_alterado_no_codigo_impede_importar():
    fonte = (RAIZ / "ia" / "leitura" / "modelo.py").read_text(encoding="utf-8")
    alterada = fonte.replace("Não invente nada", "Não invente quase nada", 1)
    assert alterada != fonte
    with pytest.raises(Exception) as erro:
        exec(compile(alterada, "modelo_alterado.py", "exec"), {"__name__": "modelo_alterado"})
    assert type(erro.value).__name__ == "PedidoAlterado"


ENDERECOS_RECUSADOS = [
    "file:///etc/passwd",
    "file:///C:/Windows/win.ini",
    "ftp://127.0.0.1:21",
    "data:text/plain,oi",
    "https://127.0.0.1:8000",
    "http://10.0.0.5:8000",
    "http://localhost:8000",
    "http://127.0.0.1",
    "http://127.0.0.1:0",
    "http://127.0.0.1:99999",
    "http://usuario@127.0.0.1:8000",
    "http://127.0.0.1:8000/v1",
    "http://127.0.0.1:8000?x=1",
    "http://127.0.0.1:8000#x",
    "",
]


@pytest.mark.parametrize("url", ENDERECOS_RECUSADOS)
def test_endereco_fora_de_http_127_recusado(url):
    with pytest.raises(modelo.EnderecoInvalido):
        chamar(url, montar_corpo(NOME_MODELO, B64), 1.0)
    with pytest.raises(modelo.EnderecoInvalido):
        modelo_pronto(url, prazo_s=1.0)
    with pytest.raises(modelo.EnderecoInvalido):
        versao_do_servidor(url, prazo_s=1.0)


def test_barra_no_fim_do_endereco_e_aceita():
    with ModeloFalso(lambda corpo: RESPOSTA_FICTICIA) as falso:
        assert chamar(falso.url + "/", montar_corpo(NOME_MODELO, B64), 5.0).texto == RESPOSTA_FICTICIA
        assert modelo_pronto(falso.url + "/") is True


@pytest.mark.parametrize("modelo_de_url", [
    Path(__file__).resolve().as_uri(),
    "ftp://127.0.0.1:{porta}/arquivo",
    "data:text/plain,oi",
    "https://127.0.0.1:{porta}/",
])
def test_abridor_so_fala_http(modelo_de_url):
    # Abaixo da conferência do endereço, o próprio abridor recusa outro esquema, sem ler
    # arquivo e sem conectar: a porta escuta, e nenhuma conexão pode chegar nela.
    import urllib.error
    import urllib.request

    ouvinte = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    ouvinte.bind(("127.0.0.1", 0))
    ouvinte.listen(1)
    url = modelo_de_url.format(porta=ouvinte.getsockname()[1])
    guarda = modelo._Guarda(5.0)
    try:
        with pytest.raises(urllib.error.URLError):
            modelo._abrir(urllib.request.Request(url), 1.0, guarda)
        ouvinte.settimeout(0.2)
        with pytest.raises(socket.timeout):
            ouvinte.accept()
    finally:
        guarda.encerrar()
        ouvinte.close()
