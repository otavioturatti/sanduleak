"""Paridade: a embalagem nova (montar_pagina) não muda as conferências das rodadas gravadas.

As rodadas de poc/testes/rodadas/ são só lidas. Os itens inventados daqui são fictícios.
"""
from __future__ import annotations

import copy
import json

import pytest

from ia.leitura.pos_modelo import CAMPOS_CABECALHO, montar_pagina
from ia.leitura import paridade, regras
from ia.leitura.reconstruir import reconstruir_lido

CAT = regras.carregar()
POC = regras.POC
R340 = POC / "testes/rodadas/R-20261121-340/rodada.json"


def ler(caminho):
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def test_todas_as_rodadas_registradas():
    conferidas = 0
    for registro in sorted((POC / "testes/rodadas").glob("R-*/rodada.json")):
        for p in ler(registro)["paginas"]:
            lido = p.get("lido")
            if isinstance(lido, dict) and isinstance(lido.get("itens"), list):
                pagina = montar_pagina(lido, CAT)
                assert paridade.comparar(lido, pagina, CAT) == [], (registro.parent.name, p["pagina"])
                assert all(i["valor_padrao"] is not None and i["unidade_padrao"] for i in pagina["itens"] if i["situacao"] == "aceitar")
                conferidas += 1
    assert conferidas >= 2000


@pytest.mark.parametrize("rodada", ["R-20261121-340", "R-20261121-341", "R-20261121-342"])
def test_reconstrucao_bate_com_o_lido_gravado(rodada):
    paginas = ler(POC / "testes/rodadas" / rodada / "rodada.json")["paginas"]
    for p in paginas:
        assert set(p["lido"]) == {*CAMPOS_CABECALHO, "itens"}  # então a igualdade abaixo é do lido inteiro
        assert reconstruir_lido(montar_pagina(p["lido"], CAT)) == p["lido"], p["pagina"]
    assert len(paginas) == 24


def test_contagens_da_340_iguais_a_conferir_pagina_direto():
    # O que a tarefa 7 espera do serviço para esta rodada: 356 itens, 1 descartado, 331 aceitar.
    itens = descartados = aceitar = 0
    for p in ler(R340)["paginas"]:
        m = montar_pagina(p["lido"], CAT)
        itens += len(m["itens"])
        descartados += len(m["descartados"])
        aceitar += sum(i["situacao"] == "aceitar" for i in m["itens"])
        direto = regras.conferir_pagina_v2(p["lido"]["itens"], CAT.cat)
        assert [i["situacao"] for i in m["itens"]] == [c["conferencia"]["situacao"] for c in direto if c["conferencia"]["situacao"] != "descartar"]
    assert (itens, descartados, aceitar) == (356, 1, 331)


def _pagina_340(com_descartado=False):
    for p in ler(R340)["paginas"]:
        m = montar_pagina(p["lido"], CAT)
        if bool(m["descartados"]) == com_descartado and len(m["itens"]) >= 2:
            return p["lido"], m
    raise AssertionError("página não encontrada na R-20261121-340")


def test_comparar_acusa_diferenca():  # troca a situação de um item de R-20261121-340 e espera lista não vazia
    lido, pagina = _pagina_340()
    aceito = next(i for i in pagina["itens"] if i["situacao"] == "aceitar")
    aceito["situacao"] = "confirmar"
    assert paridade.comparar(lido, pagina, CAT) != []


