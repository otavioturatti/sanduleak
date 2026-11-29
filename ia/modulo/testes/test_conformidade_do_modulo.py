"""Tarefa 10 do módulo: o conjunto de conformidade do contrato (ia/contrato/conformidade.py) contra o módulo de pé.

É a mesma régua que o simulador passa: se o módulo cumpre a Parte 1 do contrato, a aplicação do Kristen troca
um pelo outro sem mudar nada. Caixa falsa e leitura falsa; dois PDFs fictícios do lote L-20261121-04.
"""
from __future__ import annotations

import pytest

pytest.importorskip("cryptography", reason="requer cryptography")

from ia.contrato.conformidade import rodar_conformidade  # noqa: E402
from ia.modulo.testes.test_servico import laudos_em_pasta, modulo_de_pe, subir_modulo  # noqa: E402,F401


def test_conformidade(modulo_de_pe, laudos_em_pasta):
    # O código de acesso da aplicação é o do módulo de pé, diferente dos da caixa e da leitura (a partida
    # recusa códigos repetidos).
    assert rodar_conformidade(modulo_de_pe.url, modulo_de_pe.codigo, laudos_em_pasta, intervalo_s=0.1,
                              tempo_limite_s=60) == []
