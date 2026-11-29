"""Confere os lotes difíceis de imagem gerados por gerar_variacoes.py, sem depender de texto no
PDF de saída (que não tem camada de texto).

Para cada condição:
  1. Arquivos: um PDF e uma verdade por laudo da origem, com os mesmos nomes.
  2. PDF: abre, tem o mesmo número de páginas da origem, cada página tem uma imagem JPEG só,
     cobrindo a página inteira, nenhuma fonte e nenhum texto (PDF só de imagem).
  3. Verdade: igual à da origem fora de documento.etapas, comparada campo a campo. A única
     diferença aceita é documento.origem, que o contrato (variacoes/base.py, registrar_etapa)
     muda de "nativo" para "variacao". A etapa anotada traz a condição certa, a semente e o
     SHA-256 do PDF de origem, que precisa bater com o arquivo de origem.
  4. Nada cortado: refaz a geometria anotada (inclinação, escala e deslocamento do escaneado;
     cantos da folha na foto) e prova que todas as palavras da página de origem, inclusive a
     frase de documento fictício do rodapé, caem dentro da imagem.
  5. Lote: lote.json com os mesmos documentos, fichas iguais às da origem, prévias presentes,
     nenhum travessão ou meia-risca nos JSON.
  6. Com --comparar-com OUTRA_PASTA: documento.etapas e os bytes dos PDFs iguais aos de outra
     geração (feita com a mesma semente).

O que este script não confere: se cada valor continua legível. Isso exige olhar as prévias.

Uso:
    python conferir_variacoes.py --origem lote_amostra --saida lotes_dificeis
    python conferir_variacoes.py --saida lotes_dificeis --comparar-com C:/tmp/lotes_dificeis_2 \\
        --registro-origem ../testes/lotes/L-20261119-01.json
"""
from __future__ import annotations

import argparse
import copy
from pathlib import Path

import cv2
import fitz  # PyMuPDF
import numpy as np

from conferir import TRAVESSOES, Relatorio
from nucleo import FRASE_RODAPE
from nucleo.arquivos import configurar_console, escrever_json, ler_json, resolver_saida
from variacoes import CONDICOES
from variacoes.escaneado import afim_pagina
from variacoes.imagem import PT_POR_MM, sha256_arquivo


def diferencas(a, b, caminho: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        saida = []
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                saida.append(f"{caminho}.{k}: só existe de um lado")
            else:
                saida.extend(diferencas(a[k], b[k], f"{caminho}.{k}"))
        return saida
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{caminho}: {len(a)} x {len(b)} elementos"]
        saida = []
        for i, (x, y) in enumerate(zip(a, b)):
            saida.extend(diferencas(x, y, f"{caminho}[{i}]"))
        return saida
    return [] if (type(a) is type(b) and a == b) else [f"{caminho}: {a!r} x {b!r}"]


def mapeador(condicao: str, pagina_origem: fitz.Page, params_pagina: dict):
    """Função que leva pontos da página de origem (em pontos) para a imagem de saída, e o
    retângulo da imagem de saída nas mesmas unidades."""
    largura_pt, altura_pt = pagina_origem.rect.width, pagina_origem.rect.height
    if condicao.startswith("escaneado"):
        m = afim_pagina(largura_pt, altura_pt, params_pagina["angulo_graus"], params_pagina["escala"],
                        *params_pagina["deslocamento_mm"])
        return (lambda pts: np.hstack([pts, np.ones((len(pts), 1))]) @ m.T), (largura_pt, altura_pt), PT_POR_MM
    largura_px, altura_px = params_pagina["imagem_px"]
    origem = np.float32([[0, 0], [largura_pt, 0], [largura_pt, altura_pt], [0, altura_pt]])
    h = cv2.getPerspectiveTransform(origem, np.float32(params_pagina["cantos_papel_px"]))
    return (lambda pts: cv2.perspectiveTransform(np.float32(pts)[None], h)[0].astype(np.float64)), (largura_px, altura_px), None


def folga_das_palavras(condicao: str, pagina_origem: fitz.Page, params_pagina: dict) -> tuple[int, int, float, float]:
    """Quantas palavras da origem caem inteiras dentro da imagem, a menor folga entre todas as
    palavras e a menor folga da frase de documento fictício (em mm no escaneado, px na foto)."""
    mapear, (larg, alt), por_mm = mapeador(condicao, pagina_origem, params_pagina)

    def folgas(retangulos):
        res = []
        for r in retangulos:
            q = mapear(np.array([[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]]], dtype=np.float64))
            f = min(q[:, 0].min(), q[:, 1].min(), larg - q[:, 0].max(), alt - q[:, 1].max())
            res.append(f / por_mm if por_mm else f)
        return res

    palavras = [w[:4] for w in pagina_origem.get_text("words")]
    fp = folgas(palavras)
    frase = [tuple(r) for r in pagina_origem.search_for(FRASE_RODAPE)]
    ff = folgas(frase) if frase else [float("-inf")]
    return sum(1 for f in fp if f >= 0), len(fp), round(min(fp), 2), round(min(ff), 2)


