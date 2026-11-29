"""Cópia limpa (D72): um PDF novo montado só com os pontos crus que saíram da caixa.

O arquivo recebido nunca segue adiante e nada dele é lido aqui. Cada página vira uma imagem RGB
comprimida com zlib e um fluxo de conteúdo que só desenha essa imagem na página inteira. Nada
além disso: sem texto, sem fonte, sem anotação, sem ação, sem /Info, sem data. A mesma entrada dá
os mesmos bytes.

Estrutura (PDF 1.4), na ordem do arquivo:

    %PDF-1.4 e a linha de bytes altos
    objeto 1        catálogo
    objeto 2        árvore de páginas, com /Kids e /Count
    objeto 3k       página k, /MediaBox [0 0 L A], L = largura x 72 / dpi, A = altura x 72 / dpi
    objeto 3k + 1   imagem da página k, /FlateDecode com zlib nível 6
    objeto 3k + 2   conteúdo da página k: "q L 0 0 A 0 0 cm /Im0 Do Q"
    xref com deslocamentos de 10 dígitos, trailer, startxref e %%EOF

Só biblioteca padrão e `ia.comum.pontos`.
"""
from __future__ import annotations

import zlib
from typing import Iterable

from ia.comum.pontos import Cabecalho, tamanho_do_corpo

CABECALHO = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
NIVEL_DE_COMPRESSAO = 6

_CASAS = 4
_DESLOCAMENTO_MAXIMO = 10 ** 10 - 1


def _medida(pontos: int, dpi: int) -> bytes:
    """`pontos` x 72 / `dpi`, em pontos tipográficos, com até 4 casas e sem zeros à direita.

    Conta só com inteiros, para não depender de arredondamento de ponto flutuante: a quarta casa
    arredonda para cima a partir da metade.
    """
    escala = 10 ** _CASAS
    quociente, resto = divmod(pontos * 72 * escala, dpi)
    if 2 * resto >= dpi:
        quociente += 1
    inteiro, fracao = divmod(quociente, escala)
    return f"{inteiro}.{fracao:0{_CASAS}d}".rstrip("0").rstrip(".").encode("ascii")


def montar_pdf(paginas: Iterable[tuple[Cabecalho, bytes]]) -> bytes:
    """Monta a cópia limpa a partir dos pares (cabeçalho, corpo) na ordem das páginas.

    Serve uma lista (o simulador) ou um gerador que relê os quadros da guarda (o comandante): o
    iterável é consumido uma vez, e só uma página crua fica na memória de cada vez. Nenhuma
    página, páginas fora da sequência 1, 2, 3, total que muda no meio, páginas faltando no fim ou
    corpo de tamanho errado levantam `ValueError` (cabeçalho fora do formato, `FormatoInvalido`).
    As mensagens levam só números.
    """
    montadas: list[tuple[bytes, bytes, int, int, bytes]] = []
    total = None
    for cabecalho, corpo in paginas:
        tamanho = tamanho_do_corpo(cabecalho)
        esperada = len(montadas) + 1
        if total is None:
            total = cabecalho.total_paginas
        if cabecalho.pagina != esperada or cabecalho.total_paginas != total:
            raise ValueError(f"esperada pagina {esperada} de {total}, "
                             f"veio {cabecalho.pagina} de {cabecalho.total_paginas}")
        if len(corpo) != tamanho:
            raise ValueError(f"corpo da pagina {esperada} com {len(corpo)} bytes, esperados {tamanho}")
        montadas.append((_medida(cabecalho.largura, cabecalho.dpi), _medida(cabecalho.altura, cabecalho.dpi),
                         cabecalho.largura, cabecalho.altura, zlib.compress(corpo, NIVEL_DE_COMPRESSAO)))
        del corpo  # solta a página crua antes de pedir a próxima
    if not montadas:
        raise ValueError("nenhuma pagina")
    if len(montadas) != total:
        raise ValueError(f"chegaram {len(montadas)} de {total} paginas")

    partes: list[bytes] = [CABECALHO]
    deslocamentos: list[int] = []
    posicao = len(CABECALHO)

    def objeto(*pedacos: bytes) -> None:
        nonlocal posicao
        deslocamentos.append(posicao)
        for pedaco in pedacos:
            partes.append(pedaco)
            posicao += len(pedaco)

    objeto(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    filhos = b" ".join(b"%d 0 R" % (3 * k) for k in range(1, len(montadas) + 1))
    objeto(b"2 0 obj\n<< /Type /Pages /Kids [%s] /Count %d >>\nendobj\n" % (filhos, len(montadas)))
    for k, (largura_pt, altura_pt, largura, altura, imagem) in enumerate(montadas, start=1):
        n_pagina, n_imagem, n_conteudo = 3 * k, 3 * k + 1, 3 * k + 2
        objeto(b"%d 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %s %s] "
               b"/Resources << /XObject << /Im0 %d 0 R >> >> /Contents %d 0 R >>\nendobj\n"
               % (n_pagina, largura_pt, altura_pt, n_imagem, n_conteudo))
        objeto(b"%d 0 obj\n<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
               b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n"
               % (n_imagem, largura, altura, len(imagem)),
               imagem, b"\nendstream\nendobj\n")
        conteudo = b"q %s 0 0 %s 0 0 cm /Im0 Do Q" % (largura_pt, altura_pt)
        objeto(b"%d 0 obj\n<< /Length %d >>\nstream\n" % (n_conteudo, len(conteudo)),
               conteudo, b"\nendstream\nendobj\n")

    if posicao > _DESLOCAMENTO_MAXIMO:
        raise ValueError("copia limpa grande demais para a xref")
    quantos = len(deslocamentos) + 1
    partes.append(b"xref\n0 %d\n0000000000 65535 f \n" % quantos)
    partes.extend(b"%010d 00000 n \n" % d for d in deslocamentos)
    partes.append(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (quantos, posicao))
    return b"".join(partes)
