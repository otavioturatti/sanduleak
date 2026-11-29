"""Gera lotes difíceis de imagem a partir de um lote limpo, sem tocar no lote de origem.

Para cada condição pedida, cria <saida>/<condição>/ no mesmo formato de lote_amostra/:
    laudos/    um PDF só de imagem por laudo, com o mesmo nome e o mesmo número de páginas da origem
    verdade/   a verdade da origem, item por item, com a etapa anotada em documento.etapas
    fichas/    cópia exata das fichas da origem
    lote.json  o lote.json da origem mais a condição, as faixas de sorteio e o SHA-256 de cada PDF
    previas/   com --previas, PNG da primeira página de um laudo de cada laboratório, no dpi do leitor

O lote de origem só é lido. A saída não pode ser a pasta de origem, nem ficar dentro dela, nem
contê-la. Os SHA-256 dos PDFs e das verdades de origem são conferidos antes e depois; se mudarem,
o comando falha. Com --registro-origem, também precisam bater com o lote registrado.

Uso:
    python gerar_variacoes.py --origem lote_amostra --saida lotes_dificeis --condicoes todas --semente 2026 --previas
    python gerar_variacoes.py --condicoes escaneado_forte,foto_forte --limpar --previas \\
        --registro-origem ../testes/lotes/L-20261119-01.json
"""
from __future__ import annotations

import argparse
import platform
import shutil
import sys
import time
from pathlib import Path

import cv2
import fitz  # PyMuPDF
import numpy as np
import PIL

from nucleo.arquivos import configurar_console, escrever_json, ler_json, limpar_pasta_de_lote, resolver_saida
from variacoes import CONDICOES, DocumentoGerado, aplicar_etapas, criar_etapa
from variacoes.imagem import faixas_para_json, sha256_arquivo

DPI_PREVIAS = 150  # o mesmo dpi padrão do leitor (ler_laudos.py), para a prévia mostrar o que o modelo vê


def impressoes_da_origem(origem: Path) -> dict[str, str]:
    arquivos = sorted((origem / "laudos").glob("*.pdf")) + sorted((origem / "verdade").glob("*.json"))
    return {f"{p.parent.name}/{p.name}": sha256_arquivo(p) for p in arquivos}


def conferir_registro(origem: Path, registro: Path) -> str:
    reg = ler_json(registro)
    problemas = []
    for d in reg["documentos"]:
        pdf, ver = origem / "laudos" / f"{d['id']}.pdf", origem / "verdade" / f"{d['id']}.json"
        if not pdf.exists() or sha256_arquivo(pdf) != d["pdf_sha256"]:
            problemas.append(f"PDF de {d['id']} difere do registro")
        if not ver.exists() or sha256_arquivo(ver) != d["verdade_sha256"]:
            problemas.append(f"verdade de {d['id']} difere do registro")
    if problemas:
        raise SystemExit("Recusado: a origem não é o lote registrado.\n  " + "\n  ".join(problemas))
    return reg["lote"]


def gerar_previas(pasta: Path, documentos: list[dict]) -> list[Path]:
    """PNG da primeira página do primeiro laudo de cada laboratório, renderizado do PDF de saída."""
    destino_pasta = pasta / "previas"
    destino_pasta.mkdir(parents=True, exist_ok=True)
    vistos: set[str] = set()
    gerados = []
    for d in documentos:
        if d["laboratorio_id"] in vistos:
            continue
        vistos.add(d["laboratorio_id"])
        pdf = fitz.open(pasta / "laudos" / f"{d['id']}.pdf")
        destino = destino_pasta / f"{d['id']}_{d['laboratorio_id']}_p1.png"
        pdf[0].get_pixmap(dpi=DPI_PREVIAS).save(destino)
        pdf.close()
        gerados.append(destino)
    return gerados


