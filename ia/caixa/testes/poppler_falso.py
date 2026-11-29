"""Poppler falso para os testes do programa de dentro.

Devolve saídas prontas do `pdfinfo` e um fluxo PPM pronto do `pdftoppm`, e anota
cada chamada em `chamadas`. Os textos imitam o formato do `pdfinfo` do poppler
22.02; a Tarefa 4 confere o formato contra o programa de verdade.
"""

import io

from ia.caixa.dentro.dentro import Saida


def texto_info(paginas: int, encriptado: str = "no", antes: str = "") -> str:
    """Saída do `pdfinfo <pdf>` de um documento com `paginas` páginas."""
    return ("Producer:       gerador ficticio\n"
            + antes
            + "Tagged:         no\n"
            "UserProperties: no\n"
            "Suspects:       no\n"
            "Form:           none\n"
            "JavaScript:     no\n"
            f"Pages:          {paginas}\n"
            f"Encrypted:      {encriptado}\n"
            "Page size:      595 x 842 pts (A4)\n"
            "Page rot:       0\n"
            "File size:      1234 bytes\n"
            "Optimized:      no\n"
            "PDF version:    1.7\n")


def texto_caixas(paginas, origem=(0.0, 0.0)) -> str:
    """Saída do `pdfinfo -box -f 1 -l N <pdf>`.

    `paginas` é uma lista de (largura, altura, rotação), em pontos tipográficos.
    """
    x0, y0 = origem
    linhas = ["Producer:       gerador ficticio\n",
              f"Pages:          {len(paginas)}\n",
              "Encrypted:      no\n"]
    for numero, (largura, altura, rotacao) in enumerate(paginas, start=1):
        linhas.append(f"Page {numero:4d} size: {largura:g} x {altura:g} pts\n")
        linhas.append(f"Page {numero:4d} rot:  {rotacao}\n")
    for numero, (largura, altura, _) in enumerate(paginas, start=1):
        caixa = f"{x0:8.2f} {y0:8.2f} {x0 + largura:8.2f} {y0 + altura:8.2f}\n"
        for nome in ("MediaBox: ", "CropBox:  ", "BleedBox: ", "TrimBox:  ", "ArtBox:   "):
            linhas.append(f"Page {numero:4d} {nome}{caixa}")
    linhas.append("File size:      1234 bytes\n")
    return "".join(linhas)


def ppm(largura: int, altura: int, valor: int = 0) -> bytes:
    """Uma página PPM como o `pdftoppm` escreve, com todos os bytes iguais a `valor`."""
    return b"P6\n%d %d\n255\n" % (largura, altura) + bytes([valor]) * (largura * altura * 3)


class RenderFalso:
    def __init__(self, ppm: bytes, codigo: int) -> None:
        self.fluxo = io.BytesIO(ppm)
        self.codigo = codigo
        self.parado = False
        self.esperado = False

    def esperar(self) -> int:
        self.esperado = True
        return self.codigo

    def parar(self) -> None:
        self.parado = True


class PopplerFalso:
    """Imita `dentro.Poppler`.

    `oom` é a sequência de valores de `oom_mortos()`, um por chamada; esgotada,
    repete o último.
    """

    def __init__(self, info: Saida | None = None, caixas: Saida | None = None,
                 ppm: bytes = b"", codigo_render: int = 0, oom=(0, 0)) -> None:
        self._info = info
        self._caixas = caixas
        self._ppm = ppm
        self._codigo_render = codigo_render
        self._oom = list(oom)
        self.chamadas = []
        self.render = None

    def info(self, caminho: str) -> Saida:
        self.chamadas.append(("info", caminho))
        if self._info is None:
            raise AssertionError("pdfinfo não era esperado")
        return self._info

    def caixas(self, caminho: str, n: int) -> Saida:
        self.chamadas.append(("caixas", caminho, n))
        if self._caixas is None:
            raise AssertionError("pdfinfo -box não era esperado")
        return self._caixas

    def renderizar(self, caminho: str, dpi: int) -> RenderFalso:
        self.chamadas.append(("renderizar", caminho, dpi))
        self.render = RenderFalso(self._ppm, self._codigo_render)
        return self.render

    def oom_mortos(self) -> int:
        self.chamadas.append(("oom_mortos",))
        if len(self._oom) > 1:
            return self._oom.pop(0)
        return self._oom[0]
