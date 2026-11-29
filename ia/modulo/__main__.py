"""Partida do módulo de ingestão: `python -m ia.modulo` (o serviço) e `python -m ia.modulo --verificar`.

O serviço: lê a configuração do ambiente (configuracao.Configuracao.do_ambiente), abre a guarda e confere
a chave mestra, cria os clientes da caixa e da leitura e o comandante, retoma o que ficou pendente antes de
a porta abrir, abre a porta, sobe o despachante e atende até receber SIGTERM ou SIGINT. A retomada pode
perguntar o catálogo à leitura (R27); com a leitura desligada, a pergunta falha rápido e a partida segue.

Qualquer recusa na partida sai numa linha `PARTIDA RECUSADA: <motivo>` na saída padrão, com código 2. O motivo
é só um nome de vocabulário fechado (o da configuração, o da chave, ou a etapa que falhou), nunca um segredo,
um caminho ou a mensagem de uma exceção. A saída de erros fica só com as linhas JSON do registro.

`--verificar`, sem rede, sem variáveis de ambiente e sem gravar nada (a imagem roda com o disco só de
leitura): cifra e decifra em memória com a mesma biblioteca da guarda (e confere que um byte trocado não
decifra), monta o PNG e o PDF de um quadro de 2 x 2 pontos e imprime um JSON com `modulo`, `python` e
`cryptography`. Código 0 se tudo deu certo; 1 e `VERIFICACAO FALHOU: <etapa>` se não.

Só biblioteca padrão e o próprio ia.modulo (a cifra vem de ia.modulo.guarda, o único arquivo que importa
a cryptography).
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import platform
import re
import secrets
import signal
import sys
from collections.abc import Mapping
from http.server import ThreadingHTTPServer

from ia.comum.pontos import Cabecalho
from ia.modulo import VERSAO, ConfiguracaoInvalida, guarda, registro
from ia.modulo.clientes import ClienteCaixa, ClienteLeitura
from ia.modulo.comandante import Comandante
from ia.modulo.configuracao import Configuracao
from ia.modulo.copia_limpa import montar_pdf
from ia.modulo.guarda import ChaveNaoConfere, Guarda
from ia.modulo.imagens import ASSINATURA, pontos_para_png
from ia.modulo.limites import LIMITES
from ia.modulo.servico import criar_servidor

_NOME = re.compile(r"[a-z_]{1,64}")
# A saúde da caixa e da leitura é perguntada no máximo a cada 5 s (plano, Tarefa 10). O padrão de
# limites.py (10 s) fica como está, porque test_configuracao confere os campos de Limites.
SAUDE_INTERVALO_S = 5.0
LIMITES_DO_SERVICO = dataclasses.replace(LIMITES, saude_intervalo_s=SAUDE_INTERVALO_S)


class _PartidaRecusada(Exception):
    """A etapa da partida que falhou e o motivo, só de vocabulário fechado."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


class _Termino(Exception):
    """SIGTERM ou SIGINT: o serviço para em ordem."""


def _motivo(etapa: str, erro: BaseException) -> str:
    """O motivo da recusa: o nome que a configuração ou a guarda deu, ou a etapa; o errno de um OSError."""
    if isinstance(erro, (ConfiguracaoInvalida, ChaveNaoConfere)):
        texto = str(erro)
        return texto if _NOME.fullmatch(texto) else etapa
    if isinstance(erro, OSError) and isinstance(erro.errno, int):
        return f"{etapa} (errno {erro.errno})"
    return etapa


def _etapa(etapa: str, funcao, *args):
    """Roda uma etapa da partida; qualquer falha vira _PartidaRecusada, levantada fora do except (sem
    __context__ com a exceção de origem, que pode levar caminho ou conteúdo)."""
    motivo = None
    try:
        return funcao(*args)
    except Exception as erro:  # noqa: BLE001 - toda falha da partida recusa a partida
        motivo = _motivo(etapa, erro)
    raise _PartidaRecusada(motivo)


