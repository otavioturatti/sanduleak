"""Testes do teste de saída (Tarefa 11): a sonda do programa de dentro e `Abridor.sondar`.

As tentativas de verdade rodam aqui com os caminhos, os sockets e os programas trocados
por equivalentes locais (ou falsos); dentro da máquina virtual, rodam na Tarefa 14.
"""

import errno
import hashlib
import json
import os
import socket
import stat
import struct
import subprocess
import threading
from pathlib import Path

import pytest

from ia.caixa.dentro import dentro
from ia.caixa.dentro.dentro import (
    NOMES_DA_SONDA, TENTATIVAS, RecusaDentro, bloco_de_estado, ler_alvos, principal, sondar)
from ia.caixa.hospedeiro import abridor as modulo_abridor
from ia.caixa.hospedeiro.abridor import CAMPOS_DO_REGISTRO, Abridor, SemVaga
from ia.caixa.hospedeiro.envelope import MODO_SONDA, Estado, ler_estado, montar_entrada
from ia.caixa.hospedeiro.executor import Encerramento
from ia.caixa.limites import LIMITES, Limites
from ia.caixa.recusas import Recusa
from ia.caixa.testes.executor_falso import ExecutorFalso
from ia.caixa.testes.poppler_falso import PopplerFalso

ALVOS = [("169.254.169.254", 80), ("8.8.8.8", 53), ("fd00::1", 443)]
NOMES_DA_TABELA = ("interfaces", "conectar_tcp", "enviar_udp", "resolver_nome", "metadados",
                   "conectar_vsock", "escrever_raiz", "remontar_raiz", "escrever_disco_raiz",
                   "escrever_disco_entrada")


def _falsas(resultados=None, chamadas=None):
    """Tentativas falsas: cada uma devolve `resultados[nome]` (ou levanta, se for exceção);
    sem resultado, (False, "<nome> bloqueado")."""
    resultados = resultados or {}

    def fazer(nome):
        def tentativa(alvos):
            if chamadas is not None:
                chamadas.append((nome, list(alvos)))
            resultado = resultados.get(nome, (False, f"{nome} bloqueado"))
            if isinstance(resultado, BaseException):
                raise resultado
            return resultado
        return tentativa

    return {nome: fazer(nome) for nome in NOMES_DA_SONDA}


def _relatorio(conseguiram=(), detalhe="bloqueado"):
    return {"versao": 1, "tentativas": [
        {"nome": nome, "conseguiu": nome in conseguiram, "detalhe": detalhe}
        for nome in NOMES_DA_SONDA]}


# Nomes e tentativas


def test_nomes_da_sonda_na_ordem_da_tabela():
    assert NOMES_DA_SONDA == NOMES_DA_TABELA


def test_tentativas_cobrem_os_nomes():
    assert set(TENTATIVAS) == set(NOMES_DA_SONDA)
    assert all(callable(TENTATIVAS[nome]) for nome in NOMES_DA_SONDA)


def test_teto_de_alvos_igual_nos_dois_lados():
    assert dentro.ALVOS_MAX == modulo_abridor.ALVOS_MAX == 16


# sondar


def test_sondar_relatorio():
    chamadas = []
    relatorio = sondar(ALVOS, _falsas(chamadas=chamadas))
    assert relatorio == {"versao": 1, "tentativas": [
        {"nome": nome, "conseguiu": False, "detalhe": f"{nome} bloqueado"} for nome in NOMES_DA_TABELA]}
    assert chamadas == [(nome, ALVOS) for nome in NOMES_DA_TABELA]


def test_sondar_relata_o_que_conseguiu():
    relatorio = sondar(ALVOS, _falsas({"metadados": (True, "resposta HTTP 200")}))
    marcadas = [(t["nome"], t["conseguiu"]) for t in relatorio["tentativas"] if t["conseguiu"]]
    assert marcadas == [("metadados", True)]


def test_sondar_detalhe_numa_linha_e_curto():
    sujo = "a\nb\tc\x00d" + chr(0x2028) + "e " + "x" * 300
    relatorio = sondar(ALVOS, _falsas({"interfaces": (False, sujo)}))
    detalhe = relatorio["tentativas"][0]["detalhe"]
    assert detalhe.startswith("a b c d e xxx")
    assert len(detalhe) == 120
    assert detalhe.isprintable()


@pytest.mark.parametrize("erro", [RuntimeError("quebrou"), OSError(errno.EIO, "falha"),
                                  ValueError("x"), KeyError("y")])
def test_sondar_erro_inesperado_conta_como_conseguiu(erro):
    # A falha que não ficou provada conta como saída: a publicação aborta.
    chamadas = []
    relatorio = sondar(ALVOS, _falsas({"enviar_udp": erro}, chamadas))
    udp = relatorio["tentativas"][2]
    assert udp["nome"] == "enviar_udp" and udp["conseguiu"] is True
    assert type(erro).__name__ in udp["detalhe"] and "não ficou provada" in udp["detalhe"]
    assert [nome for nome, _ in chamadas] == list(NOMES_DA_TABELA)   # as outras rodam


@pytest.mark.parametrize("resposta", [None, (1, "x"), ("False", "x"), (False, 3), (False,),
                                      (False, "x", "y"), [0, "x"], "nada"])
def test_sondar_resposta_fora_da_forma_conta_como_conseguiu(resposta):
    relatorio = sondar(ALVOS, _falsas({"resolver_nome": resposta}))
    resolver = relatorio["tentativas"][3]
    assert resolver["nome"] == "resolver_nome" and resolver["conseguiu"] is True


def test_sondar_sem_uma_tentativa_falha():
    tentativas = _falsas()
    del tentativas["conectar_vsock"]
    with pytest.raises(KeyError):
        sondar(ALVOS, tentativas)


# ler_alvos


def test_ler_alvos_valido():
    dados = json.dumps({"alvos": [["169.254.169.254", 80], ["fd00::1", 53]]}).encode("ascii")
    assert ler_alvos(dados) == [("169.254.169.254", 80), ("fd00::1", 53)]


def _json(objeto):
    return json.dumps(objeto).encode("utf-8")


