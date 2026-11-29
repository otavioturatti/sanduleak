"""Ajuda dos testes do contrato: mexer num exemplo por caminho e conferir a recusa."""
from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from ia.contrato.esquema import ContratoInvalido

EXEMPLOS = Path(__file__).resolve().parents[1] / "exemplos"


def _segmentos(caminho: str) -> list:
    """Segmentos separados por ponto; segmento só de dígitos é índice de lista."""
    return [int(s) if re.fullmatch(r"[0-9]+", s) else s for s in caminho.split(".")]


def _pai(obj, segmentos: list):
    for segmento in segmentos[:-1]:
        obj = obj[segmento]
    return obj


def por(caminho: str, valor) -> Callable[[object], None]:
    """Função que põe `valor` (uma cópia dele) no caminho, criando a chave se não existir."""
    segmentos = _segmentos(caminho)

    def mudar(obj) -> None:
        _pai(obj, segmentos)[segmentos[-1]] = copy.deepcopy(valor)

    return mudar


def tirar(caminho: str) -> Callable[[object], None]:
    """Função que tira a chave (ou o item de lista) do caminho."""
    segmentos = _segmentos(caminho)

    def mudar(obj) -> None:
        del _pai(obj, segmentos)[segmentos[-1]]

    return mudar


def exemplo(nome: str) -> dict:
    """Lê ia/contrato/exemplos/<nome>. Cada chamada devolve um objeto novo."""
    return json.loads((EXEMPLOS / nome).read_text(encoding="utf-8"))


# A data da coleta do primeiro bloco da seção 8.3. Pela R13, ela só aparece em pronto,
# e por isso consulta_lendo.json não a traz.
DATA_COLETA_DA_SECAO_8_3 = {"valor": "2026-03-14", "situacao": "aceitar", "motivos": []}


def consulta_em(estado: str) -> dict:
    """Uma consulta válida no estado pedido, montada a partir dos exemplos da seção 8.3.

    lendo é consulta_lendo.json; recusado, consulta_recusada.json; recebido e abrindo
    só têm protocolo, estado e versoes.modulo; aguardando_leitura tira de lendo o que
    ainda não existe; pronto põe a página 2 em falhou e acrescenta a data da coleta.
    Cada chamada devolve um objeto novo.
    """
    consulta = exemplo("consulta_lendo.json")
    if estado == "lendo":
        return consulta
    if estado == "recusado":
        return exemplo("consulta_recusada.json")
    if estado in ("recebido", "abrindo"):
        return {"protocolo": consulta["protocolo"], "estado": estado, "versoes": {"modulo": "0.1.0"}}
    if estado == "aguardando_leitura":
        consulta["estado"] = estado
        consulta["versoes"] = {k: consulta["versoes"][k] for k in ("modulo", "imagem_da_caixa", "isolamento")}
        consulta["documento"] = {k: consulta["documento"][k] for k in ("paginas", "copia_limpa")}
        for pagina in consulta["paginas"]:
            pagina.update(estado="aguardando", endireitada=False, itens=[])
        return consulta
    if estado == "pronto":
        consulta["estado"] = estado
        consulta["paginas"][1].update(estado="falhou", itens=[])
        documento = consulta["documento"]
        consulta["documento"] = {  # na ordem do bloco da seção 8.3
            "paginas": documento["paginas"], "copia_limpa": documento["copia_limpa"],
            "laboratorio": documento["laboratorio"], "paciente": documento["paciente"],
            "data_coleta": copy.deepcopy(DATA_COLETA_DA_SECAO_8_3), "data_liberacao": documento["data_liberacao"],
        }
        return consulta
    raise ValueError(f"estado desconhecido: {estado!r}")


def rejeita(validar, base: object, mudar, erro: str) -> None:
    """Confere que `validar` recusa a base mudada e que `erro` está entre os erros achados.

    `erro` é o erro inteiro, "<caminho>: <mensagem>", e não só o caminho: assim a
    recusa não passa por um erro acidental no mesmo caminho. `base` é o nome de um
    exemplo, se for texto, ou o próprio objeto. `mudar` é uma função ou uma lista
    delas, aplicadas numa cópia profunda.
    """
    obj = copy.deepcopy(exemplo(base) if isinstance(base, str) else base)
    for mudanca in (mudar if isinstance(mudar, (list, tuple)) else [mudar]):
        mudanca(obj)
    with pytest.raises(ContratoInvalido) as recusa:
        validar(obj)
    assert erro in recusa.value.erros, recusa.value.erros
