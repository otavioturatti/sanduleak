"""Esquema fechado das respostas da leitura, conferido antes de qualquer coisa ser guardada.

O JSON que volta de POST /ler-pagina e de POST /conferir-documento passa aqui campo por
campo. Campo a mais, campo faltando, tipo errado ou valor fora da lista recusa a resposta
inteira com ForaDoEsquema, na primeira regra que falhar. Quem chama trata a página como
falhou e não guarda nada.

As invariantes dos itens protegem a regra de nada seguir sem conferência: item "aceitar"
só com exame, valor e valor na unidade padrão, e sem motivo; item "confirmar" sempre com
motivo e nunca com valor na unidade padrão.

Regra geral: tudo o que ia/contrato/esquema.py recusa na consulta é recusado aqui, antes de
guardar; senão uma página guardada quebraria a consulta para sempre. A exceção é a forma do
"impresso", que aqui é a entrada crua e que a consulta monta no formato do contrato.

O formato é o que o plano da leitura devolve (tarefas 3 e 7): "impresso" de cada item e de
cada descartado é a entrada crua que o modelo devolveu, e o cabeçalho de cada página vem
como o modelo leu, sem converter tipo. Por isso o cabeçalho aceita o que /conferir-documento
aceita: texto de até 500 caracteres, número, booleano ou nulo.

Nenhum texto, nem dentro do "impresso", pode ter caractere substituto solto; ajustes e motivos
têm até 64 entradas; a ordem tem teto.

O campo da recusa é só o caminho, como "itens[2].situacao", nunca o valor recebido nem uma
chave desconhecida (que pode trazer texto lido). Só biblioteca padrão e ia.contrato.esquema.
"""
from __future__ import annotations

import datetime
import json
import math
import re

from ia.contrato.esquema import MOTIVOS_DATA, MOTIVOS_ITEM
from ia.modulo.limites import LIMITES, Limites

CHAVES_DA_PAGINA = ("estado", "cabecalho", "endireitada", "itens", "descartados", "tempos", "versoes")
CHAVES_DO_ITEM = ("ordem", "impresso", "exame_id", "valor", "unidade", "valor_padrao", "unidade_padrao",
                  "situacao", "motivos", "ajustes")
CHAVES_DE_TEMPOS = ("total_s", "preparo_s", "espera_s", "modelo_s", "primeiro_token_s", "conferencia_s",
                    "tokens_entrada", "tokens_saida", "raciocinio_caracteres", "imagem_largura", "imagem_altura",
                    "imagem_bytes")
CHAVES_DE_VERSOES = ("leitura", "modelo", "servidor_do_modelo", "pedido", "regras", "catalogo", "endireitar")

CAMPOS_DO_CABECALHO = ("laboratorio", "paciente", "data_coleta", "data_liberacao")
CHAVES_DO_DESCARTADO = ("ordem", "impresso", "motivos")
CHAVES_DO_DOCUMENTO = ("laboratorio", "paciente", "data_coleta", "data_liberacao")
CHAVES_DA_DATA = ("valor", "situacao", "motivos", "ajustes")

ESTADOS = ("pronta", "falhou")
SITUACOES = ("aceitar", "confirmar")
# O plano pede as quatro primeiras; "modelo" também, porque o contrato exige versoes.modelo
# não vazio em lendo e pronto, e a leitura sempre manda o nome do modelo.
VERSOES_OBRIGATORIAS = ("leitura", "modelo", "pedido", "regras", "catalogo")
# Com estes motivos não há data: a conferência devolve o valor nulo, e o contrato recusa valor preenchido.
MOTIVOS_DE_DATA_SEM_VALOR = ("sem_data_de_coleta", "data_invalida")

TEXTO_MAX = 500
CURTO_MAX = 64
LISTA_MAX = 64  # entradas em ajustes e motivos
RAIZ = "(raiz)"

# Sempre com fullmatch: com "$", uma quebra de linha no fim passaria.
_EXAME_ID = re.compile(r"[a-z0-9_]{1,64}")
_PALAVRA = re.compile(r"[a-z_]{1,64}")
# Data AAAA-MM-DD. O formato vem antes de date.fromisoformat porque, do Python 3.11 em
# diante, ela aceita também "2026-W11-6" e "20260314".
_DATA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class ForaDoEsquema(ValueError):
    """Resposta da leitura fora do esquema. `campo` é o caminho da primeira regra que falhou, sem valor."""

    def __init__(self, campo: str):
        self.campo = campo
        super().__init__(f"fora do esquema: {campo}")


