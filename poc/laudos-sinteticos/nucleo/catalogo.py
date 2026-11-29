"""Leitura do catálogo de exames e das configurações dos laboratórios fictícios.

Convenção de conversão (a mesma escrita no catálogo):
    valor na unidade canônica = valor na unidade alternativa x fator + deslocamento
"""
from __future__ import annotations

import json
from pathlib import Path

from . import RAIZ

CAMINHO_CATALOGO = RAIZ / "catalogo_exames.json"
PASTA_LABORATORIOS = RAIZ / "laboratorios"


def carregar_catalogo(caminho: Path = CAMINHO_CATALOGO) -> dict:
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    dados["por_id"] = {e["id"]: e for e in dados["exames"]}
    dados["ordem"] = {e["id"]: i for i, e in enumerate(dados["exames"])}
    return dados


def carregar_laboratorios(pasta: Path = PASTA_LABORATORIOS) -> dict[str, dict]:
    """Um arquivo JSON por laboratório. Para criar um laboratório novo, basta um JSON novo."""
    labs: dict[str, dict] = {}
    for arquivo in sorted(Path(pasta).glob("*.json")):
        lab = json.loads(arquivo.read_text(encoding="utf-8"))
        labs[lab["id"]] = lab
    return labs


def especificacao_unidade(exame: dict, unidade: str) -> dict:
    """Devolve fator, deslocamento e casas decimais de uma unidade aceita pelo exame."""
    if unidade == exame["unidade_canonica"]:
        return {
            "unidade": unidade,
            "fator": 1.0,
            "deslocamento": 0.0,
            "casas_decimais": exame["casas_decimais"],
        }
    for alt in exame.get("unidades_alternativas", []):
        if alt["unidade"] == unidade:
            return {
                "unidade": unidade,
                "fator": float(alt["fator"]),
                "deslocamento": float(alt.get("deslocamento", 0.0)),
                "casas_decimais": alt.get("casas_decimais", exame["casas_decimais"]),
            }
    raise KeyError(f"Unidade {unidade!r} não cadastrada para o exame {exame['id']!r}")


def para_unidade(valor_canonico: float, spec: dict) -> float:
    return (valor_canonico - spec["deslocamento"]) / spec["fator"]


def para_canonica(valor: float, spec: dict) -> float:
    return valor * spec["fator"] + spec["deslocamento"]


def todas_as_unidades(exame: dict) -> list[str]:
    return [exame["unidade_canonica"]] + [a["unidade"] for a in exame.get("unidades_alternativas", [])]
