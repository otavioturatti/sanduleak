"""Formato "pontos crus v1": a única definição, importada pela caixa, pela leitura e pela ingestão.

Cada página é um quadro: um cabeçalho de 32 bytes seguido do corpo.

    struct.pack("<8sIIBBHIII", b"SDLKPX01", largura, altura, 3, 8, 0, pagina, total, dpi)

O corpo tem largura x altura x 3 bytes RGB, linhas de cima para baixo, sem preenchimento.
Um documento é a sequência de quadros das páginas 1, 2, ..., total, sem nada depois.

Isto é fronteira de segurança: tudo o que não for exatamente o formato é recusado com
`FormatoInvalido`, que traz em `motivo` uma palavra curta do vocabulário em `MOTIVOS`.
As mensagens levam só tamanhos e contagens, nunca conteúdo.

Só biblioteca padrão e Python 3.10 ou mais novo: o hospedeiro da caixa importa este
arquivo no python3 do Ubuntu 22.04.
"""
from __future__ import annotations

import operator
import struct
from typing import BinaryIO, Iterator, NamedTuple

TAMANHO_CABECALHO = 32
MAGICA = b"SDLKPX01"
LADO_MAXIMO = 5000
PONTOS_MAXIMOS = 16_000_000
PAGINAS_MAXIMAS = 100
DPI_MINIMO = 50
DPI_MAXIMO = 600

CANAIS = 3
BITS = 8

MOTIVOS = frozenset({
    "assinatura", "canais", "bits", "reservado", "lado", "pontos", "total",
    "pagina", "dpi", "truncado", "sobra", "sequencia", "vazio", "faltam_paginas",
})

_ESTRUTURA = struct.Struct("<8sIIBBHIII")
assert _ESTRUTURA.size == TAMANHO_CABECALHO


class FormatoInvalido(ValueError):
    """Bytes que não são exatamente "pontos crus v1". `motivo` é um dos `MOTIVOS`."""

    def __init__(self, motivo: str, detalhe: str = "") -> None:
        super().__init__(motivo, detalhe)
        self.motivo = motivo
        self.detalhe = detalhe

    def __str__(self) -> str:
        if self.detalhe:
            return f"{self.motivo}: {self.detalhe}"
        return self.motivo


class Cabecalho(NamedTuple):
    largura: int
    altura: int
    pagina: int
    total_paginas: int
    dpi: int


def _conferir(largura: int, altura: int, pagina: int, total_paginas: int, dpi: int) -> None:
    """Confere os tetos dos campos numéricos. Levanta `FormatoInvalido`."""
    if not (1 <= largura <= LADO_MAXIMO and 1 <= altura <= LADO_MAXIMO):
        raise FormatoInvalido("lado", f"largura {largura}, altura {altura}, teto {LADO_MAXIMO}")
    if largura * altura > PONTOS_MAXIMOS:
        raise FormatoInvalido("pontos", f"{largura * altura} pontos, teto {PONTOS_MAXIMOS}")
    if not (1 <= total_paginas <= PAGINAS_MAXIMAS):
        raise FormatoInvalido("total", f"total {total_paginas}, teto {PAGINAS_MAXIMAS}")
    if not (1 <= pagina <= total_paginas):
        raise FormatoInvalido("pagina", f"pagina {pagina} de {total_paginas}")
    if not (DPI_MINIMO <= dpi <= DPI_MAXIMO):
        raise FormatoInvalido("dpi", f"dpi {dpi}, faixa {DPI_MINIMO} a {DPI_MAXIMO}")


def _inteiros(valores) -> tuple:
    """Converte para int sem aceitar float nem texto (TypeError é erro de uso, não de formato)."""
    return tuple(operator.index(v) for v in valores)


def montar_cabecalho(largura: int, altura: int, pagina: int, total_paginas: int, dpi: int) -> bytes:
    """Monta os 32 bytes do cabeçalho, conferindo os tetos.

    Só os cinco inteiros; quem tem um `Cabecalho` chama `montar_cabecalho(*cab)`.
    Valor fora do formato levanta `FormatoInvalido`; argumento que não é inteiro, `TypeError`.
    """
    valores = _inteiros((largura, altura, pagina, total_paginas, dpi))
    _conferir(*valores)
    larg, alt, pag, tot, dpi_ = valores
    return _ESTRUTURA.pack(MAGICA, larg, alt, CANAIS, BITS, 0, pag, tot, dpi_)