def conferir_pdf(caminho: Path, n_paginas_origem: int, rel: Relatorio, did: str) -> int:
    try:
        pdf = fitz.open(caminho)
    except Exception as e:  # noqa: BLE001
        rel.checar(False, f"{did}: PDF não abre ({e})")
        return 0
    n = len(pdf)
    rel.checar(n == n_paginas_origem, f"{did}: {n} páginas, origem tem {n_paginas_origem}")
    for k, pg in enumerate(pdf, start=1):
        rel.checar(pg.get_text("text").strip() == "", f"{did} p{k}: tem camada de texto")
        rel.checar(not pg.get_fonts(), f"{did} p{k}: tem fontes embutidas")
        imagens = pg.get_images(full=True)
        if rel.checar(len(imagens) == 1, f"{did} p{k}: {len(imagens)} imagens, esperado 1"):
            rel.checar(imagens[0][8] == "DCTDecode", f"{did} p{k}: imagem não é JPEG ({imagens[0][8]})")
            caixas = pg.get_image_rects(imagens[0][0])
            rel.checar(bool(caixas) and all(abs(a - b) < 0.5 for a, b in zip(caixas[0], pg.rect)),
                       f"{did} p{k}: a imagem não cobre a página inteira")
        try:
            pg.get_pixmap(dpi=20)
        except Exception as e:  # noqa: BLE001
            rel.checar(False, f"{did} p{k}: não rasteriza ({e})")
    pdf.close()
    return n


