"""Clientes da caixa e da leitura, e os falsos que imitam os dois serviços (Tarefa 7 do plano do módulo).

Os falsos são servidores HTTP de verdade em 127.0.0.1. O `ServidorCru` daqui dá uma resposta
só, escrita byte a byte, para os casos que nenhum serviço de verdade dá (cabeçalho torto,
JSON com NaN, corpo cortado). Tudo é fictício e gerado por código; o "PDF" daqui nunca é
interpretado, só tem o SHA-256 calculado.
"""
from __future__ import annotations

import ast
import errno
import hashlib
import io
import json
import re
import secrets
import socket
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from ia.comum.pontos import TAMANHO_CABECALHO, FormatoInvalido, ler_cabecalho, ler_quadros, tamanho_do_corpo
from ia.contrato.esquema import RECUSAS, validar_catalogo
from ia.modulo import ConfiguracaoInvalida, clientes, limites
from ia.modulo.clientes import (
    CaixaIndisponivel,
    ClienteCaixa,
    ClienteLeitura,
    ErroDoModulo,
    FalhaDeTransporte,
    LeituraIndisponivel,
    LeituraOcupada,
    QuadroRecusado,
    QuedaDaCaixa,
    RecusaDaCaixa,
    RespostaDaCaixa,
    RespostaInvalida,
)
from ia.modulo.esquema_leitura import ForaDoEsquema, validar_documento_conferido, validar_pagina_lida
from ia.modulo.limites import LIMITES
from ia.modulo.testes.falsos import PADRAO_DE_PONTOS, CaixaFalsa, LeituraFalsa, quadros_sinteticos

PASTA_DO_MODULO = Path(__file__).resolve().parents[1]
EXEMPLO_DO_CATALOGO = Path(__file__).resolve().parents[2] / "contrato" / "exemplos" / "catalogo.json"
PDF = b"%PDF-1.7\n%laudo ficticio gerado no teste\n" + bytes(range(256)) * 8
SHA_DO_PDF = hashlib.sha256(PDF).hexdigest()
P = "0f8e2c1a-7b3d-4e5f-9a1b-2c3d4e5f6a7b"  # pedido no formato do protocolo
QUADRO = quadros_sinteticos(1)[0]
SEM_CABECALHO = {"laboratorio": None, "paciente": None, "data_coleta": None, "data_liberacao": None}


@pytest.fixture
def codigo() -> str:
    return secrets.token_urlsafe(48)


def esperar(condicao, prazo_s: float = 5.0) -> None:
    fim = time.monotonic() + prazo_s
    while not condicao():
        assert time.monotonic() < fim, "a condição não chegou no prazo"
        time.sleep(0.02)


def abrir_tudo(cliente: ClienteCaixa, **opcoes):
    """Abre e esgota o iterador de quadros, como o comandante faz. Devolve (resposta, quadros)."""
    with cliente.abrir(PDF, P, **opcoes) as r:
        quadros = list(ler_quadros(r.fluxo))
    return r, quadros


def sem_origem(erro: BaseException) -> bool:
    """A exceção não carrega outra em __context__ nem em __cause__ (que poderia guardar bytes recebidos)."""
    return erro.__context__ is None and erro.__cause__ is None


# Servidor cru: uma conexão, uma resposta.

class ServidorCru:
    """Lê o pedido inteiro (cabeçalhos e corpo pelo Content-Length) e devolve os bytes dados, sem conferir nada.

    Com `segurar`, depois de mandar a resposta não fecha a conexão até o fim do `with`.
    Com `gotejar_s`, manda a resposta um byte por vez, com essa pausa entre eles.
    """

    def __init__(self, resposta: bytes, segurar: bool = False, gotejar_s: float | None = None):
        self._resposta = resposta
        self._segurar = segurar
        self._gotejar_s = gotejar_s
        self._escuta = socket.create_server(("127.0.0.1", 0))
        self._escuta.settimeout(0.05)  # no Linux, fechar não acorda um accept parado: a linha confere a parada
        self._parar = threading.Event()
        self.endereco = tuple(self._escuta.getsockname()[:2])
        self.pedido = b""
        self._linha = threading.Thread(target=self._atender, daemon=True)
        self._linha.start()

    def _atender(self) -> None:
        while True:
            if self._parar.is_set():
                return
            try:
                conexao, _ = self._escuta.accept()
                break
            except socket.timeout:
                continue
            except OSError:
                return
        with conexao:
            conexao.settimeout(5)
            try:
                dados = b""
                while b"\r\n\r\n" not in dados:
                    parte = conexao.recv(65536)
                    if not parte:
                        return
                    dados += parte
                cabeca, _, corpo = dados.partition(b"\r\n\r\n")
                tamanho = 0
                for linha in cabeca.split(b"\r\n")[1:]:
                    nome, _, valor = linha.partition(b":")
                    if nome.strip().lower() == b"content-length":
                        tamanho = int(valor)
                while len(corpo) < tamanho:
                    parte = conexao.recv(65536)
                    if not parte:
                        break
                    corpo += parte
                self.pedido = cabeca + b"\r\n\r\n" + corpo
                if self._gotejar_s is None:
                    conexao.sendall(self._resposta)
                else:
                    for i in range(len(self._resposta)):
                        if self._parar.is_set():
                            break
                        conexao.sendall(self._resposta[i:i + 1])
                        time.sleep(self._gotejar_s)
                if self._segurar:
                    self._parar.wait(10)
            except OSError:
                pass

    def __enter__(self) -> ServidorCru:
        return self

    def __exit__(self, *_exc) -> None:
        self._parar.set()
        self._linha.join(5)
        self._escuta.close()


def http(status: int, cabecalhos=(), corpo: bytes = b"", *, com_tamanho: bool = True) -> bytes:
    linhas = [f"HTTP/1.1 {status} X"]
    if com_tamanho:
        linhas.append(f"Content-Length: {len(corpo)}")
    linhas += [f"{nome}: {valor}" for nome, valor in cabecalhos]
    return "\r\n".join(linhas).encode("latin-1") + b"\r\n\r\n" + corpo


def caixa_200(trocar=(), acrescentar=(), paginas: int = 1) -> bytes:
    """Uma resposta 200 da caixa, certa a não ser pelo que `trocar` (None tira o cabeçalho) e `acrescentar` dizem."""
    corpo = b"".join(quadros_sinteticos(paginas))
    cab = {"Content-Type": "application/octet-stream", "Content-Length": str(len(corpo)),
           "X-Total-Paginas": str(paginas), "X-Pedido": P, "X-Quadros-Sha256": hashlib.sha256(corpo).hexdigest(),
           "X-Versao-Caixa": "0123456789abcdef", "X-Isolamento": "microvm"}
    for nome, valor in trocar:
        if valor is None:
            cab.pop(nome, None)
        else:
            cab[nome] = valor
    return http(200, list(cab.items()) + list(acrescentar), corpo, com_tamanho=False)


def chunked(*partes: bytes, fim: bool = True) -> bytes:
    corpo = b"".join(b"%x\r\n%s\r\n" % (len(p), p) for p in partes) + (b"0\r\n\r\n" if fim else b"")
    return b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n" + corpo


# Caixa.

def test_caixa_entrega_quadros_e_manda_so_o_pdf(codigo):
    with CaixaFalsa(codigo) as cx:
        cx.paginas_por_sha[hashlib.sha256(PDF).hexdigest()] = 3
        with ClienteCaixa(cx.endereco, codigo).abrir(PDF, P) as r:
            assert isinstance(r, RespostaDaCaixa)
            quadros = list(ler_quadros(r.fluxo))
            assert r.total_paginas == 3 and [c.pagina for c, _ in quadros] == [1, 2, 3]
            assert re.fullmatch(r"[0-9a-f]{16}", r.versao_caixa) and re.fullmatch(r"[0-9a-f]{64}", r.quadros_sha256)
        assert cx.pedidos[0]["authorization"] == f"Bearer {codigo}" and cx.pedidos[0]["x-pedido"] == P
        assert cx.pedidos[0]["sha256"] == hashlib.sha256(PDF).hexdigest()
        assert cx.pedidos[0]["content-type"] == "application/pdf" and cx.pedidos[0]["content-length"] == str(len(PDF))
        assert len(cx.pedidos) == 1
        # Os quadros que chegaram são, um por um, os que a caixa falsa mandou. Cada item de
        # quadros_enviados é um quadro só: a página 2 sozinha não passa por ler_quadros, que
        # espera a página 1 primeiro; por isso, cabeçalho e corpo separados à mão.
        enviados = cx.quadros_enviados(P)
        assert [(ler_cabecalho(q), q[TAMANHO_CABECALHO:]) for q in enviados] == quadros
        assert r.quadros_sha256 == hashlib.sha256(b"".join(enviados)).hexdigest()
        assert cx.erros_internos == []


