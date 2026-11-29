"""Linha de registro do serviço de leitura, sem conteúdo.

Os registros levam só o identificador do pedido, tamanhos, tempos, contagens e
motivos. Nunca o nome do paciente, o exame, o valor, o texto que o modelo
devolveu nem nada do documento.

Para isso, `linha` trabalha por lista branca: cada chave permitida tem um tipo e,
quando é texto, um vocabulário fixo. Chave fora da lista some. Valor fora do tipo
ou do vocabulário some. Assim, um engano de quem monta o evento (passar o
cabeçalho lido no lugar de uma contagem, ou o texto do modelo no lugar do motivo
da falha) não leva conteúdo para o registro.

`emitir` escreve uma linha JSON por chamada em `sys.stderr`, sob uma trava, para
que chamadas simultâneas não misturem linhas. Nada vai para disco: o destino do
`stderr` é decisão de quem roda o contêiner. Uma falha ao escrever o registro não
derruba o serviço.

Só biblioteca padrão.
"""
from __future__ import annotations

import json
import math
import re
import sys
import threading
from typing import Any, Callable, Mapping

from ia.comum.pontos import MOTIVOS as MOTIVOS_FORMATO

# Motivos das conferências de uma página (poc/testes/conferir_leitura.py, regras v1 e v2).
_MOTIVOS_PAGINA = frozenset({
    "vazio", "titulo_de_secao", "titulo_de_secao_com_valor", "valor_sem_nome", "exame_sem_valor",
    "valor_nao_numerico", "nome_nao_reconhecido", "nome_ambiguo", "unidade_incompativel",
    "fora_da_faixa_plausivel", "linha_de_resultado_juntada", "pagina_suspeita",
})
# Motivos das datas (conferir_documento de conferir_leitura.py e conferir_datas.py).
_MOTIVOS_DATAS = frozenset({
    "data_invalida", "sem_data_de_coleta", "data_diferente_entre_paginas",
    "coleta_depois_da_liberacao", "coleta_longe_da_liberacao",
})
# Os dois motivos novos do pos_modelo.py e o da entrada que não é objeto.
_MOTIVOS_NOVOS = frozenset({"valor_com_sinal", "sem_unidade_para_converter", "entrada_nao_e_objeto"})

MOTIVOS_CONHECIDOS: frozenset[str] = _MOTIVOS_PAGINA | _MOTIVOS_DATAS | _MOTIVOS_NOVOS
OUTRO = "outro"

ROTAS = frozenset({"/ler-pagina", "/conferir-documento", "/catalogo", "/versao", "/saude"})
OUTRA_ROTA = "outra"

# Os códigos de erro das respostas do serviço (tarefa 7): os nove do contrato; os do 404 e do
# 405; e os que a revisão da tarefa 7 fechou: pedido que nem é HTTP válido (400, 431, 505),
# prazo de leitura esgotado (408), o 500 de último recurso e a falta de memória (503).
ERROS = frozenset({
    "nao_autorizado", "tipo_de_conteudo", "sem_tamanho", "corpo_grande_demais", "fila_cheia",
    "formato_invalido", "modelo_fora_do_ar", "json_invalido", "cabecalho_invalido",
    "rota_desconhecida", "metodo_nao_permitido",
    "pedido_invalido", "prazo_esgotado", "erro_interno", "sem_memoria",
})
ESTADOS = frozenset({"pronta", "falhou"})
# Por que a página saiu "falhou". As do modelo (tempo_esgotado, resposta_interrompida e
# http_NNN) vêm de FalhaDoModelo; "preparo" é exceção antes do modelo e
# "profundidade_excedida" é o teto de aninhamento de pos_modelo.
FALHAS = frozenset({"resposta_nao_json", "sem_itens", "tempo_esgotado", "resposta_interrompida", "pos_modelo",
                    "preparo", "profundidade_excedida"})
ENDIREITAR = frozenset({"endireitou", "sem_confianca", "erro"})

_PEDIDO = re.compile(r"[0-9a-fA-F]{32}")
# As falhas http_NNN do modelo.py: família fechada, de http_100 a http_599, mais http_3xx.
_FALHA_HTTP = re.compile(r"http_(?:[1-5][0-9]{2}|3xx)")
# Teto dos inteiros: nenhum tamanho, contagem ou tempo chega perto, e um inteiro gigante
# levantaria ValueError ao virar texto no Python 3.11 em diante.
_INTEIRO_MAXIMO = 2 ** 63 - 1