def ler_cabecalho(dados: bytes) -> Cabecalho:
    """Lê e confere o cabeçalho nos 32 primeiros bytes de `dados`.

    Menos de 32 bytes é `truncado`. Bytes depois do 32º são ignorados.
    """
    bloco = bytes(dados[:TAMANHO_CABECALHO])[:TAMANHO_CABECALHO]
    if len(bloco) < TAMANHO_CABECALHO:
        raise FormatoInvalido("truncado", f"cabecalho com {len(bloco)} de {TAMANHO_CABECALHO} bytes")
    magica, largura, altura, canais, bits, reservado, pagina, total, dpi = _ESTRUTURA.unpack(bloco)
    if magica != MAGICA:
        raise FormatoInvalido("assinatura")
    if canais != CANAIS:
        raise FormatoInvalido("canais", f"{canais} canais")
    if bits != BITS:
        raise FormatoInvalido("bits", f"{bits} bits")
    if reservado != 0:
        raise FormatoInvalido("reservado", f"campo reservado {reservado}")
    _conferir(largura, altura, pagina, total, dpi)
    return Cabecalho(largura, altura, pagina, total, dpi)


def tamanho_do_corpo(cab: Cabecalho) -> int:
    """Bytes do corpo do quadro: largura x altura x 3. Confere os tetos do cabeçalho antes."""
    largura, altura, pagina, total_paginas, dpi = _inteiros(cab)
    _conferir(largura, altura, pagina, total_paginas, dpi)
    return largura * altura * CANAIS


def _ler_ate(fluxo: BinaryIO, n: int) -> bytes:
    """Repete `fluxo.read` até ter `n` bytes ou chegar ao fim. Devolve o que conseguiu."""
    pedacos = []
    falta = n
    while falta > 0:
        pedaco = fluxo.read(falta)
        if not pedaco:
            break
        if len(pedaco) > falta:
            raise FormatoInvalido("sobra", "o fluxo devolveu mais bytes do que o pedido")
        pedacos.append(pedaco)
        falta -= len(pedaco)
    return b"".join(pedacos)


def ler_quadros(fluxo: BinaryIO) -> Iterator[tuple[Cabecalho, bytes]]:
    """Lê um documento inteiro do fluxo, um quadro por vez, e devolve (cabeçalho, corpo).

    Só um quadro fica na memória de cada vez. Confere páginas 1, 2, 3 em sequência, total
    constante e, depois da página igual ao total, que o fluxo acabou.

    Como a leitura é preguiçosa, uma recusa pode vir depois de páginas já entregues, e a
    conferência de bytes sobrando só roda quando o iterador acaba. Quem consome esgota o
    iterador antes de usar qualquer quadro e, se vier `FormatoInvalido`, descarta o documento
    inteiro, inclusive as páginas que já recebeu.
    """
    total = None
    esperada = 1
    while True:
        bloco = _ler_ate(fluxo, TAMANHO_CABECALHO)
        if not bloco:
            if total is None:
                raise FormatoInvalido("vazio", "fluxo sem nenhum byte")
            raise FormatoInvalido("faltam_paginas", f"chegaram {esperada - 1} de {total} paginas")
        cab = ler_cabecalho(bloco)
        if total is None:
            total = cab.total_paginas
        if cab.pagina != esperada or cab.total_paginas != total:
            raise FormatoInvalido(
                "sequencia",
                f"esperada pagina {esperada} de {total}, veio {cab.pagina} de {cab.total_paginas}",
            )
        tamanho = tamanho_do_corpo(cab)
        corpo = _ler_ate(fluxo, tamanho)
        if len(corpo) != tamanho:
            raise FormatoInvalido("truncado", f"corpo da pagina {cab.pagina} com {len(corpo)} de {tamanho} bytes")
        yield cab, corpo
        del corpo
        if cab.pagina == total:
            break
        esperada += 1
    if fluxo.read(1) != b"":
        raise FormatoInvalido("sobra", f"bytes depois da pagina {total} de {total}")
