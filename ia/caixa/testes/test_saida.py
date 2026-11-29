"""Testes da conferência da saída no hospedeiro (Tarefa 5).

O disco de saída é montado com as funções do programa de dentro
(`cabecalho_do_quadro` e `bloco_de_estado`), e o hospedeiro só aceita o que
`ia.comum.pontos` e as conferências de `saida.py` aceitam. Tudo ou nada.
"""

import errno
import hashlib
import io
import os

import pytest

from ia.caixa.dentro import dentro
from ia.caixa.dentro.dentro import bloco_de_estado
from ia.caixa.hospedeiro import saida as modulo_saida
from ia.caixa.hospedeiro.saida import Valido, _LeitorLimitado, validar_saida
from ia.caixa.limites import LIMITES, Limites
from ia.caixa.recusas import MOTIVOS, Recusa
from ia.comum import pontos


def _saida(tmp_path, bloco, corpo, resto=b""):
    """Grava `saida.img` com o bloco de estado, o corpo e o que vier depois da região."""
    caminho = tmp_path / "saida.img"
    caminho.write_bytes(bytes(bloco) + bytes(corpo) + bytes(resto))
    return caminho


def _quadro(largura, altura, pagina, total, dpi=200):
    return (dentro.cabecalho_do_quadro(largura, altura, pagina, total, dpi)
            + bytes(largura * altura * 3))


def _pronto(tmp_path, corpo, total, resto=b""):
    return _saida(tmp_path, bloco_de_estado(1, None, total, len(corpo)), corpo, resto)


def _motivo(caminho, lim=LIMITES):
    with pytest.raises(Recusa) as erro:
        validar_saida(caminho, lim)
    return erro.value.motivo


def _ler_quadros_sem_conferir(fluxo):
    """Imita `pontos.ler_quadros` sem as conferências de sequência, de corpo e de sobra.

    Serve para mostrar que as conferências do próprio `saida.py` funcionam sozinhas.
    """
    while True:
        bruto = fluxo.read(pontos.TAMANHO_CABECALHO)
        if not bruto:
            return
        cab = pontos.ler_cabecalho(bruto)
        yield cab, fluxo.read(pontos.tamanho_do_corpo(cab))


# Os casos do plano


def test_quadro_de_dentro_bate_com_pontos():
    cab = pontos.Cabecalho(1654, 2339, 1, 3, 200)
    assert pontos.montar_cabecalho(*cab) == dentro.cabecalho_do_quadro(1654, 2339, 1, 3, 200)
    assert pontos.ler_cabecalho(dentro.cabecalho_do_quadro(1654, 2339, 1, 3, 200)) == cab


def test_pronto_valido(tmp_path):
    corpo = _quadro(2, 1, 1, 2) + _quadro(2, 1, 2, 2)
    v = validar_saida(_saida(tmp_path, bloco_de_estado(1, None, 2, len(corpo)), corpo), LIMITES)
    assert v == Valido(2, 4096, len(corpo), hashlib.sha256(corpo).hexdigest())


def test_sem_estado(tmp_path):
    assert _motivo(_saida(tmp_path, bytes(4096), _quadro(2, 1, 1, 1))) == "nao_abriu"


@pytest.mark.parametrize("motivo", MOTIVOS)
def test_recusa_repassa_o_motivo(tmp_path, motivo):
    assert _motivo(_saida(tmp_path, bloco_de_estado(2, motivo, 0, 0), b"")) == motivo


def test_recusa_de_senha_de_abertura(tmp_path):
    caminho = _saida(tmp_path, bloco_de_estado(2, "senha_de_abertura", 0, 0), b"")
    assert _motivo(caminho) == "senha_de_abertura"


def test_relatorio_no_modo_abrir(tmp_path):
    relatorio = b'{"versao": 1, "tentativas": []}'
    caminho = _saida(tmp_path, bloco_de_estado(3, None, 0, len(relatorio)), relatorio)
    assert _motivo(caminho) == "nao_abriu"


def test_relatorio_com_quadros_validos_no_modo_abrir(tmp_path):
    """Mesmo com quadros perfeitos no corpo, a situação 3 não é resposta do modo abrir."""
    corpo = _quadro(2, 1, 1, 1)
    caminho = _saida(tmp_path, bloco_de_estado(3, None, 1, len(corpo)), corpo)
    assert _motivo(caminho) == "nao_abriu"


def test_quadro_truncado(tmp_path):
    corpo = _quadro(2, 1, 1, 2) + _quadro(2, 1, 2, 2)[:-1]
    assert _motivo(_pronto(tmp_path, corpo, 2)) == "nao_abriu"


