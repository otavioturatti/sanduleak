"""Cópia limpa (D72): PDF novo montado só com zlib a partir dos pontos crus que saíram da caixa.

`ler_pdf` fica aqui, só com a biblioteca padrão: confere o cabeçalho, o fim, a tabela xref (cada
deslocamento cai no começo do objeto certo e os objetos cobrem o arquivo sem sobra nem buraco), o
trailer, a árvore de páginas, os dicionários exatos de cada objeto, e descomprime cada imagem.
PyMuPDF abre só o PDF que o módulo gerou a partir de pontos sintéticos do próprio teste, nunca um
arquivo recebido.
"""
from __future__ import annotations

import functools
import random
import re
import zlib
from typing import NamedTuple

import pytest

from ia.comum.pontos import Cabecalho, FormatoInvalido
from ia.modulo.copia_limpa import montar_pdf

CABECALHO_PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
PROIBIDOS = (b"/Font", b"/JavaScript", b"/JS", b"/OpenAction", b"/AA", b"/EmbeddedFile", b"/URI",
             b"/Annots", b"/AcroForm")
NOMES_PERMITIDOS = frozenset({
    b"/Type", b"/Catalog", b"/Pages", b"/Kids", b"/Count", b"/Page", b"/Parent", b"/MediaBox",
    b"/Resources", b"/XObject", b"/Im0", b"/Contents", b"/Subtype", b"/Image", b"/Width", b"/Height",
    b"/ColorSpace", b"/DeviceRGB", b"/BitsPerComponent", b"/Filter", b"/FlateDecode", b"/Length",
    b"/Size", b"/Root",
})
CHAVES_DA_IMAGEM = {"/Type", "/Subtype", "/Width", "/Height", "/ColorSpace", "/BitsPerComponent", "/Filter", "/Length"}


@functools.lru_cache(maxsize=None)
def pontos_variados(largura: int, altura: int) -> bytes:
    """Pontos RGB fictícios e sem período, para que troca de linha ou de canal apareça."""
    return random.Random(f"pontos {largura}x{altura}").randbytes(largura * altura * 3)


def duas_paginas() -> list[tuple[Cabecalho, bytes]]:
    return [(Cabecalho(1654, 2339, 1, 2, 200), pontos_variados(1654, 2339)),
            (Cabecalho(40, 56, 2, 2, 50), pontos_variados(40, 56))]


def paginas_pequenas(total: int) -> list[tuple[Cabecalho, bytes]]:
    return [(Cabecalho(9 + n, 4 + n, n, total, 150), pontos_variados(9 + n, 4 + n)) for n in range(1, total + 1)]


def descomprimir_inteiro(dados: bytes) -> bytes:
    """Descomprime um fluxo zlib exigindo que ele termine e que nada sobre depois."""
    d = zlib.decompressobj()
    saida = d.decompress(dados) + d.flush()
    assert d.eof and d.unused_data == b"", "fluxo zlib incompleto ou com sobra"
    return saida


# Leitor mínimo, só para o que o módulo escreve: dicionários, listas, nomes, números e referências.

class Ref(NamedTuple):
    numero: int


_TOKEN = re.compile(rb"<<|>>|\[|\]|/[A-Za-z0-9]+|\d+(?:\.\d+)?|R| +")
_INTEIRO = re.compile(rb"\d+")


def _tokens(texto: bytes) -> list[bytes]:
    saida, pos = [], 0
    while pos < len(texto):
        m = _TOKEN.match(texto, pos)
        assert m, f"token inesperado na posicao {pos}"
        if m.group().strip():
            saida.append(m.group())
        pos = m.end()
    return saida


def _valor(toks: list[bytes], i: int):
    t = toks[i]
    if t == b"<<":
        dic, i = {}, i + 1
        while toks[i] != b">>":
            assert toks[i].startswith(b"/"), "chave que não é nome"
            chave = toks[i].decode()
            assert chave not in dic, "chave repetida"
            dic[chave], i = _valor(toks, i + 1)
        return dic, i + 1
    if t == b"[":
        lista, i = [], i + 1
        while toks[i] != b"]":
            v, i = _valor(toks, i)
            lista.append(v)
        return lista, i + 1
    if t.startswith(b"/"):
        return t.decode(), i + 1
    if _INTEIRO.fullmatch(t) and toks[i + 1:i + 3] == [b"0", b"R"]:
        return Ref(int(t)), i + 3
    assert t not in (b">>", b"]", b"R"), "fechamento solto"
    return (float(t) if b"." in t else int(t)), i + 1


def _dicionario(texto: bytes) -> dict:
    toks = _tokens(texto)
    dic, fim = _valor(toks, 0)
    assert isinstance(dic, dict) and fim == len(toks), "sobra depois do dicionário"
    return dic


