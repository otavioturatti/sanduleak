"""Leitura e escrita de arquivos do lote, com proteção contra apagar pastas fora do projeto."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from . import RAIZ

MARCADOR_LOTE = "lote.json"


def configurar_console() -> None:
    """Garante acentuação correta no terminal do Windows."""
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def resolver_saida(caminho: str | Path) -> Path:
    p = Path(caminho)
    return (p if p.is_absolute() else RAIZ / p).resolve()


def limpar_pasta_de_lote(pasta: Path) -> None:
    """Apaga uma pasta de saída anterior, mas só se ela for um lote gerado por estes scripts."""
    if not pasta.exists():
        return
    vazia = not any(pasta.iterdir())
    if vazia:
        return
    if not (pasta / MARCADOR_LOTE).exists():
        raise SystemExit(
            f"Recusado: {pasta} não tem {MARCADOR_LOTE}, então não parece um lote gerado aqui. "
            "Apague à mão ou escolha outra pasta."
        )
    shutil.rmtree(pasta)


def escrever_json(caminho: Path, dados: dict | list) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def ler_json(caminho: Path) -> dict:
    return json.loads(Path(caminho).read_text(encoding="utf-8"))