@pytest.mark.parametrize("total_do_estado", [1, 3])
def test_total_diferente_do_estado(tmp_path, total_do_estado):
    corpo = _quadro(2, 1, 1, 2) + _quadro(2, 1, 2, 2)
    assert _motivo(_pronto(tmp_path, corpo, total_do_estado)) == "nao_abriu"


def test_paginas_fora_de_ordem(tmp_path):
    corpo = _quadro(2, 1, 2, 2) + _quadro(2, 1, 1, 2)
    assert _motivo(_pronto(tmp_path, corpo, 2)) == "nao_abriu"


def test_dpi_diferente(tmp_path):
    corpo = _quadro(2, 1, 1, 1, dpi=150)
    assert _motivo(_pronto(tmp_path, corpo, 1)) == "nao_abriu"
    assert _motivo(_pronto(tmp_path, _quadro(2, 1, 1, 1), 1), Limites(dpi=150)) == "nao_abriu"


@pytest.mark.parametrize("largura,altura", [(11, 1), (1, 11)])
def test_lado_acima_do_teto(tmp_path, largura, altura):
    corpo = _quadro(largura, altura, 1, 1)
    assert _motivo(_pronto(tmp_path, corpo, 1), Limites(lado_max=10)) == "pagina_grande_demais"


def test_bytes_sobrando(tmp_path):
    corpo = _quadro(2, 1, 1, 2) + _quadro(2, 1, 2, 2) + b"\x00"
    assert _motivo(_pronto(tmp_path, corpo, 2)) == "nao_abriu"


def test_reservado_diferente_de_zero(tmp_path):
    corpo = bytearray(_quadro(2, 1, 1, 1))
    corpo[18] = 1
    assert _motivo(_pronto(tmp_path, corpo, 1)) == "nao_abriu"


def test_corpo_declarado_acima_do_teto(tmp_path):
    corpo = _quadro(2, 1, 1, 1)
    caminho = _pronto(tmp_path, corpo, 1)
    assert _motivo(caminho, Limites(saida_max_bytes=len(corpo) - 1)) == "nao_abriu"
    assert validar_saida(caminho, Limites(saida_max_bytes=len(corpo))).tamanho == len(corpo)
    grande = _saida(tmp_path, bloco_de_estado(1, None, 1, LIMITES.saida_max_bytes + 1), corpo)
    assert _motivo(grande) == "nao_abriu"


def test_paginas_acima_do_maximo(tmp_path):
    corpo = _quadro(2, 1, 1, 2) + _quadro(2, 1, 2, 2)
    assert _motivo(_pronto(tmp_path, corpo, 2), Limites(paginas_max=1)) == "nao_abriu"


# Casos a mais


def test_tres_paginas_de_tamanhos_diferentes(tmp_path):
    corpo = _quadro(3, 2, 1, 3) + _quadro(1, 1, 2, 3) + _quadro(4, 5, 3, 3)
    v = validar_saida(_pronto(tmp_path, corpo, 3), LIMITES)
    assert v == Valido(3, 4096, len(corpo), hashlib.sha256(corpo).hexdigest())


def test_sha256_e_so_da_regiao_declarada(tmp_path):
    """Depois da região vem o resto do disco esparso: não entra no SHA-256 nem é lido."""
    primeiro = bytearray(_quadro(3, 2, 1, 1))
    for i in range(pontos.TAMANHO_CABECALHO, len(primeiro)):
        primeiro[i] = i % 251
    primeiro = bytes(primeiro)
    for resto in (bytes(8192), _quadro(2, 1, 1, 1), b"\xff" * 100):
        v = validar_saida(_pronto(tmp_path, primeiro, 1, resto), LIMITES)
        assert v == Valido(1, 4096, len(primeiro), hashlib.sha256(primeiro).hexdigest())


def test_corpo_declarado_menor_que_os_quadros(tmp_path):
    """O leitor limitado não passa da região, mesmo com o resto do quadro logo depois."""
    corpo = _quadro(2, 1, 1, 2) + _quadro(2, 1, 2, 2)
    caminho = _saida(tmp_path, bloco_de_estado(1, None, 2, len(corpo) - 1), corpo)
    assert _motivo(caminho) == "nao_abriu"


def test_corpo_declarado_maior_que_o_arquivo(tmp_path):
    corpo = _quadro(2, 1, 1, 2) + _quadro(2, 1, 2, 2)
    caminho = _saida(tmp_path, bloco_de_estado(1, None, 2, len(corpo) + 10), corpo)
    assert _motivo(caminho) == "nao_abriu"


