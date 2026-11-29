"""Nenhum texto do trabalho da leitura pode ter travessão nem meia-risca (U+2012 a U+2015)."""
from __future__ import annotations

from pathlib import Path

# Os caracteres proibidos, montados pelo código para não aparecerem neste arquivo.
PROIBIDOS = "".join(chr(c) for c in range(0x2012, 0x2016))

RAIZ = Path(__file__).resolve().parents[3]

PASTAS_IGNORADAS = {"__pycache__"}
SUFIXOS_BINARIOS = {".pyc", ".pyo", ".png", ".jpg", ".jpeg", ".pdf", ".gz", ".tgz", ".zip", ".whl", ".img"}

ARQUIVOS_AVULSOS = [
    "poc/testes/maquina/ler_pelo_servico.py",
    "infra/poc-gcp/maquina/empacotar-leitura.sh",
    "infra/poc-gcp/maquina/montar-imagem-leitura.sh",
    "infra/poc-gcp/maquina/rodar-rodada-servico.sh",
    "infra/poc-gcp/maquina/gerar-tarefas-leitura.sh",
    "docs/superpowers/plans/2026-11-23-leitura.md",
]


def _arquivos_a_varrer() -> list[Path]:
    arquivos = []
    for caminho in sorted((RAIZ / "ia").rglob("*")):
        if not caminho.is_file():
            continue
        if PASTAS_IGNORADAS.intersection(caminho.relative_to(RAIZ).parts):
            continue
        if caminho.suffix.lower() in SUFIXOS_BINARIOS:
            continue
        arquivos.append(caminho)
    arquivos += [RAIZ / nome for nome in ARQUIVOS_AVULSOS if (RAIZ / nome).is_file()]
    tarefas = RAIZ / "infra" / "poc-gcp" / "maquina" / "tarefas"
    if tarefas.is_dir():
        arquivos += sorted(tarefas.glob("*leitura*.sh"))
    return arquivos


def test_proibidos_sao_os_quatro_caracteres():
    assert [hex(ord(c)) for c in PROIBIDOS] == ["0x2012", "0x2013", "0x2014", "0x2015"]


def test_varre_ao_menos_este_arquivo():
    assert Path(__file__).resolve() in [a.resolve() for a in _arquivos_a_varrer()]


def test_sem_travessao():
    achados = []
    for arquivo in _arquivos_a_varrer():
        texto = arquivo.read_bytes().decode("utf-8", errors="replace")
        for numero, linha in enumerate(texto.splitlines(), start=1):
            if any(c in linha for c in PROIBIDOS):
                achados.append(f"{arquivo.relative_to(RAIZ).as_posix()}:{numero}")
    assert achados == []