# Tipos. Em Python, True é int: booleano nunca passa por número nem por inteiro.

def _e_inteiro(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _e_numero(v: object) -> bool:
    """Número finito de verdade: nem booleano, nem texto, nem NaN, nem infinito, nem inteiro fora do float."""
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        try:
            return math.isfinite(float(v))
        except OverflowError:
            return False
    return isinstance(v, float) and math.isfinite(v)


def _sem_substituto(texto: str) -> bool:
    """Texto sem caractere substituto solto (U+D800 a U+DFFF), que json.loads produz de um escape
    e que não vira UTF-8. É o mesmo texto que a leitura já transforma em página falhou."""
    try:
        texto.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _e_texto(v: object, maximo: int, *, nao_vazio: bool = False) -> bool:
    return isinstance(v, str) and len(v) <= maximo and (bool(v) or not nao_vazio) and _sem_substituto(v)


def _casa(formato: re.Pattern, v: object) -> bool:
    return isinstance(v, str) and formato.fullmatch(v) is not None


def _e_data(v: object) -> bool:
    """Texto AAAA-MM-DD que é uma data que existe."""
    if not _casa(_DATA, v):
        return False
    try:
        datetime.date.fromisoformat(v)
    except ValueError:
        return False
    return True


def _chaves_exatas(obj: object, chaves: tuple[str, ...]) -> bool:
    return isinstance(obj, dict) and len(obj) == len(chaves) and all(c in obj for c in chaves)


def _tamanho_json(valor: object, maximo: int) -> int | None:
    """Bytes do valor em JSON compacto e UTF-8, ou None se não for JSON de verdade.

    JSON de verdade: dicionário com chaves de texto, lista, texto, número finito, booleano
    ou nulo, e nenhum texto (valor ou chave) com substituto solto. A varredura é por pilha,
    sem recursão, e para em mais de `maximo` valores: cada valor ocupa pelo menos um byte,
    então já passaria do limite (e um ciclo nunca acaba).
    """
    pilha, vistos = [valor], 0
    while pilha:
        v = pilha.pop()
        vistos += 1
        if vistos > maximo:
            return maximo + 1
        if v is None or isinstance(v, bool):
            continue
        if isinstance(v, str):
            if not _sem_substituto(v):
                return None
        elif isinstance(v, (int, float)):
            if not _e_numero(v):
                return None
        elif isinstance(v, dict):
            if not all(isinstance(k, str) and _sem_substituto(k) for k in v):
                return None
            pilha.extend(v.values())
        elif isinstance(v, list):
            pilha.extend(v)
        else:
            return None
    try:
        texto = json.dumps(valor, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError, RecursionError):
        return None
    return len(texto.encode("utf-8"))


def _impresso_cabe(valor: object, lim: Limites) -> bool:
    tamanho = _tamanho_json(valor, lim.impresso_max_bytes)
    return tamanho is not None and tamanho <= lim.impresso_max_bytes


def _lista_de_palavras(v: object) -> bool:
    """Lista de até LISTA_MAX textos [a-z_]{1,64}: ajustes e motivos de descarte, vocabulário da leitura."""
    return isinstance(v, list) and len(v) <= LISTA_MAX and all(_casa(_PALAVRA, p) for p in v)


def _motivos_validos(v: object, permitidos: tuple[str, ...]) -> bool:
    """Lista de até LISTA_MAX entradas, sem repetição, toda dentro de `permitidos`."""
    if not isinstance(v, list) or len(v) > LISTA_MAX:
        return False
    vistos: list[str] = []
    for motivo in v:
        if not isinstance(motivo, str) or motivo not in permitidos or motivo in vistos:
            return False
        vistos.append(motivo)
    return True


def _valor_do_cabecalho(v: object) -> bool:
    """O que /conferir-documento da leitura aceita: texto de até 500 caracteres, número, booleano ou nulo."""
    return v is None or isinstance(v, bool) or _e_numero(v) or _e_texto(v, TEXTO_MAX)


def _ordem(v: object, lim: Limites) -> bool:
    """Inteiro de 1 até o maior total de entradas que itens e descartados permitem juntos.

    A ordem é a posição da entrada na lista do modelo, e cada uma das duas listas tem até
    itens_max entradas; então nenhuma ordem legítima passa de duas vezes itens_max.
    """
    return _e_inteiro(v) and 1 <= v <= 2 * lim.itens_max


# Página lida.

def _validar_cabecalho(cabecalho: object) -> None:
    if not _chaves_exatas(cabecalho, CAMPOS_DO_CABECALHO):
        raise ForaDoEsquema("cabecalho")
    for chave in CAMPOS_DO_CABECALHO:
        if not _valor_do_cabecalho(cabecalho[chave]):
            raise ForaDoEsquema(f"cabecalho.{chave}")


def _validar_item(item: object, base: str, lim: Limites) -> None:
    if not _chaves_exatas(item, CHAVES_DO_ITEM):
        raise ForaDoEsquema(base)
    if not _ordem(item["ordem"], lim):
        raise ForaDoEsquema(f"{base}.ordem")
    if not isinstance(item["impresso"], (dict, list)) or not _impresso_cabe(item["impresso"], lim):
        raise ForaDoEsquema(f"{base}.impresso")
    # exame_id não vazio pelo próprio padrão; unidade_padrao não vazia: o contrato recusa as duas vazias.
    if item["exame_id"] is not None and not _casa(_EXAME_ID, item["exame_id"]):
        raise ForaDoEsquema(f"{base}.exame_id")
    for chave in ("valor", "unidade", "valor_padrao", "unidade_padrao"):
        v = item[chave]
        if chave.startswith("valor"):
            certo = _e_numero(v)
        else:
            certo = _e_texto(v, CURTO_MAX, nao_vazio=chave == "unidade_padrao")
        if v is not None and not certo:
            raise ForaDoEsquema(f"{base}.{chave}")
    situacao = item["situacao"]
    if not isinstance(situacao, str) or situacao not in SITUACOES:
        raise ForaDoEsquema(f"{base}.situacao")
    if not _motivos_validos(item["motivos"], MOTIVOS_ITEM):
        raise ForaDoEsquema(f"{base}.motivos")
    if not _lista_de_palavras(item["ajustes"]):
        raise ForaDoEsquema(f"{base}.ajustes")

    # Invariantes: nada segue sem conferência.
    if situacao == "aceitar":
        if item["motivos"]:
            raise ForaDoEsquema(f"{base}.motivos")
        for chave in ("exame_id", "valor", "valor_padrao", "unidade_padrao"):
            if item[chave] is None:
                raise ForaDoEsquema(f"{base}.{chave}")
    else:
        if not item["motivos"]:
            raise ForaDoEsquema(f"{base}.motivos")
        for chave in ("valor_padrao", "unidade_padrao"):
            if item[chave] is not None:
                raise ForaDoEsquema(f"{base}.{chave}")


def _validar_descartado(descartado: object, base: str, lim: Limites) -> None:
    if not _chaves_exatas(descartado, CHAVES_DO_DESCARTADO):
        raise ForaDoEsquema(base)
    if not _ordem(descartado["ordem"], lim):
        raise ForaDoEsquema(f"{base}.ordem")
    if not _impresso_cabe(descartado["impresso"], lim):
        raise ForaDoEsquema(f"{base}.impresso")
    if not _lista_de_palavras(descartado["motivos"]):
        raise ForaDoEsquema(f"{base}.motivos")


def _validar_tempos(tempos: object) -> None:
    if not isinstance(tempos, dict) or not all(isinstance(c, str) and c in CHAVES_DE_TEMPOS for c in tempos):
        raise ForaDoEsquema("tempos")
    for chave in CHAVES_DE_TEMPOS:
        if chave in tempos:
            v = tempos[chave]
            if v is not None and not (_e_numero(v) and v >= 0):
                raise ForaDoEsquema(f"tempos.{chave}")


def _validar_versoes(versoes: object) -> None:
    if not _chaves_exatas(versoes, CHAVES_DE_VERSOES):
        raise ForaDoEsquema("versoes")
    for chave in CHAVES_DE_VERSOES:
        v = versoes[chave]
        if v is None:
            if chave in VERSOES_OBRIGATORIAS:
                raise ForaDoEsquema(f"versoes.{chave}")
        elif not _e_texto(v, CURTO_MAX, nao_vazio=True):
            raise ForaDoEsquema(f"versoes.{chave}")


def validar_pagina_lida(obj: object, lim: Limites = LIMITES) -> dict:
    """Confere a resposta 200 de POST /ler-pagina. Devolve o próprio objeto, sem mexer, ou levanta ForaDoEsquema."""
    if not _chaves_exatas(obj, CHAVES_DA_PAGINA):
        raise ForaDoEsquema(RAIZ)
    estado = obj["estado"]
    if not isinstance(estado, str) or estado not in ESTADOS:
        raise ForaDoEsquema("estado")
    if not isinstance(obj["endireitada"], bool):
        raise ForaDoEsquema("endireitada")
    _validar_cabecalho(obj["cabecalho"])

    itens = obj["itens"]
    if not isinstance(itens, list) or len(itens) > lim.itens_max or (estado == "falhou" and itens):
        raise ForaDoEsquema("itens")
    ordens: set[int] = set()
    anterior = 0
    for indice, item in enumerate(itens):
        base = f"itens[{indice}]"
        _validar_item(item, base, lim)
        if item["ordem"] <= anterior:
            raise ForaDoEsquema(f"{base}.ordem")
        anterior = item["ordem"]
        ordens.add(item["ordem"])

    descartados = obj["descartados"]
    if not isinstance(descartados, list) or len(descartados) > lim.itens_max or (estado == "falhou" and descartados):
        raise ForaDoEsquema("descartados")
    for indice, descartado in enumerate(descartados):
        base = f"descartados[{indice}]"
        _validar_descartado(descartado, base, lim)
        if descartado["ordem"] in ordens:
            raise ForaDoEsquema(f"{base}.ordem")
        ordens.add(descartado["ordem"])

    _validar_tempos(obj["tempos"])
    _validar_versoes(obj["versoes"])
    return obj


# Documento conferido.

def _validar_data_coleta(data: object) -> None:
    if not _chaves_exatas(data, CHAVES_DA_DATA):
        raise ForaDoEsquema("data_coleta")
    if data["valor"] is not None and not _e_data(data["valor"]):
        raise ForaDoEsquema("data_coleta.valor")
    situacao = data["situacao"]
    if not isinstance(situacao, str) or situacao not in SITUACOES:
        raise ForaDoEsquema("data_coleta.situacao")
    if not _motivos_validos(data["motivos"], MOTIVOS_DATA):
        raise ForaDoEsquema("data_coleta.motivos")
    if not _lista_de_palavras(data["ajustes"]):
        raise ForaDoEsquema("data_coleta.ajustes")
    # Sem data de coleta ou data inválida: não há data, e o valor é nulo (como no contrato).
    if data["valor"] is not None and any(m in MOTIVOS_DE_DATA_SEM_VALOR for m in data["motivos"]):
        raise ForaDoEsquema("data_coleta.valor")
    # Nunca uma data aceita sem conferência: aceitar só com data e sem motivo; confirmar sempre com motivo.
    if situacao == "aceitar":
        if data["motivos"]:
            raise ForaDoEsquema("data_coleta.motivos")
        if data["valor"] is None:
            raise ForaDoEsquema("data_coleta.valor")
    elif not data["motivos"]:
        raise ForaDoEsquema("data_coleta.motivos")


def validar_documento_conferido(obj: object) -> dict:
    """Confere a resposta 200 de POST /conferir-documento. Devolve o próprio objeto ou levanta ForaDoEsquema."""
    if not _chaves_exatas(obj, CHAVES_DO_DOCUMENTO):
        raise ForaDoEsquema(RAIZ)
    for chave in ("laboratorio", "paciente"):
        if obj[chave] is not None and not _e_texto(obj[chave], TEXTO_MAX):
            raise ForaDoEsquema(chave)
    _validar_data_coleta(obj["data_coleta"])
    if obj["data_liberacao"] is not None and not _e_data(obj["data_liberacao"]):
        raise ForaDoEsquema("data_liberacao")
    return obj
