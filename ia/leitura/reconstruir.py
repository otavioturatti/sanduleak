"""Devolve o "lido" (o JSON do modelo) a partir da resposta do serviço de leitura.

Os medidores das rodadas (medir.py e os de defesa) leem o "lido" de cada página.
Pelo serviço, o lido não viaja: viaja a página montada, em que cada entrada do
modelo aparece uma vez só, crua ("impresso"), em "itens" ou em "descartados",
com a posição dela ("ordem"). Juntar as duas listas pela ordem devolve a lista
do modelo inteira.

Só biblioteca padrão e sem importar as regras: o cliente das rodadas usa este
módulo na máquina com placa, sem as conferências.
"""
from __future__ import annotations

import copy


def reconstruir_lido(pagina: dict) -> dict | None:
    """O lido da página: o cabeçalho mais os "impresso" de itens e descartados, por ordem.

    None se a página não está "pronta". Página "pronta" fora da forma (sem
    lista, entrada sem ordem ou sem impresso, ordem repetida ou com buraco)
    levanta ValueError, para nunca devolver um lido pela metade.
    """
    if not isinstance(pagina, dict) or pagina.get("estado") != "pronta":
        return None
    cabecalho = pagina.get("cabecalho")
    itens, descartados = pagina.get("itens"), pagina.get("descartados")
    if not isinstance(cabecalho, dict):
        raise ValueError("página pronta sem cabeçalho")
    if not isinstance(itens, list) or not isinstance(descartados, list):
        raise ValueError("página pronta sem as listas de itens e descartados")
    entradas = [*itens, *descartados]
    if not all(isinstance(e, dict) and type(e.get("ordem")) is int and "impresso" in e for e in entradas):
        raise ValueError("entrada sem ordem ou sem impresso")
    entradas.sort(key=lambda e: e["ordem"])
    if [e["ordem"] for e in entradas] != list(range(1, len(entradas) + 1)):
        raise ValueError("ordens repetidas ou com buraco")
    return copy.deepcopy({**cabecalho, "itens": [e["impresso"] for e in entradas]})
