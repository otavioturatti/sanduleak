"""Testes do programa de dentro (Tarefa 3), com o poppler falso.

Os testes com o pdfinfo e o pdftoppm de verdade ficam em `test_dentro_poppler.py`
(Tarefa 4). Aqui, os do `Poppler` de verdade usam programas falsos e só rodam em
Linux; no computador local aparecem pulados.
"""

import ast
import dataclasses
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from ia.caixa.dentro import dentro
from ia.caixa.dentro.dentro import (
    Pagina, Pedido, Poppler, RecusaDentro, Saida, abrir, bloco_de_estado,
    cabecalho_do_quadro, dimensoes, ler_caixas, ler_paginas, ler_pedido, planejar,
    principal)
from ia.caixa.hospedeiro.envelope import Estado, ler_estado, montar_entrada
from ia.caixa.limites import LIMITES
from ia.caixa.recusas import MOTIVOS
from ia.caixa.testes.marcas import requer_linux, requer_root
from ia.caixa.testes.poppler_falso import PopplerFalso, ppm, texto_caixas, texto_info

PASTA_DENTRO = Path(dentro.__file__).resolve().parent
PROGRAMA = PASTA_DENTRO / "dentro.py"
INIT = PASTA_DENTRO / "init"
PEDIDO = Pedido(0, 8, 200, 100, 5000, 16_000_000, 2_147_483_648)
PDF = "/trabalho/doc.pdf"
A4 = (595.0, 842.0, 0)


def _motivo(funcao, *argumentos):
    with pytest.raises(RecusaDentro) as erro:
        funcao(*argumentos)
    return erro.value.motivo


def _quadro(largura, altura, pagina, total, valor, dpi=200):
    return (cabecalho_do_quadro(largura, altura, pagina, total, dpi)
            + bytes([valor]) * (largura * altura * 3))


def _poppler(paginas, caixas=None, **outros):
    """Poppler falso com `pdfinfo` normal de `paginas` páginas A4."""
    if caixas is None:
        caixas = [A4] * paginas
    return PopplerFalso(info=Saida(0, texto_info(paginas), ""),
                        caixas=Saida(0, texto_caixas(caixas), ""), **outros)


def _nomes(poppler):
    return [chamada[0] for chamada in poppler.chamadas]


def _bloco(**mudar):
    """Bloco de entrada montado campo a campo (para valores que `montar_entrada` não aceita)."""
    campos = dict(marca=b"SDLKEN01", versao=1, modo=0, tamanho=8, dpi=200, paginas=100,
                  lado=5000, pontos=16_000_000, saida=2_147_483_648)
    campos.update(mudar)
    cabecalho = struct.pack("<8sIIQIIIIQ", *campos.values())
    return cabecalho + bytes(512 - len(cabecalho))


# Formatos

def test_cabecalho_do_quadro_bytes():
    le = lambda n: n.to_bytes(4, "little")  # noqa: E731
    assert cabecalho_do_quadro(2, 1, 1, 3, 200) == (b"SDLKPX01" + le(2) + le(1) + bytes([3, 8, 0, 0])
                                                   + le(1) + le(3) + le(200))


def test_bloco_de_estado_bate_com_envelope():
    assert ler_estado(bloco_de_estado(1, None, 3, 99), LIMITES) == Estado(1, None, 3, 99)
    assert ler_estado(bloco_de_estado(2, "paginas_demais", 0, 0), LIMITES).motivo == "paginas_demais"


def test_bloco_de_estado_ocupa_o_bloco_inteiro():
    bloco = bloco_de_estado(3, None, 0, 57)
    assert len(bloco) == 4096
    assert bloco[92:] == bytes(4096 - 92)
    assert ler_estado(bloco, LIMITES) == Estado(3, None, 0, 57)
    for motivo in MOTIVOS:
        assert ler_estado(bloco_de_estado(2, motivo, 0, 0), LIMITES) == Estado(2, motivo, 0, 0)


@pytest.mark.parametrize("situacao, motivo", [
    (0, None), (4, None), (1, "nao_abriu"), (3, "nao_abriu"), (2, None), (2, "inventado")])
def test_bloco_de_estado_impossivel_falha(situacao, motivo):
    with pytest.raises(ValueError):
        bloco_de_estado(situacao, motivo, 0, 0)


def test_motivos_iguais_aos_do_hospedeiro():
    assert dentro.MOTIVOS == MOTIVOS
    assert RecusaDentro("nao_abriu").motivo == "nao_abriu"
    with pytest.raises(ValueError):
        RecusaDentro("inventado")


def test_tetos_iguais_aos_limites():
    assert (dentro.PAGINAS_TETO, dentro.LADO_TETO, dentro.PONTOS_TETO,
            dentro.SAIDA_TETO, dentro.ENTRADA_TETO) == (
        LIMITES.paginas_max, LIMITES.lado_max, LIMITES.pontos_max_por_pagina,
        LIMITES.saida_max_bytes, LIMITES.entrada_max_bytes)
    assert dentro.DPI_MIN <= LIMITES.dpi <= dentro.DPI_MAX


# Pedido

def test_montar_entrada_bate_com_ler_pedido():
    assert ler_pedido(montar_entrada(b"%PDF-1.7", LIMITES)[:512]) == Pedido(
        0, 8, 200, 100, 5000, 16_000_000, 2_147_483_648)


def _entrada_com(**mudar):
    return montar_entrada(b"%PDF-1.7", dataclasses.replace(LIMITES, **mudar))[:512]


@pytest.mark.parametrize("bloco", [
    pytest.param(b"SDLKXX01" + montar_entrada(b"%PDF-1.7", LIMITES)[8:512], id="marca_errada"),
    pytest.param(_entrada_com(dpi=49), id="dpi_49"),
    pytest.param(_entrada_com(paginas_max=101), id="101_paginas"),
    pytest.param(_entrada_com(lado_max=5001), id="lado_5001"),
    pytest.param(_entrada_com(pontos_max_por_pagina=16_000_001), id="pontos_16000001"),
])
def test_ler_pedido_invalido(bloco):
    assert _motivo(ler_pedido, bloco) == "nao_abriu"


@pytest.mark.parametrize("bloco", [
    pytest.param(_bloco(versao=2), id="versao_2"),
    pytest.param(_bloco(modo=2), id="modo_2"),
    pytest.param(_bloco(tamanho=0), id="pdf_vazio"),
    pytest.param(_bloco(tamanho=50 * 1024 * 1024 + 1), id="pdf_acima_de_50_mib"),
    pytest.param(_bloco(dpi=601), id="dpi_601"),
    pytest.param(_bloco(paginas=0), id="zero_paginas"),
    pytest.param(_bloco(lado=0), id="lado_0"),
    pytest.param(_bloco(pontos=0), id="pontos_0"),
    pytest.param(_bloco(saida=0), id="saida_0"),
    pytest.param(_bloco(saida=2_147_483_649), id="saida_acima_de_2_gib"),
    pytest.param(_bloco()[:100] + b"\x01" + _bloco()[101:], id="reservado_nao_zero"),
    pytest.param(_bloco()[:511], id="bloco_curto"),
    pytest.param(_bloco() + b"\x00", id="bloco_longo"),
])
def test_ler_pedido_invalido_outros(bloco):
    assert _motivo(ler_pedido, bloco) == "nao_abriu"


def test_ler_pedido_aceita_os_extremos():
    assert ler_pedido(_bloco(dpi=50)).dpi == 50
    assert ler_pedido(_bloco(dpi=600)).dpi == 600
    assert ler_pedido(_bloco(tamanho=50 * 1024 * 1024)).tamanho_pdf == 50 * 1024 * 1024
    assert ler_pedido(_bloco(modo=1)).modo == 1


