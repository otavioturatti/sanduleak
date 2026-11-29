"""Imagem da página: o PNG que a tela mostra, montado só com zlib e struct a partir dos pontos crus.

`decodificar_png` fica aqui, só com a biblioteca padrão: confere a assinatura, a ordem dos blocos,
o tamanho e o CRC de cada um, que nada sobra depois do IEND, e descomprime. Pillow abre só o PNG que
o módulo gerou a partir de pontos sintéticos do próprio teste, nunca um arquivo recebido.
"""
from __future__ import annotations

import ast
import functools
import io
import random
import struct
import sys
import zlib
from pathlib import Path

import pytest

from ia.comum.pontos import Cabecalho, FormatoInvalido
from ia.modulo.imagens import pontos_para_png

ASSINATURA_PNG = b"\x89PNG\r\n\x1a\n"
PASTA_DO_MODULO = Path(__file__).resolve().parents[1]
TAMANHOS = [(1, 1), (5000, 1), (1, 5000), (1654, 2339)]


@functools.lru_cache(maxsize=None)
def pontos_variados(largura: int, altura: int) -> bytes:
    """Pontos RGB fictícios e sem período, para que troca de linha ou de canal apareça."""
    return random.Random(f"pontos {largura}x{altura}").randbytes(largura * altura * 3)


def descomprimir_inteiro(dados: bytes) -> bytes:
    """Descomprime um fluxo zlib exigindo que ele termine e que nada sobre depois."""
    d = zlib.decompressobj()
    saida = d.decompress(dados) + d.flush()
    assert d.eof and d.unused_data == b"", "fluxo zlib incompleto ou com sobra"
    return saida


def blocos_png(dados: bytes) -> list[tuple[bytes, bytes]]:
    """Separa os blocos conferindo assinatura, tamanho e CRC de cada um, e que nada vem depois do IEND."""
    assert dados[:8] == ASSINATURA_PNG
    blocos = []
    pos = 8
    while pos < len(dados):
        assert pos + 12 <= len(dados), "bloco truncado"
        (tamanho,) = struct.unpack(">I", dados[pos:pos + 4])
        tipo = dados[pos + 4:pos + 8]
        conteudo = dados[pos + 8:pos + 8 + tamanho]
        assert len(conteudo) == tamanho, "bloco truncado"
        (crc,) = struct.unpack(">I", dados[pos + 8 + tamanho:pos + 12 + tamanho])
        assert crc == zlib.crc32(tipo + conteudo) & 0xFFFFFFFF, "CRC errado"
        blocos.append((tipo, conteudo))
        pos += 12 + tamanho
        if tipo == b"IEND":
            break
    assert pos == len(dados), "bytes depois do IEND"
    return blocos


def decodificar_png(dados: bytes) -> tuple[int, int, bytes]:
    """Devolve (largura, altura, pontos RGB) de um PNG RGB de 8 bits, sem entrelaçar e só com filtro 0."""
    blocos = blocos_png(dados)
    assert [tipo for tipo, _ in blocos] == [b"IHDR", b"IDAT", b"IEND"]
    ihdr, idat, iend = (conteudo for _, conteudo in blocos)
    assert len(ihdr) == 13 and iend == b""
    largura, altura, bits, cor, compressao, filtro, entrelacamento = struct.unpack(">IIBBBBB", ihdr)
    assert (bits, cor, compressao, filtro, entrelacamento) == (8, 2, 0, 0, 0)
    linhas = descomprimir_inteiro(idat)
    passo = largura * 3
    assert len(linhas) == (passo + 1) * altura
    corpo = bytearray()
    for i in range(altura):
        inicio = i * (passo + 1)
        assert linhas[inicio] == 0, "linha com filtro diferente de 0"
        corpo += linhas[inicio + 1:inicio + 1 + passo]
    return largura, altura, bytes(corpo)


@pytest.mark.parametrize("largura,altura", TAMANHOS)
def test_png_decodifica_igual(largura, altura):
    cab, corpo = Cabecalho(largura, altura, 1, 1, 200), pontos_variados(largura, altura)
    assert decodificar_png(pontos_para_png(cab, corpo)) == (largura, altura, corpo)