def _fim_do_dicionario(dados: bytes, inicio: int) -> int:
    assert dados.startswith(b"<<", inicio)
    profundidade = 0
    for m in re.finditer(rb"<<|>>", dados[inicio:inicio + 4096]):
        profundidade += 1 if m.group() == b"<<" else -1
        if profundidade == 0:
            return inicio + m.end()
    raise AssertionError("dicionário sem fim")


def ler_objetos(dados: bytes) -> tuple[dict[int, tuple[dict, bytes | None]], bytes]:
    """Lê o arquivo pela xref. Devolve {número: (dicionário, fluxo)} e o arquivo sem os fluxos."""
    assert dados.startswith(CABECALHO_PDF)
    fim = re.search(rb"startxref\n(\d+)\n%%EOF\n\Z", dados)
    assert fim, "fim do arquivo fora do formato"
    pos_xref = int(fim.group(1))
    m = re.compile(rb"xref\n0 (\d+)\n").match(dados, pos_xref)
    assert m, "startxref não aponta para a xref"
    quantos = int(m.group(1))
    pos = m.end()
    assert dados[pos:pos + 20] == b"0000000000 65535 f \n"
    deslocamentos = {}
    for numero in range(1, quantos):
        entrada = re.fullmatch(rb"(\d{10}) 00000 n \n", dados[pos + 20 * numero:pos + 20 * (numero + 1)])
        assert entrada, f"entrada {numero} da xref fora do formato"
        deslocamentos[numero] = int(entrada.group(1))
    pos += 20 * quantos
    assert dados[pos:] == b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (quantos, pos_xref)

    objetos, trechos, fluxos = {}, [], []
    for numero, inicio in deslocamentos.items():
        abertura = b"%d 0 obj\n" % numero
        assert dados.startswith(abertura, inicio), f"deslocamento do objeto {numero} errado"
        p = inicio + len(abertura)
        fim_dic = _fim_do_dicionario(dados, p)
        dic = _dicionario(dados[p:fim_dic])
        p = fim_dic
        fluxo = None
        if dados.startswith(b"\nstream\n", p):
            p += len(b"\nstream\n")
            tamanho = dic["/Length"]
            assert isinstance(tamanho, int)
            fluxo = dados[p:p + tamanho]
            fluxos.append((p, p + tamanho))
            p += tamanho
            assert dados.startswith(b"\nendstream", p), "/Length não bate com o fluxo"
            p += len(b"\nendstream")
        assert dados.startswith(b"\nendobj\n", p)
        p += len(b"\nendobj\n")
        objetos[numero] = (dic, fluxo)
        trechos.append((inicio, p))
    trechos.sort()
    assert trechos[0][0] == len(CABECALHO_PDF), "algo entre o cabeçalho e o primeiro objeto"
    for (_, fim_a), (inicio_b, _) in zip(trechos, trechos[1:]):
        assert fim_a == inicio_b, "algo entre dois objetos"
    assert trechos[-1][1] == pos_xref, "algo entre o último objeto e a xref"

    estrutura, anterior = [], 0
    for a, b in sorted(fluxos):
        estrutura.append(dados[anterior:a])
        anterior = b
    estrutura.append(dados[anterior:])
    return objetos, b"".join(estrutura)


def ler_pdf(dados: bytes) -> list[dict]:
    """Uma entrada por página, na ordem de /Kids: medidas, imagem descomprimida, fluxos crus."""
    objetos, _ = ler_objetos(dados)
    assert objetos[1] == ({"/Type": "/Catalog", "/Pages": Ref(2)}, None)
    arvore, fluxo = objetos[2]
    assert fluxo is None and set(arvore) == {"/Type", "/Kids", "/Count"} and arvore["/Type"] == "/Pages"
    filhos = arvore["/Kids"]
    assert arvore["/Count"] == len(filhos) >= 1
    usados = {1, 2}
    lidas = []
    for filho in filhos:
        pagina, fluxo = objetos[filho.numero]
        assert fluxo is None
        assert set(pagina) == {"/Type", "/Parent", "/MediaBox", "/Resources", "/Contents"}
        assert pagina["/Type"] == "/Page" and pagina["/Parent"] == Ref(2)
        x0, y0, largura_pt, altura_pt = pagina["/MediaBox"]
        assert (x0, y0) == (0, 0)
        assert pagina["/Resources"] == {"/XObject": {"/Im0": pagina["/Resources"]["/XObject"]["/Im0"]}}
        ref_imagem = pagina["/Resources"]["/XObject"]["/Im0"]
        imagem, fluxo_imagem = objetos[ref_imagem.numero]
        assert set(imagem) == CHAVES_DA_IMAGEM
        assert (imagem["/Type"], imagem["/Subtype"], imagem["/ColorSpace"], imagem["/BitsPerComponent"],
                imagem["/Filter"]) == ("/XObject", "/Image", "/DeviceRGB", 8, "/FlateDecode")
        largura, altura = imagem["/Width"], imagem["/Height"]
        corpo = descomprimir_inteiro(fluxo_imagem)
        assert len(corpo) == largura * altura * 3
        dic_conteudo, conteudo = objetos[pagina["/Contents"].numero]
        assert dic_conteudo == {"/Length": len(conteudo)}
        desenho = re.fullmatch(rb"q (\d+(?:\.\d+)?) 0 0 (\d+(?:\.\d+)?) 0 0 cm /Im0 Do Q", conteudo)
        assert desenho, "conteúdo da página fora do formato"
        assert (float(desenho.group(1)), float(desenho.group(2))) == (largura_pt, altura_pt)
        usados |= {filho.numero, ref_imagem.numero, pagina["/Contents"].numero}
        lidas.append({"mediabox": (largura_pt, altura_pt), "imagem": (largura, altura, corpo),
                      "fluxo_imagem": fluxo_imagem, "conteudo": conteudo})
    assert set(objetos) == usados, "objeto que nenhuma página usa"
    return lidas