@pytest.mark.parametrize("comportamento,excecao,motivo", [
    ("cheia", CaixaIndisponivel, "caixa_cheia"), ("recusa:senha_de_abertura", RecusaDaCaixa, "senha_de_abertura"),
    # Decisão do coordenador: 422 sem um dos oito motivos da caixa é RespostaInvalida (o plano dizia nao_abriu).
    ("recusa:inventada", RespostaInvalida, None), ("cai_antes", QuedaDaCaixa, None),
    ("quadro:isolamento_processo", RecusaDaCaixa, "nao_abriu")])
def test_caixa_respostas(codigo, comportamento, excecao, motivo):
    with CaixaFalsa(codigo) as cx:
        cx.comportamentos.append(comportamento)
        with pytest.raises(excecao) as erro:
            with ClienteCaixa(cx.endereco, codigo).abrir(PDF, P):
                pass
        assert sem_origem(erro.value)
        if excecao is CaixaIndisponivel:
            assert erro.value.motivo == motivo
        elif excecao is RecusaDaCaixa:
            assert erro.value.recusa == motivo
            interno = "isolamento_inesperado" if comportamento == "quadro:isolamento_processo" else None
            assert erro.value.motivo_interno == interno
        assert cx.comportamentos == [] and len(cx.pedidos) == 1


@pytest.mark.parametrize("recusa", ["tipo_nao_aceito", "grande_demais", "senha_de_abertura", "paginas_demais",
                                    "pagina_grande_demais", "tempo_esgotado", "memoria_esgotada", "nao_abriu"])
def test_caixa_recusas_da_lista(codigo, recusa):
    with CaixaFalsa(codigo) as cx:
        cx.comportamentos.append(f"recusa:{recusa}")
        with pytest.raises(RecusaDaCaixa) as erro:
            with ClienteCaixa(cx.endereco, codigo).abrir(PDF, P):
                pass
        assert erro.value.recusa == recusa and erro.value.motivo_interno is None


RECUSAS_DA_CAIXA = ("tipo_nao_aceito", "grande_demais", "senha_de_abertura", "paginas_demais",
                    "pagina_grande_demais", "tempo_esgotado", "memoria_esgotada", "nao_abriu")


def test_recusas_da_caixa_sao_as_oito():
    assert clientes.RECUSAS_DA_CAIXA == RECUSAS_DA_CAIXA and set(RECUSAS_DA_CAIXA) <= set(RECUSAS)


@pytest.mark.parametrize("corpo", [
    pytest.param(b'{"recusa": "inventada"}', id="inventada"),
    pytest.param(b'{"recusa": "limite_diario"}', id="do_contrato_mas_nao_da_caixa"),
    pytest.param(b'{"recusa": "fora_da_lista_de_ficticios"}', id="do_contrato_mas_nao_da_caixa_2"),
    pytest.param(b'{"recusa": "Nao_Abriu"}', id="maiusculas"),
    pytest.param(b'{"recusa": ["senha_de_abertura"]}', id="lista"),
    pytest.param(b'{"motivo": "senha_de_abertura"}', id="sem_recusa"),
    pytest.param(b'["senha_de_abertura"]', id="nao_e_objeto"),
    pytest.param(b"senha_de_abertura", id="nao_e_json"),
    pytest.param(b"", id="vazio"),
    pytest.param(b'{"recusa": "senha_de_abertura", "recusa": "nao_abriu"}', id="chave_repetida"),
    pytest.param(b'\xff{"recusa": "senha_de_abertura"}', id="nao_e_utf8"),
    pytest.param(json.dumps({"recusa": "senha_de_abertura", "x": "a" * 5000}).encode(), id="acima_de_4_kib"),
])
def test_caixa_422_sem_motivo_da_caixa_e_resposta_invalida(codigo, corpo):
    with ServidorCru(http(422, [("Content-Type", "application/json")], corpo)) as srv:
        with pytest.raises(RespostaInvalida) as erro:
            with ClienteCaixa(srv.endereco, codigo).abrir(PDF, P):
                pass
    assert sem_origem(erro.value)


@pytest.mark.parametrize("recusa", RECUSAS_DA_CAIXA)
def test_caixa_422_com_motivo_da_caixa(codigo, recusa):
    with ServidorCru(http(422, [("Content-Type", "application/json")], json.dumps({"recusa": recusa}).encode())) as srv:
        with pytest.raises(RecusaDaCaixa) as erro:
            with ClienteCaixa(srv.endereco, codigo).abrir(PDF, P):
                pass
    assert (erro.value.recusa, erro.value.motivo_interno) == (recusa, None) and sem_origem(erro.value)


def test_caixa_desligada_rapido(codigo):
    with CaixaFalsa(codigo) as cx:
        cliente = ClienteCaixa(cx.endereco, codigo)
        cx.desligar()
        inicio = time.monotonic()
        with pytest.raises(CaixaIndisponivel) as erro:
            with cliente.abrir(PDF, P):
                pass
        assert time.monotonic() - inicio < 2
        assert erro.value.motivo == "caixa_desligada" and sem_origem(erro.value) and cx.pedidos == []
        assert cliente.saude() is False and cliente.versao() is None
        cx.ligar()  # a mesma porta
        r, quadros = abrir_tudo(cliente)
        assert r.total_paginas == 1 and len(quadros) == 1 and cliente.saude() is True


def test_caixa_codigo_errado(codigo):
    with CaixaFalsa(codigo) as cx:
        outro = secrets.token_urlsafe(48)
        with pytest.raises(CaixaIndisponivel) as erro:
            with ClienteCaixa(cx.endereco, outro).abrir(PDF, P):
                pass
        assert erro.value.motivo == "codigo_recusado_pela_caixa"
        assert outro not in str(erro.value) and outro not in repr(erro.value)
        assert [p["sha256"] for p in cx.pedidos] == [None]  # a caixa não leu o corpo
        assert ClienteCaixa(cx.endereco, outro).versao() is None


@pytest.mark.parametrize("trocar,acrescentar,recusa,interno", [
    ([("X-Total-Paginas", "0")], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("X-Total-Paginas", "abc")], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("X-Total-Paginas", "-1")], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("X-Total-Paginas", "1.0")], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("X-Total-Paginas", None)], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("X-Total-Paginas", "101")], [], "paginas_demais", None),
    ([("X-Total-Paginas", "99999999999")], [], "paginas_demais", None),
    ([("X-Versao-Caixa", "0123456789ABCDEF")], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("X-Versao-Caixa", "0123456789abcde")], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("X-Versao-Caixa", None)], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("X-Quadros-Sha256", "A" * 64)], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("X-Quadros-Sha256", "abc")], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("X-Quadros-Sha256", None)], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("Content-Length", None)], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("Content-Length", "0")], [], "nao_abriu", "cabecalho_da_caixa_invalido"),  # sem nenhum quadro
    ([("Content-Length", "06752")], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("Content-Length", "99999999999")], [], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([], [("Content-Length", "6752")], "nao_abriu", "cabecalho_da_caixa_invalido"),  # repetido
    ([], [("Transfer-Encoding", "chunked")], "nao_abriu", "cabecalho_da_caixa_invalido"),
    ([("X-Isolamento", None)], [], "nao_abriu", "isolamento_inesperado"),
    ([("X-Isolamento", "MICROVM")], [], "nao_abriu", "isolamento_inesperado"),
    ([], [("X-Isolamento", "microvm")], "nao_abriu", "isolamento_inesperado"),  # repetido vira "microvm, microvm"
])
def test_caixa_cabecalhos_invalidos(codigo, trocar, acrescentar, recusa, interno):
    with ServidorCru(caixa_200(trocar, acrescentar)) as srv:
        with pytest.raises(RecusaDaCaixa) as erro:
            with ClienteCaixa(srv.endereco, codigo).abrir(PDF, P):
                pass
    assert (erro.value.recusa, erro.value.motivo_interno) == (recusa, interno) and sem_origem(erro.value)


