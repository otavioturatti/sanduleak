"""Testes do serviço HTTP da caixa (Tarefa 9).

O servidor sobe em 127.0.0.1, numa porta livre pedida ao sistema antes (o serviço recusa
a porta 0), numa linha de execução, com `Abridor(ExecutorFalso(...))`. O código de acesso
é sorteado a cada teste com `secrets`: nenhum segredo em arquivo. Todo PDF é um texto
fictício de poucos bytes, e os quadros saem do executor falso.
"""

import contextlib
import hashlib
import http.client
import inspect
import io
import json
import re
import secrets
import socket
import threading
import time

import pytest

from ia.caixa.dentro.dentro import bloco_de_estado, cabecalho_do_quadro, ler_pedido
from ia.caixa.hospedeiro import servico
from ia.caixa.hospedeiro.abridor import Abridor
from ia.caixa.hospedeiro.acesso import CodigoInvalido
from ia.caixa.hospedeiro.envelope import PRONTO, TAMANHO_BLOCO_ENTRADA
from ia.caixa.hospedeiro.servico import CAMPOS_DO_REGISTRO_HTTP, ServidorCaixa, criar_servidor
from ia.caixa.limites import LIMITES, Limites
from ia.caixa.testes.executor_falso import ExecutorFalso
from ia.comum import pontos

PDF_DUAS_PAGINAS = b"%PDF-1.7\n% documento ficticio de teste, duas paginas\n%%EOF\n"
VERSAO = {"versao": "0123456789abcdef", "isolamento": "microvm", "formato": "SDLKPX01",
          "envelope": 1, "limites": {"dpi": 200}}
HEX32 = re.compile(r"[0-9a-f]{32}")
EVENTOS_DO_SERVICO = {"nao_autorizado", "recusa_http", "envio"}
ADMISSOES = LIMITES.simultaneos + LIMITES.espera_max


# Apoio


def _porta_livre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _esperar(condicao, prazo_s=5.0):
    limite = time.monotonic() + prazo_s
    while not condicao():
        if time.monotonic() > limite:
            raise AssertionError("a condição não chegou no prazo")
        time.sleep(0.01)


def _vazia(pasta) -> bool:
    return not pasta.exists() or not any(pasta.iterdir())


def _admissoes_livres(ab) -> int:
    """Quantas admissões cabem agora (e devolve todas)."""
    feitas = 0
    while ab.admitir():
        feitas += 1
        if feitas > 100:
            break
    for _ in range(feitas):
        ab.liberar()
    return feitas


def _cabeca_http(metodo="POST", caminho="/abrir", codigo=None, extras=(), versao="HTTP/1.1") -> bytes:
    linhas = [f"{metodo} {caminho} {versao}", "Host: caixa"]
    if codigo is not None:
        linhas.append("Authorization: Bearer " + codigo.decode("ascii"))
    linhas.extend(f"{nome}: {valor}" for nome, valor in extras)
    return ("\r\n".join(linhas) + "\r\n\r\n").encode("latin-1")


def _pedido_http(codigo, corpo, caminho="/abrir", extras=()) -> bytes:
    return _cabeca_http("POST", caminho, codigo, [("Content-Length", str(len(corpo))), *extras]) + corpo


def _ler_ate_fechar(s, prazo=5.0) -> bytes:
    s.settimeout(prazo)
    partes = []
    try:
        while True:
            pedaco = s.recv(65536)
            if not pedaco:
                break
            partes.append(pedaco)
    except (ConnectionResetError, ConnectionAbortedError):
        pass
    return b"".join(partes)


def _conectar(servidor, prazo=5.0):
    return socket.create_connection(servidor.server_address[:2], timeout=prazo)


def _cru(servidor, dados: bytes, prazo=5.0) -> bytes:
    with _conectar(servidor, prazo) as s:
        s.sendall(dados)
        return _ler_ate_fechar(s, prazo)


def _status(resposta: bytes) -> int:
    return int(resposta.split(b" ", 2)[1])


def _cabecalhos(resposta: bytes) -> dict:
    cabeca = resposta.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")[1:]
    saida = {}
    for linha in cabeca:
        nome, _, valor = linha.partition(":")
        saida.setdefault(nome.strip().lower(), []).append(valor.strip())
    return saida


def _json(resposta: bytes):
    return json.loads(resposta.split(b"\r\n\r\n", 1)[1])


def _post(servidor, codigo, corpo, pedido=None, extras=None, prazo=10.0):
    host, porta = servidor.server_address[:2]
    conexao = http.client.HTTPConnection(host, porta, timeout=prazo)
    cabecalhos = {"Content-Type": "application/pdf"}
    if codigo is not None:
        cabecalhos["Authorization"] = "Bearer " + codigo.decode("ascii")
    if pedido is not None:
        cabecalhos["X-Pedido"] = pedido
    cabecalhos.update(extras or {})
    conexao.request("POST", "/abrir", body=corpo, headers=cabecalhos)
    return conexao.getresponse()


def _get(servidor, caminho, codigo=None, prazo=10.0):
    host, porta = servidor.server_address[:2]
    conexao = http.client.HTTPConnection(host, porta, timeout=prazo)
    cabecalhos = {}
    if codigo is not None:
        cabecalhos["Authorization"] = "Bearer " + codigo.decode("ascii")
    conexao.request("GET", caminho, headers=cabecalhos)
    r = conexao.getresponse()
    corpo = r.read()
    conexao.close()
    return r, corpo


def _do_servico(registros):
    return [r for r in registros if r.get("evento") in EVENTOS_DO_SERVICO]


def _do_abridor(registros):
    return [r for r in registros if r.get("evento") == "abrir"]


class _ExecutorGrande:
    """Embrulha o ExecutorFalso: nas primeiras `grandes` execuções, troca a saída por
    quadros grandes e válidos, para a resposta não caber nos buffers do soquete."""

    def __init__(self, base, paginas=4, lado=2000, grandes=1):
        self.base = base
        self.paginas = paginas
        self.lado = lado
        self.grandes = grandes
        self._feitas = 0
        self._trava = threading.Lock()

    def executar(self, *, entrada, vaga, lim):
        execucao = self.base.executar(entrada=entrada, vaga=vaga, lim=lim)
        with self._trava:
            numero = self._feitas
            self._feitas += 1
        if numero < self.grandes:
            dpi = ler_pedido(entrada[:TAMANHO_BLOCO_ENTRADA]).dpi
            pixels = bytes(self.lado * self.lado * 3)
            corpo = self.paginas * (pontos.TAMANHO_CABECALHO + len(pixels))
            with open(execucao.saida, "wb") as arquivo:
                arquivo.write(bloco_de_estado(PRONTO, None, self.paginas, corpo))
                for pagina in range(1, self.paginas + 1):
                    arquivo.write(cabecalho_do_quadro(self.lado, self.lado, pagina, self.paginas, dpi))
                    arquivo.write(pixels)
        return execucao


