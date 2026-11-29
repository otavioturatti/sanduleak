"""Tarefa 10 do módulo: o serviço HTTP que a aplicação chama (seção 8.2 do desenho; R28, R37, R39).

Sobe `criar_servidor` em 127.0.0.1, numa porta sorteada, com a caixa falsa e a leitura falsa, e fala
com ele por http.client e por soquete. Só os PDFs fictícios do lote L-20261121-04, lidos como bytes.
As fixtures e os ajudantes daqui servem também a test_consulta.py e a test_conformidade_do_modulo.py.
"""
from __future__ import annotations

import pytest

pytest.importorskip("cryptography", reason="requer cryptography")

import dataclasses  # noqa: E402
import hashlib  # noqa: E402
import http.client  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import secrets  # noqa: E402
import shutil  # noqa: E402
import socket  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import uuid  # noqa: E402

from ia.contrato.conformidade import ROTAS_DO_ORIGINAL, mudancas_proibidas  # noqa: E402
from ia.contrato.esquema import (LIMITE_DE_BYTES, validar_catalogo, validar_consulta, validar_saude,  # noqa: E402
                                 validar_versao)
from ia.modulo import VERSAO, registro, servico  # noqa: E402
from ia.modulo.configuracao import Configuracao  # noqa: E402
from ia.modulo.testes.conftest import PASTA_DOS_LAUDOS, esperar_que  # noqa: E402
from ia.modulo.testes.falsos import EXEMPLO_DO_CATALOGO, VERSAO_DA_CAIXA_FALSA  # noqa: E402

SETE_ROTAS = ("POST /leituras", "GET /leituras/{protocolo}", "GET /leituras/{protocolo}/paginas/{n}.png",
              "GET /leituras/{protocolo}/copia-limpa.pdf", "GET /catalogo", "GET /versao", "GET /saude")
TIPO_JSON = "application/json; charset=utf-8"


# Ajudantes.

@dataclasses.dataclass
class Resposta:
    status: int
    cabecalhos: dict  # nomes em minúsculas
    corpo: bytes

    def json(self) -> object:
        return json.loads(self.corpo.decode("utf-8"))


@dataclasses.dataclass
class Modulo:
    comandante: object
    servidor: object
    codigo: str
    registros: list
    linha: threading.Thread
    desligado: bool = False

    @property
    def porta(self) -> int:
        return self.servidor.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.porta}"

    def desligar(self) -> None:
        """Fecha a porta e para o comandante (um reinício do módulo sobe outro sobre a mesma guarda)."""
        if self.desligado:
            return
        self.desligado = True
        self.servidor.shutdown()
        self.servidor.server_close()
        self.linha.join(5)
        self.comandante.parar(esperar_s=2)


@pytest.fixture
def subir_modulo(iniciar_comandante, codigo, caixa_falsa, leitura_falsa, tmp_path):
    """Fábrica de módulos de pé: comandante (com `retomar` e `iniciar`) e serviço numa porta sorteada.

    Os campos de `Limites` passados por nome trocam os de teste. Os registros do comandante e do serviço
    vão para `registros` (uma lista de dicionários, antes da lista branca).
    """
    codigo_do_app = secrets.token_urlsafe(48)
    subidos: list[Modulo] = []

    def subir(**limites) -> Modulo:
        registros: list = []
        c = iniciar_comandante(registrar=registros.append, **limites)
        config = Configuracao(endereco="127.0.0.1", porta=0, pasta=tmp_path / "guarda", caixa=caixa_falsa.endereco,
                              leitura=leitura_falsa.endereco, codigo_app=codigo_do_app, codigo_caixa=codigo,
                              codigo_leitura=codigo, chave_mestra=secrets.token_bytes(32))
        servidor = servico.criar_servidor(config, c)
        servidor.registrar = registros.append
        linha = threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        linha.start()
        m = Modulo(c, servidor, codigo_do_app, registros, linha)
        subidos.append(m)
        return m

    yield subir
    for m in subidos:
        m.desligar()


@pytest.fixture
def modulo_de_pe(subir_modulo) -> Modulo:
    return subir_modulo()


@pytest.fixture
def laudos_em_pasta(tmp_path):
    """Dois PDFs fictícios do lote copiados para uma pasta própria (a conformidade envia todos os da pasta)."""
    caminhos = sorted(PASTA_DOS_LAUDOS.glob("*.pdf"))[:2] if PASTA_DOS_LAUDOS.is_dir() else []
    if len(caminhos) < 2:
        pytest.skip("requer laudos fictícios do repositório")
    pasta = tmp_path / "laudos"
    pasta.mkdir()
    for caminho in caminhos:
        shutil.copyfile(caminho, pasta / caminho.name)
    return pasta


def sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def pedir(m: Modulo, metodo: str, caminho: str, corpo=None, cabecalhos=(), *, codigo=True, tamanho=None,
          prazo_s: float = 30) -> Resposta:
    """Uma chamada numa conexão nova. `codigo`: True (o certo), False (sem) ou o valor de Authorization.

    `corpo` são bytes ou um iterável de pedaços (com `tamanho`); o Content-Length vai sempre que há corpo.
    """
    conexao = http.client.HTTPConnection("127.0.0.1", m.porta, timeout=prazo_s)
    try:
        conexao.putrequest(metodo, caminho, skip_accept_encoding=True)
        if codigo is True:
            conexao.putheader("Authorization", f"Bearer {m.codigo}")
        elif codigo:
            conexao.putheader("Authorization", codigo)
        for nome, valor in cabecalhos:
            conexao.putheader(nome, valor)
        if corpo is not None:
            conexao.putheader("Content-Length", str(len(corpo) if tamanho is None else tamanho))
        conexao.endheaders(corpo)
        resposta = conexao.getresponse()
        return Resposta(resposta.status, {n.lower(): v for n, v in resposta.getheaders()}, resposta.read())
    finally:
        conexao.close()