def test_caixa_resposta_certa_pelo_servidor_cru(codigo):
    with ServidorCru(caixa_200(paginas=2)) as srv:
        r, quadros = abrir_tudo(ClienteCaixa(srv.endereco, codigo))
        pedido = srv.pedido
    assert r.total_paginas == 2 and r.versao_caixa == "0123456789abcdef" and len(quadros) == 2
    assert pedido.startswith(b"POST /abrir HTTP/1.1\r\n") and pedido.endswith(b"\r\n\r\n" + PDF)
    cabeca = pedido.split(b"\r\n\r\n")[0].lower()
    assert f"authorization: bearer {codigo}".lower().encode() in cabeca and b"x-pedido: " + P.encode() in cabeca


def test_caixa_resposta_acima_do_teto(codigo):
    tamanho = TAMANHO_CABECALHO + 40 * 56 * 3
    with CaixaFalsa(codigo) as cx:
        with pytest.raises(RecusaDaCaixa) as erro:
            abrir_tudo(ClienteCaixa(cx.endereco, codigo, replace(LIMITES, caixa_resposta_max_bytes=tamanho - 1)))
        assert (erro.value.recusa, erro.value.motivo_interno) == ("nao_abriu", "cabecalho_da_caixa_invalido")
        r, quadros = abrir_tudo(ClienteCaixa(cx.endereco, codigo, replace(LIMITES, caixa_resposta_max_bytes=tamanho)))
        assert len(quadros) == 1


@pytest.mark.parametrize("status", [204, 302, 400, 404, 405, 411, 413, 500, 502])
def test_caixa_outros_status_sao_queda(codigo, status):
    with ServidorCru(http(status, [("Content-Type", "application/json")], b'{"erro": "x"}')) as srv:
        with pytest.raises(QuedaDaCaixa) as erro:
            with ClienteCaixa(srv.endereco, codigo).abrir(PDF, P):
                pass
    assert erro.value.status == status and sem_origem(erro.value)


@pytest.mark.parametrize("resposta", [b"", b"lixo sem linha de status\r\n\r\n", b"HTTP/1.1 20\r\n\r\n"],
                         ids=["fecha", "lixo", "status_20"])
def test_caixa_cai_antes_da_linha_de_status(codigo, resposta):
    with ServidorCru(resposta) as srv:
        with pytest.raises(QuedaDaCaixa) as erro:
            with ClienteCaixa(srv.endereco, codigo).abrir(PDF, P):
                pass
    assert erro.value.status is None and sem_origem(erro.value)


def test_caixa_nao_segue_redirecionamento(codigo):
    with ServidorCru(caixa_200()) as outro:
        destino = f"http://{outro.endereco[0]}:{outro.endereco[1]}/abrir"
        with ServidorCru(http(307, [("Location", destino)])) as srv:
            with pytest.raises(QuedaDaCaixa):
                with ClienteCaixa(srv.endereco, codigo).abrir(PDF, P):
                    pass
        assert outro.pedido == b""


@pytest.mark.parametrize("paginas", [1, 3])
@pytest.mark.parametrize("estrago,motivo", [("lado_6000", "lado"), ("total_101", "total"), ("truncado", "truncado"),
                                            ("sobra", "sobra"), ("sequencia", "sequencia")])
def test_caixa_quadro_estragado_chega_a_ler_quadros(codigo, estrago, motivo, paginas):
    # O cliente não interpreta quadro: o SHA-256 bate com o que foi mandado, e quem
    # recusa é ler_quadros, com o motivo que o comandante traduz.
    with CaixaFalsa(codigo) as cx:
        cx.paginas_por_sha[SHA_DO_PDF] = paginas
        cx.comportamentos.append(f"quadro:{estrago}")
        with pytest.raises(FormatoInvalido) as erro:
            abrir_tudo(ClienteCaixa(cx.endereco, codigo))
        assert erro.value.motivo == motivo


@pytest.mark.parametrize("comportamento,interno", [("quadro:sha_errado", "quadros_nao_conferem"),
                                                  ("cai_no_meio", "falha_de_transporte")])
def test_caixa_fluxo_nao_confiavel(codigo, comportamento, interno):
    with CaixaFalsa(codigo) as cx:
        cx.paginas_por_sha[SHA_DO_PDF] = 3
        cx.comportamentos.append(comportamento)
        with pytest.raises(RecusaDaCaixa) as erro:
            abrir_tudo(ClienteCaixa(cx.endereco, codigo))
        assert (erro.value.recusa, erro.value.motivo_interno) == ("nao_abriu", interno) and sem_origem(erro.value)


def test_caixa_prazo_no_meio_do_corpo(codigo):
    # A caixa manda os cabeçalhos e metade dos quadros e para, sem fechar: estoura o prazo de leitura.
    resposta = caixa_200(paginas=2)
    with ServidorCru(resposta[: len(resposta) - 5000], segurar=True) as srv:
        inicio = time.monotonic()
        with pytest.raises(RecusaDaCaixa) as erro:
            abrir_tudo(ClienteCaixa(srv.endereco, codigo, replace(LIMITES, caixa_prazo_s=0.3)))
        assert time.monotonic() - inicio < 3
    assert (erro.value.recusa, erro.value.motivo_interno) == ("nao_abriu", "falha_de_transporte")
    assert sem_origem(erro.value)  # o TimeoutError não fica pendurado


@pytest.mark.parametrize("comportamento,interno", [("quadro:sha_errado", "quadros_nao_conferem"),
                                                  ("cai_no_meio", "falha_de_transporte")])
def test_fluxo_que_falhou_fica_falho(codigo, comportamento, interno):
    # Depois da falha, toda leitura relança a mesma falha, inclusive depois de fechar;
    # nunca um b"" que pareça fim limpo.
    with CaixaFalsa(codigo) as cx:
        cx.paginas_por_sha[SHA_DO_PDF] = 3
        cx.comportamentos.append(comportamento)
        with ClienteCaixa(cx.endereco, codigo).abrir(PDF, P) as r:
            with pytest.raises(RecusaDaCaixa):
                r.fluxo.read()
            for ler in (lambda: r.fluxo.read(1), lambda: r.fluxo.read(0), lambda: r.fluxo.read(),
                        lambda: r.fluxo.read(10**6), lambda: list(ler_quadros(r.fluxo))):
                with pytest.raises(RecusaDaCaixa) as erro:
                    ler()
                assert (erro.value.recusa, erro.value.motivo_interno) == ("nao_abriu", interno)
                assert sem_origem(erro.value)
            assert r.fluxo.verificado is False and r.verificado is False
        with pytest.raises(RecusaDaCaixa):
            r.fluxo.read(1)
        assert r.verificado is False


def test_verificado_so_no_fim_com_sha_certo(codigo):
    with CaixaFalsa(codigo) as cx:
        cx.paginas_por_sha[SHA_DO_PDF] = 3
        with ClienteCaixa(cx.endereco, codigo).abrir(PDF, P) as r:
            quadros = ler_quadros(r.fluxo)
            next(quadros)
            assert r.fluxo.verificado is False and r.verificado is False  # ainda faltam bytes
            assert len(list(quadros)) == 2
            assert r.fluxo.verificado is True and r.verificado is True
            assert r.fluxo.read(1) == b""  # fim limpo depois de verificado
        assert r.verificado is True  # continua legível depois do contexto


@pytest.mark.parametrize("estrago,verificado", [("lado_6000", False), ("sobra", True), ("truncado", True)])
def test_verificado_so_atesta_os_bytes(codigo, estrago, verificado):
    # verificado diz que os bytes são os que a caixa assinou em X-Quadros-Sha256; o formato
    # é de ler_quadros. Com sobra e truncado, os bytes batem e ler_quadros recusa do mesmo jeito:
    # o comandante precisa das duas coisas, o iterador inteiro sem erro e verificado.
    with CaixaFalsa(codigo) as cx:
        cx.paginas_por_sha[SHA_DO_PDF] = 2
        cx.comportamentos.append(f"quadro:{estrago}")
        with ClienteCaixa(cx.endereco, codigo).abrir(PDF, P) as r:
            with pytest.raises(FormatoInvalido):
                list(ler_quadros(r.fluxo))
            assert r.verificado is verificado