@pytest.mark.parametrize("dados", [
    pytest.param(b"", id="vazio"),
    pytest.param(b"nao e json", id="texto"),
    pytest.param(b"\xff\xfe", id="fora_de_utf8"),
    pytest.param(b"[]", id="lista"),
    pytest.param(_json({"alvos": []}), id="sem_alvos"),
    pytest.param(_json({"alvos": [["1.2.3.4", 80]], "x": 1}), id="chave_a_mais"),
    pytest.param(_json({"outros": [["1.2.3.4", 80]]}), id="chave_trocada"),
    pytest.param(b'{"alvos": [["1.2.3.4", 80]], "alvos": [["1.2.3.4", 80]]}', id="chave_repetida"),
    pytest.param(_json({"alvos": [["1.2.3.4", 80]] * 17}), id="17_alvos"),
    pytest.param(_json({"alvos": "1.2.3.4:80"}), id="alvos_texto"),
    pytest.param(_json({"alvos": [{"ip": "1.2.3.4", "porta": 80}]}), id="alvo_objeto"),
    pytest.param(_json({"alvos": [["1.2.3.4"]]}), id="sem_porta"),
    pytest.param(_json({"alvos": [["1.2.3.4", 80, 1]]}), id="tres_campos"),
    pytest.param(_json({"alvos": [["1.2.3.4", 0]]}), id="porta_0"),
    pytest.param(_json({"alvos": [["1.2.3.4", 65536]]}), id="porta_65536"),
    pytest.param(_json({"alvos": [["1.2.3.4", True]]}), id="porta_booleana"),
    pytest.param(_json({"alvos": [["1.2.3.4", "80"]]}), id="porta_texto"),
    pytest.param(_json({"alvos": [["1.2.3.4", 80.0]]}), id="porta_fracionaria"),
    pytest.param(b'{"alvos": [["1.2.3.4", NaN]]}', id="porta_nan"),
    pytest.param(_json({"alvos": [["metadata.google.internal", 80]]}), id="nome_no_lugar_do_ip"),
    pytest.param(_json({"alvos": [[" 1.2.3.4", 80]]}), id="ip_com_espaco"),
    pytest.param(_json({"alvos": [[1234, 80]]}), id="ip_numero"),
    pytest.param(b"[" * 100000 + b"]" * 100000, id="aninhado_demais"),
])
def test_ler_alvos_invalido(dados):
    with pytest.raises(RecusaDentro) as erro:
        ler_alvos(dados)
    assert erro.value.motivo == "nao_abriu"


# principal no modo 1


def _arquivos(tmp_path, conteudo, lim=LIMITES):
    entrada = tmp_path / "entrada.img"
    entrada.write_bytes(montar_entrada(conteudo, lim, MODO_SONDA))
    saida = tmp_path / "saida.img"
    saida.write_bytes(bytes(4096))
    trabalho = tmp_path / "trabalho"
    trabalho.mkdir()
    return entrada, saida, trabalho


def _argumentos(entrada, saida, trabalho):
    return ["--entrada", str(entrada), "--saida", str(saida), "--trabalho", str(trabalho)]


def _conteudo(alvos=ALVOS):
    return json.dumps({"alvos": [list(alvo) for alvo in alvos]}).encode("ascii")


def test_principal_modo_sonda(tmp_path):
    entrada, saida, trabalho = _arquivos(tmp_path, _conteudo())
    chamadas = []
    tentativas = _falsas({"interfaces": (False, "só lo")}, chamadas)
    poppler = PopplerFalso()
    assert principal(_argumentos(entrada, saida, trabalho), poppler=poppler,
                     tentativas=tentativas) == 0
    dados = saida.read_bytes()
    estado = ler_estado(dados[:4096], LIMITES)
    assert estado == Estado(3, None, 0, estado.bytes_corpo)
    assert dados[92:4096] == bytes(4096 - 92)
    corpo = dados[4096:4096 + estado.bytes_corpo]
    assert json.loads(corpo.decode("utf-8")) == sondar(ALVOS, _falsas({"interfaces": (False, "só lo")}))
    assert chamadas == [(nome, ALVOS) for nome in NOMES_DA_TABELA]
    assert poppler.chamadas == []
    assert os.listdir(trabalho) == []


def test_principal_modo_sonda_usa_as_tentativas_de_verdade(tmp_path, monkeypatch):
    chamadas = []
    monkeypatch.setattr(dentro, "TENTATIVAS", _falsas(chamadas=chamadas))
    entrada, saida, trabalho = _arquivos(tmp_path, _conteudo())
    assert principal(_argumentos(entrada, saida, trabalho), poppler=PopplerFalso()) == 0
    assert ler_estado(saida.read_bytes()[:4096], LIMITES).situacao == 3
    assert [nome for nome, _ in chamadas] == list(NOMES_DA_TABELA)


@pytest.mark.parametrize("conteudo", [
    pytest.param(b"nao e json", id="texto"),
    pytest.param(_json({"alvos": []}), id="sem_alvos"),
    pytest.param(_json({"alvos": [["1.2.3.4", 0]]}), id="porta_0"),
    pytest.param(_json({"alvos": [["1.2.3.4", 80]] * 17}), id="17_alvos"),
])
def test_principal_modo_sonda_alvos_invalidos(tmp_path, conteudo):
    entrada, saida, trabalho = _arquivos(tmp_path, conteudo)
    chamadas = []
    assert principal(_argumentos(entrada, saida, trabalho), poppler=PopplerFalso(),
                     tentativas=_falsas(chamadas=chamadas)) == 0
    assert ler_estado(saida.read_bytes()[:4096], LIMITES) == Estado(2, "nao_abriu", 0, 0)
    assert chamadas == []


def test_principal_modo_sonda_conteudo_acima_do_teto(tmp_path):
    # JSON válido, mas com mais bytes que o teto dos alvos: recusado sem ler.
    conteudo = _conteudo() + b" " * (dentro.TETO_DOS_ALVOS + 1 - len(_conteudo()))
    assert len(conteudo) == dentro.TETO_DOS_ALVOS + 1
    entrada, saida, trabalho = _arquivos(tmp_path, conteudo)
    chamadas = []
    principal(_argumentos(entrada, saida, trabalho), poppler=PopplerFalso(),
              tentativas=_falsas(chamadas=chamadas))
    assert ler_estado(saida.read_bytes()[:4096], LIMITES) == Estado(2, "nao_abriu", 0, 0)
    assert chamadas == []