# Leitura do pdfinfo

def test_ler_paginas():
    assert ler_paginas("Pages:           3\n") == 3
    assert ler_paginas(texto_info(7)) == 7
    assert _motivo(ler_paginas, "Title:          sem paginas\n") == "nao_abriu"


@pytest.mark.parametrize("texto", [
    pytest.param("Title:          x\nPages: 1\n" + texto_info(3), id="linha_repetida_no_titulo"),
    pytest.param("Pages:          3x\n", id="lixo_depois"),
    pytest.param("Pages:          " + chr(0x0663) + "\n", id="digito_nao_ascii"),
    pytest.param("Pages:          3\r\n", id="retorno_de_carro"),
    pytest.param("Pages:          12345678901\n", id="numero_longo"),
])
def test_ler_paginas_recusa_texto_estranho(texto):
    assert _motivo(ler_paginas, texto) == "nao_abriu"


def test_ler_paginas_so_quebra_linha_em_barra_n():
    # Um título com U+0085 não cria uma linha nova para o programa de dentro.
    assert ler_paginas("Title:          a" + chr(0x85) + "Pages: 1\nPages:          3\n") == 3


def test_ler_caixas_com_rotacao_e_origem():
    texto = ("Page    1 size: 595 x 842 pts\nPage    1 rot:  90\n"
             "Page    1 MediaBox:   -10.00    20.00   585.00   862.00\n")
    assert ler_caixas(texto, 1) == [Pagina(595.0, 842.0, 90)]


def test_ler_caixas_varias_paginas():
    texto = texto_caixas([(595.0, 842.0, 0), (842.0, 595.0, 90), (612.0, 792.0, 180),
                          (100.5, 200.25, 270)], origem=(-3.0, 7.0))
    assert ler_caixas(texto, 4) == [Pagina(595.0, 842.0, 0), Pagina(842.0, 595.0, 90),
                                    Pagina(612.0, 792.0, 180), Pagina(100.5, 200.25, 270)]


def test_ler_caixas_caixa_invertida_usa_valor_absoluto():
    texto = "Page    1 rot:  0\nPage    1 MediaBox:   595.00   842.00     0.00     0.00\n"
    assert ler_caixas(texto, 1) == [Pagina(595.0, 842.0, 0)]


@pytest.mark.parametrize("texto, n", [
    pytest.param(texto_caixas([A4, A4]), 3, id="falta_pagina"),
    pytest.param(texto_caixas([A4, A4]), 1, id="pagina_a_mais"),
    pytest.param("Page    1 MediaBox:     0.00     0.00   595.00   842.00\n", 1, id="sem_rotacao"),
    pytest.param("Page    1 rot:  0\n", 1, id="sem_caixa"),
    pytest.param("Title: Page    1 MediaBox:     0.00     0.00    10.00    10.00\n", 1,
                 id="caixa_no_meio_da_linha"),
    pytest.param("Title:          x\nPage    1 MediaBox:     0.00     0.00    10.00    10.00\n"
                 + texto_caixas([A4]), 1, id="caixa_repetida_no_titulo"),
    pytest.param("Title:          x\nPage    1 rot:  0\n" + texto_caixas([A4]), 1,
                 id="rotacao_repetida_no_titulo"),
    pytest.param(texto_caixas([(595.0, 842.0, 45)]), 1, id="rotacao_45"),
    pytest.param(texto_caixas([(595.0, 842.0, 360)]), 1, id="rotacao_360"),
    pytest.param("Page    1 rot:  0\nPage    1 MediaBox:     0.00     0.00   "
                 + "9" * 400 + ".00   842.00\n", 1, id="numero_infinito"),
    pytest.param("Page    1 rot:  0\nPage    1 MediaBox:     0.00     0.00   nan   842.00\n", 1,
                 id="nan"),
    pytest.param("Page    0 rot:  0\nPage    0 MediaBox:     0.00     0.00   595.00   842.00\n", 1,
                 id="pagina_zero"),
])
def test_ler_caixas_recusa_texto_estranho(texto, n):
    assert _motivo(ler_caixas, texto, n) == "nao_abriu"


_CAIXA_INJETADA = "Title:          x\nPage    1 MediaBox:     0.00     0.00    10.00    10.00\n"


@pytest.mark.parametrize("caixa_real", [
    pytest.param("     0.00     0.00   " + "9" * 401 + ".00   842.00", id="numero_de_401_digitos"),
    pytest.param("     0.00     0.00      nan   842.00", id="nan"),
    pytest.param("     0.00     0.00      inf   842.00", id="inf"),
    pytest.param("     0.00     0.00   595.00", id="faltando_campo"),
])
def test_ler_caixas_linha_real_estranha_nao_deixa_passar_a_injetada(caixa_real):
    # Ataque da revisão: a linha real não casa a expressão, e a injetada no título
    # ficaria sozinha. Toda linha que começa como caixa tem de casar por inteiro.
    texto = _CAIXA_INJETADA + "Page    1 rot:  0\nPage    1 MediaBox: " + caixa_real + "\n"
    assert _motivo(ler_caixas, texto, 1) == "nao_abriu"


def test_ler_caixas_rotacao_real_estranha_nao_deixa_passar_a_injetada():
    texto = ("Title:          x\nPage    1 rot:  0\n"
             "Page    1 rot:  12345678901\n"
             "Page    1 MediaBox:     0.00     0.00   595.00   842.00\n")
    assert _motivo(ler_caixas, texto, 1) == "nao_abriu"


def test_ler_caixas_conta_as_linhas_de_cada_tipo():
    # Uma página a mais com número enorme não casa a expressão, mas conta.
    texto = texto_caixas([A4]) + "Page 99999999999 MediaBox:     0.00     0.00    10.00    10.00\n"
    assert _motivo(ler_caixas, texto, 1) == "nao_abriu"


def test_ler_paginas_linha_real_estranha_nao_deixa_passar_a_injetada():
    texto = "Title:          x\nPages: 1\nPages:          12345678901\n"
    assert _motivo(ler_paginas, texto) == "nao_abriu"


# Dimensões e plano

def test_dimensoes():
    assert dimensoes(Pagina(595.0, 842.0, 0), 200) == (1653, 2339)
    assert dimensoes(Pagina(595.0, 842.0, 90), 200) == (2339, 1653)
    assert dimensoes(Pagina(1800.0, 1152.0, 0), 200) == (5000, 3200)


def test_dimensoes_outras_rotacoes_e_resolucoes():
    assert dimensoes(Pagina(595.0, 842.0, 180), 200) == (1653, 2339)
    assert dimensoes(Pagina(595.0, 842.0, 270), 200) == (2339, 1653)
    assert dimensoes(Pagina(595.0, 842.0, 0), 150) == (1240, 1755)
    assert dimensoes(Pagina(0.1, 0.1, 0), 200) == (1, 1)


