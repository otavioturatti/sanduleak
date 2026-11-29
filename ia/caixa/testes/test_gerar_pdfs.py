"""Testes do gerador de PDFs fictícios.

Só precisam do pypdf: rodam aqui e na nuvem. Os testes com o poppler de verdade
ficam em `test_dentro_poppler.py`.
"""

import ast
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from pypdf import PasswordType, PdfReader
from pypdf.constants import UserAccessPermissions

from ia.caixa.dentro import dentro
from ia.caixa.limites import LIMITES
from ia.caixa.recusas import MOTIVOS
from ia.caixa.testes import gerar_pdfs
from ia.caixa.testes.gerar_pdfs import (
    ADVERSOS, COR_DE_FUNDO, MARCA, gerar_adversos, pdf_corrompido, pdf_que_demora,
    pdf_sem_paginas, pdf_simples,
)
from ia.comum import pontos

RAIZ = Path(__file__).resolve().parents[3]
CABECA = b"%PDF-1.7\n"

# A tabela da tarefa: número de páginas de uma resposta 200, ou o motivo da recusa.
TABELA = {
    "uma_pagina": 1,
    "tres_paginas": 3,
    "girada": 1,
    "senha_de_permissao": 2,
    "senha_de_abertura": "senha_de_abertura",
    "paginas_100": 100,
    "paginas_101": "paginas_demais",
    "pagina_no_limite": 1,
    "pagina_gigante": "pagina_grande_demais",
    "saida_demais": "grande_demais",
    "corrompido": "nao_abriu",
    "sem_paginas": "nao_abriu",
    "demora": "tempo_esgotado",
    "nao_e_pdf": "tipo_nao_aceito",
    "entrada_grande_demais": "grande_demais",
}


def _ler(dados):
    return PdfReader(io.BytesIO(dados))


def _tamanho(pagina):
    caixa = pagina.mediabox
    return (float(caixa.left), float(caixa.bottom), float(caixa.width), float(caixa.height))


# Os pedidos da tarefa

@pytest.mark.parametrize("nome, paginas, largura, altura", [
    ("uma_pagina", 1, 595, 842),
    ("tres_paginas", 3, 612, 792),
    ("paginas_101", 101, 72, 72),
    ("pagina_gigante", 1, 14400, 14400),
])
def test_paginas_e_tamanhos(nome, paginas, largura, altura):
    leitor = _ler(ADVERSOS[nome].gerar())
    assert len(leitor.pages) == paginas
    for pagina in leitor.pages:
        assert _tamanho(pagina) == (0, 0, largura, altura)
        assert pagina.rotation == 0


def test_girada_tem_rotate_90():
    pagina = _ler(ADVERSOS["girada"].gerar()).pages[0]
    assert pagina["/Rotate"] == 90
    assert _tamanho(pagina) == (0, 0, 595, 842)


def test_sem_paginas_tem_zero():
    assert ADVERSOS["sem_paginas"].gerar() == pdf_sem_paginas()
    assert len(_ler(pdf_sem_paginas()).pages) == 0


def test_senha_de_permissao():
    dados = ADVERSOS["senha_de_permissao"].gerar()
    leitor = _ler(dados)
    assert leitor.is_encrypted
    assert leitor.decrypt("") != PasswordType.NOT_DECRYPTED
    assert len(leitor.pages) == 2
    cifra = leitor.trailer["/Encrypt"].get_object()
    assert (cifra["/Filter"], cifra["/V"], cifra["/R"], cifra["/Length"]) == ("/Standard", 2, 3, 128)
    permissoes = int(cifra["/P"])
    assert permissoes & UserAccessPermissions.PRINT
    assert not permissoes & UserAccessPermissions.EXTRACT
    assert not permissoes & UserAccessPermissions.MODIFY
    assert _ler(dados).decrypt("dono-ficticio") == PasswordType.OWNER_PASSWORD


def test_senha_de_abertura():
    dados = ADVERSOS["senha_de_abertura"].gerar()
    leitor = _ler(dados)
    assert leitor.is_encrypted
    assert leitor.decrypt("") == PasswordType.NOT_DECRYPTED
    leitor = _ler(dados)
    assert leitor.decrypt("abrir-ficticio") == PasswordType.USER_PASSWORD
    assert len(leitor.pages) == 1
    assert _ler(dados).decrypt("dono-ficticio") == PasswordType.OWNER_PASSWORD


