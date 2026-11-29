"""Testes do formato "pontos crus v1" (ia/comum/pontos.py).

Só dado fictício: os corpos são bytes gerados aqui, sem imagem de verdade.
"""
from __future__ import annotations

import ast
import io
import pickle
import struct
import sys
import tracemalloc
from pathlib import Path

import pytest

from ia.comum.pontos import (
    DPI_MAXIMO,
    DPI_MINIMO,
    LADO_MAXIMO,
    MAGICA,
    MOTIVOS,
    PAGINAS_MAXIMAS,
    PONTOS_MAXIMOS,
    TAMANHO_CABECALHO,
    Cabecalho,
    FormatoInvalido,
    ler_cabecalho,
    ler_quadros,
    montar_cabecalho,
    tamanho_do_corpo,
)

ARQUIVO_PONTOS = Path(__file__).resolve().parents[1] / "pontos.py"
FORMATO = "<8sIIBBHIII"

MOTIVOS_DA_TAREFA = {
    "assinatura", "canais", "bits", "reservado", "lado", "pontos", "total",
    "pagina", "dpi", "truncado", "sobra", "sequencia", "vazio", "faltam_paginas",
}


def cab_bytes(**troca) -> bytes:
    """Monta 32 bytes com o struct do formato, valores padrão válidos, trocando campos."""
    campos = {
        "magica": b"SDLKPX01", "largura": 1242, "altura": 1757, "canais": 3,
        "bits": 8, "reservado18": 0, "pagina": 1, "total": 3, "dpi": 200,
    }
    desconhecidos = set(troca) - set(campos)
    assert not desconhecidos, desconhecidos
    campos.update(troca)
    return struct.pack(
        FORMATO, campos["magica"], campos["largura"], campos["altura"],
        campos["canais"], campos["bits"], campos["reservado18"],
        campos["pagina"], campos["total"], campos["dpi"],
    )


def quadro(largura: int, altura: int, pagina: int, total: int, dpi: int = 200) -> bytes:
    """Um quadro inteiro (cabeçalho mais corpo). O corpo repete o número da página."""
    corpo = bytes([pagina % 256]) * (largura * altura * 3)
    return struct.pack(FORMATO, b"SDLKPX01", largura, altura, 3, 8, 0, pagina, total, dpi) + corpo


class FluxoPingado:
    """Fluxo cujo read devolve no máximo `passo` bytes por vez."""

    def __init__(self, dados: bytes, passo: int = 7) -> None:
        self._interno = io.BytesIO(dados)
        self._passo = passo

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            n = self._passo
        return self._interno.read(min(n, self._passo))


class FluxoQueDevolveDemais:
    """Fluxo fora do contrato de io: a partir do byte `a_partir_de`, cada read devolve um byte a mais."""

    def __init__(self, dados: bytes, a_partir_de: int) -> None:
        self._dados = dados
        self._posicao = 0
        self._a_partir_de = a_partir_de

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            n = len(self._dados) - self._posicao
        if self._posicao >= self._a_partir_de:
            n += 1
        saida = self._dados[self._posicao:self._posicao + n]
        self._posicao += len(saida)
        return saida


class FluxoContador:
    """Entrega `dados` e depois zeros para sempre (nunca chega ao fim); conta os bytes lidos."""

    def __init__(self, dados: bytes) -> None:
        self._dados = dados
        self.lidos = 0
        self.pedidos: list[int] = []

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            raise AssertionError("ler_quadros nunca deve pedir o fluxo inteiro")
        self.pedidos.append(n)
        saida = self._dados[self.lidos:self.lidos + n]
        saida += bytes(n - len(saida))
        self.lidos += n
        return saida