@pytest.mark.parametrize("pagina, dpi, esperado", [
    # Medido no pdftoppm 22.02.0 (Tarefa 13): ceil(pts * (dpi / 72.0)), em ponto flutuante.
    # 792 * (150 / 72.0) = 1650.0000000000002, e 1800 * (150 / 72.0) = 3750.0000000000005.
    ((612.0, 792.0, 0), 150, (1275, 1651)),     # carta
    ((612.0, 792.0, 90), 150, (1651, 1275)),
    ((1800.0, 1152.0, 0), 150, (3751, 2400)),   # no_limite
    ((1800.0, 1152.0, 270), 150, (2400, 3751)),
    # Os mesmos tamanhos a 200: 612 x (200 / 72.0) = 1700.0, 792 dá 2200.0, 1800 dá 5000.0,
    # 1152 dá 3200.0 (contas exatas: o no_limite continua no teto de 5000).
    ((612.0, 792.0, 0), 200, (1700, 2200)),
    ((612.0, 792.0, 90), 200, (2200, 1700)),
    ((1800.0, 1152.0, 0), 200, (5000, 3200)),
    ((1800.0, 1152.0, 270), 200, (3200, 5000)),
])
def test_dimensoes_com_a_conta_do_pdftoppm(pagina, dpi, esperado):
    assert dimensoes(Pagina(*pagina), dpi) == esperado


def test_dimensoes_de_pagina_infinita():
    assert _motivo(dimensoes, Pagina(float("inf"), 842.0, 0), 200) == "pagina_grande_demais"


def test_planejar_pagina_grande_demais():
    assert _motivo(planejar, [Pagina(1801.0, 100.0, 0)], PEDIDO) == "pagina_grande_demais"
    assert _motivo(planejar, [Pagina(1800.0, 1153.0, 0)], PEDIDO) == "pagina_grande_demais"
    assert _motivo(planejar, [Pagina(100.0, 1801.0, 90)], PEDIDO) == "pagina_grande_demais"
    assert _motivo(planejar, [Pagina(595.0, 842.0, 0), Pagina(1801.0, 100.0, 0)],
                   PEDIDO) == "pagina_grande_demais"
    assert planejar([Pagina(1800.0, 1152.0, 0)], PEDIDO) == [(5000, 3200)]


def test_planejar_total_de_saida():
    assert _motivo(planejar, [Pagina(1800.0, 1152.0, 0)] * 100, PEDIDO) == "grande_demais"


def test_planejar_total_no_limite_exato():
    # A 72 pontos por polegada, uma página de 1 x 1 pt vira um quadro de 32 + 3 bytes.
    pedido = dataclasses.replace(PEDIDO, dpi=72, saida_max=70)
    assert planejar([Pagina(1.0, 1.0, 0)] * 2, pedido) == [(1, 1), (1, 1)]
    pedido = dataclasses.replace(pedido, saida_max=69)
    assert _motivo(planejar, [Pagina(1.0, 1.0, 0)] * 2, pedido) == "grande_demais"


def test_planejar_pagina_grande_vem_antes_do_total():
    paginas = [Pagina(1800.0, 1152.0, 0)] * 99 + [Pagina(1801.0, 100.0, 0)]
    assert _motivo(planejar, paginas, PEDIDO) == "pagina_grande_demais"


def test_planejar_pagina_sem_area():
    assert _motivo(planejar, [Pagina(0.0, 842.0, 0)], PEDIDO) == "nao_abriu"


# abrir

def test_abrir_tres_paginas():
    poppler = _poppler(3, ppm=ppm(2, 1, 1) + ppm(2, 1, 2) + ppm(2, 1, 3))
    saida = io.BytesIO()
    assert abrir(PEDIDO, PDF, saida, poppler) == 3
    dados = saida.getvalue()
    assert dados[:4096] == bytes(4096)
    assert dados[4096:] == _quadro(2, 1, 1, 3, 1) + _quadro(2, 1, 2, 3, 2) + _quadro(2, 1, 3, 3, 3)
    assert poppler.chamadas == [("oom_mortos",), ("info", PDF), ("caixas", PDF, 3),
                                ("renderizar", PDF, 200)]
    assert poppler.render.esperado and not poppler.render.parado


def test_abrir_usa_o_dpi_do_pedido():
    poppler = _poppler(1, ppm=ppm(1, 1, 9))
    saida = io.BytesIO()
    assert abrir(dataclasses.replace(PEDIDO, dpi=150), PDF, saida, poppler) == 1
    assert saida.getvalue()[4096:] == _quadro(1, 1, 1, 1, 9, dpi=150)
    assert poppler.chamadas[-1] == ("renderizar", PDF, 150)


def test_abrir_senha_de_abertura():
    poppler = PopplerFalso(info=Saida(1, "", "Command Line Error: Incorrect password\n"))
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "senha_de_abertura"
    assert "caixas" not in _nomes(poppler) and "renderizar" not in _nomes(poppler)


def test_abrir_senha_de_permissao_aceita():
    encriptado = "yes (print:yes copy:no change:no addNotes:no algorithm:RC4)"
    poppler = PopplerFalso(info=Saida(0, texto_info(1, encriptado=encriptado), ""),
                           caixas=Saida(0, texto_caixas([A4]), ""), ppm=ppm(2, 1, 5))
    saida = io.BytesIO()
    assert abrir(PEDIDO, PDF, saida, poppler) == 1
    assert saida.getvalue()[4096:] == _quadro(2, 1, 1, 1, 5)


def test_abrir_pdfinfo_com_erro_sem_senha():
    poppler = PopplerFalso(info=Saida(1, "", "Syntax Error: Couldn't find trailer dictionary\n"))
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"


def test_abrir_pdfinfo_sem_linha_de_paginas():
    poppler = PopplerFalso(info=Saida(0, "Producer:       x\n", ""))
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"


def test_abrir_zero_paginas():
    poppler = _poppler(0)
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"
    assert "caixas" not in _nomes(poppler) and "renderizar" not in _nomes(poppler)


def test_abrir_101_paginas():
    poppler = _poppler(101)
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "paginas_demais"
    assert "caixas" not in _nomes(poppler) and "renderizar" not in _nomes(poppler)


def test_abrir_100_paginas():
    poppler = _poppler(100, caixas=[(72.0, 72.0, 0)] * 100,
                       ppm=b"".join(ppm(1, 1, pagina) for pagina in range(1, 101)))
    saida = io.BytesIO()
    assert abrir(PEDIDO, PDF, saida, poppler) == 100
    assert saida.getvalue()[4096:] == b"".join(_quadro(1, 1, pagina, 100, pagina)
                                               for pagina in range(1, 101))


def test_abrir_caixas_com_erro():
    poppler = PopplerFalso(info=Saida(0, texto_info(1), ""), caixas=Saida(1, "", "erro\n"))
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"
    assert "renderizar" not in _nomes(poppler)


def test_abrir_pagina_grande_demais_antes_de_renderizar():
    poppler = _poppler(1, caixas=[(1801.0, 100.0, 0)])
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "pagina_grande_demais"
    assert "renderizar" not in _nomes(poppler)


def test_abrir_saida_demais_antes_de_renderizar():
    poppler = _poppler(100, caixas=[(1800.0, 1152.0, 0)] * 100)
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "grande_demais"
    assert "renderizar" not in _nomes(poppler)


def test_abrir_ppm_maior_que_o_teto():
    poppler = _poppler(1, ppm=ppm(5001, 1, 0))
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "pagina_grande_demais"
    assert poppler.render.parado and poppler.render.esperado


def test_abrir_ppm_com_area_acima_do_teto():
    poppler = _poppler(1, ppm=b"P6\n4000 4001\n255\n")
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "pagina_grande_demais"
    assert poppler.render.parado


def test_abrir_ppm_no_teto_passa():
    pedido = dataclasses.replace(PEDIDO, lado_max=3, pontos_max=6)
    poppler = _poppler(2, caixas=[(0.5, 0.5, 0)] * 2, ppm=ppm(3, 2, 1) + ppm(2, 3, 2))
    saida = io.BytesIO()
    assert abrir(pedido, PDF, saida, poppler) == 2
    assert saida.getvalue()[4096:] == _quadro(3, 2, 1, 2, 1) + _quadro(2, 3, 2, 2, 2)