def test_corrompido_nao_tem_estrutura():
    dados = ADVERSOS["corrompido"].gerar()
    assert dados.startswith(CABECA)
    assert len(dados) == len(CABECA) + 64 * 1024
    for palavra in (b"xref", b"trailer", b"startxref"):
        assert palavra not in dados
    # Repetível pela semente, e outra semente dá outro arquivo.
    assert dados == pdf_corrompido() == pdf_corrompido(20261123)
    outro = pdf_corrompido(1)
    assert outro.startswith(CABECA) and len(outro) == len(dados) and outro != dados


def test_marca_presente():
    assert MARCA == b"%SDLK-MARCA-QUE-NAO-PODE-VAZAR"
    assert MARCA in pdf_simples()
    # Num comentário: linha própria, começando com "%".
    assert b"\n" + MARCA + b"\n" in pdf_simples()
    assert MARCA in pdf_sem_paginas() and MARCA in pdf_que_demora(2, 2)


@pytest.mark.parametrize("nome", ["corrompido", "nao_e_pdf", "entrada_grande_demais",
                                  "senha_de_permissao", "senha_de_abertura"])
def test_marca_nos_casos_sem_estrutura_propria(nome):
    # Os casos que não passam por _montar também levam a marca, numa linha própria:
    # se a caixa vazar bytes do documento num registro, a Tarefa 15 acha.
    dados = ADVERSOS[nome].gerar()
    assert b"\n" + MARCA + b"\n" in dados
    if nome.startswith("senha_"):
        # Depois do pypdf, num comentário anexado no fim (os textos cifrados não a
        # guardariam em claro); o arquivo continua abrindo como antes.
        assert dados.endswith(b"%%EOF\n" + MARCA + b"\n")
        assert _ler(dados).is_encrypted
    else:
        assert dados.find(MARCA) < 1024


def test_corrompido_com_a_marca_continua_sem_estrutura():
    dados = pdf_corrompido()
    assert dados.startswith(CABECA + MARCA + b"\n")
    assert pdf_corrompido(1).startswith(CABECA + MARCA + b"\n")


def test_gerar_adversos_grava_esperado(tmp_path):
    pasta = tmp_path / "adversos"
    assert gerar_adversos(pasta) == TABELA
    assert list(ADVERSOS) == list(TABELA)
    esperado = json.loads((pasta / "esperado.json").read_text(encoding="utf-8"))
    assert esperado == TABELA
    assert list(esperado) == list(TABELA)
    nomes = sorted(arquivo.name for arquivo in pasta.iterdir())
    assert nomes == sorted([nome + ".pdf" for nome in TABELA] + ["esperado.json"])
    assert (pasta / "uma_pagina.pdf").read_bytes() == pdf_simples(1)
    # O que importa no nao_e_pdf: a marca %PDF- não aparece na janela em que o abridor a
    # procura (e o arquivo é o do caso).
    nao_e_pdf = (pasta / "nao_e_pdf.pdf").read_bytes()
    assert nao_e_pdf == ADVERSOS["nao_e_pdf"].gerar()
    assert b"%PDF-" not in nao_e_pdf[:1024]
    assert (pasta / "corrompido.pdf").read_bytes() == pdf_corrompido()


# Além dos pedidos

def _previstos(nome):
    """Dimensões previstas pelo programa de dentro para cada página do caso."""
    return [dentro.dimensoes(dentro.Pagina(_tamanho(p)[2], _tamanho(p)[3], p.rotation), LIMITES.dpi)
            for p in _ler(ADVERSOS[nome].gerar()).pages]


def _cabe(largura, altura):
    return (largura <= LIMITES.lado_max and altura <= LIMITES.lado_max
            and largura * altura <= LIMITES.pontos_max_por_pagina)


def _saida(previstos):
    return sum(pontos.TAMANHO_CABECALHO + largura * altura * 3 for largura, altura in previstos)


