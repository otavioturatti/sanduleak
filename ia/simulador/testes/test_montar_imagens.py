"""Montagem das imagens e da cópia limpa (Tarefa 10): os quadros da caixa viram PNG e cópia limpa no acervo.

Tudo fictício, criado no tmp_path: o acervo sai do apoio.montagem (Tarefa 8) e os quadros são
bytes falsos (b"p1"), lidos por funções falsas que entram por parâmetro. Nenhum teste lê poc/,
quadros/ nem ia/simulador/acervo/, e nenhum usa as funções de verdade de ia.comum.pontos ou ia.modulo.
"""
import ast
import hashlib
import shutil
import sys
import types
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from ia.simulador.material import Acervo, carregar_acervo
from ia.simulador.montar_dados import (DPI_DO_SERVICO, TETO_DOS_QUADROS, MontagemInvalida, Resumo, montar_imagens,
                                       principal)
from ia.simulador.testes.apoio import Montagem, editar, gravar_json, ler, montagem

PNG = b"\x89PNG\r\n\x1a\n"
VERSAO_DA_CAIXA = "caixa-teste"


def sha256(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


# Funções falsas: ler_quadros separa o conteúdo por b"|" (cada pedaço é uma página).

def ler_quadros_falso(fluxo):
    pedacos = fluxo.read().split(b"|")
    for i, pedaco in enumerate(pedacos, start=1):
        yield SimpleNamespace(pagina=i, total_paginas=len(pedacos)), pedaco


def pontos_para_png_falso(cabecalho, corpo):
    return PNG + corpo


@dataclass
class Cenario:
    acervo: Path
    quadros: Path
    sha: dict
    falsas: dict
    chamadas_pdf: list
    m: Montagem


def gravar_quadros(quadros: Path, lote: str, documentos: dict, *, dpi=200, formato="SDLKPX01",
                   versao=VERSAO_DA_CAIXA, origem="servico") -> Path:
    """Grava <quadros>/<lote>/<dpi>/<id>.quadros e o manifesto. `documentos`: id para (pdf_sha256, conteúdo, páginas)."""
    pasta = quadros / lote / str(dpi)
    pasta.mkdir(parents=True, exist_ok=True)
    itens = []
    for id_, (pdf_sha, conteudo, paginas) in documentos.items():
        (pasta / f"{id_}.quadros").write_bytes(conteudo)
        itens.append({"id": id_, "pdf_sha256": pdf_sha, "paginas": paginas, "bytes": len(conteudo),
                      "quadros_sha256": sha256(conteudo)})
    gravar_json(pasta / "manifesto.json", {"lote": lote, "dpi": dpi, "formato": formato, "versao_da_caixa": versao,
                                           "origem": origem, "documentos": itens})
    return pasta


def cenario(tmp_path, *, estrago=None, tambem_150=False) -> Cenario:
    """O acervo da Tarefa 8 (L-T-04 d1 com 1 página, L-T-01 d2 com 2) e quadros falsos só para L-T-04.

    Estragos (o resto fica coerente): sha_dos_quadros, tamanho, paginas_a_mais, png_falso, formato,
    dpi_150, versoes_da_caixa. `tambem_150` grava quadros/L-T-04/150/ com outro conteúdo.
    """
    m = montagem(tmp_path)
    quadros = tmp_path / "quadros"
    chamadas_pdf: list = []

    def montar_pdf_falso(paginas):
        chamadas_pdf.append(paginas)
        return b"%PDF-1.4\n" + bytes([len(paginas)])

    falsas = {"ler_quadros": ler_quadros_falso, "pontos_para_png": pontos_para_png_falso, "montar_pdf": montar_pdf_falso}
    conteudo = b"p1|p2" if estrago == "paginas_a_mais" else b"p1"
    manifesto = gravar_quadros(quadros, "L-T-04", {"d1": (m.sha["L-T-04"], conteudo, 1)}) / "manifesto.json"
    if estrago == "sha_dos_quadros":
        editar(manifesto, "documentos.0.quadros_sha256", sha256(b"outro conteudo"))
    elif estrago == "tamanho":
        editar(manifesto, "documentos.0.bytes", 3)
    elif estrago == "png_falso":
        falsas["pontos_para_png"] = lambda cabecalho, corpo: b"GIF89a"
    elif estrago == "formato":
        editar(manifesto, "formato", "SDLKPX02")
    elif estrago == "dpi_150":
        editar(manifesto, "dpi", 150)
    elif estrago == "versoes_da_caixa":
        gravar_quadros(quadros, "L-T-01", {"d2": (m.sha["L-T-01"], b"q1|q2", 2)}, versao="caixa-outra")
    elif estrago not in (None, "paginas_a_mais"):
        raise ValueError(f"estrago desconhecido: {estrago}")
    if tambem_150:
        gravar_quadros(quadros, "L-T-04", {"d1": (m.sha["L-T-04"], b"q150", 1)}, dpi=150, origem="abridor_de_teste")
    return Cenario(acervo=m.acervo, quadros=quadros, sha=m.sha, falsas=falsas, chamadas_pdf=chamadas_pdf, m=m)


# Os testes da tarefa, ao pé da letra.

def test_monta_imagens_e_deixa_sem_quadros_incompleto(tmp_path):
    c = cenario(tmp_path)
    r = montar_imagens(acervo=c.acervo, quadros=c.quadros, versao_modulo="0.1.0", **c.falsas)
    assert (r.completos, r.paginas, r.sem_quadros) == (1, 1, ("L-T-01 d2",))
    pasta = c.acervo / "laudos" / c.sha["L-T-04"]
    assert (pasta / "paginas" / "1.png").read_bytes() == b"\x89PNG\r\n\x1a\np1"
    assert (pasta / "copia-limpa.pdf").read_bytes() == b"%PDF-1.4\n\x01"
    assert ler(pasta / "imagens.json") == {"versoes": {"modulo": "0.1.0", "imagem_da_caixa": "caixa-teste", "isolamento": "microvm"}}
    a = carregar_acervo(c.acervo)
    assert set(a.laudos) == {c.sha["L-T-04"]} and a.incompletos == (c.sha["L-T-01"],)
    assert a.versao["imagem_da_caixa"] == "caixa-teste" and a.versao["modulo"] == "0.1.0"


@pytest.mark.parametrize("estrago, trecho", [("sha_dos_quadros", "quadros_sha256"), ("tamanho", "bytes"),
                                             ("paginas_a_mais", "páginas"), ("png_falso", "PNG"),
                                             ("formato", "formato"), ("dpi_150", "dpi"), ("versoes_da_caixa", "versao_da_caixa")])
def test_quadros_estragados(tmp_path, estrago, trecho):
    c = cenario(tmp_path, estrago=estrago)
    with pytest.raises(MontagemInvalida) as e:
        montar_imagens(acervo=c.acervo, quadros=c.quadros, versao_modulo="0.1.0", **c.falsas)
    assert any(trecho in p for p in e.value.problemas)
    assert not (c.acervo / "laudos" / c.sha["L-T-04"] / "copia-limpa.pdf").exists()


def test_usa_so_a_pasta_de_200(tmp_path):
    c = cenario(tmp_path, tambem_150=True)  # quadros/L-T-04/150/ com conteúdo diferente
    montar_imagens(acervo=c.acervo, quadros=c.quadros, versao_modulo="0.1.0", **c.falsas)
    assert (c.acervo / "laudos" / c.sha["L-T-04"] / "paginas" / "1.png").read_bytes().endswith(b"p1")


# Além da tarefa.

def montar(c: Cenario, **troca) -> Resumo:
    argumentos = {"acervo": c.acervo, "quadros": c.quadros, "versao_modulo": "0.1.0", **c.falsas}
    argumentos.update(troca)
    return montar_imagens(**argumentos)


def recusa(c: Cenario, trecho: str, **troca) -> list[str]:
    """Monta, espera MontagemInvalida com `trecho` num problema e devolve os problemas."""
    with pytest.raises(MontagemInvalida) as e:
        montar(c, **troca)
    assert any(trecho in p for p in e.value.problemas), e.value.problemas
    return e.value.problemas


def arquivos_do_laudo(c: Cenario, lote: str) -> list[str]:
    pasta = c.acervo / "laudos" / c.sha[lote]
    return sorted(str(p.relative_to(pasta)).replace("\\", "/") for p in pasta.rglob("*"))


def tudo(pasta: Path) -> dict:
    return {p.relative_to(pasta): p.read_bytes() for p in pasta.rglob("*") if p.is_file()}


def test_dpi_do_servico():
    assert DPI_DO_SERVICO == 200


def test_laudo_de_varias_paginas(tmp_path):
    c = cenario(tmp_path)
    gravar_quadros(c.quadros, "L-T-01", {"d2": (c.sha["L-T-01"], b"q1|q2", 2)})
    assert montar(c) == Resumo(completos=2, paginas=3, sem_quadros=())
    pasta = c.acervo / "laudos" / c.sha["L-T-01"]
    assert (pasta / "paginas" / "1.png").read_bytes() == PNG + b"q1"
    assert (pasta / "paginas" / "2.png").read_bytes() == PNG + b"q2"
    assert (pasta / "copia-limpa.pdf").read_bytes() == b"%PDF-1.4\n\x02"
    # montar_pdf recebe a lista dos pares (cabeçalho, corpo), em ordem; um laudo por chamada, na ordem do índice.
    assert len(c.chamadas_pdf) == 2 and all(isinstance(chamada, list) for chamada in c.chamadas_pdf)
    assert [(cab.pagina, cab.total_paginas, corpo) for cab, corpo in c.chamadas_pdf[1]] == [(1, 2, b"q1"), (2, 2, b"q2")]
    a = carregar_acervo(c.acervo)
    assert set(a.laudos) == set(c.sha.values()) and a.incompletos == ()
    assert a.laudos[c.sha["L-T-01"]].imagem(2) == PNG + b"q2"


def test_indice_ganha_as_versoes_e_guarda_o_resto(tmp_path):
    c = cenario(tmp_path)
    antes = ler(c.acervo / "indice.json")
    montar(c, versao_modulo="0.3.1")
    depois = ler(c.acervo / "indice.json")
    assert depois == {**antes, "versao": {**antes["versao"], "modulo": "0.3.1", "imagem_da_caixa": "caixa-teste",
                                          "isolamento": "microvm"}}
    assert list(depois) == list(antes)
    for arquivo in (c.acervo / "indice.json", c.acervo / "laudos" / c.sha["L-T-04"] / "imagens.json"):
        bruto = arquivo.read_bytes()
        assert bruto.endswith(b"}\n") and b"\r" not in bruto


def test_leituras_de_novo_depois_das_imagens_mantem_o_acervo_carregavel(tmp_path):
    c = cenario(tmp_path)
    montar(c)
    c.m.montar()  # a etapa leituras regrava o índice e mantém modulo, imagem_da_caixa e isolamento
    a = carregar_acervo(c.acervo)
    assert set(a.laudos) == {c.sha["L-T-04"]} and a.versao["imagem_da_caixa"] == "caixa-teste"


def test_rodar_de_novo_regrava(tmp_path):
    c = cenario(tmp_path)
    montar(c)
    antes = tudo(c.acervo)
    montar(c)
    assert tudo(c.acervo) == antes
    # Quadros novos e coerentes, de outra versão da caixa: imagem, cópia e versões são regravadas.
    gravar_quadros(c.quadros, "L-T-04", {"d1": (c.sha["L-T-04"], b"novo", 1)}, versao="caixa-nova")
    montar(c, versao_modulo="0.2.0")
    pasta = c.acervo / "laudos" / c.sha["L-T-04"]
    assert (pasta / "paginas" / "1.png").read_bytes() == PNG + b"novo"
    assert ler(pasta / "imagens.json")["versoes"] == {"modulo": "0.2.0", "imagem_da_caixa": "caixa-nova", "isolamento": "microvm"}
    assert ler(c.acervo / "indice.json")["versao"]["imagem_da_caixa"] == "caixa-nova"


@pytest.mark.parametrize("estrago", ["sha_dos_quadros", "tamanho", "paginas_a_mais", "png_falso", "formato", "dpi_150",
                                     "versoes_da_caixa"])
def test_laudo_estragado_nao_grava_nada_dele(tmp_path, estrago):
    c = cenario(tmp_path, estrago=estrago)
    indice = (c.acervo / "indice.json").read_bytes()
    with pytest.raises(MontagemInvalida):
        montar(c)
    assert arquivos_do_laudo(c, "L-T-04") == ["leituras.json"]
    assert arquivos_do_laudo(c, "L-T-01") == ["leituras.json"]
    if estrago in ("formato", "dpi_150", "versoes_da_caixa"):  # problema nos manifestos: nada é gravado
        assert (c.acervo / "indice.json").read_bytes() == indice


def test_laudo_com_problema_nao_impede_os_outros(tmp_path):
    c = cenario(tmp_path)
    gravar_quadros(c.quadros, "L-T-01", {"d2": (c.sha["L-T-01"], b"q1|q2", 2)})
    editar(c.quadros / "L-T-01" / "200" / "manifesto.json", "documentos.0.quadros_sha256", sha256(b"x"))
    problemas = recusa(c, "quadros_sha256")
    assert len(problemas) == 2 and problemas[0].startswith("L-T-01 d2:") and "quadros_sha256" in problemas[0]
    assert problemas[1] == "1 laudo(s) ficaram incompletos por problema: L-T-01 d2"
    assert arquivos_do_laudo(c, "L-T-01") == ["leituras.json"]
    # O laudo já gravado fica válido.
    a = carregar_acervo(c.acervo)
    assert set(a.laudos) == {c.sha["L-T-04"]} and a.incompletos == (c.sha["L-T-01"],)


@pytest.mark.parametrize("campo, valor, trecho", [
    ("documentos.0.id", "../L-T-04/200/d1", "id"),  # cai no arquivo de verdade: só a regra do nome recusa
    ("documentos.0.id", "CON", "id"),
    ("documentos.0.id", None, "id"),
    ("documentos.0.id", "d9", "L-T-04 d9"),  # o índice diz d1
    ("lote", "L-T-01", "lote"),
    ("documentos.0.paginas", 2, "páginas"),
    ("documentos.0.paginas", True, "páginas"),
    ("documentos.0.bytes", True, "bytes do manifesto ausente ou não é inteiro positivo"),
    ("documentos.0.bytes", "2", "bytes do manifesto ausente ou não é inteiro positivo"),
    ("documentos.0.bytes", 0, "bytes do manifesto ausente ou não é inteiro positivo"),
    ("documentos.0.quadros_sha256", "x", "quadros_sha256"),
    ("documentos.0.quadros_sha256", None, "quadros_sha256"),
    ("documentos.0.pdf_sha256", "x", "pdf_sha256"),
    ("documentos.0", "d1", "documentos[0]"),
    ("documentos", {}, "documentos"),
    ("dpi", 200.0, "dpi"),
    ("dpi", "200", "dpi"),
    ("dpi", True, "dpi"),
    ("formato", None, "formato"),
    ("versao_da_caixa", "", "versao_da_caixa"),
    ("versao_da_caixa", None, "versao_da_caixa"),
    ("versao_da_caixa", 1, "versao_da_caixa"),
])
def test_manifesto_estragado(tmp_path, campo, valor, trecho):
    c = cenario(tmp_path)
    editar(c.quadros / "L-T-04" / "200" / "manifesto.json", campo, valor)
    recusa(c, trecho)
    assert arquivos_do_laudo(c, "L-T-04") == ["leituras.json"]


def test_manifesto_ilegivel_ou_que_nao_e_objeto(tmp_path):
    c = cenario(tmp_path)
    manifesto = c.quadros / "L-T-04" / "200" / "manifesto.json"
    manifesto.write_bytes(b"\xff\xfe nao e utf-8")
    recusa(c, "L-T-04/200/manifesto.json: ilegível")
    gravar_json(manifesto, ["não é objeto"])
    recusa(c, "L-T-04/200/manifesto.json: não é objeto")


def test_quadros_listados_e_ausentes(tmp_path):
    c = cenario(tmp_path)
    (c.quadros / "L-T-04" / "200" / "d1.quadros").unlink()
    recusa(c, "L-T-04/200/d1.quadros ausente")


def test_mesmo_pdf_em_dois_manifestos(tmp_path):
    c = cenario(tmp_path)
    gravar_quadros(c.quadros, "L-T-05", {"d1": (c.sha["L-T-04"], b"p1", 1)})
    recusa(c, "repetido")
    assert arquivos_do_laudo(c, "L-T-04") == ["leituras.json"]


def test_pasta_de_200_sem_manifesto_nenhum_manifesto_ou_sem_pasta(tmp_path):
    c = cenario(tmp_path)
    indice = (c.acervo / "indice.json").read_bytes()
    (c.quadros / "L-T-04" / "200" / "manifesto.json").unlink()
    recusa(c, "L-T-04/200/manifesto.json: ausente")
    shutil.rmtree(c.quadros / "L-T-04" / "200")
    recusa(c, "nenhum manifesto")
    shutil.rmtree(c.quadros)
    recusa(c, "pasta dos quadros ausente")
    assert (c.acervo / "indice.json").read_bytes() == indice


def test_acervo_sem_indice_ou_com_indice_estragado(tmp_path):
    c = cenario(tmp_path)
    recusa(c, "indice.json: ausente", acervo=tmp_path / "outro-acervo")
    indice = c.acervo / "indice.json"
    editar(indice, "laudos." + c.sha["L-T-04"] + ".documento", "../d1")
    recusa(c, "entrada do índice")
    assert arquivos_do_laudo(c, "L-T-04") == ["leituras.json"]
    gravar_json(indice, {"formato": 1, "versao": {}, "laudos": {}})
    recusa(c, "indice.json")


@pytest.mark.parametrize("versao_modulo", ["", None, 1])
def test_versao_do_modulo_obrigatoria(tmp_path, versao_modulo):
    c = cenario(tmp_path)
    recusa(c, "versao_modulo", versao_modulo=versao_modulo)
    assert arquivos_do_laudo(c, "L-T-04") == ["leituras.json"]


def test_versao_que_nao_vira_utf8(tmp_path):
    """Substituto solto (um escape \\ud800 no manifesto) não grava em UTF-8: recusado antes de gravar."""
    c = cenario(tmp_path)
    manifesto = c.quadros / "L-T-04" / "200" / "manifesto.json"
    manifesto.write_text(manifesto.read_text(encoding="utf-8").replace('"caixa-teste"', '"caixa-\\ud800"'),
                         encoding="utf-8", newline="\n")
    recusa(c, "UTF-8")
    assert arquivos_do_laudo(c, "L-T-04") == ["leituras.json"]


def quebra(*args):
    raise RuntimeError("quebrou")


def quebra_depois_da_ultima_pagina(fluxo):
    """Como o ler_quadros de verdade: a sobra depois da última página só aparece ao esgotar o iterador."""
    yield from ler_quadros_falso(fluxo)
    raise ValueError("sobra")


def pagina_fora_de_ordem(fluxo):
    yield SimpleNamespace(pagina=2, total_paginas=1), fluxo.read()


def total_errado(fluxo):
    yield SimpleNamespace(pagina=1, total_paginas=2), fluxo.read()


def pagina_booleana(fluxo):
    yield SimpleNamespace(pagina=True, total_paginas=1), fluxo.read()


@pytest.mark.parametrize("troca, trecho", [
    ({"ler_quadros": quebra}, "ler_quadros recusou L-T-04/200/d1.quadros (RuntimeError)"),
    ({"ler_quadros": quebra_depois_da_ultima_pagina}, "ler_quadros recusou"),
    ({"ler_quadros": lambda fluxo: iter(())}, "0 quadros"),
    ({"ler_quadros": lambda fluxo: iter([None])}, "ler_quadros"),
    ({"ler_quadros": pagina_fora_de_ordem}, "página 2 de 1"),
    ({"ler_quadros": total_errado}, "página 1 de 2"),
    ({"ler_quadros": pagina_booleana}, "página True"),
    ({"pontos_para_png": quebra}, "pontos_para_png levantou RuntimeError"),
    ({"pontos_para_png": lambda cabecalho, corpo: None}, "PNG"),
    ({"pontos_para_png": lambda cabecalho, corpo: "\x89PNG\r\n\x1a\n"}, "PNG"),
    ({"montar_pdf": quebra}, "montar_pdf levantou RuntimeError"),
    ({"montar_pdf": lambda paginas: b"%PDX-1.4"}, "PDF"),
    ({"montar_pdf": lambda paginas: None}, "PDF"),
])
def test_funcoes_de_fora_que_quebram_ou_devolvem_errado(tmp_path, troca, trecho):
    c = cenario(tmp_path)
    recusa(c, trecho, **troca)
    assert arquivos_do_laudo(c, "L-T-04") == ["leituras.json"]


def test_motivo_do_formato_invalido_entra_na_mensagem(tmp_path):
    class FormatoInvalido(ValueError):
        def __init__(self, motivo):
            super().__init__(motivo)
            self.motivo = motivo

    def recusa_com_motivo(fluxo):
        raise FormatoInvalido("faltam_paginas")
        yield  # pragma: no cover

    c = cenario(tmp_path)
    recusa(c, "(FormatoInvalido faltam_paginas)", ler_quadros=recusa_com_motivo)


def test_mensagens_nao_repetem_conteudo_dos_quadros(tmp_path):
    c = cenario(tmp_path)

    def quebra_com_conteudo(fluxo):
        raise ValueError(fluxo.read().decode())
        yield  # pragma: no cover

    gravar_quadros(c.quadros, "L-T-04", {"d1": (c.sha["L-T-04"], b"conteudo-secreto", 1)})
    problemas = recusa(c, "ler_quadros", ler_quadros=quebra_com_conteudo)
    assert not any("conteudo-secreto" in p for p in problemas)


def test_documento_dos_quadros_fora_do_indice_so_e_contado(tmp_path):
    c = cenario(tmp_path)
    fora = sha256(b"outro pdf")
    gravar_quadros(c.quadros, "L-T-05", {"d5": (fora, b"z1", 1)})
    assert montar(c) == Resumo(completos=1, paginas=1, sem_quadros=("L-T-01 d2",), fora_do_indice=1)
    assert not (c.acervo / "laudos" / fora).exists()


def test_sha256_em_maiusculas_no_manifesto(tmp_path):
    c = cenario(tmp_path)
    manifesto = c.quadros / "L-T-04" / "200" / "manifesto.json"
    editar(manifesto, "documentos.0.pdf_sha256", c.sha["L-T-04"].upper())
    editar(manifesto, "documentos.0.quadros_sha256", sha256(b"p1").upper())
    assert montar(c).completos == 1


def test_sem_quadros_com_imagens_de_montagem_anterior_fica_incompleto(tmp_path):
    """Regra 6: o laudo sem quadros fica incompleto, mesmo com imagens de uma montagem anterior."""
    c = cenario(tmp_path)
    gravar_quadros(c.quadros, "L-T-01", {"d2": (c.sha["L-T-01"], b"q1|q2", 2)})
    montar(c)
    shutil.rmtree(c.quadros / "L-T-01")
    assert montar(c, versao_modulo="0.2.0") == Resumo(completos=1, paginas=1, sem_quadros=("L-T-01 d2",))
    assert not (c.acervo / "laudos" / c.sha["L-T-01"] / "imagens.json").exists()
    a = carregar_acervo(c.acervo)
    assert set(a.laudos) == {c.sha["L-T-04"]} and a.incompletos == (c.sha["L-T-01"],)


def versoes_de_cada_laudo(a) -> set:
    """As versões que a consulta do simulador mostraria para cada laudo carregado: modulo do índice, o resto do laudo."""
    return {(a.versao["modulo"], laudo.versoes_imagens["modulo"], laudo.versoes_imagens["imagem_da_caixa"])
            for laudo in a.laudos.values()}


def test_segunda_execucao_com_versao_nova_e_laudo_estragado(tmp_path):
    """O laudo estragado na segunda execução fica incompleto: nada carrega com o rótulo de versão errado."""
    c = cenario(tmp_path)
    gravar_quadros(c.quadros, "L-T-01", {"d2": (c.sha["L-T-01"], b"q1|q2", 2)})
    montar(c)
    assert versoes_de_cada_laudo(carregar_acervo(c.acervo)) == {("0.1.0", "0.1.0", "caixa-teste")}
    gravar_quadros(c.quadros, "L-T-04", {"d1": (c.sha["L-T-04"], b"novo", 1)}, versao="caixa-nova")
    gravar_quadros(c.quadros, "L-T-01", {"d2": (c.sha["L-T-01"], b"n1|n2", 2)}, versao="caixa-nova")
    editar(c.quadros / "L-T-01" / "200" / "manifesto.json", "documentos.0.quadros_sha256", sha256(b"x"))
    problemas = recusa(c, "quadros_sha256", versao_modulo="0.2.0")
    assert problemas[-1] == "1 laudo(s) ficaram incompletos por problema: L-T-01 d2"
    assert not (c.acervo / "laudos" / c.sha["L-T-01"] / "imagens.json").exists()
    a = carregar_acervo(c.acervo)
    assert set(a.laudos) == {c.sha["L-T-04"]} and a.incompletos == (c.sha["L-T-01"],)
    assert versoes_de_cada_laudo(a) == {("0.2.0", "0.2.0", "caixa-nova")}


def test_incompletos_sao_comparados_mesmo_com_problema_nos_laudos(tmp_path, monkeypatch):
    """Regra 7 sempre: incompletos igual a sem quadros mais laudos com problema, mesmo quando há problema."""
    import ia.simulador.montar_dados as montar_dados
    c = cenario(tmp_path, estrago="sha_dos_quadros")  # L-T-04 com problema, L-T-01 sem quadros
    # Um carregar_acervo que diz não haver incompleto: a comparação precisa acusar os dois laudos.
    monkeypatch.setattr(montar_dados, "carregar_acervo",
                        lambda pasta: Acervo(versao={}, catalogo={}, laudos={}, incompletos=()))
    problemas = recusa(c, "devia ficar incompleto")
    assert any(p.startswith("L-T-04 d1:") and "devia ficar incompleto" in p for p in problemas)
    assert any(p.startswith("L-T-01 d2:") and "devia ficar incompleto" in p for p in problemas)


def test_acervo_que_nao_carrega_no_fim(tmp_path):
    """Imagem a mais na pasta do laudo (material misturado): carregar_acervo recusa e a montagem diz."""
    c = cenario(tmp_path)
    pasta = c.acervo / "laudos" / c.sha["L-T-04"] / "paginas"
    pasta.mkdir(parents=True)
    (pasta / "2.png").write_bytes(PNG)
    recusa(c, "o acervo não carrega")


# Falhas de disco: viram problema, nunca traceback, e nada carrega com rótulo de versão errado.

def falhar_em(monkeypatch, metodo: str, condicao) -> None:
    """Troca Path.<metodo> por um que levanta OSError quando condicao(caminho) é verdadeira."""
    verdadeiro = getattr(Path, metodo)

    def talvez_falhe(self, *args, **kw):
        if condicao(self):
            raise OSError("disco com defeito")
        return verdadeiro(self, *args, **kw)

    monkeypatch.setattr(Path, metodo, talvez_falhe)


def test_gravacao_do_pdf_falha_na_segunda_execucao(tmp_path, monkeypatch):
    c = cenario(tmp_path)
    gravar_quadros(c.quadros, "L-T-01", {"d2": (c.sha["L-T-01"], b"q1|q2", 2)})
    montar(c)
    gravar_quadros(c.quadros, "L-T-04", {"d1": (c.sha["L-T-04"], b"novo", 1)}, versao="caixa-nova")
    gravar_quadros(c.quadros, "L-T-01", {"d2": (c.sha["L-T-01"], b"n1|n2", 2)}, versao="caixa-nova")
    falhar_em(monkeypatch, "write_bytes", lambda p: p.name == "copia-limpa.pdf" and p.parent.name == c.sha["L-T-04"])
    problemas = recusa(c, "L-T-04 d1: não foi possível gravar", versao_modulo="0.2.0")
    assert "OSError" in problemas[0] and problemas[-1] == "1 laudo(s) ficaram incompletos por problema: L-T-04 d1"
    monkeypatch.undo()
    assert not (c.acervo / "laudos" / c.sha["L-T-04"] / "imagens.json").exists()
    a = carregar_acervo(c.acervo)  # o laudo gravado depois do que falhou fica válido, com as versões novas
    assert set(a.laudos) == {c.sha["L-T-01"]} and a.incompletos == (c.sha["L-T-04"],)
    assert versoes_de_cada_laudo(a) == {("0.2.0", "0.2.0", "caixa-nova")}


def test_imagens_json_gravado_pela_metade_e_apagado(tmp_path, monkeypatch):
    c = cenario(tmp_path)
    gravar_quadros(c.quadros, "L-T-01", {"d2": (c.sha["L-T-01"], b"q1|q2", 2)})
    verdadeiro = Path.write_text

    def pela_metade(self, texto, *args, **kw):
        if self.name == "imagens.json" and self.parent.name == c.sha["L-T-04"]:
            verdadeiro(self, texto[:5], *args, **kw)
            raise OSError("disco cheio")
        return verdadeiro(self, texto, *args, **kw)

    monkeypatch.setattr(Path, "write_text", pela_metade)
    problemas = recusa(c, "L-T-04 d1: não foi possível gravar")
    monkeypatch.undo()
    assert not any("não carrega" in p for p in problemas)
    assert not (c.acervo / "laudos" / c.sha["L-T-04"] / "imagens.json").exists()
    a = carregar_acervo(c.acervo)
    assert set(a.laudos) == {c.sha["L-T-01"]} and a.incompletos == (c.sha["L-T-04"],)


def test_imagens_json_que_nao_apaga_para_antes_do_indice(tmp_path, monkeypatch):
    c = cenario(tmp_path)
    montar(c)
    indice = (c.acervo / "indice.json").read_bytes()
    falhar_em(monkeypatch, "unlink", lambda p: p.name == "imagens.json")
    recusa(c, "não foi possível apagar", versao_modulo="0.2.0")
    monkeypatch.undo()
    assert (c.acervo / "indice.json").read_bytes() == indice
    assert versoes_de_cada_laudo(carregar_acervo(c.acervo)) == {("0.1.0", "0.1.0", "caixa-teste")}


def test_indice_que_nao_grava(tmp_path, monkeypatch):
    c = cenario(tmp_path)
    montar(c)
    falhar_em(monkeypatch, "write_text", lambda p: p.name == "indice.json")
    recusa(c, "indice.json: não foi possível gravar", versao_modulo="0.2.0")
    monkeypatch.undo()
    # Os imagens.json já foram apagados: nenhum laudo carrega com a versão velha do índice.
    assert not (c.acervo / "laudos" / c.sha["L-T-04"] / "imagens.json").exists()
    assert arquivos_do_laudo(c, "L-T-04") == ["copia-limpa.pdf", "leituras.json", "paginas", "paginas/1.png"]


def test_quadros_que_nao_leem(tmp_path, monkeypatch):
    c = cenario(tmp_path)
    falhar_em(monkeypatch, "read_bytes", lambda p: p.suffix == ".quadros")
    problemas = recusa(c, "L-T-04 d1: não foi possível ler L-T-04/200/d1.quadros (OSError)")
    assert not any("disco com defeito" in p for p in problemas)


def test_is_file_que_levanta_vira_problema(tmp_path, monkeypatch):
    """No Python 3.12, Path.is_file levanta PermissionError em vez de devolver falso: vira problema do laudo."""
    c = cenario(tmp_path)
    verdadeiro = Path.is_file

    def is_file(self, *args, **kw):
        if self.suffix == ".quadros":
            raise PermissionError("sem permissão")
        return verdadeiro(self, *args, **kw)

    monkeypatch.setattr(Path, "is_file", is_file)
    recusa(c, "L-T-04 d1: não foi possível ler L-T-04/200/d1.quadros (PermissionError)")
    assert arquivos_do_laudo(c, "L-T-04") == ["leituras.json"]


# O dpi de cada quadro e o teto do manifesto.

@pytest.mark.parametrize("dpi", [150, True, "200", 200.0])
def test_quadro_com_outro_dpi_em_manifesto_de_200(tmp_path, dpi):
    def ler_com_dpi(fluxo):
        yield SimpleNamespace(pagina=1, total_paginas=1, dpi=dpi), fluxo.read()

    c = cenario(tmp_path)
    recusa(c, f"dpi {dpi!r}", ler_quadros=ler_com_dpi)
    assert arquivos_do_laudo(c, "L-T-04") == ["leituras.json"]


def test_quadro_com_dpi_200_passa(tmp_path):
    def ler_com_dpi(fluxo):
        yield SimpleNamespace(pagina=1, total_paginas=1, dpi=200), fluxo.read()

    assert montar(cenario(tmp_path), ler_quadros=ler_com_dpi).completos == 1


def test_teto_dos_quadros():
    """100 páginas do maior quadro do formato: 32 bytes de cabeçalho mais 16.000.000 pontos vezes 3."""
    assert TETO_DOS_QUADROS == 100 * (32 + 16_000_000 * 3) == 4_800_003_200


def test_teto_igual_ao_formato_dos_pontos():
    """Se o formato mudar, o teto acompanha (só roda onde ia.comum.pontos existe)."""
    pontos = pytest.importorskip("ia.comum.pontos")
    maior_quadro = pontos.TAMANHO_CABECALHO + pontos.PONTOS_MAXIMOS * pontos.CANAIS
    assert TETO_DOS_QUADROS == pontos.PAGINAS_MAXIMAS * maior_quadro


def test_bytes_acima_do_teto_nem_le_o_arquivo(tmp_path, monkeypatch):
    c = cenario(tmp_path)
    editar(c.quadros / "L-T-04" / "200" / "manifesto.json", "documentos.0.bytes", TETO_DOS_QUADROS + 1)
    falhar_em(monkeypatch, "read_bytes", lambda p: p.suffix == ".quadros")
    recusa(c, "bytes do manifesto acima do teto")
    editar(c.quadros / "L-T-04" / "200" / "manifesto.json", "documentos.0.bytes", TETO_DOS_QUADROS)
    recusa(c, "tamanho diferente de bytes")  # no teto ainda é aceito: cai na conferência do tamanho


# Linha de comando: as funções de fora entram por sys.modules falso.

def modulos_falsos_de_fora(monkeypatch, falsas: dict) -> None:
    for nome, funcao in (("ia.comum.pontos", "ler_quadros"), ("ia.modulo.imagens", "pontos_para_png"),
                         ("ia.modulo.copia_limpa", "montar_pdf")):
        modulo = types.ModuleType(nome)
        setattr(modulo, funcao, falsas[funcao])
        monkeypatch.setitem(sys.modules, nome, modulo)


def argumentos(c: Cenario) -> list[str]:
    return ["imagens", "--acervo", str(c.acervo), "--quadros", str(c.quadros), "--versao-modulo", "0.1.0"]


def test_principal_imagens(tmp_path, monkeypatch, capsys):
    c = cenario(tmp_path)
    modulos_falsos_de_fora(monkeypatch, c.falsas)
    assert principal(argumentos(c)) == 0
    assert capsys.readouterr().out.splitlines() == ["IMAGENS: 1 laudos completos, 1 páginas; 1 sem quadros",
                                                    "sem quadros: L-T-01 d2"]
    assert set(carregar_acervo(c.acervo).laudos) == {c.sha["L-T-04"]}


def test_principal_imagens_conta_os_de_fora_do_indice(tmp_path, monkeypatch, capsys):
    c = cenario(tmp_path)
    gravar_quadros(c.quadros, "L-T-01", {"d2": (c.sha["L-T-01"], b"q1|q2", 2)})
    gravar_quadros(c.quadros, "L-T-05", {"d5": (sha256(b"outro pdf"), b"z1", 1)})
    modulos_falsos_de_fora(monkeypatch, c.falsas)
    assert principal(argumentos(c)) == 0
    linhas = capsys.readouterr().out.splitlines()
    assert linhas[0] == "IMAGENS: 2 laudos completos, 3 páginas; 0 sem quadros"
    assert len(linhas) == 2 and "1 documento" in linhas[1] and "fora do índice" in linhas[1]


def test_principal_imagens_com_problema(tmp_path, monkeypatch, capsys):
    c = cenario(tmp_path, estrago="sha_dos_quadros")
    modulos_falsos_de_fora(monkeypatch, c.falsas)
    assert principal(argumentos(c)) == 1
    saida = capsys.readouterr()
    assert "IMAGENS" not in saida.out and "quadros_sha256" in saida.err and "problema" in saida.err


def test_principal_imagens_sem_as_funcoes_de_fora(tmp_path, monkeypatch, capsys):
    c = cenario(tmp_path)
    modulos_falsos_de_fora(monkeypatch, c.falsas)
    monkeypatch.setitem(sys.modules, "ia.modulo.copia_limpa", None)  # import recusado
    indice = (c.acervo / "indice.json").read_bytes()
    assert principal(argumentos(c)) == 2
    assert "ia.modulo.copia_limpa" in capsys.readouterr().err
    assert (c.acervo / "indice.json").read_bytes() == indice and arquivos_do_laudo(c, "L-T-04") == ["leituras.json"]


def test_principal_imagens_exige_as_tres_opcoes():
    for faltando in ("--acervo", "--quadros", "--versao-modulo"):
        args = ["imagens", "--acervo", "a", "--quadros", "q", "--versao-modulo", "0.1.0"]
        posicao = args.index(faltando)
        with pytest.raises(SystemExit) as e:
            principal(args[:posicao] + args[posicao + 2:])
        assert e.value.code == 2


def test_funcoes_de_fora_so_dentro_de_principal():
    """montar_dados nunca importa ia.leitura, ia.comum.pontos nem ia.modulo no topo do arquivo."""
    arquivo = Path(__file__).resolve().parents[1] / "montar_dados.py"
    nomes = []
    for no in ast.parse(arquivo.read_text(encoding="utf-8")).body:
        if isinstance(no, ast.Import):
            nomes += [alias.name for alias in no.names]
        elif isinstance(no, ast.ImportFrom):
            nomes.append(no.module or "")
    assert nomes and not [n for n in nomes if n.startswith(("ia.leitura", "ia.comum.pontos", "ia.modulo"))]
