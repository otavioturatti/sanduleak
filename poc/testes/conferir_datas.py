"""Conferência das datas do laudo: a data da coleta contra a de liberação.

A data da coleta é o eixo da curva. Valor certo na data errada é erro que
ninguém vê. Nos testes de 21/11/2026 o modelo errou a data de três jeitos: usou
a data de liberação quando o laudo não imprimia a da coleta, trocou dia e mês, e
pegou a data de nascimento. A conferência entre páginas não pega nada disso num
laudo de uma página só.

Esta conferência usa o pedido na versão 3, em que o modelo devolve a data da
coleta e a data de liberação em campos separados, e cruza as duas:
  - sem data de coleta: uma pessoa informa a data;
  - coleta depois da liberação: não existe, vai para confirmação;
  - coleta mais de PRAZO_MAXIMO_DIAS antes da liberação: vai para confirmação
    (dia e mês trocados deslocam a data em um mês ou mais).

Não é alerta clínico: mede a confiança na LEITURA da data.

Limites: se o modelo errar a coleta e a liberação do mesmo jeito, a conferência
não vê. Laudo de exame demorado, liberado mais de PRAZO_MAXIMO_DIAS depois da
coleta, vai para confirmação mesmo com a data certa. Sem data de liberação, não
há cruzamento.
"""
import datetime

from conferir_leitura import data_padrao

# Folga entre a coleta e a liberação. No gerador de laudos o prazo vai de 0 a 10 dias.
PRAZO_MAXIMO_DIAS = 20


def conferir_datas(paginas):
    """Confere as datas lidas em cada página de um laudo. Devolve a data da coleta e a situação."""
    coletas, liberacoes, ajustes = [], [], []
    for pagina in paginas or []:
        for campo, lista in (("data_coleta", coletas), ("data_liberacao", liberacoes)):
            valor, ajuste = data_padrao((pagina or {}).get(campo))
            if valor == "invalida":
                return {"data_coleta": None, "data_liberacao": None, "situacao": "confirmar", "motivos": ["data_invalida"], "ajustes": []}
            if valor is not None:
                lista.append(valor)
                if ajuste and ajuste not in ajustes:
                    ajustes.append(ajuste)
    liberacao = max(liberacoes) if liberacoes else None

    def saida(coleta, situacao, motivos):
        return {"data_coleta": coleta, "data_liberacao": liberacao, "situacao": situacao, "motivos": motivos, "ajustes": ajustes}

    if not coletas:
        return saida(None, "confirmar", ["sem_data_de_coleta"])
    if len(set(coletas)) > 1:
        return saida(coletas[0], "confirmar", ["data_diferente_entre_paginas"])
    coleta = coletas[0]
    if liberacao is None:
        ajustes.append("sem_data_de_liberacao_para_cruzar")
        return saida(coleta, "aceitar", [])
    dias = (datetime.date.fromisoformat(liberacao) - datetime.date.fromisoformat(coleta)).days
    if dias < 0:
        return saida(coleta, "confirmar", ["coleta_depois_da_liberacao"])
    if dias > PRAZO_MAXIMO_DIAS:
        return saida(coleta, "confirmar", ["coleta_longe_da_liberacao"])
    return saida(coleta, "aceitar", [])