def test_casos_de_borda_batem_com_os_limites():
    # Cada caso de borda está exatamente no limite ou um passo além, e o motivo
    # esperado é o que o plano do programa de dentro dá.
    assert all(motivo in MOTIVOS for motivo in TABELA.values() if isinstance(motivo, str))

    cem = _previstos("paginas_100")
    assert len(cem) == LIMITES.paginas_max
    assert all(_cabe(*dims) for dims in cem) and _saida(cem) <= LIMITES.saida_max_bytes
    assert len(_previstos("paginas_101")) == LIMITES.paginas_max + 1

    [(largura, altura)] = _previstos("pagina_no_limite")
    assert largura == LIMITES.lado_max and largura * altura == LIMITES.pontos_max_por_pagina

    [(largura, altura)] = _previstos("pagina_gigante")
    assert not _cabe(largura, altura)

    demais = _previstos("saida_demais")
    assert len(demais) == LIMITES.paginas_max
    assert all(_cabe(*dims) for dims in demais) and _saida(demais) > LIMITES.saida_max_bytes

    for nome in ("uma_pagina", "tres_paginas", "girada"):
        assert all(_cabe(*dims) for dims in _previstos(nome))

    grande = ADVERSOS["entrada_grande_demais"].gerar()
    # Depois do cabeçalho, só a linha da marca e zeros; um byte acima do limite.
    resto = grande[len(CABECA):]
    assert grande.startswith(CABECA) and resto.startswith(MARCA + b"\n")
    assert resto[len(MARCA) + 1:] == bytes(len(resto) - len(MARCA) - 1)
    assert len(grande) == LIMITES.entrada_max_bytes + 1


def _conferir_estrutura(dados):
    """A tabela xref aponta para cada objeto, e cada /Length bate com o fluxo."""
    fim = re.search(rb"startxref\n([0-9]+)\n%%EOF\n\Z", dados)
    assert fim
    inicio = int(fim.group(1))
    cabeca = re.match(rb"xref\n0 ([0-9]+)\n", dados[inicio:])
    assert cabeca
    quantos = int(cabeca.group(1))
    tabela = dados[inicio + cabeca.end():inicio + cabeca.end() + 20 * quantos]
    linhas = [tabela[i:i + 20] for i in range(0, 20 * quantos, 20)]
    assert linhas[0] == b"0000000000 65535 f\r\n"
    for numero, linha in enumerate(linhas[1:], start=1):
        assert re.fullmatch(rb"[0-9]{10} 00000 n\r\n", linha), linha
        assert dados[int(linha[:10]):].startswith(b"%d 0 obj\n" % numero)
    assert dados[inicio + cabeca.end() + 20 * quantos:].startswith(
        b"trailer\n<< /Size %d /Root 1 0 R >>\n" % quantos)
    fluxos = list(re.finditer(rb"/Length ([0-9]+) >>\nstream\n", dados))
    for fluxo in fluxos:
        assert dados[fluxo.end() + int(fluxo.group(1)):].startswith(b"\nendstream\nendobj\n")
    return quantos - 1, len(fluxos)


@pytest.mark.parametrize("gerar, objetos, fluxos", [
    pytest.param(lambda: pdf_simples(3, 612, 792), 8, 3, id="simples"),
    pytest.param(lambda: pdf_simples(1, rotacao=90), 4, 1, id="girada"),
    pytest.param(pdf_sem_paginas, 2, 0, id="sem_paginas"),
    pytest.param(lambda: pdf_que_demora(3, 2), 7, 4, id="demora"),
])
def test_xref_aponta_para_cada_objeto(gerar, objetos, fluxos):
    dados = gerar()
    assert dados.startswith(CABECA)
    assert _conferir_estrutura(dados) == (objetos, fluxos)
    PdfReader(io.BytesIO(dados), strict=True)


def _pinturas(conteudo, recursos, memoria, formas):
    """Quantas vezes a folha pinta a página a partir de um fluxo de conteúdo."""
    nomes = re.findall(rb"/([A-Za-z0-9]+) Do\b", conteudo)
    if not nomes:
        return 1 if re.search(rb"\bre f\b", conteudo) else 0
    total = 0
    for nome in nomes:
        referencia = recursos["/XObject"].raw_get("/" + nome.decode("ascii"))
        if referencia.idnum not in memoria:
            forma = referencia.get_object()
            assert forma["/Subtype"] == "/Form"
            formas.append(forma)
            memoria[referencia.idnum] = _pinturas(forma.get_data(), forma.get("/Resources", {}),
                                                  memoria, formas)
        total += memoria[referencia.idnum]
    return total


