"""Programa de dentro com o pdfinfo e o pdftoppm de verdade.

Precisam de Linux e do poppler: aqui ficam pulados, e rodam na nuvem, como root
(Tarefa 13). Como root, o poppler roda com o usuário 64002 e lê o PDF só pelo
descritor, como dentro da máquina virtual. Os PDFs são fictícios, gerados por
`gerar_pdfs`, e ficam só na pasta temporária de cada teste.
"""

import dataclasses
import io
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from ia.caixa.dentro import dentro
from ia.caixa.hospedeiro.envelope import Estado, ler_estado, montar_entrada
from ia.caixa.limites import LIMITES
from ia.caixa.testes.gerar_pdfs import ADVERSOS, COR_DE_FUNDO, pdf_simples
from ia.caixa.testes.marcas import requer_linux, requer_poppler
from ia.comum import pontos

pytestmark = [requer_poppler, requer_linux]

PROGRAMA = Path(dentro.__file__).resolve()

# Casos que o programa de dentro não decide: o tempo esgotado é do hospedeiro, e o
# tipo e o tamanho da entrada são conferidos antes de existir máquina virtual.
FORA_DE_DENTRO = ("demora", "nao_e_pdf", "entrada_grande_demais")
CASOS_DE_DENTRO = [nome for nome in ADVERSOS if nome not in FORA_DE_DENTRO]


def _poppler():
    return dentro.Poppler(pdfinfo=shutil.which("pdfinfo"), pdftoppm=shutil.which("pdftoppm"))


def _arquivos(pasta, pdf, lim=LIMITES):
    entrada = pasta / "entrada.img"
    entrada.write_bytes(montar_entrada(pdf, lim))
    saida = pasta / "saida.img"
    saida.write_bytes(bytes(dentro.TAMANHO_BLOCO_ESTADO))
    trabalho = pasta / "trabalho"
    trabalho.mkdir()
    argumentos = ["--entrada", str(entrada), "--saida", str(saida), "--trabalho", str(trabalho)]
    return argumentos, saida


def _abrir(pasta, pdf, lim=LIMITES):
    """Roda `principal` com o poppler de verdade; devolve o estado e o corpo escrito."""
    argumentos, saida = _arquivos(pasta, pdf, lim)
    assert dentro.principal(argumentos, poppler=_poppler()) == 0
    dados = saida.read_bytes()
    return ler_estado(dados[:dentro.TAMANHO_BLOCO_ESTADO], LIMITES), dados[dentro.TAMANHO_BLOCO_ESTADO:]


def _perto(pixel, cor):
    return len(pixel) == 3 and all(abs(a - b) <= 2 for a, b in zip(pixel, cor))


