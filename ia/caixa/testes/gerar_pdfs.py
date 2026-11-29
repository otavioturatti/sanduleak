"""Gerador de PDFs fictícios para testar a caixa.

Tudo é gerado por código e nada é dado real: páginas só com retângulos
coloridos, sem fonte e sem texto. Os PDFs são escritos à mão, só com a
biblioteca padrão (objetos, fluxos sem compressão e tabela xref com os
deslocamentos certos); o pypdf entra só em `pdf_com_senha`, para cifrar.

`ADVERSOS` reúne os casos que a caixa precisa tratar, cada um com o esperado:
o número de páginas de uma resposta 200, ou o motivo da recusa.

Uso como programa (grava cada caso como `<nome>.pdf` e o `esperado.json`):

    python -m ia.caixa.testes.gerar_pdfs --pasta DIR
"""

import argparse
import hashlib
import io
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ia.caixa.limites import LIMITES

# Marca que nunca pode aparecer em registro nem em resposta da caixa.
MARCA = b"%SDLK-MARCA-QUE-NAO-PODE-VAZAR"

# Cor do fundo de toda página de `pdf_simples`, em 8 bits por canal. Perto dos
# cantos da página só há o fundo; os outros retângulos ficam no miolo.
COR_DE_FUNDO = (255, 204, 153)

SENHA_DE_DONO = "dono-ficticio"
SEMENTE = 20261123
TAMANHO_CORROMPIDO = 64 * 1024

_CABECA = b"%PDF-1.7\n"


# Montagem do arquivo

def _montar(objetos: list) -> bytes:
    """O arquivo PDF com os objetos 1 a n, nessa ordem; o objeto 1 é o catálogo.

    Cada item é o conteúdo do objeto, sem `n 0 obj` e `endobj`.
    """
    partes = [_CABECA, MARCA + b"\n"]
    posicao = sum(len(parte) for parte in partes)
    deslocamentos = []
    for numero, conteudo in enumerate(objetos, start=1):
        bloco = b"%d 0 obj\n" % numero + conteudo + b"\nendobj\n"
        deslocamentos.append(posicao)
        partes.append(bloco)
        posicao += len(bloco)
    quantos = len(objetos) + 1
    partes.append(b"xref\n0 %d\n0000000000 65535 f\r\n" % quantos)
    partes.extend(b"%010d 00000 n\r\n" % deslocamento for deslocamento in deslocamentos)
    partes.append(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
                  % (quantos, posicao))
    return b"".join(partes)


def _fluxo(dicionario: bytes, dados: bytes) -> bytes:
    """Um objeto de fluxo sem compressão; `dicionario` vem sem `/Length` e sem `<< >>`."""
    if dicionario:
        dicionario += b" "
    return b"<< " + dicionario + b"/Length %d >>\nstream\n" % len(dados) + dados + b"\nendstream"


def _num(valor: float) -> bytes:
    """Número para o PDF: inteiro sem casas, fração com até 4 casas."""
    texto = "%.4f" % valor
    texto = texto.rstrip("0").rstrip(".")
    return texto.encode("ascii")


def _cor(rgb: tuple) -> bytes:
    return b" ".join(_num(canal / 255) for canal in rgb)


def _ref(numero: int) -> bytes:
    return b"%d 0 R" % numero