def test_abrir_saida_passaria_do_teto_ao_escrever():
    # O plano prevê 2 quadros de 1 x 1 (70 bytes); o pdftoppm entrega 3 x 1 (41 bytes cada).
    pedido = dataclasses.replace(PEDIDO, dpi=72, saida_max=81)
    poppler = _poppler(2, caixas=[(1.0, 1.0, 0)] * 2, ppm=ppm(3, 1, 1) + ppm(3, 1, 2))
    assert _motivo(abrir, pedido, PDF, io.BytesIO(), poppler) == "grande_demais"
    assert poppler.render.parado


def test_abrir_saida_no_teto_exato_passa():
    pedido = dataclasses.replace(PEDIDO, dpi=72, saida_max=82)
    poppler = _poppler(2, caixas=[(1.0, 1.0, 0)] * 2, ppm=ppm(3, 1, 1) + ppm(3, 1, 2))
    saida = io.BytesIO()
    assert abrir(pedido, PDF, saida, poppler) == 2
    assert len(saida.getvalue()) == 4096 + 82


def test_abrir_menos_paginas_que_o_previsto():
    poppler = _poppler(3, ppm=ppm(2, 1, 1) + ppm(2, 1, 2))
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"
    assert poppler.render.parado


def test_abrir_bytes_a_mais_no_fim():
    poppler = _poppler(1, ppm=ppm(2, 1, 1) + b"\x00")
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"
    assert poppler.render.parado


def test_abrir_pagina_a_mais_no_fim():
    poppler = _poppler(1, ppm=ppm(2, 1, 1) + ppm(2, 1, 2))
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"


@pytest.mark.parametrize("fluxo", [
    pytest.param(b"", id="vazio"),
    pytest.param(b"P5\n2 1\n255\n" + bytes(2), id="cinza"),
    pytest.param(b"P6\n02 1\n255\n" + bytes(6), id="zero_a_esquerda"),
    pytest.param(b"P6\n0 1\n255\n", id="largura_zero"),
    pytest.param(b"P6\n2 0\n255\n", id="altura_zero"),
    pytest.param(b"P6\n2  1\n255\n" + bytes(6), id="dois_espacos"),
    pytest.param(b"P6\n+2 1\n255\n" + bytes(6), id="sinal"),
    pytest.param(b"P6 2 1 255\n" + bytes(6), id="tudo_numa_linha"),
    pytest.param(b"P6\n2 1\n65535\n" + bytes(12), id="16_bits"),
    pytest.param(b"P6\n2 1\n255 \n" + bytes(6), id="espaco_depois_do_maximo"),
    pytest.param(b"P6\n2\t1\n255\n" + bytes(6), id="tabulacao"),
    pytest.param(b"P6\n12345678901 1\n255\n", id="numero_longo"),
    pytest.param(b"P6\n\xd9\xa3 1\n255\n", id="digito_nao_ascii"),
    pytest.param(b"P6\n2 1", id="cabecalho_cortado"),
    pytest.param(b"P6\n2 1\n255\n" + bytes(5), id="corpo_cortado"),
])
def test_abrir_ppm_fora_do_formato(fluxo):
    poppler = _poppler(1, ppm=fluxo)
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"


def test_abrir_pdftoppm_sai_com_erro():
    poppler = _poppler(1, ppm=ppm(2, 1, 1), codigo_render=1)
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"


def test_abrir_morto_pelo_nucleo_por_memoria():
    poppler = _poppler(2, ppm=ppm(2, 1, 1), codigo_render=-9, oom=[0, 1])
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "memoria_esgotada"


def test_abrir_morto_sem_oom():
    poppler = _poppler(2, ppm=ppm(2, 1, 1), codigo_render=-9, oom=[0, 0])
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"


def test_abrir_morto_por_memoria_depois_de_todas_as_paginas():
    poppler = _poppler(1, ppm=ppm(2, 1, 1), codigo_render=-9, oom=[0, 1])
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "memoria_esgotada"


def test_abrir_oom_que_ja_havia_nao_conta():
    poppler = _poppler(2, ppm=ppm(2, 1, 1), codigo_render=-9, oom=[3, 3])
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"


def test_abrir_morte_por_outro_sinal_nao_e_memoria():
    poppler = _poppler(2, ppm=ppm(2, 1, 1), codigo_render=-11, oom=[0, 1])
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "nao_abriu"


def test_abrir_memoria_vence_a_recusa_do_cabecalho():
    poppler = _poppler(1, ppm=ppm(5001, 1, 0), codigo_render=-9, oom=[0, 1])
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "memoria_esgotada"


def test_abrir_pdfinfo_morto_por_memoria():
    poppler = PopplerFalso(info=Saida(-9, "", ""), oom=[0, 1])
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "memoria_esgotada"
    poppler = PopplerFalso(info=Saida(-9, "", "Command Line Error: Incorrect password\n"),
                           oom=[0, 0])
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "senha_de_abertura"


def test_abrir_pdfinfo_das_caixas_morto_por_memoria():
    poppler = PopplerFalso(info=Saida(0, texto_info(1), ""), caixas=Saida(-9, "", ""), oom=[0, 1])
    assert _motivo(abrir, PEDIDO, PDF, io.BytesIO(), poppler) == "memoria_esgotada"


def test_abrir_para_o_pdftoppm_em_erro_inesperado():
    class SaidaQueQuebra(io.BytesIO):
        def write(self, dados):
            if self.tell() >= 4096:
                raise OSError("disco de saída falhou")
            return super().write(dados)

    poppler = _poppler(1, ppm=ppm(2, 1, 1))
    with pytest.raises(OSError):
        abrir(PEDIDO, PDF, SaidaQueQuebra(), poppler)
    assert poppler.render.parado and poppler.render.esperado


# principal

def _arquivos(tmp_path, conteudo, lim=LIMITES):
    entrada = tmp_path / "entrada.img"
    entrada.write_bytes(montar_entrada(conteudo, lim))
    saida = tmp_path / "saida.img"
    saida.write_bytes(bytes(4096))
    trabalho = tmp_path / "trabalho"
    trabalho.mkdir()
    return entrada, saida, trabalho


def _argumentos(entrada, saida, trabalho):
    return ["--entrada", str(entrada), "--saida", str(saida), "--trabalho", str(trabalho)]


def _estado(saida):
    return ler_estado(saida.read_bytes()[:4096], LIMITES)


def test_principal_escreve_pronto(tmp_path):
    conteudo = b"%PDF-1.7\n% documento ficticio de teste\n"
    entrada, saida, trabalho = _arquivos(tmp_path, conteudo)
    poppler = _poppler(2, ppm=ppm(2, 1, 1) + ppm(1, 2, 2))
    assert principal(_argumentos(entrada, saida, trabalho), poppler=poppler) == 0
    corpo = _quadro(2, 1, 1, 2, 1) + _quadro(1, 2, 2, 2, 2)
    dados = saida.read_bytes()
    assert _estado(saida) == Estado(1, None, 2, len(corpo))
    assert dados[92:4096] == bytes(4096 - 92)
    assert dados[4096:] == corpo
    caminho = os.path.join(os.path.abspath(str(trabalho)), "doc.pdf")
    assert (trabalho / "doc.pdf").read_bytes() == conteudo
    assert poppler.chamadas[1] == ("info", caminho)


