"""Esquema fechado das respostas da leitura (Tarefa 6 do plano do módulo).

O JSON que volta da máquina da leitura é conferido campo por campo antes de ser guardado.
Qualquer campo a mais, tipo errado ou valor fora da lista recusa a resposta inteira, e o
campo da recusa nunca traz o valor recebido. Tudo aqui é fictício.
"""
from __future__ import annotations

import ast
import copy
import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from ia.contrato.esquema import MOTIVOS_DATA, MOTIVOS_ITEM, ContratoInvalido, validar_consulta
from ia.contrato.testes.ajuda import consulta_em, por, tirar
from ia.modulo.esquema_leitura import (
    CHAVES_DA_PAGINA,
    CHAVES_DE_TEMPOS,
    CHAVES_DE_VERSOES,
    CHAVES_DO_ITEM,
    ForaDoEsquema,
    validar_documento_conferido,
    validar_pagina_lida,
)
from ia.modulo import registro
from ia.modulo.limites import LIMITES

ARQUIVO = Path(__file__).resolve().parents[1] / "esquema_leitura.py"

TEMPOS = {"total_s": 41.2, "preparo_s": 0.31, "espera_s": 0.0, "modelo_s": 40.5, "primeiro_token_s": 2.1,
          "conferencia_s": 0.02, "tokens_entrada": 1830, "tokens_saida": 912, "raciocinio_caracteres": 0,
          "imagem_largura": 1242, "imagem_altura": 1757, "imagem_bytes": 401233}
VERSOES = {"leitura": "0.1.0", "modelo": "Qwen/Qwen3.5-4B", "servidor_do_modelo": "vLLM 0.11.0", "pedido": "3",
           "regras": "2", "catalogo": "0.1.0", "endireitar": "1"}

