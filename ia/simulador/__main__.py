"""Linha de comando do simulador: python -m ia.simulador [opções].

Sobe o simulador do módulo de ingestão no computador de quem desenvolve a aplicação,
sem placa e sem nuvem, só com dado fictício. O código de acesso vem de INGESTAO_CODIGO
ou do arquivo apontado por INGESTAO_CODIGO_ARQUIVO (exatamente uma das duas).

Nenhuma opção desliga a trava de fictícios (9.9). Toda falha de configuração termina
com saída 2 e uma mensagem que diz o que fazer, sem repetir o conteúdo de arquivo
nem o código.

Só biblioteca padrão: roda no computador do Kristen (Windows, macOS ou Linux).
"""
from __future__ import annotations

import argparse
import ipaddress
import math
import os
import sys
from pathlib import Path

from ia.comum.ficticios import CAMINHO as CAMINHO_DA_LISTA
from ia.contrato.acesso import CodigoInvalido, ler_codigo
from ia.contrato.esquema import COTA_DE_ENVIOS_POR_DIA, COTA_DE_PAGINAS_POR_DIA
from ia.simulador.material import AcervoInvalido, carregar_acervo
from ia.simulador.servidor import criar_servidor
from ia.simulador.simulacao import ListaDeFicticiosIlegivel, Simulacao

PORTA_PADRAO = 8120  # a caixa usa 8090, a leitura 8100, o vLLM 8000
ENDERECO_PADRAO = "127.0.0.1"
ACERVO_PADRAO = Path(__file__).resolve().parent / "acervo"

_COMO_DEFINIR_O_CODIGO = (
    "Como definir: gere um código com\n"
    "    python -c \"import secrets; print(secrets.token_hex(32))\"\n"
    "e, no mesmo terminal em que vai subir o simulador, defina a variável:\n"
    "    PowerShell:      $env:INGESTAO_CODIGO = \"<código>\"\n"
    "    Prompt (cmd):    set INGESTAO_CODIGO=<código>\n"
    "    macOS e Linux:   export INGESTAO_CODIGO=<código>\n"
    "Ou grave o código num arquivo em UTF-8 e aponte INGESTAO_CODIGO_ARQUIVO para ele (nunca as duas).\n"
    "A aplicação manda o mesmo código em todo pedido, no cabeçalho Authorization: Bearer <código>."
)


def _porta(texto: str) -> int:
    try:
        valor = int(texto)
    except ValueError:
        valor = -1
    if not 0 <= valor <= 65535:
        raise argparse.ArgumentTypeError("precisa ser inteiro de 0 a 65535")
    return valor


def _velocidade(texto: str) -> float:
    try:
        valor = float(texto)
    except ValueError:
        valor = math.nan
    if not math.isfinite(valor) or valor <= 0:
        raise argparse.ArgumentTypeError("precisa ser número maior que zero")
    return valor


def _cota(texto: str) -> int:
    try:
        valor = int(texto)
    except ValueError:
        valor = -1
    if valor < 0:
        raise argparse.ArgumentTypeError("precisa ser inteiro maior ou igual a zero")
    return valor


def _analisador() -> argparse.ArgumentParser:
    analisador = argparse.ArgumentParser(
        prog="python -m ia.simulador", add_help=False, allow_abbrev=False,
        description="Simulador do módulo de ingestão, só com dado fictício. O código de acesso vem da "
                    "variável INGESTAO_CODIGO ou do arquivo apontado por INGESTAO_CODIGO_ARQUIVO "
                    "(exatamente uma das duas). Para parar, Ctrl+C.")
    analisador.add_argument("-h", "--help", action="help", help="mostra esta ajuda e sai")
    analisador.add_argument("--porta", type=_porta, default=PORTA_PADRAO,
                            help="porta em que o simulador escuta; 0 sorteia uma livre (padrão: %(default)s)")
    analisador.add_argument("--endereco", default=ENDERECO_PADRAO,
                            help="endereço em que escuta (padrão: %(default)s, só este computador)")
    analisador.add_argument("--acervo", type=Path, default=ACERVO_PADRAO,
                            help="pasta do acervo gerado pelo montar_dados (padrão: a pasta acervo ao lado do simulador)")
    analisador.add_argument("--velocidade", type=_velocidade, default=1.0,
                            help="divide todos os tempos; 10 deixa tudo dez vezes mais rápido (padrão: %(default)s)")
    analisador.add_argument("--cota-envios", type=_cota, default=COTA_DE_ENVIOS_POR_DIA,
                            help="envios por conta e por dia (padrão: %(default)s)")
    analisador.add_argument("--cota-paginas", type=_cota, default=COTA_DE_PAGINAS_POR_DIA,
                            help="páginas por conta e por dia (padrão: %(default)s)")
    return analisador


