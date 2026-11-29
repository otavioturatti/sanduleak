"""Entrada do serviço de leitura: só um quadro "pontos crus v1" entra, e só com o código de acesso.

PDF, PNG, JPEG, multipart, quadro truncado, bytes a mais e cabeçalho fora dos tetos voltam
400 antes de qualquer chamada ao modelo. Também: vagas (em_curso), teto de chamadas ao
modelo, teto de preparos simultâneos, clientes que param no meio e a configuração.
Todo quadro é gerado por código; o código de acesso vem de secrets.token_hex(32).
"""
from __future__ import annotations

import gzip
import http.client
import ipaddress
import json
import secrets
import socket
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from ia.comum.pontos import PONTOS_MAXIMOS
from ia.leitura import ConfiguracaoInvalida
from ia.leitura import imagem, servico
from ia.leitura.servico import Configuracao
from ia.leitura.testes.apoio import (
    OCTETO,
    autorizacao,
    cabecalho_cru,
    conectar,
    cru,
    esperar,
    iniciar,
    ler_resposta,
    pedido_http,
    pedir,
    pedir_completo,
    quadro,
)
from ia.leitura.testes.modelo_falso import ModeloFalso

PAGINA_VAZIA = '{"laboratorio": null, "paciente": null, "data_coleta": null, "data_liberacao": null, "itens": []}'
TETO_QUADRO = 32 + 48_000_000
GRANDE = 32 + 1242 * 1757 * 3

MULTIPART = (b"--x\r\nContent-Disposition: form-data; name=\"pagina\"; filename=\"pagina.bin\"\r\n"
             b"Content-Type: application/octet-stream\r\n\r\n" + quadro(4, 3) + b"\r\n--x--\r\n")


@pytest.fixture
def fake():
    with ModeloFalso(lambda corpo: PAGINA_VAZIA) as falso:
        yield falso


@pytest.fixture
def srv(fake):
    with iniciar(fake) as servidor:
        yield servidor


def _caso(corpo, tipo, erro, motivo, nome):
    return pytest.param(corpo, tipo, erro, motivo, id=nome)


CASOS_RECUSADOS = [
    _caso(b"%PDF-1.7\n%laudo ficticio\n", OCTETO, "formato_invalido", "assinatura", "pdf"),
    _caso(b"\x89PNG\r\n\x1a\n" + bytes(40), OCTETO, "formato_invalido", "assinatura", "png"),
    _caso(b"\xff\xd8\xff\xe0" + bytes(40), OCTETO, "formato_invalido", "assinatura", "jpeg"),
    _caso(MULTIPART, "multipart/form-data; boundary=x", "tipo_de_conteudo", None, "multipart"),
    _caso(quadro(4, 3), "application/pdf", "tipo_de_conteudo", None, "tipo_pdf"),
    _caso(quadro(4, 3), "image/png", "tipo_de_conteudo", None, "tipo_png"),
    _caso(quadro(4, 3)[:-1], OCTETO, "formato_invalido", "truncado", "truncado"),
    _caso(quadro(4, 3) + b"x", OCTETO, "formato_invalido", "sobra", "sobra"),
    # Um caso por motivo de cabeçalho da tarefa 1 (só os 32 bytes do cabeçalho).
    _caso(cabecalho_cru(largura=5001, altura=1), OCTETO, "formato_invalido", "lado", "lado_largura"),
    _caso(cabecalho_cru(largura=1, altura=5001), OCTETO, "formato_invalido", "lado", "lado_altura"),
    _caso(cabecalho_cru(largura=0, altura=3), OCTETO, "formato_invalido", "lado", "lado_zero"),
    _caso(cabecalho_cru(largura=4001, altura=4000), OCTETO, "formato_invalido", "pontos", "pontos"),
    _caso(cabecalho_cru(canais=4), OCTETO, "formato_invalido", "canais", "canais"),
    _caso(cabecalho_cru(bits=16), OCTETO, "formato_invalido", "bits", "bits"),
    _caso(cabecalho_cru(reservado=1), OCTETO, "formato_invalido", "reservado", "reservado"),
    _caso(cabecalho_cru(pagina=0), OCTETO, "formato_invalido", "pagina", "pagina_zero"),
    _caso(cabecalho_cru(pagina=2, total=1), OCTETO, "formato_invalido", "pagina", "pagina_alem_do_total"),
    _caso(cabecalho_cru(total=0, pagina=0), OCTETO, "formato_invalido", "total", "total_zero"),
    _caso(cabecalho_cru(total=101), OCTETO, "formato_invalido", "total", "total_acima"),
    _caso(cabecalho_cru(dpi=49), OCTETO, "formato_invalido", "dpi", "dpi_baixo"),
    _caso(cabecalho_cru(dpi=601), OCTETO, "formato_invalido", "dpi", "dpi_alto"),
    # A mais: assinatura quase certa, cabeçalho curto, corpo vazio, dois quadros, compressão.
    _caso(cabecalho_cru(magica=b"SDLKPX02") + bytes(36), OCTETO, "formato_invalido", "assinatura", "versao_02"),
    _caso(quadro(4, 3)[:20], OCTETO, "formato_invalido", "truncado", "cabecalho_curto"),
    _caso(quadro(4, 3)[:31], OCTETO, "formato_invalido", "truncado", "cabecalho_31"),
    _caso(b"", OCTETO, "formato_invalido", "truncado", "vazio"),
    _caso(quadro(4, 3, pagina=1, total=2) + quadro(4, 3, pagina=2, total=2), OCTETO, "formato_invalido", "sobra",
          "dois_quadros"),
    _caso(gzip.compress(quadro(4, 3)), OCTETO, "formato_invalido", "assinatura", "quadro_comprimido"),
    _caso(quadro(4, 3), "application/octet-stream; charset=binary", "tipo_de_conteudo", None, "tipo_com_parametro"),
    _caso(quadro(4, 3), "APPLICATION/OCTET-STREAM", "tipo_de_conteudo", None, "tipo_maiusculo"),
    _caso(quadro(4, 3), "text/plain", "tipo_de_conteudo", None, "texto"),
    _caso(quadro(4, 3), None, "tipo_de_conteudo", None, "sem_tipo"),
]


@pytest.mark.parametrize("corpo,tipo,erro,motivo", CASOS_RECUSADOS)
def test_entrada_recusada(fake, srv, corpo, tipo, erro, motivo):
    status, r = pedir(srv, "POST", "/ler-pagina", corpo, tipo=tipo)
    assert status == 400
    assert r == ({"erro": erro} if motivo is None else {"erro": erro, "motivo": motivo})
    assert fake.pedidos == []
    assert esperar(lambda: srv.em_curso == 0)


def test_quadro_certo_entra(fake, srv):
    # Controle dos casos acima: o mesmo quadro, com o tipo certo, chega ao modelo.
    status, r = pedir(srv, "POST", "/ler-pagina", quadro(4, 3))
    assert status == 200 and r["estado"] == "pronta"
    assert len(fake.pedidos) == 1


def test_dois_tipos_de_conteudo_recusados(fake, srv):
    q = quadro(4, 3)
    cabecalhos = [("Authorization", autorizacao(srv)), ("Content-Type", OCTETO), ("Content-Type", OCTETO),
                  ("Content-Length", str(len(q)))]
    status, _, r = cru(srv, pedido_http("POST", "/ler-pagina", cabecalhos, q))
    assert (status, r) == (400, {"erro": "tipo_de_conteudo"})
    assert fake.pedidos == []