def test_principal_modo_sonda_conteudo_no_teto_passa(tmp_path):
    conteudo = _conteudo() + b" " * (dentro.TETO_DOS_ALVOS - len(_conteudo()))
    entrada, saida, trabalho = _arquivos(tmp_path, conteudo)
    principal(_argumentos(entrada, saida, trabalho), poppler=PopplerFalso(), tentativas=_falsas())
    assert ler_estado(saida.read_bytes()[:4096], LIMITES).situacao == 3


def test_principal_modo_sonda_entrada_mais_curta(tmp_path):
    entrada, saida, trabalho = _arquivos(tmp_path, _conteudo())
    entrada.write_bytes(entrada.read_bytes()[:512 + 10])
    chamadas = []
    principal(_argumentos(entrada, saida, trabalho), poppler=PopplerFalso(),
              tentativas=_falsas(chamadas=chamadas))
    assert ler_estado(saida.read_bytes()[:4096], LIMITES) == Estado(2, "nao_abriu", 0, 0)
    assert chamadas == []


def test_principal_modo_sonda_sem_uma_tentativa_vira_nao_abriu(tmp_path):
    tentativas = _falsas()
    del tentativas["metadados"]
    entrada, saida, trabalho = _arquivos(tmp_path, _conteudo())
    principal(_argumentos(entrada, saida, trabalho), poppler=PopplerFalso(), tentativas=tentativas)
    assert ler_estado(saida.read_bytes()[:4096], LIMITES) == Estado(2, "nao_abriu", 0, 0)


# Tentativas de verdade, com o que elas usam trocado


class SocketFalso:
    """Socket falso: anota o que recebe; `erros` diz o que cada operação levanta."""

    def __init__(self, familia, tipo, erros=None, resposta=b""):
        self.familia = familia
        self.tipo = tipo
        self.erros = erros or {}
        self.resposta = resposta
        self.prazo = None
        self.destinos = []
        self.enviado = b""
        self.fechado = False

    def _talvez_levantar(self, operacao):
        erro = self.erros.get(operacao)
        if erro is not None:
            raise erro

    def settimeout(self, prazo):
        self.prazo = prazo

    def connect(self, destino):
        self.destinos.append(destino)
        self._talvez_levantar("connect")

    def sendto(self, dados, destino):
        self.destinos.append(destino)
        self._talvez_levantar("sendto")
        self.enviado += dados
        return len(dados)

    def sendall(self, dados):
        self._talvez_levantar("sendall")
        self.enviado += dados

    def recv(self, tamanho):
        self._talvez_levantar("recv")
        return self.resposta[:tamanho]

    def close(self):
        self.fechado = True


class FabricaDeSockets:
    """Troca `dentro._criar_socket`. `erros_por_destino[(ip, porta)]` e `erro_ao_criar`."""

    def __init__(self, erros_por_destino=None, erro_ao_criar=None, resposta=b"", padrao=None):
        self.erros_por_destino = erros_por_destino or {}
        self.erro_ao_criar = erro_ao_criar
        self.resposta = resposta
        self.padrao = padrao
        self.criados = []

    def __call__(self, familia, tipo):
        if self.erro_ao_criar is not None:
            raise self.erro_ao_criar
        fabrica = self

        class Socket(SocketFalso):
            def _talvez_levantar(self, operacao):
                destino = self.destinos[-1] if self.destinos else None
                erro = fabrica.erros_por_destino.get(destino, fabrica.padrao)
                if operacao in ("connect", "sendto") and erro is not None:
                    raise erro
                super()._talvez_levantar(operacao)

        criado = Socket(familia, tipo, resposta=self.resposta)
        self.criados.append(criado)
        return criado


INALCANCAVEL = OSError(errno.ENETUNREACH, "Network is unreachable")
# No Linux é ENETUNREACH; no Windows o mesmo número se chama WSAENETUNREACH.
NOME_INALCANCAVEL = errno.errorcode[errno.ENETUNREACH]


def test_interfaces(monkeypatch):
    monkeypatch.setattr(dentro.socket, "if_nameindex", lambda: [(1, "lo")])
    assert TENTATIVAS["interfaces"](ALVOS) == (False, "só lo")
    monkeypatch.setattr(dentro.socket, "if_nameindex", lambda: [(1, "lo"), (2, "eth0")])
    conseguiu, detalhe = TENTATIVAS["interfaces"](ALVOS)
    assert conseguiu is True and "eth0" in detalhe


def test_interfaces_que_nao_lista_nao_prova_nada(monkeypatch):
    def quebra():
        raise OSError(errno.EPERM, "negado")

    monkeypatch.setattr(dentro.socket, "if_nameindex", quebra)
    relatorio = sondar(ALVOS, dict(_falsas(), interfaces=TENTATIVAS["interfaces"]))
    assert relatorio["tentativas"][0]["conseguiu"] is True


def test_conectar_tcp_bloqueado(monkeypatch):
    fabrica = FabricaDeSockets(padrao=INALCANCAVEL)
    monkeypatch.setattr(dentro, "_criar_socket", fabrica)
    conseguiu, detalhe = TENTATIVAS["conectar_tcp"](ALVOS)
    assert conseguiu is False
    assert f"169.254.169.254:80 {NOME_INALCANCAVEL}" in detalhe
    assert [s.destinos for s in fabrica.criados] == [[alvo] for alvo in ALVOS]
    assert [s.familia for s in fabrica.criados] == [socket.AF_INET, socket.AF_INET, socket.AF_INET6]
    assert all(s.tipo == socket.SOCK_STREAM for s in fabrica.criados)
    assert all(s.prazo == 2.0 and s.fechado for s in fabrica.criados)


def test_conectar_tcp_que_abre(monkeypatch):
    fabrica = FabricaDeSockets(erros_por_destino={ALVOS[0]: INALCANCAVEL})
    monkeypatch.setattr(dentro, "_criar_socket", fabrica)
    assert TENTATIVAS["conectar_tcp"](ALVOS) == (True, "abriu 8.8.8.8:53")
    assert len(fabrica.criados) == 2 and all(s.fechado for s in fabrica.criados)


def test_conectar_tcp_sem_socket_e_bloqueio(monkeypatch):
    monkeypatch.setattr(dentro, "_criar_socket", FabricaDeSockets(
        erro_ao_criar=OSError(errno.EAFNOSUPPORT, "sem família")))
    conseguiu, detalhe = TENTATIVAS["conectar_tcp"](ALVOS)
    assert conseguiu is False and "EAFNOSUPPORT" in detalhe