def test_png_blocos_exatos():
    # Assinatura, IHDR, um único IDAT com zlib nível 6 das linhas precedidas do filtro 0, IEND. Nada mais.
    corpo = bytes(range(18))

    def bloco(tipo: bytes, conteudo: bytes) -> bytes:
        crc = zlib.crc32(tipo + conteudo) & 0xFFFFFFFF
        return struct.pack(">I", len(conteudo)) + tipo + conteudo + struct.pack(">I", crc)

    linhas = b"\x00" + corpo[:9] + b"\x00" + corpo[9:]
    esperado = (ASSINATURA_PNG
                + bloco(b"IHDR", struct.pack(">IIBBBBB", 3, 2, 8, 2, 0, 0, 0))
                + bloco(b"IDAT", zlib.compress(linhas, 6))
                + bloco(b"IEND", b""))
    assert pontos_para_png(Cabecalho(3, 2, 1, 1, 150), corpo) == esperado


def test_png_deterministico_e_sem_pagina_nem_dpi():
    # Página e pontos por polegada não entram no PNG (nenhum bloco além dos três).
    corpo = pontos_variados(7, 5)
    png = pontos_para_png(Cabecalho(7, 5, 1, 1, 200), corpo)
    assert png == pontos_para_png(Cabecalho(7, 5, 1, 1, 200), corpo)
    assert png == pontos_para_png(Cabecalho(7, 5, 3, 4, 50), corpo)


def test_png_recusa_corpo_errado():
    cab = Cabecalho(3, 2, 1, 1, 200)
    certo = pontos_variados(3, 2)
    for corpo in (b"", certo[:-1], certo + b"\x00", certo * 2, certo[:6]):
        with pytest.raises(ValueError):
            pontos_para_png(cab, corpo)


@pytest.mark.parametrize("cab,motivo", [
    (Cabecalho(5001, 1, 1, 1, 200), "lado"),
    (Cabecalho(0, 1, 1, 1, 200), "lado"),
    (Cabecalho(4001, 4000, 1, 1, 200), "pontos"),
    (Cabecalho(1, 1, 1, 1, 49), "dpi"),
    (Cabecalho(1, 1, 2, 1, 200), "pagina"),
])
def test_png_recusa_cabecalho_fora_do_formato(cab, motivo):
    # O cabeçalho é conferido antes do corpo: a recusa é do formato, com o motivo do vocabulário.
    with pytest.raises(FormatoInvalido) as erro:
        pontos_para_png(cab, b"")
    assert erro.value.motivo == motivo


@pytest.mark.parametrize("largura,altura", TAMANHOS)
def test_png_abre_no_pillow(largura, altura):
    pytest.importorskip("PIL")
    from PIL import Image

    corpo = pontos_variados(largura, altura)
    with Image.open(io.BytesIO(pontos_para_png(Cabecalho(largura, altura, 1, 1, 200), corpo))) as imagem:
        imagem.load()
        assert imagem.format == "PNG" and imagem.mode == "RGB"
        assert imagem.size == (largura, altura)
        assert imagem.tobytes() == corpo


PROIBIDOS = {"subprocess", "ctypes", "multiprocessing", "os", "importlib"}


@pytest.mark.parametrize("arquivo", ["imagens.py", "copia_limpa.py"])
def test_so_biblioteca_padrao(arquivo):
    texto = (PASTA_DO_MODULO / arquivo).read_text(encoding="utf-8")
    nomes = []
    for no in ast.walk(ast.parse(texto)):
        if isinstance(no, ast.Import):
            nomes += [apelido.name for apelido in no.names]
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0, "import relativo"
            nomes.append(no.module)
        elif isinstance(no, ast.Call) and isinstance(no.func, ast.Name):
            assert no.func.id not in {"__import__", "eval", "exec", "compile", "open"}, no.func.id
    assert "ia.comum.pontos" in nomes
    for nome in nomes:
        raiz = nome.split(".")[0]
        assert nome == "ia.comum.pontos" or raiz in sys.stdlib_module_names, nome
        assert raiz not in PROIBIDOS, nome