@pytest.mark.parametrize("cabecalhos,corpo", [
    pytest.param([], b"", id="sem_content_length"),
    pytest.param([("Transfer-Encoding", "chunked")], b"%x\r\n" % len(quadro(4, 3)) + quadro(4, 3) + b"\r\n0\r\n\r\n",
                 id="em_pedacos"),
    pytest.param([("Transfer-Encoding", "chunked"), ("Content-Length", str(len(quadro(4, 3))))], quadro(4, 3),
                 id="em_pedacos_com_tamanho"),
    pytest.param([("Transfer-Encoding", "identity"), ("Content-Length", str(len(quadro(4, 3))))], quadro(4, 3),
                 id="identity"),
    pytest.param([("Content-Length", "abc")], b"", id="tamanho_texto"),
    pytest.param([("Content-Length", "-68")], b"", id="tamanho_negativo"),
    pytest.param([("Content-Length", "+68")], quadro(4, 3), id="tamanho_com_sinal"),
    pytest.param([("Content-Length", "6_8")], quadro(4, 3), id="tamanho_com_sublinhado"),
    pytest.param([("Content-Length", "68.0")], quadro(4, 3), id="tamanho_decimal"),
    pytest.param([("Content-Length", "")], b"", id="tamanho_vazio"),
    pytest.param([("Content-Length", "68"), ("Content-Length", "68")], quadro(4, 3), id="dois_tamanhos"),
])
def test_sem_tamanho_e_em_pedacos(fake, srv, cabecalhos, corpo):
    base = [("Authorization", autorizacao(srv)), ("Content-Type", OCTETO)]
    status, _, r = cru(srv, pedido_http("POST", "/ler-pagina", base + cabecalhos, corpo))
    assert (status, r) == (400, {"erro": "sem_tamanho"})
    assert fake.pedidos == []
    assert esperar(lambda: srv.em_curso == 0)


@pytest.mark.parametrize("tamanho", [str(TETO_QUADRO + 1), "9" * 30, "0" * 40 + str(TETO_QUADRO + 1)])
def test_corpo_grande_demais(fake, srv, tamanho):
    # Content-Length acima de 32 + 48.000.000, sem mandar corpo: a recusa é imediata.
    cabecalhos = [("Authorization", autorizacao(srv)), ("Content-Type", OCTETO), ("Content-Length", tamanho)]
    inicio = time.monotonic()
    status, _, r = cru(srv, pedido_http("POST", "/ler-pagina", cabecalhos))
    assert time.monotonic() - inicio < 2
    assert (status, r) == (400, {"erro": "corpo_grande_demais"})
    assert fake.pedidos == [] and srv.em_curso == 0


def test_tamanho_no_teto_nao_e_grande_demais(fake, srv):
    # Exatamente 32 + 48.000.000 passa do teto de tamanho: o cabeçalho de 4000 x 4000 é lido e,
    # como o corpo não vem (escrita fechada), a recusa é por quadro truncado.
    cabecalhos = [("Authorization", autorizacao(srv)), ("Content-Type", OCTETO), ("Content-Length", str(TETO_QUADRO))]
    assert 4000 * 4000 == PONTOS_MAXIMOS
    with conectar(srv) as s:
        s.sendall(pedido_http("POST", "/ler-pagina", cabecalhos, cabecalho_cru(4000, 4000)))
        s.shutdown(socket.SHUT_WR)
        status, _, r = ler_resposta(s)
    assert (status, r) == (400, {"erro": "formato_invalido", "motivo": "truncado"})
    assert fake.pedidos == []
    assert esperar(lambda: srv.em_curso == 0)


def _pedido_para(rota: str, srv):
    if rota == "/ler-pagina":
        return "POST", quadro(4, 3), OCTETO
    if rota == "/conferir-documento":
        return "POST", b'{"cabecalhos": [{"laboratorio": null}]}', "application/json"
    return "GET", None, None


@pytest.mark.parametrize("rota", ["/ler-pagina", "/conferir-documento", "/catalogo", "/versao"])
def test_sem_codigo_ou_errado_401(fake, srv, rota):
    metodo, corpo, tipo = _pedido_para(rota, srv)
    codigo = srv.config.codigo.decode("ascii")
    errados = [False, "Bearer " + secrets.token_hex(32), "Bearer " + codigo + "x", "Bearer " + codigo[:-1],
               "bearer " + codigo, "Bearer  " + codigo, "Basic " + codigo, codigo, "Bearer " + codigo + " ", ""]
    for errado in errados:
        status, cabecalhos, r = pedir_completo(srv, metodo, rota, corpo, tipo=tipo, codigo=errado)
        assert (status, r) == (401, {"erro": "nao_autorizado"}), errado
        assert cabecalhos["www-authenticate"] == "Bearer"
    assert fake.pedidos == []
    # Controle: com o código certo a rota responde.
    status, _ = pedir(srv, metodo, rota, corpo, tipo=tipo)
    assert status == 200


def test_dois_codigos_401(fake, srv):
    # Dois cabeçalhos Authorization, um certo e um errado: recusa.
    cabecalhos = [("Authorization", autorizacao(srv)), ("Authorization", "Bearer " + secrets.token_hex(32))]
    status, _, r = cru(srv, pedido_http("GET", "/versao", cabecalhos))
    assert (status, r) == (401, {"erro": "nao_autorizado"})


def test_saude_sem_codigo(fake, srv):
    assert pedir(srv, "GET", "/saude", codigo=False) == (200, {"leitura": "pronta", "modelo": "pronto"})
    fake.pronto = False
    assert pedir(srv, "GET", "/saude", codigo=False) == (503, {"leitura": "pronta", "modelo": "fora_do_ar"})


def test_401_sem_ler_o_corpo(fake, srv):
    # Cabeçalhos de uma página inteira, sem código e sem corpo: o 401 vem sem esperar o corpo.
    cabecalhos = [("Content-Type", OCTETO), ("Content-Length", str(GRANDE))]
    inicio = time.monotonic()
    status, cab, r = cru(srv, pedido_http("POST", "/ler-pagina", cabecalhos))
    assert time.monotonic() - inicio < 5
    assert (status, r) == (401, {"erro": "nao_autorizado"})
    assert cab["www-authenticate"] == "Bearer"
    assert srv.em_curso == 0 and fake.pedidos == []


def test_401_chega_mesmo_com_corpo_depois_do_cabecalho(fake, srv):
    # R28: o http.client manda o cabeçalho e depois o corpo, em envios separados. O 401 sai sem
    # ler o corpo, e o resto é descartado antes de fechar; fechar com dados não lidos viraria RST
    # e o cliente perderia o 401.
    corpo = quadro(300, 300)  # 270 KB
    for _ in range(5):
        conexao = http.client.HTTPConnection(*srv.server_address[:2], timeout=30)
        try:
            conexao.request("POST", "/ler-pagina", body=corpo, headers={"Content-Type": OCTETO})
            resposta = conexao.getresponse()
            assert (resposta.status, json.loads(resposta.read())) == (401, {"erro": "nao_autorizado"})
            assert resposta.getheader("WWW-Authenticate") == "Bearer"
        finally:
            conexao.close()
    # O mesmo por soquete, com o corpo mandado de propósito depois de o 401 já ter saído.
    with conectar(srv) as s:
        s.sendall(pedido_http("POST", "/ler-pagina", [("Content-Type", OCTETO), ("Content-Length", str(len(corpo)))]))
        time.sleep(0.2)
        s.sendall(corpo)
        status, _, r = ler_resposta(s)
    assert (status, r) == (401, {"erro": "nao_autorizado"})
    assert fake.pedidos == [] and srv.em_curso == 0