@pytest.mark.parametrize("tamanho", [0, 50, 91, 92, 4095])
def test_arquivo_curto_e_sem_estado(tmp_path, tamanho):
    """Arquivo que acaba antes dos 4096 bytes do bloco de estado, mesmo com os 92 úteis certos."""
    caminho = tmp_path / "saida.img"
    caminho.write_bytes(bloco_de_estado(1, None, 1, 38)[:tamanho])
    assert _motivo(caminho) == "nao_abriu"


def test_recusa_com_bloco_de_estado_incompleto(tmp_path):
    """Os 92 bytes úteis de uma recusa estão certos, mas o bloco de 4096 não está inteiro."""
    caminho = tmp_path / "saida.img"
    caminho.write_bytes(bloco_de_estado(2, "paginas_demais", 0, 0)[:92])
    assert _motivo(caminho) == "nao_abriu"


def test_recusa_com_arquivo_de_4096_bytes(tmp_path):
    caminho = _saida(tmp_path, bloco_de_estado(2, "paginas_demais", 0, 0), b"")
    assert caminho.stat().st_size == 4096
    assert _motivo(caminho) == "paginas_demais"


def test_estado_com_sha_errado(tmp_path):
    corpo = _quadro(2, 1, 1, 1)
    bloco = bytearray(bloco_de_estado(1, None, 1, len(corpo)))
    bloco[60] ^= 1
    assert _motivo(_saida(tmp_path, bloco, corpo)) == "nao_abriu"


@pytest.mark.parametrize("posicao", [92, 100, 4095])
def test_bloco_de_estado_com_lixo_depois_do_sha(tmp_path, posicao):
    corpo = _quadro(2, 1, 1, 1)
    bloco = bytearray(bloco_de_estado(1, None, 1, len(corpo)))
    bloco[posicao] = 1
    assert _motivo(_saida(tmp_path, bloco, corpo)) == "nao_abriu"


def test_area_acima_do_teto(tmp_path):
    corpo = _quadro(5, 3, 1, 1)
    lim = Limites(pontos_max_por_pagina=14)
    assert _motivo(_pronto(tmp_path, corpo, 1), lim) == "pagina_grande_demais"
    assert validar_saida(_pronto(tmp_path, corpo, 1), Limites(pontos_max_por_pagina=15)).total_paginas == 1


def test_no_teto_exato_passa(tmp_path):
    corpo = _quadro(10, 10, 1, 1)
    lim = Limites(lado_max=10, pontos_max_por_pagina=100)
    assert validar_saida(_pronto(tmp_path, corpo, 1), lim).tamanho == len(corpo)


def test_pagina_grande_na_segunda_pagina(tmp_path):
    corpo = _quadro(2, 1, 1, 2) + _quadro(11, 1, 2, 2)
    assert _motivo(_pronto(tmp_path, corpo, 2), Limites(lado_max=10)) == "pagina_grande_demais"


def test_pagina_grande_com_outro_defeito_e_nao_abriu(tmp_path):
    """Só o tamanho errado é `pagina_grande_demais`; com dpi errado junto, é `nao_abriu`."""
    corpo = _quadro(11, 1, 1, 1, dpi=150)
    assert _motivo(_pronto(tmp_path, corpo, 1), Limites(lado_max=10)) == "nao_abriu"


def test_lado_acima_do_teto_de_pontos_e_nao_abriu(tmp_path):
    """Acima do teto absoluto de `pontos` (5000), o próprio `pontos` recusa o formato."""
    corpo = _quadro(5001, 1, 1, 1)
    assert _motivo(_pronto(tmp_path, corpo, 1)) == "nao_abriu"


def test_assinatura_errada(tmp_path):
    corpo = bytearray(_quadro(2, 1, 1, 1))
    corpo[0:8] = b"SDLKPX02"
    assert _motivo(_pronto(tmp_path, corpo, 1)) == "nao_abriu"


def test_quadro_de_outro_documento_no_meio(tmp_path):
    corpo = _quadro(2, 1, 1, 2) + _quadro(2, 1, 2, 3)
    assert _motivo(_pronto(tmp_path, corpo, 2)) == "nao_abriu"


def test_pagina_repetida(tmp_path):
    corpo = _quadro(2, 1, 1, 2) + _quadro(2, 1, 1, 2)
    assert _motivo(_pronto(tmp_path, corpo, 2)) == "nao_abriu"


def test_faltam_paginas(tmp_path):
    corpo = _quadro(2, 1, 1, 2)
    assert _motivo(_pronto(tmp_path, corpo, 2)) == "nao_abriu"


# As conferências próprias de saida.py, sem as de pontos.ler_quadros por trás


