"""Testes de ia/leitura/pos_modelo.py e ia/leitura/reconstruir.py.

Todos os nomes, valores e laudos daqui são fictícios.
"""
from __future__ import annotations

import copy
import json
import math
import subprocess
import sys

import pytest

from ia.leitura import pos_modelo, regras
from ia.leitura.pos_modelo import (
    CAMPOS_CABECALHO,
    MOTIVO_ENTRADA_NAO_E_OBJETO,
    MOTIVOS_NOVOS,
    conferir_documento,
    montar_pagina,
)
from ia.leitura.reconstruir import reconstruir_lido

CAT = regras.carregar()
CAMPOS = ("exame", "valor", "unidade", "referencia")
CHAVES_DO_ITEM = {"ordem", "impresso", "exame_id", "valor", "unidade", "valor_padrao", "unidade_padrao",
                  "situacao", "motivos", "ajustes"}
CHAVES_DO_DESCARTADO = {"ordem", "impresso", "motivos"}


def itens_de(*linhas):
    return montar_pagina({"laboratorio": "Laboratório Fictício", "itens": [dict(zip(CAMPOS, l)) for l in linhas]}, CAT)["itens"]


def test_nomes_fixos():
    assert CAMPOS_CABECALHO == ("laboratorio", "paciente", "data_coleta", "data_liberacao")
    assert MOTIVOS_NOVOS == ("valor_com_sinal", "sem_unidade_para_converter")
    assert MOTIVO_ENTRADA_NAO_E_OBJETO == "entrada_nao_e_objeto"


@pytest.mark.parametrize("exame,valor,unidade,padrao,unidade_padrao", [
    ("Glicose de jejum", "4,5", "mmol/L", 81.072, "mg/dL"),
    ("Hemoglobina glicada", "37", "mmol/mol", 5.53676, "%"),
    ("Leucócitos", "7,5", "x10³/µL", 7500.0, "/mm³"),
    ("Hemoglobina", "125", "g/L", 12.5, "g/dL"),
    ("Plaquetas", "250.000", "/mm³", 250000.0, "/mm³"),
    ("TGO", "25", None, 25.0, "U/L"),                 # sem unidade, um fator só
    ("VCM", "85", "f1", 85.0, "fL"),                  # unidade parecida
    ("Glicose de jejum", "4,51 mmol/L", None, 81.25216, "mg/dL")])  # unidade veio do valor
def test_conversao_com_fatores_do_catalogo(exame, valor, unidade, padrao, unidade_padrao):
    [i] = itens_de((exame, valor, unidade, None))
    assert i["situacao"] == "aceitar"
    assert i["valor_padrao"] == pytest.approx(padrao, abs=1e-6) and i["unidade_padrao"] == unidade_padrao
    assert i["motivos"] == [] and set(i) == CHAVES_DO_ITEM


def test_item_aceito_por_inteiro():
    [i] = itens_de(("Glicose de jejum", "4,51 mmol/L", None, "3,9 a 5,5"))
    assert i == {"ordem": 1, "impresso": {"exame": "Glicose de jejum", "valor": "4,51 mmol/L", "unidade": None, "referencia": "3,9 a 5,5"},
                 "exame_id": "glicose_jejum", "valor": 4.51, "unidade": "mmol/L", "valor_padrao": 81.25216,
                 "unidade_padrao": "mg/dL", "situacao": "aceitar", "motivos": [],
                 "ajustes": ["texto_separado_do_valor", "unidade_veio_do_valor"]}


def test_sem_unidade_com_fatores_diferentes():
    [i] = itens_de(("Glicose de jejum", "85", None, None))
    assert (i["situacao"], i["motivos"], i["valor"], i["valor_padrao"]) == ("confirmar", ["sem_unidade_para_converter"], 85.0, None)
    assert i["unidade_padrao"] is None


