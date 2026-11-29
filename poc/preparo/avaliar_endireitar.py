"""Avalia a geometria do endireitamento contra a verdade da geração. Só este arquivo usa a
verdade: o endireitador (endireitar.py) nunca a vê.

Para cada página de lotes_dificeis/<condição>_endireitada/:
  1. cantos reais: os que o gerador gravou em cantos_papel_px (etapa foto_* da verdade de
     origem). Por padrão também são recalculados chamando o próprio gerador com a mesma
     semente (EtapaFotoCelular.processar_pagina sobre o PDF limpo de lote_amostra, na mesma
     ordem de sorteio de EtapaImagem.aplicar), para provar que o gravado é o aplicado;
  2. cantos achados: os que a etapa "endireitar" gravou no relato da página;
  3. erro de cada canto: distância em pixels da foto e em % da largura real da folha na foto
     (média dos lados de cima e de baixo); desvio radial (positivo = canto achado fora da
     folha real); erro na saída (canto real levado pela homografia do endireitamento, comparado
     com o canto do retângulo de saída, em pixels da imagem endireitada);
  4. nada cortado: a caixa de tinta e de texto da página limpa (caixa_do_conteudo_pt do
     gerador) é levada até a imagem endireitada (página -> foto pelos cantos reais, foto ->
     saída pela homografia achada) e mede-se a margem que sobra até a borda da imagem,
     comparada com a margem que um endireitamento perfeito daria.

Grava o resumo em avaliacao_endireitar.json, nesta pasta.

Uso (na pasta poc/preparo):
    python -X utf8 avaliar_endireitar.py
    python -X utf8 avaliar_endireitar.py --condicoes foto_forte --sem-recalcular
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from pathlib import Path

import cv2
import fitz  # PyMuPDF
import numpy as np

AQUI = Path(__file__).resolve().parent
GERADOR = AQUI.parent / "laudos-sinteticos"
LOTES = GERADOR / "lotes_dificeis"
SAIDA = AQUI / "avaliacao_endireitar.json"
sys.dont_write_bytecode = True  # não deixar __pycache__ novo dentro da pasta do gerador
sys.path.insert(0, str(GERADOR))

from nucleo.arquivos import configurar_console, escrever_json, ler_json  # noqa: E402
from variacoes import criar_etapa  # noqa: E402
from variacoes.imagem import caixa_do_conteudo_pt, gerador_de_ruido, sha256_arquivo  # noqa: E402

NOMES_CANTOS = ("superior esquerdo", "superior direito", "inferior direito", "inferior esquerdo")


def homografia(origem, destino) -> np.ndarray:
    return cv2.getPerspectiveTransform(np.asarray(origem, np.float32), np.asarray(destino, np.float32)).astype(np.float64)


def aplicar(m: np.ndarray, pontos) -> np.ndarray:
    p = np.asarray(pontos, np.float64)
    q = np.hstack([p, np.ones((len(p), 1))]) @ m.T
    return q[:, :2] / q[:, 2:3]


def etapa_por_nome(verdade: dict, prefixo: str) -> dict:
    for e in verdade["documento"]["etapas"]:
        if e["etapa"].startswith(prefixo):
            return e
    raise KeyError(prefixo)


def recalcular_cantos(condicao: str, semente: int, doc_id: str, pdf_limpo: Path) -> tuple[list, int]:
    """Refaz a geração da foto chamando o próprio gerador e devolve os cantos de cada página."""
    etapa = criar_etapa(condicao, semente)
    rng = random.Random(f"{semente}:{doc_id}:{etapa.nome}")
    params_doc = etapa.sortear_documento(rng)
    ruido, semente_ruido = gerador_de_ruido(rng)
    cantos = []
    pdf = fitz.open(pdf_limpo)
    try:
        for pagina in pdf:
            _, _, _, params = etapa.processar_pagina(pagina, params_doc, rng, ruido)
            cantos.append(params["cantos_papel_px"])
    finally:
        pdf.close()
    return cantos, semente_ruido


def estatisticas(valores: list[float]) -> dict:
    a = np.asarray(valores, float)
    if a.size == 0:
        return {}
    return {"media": round(float(a.mean()), 3), "mediana": round(float(np.median(a)), 3),
            "p95": round(float(np.percentile(a, 95)), 3), "maximo": round(float(a.max()), 3)}


def avaliar_condicao(condicao: str, recalcular: bool) -> dict:
    origem = LOTES / condicao
    pasta = LOTES / f"{condicao}_endireitada"
    lote_origem = ler_json(origem / "lote.json")
    semente = lote_origem["variacao"]["semente"]
    paginas, sem_mexer = [], []
    erros_px, erros_pct, radiais, erros_saida = [], [], [], []
    recalc = {"feito": recalcular, "paginas_iguais": 0, "paginas": 0, "maior_diferenca_px": 0.0}
    inicio = time.perf_counter()
    for vp in sorted((pasta / "verdade").glob("*.json")):
        verdade_nova = ler_json(vp)
        doc_id = vp.stem
        verdade_origem = ler_json(origem / "verdade" / vp.name)
        foto = etapa_por_nome(verdade_origem, "foto_")["parametros"]
        endireitar = etapa_por_nome(verdade_nova, "endireitar")["parametros"]
        if endireitar["origem"]["sha256"] != sha256_arquivo(origem / "laudos" / f"{doc_id}.pdf"):
            raise SystemExit(f"{doc_id}: o lote endireitado não veio do PDF atual de {condicao}")
        pdf_limpo = GERADOR / "lote_amostra" / "laudos" / f"{doc_id}.pdf"
        if foto["origem"]["sha256"] != sha256_arquivo(pdf_limpo):
            raise SystemExit(f"{doc_id}: o PDF limpo de lote_amostra não é o que gerou {condicao}")

        if recalcular:
            cantos_recalc, semente_ruido = recalcular_cantos(condicao, semente, doc_id, pdf_limpo)
            if semente_ruido != foto["semente_ruido"]:
                raise SystemExit(f"{doc_id}: a semente de ruído recalculada difere da gravada")

        limpo = fitz.open(pdf_limpo)
        try:
            for i, pag in enumerate(endireitar["paginas"]):
                real = np.array(foto["paginas"][i]["cantos_papel_px"], float)
                if recalcular:
                    dif = float(np.abs(np.array(cantos_recalc[i]) - real).max())
                    recalc["paginas"] += 1
                    recalc["paginas_iguais"] += int(dif == 0.0)
                    recalc["maior_diferenca_px"] = max(recalc["maior_diferenca_px"], dif)
                largura_real = float((np.linalg.norm(real[1] - real[0]) + np.linalg.norm(real[2] - real[3])) / 2)
                item = {"documento": doc_id, "pagina": pag["pagina"], "endireitou": pag["endireitou"],
                        "confianca": pag["confianca"], "largura_real_folha_px": round(largura_real, 1)}
                if not pag["endireitou"]:
                    sem_mexer.append({"documento": doc_id, "pagina": pag["pagina"], "motivo": pag["motivo"]})
                if pag["cantos_px"] is not None:
                    achado = np.array(pag["cantos_px"], float)
                    erro = np.linalg.norm(achado - real, axis=1)
                    centro = real.mean(axis=0)
                    raio_dir = (real - centro) / np.linalg.norm(real - centro, axis=1, keepdims=True)
                    radial = np.sum((achado - real) * raio_dir, axis=1)
                    item.update({
                        "erro_canto_px": [round(float(e), 3) for e in erro],
                        "erro_canto_pct_largura": [round(float(100 * e / largura_real), 4) for e in erro],
                        "desvio_radial_px": [round(float(r), 3) for r in radial],
                    })
                    if pag["endireitou"]:
                        erros_px.extend(erro.tolist())
                        erros_pct.extend((100 * erro / largura_real).tolist())
                        radiais.extend(radial.tolist())
                        w, h = pag["imagem_saida_px"]
                        retangulo = [[0, 0], [w, 0], [w, h], [0, h]]
                        m = homografia(achado, retangulo)
                        na_saida = np.linalg.norm(aplicar(m, real) - np.array(retangulo, float), axis=1)
                        erros_saida.extend(na_saida.tolist())
                        item["erro_na_saida_px"] = [round(float(e), 3) for e in na_saida]
                        # Nada cortado: caixa do conteúdo da página limpa levada até a saída.
                        pagina_limpa = limpo[i]
                        wp, hp = pagina_limpa.rect.width, pagina_limpa.rect.height
                        x0, y0, x1, y1 = caixa_do_conteudo_pt(pagina_limpa)
                        caixa = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
                        pagina_para_foto = homografia([[0, 0], [wp, 0], [wp, hp], [0, hp]], real)
                        na_foto = aplicar(pagina_para_foto, caixa)
                        na_saida_cx = aplicar(m, na_foto)
                        margens = [float(na_saida_cx[:, 0].min()), float(na_saida_cx[:, 1].min()),
                                   float(w - na_saida_cx[:, 0].max()), float(h - na_saida_cx[:, 1].max())]
                        esperado = [x0 * w / wp, y0 * h / hp, (wp - x1) * w / wp, (hp - y1) * h / hp]
                        item["margem_conteudo_px"] = {
                            "esquerda_cima_direita_baixo": [round(v, 2) for v in margens],
                            "se_fosse_perfeito": [round(v, 2) for v in esperado],
                            "menor": round(min(margens), 2),
                            "cortado": bool(min(margens) < 0),
                        }
                paginas.append(item)
        finally:
            limpo.close()
        print(f"  {condicao:10} {doc_id}  erro máximo de canto "
              f"{max(max(p.get('erro_canto_px', [0])) for p in paginas if p['documento'] == doc_id):.2f} px")

    com_erro = [p for p in paginas if "erro_canto_px" in p and p["endireitou"]]
    pior = max(com_erro, key=lambda p: max(p["erro_canto_px"])) if com_erro else None
    margens = [p["margem_conteudo_px"]["menor"] for p in paginas if "margem_conteudo_px" in p]
    resumo = {
        "condicao": condicao,
        "lote_endireitado": f"lotes_dificeis/{condicao}_endireitada",
        "paginas": len(paginas),
        "endireitadas": sum(p["endireitou"] for p in paginas),
        "sem_mexer": len(sem_mexer),
        "paginas_sem_mexer": sem_mexer,
        "erro_canto_px": estatisticas(erros_px),
        "erro_canto_pct_largura_folha": estatisticas(erros_pct),
        "desvio_radial_medio_px": round(float(np.mean(radiais)), 3) if radiais else None,
        "erro_na_saida_px": estatisticas(erros_saida),
        "pior_caso": None if pior is None else {
            "documento": pior["documento"], "pagina": pior["pagina"],
            "canto": NOMES_CANTOS[int(np.argmax(pior["erro_canto_px"]))],
            "erro_px": max(pior["erro_canto_px"]), "erro_pct_largura": max(pior["erro_canto_pct_largura"]),
        },
        "conteudo": {
            "paginas_com_conteudo_cortado": sum(1 for p in paginas if p.get("margem_conteudo_px", {}).get("cortado")),
            "menor_margem_px": round(min(margens), 2) if margens else None,
        },
        "cantos_reais_recalculados": recalc,
        "segundos": round(time.perf_counter() - inicio, 1),
        "por_pagina": paginas,
    }
    return resumo


def main() -> None:
    configurar_console()
    ap = argparse.ArgumentParser(description="Erro de canto do endireitamento contra a verdade da geração.")
    ap.add_argument("--condicoes", default="foto_forte,foto_leve")
    ap.add_argument("--sem-recalcular", action="store_true",
                    help="usa só os cantos gravados, sem refazer a geração para conferi-los")
    args = ap.parse_args()
    resultado = {
        "aviso": "Dados fictícios para teste de software.",
        "medida": ("Erro de canto contra os cantos reais da folha (cantos_papel_px gravados pelo gerador"
                   + ("" if args.sem_recalcular else ", conferidos recalculando com a mesma semente") + "). "
                   "Coordenadas com origem no canto superior esquerdo da foto, nas duas fontes."),
        "condicoes": {},
    }
    for c in [x.strip() for x in args.condicoes.split(",") if x.strip()]:
        print(f"Condição {c}")
        resultado["condicoes"][c] = avaliar_condicao(c, not args.sem_recalcular)
        r = resultado["condicoes"][c]
        print(f"  {r['endireitadas']}/{r['paginas']} endireitadas; erro de canto médio {r['erro_canto_px'].get('media')} px,"
              f" máximo {r['erro_canto_px'].get('maximo')} px; menor margem do conteúdo {r['conteudo']['menor_margem_px']}"
              f" px; recalculados iguais {r['cantos_reais_recalculados']['paginas_iguais']}/"
              f"{r['cantos_reais_recalculados']['paginas']}")
    escrever_json(SAIDA, resultado)
    print(f"Gravado: {SAIDA}")


if __name__ == "__main__":
    main()