def gerar_condicao(condicao: str, origem: Path, pasta: Path, semente: int, lote_registrado: str | None,
                   previas: bool) -> None:
    etapa = criar_etapa(condicao, semente)
    lote_origem = ler_json(origem / "lote.json")
    verdades = sorted((origem / "verdade").glob("*.json"))
    inicio = time.perf_counter()
    resumo_docs = []
    for caminho in verdades:
        verdade = ler_json(caminho)
        doc = verdade["documento"]
        entrada = DocumentoGerado(origem / "laudos" / f"{doc['id']}.pdf", verdade)
        saidas = aplicar_etapas(entrada, [etapa], pasta / "laudos", semente)
        if len(saidas) != 1 or saidas[0].arquivo.name != entrada.arquivo.name:
            raise SystemExit(f"{doc['id']}: a etapa deveria devolver um documento com o mesmo nome de arquivo")
        escrever_json(pasta / "verdade" / f"{doc['id']}.json", saidas[0].verdade)
        params = saidas[0].verdade["documento"]["etapas"][-1]["parametros"]
        resumo_docs.append({
            "id": doc["id"], "paginas": params["saida"]["paginas"],
            "pdf_sha256": sha256_arquivo(saidas[0].arquivo), "origem_pdf_sha256": params["origem"]["sha256"],
        })
        print(f"  {condicao:16} {doc['id']}  {doc['laboratorio_id']:9}  {params['saida']['paginas']} pág.")

    (pasta / "fichas").mkdir(parents=True, exist_ok=True)
    for ficha in sorted((origem / "fichas").glob("*.json")):
        shutil.copyfile(ficha, pasta / "fichas" / ficha.name)

    por_id = {d["id"]: d for d in resumo_docs}
    lote = {k: v for k, v in lote_origem.items() if k != "documentos"}
    lote["variacao"] = {
        "condicao": condicao,
        "descricao": etapa.faixas["descricao"],
        "tipo": etapa.tipo,
        "semente": semente,
        "derivacao_da_semente": "random.Random(\"<semente>:<documento>:<condição>\"), como em variacoes/base.py",
        "conteudo": ("Os mesmos laudos da origem: itens, paciente e datas iguais. Só muda a imagem; a verdade "
                     "ganha a etapa em documento.etapas e documento.origem vira \"variacao\" (contrato de base.py)."),
        "embrulho": etapa.embrulho,
        "faixas": faixas_para_json(etapa.faixas),
        "origem": {"pasta": origem.name, "lote_registrado": lote_registrado, "documentos": len(verdades)},
        "ambiente": {
            "python": platform.python_version(), "PyMuPDF": fitz.VersionBind, "opencv": cv2.__version__,
            "numpy": np.__version__, "Pillow": PIL.__version__,
        },
    }
    lote["documentos"] = [{**d, **{k: v for k, v in por_id[d["id"]].items() if k != "id"}}
                          for d in lote_origem["documentos"]]
    escrever_json(pasta / "lote.json", lote)
    print(f"  {condicao}: {len(verdades)} documentos em {time.perf_counter() - inicio:.1f} s")
    if previas:
        docs = [ler_json(p)["documento"] for p in verdades]
        for png in gerar_previas(pasta, docs):
            print(f"  Prévia: {png}")


def main() -> None:
    configurar_console()
    ap = argparse.ArgumentParser(description="Gera lotes difíceis de imagem (escaneado e foto) a partir de um lote limpo.")
    ap.add_argument("--origem", default="lote_amostra", help="pasta do lote limpo (só leitura)")
    ap.add_argument("--saida", default="lotes_dificeis", help="pasta onde nasce uma subpasta por condição")
    ap.add_argument("--condicoes", default="todas", help=f"'todas' ou lista separada por vírgula: {','.join(CONDICOES)}")
    ap.add_argument("--semente", type=int, default=2026)
    ap.add_argument("--previas", action="store_true", help="gera PNG da primeira página de um laudo de cada laboratório")
    ap.add_argument("--limpar", action="store_true", help="apaga a pasta da condição antes, se for um lote gerado aqui")
    ap.add_argument("--registro-origem", default=None, help="registro do lote de origem (poc/testes/lotes/*.json) para conferir os SHA-256")
    args = ap.parse_args()

    origem = resolver_saida(args.origem)
    saida = resolver_saida(args.saida)
    if not (origem / "lote.json").exists() or not (origem / "verdade").is_dir() or not (origem / "laudos").is_dir():
        raise SystemExit(f"Origem inválida: {origem} precisa ter lote.json, verdade/ e laudos/.")
    if saida == origem or origem in saida.parents or saida in origem.parents:
        raise SystemExit(f"Recusado: a saída {saida} não pode ser a origem, ficar dentro dela ou contê-la.")
    condicoes = list(CONDICOES) if args.condicoes == "todas" else [c.strip() for c in args.condicoes.split(",") if c.strip()]
    desconhecidas = [c for c in condicoes if c not in CONDICOES]
    if desconhecidas:
        raise SystemExit(f"Condições desconhecidas: {desconhecidas}. Conhecidas: {list(CONDICOES)}")

    antes = impressoes_da_origem(origem)
    lote_registrado = conferir_registro(origem, resolver_saida(args.registro_origem)) if args.registro_origem else None
    if lote_registrado:
        print(f"Origem confere com o registro {lote_registrado}.")

    for condicao in condicoes:
        pasta = saida / condicao
        if pasta.exists() and any(pasta.iterdir()):
            if not args.limpar:
                raise SystemExit(f"Recusado: {pasta} já existe. Use --limpar para gerar de novo.")
            limpar_pasta_de_lote(pasta)
        print(f"Condição {condicao} -> {pasta}")
        gerar_condicao(condicao, origem, pasta, args.semente, lote_registrado, args.previas)

    depois = impressoes_da_origem(origem)
    if antes != depois:
        mudaram = sorted(k for k in set(antes) | set(depois) if antes.get(k) != depois.get(k))
        print("ERRO: arquivos da origem mudaram durante a geração:", mudaram)
        sys.exit(1)
    print(f"Origem intacta: {len(antes)} arquivos com o mesmo SHA-256 antes e depois.")


if __name__ == "__main__":
    main()
