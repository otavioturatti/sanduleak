"""Testes da versão 2 das conferências por código (conferir_leitura.py).

A versão 2 nasceu do teste às cegas de 21/11/2026: a versão 1 segurou todos os
valores errados, mas mandou valor certo demais para confirmação. Cada teste
daqui descreve uma correção e o limite dela.

Uso:
    python -X utf8 -m pytest teste_conferir_leitura_v2.py -q
"""
import json

import pytest

from conferir_leitura import REGRAS, REGRAS_V2, carregar_catalogo, conferir_documento, conferir_pagina


@pytest.fixture(scope="module")
def cat(tmp_path_factory):
    def exame(id_, nome, unidade, minimo, maximo, sinonimos=(), alternativas=()):
        return {"id": id_, "nome_canonico": nome, "sinonimos": list(sinonimos), "unidade_canonica": unidade,
                "unidades_alternativas": [{"unidade": u, "fator": f} for u, f in alternativas],
                "faixa_plausivel_crianca": {"min": minimo, "max": maximo}}
    catalogo = {
        "versao": "teste-v2",
        "grupos": {"hematologia": "Hematologia", "bioquimica": "Bioquímica"},
        "paineis": {"hemograma": "Hemograma"},
        "exames": [
            exame("vcm", "VCM", "fL", 60, 110, ["V.C.M."], [("fl", 1)]),
            exame("hemoglobina", "Hemoglobina", "g/dL", 9.0, 16.0, [], [("g/L", 0.1)]),
            exame("glicose_jejum", "Glicose de jejum", "mg/dL", 60, 130, ["Glicemia de jejum"], [("mg/dl", 1)]),
            exame("colesterol_total", "Colesterol total", "mg/dL", 90, 260, [], [("mg/dl", 1)]),
            exame("colesterol_hdl", "Colesterol HDL", "mg/dL", 20, 100),
            exame("colesterol_ldl", "Colesterol LDL", "mg/dL", 30, 200),
            exame("tgo", "TGO", "U/L", 5, 120),
            exame("tgp", "TGP", "U/L", 5, 120),
            exame("carbamazepina", "Carbamazepina", "µg/mL", 1, 15),
            exame("triglicerides", "Triglicérides", "mg/dL", 30, 300),
            exame("tsh", "TSH ultrassensível", "µUI/mL", 0.2, 10),
            exame("vitamina_b12", "Vitamina B12", "pg/mL", 100, 1500),
        ],
    }
    caminho = tmp_path_factory.mktemp("catalogo") / "catalogo.json"
    caminho.write_text(json.dumps(catalogo, ensure_ascii=False), encoding="utf-8")
    return carregar_catalogo(str(caminho))


def item(exame, valor=None, unidade=None, referencia=None):
    return {"exame": exame, "valor": valor, "unidade": unidade, "referencia": referencia}


def conf(itens, cat, regras=REGRAS_V2):
    return [i["conferencia"] for i in conferir_pagina(itens, cat, regras)]


# ---------------------------------------------------------------- unidade com caractere parecido

def test_unidade_com_um_no_lugar_do_ele_e_aceita(cat):
    c = conf([item("V.C.M.", "81,0", "f1")], cat)[0]
    assert (c["situacao"], c["exame_id"], c["motivos"]) == ("aceitar", "vcm", [])
    assert "unidade_corrigida_por_caractere_parecido" in c["ajustes"]


def test_pagina_com_unidade_parecida_nao_fica_suspeita(cat):
    r = conf([item("V.C.M.", "81,0", "f1"), item("Hemoglobina", "12,4", "g/dL"), item("TGO", "34", "U/L")], cat)
    assert [c["situacao"] for c in r] == ["aceitar", "aceitar", "aceitar"]


def test_unidade_de_outro_exame_continua_incompativel(cat):
    r = conf([item("Hemoglobina", "12,4", "%"), item("TGO", "34", "U/L")], cat)
    assert "unidade_incompativel" in r[0]["motivos"]
    assert r[1]["motivos"] == ["pagina_suspeita"]  # o contágio continua valendo


def test_unidade_que_difere_por_uma_letra_de_verdade_nao_e_corrigida(cat):
    # mg/L e mg/dL são unidades diferentes: a correção é só de caractere parecido (1 por l, 0 por o).
    c = conf([item("Colesterol HDL", "52", "mg/L")], cat)[0]
    assert "unidade_incompativel" in c["motivos"]


def test_na_versao_1_a_unidade_parecida_continua_incompativel(cat):
    c = conf([item("V.C.M.", "81,0", "f1")], cat, REGRAS)[0]
    assert (c["situacao"], c["motivos"]) == ("confirmar", ["unidade_incompativel"])


# ---------------------------------------------------------------- linha "Resultado"

def test_valor_na_linha_resultado_volta_para_o_exame_de_cima(cat):
    r = conf([item("GLICEMIA DE JEJUM"), item("Resultado............:", "90 mg/dl")], cat)
    assert (r[0]["situacao"], r[0]["exame_id"], r[0]["valor"], r[0]["unidade"]) == ("aceitar", "glicose_jejum", "90", "mg/dl")
    assert "valor_veio_da_linha_resultado" in r[0]["ajustes"]
    assert (r[1]["situacao"], r[1]["motivos"]) == ("descartar", ["linha_de_resultado_juntada"])