class FluxoSintetico:
    """Documento grande gerado sob demanda, sem nunca existir inteiro na memória."""

    def __init__(self, largura: int, altura: int, total: int, pedaco: int) -> None:
        self._largura = largura
        self._altura = altura
        self._total = total
        self._pedaco = pedaco
        self._pagina = 0
        self._cabecalho = b""
        self._corpo_restante = 0

    def _proxima_pagina(self) -> bool:
        if self._pagina >= self._total:
            return False
        self._pagina += 1
        self._cabecalho = struct.pack(
            FORMATO, b"SDLKPX01", self._largura, self._altura, 3, 8, 0,
            self._pagina, self._total, 200,
        )
        self._corpo_restante = self._largura * self._altura * 3
        return True

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            n = self._pedaco
        if not self._cabecalho and self._corpo_restante == 0:
            if not self._proxima_pagina():
                return b""
        if self._cabecalho:
            saida, self._cabecalho = self._cabecalho[:n], self._cabecalho[n:]
            return saida
        k = min(n, self._pedaco, self._corpo_restante)
        self._corpo_restante -= k
        return bytes(k)


# Cabeçalho


def test_constantes():
    assert TAMANHO_CABECALHO == 32 == struct.calcsize(FORMATO)
    assert MAGICA == b"SDLKPX01"
    assert (LADO_MAXIMO, PONTOS_MAXIMOS, PAGINAS_MAXIMAS) == (5000, 16_000_000, 100)
    assert (DPI_MINIMO, DPI_MAXIMO) == (50, 600)


def test_ida_e_volta():
    cab = ler_cabecalho(montar_cabecalho(1242, 1757, 2, 3, 200))
    assert cab == Cabecalho(1242, 1757, 2, 3, 200)
    assert tamanho_do_corpo(cab) == 1242 * 1757 * 3


def test_disposicao_dos_bytes():
    b = montar_cabecalho(1, 2, 1, 1, 150)
    assert len(b) == 32 and b[:8] == b"SDLKPX01"
    assert b[8:12] == (1).to_bytes(4, "little") and b[12:16] == (2).to_bytes(4, "little")
    assert (b[16], b[17], b[18:20]) == (3, 8, b"\0\0")
    assert b[28:32] == (150).to_bytes(4, "little")
    assert b == struct.pack("<8sIIBBHIII", b"SDLKPX01", 1, 2, 3, 8, 0, 1, 1, 150)


def test_cabecalho_tem_os_campos_com_nome():
    cab = Cabecalho(largura=10, altura=20, pagina=1, total_paginas=2, dpi=300)
    assert Cabecalho._fields == ("largura", "altura", "pagina", "total_paginas", "dpi")
    assert (cab.largura, cab.altura, cab.pagina, cab.total_paginas, cab.dpi) == (10, 20, 1, 2, 300)


def test_montar_so_aceita_os_cinco_inteiros():
    # Uma única forma de chamada: quem tem um Cabecalho desempacota com montar_cabecalho(*cab).
    cab = Cabecalho(1654, 2339, 1, 3, 200)
    with pytest.raises(TypeError):
        montar_cabecalho(cab)
    h = cab_bytes(largura=1654, altura=2339, pagina=1, total=3)
    assert montar_cabecalho(*cab) == h
    assert montar_cabecalho(*ler_cabecalho(h)) == h


def test_montar_com_argumentos_incompletos_e_erro_de_uso():
    with pytest.raises(TypeError):
        montar_cabecalho(1, 2)
    with pytest.raises(TypeError):
        montar_cabecalho(Cabecalho(1, 1, 1, 1, 200), 1)
    with pytest.raises(TypeError):
        montar_cabecalho(1.0, 1, 1, 1, 200)


def test_ler_cabecalho_usa_os_32_primeiros_bytes():
    h = cab_bytes()
    assert ler_cabecalho(h + b"qualquer coisa depois") == ler_cabecalho(h)
    assert ler_cabecalho(bytearray(h)) == ler_cabecalho(memoryview(h)) == ler_cabecalho(h)


def test_so_biblioteca_padrao():
    arvore = ast.parse(ARQUIVO_PONTOS.read_text(encoding="utf-8"))
    importados = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            importados += [a.name.split(".")[0] for a in no.names]
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0, "pontos.py não pode ter import relativo"
            importados.append(no.module.split(".")[0])
    assert importados, "nenhum import encontrado: o teste não está olhando o arquivo certo"
    fora = sorted(m for m in importados if m not in sys.stdlib_module_names)
    assert fora == []