def test_bytes_alem_do_content_length_nunca_chegam(codigo):
    # Uma terceira página inteira depois do Content-Length: o fluxo termina no tamanho declarado.
    resposta = caixa_200(paginas=2) + quadros_sinteticos(3)[2] + b"LIXO-ALEM-DO-TAMANHO" * 50
    with ServidorCru(resposta) as srv:
        with ClienteCaixa(srv.endereco, codigo).abrir(PDF, P) as r:
            quadros = list(ler_quadros(r.fluxo))
            assert [c.pagina for c, _ in quadros] == [1, 2] and r.verificado
            assert r.fluxo.read(1) == b"" and r.fluxo.read() == b""


def test_caixa_sha_errado_nao_entrega_o_ultimo_pedaco(codigo):
    with CaixaFalsa(codigo) as cx:
        cx.comportamentos.append("quadro:sha_errado")
        with ClienteCaixa(cx.endereco, codigo).abrir(PDF, P) as r:
            recebido = r.fluxo.read(TAMANHO_CABECALHO)
            with pytest.raises(RecusaDaCaixa):
                r.fluxo.read(10**9)  # o resto: nunca mais que o Content-Length
        assert len(recebido) == TAMANHO_CABECALHO


def test_caixa_fluxo_nao_passa_do_tamanho_e_fecha_com_o_contexto(codigo):
    with CaixaFalsa(codigo) as cx:
        cx.paginas_por_sha[SHA_DO_PDF] = 2
        with ClienteCaixa(cx.endereco, codigo).abrir(PDF, P) as r:
            tudo = r.fluxo.read()
            assert r.fluxo.read(1) == b"" and r.fluxo.read() == b""
        assert tudo == b"".join(cx.quadros_enviados(P))
        with pytest.raises(ValueError):
            r.fluxo.read(1)


def test_caixa_total_diferente_chega_ao_comandante(codigo):
    with CaixaFalsa(codigo) as cx:
        cx.paginas_por_sha[SHA_DO_PDF] = 2
        cx.comportamentos.append("quadro:total_paginas_diferente")
        r, quadros = abrir_tudo(ClienteCaixa(cx.endereco, codigo))
        assert r.total_paginas == 3 and [c.total_paginas for c, _ in quadros] == [2, 2]


def test_caixa_segura_ate_liberar_e_cai_ao_desligar(codigo):
    with CaixaFalsa(codigo) as cx:
        cliente = ClienteCaixa(cx.endereco, codigo)
        cx.comportamentos.extend(["segura", "segura"])
        resultado: dict = {}

        def abrir():
            try:
                resultado["total"] = abrir_tudo(cliente)[0].total_paginas
            except Exception as erro:  # noqa: BLE001 - o teste confere o tipo
                resultado["erro"] = erro

        linha = threading.Thread(target=abrir)
        linha.start()
        esperar(lambda: len(cx.pedidos) == 1)
        time.sleep(0.2)
        assert linha.is_alive() and resultado == {}
        cx.liberar.set()
        linha.join(5)
        assert resultado == {"total": 1}

        cx.liberar.clear()
        linha = threading.Thread(target=abrir)
        linha.start()
        esperar(lambda: len(cx.pedidos) == 2)
        cx.desligar()
        linha.join(5)
        assert isinstance(resultado.get("erro"), QuedaDaCaixa)


def test_caixa_prazo_de_leitura(codigo):
    with CaixaFalsa(codigo) as cx:
        cx.comportamentos.append("segura")
        inicio = time.monotonic()
        with pytest.raises(QuedaDaCaixa):
            with ClienteCaixa(cx.endereco, codigo, replace(LIMITES, caixa_prazo_s=0.5)).abrir(PDF, P):
                pass
        assert time.monotonic() - inicio < 3
        cx.liberar.set()


# Prazo total (decisão do coordenador): um serviço que goteja um byte por vez, sempre dentro do
# prazo por operação, é cortado no prazo total.

def test_prazo_total_da_caixa_e_120_s_mais_folga():
    assert limites.CAIXA_PRAZO_TOTAL_S == 180.0  # 120 s de parede da caixa e 60 s de folga
    assert limites.CAIXA_PRAZO_TOTAL_S < LIMITES.caixa_prazo_s  # o total corta antes do por operação


def test_caixa_que_goteja_o_corpo_e_cortada_no_prazo_total(codigo, monkeypatch):
    monkeypatch.setattr(limites, "CAIXA_PRAZO_TOTAL_S", 1.0)
    with CaixaFalsa(codigo) as cx:
        cx.comportamentos.append("goteja")  # cabeçalhos de uma vez, depois um byte a cada 20 ms
        inicio = time.monotonic()
        with pytest.raises(RecusaDaCaixa) as erro:
            abrir_tudo(ClienteCaixa(cx.endereco, codigo))  # prazo por operação de 420 s: nunca estoura
        assert time.monotonic() - inicio < 3
    assert (erro.value.recusa, erro.value.motivo_interno) == ("nao_abriu", "falha_de_transporte")
    assert sem_origem(erro.value)


def test_caixa_parada_e_cortada_no_prazo_total_antes_do_por_operacao(codigo, monkeypatch):
    # Uma única espera longa também para no total: cada operação espera no máximo o que sobra.
    monkeypatch.setattr(limites, "CAIXA_PRAZO_TOTAL_S", 1.0)
    with CaixaFalsa(codigo) as cx:
        cx.comportamentos.append("segura")
        inicio = time.monotonic()
        with pytest.raises(QuedaDaCaixa):
            abrir_tudo(ClienteCaixa(cx.endereco, codigo, replace(LIMITES, caixa_prazo_s=30.0)))
        assert time.monotonic() - inicio < 3
        cx.liberar.set()


def test_caixa_que_goteja_antes_da_linha_de_status_e_cortada(codigo, monkeypatch):
    monkeypatch.setattr(limites, "CAIXA_PRAZO_TOTAL_S", 1.0)
    with ServidorCru(caixa_200(), gotejar_s=0.02) as srv:
        inicio = time.monotonic()
        with pytest.raises(QuedaDaCaixa) as erro:
            abrir_tudo(ClienteCaixa(srv.endereco, codigo))
        assert time.monotonic() - inicio < 3
    assert erro.value.status is None and sem_origem(erro.value)


def test_leitura_que_goteja_e_cortada_no_prazo_total(codigo):
    with LeituraFalsa(codigo) as lf:
        lf.comportamentos.append("goteja")
        cliente = ClienteLeitura(lf.endereco, codigo, replace(LIMITES, leitura_prazo_s=1.0))
        inicio = time.monotonic()
        with pytest.raises(FalhaDeTransporte) as erro:
            cliente.ler_pagina(QUADRO)  # cada byte chega em 20 ms: só o total estoura
        assert time.monotonic() - inicio < 3
        assert sem_origem(erro.value) and lf.erros_internos == [] and len(lf.quadros_recebidos) == 1
        assert cliente.ler_pagina(QUADRO)["estado"] == "pronta"  # a chamada seguinte tem prazo novo


def test_leitura_que_goteja_antes_da_linha_de_status_e_cortada(codigo):
    with ServidorCru(http(200, _JSON, b"{}"), gotejar_s=0.02) as srv:
        inicio = time.monotonic()
        with pytest.raises(FalhaDeTransporte):
            ClienteLeitura(srv.endereco, codigo, replace(LIMITES, leitura_prazo_s=0.5)).catalogo()
        assert time.monotonic() - inicio < 3


@pytest.mark.parametrize("consulta", ["caixa_saude", "caixa_versao", "leitura_saude"])
def test_consultas_que_gotejam_sao_cortadas(codigo, monkeypatch, consulta):
    monkeypatch.setattr(clientes, "PRAZO_CONSULTA_S", 0.5)
    corpo = b'{"versao": "0123456789abcdef", "leitura": "pronta", "modelo": "pronto", "estado": "ok"}'
    with ServidorCru(http(200, _JSON, corpo), gotejar_s=0.02) as srv:
        inicio = time.monotonic()
        if consulta == "caixa_saude":
            assert ClienteCaixa(srv.endereco, codigo).saude() is False
        elif consulta == "caixa_versao":
            assert ClienteCaixa(srv.endereco, codigo).versao() is None
        else:
            assert ClienteLeitura(srv.endereco, codigo).saude() == (False, False)
        assert time.monotonic() - inicio < 3


