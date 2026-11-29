"""Gerador de quadros de teste da caixa, em outra resolução (Tarefa 15 do plano da caixa).

Programa de teste: não entra na imagem do serviço e não muda o serviço. O HTTP não tem
campo nem cabeçalho de resolução, e `partida.py` não tem opção para isso: o serviço
continua com os 200 pontos por polegada de `limites.py`. Aqui, os laudos fictícios dos
lotes registrados passam pelo mesmo `Abridor` com o mesmo `ExecutorFirecracker` (máquina
virtual nova por documento), com `dataclasses.replace(LIMITES, dpi=N)`: o dpi vai ao
programa de dentro no cabeçalho do disco de entrada, escrito pelo hospedeiro, como em
todo pedido.

Roda num contêiner separado, da mesma imagem e com as mesmas opções de segurança do
serviço, sem porta publicada e sem código de acesso (o roteiro V-20261124-03):

    python3 -B -s -m ia.caixa.testes.gerar_quadros --versao /versoes/<versao> \\
        --trabalho /run/caixa --dpi 150 \\
        --lote L-20261121-04=/lotes/L-20261121-04:/lotes/registros/L-20261121-04.json \\
        [--lote ...] --destino /quadros [--sem-cgroup-por-maquina]

Em ordem:
  1. argumentos; dpi fora de 50 a 600: código 2, antes de qualquer máquina virtual;
  2. cada lote: o nome é o do registro, `conferir_lote` (senão código 1) e a pasta
     `<destino>/<lote>/<N>/` vazia (senão código 2), antes de qualquer máquina virtual;
  3. a mesma preparação da partida (`partida.preparar`: manifesto e hashes fixados,
     confinamento AppArmor e seccomp, pasta de trabalho, trava, cópia da versão, varredura
     de sobras e cgroup). Recusada: `PARTIDA RECUSADA: <motivo>` e código 2;
  4. cada PDF, em ordem de nome, pelo `Abridor` com `replace(LIMITES, dpi=N)`; os quadros
     conferidos de novo com `ler_quadros` (dpi de cada cabeçalho, páginas, bytes e SHA-256
     iguais aos do abridor) e gravados em `<destino>/<lote>/<N>/<id>.quadros`;
  5. lote sem nenhuma falha: o `manifesto.json` da seção de formatos (`origem:
     "abridor_de_teste"`) e a linha `QUADROS <lote> dpi=<N> documentos=<n> paginas=<p>`.
     Com falha: `LOTE SEM QUADROS <lote> dpi=<N> falhas=<k>` e nenhum manifesto.
Qualquer recusa conta como falha: o programa segue nos outros documentos e devolve 1. No
fim, `RESULTADO QUADROS: dpi=<N> falhas=<n>`.

Só biblioteca padrão e as peças da caixa: roda com o python3 da imagem da versão.
"""

import argparse
import hashlib
import os
import sys
from dataclasses import replace
from pathlib import Path

from ia.caixa.hospedeiro.abridor import Abridor, SemVaga
from ia.caixa.hospedeiro.executor import ExecutorFirecracker
from ia.caixa.hospedeiro.partida import PartidaRecusada, preparar, soltar_trava
from ia.caixa.limites import LIMITES
from ia.caixa.recusas import Recusa
from ia.caixa.testes.medir_ponta_a_ponta import (
    EXTENSAO_DOS_QUADROS,
    FluxoConferido,
    conferir_lote,
    gravar_manifesto_de_quadros,
    ler_lote,
    ler_registro,
)
from ia.comum.pontos import DPI_MAXIMO, DPI_MINIMO, FormatoInvalido, ler_quadros

ORIGEM = "abridor_de_teste"


class _Recusado(Exception):
    """Argumento recusado."""


class _QuadrosDivergentes(Exception):
    """Os quadros lidos não são os que o abridor conferiu."""


class _Analisador(argparse.ArgumentParser):
    def error(self, message):
        raise _Recusado(message)


def _lote_do_argumento(valor: str):
    try:
        return ler_lote(valor)
    except ValueError as erro:
        raise argparse.ArgumentTypeError(str(erro)) from None


def _ler_argumentos(argv: list[str]) -> argparse.Namespace:
    analisador = _Analisador(prog="ia.caixa.testes.gerar_quadros", allow_abbrev=False,
                             description="Quadros de teste da caixa em outra resolução.")
    analisador.add_argument("--versao", required=True)
    analisador.add_argument("--trabalho", required=True)
    analisador.add_argument("--dpi", required=True, type=int)
    analisador.add_argument("--lote", required=True, action="append", type=_lote_do_argumento)
    analisador.add_argument("--destino", required=True, type=Path)
    analisador.add_argument("--sem-cgroup-por-maquina", action="store_true")
    return analisador.parse_args(list(argv))