def test_sintaxe_de_python_310():
    for arquivo in sorted(ARQUIVO_PONTOS.parent.rglob("*.py")):
        ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo), feature_version=(3, 10))


@pytest.mark.parametrize("troca,motivo", [
    ({"magica": b"%PDF-1.7"}, "assinatura"), ({"canais": 4}, "canais"), ({"bits": 16}, "bits"),
    ({"reservado18": 1}, "reservado"), ({"largura": 0}, "lado"), ({"largura": 5001}, "lado"),
    ({"altura": 5001}, "lado"), ({"largura": 5000, "altura": 3201}, "pontos"),
    ({"total": 0}, "total"), ({"total": 101}, "total"), ({"pagina": 0}, "pagina"),
    ({"pagina": 3, "total": 2}, "pagina"), ({"dpi": 49}, "dpi"), ({"dpi": 601}, "dpi")])
def test_cabecalho_recusado(troca, motivo):
    with pytest.raises(FormatoInvalido) as e:
        ler_cabecalho(cab_bytes(**troca))
    assert e.value.motivo == motivo


@pytest.mark.parametrize("troca,motivo", [
    ({"magica": b"SDLKPX02"}, "assinatura"), ({"magica": b"\0" * 8}, "assinatura"),
    ({"canais": 1}, "canais"), ({"canais": 0}, "canais"), ({"bits": 0}, "bits"),
    ({"reservado18": 256}, "reservado"), ({"reservado18": 0xFFFF}, "reservado"),
    ({"altura": 0}, "lado"), ({"largura": 0xFFFFFFFF}, "lado"),
    ({"total": 0xFFFFFFFF}, "total"), ({"pagina": 0xFFFFFFFF}, "pagina"),
    ({"dpi": 0}, "dpi"), ({"dpi": 0xFFFFFFFF}, "dpi")])
def test_cabecalho_recusado_nas_bordas(troca, motivo):
    with pytest.raises(FormatoInvalido) as e:
        ler_cabecalho(cab_bytes(**troca))
    assert e.value.motivo == motivo


@pytest.mark.parametrize("troca", [
    {"largura": 1, "altura": 1}, {"largura": 1, "altura": 5000}, {"largura": 5000, "altura": 1},
    {"largura": 5000, "altura": 3200}, {"largura": 4000, "altura": 4000},
    {"pagina": 100, "total": 100}, {"pagina": 1, "total": 1},
    {"dpi": 50}, {"dpi": 600}])
def test_bordas_aceitas(troca):
    cab = ler_cabecalho(cab_bytes(**troca))
    assert montar_cabecalho(*cab) == cab_bytes(**troca)


def test_cabecalho_curto():
    with pytest.raises(FormatoInvalido) as e:
        ler_cabecalho(b"SDLKPX01")
    assert e.value.motivo == "truncado"
    for dados in (b"", cab_bytes()[:31]):
        with pytest.raises(FormatoInvalido) as e:
            ler_cabecalho(dados)
        assert e.value.motivo == "truncado"


def test_montar_recusa_tetos():
    with pytest.raises(FormatoInvalido) as e:
        montar_cabecalho(5001, 1, 1, 1, 150)
    assert e.value.motivo == "lado"


@pytest.mark.parametrize("args,motivo", [
    ((0, 1, 1, 1, 150), "lado"), ((-1, 1, 1, 1, 150), "lado"), ((1, 2**40, 1, 1, 150), "lado"),
    ((5000, 3201, 1, 1, 150), "pontos"), ((1, 1, 1, 0, 150), "total"), ((1, 1, 1, 101, 150), "total"),
    ((1, 1, 2, 1, 150), "pagina"), ((1, 1, -1, 1, 150), "pagina"), ((1, 1, 1, 1, 49), "dpi"),
    ((1, 1, 1, 1, 2**40), "dpi")])
def test_montar_recusa_com_formato_invalido(args, motivo):
    with pytest.raises(FormatoInvalido) as e:
        montar_cabecalho(*args)
    assert e.value.motivo == motivo


def test_tamanho_do_corpo_recusa_cabecalho_fora_do_formato():
    assert tamanho_do_corpo(Cabecalho(5000, 3200, 1, 1, 200)) == 48_000_000
    with pytest.raises(FormatoInvalido) as e:
        tamanho_do_corpo(Cabecalho(100_000, 100_000, 1, 1, 200))
    assert e.value.motivo == "lado"