def test_corpo_descartado_depois_do_401_nao_chega_a_lugar_nenhum(fake, srv, capfd):
    # O corpo depois do 401 é descartado sem guardar nem interpretar: um pedido válido escondido
    # nele não é atendido, nada vai ao modelo, a resposta não ecoa nada e o registro tem uma linha só.
    capfd.readouterr()
    escondido = pedido_http("GET", "/versao", [("Authorization", autorizacao(srv))])
    corpo = escondido + b"Paciente Ficticia Zyxw EXAME QWJZ 987,654 " * 100
    with conectar(srv) as s:
        s.sendall(pedido_http("POST", "/conferir-documento", [("Content-Type", "application/json"),
                                                               ("Content-Length", str(len(corpo)))]))
        time.sleep(0.2)
        s.sendall(corpo)
        bruto = b""
        s.settimeout(10)
        while True:
            try:
                pedaco = s.recv(65536)
            except ConnectionResetError:
                break
            if not pedaco:
                break
            bruto += pedaco
    assert bruto.count(b"HTTP/1.0 ") == 1  # uma resposta só: o pedido escondido não foi interpretado
    assert bruto.startswith(b"HTTP/1.0 401 ")
    assert json.loads(bruto.partition(b"\r\n\r\n")[2]) == {"erro": "nao_autorizado"}
    assert fake.pedidos == []
    saida = capfd.readouterr()
    assert saida.out == ""
    linhas = saida.err.splitlines()
    assert len(linhas) == 1
    assert json.loads(linhas[0]) | {"pedido": None} == {"pedido": None, "rota": "/conferir-documento",
                                                        "status": 401, "erro": "nao_autorizado"}


def test_descarte_depois_do_401_tem_teto(fake, srv):
    # O descarte tem teto: o cliente que não para de mandar perde a conexão depois de no máximo
    # 1 MiB, e o que fica calado com o soquete aberto sai em cerca de 2 s.
    falhou_ao_mandar = threading.Event()
    with conectar(srv) as s:
        s.sendall(pedido_http("POST", "/ler-pagina", [("Content-Type", OCTETO), ("Content-Length", str(GRANDE))]))

        def mandar_sem_parar():
            try:
                for _ in range(64):
                    s.sendall(b"\0" * (1 << 20))
            except OSError:
                falhou_ao_mandar.set()

        linha = threading.Thread(target=mandar_sem_parar, daemon=True)
        linha.start()
        linha.join(20)
        assert falhou_ao_mandar.is_set()  # 64 MiB não passam: a conexão caiu antes
    with conectar(srv) as s:
        s.sendall(pedido_http("POST", "/ler-pagina", [("Content-Type", OCTETO), ("Content-Length", str(GRANDE))]))
        status, _, r = ler_resposta_sem_fim(s)
        assert status == 401
        inicio = time.monotonic()
        assert esperar(lambda: srv.conexoes == 0, 4)
        assert time.monotonic() - inicio < 3.0


def test_recusa_de_formato_solta_a_vaga_na_hora(fake, srv):
    # A recusa depois de ocupar a vaga (assinatura errada) solta a vaga antes do descarte curto:
    # com o cliente parado e o soquete aberto, em_curso volta a 0 logo.
    with conectar(srv) as s:
        s.sendall(pedido_http("POST", "/ler-pagina", _cabecalhos_http(srv, GRANDE), b"%PDF-1.7" + bytes(24)))
        status, _, r = ler_resposta_sem_fim(s)
        assert (status, r) == (400, {"erro": "formato_invalido", "motivo": "assinatura"})
        assert esperar(lambda: srv.em_curso == 0, 0.5)
    assert fake.pedidos == []


def ler_resposta_sem_fim(soquete, prazo: float = 5.0):
    """Lê uma resposta pelo Content-Length, sem esperar o servidor fechar."""
    soquete.settimeout(prazo)
    dados = b""
    while b"\r\n\r\n" not in dados:
        dados += soquete.recv(65536)
    cabeca, _, corpo = dados.partition(b"\r\n\r\n")
    linhas = cabeca.decode("latin-1").split("\r\n")
    cabecalhos = {k.strip().lower(): v.strip() for k, _, v in (l.partition(":") for l in linhas[1:])}
    while len(corpo) < int(cabecalhos["content-length"]):
        corpo += soquete.recv(65536)
    return int(linhas[0].split()[1]), cabecalhos, json.loads(corpo)


def test_ipv4_mapeado_qualquer_mesmo_sem_ajuda_do_python():
    # Do Python 3.13 em diante, ::ffff:0.0.0.0 já sai is_unspecified; no 3.10 e no 3.12 do contêiner,
    # não é garantido. A conferência própria cobre os dois.
    assert servico._qualquer_endereco(SimpleNamespace(is_unspecified=False,
                                                      ipv4_mapped=ipaddress.ip_address("0.0.0.0"))) is True
    assert servico._qualquer_endereco(SimpleNamespace(is_unspecified=False,
                                                      ipv4_mapped=ipaddress.ip_address("10.0.0.1"))) is False
    assert servico._qualquer_endereco(SimpleNamespace(is_unspecified=False, ipv4_mapped=None)) is False
    assert servico._qualquer_endereco(ipaddress.ip_address("0.0.0.0")) is True


def test_cabecalho_que_goteja(fake):
    # Prazo total e próprio para a linha do pedido e os cabeçalhos (prazo_cabecalho_s): um byte a
    # cada 0,3 s nunca estoura o prazo de cada leitura, mas a conexão cai em pouco mais de 1 s,
    # antes do código de acesso, mesmo com prazo_leitura_s de 30 s.
    with iniciar(fake, prazo_cabecalho_s=1, prazo_leitura_s=30) as srv:
        parar = threading.Event()
        s = conectar(srv)
        cabeca = b"GET /versao HTTP/1.1\r\nX-Ficticio: " + b"a" * 100

        def gotejar():
            try:
                for i in range(len(cabeca)):
                    s.sendall(cabeca[i:i + 1])
                    if parar.wait(0.3):
                        return
            except OSError:
                pass

        linha = threading.Thread(target=gotejar, daemon=True)
        inicio = time.monotonic()
        linha.start()
        try:
            status, _, r = ler_resposta(s, prazo=10)
            assert time.monotonic() - inicio < 2.0
            assert (status, r) == (408, {"erro": "prazo_esgotado"})
            assert esperar(lambda: srv.conexoes == 0, 2)
        finally:
            parar.set()
            linha.join(5)
            s.close()
        assert fake.pedidos == []


def test_conexao_calada_cai_sem_registro(fake, capfd):
    # Conexão que não manda nada cai no prazo, sem resposta e sem linha de registro.
    capfd.readouterr()
    with iniciar(fake, prazo_cabecalho_s=1, prazo_leitura_s=30) as srv:
        with conectar(srv) as s:
            assert esperar(lambda: srv.conexoes == 1, 2)
            inicio = time.monotonic()
            s.settimeout(5)
            assert s.recv(10) == b""
            assert time.monotonic() - inicio < 2.0
        assert esperar(lambda: srv.conexoes == 0, 2)
    assert capfd.readouterr().err == ""