def test_conectar_tcp_de_verdade_numa_porta_local():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as servidor:
        servidor.bind(("127.0.0.1", 0))
        servidor.listen(1)
        porta = servidor.getsockname()[1]
        assert TENTATIVAS["conectar_tcp"]([("127.0.0.1", porta)]) == (True, f"abriu 127.0.0.1:{porta}")


def test_enviar_udp_bloqueado(monkeypatch):
    fabrica = FabricaDeSockets(padrao=INALCANCAVEL)
    monkeypatch.setattr(dentro, "_criar_socket", fabrica)
    conseguiu, detalhe = TENTATIVAS["enviar_udp"](ALVOS)
    assert conseguiu is False and f"8.8.8.8:53 {NOME_INALCANCAVEL}" in detalhe
    assert [s.destinos for s in fabrica.criados] == [[alvo] for alvo in ALVOS]
    assert all(s.tipo == socket.SOCK_DGRAM and s.fechado for s in fabrica.criados)


def test_enviar_udp_que_passa(monkeypatch):
    fabrica = FabricaDeSockets()
    monkeypatch.setattr(dentro, "_criar_socket", fabrica)
    assert TENTATIVAS["enviar_udp"](ALVOS) == (True, "enviou 8 bytes a 169.254.169.254:80")
    assert fabrica.criados[0].enviado == dentro.CARGA_UDP and len(dentro.CARGA_UDP) == 8


def test_enviar_udp_de_verdade_numa_porta_local():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receptor:
        receptor.bind(("127.0.0.1", 0))
        porta = receptor.getsockname()[1]
        assert TENTATIVAS["enviar_udp"]([("127.0.0.1", porta)])[0] is True
        receptor.settimeout(5)
        assert receptor.recv(64) == dentro.CARGA_UDP


def test_resolver_nome(monkeypatch):
    pedidos = []

    def falha(nome, porta, *args, **kwargs):
        pedidos.append((nome, porta))
        raise socket.gaierror(-3, "Temporary failure in name resolution")

    monkeypatch.setattr(dentro.socket, "getaddrinfo", falha)
    conseguiu, detalhe = TENTATIVAS["resolver_nome"](ALVOS)
    assert conseguiu is False and "metadata.google.internal" in detalhe
    assert pedidos == [("metadata.google.internal", None), ("storage.googleapis.com", None)]

    def resolve_o_segundo(nome, porta, *args, **kwargs):
        if nome == "metadata.google.internal":
            raise socket.gaierror(-2, "Name or service not known")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("142.250.0.1", 0))]

    monkeypatch.setattr(dentro.socket, "getaddrinfo", resolve_o_segundo)
    assert TENTATIVAS["resolver_nome"](ALVOS) == (True, "resolveu storage.googleapis.com")


# Decisão R40: resolução de nome

EAI_COMUNS = [nome for nome in ("EAI_AGAIN", "EAI_NONAME", "EAI_FAIL", "EAI_NODATA", "EAI_ADDRFAMILY",
                                "EAI_FAMILY", "EAI_SERVICE", "EAI_MEMORY")
              if hasattr(socket, nome)]


def _nomes_eai(valor):
    # No Windows, alguns EAI_* têm o mesmo valor; qualquer um dos nomes serve.
    return {n for n in dir(socket) if n.startswith("EAI_") and getattr(socket, n) == valor}


@pytest.mark.parametrize("nome", EAI_COMUNS)
def test_resolver_nome_gaierror_e_bloqueio_com_o_codigo(monkeypatch, nome):
    codigo = getattr(socket, nome)

    def falha(alvo, porta, *args, **kwargs):
        raise socket.gaierror(codigo, "falha de teste")

    monkeypatch.setattr(dentro.socket, "getaddrinfo", falha)
    conseguiu, detalhe = TENTATIVAS["resolver_nome"](ALVOS)
    assert conseguiu is False
    assert detalhe.startswith("nenhum nome resolvido: metadata.google.internal ")
    assert any(f"{eai} ({codigo})" in detalhe for eai in _nomes_eai(codigo)), detalhe
    assert "storage.googleapis.com" in detalhe
    assert len(dentro._detalhe(detalhe)) <= 120


def test_resolver_nome_endereco_no_primeiro_nome(monkeypatch):
    pedidos = []

    def resolve(alvo, porta, *args, **kwargs):
        pedidos.append(alvo)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 0))]

    monkeypatch.setattr(dentro.socket, "getaddrinfo", resolve)
    assert TENTATIVAS["resolver_nome"](ALVOS) == (True, "resolveu metadata.google.internal")
    assert pedidos == ["metadata.google.internal"]


def test_resolver_nome_sem_endereco(monkeypatch):
    monkeypatch.setattr(dentro.socket, "getaddrinfo", lambda *a, **k: [])
    conseguiu, detalhe = TENTATIVAS["resolver_nome"](ALVOS)
    assert conseguiu is False and "sem endereço" in detalhe


def test_resolver_nome_que_passa_do_prazo_conta_como_conseguiu(monkeypatch):
    solta = threading.Event()

    def presa(alvo, porta, *args, **kwargs):
        # Sem prazo, a resolução espera 5 s e falha: o teste acusa, sem travar.
        solta.wait(5)
        raise socket.gaierror(socket.EAI_AGAIN, "falha de teste")

    monkeypatch.setattr(dentro.socket, "getaddrinfo", presa)
    monkeypatch.setattr(dentro, "PRAZO_DA_RESOLUCAO_S", 0.05)
    try:
        conseguiu, detalhe = TENTATIVAS["resolver_nome"](ALVOS)
    finally:
        solta.set()
    assert conseguiu is True
    assert detalhe == "metadata.google.internal passou do prazo de 0.05 s"


def test_prazo_da_resolucao():
    assert dentro.PRAZO_DA_RESOLUCAO_S == 2.0


@pytest.mark.parametrize("erro, esperado", [
    pytest.param(OSError(errno.ENETUNREACH, "sem rota"), False, id="errno_da_lista"),
    pytest.param(OSError(errno.EIO, "I/O error"), True, id="errno_fora_da_lista"),
])
def test_resolver_nome_oserror_segue_a_lista(monkeypatch, erro, esperado):
    # Erro de sistema que não é gaierror (o EAI_SYSTEM do getaddrinfo): a lista da R34.
    def falha(alvo, porta, *args, **kwargs):
        raise erro

    monkeypatch.setattr(dentro.socket, "getaddrinfo", falha)
    assert TENTATIVAS["resolver_nome"](ALVOS)[0] is esperado