def test_pdf_estrutura_e_tamanho():
    paginas = [(Cabecalho(1654, 2339, 1, 2, 200), pontos_variados(1654, 2339)), (Cabecalho(40, 56, 2, 2, 50), pontos_variados(40, 56))]
    lidas = ler_pdf(montar_pdf(iter(paginas)))
    assert [p["mediabox"] for p in lidas] == [(595.44, 842.04), (57.6, 80.64)]
    assert [p["imagem"] for p in lidas] == [(1654, 2339, paginas[0][1]), (40, 56, paginas[1][1])]


def test_pdf_cabecalho_fluxos_e_numeracao_exatos():
    paginas = paginas_pequenas(3)
    pdf = montar_pdf(paginas)
    assert pdf.startswith(CABECALHO_PDF) and pdf.endswith(b"\n%%EOF\n")
    objetos, _ = ler_objetos(pdf)
    assert objetos[2][0]["/Kids"] == [Ref(3), Ref(6), Ref(9)] and objetos[2][0]["/Count"] == 3
    lidas = ler_pdf(pdf)
    for k, ((cab, corpo), lida) in enumerate(zip(paginas, lidas), start=1):
        assert objetos[3 * k][0]["/Resources"]["/XObject"]["/Im0"] == Ref(3 * k + 1)
        assert objetos[3 * k][0]["/Contents"] == Ref(3 * k + 2)
        assert lida["fluxo_imagem"] == zlib.compress(corpo, 6)
    assert [p["conteudo"] for p in lidas] == [b"q 4.8 0 0 2.4 0 0 cm /Im0 Do Q",
                                              b"q 5.28 0 0 2.88 0 0 cm /Im0 Do Q",
                                              b"q 5.76 0 0 3.36 0 0 cm /Im0 Do Q"]


@pytest.mark.parametrize("largura,altura,dpi,texto_l,texto_a", [
    (1654, 2339, 200, b"595.44", b"842.04"),
    (40, 56, 50, b"57.6", b"80.64"),
    (200, 3, 72, b"200", b"3"),
    (1, 1, 600, b"0.12", b"0.12"),
    (7, 11, 70, b"7.2", b"11.3143"),
    (1, 1, 51, b"1.4118", b"1.4118"),
    (1, 3, 256, b"0.2813", b"0.8438"),
    (1241, 1754, 150, b"595.68", b"841.92"),
])
def test_pdf_medidas_com_ate_quatro_casas(largura, altura, dpi, texto_l, texto_a):
    # Conta só com inteiros; a quarta casa arredonda para cima a partir da metade; sem zeros à direita.
    pdf = montar_pdf([(Cabecalho(largura, altura, 1, 1, dpi), bytes(largura * altura * 3))])
    assert b"/MediaBox [0 0 %s %s]" % (texto_l, texto_a) in pdf
    assert ler_pdf(pdf)[0]["conteudo"] == b"q %s 0 0 %s 0 0 cm /Im0 Do Q" % (texto_l, texto_a)