def test_varios_exames_com_linha_resultado_na_mesma_pagina(cat):
    r = conf([item("GLICEMIA DE JEJUM"), item("Resultado", "90 mg/dl"), item("COLESTEROL TOTAL"), item("Resultado", "145 mg/dl")], cat)
    assert [c["situacao"] for c in r] == ["aceitar", "descartar", "aceitar", "descartar"]
    assert [r[0]["valor"], r[2]["valor"]] == ["90", "145"]


def test_linha_resultado_solta_continua_suspeita(cat):
    r = conf([item("Hemoglobina", "12,4", "g/dL"), item("Resultado", "90 mg/dl")], cat)
    assert "titulo_de_secao_com_valor" in r[1]["motivos"]
    assert r[0]["motivos"] == ["pagina_suspeita"]


def test_valor_juntado_ainda_passa_pela_unidade_e_pela_faixa(cat):
    r = conf([item("GLICEMIA DE JEJUM"), item("Resultado", "12,4 g/dL")], cat)
    assert r[0]["situacao"] == "confirmar"
    assert "unidade_incompativel" in r[0]["motivos"]


# ---------------------------------------------------------------- nome com uma letra trocada

def test_nome_longo_com_uma_letra_a_mais_e_reconhecido(cat):
    c = conf([item("CARBAMAZEPIINA", "5,8", "µg/mL")], cat)[0]
    assert (c["situacao"], c["exame_id"]) == ("aceitar", "carbamazepina")
    assert "nome_corrigido_por_uma_letra" in c["ajustes"]


def test_nome_com_uma_letra_trocada_numa_palavra_longa(cat):
    r = conf([item("Triglicerídeos", "67", "mg/dL"), item("TSH ULTRASENSÍVEL", "2,1", "µUI/mL")], cat)
    assert [c["exame_id"] for c in r] == ["triglicerides", "tsh"]
    assert [c["situacao"] for c in r] == ["aceitar", "aceitar"]


def test_sigla_curta_nunca_e_corrigida(cat):
    # TGO e TGP diferem por uma letra e são exames diferentes.
    c = conf([item("TGQ", "34", "U/L")], cat)[0]
    assert (c["exame_id"], c["motivos"]) == (None, ["nome_nao_reconhecido"])


def test_letra_trocada_em_palavra_curta_nao_e_corrigida(cat):
    # "Colesterol VLDL" não é do catálogo e fica a uma letra de "Colesterol LDL".
    c = conf([item("Colesterol VLDL", "25", "mg/dL")], cat)[0]
    assert (c["exame_id"], c["motivos"]) == (None, ["nome_nao_reconhecido"])


def test_numero_diferente_no_nome_nunca_e_corrigido(cat):
    c = conf([item("Vitamina B1", "410", "pg/mL")], cat)[0]
    assert (c["exame_id"], c["motivos"]) == (None, ["nome_nao_reconhecido"])


def test_na_versao_1_o_nome_com_uma_letra_trocada_nao_e_reconhecido(cat):
    c = conf([item("CARBAMAZEPIINA", "5,8", "µg/mL")], cat, REGRAS)[0]
    assert (c["exame_id"], c["motivos"]) == (None, ["nome_nao_reconhecido"])


# ---------------------------------------------------------------- campos do documento

def test_data_em_formato_brasileiro_vira_data_padrao():
    d = conferir_documento([{"data_coleta": "20/01/2026", "paciente": "Ana Lima"}])["data_coleta"]
    assert (d["valor"], d["situacao"], d["ajustes"]) == ("2026-01-20", "aceitar", ["data_normalizada"])


def test_paginas_com_datas_diferentes_vao_para_confirmacao():
    d = conferir_documento([{"data_coleta": "2025-02-01"}, {"data_coleta": "2025-01-02"}])["data_coleta"]
    assert (d["situacao"], d["motivos"]) == ("confirmar", ["data_diferente_entre_paginas"])


def test_paginas_com_a_mesma_data_sao_aceitas():
    d = conferir_documento([{"data_coleta": "2025-02-01"}, {"data_coleta": "01/02/2025"}])["data_coleta"]
    assert (d["valor"], d["situacao"]) == ("2025-02-01", "aceitar")


def test_laudo_sem_data_de_coleta_pede_a_data_a_uma_pessoa():
    d = conferir_documento([{"data_coleta": None}, {"data_coleta": ""}])["data_coleta"]
    assert (d["valor"], d["situacao"], d["motivos"]) == (None, "confirmar", ["sem_data_de_coleta"])


def test_data_que_nao_existe_vai_para_confirmacao():
    d = conferir_documento([{"data_coleta": "2025-13-40"}])["data_coleta"]
    assert (d["situacao"], d["motivos"]) == ("confirmar", ["data_invalida"])