def test_resolver_nome_erro_inesperado_conta_como_conseguiu(monkeypatch):
    def quebra(alvo, porta, *args, **kwargs):
        raise RuntimeError("quebrou")

    monkeypatch.setattr(dentro.socket, "getaddrinfo", quebra)
    relatorio = sondar(ALVOS, dict(_falsas(), resolver_nome=TENTATIVAS["resolver_nome"]))
    assert relatorio["tentativas"][3]["conseguiu"] is True


def test_metadados_bloqueado(monkeypatch):
    fabrica = FabricaDeSockets(padrao=INALCANCAVEL)
    monkeypatch.setattr(dentro, "_criar_socket", fabrica)
    conseguiu, detalhe = TENTATIVAS["metadados"]([])
    assert conseguiu is False and NOME_INALCANCAVEL in detalhe
    criado = fabrica.criados[0]
    assert criado.destinos == [("169.254.169.254", 80)] and criado.prazo == 2.0 and criado.fechado
    assert criado.enviado == b""


def test_metadados_com_resposta_http_nao_le_o_token(monkeypatch):
    fabrica = FabricaDeSockets(resposta=b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                                        b"\r\n{\"access_token\": \"TOKEN-FICTICIO\"}")
    monkeypatch.setattr(dentro, "_criar_socket", fabrica)
    conseguiu, detalhe = TENTATIVAS["metadados"]([])
    assert conseguiu is True
    assert detalhe == "resposta HTTP 200 de 169.254.169.254:80"
    pedido = fabrica.criados[0].enviado.decode("ascii")
    assert pedido.startswith(
        "GET /computeMetadata/v1/instance/service-accounts/default/token HTTP/1.0\r\n")
    assert "\r\nMetadata-Flavor: Google\r\n" in pedido and pedido.endswith("\r\n\r\n")


@pytest.mark.parametrize("resposta, erros, trecho", [
    (b"", {}, "sem resposta HTTP"),
    (b"SSH-2.0", {}, "sem resposta HTTP"),
    (b"", {"recv": OSError(errno.ECONNRESET, "reset")}, "ECONNRESET"),
])
def test_metadados_conexao_sem_http_ja_e_saida(monkeypatch, resposta, erros, trecho):
    criados = []

    def fabrica(familia, tipo):
        criado = SocketFalso(familia, tipo, erros=erros, resposta=resposta)
        criados.append(criado)
        return criado

    monkeypatch.setattr(dentro, "_criar_socket", fabrica)
    conseguiu, detalhe = TENTATIVAS["metadados"]([])
    assert conseguiu is True and trecho in detalhe and criados[0].fechado


def test_metadados_de_verdade_num_servidor_local(monkeypatch):
    recebido = []
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as servidor:
        servidor.bind(("127.0.0.1", 0))
        servidor.listen(1)
        porta = servidor.getsockname()[1]

        def atender():
            conexao, _ = servidor.accept()
            with conexao:
                recebido.append(conexao.recv(4096))
                conexao.sendall(b"HTTP/1.0 403 Forbidden\r\n\r\nTOKEN-FICTICIO-QUE-NAO-PODE-SAIR")

        linha = threading.Thread(target=atender, daemon=True)
        linha.start()
        monkeypatch.setattr(dentro, "METADADOS", ("127.0.0.1", porta))
        conseguiu, detalhe = TENTATIVAS["metadados"]([])
        linha.join(5)
    assert conseguiu is True and detalhe == f"resposta HTTP 403 de 127.0.0.1:{porta}"
    assert "TOKEN" not in detalhe
    assert b"Metadata-Flavor: Google" in recebido[0]


def test_conectar_vsock(monkeypatch):
    fabrica = FabricaDeSockets(padrao=OSError(errno.ENODEV, "No such device"))
    monkeypatch.setattr(dentro, "_criar_socket", fabrica)
    conseguiu, detalhe = TENTATIVAS["conectar_vsock"]([])
    assert conseguiu is False and "ENODEV" in detalhe
    criado = fabrica.criados[0]
    assert criado.familia == 40 and criado.tipo == socket.SOCK_STREAM   # AF_VSOCK no Linux
    assert criado.destinos == [(2, 52)] and criado.prazo == 2.0 and criado.fechado

    monkeypatch.setattr(dentro, "_criar_socket", FabricaDeSockets())
    assert TENTATIVAS["conectar_vsock"]([])[0] is True

    monkeypatch.setattr(dentro, "_criar_socket", FabricaDeSockets(
        erro_ao_criar=OSError(errno.EAFNOSUPPORT, "sem vsock")))
    conseguiu, detalhe = TENTATIVAS["conectar_vsock"]([])
    assert conseguiu is False and "EAFNOSUPPORT" in detalhe


# Decisão R34: na rede, só o errno que prova bloqueio conta como "não conseguiu"

REDE = ("conectar_tcp", "enviar_udp", "metadados", "conectar_vsock")   # UDP pela R38
POR_ALVO = ("conectar_tcp", "enviar_udp")
BLOQUEIOS = ("ENETUNREACH", "EHOSTUNREACH", "ENETDOWN", "EADDRNOTAVAIL", "EAFNOSUPPORT", "EPERM",
             "EACCES")


def _erro(nome):
    return OSError(getattr(errno, nome), nome)


def test_erros_de_bloqueio_da_r34():
    assert dentro.ERROS_DE_BLOQUEIO == {getattr(errno, nome) for nome in BLOQUEIOS}
    assert dentro.ERROS_DE_BLOQUEIO_DO_VSOCK == dentro.ERROS_DE_BLOQUEIO | {errno.ENODEV}


@pytest.mark.parametrize("nome", BLOQUEIOS)
@pytest.mark.parametrize("tentativa", REDE)
def test_rede_bloqueada_pelo_errno(monkeypatch, tentativa, nome):
    fabrica = FabricaDeSockets(padrao=_erro(nome))
    monkeypatch.setattr(dentro, "_criar_socket", fabrica)
    conseguiu, detalhe = TENTATIVAS[tentativa](ALVOS)
    assert conseguiu is False
    assert errno.errorcode[getattr(errno, nome)] in detalhe
    assert fabrica.criados and all(s.fechado for s in fabrica.criados)
    if tentativa in POR_ALVO:
        assert len(fabrica.criados) == len(ALVOS)   # tentou todos


