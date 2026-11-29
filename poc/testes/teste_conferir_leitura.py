"""Testes das conferências por código (conferir_leitura.py).

Uso:
    python -X utf8 -m pytest teste_conferir_leitura.py -q

O catálogo destes testes é pequeno e escrito aqui mesmo, para o teste não
depender do catálogo fictício do gerador.
"""
import json

import pytest

from conferir_leitura import REGRAS, carregar_catalogo, conferir_pagina, norm_unidade, separar_valor


@pytest.fixture(scope="module")
def cat(tmp_path_factory):
    catalogo = {
        "versao": "teste",
        "grupos": {"hematologia": "Hematologia", "endocrinologia": "Endocrinologia"},
        "paineis": {"hemograma": "Hemograma"},
        "exames": [
            {"id": "hemacias", "nome_canonico": "Hemácias", "sinonimos": ["Eritrócitos"],
             "unidade_canonica": "milhões/mm³", "unidades_alternativas": [{"unidade": "x10⁶/µL", "fator": 1}],
             "faixa_plausivel_crianca": {"min": 3.5, "max": 6.0}},
            {"id": "hemoglobina", "nome_canonico": "Hemoglobina", "sinonimos": [],
             "unidade_canonica": "g/dL", "unidades_alternativas": [{"unidade": "g/L", "fator": 0.1}],
             "faixa_plausivel_crianca": {"min": 9.0, "max": 16.0}},
            {"id": "plaquetas", "nome_canonico": "Plaquetas", "sinonimos": [],
             "unidade_canonica": "/mm³", "unidades_alternativas": [{"unidade": "x10³/µL", "fator": 1000}],
             "faixa_plausivel_crianca": {"min": 110000, "max": 520000}},
            {"id": "insulina", "nome_canonico": "Insulina", "sinonimos": ["INSULINA - SORO"],
             "unidade_canonica": "µUI/mL", "unidades_alternativas": [{"unidade": "uUI/mL", "fator": 1}],
             "faixa_plausivel_crianca": {"min": 1.5, "max": 40}},
            {"id": "prolactina", "nome_canonico": "Prolactina", "sinonimos": [],
             "unidade_canonica": "ng/mL", "unidades_alternativas": [{"unidade": "µUI/mL", "fator": 0.047}],
             "faixa_plausivel_crianca": {"min": 2, "max": 110}},
            {"id": "calcio", "nome_canonico": "Cálcio", "sinonimos": ["Ca"],
             "unidade_canonica": "mg/dL", "unidades_alternativas": [],
             "faixa_plausivel_crianca": {"min": 8.4, "max": 10.9}},
            {"id": "calcio_ionico", "nome_canonico": "Cálcio iônico", "sinonimos": ["Ca"],
             "unidade_canonica": "mmol/L", "unidades_alternativas": [],
             "faixa_plausivel_crianca": {"min": 1.0, "max": 1.4}},
        ],
    }
    caminho = tmp_path_factory.mktemp("catalogo") / "catalogo.json"
    caminho.write_text(json.dumps(catalogo, ensure_ascii=False), encoding="utf-8")
    return carregar_catalogo(str(caminho))


def item(exame, valor, unidade="", referencia=""):
    return {"exame": exame, "valor": valor, "unidade": unidade, "referencia": referencia}


def situacoes(conferidos):
    return [(i["exame"], i["conferencia"]["situacao"], i["conferencia"]["motivos"]) for i in conferidos]


def test_pagina_limpa_segue_sem_conferencia(cat):
    pagina = [item("Hemácias", "4,51", "milhões/mm3"), item("Hemoglobina", "12,6", "g/dL"),
              item("Plaquetas", "243.000", "/mm3")]
    assert all(s == "aceitar" and not m for _, s, m in situacoes(conferir_pagina(pagina, cat)))


def test_unidade_grudada_no_valor_e_separada(cat):
    c = conferir_pagina([item("Hemácias", "4,51 milhões/mm3", "")], cat)[0]["conferencia"]
    assert c["situacao"] == "aceitar"
    assert c["valor"] == "4,51"
    assert c["unidade"] == "milhões/mm3"
    assert c["ajustes"] == ["texto_separado_do_valor", "unidade_veio_do_valor"]


def test_dois_numeros_no_valor_nao_sao_separados(cat):
    c = conferir_pagina([item("Hemoglobina", "12,6 4,28", "g/dL")], cat)[0]["conferencia"]
    assert c["situacao"] == "confirmar"
    assert c["motivos"] == ["valor_nao_numerico"]
    assert c["valor"] == "12,6 4,28"


def test_troca_de_linha_com_titulo_de_secao_manda_a_pagina_inteira(cat):
    # O título "HORMÔNIOS" ficou com o valor da insulina, e cada exame com o da linha de baixo.
    # "Ca" serve a dois exames do catálogo de teste: sozinho, já pediria confirmação.
    pagina = [item("Ca", "9,1", "mg/dL"),
              item("HORMÔNIOS (Material: Soro.)", "4,1", "uUI/mL"),
              item("INSULINA - SORO", "22,2", "ng/mL"),
              item("Prolactina", "2,07", "uUI/mL")]
    r = situacoes(conferir_pagina(pagina, cat))
    assert [s for _, s, _ in r] == ["confirmar"] * 4
    assert r[0][2] == ["nome_ambiguo"]
    assert r[1][2] == ["titulo_de_secao_com_valor"]
    assert r[2][2] == ["unidade_incompativel"]
    assert r[3][2] == ["fora_da_faixa_plausivel"]