def test_valor_com_sinal():
    [i] = itens_de(("Glicose de jejum", "<99", "mg/dL", None))
    assert (i["situacao"], i["motivos"], i["valor"], i["impresso"]["valor"]) == ("confirmar", ["valor_com_sinal"], None, "<99")
    assert i["valor_padrao"] is None and i["unidade_padrao"] is None


def test_os_dois_motivos_novos_na_ordem():
    [i] = itens_de(("Glicose de jejum", "> 99", None, None))
    assert (i["situacao"], i["motivos"], i["valor"], i["valor_padrao"]) == ("confirmar", list(MOTIVOS_NOVOS), None, None)


def test_motivo_novo_nao_contamina_a_pagina():
    sinal, hb = itens_de(("Glicose de jejum", "<99", "mg/dL", None), ("Hemoglobina", "13,2", "g/dL", None))
    assert sinal["situacao"] == "confirmar"
    assert hb["situacao"] == "aceitar" and hb["motivos"] == []


def test_confirmar_continua_confirmar():
    [i] = itens_de(("Exame Inventado Xyz", "5", None, None))
    assert (i["situacao"], i["motivos"], i["valor_padrao"]) == ("confirmar", ["nome_nao_reconhecido"], None)


def test_confirmar_da_conferencia_nao_ganha_motivo_novo():
    # TGO fora da faixa e com sinal: a conferência já mandou confirmar; os motivos são só os dela.
    [i] = itens_de(("TGO", "<900", "U/L", None))
    assert i["situacao"] == "confirmar"
    assert not set(i["motivos"]) & set(MOTIVOS_NOVOS)
    assert i["valor"] is None and i["valor_padrao"] is None


def test_valor_e_o_numero_que_a_conferencia_conferiu():
    # "12.5," passa na faixa como 12,5. Lido sem tirar a vírgula do fim, viraria 125.
    [i] = itens_de(("Hemoglobina", "12.5,", "g/dL", None))
    assert i["situacao"] == "aceitar"
    assert (i["valor"], i["valor_padrao"], i["unidade_padrao"]) == (12.5, 12.5, "g/dL")


@pytest.mark.parametrize("exame,valor,unidade", [
    ("Hemoglobina", "12 5", "g/dL"), ("Plaquetas", "1 234", "/mm³"), ("Glicose de jejum", "4,51 7", "mmol/L")])
def test_valor_que_a_conferencia_nao_conferiu_sai_nulo(exame, valor, unidade):
    # A conferência declarou valor_nao_numerico: nenhum número foi conferido, então nenhum é fabricado.
    [i] = itens_de((exame, valor, unidade, None))
    assert i["situacao"] == "confirmar" and "valor_nao_numerico" in i["motivos"]
    assert (i["valor"], i["valor_padrao"], i["impresso"]["valor"]) == (None, None, valor)


def test_numero_que_nao_cabe_num_float_vira_none():
    [i] = itens_de(("Glicose de jejum", "9" * 400, "mg/dL", None))
    assert i["situacao"] == "confirmar" and "fora_da_faixa_plausivel" in i["motivos"]
    assert i["valor"] is None and i["valor_padrao"] is None