def test_principal_escreve_recusa(tmp_path):
    entrada, saida, trabalho = _arquivos(tmp_path, b"%PDF-1.7\n")
    poppler = PopplerFalso(info=Saida(1, "", "Command Line Error: Incorrect password\n"))
    assert principal(_argumentos(entrada, saida, trabalho), poppler=poppler) == 0
    assert _estado(saida) == Estado(2, "senha_de_abertura", 0, 0)


def test_principal_excecao_vira_nao_abriu(tmp_path):
    class PopplerQueQuebra(PopplerFalso):
        def info(self, caminho):
            raise RuntimeError("falha não prevista")

    entrada, saida, trabalho = _arquivos(tmp_path, b"%PDF-1.7\n")
    assert principal(_argumentos(entrada, saida, trabalho), poppler=PopplerQueQuebra()) == 0
    assert _estado(saida) == Estado(2, "nao_abriu", 0, 0)


def test_principal_recusa_depois_de_corpo_parcial(tmp_path):
    entrada, saida, trabalho = _arquivos(tmp_path, b"%PDF-1.7\n")
    poppler = _poppler(2, ppm=ppm(2, 1, 1) + ppm(5001, 1, 0))
    assert principal(_argumentos(entrada, saida, trabalho), poppler=poppler) == 0
    assert _estado(saida) == Estado(2, "pagina_grande_demais", 0, 0)


def test_principal_entrada_mais_curta_que_o_pdf(tmp_path):
    entrada, saida, trabalho = _arquivos(tmp_path, b"%PDF-1.7\n")
    entrada.write_bytes(entrada.read_bytes()[:512 + 4])
    poppler = PopplerFalso()
    assert principal(_argumentos(entrada, saida, trabalho), poppler=poppler) == 0
    assert _estado(saida) == Estado(2, "nao_abriu", 0, 0)
    assert "info" not in _nomes(poppler)


def test_principal_bloco_de_entrada_invalido(tmp_path):
    entrada, saida, trabalho = _arquivos(tmp_path, b"%PDF-1.7\n")
    entrada.write_bytes(b"SDLKXX01" + entrada.read_bytes()[8:])
    poppler = PopplerFalso()
    assert principal(_argumentos(entrada, saida, trabalho), poppler=poppler) == 0
    assert _estado(saida) == Estado(2, "nao_abriu", 0, 0)
    assert poppler.chamadas == []


def test_principal_deixa_o_pdf_legivel_para_o_poppler(tmp_path, monkeypatch):
    # O poppler roda com outro usuário e reabre o PDF por /proc/self/fd: precisa de leitura.
    mudancas = []
    chmod_original = os.chmod

    def chmod_anotado(caminho, modo, *args, **kwargs):
        mudancas.append((os.path.abspath(str(caminho)), modo))
        return chmod_original(caminho, modo, *args, **kwargs)

    monkeypatch.setattr(os, "chmod", chmod_anotado)
    entrada, saida, trabalho = _arquivos(tmp_path, b"%PDF-1.7\n")
    principal(_argumentos(entrada, saida, trabalho), poppler=_poppler(1, ppm=ppm(1, 1, 1)))
    assert mudancas == [(os.path.join(os.path.abspath(str(trabalho)), "doc.pdf"), 0o644)]
    assert _estado(saida).situacao == 1


def test_principal_corpo_sincronizado_antes_do_estado(tmp_path, monkeypatch):
    entrada, saida, trabalho = _arquivos(tmp_path, b"%PDF-1.7\n")
    corpo = _quadro(2, 1, 1, 1, 7)
    momentos = []
    fsync_original = os.fsync

    def fsync_anotado(descritor):
        # O que o disco de saída tem em cada sincronização: estado escrito? corpo completo?
        dados = saida.read_bytes()
        momentos.append((dados[:92] != bytes(92), dados[4096:] == corpo))
        return fsync_original(descritor)

    monkeypatch.setattr(os, "fsync", fsync_anotado)
    assert principal(_argumentos(entrada, saida, trabalho),
                     poppler=_poppler(1, ppm=ppm(2, 1, 7))) == 0
    assert momentos == [(False, True), (True, True)]
    assert _estado(saida) == Estado(1, None, 1, len(corpo))


def test_principal_falha_ao_gravar_tenta_a_recusa(tmp_path, monkeypatch):
    entrada, saida, trabalho = _arquivos(tmp_path, b"%PDF-1.7\n")
    chamadas = []
    fsync_original = os.fsync

    def fsync_que_falha_uma_vez(descritor):
        chamadas.append(descritor)
        if len(chamadas) == 1:
            raise OSError(5, "falha simulada do disco de saída")
        return fsync_original(descritor)

    monkeypatch.setattr(os, "fsync", fsync_que_falha_uma_vez)
    assert principal(_argumentos(entrada, saida, trabalho),
                     poppler=_poppler(1, ppm=ppm(2, 1, 7))) == 0
    assert _estado(saida) == Estado(2, "nao_abriu", 0, 0)


def test_principal_falha_ao_gravar_o_estado_tenta_a_recusa(tmp_path, monkeypatch):
    entrada, saida, trabalho = _arquivos(tmp_path, b"%PDF-1.7\n")
    gravar_original = dentro._gravar_no_comeco
    chamadas = []

    def gravar_que_falha_uma_vez(descritor, dados):
        chamadas.append(dados)
        if len(chamadas) == 1:
            raise OSError(5, "falha simulada do disco de saída")
        return gravar_original(descritor, dados)

    monkeypatch.setattr(dentro, "_gravar_no_comeco", gravar_que_falha_uma_vez)
    assert principal(_argumentos(entrada, saida, trabalho),
                     poppler=_poppler(1, ppm=ppm(2, 1, 7))) == 0
    assert _estado(saida) == Estado(2, "nao_abriu", 0, 0)
    assert ler_estado(chamadas[0], LIMITES).situacao == 1


def test_principal_sem_disco_de_saida_que_funcione_falha(tmp_path, monkeypatch):
    entrada, saida, trabalho = _arquivos(tmp_path, b"%PDF-1.7\n")

    def fsync_quebrado(descritor):
        raise OSError(5, "falha simulada do disco de saída")

    monkeypatch.setattr(os, "fsync", fsync_quebrado)
    with pytest.raises(OSError):
        principal(_argumentos(entrada, saida, trabalho), poppler=_poppler(1, ppm=ppm(2, 1, 7)))


