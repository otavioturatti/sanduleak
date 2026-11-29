"""Código de acesso do serviço de leitura.

Só o módulo de ingestão conhece o código. Ele chega ao serviço por exatamente uma
de duas variáveis de ambiente, nunca pelas duas:

    LEITURA_CODIGO           o próprio código;
    LEITURA_CODIGO_ARQUIVO   o caminho de um arquivo com o código (fora do repositório
                             e do depósito, por exemplo em /dev/shm). Do arquivo sai só a
                             quebra de linha final ("\\n" ou "\\r\\n"), mais nada.

O formato é o mesmo da caixa (CAIXA_CODIGO): de 32 a 256 caracteres, todos em
[A-Za-z0-9_.+/=-]. Fora disso o serviço não sobe.

Quem chama manda `Authorization: Bearer <código>`. A comparação é feita com
`hmac.compare_digest`, em tempo que não depende de onde os textos diferem.

Nenhuma mensagem de erro leva o código nem pedaço dele, e nenhuma recusa traz
encadeada a exceção de origem.

Só biblioteca padrão.
"""
from __future__ import annotations

import hmac
import re
from typing import Mapping

from ia.leitura import ConfiguracaoInvalida

TAMANHO_MINIMO = 32
TAMANHO_MAXIMO = 256
ALFABETO = re.compile(r"[A-Za-z0-9_.+/=-]+")

VARIAVEL = "LEITURA_CODIGO"
VARIAVEL_ARQUIVO = "LEITURA_CODIGO_ARQUIVO"
PREFIXO = "Bearer "

_MOTIVO = "codigo_de_acesso"
# Do arquivo, lê no máximo o código mais longo, a quebra "\r\n" e um byte a mais: o que
# passar disso já é recusado pelo tamanho, sem ler um arquivo grande inteiro.
_LEITURA_MAXIMA = TAMANHO_MAXIMO + 3


def _valido(texto: object) -> bool:
    return (isinstance(texto, str) and TAMANHO_MINIMO <= len(texto) <= TAMANHO_MAXIMO
            and ALFABETO.fullmatch(texto) is not None)


def _ler_arquivo(caminho: str) -> str | None:
    """O texto do arquivo, sem a quebra de linha final, ou None se não der para ler."""
    try:
        with open(caminho, "rb") as arquivo:
            dados = arquivo.read(_LEITURA_MAXIMA)
    except (OSError, ValueError, TypeError):
        return None
    if dados.endswith(b"\r\n"):
        dados = dados[:-2]
    elif dados.endswith(b"\n"):
        dados = dados[:-1]
    # Byte fora de ASCII vira o caractere de substituição, que o alfabeto recusa.
    return dados.decode("ascii", errors="replace")


def carregar_codigo(env: Mapping[str, str]) -> bytes:
    """Lê o código de acesso do ambiente. Levanta `ConfiguracaoInvalida("codigo_de_acesso")`.

    Exatamente uma das duas variáveis tem de existir (a presença conta, mesmo vazia).
    """
    tem_codigo = VARIAVEL in env
    tem_arquivo = VARIAVEL_ARQUIVO in env
    texto = None
    if tem_codigo and not tem_arquivo:
        texto = env[VARIAVEL]
    elif tem_arquivo and not tem_codigo:
        texto = _ler_arquivo(env[VARIAVEL_ARQUIVO])
    # A recusa fica fora de qualquer bloco except: nada vem encadeado nela.
    if not _valido(texto):
        raise ConfiguracaoInvalida(_MOTIVO)
    return texto.encode("ascii")


def autorizado(cabecalho: str | None, codigo: bytes) -> bool:
    """O cabeçalho `Authorization` é exatamente "Bearer " seguido do código?

    O esquema é "Bearer" com essa grafia e um espaço só. Texto fora de ASCII é `False`.
    Código que não está no formato (vazio, curto, em texto) nunca autoriza ninguém.
    """
    if not isinstance(cabecalho, str) or not isinstance(codigo, bytes):
        return False
    if not TAMANHO_MINIMO <= len(codigo) <= TAMANHO_MAXIMO:
        return False
    if not cabecalho.startswith(PREFIXO):
        return False
    try:
        token = cabecalho[len(PREFIXO):].encode("ascii")
    except UnicodeEncodeError:
        return False
    return hmac.compare_digest(token, codigo)