def test_ordem_e_descartados():
    lido = {"itens": [{"exame": "HEMOGRAMA", "valor": None}, {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL"},
                      "lixo", None, {"exame": "Glicose de jejum", "valor": None},
                      {"exame": "Resultado", "valor": "85", "unidade": "mg/dL"}]}
    p = montar_pagina(lido, CAT)
    assert [i["ordem"] for i in p["itens"]] == [2, 5]
    assert p["descartados"] == [
        {"ordem": 1, "impresso": {"exame": "HEMOGRAMA", "valor": None}, "motivos": ["titulo_de_secao"]},
        {"ordem": 3, "impresso": "lixo", "motivos": ["entrada_nao_e_objeto"]},
        {"ordem": 4, "impresso": None, "motivos": ["entrada_nao_e_objeto"]},
        {"ordem": 6, "impresso": {"exame": "Resultado", "valor": "85", "unidade": "mg/dL"}, "motivos": ["linha_de_resultado_juntada"]}]
    juntou = p["itens"][1]
    assert juntou["impresso"] == {"exame": "Glicose de jejum", "valor": None}  # cru, sem o valor juntado
    assert juntou["valor"] == 85.0 and "valor_veio_da_linha_resultado" in juntou["ajustes"]
    assert juntou["unidade"] == "mg/dL" and juntou["situacao"] == "aceitar" and juntou["valor_padrao"] == 85.0
    assert reconstruir_lido(p) == {**dict.fromkeys(CAMPOS_CABECALHO), "itens": lido["itens"]}


def test_vazio_e_descartado():
    p = montar_pagina({"itens": [{}, [], {"exame": "  ", "valor": ""}]}, CAT)
    assert p["itens"] == []
    assert [(d["ordem"], d["motivos"]) for d in p["descartados"]] == [(1, ["vazio"]), (2, ["vazio"]), (3, ["vazio"])]


@pytest.mark.parametrize("lido", [[], "texto", None, {}, {"itens": "x"}, {"itens": None}, 5, {"itens": {"a": 1}}])
def test_forma_que_nao_serve_falhou(lido):
    p = montar_pagina(lido, CAT)
    assert p == {"estado": "falhou", "cabecalho": dict.fromkeys(CAMPOS_CABECALHO), "itens": [], "descartados": []}
    assert reconstruir_lido(p) is None


def test_pagina_sem_itens_fica_pronta():
    p = montar_pagina({"paciente": "Criança Fictícia 02", "itens": []}, CAT)
    assert (p["estado"], p["itens"], p["descartados"]) == ("pronta", [], [])
    assert reconstruir_lido(p) == {**dict.fromkeys(CAMPOS_CABECALHO), "paciente": "Criança Fictícia 02", "itens": []}


def test_formas_estranhas_nao_quebram():  # Foco da revisão 2
    lido = {"itens": [{"exame": "Glicose de jejum", "valor": 79, "unidade": "mg/dL"}, ["TGO", "25", "U/L", None], 7,
                      {"exame": ["a"], "valor": {"x": 1}}]}
    p = montar_pagina(lido, CAT)
    assert p["estado"] == "pronta" and len(p["itens"]) == 3
    assert p["descartados"] == [{"ordem": 3, "impresso": 7, "motivos": ["entrada_nao_e_objeto"]}]
    assert p["itens"][0]["impresso"] == {"exame": "Glicose de jejum", "valor": 79, "unidade": "mg/dL"}  # 79 continua número
    assert type(p["itens"][0]["impresso"]["valor"]) is int
    assert p["itens"][1]["impresso"] == ["TGO", "25", "U/L", None] and p["itens"][1]["exame_id"] == "tgo"
    assert p["itens"][2]["valor"] is None and p["itens"][2]["situacao"] == "confirmar"


ESTRANHAS = [
    None, True, False, 0, 1.5, "x", "", [], {}, [[]], [{"a": 1}], [None, None, None, None, None, None],
    {"exame": None, "valor": None}, {"exame": 5, "valor": 5}, {"exame": True, "valor": False},
    {"exame": "TGO", "valor": [1]}, {"exame": "TGO", "valor": "25", "unidade": {"u": 1}},
    {"exame": "TGO", "valor": "25", "unidade": 7}, {"exame": {"a": "b"}}, {"valor": "85"},
    {"exame": "Resultado", "valor": "5"}, ["Resultado", "5"], {"exame": "Glicose de jejum", "valor": "9" * 400},
    {"exame": "Glicose de jejum", "valor": "-5", "unidade": "mg/dL"}, {"exame": "Hemoglobina", "valor": "1.2.3"},
    {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL", "a mais": [1, {"b": None}]},
]


@pytest.mark.parametrize("entrada", ESTRANHAS, ids=range(len(ESTRANHAS)))
def test_entrada_estranha_sozinha(entrada):  # Foco da revisão 2, uma por página
    conferir_forma({"itens": [entrada]})


def test_entradas_estranhas_juntas():  # Foco da revisão 2, todas na mesma página
    conferir_forma({"laboratorio": [1, 2], "paciente": {"x": None}, "data_coleta": 20260102, "itens": copy.deepcopy(ESTRANHAS)})


def _aninhada(niveis):
    """Lista dentro de lista, montada sem recursão."""
    x = []
    for _ in range(niveis):
        x = [x]
    return x


FALHOU = {"estado": "falhou", "cabecalho": dict.fromkeys(CAMPOS_CABECALHO), "itens": [], "descartados": []}
HEMOGLOBINA = {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL"}


def _profundidade(x):
    """Níveis de dicionário e lista (escalar é 0), contados sem recursão e escritos aqui de novo, sem usar o módulo."""
    maior, pilha = 0, [(x, 1)]
    while pilha:
        atual, nivel = pilha.pop()
        filhos = atual.values() if isinstance(atual, dict) else atual if isinstance(atual, list) else None
        if filhos is not None:
            maior = max(maior, nivel)
            pilha.extend((f, nivel + 1) for f in filhos)
    return maior


def _lido_com_profundidade(niveis, onde):
    """Um lido com exatamente `niveis` níveis, contando o próprio lido como o nível 1."""
    if onde == "entrada":
        lido = {"itens": [dict(HEMOGLOBINA), _aninhada(niveis - 3)]}
    elif onde == "campo_do_item":
        lido = {"itens": [dict(HEMOGLOBINA), {"exame": "TGO", "valor": _aninhada(niveis - 4)}]}
    else:
        lido = {"paciente": _aninhada(niveis - 2), "itens": [dict(HEMOGLOBINA)]}
    assert _profundidade(lido) == niveis
    return lido


def test_teto_de_profundidade():
    assert pos_modelo.PROFUNDIDADE_MAXIMA == 64


@pytest.mark.parametrize("onde", ["entrada", "campo_do_item", "cabecalho"])
def test_65_niveis_falhou(onde):
    assert montar_pagina(_lido_com_profundidade(65, onde), CAT) == FALHOU


@pytest.mark.parametrize("onde", ["entrada", "campo_do_item", "cabecalho"])
def test_64_niveis_fica_pronta(onde):
    lido = _lido_com_profundidade(64, onde)
    p = conferir_forma(lido)
    assert p["estado"] == "pronta" and p["itens"][0]["exame_id"] == "hemoglobina"


@pytest.mark.parametrize("onde", ["entrada", "campo_do_item", "cabecalho"])
def test_aninhamento_fundo_falhou(onde):  # Foco da revisão 2: 600 níveis
    assert montar_pagina(_lido_com_profundidade(600, onde), CAT) == FALHOU


def test_teto_conferido_antes_de_qualquer_copia_ou_conferencia(monkeypatch):
    def nao_podia_chamar(*args, **kwargs):
        raise AssertionError("copiou ou conferiu antes de conferir a profundidade")
    monkeypatch.setattr(pos_modelo, "copy", type("CopiaProibida", (), {"deepcopy": staticmethod(nao_podia_chamar)}))
    monkeypatch.setattr(pos_modelo.regras, "conferir_pagina_v2", nao_podia_chamar)
    assert montar_pagina(_lido_com_profundidade(65, "entrada"), CAT) == FALHOU


def test_recursion_error_continua_como_segunda_defesa(monkeypatch):
    monkeypatch.setattr(pos_modelo, "PROFUNDIDADE_MAXIMA", 10 ** 6)  # sem o teto, sobra a captura
    assert montar_pagina(_lido_com_profundidade(600, "entrada"), CAT) == FALHOU


def test_chave_que_nao_e_usada_nao_conta_na_profundidade():
    p = montar_pagina({"outra_chave": _aninhada(200), "itens": [dict(HEMOGLOBINA)]}, CAT)
    assert p["estado"] == "pronta" and [i["situacao"] for i in p["itens"]] == ["aceitar"]


def test_aninhamento_raso_continua_pronto():
    p = conferir_forma({"itens": [{"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL"}, _aninhada(50)]})
    assert p["estado"] == "pronta" and [i["ordem"] for i in p["itens"]] == [1, 2]


def test_unidade_que_nao_e_texto():
    [vazia] = montar_pagina({"itens": [{"exame": "TGO", "valor": "25", "unidade": []}]}, CAT)["itens"]
    assert (vazia["situacao"], vazia["unidade"], vazia["valor_padrao"], vazia["unidade_padrao"]) == ("aceitar", None, 25.0, "U/L")
    [numero] = montar_pagina({"itens": [{"exame": "TGO", "valor": "25", "unidade": 7}]}, CAT)["itens"]
    assert (numero["situacao"], numero["unidade"], numero["valor_padrao"]) == ("confirmar", "7", None)
    assert "unidade_incompativel" in numero["motivos"]


def conferir_forma(lido):
    """Invariantes de toda página montada a partir de um lido com lista em itens."""
    original = copy.deepcopy(lido)
    p = montar_pagina(lido, CAT)
    assert lido == original  # montar_pagina não mexe no lido
    assert set(p) == {"estado", "cabecalho", "itens", "descartados"} and p["estado"] == "pronta"
    json.dumps(p, allow_nan=False)  # JSON de verdade, sem NaN nem Infinity
    ordens = sorted([i["ordem"] for i in p["itens"]] + [d["ordem"] for d in p["descartados"]])
    assert ordens == list(range(1, len(lido["itens"]) + 1))
    for i in p["itens"]:
        assert set(i) == CHAVES_DO_ITEM and type(i["ordem"]) is int
        assert isinstance(i["impresso"], (dict, list))
        assert i["valor"] is None or (type(i["valor"]) is float and math.isfinite(i["valor"]))
        assert i["unidade"] is None or isinstance(i["unidade"], str)
        assert i["exame_id"] is None or i["exame_id"] in CAT.cat["exames"]
        assert all(isinstance(m, str) for m in i["motivos"]) and len(set(i["motivos"])) == len(i["motivos"])
        assert all(isinstance(a, str) for a in i["ajustes"])
        if i["situacao"] == "aceitar":
            assert i["motivos"] == [] and i["exame_id"] and i["valor"] is not None
            assert type(i["valor_padrao"]) is float and math.isfinite(i["valor_padrao"]) and isinstance(i["unidade_padrao"], str)
        else:
            assert i["situacao"] == "confirmar" and i["motivos"]
            assert i["valor_padrao"] is None and i["unidade_padrao"] is None
    for d in p["descartados"]:
        assert set(d) == CHAVES_DO_DESCARTADO and type(d["ordem"]) is int and d["motivos"]
        if not isinstance(d["impresso"], (dict, list)):
            assert d["motivos"] == [MOTIVO_ENTRADA_NAO_E_OBJETO]
    assert reconstruir_lido(p) == {**{k: lido.get(k) for k in CAMPOS_CABECALHO}, "itens": lido["itens"]}
    return p


def test_impresso_e_copia():  # mudar o lido depois de montar_pagina não muda a página montada
    lido = {"paciente": {"nome": "Criança Fictícia 03"},
            "itens": [{"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL", "extra": ["a"]},
                      ["TGO", "25", "U/L", None], {"exame": "HEMOGRAMA"}, ["lixo"], "lixo"]}
    p = montar_pagina(lido, CAT)
    antes = copy.deepcopy(p)
    lido["itens"][0]["valor"] = "99"
    lido["itens"][0]["extra"].append("b")
    lido["itens"][1][1] = "26"
    lido["itens"][2]["exame"] = "outro"
    lido["itens"][3].append("mais")
    lido["paciente"]["nome"] = "Outra Criança Fictícia"
    lido["itens"].append({"exame": "Plaquetas", "valor": "250.000"})
    assert p == antes
    # e o contrário: mexer na página não muda o lido
    p["itens"][0]["impresso"]["valor"] = "1"
    assert lido["itens"][0]["valor"] == "99"


def test_cabecalho_como_veio():
    lido = {"paciente": "Criança Fictícia 07", "laboratorio": 12, "data_coleta": "05/01/2026", "itens": []}
    p = montar_pagina(lido, CAT)
    assert p["cabecalho"] == {"laboratorio": 12, "paciente": "Criança Fictícia 07", "data_coleta": "05/01/2026", "data_liberacao": None}
    assert type(p["cabecalho"]["laboratorio"]) is int  # sem converter
    assert list(p["cabecalho"]) == list(CAMPOS_CABECALHO)


def test_cabecalho_so_com_os_quatro_campos():
    lido = {"laboratorio": "Laboratório Fictício", "outra_chave": "x", "itens": [{"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL"}]}
    p = montar_pagina(lido, CAT)
    assert set(p["cabecalho"]) == set(CAMPOS_CABECALHO)


CASOS_DATAS = [
    [{"data_coleta": "2026-03-02", "data_liberacao": "2026-03-04"}],                                   # aceitar
    [{"data_coleta": "2026-03-10", "data_liberacao": "2026-03-04"}],                                   # coleta depois da liberação
    [{"data_liberacao": "2026-03-04"}],                                                                # sem coleta
    [{"data_coleta": "31/02/2026", "data_liberacao": "2026-03-04"}],                                   # data inválida
    [{"data_coleta": "02/03/2026"}, {"data_coleta": "2026-03-03", "data_liberacao": "2026-03-05"}],    # páginas com datas diferentes
    [{"data_coleta": "02/03/2026", "data_liberacao": "2026-03-04"}, {"data_coleta": "2026-03-02"}],    # data normalizada
    [{"data_coleta": "2026-03-02"}],                                                                   # sem liberação para cruzar
    [{"data_coleta": "2026-01-01", "data_liberacao": "2026-03-04"}],                                   # coleta longe da liberação
    [{"data_coleta": 20260302, "laboratorio": 12}],                                                    # número no lugar da data
    [],
]


@pytest.mark.parametrize("cabecalhos", CASOS_DATAS)
def test_conferir_documento_igual_a_conferir_datas(cabecalhos):
    r, d = conferir_documento(cabecalhos), regras.conferir_datas(cabecalhos)
    assert set(r) == {"laboratorio", "paciente", "data_coleta", "data_liberacao"}
    assert r["data_coleta"] == {"valor": d["data_coleta"], "situacao": d["situacao"], "motivos": d["motivos"], "ajustes": d["ajustes"]}
    assert r["data_liberacao"] == d["data_liberacao"]


def test_conferir_documento_casos_conhecidos():
    assert conferir_documento(CASOS_DATAS[0])["data_coleta"] == {"valor": "2026-03-02", "situacao": "aceitar", "motivos": [], "ajustes": []}
    assert conferir_documento(CASOS_DATAS[1])["data_coleta"]["motivos"] == ["coleta_depois_da_liberacao"]
    assert conferir_documento(CASOS_DATAS[4])["data_coleta"]["motivos"] == ["data_diferente_entre_paginas"]


def test_conferir_documento_entrada_que_nao_e_dicionario_conta_como_vazia():
    cab = ["texto", None, 5, [1], {"data_coleta": "2026-03-02", "data_liberacao": "2026-03-04"}]
    r = conferir_documento(cab)
    d = regras.conferir_datas([{}, {}, {}, {}, cab[4]])
    assert r["data_coleta"] == {"valor": d["data_coleta"], "situacao": d["situacao"], "motivos": d["motivos"], "ajustes": d["ajustes"]}
    assert r["data_coleta"]["situacao"] == "aceitar" and r["data_liberacao"] == "2026-03-04"
    assert conferir_documento(None)["data_coleta"]["motivos"] == ["sem_data_de_coleta"]


def test_laboratorio_e_paciente_da_primeira_pagina_que_tem():
    cab = [{"laboratorio": None, "paciente": "   "}, {"laboratorio": 12, "paciente": ""}, "x",
           {"laboratorio": "Laboratório Fictício Beta", "paciente": "Criança Fictícia 07"},
           {"laboratorio": "Laboratório Fictício Gama", "paciente": "Criança Fictícia 08"}]
    r = conferir_documento(cab)
    assert r["laboratorio"] == "Laboratório Fictício Beta" and r["paciente"] == "Criança Fictícia 07"
    r = conferir_documento([{"paciente": "Criança Fictícia 09"}, {"laboratorio": "Laboratório Fictício Delta"}])
    assert r["laboratorio"] == "Laboratório Fictício Delta" and r["paciente"] == "Criança Fictícia 09"
    r = conferir_documento([{}, {"laboratorio": ["Laboratório Fictício"]}])
    assert r["laboratorio"] is None and r["paciente"] is None


def test_reconstruir_recusa_pagina_pronta_fora_da_forma():
    p = montar_pagina({"itens": [{"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL"}, "lixo"]}, CAT)
    sem_ordem = copy.deepcopy(p)
    del sem_ordem["descartados"][0]["ordem"]
    buraco = copy.deepcopy(p)
    buraco["descartados"][0]["ordem"] = 3
    repetida = copy.deepcopy(p)
    repetida["descartados"][0]["ordem"] = 1
    sem_lista = copy.deepcopy(p)
    sem_lista["itens"] = None
    for estragada in (sem_ordem, buraco, repetida, sem_lista):
        with pytest.raises(ValueError):
            reconstruir_lido(estragada)
    assert reconstruir_lido("texto") is None and reconstruir_lido({"estado": "falhou"}) is None


def test_reconstruir_devolve_copia():
    p = montar_pagina({"itens": [{"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL"}]}, CAT)
    r = reconstruir_lido(p)
    r["itens"][0]["valor"] = "1"
    assert p["itens"][0]["impresso"]["valor"] == "13,2"


def _rodar_isolado(codigo):
    return subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", "-c", codigo], cwd=str(regras.RAIZ),
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=120)


def test_sem_numpy_nem_opencv():
    codigo = (f"import sys; sys.path.insert(0, {str(regras.RAIZ)!r})\n"
              "import ia.leitura.pos_modelo, ia.leitura.paridade, ia.leitura.reconstruir\n"
              "print(sorted(m for m in ('numpy', 'cv2') if m in sys.modules))\n")
    r = _rodar_isolado(codigo)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[]"


def test_reconstruir_sem_regras():
    codigo = (f"import sys; sys.path.insert(0, {str(regras.RAIZ)!r})\n"
              "from ia.leitura.reconstruir import reconstruir_lido\n"
              "fora = ('conferir_leitura', 'conferir_datas', 'juntar_nomes', 'medir', 'ia.leitura.regras', 'ia.leitura.pos_modelo', 'numpy', 'cv2')\n"
              "print(sorted(m for m in fora if m in sys.modules))\n"
              "p = {'estado': 'pronta', 'cabecalho': {'paciente': None}, 'itens': [{'ordem': 2, 'impresso': ['b']}],"
              " 'descartados': [{'ordem': 1, 'impresso': 'a', 'motivos': []}]}\n"
              "print(reconstruir_lido(p))\n")
    r = _rodar_isolado(codigo)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["[]", "{'paciente': None, 'itens': ['a', ['b']]}"]
