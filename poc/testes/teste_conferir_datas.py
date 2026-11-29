"""Testes da conferência das datas do laudo (conferir_datas.py).

Uso:
    python -X utf8 -m pytest teste_conferir_datas.py -q
"""
from conferir_datas import conferir_datas


def pagina(coleta, liberacao=None):
    return {"data_coleta": coleta, "data_liberacao": liberacao}


def test_coleta_perto_da_liberacao_e_aceita():
    d = conferir_datas([pagina("2025-04-12", "2025-04-19")])
    assert (d["data_coleta"], d["situacao"], d["motivos"]) == ("2025-04-12", "aceitar", [])


def test_datas_em_formato_brasileiro_sao_normalizadas():
    d = conferir_datas([pagina("12/04/2025", "19/04/2025")])
    assert (d["data_coleta"], d["data_liberacao"], d["situacao"]) == ("2025-04-12", "2025-04-19", "aceitar")


def test_dia_e_mes_trocados_deixam_a_coleta_depois_da_liberacao():
    d = conferir_datas([pagina("2025-12-04", "2025-04-19")])
    assert (d["situacao"], d["motivos"]) == ("confirmar", ["coleta_depois_da_liberacao"])


def test_dia_e_mes_trocados_deixam_a_coleta_longe_da_liberacao():
    # A coleta foi em 01/02/2025 e o modelo leu 02/01/2025.
    d = conferir_datas([pagina("2025-01-02", "2025-02-10")])
    assert (d["situacao"], d["motivos"]) == ("confirmar", ["coleta_longe_da_liberacao"])


def test_data_de_nascimento_no_lugar_da_coleta_vai_para_confirmacao():
    d = conferir_datas([pagina("2017-12-20", "2025-04-10")])
    assert (d["situacao"], d["motivos"]) == ("confirmar", ["coleta_longe_da_liberacao"])


def test_laudo_sem_data_de_coleta_pede_a_data_a_uma_pessoa():
    d = conferir_datas([pagina(None, "2025-03-05")])
    assert (d["data_coleta"], d["situacao"], d["motivos"]) == (None, "confirmar", ["sem_data_de_coleta"])


def test_sem_data_de_liberacao_a_coleta_e_aceita_sem_cruzamento():
    d = conferir_datas([pagina("2025-04-12", None)])
    assert (d["situacao"], d["motivos"], d["ajustes"]) == ("aceitar", [], ["sem_data_de_liberacao_para_cruzar"])


def test_paginas_que_discordam_na_coleta_vao_para_confirmacao():
    d = conferir_datas([pagina("2025-02-01", "2025-02-10"), pagina("2025-01-02", "2025-02-10")])
    assert (d["situacao"], d["motivos"]) == ("confirmar", ["data_diferente_entre_paginas"])


def test_pagina_sem_data_nao_atrapalha_a_que_tem():
    d = conferir_datas([pagina("2025-04-12", "2025-04-19"), pagina(None, None)])
    assert (d["data_coleta"], d["situacao"]) == ("2025-04-12", "aceitar")


def test_data_que_nao_existe_vai_para_confirmacao():
    d = conferir_datas([pagina("2025-13-40", "2025-04-19")])
    assert (d["situacao"], d["motivos"]) == ("confirmar", ["data_invalida"])