def _catalogo_e_paginas(filhas: list) -> list:
    return [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [" + b" ".join(_ref(n) for n in filhas)
        + b"] /Count %d >>" % len(filhas),
    ]


def _caixa(largura_pt: float, altura_pt: float) -> bytes:
    return b"[0 0 " + _num(largura_pt) + b" " + _num(altura_pt) + b"]"


def _conferir_lados(largura_pt: float, altura_pt: float) -> None:
    for lado in (largura_pt, altura_pt):
        if not (isinstance(lado, (int, float)) and math.isfinite(lado) and lado > 0):
            raise ValueError(f"lado de página inválido: {lado!r}")


def _inteiro_positivo(valor, nome: str) -> None:
    if not isinstance(valor, int) or isinstance(valor, bool) or valor < 1:
        raise ValueError(f"{nome} precisa ser um inteiro de pelo menos 1: {valor!r}")


# Geradores

def pdf_simples(paginas: int = 1, largura_pt: float = 595.0, altura_pt: float = 842.0,
                rotacao: int = 0) -> bytes:
    """PDF com `paginas` páginas do mesmo tamanho, só com retângulos coloridos.

    Cada página tem o fundo em `COR_DE_FUNDO` e dois retângulos no miolo, com cor
    e posição que mudam com o número da página. `rotacao` vira `/Rotate`.
    """
    _inteiro_positivo(paginas, "paginas")
    _conferir_lados(largura_pt, altura_pt)
    if not isinstance(rotacao, int) or isinstance(rotacao, bool) or rotacao % 90:
        raise ValueError(f"rotação precisa ser múltiplo de 90: {rotacao!r}")
    caixa = _caixa(largura_pt, altura_pt)
    girar = b" /Rotate %d" % rotacao if rotacao else b""
    objetos = _catalogo_e_paginas([3 + 2 * i for i in range(paginas)])
    for indice in range(paginas):
        numero = 3 + 2 * indice
        objetos.append(b"<< /Type /Page /Parent 2 0 R /MediaBox " + caixa + girar
                       + b" /Resources << >> /Contents " + _ref(numero + 1) + b" >>")
        objetos.append(_fluxo(b"", _desenho(indice + 1, largura_pt, altura_pt)))
    return _montar(objetos)


def _desenho(pagina: int, largura: float, altura: float) -> bytes:
    """Fundo inteiro e dois retângulos entre 25% e 75% de cada lado."""
    miolo = (63 + (pagina * 37) % 160, 40 + (pagina * 71) % 120, 90 + (pagina * 53) % 140)
    passo = (pagina - 1) % 5
    linhas = [
        b"q",
        _cor(COR_DE_FUNDO) + b" rg",
        b"0 0 " + _num(largura) + b" " + _num(altura) + b" re f",
        _cor(miolo) + b" rg",
        b" ".join(_num(v) for v in (largura * 0.25, altura * 0.25, largura * 0.5, altura * 0.5))
        + b" re f",
        _cor((20, 40, 110)) + b" rg",
        b" ".join(_num(v) for v in (largura * (0.3 + 0.08 * passo), altura * 0.3,
                                     largura * 0.06, altura * 0.06)) + b" re f",
        b"Q",
    ]
    return b"\n".join(linhas) + b"\n"


def pdf_sem_paginas() -> bytes:
    """PDF bem formado com a árvore de páginas vazia (`/Count 0`)."""
    return _montar(_catalogo_e_paginas([]))


def pdf_corrompido(semente: int = SEMENTE) -> bytes:
    """`%PDF-1.7`, a linha da `MARCA` e bytes pseudoaleatórios, sem estrutura nenhuma: 64
    KiB depois do cabeçalho, contando a marca.

    Os bytes vêm do SHA-256 em modo contador sobre a semente: o mesmo arquivo em
    qualquer versão do Python.
    """
    blocos = []
    for contador in range(TAMANHO_CORROMPIDO // 32):
        blocos.append(hashlib.sha256(b"sdlk-corrompido:%d:%d" % (semente, contador)).digest())
    marca = MARCA + b"\n"
    return _CABECA + marca + b"".join(blocos)[:TAMANHO_CORROMPIDO - len(marca)]


def pdf_que_demora(niveis: int = 7, copias: int = 10) -> bytes:
    """Uma página A4 que leva muito tempo para renderizar.

    Formulários aninhados: a página desenha o formulário 1 `copias` vezes, cada
    formulário desenha o seguinte `copias` vezes, e o último (a folha) pinta a
    página inteira. São `copias ** niveis` pinturas da página (10 milhões no
    padrão), num arquivo de poucos KiB.
    """
    _inteiro_positivo(niveis, "niveis")
    _inteiro_positivo(copias, "copias")
    largura, altura = 595.0, 842.0
    caixa = _caixa(largura, altura)
    primeiro = 5                              # objeto do formulário 1

    def chamar(nivel: int) -> tuple:
        recursos = b"<< /XObject << /F%d " % nivel + _ref(primeiro + nivel - 1) + b" >> >>"
        return recursos, b"q /F%d Do Q\n" % nivel * copias

    objetos = _catalogo_e_paginas([3])
    recursos, conteudo = chamar(1)
    objetos.append(b"<< /Type /Page /Parent 2 0 R /MediaBox " + caixa
                   + b" /Resources " + recursos + b" /Contents 4 0 R >>")
    objetos.append(_fluxo(b"", conteudo))
    for nivel in range(1, niveis + 1):
        if nivel < niveis:
            recursos, conteudo = chamar(nivel + 1)
        else:
            recursos = b"<< >>"
            conteudo = (_cor((40, 90, 200)) + b" rg 0 0 " + _num(largura) + b" " + _num(altura)
                        + b" re f\n")
        objetos.append(_fluxo(b"/Type /XObject /Subtype /Form /BBox " + caixa
                              + b" /Resources " + recursos, conteudo))
    return _montar(objetos)


def pdf_com_senha(base: bytes, senha_de_abertura: str) -> bytes:
    """`base` cifrado com RC4 de 128 bits e a senha de dono `dono-ficticio`.

    Com `senha_de_abertura` vazia, o arquivo abre sem senha e a senha de dono só
    restringe permissões (imprimir pode; copiar, alterar e anotar não).

    A `MARCA` vai numa linha de comentário anexada depois do `%%EOF`: o pypdf cifra os
    textos do documento (a marca da base, nos metadados, não ficaria em claro), e no fim
    ela não muda nenhum deslocamento da tabela xref.
    """
    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import UserAccessPermissions as Permissao

    escritor = PdfWriter(clone_from=PdfReader(io.BytesIO(base)))
    negadas = (Permissao.MODIFY | Permissao.EXTRACT | Permissao.ADD_OR_MODIFY
               | Permissao.FILL_FORM_FIELDS | Permissao.EXTRACT_TEXT_AND_GRAPHICS
               | Permissao.ASSEMBLE_DOC)
    escritor.encrypt(user_password=senha_de_abertura, owner_password=SENHA_DE_DONO,
                     permissions_flag=Permissao.all() & ~negadas, algorithm="RC4-128")
    saida = io.BytesIO()
    escritor.write(saida)
    return saida.getvalue() + MARCA + b"\n"


def _entrada_grande_demais() -> bytes:
    """`%PDF-1.7`, a linha da `MARCA` e zeros até um byte acima do limite de entrada."""
    inicio = _CABECA + MARCA + b"\n"
    return inicio + bytes(LIMITES.entrada_max_bytes + 1 - len(inicio))


def nao_e_pdf() -> bytes:
    """Texto sem a marca `%PDF-`, com a linha da `MARCA` (que não é a marca de PDF)."""
    return "isto não é um PDF\n".encode() + MARCA + b"\n"


# Casos adversos

@dataclass(frozen=True)
class Caso:
    gerar: Callable[[], bytes]
    esperado: int | str          # páginas de uma resposta 200, ou o motivo da recusa


ADVERSOS: dict[str, Caso] = {
    "uma_pagina": Caso(lambda: pdf_simples(1), 1),
    "tres_paginas": Caso(lambda: pdf_simples(3, 612, 792), 3),
    "girada": Caso(lambda: pdf_simples(1, rotacao=90), 1),
    "senha_de_permissao": Caso(lambda: pdf_com_senha(pdf_simples(2), ""), 2),
    "senha_de_abertura": Caso(lambda: pdf_com_senha(pdf_simples(1), "abrir-ficticio"),
                              "senha_de_abertura"),
    "paginas_100": Caso(lambda: pdf_simples(100, 72, 72), 100),
    "paginas_101": Caso(lambda: pdf_simples(101, 72, 72), "paginas_demais"),
    "pagina_no_limite": Caso(lambda: pdf_simples(1, 1800, 1152), 1),
    "pagina_gigante": Caso(lambda: pdf_simples(1, 14400, 14400), "pagina_grande_demais"),
    "saida_demais": Caso(lambda: pdf_simples(100, 1800, 1152), "grande_demais"),
    "corrompido": Caso(pdf_corrompido, "nao_abriu"),
    "sem_paginas": Caso(pdf_sem_paginas, "nao_abriu"),
    "demora": Caso(pdf_que_demora, "tempo_esgotado"),
    "nao_e_pdf": Caso(nao_e_pdf, "tipo_nao_aceito"),
    "entrada_grande_demais": Caso(_entrada_grande_demais, "grande_demais"),
}


def gerar_adversos(pasta: Path) -> dict[str, int | str]:
    """Grava cada caso como `<nome>.pdf` em `pasta`, e o `esperado.json`."""
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    esperado = {}
    for nome, caso in ADVERSOS.items():
        (pasta / (nome + ".pdf")).write_bytes(caso.gerar())
        esperado[nome] = caso.esperado
    texto = json.dumps(esperado, ensure_ascii=False, indent=1) + "\n"
    (pasta / "esperado.json").write_text(texto, encoding="utf-8")
    return esperado


def principal(argv: list) -> int:
    leitor = argparse.ArgumentParser(prog="python -m ia.caixa.testes.gerar_pdfs",
                                     description="Grava os PDFs fictícios adversos e o esperado.json.")
    leitor.add_argument("--pasta", required=True, type=Path, help="pasta de destino")
    argumentos = leitor.parse_args(argv)
    esperado = gerar_adversos(argumentos.pasta)
    for nome, valor in esperado.items():
        tamanho = (argumentos.pasta / (nome + ".pdf")).stat().st_size
        print("%s %d %s" % (nome, tamanho, valor))
    print("ADVERSOS %d" % len(esperado))
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
