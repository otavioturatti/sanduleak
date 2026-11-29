"""O `impresso` do item no formato do contrato (seção 8.3), a partir da entrada crua do modelo (R22).

A leitura guarda o `impresso` como o modelo devolveu: em geral um objeto com exame,
valor, unidade e referência, às vezes a lista enxuta de quatro posições que
conferir_pagina também aceita. O contrato mostra sempre os quatro campos, cada um
texto ou nulo, como impressos. Esta é a única regra dessa conversão: o simulador
(montar_dados) e o módulo de ingestão usam esta mesma função.

A regra:
  - objeto: cada campo pelo nome; campo que falta sai nulo; chave a mais some;
  - lista: os campos pela posição (0 a 3), como em conferir_pagina; posição que falta
    sai nula; o que passa da quarta posição some;
  - qualquer outra entrada (texto solto, número, nulo): os quatro campos nulos.
Cada campo:
  - texto: como veio, sem tirar espaço nem trocar nada (vazio continua vazio);
  - número (inteiro ou decimal finito, nunca booleano): o texto do número, como
    o Python escreve (79 vira "79", 13.2 vira "13.2");
  - lista não vazia só de textos e números: um texto por linha, na ordem. É a faixa
    de referência impressa em várias linhas (uma por idade), que aparece assim em 136
    entradas das rodadas gravadas;
  - o resto (nulo, booleano, objeto, lista com outra coisa, NaN, infinito): nulo,
    porque não é cópia de texto impresso.

Nunca muda a entrada e nunca levanta exceção. Só biblioteca padrão.
"""
from __future__ import annotations

import math

CAMPOS_DO_IMPRESSO = ("exame", "valor", "unidade", "referencia")


def _texto_do_escalar(valor: object) -> str | None:
    """Texto ou número viram texto; o resto, None. Subclasse vira o tipo comum, sem o __str__ dela."""
    if isinstance(valor, str):
        return str.__str__(valor)
    if isinstance(valor, bool):
        return None
    try:
        if isinstance(valor, int):
            return int.__repr__(valor)
        if isinstance(valor, float) and math.isfinite(valor):
            return float.__repr__(valor)
    except ValueError:  # do Python 3.11 em diante, inteiro com mais de 4300 algarismos
        return None
    return None


def _campo(valor: object) -> str | None:
    texto = _texto_do_escalar(valor)
    if texto is not None or not isinstance(valor, list) or not valor:
        return texto
    linhas = [_texto_do_escalar(parte) for parte in valor]
    if any(linha is None for linha in linhas):
        return None
    return "\n".join(linhas)


def impresso_para_contrato(cru: object) -> dict:
    """Os quatro campos da seção 8.3 (exame, valor, unidade, referencia), cada um texto ou nulo."""
    if isinstance(cru, dict):
        return {campo: _campo(cru.get(campo)) for campo in CAMPOS_DO_IMPRESSO}
    if isinstance(cru, list):
        return {campo: _campo(cru[posicao]) if posicao < len(cru) else None
                for posicao, campo in enumerate(CAMPOS_DO_IMPRESSO)}
    return dict.fromkeys(CAMPOS_DO_IMPRESSO)