PAGINA_VALIDA = {
    "estado": "pronta",
    "cabecalho": {"laboratorio": "Laboratório Fictício", "paciente": "Criança Fictícia 07",
                  "data_coleta": "14/03/2026", "data_liberacao": "15/03/2026"},
    "endireitada": False,
    "itens": [
        {"ordem": 1, "impresso": {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL"},
         "exame_id": "hemoglobina", "valor": 13.2, "unidade": "g/dL", "valor_padrao": 13.2, "unidade_padrao": "g/dL",
         "situacao": "aceitar", "motivos": [], "ajustes": []},
        {"ordem": 2, "impresso": {"exame": "Exame Inventado Xyz", "valor": "5", "unidade": None, "referencia": None},
         "exame_id": None, "valor": 5.0, "unidade": None, "valor_padrao": None, "unidade_padrao": None,
         "situacao": "confirmar", "motivos": ["nome_nao_reconhecido"], "ajustes": ["nome_limpo"]},
    ],
    "descartados": [{"ordem": 3, "impresso": {"exame": "BIOQUÍMICA", "valor": None}, "motivos": ["titulo_de_secao"]}],
    "tempos": TEMPOS,
    "versoes": VERSOES,
}

DOCUMENTO_VALIDO = {
    "laboratorio": "Laboratório Fictício",
    "paciente": "Criança Fictícia 07",
    "data_coleta": {"valor": "2026-03-14", "situacao": "aceitar", "motivos": [], "ajustes": ["data_normalizada"]},
    "data_liberacao": "2026-03-15",
}


def pagina(*mudancas) -> dict:
    p = copy.deepcopy(PAGINA_VALIDA)
    for mudar in mudancas:
        mudar(p)
    return p


def campo_da_recusa(validar, obj, *args) -> str:
    with pytest.raises(ForaDoEsquema) as e:
        validar(obj, *args)
    return e.value.campo


def test_constantes():
    assert CHAVES_DA_PAGINA == ("estado", "cabecalho", "endireitada", "itens", "descartados", "tempos", "versoes")
    assert CHAVES_DO_ITEM == ("ordem", "impresso", "exame_id", "valor", "unidade", "valor_padrao", "unidade_padrao",
                              "situacao", "motivos", "ajustes")
    assert CHAVES_DE_TEMPOS == ("total_s", "preparo_s", "espera_s", "modelo_s", "primeiro_token_s", "conferencia_s",
                                "tokens_entrada", "tokens_saida", "raciocinio_caracteres", "imagem_largura",
                                "imagem_altura", "imagem_bytes")
    assert CHAVES_DE_VERSOES == ("leitura", "modelo", "servidor_do_modelo", "pedido", "regras", "catalogo", "endireitar")
    assert issubclass(ForaDoEsquema, ValueError)


@pytest.mark.parametrize("mudar,campo", [
    (por("novo", 1), "(raiz)"), (tirar("versoes"), "(raiz)"), (por("estado", "talvez"), "estado"),
    (por("endireitada", "sim"), "endireitada"), (por("cabecalho.novo", None), "cabecalho"),
    (por("cabecalho.paciente", "x" * 501), "cabecalho.paciente"), (por("itens.0.novo", 1), "itens[0]"),
    (por("itens.0.ordem", 0), "itens[0].ordem"), (por("itens.1.ordem", 1), "itens[1].ordem"),
    (por("itens.0.impresso", "texto"), "itens[0].impresso"), (por("itens.0.impresso", {"x": "a" * 5000}), "itens[0].impresso"),
    (por("itens.0.valor", "13,2"), "itens[0].valor"), (por("itens.0.valor", True), "itens[0].valor"),
    (por("itens.0.valor", float("nan")), "itens[0].valor"), (por("itens.0.situacao", "descartar"), "itens[0].situacao"),
    (por("itens.1.motivos", ["inventado"]), "itens[1].motivos"), (por("itens.0.motivos", ["nome_ambiguo"]), "itens[0]"),
    (por("itens.0.valor_padrao", None), "itens[0]"), (por("itens.1.valor_padrao", 1.0), "itens[1]"),
    (por("estado", "falhou"), "itens"), (tirar("descartados.0.motivos"), "descartados[0]"),
    (por("descartados.0.ordem", 1), "descartados[0].ordem"), (por("tempos.novo", 1), "tempos"),
    (por("versoes.leitura", None), "versoes.leitura")])
def test_fora_do_esquema(mudar, campo):
    p = copy.deepcopy(PAGINA_VALIDA); mudar(p)
    with pytest.raises(ForaDoEsquema) as e:
        validar_pagina_lida(p)
    assert e.value.campo.startswith(campo)


@pytest.mark.parametrize("mudar,campo", [
    # Raiz e tipos de cada campo da página.
    (tirar("tempos"), "(raiz)"), (por("estado", None), "estado"), (por("estado", ["pronta"]), "estado"),
    (por("endireitada", 1), "endireitada"), (por("endireitada", None), "endireitada"),
    (por("cabecalho", None), "cabecalho"), (por("cabecalho", []), "cabecalho"), (tirar("cabecalho.paciente"), "cabecalho"),
    (por("itens", {}), "itens"), (por("itens", None), "itens"), (por("descartados", {}), "descartados"),
    (por("tempos", []), "tempos"), (por("versoes", []), "versoes"), (por("versoes.novo", "1"), "versoes"),
    (tirar("versoes.endireitar"), "versoes"),
    # Itens: ordem.
    (por("itens.0", "item"), "itens[0]"), (tirar("itens.0.ajustes"), "itens[0]"),
    (por("itens.0.ordem", True), "itens[0].ordem"), (por("itens.0.ordem", 1.0), "itens[0].ordem"),
    (por("itens.0.ordem", -1), "itens[0].ordem"), (por("itens.0.ordem", "1"), "itens[0].ordem"),
    (por("itens.1.ordem", 0), "itens[1].ordem"),
    # Itens: impresso.
    (por("itens.0.impresso", None), "itens[0].impresso"), (por("itens.0.impresso", 7), "itens[0].impresso"),
    (por("itens.0.impresso", {"x": float("nan")}), "itens[0].impresso"),
    (por("itens.0.impresso", {"x": float("inf")}), "itens[0].impresso"),
    # Itens: exame_id, valores e unidades.
    (por("itens.0.exame_id", "Hemoglobina"), "itens[0].exame_id"), (por("itens.0.exame_id", ""), "itens[0].exame_id"),
    (por("itens.0.exame_id", "a" * 65), "itens[0].exame_id"), (por("itens.0.exame_id", "hemoglobina\n"), "itens[0].exame_id"),
    (por("itens.0.exame_id", 12), "itens[0].exame_id"),
    (por("itens.0.valor", float("inf")), "itens[0].valor"), (por("itens.0.valor", [13.2]), "itens[0].valor"),
    (por("itens.0.valor", 10**400), "itens[0].valor"),
    (por("itens.0.valor_padrao", "13,2"), "itens[0].valor_padrao"), (por("itens.0.valor_padrao", False), "itens[0].valor_padrao"),
    (por("itens.0.valor_padrao", float("-inf")), "itens[0].valor_padrao"),
    (por("itens.0.unidade", "u" * 65), "itens[0].unidade"), (por("itens.0.unidade", 5), "itens[0].unidade"),
    (por("itens.0.unidade_padrao", "u" * 65), "itens[0].unidade_padrao"), (por("itens.0.unidade_padrao", ["g/dL"]), "itens[0].unidade_padrao"),
    # Itens: situação, motivos e ajustes.
    (por("itens.0.situacao", None), "itens[0].situacao"), (por("itens.0.situacao", "Aceitar"), "itens[0].situacao"),
    (por("itens.1.motivos", "nome_nao_reconhecido"), "itens[1].motivos"),
    (por("itens.1.motivos", ["nome_nao_reconhecido", "nome_nao_reconhecido"]), "itens[1].motivos"),
    (por("itens.1.motivos", [None]), "itens[1].motivos"), (por("itens.1.motivos", ["titulo_de_secao"]), "itens[1].motivos"),
    (por("itens.0.ajustes", "nome_limpo"), "itens[0].ajustes"), (por("itens.0.ajustes", ["Nome_limpo"]), "itens[0].ajustes"),
    (por("itens.0.ajustes", ["nome limpo"]), "itens[0].ajustes"), (por("itens.0.ajustes", [""]), "itens[0].ajustes"),
    (por("itens.0.ajustes", ["a" * 65]), "itens[0].ajustes"), (por("itens.0.ajustes", [1]), "itens[0].ajustes"),
    # Invariantes: nada segue sem conferência.
    (por("itens.0.exame_id", None), "itens[0]"), (por("itens.0.valor", None), "itens[0]"),
    (por("itens.0.unidade_padrao", None), "itens[0]"), (por("itens.1.motivos", []), "itens[1]"),
    (por("itens.1.unidade_padrao", "g/dL"), "itens[1]"),
    # Descartados.
    (por("descartados.0", None), "descartados[0]"), (por("descartados.0.novo", 1), "descartados[0]"),
    (por("descartados.0.ordem", 0), "descartados[0].ordem"), (por("descartados.0.ordem", True), "descartados[0].ordem"),
    (por("descartados.0.ordem", 2), "descartados[0].ordem"),
    (por("descartados.0.impresso", {"x": "a" * 5000}), "descartados[0].impresso"),
    (por("descartados.0.impresso", float("nan")), "descartados[0].impresso"),
    (por("descartados.0.motivos", "titulo_de_secao"), "descartados[0].motivos"),
    (por("descartados.0.motivos", ["Titulo"]), "descartados[0].motivos"), (por("descartados.0.motivos", [3]), "descartados[0].motivos"),
    # Com falhou, nada lido sobra.
    ([por("estado", "falhou"), por("itens", [])], "descartados"),
    # Tempos.
    (por("tempos.total_s", -0.1), "tempos.total_s"), (por("tempos.total_s", "41,2"), "tempos.total_s"),
    (por("tempos.tokens_saida", True), "tempos.tokens_saida"), (por("tempos.modelo_s", float("nan")), "tempos.modelo_s"),
    (por("tempos.modelo_s", float("inf")), "tempos.modelo_s"),
    # Versões.
    (por("versoes.pedido", None), "versoes.pedido"), (por("versoes.regras", None), "versoes.regras"),
    (por("versoes.catalogo", None), "versoes.catalogo"), (por("versoes.modelo", "m" * 65), "versoes.modelo"),
    (por("versoes.endireitar", 1), "versoes.endireitar"), (por("versoes.leitura", ""), "versoes.leitura"),
])
def test_fora_do_esquema_mais_casos(mudar, campo):
    p = pagina(*(mudar if isinstance(mudar, list) else [mudar]))
    assert campo_da_recusa(validar_pagina_lida, p).startswith(campo)


@pytest.mark.parametrize("obj", [None, [], "pagina", 7, True, b"{}"])
def test_raiz_que_nao_e_objeto(obj):
    assert campo_da_recusa(validar_pagina_lida, obj) == "(raiz)"


def test_pagina_valida_passa():
    p = copy.deepcopy(PAGINA_VALIDA)
    assert validar_pagina_lida(p) is p
    assert p == PAGINA_VALIDA  # nada foi mexido


def test_falhou_vazia_passa():
    p = {"estado": "falhou", "cabecalho": dict.fromkeys(("laboratorio", "paciente", "data_coleta", "data_liberacao")),
         "endireitada": True, "itens": [], "descartados": [], "tempos": {"total_s": 600.4, "modelo_s": None},
         "versoes": {**VERSOES, "servidor_do_modelo": None, "endireitar": None}}
    assert validar_pagina_lida(p) is p


def test_impresso_lista_passa():
    p = pagina(por("itens.0.impresso", ["TGO", "25", "U/L", None]))
    assert validar_pagina_lida(p) is p


@pytest.mark.parametrize("impresso", ["lixo", None, 7, 2.5, True, [], {}, ["a", {"b": [1, None]}]])
def test_impresso_de_descartado_e_qualquer_json(impresso):
    # A leitura descarta com entrada_nao_e_objeto o texto solto, o número e o null que o modelo devolveu.
    p = pagina(por("descartados.0.impresso", impresso), por("descartados.0.motivos", ["entrada_nao_e_objeto"]))
    assert validar_pagina_lida(p) is p


@pytest.mark.parametrize("motivos", [[], ["vazio"], ["linha_de_resultado_juntada"], ["entrada_nao_e_objeto"]])
def test_motivos_de_descartado_da_leitura(motivos):
    p = pagina(por("descartados.0.motivos", motivos))
    assert validar_pagina_lida(p) is p


@pytest.mark.parametrize("valor", [None, "", "Laboratório Fictício", "x" * 500, 12, 12.5, 0, True, False])
def test_cabecalho_como_a_leitura_devolve(valor):
    # A leitura devolve o cabeçalho como o modelo leu, sem converter tipo (tarefas 3 e 7 do plano da
    # leitura), e /conferir-documento aceita texto de até 500, número, booleano ou null.
    p = pagina(por("cabecalho.laboratorio", valor))
    assert validar_pagina_lida(p) is p


@pytest.mark.parametrize("valor", ["x" * 501, ["Laboratório"], {"nome": "Laboratório"}, float("nan"), float("inf"), 10**400])
def test_cabecalho_que_a_conferencia_nao_aceitaria(valor):
    assert campo_da_recusa(validar_pagina_lida, pagina(por("cabecalho.laboratorio", valor))) == "cabecalho.laboratorio"


def test_valores_inteiros_e_reais_passam():
    p = pagina(por("itens.0.valor", 13), por("itens.0.valor_padrao", 13), por("itens.1.valor", None),
               por("tempos.total_s", 0), por("tempos.tokens_entrada", 0.0))
    assert validar_pagina_lida(p) is p


def test_tempos_com_parte_das_chaves_passa():
    p = pagina(por("tempos", {}))
    assert validar_pagina_lida(p) is p
    p = pagina(por("tempos", {"total_s": None}))
    assert validar_pagina_lida(p) is p


def test_ordem_com_buracos_passa():
    # O plano pede ordem a partir de 1, crescente nos itens e sem repetir entre itens e descartados.
    p = pagina(por("itens.1.ordem", 5), por("descartados.0.ordem", 2))
    assert validar_pagina_lida(p) is p


def test_mais_que_itens_max():
    item = PAGINA_VALIDA["itens"][1]
    cheia = pagina(por("itens", [{**copy.deepcopy(item), "ordem": i} for i in range(1, LIMITES.itens_max + 1)]),
                   por("descartados", []))
    assert validar_pagina_lida(cheia) is cheia
    cheia["itens"].append({**copy.deepcopy(item), "ordem": LIMITES.itens_max + 1})
    assert campo_da_recusa(validar_pagina_lida, cheia) == "itens"

    descartado = {"ordem": 1, "impresso": None, "motivos": ["entrada_nao_e_objeto"]}
    muitos = pagina(por("itens", []),
                    por("descartados", [{**descartado, "ordem": i} for i in range(1, LIMITES.itens_max + 2)]))
    assert campo_da_recusa(validar_pagina_lida, muitos) == "descartados"


def test_limites_proprios():
    p = copy.deepcopy(PAGINA_VALIDA)
    assert campo_da_recusa(validar_pagina_lida, p, replace(LIMITES, itens_max=1)) == "itens"
    assert campo_da_recusa(validar_pagina_lida, p, replace(LIMITES, impresso_max_bytes=40)) == "itens[0].impresso"


def test_impresso_medido_em_bytes_do_json_compacto_em_utf8():
    # {"x":"..."} compacto tem 8 bytes além do texto; "é" ocupa 2 bytes em UTF-8.
    limite = LIMITES.impresso_max_bytes
    for texto, passa in (("a" * (limite - 8), True), ("a" * (limite - 7), False),
                         ("é" * ((limite - 8) // 2), True), ("é" * ((limite - 8) // 2) + "a" * 2, False)):
        p = pagina(por("itens.0.impresso", {"x": texto}))
        if passa:
            assert validar_pagina_lida(p) is p
        else:
            assert campo_da_recusa(validar_pagina_lida, p) == "itens[0].impresso"


# Adendo 2 (revisão): tudo o que o contrato recusa na consulta é recusado aqui antes de guardar.

SOLTO = chr(0xD800)  # o caractere que json.loads produz do escape de um substituto solto


@pytest.mark.parametrize("mudar,campo", [
    (por("itens.0.unidade_padrao", ""), "itens[0].unidade_padrao"),
    (por("itens.0.exame_id", ""), "itens[0].exame_id"),
])
def test_aceitar_com_texto_vazio(mudar, campo):
    assert campo_da_recusa(validar_pagina_lida, pagina(mudar)) == campo


@pytest.mark.parametrize("motivos", [["sem_data_de_coleta"], ["data_invalida"],
                                     ["data_diferente_entre_paginas", "data_invalida"]])
def test_data_preenchida_com_motivo_de_data_ausente(motivos):
    d = copy.deepcopy(DOCUMENTO_VALIDO)
    d["data_coleta"].update(situacao="confirmar", motivos=motivos)
    assert campo_da_recusa(validar_documento_conferido, d) == "data_coleta.valor"
    d["data_coleta"]["valor"] = None
    assert validar_documento_conferido(d) is d


def _contrato_aceita_item(item: dict) -> bool:
    """O item, posto numa consulta pronta válida, passa no validador do contrato?

    O impresso da consulta é montado pela Tarefa 10 a partir do cru; aqui vai um impresso fixo.
    """
    consulta = consulta_em("pronto")
    item = copy.deepcopy(item)
    item["impresso"] = {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL", "referencia": None}
    consulta["paginas"][0]["itens"] = [item]
    try:
        validar_consulta(consulta)
    except ContratoInvalido:
        return False
    return True


def _contrato_aceita_documento(documento: dict) -> bool:
    consulta = consulta_em("pronto")
    consulta["documento"].update(copy.deepcopy(documento))
    try:
        validar_consulta(consulta)
    except ContratoInvalido:
        return False
    return True


def _aceita(validar, obj) -> bool:
    try:
        validar(obj)
    except ForaDoEsquema:
        return False
    return True


CANDIDATOS = [None, "", " ", "x", "g/dL", "hemoglobina", 0, -1.5, 13.2, True, [], ["nome_limpo"],
              ["nome_nao_reconhecido"], {}, "aceitar", "confirmar", 10**400]


def test_item_que_passa_aqui_passa_no_contrato():
    assert _contrato_aceita_item(PAGINA_VALIDA["itens"][0]) and _contrato_aceita_item(PAGINA_VALIDA["itens"][1])
    aceitos = furos = 0
    for indice in (0, 1):
        for chave in CHAVES_DO_ITEM:
            if chave in ("ordem", "impresso"):
                continue
            for valor in CANDIDATOS:
                p = pagina(por(f"itens.{indice}.{chave}", valor))
                if _aceita(validar_pagina_lida, p):
                    aceitos += 1
                    if not _contrato_aceita_item(p["itens"][indice]):
                        furos += 1
                        print("furo:", indice, chave, repr(valor))
    assert furos == 0
    assert aceitos >= 10  # o teste não está olhando só recusas


def test_documento_que_passa_aqui_passa_no_contrato():
    assert _contrato_aceita_documento(DOCUMENTO_VALIDO)
    combinacoes = [[]] + [[m] for m in MOTIVOS_DATA] + [list(MOTIVOS_DATA[:2]), ["data_diferente_entre_paginas", "coleta_longe_da_liberacao"]]
    aceitos = furos = 0
    for situacao in ("aceitar", "confirmar"):
        for motivos in combinacoes:
            for valor in (None, "2026-03-14"):
                d = copy.deepcopy(DOCUMENTO_VALIDO)
                d["data_coleta"].update(valor=valor, situacao=situacao, motivos=motivos)
                if _aceita(validar_documento_conferido, d):
                    aceitos += 1
                    if not _contrato_aceita_documento(d):
                        furos += 1
                        print("furo:", situacao, motivos, valor)
    for chave in ("laboratorio", "paciente", "data_liberacao"):
        for valor in CANDIDATOS + ["2026-03-15", "x" * 500]:
            d = copy.deepcopy(DOCUMENTO_VALIDO); d[chave] = valor
            if _aceita(validar_documento_conferido, d):
                aceitos += 1
                if not _contrato_aceita_documento(d):
                    furos += 1
                    print("furo:", chave, repr(valor))
    assert furos == 0
    assert aceitos >= 10


@pytest.mark.parametrize("validar,base,mudar,campo", [
    (validar_pagina_lida, PAGINA_VALIDA, por("cabecalho.paciente", "Criança" + SOLTO), "cabecalho.paciente"),
    (validar_pagina_lida, PAGINA_VALIDA, por("itens.0.unidade", "g/dL" + SOLTO), "itens[0].unidade"),
    (validar_pagina_lida, PAGINA_VALIDA, por("itens.0.unidade_padrao", SOLTO), "itens[0].unidade_padrao"),
    (validar_pagina_lida, PAGINA_VALIDA, por("itens.0.impresso", {"exame": "Hemoglobina" + SOLTO}), "itens[0].impresso"),
    (validar_pagina_lida, PAGINA_VALIDA, por("itens.0.impresso", {"exame" + SOLTO: "Hemoglobina"}), "itens[0].impresso"),
    (validar_pagina_lida, PAGINA_VALIDA, por("itens.0.impresso", ["TGO", [SOLTO]]), "itens[0].impresso"),
    (validar_pagina_lida, PAGINA_VALIDA, por("descartados.0.impresso", SOLTO), "descartados[0].impresso"),
    (validar_pagina_lida, PAGINA_VALIDA, por("versoes.modelo", "Qwen" + SOLTO), "versoes.modelo"),
    (validar_documento_conferido, DOCUMENTO_VALIDO, por("paciente", "Criança" + SOLTO), "paciente"),
    (validar_documento_conferido, DOCUMENTO_VALIDO, por("laboratorio", SOLTO), "laboratorio"),
])
def test_substituto_solto_em_qualquer_texto(validar, base, mudar, campo):
    obj = copy.deepcopy(base); mudar(obj)
    assert campo_da_recusa(validar, obj) == campo


@pytest.mark.parametrize("caminho,palavra,campo", [
    ("itens.0.ajustes", "nome_limpo", "itens[0].ajustes"),
    ("descartados.0.motivos", "titulo_de_secao", "descartados[0].motivos"),
])
def test_listas_de_ate_64_entradas_na_pagina(caminho, palavra, campo):
    p = pagina(por(caminho, [palavra] * 64))
    assert validar_pagina_lida(p) is p
    assert campo_da_recusa(validar_pagina_lida, pagina(por(caminho, [palavra] * 65))) == campo


def test_motivos_do_item_ate_64():
    assert campo_da_recusa(validar_pagina_lida, pagina(por("itens.1.motivos", ["nome_nao_reconhecido"] * 65))) == "itens[1].motivos"


def test_listas_de_ate_64_entradas_no_documento():
    d = copy.deepcopy(DOCUMENTO_VALIDO); d["data_coleta"]["ajustes"] = ["data_normalizada"] * 64
    assert validar_documento_conferido(d) is d
    d["data_coleta"]["ajustes"].append("data_normalizada")
    assert campo_da_recusa(validar_documento_conferido, d) == "data_coleta.ajustes"
    d = copy.deepcopy(DOCUMENTO_VALIDO); d["data_coleta"].update(situacao="confirmar", motivos=["data_invalida"] * 65, valor=None)
    assert campo_da_recusa(validar_documento_conferido, d) == "data_coleta.motivos"


def test_teto_da_ordem():
    # Teto: o maior total de entradas que itens e descartados permitem juntos (duas vezes itens_max).
    teto = 2 * LIMITES.itens_max
    for caminho, campo in (("itens.1.ordem", "itens[1].ordem"), ("descartados.0.ordem", "descartados[0].ordem")):
        p = pagina(por(caminho, teto))
        assert validar_pagina_lida(p) is p
        for demais in (teto + 1, 10**30):
            assert campo_da_recusa(validar_pagina_lida, pagina(por(caminho, demais))) == campo
    p = pagina(por("itens", []), por("descartados.0.ordem", 3))  # com itens_max 1, o teto é 2
    assert campo_da_recusa(validar_pagina_lida, p, replace(LIMITES, itens_max=1)) == "descartados[0].ordem"


def test_versao_do_modelo_obrigatoria():
    # O contrato exige versoes.modelo não vazio em lendo e pronto; a leitura sempre manda o nome do modelo.
    assert campo_da_recusa(validar_pagina_lida, pagina(por("versoes.modelo", None))) == "versoes.modelo"


def test_impresso_que_nao_e_json():
    ciclo: list = []
    ciclo.append(ciclo)
    fundo: list = []
    for _ in range(3000):
        fundo = [fundo]
    for impresso in ({"x": {1, 2}}, {1: "chave que não é texto"}, {"x": b"bytes"}, ciclo, fundo):
        p = pagina(por("itens.0.impresso", None))
        p["itens"][0]["impresso"] = impresso  # sem cópia: o ciclo e a pilha funda não passam por deepcopy
        assert campo_da_recusa(validar_pagina_lida, p) == "itens[0].impresso"


def test_campo_nunca_traz_o_valor():
    sentinela = "Zyxw987"
    casos = [por("novo" + sentinela, 1), por("cabecalho." + sentinela, None), por("cabecalho.paciente", sentinela * 100),
             por("itens.0." + sentinela, 1), por("itens.0.exame_id", sentinela), por("itens.0.valor", sentinela),
             por("itens.1.motivos", [sentinela]), por("tempos." + sentinela, 1), por("versoes.leitura", sentinela * 10),
             por("descartados.0.motivos", [sentinela])]
    for mudar in casos:
        with pytest.raises(ForaDoEsquema) as e:
            validar_pagina_lida(pagina(mudar))
        assert sentinela not in e.value.campo and sentinela not in str(e.value)
        assert len(e.value.campo) <= 64


@pytest.mark.parametrize("validar,base,mudar", [
    (validar_pagina_lida, PAGINA_VALIDA, por("novo", 1)), (validar_pagina_lida, PAGINA_VALIDA, por("cabecalho.novo", 1)),
    (validar_pagina_lida, PAGINA_VALIDA, por("cabecalho.data_liberacao", [1])),
    (validar_pagina_lida, PAGINA_VALIDA, por("itens.0.unidade_padrao", None)),
    (validar_pagina_lida, PAGINA_VALIDA, por("itens.1.ordem", 1)),
    (validar_pagina_lida, PAGINA_VALIDA, por("descartados.0.impresso", float("nan"))),
    (validar_pagina_lida, PAGINA_VALIDA, por("tempos.raciocinio_caracteres", -1)),
    (validar_pagina_lida, PAGINA_VALIDA, por("versoes.servidor_do_modelo", "")),
    (validar_documento_conferido, DOCUMENTO_VALIDO, por("novo", 1)),
    (validar_documento_conferido, DOCUMENTO_VALIDO, por("data_coleta.valor", "2026-02-30")),
    (validar_documento_conferido, DOCUMENTO_VALIDO, por("data_liberacao", 1))])
def test_campo_passa_na_lista_branca_do_registro(validar, base, mudar):
    # O comandante registra resposta_fora_do_esquema com o campo; ele não pode sumir da linha.
    obj = copy.deepcopy(base); mudar(obj)
    campo = campo_da_recusa(validar, obj)
    assert json.loads(registro.linha({"motivo": "resposta_fora_do_esquema", "campo": campo}))["campo"] == campo


# Documento conferido.

def test_documento_conferido_valido_passa():
    d = copy.deepcopy(DOCUMENTO_VALIDO)
    assert validar_documento_conferido(d) is d
    assert d == DOCUMENTO_VALIDO


@pytest.mark.parametrize("mudar", [
    por("laboratorio", None), por("paciente", None), por("paciente", "x" * 500), por("data_liberacao", None),
    por("data_coleta", {"valor": None, "situacao": "confirmar", "motivos": ["sem_data_de_coleta"], "ajustes": []}),
    por("data_coleta", {"valor": "2026-03-14", "situacao": "confirmar",
                        "motivos": ["data_diferente_entre_paginas", "coleta_depois_da_liberacao"], "ajustes": []}),
    por("data_coleta.ajustes", ["sem_data_de_liberacao_para_cruzar", "data_normalizada"]),
    por("data_coleta.valor", "2024-02-29"),
])
def test_documento_conferido_variacoes_validas(mudar):
    d = copy.deepcopy(DOCUMENTO_VALIDO); mudar(d)
    assert validar_documento_conferido(d) is d


@pytest.mark.parametrize("mudar,campo", [
    (por("data_coleta.valor", "14/03/2026"), "data_coleta.valor"),
    ([por("data_coleta.situacao", "aceitar"), por("data_coleta.motivos", ["data_invalida"])], "data_coleta"),
    ([por("data_coleta.situacao", "confirmar"), por("data_coleta.motivos", ["inventado"])], "data_coleta.motivos"),
    (por("novo", 1), "(raiz)"),
    (tirar("data_liberacao"), "(raiz)"), (por("laboratorio", 12), "laboratorio"), (por("paciente", "x" * 501), "paciente"),
    (por("data_coleta", None), "data_coleta"), (por("data_coleta.novo", 1), "data_coleta"),
    (tirar("data_coleta.ajustes"), "data_coleta"),
    (por("data_coleta.valor", "2026-02-30"), "data_coleta.valor"), (por("data_coleta.valor", "20260314"), "data_coleta.valor"),
    (por("data_coleta.valor", "2026-W11-6"), "data_coleta.valor"), (por("data_coleta.valor", "2026-03-14\n"), "data_coleta.valor"),
    (por("data_coleta.valor", 20260314), "data_coleta.valor"),
    (por("data_coleta.situacao", "descartar"), "data_coleta.situacao"),
    (por("data_coleta.motivos", "data_invalida"), "data_coleta.motivos"),
    ([por("data_coleta.situacao", "confirmar"), por("data_coleta.motivos", ["data_invalida", "data_invalida"])], "data_coleta.motivos"),
    (por("data_coleta.situacao", "confirmar"), "data_coleta"),  # confirmar sem motivo
    (por("data_coleta.valor", None), "data_coleta"),  # aceitar sem data
    (por("data_coleta.ajustes", "data_normalizada"), "data_coleta.ajustes"),
    (por("data_coleta.ajustes", [7]), "data_coleta.ajustes"), (por("data_coleta.ajustes", ["Data Normalizada"]), "data_coleta.ajustes"),
    (por("data_liberacao", "15/03/2026"), "data_liberacao"), (por("data_liberacao", "2026-13-01"), "data_liberacao"),
])
def test_documento_conferido_valido_e_invalido(mudar, campo):
    d = copy.deepcopy(DOCUMENTO_VALIDO)
    for mudanca in (mudar if isinstance(mudar, list) else [mudar]):
        mudanca(d)
    assert campo_da_recusa(validar_documento_conferido, d).startswith(campo)


@pytest.mark.parametrize("obj", [None, [], "documento", 1])
def test_documento_que_nao_e_objeto(obj):
    assert campo_da_recusa(validar_documento_conferido, obj) == "(raiz)"


def test_motivos_da_data_sao_os_do_contrato():
    for motivo in MOTIVOS_DATA:
        d = copy.deepcopy(DOCUMENTO_VALIDO)
        sem_data = motivo in ("sem_data_de_coleta", "data_invalida")  # com eles, a conferência não tem data
        d["data_coleta"].update(situacao="confirmar", motivos=[motivo], valor=None if sem_data else "2026-03-14")
        assert validar_documento_conferido(d) is d


def test_motivos_do_item_sao_os_do_contrato():
    for motivo in MOTIVOS_ITEM:
        p = pagina(por("itens.1.motivos", [motivo]))
        assert validar_pagina_lida(p) is p


def test_so_biblioteca_padrao():
    arvore = ast.parse(ARQUIVO.read_text(encoding="utf-8"), feature_version=(3, 10))
    importados = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            importados += [a.name for a in no.names]
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0
            importados.append(no.module)
    assert importados, "nenhum import encontrado: o teste não está olhando o arquivo certo"
    permitidos = ("ia.contrato.esquema", "ia.modulo.limites")
    fora = [m for m in importados if m.split(".")[0] not in sys.stdlib_module_names and m not in permitidos]
    assert fora == []
    assert not {"subprocess", "ctypes", "multiprocessing"} & {m.split(".")[0] for m in importados}