# "conexoes_recusadas" é a contagem da linha agregada das conexões recusadas no teto de conexões.
INTEIROS = ("bytes", "largura", "altura", "pagina", "total_paginas", "dpi", "itens", "aceitar", "confirmar",
            "descartados", "imagem_largura", "imagem_altura", "imagem_bytes", "tokens_entrada", "tokens_saida",
            "paginas", "conexoes_recusadas")
NUMEROS = ("total_s", "preparo_s", "espera_s", "modelo_s", "primeiro_token_s", "conferencia_s")

_FORA = object()  # marca de valor recusado


# Nos vocabulários, só `str` mesmo: uma subclasse poderia se dizer igual a uma palavra do
# vocabulário e levar outro texto para o JSON.
def _no_vocabulario(vocabulario: frozenset) -> Callable[[Any], Any]:
    def filtro(valor: Any) -> Any:
        return valor if type(valor) is str and valor in vocabulario else _FORA
    return filtro


def _pedido(valor: Any) -> Any:
    return valor if type(valor) is str and _PEDIDO.fullmatch(valor) else _FORA


def _rota(valor: Any) -> Any:
    if not isinstance(valor, str):
        return _FORA
    return valor if type(valor) is str and valor in ROTAS else OUTRA_ROTA


def _status(valor: Any) -> Any:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and 100 <= valor <= 599 else _FORA


def _falha(valor: Any) -> Any:
    if type(valor) is str and (valor in FALHAS or _FALHA_HTTP.fullmatch(valor)):
        return valor
    return _FORA


def _inteiro(valor: Any) -> Any:
    if isinstance(valor, int) and not isinstance(valor, bool) and 0 <= valor <= _INTEIRO_MAXIMO:
        return valor
    return _FORA


def _numero(valor: Any) -> Any:
    if isinstance(valor, bool):
        return _FORA
    if isinstance(valor, int):
        return _inteiro(valor)
    if isinstance(valor, float) and math.isfinite(valor) and valor >= 0:
        return valor
    return _FORA


def _booleano(valor: Any) -> Any:
    return valor if isinstance(valor, bool) else _FORA


def _motivos(valor: Any) -> Any:
    """Dicionário de motivo para contagem. Motivo desconhecido (ou que não é texto) soma em "outro"."""
    if not isinstance(valor, Mapping):
        return _FORA
    contagem: dict = {}
    for motivo, quantidade in valor.items():
        quantidade = _inteiro(quantidade)
        if quantidade is _FORA:
            continue
        nome = motivo if type(motivo) is str and motivo in MOTIVOS_CONHECIDOS else OUTRO
        contagem[nome] = contagem.get(nome, 0) + quantidade
    return contagem


# A lista branca, na ordem em que as chaves saem na linha.
_FILTROS: dict = {
    "pedido": _pedido,
    "rota": _rota,
    "status": _status,
    "erro": _no_vocabulario(ERROS),
    "motivo_formato": _no_vocabulario(MOTIVOS_FORMATO),
    "estado": _no_vocabulario(ESTADOS),
    "falha": _falha,
    "endireitar": _no_vocabulario(ENDIREITAR),
    "endireitada": _booleano,
    **{chave: _inteiro for chave in INTEIROS},
    **{chave: _numero for chave in NUMEROS},
    "motivos": _motivos,
}


def linha(evento: dict) -> str:
    """A linha JSON do evento, só com o que passa pela lista branca. Nunca levanta exceção."""
    saida = {}
    if isinstance(evento, Mapping):
        for chave, filtro in _FILTROS.items():
            try:
                if chave not in evento:
                    continue
                valor = filtro(evento[chave])
            except Exception:  # evento de forma estranha: a chave some, a linha sai
                continue
            if valor is not _FORA:
                saida[chave] = valor
    # Todo texto que sobra é de vocabulário fixo; ensure_ascii garante uma linha só, em ASCII.
    return json.dumps(saida, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


_TRAVA = threading.Lock()


def emitir(evento: dict) -> None:
    """Escreve a linha do evento em `sys.stderr`, uma por chamada, sob a trava."""
    texto = linha(evento) + "\n"
    with _TRAVA:
        fluxo = sys.stderr
        if fluxo is None:
            return
        try:
            fluxo.write(texto)
            fluxo.flush()
        except (OSError, ValueError):
            pass