def enviar(m: Modulo, dados: bytes, conta: str | None = None, cabecalhos=()) -> str:
    """POST /leituras com o código e uma Conta: 202 com protocolo. Devolve o protocolo."""
    r = pedir(m, "POST", "/leituras", dados, [("Conta", conta or "conta-" + secrets.token_hex(4)), *cabecalhos])
    assert r.status == 202, (r.status, r.corpo)
    protocolo = r.json()["protocolo"]
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", protocolo)
    return protocolo


def consultar(m: Modulo, p: str) -> dict:
    r = pedir(m, "GET", f"/leituras/{p}")
    assert r.status == 200, (r.status, r.corpo)
    assert r.cabecalhos["content-type"] == TIPO_JSON
    consulta = r.json()
    validar_consulta(consulta)
    assert consulta["protocolo"] == p
    return consulta


def esperar_consulta(m: Modulo, p: str, estado: str, prazo_s: float = 15, vistas: list | None = None) -> dict:
    """Consulta a cada 0,02 s até o estado; cada consulta passa validar_consulta e só anda para a frente."""
    fim = time.monotonic() + prazo_s
    anterior = None
    while True:
        consulta = consultar(m, p)
        if anterior is not None:
            assert mudancas_proibidas(anterior, consulta) == []
        anterior = consulta
        if vistas is not None:
            vistas.append(consulta)
        if consulta["estado"] == estado:
            return consulta
        assert consulta["estado"] not in ("pronto", "recusado"), consulta["estado"]
        if time.monotonic() > fim:
            pytest.fail(f"estado {consulta['estado']!r}, esperado {estado!r} em {prazo_s} s")
        time.sleep(0.02)


class LeitorHTTP:
    """Lê respostas HTTP de um soquete cru, com o que sobrar guardado para a resposta seguinte."""

    def __init__(self, s: socket.socket):
        self.s = s
        self.buffer = b""

    def _receber(self, prazo_s: float) -> bool:
        self.s.settimeout(prazo_s)
        try:
            pedaco = self.s.recv(65536)
        except (ConnectionError, TimeoutError):
            return False
        self.buffer += pedaco
        return bool(pedaco)

    def resposta(self, prazo_s: float = 5) -> Resposta | None:
        fim = time.monotonic() + prazo_s
        while b"\r\n\r\n" not in self.buffer:
            if time.monotonic() > fim or not self._receber(max(0.01, fim - time.monotonic())):
                return None
        cabeca, _, self.buffer = self.buffer.partition(b"\r\n\r\n")
        linhas = cabeca.decode("latin-1").split("\r\n")
        status = int(linhas[0].split()[1])
        cabecalhos = {}
        for linha in linhas[1:]:
            nome, _, valor = linha.partition(":")
            cabecalhos[nome.strip().lower()] = valor.strip()
        tamanho = int(cabecalhos.get("content-length", "0"))
        while len(self.buffer) < tamanho:
            if time.monotonic() > fim or not self._receber(max(0.01, fim - time.monotonic())):
                break
        corpo, self.buffer = self.buffer[:tamanho], self.buffer[tamanho:]
        return Resposta(status, cabecalhos, corpo)

    def fechou(self, prazo_s: float) -> bool:
        """Se o servidor fechou a conexão (fim do fluxo ou RST) dentro do prazo, descartando o que vier."""
        fim = time.monotonic() + prazo_s
        while time.monotonic() < fim:
            self.s.settimeout(max(0.01, fim - time.monotonic()))
            try:
                if not self.s.recv(65536):
                    return True
            except TimeoutError:
                return False
            except ConnectionError:
                return True
        return False


def cabecalho_do_envio(m: Modulo, tamanho: int | str, *, codigo: bool = True, conta: str | None = "conta-soquete",
                       extras=()) -> bytes:
    linhas = ["POST /leituras HTTP/1.1", "Host: 127.0.0.1"]
    if codigo:
        linhas.append(f"Authorization: Bearer {m.codigo}")
    if conta is not None:
        linhas.append(f"Conta: {conta}")
    linhas.append(f"Content-Length: {tamanho}")
    linhas += list(extras)
    return ("\r\n".join(linhas) + "\r\n\r\n").encode("ascii")


def protocolos(m: Modulo) -> list[str]:
    return m.comandante.diario.protocolos()


def chamadas(m: Modulo) -> list[dict]:
    return [r for r in m.registros if r.get("evento") == "chamada"]


