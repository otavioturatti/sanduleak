"""Depois do modelo: confere o que o modelo leu de uma página e converte para a unidade padrão.

As conferências são as da versão 2, congeladas, chamadas pelo adaptador
(regras.conferir_pagina_v2), sem mudar nada. Por cima delas este módulo faz só
três coisas:

1. Embala o resultado: cada entrada que o modelo devolveu em "itens" sai uma
   vez só, em "itens" ou em "descartados", com a posição dela ("ordem", a
   partir de 1) e ela mesma crua ("impresso", cópia profunda). Assim os dois,
   juntos e em ordem, devolvem a lista do modelo inteira.
2. Acrescenta dois motivos novos, que só rebaixam de "aceitar" para
   "confirmar" e nunca o contrário: valor com sinal ("<5", ">90"), que não é um
   número exato; e unidade que não leva a um único fator de conversão.
3. Converte para a unidade padrão do catálogo, só no item que termina
   "aceitar". Nenhum valor vai para a curva sem passar pelas conferências.

Não é alerta clínico: tudo aqui mede a confiança na LEITURA.

Só biblioteca padrão. Nada de numpy, opencv, placa ou rede.
"""
from __future__ import annotations

import copy
import math

from ia.leitura import regras
from ia.leitura.regras import Catalogo

CAMPOS_CABECALHO = ("laboratorio", "paciente", "data_coleta", "data_liberacao")
MOTIVOS_NOVOS = ("valor_com_sinal", "sem_unidade_para_converter")
MOTIVO_ENTRADA_NAO_E_OBJETO = "entrada_nao_e_objeto"

# Teto de níveis de dicionário e lista no lido, contando o próprio lido como o nível 1 (um laudo
# normal tem 3 ou 4). Acima dele a página falha antes de qualquer cópia ou conferência, sempre do
# mesmo jeito, sem depender de quanto a pilha já está ocupada.
PROFUNDIDADE_MAXIMA = 64

PRONTA = "pronta"
FALHOU = "falhou"
ACEITAR = "aceitar"
CONFIRMAR = "confirmar"
DESCARTAR = "descartar"
SINAIS = ("<", ">")


def _pagina_falhou() -> dict:
    return {"estado": FALHOU, "cabecalho": dict.fromkeys(CAMPOS_CABECALHO), "itens": [], "descartados": []}


def _e_objeto(entrada) -> bool:
    """A conferência só olha entrada que é dicionário ou lista (lista enxuta: exame, valor, unidade, referência)."""
    return isinstance(entrada, (dict, list))


def _fundo_demais(lido: dict, teto: int) -> bool:
    """O lido passa de `teto` níveis no que montar_pagina usa (os quatro campos do cabeçalho e itens)?

    O lido é o nível 1; cada dicionário ou lista dentro dele, um nível a mais. Conta
    sem recursão e para no primeiro nível acima do teto. Chave que não é usada
    não conta: ela nunca é copiada nem conferida.
    """
    pilha = [(lido.get(k), 2) for k in CAMPOS_CABECALHO] + [(lido["itens"], 2)]
    while pilha:
        atual, nivel = pilha.pop()
        if isinstance(atual, dict):
            filhos = atual.values()
        elif isinstance(atual, list):
            filhos = atual
        else:
            continue
        if nivel > teto:
            return True
        pilha.extend((f, nivel + 1) for f in filhos if isinstance(f, (dict, list)))
    return False


def _tem_sinal(valor) -> bool:
    return valor is not None and str(valor).lstrip().startswith(SINAIS)


def _numero_conferido(valor):
    """O número que a conferência conferiu no valor filtrado, ou None.

    O valor passa pelo mesmo separar_valor da conferência congelada. Só há
    número quando ela achou um número limpo, sem nada depois: "12.5," dá 12,5
    (a conferência conferiu 12,5 na faixa; lido direto daria 125), e "12 5",
    "1 234" ou "4,51 7" dão None, porque ali a conferência não conferiu número
    nenhum (valor_nao_numerico) e juntar os algarismos seria fabricar um.
    Valor com sinal não é um número exato: None. Número que não cabe num float
    finito também vira None, para a resposta continuar JSON de verdade.
    """
    if valor is None or _tem_sinal(valor):
        return None
    num, resto = regras.conferir_leitura.separar_valor(str(valor))
    if num is None or resto:
        return None
    n = regras.numero(num)
    return n if n is not None and math.isfinite(n) else None


def _texto_ou_none(unidade):
    """A unidade como texto. A conferência trata unidade vazia ou falsa como ausente; aqui também."""
    if unidade is None or isinstance(unidade, str):
        return unidade
    return str(unidade) if unidade else None


def _pares_de_conversao(exame: dict, unidade) -> set:
    """Os pares (fator, deslocamento) que a unidade lida permite para o exame.

    Unidade vazia: todos os pares do exame. Conhecida: os pares dela. Senão, os
    da unidade parecida na impressão. Senão, nenhum.
    """
    unidades = exame["unidades"]
    u = regras.norm_unidade(unidade)
    if not u:
        escolhidas = unidades
    else:
        conhecidas = {x[0] for x in unidades}
        if u not in conhecidas:
            u = regras.unidade_parecida(u, conhecidas)
        escolhidas = [x for x in unidades if u is not None and x[0] == u]
    return {(fator, deslocamento) for _, fator, deslocamento in escolhidas}