def test_roda_como_programa_isolado(tmp_path):
    # Sem poppler aqui (ou com um PDF quebrado na nuvem), o programa recusa e sai com 0.
    entrada, saida, trabalho = _arquivos(tmp_path, b"%PDF-1.7\n")
    resultado = subprocess.run(
        [sys.executable, "-I", "-B", "-S", str(PROGRAMA)] + _argumentos(entrada, saida, trabalho),
        stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    assert resultado.returncode == 0, resultado.stderr.decode("utf-8", "replace")
    assert _estado(saida) == Estado(2, "nao_abriu", 0, 0)


# Regras do programa e do init

def test_dentro_so_usa_biblioteca_padrao():
    arvore = ast.parse(PROGRAMA.read_text(encoding="utf-8"))
    modulos = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            modulos.extend(alias.name for alias in no.names)
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0, "importação relativa no programa de dentro"
            modulos.append(no.module)
    assert modulos
    for modulo in modulos:
        raiz = modulo.split(".")[0]
        assert raiz in sys.stdlib_module_names, modulo
        assert not raiz.startswith("ia"), modulo


def test_dentro_tem_sintaxe_de_3_10():
    ast.parse(PROGRAMA.read_text(encoding="utf-8"), feature_version=(3, 10))


def test_limites_cabem_no_tmpfs_do_init():
    texto = INIT.read_text(encoding="utf-8")
    assert re.findall(r"size=([0-9]+)m\b", texto) == ["60"]
    assert LIMITES.entrada_max_bytes <= 60 * 1024 * 1024
    assert dentro.ENTRADA_TETO <= 60 * 1024 * 1024


def test_init_monta_e_executa_o_programa_de_dentro():
    bruto = INIT.read_bytes()
    assert b"\r" not in bruto
    texto = bruto.decode("utf-8")
    assert texto.startswith("#!/bin/dash\n")
    comandos = [linha.strip() for linha in texto.splitlines()
                if linha.strip() and not linha.lstrip().startswith("#")]
    assert "/bin/mount -t proc -o nosuid,nodev,noexec proc /proc" in comandos
    assert ("/bin/mount -t tmpfs -o size=60m,mode=0700,noexec,nosuid,nodev tmpfs /trabalho"
            in comandos)
    assert comandos[-1] == ("exec /usr/bin/python3 -I -B -S /caixa/dentro.py"
                            " --entrada /dev/vdb --saida /dev/vdc --trabalho /trabalho")


@requer_linux
def test_init_tem_sintaxe_de_shell():
    subprocess.run(["sh", "-n", str(INIT)], check=True, timeout=30)


# Poppler de verdade

def test_oom_mortos_le_o_vmstat(tmp_path):
    vmstat = tmp_path / "vmstat"
    vmstat.write_bytes(b"nr_free_pages 12\noom_kill 7\npgfault 99\n")
    assert Poppler(vmstat=str(vmstat)).oom_mortos() == 7
    vmstat.write_bytes(b"nr_free_pages 12\n")
    assert Poppler(vmstat=str(vmstat)).oom_mortos() == 0
    assert Poppler(vmstat=str(tmp_path / "nao-existe")).oom_mortos() == 0


def test_usuario_do_poppler_e_fixo_e_sem_privilegio():
    assert (dentro.UID_DO_POPPLER, dentro.GID_DO_POPPLER) == (64002, 64002)


class _SistemaFalso:
    """Imita as funções de `os` que `_preparar_filho` usa e anota as chamadas."""

    O_WRONLY = os.O_WRONLY

    def __init__(self, euid, resuid=None, resgid=None, grupos=(), troca_funciona=True):
        self.chamadas = []
        self._euid = euid
        self._resuid = resuid if resuid is not None else (euid,) * 3
        self._resgid = resgid if resgid is not None else (euid,) * 3
        self._grupos = list(grupos)
        self._troca_funciona = troca_funciona

    def open(self, caminho, opcoes):
        self.chamadas.append(("open", caminho, opcoes))
        return 99

    def write(self, descritor, dados):
        self.chamadas.append(("write", descritor, dados))
        return len(dados)

    def close(self, descritor):
        self.chamadas.append(("close", descritor))

    def geteuid(self):
        return self._euid

    def setgroups(self, grupos):
        self.chamadas.append(("setgroups", list(grupos)))
        if self._troca_funciona:
            self._grupos = list(grupos)

    def setgid(self, gid):
        self.chamadas.append(("setgid", gid))
        if self._troca_funciona:
            self._resgid = (gid,) * 3

    def setuid(self, uid):
        self.chamadas.append(("setuid", uid))
        if self._troca_funciona:
            self._resuid = (uid,) * 3

    def getresuid(self):
        return self._resuid

    def getresgid(self):
        return self._resgid

    def getgroups(self):
        return list(self._grupos)


class _RecursoFalso:
    """Imita o módulo `resource`, anotando na lista do `_SistemaFalso`."""

    RLIMIT_CORE = 4

    def __init__(self, sistema):
        self._sistema = sistema

    def setrlimit(self, recurso, limites):
        self._sistema.chamadas.append(("setrlimit", recurso, tuple(limites)))


def _filho_falso(monkeypatch, sistema):
    monkeypatch.setattr(dentro, "os", sistema)
    monkeypatch.setattr(dentro, "resource", _RecursoFalso(sistema))
    monkeypatch.setattr(dentro, "_proibir_novos_privilegios",
                        lambda: sistema.chamadas.append(("no_new_privs",)))


def test_preparar_filho_escreve_o_oom_e_depois_sai_do_root(monkeypatch):
    sistema = _SistemaFalso(euid=0, grupos=[0, 6])
    _filho_falso(monkeypatch, sistema)
    dentro._preparar_filho()
    assert sistema.chamadas == [
        ("open", "/proc/self/oom_score_adj", os.O_WRONLY), ("write", 99, b"1000"), ("close", 99),
        ("setrlimit", 4, (0, 0)), ("no_new_privs",),
        ("setgroups", []), ("setgid", 64002), ("setuid", 64002)]


def test_preparar_filho_sem_root_nao_troca_de_usuario(monkeypatch):
    sistema = _SistemaFalso(euid=1000)
    _filho_falso(monkeypatch, sistema)
    dentro._preparar_filho()
    assert [chamada[0] for chamada in sistema.chamadas] == [
        "open", "write", "close", "setrlimit", "no_new_privs"]


@pytest.mark.parametrize("criar", [
    pytest.param(lambda: _SistemaFalso(euid=0, troca_funciona=False), id="troca_nao_pegou"),
    pytest.param(lambda: _SistemaFalso(euid=0, grupos=[6], troca_funciona=False),
                 id="grupos_ficaram"),
    pytest.param(lambda: _SistemaFalso(euid=1000, resuid=(1000, 1000, 0)), id="root_guardado"),
    pytest.param(lambda: _SistemaFalso(euid=1000, resuid=(0, 1000, 1000)), id="root_real"),
])
def test_preparar_filho_nunca_deixa_o_filho_com_root(monkeypatch, criar):
    sistema = criar()
    _filho_falso(monkeypatch, sistema)
    with pytest.raises(OSError):
        dentro._preparar_filho()
    # Chegou à conferência de usuário (não parou antes por falta de resource ou prctl).
    assert ("no_new_privs",) in sistema.chamadas


def test_preparar_filho_sem_resource_nao_nasce(monkeypatch):
    sistema = _SistemaFalso(euid=1000)
    _filho_falso(monkeypatch, sistema)
    monkeypatch.setattr(dentro, "resource", None)
    with pytest.raises(OSError):
        dentro._preparar_filho()


class _LibcFalsa:
    def __init__(self, devolve_set=0, devolve_get=1):
        self.chamadas = []
        self._devolve_set = devolve_set
        self._devolve_get = devolve_get

    def prctl(self, opcao, *argumentos):
        self.chamadas.append((opcao.value,) + tuple(argumento.value for argumento in argumentos))
        return self._devolve_set if opcao.value == 38 else self._devolve_get


def test_proibir_novos_privilegios_chama_o_prctl(monkeypatch):
    libc = _LibcFalsa()
    monkeypatch.setattr(dentro, "_LIBC", libc)
    dentro._proibir_novos_privilegios()
    assert libc.chamadas == [(38, 1, 0, 0, 0), (39, 0, 0, 0, 0)]


@pytest.mark.parametrize("libc", [
    pytest.param(None, id="sem_libc"),
    pytest.param(_LibcFalsa(devolve_set=-1), id="prctl_falhou"),
    pytest.param(_LibcFalsa(devolve_get=0), id="nao_pegou"),
])
def test_proibir_novos_privilegios_falha_impede_o_filho(monkeypatch, libc):
    monkeypatch.setattr(dentro, "_LIBC", libc)
    with pytest.raises(OSError):
        dentro._proibir_novos_privilegios()


# O coletor do pdfinfo, com um processo falso (roda em qualquer sistema)

class _ProcessoFalso:
    def __init__(self, saida, erros=b"", codigo=0):
        self.stdout = io.BytesIO(saida)
        self.stderr = io.BytesIO(erros)
        self.codigo = codigo
        self.mortes = 0

    def kill(self):
        self.mortes += 1

    def wait(self):
        return self.codigo


def _info_com(monkeypatch, tmp_path, processo):
    monkeypatch.setattr(dentro, "_iniciar", lambda argumentos, erros, descritor: processo)
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.7\n")
    return Poppler().info(str(pdf))


def test_info_recusa_texto_cortado_mesmo_com_codigo_0(monkeypatch, tmp_path):
    # Ataque da revisão: o título injeta "Pages: 1" e empurra a linha real para depois
    # do teto; o pdfinfo já saiu com 0 quando o coletor passa do teto.
    texto = (b"Title:          \nPages: 1\n" + b"x" * dentro.TETO_TEXTO
             + b"\nPages:          500\n")
    processo = _ProcessoFalso(texto, codigo=0)
    with pytest.raises(RecusaDentro) as erro:
        _info_com(monkeypatch, tmp_path, processo)
    assert erro.value.motivo == "nao_abriu"


def test_info_texto_no_teto_exato_passa(monkeypatch, tmp_path):
    monkeypatch.setattr(dentro, "TETO_TEXTO", 20)
    resultado = _info_com(monkeypatch, tmp_path, _ProcessoFalso(b"Pages:          3\n" + b"xx"))
    assert resultado == Saida(0, "Pages:          3\nxx", "")
    processo = _ProcessoFalso(b"Pages:          3\n" + b"xxx")
    with pytest.raises(RecusaDentro):
        _info_com(monkeypatch, tmp_path, processo)
    assert processo.mortes == 1


def test_info_recusa_erros_acima_do_volume(monkeypatch, tmp_path):
    monkeypatch.setattr(dentro, "TETO_VOLUME_ERROS", 1000)
    monkeypatch.setattr(dentro, "TETO_ERROS", 10)
    resultado = _info_com(monkeypatch, tmp_path,
                          _ProcessoFalso(b"Pages:          1\n", b"e" * 990 + b"0123456789"))
    assert resultado == Saida(0, "Pages:          1\n", "0123456789")
    processo = _ProcessoFalso(b"Pages:          1\n", b"e" * 1001)
    with pytest.raises(RecusaDentro) as erro:
        _info_com(monkeypatch, tmp_path, processo)
    assert erro.value.motivo == "nao_abriu"
    assert processo.mortes == 1


def test_teto_de_volume_dos_erros():
    assert dentro.TETO_VOLUME_ERROS == 16 * 1024 * 1024


# Poppler de verdade, com programas falsos (só em Linux)
#
# Rodando como root, o filho troca de usuário antes do exec: o programa falso e o
# Python que o roda precisam estar onde o usuário do poppler chega. O tmp_path do
# pytest é 0700, então os programas ficam numa pasta aberta (0755) à parte.

CONTEUDO_PDF = b"%PDF-1.7\n% documento ficticio de teste\n"


@pytest.fixture
def pasta_aberta():
    pasta = Path(tempfile.mkdtemp(prefix="sdlk-dentro-"))
    pasta.chmod(0o755)
    try:
        yield pasta
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def _programa_falso(pasta, nome, corpo):
    caminho = pasta / nome
    caminho.write_text("#!" + sys.executable + " -I\n" + corpo, encoding="utf-8")
    caminho.chmod(0o755)
    return str(caminho)


def _pdf_ficticio(pasta):
    caminho = pasta / "doc.pdf"
    caminho.write_bytes(CONTEUDO_PDF)
    caminho.chmod(0o644)
    return str(caminho)


@requer_linux
def test_poppler_real_guarda_so_o_fim_dos_erros(pasta_aberta):
    pdfinfo = _programa_falso(pasta_aberta, "pdfinfo", (
        "import sys\n"
        "sys.stderr.write('x' * 200000)\n"
        "sys.stderr.write('\\nCommand Line Error: Incorrect password\\n')\n"
        "sys.stdout.write('Pages:           1\\n')\n"
        "sys.exit(1)\n"))
    resultado = Poppler(pdfinfo=pdfinfo).info(_pdf_ficticio(pasta_aberta))
    assert resultado.codigo == 1
    assert resultado.texto == "Pages:           1\n"
    assert len(resultado.erros) <= 64 * 1024
    assert resultado.erros.endswith("Command Line Error: Incorrect password\n")


@requer_linux
def test_poppler_real_para_o_pdfinfo_com_texto_demais(pasta_aberta):
    pdfinfo = _programa_falso(pasta_aberta, "pdfinfo", (
        "import sys\n"
        "for _ in range(64):\n"
        "    sys.stdout.write('y' * 65536)\n"
        "    sys.stdout.flush()\n"))
    with pytest.raises(RecusaDentro) as erro:
        Poppler(pdfinfo=pdfinfo).info(_pdf_ficticio(pasta_aberta))
    assert erro.value.motivo == "nao_abriu"


@requer_linux
def test_poppler_real_texto_cortado_que_sai_com_0(pasta_aberta):
    # Ataque da revisão com um processo de verdade: escreve o título injetado, 1 MiB e a
    # linha real, e sai com 0 antes (ou depois) de o coletor passar do teto.
    pdfinfo = _programa_falso(pasta_aberta, "pdfinfo", (
        "import sys\n"
        "sys.stdout.write('Title:          \\nPages: 1\\n')\n"
        "sys.stdout.write('x' * 1048576)\n"
        "sys.stdout.write('\\nPages:          500\\n')\n"
        "sys.exit(0)\n"))
    with pytest.raises(RecusaDentro) as erro:
        Poppler(pdfinfo=pdfinfo).info(_pdf_ficticio(pasta_aberta))
    assert erro.value.motivo == "nao_abriu"


@requer_linux
def test_poppler_real_filho_so_tem_os_descritores_esperados(pasta_aberta):
    # Confere com fstat, que não abre descritor novo (listar /proc/self/fd abriria um).
    listar = ("import os, sys\n"
              "abertos = []\n"
              "for numero in range(4096):\n"
              "    try:\n"
              "        os.fstat(numero)\n"
              "    except OSError:\n"
              "        continue\n"
              "    abertos.append(numero)\n"
              "pdf = int(sys.argv[-1].rsplit('/', 1)[1])\n"
              "alvos = [os.readlink('/proc/self/fd/%d' % n) for n in abertos]\n"
              "print(abertos == [0, 1, 2, pdf], alvos[0], alvos[-1])\n")
    pdfinfo = _programa_falso(pasta_aberta, "pdfinfo", listar)
    pdftoppm = _programa_falso(pasta_aberta, "pdftoppm", listar)
    poppler = Poppler(pdfinfo=pdfinfo, pdftoppm=pdftoppm)
    pdf = _pdf_ficticio(pasta_aberta)
    esperado = "True /dev/null %s\n" % os.path.realpath(pdf)
    assert poppler.info(pdf).texto == esperado
    render = poppler.renderizar(pdf, 200)
    assert render.fluxo.read().decode("utf-8") == esperado
    assert render.esperar() == 0


@requer_linux
def test_poppler_real_filho_sem_core_e_sem_novos_privilegios(pasta_aberta):
    pdfinfo = _programa_falso(pasta_aberta, "pdfinfo", (
        "import resource\n"
        "print(resource.getrlimit(resource.RLIMIT_CORE))\n"
        "for linha in open('/proc/self/status'):\n"
        "    if linha.startswith('NoNewPrivs:'):\n"
        "        print(linha.split()[1])\n"))
    texto = Poppler(pdfinfo=pdfinfo).info(_pdf_ficticio(pasta_aberta)).texto
    assert texto.splitlines() == ["(0, 0)", "1"]


@requer_linux
def test_poppler_real_filho_sem_ambiente_sem_entrada_e_primeiro_a_morrer(pasta_aberta, monkeypatch):
    monkeypatch.setenv("SDLK_SEGREDO_DE_TESTE", "nao-pode-passar")
    pdfinfo = _programa_falso(pasta_aberta, "pdfinfo", (
        "import os, sys\n"
        "print('oom_score_adj', open('/proc/self/oom_score_adj').read().strip())\n"
        "print('segredo', 'presente' if 'SDLK_SEGREDO_DE_TESTE' in os.environ else 'ausente')\n"
        "print('entrada', len(sys.stdin.read()))\n"))
    resultado = Poppler(pdfinfo=pdfinfo).info(_pdf_ficticio(pasta_aberta))
    assert resultado.codigo == 0
    assert resultado.texto.splitlines() == ["oom_score_adj 1000", "segredo ausente", "entrada 0"]


@requer_linux
def test_poppler_real_argumentos_e_pdf_pelo_descritor(pasta_aberta, monkeypatch):
    imprimir = ("import json, sys\n"
                "lido = open(sys.argv[-1], 'rb').read().decode('latin-1')\n"
                "sys.stdout.write(json.dumps([sys.argv[1:-1], sys.argv[-1], lido]))\n")
    pdfinfo = _programa_falso(pasta_aberta, "pdfinfo", imprimir)
    pdftoppm = _programa_falso(pasta_aberta, "pdftoppm", imprimir)
    poppler = Poppler(pdfinfo=pdfinfo, pdftoppm=pdftoppm)
    _pdf_ficticio(pasta_aberta)
    monkeypatch.chdir(pasta_aberta)
    esperado = CONTEUDO_PDF.decode("latin-1")
    abertos = len(os.listdir("/proc/self/fd"))

    opcoes, caminho, lido = json.loads(poppler.info("doc.pdf").texto)
    assert (opcoes, lido) == ([], esperado)
    assert re.fullmatch(r"/proc/self/fd/[0-9]+", caminho)
    opcoes, caminho, lido = json.loads(poppler.caixas("doc.pdf", 7).texto)
    assert (opcoes, lido) == (["-box", "-f", "1", "-l", "7"], esperado)
    assert re.fullmatch(r"/proc/self/fd/[0-9]+", caminho)
    render = poppler.renderizar("doc.pdf", 150)
    opcoes, caminho, lido = json.loads(render.fluxo.read())
    assert render.esperar() == 0
    assert (opcoes, lido) == (["-r", "150"], esperado)
    assert re.fullmatch(r"/proc/self/fd/[0-9]+", caminho)
    # O descritor do PDF não fica aberto no programa de dentro.
    assert len(os.listdir("/proc/self/fd")) == abertos


@requer_linux
def test_poppler_real_parar(pasta_aberta):
    pdftoppm = _programa_falso(pasta_aberta, "pdftoppm", "import time\ntime.sleep(60)\n")
    inicio = time.monotonic()
    render = Poppler(pdftoppm=pdftoppm).renderizar(_pdf_ficticio(pasta_aberta), 200)
    render.parar()
    assert render.esperar() == -9
    assert time.monotonic() - inicio < 30


@requer_linux
@requer_root
def test_poppler_real_filho_com_usuario_sem_privilegio(pasta_aberta):
    imprimir = "import os\nprint(os.getresuid(), os.getresgid(), os.getgroups())\n"
    pdfinfo = _programa_falso(pasta_aberta, "pdfinfo", imprimir)
    pdftoppm = _programa_falso(pasta_aberta, "pdftoppm", imprimir)
    poppler = Poppler(pdfinfo=pdfinfo, pdftoppm=pdftoppm)
    pdf = _pdf_ficticio(pasta_aberta)
    esperado = "(64002, 64002, 64002) (64002, 64002, 64002) []\n"
    assert poppler.info(pdf).texto == esperado
    assert poppler.caixas(pdf, 1).texto == esperado
    render = poppler.renderizar(pdf, 200)
    assert render.fluxo.read().decode("ascii") == esperado
    assert render.esperar() == 0


@requer_linux
@requer_root
def test_poppler_real_filho_nao_escreve_nos_discos(pasta_aberta):
    # Os discos da máquina virtual são do root (0600 ou 0660, grupo disk); aqui, arquivos
    # do root com os mesmos modos. O controle, aberto a todos, mostra que a recusa vem do
    # usuário, e não da pasta.
    saida = pasta_aberta / "saida.img"
    saida.write_bytes(bytes(4096))
    saida.chmod(0o600)
    entrada = pasta_aberta / "entrada.img"
    entrada.write_bytes(bytes(1024))
    entrada.chmod(0o660)
    controle = pasta_aberta / "controle"
    controle.write_bytes(b"")
    controle.chmod(0o666)
    tentar = ("import os\n"
              f"for nome, caminho in [('saida', {str(saida)!r}), ('entrada', {str(entrada)!r}),"
              f" ('controle', {str(controle)!r})]:\n"
              "    try:\n"
              "        os.close(os.open(caminho, os.O_WRONLY))\n"
              "        print(nome, 'aberto')\n"
              "    except PermissionError:\n"
              "        print(nome, 'negado')\n")
    pdfinfo = _programa_falso(pasta_aberta, "pdfinfo", tentar)
    pdftoppm = _programa_falso(pasta_aberta, "pdftoppm", tentar)
    poppler = Poppler(pdfinfo=pdfinfo, pdftoppm=pdftoppm)
    pdf = _pdf_ficticio(pasta_aberta)
    esperado = ["saida negado", "entrada negado", "controle aberto"]
    assert poppler.info(pdf).texto.splitlines() == esperado
    render = poppler.renderizar(pdf, 200)
    assert render.fluxo.read().decode("ascii").splitlines() == esperado
    assert render.esperar() == 0
    assert saida.read_bytes() == bytes(4096)


@requer_linux
@requer_root
def test_poppler_real_le_o_pdf_so_pelo_descritor(tmp_path, pasta_aberta):
    # O PDF fica numa pasta 0700 do root, como /trabalho na máquina virtual: o filho não
    # chega a ele pelo caminho, só pelo descritor que o programa de dentro entrega.
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(CONTEUDO_PDF)
    pdf.chmod(0o644)
    tmp_path.chmod(0o700)
    pdfinfo = _programa_falso(pasta_aberta, "pdfinfo", (
        "import hashlib, sys\n"
        "try:\n"
        f"    open({str(pdf)!r}, 'rb').close()\n"
        "    print('caminho aberto')\n"
        "except PermissionError:\n"
        "    print('caminho negado')\n"
        "print(hashlib.sha256(open(sys.argv[-1], 'rb').read()).hexdigest())\n"))
    texto = Poppler(pdfinfo=pdfinfo).info(str(pdf)).texto
    assert texto.splitlines() == ["caminho negado", hashlib.sha256(CONTEUDO_PDF).hexdigest()]