def test_contagio_alcanca_o_vizinho_que_parecia_certo(cat):
    pagina = [item("Hemoglobina", "4,28", "milhões/mm3"), item("Plaquetas", "243.000", "/mm3")]
    r = situacoes(conferir_pagina(pagina, cat))
    assert r[0][1:] == ("confirmar", ["unidade_incompativel", "fora_da_faixa_plausivel"])
    assert r[1][1:] == ("confirmar", ["pagina_suspeita"])
    sem_contagio = situacoes(conferir_pagina(pagina, cat, regras=[x for x in REGRAS if x != "contagio"]))
    assert sem_contagio[1][1:] == ("aceitar", [])


def test_fora_da_faixa_plausivel(cat):
    c = conferir_pagina([item("Hemoglobina", "4,28", "g/dL")], cat)[0]["conferencia"]
    assert (c["situacao"], c["motivos"]) == ("confirmar", ["fora_da_faixa_plausivel"])


def test_faixa_vale_na_unidade_lida(cat):
    boa = conferir_pagina([item("Hemoglobina", "126", "g/L"), item("Plaquetas", "243", "x10^3/µL")], cat)
    assert all(s == "aceitar" for _, s, _ in situacoes(boa))
    ruim = conferir_pagina([item("Hemoglobina", "12,6", "g/L")], cat)[0]["conferencia"]
    assert ruim["motivos"] == ["fora_da_faixa_plausivel"]


def test_sem_unidade_basta_ser_plausivel_em_alguma(cat):
    assert conferir_pagina([item("Plaquetas", "243", "")], cat)[0]["conferencia"]["situacao"] == "aceitar"
    assert conferir_pagina([item("Plaquetas", "24", "")], cat)[0]["conferencia"]["motivos"] == ["fora_da_faixa_plausivel"]


def test_titulo_sem_valor_e_descartado_e_nao_levanta_suspeita(cat):
    r = situacoes(conferir_pagina([item("HEMOGRAMA", ""), item("Hemoglobina", "12,6", "g/dL")], cat))
    assert r[0][1:] == ("descartar", ["titulo_de_secao"])
    assert r[1][1:] == ("aceitar", [])


def test_nome_desconhecido_vai_para_confirmacao_sem_contaminar(cat):
    r = situacoes(conferir_pagina([item("25-hidroxitamina D", "12,5", "ng/mL"), item("Hemoglobina", "12,6", "g/dL")], cat))
    assert r[0][1:] == ("confirmar", ["nome_nao_reconhecido"])
    assert r[1][1:] == ("aceitar", [])


def test_valor_sem_nome_e_exame_sem_valor_levantam_suspeita(cat):
    r = situacoes(conferir_pagina([item("", "253.000", "/mm3"), item("Hemoglobina", "12,6", "g/dL")], cat))
    assert r[0][1:] == ("confirmar", ["valor_sem_nome"])
    assert r[1][1:] == ("confirmar", ["pagina_suspeita"])
    r = situacoes(conferir_pagina([item("Insulina", None, "uUI/mL"), item("Hemoglobina", "12,6", "g/dL")], cat))
    assert r[0][1:] == ("confirmar", ["exame_sem_valor"])
    assert r[1][1:] == ("confirmar", ["pagina_suspeita"])


def test_sem_regra_nenhuma_tudo_segue(cat):
    pagina = [item("HORMÔNIOS", "4,1", "uUI/mL"), item("Hemoglobina", "4,28 milhões/mm3", ""), item("", "1", "")]
    r = conferir_pagina(pagina, cat, regras=())
    assert all(i["conferencia"]["situacao"] == "aceitar" for i in r)
    assert r[1]["conferencia"]["valor"] == "4,28 milhões/mm3"


def test_item_em_lista_enxuta(cat):
    r = conferir_pagina([["Hemoglobina", "12,6", "g/dL", "11,5 a 15,5"], ["Hemácias", "4,51"]], cat)
    assert [i["conferencia"]["exame_id"] for i in r] == ["hemoglobina", "hemacias"]
    assert all(i["conferencia"]["situacao"] == "aceitar" for i in r)


def test_material_e_metodo_colados_no_nome_sao_retirados(cat):
    colado = "Hemoglobina" + chr(10) + "Material: Sangue total (EDTA). Método: Automatizado (impedância)."
    c = conferir_pagina([item(colado, "12,6", "g/dL")], cat)[0]["conferencia"]
    assert (c["situacao"], c["exame_id"], c["nome"], c["ajustes"]) == ("aceitar", "hemoglobina", "Hemoglobina", ["nome_limpo"])
    c = conferir_pagina([item("Insulina Material: Soro. Método: Quimioluminescência.", "5,4", "uUI/mL")], cat)[0]["conferencia"]
    assert (c["situacao"], c["exame_id"]) == ("aceitar", "insulina")


def test_notacoes_da_mesma_unidade(cat):
    assert norm_unidade("x10³/µL") == norm_unidade("x10^3/uL") == norm_unidade("X10³ / μL")
    assert norm_unidade("milhões/mm³") == norm_unidade("milhoes/mm3")
    assert norm_unidade("g/dL") != norm_unidade("g/L")


def test_separar_valor():
    assert separar_valor("4,51 milhões/mm3") == ("4,51", "milhões/mm3")
    assert separar_valor("243.000") == ("243.000", "")
    assert separar_valor("22,2 ") == ("22,2", "")
    assert separar_valor("< 0,5 mg/dL") == ("<0,5", "mg/dL")
    assert separar_valor("Não reagente") == (None, "Não reagente")
    assert separar_valor(None) == (None, "")