def test_pdfinfo_tem_o_formato_esperado(tmp_path):
    arquivo = tmp_path / "girada.pdf"
    arquivo.write_bytes(pdf_simples(1, rotacao=90))
    resultado = subprocess.run([shutil.which("pdfinfo"), "-box", "-f", "1", "-l", "1", str(arquivo)],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    texto = resultado.stdout.decode("utf-8", "replace")
    assert resultado.returncode == 0, resultado.stderr.decode("utf-8", "replace")
    assert re.search(r"^Page\s+1 MediaBox:", texto, re.MULTILINE), texto
    assert re.search(r"^Page\s+1 rot:", texto, re.MULTILINE), texto
    # E o programa de dentro lê o texto real como espera.
    assert dentro.ler_paginas(texto) == 1
    assert dentro.ler_caixas(texto, 1) == [dentro.Pagina(595.0, 842.0, 90)]


# A 200 pontos por polegada é o serviço; a 150, os quadros de teste da Tarefa 15.
# A fórmula de `dimensoes` é ceil(lado * dpi / 72); se o pdftoppm arredondar de
# outro jeito (por exemplo ceil(lado * (dpi / 72.0))), a 150 a diferença é de 1
# ponto em 612 x 792 e em 1800 x 1152, e é este teste que mostra.
@pytest.mark.parametrize("dpi", [200, 150])
@pytest.mark.parametrize("largura, altura, rotacao", [
    pytest.param(595.0, 842.0, 0, id="a4"),
    pytest.param(612.0, 792.0, 0, id="carta"),
    pytest.param(595.0, 842.0, 90, id="girada"),
    pytest.param(1800.0, 1152.0, 0, id="no_limite"),
])
def test_dimensoes_batem_com_pdftoppm(tmp_path, largura, altura, rotacao, dpi):
    estado, corpo = _abrir(tmp_path, pdf_simples(1, largura, altura, rotacao),
                           dataclasses.replace(LIMITES, dpi=dpi))
    assert estado == Estado(1, None, 1, len(corpo)), estado
    [(cabecalho, _)] = list(pontos.ler_quadros(io.BytesIO(corpo)))
    previsto = dentro.dimensoes(dentro.Pagina(largura, altura, rotacao), dpi)
    assert (cabecalho.largura, cabecalho.altura) == previsto, (
        "pdftoppm entregou %d x %d; dimensoes previu %d x %d (%s x %s pt, rotação %d, %d dpi)"
        % (cabecalho.largura, cabecalho.altura, previsto[0], previsto[1], largura, altura,
           rotacao, dpi))
    assert cabecalho.dpi == dpi


@pytest.mark.parametrize("nome", CASOS_DE_DENTRO)
def test_casos_no_programa_de_dentro(tmp_path, nome):
    caso = ADVERSOS[nome]
    estado, corpo = _abrir(tmp_path, caso.gerar())
    if isinstance(caso.esperado, str):
        assert estado == Estado(2, caso.esperado, 0, 0)
        return
    assert estado == Estado(1, None, caso.esperado, len(corpo))
    paginas = 0
    for cabecalho, pontos_da_pagina in pontos.ler_quadros(io.BytesIO(corpo)):
        paginas += 1
        assert cabecalho.dpi == LIMITES.dpi
        # Perto do canto só há o fundo: a página foi pintada de verdade.
        inicio = (2 * cabecalho.largura + 2) * 3
        pixel = tuple(pontos_da_pagina[inicio:inicio + 3])
        assert _perto(pixel, COR_DE_FUNDO), (cabecalho.pagina, pixel)
    assert paginas == caso.esperado


def _grupo(numero):
    """Nomes dos processos vivos (não zumbis) do grupo de processos `numero`."""
    nomes = []
    for pasta in Path("/proc").iterdir():
        if not pasta.name.isdigit():
            continue
        try:
            texto = (pasta / "stat").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        nome = texto[texto.index("(") + 1:texto.rindex(")")]
        campos = texto[texto.rindex(")") + 2:].split()
        if int(campos[2]) == numero and campos[0] != "Z":
            nomes.append(nome)
    return nomes


def test_demora_nao_termina_em_10_s(tmp_path):
    argumentos, saida = _arquivos(tmp_path, ADVERSOS["demora"].gerar())
    # Grupo de processos próprio: no fim, o pdftoppm morre junto com o programa, em
    # vez de ficar órfão gastando processador na máquina de teste.
    processo = subprocess.Popen(
        [sys.executable, "-I", "-B", "-S", str(PROGRAMA)] + argumentos,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        start_new_session=True)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            processo.communicate(timeout=10)
        # Passou do pdfinfo e está renderizando; nenhum estado foi escrito.
        assert "pdftoppm" in _grupo(processo.pid)
        assert ler_estado(saida.read_bytes()[:dentro.TAMANHO_BLOCO_ESTADO], LIMITES) is None
    finally:
        try:
            os.killpg(processo.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        processo.communicate()
    prazo = time.monotonic() + 10
    while _grupo(processo.pid) and time.monotonic() < prazo:
        time.sleep(0.1)
    assert _grupo(processo.pid) == []