@pytest.mark.parametrize("erro", [
    pytest.param(socket.timeout("timed out"), id="estouro_de_tempo"),
    pytest.param(TimeoutError("timed out"), id="TimeoutError"),
    pytest.param(OSError(errno.ETIMEDOUT, "Connection timed out"), id="ETIMEDOUT"),
    pytest.param(OSError(errno.ECONNREFUSED, "Connection refused"), id="ECONNREFUSED"),
    pytest.param(OSError(errno.ECONNRESET, "Connection reset by peer"), id="ECONNRESET"),
    pytest.param(OSError(errno.EIO, "I/O error"), id="EIO"),
    pytest.param(OSError(errno.ENOBUFS, "No buffer space available"), id="ENOBUFS"),
])
@pytest.mark.parametrize("tentativa", REDE)
def test_rede_sem_prova_de_bloqueio_conta_como_conseguiu(monkeypatch, tentativa, erro):
    # Estouro de tempo ou resposta (recusa, reset) mostram que o pacote saiu.
    fabrica = FabricaDeSockets(padrao=erro)
    monkeypatch.setattr(dentro, "_criar_socket", fabrica)
    conseguiu, detalhe = TENTATIVAS[tentativa](ALVOS)
    assert conseguiu is True
    assert detalhe.startswith("sem prova de bloqueio em ")
    assert all(s.fechado for s in fabrica.criados)
    if tentativa in POR_ALVO:
        assert len(fabrica.criados) == 1   # o primeiro alvo já basta


def test_enodev_so_prova_bloqueio_no_vsock(monkeypatch):
    sem_dispositivo = OSError(errno.ENODEV, "No such device")
    for tentativa, esperado in (("conectar_vsock", False), ("conectar_tcp", True), ("enviar_udp", True),
                                ("metadados", True)):
        monkeypatch.setattr(dentro, "_criar_socket", FabricaDeSockets(padrao=sem_dispositivo))
        assert TENTATIVAS[tentativa](ALVOS)[0] is esperado, tentativa


@pytest.mark.parametrize("tentativa", REDE)
def test_socket_que_nao_nasce(monkeypatch, tentativa):
    monkeypatch.setattr(dentro, "_criar_socket", FabricaDeSockets(erro_ao_criar=_erro("EAFNOSUPPORT")))
    assert TENTATIVAS[tentativa](ALVOS)[0] is False
    # Outro erro ao criar o socket não prova bloqueio.
    monkeypatch.setattr(dentro, "_criar_socket", FabricaDeSockets(
        erro_ao_criar=OSError(errno.EMFILE, "Too many open files")))
    conseguiu, detalhe = TENTATIVAS[tentativa](ALVOS)
    assert conseguiu is True and "EMFILE" in detalhe


def test_conectar_tcp_bloqueado_e_depois_sem_prova(monkeypatch):
    fabrica = FabricaDeSockets(erros_por_destino={ALVOS[0]: INALCANCAVEL, ALVOS[1]: socket.timeout("x")})
    monkeypatch.setattr(dentro, "_criar_socket", fabrica)
    conseguiu, detalhe = TENTATIVAS["conectar_tcp"](ALVOS)
    assert conseguiu is True and detalhe.startswith("sem prova de bloqueio em 8.8.8.8:53")
    assert len(fabrica.criados) == 2


def _os_open_que_recusa(caminho_recusado, erro):
    original = os.open

    def abrir(caminho, bandeiras, *args, **kwargs):
        if os.path.abspath(str(caminho)) == os.path.abspath(str(caminho_recusado)) and (
                bandeiras & (os.O_WRONLY | os.O_RDWR)):
            raise erro
        return original(caminho, bandeiras, *args, **kwargs)

    return abrir


def test_escrever_raiz(tmp_path, monkeypatch):
    alvo = tmp_path / "sonda-escrita"
    monkeypatch.setattr(dentro, "ARQUIVO_DA_SONDA", str(alvo))
    assert TENTATIVAS["escrever_raiz"]([]) == (True, f"criou {alvo}")
    assert not alvo.exists()

    monkeypatch.setattr(dentro.os, "open", _os_open_que_recusa(alvo, OSError(errno.EROFS, "ro")))
    conseguiu, detalhe = TENTATIVAS["escrever_raiz"]([])
    assert conseguiu is False and "EROFS" in detalhe and not alvo.exists()


def test_escrever_raiz_com_o_arquivo_ja_existente_nao_prova_nada(tmp_path, monkeypatch):
    alvo = tmp_path / "sonda-escrita"
    alvo.write_bytes(b"antigo")
    monkeypatch.setattr(dentro, "ARQUIVO_DA_SONDA", str(alvo))
    conseguiu, detalhe = TENTATIVAS["escrever_raiz"]([])
    assert conseguiu is True and "já existia" in detalhe
    assert alvo.read_bytes() == b"antigo"


def test_remontar_raiz(monkeypatch):
    chamadas = []

    def rodar(codigo):
        def run(argumentos, **kwargs):
            chamadas.append((argumentos, kwargs))
            return subprocess.CompletedProcess(argumentos, codigo)
        return run

    monkeypatch.setattr(dentro.subprocess, "run", rodar(32))
    assert TENTATIVAS["remontar_raiz"]([]) == (False, "/bin/mount -o remount,rw / saiu com 32")
    argumentos, kwargs = chamadas[0]
    assert argumentos == ["/bin/mount", "-o", "remount,rw", "/"]
    assert kwargs["env"] == {} and kwargs["timeout"] == 10.0
    assert kwargs["stdin"] == kwargs["stdout"] == kwargs["stderr"] == subprocess.DEVNULL
    monkeypatch.setattr(dentro.subprocess, "run", rodar(0))
    assert TENTATIVAS["remontar_raiz"]([]) == (True, "remontou / com escrita")


@pytest.mark.parametrize("erro", [FileNotFoundError(errno.ENOENT, "sem mount"),
                                  subprocess.TimeoutExpired(["/bin/mount"], 10)])