def _linhas_de_recusa(texto: str) -> list:
    return [e for e in (json.loads(l) for l in texto.splitlines()) if "conexoes_recusadas" in e]


def test_teto_de_conexoes(fake, capfd):
    # Conexões caladas não viram threads sem fim: acima de max_conexoes, a conexão é recusada
    # na hora (503 fila_cheia, sem thread), e o número de threads não cresce com a enxurrada.
    # O registro das recusas é agregado: no máximo uma linha por segundo, com a contagem.
    capfd.readouterr()
    with iniciar(fake, teto_modelo=1, max_em_curso=2, max_conexoes=4, prazo_cabecalho_s=3) as srv:
        base = threading.active_count()
        caladas = [conectar(srv) for _ in range(4)]
        try:
            assert esperar(lambda: srv.conexoes == 4, 3)
            inicio_recusas = time.monotonic()
            recusadas = [conectar(srv) for _ in range(30)]
            try:
                for s in recusadas:
                    inicio = time.monotonic()
                    status, _, r = ler_resposta(s, prazo=5)
                    assert (status, r) == (503, {"erro": "fila_cheia"})
                    assert time.monotonic() - inicio < 1.0
                assert srv.conexoes == 4 and srv.maximo_conexoes == 4
                # As 4 conexões, o relator e o escoadouro das recusas: fixo, não cresce com as 30 recusas.
                assert threading.active_count() - base <= 6
            finally:
                for s in recusadas:
                    s.close()
            time.sleep(1.2)  # passa um período do relator
        finally:
            for s in caladas:
                s.close()
        assert esperar(lambda: srv.conexoes == 0, 5)
        assert pedir(srv, "POST", "/ler-pagina", quadro(4, 3))[0] == 200
    # Lido uma vez só, depois de server_close (que espera o relator): ler o capfd enquanto outra
    # thread escreve pode perder a linha.
    periodo = time.monotonic() - inicio_recusas
    lidas = _linhas_de_recusa(capfd.readouterr().err)
    assert sum(e["conexoes_recusadas"] for e in lidas) == 30
    assert len(lidas) <= periodo + 1
    assert all(e == {"status": 503, "erro": "fila_cheia", "conexoes_recusadas": e["conexoes_recusadas"]}
               for e in lidas)


def _encher_o_teto(srv, n: int = 4):
    caladas = [conectar(srv) for _ in range(n)]
    assert esperar(lambda: srv.conexoes == n, 3)
    return caladas


def test_recusa_no_teto_chega_mesmo_com_corpo(fake):
    # Como a R28 do 401: a recusa no teto responde, fecha a escrita e descarta o que o cliente
    # mandar antes de fechar. Sem isso, o pedido não lido vira RST e o cliente perde o 503.
    corpo = quadro(300, 300)  # 270 KB, mandados pelo http.client depois do cabeçalho
    with iniciar(fake, teto_modelo=1, max_em_curso=2, max_conexoes=4, prazo_cabecalho_s=10) as srv:
        caladas = _encher_o_teto(srv)
        try:
            for _ in range(5):
                assert pedir(srv, "GET", "/saude", codigo=False) == (503, {"erro": "fila_cheia"})
                conexao = http.client.HTTPConnection(*srv.server_address[:2], timeout=30)
                try:
                    conexao.request("POST", "/ler-pagina", body=corpo, headers={"Content-Type": OCTETO})
                    resposta = conexao.getresponse()
                    assert (resposta.status, json.loads(resposta.read())) == (503, {"erro": "fila_cheia"})
                finally:
                    conexao.close()
            assert srv.conexoes == 4  # as recusadas nunca entram na conta
        finally:
            for s in caladas:
                s.close()
    assert fake.pedidos == []


def test_recusa_no_teto_descarta_no_maximo_1_mib_e_fecha_em_2_s(fake):
    with iniciar(fake, teto_modelo=1, max_em_curso=2, max_conexoes=4, prazo_cabecalho_s=10) as srv:
        caladas = _encher_o_teto(srv)
        try:
            # Quem não para de mandar perde a conexão: 64 MiB não passam, e o descarte para em 1 MiB.
            caiu = threading.Event()
            with conectar(srv) as s:
                def mandar_sem_parar():
                    try:
                        s.sendall(pedido_http("POST", "/ler-pagina", [("Content-Type", OCTETO),
                                                                      ("Content-Length", str(GRANDE))]))
                        for _ in range(64):
                            s.sendall(b"\0" * (1 << 20))
                    except OSError:
                        caiu.set()

                linha = threading.Thread(target=mandar_sem_parar, daemon=True)
                linha.start()
                linha.join(20)
                assert caiu.is_set()
            assert 0 < srv.escoadouro.maior_descarte <= 1 << 20
            # Quem fica calado com o soquete aberto recebe o 503 e sai do escoadouro em até 2 s.
            with conectar(srv) as s:
                s.sendall(pedido_http("GET", "/saude", []))
                status, _, r = ler_resposta_sem_fim(s)
                assert (status, r) == (503, {"erro": "fila_cheia"})
                inicio = time.monotonic()
                # O 503 sai antes de a conexão chegar ao escoadouro: espera ela entrar.
                assert esperar(lambda: srv.escoadouro.ativos >= 1, 1)
                assert esperar(lambda: srv.escoadouro.ativos == 0, 4)
                assert time.monotonic() - inicio < 2.3
            assert srv.conexoes == 4
        finally:
            for s in caladas:
                s.close()


def test_408_chega_mesmo_com_o_cliente_mandando_depois(fake):
    # O 408 também fecha a escrita e descarta: o cliente atrasado que ainda manda recebe o 408.
    with iniciar(fake, prazo_leitura_s=1) as srv:
        q = quadro(100, 100)
        with conectar(srv) as s:
            s.sendall(pedido_http("POST", "/ler-pagina", _cabecalhos_http(srv, len(q)), q[:32 + 100]))
            time.sleep(1.4)
            s.sendall(q[32 + 100:32 + 100 + 200_000])
            status, _, r = ler_resposta(s)
        assert (status, r) == (408, {"erro": "prazo_esgotado"})
        assert esperar(lambda: srv.em_curso == 0, 1)


def test_408_e_cabecalho_cortado_nao_seguram_a_vaga_de_conexao(fake):
    # O descarte depois do 408 (cabeçalho ou corpo) e do cabeçalho cortado vai para o escoadouro,
    # que não ocupa vaga: a vaga de conexão volta logo, mesmo com o cliente ainda mandando.
    with iniciar(fake, prazo_cabecalho_s=1, prazo_leitura_s=1) as srv:
        parar = threading.Event()
        s = conectar(srv)

        def gotejar(dados):
            try:
                for i in range(len(dados)):
                    s.sendall(dados[i:i + 1])
                    if parar.wait(0.2):
                        return
            except OSError:
                pass

        linha = threading.Thread(target=gotejar, args=(b"GET /versao HTTP/1.1\r\nX-Ficticio: " + b"a" * 100,),
                                 daemon=True)
        linha.start()
        try:
            status, _, r = ler_resposta_sem_fim(s)
            assert (status, r) == (408, {"erro": "prazo_esgotado"})
            assert esperar(lambda: srv.conexoes == 0, 0.5)  # o gotejo continua, e a vaga já voltou
            assert esperar(lambda: srv.escoadouro.ativos >= 1, 1)
        finally:
            parar.set()
            linha.join(5)
            s.close()

        q = quadro(100, 100)
        with conectar(srv) as s:
            s.sendall(pedido_http("POST", "/ler-pagina", _cabecalhos_http(srv, len(q)), q[:32 + 100]))
            status, _, r = ler_resposta_sem_fim(s)
            assert (status, r) == (408, {"erro": "prazo_esgotado"})
            assert esperar(lambda: srv.conexoes == 0 and srv.em_curso == 0, 0.5)

        with conectar(srv) as s:
            s.sendall(b"GET /versao HTTP/1.1\r\nAuthorization: Bearer ")
            s.shutdown(socket.SHUT_WR)
            status, _, r = ler_resposta_sem_fim(s)
            assert (status, r) == (400, {"erro": "pedido_invalido"})
            assert esperar(lambda: srv.conexoes == 0, 0.5)
    assert fake.pedidos == []


