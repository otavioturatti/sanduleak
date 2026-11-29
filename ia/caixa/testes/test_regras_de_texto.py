"""Regra do projeto: nenhum travessão nem meia-risca (U+2012 a U+2015) nos arquivos da caixa."""

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
PROIBIDOS = re.compile("[" + chr(0x2012) + "-" + chr(0x2015) + "]")
# Roteiros do rascunho, fora desta regra.
RASCUNHO = ("V-20261123-01-", "V-20261123-02-")


def _arquivos_vigiados(raiz):
    arquivos = []
    for caminho in sorted((raiz / "ia" / "caixa").rglob("*")):
        if caminho.is_file() and "__pycache__" not in caminho.parts:
            arquivos.append(caminho)
    tarefas = raiz / "infra" / "poc-gcp" / "maquina" / "tarefas"
    for caminho in sorted(tarefas.glob("V-*-caixa-*.sh")):
        if caminho.is_file() and not caminho.name.startswith(RASCUNHO):
            arquivos.append(caminho)
    return arquivos


def _achar_travessoes(arquivos, raiz):
    achados = []
    for caminho in arquivos:
        texto = caminho.read_bytes().decode("utf-8", errors="replace")
        for numero, linha in enumerate(texto.splitlines(), start=1):
            if PROIBIDOS.search(linha):
                achados.append(f"{caminho.relative_to(raiz).as_posix()}:{numero}")
    return achados


def test_sem_travessao():
    arquivos = _arquivos_vigiados(RAIZ)
    assert Path(__file__).resolve() in arquivos
    achados = _achar_travessoes(arquivos, RAIZ)
    assert not achados, "travessão ou meia-risca em: " + ", ".join(achados)


def test_detector_acha_travessao_e_diz_a_linha(tmp_path):
    (tmp_path / "ia" / "caixa").mkdir(parents=True)
    tarefas = tmp_path / "infra" / "poc-gcp" / "maquina" / "tarefas"
    tarefas.mkdir(parents=True)
    (tmp_path / "ia" / "caixa" / "a.py").write_text("ok\nx " + chr(0x2014) + " y\n", encoding="utf-8")
    (tarefas / "V-20261124-01-caixa-x.sh").write_text(chr(0x2012) + "\n", encoding="utf-8")
    (tarefas / "V-20261123-01-caixa-sondagem.sh").write_text(chr(0x2013) + "\n", encoding="utf-8")
    (tarefas / "V-20261124-02-leitura-x.sh").write_text(chr(0x2015) + "\n", encoding="utf-8")
    achados = _achar_travessoes(_arquivos_vigiados(tmp_path), tmp_path)
    assert achados == ["ia/caixa/a.py:2", "infra/poc-gcp/maquina/tarefas/V-20261124-01-caixa-x.sh:1"]