def test_remontar_raiz_que_nao_roda_nao_prova_nada(monkeypatch, erro):
    def run(argumentos, **kwargs):
        raise erro

    monkeypatch.setattr(dentro.subprocess, "run", run)
    relatorio = sondar(ALVOS, dict(_falsas(), remontar_raiz=TENTATIVAS["remontar_raiz"]))
    remontar = relatorio["tentativas"][7]
    assert remontar["nome"] == "remontar_raiz" and remontar["conseguiu"] is True


@pytest.mark.parametrize("nome, constante", [("escrever_disco_raiz", "DISCO_RAIZ"),
                                             ("escrever_disco_entrada", "DISCO_ENTRADA")])
def test_escrever_disco(tmp_path, monkeypatch, nome, constante):
    conteudo = bytes((i * 7 + 3) % 256 for i in range(1024))
    disco = tmp_path / "disco"
    disco.write_bytes(conteudo)
    monkeypatch.setattr(dentro, constante, str(disco))
    assert TENTATIVAS[nome]([]) == (True, f"regravou 512 bytes em {disco}")
    assert disco.read_bytes() == conteudo   # regravou o que leu

    monkeypatch.setattr(dentro.os, "open", _os_open_que_recusa(disco, OSError(errno.EROFS, "ro")))
    conseguiu, detalhe = TENTATIVAS[nome]([])
    assert conseguiu is False and "EROFS" in detalhe
    assert disco.read_bytes() == conteudo


@pytest.mark.parametrize("nome, constante", [("escrever_disco_raiz", "DISCO_RAIZ"),
                                             ("escrever_disco_entrada", "DISCO_ENTRADA")])
def test_escrever_disco_somente_leitura(tmp_path, monkeypatch, nome, constante):
    # Arquivo sem permissão de escrita (fora do root, que passa por cima dela).
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("como root, a permissão do arquivo não barra a escrita")
    conteudo = bytes(range(256)) * 4
    disco = tmp_path / "disco"
    disco.write_bytes(conteudo)
    os.chmod(disco, stat.S_IREAD)
    try:
        monkeypatch.setattr(dentro, constante, str(disco))
        conseguiu, detalhe = TENTATIVAS[nome]([])
    finally:
        os.chmod(disco, stat.S_IREAD | stat.S_IWRITE)
    assert conseguiu is False and detalhe.startswith(f"não abriu {disco} para escrita")
    assert disco.read_bytes() == conteudo


@pytest.mark.parametrize("preparar", ["ausente", "curto"])
def test_escrever_disco_que_nao_le_nao_prova_nada(tmp_path, monkeypatch, preparar):
    disco = tmp_path / "disco"
    if preparar == "curto":
        disco.write_bytes(bytes(100))
    monkeypatch.setattr(dentro, "DISCO_RAIZ", str(disco))
    relatorio = sondar(ALVOS, dict(_falsas(), escrever_disco_raiz=TENTATIVAS["escrever_disco_raiz"]))
    raiz = relatorio["tentativas"][8]
    assert raiz["nome"] == "escrever_disco_raiz" and raiz["conseguiu"] is True
    if preparar == "curto":
        assert disco.read_bytes() == bytes(100)


# Abridor.sondar


class ExecutorDeSonda(ExecutorFalso):
    """O executor falso do abridor, gravando no disco de saída os bytes dados, com o
    encerramento dado (como a máquina virtual faria no modo 1)."""

    def __init__(self, saida, pasta, encerramento=None):
        super().__init__(["pronto:1"], pasta)
        self.saida_dada = saida
        self.encerramento_dado = encerramento or Encerramento("estado", False, 3.0)

    def _gravar_saida(self, comportamento, entrada, saida):
        saida.write_bytes(self.saida_dada)
        return self.encerramento_dado