def test_pdf_abre_no_pymupdf():
    fitz = pytest.importorskip("fitz")
    paginas = duas_paginas()
    pdf = montar_pdf(paginas)
    fitz.TOOLS.mupdf_warnings()
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        assert doc.page_count == 2 and not doc.is_repaired and not doc.is_encrypted
        for pagina, (cab, corpo), (largura_pt, altura_pt) in zip(doc, paginas, [(595.44, 842.04), (57.6, 80.64)]):
            assert abs(pagina.rect.x0) <= 0.01 and abs(pagina.rect.y0) <= 0.01
            assert abs(pagina.rect.width - largura_pt) <= 0.01 and abs(pagina.rect.height - altura_pt) <= 0.01
            imagens = pagina.get_images(full=True)
            assert len(imagens) == 1
            xref, _, largura, altura = imagens[0][:4]
            assert (largura, altura) == (cab.largura, cab.altura)
            pixmap = fitz.Pixmap(doc, xref)
            assert (pixmap.n, pixmap.alpha) == (3, 0)
            assert pixmap.samples == corpo
            retangulos = pagina.get_image_rects(xref)
            assert len(retangulos) == 1
            assert all(abs(a - b) <= 0.01 for a, b in zip(retangulos[0], pagina.rect))
            assert pagina.get_text() == ""
    assert fitz.TOOLS.mupdf_warnings() == ""


def test_pdf_deterministico():
    paginas = paginas_pequenas(4)
    pdf = montar_pdf(paginas)
    assert montar_pdf(paginas) == pdf
    assert montar_pdf(iter(paginas)) == pdf
    assert montar_pdf(par for par in paginas) == pdf
    assert montar_pdf(tuple(paginas)) == pdf


def test_pdf_consome_o_iteravel_uma_vez():
    class UmaVez:
        def __init__(self, paginas):
            self.paginas, self.chamadas = paginas, 0

        def __iter__(self):
            self.chamadas += 1
            assert self.chamadas == 1, "iterável consumido duas vezes"
            return iter(self.paginas)

    paginas = paginas_pequenas(3)
    fonte = UmaVez(paginas)
    assert montar_pdf(fonte) == montar_pdf(paginas)
    assert fonte.chamadas == 1


def test_pdf_vazio_recusado():
    for vazio in ([], (), iter([]), (par for par in [])):
        with pytest.raises(ValueError):
            montar_pdf(vazio)


@pytest.mark.parametrize("sequencia", [
    [(2, 2), (1, 2)],
    [(1, 3), (3, 3), (2, 3)],
    [(1, 2), (1, 2)],
    [(2, 2)],
    [(1, 2)],
    [(1, 3), (2, 3)],
    [(1, 2), (2, 3)],
    [(1, 1), (1, 1)],
    [(1, 1), (2, 2)],
])
def test_pdf_paginas_fora_da_ordem_recusadas(sequencia):
    paginas = [(Cabecalho(3, 2, p, t, 150), pontos_variados(3, 2)) for p, t in sequencia]
    with pytest.raises(ValueError):
        montar_pdf(paginas)


def test_pdf_recusa_corpo_errado_e_cabecalho_fora_do_formato():
    certo = pontos_variados(3, 2)
    for corpo in (b"", certo[:-1], certo + b"\x00"):
        with pytest.raises(ValueError):
            montar_pdf([(Cabecalho(3, 2, 1, 1, 150), corpo)])
    with pytest.raises(ValueError):
        montar_pdf([(Cabecalho(3, 2, 1, 2, 150), certo), (Cabecalho(3, 2, 2, 2, 150), certo[:-3])])
    with pytest.raises(FormatoInvalido):
        montar_pdf([(Cabecalho(3, 2, 1, 1, 49), certo)])


def test_pdf_falha_da_fonte_passa_adiante():
    # O comandante relê os quadros da guarda num gerador: se a releitura falhar, nada de PDF pela metade.
    def fonte():
        yield Cabecalho(3, 2, 1, 2, 150), pontos_variados(3, 2)
        raise FormatoInvalido("truncado")

    with pytest.raises(FormatoInvalido):
        montar_pdf(fonte())


def test_pdf_sem_nada_alem_de_imagens():
    # Os fluxos de imagem são bytes comprimidos e podem conter qualquer sequência: a conferência é
    # feita na estrutura (o arquivo sem os fluxos), e o conteúdo de cada página já é conferido inteiro.
    paginas = [(Cabecalho(300, 400, 1, 2, 150), pontos_variados(300, 400)), (Cabecalho(40, 56, 2, 2, 50), pontos_variados(40, 56))]
    pdf = montar_pdf(paginas)
    _, estrutura = ler_objetos(pdf)
    for proibido in PROIBIDOS:
        assert proibido not in estrutura, proibido
    assert set(re.findall(rb"/[A-Za-z0-9]+", estrutura)) <= NOMES_PERMITIDOS
    assert b"/Info" not in estrutura and b"Date" not in estrutura and b"(" not in estrutura
    assert len(ler_pdf(pdf)) == 2