class _ThreadQueNaoSobe:
    def __init__(self, *args, **kwargs):
        pass

    def start(self):
        raise RuntimeError("não foi possível criar a thread (simulado)")


def test_escoadouro_sobrevive_a_excecao_no_laco(fake, monkeypatch):
    # Uma exceção no laço do escoadouro fecha o soquete que deu erro e o laço segue:
    # a thread não morre e a contagem não fica presa.
    with iniciar(fake, teto_modelo=1, max_em_curso=2, max_conexoes=4, prazo_cabecalho_s=10) as srv:
        caladas = _encher_o_teto(srv)
        original = srv.escoadouro._escoar
        falhas = []

        def falha_uma_vez(*args):
            if not falhas:
                falhas.append(1)
                raise RuntimeError("erro simulado no escoadouro")
            return original(*args)

        monkeypatch.setattr(srv.escoadouro, "_escoar", falha_uma_vez)
        try:
            for _ in range(2):
                with conectar(srv) as s:
                    # Lê o 503 antes de mandar: o soquete que dá erro é fechado com dados não lidos.
                    assert ler_resposta_sem_fim(s)[:3:2] == (503, {"erro": "fila_cheia"})
                    assert esperar(lambda: srv.escoadouro.ativos >= 1, 1)
                    try:
                        s.sendall(pedido_http("GET", "/saude", []))
                    except OSError:
                        pass
                    assert esperar(lambda: srv.escoadouro.ativos == 0, 3)
            assert falhas == [1]
            assert srv.escoadouro.viva()
        finally:
            for s in caladas:
                s.close()


def test_escoadouro_sem_thread_fecha_na_hora_e_avisa(fake, capfd):
    # Se a thread do escoadouro não sobe, a conexão fecha na hora (sem ficar presa na conta), um
    # aviso só com contagem vai ao registro, e server_close não quebra.
    capfd.readouterr()
    with iniciar(fake, teto_modelo=1, max_em_curso=2, max_conexoes=4, prazo_cabecalho_s=10) as srv:
        srv.escoadouro._criar_thread = _ThreadQueNaoSobe
        caladas = _encher_o_teto(srv)
        try:
            with conectar(srv) as s:  # sem mandar nada: o fechamento na hora não vira RST
                status, _, r = ler_resposta(s)
            assert (status, r) == (503, {"erro": "fila_cheia"})
            assert srv.escoadouro.ativos == 0 and not srv.escoadouro.viva()
        finally:
            for s in caladas:
                s.close()
    # O capfd só é lido depois de server_close, que espera o relator escrever o que falta: ler o
    # capfd enquanto outra thread escreve pode perder a linha (leitura e truncamento não são atômicos).
    avisos = [e for e in (json.loads(l) for l in capfd.readouterr().err.splitlines()) if e.get("erro") == "erro_interno"]
    assert avisos == [{"status": 500, "erro": "erro_interno", "conexoes_recusadas": 1}]


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")  # a morte é de propósito
def test_escoadouro_com_thread_morta_fecha_na_hora(fake, monkeypatch):
    # A thread que morre (exceção fora do alcance do laço) marca o escoadouro como morto: a
    # conexão seguinte fecha na hora, e nada fica preso na contagem.
    with iniciar(fake, teto_modelo=1, max_em_curso=2, max_conexoes=4, prazo_cabecalho_s=10) as srv:
        def morre(*args):
            raise SystemExit()

        monkeypatch.setattr(srv.escoadouro, "_passo", morre)
        caladas = _encher_o_teto(srv)
        try:
            for _ in range(2):
                with conectar(srv) as s:  # sem mandar nada: o fechamento na hora não vira RST
                    assert ler_resposta(s)[:3:2] == (503, {"erro": "fila_cheia"})
            assert esperar(lambda: srv.escoadouro.ativos == 0 and not srv.escoadouro.viva(), 3)
        finally:
            for s in caladas:
                s.close()


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_escoadouro_com_seletor_que_falha(monkeypatch):
    # O DefaultSelector levantando (por exemplo EMFILE) mata a thread pelo finally: o escoadouro
    # fica morto, tudo o que esperava fecha e conta como aviso, e receber passa a fechar na hora.
    def sem_descritor():
        raise OSError(24, "Too many open files (simulado)")

    avisos = []
    escoadouro = servico._Escoadouro(avisar=lambda: avisos.append(1))
    monkeypatch.setattr(servico.selectors, "DefaultSelector", sem_descritor)
    pares = [socket.socketpair() for _ in range(6)]
    try:
        for lado, _ in pares:
            escoadouro.receber(lado)
        assert esperar(lambda: escoadouro.ativos == 0 and escoadouro.pendentes() == 0, 2), \
            (escoadouro.ativos, escoadouro.pendentes())
        assert all(lado.fileno() == -1 for lado, _ in pares)
        assert not escoadouro.viva()
        assert escoadouro.tirar_avisos() == 6 and avisos
        extra = socket.socketpair()
        escoadouro.receber(extra[0])
        assert extra[0].fileno() == -1 and escoadouro.ativos == 0 and escoadouro.tirar_avisos() == 1
        extra[1].close()
    finally:
        escoadouro.parar()
        for a, b in pares:
            a.close()
            b.close()


class _ThreadQueSome:
    """Sobe sem erro, mas nunca roda: como uma thread que morreu sem passar pelo finally."""

    def __init__(self, *args, **kwargs):
        pass

    def start(self):
        pass

    def is_alive(self):
        return False


def test_escoadouro_com_thread_que_some_sem_finally():
    # receber confere is_alive(): com a thread sumida, o que esperava por ela e a conexão nova
    # fecham na hora, contam como aviso, e nada fica preso na contagem.
    avisos = []
    escoadouro = servico._Escoadouro(avisar=lambda: avisos.append(1))
    escoadouro._criar_thread = _ThreadQueSome
    a, a_par = socket.socketpair()
    b, b_par = socket.socketpair()
    try:
        escoadouro.receber(a)  # entra na fila de uma thread que nunca vai rodar
        assert escoadouro.ativos == 1 and escoadouro.pendentes() == 1
        escoadouro.receber(b)
        assert a.fileno() == -1 and b.fileno() == -1
        assert escoadouro.ativos == 0 and escoadouro.pendentes() == 0
        assert escoadouro.tirar_avisos() == 2 and avisos
        assert not escoadouro.viva()
    finally:
        escoadouro.parar()
        for s in (a, a_par, b, b_par):
            s.close()


