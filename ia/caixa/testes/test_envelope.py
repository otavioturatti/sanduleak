"""Testes do envelope: disco de entrada e bloco de estado do disco de saída."""

import hashlib
import struct

import pytest

from ia.caixa.hospedeiro.envelope import (
    MAGICA_SAIDA,
    MODO_SONDA,
    TAMANHO_BLOCO_ESTADO,
    EnvelopeInvalido,
    Estado,
    ler_estado,
    montar_entrada,
)
from ia.caixa.limites import LIMITES, Limites, tamanho_do_disco_de_saida


def _bloco(situacao, motivo, total, corpo, sha_certo=True, *, versao=1, magica=b"SDLKSA01",
           motivo_bruto=None):
    """Monta um bloco de estado de 4096 bytes pelo struct da seção de formatos."""
    if motivo_bruto is None:
        motivo_bruto = (motivo or "").encode("ascii")
    campos = struct.pack("<8sII32sIQ", magica, versao, situacao, motivo_bruto, total, corpo)
    sha = hashlib.sha256(campos).digest()
    if not sha_certo:
        sha = bytes([sha[0] ^ 1]) + sha[1:]
    bloco = campos + sha
    return bloco + bytes(4096 - len(bloco))


# Disco de entrada


def test_montar_entrada():
    img = montar_entrada(b"%PDF-1.7 x", LIMITES)
    assert len(img) % 512 == 0 and img[512:522] == b"%PDF-1.7 x"
    assert struct.unpack("<8sIIQIIIIQ", img[:48]) == (b"SDLKEN01", 1, 0, 10, 200, 100, 5000,
                                                       16_000_000, 2_147_483_648)
    assert img[48:512] == bytes(464)


def test_montar_entrada_completa_com_zeros():
    img = montar_entrada(b"%PDF-1.7 x", LIMITES)
    assert len(img) == 1024 and img[522:] == bytes(1024 - 522)
    assert len(montar_entrada(bytes(512), LIMITES)) == 1024
    assert len(montar_entrada(bytes(513), LIMITES)) == 1536


def test_montar_entrada_modo_sonda():
    alvos = b'{"alvos": [["169.254.169.254", 80]]}'
    img = montar_entrada(alvos, LIMITES, MODO_SONDA)
    assert struct.unpack("<8sII", img[:16]) == (b"SDLKEN01", 1, 1)
    assert img[512:512 + len(alvos)] == alvos


def test_montar_entrada_leva_os_limites_recebidos():
    lim = Limites(dpi=150, paginas_max=7, lado_max=900, pontos_max_por_pagina=810_000,
                  saida_max_bytes=12345)
    img = montar_entrada(b"%PDF-", lim)
    assert struct.unpack("<8sIIQIIIIQ", img[:48]) == (b"SDLKEN01", 1, 0, 5, 150, 7, 900,
                                                       810_000, 12345)


def test_montar_entrada_maior_que_o_limite_falha():
    with pytest.raises(ValueError):
        montar_entrada(bytes(LIMITES.entrada_max_bytes + 1), LIMITES)


def test_montar_entrada_exatamente_no_limite():
    lim = Limites(entrada_max_bytes=1024)
    assert len(montar_entrada(bytes(1024), lim)) == 1536
    with pytest.raises(ValueError):
        montar_entrada(bytes(1025), lim)


def test_montar_entrada_modo_desconhecido_falha():
    with pytest.raises(ValueError):
        montar_entrada(b"%PDF-", LIMITES, 2)


# Bloco de estado


def test_ler_estado_vazio_e_none():
    assert ler_estado(bytes(4096), LIMITES) is None


def test_ler_estado_com_sha_errado_e_none():
    assert ler_estado(_bloco(1, None, 3, 99, sha_certo=False), LIMITES) is None


def test_ler_estado_com_marca_errada_e_none():
    assert ler_estado(_bloco(1, None, 3, 99, magica=b"SDLKSA02"), LIMITES) is None


def test_ler_estado_curto_e_none():
    assert ler_estado(_bloco(1, None, 3, 99)[:91], LIMITES) is None


def test_ler_estado_pronto():
    assert ler_estado(_bloco(1, None, 3, 99), LIMITES) == Estado(1, None, 3, 99)


def test_ler_estado_recusa():
    assert ler_estado(_bloco(2, "senha_de_abertura", 0, 0), LIMITES) == Estado(
        2, "senha_de_abertura", 0, 0)


def test_ler_estado_relatorio():
    assert ler_estado(_bloco(3, None, 0, 57), LIMITES) == Estado(3, None, 0, 57)


def test_ler_estado_aceita_bytearray():
    assert ler_estado(bytearray(_bloco(1, None, 1, 35)), LIMITES) == Estado(1, None, 1, 35)


def test_ler_estado_motivo_fora_da_lista():
    with pytest.raises(EnvelopeInvalido):
        ler_estado(_bloco(2, "outro", 0, 0), LIMITES)


def test_ler_estado_motivo_com_byte_nao_ascii():
    with pytest.raises(EnvelopeInvalido):
        ler_estado(_bloco(2, None, 0, 0, motivo_bruto=b"nao_abriu\xff"), LIMITES)


def test_ler_estado_motivo_com_lixo_depois_do_zero():
    with pytest.raises(EnvelopeInvalido):
        ler_estado(_bloco(2, None, 0, 0, motivo_bruto=b"nao_abriu\x00x"), LIMITES)


def test_ler_estado_recusa_sem_motivo():
    with pytest.raises(EnvelopeInvalido):
        ler_estado(_bloco(2, None, 0, 0), LIMITES)


@pytest.mark.parametrize("situacao", [1, 3])
def test_ler_estado_motivo_fora_da_recusa(situacao):
    with pytest.raises(EnvelopeInvalido):
        ler_estado(_bloco(situacao, "nao_abriu", 1, 35), LIMITES)


@pytest.mark.parametrize("situacao", [0, 4])
def test_ler_estado_situacao_desconhecida(situacao):
    with pytest.raises(EnvelopeInvalido):
        ler_estado(_bloco(situacao, None, 3, 99), LIMITES)


def test_ler_estado_versao_desconhecida():
    with pytest.raises(EnvelopeInvalido):
        ler_estado(_bloco(1, None, 3, 99, versao=2), LIMITES)


def test_ler_estado_corpo_maior_que_o_teto():
    with pytest.raises(EnvelopeInvalido):
        ler_estado(_bloco(1, None, 3, LIMITES.saida_max_bytes + 1), LIMITES)


def test_ler_estado_corpo_no_teto():
    assert ler_estado(_bloco(1, None, 3, LIMITES.saida_max_bytes), LIMITES) == Estado(
        1, None, 3, LIMITES.saida_max_bytes)


@pytest.mark.parametrize("total,corpo", [(0, 99), (1, 0), (101, 99)])
def test_ler_estado_pronto_impossivel(total, corpo):
    with pytest.raises(EnvelopeInvalido):
        ler_estado(_bloco(1, None, total, corpo), LIMITES)


def test_magica_de_saida():
    assert MAGICA_SAIDA == b"SDLKSA01"


def test_disco_de_saida_usa_o_mesmo_bloco_de_estado():
    lim = Limites(saida_max_bytes=777)
    assert tamanho_do_disco_de_saida(lim) == TAMANHO_BLOCO_ESTADO + 777