def test_prazo_total_conta_so_a_espera_pelo_servico(codigo, monkeypatch):
    # O comandante grava cada quadro e monta o PNG entre uma leitura e outra do fluxo: esse
    # tempo é do módulo, não da caixa, e não conta no prazo total.
    monkeypatch.setattr(limites, "CAIXA_PRAZO_TOTAL_S", 0.5)
    with CaixaFalsa(codigo) as cx:
        cx.paginas_por_sha[SHA_DO_PDF] = 3
        inicio = time.monotonic()
        with ClienteCaixa(cx.endereco, codigo).abrir(PDF, P) as r:
            paginas = []
            for cab, _corpo in ler_quadros(r.fluxo):
                paginas.append(cab.pagina)
                time.sleep(0.3)
        assert paginas == [1, 2, 3] and time.monotonic() - inicio > 0.8


def test_caixa_avisa_a_conexao_aceita(codigo):
    with CaixaFalsa(codigo) as cx:
        cliente = ClienteCaixa(cx.endereco, codigo)
        avisos: list[int] = []
        cx.comportamentos.append("cheia")
        with pytest.raises(CaixaIndisponivel):
            with cliente.abrir(PDF, P, ao_conectar=lambda: avisos.append(1)):
                pass
        abrir_tudo(cliente, ao_conectar=lambda: avisos.append(2))
        cx.desligar()
        with pytest.raises(CaixaIndisponivel):
            with cliente.abrir(PDF, P, ao_conectar=lambda: avisos.append(3)):
                pass
        assert avisos == [1, 2]


def test_caixa_saude_e_versao(codigo):
    with CaixaFalsa(codigo) as cx:
        cliente = ClienteCaixa(cx.endereco, codigo)
        assert cliente.saude() is True
        versao = cliente.versao()
        assert isinstance(versao, dict) and re.fullmatch(r"[0-9a-f]{16}", versao["versao"])
        assert versao["isolamento"] == "microvm" and cx.pedidos == []


@pytest.mark.parametrize("resposta,esperado", [
    pytest.param(http(200, [], b'{"versao": "0123456789abcdef", "isolamento": "microvm"}'), "0123456789abcdef",
                 id="certa"),
    pytest.param(http(200, [], b'{"versao": "0123456789ABCDEF"}'), None, id="maiusculas"),
    pytest.param(http(200, [], b'{"versao": 1}'), None, id="numero"),
    pytest.param(http(200, [], b'["0123456789abcdef"]'), None, id="lista"),
    pytest.param(http(200, [], b"nao e json"), None, id="nao_e_json"),
    pytest.param(http(200, [], json.dumps({"versao": "0123456789abcdef", "x": "a" * 70000}).encode()), None,
                 id="acima_de_64_kib"),
    pytest.param(http(401, [], b'{"erro": "nao_autorizado"}'), None, id="401"),
    pytest.param(b"", None, id="fecha"),
])
def test_caixa_versao_nao_confia(codigo, resposta, esperado):
    with ServidorCru(resposta) as srv:
        versao = ClienteCaixa(srv.endereco, codigo).versao()
        pedido = srv.pedido
    assert (versao or {}).get("versao") == esperado
    assert pedido.startswith(b"GET /versao HTTP/1.1\r\n") and f"Bearer {codigo}".encode() in pedido


@pytest.mark.parametrize("resposta,esperado", [(http(200, [], b'{"estado": "ok"}'), True),
                                               (http(503, [], b'{"estado": "ok"}'), False), (b"", False)],
                         ids=["200", "503", "fecha"])
def test_caixa_saude_sem_codigo(codigo, resposta, esperado):
    with ServidorCru(resposta) as srv:
        assert ClienteCaixa(srv.endereco, codigo).saude() is esperado
        pedido = srv.pedido
    assert pedido.startswith(b"GET /saude HTTP/1.1\r\n") and b"authorization" not in pedido.lower()


@pytest.mark.parametrize("pedido", ["a b", "", "x" * 65, "abc\r\nX-Outro: y", "pedido_com_sublinhado", "ação"])
def test_pedido_fora_do_formato_nao_sai(codigo, pedido):
    with CaixaFalsa(codigo) as cx:
        with pytest.raises(ValueError):
            with ClienteCaixa(cx.endereco, codigo).abrir(PDF, pedido):
                pass
        assert cx.pedidos == []


@pytest.mark.parametrize("endereco", [("localhost", 8090), ("caixa.interna", 8090), ("127.0.0.1", 0),
                                      ("127.0.0.1", 70000), ("127.0.0.1", "8090"), ("127.0.0.1", True),
                                      ("::1", 8090), ("127.000.000.001", 8090), ("127.0.0.1 ", 8090),
                                      "127.0.0.1:8090", ("127.0.0.1", 8090, 0), ["127.0.0.1", 8090]])
@pytest.mark.parametrize("cliente", [ClienteCaixa, ClienteLeitura])
def test_endereco_so_ipv4_numerico(codigo, cliente, endereco):
    with pytest.raises(ConfiguracaoInvalida):
        cliente(endereco, codigo)


@pytest.mark.parametrize("ruim", ["curto", "a" * 31, "a" * 31 + "\n", "a b" * 20, "x" * 257, "ç" * 40, None])
@pytest.mark.parametrize("cliente", [ClienteCaixa, ClienteLeitura])
def test_codigo_invalido_nao_aparece_no_erro(cliente, ruim):
    with pytest.raises(ConfiguracaoInvalida) as erro:
        cliente(("127.0.0.1", 8090), ruim)
    if ruim:
        assert ruim not in str(erro.value) and ruim not in repr(erro.value)


@pytest.mark.parametrize("cliente", [ClienteCaixa, ClienteLeitura])
def test_codigo_fora_do_repr(codigo, cliente):
    assert codigo not in repr(cliente(("127.0.0.1", 8090), codigo)) and codigo not in str(cliente(("127.0.0.1", 8090), codigo))


# Leitura.

@pytest.mark.parametrize("caso,excecao,motivo", [
    ("desligada", LeituraIndisponivel, "leitura_desligada"),
    ("fora_do_ar", LeituraIndisponivel, "modelo_fora_do_ar"),
    ("fila_cheia", LeituraOcupada, None),
    ("codigo_errado", LeituraIndisponivel, "codigo_recusado_pela_leitura"),
    ("quadro_recusado", QuadroRecusado, None),
    ("corta", FalhaDeTransporte, None),
    ("nao_json", RespostaInvalida, None)])
def test_leitura_respostas(codigo, caso, excecao, motivo):
    with LeituraFalsa(codigo) as lf:
        cliente = ClienteLeitura(lf.endereco, codigo)
        if caso == "desligada":
            lf.desligar()
        elif caso == "codigo_errado":
            cliente = ClienteLeitura(lf.endereco, secrets.token_urlsafe(48))
        else:
            lf.comportamentos.append(caso)
        with pytest.raises(excecao) as erro:
            cliente.ler_pagina(QUADRO)
        assert sem_origem(erro.value)
        if motivo is not None:
            assert erro.value.motivo == motivo
        assert lf.comportamentos == [] and lf.erros_internos == []


def test_leitura_manda_um_quadro(codigo):
    with LeituraFalsa(codigo) as lf:
        pagina = ClienteLeitura(lf.endereco, codigo).ler_pagina(QUADRO)
        assert lf.quadros_recebidos == [QUADRO] and not lf.recebeu_algo_que_nao_e_quadro
        assert lf.maximo_simultaneo == 1
        esperar(lambda: lf.em_curso == 0)  # o falso desconta depois de responder
    assert validar_pagina_lida(pagina) is pagina and pagina["estado"] == "pronta"
    assert pagina["cabecalho"]["paciente"] == "Paciente Ficticia Zyxw"
    aceitar = [i for i in pagina["itens"] if i["situacao"] == "aceitar"]
    assert len(aceitar) == 1 and aceitar[0]["impresso"]["exame"] == "EXAME QWJZ"
    assert aceitar[0]["impresso"]["valor"] == "987,654"
    assert [i["situacao"] for i in pagina["itens"]].count("confirmar") == 1
    assert pagina["descartados"][0]["motivos"] == ["titulo_de_secao"]