def _estragos():
    def situacao(p):
        next(i for i in p["itens"] if i["situacao"] == "aceitar")["situacao"] = "confirmar"

    def ordem(p):
        p["itens"][0]["ordem"], p["itens"][1]["ordem"] = p["itens"][1]["ordem"], p["itens"][0]["ordem"]

    def exame_id(p):
        p["itens"][0]["exame_id"] = "plaquetas" if p["itens"][0]["exame_id"] != "plaquetas" else "tgo"

    def ajustes(p):
        p["itens"][0]["ajustes"].append("nome_limpo")

    def motivo_novo_sem_trocar_situacao(p):
        i = next(i for i in p["itens"] if i["situacao"] == "aceitar")
        i["motivos"].append("valor_com_sinal")

    def rebaixar(p, *motivos):
        # Rebaixa como montar_pagina faria (sem valor_padrao), para só os motivos ficarem errados.
        i = next(i for i in p["itens"] if i["situacao"] == "aceitar")
        i.update(situacao="confirmar", valor_padrao=None, unidade_padrao=None)
        i["motivos"] += list(motivos)

    def motivo_inventado(p):
        rebaixar(p, "motivo_inventado")

    def motivos_novos_fora_de_ordem(p):
        rebaixar(p, "sem_unidade_para_converter", "valor_com_sinal")

    def motivo_novo_repetido(p):
        rebaixar(p, "valor_com_sinal", "valor_com_sinal")

    def motivo_novo_em_confirmar(p):
        next(i for i in p["itens"] if i["situacao"] == "confirmar")["motivos"].append("valor_com_sinal")

    def motivo_da_conferencia_sumiu(p):
        i = next(i for i in p["itens"] if i["motivos"])
        i["motivos"].pop(0)

    def item_sumiu(p):
        p["itens"].pop()

    def item_virou_descartado(p):
        i = p["itens"].pop(0)
        p["descartados"].insert(0, {"ordem": i["ordem"], "impresso": i["impresso"], "motivos": ["vazio"]})

    def impresso(p):
        p["itens"][0]["impresso"] = {**p["itens"][0]["impresso"], "valor": "987,654"} \
            if isinstance(p["itens"][0]["impresso"], dict) else ["EXAME QWJZ", "987,654", None, None]

    def cabecalho(p):
        p["cabecalho"]["paciente"] = "Paciente Ficticia Zyxw"

    def estado(p):
        p["estado"] = "falhou"

    def aceito_sem_valor_padrao(p):
        next(i for i in p["itens"] if i["situacao"] == "aceitar")["valor_padrao"] = None

    def valor_padrao_acima_da_faixa(p):
        next(i for i in p["itens"] if i["situacao"] == "aceitar")["valor_padrao"] = 1e9

    def valor_padrao_abaixo_da_faixa(p):
        next(i for i in p["itens"] if i["situacao"] == "aceitar")["valor_padrao"] = -1.0

    def unidade_padrao_trocada(p):
        next(i for i in p["itens"] if i["situacao"] == "aceitar")["unidade_padrao"] = "unidade inventada"

    def confirmar_com_valor_padrao(p):
        next(i for i in p["itens"] if i["situacao"] == "confirmar")["valor_padrao"] = 1.0

    def itens_nao_e_lista(p):
        p["itens"] = "x"

    return [situacao, ordem, exame_id, ajustes, motivo_novo_sem_trocar_situacao, motivo_inventado,
            motivos_novos_fora_de_ordem, motivo_novo_repetido, motivo_novo_em_confirmar, motivo_da_conferencia_sumiu, item_sumiu, item_virou_descartado,
            impresso, cabecalho, estado, aceito_sem_valor_padrao, valor_padrao_acima_da_faixa,
            valor_padrao_abaixo_da_faixa, unidade_padrao_trocada, confirmar_com_valor_padrao, itens_nao_e_lista]


def _bordas_da_faixa():
    """Um valor fictício em cada borda da faixa plausível, em cada unidade de cada exame do catálogo."""
    folga = regras.conferir_leitura.FOLGA
    casos = []
    for exame in CAT.bruto["exames"]:
        faixa = exame.get("faixa_plausivel_crianca") or {}
        if faixa.get("min") is None or faixa.get("max") is None:
            continue
        unidades = [(exame["unidade_canonica"], 1.0, 0.0)] + [
            (a["unidade"], float(a.get("fator", 1)), float(a.get("deslocamento", 0))) for a in exame.get("unidades_alternativas", [])]
        for unidade, fator, deslocamento in unidades:
            for borda in (faixa["min"] * (1 - folga), faixa["max"] * (1 + folga)):
                for passo in (1 - 1e-9, 1.0, 1 + 1e-9):
                    valor = (borda * passo - deslocamento) / fator
                    casos.append((exame["nome_canonico"], f"{valor:.6f}".replace(".", ","), unidade))
    return casos


def test_faixa_do_oraculo_concorda_com_a_conferencia_nas_bordas():
    # O que a conferência aceita na borda, o oráculo também aceita (arredondamento de 6 casas incluído).
    aceitos = 0
    for exame, valor, unidade in _bordas_da_faixa():
        lido = {"itens": [{"exame": exame, "valor": valor, "unidade": unidade}]}
        pagina = montar_pagina(lido, CAT)
        assert paridade.comparar(lido, pagina, CAT) == [], (exame, unidade)
        aceitos += sum(i["situacao"] == "aceitar" for i in pagina["itens"])
    assert aceitos > 100


def _pagina_com_os_dois():
    """Uma página da 340 com item aceito e item para confirmar."""
    for p in ler(R340)["paginas"]:
        m = montar_pagina(p["lido"], CAT)
        situacoes = {i["situacao"] for i in m["itens"]}
        if situacoes == {"aceitar", "confirmar"} and any(i["motivos"] for i in m["itens"]):
            return p["lido"], m
    raise AssertionError("página não encontrada na R-20261121-340")


