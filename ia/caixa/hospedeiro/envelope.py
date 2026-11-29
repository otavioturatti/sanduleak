"""Envelope entre o hospedeiro e a máquina virtual.

Disco de entrada (`entrada.img`), escrito pelo hospedeiro:
    bytes 0 a 47: struct "<8sIIQIIIIQ" com marca, versão, modo, tamanho do conteúdo,
                  dpi, páginas, lado, pontos por página e teto de saída;
    bytes 48 a 511: zero;
    byte 512 em diante: o conteúdo, depois zeros até múltiplo de 512.

Bloco de estado, nos primeiros 4096 bytes do disco de saída (`saida.img`), escrito
só pelo programa de dentro:
    bytes 0 a 59: struct "<8sII32sIQ" com marca, versão, situação, motivo,
                  total de páginas e bytes do corpo;
    bytes 60 a 91: SHA-256 dos bytes 0 a 59;
    bytes 92 a 4095: zero.
"""

import hashlib
import struct
from dataclasses import dataclass

from ia.caixa.limites import Limites
from ia.caixa.recusas import MOTIVOS

MAGICA_ENTRADA = b"SDLKEN01"
MAGICA_SAIDA = b"SDLKSA01"
VERSAO_ENVELOPE = 1
TAMANHO_BLOCO_ENTRADA = 512
TAMANHO_BLOCO_ESTADO = 4096

MODO_ABRIR = 0
MODO_SONDA = 1

PRONTO = 1
RECUSA = 2
RELATORIO = 3

_CABECALHO_ENTRADA = struct.Struct("<8sIIQIIIIQ")   # 48 bytes
_CAMPOS_ESTADO = struct.Struct("<8sII32sIQ")        # 60 bytes
_TAMANHO_SHA = 32
_TAMANHO_ESTADO_UTIL = _CAMPOS_ESTADO.size + _TAMANHO_SHA   # 92 bytes


class EnvelopeInvalido(Exception):
    """Bloco de estado com marca e SHA-256 certos, mas com um campo impossível."""


@dataclass(frozen=True)
class Estado:
    situacao: int
    motivo: str | None
    total_paginas: int
    bytes_corpo: int


def montar_entrada(conteudo: bytes, lim: Limites, modo: int = MODO_ABRIR) -> bytes:
    """Monta a imagem do disco de entrada com o conteúdo e os limites de `lim`."""
    if not isinstance(conteudo, (bytes, bytearray)):
        raise TypeError("o conteúdo do disco de entrada precisa ser bytes")
    if modo not in (MODO_ABRIR, MODO_SONDA):
        raise ValueError(f"modo do disco de entrada desconhecido: {modo!r}")
    tamanho = len(conteudo)
    if tamanho > lim.entrada_max_bytes:
        raise ValueError("conteúdo maior que o limite de entrada")
    cabecalho = _CABECALHO_ENTRADA.pack(
        MAGICA_ENTRADA, VERSAO_ENVELOPE, modo, tamanho, lim.dpi, lim.paginas_max,
        lim.lado_max, lim.pontos_max_por_pagina, lim.saida_max_bytes)
    reservado = bytes(TAMANHO_BLOCO_ENTRADA - len(cabecalho))
    sobra = tamanho % TAMANHO_BLOCO_ENTRADA
    preenchimento = bytes(TAMANHO_BLOCO_ENTRADA - sobra) if sobra else b""
    return b"".join((cabecalho, reservado, conteudo, preenchimento))


def ler_estado(bloco: bytes, lim: Limites) -> Estado | None:
    """Lê o bloco de estado do disco de saída.

    Devolve None quando a marca ou o SHA-256 não batem (o bloco ainda não foi
    escrito por inteiro). Levanta `EnvelopeInvalido` quando batem e um campo é
    impossível.
    """
    if len(bloco) < _TAMANHO_ESTADO_UTIL:
        return None
    campos = bytes(bloco[:_CAMPOS_ESTADO.size])
    sha = bytes(bloco[_CAMPOS_ESTADO.size:_TAMANHO_ESTADO_UTIL])
    if campos[:len(MAGICA_SAIDA)] != MAGICA_SAIDA:
        return None
    if hashlib.sha256(campos).digest() != sha:
        return None

    _, versao, situacao, motivo_bruto, total_paginas, bytes_corpo = _CAMPOS_ESTADO.unpack(campos)
    if versao != VERSAO_ENVELOPE:
        raise EnvelopeInvalido(f"versão do envelope desconhecida: {versao}")
    if situacao not in (PRONTO, RECUSA, RELATORIO):
        raise EnvelopeInvalido(f"situação desconhecida: {situacao}")
    if bytes_corpo > lim.saida_max_bytes:
        raise EnvelopeInvalido("corpo declarado acima do teto de saída")

    motivo = None
    if situacao == RECUSA:
        motivo = _ler_motivo(motivo_bruto)
    elif motivo_bruto != bytes(len(motivo_bruto)):
        raise EnvelopeInvalido("motivo preenchido fora da situação de recusa")

    if situacao == PRONTO:
        if not 1 <= total_paginas <= lim.paginas_max:
            raise EnvelopeInvalido("total de páginas impossível para um documento pronto")
        if bytes_corpo == 0:
            raise EnvelopeInvalido("documento pronto sem corpo")

    return Estado(situacao, motivo, total_paginas, bytes_corpo)


def _ler_motivo(motivo_bruto: bytes) -> str:
    try:
        motivo = motivo_bruto.rstrip(b"\x00").decode("ascii")
    except UnicodeDecodeError:
        raise EnvelopeInvalido("motivo de recusa fora de ASCII") from None
    if motivo not in MOTIVOS:
        raise EnvelopeInvalido("motivo de recusa fora da lista")
    return motivo