def test_formato_invalido_e_value_error_e_guarda_o_motivo():
    e = FormatoInvalido("lado", "largura 5001")
    assert isinstance(e, ValueError)
    assert e.motivo == "lado" and "lado" in str(e)
    copia = pickle.loads(pickle.dumps(e))
    assert type(copia) is FormatoInvalido and copia.motivo == "lado"


# Quadros


def test_ler_quadros_documento_de_tres_paginas():
    dados = quadro(2, 2, 1, 3) + quadro(2, 2, 2, 3) + quadro(2, 2, 3, 3)
    pares = list(ler_quadros(io.BytesIO(dados)))
    assert [cab for cab, _ in pares] == [Cabecalho(2, 2, p, 3, 200) for p in (1, 2, 3)]
    assert [corpo for _, corpo in pares] == [bytes([p]) * 12 for p in (1, 2, 3)]
    assert all(type(corpo) is bytes for _, corpo in pares)


def _caso(caso: str) -> bytes:
    if caso == "corpo_curto":
        return quadro(2, 2, 1, 1)[:-1]
    if caso == "byte_a_mais_no_fim":
        return quadro(2, 2, 1, 1) + b"\0"
    if caso == "paginas_1_e_3":
        return quadro(2, 2, 1, 3) + quadro(2, 2, 3, 3)
    if caso == "total_muda":
        return quadro(2, 2, 1, 3) + quadro(2, 2, 2, 2)
    if caso == "comeca_na_2":
        return quadro(2, 2, 2, 3) + quadro(2, 2, 3, 3)
    if caso == "fluxo_vazio":
        return b""
    if caso == "para_na_2_de_3":
        return quadro(2, 2, 1, 3) + quadro(2, 2, 2, 3)
    # Casos a mais, além dos da tarefa.
    if caso == "so_parte_do_primeiro_cabecalho":
        return b"SDLK"
    if caso == "cabecalho_cortado_na_2":
        return quadro(2, 2, 1, 2) + quadro(2, 2, 2, 2)[:10]
    if caso == "cabecalho_invalido_na_2":
        return quadro(2, 2, 1, 2) + cab_bytes(largura=2, altura=2, pagina=2, total=2, canais=4) + bytes(12)
    if caso == "pagina_repetida":
        return quadro(2, 2, 1, 2) + quadro(2, 2, 1, 2)
    if caso == "quadro_extra_depois_do_ultimo":
        return quadro(2, 2, 1, 1) + quadro(2, 2, 1, 1)
    if caso == "pdf_no_lugar":
        return b"%PDF-1.7\n" + bytes(64)
    raise AssertionError(caso)


CASOS_DA_TAREFA = [
    ("corpo_curto", "truncado"), ("byte_a_mais_no_fim", "sobra"), ("paginas_1_e_3", "sequencia"),
    ("total_muda", "sequencia"), ("comeca_na_2", "sequencia"), ("fluxo_vazio", "vazio"),
    ("para_na_2_de_3", "faltam_paginas")]

CASOS_A_MAIS = [
    ("so_parte_do_primeiro_cabecalho", "truncado"), ("cabecalho_cortado_na_2", "truncado"),
    ("cabecalho_invalido_na_2", "canais"), ("pagina_repetida", "sequencia"),
    ("quadro_extra_depois_do_ultimo", "sobra"), ("pdf_no_lugar", "assinatura")]


@pytest.mark.parametrize("caso,motivo", CASOS_DA_TAREFA)
def test_ler_quadros_recusa(caso, motivo):
    with pytest.raises(FormatoInvalido) as e:
        list(ler_quadros(io.BytesIO(_caso(caso))))
    assert e.value.motivo == motivo


@pytest.mark.parametrize("caso,motivo", CASOS_A_MAIS)
def test_ler_quadros_recusa_mais_casos(caso, motivo):
    with pytest.raises(FormatoInvalido) as e:
        list(ler_quadros(io.BytesIO(_caso(caso))))
    assert e.value.motivo == motivo