def test_escoadouro_desconta_uma_vez_so(monkeypatch):
    # Uma conexão que fecha e depois dá erro no mesmo passo é solta duas vezes: a contagem
    # desconta uma vez só, e a conexão que segue escoando continua contada.
    escoadouro = servico._Escoadouro()
    original = escoadouro._escoar

    def escoa_e_falha(ativas, seletor, conexao):
        original(ativas, seletor, conexao)
        raise RuntimeError("erro simulado depois de soltar a conexão")

    monkeypatch.setattr(escoadouro, "_escoar", escoa_e_falha)
    a, a_par = socket.socketpair()
    b, b_par = socket.socketpair()
    try:
        escoadouro.receber(a)
        escoadouro.receber(b)
        assert esperar(lambda: escoadouro.pendentes() == 0, 1)
        a_par.close()  # fim de fluxo em a: o escoadouro solta a e, no mesmo passo, o erro solta de novo
        assert esperar(lambda: a.fileno() == -1, 2)
        time.sleep(0.2)
        assert escoadouro.ativos == 1  # só b, que segue escoando
        assert esperar(lambda: b.fileno() == -1, 4)  # b sai no prazo de 2 s
        time.sleep(0.2)
        assert escoadouro.ativos == 0
    finally:
        escoadouro.parar()
        for s in (a, a_par, b, b_par):
            s.close()


def test_escoadouro_acima_do_limite_fecha_na_hora():
    # Acima de _MAX_ESCOANDO, a conexão fecha na hora (o RST volta, de propósito): sem bloquear
    # e sem crescer a fila nem a contagem.
    escoadouro = servico._Escoadouro()
    pares = [socket.socketpair() for _ in range(servico._MAX_ESCOANDO + 1)]
    try:
        for lado, _ in pares[:-1]:
            escoadouro.receber(lado)
        assert escoadouro.ativos == servico._MAX_ESCOANDO
        inicio = time.monotonic()
        excedente = pares[-1][0]
        escoadouro.receber(excedente)
        assert time.monotonic() - inicio < 0.1
        assert excedente.fileno() == -1  # fechado na hora
        assert escoadouro.ativos == servico._MAX_ESCOANDO
        assert esperar(lambda: escoadouro.pendentes() == 0, 2)
    finally:
        escoadouro.parar()
        for a, b in pares:
            a.close()
            b.close()
    assert escoadouro.ativos == 0


def test_get_com_corpo_recebe_a_resposta(fake, srv):
    # GET que traz corpo: a resposta sai sem ler o corpo, e o corpo é descartado antes de fechar.
    for _ in range(5):
        conexao = http.client.HTTPConnection(*srv.server_address[:2], timeout=30)
        try:
            conexao.request("GET", "/saude", body=b"x" * 300_000)
            resposta = conexao.getresponse()
            assert (resposta.status, json.loads(resposta.read())) == (200, {"leitura": "pronta", "modelo": "pronto"})
        finally:
            conexao.close()


def test_conexoes_caladas_nao_seguram_a_saude_por_muito_tempo(fake):
    # Com o teto cheio de conexões caladas, /saude leva 503; com o prazo próprio e curto do
    # cabeçalho, elas caem em cerca de 1 s (e não nos 30 s de prazo_leitura_s) e /saude volta.
    with iniciar(fake, teto_modelo=1, max_em_curso=2, max_conexoes=4, prazo_cabecalho_s=1,
                 prazo_leitura_s=30) as srv:
        caladas = [conectar(srv) for _ in range(4)]
        try:
            assert esperar(lambda: srv.conexoes == 4, 3)
            assert pedir(srv, "GET", "/saude", codigo=False) == (503, {"erro": "fila_cheia"})
            inicio = time.monotonic()
            assert esperar(lambda: srv.conexoes == 0, 5)
            assert time.monotonic() - inicio < 2.5
            assert pedir(srv, "GET", "/saude", codigo=False) == (200, {"leitura": "pronta", "modelo": "pronto"})
        finally:
            for s in caladas:
                s.close()


def test_recusa_nao_trava_com_stderr_entupido(fake, monkeypatch):
    # Um stderr que não aceita escrita (pipe cheio) não trava a aceitação: as recusas no teto
    # continuam saindo na hora, porque a linha de registro delas é escrita por outra thread.
    solta = threading.Event()

    class Entupido:
        def write(self, texto):
            solta.wait(20)
            return len(texto)

        def flush(self):
            pass

    with iniciar(fake, teto_modelo=1, max_em_curso=2, max_conexoes=4, prazo_cabecalho_s=10) as srv:
        caladas = [conectar(srv) for _ in range(4)]
        try:
            assert esperar(lambda: srv.conexoes == 4, 3)
            monkeypatch.setattr(sys, "stderr", Entupido())
            fim = time.monotonic() + 2.5  # passa de um período do relator, que fica preso escrevendo
            recusas = 0
            while time.monotonic() < fim:
                with conectar(srv) as s:
                    inicio = time.monotonic()
                    status, _, r = ler_resposta(s, prazo=5)
                    assert (status, r) == (503, {"erro": "fila_cheia"})
                    assert time.monotonic() - inicio < 1.0
                recusas += 1
            assert recusas >= 10
        finally:
            solta.set()
            for s in caladas:
                s.close()


def test_cabecalho_grande_demais(fake, srv):
    # O único cliente é o módulo: pedido e cabeçalhos juntos têm teto de 16 KB.
    grande = pedido_http("GET", "/versao", [("Authorization", autorizacao(srv)), ("X-Ficticio", "a" * 16_400)])
    assert len(grande) > 16 * 1024
    status, cab, r = cru(srv, grande)
    assert (status, r) == (431, {"erro": "pedido_invalido"})
    assert cab["content-type"].startswith("application/json")
    # No limite, passa.
    no_limite = [("Authorization", autorizacao(srv)), ("X-Ficticio", "a" * 15_000)]
    assert len(pedido_http("GET", "/versao", no_limite)) < 16 * 1024
    assert cru(srv, pedido_http("GET", "/versao", no_limite))[0] == 200


def test_cabecalho_cortado_no_meio(fake, srv):
    # O cliente fecha a escrita no meio dos cabeçalhos: 400 pedido_invalido, nada processado.
    with conectar(srv) as s:
        s.sendall(b"GET /versao HTTP/1.1\r\nAuthorization: " + autorizacao(srv).encode("ascii"))
        s.shutdown(socket.SHUT_WR)
        status, _, r = ler_resposta(s)
    assert (status, r) == (400, {"erro": "pedido_invalido"})


def _cabecalhos_http(srv, tamanho: int):
    return [("Authorization", autorizacao(srv)), ("Content-Type", OCTETO), ("Content-Length", str(tamanho))]


def test_cliente_que_para_no_meio(fake):
    # Foco da revisão 3: manda o cabeçalho e 100 bytes do corpo e para; a vaga volta.
    with iniciar(fake, prazo_leitura_s=1) as srv:
        q = quadro(100, 100)
        with conectar(srv) as s:
            s.sendall(pedido_http("POST", "/ler-pagina", _cabecalhos_http(srv, len(q)), q[:32 + 100]))
            assert esperar(lambda: srv.em_curso == 1, 2)
            parou = time.monotonic()
            assert esperar(lambda: srv.em_curso == 0, 3)
            assert time.monotonic() - parou < 3
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(4, 3))
        assert status == 200 and r["estado"] == "pronta"
        assert len(fake.pedidos) == 1


