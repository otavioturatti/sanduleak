"""impresso_para_contrato: a entrada crua do modelo vira o objeto de quatro campos da seção 8.3 (R22)."""
import copy
import math

import pytest

from ia.contrato.esquema import validar_consulta
from ia.contrato.impresso import CAMPOS_DO_IMPRESSO, impresso_para_contrato
from ia.contrato.testes.ajuda import consulta_em

NULOS = {"exame": None, "valor": None, "unidade": None, "referencia": None}


def test_campos_na_ordem_da_secao_8_3():
    assert CAMPOS_DO_IMPRESSO == ("exame", "valor", "unidade", "referencia")


def test_objeto_de_quatro_textos_sai_igual_e_em_copia():
    cru = {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL", "referencia": "11,5 a 15,5"}
    saida = impresso_para_contrato(cru)
    assert saida == cru and saida is not cru
    assert list(saida) == list(CAMPOS_DO_IMPRESSO)


@pytest.mark.parametrize("cru, esperado", [
    # Texto como veio, sem tirar espaço nem trocar vírgula; vazio continua vazio.
    ({"exame": "  TGO (AST) ", "valor": "<5", "unidade": "", "referencia": "até 40"},
     {"exame": "  TGO (AST) ", "valor": "<5", "unidade": "", "referencia": "até 40"}),
    # Número vira o texto dele; o número não é reescrito em outra forma.
    ({"exame": "Glicose de jejum", "valor": 79, "unidade": "mg/dL"},
     {"exame": "Glicose de jejum", "valor": "79", "unidade": "mg/dL", "referencia": None}),
    ({"exame": "Hemoglobina", "valor": 13.2, "unidade": "g/dL", "referencia": -0.5},
     {"exame": "Hemoglobina", "valor": "13.2", "unidade": "g/dL", "referencia": "-0.5"}),
    # Campo que falta sai nulo; chave a mais some.
    ({"exame": "Hemoglobina"}, {**NULOS, "exame": "Hemoglobina"}),
    ({"exame": "Hemoglobina", "valor": "13,2", "observacao": "xyz", "Valor": "1"},
     {**NULOS, "exame": "Hemoglobina", "valor": "13,2"}),
    ({}, NULOS),
    # Tipos estranhos no campo: booleano, objeto, NaN e infinito não são cópia de texto impresso.
    ({"exame": True, "valor": False, "unidade": {"u": "g/dL"}, "referencia": float("nan")}, NULOS),
    ({"exame": None, "valor": float("inf"), "unidade": float("-inf"), "referencia": {}}, NULOS),
])
def test_objeto(cru, esperado):
    assert impresso_para_contrato(cru) == esperado


@pytest.mark.parametrize("cru, esperado", [
    # Lista enxuta, como conferir_pagina aceita: exame, valor, unidade, referência, por posição.
    (["TGO", "25", "U/L", None], {"exame": "TGO", "valor": "25", "unidade": "U/L", "referencia": None}),
    (["TGO", 25], {"exame": "TGO", "valor": "25", "unidade": None, "referencia": None}),
    (["TGO", "25", "U/L", "até 40", "sobra", 7], {"exame": "TGO", "valor": "25", "unidade": "U/L", "referencia": "até 40"}),
    ([], NULOS),
    ([True, {"x": 1}, None, False], NULOS),
])
def test_lista(cru, esperado):
    assert impresso_para_contrato(cru) == esperado


def test_referencia_em_varias_linhas_vira_um_texto_por_linha():
    """136 entradas das rodadas gravadas trazem a referência como lista de linhas (uma por faixa de idade)."""
    linhas = ["Até 11 anos: 11,5 - 15,5", "12 a 17 anos: 12,0 - 16,0"]
    esperado = "Até 11 anos: 11,5 - 15,5\n12 a 17 anos: 12,0 - 16,0"
    assert impresso_para_contrato(["Hemoglobina", "10,6 g/dL", None, linhas])["referencia"] == esperado
    assert impresso_para_contrato({"exame": "Hemoglobina", "referencia": linhas})["referencia"] == esperado
    assert impresso_para_contrato({"valor": ["4,25", 4.3]})["valor"] == "4,25\n4.3"


@pytest.mark.parametrize("campo", [[], [None], ["a", None], ["a", True], ["a", {"b": "c"}], ["a", ["b"]], ["a", float("nan")]])
def test_lista_dentro_do_campo_so_de_textos_e_numeros(campo):
    assert impresso_para_contrato({"referencia": campo})["referencia"] is None


@pytest.mark.parametrize("cru", ["Hemoglobina 13,2 g/dL", "", None, 7, 2.5, True, False, b"%PDF-", ("TGO", "25"),
                                 {"TGO", "25"}, object()])
def test_entrada_que_nao_e_objeto_nem_lista_sai_toda_nula(cru):
    assert impresso_para_contrato(cru) == NULOS


def test_nao_muda_a_entrada():
    cru = {"exame": "Hemoglobina", "valor": 13.2, "referencia": ["a", "b"], "extra": {"x": [1]}}
    antes = copy.deepcopy(cru)
    impresso_para_contrato(cru)
    lista = ["TGO", 25, None, ["x"]]
    impresso_para_contrato(lista)
    assert cru == antes and lista == ["TGO", 25, None, ["x"]]


def test_inteiro_enorme_nao_derruba():
    """Do Python 3.11 em diante, str() de inteiro com mais de 4300 algarismos levanta ValueError."""
    saida = impresso_para_contrato({"valor": 10 ** 5000})
    assert saida["valor"] is None or (isinstance(saida["valor"], str) and saida["valor"].startswith("1000"))


ESTRANHOS = [
    {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL", "referencia": "11,5 a 15,5"},
    ["TGO", "25", "U/L", ["linha 1", "linha 2"]], ["TGO"], [], {}, None, "texto", 3, True,
    {"exame": 1, "valor": 2.5, "unidade": True, "referencia": None}, {"exame": [1, "a"], "valor": [[1]], "unidade": [{}]},
    {"valor": float("nan"), "referencia": [float("inf")]},
]


@pytest.mark.parametrize("cru", ESTRANHOS)
def test_saida_sempre_dentro_do_contrato(cru):
    saida = impresso_para_contrato(cru)
    assert list(saida) == list(CAMPOS_DO_IMPRESSO)
    assert all(v is None or type(v) is str for v in saida.values())
    assert not any(isinstance(v, str) and v.lower() in ("nan", "inf", "-inf", "true", "false") for v in saida.values())
    # E passa no validador, dentro de um item de consulta pronta.
    consulta = consulta_em("pronto")
    consulta["paginas"][0]["itens"][0]["impresso"] = saida
    validar_consulta(consulta)


def test_subclasse_de_texto_e_de_numero_vira_texto_comum():
    class Texto(str):
        pass

    class Inteiro(int):
        def __str__(self):
            return "não é o número"

    saida = impresso_para_contrato({"exame": Texto("Hemoglobina"), "valor": Inteiro(13)})
    assert saida["exame"] == "Hemoglobina" and type(saida["exame"]) is str
    assert saida["valor"] == "13"
    assert not math.isnan(float(saida["valor"]))