def conferir_condicao(condicao: str, origem: Path, pasta: Path, registro: dict | None, comparar: Path | None) -> dict:
    rel = Relatorio()
    resumo = {"condicao": condicao, "documentos": 0, "paginas": 0, "itens": 0, "diferencas_de_verdade": {},
              "palavras_dentro": 0, "palavras_total": 0, "menor_folga_palavra": None, "menor_folga_frase_rodape": None,
              "unidade_folga": "mm" if condicao.startswith("escaneado") else "px da foto"}
    origem_ids = sorted(p.stem for p in (origem / "verdade").glob("*.json"))
    pdfs = sorted(p.stem for p in (pasta / "laudos").glob("*.pdf"))
    verdades = sorted(p.stem for p in (pasta / "verdade").glob("*.json"))
    rel.checar(pdfs == origem_ids, f"PDFs diferentes da origem: {sorted(set(pdfs) ^ set(origem_ids))}")
    rel.checar(verdades == origem_ids, f"verdades diferentes da origem: {sorted(set(verdades) ^ set(origem_ids))}")
    do_registro = {d["id"]: d for d in registro["documentos"]} if registro else {}

    folgas_palavra, folgas_frase = [], []
    for did in origem_ids:
        pdf_origem = origem / "laudos" / f"{did}.pdf"
        v_origem = ler_json(origem / "verdade" / f"{did}.json")
        caminho_v = pasta / "verdade" / f"{did}.json"
        caminho_pdf = pasta / "laudos" / f"{did}.pdf"
        if not rel.checar(caminho_v.exists() and caminho_pdf.exists(), f"{did}: falta PDF ou verdade"):
            continue
        v = ler_json(caminho_v)
        resumo["documentos"] += 1
        resumo["itens"] += len(v["itens"])

        # 3. Verdade igual fora de documento.etapas.
        a, b = copy.deepcopy(v_origem), copy.deepcopy(v)
        etapas_origem = a["documento"].pop("etapas")
        etapas = b["documento"].pop("etapas")
        difs = diferencas(a, b)
        aceitas = [d for d in difs if d == ".documento.origem: 'nativo' x 'variacao'"]
        resumo["diferencas_de_verdade"][did] = difs
        rel.checar(len(difs) == len(aceitas), f"{did}: verdade difere da origem: {[d for d in difs if d not in aceitas][:5]}")
        rel.checar(etapas_origem == [], f"{did}: a verdade de origem já tinha etapas")
        if not rel.checar(len(etapas) == 1 and etapas[0]["etapa"] == condicao, f"{did}: etapas anotadas erradas"):
            continue
        p = etapas[0]["parametros"]
        sha_origem = sha256_arquivo(pdf_origem)
        rel.checar(p["origem"]["sha256"] == sha_origem, f"{did}: SHA-256 de origem anotado não bate com o arquivo")
        if did in do_registro:
            rel.checar(sha_origem == do_registro[did]["pdf_sha256"], f"{did}: PDF de origem difere do lote registrado")
        rel.checar(p["condicao"] == condicao and p["semente_derivada"] == f"{p['semente']}:{did}:{condicao}",
                   f"{did}: semente ou condição anotadas erradas")

        # 2. PDF só de imagem.
        doc_origem = fitz.open(pdf_origem)
        n = conferir_pdf(caminho_pdf, len(doc_origem), rel, did)
        resumo["paginas"] += n
        rel.checar(len(p["paginas"]) == len(doc_origem), f"{did}: parâmetros de página não batem com as páginas")

        # 4. Nada cortado.
        for k, (pg, pp) in enumerate(zip(doc_origem, p["paginas"]), start=1):
            dentro, total, folga_p, folga_f = folga_das_palavras(condicao, pg, pp)
            resumo["palavras_dentro"] += dentro
            resumo["palavras_total"] += total
            folgas_palavra.append(folga_p)
            folgas_frase.append(folga_f)
            rel.checar(dentro == total, f"{did} p{k}: {total - dentro} palavras caem fora da imagem")
            rel.checar(folga_f >= 0, f"{did} p{k}: a frase de documento fictício sai da imagem")
        doc_origem.close()

        # 6. Mesma semente, mesmos parâmetros.
        if comparar:
            outra_v = comparar / condicao / "verdade" / f"{did}.json"
            outro_pdf = comparar / condicao / "laudos" / f"{did}.pdf"
            if rel.checar(outra_v.exists() and outro_pdf.exists(), f"{did}: falta na pasta de comparação"):
                rel.checar(ler_json(outra_v)["documento"]["etapas"] == v["documento"]["etapas"],
                           f"{did}: parâmetros anotados diferem entre as duas gerações")
                rel.checar(outra_v.read_bytes() == caminho_v.read_bytes(), f"{did}: arquivo de verdade difere entre as gerações")
                rel.checar(outro_pdf.read_bytes() == caminho_pdf.read_bytes(), f"{did}: PDF difere entre as gerações")

    resumo["menor_folga_palavra"] = min(folgas_palavra) if folgas_palavra else None
    resumo["menor_folga_frase_rodape"] = min(folgas_frase) if folgas_frase else None

    # 5. Lote, fichas, prévias e travessões.
    if rel.checar((pasta / "lote.json").exists(), "falta lote.json"):
        lote = ler_json(pasta / "lote.json")
        lote_origem = ler_json(origem / "lote.json")
        rel.checar([d["id"] for d in lote["documentos"]] == [d["id"] for d in lote_origem["documentos"]],
                   "lote.json com documentos diferentes da origem")
        rel.checar(lote.get("variacao", {}).get("condicao") == condicao, "lote.json com condição errada")
        for d in lote["documentos"]:
            caminho_pdf = pasta / "laudos" / f"{d['id']}.pdf"
            if caminho_pdf.exists():
                rel.checar(d.get("pdf_sha256") == sha256_arquivo(caminho_pdf), f"lote.json: SHA-256 de {d['id']} desatualizado")
    for ficha in sorted((origem / "fichas").glob("*.json")):
        copia = pasta / "fichas" / ficha.name
        rel.checar(copia.exists() and copia.read_bytes() == ficha.read_bytes(), f"ficha {ficha.name} ausente ou diferente da origem")
    previas = sorted((pasta / "previas").glob("*.png"))
    rel.checar(len(previas) >= 2, f"prévias: {len(previas)} PNG, esperado ao menos 2")
    for js in sorted(pasta.rglob("*.json")):
        if js.name == "conferencia.json":
            continue
        rel.checar(not TRAVESSOES.search(js.read_text(encoding="utf-8")), f"{js.relative_to(pasta)}: contém travessão ou meia-risca")

    resumo["verificacoes"] = rel.verificacoes
    resumo["falhas"] = rel.erros
    return resumo


