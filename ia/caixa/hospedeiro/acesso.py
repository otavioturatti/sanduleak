"""Código de acesso do serviço da caixa.

Só o módulo de ingestão conhece o código. Ele chega ao serviço por exatamente uma de
duas variáveis de ambiente, nunca pelas duas (a presença conta, mesmo vazia):

    CAIXA_CODIGO           o próprio código;
    CAIXA_CODIGO_ARQUIVO   o caminho de um arquivo fora do repositório com o código. Do
                           arquivo sai só a quebra de linha final ("\\n" ou "\\r\\n").

Formato: de 32 a 256 caracteres, todos em [A-Za-z0-9_.+/=-]. Fora disso, o serviço
não sobe.

Quem chama manda `Authorization: Bearer <código>`. A comparação é feita com
`hmac.compare_digest`, em tempo que não depende de onde os textos diferem. Um código
fora do formato nunca autoriza ninguém.

Nenhuma mensagem de erro leva o código nem pedaço dele, e nenhuma `CodigoInvalido`
traz encadeada a exceção de origem. Só biblioteca padrão.
"""

import hmac
import re
from typing import Mapping

VARIAVEL = "CAIXA_CODIGO"
VARIAVEL_ARQUIVO = "CAIXA_CODIGO_ARQUIVO"
TAMANHO_MINIMO = 32
TAMANHO_MAXIMO = 256
PREFIXO = "Bearer "

_FORMATO = re.compile(rb"[A-Za-z0-9_.+/=-]{%d,%d}" % (TAMANHO_MINIMO, TAMANHO_MAXIMO))
# Do arquivo, lê no máximo o código mais longo, a quebra "\r\n" e um byte a mais: o
# que passar disso já é recusado pelo tamanho, sem ler um arquivo grande inteiro.
_LEITURA_MAXIMA = TAMANHO_MAXIMO + 3


class CodigoInvalido(Exception):
    """O código de acesso falta, sobra ou está fora do formato. A mensagem nunca leva o código."""


def codigo_valido(codigo) -> bool:
    """`codigo` é bytes no formato do código de acesso?"""
    return isinstance(codigo, bytes) and _FORMATO.fullmatch(codigo) is not None


def _em_bytes(texto) -> bytes | None:
    if not isinstance(texto, str):
        return None
    try:
        return texto.encode("ascii")
    except UnicodeEncodeError:
        return None


def _ler_arquivo(caminho) -> bytes | None:
    """O conteúdo do arquivo, sem a quebra de linha final, ou None se não der para ler."""
    if not isinstance(caminho, str) or not caminho:
        return None
    try:
        with open(caminho, "rb") as arquivo:
            dados = arquivo.read(_LEITURA_MAXIMA)
    except (OSError, ValueError):
        return None
    if dados.endswith(b"\r\n"):
        return dados[:-2]
    if dados.endswith(b"\n"):
        return dados[:-1]
    return dados


def ler_codigo(ambiente: Mapping[str, str]) -> bytes:
    """Lê o código de acesso de `CAIXA_CODIGO` ou do arquivo em `CAIXA_CODIGO_ARQUIVO`.

    Levanta `CodigoInvalido` se nenhuma ou as duas existirem, se o arquivo não puder
    ser lido ou se o código estiver fora do formato.
    """
    tem_valor = VARIAVEL in ambiente
    tem_arquivo = VARIAVEL_ARQUIVO in ambiente
    if tem_valor == tem_arquivo:
        raise CodigoInvalido("defina exatamente uma de CAIXA_CODIGO e CAIXA_CODIGO_ARQUIVO")
    if tem_valor:
        bruto = _em_bytes(ambiente[VARIAVEL])
    else:
        bruto = _ler_arquivo(ambiente[VARIAVEL_ARQUIVO])
    # A recusa fica fora de qualquer bloco except: nada vem encadeado nela.
    if bruto is None or not codigo_valido(bruto):
        raise CodigoInvalido("código de acesso ausente ou fora do formato "
                             "(de 32 a 256 caracteres em [A-Za-z0-9_.+/=-])")
    return bruto


def autorizado(cabecalho: str | None, codigo: bytes) -> bool:
    """O cabeçalho `Authorization` é exatamente "Bearer " seguido do código?

    O esquema é "Bearer" com essa grafia e um espaço só. Texto fora de ASCII é falso.
    """
    if not isinstance(cabecalho, str) or not codigo_valido(codigo):
        return False
    if not cabecalho.startswith(PREFIXO):
        return False
    token = _em_bytes(cabecalho[len(PREFIXO):])
    if token is None:
        return False
    return hmac.compare_digest(token, codigo)
