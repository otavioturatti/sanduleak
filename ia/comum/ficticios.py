"""Trava de fictícios: só passa PDF cujo SHA-256 está em ficticios.json.

A lista é gerada por ia/comum/gerar_ficticios.py a partir dos lotes de
poc/laudos-sinteticos e guarda só o SHA-256 de cada laudo fictício.
Não existe parâmetro, opção nem configuração que desligue a trava (9.9).
"""
import functools
import json
import re
from pathlib import Path

CAMINHO = Path(__file__).with_name("ficticios.json")
_FORMATO = re.compile(r"[0-9a-fA-F]{64}")


def _e_sha256(texto: object) -> bool:
    return isinstance(texto, str) and _FORMATO.fullmatch(texto) is not None


def carregar_lista(caminho: Path) -> frozenset[str]:
    """Lê a lista e devolve os SHA-256 em minúsculas. Lista malformada é erro."""
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    if not isinstance(dados, dict) or not isinstance(dados.get("laudos"), list):
        raise ValueError(f"lista de fictícios malformada: {caminho}")
    resumos = set()
    for laudo in dados["laudos"]:
        resumo = laudo.get("sha256") if isinstance(laudo, dict) else None
        if not _e_sha256(resumo):
            raise ValueError(f"lista de fictícios com SHA-256 malformado: {caminho}")
        resumos.add(resumo.lower())
    return frozenset(resumos)


@functools.lru_cache(maxsize=1)
def _lista() -> frozenset[str]:
    return carregar_lista(CAMINHO)


def esta_na_lista(sha256: str) -> bool:
    """Verdadeiro só se o texto for um SHA-256 (64 hexadecimais) da lista."""
    if not _e_sha256(sha256):
        return False
    return sha256.lower() in _lista()