def main() -> None:
    configurar_console()
    ap = argparse.ArgumentParser(description="Confere os lotes difíceis de imagem sem depender de texto no PDF.")
    ap.add_argument("--origem", default="lote_amostra")
    ap.add_argument("--saida", default="lotes_dificeis")
    ap.add_argument("--condicoes", default="todas")
    ap.add_argument("--comparar-com", default=None, help="outra pasta gerada com a mesma semente")
    ap.add_argument("--registro-origem", default=None, help="registro do lote de origem (poc/testes/lotes/*.json)")
    args = ap.parse_args()

    origem, saida = resolver_saida(args.origem), resolver_saida(args.saida)
    comparar = resolver_saida(args.comparar_com) if args.comparar_com else None
    registro = ler_json(resolver_saida(args.registro_origem)) if args.registro_origem else None
    condicoes = list(CONDICOES) if args.condicoes == "todas" else [c.strip() for c in args.condicoes.split(",")]

    falhas = 0
    print("Conferência dos lotes difíceis:", saida)
    print("-" * 96)
    for condicao in condicoes:
        pasta = saida / condicao
        if not pasta.is_dir():
            print(f"{condicao:16} AUSENTE")
            falhas += 1
            continue
        r = conferir_condicao(condicao, origem, pasta, registro, comparar)
        difs = sorted({d for lista in r["diferencas_de_verdade"].values() for d in lista})
        situacao = "OK" if not r["falhas"] else f"FALHOU ({len(r['falhas'])})"
        print(f"{condicao:16} {r['documentos']:2} docs  {r['paginas']:2} pág.  {r['itens']:3} itens  "
              f"palavras dentro {r['palavras_dentro']}/{r['palavras_total']}  "
              f"folga mín. {r['menor_folga_palavra']} {r['unidade_folga']} (rodapé {r['menor_folga_frase_rodape']})  "
              f"{r['verificacoes']:4} verif.  {situacao}")
        print(f"{'':16} diferenças de verdade fora de etapas: {difs or 'nenhuma'}")
        for erro in r["falhas"][:20]:
            print("  FALHA:", erro)
        falhas += len(r["falhas"])
        escrever_json(pasta / "conferencia.json", {"conferido_por": "conferir_variacoes.py",
                                                   "comparado_com_outra_geracao": comparar is not None, **r})
    print("-" * 96)
    print("RESULTADO:", "PASSOU" if not falhas else f"FALHOU ({falhas})")
    raise SystemExit(0 if not falhas else 1)


if __name__ == "__main__":
    main()