def _erro(texto: str) -> None:
    print(f"Erro: {texto}", file=sys.stderr, flush=True)


def _laudos(n: int) -> str:
    return "1 laudo" if n == 1 else f"{n} laudos"


def _so_este_computador(endereco: str) -> bool:
    """Se o endereço em que o servidor escuta é de loopback (127.0.0.0/8), alcançável só deste computador."""
    try:
        return ipaddress.ip_address(endereco).is_loopback
    except ValueError:
        return False


def principal(argv: list[str] | None = None) -> int:
    """Sobe o simulador e atende até Ctrl+C (saída 0). Configuração errada: mensagem e saída 2."""
    # Terminal do Windows sem modo UTF-8 (cp1252, cp850): caractere que não cabe vira "?", sem derrubar nada.
    for fluxo in (sys.stdout, sys.stderr):
        reconfigurar = getattr(fluxo, "reconfigure", None)
        if reconfigurar is not None:
            try:
                reconfigurar(errors="replace")
            except (OSError, ValueError):
                pass

    try:
        opcoes = _analisador().parse_args(argv)
    except SystemExit as saida:  # ajuda (0) ou opção errada (2, com a mensagem do argparse)
        return saida.code if isinstance(saida.code, int) else 0 if saida.code is None else 2

    try:
        codigo = ler_codigo(os.environ)
    except CodigoInvalido as erro:  # a mensagem nunca repete o código nem o conteúdo do arquivo
        _erro(f"{erro}.\n{_COMO_DEFINIR_O_CODIGO}")
        return 2

    pasta = opcoes.acervo
    try:
        acervo = carregar_acervo(pasta)
    except AcervoInvalido as erro:  # a mensagem diz o arquivo e o trecho, nunca o valor lido
        _erro(f"o acervo em {pasta} não pode ser usado: {erro}.\n"
              "Confira a pasta indicada em --acervo ou gere o acervo de novo com o montar_dados "
              "(ou peça ao time o pacote do acervo).")
        return 2
    except OSError as erro:
        _erro(f"não foi possível ler o acervo em {pasta} ({type(erro).__name__}).\n"
              "Confira a pasta indicada em --acervo e a permissão de leitura, ou gere o acervo de novo com o montar_dados.")
        return 2

    try:
        simulacao = Simulacao(acervo, velocidade=opcoes.velocidade, cota_envios=opcoes.cota_envios,
                              cota_paginas=opcoes.cota_paginas)
    except ListaDeFicticiosIlegivel as erro:  # só o tipo da falha: o conteúdo da lista não aparece
        causa = type(erro.__cause__).__name__ if erro.__cause__ is not None else type(erro).__name__
        _erro(f"a lista de fictícios ({CAMINHO_DA_LISTA}) não pôde ser lida ({causa}), e sem ela o simulador "
              "não confere os envios.\n"
              "Ela vem junto com o código do projeto: restaure o arquivo (por exemplo, baixe o código de novo) "
              "e suba outra vez.")
        return 2

    try:
        servidor = criar_servidor(opcoes.endereco, opcoes.porta, codigo, simulacao)
    except OSError as erro:  # porta ocupada, porta reservada pelo Windows ou endereço que não é deste computador
        _erro(f"não foi possível escutar em {opcoes.endereco}:{opcoes.porta} ({type(erro).__name__}).\n"
              "Se a porta já está em uso por outro programa, escolha outra com --porta (0 sorteia uma livre); "
              f"se o endereço não é deste computador, use o padrão {ENDERECO_PADRAO}.")
        return 2

    try:
        endereco, porta = servidor.server_address[:2]
        print(f"Simulador do módulo de ingestão (dado fictício) em http://{endereco}:{porta}, "
              f"{_laudos(len(acervo.laudos))} no acervo", flush=True)
        if not _so_este_computador(endereco):  # decide pelo endereço em que de fato escuta
            print(f"Aviso: escutando em {endereco}, que é alcançável fora deste computador: quem estiver na rede "
                  f"e tiver o código pode usar o simulador. Para só este computador, use o padrão {ENDERECO_PADRAO}.",
                  flush=True)
        incompletos = len(acervo.incompletos)
        if incompletos:
            verbo = "está incompleto e não será servido" if incompletos == 1 else "estão incompletos e não serão servidos"
            print(f"Aviso: {_laudos(incompletos)} do índice {verbo}; gere o acervo de novo com o montar_dados "
                  "para ter todos.", flush=True)
        print("Para parar, Ctrl+C.", flush=True)
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("Simulador parado.", flush=True)
    finally:
        servidor.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(principal())