def _abrir_e_gravar(abridor: Abridor, pdf: bytes, pedido: str, doc_id: str, pasta: Path,
                    dpi: int) -> dict:
    """Abre o PDF pelo abridor e grava os quadros conferidos em `<pasta>/<id>.quadros`
    (primeiro num `.parcial`, que só vira o definitivo se tudo conferir). Levanta `Recusa`
    e o que mais vier do abridor ou da conferência."""
    alvo = pasta / f"{doc_id}{EXTENSAO_DOS_QUADROS}"
    temporario = alvo.with_name(alvo.name + ".parcial")
    with abridor.abrir(pdf, pedido) as aberto:
        try:
            with open(aberto.caminho, "rb") as origem, open(temporario, "xb") as copia:
                origem.seek(aberto.inicio)
                fluxo = FluxoConferido(origem, aberto.tamanho, copia)
                paginas = 0
                for cabecalho, _ in ler_quadros(fluxo):
                    paginas += 1
                    if cabecalho.dpi != dpi:
                        raise _QuadrosDivergentes(f"página {cabecalho.pagina} a {cabecalho.dpi} pontos por polegada")
            if (fluxo.lidos != aberto.tamanho or fluxo.sha256 != aberto.sha256
                    or paginas != aberto.total_paginas):
                raise _QuadrosDivergentes("bytes, SHA-256 ou páginas diferentes dos do abridor")
            os.replace(temporario, alvo)
        finally:
            if os.path.lexists(temporario):
                os.unlink(temporario)
    return {"id": doc_id, "paginas": paginas, "bytes": fluxo.lidos, "quadros_sha256": fluxo.sha256}


def _conferir_lotes(args) -> list | int:
    """[(nome, pdfs, pasta de destino)], ou o código de saída de uma recusa."""
    lotes = []
    vistos = set()
    for nome, pasta, registro in args.lote:
        if nome in vistos:
            print(f"QUADROS RECUSADO: lote repetido: {nome}", file=sys.stderr, flush=True)
            return 2
        vistos.add(nome)
        try:
            lote, _ = ler_registro(registro)
            if lote != nome:
                print(f"QUADROS RECUSADO: o lote {nome} aponta para o registro de {lote}",
                      file=sys.stderr, flush=True)
                return 2
            pdfs = conferir_lote(pasta, registro)
        except SystemExit as erro:
            print(str(erro), file=sys.stderr, flush=True)
            return 1
        destino = args.destino / nome / str(args.dpi)
        if os.path.lexists(destino) and (not destino.is_dir() or any(destino.iterdir())):
            print(f"QUADROS RECUSADO: {nome}/{args.dpi} já tem arquivos: nada é gravado por cima",
                  file=sys.stderr, flush=True)
            return 2
        lotes.append((nome, pdfs, destino))
    return lotes


def principal(argv: list[str], criar_executor=ExecutorFirecracker) -> int:
    """Gera os quadros a `--dpi` (ver o começo do módulo). 0 sem falha, 1 com falha, 2 com
    recusa antes de qualquer máquina virtual."""
    try:
        args = _ler_argumentos(argv)
    except _Recusado as erro:
        print(f"QUADROS RECUSADO: {erro}", file=sys.stderr, flush=True)
        return 2
    if not DPI_MINIMO <= args.dpi <= DPI_MAXIMO:
        print(f"QUADROS RECUSADO: dpi {args.dpi} fora de {DPI_MINIMO} a {DPI_MAXIMO}",
              file=sys.stderr, flush=True)
        return 2
    lotes = _conferir_lotes(args)
    if isinstance(lotes, int):
        return lotes
    try:
        preparada = preparar(args.versao, args.trabalho, com_cgroup=not args.sem_cgroup_por_maquina,
                             criar_executor=criar_executor)
    except PartidaRecusada as recusa:
        print(f"PARTIDA RECUSADA: {recusa}", file=sys.stderr, flush=True)
        return 2
    lim = replace(LIMITES, dpi=args.dpi)
    falhas = 0
    try:
        abridor = Abridor(preparada.executor, lim)
        for nome, pdfs, destino in lotes:
            destino.mkdir(parents=True, exist_ok=True)
            documentos = []
            falhas_do_lote = 0
            for numero, caminho in enumerate(pdfs, start=1):
                pdf = caminho.read_bytes()
                pedido = f"q{args.dpi}-{nome}-{numero:03d}"
                try:
                    item = _abrir_e_gravar(abridor, pdf, pedido, caminho.stem, destino, args.dpi)
                except Recusa as recusa:
                    print(f"RECUSA {nome} {caminho.stem} {recusa.motivo}", flush=True)
                    falhas_do_lote += 1
                    continue
                except (SemVaga, OSError, FormatoInvalido, _QuadrosDivergentes) as erro:
                    print(f"FALHA {nome} {caminho.stem} {type(erro).__name__}: {str(erro)[:160]}",
                          flush=True)
                    falhas_do_lote += 1
                    continue
                item["pdf_sha256"] = hashlib.sha256(pdf).hexdigest()
                documentos.append(item)
            if falhas_do_lote:
                print(f"LOTE SEM QUADROS {nome} dpi={args.dpi} falhas={falhas_do_lote}", flush=True)
                falhas += falhas_do_lote
                continue
            gravar_manifesto_de_quadros(destino, nome, args.dpi, preparada.manifesto.versao, ORIGEM,
                                        documentos)
            print(f"QUADROS {nome} dpi={args.dpi} documentos={len(documentos)} "
                  f"paginas={sum(d['paginas'] for d in documentos)}", flush=True)
    finally:
        soltar_trava(preparada.trava)
    print(f"RESULTADO QUADROS: dpi={args.dpi} falhas={falhas}", flush=True)
    return 0 if falhas == 0 else 1


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