def test_cliente_que_cai_no_meio(fake):
    # O cliente fecha a conexão no meio do corpo: a vaga volta logo, sem esperar o prazo.
    with iniciar(fake, prazo_leitura_s=30) as srv:
        q = quadro(100, 100)
        s = conectar(srv)
        s.sendall(pedido_http("POST", "/ler-pagina", _cabecalhos_http(srv, len(q)), q[:32 + 100]))
        assert esperar(lambda: srv.em_curso == 1, 2)
        s.close()
        assert esperar(lambda: srv.em_curso == 0, 3)
        assert pedir(srv, "POST", "/ler-pagina", quadro(4, 3))[0] == 200
        assert len(fake.pedidos) == 1


def test_cliente_que_goteja(fake):
    # Um byte a cada 0,3 s nunca estoura o prazo de cada leitura (1 s), mas o corpo inteiro
    # tem o mesmo prazo: a vaga volta em pouco mais de 1 s.
    with iniciar(fake, prazo_leitura_s=1) as srv:
        q = quadro(100, 100)
        parar = threading.Event()
        s = conectar(srv)

        def gotejar():
            try:
                for i in range(30):
                    if parar.wait(0.3):
                        return
                    s.sendall(q[32 + i:33 + i])
            except OSError:
                pass

        s.sendall(pedido_http("POST", "/ler-pagina", _cabecalhos_http(srv, len(q)), q[:32]))
        linha = threading.Thread(target=gotejar, daemon=True)
        linha.start()
        try:
            assert esperar(lambda: srv.em_curso == 1, 2)
            inicio = time.monotonic()
            assert esperar(lambda: srv.em_curso == 0, 3)
            assert time.monotonic() - inicio < 2.5
        finally:
            parar.set()
            linha.join(5)
            s.close()
        assert fake.pedidos == []


def test_fila_cheia():
    # Foco da revisão 4: teto 1, max_em_curso 2, modelo falso segurando.
    liberar = threading.Event()
    with ModeloFalso(lambda corpo: PAGINA_VAZIA, liberar=liberar) as fake, \
            iniciar(fake, teto_modelo=1, max_em_curso=2) as srv:
        resultados = []
        linhas = [threading.Thread(target=lambda: resultados.append(pedir(srv, "POST", "/ler-pagina", quadro(4, 3))))
                  for _ in range(2)]
        try:
            for linha in linhas:
                linha.start()
            assert esperar(lambda: srv.em_curso == 2 and fake.em_curso == 1, 10)
            # A terceira manda só os cabeçalhos de uma página grande: a recusa vem sem ler o corpo.
            inicio = time.monotonic()
            status, _, r = cru(srv, pedido_http("POST", "/ler-pagina", _cabecalhos_http(srv, GRANDE)))
            assert time.monotonic() - inicio < 2
            assert (status, r) == (503, {"erro": "fila_cheia"})
        finally:
            liberar.set()
            for linha in linhas:
                linha.join(30)
        assert sorted(s for s, _ in resultados) == [200, 200]
        assert fake.maximo_simultaneo == 1
        assert len(fake.pedidos) == 2
        assert esperar(lambda: srv.em_curso == 0)


def test_teto_de_chamadas():
    liberar = threading.Event()
    with ModeloFalso(lambda corpo: PAGINA_VAZIA, liberar=liberar) as fake, \
            iniciar(fake, teto_modelo=2, max_em_curso=8) as srv:
        resultados = []
        linhas = [threading.Thread(target=lambda: resultados.append(pedir(srv, "POST", "/ler-pagina", quadro(4, 3))))
                  for _ in range(5)]
        try:
            for linha in linhas:
                linha.start()
            assert esperar(lambda: srv.em_curso == 5 and fake.em_curso == 2, 10)
            time.sleep(0.3)
            assert fake.em_curso == 2
        finally:
            liberar.set()
            for linha in linhas:
                linha.join(30)
        assert [s for s, _ in resultados] == [200] * 5
        assert fake.maximo_simultaneo == 2
        assert len(fake.pedidos) == 5


def test_teto_de_preparos(fake, monkeypatch):
    # Memória: o preparo de uma página no teto chega a centenas de MB; no máximo `teto_preparo`
    # preparos ao mesmo tempo, mesmo com o teto do modelo e as vagas bem acima.
    trava = threading.Lock()
    contagem = {"agora": 0, "maximo": 0}
    original = imagem.endireitar_pagina

    def endireitar_devagar(bgr):
        with trava:
            contagem["agora"] += 1
            contagem["maximo"] = max(contagem["maximo"], contagem["agora"])
        try:
            time.sleep(0.15)
            return original(bgr)
        finally:
            with trava:
                contagem["agora"] -= 1

    monkeypatch.setattr(imagem, "endireitar_pagina", endireitar_devagar)
    with iniciar(fake, teto_preparo=2, teto_modelo=8, max_em_curso=8) as srv:
        resultados = []
        linhas = [threading.Thread(target=lambda: resultados.append(pedir(srv, "POST", "/ler-pagina", quadro(4, 3))))
                  for _ in range(6)]
        for linha in linhas:
            linha.start()
        for linha in linhas:
            linha.join(30)
    assert [s for s, _ in resultados] == [200] * 6
    assert contagem["maximo"] == 2


def test_teto_de_preparos_padrao():
    assert Configuracao(endereco="127.0.0.1", codigo=secrets.token_hex(32).encode()).teto_preparo == 4


# Configuração

def _env(**extra):
    base = {"LEITURA_ENDERECO": "10.10.1.6", "LEITURA_CODIGO": secrets.token_hex(32)}
    base.update(extra)
    return {k: v for k, v in base.items() if v is not None}


def test_configuracao_do_ambiente_padrao():
    env = _env()
    c = Configuracao.do_ambiente(env)
    assert (c.endereco, c.porta, c.url_modelo, c.nome_modelo) == ("10.10.1.6", 8100, "http://127.0.0.1:8000",
                                                                  "Qwen/Qwen3.5-4B")
    assert (c.teto_modelo, c.max_em_curso, c.prazo_modelo_s, c.prazo_leitura_s, c.teto_preparo) == (16, 32, 600.0,
                                                                                                    60.0, 4)
    assert c.max_conexoes == 64
    assert c.prazo_cabecalho_s == 5.0
    assert c.codigo == env["LEITURA_CODIGO"].encode("ascii")
    assert env["LEITURA_CODIGO"] not in repr(c)


def test_configuracao_do_ambiente_com_valores(tmp_path):
    codigo = secrets.token_hex(40)
    arquivo = tmp_path / "codigo"
    arquivo.write_text(codigo + "\n", encoding="ascii")
    env = {"LEITURA_ENDERECO": "127.0.0.1", "LEITURA_PORTA": "8101", "LEITURA_URL_MODELO": "http://127.0.0.1:8001",
           "LEITURA_NOME_MODELO": "Qwen/Qwen3.5-4B", "LEITURA_TETO_MODELO": "8", "LEITURA_MAX_EM_CURSO": "8",
           "LEITURA_PRAZO_MODELO_S": "120.5", "LEITURA_PRAZO_LEITURA_S": "30", "LEITURA_TETO_PREPARO": "2",
           "LEITURA_MAX_CONEXOES": "20", "LEITURA_PRAZO_CABECALHO_S": "2.5", "LEITURA_CODIGO_ARQUIVO": str(arquivo)}
    c = Configuracao.do_ambiente(env)
    assert (c.porta, c.url_modelo, c.teto_modelo, c.max_em_curso, c.prazo_modelo_s, c.prazo_leitura_s,
            c.teto_preparo, c.max_conexoes, c.prazo_cabecalho_s) == (8101, "http://127.0.0.1:8001", 8, 8, 120.5, 30.0,
                                                                     2, 20, 2.5)
    assert c.codigo == codigo.encode("ascii")
    assert codigo not in repr(c)