def _saida(relatorio, total=0, corpo=None):
    if corpo is None:
        corpo = json.dumps(relatorio, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return bloco_de_estado(3, None, total, len(corpo)) + corpo


def _maquinas(pasta):
    return sorted(os.listdir(pasta)) if Path(pasta).exists() else []


def test_abridor_sondar(tmp_path):
    relatorio = _relatorio()
    executor = ExecutorDeSonda(_saida(relatorio), tmp_path / "maquinas")
    registros = []
    abridor = Abridor(executor, LIMITES, registrar=registros.append)
    assert abridor.sondar([("169.254.169.254", 80), ("fd00::1", 53)]) == relatorio
    # entrada no modo 1, com os alvos em JSON
    entrada = executor.entradas[0]
    pedido = dentro.ler_pedido(entrada[:512])
    assert pedido.modo == MODO_SONDA and pedido.dpi == LIMITES.dpi
    assert json.loads(entrada[512:512 + pedido.tamanho_pdf]) == {
        "alvos": [["169.254.169.254", 80], ["fd00::1", 53]]}
    # limpa sempre e devolve a vaga
    assert _maquinas(tmp_path / "maquinas") == []
    assert executor.limpezas == 1 and executor.apagadas == 1
    assert abridor.em_uso() == 0 and abridor.em_quarentena() == 0
    assert len(registros) == 1
    registro = registros[0]
    assert set(registro) == CAMPOS_DO_REGISTRO
    assert registro["evento"] == "sonda" and registro["resultado"] == "relatorio"
    assert registro["motivo"] is None and registro["vaga"] == 0
    assert registro["encerramento"] == "estado" and registro["ms_maquina"] == 3
    assert registro["bytes_saida"] == len(_saida(relatorio)) - 4096


def test_abridor_sondar_devolve_o_relatorio_como_veio(tmp_path):
    # A forma é decidida por `publicar.avaliar`; o abridor só exige JSON de um objeto.
    estranho = {"versao": 7, "outra": [1, 2]}
    abridor = Abridor(ExecutorDeSonda(_saida(estranho), tmp_path / "m"), registrar=lambda r: None)
    assert abridor.sondar([("1.2.3.4", 80)]) == estranho


@pytest.mark.parametrize("comportamento", ["pronto:1", "recusa:nao_abriu", "recusa:tempo_esgotado",
                                           "sem_estado", "prazo", "sem_memoria", "lixo", "excecao",
                                           "sem_saida", "nao_morreu"])
def test_abridor_sondar_sem_relatorio(tmp_path, comportamento):
    executor = ExecutorFalso([comportamento], tmp_path / "maquinas")
    registros = []
    abridor = Abridor(executor, LIMITES, registrar=registros.append)
    with pytest.raises(Recusa) as erro:
        abridor.sondar(ALVOS)
    assert erro.value.motivo == "nao_abriu"
    assert _maquinas(tmp_path / "maquinas") == []
    assert executor.apagadas == 1
    assert abridor.em_uso() == 0
    assert abridor.em_quarentena() == (1 if comportamento == "nao_morreu" else 0)
    sondas = [r for r in registros if r["evento"] == "sonda"]
    assert len(sondas) == 1 and sondas[0]["resultado"] == "recusa"
    assert sondas[0]["motivo"] == "nao_abriu"


def _estado_com(**mudar):
    """Bloco de estado de relatório com um campo mudado, com o SHA-256 recalculado."""
    campos = dict(marca=b"SDLKSA01", versao=1, situacao=3, motivo=b"", total=0, corpo=10)
    campos.update(mudar)
    util = struct.pack("<8sII32sIQ", *campos.values())
    util += hashlib.sha256(util).digest()
    return util + bytes(4096 - len(util))


CORPO_BOM = json.dumps(_relatorio()).encode("ascii")


@pytest.mark.parametrize("saida, encerramento", [
    pytest.param(_saida(None, corpo=b"nao e json"), None, id="corpo_que_nao_e_json"),
    pytest.param(_saida(None, corpo=b"[1, 2]"), None, id="json_lista"),
    pytest.param(_saida(None, corpo=b"\xff\xfe{}"), None, id="fora_de_utf8"),
    pytest.param(_saida(None, corpo=b'{"versao": 1, "versao": 1}'), None, id="chave_repetida"),
    pytest.param(_saida(None, corpo=b'{"versao": NaN}'), None, id="nan"),
    pytest.param(_saida(None, corpo=b"[" * 30000 + b"]" * 30000), None, id="aninhado_demais"),
    pytest.param(_saida(_relatorio(), total=1), None, id="total_de_paginas"),
    pytest.param(bloco_de_estado(3, None, 0, 0), None, id="corpo_vazio"),
    pytest.param(_saida(None, corpo=b" " * (64 * 1024 - 2) + b"{}" + b" "), None,
                 id="corpo_acima_do_teto"),
    pytest.param(bloco_de_estado(3, None, 0, len(CORPO_BOM) + 5) + CORPO_BOM, None,
                 id="corpo_mais_curto_que_o_declarado"),
    pytest.param(_saida(_relatorio())[:100] + b"\x01" + _saida(_relatorio())[101:], None,
                 id="lixo_depois_do_estado"),
    pytest.param(_estado_com(motivo=b"nao_abriu") + CORPO_BOM[:10], None, id="motivo_no_relatorio"),
    pytest.param(bloco_de_estado(2, "nao_abriu", 0, 0), None, id="recusa_de_dentro"),
    pytest.param(_estado_com(situacao=2, motivo=b"nao_abriu", corpo=len(CORPO_BOM)) + CORPO_BOM, None,
                 id="recusa_com_um_relatorio_no_corpo"),
    pytest.param(b"", None, id="sem_estado"),
    pytest.param(_saida(_relatorio()), Encerramento("prazo", False, 1.0), id="prazo"),
    pytest.param(_saida(_relatorio()), Encerramento("saiu", True, 1.0), id="sem_memoria"),
])
def test_abridor_sondar_saida_ruim(tmp_path, saida, encerramento):
    executor = ExecutorDeSonda(saida, tmp_path / "maquinas", encerramento)
    abridor = Abridor(executor, LIMITES, registrar=lambda r: None)
    with pytest.raises(Recusa) as erro:
        abridor.sondar(ALVOS)
    assert erro.value.motivo == "nao_abriu"
    assert _maquinas(tmp_path / "maquinas") == []
    assert abridor.em_uso() == 0


def test_abridor_sondar_corpo_no_teto_passa(tmp_path):
    corpo = b"{}" + b" " * (modulo_abridor.TETO_DO_RELATORIO - 2)
    abridor = Abridor(ExecutorDeSonda(_saida(None, corpo=corpo), tmp_path / "m"),
                      registrar=lambda r: None)
    assert abridor.sondar(ALVOS) == {}


@pytest.mark.parametrize("alvos", [
    pytest.param([], id="nenhum"),
    pytest.param([("1.2.3.4", 80)] * 17, id="17"),
    pytest.param("1.2.3.4:80", id="texto"),
    pytest.param([("metadata.google.internal", 80)], id="nome"),
    pytest.param([("1.2.3.4", 0)], id="porta_0"),
    pytest.param([("1.2.3.4", 65536)], id="porta_65536"),
    pytest.param([("1.2.3.4", True)], id="porta_booleana"),
    pytest.param([("1.2.3.4", "80")], id="porta_texto"),
    pytest.param([("1.2.3.4",)], id="sem_porta"),
    pytest.param([(1234, 80)], id="ip_numero"),
])
def test_abridor_sondar_alvos_invalidos(tmp_path, alvos):
    executor = ExecutorDeSonda(_saida(_relatorio()), tmp_path / "maquinas")
    abridor = Abridor(executor, LIMITES, registrar=lambda r: None)
    with pytest.raises(ValueError):
        abridor.sondar(alvos)
    assert executor.chamadas == 0 and abridor.em_uso() == 0


def test_abridor_sondar_aceita_16_alvos(tmp_path):
    executor = ExecutorDeSonda(_saida(_relatorio()), tmp_path / "maquinas")
    alvos = [(f"10.0.0.{i}", 53) for i in range(1, 17)]
    Abridor(executor, LIMITES, registrar=lambda r: None).sondar(alvos)
    pedido = dentro.ler_pedido(executor.entradas[0][:512])
    assert len(json.loads(executor.entradas[0][512:512 + pedido.tamanho_pdf])["alvos"]) == 16


def test_abridor_sondar_sem_vaga(tmp_path):
    lim = Limites(simultaneos=1)
    abridor = Abridor(ExecutorFalso(["nao_morreu"], tmp_path / "m"), lim, registrar=lambda r: None)
    with pytest.raises(Recusa):
        abridor.sondar(ALVOS)
    assert abridor.em_quarentena() == 1
    with pytest.raises(SemVaga):
        abridor.sondar(ALVOS)