@pytest.mark.parametrize("estrago", _estragos(), ids=lambda f: f.__name__)
def test_comparar_acusa_cada_estrago(estrago):
    lido, pagina = _pagina_com_os_dois()
    assert paridade.comparar(lido, pagina, CAT) == []
    estrago(pagina)
    difs = paridade.comparar(lido, pagina, CAT)
    assert difs != []
    texto = " ".join(difs)
    for conteudo in ("987", "QWJZ", "Zyxw"):  # descrições sem valor
        assert conteudo not in texto


def test_comparar_descartado():
    lido, pagina = _pagina_340(com_descartado=True)
    assert paridade.comparar(lido, pagina, CAT) == []
    pagina["descartados"][0]["motivos"] = ["entrada_nao_e_objeto"]
    assert paridade.comparar(lido, pagina, CAT) != []


def test_comparar_lido_que_nao_serve():
    falhou = montar_pagina(None, CAT)
    assert paridade.comparar(None, falhou, CAT) == []
    assert paridade.comparar({"itens": "x"}, falhou, CAT) == []
    assert paridade.comparar(None, {**falhou, "estado": "pronta"}, CAT) != []
    assert paridade.comparar(None, {"erro": "modelo_fora_do_ar"}, CAT) != []
    assert paridade.comparar(None, "texto", CAT) != []
    lido, pagina = _pagina_340()
    assert paridade.comparar(lido, falhou, CAT) != []


def test_comparar_entradas_que_nao_sao_objeto():
    lido = {"itens": ["lixo", {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL"}, None, 7]}
    pagina = montar_pagina(lido, CAT)
    assert paridade.comparar(lido, pagina, CAT) == []
    estragada = copy.deepcopy(pagina)
    estragada["descartados"][1]["motivos"] = ["vazio"]
    assert paridade.comparar(lido, estragada, CAT) != []


def _registro(tmp_path, paginas):
    caminho = tmp_path / "rodada.json"
    caminho.write_text(json.dumps({"rodada": "R-TESTE", "paginas": paginas}, ensure_ascii=False), encoding="utf-8")
    return str(caminho)


def _pagina_do_registro(nome, lido, resposta):
    return {"pagina": nome, "lido": lido, "servico": {"status": 200, "resposta": resposta}}


def test_main_todas_iguais(tmp_path, capsys):
    paginas = []
    for n, p in enumerate(ler(R340)["paginas"][:2], 1):
        resposta = montar_pagina(p["lido"], CAT)
        paginas.append(_pagina_do_registro(f"laudo_ficticio-{n}", reconstruir_lido(resposta), resposta))
    falhou = montar_pagina(None, CAT)
    paginas.append(_pagina_do_registro("laudo_ficticio-3", reconstruir_lido(falhou), falhou))
    assert paridade.main([_registro(tmp_path, paginas)]) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "3 de 3 páginas iguais"


def test_main_com_pagina_diferente(tmp_path, capsys):
    lido = {"paciente": "Paciente Ficticia Zyxw", "itens": [{"exame": "EXAME QWJZ", "valor": "987,654", "unidade": None},
                                                            {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL"}]}
    boa = montar_pagina(lido, CAT)
    ruim = copy.deepcopy(boa)
    ruim["itens"][1]["situacao"] = "confirmar"
    paginas = [_pagina_do_registro("laudo_ficticio-1", lido, boa),
               _pagina_do_registro("laudo_ficticio-2", lido, ruim),
               {"pagina": "laudo_ficticio-3", "lido": None, "servico": {"status": 503, "resposta": {"erro": "modelo_fora_do_ar"}}},
               {"pagina": "laudo_ficticio-4", "lido": lido}]
    assert paridade.main([_registro(tmp_path, paginas)]) == 1
    saida = capsys.readouterr().out
    assert saida.strip().splitlines()[-1] == "1 de 4 páginas iguais"
    assert "laudo_ficticio-2" in saida and "laudo_ficticio-3" in saida and "laudo_ficticio-4" in saida
    assert "laudo_ficticio-1" not in saida
    for conteudo in ("987", "QWJZ", "Zyxw", "Hemoglobina"):  # nada de conteúdo na saída
        assert conteudo not in saida


def test_main_sem_paginas(tmp_path, capsys):
    assert paridade.main([_registro(tmp_path, [])]) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == "0 de 0 páginas iguais"


def test_main_uso_errado(capsys):
    assert paridade.main([]) == 2
    assert paridade.main(["a", "b"]) == 2