def codigo_errado(m: Modulo) -> str:
    while True:
        errado = "".join(secrets.choice("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
                         for _ in m.codigo)
        if errado != m.codigo:
            return "Bearer " + errado


def caminho_da_rota(rota: str, p: str) -> tuple[str, str]:
    metodo, modelo = rota.split(" ", 1)
    return metodo, modelo.format(protocolo=p, n=1)


# As rotas e o código de acesso.

def test_rotas_fixas():
    assert servico.ROTAS == SETE_ROTAS
    assert len(set(servico.ROTAS)) == 7
    assert servico.ROTAS == registro.ROTAS  # o registro de cada chamada usa os mesmos nomes


def test_codigo_em_toda_rota(modulo_de_pe, laudos):
    m = modulo_de_pe
    p = enviar(m, laudos[0])
    esperar_consulta(m, p, "pronto")
    antes = protocolos(m)
    errado = codigo_errado(m)
    for rota in SETE_ROTAS:
        metodo, caminho = caminho_da_rota(rota, p)
        for codigo in (False, errado, "bearer " + m.codigo, "Bearer  " + m.codigo, "Basic " + m.codigo):
            corpo = laudos[1] if metodo == "POST" else None
            r = pedir(m, metodo, caminho, corpo, [("Conta", "conta-b")] if corpo else (), codigo=codigo)
            assert r.status == 401, (rota, r.status)
            assert r.json() == {"erro": "codigo_de_acesso"}
            assert r.cabecalhos["www-authenticate"] == "Bearer"
            assert r.cabecalhos["cache-control"] == "no-store"
            assert r.cabecalhos["x-content-type-options"] == "nosniff"
            assert r.cabecalhos["connection"] == "close"
    # Também no caminho que não existe e no do simulador: o código vem antes de tudo.
    for caminho in ("/_simulador/situacao", "/nada", "/leituras/x/original"):
        assert pedir(m, "GET", caminho, codigo=False).status == 401
    assert protocolos(m) == antes and m.comandante.recebendo == 0


def test_401_sem_ler_o_corpo(modulo_de_pe):
    m = modulo_de_pe
    with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
        inicio = time.monotonic()
        s.sendall(cabecalho_do_envio(m, 50 * 1024 * 1024, codigo=False))
        leitor = LeitorHTTP(s)
        r = leitor.resposta(prazo_s=2)
        assert r is not None and time.monotonic() - inicio < 2
        assert r.status == 401 and r.json() == {"erro": "codigo_de_acesso"}
        assert r.cabecalhos["www-authenticate"] == "Bearer" and r.cabecalhos["connection"] == "close"
        # R28: o resto é descartado por até 2 s, e a conexão fecha.
        assert leitor.fechou(prazo_s=4)
    assert protocolos(m) == [] and m.comandante.recebendo == 0


def test_401_com_o_corpo_mandado_depois_chega_inteiro(modulo_de_pe, laudos):
    # O corpo vai depois do 401, em duas metades: a resposta não pode virar conexão cortada (R28).
    m = modulo_de_pe
    for _ in range(3):
        with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
            s.sendall(cabecalho_do_envio(m, len(laudos[0]), codigo=False))
            time.sleep(0.2)
            s.sendall(laudos[0][: len(laudos[0]) // 2])
            time.sleep(0.1)
            s.sendall(laudos[0][len(laudos[0]) // 2:])
            time.sleep(0.1)
            r = LeitorHTTP(s).resposta()
            assert r is not None and r.status == 401


def test_metodo_errado_405(modulo_de_pe):
    m = modulo_de_pe
    p = str(uuid.uuid4())
    for metodo, caminho, permitido in (("GET", "/leituras", "POST"), ("PUT", "/leituras", "POST"),
                                       ("POST", "/saude", "GET"), ("DELETE", "/catalogo", "GET"),
                                       ("POST", f"/leituras/{p}", "GET"), ("HEAD", "/versao", "GET"),
                                       ("PUT", f"/leituras/{p}/paginas/1.png", "GET")):
        r = pedir(m, metodo, caminho)
        assert r.status == 405, (metodo, caminho)
        assert r.cabecalhos["allow"] == permitido
        if metodo != "HEAD":
            assert r.json() == {"erro": "metodo_nao_permitido"}


# O envio.

def test_envio_202(modulo_de_pe, laudos):
    m = modulo_de_pe
    r = pedir(m, "POST", "/leituras", laudos[0], [("Conta", "conta-a")])
    assert r.status == 202 and r.cabecalhos["content-type"] == TIPO_JSON
    assert r.cabecalhos["cache-control"] == "no-store" and r.cabecalhos["x-content-type-options"] == "nosniff"
    p = r.json()["protocolo"]
    assert set(r.json()) == {"protocolo"} and protocolos(m) == [p]
    esperar_consulta(m, p, "pronto")


def test_post_conta_e_tamanho(modulo_de_pe, laudos):
    m = modulo_de_pe
    corpo = laudos[0]
    assert pedir(m, "POST", "/leituras", corpo).json() == {"erro": "conta_ausente"}
    for contas in ([("Conta", "com espaco")], [("Conta", "a" * 129)], [("Conta", "")],
                   [("Conta", "conta-a"), ("Conta", "conta-b")], [("Conta", "conta" + chr(0xe7))]):
        r = pedir(m, "POST", "/leituras", corpo, contas)
        assert (r.status, r.json()) == (400, {"erro": "conta_invalida"}), contas
    # Sem Content-Length, em pedaços, zero, fora de dígitos, repetido, acima de 15 dígitos: 411, nada lido.
    casos = [None, "0", "00", "-1", "+5", "1e3", "5 5", "0x10", "1" * 16, "99999999999999999999", "", "1.0"]
    for tamanho in casos:
        with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
            linhas = ["POST /leituras HTTP/1.1", "Host: 127.0.0.1", f"Authorization: Bearer {m.codigo}",
                      "Conta: conta-a"]
            if tamanho is not None:
                linhas.append(f"Content-Length: {tamanho}")
            s.sendall(("\r\n".join(linhas) + "\r\n\r\n").encode("ascii") + corpo[:100])
            r = LeitorHTTP(s).resposta()
            assert r is not None and (r.status, r.json()) == (411, {"erro": "tamanho_ausente"}), tamanho
    for extras in (["Transfer-Encoding: chunked"], ["Content-Length: 5", "Content-Length: 5"],
                   ["Transfer-Encoding: chunked", "Content-Length: 5"]):
        with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
            linhas = ["POST /leituras HTTP/1.1", "Host: 127.0.0.1", f"Authorization: Bearer {m.codigo}",
                      "Conta: conta-a", *extras]
            s.sendall(("\r\n".join(linhas) + "\r\n\r\n").encode("ascii") + b"5\r\n%PDF-\r\n0\r\n\r\n")
            r = LeitorHTTP(s).resposta()
            assert r is not None and (r.status, r.json()) == (411, {"erro": "tamanho_ausente"}), extras
    assert protocolos(m) == [] and m.comandante.recebendo == 0


def test_expect_100_continue(modulo_de_pe, laudos):
    m = modulo_de_pe
    with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
        s.sendall(cabecalho_do_envio(m, len(laudos[0]), extras=["Expect: 100-continue"]))
        leitor = LeitorHTTP(s)
        r = leitor.resposta()
        assert r is not None and r.status == 100
        s.sendall(laudos[0])
        r = leitor.resposta()
        assert r is not None and r.status == 202
    # Sem o código, o corpo nem é convidado: 401 direto, sem 100 Continue.
    with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
        s.sendall(cabecalho_do_envio(m, len(laudos[0]), codigo=False, extras=["Expect: 100-continue"]))
        r = LeitorHTTP(s).resposta()
        assert r is not None and r.status == 401


def test_nome_do_arquivo_ignorado(modulo_de_pe, laudos, tmp_path):
    # O plano pede a marca Zyxw, mas a leitura falsa já devolve "Paciente Ficticia Zyxw" no cabeçalho, que
    # aparece de propósito na consulta pronta: a marca daqui é outra, só de letras, sorteada.
    m = modulo_de_pe
    marca = "".join(secrets.choice("BCDFGHJKLMNPQRSTVWXZ") for _ in range(10))
    p = enviar(m, laudos[0], cabecalhos=[("Content-Disposition", f'attachment; filename="laudo-{marca}.pdf"'),
                                         ("X-Nome-Do-Arquivo", f"laudo-{marca}.pdf")])
    pronta = esperar_consulta(m, p, "pronto")
    assert marca not in json.dumps(pronta, ensure_ascii=False)
    for arquivo in tmp_path.rglob("*"):
        assert marca not in arquivo.name
        if arquivo.is_file():
            assert marca.encode() not in arquivo.read_bytes()
    for r in m.registros:
        assert marca not in repr(r) and marca not in registro.linha(r)


def test_grande_demais_202(modulo_de_pe):
    m = modulo_de_pe
    tamanho = LIMITE_DE_BYTES + 1
    pedaco = 1024 * 1024

    def pedacos():
        restante = tamanho
        primeiro = True
        while restante > 0:
            n = min(pedaco, restante)
            yield (b"%PDF-" + bytes(n - 5)) if primeiro else bytes(n)
            primeiro = False
            restante -= n

    r = pedir(m, "POST", "/leituras", pedacos(), [("Conta", "conta-grande")], tamanho=tamanho, prazo_s=60)
    assert r.status == 202, r.corpo
    p = r.json()["protocolo"]
    final = esperar_consulta(m, p, "recusado")
    assert final["recusa"] == "grande_demais"
    assert m.comandante.documento(p).sha256 is None  # nada guardado: o recebido vai sem resumo


def test_cliente_para_no_meio_do_envio(modulo_de_pe, laudos):
    m = modulo_de_pe
    m.servidor.prazo_de_leitura_s = 0.5
    metade = laudos[0][: len(laudos[0]) // 2]
    # Manda metade e espera: depois do prazo de leitura, 400 corpo_incompleto, sem protocolo.
    with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
        inicio = time.monotonic()
        s.sendall(cabecalho_do_envio(m, len(laudos[0])) + metade)
        r = LeitorHTTP(s).resposta(prazo_s=5)
        assert r is not None and (r.status, r.json()) == (400, {"erro": "corpo_incompleto"})
        assert 0.4 < time.monotonic() - inicio < 3
        assert r.cabecalhos["connection"] == "close"
    assert protocolos(m) == []
    esperar_que(lambda: m.comandante.recebendo == 0, prazo_s=3, o_que="recebendo voltar a 0")
    # Manda metade e fecha: em até 3 s a vaga volta, e nenhum protocolo novo.
    with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
        s.sendall(cabecalho_do_envio(m, len(laudos[0])) + metade)
        esperar_que(lambda: m.comandante.recebendo == 1, prazo_s=3, o_que="o envio começar")
    esperar_que(lambda: m.comandante.recebendo == 0, prazo_s=3, o_que="recebendo voltar a 0")
    assert protocolos(m) == []
    # A porta segue atendendo.
    esperar_consulta(m, enviar(m, laudos[0]), "pronto")


@pytest.mark.parametrize("tamanho", ["laudo", LIMITE_DE_BYTES + 1, 10 ** 14])
def test_cliente_gotejando_nao_segura_o_trabalhador(modulo_de_pe, laudos, tamanho):
    # R39: o prazo total do corpo corta quem goteja, mesmo dentro do prazo de cada leitura.
    m = modulo_de_pe
    m.servidor.prazo_do_corpo_s = 1.0
    m.servidor.prazo_de_leitura_s = 5.0
    tamanho = len(laudos[0]) if tamanho == "laudo" else tamanho
    parar = threading.Event()

    def gotejar(s: socket.socket) -> None:
        dados = laudos[0]
        enviado = 0
        while not parar.is_set():
            try:
                s.sendall(dados[enviado % len(dados): enviado % len(dados) + 512] or b"\x00" * 512)
            except OSError:
                return
            enviado += 512
            time.sleep(0.05)

    with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
        inicio = time.monotonic()
        s.sendall(cabecalho_do_envio(m, tamanho))
        linha = threading.Thread(target=gotejar, args=(s,), daemon=True)
        linha.start()
        try:
            r = LeitorHTTP(s).resposta(prazo_s=5)
            decorrido = time.monotonic() - inicio
        finally:
            parar.set()
            linha.join(5)
    assert r is not None and (r.status, r.json()) == (400, {"erro": "corpo_incompleto"})
    assert 0.8 < decorrido < 2.5
    esperar_que(lambda: m.comandante.recebendo == 0, prazo_s=3, o_que="recebendo voltar a 0")
    assert protocolos(m) == []


def test_ocupado_503(subir_modulo, laudos):
    m = subir_modulo(recebendo_ao_mesmo_tempo=1)
    with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
        s.sendall(cabecalho_do_envio(m, len(laudos[0])) + laudos[0][:1000])
        esperar_que(lambda: m.comandante.recebendo == 1, prazo_s=3, o_que="o primeiro envio começar")
        r = pedir(m, "POST", "/leituras", laudos[1], [("Conta", "conta-b")])
        assert (r.status, r.json()) == (503, {"erro": "ocupado"})
        assert r.cabecalhos["cache-control"] == "no-store" and r.cabecalhos["connection"] == "close"
        assert protocolos(m) == []
        s.sendall(laudos[0][1000:])
        r = LeitorHTTP(s).resposta()
        assert r is not None and r.status == 202
    esperar_que(lambda: m.comandante.recebendo == 0, prazo_s=3, o_que="recebendo voltar a 0")
    enviar(m, laudos[1])


# Consulta, imagens e cópia limpa.

def test_png_e_pdf(modulo_de_pe, caixa_falsa, laudos):
    m = modulo_de_pe
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    caixa_falsa.comportamentos.append("segura")
    p = enviar(m, laudos[0])
    esperar_consulta(m, p, "abrindo")
    for caminho in (f"/leituras/{p}/paginas/1.png", f"/leituras/{p}/copia-limpa.pdf"):
        r = pedir(m, "GET", caminho)
        assert (r.status, r.json()) == (404, {"erro": "nao_disponivel"})
    caixa_falsa.liberar.set()
    consulta = esperar_consulta(m, p, "pronto")
    assert [pagina["imagem"] for pagina in consulta["paginas"]] == [
        f"/leituras/{p}/paginas/{n}.png" for n in (1, 2, 3)]
    for n in (1, 2, 3):
        r = pedir(m, "GET", f"/leituras/{p}/paginas/{n}.png")
        assert r.status == 200 and r.cabecalhos["content-type"] == "image/png"
        assert r.cabecalhos["cache-control"] == "no-store" and r.cabecalhos["x-content-type-options"] == "nosniff"
        assert r.corpo.startswith(b"\x89PNG\r\n\x1a\n") and r.corpo == m.comandante.png(p, n)
    r = pedir(m, "GET", consulta["documento"]["copia_limpa"])
    assert r.status == 200 and r.cabecalhos["content-type"] == "application/pdf"
    assert r.cabecalhos["cache-control"] == "no-store" and r.cabecalhos["x-content-type-options"] == "nosniff"
    assert r.corpo.startswith(b"%PDF-") and r.corpo == m.comandante.copia_limpa(p)
    for nome in ("0.png", "01.png", "001.png", "4.png", "999999999.png"):
        r = pedir(m, "GET", f"/leituras/{p}/paginas/{nome}")
        assert (r.status, r.json()) == (404, {"erro": "nao_disponivel"}), nome
    # Recusado: nada de imagem nem de cópia.
    q = enviar(m, b"GIF89a" + secrets.token_bytes(64))
    esperar_consulta(m, q, "recusado")
    for caminho in (f"/leituras/{q}/paginas/1.png", f"/leituras/{q}/copia-limpa.pdf"):
        assert pedir(m, "GET", caminho).json() == {"erro": "nao_disponivel"}


def test_protocolo_desconhecido(modulo_de_pe):
    from ia.modulo.estado import _TRAVAS_POR_GUARDA

    m = modulo_de_pe
    novo = str(uuid.uuid4())
    for p in (novo, "qualquer-coisa", novo.upper(), "%2e%2e"):
        r = pedir(m, "GET", f"/leituras/{p}")
        assert (r.status, r.json()) == (404, {"erro": "protocolo_desconhecido"}), p
        for caminho in (f"/leituras/{p}/paginas/1.png", f"/leituras/{p}/copia-limpa.pdf"):
            assert pedir(m, "GET", caminho).json() == {"erro": "nao_disponivel"}
    # Consultar protocolo inventado não cria trava nem pasta no diário (vazamento de memória).
    assert novo not in _TRAVAS_POR_GUARDA.get(m.comandante.guarda, {})
    assert m.comandante.guarda.listar(f"eventos/{novo}/") == [] and protocolos(m) == []


def test_simulador_404(modulo_de_pe):
    m = modulo_de_pe
    c = m.comandante
    antes = (protocolos(m), c.guarda.listar("eventos/"), c.recebendo)
    for caminho in ("/_simulador/situacao", "/_simulador/qualquer", "/_simulador/", "/_simulador"):
        for metodo in ("GET", "PUT", "POST", "DELETE"):
            corpo = json.dumps({"caixa": "desligada", "leitura": "desligada"}).encode() if metodo != "GET" else None
            r = pedir(m, metodo, caminho, corpo, [("Content-Type", "application/json")] if corpo else ())
            assert (r.status, r.json()) == (404, {"erro": "nao_encontrado"}), (metodo, caminho)
    assert (protocolos(m), c.guarda.listar("eventos/"), c.recebendo) == antes
    r = pedir(m, "GET", "/saude")
    assert r.status == 200 and "simulado" not in r.json()


def test_nenhuma_rota_devolve_o_original(modulo_de_pe, laudos):
    m = modulo_de_pe
    laudo = laudos[0]
    p = enviar(m, laudo)
    esperar_consulta(m, p, "pronto")
    nome_original = m.comandante.documento(p).nome_original
    assert nome_original is not None and nome_original.startswith("originais/")
    caminhos = [caminho_da_rota(rota, p)[1] for rota in servico.ROTAS]
    caminhos += [rota.format(p=p) for rota in ROTAS_DO_ORIGINAL]
    caminhos += [f"/{nome_original}", f"/leituras/{p}/../originais", f"/leituras/{p}/paginas/1.pdf",
                 f"/leituras/{p}/paginas/../../../{nome_original}", f"/leituras/{p}/original"]
    for caminho in caminhos:
        for metodo in ("GET", "POST", "PUT", "DELETE"):
            corpo = b"{}" if metodo in ("POST", "PUT") else None
            r = pedir(m, metodo, caminho, corpo, [("Conta", "conta-a")] if corpo else ())
            assert laudo[:64] not in r.corpo and laudo[1000:1064] not in r.corpo, (metodo, caminho)
    for caminho in caminhos[7:]:
        r = pedir(m, "GET", caminho)
        assert (r.status, r.json()) == (404, {"erro": "nao_encontrado"}), caminho


# Catálogo, versão e saúde.

def test_catalogo(subir_modulo, leitura_falsa):
    leitura_falsa.desligar()
    m = subir_modulo()
    time.sleep(0.3)  # várias rodadas do despachante com a leitura desligada
    r = pedir(m, "GET", "/catalogo")
    assert (r.status, r.json()) == (503, {"erro": "catalogo_indisponivel"})
    assert r.cabecalhos["cache-control"] == "no-store"
    leitura_falsa.ligar()
    esperar_que(lambda: pedir(m, "GET", "/catalogo").status == 200, prazo_s=10, o_que="o catálogo chegar")
    r = pedir(m, "GET", "/catalogo")
    assert r.cabecalhos["content-type"] == TIPO_JSON
    catalogo = r.json()
    validar_catalogo(catalogo)
    assert catalogo == json.loads(EXEMPLO_DO_CATALOGO.read_bytes())
    guardados = m.comandante.guarda.listar("catalogo/")
    assert guardados and all(re.fullmatch(r"catalogo/[0-9]{8}T[0-9]{6}Z-[0-9a-f]{16}\.json", n) for n in guardados)
    # Leitura desligada e módulo reiniciado: o catálogo guardado continua servido, igual.
    leitura_falsa.desligar()
    m.desligar()
    m2 = subir_modulo()
    r = pedir(m2, "GET", "/catalogo")
    assert r.status == 200 and r.json() == catalogo


def _saude(m: Modulo) -> dict:
    r = pedir(m, "GET", "/saude")
    assert r.status == 200 and r.cabecalhos["content-type"] == TIPO_JSON
    assert r.cabecalhos["cache-control"] == "no-store" and r.cabecalhos["x-content-type-options"] == "nosniff"
    saude = r.json()
    validar_saude(saude)
    return saude


def _versao(m: Modulo) -> dict:
    r = pedir(m, "GET", "/versao")
    assert r.status == 200 and r.cabecalhos["content-type"] == TIPO_JSON
    versao = r.json()
    validar_versao(versao)
    return versao


def test_versao_e_saude(subir_modulo, caixa_falsa, leitura_falsa):
    caixa_falsa.desligar()
    leitura_falsa.desligar()
    m = subir_modulo()
    time.sleep(0.3)
    assert _saude(m) == {"modulo": True, "caixa": False, "leitura": False, "modelo_carregado": False}
    versao = _versao(m)
    assert versao["modulo"] == VERSAO and versao["isolamento"] == "microvm"
    for chave in ("imagem_da_caixa", "leitura", "modelo", "servidor_do_modelo", "pedido", "regras", "catalogo"):
        assert versao[chave] == "desconhecida", chave
    # Caixa de pé.
    caixa_falsa.ligar()
    esperar_que(lambda: _saude(m)["caixa"], prazo_s=10, o_que="a caixa aparecer")
    esperar_que(lambda: _versao(m)["imagem_da_caixa"] == VERSAO_DA_CAIXA_FALSA, prazo_s=10, o_que="a versão")
    # Leitura de pé com o modelo carregando: leitura verdadeira, modelo falso.
    leitura_falsa.carregando = True
    leitura_falsa.ligar()
    esperar_que(lambda: _saude(m)["leitura"], prazo_s=10, o_que="a leitura aparecer")
    assert _saude(m) == {"modulo": True, "caixa": True, "leitura": True, "modelo_carregado": False}
    _versao(m)
    # Modelo pronto.
    leitura_falsa.carregando = False
    esperar_que(lambda: _saude(m)["modelo_carregado"], prazo_s=10, o_que="o modelo carregar")
    esperar_que(lambda: _versao(m)["leitura"] != "desconhecida", prazo_s=10, o_que="a versão da leitura")
    versao = _versao(m)
    assert versao == {"modulo": VERSAO, "leitura": "0.1.0", "imagem_da_caixa": VERSAO_DA_CAIXA_FALSA,
                      "isolamento": "microvm", "modelo": "Qwen/Qwen3.5-4B", "servidor_do_modelo": "vLLM 0.11.0",
                      "pedido": "3", "regras": "2",
                      "catalogo": json.loads(EXEMPLO_DO_CATALOGO.read_bytes())["versao"]}
    # R37: erro do próprio módulo aparece como módulo falso.
    m.comandante.erro_do_modulo = "guarda_falhou"
    assert _saude(m)["modulo"] is False
    m.comandante.erro_do_modulo = None
    assert _saude(m)["modulo"] is True
    # Leitura e caixa caem: tudo falso, menos o módulo; a versão guardada continua.
    leitura_falsa.desligar()
    caixa_falsa.desligar()
    esperar_que(lambda: _saude(m) == {"modulo": True, "caixa": False, "leitura": False, "modelo_carregado": False},
                prazo_s=10, o_que="caixa e leitura caírem")
    assert _versao(m) == versao


def test_consulta_fora_do_contrato_vira_500(modulo_de_pe, laudos, monkeypatch):
    m = modulo_de_pe
    p = enviar(m, laudos[0])
    esperar_consulta(m, p, "pronto")
    marca = "Wqkxjhvb"
    versoes = {"modulo": VERSAO, "imagem_da_caixa": "0123456789abcdef", "isolamento": "microvm",
               "leitura": "0.1.0", "modelo": "m", "pedido": "3", "regras": "2", "catalogo": "0.1.0"}
    # Sem documento nem páginas em lendo: o primeiro erro do validador é "documento: ausente".
    monkeypatch.setattr(servico, "montar_consulta",
                        lambda c, protocolo: {"protocolo": protocolo, "estado": "lendo", "versoes": versoes,
                                              "paciente": marca})
    r = pedir(m, "GET", f"/leituras/{p}")
    assert (r.status, r.json()) == (500, {"erro": "interno"})
    assert marca.encode() not in r.corpo and r.cabecalhos["cache-control"] == "no-store"
    linhas = [json.loads(registro.linha(x)) for x in m.registros if x.get("evento") == "erro_interno"]
    assert {"evento": "erro_interno", "protocolo": p, "motivo": "consulta_fora_do_contrato",
            "campo": "documento"} in linhas
    assert all(marca not in repr(x) for x in m.registros)
    esperar_que(lambda: ("GET /leituras/{protocolo}", 500) in [(x["rota"], x["status"]) for x in chamadas(m)],
                prazo_s=3, o_que="o registro da chamada")


def test_erro_inesperado_vira_500_sem_rastro(modulo_de_pe, monkeypatch):
    m = modulo_de_pe
    marca = "Wqkxjhvb"

    def quebra(_c):
        raise RuntimeError(marca)

    monkeypatch.setattr(servico, "montar_saude", quebra)
    r = pedir(m, "GET", "/saude")
    assert (r.status, r.json()) == (500, {"erro": "interno"}) and marca.encode() not in r.corpo
    assert {"evento": "erro_interno", "motivo": "erro_inesperado"} in [
        json.loads(registro.linha(x)) for x in m.registros]
    assert all(marca not in repr(x) for x in m.registros)
    monkeypatch.undo()
    assert pedir(m, "GET", "/saude").status == 200


# Registros e conexão.

def test_um_registro_por_chamada(modulo_de_pe, laudos):
    m = modulo_de_pe
    p = enviar(m, laudos[0])
    esperar_consulta(m, p, "pronto")
    time.sleep(0.1)  # o registro da última consulta sai depois da resposta
    antes = len(chamadas(m))
    pedidos = [("GET", "/saude", 200, "GET /saude"), ("GET", "/versao", 200, "GET /versao"),
               ("GET", f"/leituras/{p}", 200, "GET /leituras/{protocolo}"),
               ("GET", f"/leituras/{p}/paginas/1.png", 200, "GET /leituras/{protocolo}/paginas/{n}.png"),
               ("GET", f"/leituras/{p}/copia-limpa.pdf", 200, "GET /leituras/{protocolo}/copia-limpa.pdf"),
               ("GET", "/_simulador/situacao", 404, "outra"), ("GET", "/nada", 404, "outra")]
    for metodo, caminho, status, _rota in pedidos:
        assert pedir(m, metodo, caminho).status == status
    assert pedir(m, "GET", "/saude", codigo=False).status == 401
    # Cada chamada registra depois de responder, na linha de execução dela: a ordem entre elas pode variar.
    esperar_que(lambda: len(chamadas(m)) >= antes + len(pedidos) + 1, prazo_s=3, o_que="os registros")
    time.sleep(0.1)
    novas = chamadas(m)[antes:]
    esperadas = [(rota, status) for _m, _c, status, rota in pedidos] + [("GET /saude", 401)]
    assert sorted((x["rota"], x["status"]) for x in novas) == sorted(esperadas)
    for x in novas:
        limpa = json.loads(registro.linha(x))
        assert {"evento", "rota", "status", "ms", "bytes"} <= set(limpa)
    texto = "".join(registro.linha(x) for x in m.registros) + repr(m.registros)
    assert m.codigo not in texto and "Bearer" not in texto


def test_conexao_reaproveitada(modulo_de_pe):
    m = modulo_de_pe
    conexao = http.client.HTTPConnection("127.0.0.1", m.porta, timeout=10)
    try:
        for caminho in ("/saude", "/versao", "/saude"):
            conexao.request("GET", caminho, headers={"Authorization": f"Bearer {m.codigo}"})
            r = conexao.getresponse()
            r.read()
            assert r.status == 200 and r.getheader("Connection") is None
    finally:
        conexao.close()


def test_server_sem_versao(modulo_de_pe, laudos):
    # O cabeçalho Server é um texto fixo, sem versão, em toda resposta (inclusive no 401).
    m = modulo_de_pe
    for r in (pedir(m, "GET", "/saude"), pedir(m, "GET", "/saude", codigo=False), pedir(m, "GET", "/nada"),
              pedir(m, "POST", "/leituras", laudos[0], [("Conta", "conta-a")])):
        assert r.cabecalhos["server"] == "modulo-ingestao"
        assert VERSAO not in r.cabecalhos["server"] and "Python" not in r.cabecalhos["server"]


def _ate_fechar(s: socket.socket, restante: bytes, intervalo_s: float, prazo_s: float) -> tuple[float | None, bytes]:
    """Manda `restante` um byte a cada `intervalo_s` e espera o servidor fechar. Devolve (segundos até o
    fechamento, ou None se não fechou no prazo; tudo o que chegou do servidor)."""
    inicio = time.monotonic()
    recebido = b""
    indice = 0
    while time.monotonic() - inicio < prazo_s:
        if indice < len(restante):
            try:
                s.sendall(restante[indice:indice + 1])
            except OSError:
                return time.monotonic() - inicio, recebido
            indice += 1
        s.settimeout(intervalo_s)
        try:
            pedaco = s.recv(65536)
        except TimeoutError:
            continue
        except OSError:
            return time.monotonic() - inicio, recebido
        if not pedaco:
            return time.monotonic() - inicio, recebido
        recebido += pedaco
    return None, recebido


@pytest.mark.parametrize("onde", ["linha", "cabecalhos"])
def test_cliente_gotejando_os_cabecalhos_e_cortado(modulo_de_pe, onde):
    # R41: a linha de requisição e os cabeçalhos têm prazo total; quem goteja, sempre dentro do prazo de cada
    # leitura, é cortado sem resposta (antes mesmo de o código ser conferido).
    m = modulo_de_pe
    m.servidor.prazo_do_cabecalho_s = 1.0
    m.servidor.prazo_de_leitura_s = 0.5
    pedido = (f"GET /saude HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {m.codigo}\r\n"
              f"X-Enchimento: {'a' * 100}\r\n\r\n").encode("ascii")
    corte = 0 if onde == "linha" else pedido.index(b"\r\n") + 2
    with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
        s.sendall(pedido[:corte])
        decorrido, recebido = _ate_fechar(s, pedido[corte:], intervalo_s=0.3, prazo_s=6)
    assert decorrido is not None, "a conexão ficou aberta"
    assert 0.8 < decorrido < 2.5 and recebido == b""
    assert pedir(m, "GET", "/saude").status == 200


@pytest.mark.parametrize("mandado", [b"", b"GET /sau", b"GET /saude HTTP/1.1\r\nHost: 127.0.0.1\r\n"])
def test_cliente_parado_antes_do_fim_dos_cabecalhos_e_cortado(modulo_de_pe, mandado):
    # R41: o prazo total vale também para quem para de mandar, mesmo com o prazo de cada leitura maior que ele.
    m = modulo_de_pe
    m.servidor.prazo_do_cabecalho_s = 1.0
    m.servidor.prazo_de_leitura_s = 5.0
    with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
        if mandado:
            s.sendall(mandado)
        decorrido, recebido = _ate_fechar(s, b"", intervalo_s=0.1, prazo_s=6)
    assert decorrido is not None, "a conexão ficou aberta"
    assert 0.8 < decorrido < 2.5 and recebido == b""


def test_prazo_dos_cabecalhos_e_o_teto_de_conexoes_tem_nome():
    assert servico.PRAZO_DO_CABECALHO_S == 10.0
    assert servico.CONEXOES_MAXIMAS == 32


def test_teto_de_conexoes(modulo_de_pe):
    # R41: até 32 conexões abertas; a 33ª fecha na hora, sem ler nada.
    m = modulo_de_pe
    paradas: list[socket.socket] = []
    try:
        for _ in range(servico.CONEXOES_MAXIMAS):
            paradas.append(socket.create_connection(("127.0.0.1", m.porta), timeout=10))
        esperar_que(lambda: m.servidor.conexoes_abertas == servico.CONEXOES_MAXIMAS, prazo_s=5,
                    o_que="as 32 conexões abertas")
        with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
            inicio = time.monotonic()
            try:
                s.sendall(f"GET /saude HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {m.codigo}\r\n\r\n"
                          .encode("ascii"))
            except OSError:
                pass  # já fechada
            decorrido, recebido = _ate_fechar(s, b"", intervalo_s=0.1, prazo_s=3)
        assert decorrido is not None and time.monotonic() - inicio < 2 and recebido == b""
        assert m.servidor.conexoes_abertas == servico.CONEXOES_MAXIMAS
    finally:
        for s in paradas:
            s.close()
    esperar_que(lambda: m.servidor.conexoes_abertas == 0, prazo_s=5, o_que="as conexões fecharem")
    assert pedir(m, "GET", "/saude").status == 200


def test_pedido_malformado(modulo_de_pe):
    m = modulo_de_pe
    with socket.create_connection(("127.0.0.1", m.porta), timeout=10) as s:
        s.sendall(b"ISTO NAO E HTTP\r\n\r\n")
        r = LeitorHTTP(s).resposta()
        assert r is not None and r.status == 400 and r.json() == {"erro": "pedido_invalido"}
    assert pedir(m, "GET", "/saude").status == 200