def test_cabecalho_remontado_diferente_e_nao_abriu(tmp_path, monkeypatch):
    corpo = _quadro(2, 1, 1, 1)
    monkeypatch.setattr(pontos, "montar_cabecalho", lambda *campos: bytes(32))
    assert _motivo(_pronto(tmp_path, corpo, 1)) == "nao_abriu"


def test_posicao_conferida_sem_pontos(tmp_path, monkeypatch):
    corpo = _quadro(2, 1, 2, 2) + _quadro(2, 1, 1, 2)
    monkeypatch.setattr(pontos, "ler_quadros", _ler_quadros_sem_conferir)
    assert _motivo(_pronto(tmp_path, corpo, 2)) == "nao_abriu"


def test_tamanho_do_corpo_conferido_sem_pontos(tmp_path, monkeypatch):
    corpo = _quadro(2, 1, 1, 1)[:-1]
    monkeypatch.setattr(pontos, "ler_quadros", _ler_quadros_sem_conferir)
    assert _motivo(_pronto(tmp_path, corpo, 1)) == "nao_abriu"


def test_numero_de_paginas_conferido_sem_pontos(tmp_path, monkeypatch):
    corpo = _quadro(2, 1, 1, 2)
    monkeypatch.setattr(pontos, "ler_quadros", _ler_quadros_sem_conferir)
    assert _motivo(_pronto(tmp_path, corpo, 2)) == "nao_abriu"


def test_sem_conferencia_de_pontos_o_documento_certo_passa(tmp_path, monkeypatch):
    corpo = _quadro(2, 1, 1, 2) + _quadro(3, 1, 2, 2)
    monkeypatch.setattr(pontos, "ler_quadros", _ler_quadros_sem_conferir)
    v = validar_saida(_pronto(tmp_path, corpo, 2), LIMITES)
    assert v == Valido(2, 4096, len(corpo), hashlib.sha256(corpo).hexdigest())


# Link simbólico no lugar do disco de saída


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="sistema sem O_NOFOLLOW")
def test_link_no_lugar_do_disco_de_saida(tmp_path):
    real = tmp_path / "real.img"
    corpo = _quadro(2, 1, 1, 1)
    real.write_bytes(bloco_de_estado(1, None, 1, len(corpo)) + corpo)
    assert validar_saida(real, LIMITES).total_paginas == 1
    link = tmp_path / "saida.img"
    os.symlink(real, link)
    assert _motivo(link) == "nao_abriu"


def test_abre_com_o_nofollow_quando_existe(tmp_path, monkeypatch):
    """Em qualquer sistema: a abertura leva O_NOFOLLOW e o erro de link vira `nao_abriu`."""
    corpo = _quadro(2, 1, 1, 1)
    caminho = _pronto(tmp_path, corpo, 1)
    bandeira = 0x40000000
    monkeypatch.setattr(os, "O_NOFOLLOW", bandeira, raising=False)
    pedidos = []

    def abrir_espiao(caminho_aberto, bandeiras, *resto, **nomeados):
        pedidos.append(bandeiras)
        raise OSError(errno.ELOOP, "link simbolico")

    monkeypatch.setattr(modulo_saida.os, "open", abrir_espiao)
    assert _motivo(caminho) == "nao_abriu"
    assert len(pedidos) == 1 and pedidos[0] & bandeira and pedidos[0] & (os.O_WRONLY | os.O_RDWR) == 0


def test_arquivo_inexistente_nao_vira_recusa(tmp_path):
    with pytest.raises(FileNotFoundError):
        validar_saida(tmp_path / "nao-existe.img", LIMITES)


# O leitor limitado


def test_leitor_limitado_nao_passa_do_limite():
    leitor = _LeitorLimitado(io.BytesIO(b"abcdefgh"), 5)
    assert leitor.read(3) == b"abc"
    assert leitor.read(10) == b"de"
    assert leitor.read(1) == b""
    assert leitor.lidos == 5
    assert leitor.sha256() == hashlib.sha256(b"abcde").hexdigest()


def test_leitor_limitado_guarda_os_proximos_bytes():
    leitor = _LeitorLimitado(io.BytesIO(b"abcdefgh"), 8)
    leitor.read(1)
    leitor.guardar_proximos(4)
    leitor.read(2)
    leitor.read(5)
    assert leitor.guardado == b"bcde"


@pytest.mark.parametrize("tamanho", [None, -1])
def test_leitor_limitado_nao_le_sem_tamanho(tamanho):
    leitor = _LeitorLimitado(io.BytesIO(b"abc"), 3)
    with pytest.raises(ValueError):
        leitor.read(tamanho)