def _unidades_canonicas(catalogo: Catalogo) -> dict:
    return {e["id"]: e["unidade_canonica"] for e in catalogo.bruto["exames"]}


def _montar_item(ordem: int, impresso, conferencia: dict, catalogo: Catalogo, canonicas: dict) -> dict:
    situacao = conferencia["situacao"]
    motivos = list(conferencia["motivos"])
    exame_id = conferencia["exame_id"]
    valor = _numero_conferido(conferencia["valor"])
    par = None

    # Só o que a conferência aceitou pode ganhar motivo novo, e o motivo novo só rebaixa.
    if situacao == ACEITAR:
        pares = _pares_de_conversao(catalogo.cat["exames"][exame_id], conferencia["unidade"])
        novos = []
        if _tem_sinal(conferencia["valor"]):
            novos.append("valor_com_sinal")
        if len(pares) != 1:
            novos.append("sem_unidade_para_converter")
        if novos:
            situacao = CONFIRMAR
            motivos += novos
        else:
            (par,) = pares

    valor_padrao = unidade_padrao = None
    if situacao == ACEITAR:
        if valor is None:  # a conferência só aceita com número; se um dia não for assim, a página falha
            raise ValueError("item aceito pela conferência sem número conferido")
        fator, deslocamento = par
        valor_padrao = round(valor * fator + deslocamento, 6)
        unidade_padrao = canonicas[exame_id]

    return {"ordem": ordem, "impresso": impresso, "exame_id": exame_id, "valor": valor,
            "unidade": _texto_ou_none(conferencia["unidade"]), "valor_padrao": valor_padrao,
            "unidade_padrao": unidade_padrao, "situacao": situacao, "motivos": motivos,
            "ajustes": list(conferencia["ajustes"])}


def montar_pagina(lido: dict, catalogo: Catalogo) -> dict:
    """Confere e converte o que o modelo leu de uma página.

    Devolve {"estado", "cabecalho", "itens", "descartados"}. "lido" que não é
    dicionário, ou sem lista em "itens", dá a página "falhou", vazia. Lido com
    mais de PROFUNDIDADE_MAXIMA níveis também, antes de qualquer cópia ou
    conferência. A captura de RecursionError fica como segunda defesa.
    """
    if not isinstance(lido, dict) or not isinstance(lido.get("itens"), list):
        return _pagina_falhou()
    if _fundo_demais(lido, PROFUNDIDADE_MAXIMA):
        return _pagina_falhou()

    try:
        # Cópias profundas: nada da página aponta para o lido de quem chamou.
        cabecalho = {k: copy.deepcopy(lido.get(k)) for k in CAMPOS_CABECALHO}
        entradas = copy.deepcopy(lido["itens"])
        conferidas = regras.conferir_pagina_v2(copy.deepcopy(entradas), catalogo.cat)
    except RecursionError:
        return _pagina_falhou()
    if len(conferidas) != sum(_e_objeto(e) for e in entradas):
        raise ValueError("a conferência não devolveu uma conferida por entrada")

    canonicas = _unidades_canonicas(catalogo)
    fila = iter(conferidas)
    itens, descartados = [], []
    for ordem, entrada in enumerate(entradas, start=1):
        if not _e_objeto(entrada):
            descartados.append({"ordem": ordem, "impresso": entrada, "motivos": [MOTIVO_ENTRADA_NAO_E_OBJETO]})
            continue
        conferencia = next(fila)["conferencia"]
        if conferencia["situacao"] == DESCARTAR:
            descartados.append({"ordem": ordem, "impresso": entrada, "motivos": list(conferencia["motivos"])})
        else:
            itens.append(_montar_item(ordem, entrada, conferencia, catalogo, canonicas))
    return {"estado": PRONTA, "cabecalho": cabecalho, "itens": itens, "descartados": descartados}


def _primeiro_texto(paginas: list, campo: str):
    for pagina in paginas:
        valor = pagina.get(campo)
        if isinstance(valor, str) and valor.strip():
            return valor
    return None


def conferir_documento(cabecalhos: list[dict]) -> dict:
    """Confere os campos do documento a partir do cabeçalho de cada página, na ordem.

    Laboratório e paciente: o primeiro texto não vazio. Datas: conferir_datas,
    congelada. Entrada que não é dicionário conta como {}.
    """
    lista = cabecalhos if isinstance(cabecalhos, (list, tuple)) else []
    paginas = [c if isinstance(c, dict) else {} for c in lista]
    r = regras.conferir_datas(paginas)
    return {
        "laboratorio": _primeiro_texto(paginas, "laboratorio"),
        "paciente": _primeiro_texto(paginas, "paciente"),
        "data_coleta": {"valor": r["data_coleta"], "situacao": r["situacao"], "motivos": r["motivos"], "ajustes": r["ajustes"]},
        "data_liberacao": r["data_liberacao"],
    }