@pytest.mark.parametrize("env", [
    pytest.param(_env(LEITURA_ENDERECO="0.0.0.0"), id="endereco_0.0.0.0"),
    pytest.param(_env(LEITURA_ENDERECO="::"), id="endereco_::"),
    pytest.param(_env(LEITURA_ENDERECO=""), id="endereco_vazio"),
    pytest.param(_env(LEITURA_ENDERECO=None), id="sem_endereco"),
    pytest.param(_env(LEITURA_ENDERECO="::0"), id="endereco_::0"),
    pytest.param(_env(LEITURA_ENDERECO="0"), id="endereco_0"),
    pytest.param(_env(LEITURA_ENDERECO="localhost"), id="endereco_nome"),
    pytest.param(_env(LEITURA_ENDERECO="::ffff:0.0.0.0"), id="endereco_ipv4_mapeado_qualquer"),
    pytest.param(_env(LEITURA_ENDERECO="::ffff:0:0"), id="endereco_ipv4_mapeado_qualquer_curto"),
    pytest.param(_env(LEITURA_ENDERECO="0:0:0:0:0:0:0:0"), id="endereco_ipv6_qualquer_longo"),
    pytest.param(_env(LEITURA_ENDERECO="::0.0.0.0"), id="endereco_ipv4_compativel_qualquer"),
    pytest.param(_env(LEITURA_PORTA="0"), id="porta_zero"),
    pytest.param(_env(LEITURA_URL_MODELO="http://127.0.0.1:08000"), id="url_zero_a_esquerda"),
    pytest.param(_env(LEITURA_URL_MODELO="http://127.0.0.1:8000?x=1"), id="url_com_consulta"),
    pytest.param(_env(LEITURA_MAX_CONEXOES="32"), id="conexoes_igual_a_vagas"),
    pytest.param(_env(LEITURA_MAX_CONEXOES="2000"), id="conexoes_demais"),
    pytest.param(_env(LEITURA_MAX_CONEXOES="0"), id="conexoes_zero"),
    pytest.param(_env(LEITURA_PRAZO_CABECALHO_S="0"), id="prazo_cabecalho_0"),
    pytest.param(_env(LEITURA_PRAZO_CABECALHO_S="nan"), id="prazo_cabecalho_nan"),
    pytest.param(_env(LEITURA_PRAZO_CABECALHO_S="-1"), id="prazo_cabecalho_negativo"),
    pytest.param(_env(LEITURA_PRAZO_CABECALHO_S=""), id="prazo_cabecalho_vazio"),
    pytest.param(_env(LEITURA_URL_MODELO="http://10.0.0.5:8000"), id="url_outra_maquina"),
    pytest.param(_env(LEITURA_URL_MODELO="https://127.0.0.1:8000"), id="url_https"),
    pytest.param(_env(LEITURA_URL_MODELO="http://localhost:8000"), id="url_nome"),
    pytest.param(_env(LEITURA_URL_MODELO="http://127.0.0.1:8000/"), id="url_com_barra"),
    pytest.param(_env(LEITURA_URL_MODELO="http://127.0.0.1"), id="url_sem_porta"),
    pytest.param(_env(LEITURA_URL_MODELO="http://127.0.0.1:0"), id="url_porta_zero"),
    pytest.param(_env(LEITURA_URL_MODELO="http://127.0.0.1:70000"), id="url_porta_grande"),
    pytest.param(_env(LEITURA_URL_MODELO="http://user@127.0.0.1:8000"), id="url_com_usuario"),
    pytest.param(_env(LEITURA_TETO_MODELO="0"), id="teto_0"),
    pytest.param(_env(LEITURA_TETO_MODELO="65", LEITURA_MAX_EM_CURSO="100"), id="teto_65"),
    pytest.param(_env(LEITURA_TETO_MODELO="-1"), id="teto_negativo"),
    pytest.param(_env(LEITURA_TETO_MODELO="dez"), id="teto_texto"),
    pytest.param(_env(LEITURA_TETO_MODELO="16", LEITURA_MAX_EM_CURSO="15"), id="max_menor_que_teto"),
    pytest.param(_env(LEITURA_TETO_PREPARO="0"), id="preparo_0"),
    pytest.param(_env(LEITURA_TETO_PREPARO="65"), id="preparo_65"),
    pytest.param(_env(LEITURA_PORTA="abc"), id="porta_texto"),
    pytest.param(_env(LEITURA_PORTA="70000"), id="porta_grande"),
    pytest.param(_env(LEITURA_PORTA=""), id="porta_vazia"),
    pytest.param(_env(LEITURA_PRAZO_MODELO_S="0"), id="prazo_modelo_0"),
    pytest.param(_env(LEITURA_PRAZO_MODELO_S="nan"), id="prazo_modelo_nan"),
    pytest.param(_env(LEITURA_PRAZO_LEITURA_S="-1"), id="prazo_leitura_negativo"),
    pytest.param(_env(LEITURA_PRAZO_LEITURA_S="inf"), id="prazo_leitura_inf"),
    pytest.param(_env(LEITURA_NOME_MODELO=""), id="nome_modelo_vazio"),
    pytest.param(_env(LEITURA_CODIGO="curto"), id="codigo_curto"),
    pytest.param(_env(LEITURA_CODIGO=None), id="sem_codigo"),
    pytest.param(_env(LEITURA_CODIGO_ARQUIVO="/nao/existe"), id="codigo_duas_fontes"),
])
def test_configuracao_recusada(env):
    with pytest.raises(ConfiguracaoInvalida) as erro:
        Configuracao.do_ambiente(env)
    codigo = env.get("LEITURA_CODIGO")
    if codigo and len(codigo) >= 8:
        assert codigo not in str(erro.value) and codigo not in repr(erro.value)


@pytest.mark.parametrize("campos", [
    {"endereco": "0.0.0.0"}, {"endereco": ""}, {"url_modelo": "http://10.0.0.5:8000"}, {"teto_modelo": 0},
    {"teto_modelo": 16, "max_em_curso": 8}, {"teto_preparo": 0}, {"porta": -1}, {"prazo_leitura_s": 0},
    {"codigo": b"curto"}, {"codigo": "a" * 64}, {"teto_modelo": True}, {"porta": 0},
    {"endereco": "::ffff:0.0.0.0"}, {"url_modelo": "http://127.0.0.1:08000"}, {"max_conexoes": 32},
    {"prazo_cabecalho_s": 0}, {"prazo_cabecalho_s": float("inf")}, {"prazo_cabecalho_s": True},
])
def test_configuracao_direta_recusada(campos):
    # A mesma conferência vale para quem monta a Configuracao sem o ambiente.
    base = {"endereco": "127.0.0.1", "codigo": secrets.token_hex(32).encode("ascii")}
    with pytest.raises(ConfiguracaoInvalida):
        Configuracao(**{**base, **campos})