def montar(env: Mapping[str, str]) -> tuple[ThreadingHTTPServer, Comandante]:
    """Monta o módulo a partir do ambiente: (servidor já escutando, comandante já iniciado).

    Ordem: configuração, guarda e chave, clientes, comandante, retomada, porta, despachante. A retomada
    roda antes de a porta abrir. Qualquer falha levanta _PartidaRecusada com o motivo; o que já tinha
    subido é desfeito.
    """
    config: Configuracao = _etapa("configuracao", Configuracao.do_ambiente, env)
    a_guarda: Guarda = _etapa("guarda", Guarda, config.pasta, config.chave_mestra)
    _etapa("chave", a_guarda.conferir_chave)
    caixa = _etapa("caixa", ClienteCaixa, config.caixa, config.codigo_caixa, LIMITES_DO_SERVICO)
    leitura = _etapa("leitura", ClienteLeitura, config.leitura, config.codigo_leitura, LIMITES_DO_SERVICO)
    comandante: Comandante = _etapa("comandante", Comandante, a_guarda, caixa, leitura, LIMITES_DO_SERVICO)
    _etapa("retomada", comandante.retomar)
    servidor = _etapa("porta", criar_servidor, config, comandante)
    try:
        _etapa("despachante", comandante.iniciar)
    except _PartidaRecusada:
        servidor.server_close()
        comandante.parar(esperar_s=1)
        raise
    registro.emitir({"evento": "partida"})
    return servidor, comandante


def _terminar(_sinal: int, _quadro: object) -> None:
    raise _Termino()


def _servir(servidor: ThreadingHTTPServer, comandante: Comandante) -> int:
    signal.signal(signal.SIGTERM, _terminar)
    signal.signal(signal.SIGINT, _terminar)
    try:
        servidor.serve_forever()
    except _Termino:
        pass
    finally:
        servidor.server_close()
        comandante.parar()
    return 0


# --verificar.

def _verificar_cifra() -> str:
    """Cifra e decifra em memória com o AES-GCM que a guarda usa (o da própria ia.modulo.guarda, sem disco:
    a Guarda precisa de pasta, e a imagem roda só de leitura); devolve a versão da cryptography."""
    chave, nonce, dado_associado = secrets.token_bytes(32), secrets.token_bytes(12), b"verificar"
    texto = b"sanduleak: verificacao da cifra em memoria"
    cifra = guarda.AESGCM(chave)
    cifrado = cifra.encrypt(nonce, texto, dado_associado)
    if cifrado == texto or cifra.decrypt(nonce, cifrado, dado_associado) != texto:
        raise ValueError("cifra")
    adulterado = bytes([cifrado[0] ^ 1]) + cifrado[1:]
    recusou = False
    try:
        cifra.decrypt(nonce, adulterado, dado_associado)
    except guarda.InvalidTag:
        recusou = True
    if not recusou:
        raise ValueError("cifra")
    versao = getattr(sys.modules.get("cryptography"), "__version__", None)
    if not isinstance(versao, str):
        raise ValueError("cryptography")
    return versao


def _verificar_imagens() -> None:
    """O PNG e o PDF de um quadro de 2 x 2 pontos sintéticos."""
    cabecalho = Cabecalho(largura=2, altura=2, pagina=1, total_paginas=1, dpi=50)
    corpo = bytes(range(2 * 2 * 3))
    if not pontos_para_png(cabecalho, corpo).startswith(ASSINATURA):
        raise ValueError("png")
    if not montar_pdf([(cabecalho, corpo)]).startswith(b"%PDF-"):
        raise ValueError("pdf")


def verificar() -> int:
    etapa = "cifra"
    falhou = False
    versao = ""
    try:
        versao = _verificar_cifra()
        etapa = "imagens"
        _verificar_imagens()
    except Exception:  # noqa: BLE001 - qualquer falha reprova a verificação
        falhou = True
    if falhou:
        print(f"VERIFICACAO FALHOU: {etapa}", flush=True)
        return 1
    print(json.dumps({"modulo": VERSAO, "python": platform.python_version(), "cryptography": versao}), flush=True)
    return 0


def _analisador() -> argparse.ArgumentParser:
    analisador = argparse.ArgumentParser(
        prog="python -m ia.modulo", add_help=False, allow_abbrev=False,
        description="Módulo de ingestão. Sem opção, sobe o serviço com a configuração do ambiente.")
    analisador.add_argument("-h", "--help", action="help", help="mostra esta ajuda e sai")
    analisador.add_argument("--verificar", action="store_true",
                            help="confere a cifra e a montagem de PNG e PDF, sem rede e sem variáveis, e sai")
    return analisador


def main(argv: list[str] | None = None) -> int:
    try:
        opcoes = _analisador().parse_args(argv)
    except SystemExit as saida:  # ajuda (0) ou opção errada (2, com a mensagem do argparse)
        return saida.code if isinstance(saida.code, int) else 0 if saida.code is None else 2
    if opcoes.verificar:
        return verificar()
    try:
        servidor, comandante = montar(os.environ)
    except _PartidaRecusada as recusa:
        print(f"PARTIDA RECUSADA: {recusa.motivo}", flush=True)
        return 2
    return _servir(servidor, comandante)


if __name__ == "__main__":
    sys.exit(main())