def test_leitura_pedido_pelo_servidor_cru(codigo):
    corpo = json.dumps({"estado": "falhou"}).encode()
    with ServidorCru(http(200, [("Content-Type", "application/json")], corpo)) as srv:
        assert ClienteLeitura(srv.endereco, codigo).ler_pagina(QUADRO) == {"estado": "falhou"}
        pedido = srv.pedido
    cabeca, _, enviado = pedido.partition(b"\r\n\r\n")
    assert cabeca.startswith(b"POST /ler-pagina HTTP/1.1\r\n") and enviado == QUADRO
    assert b"\r\nContent-Type: application/octet-stream\r\n" in cabeca + b"\r\n"
    assert f"\r\nAuthorization: Bearer {codigo}\r\n".encode() in cabeca + b"\r\n"


def test_falso_recusa_o_que_nao_e_quadro(codigo):
    # O falso confere o Content-Type e o quadro: se o cliente mandasse outra coisa, a bandeira subiria.
    import http.client as hc
    for tipo, corpo in (("image/png", QUADRO), ("application/octet-stream", QUADRO + b"x"),
                        ("application/octet-stream", PDF)):
        with LeituraFalsa(codigo) as lf:
            conexao = hc.HTTPConnection(*lf.endereco, timeout=5)
            conexao.request("POST", "/ler-pagina", body=corpo,
                            headers={"Authorization": f"Bearer {codigo}", "Content-Type": tipo})
            resposta = conexao.getresponse()
            assert resposta.status == 400
            resposta.close()
            conexao.close()
            assert lf.recebeu_algo_que_nao_e_quadro and lf.quadros_recebidos == []


@pytest.mark.parametrize("ruim", [PDF, QUADRO[:-1], QUADRO + b"\x00", b"".join(quadros_sinteticos(2)), b"",
                                  b"\x89PNG\r\n\x1a\n" + bytes(64), "texto", bytearray(QUADRO)],
                         ids=["pdf", "truncado", "sobra", "dois_quadros", "vazio", "png", "texto", "bytearray"])
def test_leitura_nao_manda_o_que_nao_e_quadro(codigo, ruim):
    with LeituraFalsa(codigo) as lf:
        with pytest.raises(QuadroRecusado):
            ClienteLeitura(lf.endereco, codigo).ler_pagina(ruim)
        assert lf.quadros_recebidos == [] and not lf.recebeu_algo_que_nao_e_quadro


def test_leitura_resposta_grande_demais(codigo):
    with LeituraFalsa(codigo) as lf:
        with pytest.raises(RespostaInvalida) as erro:
            ClienteLeitura(lf.endereco, codigo, replace(LIMITES, leitura_resposta_max_bytes=200)).ler_pagina(QUADRO)
        assert sem_origem(erro.value)


LIMITE_PEQUENO = replace(LIMITES, leitura_resposta_max_bytes=1000)


_JSON = [("Content-Type", "application/json")]


@pytest.mark.parametrize("resposta,excecao", [
    pytest.param(http(200, _JSON, b'{"a": NaN}'), RespostaInvalida, id="nan"),
    pytest.param(http(200, _JSON, b'{"a": Infinity}'), RespostaInvalida, id="infinito"),
    pytest.param(http(200, _JSON, b'{"a": 1e999}'), RespostaInvalida, id="1e999_vira_infinito"),
    pytest.param(http(200, _JSON, b'{"a": -1E400}'), RespostaInvalida, id="menos_1e400"),
    pytest.param(http(200, _JSON, b'[1.0, 2.5e308]'), RespostaInvalida, id="estoura_o_float"),
    pytest.param(http(200, _JSON, b'{"a": 1, "a": 2}'), RespostaInvalida, id="chave_repetida"),
    pytest.param(http(200, _JSON, b'\xff\xfe{}'), RespostaInvalida, id="nao_e_utf8"),
    pytest.param(http(200, _JSON, b'\xef\xbb\xbf{}'), RespostaInvalida, id="bom"),
    pytest.param(http(200, _JSON, b'{"a": "x"} lixo'), RespostaInvalida, id="lixo_depois"),
    pytest.param(http(200, _JSON, b'{"a": "' + b"x" * 2000 + b'"}'), RespostaInvalida, id="grande_com_tamanho"),
    pytest.param(http(200, [], b"[" + b"1," * 600 + b"1]", com_tamanho=False), RespostaInvalida, id="grande_sem_tamanho"),
    # O começo destes ainda é JSON válido: só o teto de bytes recusa.
    pytest.param(http(200, [], b"[]" + b" " * 2000, com_tamanho=False), RespostaInvalida, id="grande_sem_tamanho_valido"),
    pytest.param(chunked(b"[]", b" " * 2000), RespostaInvalida, id="grande_em_pedacos_valido"),
    pytest.param(http(200, [("Content-Length", "5000")], b"{}", com_tamanho=False), RespostaInvalida,
                 id="declarado_grande"),
    pytest.param(chunked(b"[" + b"1," * 300, b"1," * 300 + b"1]"), RespostaInvalida, id="grande_em_pedacos"),
    pytest.param(http(200, [("Content-Length", "100")], b'{"a": 1}', com_tamanho=False), FalhaDeTransporte,
                 id="menos_que_o_declarado"),
    pytest.param(chunked(b'{"a": ', fim=False), FalhaDeTransporte, id="pedacos_cortados"),
    pytest.param(http(500, [], b"{}"), FalhaDeTransporte, id="500"),
    pytest.param(http(404, [], b"{}"), FalhaDeTransporte, id="404"),
    pytest.param(http(408, [], b"{}"), FalhaDeTransporte, id="408"),
    pytest.param(http(302, [("Location", "http://127.0.0.1:1/")]), FalhaDeTransporte, id="302"),
    pytest.param(http(503, [], b'{"erro": "outra_coisa"}'), LeituraIndisponivel, id="503_outro"),
    pytest.param(http(503, [], b"nao e json"), LeituraIndisponivel, id="503_nao_json"),
    pytest.param(http(503, [], b'{"erro": "fila_cheia"}'), LeituraOcupada, id="503_fila_cheia"),
    pytest.param(http(503, [], b'{"erro": "modelo_fora_do_ar"}'), LeituraIndisponivel, id="503_fora_do_ar"),
    pytest.param(http(401, [("WWW-Authenticate", "Bearer")], b'{"erro": "nao_autorizado"}'), LeituraIndisponivel,
                 id="401"),
    pytest.param(http(400, [], b'{"erro": "formato_invalido", "motivo": "assinatura"}'), QuadroRecusado, id="400"),
    pytest.param(b"", FalhaDeTransporte, id="fecha"),
    pytest.param(b"lixo\r\n\r\n", FalhaDeTransporte, id="lixo"),
])
def test_leitura_nao_confia_na_resposta(codigo, resposta, excecao):
    with ServidorCru(resposta) as srv:
        with pytest.raises(excecao) as erro:
            ClienteLeitura(srv.endereco, codigo, LIMITE_PEQUENO).ler_pagina(QUADRO)
    assert sem_origem(erro.value)


def test_leitura_prazo_no_meio_do_corpo(codigo):
    resposta = http(200, _JSON, b'{"estado": "' + b"x" * 500 + b'"}')
    with ServidorCru(resposta[:-100], segurar=True) as srv:
        inicio = time.monotonic()
        with pytest.raises(FalhaDeTransporte) as erro:
            ClienteLeitura(srv.endereco, codigo, replace(LIMITES, leitura_prazo_s=0.3)).ler_pagina(QUADRO)
        assert time.monotonic() - inicio < 3
    assert sem_origem(erro.value)


def test_leitura_numeros_finitos_e_bytes_alem_do_tamanho(codigo):
    corpo = b'{"a": 1.5e3, "b": -2.5E-3, "c": 12, "d": 1.7976931348623157e308}'
    with ServidorCru(http(200, _JSON, corpo) + b'{"lixo": "alem do Content-Length"}') as srv:
        assert ClienteLeitura(srv.endereco, codigo).ler_pagina(QUADRO) == json.loads(corpo)


def test_leitura_json_certo_no_limite(codigo):
    corpo = b'{"a": "' + b"x" * (1000 - 9) + b'"}'
    assert len(corpo) == 1000
    for resposta in (http(200, [], corpo), http(200, [], corpo, com_tamanho=False), chunked(corpo[:500], corpo[500:])):
        with ServidorCru(resposta) as srv:
            assert ClienteLeitura(srv.endereco, codigo, LIMITE_PEQUENO).ler_pagina(QUADRO) == json.loads(corpo)


