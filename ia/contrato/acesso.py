"""Código de acesso do módulo de ingestão (e do simulador): ler do ambiente e conferir o cabeçalho.

O código vem de INGESTAO_CODIGO ou do arquivo apontado por INGESTAO_CODIGO_ARQUIVO,
exatamente uma das duas, e nunca de arquivo do repositório. É o mesmo estilo da
caixa (CAIXA_CODIGO) e da leitura (LEITURA_CODIGO). Nenhuma mensagem repete o
código. Só biblioteca padrão.
"""
from __future__ import annotations

import hmac
from collections.abc import Mapping
from pathlib import Path

from ia.contrato.esquema import codigo_valido

VARIAVEL = "INGESTAO_CODIGO"
VARIAVEL_ARQUIVO = "INGESTAO_CODIGO_ARQUIVO"
PREFIXO = "Bearer "


class CodigoInvalido(Exception):
    """O código de acesso não foi definido do jeito certo ou está fora do formato."""


def ler_codigo(ambiente: Mapping[str, str]) -> str:
    """Devolve o código de acesso definido no ambiente, ou levanta CodigoInvalido."""
    pela_variavel = VARIAVEL in ambiente
    pelo_arquivo = VARIAVEL_ARQUIVO in ambiente
    if pela_variavel == pelo_arquivo:
        raise CodigoInvalido(f"defina exatamente uma das variáveis {VARIAVEL} ou {VARIAVEL_ARQUIVO}")
    if pela_variavel:
        codigo = ambiente[VARIAVEL]
        onde = f"em {VARIAVEL}"
    else:
        onde = f"no arquivo apontado por {VARIAVEL_ARQUIVO}"
        try:
            # utf-8-sig tira o BOM que o Set-Content -Encoding utf8 do PowerShell 5.1 grava.
            codigo = Path(ambiente[VARIAVEL_ARQUIVO]).read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            # Por exemplo o ">" do PowerShell 5.1, que grava UTF-16. A mensagem não repete o conteúdo.
            raise CodigoInvalido(f"o arquivo apontado por {VARIAVEL_ARQUIVO} não está em UTF-8; "
                                 "salve o código em UTF-8 (com ou sem BOM)") from None
        except (OSError, ValueError) as erro:  # ValueError cobre caminho com byte nulo
            raise CodigoInvalido(f"não foi possível ler o arquivo apontado por {VARIAVEL_ARQUIVO} "
                                 f"({type(erro).__name__})") from None
        if codigo.endswith("\n"):  # só a quebra de linha final; read_text já trocou \r\n por \n
            codigo = codigo[:-1]
    if not codigo_valido(codigo):
        raise CodigoInvalido(f"o código {onde} precisa ter de 32 a 256 caracteres em [A-Za-z0-9_.+/=-]")
    return codigo


def autorizado(cabecalho: str | None, codigo: str) -> bool:
    """Aceita só exatamente "Bearer " seguido do código.

    Compara o cabeçalho inteiro com hmac.compare_digest sobre bytes, numa chamada
    só, mesmo quando falta o cabeçalho ou o prefixo está errado.
    """
    recebido = cabecalho if isinstance(cabecalho, str) else ""
    esperado = PREFIXO + codigo
    igual = hmac.compare_digest(recebido.encode("utf-8", "surrogatepass"), esperado.encode("utf-8", "surrogatepass"))
    return bool(igual) and codigo_valido(codigo)