def test_demora_padrao_e_7_niveis_de_10_copias():
    assert pdf_que_demora() == pdf_que_demora(7, 10)


@pytest.mark.parametrize("niveis, copias", [(7, 10), (3, 2), (1, 1)])
def test_demora_aninha_formularios(niveis, copias):
    leitor = _ler(pdf_que_demora(niveis, copias))
    assert len(leitor.pages) == 1
    pagina = leitor.pages[0]
    formas = []
    total = _pinturas(pagina.get_contents().get_data(), pagina["/Resources"], {}, formas)
    assert len(formas) == niveis
    assert total == copias ** niveis
    folha = formas[-1].get_data()
    assert re.search(rb"\b0 0 595 842 re f\b", folha)
    assert [float(v) for v in formas[-1]["/BBox"]] == [0, 0, 595, 842]


def test_cor_de_fundo_esta_na_pagina():
    # Os testes com o poppler conferem esta cor num canto de cada quadro.
    assert COR_DE_FUNDO == (255, 204, 153)
    conteudo = _ler(pdf_simples()).pages[0].get_contents().get_data()
    assert conteudo.startswith(b"q\n1 0.8 0.6 rg\n0 0 595 842 re f\n")


@pytest.mark.parametrize("chamar", [
    pytest.param(lambda: pdf_simples(0), id="zero_paginas"),
    pytest.param(lambda: pdf_simples(1, 0, 842), id="largura_zero"),
    pytest.param(lambda: pdf_simples(1, 595, -1), id="altura_negativa"),
    pytest.param(lambda: pdf_simples(1, float("inf"), 842), id="largura_infinita"),
    pytest.param(lambda: pdf_simples(1, float("nan"), 842), id="largura_nan"),
    pytest.param(lambda: pdf_simples(1, rotacao=45), id="rotacao_45"),
    pytest.param(lambda: pdf_que_demora(0), id="demora_sem_nivel"),
    pytest.param(lambda: pdf_que_demora(7, 0), id="demora_sem_copia"),
])
def test_entradas_invalidas(chamar):
    with pytest.raises(ValueError):
        chamar()


def test_programa_grava_na_pasta(tmp_path):
    pasta = tmp_path / "saida"
    resultado = subprocess.run(
        [sys.executable, "-m", "ia.caixa.testes.gerar_pdfs", "--pasta", str(pasta)],
        cwd=str(RAIZ), stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    assert resultado.returncode == 0, resultado.stderr.decode("utf-8", "replace")
    assert json.loads((pasta / "esperado.json").read_text(encoding="utf-8")) == TABELA
    linhas = resultado.stdout.decode("ascii").splitlines()
    assert linhas[-1] == "ADVERSOS %d" % len(TABELA)


def test_gerador_so_usa_pypdf_na_senha():
    # PDF escrito à mão com a biblioteca padrão; o pypdf só cifra, em pdf_com_senha.
    arvore = ast.parse(Path(gerar_pdfs.__file__).read_text(encoding="utf-8"))
    vistos = set()
    for no in arvore.body:
        dono = no.name if isinstance(no, (ast.FunctionDef, ast.ClassDef)) else None
        for filho in ast.walk(no):
            if isinstance(filho, ast.Import):
                nomes = [alias.name for alias in filho.names]
            elif isinstance(filho, ast.ImportFrom):
                assert filho.level == 0
                nomes = [filho.module]
            else:
                continue
            for nome in nomes:
                raiz = nome.split(".")[0]
                vistos.add(raiz)
                if raiz == "pypdf":
                    assert dono == "pdf_com_senha", nome
                else:
                    assert raiz in sys.stdlib_module_names or nome == "ia.caixa.limites", nome
    assert "pypdf" in vistos


@pytest.mark.parametrize("arquivo", ["gerar_pdfs.py", "test_gerar_pdfs.py", "test_dentro_poppler.py"])
def test_sintaxe_de_3_10(arquivo):
    caminho = Path(__file__).resolve().parent / arquivo
    ast.parse(caminho.read_text(encoding="utf-8"), feature_version=(3, 10))