def test_leitura_400_na_conferencia_e_resposta_invalida(codigo):
    with ServidorCru(http(400, [], b'{"erro": "cabecalho_invalido"}')) as srv:
        with pytest.raises(RespostaInvalida):
            ClienteLeitura(srv.endereco, codigo).conferir_documento([SEM_CABECALHO])
        pedido = srv.pedido
    cabeca, _, corpo = pedido.partition(b"\r\n\r\n")
    assert cabeca.startswith(b"POST /conferir-documento HTTP/1.1\r\n") and b"Content-Type: application/json" in cabeca
    assert json.loads(corpo) == {"cabecalhos": [SEM_CABECALHO]}


def test_leitura_prazo(codigo):
    with LeituraFalsa(codigo) as lf:
        lf.comportamentos.append("segura")
        inicio = time.monotonic()
        with pytest.raises(FalhaDeTransporte):
            ClienteLeitura(lf.endereco, codigo, replace(LIMITES, leitura_prazo_s=0.5)).ler_pagina(QUADRO)
        assert time.monotonic() - inicio < 3
        lf.liberar.set()


def test_leitura_segura_conta_simultaneos(codigo):
    with LeituraFalsa(codigo) as lf:
        cliente = ClienteLeitura(lf.endereco, codigo)
        lf.comportamentos.extend(["segura"] * 3)
        estados: list[str] = []
        linhas = [threading.Thread(target=lambda: estados.append(cliente.ler_pagina(QUADRO)["estado"]))
                  for _ in range(3)]
        for linha in linhas:
            linha.start()
        esperar(lambda: lf.em_curso == 3)
        assert lf.maximo_simultaneo == 3 and estados == []
        lf.liberar.set()
        for linha in linhas:
            linha.join(5)
        assert estados == ["pronta"] * 3 and len(lf.quadros_recebidos) == 3
        # O falso desconta depois de responder: o cliente pode terminar antes dessa linha rodar.
        esperar(lambda: lf.em_curso == 0)


def test_leitura_segura_cai_ao_desligar(codigo):
    with LeituraFalsa(codigo) as lf:
        cliente = ClienteLeitura(lf.endereco, codigo)
        lf.comportamentos.append("segura")
        erros: list[BaseException] = []

        def ler():
            try:
                cliente.ler_pagina(QUADRO)
            except Exception as erro:  # noqa: BLE001 - o teste confere o tipo
                erros.append(erro)

        linha = threading.Thread(target=ler)
        linha.start()
        esperar(lambda: lf.em_curso == 1)
        lf.desligar()
        linha.join(5)
        assert len(erros) == 1 and isinstance(erros[0], FalhaDeTransporte)
        lf.ligar()  # a mesma porta
        assert cliente.ler_pagina(QUADRO)["estado"] == "pronta"


def test_leitura_falhou_e_fora_do_esquema(codigo):
    with LeituraFalsa(codigo) as lf:
        cliente = ClienteLeitura(lf.endereco, codigo)
        lf.comportamentos.append("falhou")
        falhou = cliente.ler_pagina(QUADRO)
        assert validar_pagina_lida(falhou) is falhou and falhou["estado"] == "falhou" and falhou["itens"] == []
        for caso in ("aceitar_sem_padrao", "motivo_inventado", "chave_a_mais"):
            lf.comportamentos.append(f"fora_do_esquema:{caso}")
            resposta = cliente.ler_pagina(QUADRO)  # o cliente devolve o JSON; o esquema é a Tarefa 6
            assert isinstance(resposta, dict) and resposta["estado"] == "pronta"
            with pytest.raises(ForaDoEsquema):
                validar_pagina_lida(resposta)
        assert lf.erros_internos == []


def test_conferir_catalogo_versao_saude(codigo):
    with LeituraFalsa(codigo) as lf:
        cliente = ClienteLeitura(lf.endereco, codigo)
        cabecalhos = [cliente.ler_pagina(QUADRO)["cabecalho"], dict(SEM_CABECALHO)]
        documento = cliente.conferir_documento(cabecalhos)
        assert validar_documento_conferido(documento) is documento and lf.conferencias == [cabecalhos]
        assert documento["paciente"] == "Paciente Ficticia Zyxw" and documento["data_coleta"]["valor"] == "2026-03-14"
        so_nulos = cliente.conferir_documento([dict(SEM_CABECALHO)])
        assert validar_documento_conferido(so_nulos)["data_coleta"]["situacao"] == "confirmar"

        lf.comportamentos_conferencia.extend(["fora_do_esquema", "fila_cheia", "fora_do_ar", "corta"])
        with pytest.raises(ForaDoEsquema):
            validar_documento_conferido(cliente.conferir_documento(cabecalhos))
        for excecao in (LeituraOcupada, LeituraIndisponivel, FalhaDeTransporte):
            with pytest.raises(excecao):
                cliente.conferir_documento(cabecalhos)

        catalogo = cliente.catalogo()
        validar_catalogo(catalogo)
        assert catalogo == json.loads(EXEMPLO_DO_CATALOGO.read_text(encoding="utf-8"))
        versao = cliente.versao()
        assert set(versao) == {"leitura", "modelo", "servidor_do_modelo", "pedido", "regras", "catalogo",
                               "conferencia_de_datas", "endireitar", "teto_de_chamadas"}
        assert versao["leitura"] == "0.1.0" and versao["catalogo"]["versao"] == catalogo["versao"]
        assert versao["servidor_do_modelo"]["programa"] == "vLLM" and versao["teto_de_chamadas"] == 16

        assert cliente.saude() == (True, True)
        lf.carregando = True
        lf.comportamentos.append("falhou")
        assert cliente.saude() == (True, False)
        with pytest.raises(LeituraIndisponivel) as erro:
            cliente.ler_pagina(QUADRO)
        assert erro.value.motivo == "modelo_fora_do_ar" and lf.comportamentos == ["falhou"]  # não consumiu
        lf.carregando = False
        assert cliente.ler_pagina(QUADRO)["estado"] == "falhou" and lf.comportamentos == []

        errado = ClienteLeitura(lf.endereco, secrets.token_urlsafe(48))
        for chamar in (errado.catalogo, errado.versao, lambda: errado.conferir_documento(cabecalhos)):
            with pytest.raises(LeituraIndisponivel) as erro:
                chamar()
            assert erro.value.motivo == "codigo_recusado_pela_leitura"
        assert errado.saude() == (True, True)  # /saude não pede código
        assert lf.erros_internos == []

        lf.desligar()
        assert cliente.saude() == (False, False)
        with pytest.raises(LeituraIndisponivel) as erro:
            cliente.catalogo()
        assert erro.value.motivo == "leitura_desligada"


@pytest.mark.parametrize("resposta,esperado", [
    (http(200, [], b'{"leitura": "pronta", "modelo": "pronto"}'), (True, True)),
    (http(503, [], b'{"leitura": "pronta", "modelo": "fora_do_ar"}'), (True, False)),
    (http(200, [], b'{"leitura": "pronta", "modelo": "carregando"}'), (True, False)),
    (http(200, [], b'{"modelo": "pronto"}'), (False, False)),
    (http(200, [], b"nao e json"), (False, False)),
    (http(500, [], b'{"leitura": "pronta", "modelo": "pronto"}'), (False, False)),
    (b"", (False, False)),
], ids=["pronta", "503", "carregando", "sem_leitura", "nao_json", "500", "fecha"])
def test_leitura_saude_sem_codigo(codigo, resposta, esperado):
    with ServidorCru(resposta) as srv:
        assert ClienteLeitura(srv.endereco, codigo).saude() == esperado
        pedido = srv.pedido
    assert pedido.startswith(b"GET /saude HTTP/1.1\r\n") and b"authorization" not in pedido.lower()


# Erro do próprio módulo (sem descritor, sem memória, cabeçalho que o http.client recusa) não
# vira serviço desligado nem queda: sobe como ErroDoModulo.

def _quatro_chamadas(codigo: str) -> dict:
    endereco = ("127.0.0.1", 9)  # nada conecta de verdade: o soquete é trocado
    caixa, leitura = ClienteCaixa(endereco, codigo), ClienteLeitura(endereco, codigo)
    return {"abrir": lambda: abrir_tudo(caixa), "saude_da_caixa": caixa.saude,
            "ler_pagina": lambda: leitura.ler_pagina(QUADRO), "saude_da_leitura": leitura.saude}