def test_todo_motivo_e_do_vocabulario_da_tarefa():
    assert MOTIVOS == MOTIVOS_DA_TAREFA
    vistos = {m for _, m in CASOS_DA_TAREFA + CASOS_A_MAIS}
    vistos |= {"assinatura", "canais", "bits", "reservado", "lado", "pontos", "total", "pagina", "dpi"}
    assert vistos == MOTIVOS_DA_TAREFA


@pytest.mark.parametrize("a_partir_de", [0, TAMANHO_CABECALHO], ids=["no_cabecalho", "no_corpo"])
def test_fluxo_que_devolve_mais_do_que_o_pedido(a_partir_de):
    dados = quadro(2, 2, 1, 2) + quadro(2, 2, 2, 2)
    with pytest.raises(FormatoInvalido) as e:
        list(ler_quadros(FluxoQueDevolveDemais(dados, a_partir_de)))
    assert e.value.motivo == "sobra"


def test_depois_do_ultimo_quadro_le_so_um_byte():
    dados = quadro(2, 2, 1, 2) + quadro(2, 2, 2, 2)
    fluxo = FluxoContador(dados)
    with pytest.raises(FormatoInvalido) as e:
        list(ler_quadros(fluxo))
    assert e.value.motivo == "sobra"
    assert fluxo.lidos == len(dados) + 1
    assert fluxo.pedidos[-1] == 1


@pytest.mark.parametrize("dados,lidos_esperados", [
    (quadro(2, 2, 2, 3), TAMANHO_CABECALHO),
    (quadro(2, 2, 1, 3) + quadro(2, 2, 3, 3), len(quadro(2, 2, 1, 3)) + TAMANHO_CABECALHO),
    (quadro(2, 2, 1, 3) + quadro(2, 2, 2, 2), len(quadro(2, 2, 1, 3)) + TAMANHO_CABECALHO),
], ids=["comeca_na_2", "paginas_1_e_3", "total_muda"])
def test_sequencia_errada_nao_le_o_corpo(dados, lidos_esperados):
    fluxo = FluxoContador(dados)
    with pytest.raises(FormatoInvalido) as e:
        list(ler_quadros(fluxo))
    assert e.value.motivo == "sequencia"
    assert fluxo.lidos == lidos_esperados


def test_leitura_em_pedacos():
    dados = quadro(3, 2, 1, 3) + quadro(3, 2, 2, 3) + quadro(3, 2, 3, 3)
    inteiro = list(ler_quadros(io.BytesIO(dados)))
    pingado = list(ler_quadros(FluxoPingado(dados, 7)))
    assert pingado == inteiro and len(pingado) == 3


@pytest.mark.parametrize("caso,motivo", CASOS_DA_TAREFA + CASOS_A_MAIS)
def test_leitura_em_pedacos_recusa_igual(caso, motivo):
    with pytest.raises(FormatoInvalido) as e:
        list(ler_quadros(FluxoPingado(_caso(caso), 7)))
    assert e.value.motivo == motivo


def test_fluxo_que_devolve_none_e_recusado():
    class FluxoNone:
        def read(self, n=-1):
            return None

    with pytest.raises(FormatoInvalido) as e:
        list(ler_quadros(FluxoNone()))
    assert e.value.motivo == "vazio"


def test_documento_grande_sem_carregar_tudo():
    # 100 páginas A4 a 200 pontos por polegada: 1654 x 2339 x 3 = 11.606.118 bytes cada,
    # cerca de 1,16 GB no total. O pico de memória tem de ficar na ordem de poucas páginas.
    largura, altura, total = 1654, 2339, 100
    por_pagina = largura * altura * 3
    fluxo = FluxoSintetico(largura, altura, total, pedaco=1 << 20)
    paginas = 0
    soma = 0
    tracemalloc.start()
    try:
        for cab, corpo in ler_quadros(fluxo):
            paginas += 1
            soma += len(corpo)
            assert cab.pagina == paginas and cab.total_paginas == total
        _, pico = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert paginas == total and soma == por_pagina * total
    assert pico < 4 * por_pagina, f"pico de {pico} bytes"
