"""Imagem da página: os pontos crus de um quadro viram o PNG que a tela mostra.

O PNG é escrito do zero a partir dos pontos que saíram da caixa; nada do arquivo recebido é lido
aqui. Poucos bytes de estrutura, fáceis de auditar: assinatura, IHDR (RGB de 8 bits, sem
entrelaçar), um único IDAT com as linhas precedidas do filtro 0 e comprimidas com zlib nível 6, e
IEND. Nenhum outro bloco: sem texto, sem data, sem resolução. A mesma entrada dá os mesmos bytes.

Só biblioteca padrão e `ia.comum.pontos`.
"""
from __future__ import annotations

import struct
import zlib

from ia.comum.pontos import CANAIS, Cabecalho, tamanho_do_corpo

ASSINATURA = b"\x89PNG\r\n\x1a\n"
NIVEL_DE_COMPRESSAO = 6

_PROFUNDIDADE = 8
_TIPO_DE_COR_RGB = 2


def _bloco(tipo: bytes, conteudo: bytes) -> tuple[bytes, ...]:
    """Partes de um bloco PNG: tamanho, tipo, conteúdo e CRC-32 de tipo mais conteúdo."""
    crc = zlib.crc32(conteudo, zlib.crc32(tipo)) & 0xFFFFFFFF
    return struct.pack(">I", len(conteudo)), tipo, conteudo, struct.pack(">I", crc)


def pontos_para_png(cabecalho: Cabecalho, corpo: bytes) -> bytes:
    """Monta o PNG de uma página a partir do cabeçalho e do corpo de um quadro "pontos crus v1".

    Cabeçalho fora do formato levanta `FormatoInvalido`; corpo de tamanho diferente de
    largura x altura x 3, `ValueError`. As mensagens levam só tamanhos.
    """
    tamanho = tamanho_do_corpo(cabecalho)
    if len(corpo) != tamanho:
        raise ValueError(f"corpo com {len(corpo)} bytes, esperados {tamanho}")
    largura, altura = cabecalho.largura, cabecalho.altura
    passo = largura * CANAIS

    # Cada linha ganha um byte de filtro 0 na frente; o bytearray já nasce zerado.
    linhas = bytearray((passo + 1) * altura)
    vista = memoryview(corpo)
    for i in range(altura):
        inicio = i * (passo + 1) + 1
        linhas[inicio:inicio + passo] = vista[i * passo:(i + 1) * passo]
    del vista

    ihdr = struct.pack(">IIBBBBB", largura, altura, _PROFUNDIDADE, _TIPO_DE_COR_RGB, 0, 0, 0)
    idat = zlib.compress(linhas, NIVEL_DE_COMPRESSAO)
    del linhas
    return b"".join((ASSINATURA, *_bloco(b"IHDR", ihdr), *_bloco(b"IDAT", idat), *_bloco(b"IEND", b"")))
