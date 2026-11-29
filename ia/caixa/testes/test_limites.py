"""Testes dos limites e dos motivos de recusa da caixa."""

import pytest

from ia.caixa.limites import LIMITES, Limites, tamanho_do_disco_de_saida
from ia.caixa.recusas import MOTIVOS, Recusa


def test_limites_iniciais():
    assert Limites() == Limites(200, 52_428_800, 100, 5000, 16_000_000, 2_147_483_648,
                                120.0, 512, 128, 1, 2, 4)


def test_limites_respeitam_o_formato():
    assert LIMITES.lado_max <= 5000 and LIMITES.pontos_max_por_pagina <= 16_000_000
    assert LIMITES.paginas_max <= 100 and 50 <= LIMITES.dpi <= 600


def test_limites_sao_imutaveis():
    with pytest.raises(AttributeError):
        LIMITES.dpi = 300


def test_tamanho_do_disco_de_saida():
    assert tamanho_do_disco_de_saida(LIMITES) == 4096 + 2_147_483_648
    assert tamanho_do_disco_de_saida(Limites(saida_max_bytes=1000)) == 5096


def test_motivos_exatos():
    assert MOTIVOS == ("tipo_nao_aceito", "grande_demais", "senha_de_abertura", "paginas_demais",
                       "pagina_grande_demais", "tempo_esgotado", "memoria_esgotada", "nao_abriu")


def test_recusa_com_motivo_desconhecido_falha():
    with pytest.raises(ValueError):
        Recusa("outro")


@pytest.mark.parametrize("motivo", MOTIVOS)
def test_recusa_guarda_o_motivo(motivo):
    r = Recusa(motivo)
    assert r.motivo == motivo and str(r) == motivo
    assert isinstance(r, Exception)


def test_marcas_sao_skipif_com_motivo():
    # As marcas dos testes que só rodam na nuvem (Linux, poppler, root, KVM).
    from ia.caixa.testes import marcas

    for nome in ("requer_linux", "requer_poppler", "requer_root", "requer_kvm"):
        marca = getattr(marcas, nome)
        assert marca.mark.name == "skipif"
        assert isinstance(marca.mark.args[0], bool)
        assert marca.mark.kwargs["reason"]