class _AbridorEspiao(Abridor):
    """Anota cada `admitir` (com o resultado) e cada `liberar`, na ordem."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passos = []
        self._trava_do_espiao = threading.Lock()

    def admitir(self):
        ok = super().admitir()
        with self._trava_do_espiao:
            self.passos.append("admitir" if ok else "recusou")
        return ok

    def liberar(self):
        with self._trava_do_espiao:
            self.passos.append("liberar")
        super().liberar()


class _AbridorQueEstraga(Abridor):
    """Troca o último byte dos quadros depois da conferência, antes do envio."""

    @contextlib.contextmanager
    def abrir(self, pdf, pedido):
        with super().abrir(pdf, pedido) as aberto:
            with open(aberto.caminho, "r+b") as arquivo:
                arquivo.seek(aberto.inicio + aberto.tamanho - 1)
                ultimo = arquivo.read(1)
                arquivo.seek(aberto.inicio + aberto.tamanho - 1)
                arquivo.write(bytes([ultimo[0] ^ 1]))
            yield aberto


class _AbridorQueQuebra(Abridor):
    """`abrir` levanta uma exceção que não é `Recusa` nem `SemVaga`."""

    @contextlib.contextmanager
    def abrir(self, pdf, pedido):
        raise ValueError("falha de teste do abridor")
        yield  # pragma: no cover


# Fixtures


@pytest.fixture
def codigo():
    return secrets.token_urlsafe(32).encode("ascii")


@pytest.fixture
def registros():
    return []


@pytest.fixture
def subir(codigo, registros):
    servidores = []

    def _subir(abridor, versao=VERSAO, registrar="lista"):
        destino = registros.append if registrar == "lista" else registrar
        srv = None
        for _ in range(20):
            try:
                srv = criar_servidor(abridor, codigo, versao, ("127.0.0.1", _porta_livre()),
                                     registrar=destino)
                break
            except OSError:
                continue
        assert srv is not None, "nenhuma porta livre"
        linha = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        linha.start()
        servidores.append((srv, linha))
        return srv

    yield _subir
    for srv, linha in servidores:
        srv.shutdown()
        srv.server_close()
        linha.join(5)


@pytest.fixture
def executor(tmp_path):
    return ExecutorFalso(["pronto:2"], tmp_path / "maquinas")


@pytest.fixture
def abridor(executor, registros):
    return Abridor(executor, LIMITES, registrar=registros.append)


@pytest.fixture
def servidor(subir, abridor):
    return subir(abridor)


# Os casos do plano


def test_sem_codigo_401_sem_ler_o_corpo(servidor):
    s = socket.create_connection(servidor.server_address, timeout=2)
    s.sendall(b"POST /abrir HTTP/1.1\r\nHost: x\r\nContent-Length: 1000\r\n\r\n")
    assert s.recv(64).split(b" ")[1] == b"401"   # chega sem mandar o corpo
    s.close()


def test_abrir_200(servidor, codigo):
    r = _post(servidor, codigo, PDF_DUAS_PAGINAS, pedido="abc-1")
    corpo = r.read()
    assert r.status == 200 and r.getheader("X-Total-Paginas") == "2"
    assert r.getheader("X-Pedido") == "abc-1" and r.getheader("X-Isolamento") == "microvm"
    assert r.getheader("X-Quadros-Sha256") == hashlib.sha256(corpo).hexdigest()
    assert [c.pagina for c, _ in pontos.ler_quadros(io.BytesIO(corpo))] == [1, 2]


def test_abrir_200_cabecalhos_completos(servidor, codigo, executor, abridor, registros):
    r = _post(servidor, codigo, PDF_DUAS_PAGINAS, pedido="abc-2")
    corpo = r.read()
    assert r.getheader("Content-Type") == "application/octet-stream"
    assert r.getheader("Content-Length") == str(len(corpo))
    assert r.getheader("X-Versao-Caixa") == VERSAO["versao"]
    assert r.getheader("Transfer-Encoding") is None
    assert executor.chamadas == 1
    _esperar(lambda: abridor.em_uso() == 0 and _vazia(executor.pasta))
    _esperar(lambda: any(e.get("evento") == "envio" for e in registros))
    envio = [e for e in registros if e.get("evento") == "envio"]
    assert envio[0]["status"] == 200 and envio[0]["bytes_saida"] == len(corpo)
    assert envio[0]["pedido"] == "abc-2" and "erro" not in envio[0]
    assert [e["resultado"] for e in _do_abridor(registros)] == ["aberto"]


def test_authorization_repetido_401(servidor, codigo, executor):
    linha = ("Authorization", "Bearer " + codigo.decode("ascii"))
    for extras in ([linha, linha], [linha, ("Authorization", "Bearer x")]):
        resposta = _cru(servidor, _cabeca_http("GET", "/versao", None, extras))
        assert _status(resposta) == 401
    resposta = _cru(servidor, _pedido_http(None, PDF_DUAS_PAGINAS, extras=[linha, linha]))
    assert _status(resposta) == 401 and executor.chamadas == 0


def test_falha_ao_ler_o_corpo_devolve_a_admissao(servidor, codigo, abridor, executor, monkeypatch):
    def sem_memoria(self, n):
        raise MemoryError()

    monkeypatch.setattr(servico._Manipulador, "_ler_corpo", sem_memoria)
    resposta = _cru(servidor, _pedido_http(codigo, PDF_DUAS_PAGINAS))
    assert _status(resposta) == 500 and _json(resposta) == {"erro": "interno"}
    assert executor.chamadas == 0
    _esperar(lambda: _admissoes_livres(abridor) == ADMISSOES)


def test_codigo_errado_401(servidor, executor):
    outro = secrets.token_urlsafe(32).encode("ascii")
    resposta = _cru(servidor, _cabeca_http("POST", "/abrir", outro, [("Content-Length", "1000")]))
    assert _status(resposta) == 401
    assert _cabecalhos(resposta)["www-authenticate"] == ["Bearer"]
    assert _json(resposta) == {"erro": "nao_autorizado"}
    assert executor.chamadas == 0


def test_versao_exige_codigo(servidor, codigo):
    r, corpo = _get(servidor, "/versao")
    assert r.status == 401 and r.getheader("WWW-Authenticate") == "Bearer"
    r, corpo = _get(servidor, "/versao", codigo)
    assert r.status == 200
    dado = json.loads(corpo)
    assert dado["isolamento"] == "microvm" and dado == VERSAO


def test_saude_sem_codigo(servidor):
    r, corpo = _get(servidor, "/saude")
    assert r.status == 200
    assert json.loads(corpo) == {"estado": "ok", "em_uso": 0, "na_fila": 0, "em_quarentena": 0}


def test_abrir_422_json(subir, codigo, registros, tmp_path):
    ex = ExecutorFalso(["recusa:senha_de_abertura"], tmp_path / "maquinas")
    srv = subir(Abridor(ex, LIMITES, registrar=registros.append))
    r = _post(srv, codigo, PDF_DUAS_PAGINAS)
    assert r.status == 422 and r.getheader("Content-Type") == "application/json"
    assert json.loads(r.read()) == {"recusa": "senha_de_abertura"}


def test_sem_content_length_411(servidor, codigo, executor):
    resposta = _cru(servidor, _cabeca_http("POST", "/abrir", codigo))
    assert _status(resposta) == 411 and _json(resposta) == {"erro": "content_length"}
    assert executor.chamadas == 0


def test_chunked_411(servidor, codigo, executor, abridor):
    cabeca = _cabeca_http("POST", "/abrir", codigo, [("Transfer-Encoding", "chunked")])
    resposta = _cru(servidor, cabeca + b"5\r\n%PDF-\r\n0\r\n\r\n")
    assert _status(resposta) == 411 and _json(resposta) == {"erro": "content_length"}
    assert executor.chamadas == 0 and _admissoes_livres(abridor) == ADMISSOES


def test_acima_do_limite_422_sem_ler(servidor, codigo, executor, abridor):
    cabeca = _cabeca_http("POST", "/abrir", codigo,
                          [("Content-Length", str(LIMITES.entrada_max_bytes + 1))])
    inicio = time.monotonic()
    resposta = _cru(servidor, cabeca)   # sem mandar o corpo
    assert time.monotonic() - inicio < 2.0
    assert _status(resposta) == 422 and _json(resposta) == {"recusa": "grande_demais"}
    assert executor.chamadas == 0 and _admissoes_livres(abridor) == ADMISSOES


def test_fila_cheia_503_sem_ler(servidor, codigo, executor, abridor):
    reservas = [abridor.admitir() for _ in range(ADMISSOES)]
    assert all(reservas)
    try:
        inicio = time.monotonic()
        resposta = _cru(servidor, _cabeca_http("POST", "/abrir", codigo, [("Content-Length", "1000")]))
        assert time.monotonic() - inicio < 2.0
        assert _status(resposta) == 503 and _json(resposta) == {"erro": "fila_cheia"}
        assert executor.chamadas == 0
    finally:
        for _ in reservas:
            abridor.liberar()
    r = _post(servidor, codigo, PDF_DUAS_PAGINAS)
    r.read()
    assert r.status == 200


@pytest.mark.parametrize("pedido", ["a b", "x" * 65, "a_b", "a\"b", "a'b", "a.b", "a/b", "a:b",
                                    "a%0Ab", "açao", "a;b", "{a}"])
def test_pedido_invalido_e_trocado(servidor, codigo, registros, pedido):
    r = _post(servidor, codigo, PDF_DUAS_PAGINAS, pedido=pedido)
    r.read()
    trocado = r.getheader("X-Pedido")
    assert r.status == 200 and HEX32.fullmatch(trocado)
    _esperar(lambda: len(_do_abridor(registros)) == 1)
    assert _do_abridor(registros)[0]["pedido"] == trocado


@pytest.mark.parametrize("linhas", [
    [("X-Pedido", "qrs"), ("X-Pedido", "tuv")],                     # repetido
    [("X-Pedido", "qrs\r\n tuv")],                                   # continuação de linha
    [("X-Pedido", "qrs\r\n\ttuv")],
    [("X-Pedido", "qrs\"\r\nX-Outro: 1")],                            # aspas e quebra
    [("X-Pedido", "\"qrs\"")],
    [("X-Pedido", "q" * 4000)],                                       # texto longo
    [("X-Pedido", "q" * 65)],
    [("X-Pedido", "")],
    [("X-Pedido", "qrs ")],
    [("X-Pedido", "qárs")],
    [("X-Pedido", "qrs\\nX")],
])
def test_pedido_com_quebra_aspas_e_texto_longo(servidor, codigo, registros, linhas):
    resposta = _cru(servidor, _pedido_http(codigo, PDF_DUAS_PAGINAS, extras=linhas))
    assert _status(resposta) == 200
    trocado = _cabecalhos(resposta)["x-pedido"]
    assert len(trocado) == 1 and HEX32.fullmatch(trocado[0])
    _esperar(lambda: len(_do_abridor(registros)) == 1)
    assert _do_abridor(registros)[0]["pedido"] == trocado[0]
    # Nada do que veio no X-Pedido chega aos registros (q, r, s, t, u, v não são hexadecimais).
    for linha in registros:
        texto = json.dumps(linha)
        assert "qrs" not in texto and "qq" not in texto and "tuv" not in texto


def test_pedido_valido_vai_ao_abridor_e_volta(servidor, codigo, registros):
    pedido = "Ab-09-" + "z" * 58
    assert len(pedido) == 64
    r = _post(servidor, codigo, PDF_DUAS_PAGINAS, pedido=pedido)
    r.read()
    assert r.getheader("X-Pedido") == pedido
    _esperar(lambda: len(_do_abridor(registros)) == 1)
    assert _do_abridor(registros)[0]["pedido"] == pedido


def test_cliente_que_cai_no_meio_da_resposta_nao_deixa_sobra(subir, codigo, registros, tmp_path):
    base = ExecutorFalso(["pronto:2"], tmp_path / "maquinas")
    ab = Abridor(_ExecutorGrande(base), LIMITES, registrar=registros.append)
    srv = subir(ab)
    s = _conectar(srv)
    s.sendall(_pedido_http(codigo, PDF_DUAS_PAGINAS))
    recebido = b""
    while len(recebido) < 10:
        pedaco = s.recv(10 - len(recebido))
        assert pedaco
        recebido += pedaco
    s.close()
    assert recebido.startswith(b"HTTP/1.0 2")
    _esperar(lambda: ab.em_uso() == 0 and ab.na_fila() == 0 and _vazia(base.pasta))
    _esperar(lambda: _admissoes_livres(ab) == ADMISSOES)
    _esperar(lambda: len(_do_abridor(registros)) == 1)
    assert _do_abridor(registros)[0]["resultado"] == "interrompido"
    envio = [e for e in registros if e.get("evento") == "envio"]
    assert len(envio) == 1 and envio[0]["erro"] == "cliente_caiu"
    # O pedido seguinte roda normal.
    r = _post(srv, codigo, PDF_DUAS_PAGINAS)
    corpo = r.read()
    assert r.status == 200 and r.getheader("X-Total-Paginas") == "2"
    assert r.getheader("X-Quadros-Sha256") == hashlib.sha256(corpo).hexdigest()
    _esperar(lambda: ab.em_uso() == 0 and _vazia(base.pasta))


def test_envio_lento_tem_prazo_total(subir, codigo, registros, tmp_path, monkeypatch):
    # Cada pedaço de 1 MiB sai em bem menos que o prazo por leitura (2 s), mas o envio
    # inteiro de 48 MB tem prazo total max(2 s, 48 MB / 16 MiB/s) = 3 s.
    monkeypatch.setattr(ServidorCaixa, "prazo_leitura_s", 2.0)
    monkeypatch.setattr(ServidorCaixa, "velocidade_minima_envio", 16 * 1024 * 1024)
    base = ExecutorFalso(["pronto:2"], tmp_path / "maquinas")
    ab = Abridor(_ExecutorGrande(base), LIMITES, registrar=registros.append)
    srv = subir(ab)
    s = _conectar(srv)
    s.sendall(_pedido_http(codigo, PDF_DUAS_PAGINAS))
    parar = threading.Event()
    recebidos = [0]

    def ler_devagar():   # cerca de 2 MiB/s
        s.settimeout(1.0)
        while not parar.is_set():
            try:
                pedaco = s.recv(64 * 1024)
            except socket.timeout:
                continue
            except OSError:
                return
            if not pedaco:
                return
            recebidos[0] += len(pedaco)
            time.sleep(len(pedaco) / (2 * 1024 * 1024))

    leitor = threading.Thread(target=ler_devagar, daemon=True)
    inicio = time.monotonic()
    leitor.start()
    _esperar(lambda: ab.em_uso() == 1, prazo_s=5.0)
    try:
        _esperar(lambda: ab.em_uso() == 0, prazo_s=8.0)
        decorrido = time.monotonic() - inicio
    finally:
        parar.set()
        leitor.join(5)
        s.close()
    assert 2.5 < decorrido < 7.0
    assert recebidos[0] < 48 * 1000 * 1000
    _esperar(lambda: _vazia(base.pasta) and _admissoes_livres(ab) == ADMISSOES)
    _esperar(lambda: any(e.get("evento") == "envio" for e in registros))
    envio = [e for e in registros if e.get("evento") == "envio"]
    assert envio[0]["erro"] == "cliente_caiu"
    _esperar(lambda: len(_do_abridor(registros)) == 1)
    assert _do_abridor(registros)[0]["resultado"] == "interrompido"


def test_envio_parado_tem_prazo(subir, codigo, registros, tmp_path, monkeypatch):
    # O cliente lê o começo e para de ler sem fechar: a escrita presa também tem prazo.
    monkeypatch.setattr(ServidorCaixa, "prazo_leitura_s", 2.0)
    monkeypatch.setattr(ServidorCaixa, "velocidade_minima_envio", 16 * 1024 * 1024)
    base = ExecutorFalso(["pronto:2"], tmp_path / "maquinas")
    ab = Abridor(_ExecutorGrande(base), LIMITES, registrar=registros.append)
    srv = subir(ab)
    s = _conectar(srv)
    try:
        s.sendall(_pedido_http(codigo, PDF_DUAS_PAGINAS))
        assert s.recv(10)
        _esperar(lambda: ab.em_uso() == 1, prazo_s=5.0)
        inicio = time.monotonic()
        _esperar(lambda: ab.em_uso() == 0, prazo_s=8.0)
        assert time.monotonic() - inicio < 5.0
    finally:
        s.close()
    _esperar(lambda: any(e.get("evento") == "envio" for e in registros))
    assert [e for e in registros if e.get("evento") == "envio"][0]["erro"] == "cliente_caiu"
    _esperar(lambda: _vazia(base.pasta) and _admissoes_livres(ab) == ADMISSOES)


def test_escrita_presa_no_fim_do_prazo_espera_so_o_que_falta(subir, codigo, registros, tmp_path,
                                                              monkeypatch):
    # Prazo total max(4 s, 48 MB / 16 MiB/s) = 4 s. O cliente lê a 2 MiB/s por 3 s e para
    # sem fechar. A escrita presa espera só o que falta do prazo total (cerca de 1 s):
    # a vaga volta perto de 4 s. Sem o `min(..., restante)`, a escrita esperaria os 4 s
    # inteiros do prazo de leitura, e a vaga só voltaria perto de 7 s.
    monkeypatch.setattr(ServidorCaixa, "prazo_leitura_s", 4.0)
    monkeypatch.setattr(ServidorCaixa, "velocidade_minima_envio", 16 * 1024 * 1024)
    base = ExecutorFalso(["pronto:2"], tmp_path / "maquinas")
    ab = Abridor(_ExecutorGrande(base), LIMITES, registrar=registros.append)
    srv = subir(ab)
    s = _conectar(srv, prazo=15.0)
    try:
        s.sendall(_pedido_http(codigo, PDF_DUAS_PAGINAS))
        primeiro = s.recv(64 * 1024)   # o prazo do envio já corre quando o primeiro byte chega
        inicio = time.monotonic()
        assert primeiro.startswith(b"HTTP/1.0 200")
        while time.monotonic() - inicio < 3.0:
            pedaco = s.recv(64 * 1024)
            assert pedaco
            time.sleep(len(pedaco) / (2 * 1024 * 1024))
        _esperar(lambda: ab.em_uso() == 0, prazo_s=10.0)
        liberou = time.monotonic() - inicio
    finally:
        s.close()
    assert liberou < 5.5
    _esperar(lambda: any(e.get("evento") == "envio" for e in registros))
    assert [e for e in registros if e.get("evento") == "envio"][0]["erro"] == "cliente_caiu"


def test_prazo_do_envio_no_padrao(subir, codigo, registros, tmp_path):
    assert servico.VELOCIDADE_MINIMA_ENVIO == 8 * 1024 * 1024
    assert ServidorCaixa.velocidade_minima_envio == servico.VELOCIDADE_MINIMA_ENVIO
    # Um cliente que lê rápido recebe tudo no padrão (48 MB, prazo de 30 s).
    base = ExecutorFalso(["pronto:2"], tmp_path / "maquinas")
    ab = Abridor(_ExecutorGrande(base), LIMITES, registrar=registros.append)
    srv = subir(ab)
    r = _post(srv, codigo, PDF_DUAS_PAGINAS, prazo=30.0)
    corpo = r.read()
    assert r.status == 200 and len(corpo) == int(r.getheader("Content-Length"))
    assert r.getheader("X-Quadros-Sha256") == hashlib.sha256(corpo).hexdigest()


def test_recusas_no_teto_saem_agregadas(subir, abridor, monkeypatch):
    monkeypatch.setattr(ServidorCaixa, "max_conexoes", 1)
    monkeypatch.setattr(ServidorCaixa, "prazo_cabecalho_s", 10.0)
    monkeypatch.setattr(servico, "INTERVALO_RECUSAS_S", 0.3)
    linhas = []
    srv = subir(abridor, registrar=linhas.append)
    calada = _conectar(srv)
    _esperar(lambda: srv.conexoes == 1)
    pedidos = []

    def recusar(vezes):
        for _ in range(vezes):
            with _conectar(srv) as recusada:
                resposta = _ler_ate_fechar(recusada)
            assert _status(resposta) == 503
            pedidos.append(_cabecalhos(resposta)["x-pedido"][0])

    recusar(2)   # um lote, a linha dele sai...
    _esperar(lambda: sum(e.get("conexoes_recusadas", 0) for e in linhas) == 2, prazo_s=3.0)
    recusar(3)   # ...e o lote seguinte cai noutro intervalo, com outro identificador
    _esperar(lambda: sum(e.get("conexoes_recusadas", 0) for e in linhas) == 5, prazo_s=3.0)
    agregadas = [e for e in linhas if e.get("erro") == "conexoes_demais"]
    assert 2 <= len(agregadas) <= 3
    assert len({e["pedido"] for e in agregadas}) == len(agregadas)
    for e in agregadas:
        assert e == {"evento": "recusa_http", "pedido": e["pedido"], "status": 503,
                     "erro": "conexoes_demais", "conexoes_recusadas": e["conexoes_recusadas"]}
        assert set(e) <= CAMPOS_DO_REGISTRO_HTTP and HEX32.fullmatch(e["pedido"])
    # O X-Pedido de cada 503 é o `pedido` da linha que o contou: um por intervalo.
    por_linha = {e["pedido"]: e["conexoes_recusadas"] for e in agregadas}
    assert set(pedidos) == set(por_linha)
    assert all(pedidos.count(p) == n for p, n in por_linha.items())
    calada.close()


class _RelatorQueNaoSobe(threading.Thread):
    def start(self):
        raise RuntimeError("can't start new thread")


def test_relator_que_nao_sobe_nao_derruba_a_recusa(subir, abridor, monkeypatch):
    monkeypatch.setattr(ServidorCaixa, "max_conexoes", 1)
    monkeypatch.setattr(ServidorCaixa, "prazo_cabecalho_s", 10.0)
    monkeypatch.setattr(servico, "INTERVALO_RECUSAS_S", 0.1)
    linhas = []
    srv = subir(abridor, registrar=linhas.append)
    calada = _conectar(srv)
    _esperar(lambda: srv.conexoes == 1)
    original = ServidorCaixa._criar_relator
    falhas = [2]

    def criar(self):
        if falhas[0] > 0:
            falhas[0] -= 1
            return _RelatorQueNaoSobe(target=lambda: None, daemon=True)
        return original(self)

    monkeypatch.setattr(ServidorCaixa, "_criar_relator", criar)
    for _ in range(3):   # as duas primeiras não sobem o relator; a terceira sobe
        with _conectar(srv) as recusada:
            assert _status(_ler_ate_fechar(recusada)) == 503
    # Nada se perde: a contagem das três sai quando o relator enfim sobe.
    _esperar(lambda: sum(e.get("conexoes_recusadas", 0) for e in linhas) == 3, prazo_s=3.0)
    calada.close()


def test_server_close_com_relator_que_nao_subiu(subir, abridor, monkeypatch):
    monkeypatch.setattr(ServidorCaixa, "max_conexoes", 1)
    monkeypatch.setattr(ServidorCaixa, "prazo_cabecalho_s", 10.0)
    monkeypatch.setattr(ServidorCaixa, "_criar_relator",
                        lambda self: _RelatorQueNaoSobe(target=lambda: None, daemon=True))
    srv = subir(abridor)
    calada = _conectar(srv)
    _esperar(lambda: srv.conexoes == 1)
    with _conectar(srv) as recusada:
        assert _status(_ler_ate_fechar(recusada)) == 503
    calada.close()
    srv.shutdown()
    srv.server_close()   # não levanta, mesmo sem relator rodando


def test_server_close_entre_criar_e_subir_o_relator(subir, abridor):
    # A janela entre `_criar_relator` e `start` (um server_close concorrente): o relator
    # existe e nunca rodou. Esperar por ele levantaria RuntimeError.
    srv = subir(abridor)
    srv.shutdown()
    srv._relator = threading.Thread(target=lambda: None, daemon=True)
    srv.server_close()


def test_registro_entupido_nao_trava_a_aceitacao(subir, abridor, monkeypatch):
    monkeypatch.setattr(ServidorCaixa, "max_conexoes", 1)
    monkeypatch.setattr(ServidorCaixa, "prazo_cabecalho_s", 10.0)
    monkeypatch.setattr(servico, "INTERVALO_RECUSAS_S", 0.1)
    soltar = threading.Event()
    chamadas = []

    def registrar_preso(evento):
        chamadas.append(evento)
        soltar.wait(10)

    srv = subir(abridor, registrar=registrar_preso)
    try:
        calada = _conectar(srv)
        _esperar(lambda: srv.conexoes == 1)
        inicio = time.monotonic()
        for _ in range(4):
            with _conectar(srv) as recusada:
                assert _status(_ler_ate_fechar(recusada)) == 503
            time.sleep(0.15)
        assert time.monotonic() - inicio < 3.0
        _esperar(lambda: len(chamadas) >= 1)   # o relator está preso no registrador
        assert all(e.get("erro") == "conexoes_demais" for e in chamadas)
        calada.close()
    finally:
        soltar.set()


def test_servidor_usa_os_limites_do_abridor(subir, abridor, codigo, tmp_path):
    lim = Limites(entrada_max_bytes=4096, simultaneos=1, espera_max=0)
    ab = Abridor(ExecutorFalso(["pronto:1"], tmp_path / "outras"), lim, registrar=[].append)
    assert ab.limites is lim
    with pytest.raises(AttributeError):
        ab.limites = LIMITES
    srv = subir(ab)
    assert srv.lim is lim
    with pytest.raises(TypeError):
        criar_servidor(ab, codigo, VERSAO, ("127.0.0.1", _porta_livre()), lim=LIMITES)
    assert abridor.limites is LIMITES


def test_codigo_nao_vaza(subir, codigo, registros, tmp_path):
    ex = ExecutorFalso(["pronto:1", "recusa:senha_de_abertura", "pronto:1"], tmp_path / "maquinas")
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    srv = subir(ab)
    outro = secrets.token_urlsafe(32).encode("ascii")
    respostas = []
    r = _post(srv, codigo, PDF_DUAS_PAGINAS)
    respostas.append(str(r.getheaders()).encode("latin-1") + r.read())
    assert r.status == 200
    r = _post(srv, codigo, PDF_DUAS_PAGINAS)
    respostas.append(str(r.getheaders()).encode("latin-1") + r.read())
    assert r.status == 422
    respostas.append(_cru(srv, _cabeca_http("POST", "/abrir", outro, [("Content-Length", "10")])))
    respostas.append(_cru(srv, _cabeca_http("GET", "/versao", outro)))
    respostas.append(_cru(srv, _cabeca_http("GET", "/versao", codigo)))
    respostas.append(_cru(srv, _cabeca_http("GET", "/saude", codigo)))
    respostas.append(_cru(srv, _cabeca_http("POST", "/abrir", codigo)))
    _esperar(lambda: len(_do_abridor(registros)) == 2)
    for segredo in (codigo, outro):
        for entrada in ex.entradas:
            assert segredo not in entrada
        for linha in registros:
            assert segredo.decode("ascii") not in json.dumps(linha)
            assert segredo.decode("ascii")[:16] not in json.dumps(linha)
        for resposta in respostas:
            assert segredo not in resposta


# Lições da revisão do serviço da leitura


def test_401_com_corpo_depois_do_cabecalho_ainda_chega(servidor, executor, registros):
    s = _conectar(servidor)
    s.sendall(b"POST /abrir HTTP/1.1\r\nHost: x\r\nContent-Length: 200000\r\n\r\n")
    primeiro = s.recv(64)
    assert primeiro.split(b" ")[1] == b"401"   # a resposta sai antes de o corpo chegar
    try:
        s.sendall(b"%PDF-" + bytes(200000 - 5))  # o corpo chega depois: é descartado
    except OSError:
        pass
    resposta = primeiro + _ler_ate_fechar(s)
    s.close()
    assert _status(resposta) == 401 and _json(resposta) == {"erro": "nao_autorizado"}
    assert executor.chamadas == 0
    assert [e["evento"] for e in _do_servico(registros)] == ["nao_autorizado"]


def test_401_com_corpo_junto_do_cabecalho_ainda_chega(servidor, executor):
    corpo = b"%PDF-" + bytes(300000)
    resposta = _cru(servidor, _cabeca_http("POST", "/abrir", None, [("Content-Length", str(len(corpo)))])
                    + corpo)
    assert _status(resposta) == 401 and _json(resposta) == {"erro": "nao_autorizado"}
    assert executor.chamadas == 0


def test_401_descarte_tem_teto_de_tempo(subir, abridor, monkeypatch):
    monkeypatch.setattr(servico, "DRENO_S", 0.5)
    srv = subir(abridor)
    s = _conectar(srv)
    s.sendall(b"POST /abrir HTTP/1.1\r\nHost: x\r\nContent-Length: 999999\r\n\r\n")
    resposta = _ler_ate_fechar(s)   # a escrita fecha logo depois da resposta
    assert _status(resposta) == 401
    # O cliente nunca manda o corpo nem fecha: a caixa larga a conexão no fim do prazo.
    inicio = time.monotonic()
    _esperar(lambda: srv.conexoes == 0, prazo_s=3.0)
    assert time.monotonic() - inicio < 1.5
    s.close()


def test_401_descarte_tem_teto_de_bytes(subir, abridor, monkeypatch):
    monkeypatch.setattr(servico, "DRENO_S", 30.0)
    monkeypatch.setattr(servico, "DRENO_BYTES", 64 * 1024)
    srv = subir(abridor)
    s = _conectar(srv)
    s.sendall(b"POST /abrir HTTP/1.1\r\nHost: x\r\nContent-Length: 99999999\r\n\r\n")
    assert _status(_ler_ate_fechar(s)) == 401

    def mandar():
        try:
            for _ in range(64):
                s.sendall(bytes(64 * 1024))
        except OSError:
            pass

    linha = threading.Thread(target=mandar, daemon=True)
    linha.start()
    _esperar(lambda: srv.conexoes == 0, prazo_s=3.0)
    s.close()
    linha.join(5)


def test_descarte_nao_guarda_nem_interpreta(subir, abridor, executor, codigo, registros):
    srv = subir(abridor)
    s = _conectar(srv)
    s.sendall(b"POST /abrir HTTP/1.1\r\nHost: x\r\nContent-Length: 2000\r\n\r\n")
    assert _status(_ler_ate_fechar(s)) == 401
    # O que chega depois parece outro pedido, autorizado: não é atendido.
    try:
        s.sendall(_pedido_http(codigo, PDF_DUAS_PAGINAS))
    except OSError:
        pass
    s.close()
    _esperar(lambda: srv.conexoes == 0)
    assert executor.chamadas == 0
    assert [e["evento"] for e in registros] == ["nao_autorizado"]


def test_recusa_com_corpo_ainda_chega(servidor, codigo, executor):
    corpo = b"%PDF-" + bytes(300000)
    resposta = _cru(servidor, _cabeca_http("POST", "/abrir", codigo) + corpo)
    assert _status(resposta) == 411 and _json(resposta) == {"erro": "content_length"}
    assert executor.chamadas == 0


@pytest.mark.parametrize("valor", ["1_000", "+5", "-1", "0x10", "1e3", "10 ", "1,0", "", "²",
                                   "١٠".encode("utf-8").decode("latin-1"), "10, 10", "5.0"])
def test_content_length_fora_do_formato_411(servidor, codigo, executor, valor):
    cabeca = _cabeca_http("POST", "/abrir", codigo, [("Content-Length", valor)])
    resposta = _cru(servidor, cabeca)
    assert _status(resposta) == 411 and _json(resposta) == {"erro": "content_length"}
    assert executor.chamadas == 0


def test_content_length_repetido_411(servidor, codigo, executor):
    cabeca = _cabeca_http("POST", "/abrir", codigo, [("Content-Length", "10"), ("Content-Length", "10")])
    resposta = _cru(servidor, cabeca)
    assert _status(resposta) == 411 and executor.chamadas == 0


@pytest.mark.parametrize("te", ["chunked", "identity", "gzip, chunked", ""])
def test_transfer_encoding_com_content_length_411(servidor, codigo, executor, te):
    cabeca = _cabeca_http("POST", "/abrir", codigo, [("Content-Length", "5"), ("Transfer-Encoding", te)])
    resposta = _cru(servidor, cabeca + b"%PDF-")
    assert _status(resposta) == 411 and executor.chamadas == 0


def test_content_length_gigante_422_sem_ler(servidor, codigo, executor):
    for valor in ("9" * 30, "9" * 5000, "0" * 100 + str(LIMITES.entrada_max_bytes + 1)):
        resposta = _cru(servidor, _cabeca_http("POST", "/abrir", codigo, [("Content-Length", valor)]))
        assert _status(resposta) == 422 and _json(resposta) == {"recusa": "grande_demais"}
    assert executor.chamadas == 0


def test_exatamente_no_limite_vai_ao_abridor(subir, codigo, registros, tmp_path):
    lim = Limites(entrada_max_bytes=2048)
    ex = ExecutorFalso(["pronto:1"], tmp_path / "maquinas")
    srv = subir(Abridor(ex, lim, registrar=registros.append))   # o teto vem do abridor
    pdf = b"%PDF-1.7\n" + bytes(2048 - 9)
    r = _post(srv, codigo, pdf)
    r.read()
    assert r.status == 200
    resposta = _cru(srv, _cabeca_http("POST", "/abrir", codigo, [("Content-Length", "2049")]))
    assert _status(resposta) == 422 and _json(resposta) == {"recusa": "grande_demais"}
    assert ex.chamadas == 1


def test_content_length_zero_vai_ao_abridor(servidor, codigo, executor):
    resposta = _cru(servidor, _cabeca_http("POST", "/abrir", codigo, [("Content-Length", "0")]))
    assert _status(resposta) == 422 and _json(resposta) == {"recusa": "tipo_nao_aceito"}
    assert executor.chamadas == 0


def test_tipo_nao_aceito_sem_maquina(servidor, codigo, executor, abridor):
    r = _post(servidor, codigo, b"PK\x03\x04 isto nao e um pdf")
    assert r.status == 422 and json.loads(r.read()) == {"recusa": "tipo_nao_aceito"}
    assert executor.chamadas == 0
    # O `liberar` vem no `finally` do serviço, logo depois de a resposta sair.
    _esperar(lambda: _admissoes_livres(abridor) == ADMISSOES)


def test_cabecalho_gotejando_tem_prazo_total(subir, abridor, registros, monkeypatch):
    monkeypatch.setattr(ServidorCaixa, "prazo_cabecalho_s", 1.0)
    srv = subir(abridor)
    s = _conectar(srv)
    inicio = time.monotonic()
    s.sendall(b"POST /abrir HTTP/1.1\r\nHost: x\r\nX-Lento: ")
    resposta = b""
    while time.monotonic() - inicio < 8.0:
        try:
            s.sendall(b"a")   # um byte a cada 0,1 s: nenhuma leitura isolada passa do prazo
        except OSError:
            break
        try:
            s.settimeout(0.1)
            pedaco = s.recv(4096)
            if not pedaco:
                break
            resposta += pedaco
        except socket.timeout:
            continue
        except OSError:
            break
    decorrido = time.monotonic() - inicio
    s.close()
    assert decorrido < 3.0
    assert resposta == b"" or _status(resposta) == 408
    _esperar(lambda: any(e.get("status") == 408 for e in registros))
    recusa = [e for e in _do_servico(registros) if e.get("status") == 408]
    assert recusa[0]["erro"] == "prazo_esgotado" and HEX32.fullmatch(recusa[0]["pedido"])


def test_conexao_calada_fecha_no_prazo(subir, abridor, registros, monkeypatch):
    monkeypatch.setattr(ServidorCaixa, "prazo_cabecalho_s", 0.5)
    srv = subir(abridor)
    s = _conectar(srv)
    inicio = time.monotonic()
    assert _ler_ate_fechar(s, prazo=5.0) == b""
    s.close()
    assert time.monotonic() - inicio < 2.5
    assert _do_servico(registros) == []


def test_prazo_do_cabecalho_e_proprio_e_curto(subir, abridor, codigo, monkeypatch):
    assert servico.PRAZO_CABECALHO_S == 5.0 and ServidorCaixa.prazo_cabecalho_s == 5.0
    assert ServidorCaixa.prazo_leitura_s == 30.0
    # Com o prazo de leitura no padrão (30 s), quem decide a cabeça é o prazo dela.
    monkeypatch.setattr(ServidorCaixa, "prazo_cabecalho_s", 0.5)
    srv = subir(abridor)
    s = _conectar(srv)
    s.sendall(b"GET /saude HTTP/1.1\r\nHost: x\r\n")
    inicio = time.monotonic()
    resposta = _ler_ate_fechar(s, prazo=10.0)
    s.close()
    assert time.monotonic() - inicio < 2.5
    assert _status(resposta) == 408
    # O corpo continua com o prazo dele: uma pausa maior que o da cabeça não corta o corpo.
    s = _conectar(srv)
    s.sendall(_cabeca_http("POST", "/abrir", codigo, [("Content-Length", str(len(PDF_DUAS_PAGINAS)))]))
    time.sleep(1.0)
    s.sendall(PDF_DUAS_PAGINAS)
    resposta = _ler_ate_fechar(s, prazo=10.0)
    s.close()
    assert _status(resposta) == 200


def test_cabecalho_grande_431(servidor, codigo, executor, registros):
    grande = b"GET /saude HTTP/1.1\r\nX-Grande: " + b"a" * (16 * 1024) + b"\r\n\r\n"
    inicio = time.monotonic()
    resposta = _cru(servidor, grande)
    assert time.monotonic() - inicio < 2.0
    assert resposta == b"" or (_status(resposta) == 431 and _json(resposta) == {"erro": "pedido_invalido"})
    _esperar(lambda: any(e.get("status") == 431 for e in registros))
    # Sem a linha vazia, passar do teto também recusa.
    sem_fim = b"POST /abrir HTTP/1.1\r\n" + b"X-A: b\r\n" * 2100
    assert len(sem_fim) > 16 * 1024
    resposta = _cru(servidor, sem_fim)
    assert resposta == b"" or _status(resposta) == 431
    assert executor.chamadas == 0


def test_cabecalho_no_teto_passa(servidor):
    cabeca = b"GET /saude HTTP/1.1\r\nHost: x\r\n"
    folga = 16 * 1024 - len(cabeca) - len(b"X-Folga: \r\n\r\n")
    pedido = cabeca + b"X-Folga: " + b"a" * folga + b"\r\n\r\n"
    assert len(pedido) == 16 * 1024
    assert _status(_cru(servidor, pedido)) == 200


def test_teto_de_conexoes(subir, abridor, registros, monkeypatch):
    monkeypatch.setattr(ServidorCaixa, "max_conexoes", 2)
    monkeypatch.setattr(ServidorCaixa, "prazo_cabecalho_s", 10.0)
    monkeypatch.setattr(servico, "INTERVALO_RECUSAS_S", 0.2)
    srv = subir(abridor)
    caladas = [_conectar(srv), _conectar(srv)]
    _esperar(lambda: srv.conexoes == 2)
    inicio = time.monotonic()
    with _conectar(srv) as terceira:   # nada é mandado: a recusa sai na hora da conexão
        resposta = _ler_ate_fechar(terceira)
    assert time.monotonic() - inicio < 2.0
    assert _status(resposta) == 503 and _json(resposta) == {"erro": "conexoes_demais"}
    _esperar(lambda: any(e.get("erro") == "conexoes_demais" for e in registros))
    for s in caladas:
        s.close()
    _esperar(lambda: srv.conexoes == 0)
    r, corpo = _get(srv, "/saude")
    assert r.status == 200


def test_corpo_curto_400_e_libera(servidor, codigo, executor, abridor):
    s = _conectar(servidor)
    s.sendall(_cabeca_http("POST", "/abrir", codigo, [("Content-Length", "100")]) + b"%PDF-1.7\n")
    s.shutdown(socket.SHUT_WR)
    resposta = _ler_ate_fechar(s)
    s.close()
    assert _status(resposta) == 400 and _json(resposta) == {"erro": "corpo_incompleto"}
    assert executor.chamadas == 0
    _esperar(lambda: _admissoes_livres(abridor) == ADMISSOES)


def test_corpo_gotejando_tem_prazo_total(subir, abridor, executor, codigo, registros, monkeypatch):
    monkeypatch.setattr(ServidorCaixa, "prazo_corpo_s", 1.0)
    srv = subir(abridor)
    s = _conectar(srv)
    s.sendall(_cabeca_http("POST", "/abrir", codigo, [("Content-Length", "1000")]) + b"%PDF-")
    inicio = time.monotonic()
    resposta = b""
    while time.monotonic() - inicio < 8.0:
        try:
            s.sendall(b"a")
        except OSError:
            break
        try:
            s.settimeout(0.1)
            pedaco = s.recv(4096)
            if not pedaco:
                break
            resposta += pedaco
        except socket.timeout:
            continue
        except OSError:
            break
    decorrido = time.monotonic() - inicio
    s.close()
    assert decorrido < 3.0
    assert resposta == b"" or _status(resposta) == 408
    assert executor.chamadas == 0
    _esperar(lambda: _admissoes_livres(abridor) == ADMISSOES)
    _esperar(lambda: any(e.get("erro") == "prazo_esgotado" for e in registros))


def test_sem_vaga_503(subir, codigo, registros, tmp_path):
    evento = threading.Event()
    ex = ExecutorFalso(["nao_morreu", "pronto:1"], tmp_path / "maquinas", bloquear=evento)
    lim = Limites(simultaneos=1, espera_max=1)
    ab = Abridor(ex, lim, registrar=registros.append)
    srv = subir(ab)
    resultados = {}

    def pedir(nome):
        r = _post(srv, codigo, PDF_DUAS_PAGINAS, prazo=30.0)
        resultados[nome] = (r.status, json.loads(r.read()))

    a = threading.Thread(target=pedir, args=("a",), daemon=True)
    a.start()
    _esperar(lambda: ab.em_uso() == 1)
    b = threading.Thread(target=pedir, args=("b",), daemon=True)
    b.start()
    _esperar(lambda: ab.na_fila() == 1)
    evento.set()
    a.join(10)
    b.join(10)
    assert resultados["a"] == (422, {"recusa": "nao_abriu"})
    assert resultados["b"] == (503, {"erro": "sem_vaga"})
    assert ab.em_quarentena() == 1 and _vazia(ex.pasta)
    # Sem vaga nenhuma, o pedido seguinte nem é admitido.
    resposta = _cru(srv, _cabeca_http("POST", "/abrir", codigo, [("Content-Length", "10")]))
    assert _status(resposta) == 503 and _json(resposta) == {"erro": "fila_cheia"}
    r, corpo = _get(srv, "/saude")
    assert json.loads(corpo)["em_quarentena"] == 1
    assert _admissoes_livres(ab) == 0


def test_liberar_so_depois_de_admitir(subir, codigo, registros, tmp_path):
    ex = ExecutorFalso(["pronto:1", "recusa:senha_de_abertura"], tmp_path / "maquinas")
    lim = Limites(simultaneos=1, espera_max=0)
    ab = _AbridorEspiao(ex, lim, registrar=registros.append)
    srv = subir(ab)
    status = []
    status.append(_status(_cru(srv, _cabeca_http("POST", "/abrir", None, [("Content-Length", "10")]))))
    status.append(_status(_cru(srv, _cabeca_http("POST", "/abrir", codigo))))
    status.append(_status(_cru(srv, _cabeca_http("POST", "/abrir", codigo, [("Content-Length", "9" * 20)]))))
    status.append(_status(_cru(srv, _cabeca_http("GET", "/abrir", codigo))))
    status.append(_status(_cru(srv, _cabeca_http("GET", "/nada", codigo))))
    status.append(_status(_cru(srv, _cabeca_http("GET", "/versao", codigo))))
    status.append(_status(_cru(srv, _cabeca_http("GET", "/saude"))))
    s = _conectar(srv)
    s.sendall(_cabeca_http("POST", "/abrir", codigo, [("Content-Length", "100")]) + b"%PDF")
    s.shutdown(socket.SHUT_WR)
    status.append(_status(_ler_ate_fechar(s)))
    s.close()
    status.append(_status(_cru(srv, _pedido_http(codigo, PDF_DUAS_PAGINAS))))
    status.append(_status(_cru(srv, _pedido_http(codigo, PDF_DUAS_PAGINAS))))
    assert status == [401, 411, 422, 405, 404, 200, 200, 400, 200, 422]
    _esperar(lambda: ab.passos.count("liberar") == 3)
    assert ab.passos.count("admitir") == 3 and "recusou" not in ab.passos
    # Fila cheia: admitir falso e nenhum liberar a mais.
    assert ab.admitir()
    antes = len(ab.passos)
    assert _status(_cru(srv, _pedido_http(codigo, PDF_DUAS_PAGINAS))) == 503
    assert ab.passos[antes:] == ["recusou"]
    ab.liberar()
    saldo = 0
    for passo in ab.passos:
        saldo += {"admitir": 1, "liberar": -1, "recusou": 0}[passo]
        assert saldo >= 0
    assert saldo == 0


def test_erro_interno_500(subir, codigo, registros, tmp_path):
    ex = ExecutorFalso(["pronto:1"], tmp_path / "maquinas")
    ab = _AbridorQueQuebra(ex, LIMITES, registrar=registros.append)
    srv = subir(ab)
    r = _post(srv, codigo, PDF_DUAS_PAGINAS)
    assert r.status == 500 and json.loads(r.read()) == {"erro": "interno"}
    _esperar(lambda: _admissoes_livres(ab) == ADMISSOES)
    assert any(e.get("erro") == "interno" and e.get("status") == 500 for e in registros)
    for linha in registros:
        assert "falha de teste" not in json.dumps(linha)


def test_quadros_divergentes_cortam_a_resposta(subir, codigo, registros, tmp_path):
    ex = ExecutorFalso(["pronto:2"], tmp_path / "maquinas")
    ab = _AbridorQueEstraga(ex, LIMITES, registrar=registros.append)
    srv = subir(ab)
    r = _post(srv, codigo, PDF_DUAS_PAGINAS)
    assert r.status == 200
    with pytest.raises(http.client.IncompleteRead):
        r.read()
    _esperar(lambda: ab.em_uso() == 0 and _vazia(ex.pasta))
    _esperar(lambda: _admissoes_livres(ab) == ADMISSOES)
    _esperar(lambda: len(_do_abridor(registros)) == 1)
    assert _do_abridor(registros)[0]["resultado"] == "interrompido"
    envio = [e for e in registros if e.get("evento") == "envio"]
    assert envio[0]["erro"] == "quadros_divergentes"


def test_quadros_divergentes_com_varios_pedacos(subir, codigo, registros, tmp_path):
    base = ExecutorFalso(["pronto:2"], tmp_path / "maquinas")
    ab = _AbridorQueEstraga(_ExecutorGrande(base, paginas=2, lado=1000), LIMITES,
                            registrar=registros.append)
    srv = subir(ab)
    r = _post(srv, codigo, PDF_DUAS_PAGINAS, prazo=30.0)
    assert r.status == 200
    tamanho = int(r.getheader("Content-Length"))
    assert tamanho % servico.PEDACO != 0 and tamanho > 2 * servico.PEDACO
    with pytest.raises(http.client.IncompleteRead) as erro:
        r.read()
    # Tudo menos o último pedaço chegou: o último, onde o SHA-256 diverge, nunca sai.
    assert len(erro.value.partial) == (tamanho // servico.PEDACO) * servico.PEDACO
    _esperar(lambda: ab.em_uso() == 0 and _vazia(base.pasta))


def test_metodos_e_caminhos(servidor, codigo, executor):
    casos = [
        (_cabeca_http("GET", "/abrir", codigo), 405, {"erro": "metodo_nao_permitido"}, "POST"),
        (_cabeca_http("PUT", "/abrir", codigo, [("Content-Length", "0")]), 405,
         {"erro": "metodo_nao_permitido"}, "POST"),
        (_cabeca_http("POST", "/versao", codigo, [("Content-Length", "0")]), 405,
         {"erro": "metodo_nao_permitido"}, "GET"),
        (_cabeca_http("POST", "/saude", None, [("Content-Length", "0")]), 405,
         {"erro": "metodo_nao_permitido"}, "GET"),
        (_cabeca_http("GET", "/nada", codigo), 404, {"erro": "nao_encontrado"}, None),
        (_cabeca_http("GET", "/abrir/", codigo), 404, {"erro": "nao_encontrado"}, None),
        (_cabeca_http("GET", "/saude?x=1", codigo), 404, {"erro": "nao_encontrado"}, None),
        (_cabeca_http("GET", "/nada"), 401, {"erro": "nao_autorizado"}, None),
        (_cabeca_http("GET", "/abrir"), 401, {"erro": "nao_autorizado"}, None),
    ]
    for pedido, esperado, corpo, permitido in casos:
        resposta = _cru(servidor, pedido)
        assert _status(resposta) == esperado and _json(resposta) == corpo
        if permitido is not None:
            assert _cabecalhos(resposta)["allow"] == [permitido]
    assert executor.chamadas == 0


def test_erros_nao_ecoam_o_pedido(servidor, codigo, registros):
    marca = "M4RC4x9q"
    casos = [
        _cabeca_http("GET", "/" + marca),
        _cabeca_http("GET", "/" + marca, codigo),
        _cabeca_http(marca, "/abrir", codigo),
        _cabeca_http("GET", "/saude", None, versao="HTTP/" + marca),
        _cabeca_http("GET", "/saude", None, versao="HTTP/1.1 " + marca),
        _cabeca_http("GET", "/saude", None, versao="HTTP/9." + marca),
        _cabeca_http("GET", "/saude", None, versao="HTTP/2.0"),
        _cabeca_http("POST", "/abrir", codigo, [("Content-Length", marca)]),
        _cabeca_http("POST", "/abrir", codigo, [("Transfer-Encoding", marca)]),
        _cabeca_http("POST", "/abrir", None, [("Authorization", "Bearer " + marca)]),
        _pedido_http(codigo, b"%PD " + marca.encode("ascii")),
        ("GET /saude " + marca + "\r\n\r\n").encode("ascii"),
        (marca + "\r\n\r\n").encode("ascii"),
        b"\r\n\r\n",
        (marca + " / HTTP/1.1\r\n" + marca + "\r\n\r\n").encode("ascii"),
    ]
    for pedido in casos:
        resposta = _cru(servidor, pedido)
        assert resposta, pedido
        assert marca.encode("ascii") not in resposta, pedido
        assert _status(resposta) in (400, 401, 404, 405, 411, 422, 505), pedido
        assert set(_json(resposta)) <= {"erro", "recusa"}
    for linha in registros:
        assert marca not in json.dumps(linha)


def test_registros_do_servico(servidor, codigo, registros):
    _cru(servidor, _cabeca_http("POST", "/abrir", None, [("Content-Length", "10")]))
    _cru(servidor, _cabeca_http("POST", "/abrir", codigo))
    _cru(servidor, _cabeca_http("POST", "/abrir", codigo, [("Content-Length", "9" * 12)]))
    _cru(servidor, _cabeca_http("GET", "/nada", codigo))
    _cru(servidor, b"lixo\r\n\r\n")
    r = _post(servidor, codigo, PDF_DUAS_PAGINAS, pedido="reg-1")
    r.read()
    _esperar(lambda: any(e.get("evento") == "envio" for e in registros))
    linhas = _do_servico(registros)
    assert [(e["evento"], e["status"]) for e in linhas] == [
        ("nao_autorizado", 401), ("recusa_http", 411), ("recusa_http", 422), ("recusa_http", 404),
        ("recusa_http", 400), ("envio", 200)]
    for e in linhas:
        assert set(e) <= CAMPOS_DO_REGISTRO_HTTP and {"evento", "pedido", "status"} <= set(e)
        assert isinstance(e["status"], int)
        for chave in ("bytes_entrada", "bytes_saida", "ms_envio"):
            assert chave not in e or isinstance(e[chave], int)
    assert linhas[0] == {"evento": "nao_autorizado", "pedido": linhas[0]["pedido"], "status": 401}
    assert HEX32.fullmatch(linhas[0]["pedido"])
    assert linhas[1]["erro"] == "content_length"
    assert linhas[2]["erro"] == "grande_demais" and linhas[2]["bytes_entrada"] == int("9" * 12)
    assert linhas[3]["erro"] == "nao_encontrado" and linhas[4]["erro"] == "pedido_invalido"
    assert linhas[5]["pedido"] == "reg-1" and isinstance(linhas[5]["ms_envio"], int)


def test_registrador_padrao_e_a_saida_padrao(subir, abridor, capsys):
    srv = subir(abridor, registrar=None)
    resposta = _cru(srv, _cabeca_http("GET", "/versao"))
    assert _status(resposta) == 401
    linhas = [json.loads(linha) for linha in capsys.readouterr().out.splitlines() if linha.strip()]
    assert [linha["evento"] for linha in linhas] == ["nao_autorizado"]


def test_saude_conta_em_uso_e_fila(subir, codigo, registros, tmp_path):
    evento = threading.Event()
    ex = ExecutorFalso(["pronto:1"], tmp_path / "maquinas", bloquear=evento)
    lim = Limites(simultaneos=1, espera_max=2)
    ab = Abridor(ex, lim, registrar=registros.append)
    srv = subir(ab)
    linhas = [threading.Thread(target=lambda: _post(srv, codigo, PDF_DUAS_PAGINAS, prazo=30.0).read(),
                               daemon=True) for _ in range(2)]
    for linha in linhas:
        linha.start()
    _esperar(lambda: ab.em_uso() == 1 and ab.na_fila() == 1)
    r, corpo = _get(srv, "/saude")
    assert json.loads(corpo) == {"estado": "ok", "em_uso": 1, "na_fila": 1, "em_quarentena": 0}
    evento.set()
    for linha in linhas:
        linha.join(10)
    _esperar(lambda: ab.em_uso() == 0)


# Configuração


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "::ffff:0.0.0.0", "0:0:0:0:0:0:0:0", "::0",
                                  "", "0", "localhost", "0.0.0.0 ", " 127.0.0.1", "000.000.000.000",
                                  "::%1", None, 127, b"127.0.0.1"])
def test_endereco_qualquer_ou_invalido_recusado(abridor, codigo, host):
    with pytest.raises(ValueError):
        criar_servidor(abridor, codigo, VERSAO, (host, _porta_livre()))


def test_ipv4_mapeado_recusado_tambem_no_python_3_10():
    # No 3.10, IPv6Address("::ffff:0.0.0.0").is_unspecified é falso (do 3.13 em diante,
    # a propriedade olha o IPv4 mapeado). A conferência não pode depender disso.
    import ipaddress
    import types
    como_no_3_10 = types.SimpleNamespace(is_unspecified=False,
                                         ipv4_mapped=ipaddress.IPv4Address("0.0.0.0"))
    assert servico._qualquer_endereco(como_no_3_10)
    outro = types.SimpleNamespace(is_unspecified=False, ipv4_mapped=ipaddress.IPv4Address("10.0.0.1"))
    assert not servico._qualquer_endereco(outro)
    assert not servico._qualquer_endereco(ipaddress.ip_address("127.0.0.1"))


@pytest.mark.parametrize("porta", [0, -1, 65536, "8090", True, 8090.0, None])
def test_porta_recusada(abridor, codigo, porta):
    with pytest.raises(ValueError):
        criar_servidor(abridor, codigo, VERSAO, ("127.0.0.1", porta))


@pytest.mark.parametrize("endereco", [("127.0.0.1",), ("127.0.0.1", 8090, 0, 0), "127.0.0.1:8090", None])
def test_endereco_fora_do_formato(abridor, codigo, endereco):
    with pytest.raises(ValueError):
        criar_servidor(abridor, codigo, VERSAO, endereco)


def test_endereco_padrao_nao_e_qualquer():
    padrao = inspect.signature(criar_servidor).parameters["endereco"].default
    assert padrao == ("127.0.0.1", 8090)


def test_codigo_conferido_na_criacao(abridor):
    for ruim in (b"", b"a" * 31, "a" * 40, b"a" * 39 + b"!", None):
        with pytest.raises(CodigoInvalido):
            criar_servidor(abridor, ruim, VERSAO, ("127.0.0.1", _porta_livre()))


def test_versao_conferida_na_criacao(abridor, codigo):
    ruins = [
        {"isolamento": "microvm"},
        {"versao": "0123", "isolamento": "microvm"},
        {"versao": "0123456789ABCDEF", "isolamento": "microvm"},
        {"versao": "0123456789abcdef"},
        {"versao": "0123456789abcdef", "isolamento": "processo"},
        {"versao": "0123456789abcdef", "isolamento": "microvm", "x": object()},
        {"versao": "0123456789abcdef", "isolamento": "microvm", "x": float("nan")},
        {"versao": "0123456789abcdef", "isolamento": "microvm", "x": "a" + codigo.decode("ascii")},
        ["versao"],
        None,
    ]
    for versao in ruins:
        with pytest.raises(ValueError):
            criar_servidor(abridor, codigo, versao, ("127.0.0.1", _porta_livre()))


def test_versao_e_copiada_na_criacao(subir, abridor, codigo):
    versao = dict(VERSAO)
    srv = subir(abridor, versao=versao)
    versao["isolamento"] = "nenhum"
    r, corpo = _get(srv, "/versao", codigo)
    assert json.loads(corpo)["isolamento"] == "microvm"


def test_servidor_e_threading_http_server(servidor):
    from http.server import ThreadingHTTPServer
    assert isinstance(servidor, ThreadingHTTPServer)
    assert servidor.daemon_threads is True
    assert ServidorCaixa.prazo_leitura_s == 30.0 and ServidorCaixa.prazo_cabecalho_s == 5.0
    assert servico.INTERVALO_RECUSAS_S == 1.0
    assert servico.TETO_CABECALHOS == 16 * 1024 and servico.PEDACO == 1024 * 1024