@pytest.mark.parametrize("onde,erro", [
    ("criar", OSError(errno.EMFILE, "Too many open files")),
    ("criar", OSError(errno.ENFILE, "Too many open files in system")),
    ("criar", OSError(errno.ENOBUFS, "No buffer space available")),
    ("conectar", OSError(errno.EADDRNOTAVAIL, "Cannot assign requested address")),
    ("conectar", PermissionError(errno.EPERM, "Operation not permitted")),
    ("conectar", OSError(errno.EINVAL, "Invalid argument")),
], ids=["emfile", "enfile", "enobufs", "eaddrnotavail", "eperm", "einval"])
def test_erro_local_na_conexao_e_erro_do_modulo(codigo, monkeypatch, onde, erro):
    def levantar(*_argumentos, **_nomeados):
        raise erro

    if onde == "criar":
        monkeypatch.setattr(clientes, "_Soquete", levantar)
    else:
        monkeypatch.setattr(clientes._Soquete, "connect", levantar)
    for nome, chamar in _quatro_chamadas(codigo).items():
        with pytest.raises(ErroDoModulo) as capturado:
            chamar()
        assert capturado.value.motivo == "conexao_local", nome
        assert capturado.value.numero_do_erro == erro.errno and sem_origem(capturado.value), nome


@pytest.mark.parametrize("erro", [
    ConnectionRefusedError(errno.ECONNREFUSED, "refused"), TimeoutError("timed out"),
    OSError(errno.ENETUNREACH, "Network is unreachable"), OSError(errno.EHOSTUNREACH, "No route to host"),
    OSError(errno.ENETDOWN, "Network is down"), ConnectionResetError(errno.ECONNRESET, "reset"),
], ids=["recusada", "prazo", "rede_inalcancavel", "sem_rota", "rede_caida", "reset"])
def test_erro_de_rede_na_conexao_e_servico_desligado(codigo, monkeypatch, erro):
    def levantar(*_argumentos, **_nomeados):
        raise erro

    monkeypatch.setattr(clientes._Soquete, "connect", levantar)
    chamadas = _quatro_chamadas(codigo)
    with pytest.raises(CaixaIndisponivel) as caixa:
        chamadas["abrir"]()
    with pytest.raises(LeituraIndisponivel) as leitura:
        chamadas["ler_pagina"]()
    assert caixa.value.motivo == "caixa_desligada" and leitura.value.motivo == "leitura_desligada"
    assert chamadas["saude_da_caixa"]() is False and chamadas["saude_da_leitura"]() == (False, False)


def test_cabecalho_recusado_pelo_http_client_e_erro_do_modulo(codigo, monkeypatch):
    def putheader(self, nome, *valores):
        raise ValueError(f"Invalid header value {valores!r}")  # como o http.client: com o valor, que pode ser o código

    monkeypatch.setattr(clientes._Conexao, "putheader", putheader)
    with CaixaFalsa(codigo) as cx, LeituraFalsa(codigo) as lf:
        caixa, leitura = ClienteCaixa(cx.endereco, codigo), ClienteLeitura(lf.endereco, codigo)
        for chamar in (lambda: abrir_tudo(caixa), caixa.versao, caixa.saude,
                       lambda: leitura.ler_pagina(QUADRO), leitura.catalogo, leitura.saude):
            with pytest.raises(ErroDoModulo) as erro:
                chamar()
            assert erro.value.motivo == "pedido_invalido" and erro.value.numero_do_erro is None
            assert sem_origem(erro.value) and codigo not in str(erro.value) and codigo not in repr(erro.value)
        assert cx.pedidos == [] and lf.quadros_recebidos == []


def test_resposta_fechada_com_a_conexao(codigo, monkeypatch):
    # Com Connection: close, o getresponse passa o soquete para a resposta; ela tem de ser
    # fechada no fim de cada chamada, e não pelo coletor de lixo.
    respostas = []
    fechar = clientes._Conexao.close

    def espiar(self):
        if self.resposta is not None:
            respostas.append(self.resposta)
        fechar(self)

    monkeypatch.setattr(clientes._Conexao, "close", espiar)
    with CaixaFalsa(codigo) as cx, LeituraFalsa(codigo) as lf:
        caixa, leitura = ClienteCaixa(cx.endereco, codigo), ClienteLeitura(lf.endereco, codigo)
        abrir_tudo(caixa)
        caixa.saude()
        caixa.versao()
        leitura.ler_pagina(QUADRO)
        leitura.saude()
        leitura.catalogo()
        cx.comportamentos.append("cheia")
        with pytest.raises(CaixaIndisponivel):
            abrir_tudo(caixa)
    assert len(respostas) == 7 and all(r.isclosed() for r in respostas)


# Falsos.

def test_quadros_sinteticos():
    quadros = quadros_sinteticos(4)
    assert len(quadros) == 4 and len(set(quadros)) == 4 and len(PADRAO_DE_PONTOS) == 24
    for numero, quadro in enumerate(quadros, 1):
        cab = ler_cabecalho(quadro)
        assert (cab.largura, cab.altura, cab.pagina, cab.total_paginas, cab.dpi) == (40, 56, numero, 4, 50)
        assert len(quadro) == TAMANHO_CABECALHO + tamanho_do_corpo(cab)
        assert PADRAO_DE_PONTOS in quadro[TAMANHO_CABECALHO:]
        assert len(set(quadro[TAMANHO_CABECALHO:])) > 16  # pontos variados, não uma cor só
    assert [c.pagina for c, _ in ler_quadros(io.BytesIO(b"".join(quadros)))] == [1, 2, 3, 4]
    assert quadros_sinteticos(4) == quadros  # determinístico
    assert quadros_sinteticos(2, semente="a") != quadros_sinteticos(2, semente="b")
    outro = quadros_sinteticos(1, 7, 3, 72)[0]
    assert ler_cabecalho(outro) == (7, 3, 1, 1, 72) and len(outro) == TAMANHO_CABECALHO + 63


def test_caixa_falsa_decide_pelo_sha_do_corpo(codigo):
    outro_pdf = PDF + b"\n%outro"
    with CaixaFalsa(codigo) as cx:
        cx.paginas_por_sha[hashlib.sha256(outro_pdf).hexdigest()] = 2
        cliente = ClienteCaixa(cx.endereco, codigo)
        assert abrir_tudo(cliente)[0].total_paginas == 1  # padrão 1
        with cliente.abrir(outro_pdf, "outro-pedido") as r:
            quadros = list(ler_quadros(r.fluxo))
        assert r.total_paginas == 2 and len(quadros) == 2
        # Documentos diferentes, pontos diferentes.
        assert cx.quadros_enviados(P)[0][TAMANHO_CABECALHO:] != cx.quadros_enviados("outro-pedido")[0][TAMANHO_CABECALHO:]
        assert cx.quadros_enviados("nunca-pedido") == []


def _importados(caminho: Path) -> set[str]:
    nomes: set[str] = set()
    for no in ast.walk(ast.parse(caminho.read_text(encoding="utf-8"))):
        if isinstance(no, ast.Import):
            nomes.update(a.name for a in no.names)
        elif isinstance(no, ast.ImportFrom) and no.module:
            nomes.add(no.module)
    return nomes


PROIBIDOS = ("fitz", "pymupdf", "pypdf", "PyPDF2", "pdfminer", "pikepdf", "pdfplumber", "PIL", "cv2", "numpy",
             "subprocess", "ctypes", "multiprocessing", "urllib", "requests", "httpx", "aiohttp")


def _sem_proibidos(caminho: Path) -> None:
    for nome in _importados(caminho):
        assert nome.split(".")[0] not in PROIBIDOS, nome
    for no in ast.walk(ast.parse(caminho.read_text(encoding="utf-8"))):
        if isinstance(no, ast.Attribute) and isinstance(no.value, ast.Name) and no.value.id == "os":
            assert not (no.attr in ("system", "popen") or no.attr.startswith(("exec", "spawn"))), no.attr


def test_falsos_nao_interpretam_pdf():
    _sem_proibidos(PASTA_DO_MODULO / "testes" / "falsos.py")


def test_clientes_so_com_http_client():
    caminho = PASTA_DO_MODULO / "clientes.py"
    _sem_proibidos(caminho)
    importados = _importados(caminho)
    assert "http.client" in importados and "http.server" not in importados
    de_ia = {nome for nome in importados if nome.split(".")[0] == "ia"}
    assert de_ia <= {"ia.comum", "ia.comum.pontos", "ia.contrato.esquema", "ia.modulo", "ia.modulo.limites"}, de_ia
