"""Monta lotes_dificeis/comparativo-endireitar.pdf: antes e depois do endireitamento, lado a lado,
para olhar. Uma página por foto escolhida.

À esquerda, a foto como o leitor recebe hoje (JPEG original da condição, sem recompressão), com
o quadrilátero que o endireitador achou desenhado em azul por cima. À direita, a mesma página
no lote <condição>_endireitada (JPEG do lote, sem recompressão). No rodapé, a confiança e o erro
de canto medido por avaliar_endireitar.py contra os cantos reais da geração.

Escolha: seis páginas da foto_forte (inclui crianca01_laudo01, crianca01_laudo03 e
crianca02_laudo04, os laudos em que o modelo trocou linhas, e a página com o pior erro de
canto) e duas da foto_leve (o controle).

Uso (na pasta poc/preparo, depois de endireitar_lote.py e avaliar_endireitar.py):
    python -X utf8 comparativo_endireitar.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import fitz  # PyMuPDF

AQUI = Path(__file__).resolve().parent
LOTES = AQUI.parent / "laudos-sinteticos" / "lotes_dificeis"
DESTINO = LOTES / "comparativo-endireitar.pdf"
AVALIACAO = AQUI / "avaliacao_endireitar.json"

ESCOLHA = [
    ("foto_forte", "crianca01_laudo01", 1, "laudo em que o modelo trocou linhas"),
    ("foto_forte", "crianca01_laudo03", 1, "laudo em que o modelo trocou linhas"),
    ("foto_forte", "crianca02_laudo04", 1, "laudo em que o modelo trocou linhas"),
    ("foto_forte", "crianca01_laudo02", 1, "outro laboratório (Lumeral)"),
    ("foto_forte", "crianca02_laudo05", 1, "página com o pior erro de canto da foto_forte"),
    ("foto_forte", "crianca02_laudo01", 2, "segunda página de laudo"),
    ("foto_leve", "crianca01_laudo03", 1, "controle: foto boa"),
    ("foto_leve", "crianca02_laudo03", 1, "controle: foto boa (Lumeral)"),
]

LARGURA_PT, ALTURA_PT = 1190.55, 841.89  # A3 deitado
MARGEM, TOPO, RODAPE, VAO = 28.0, 58.0, 46.0, 24.0
AZUL = (0.0, 0.33, 0.85)


def num(x: float, casas: int = 2) -> str:
    return f"{x:.{casas}f}".replace(".", ",")


def jpeg_da_pagina(pdf_caminho: Path, numero: int) -> tuple[bytes, int, int]:
    doc = fitz.open(pdf_caminho)
    try:
        info = doc.extract_image(doc[numero - 1].get_images()[0][0])
        return info["image"], info["width"], info["height"]
    finally:
        doc.close()


def caixa_ajustada(x0: float, y0: float, larg: float, alt: float, w_img: int, h_img: int) -> fitz.Rect:
    escala = min(larg / w_img, alt / h_img)
    w, h = w_img * escala, h_img * escala
    return fitz.Rect(x0 + (larg - w) / 2, y0 + (alt - h) / 2, x0 + (larg - w) / 2 + w, y0 + (alt - h) / 2 + h)


def main() -> None:
    avaliacao = json.loads(AVALIACAO.read_text(encoding="utf-8"))
    saida = fitz.open()
    for condicao, doc_id, numero, porque in ESCOLHA:
        nova = f"{condicao}_endireitada"
        verdade = json.loads((LOTES / nova / "verdade" / f"{doc_id}.json").read_text(encoding="utf-8"))
        relato = verdade["documento"]["etapas"][-1]["parametros"]["paginas"][numero - 1]
        medida = next(p for p in avaliacao["condicoes"][condicao]["por_pagina"]
                      if p["documento"] == doc_id and p["pagina"] == numero)
        antes, wa, ha = jpeg_da_pagina(LOTES / condicao / "laudos" / f"{doc_id}.pdf", numero)
        depois, wd, hd = jpeg_da_pagina(LOTES / nova / "laudos" / f"{doc_id}.pdf", numero)

        pg = saida.new_page(width=LARGURA_PT, height=ALTURA_PT)
        larg_coluna = (LARGURA_PT - 2 * MARGEM - VAO) / 2
        alt_coluna = ALTURA_PT - TOPO - RODAPE
        r_antes = caixa_ajustada(MARGEM, TOPO, larg_coluna, alt_coluna, wa, ha)
        r_depois = caixa_ajustada(MARGEM + larg_coluna + VAO, TOPO, larg_coluna, alt_coluna, wd, hd)
        pg.insert_image(r_antes, stream=antes)
        pg.insert_image(r_depois, stream=depois)
        if relato["cantos_px"]:
            esc = r_antes.width / wa
            pts = [fitz.Point(r_antes.x0 + x * esc, r_antes.y0 + y * esc) for x, y in relato["cantos_px"]]
            pg.draw_polyline(pts + [pts[0]], color=AZUL, width=1.2)

        pg.insert_text((MARGEM, 30), f"{doc_id}, página {numero} ({condicao}): {porque}", fontname="hebo",
                       fontsize=14)
        pg.insert_text((r_antes.x0, TOPO - 8), f"Antes: {condicao}, como o leitor recebe hoje "
                       f"({wa} x {ha} px). Em azul, a folha que o código achou.", fontname="helv", fontsize=9.5)
        pg.insert_text((r_depois.x0, TOPO - 8), f"Depois: {nova} ({wd} x {hd} px, proporção A4)",
                       fontname="helv", fontsize=9.5)
        if relato["endireitou"]:
            erros = medida["erro_canto_px"]
            texto = (f"Confiança {num(relato['confianca'])}. Erro de canto contra os cantos reais da geração: médio "
                     f"{num(sum(erros) / 4)} px, pior {num(max(erros))} px "
                     f"({num(max(medida['erro_canto_pct_largura']), 3)}% da largura da folha). Menor margem entre o "
                     f"conteúdo e a borda: {num(medida['margem_conteudo_px']['menor'], 1)} px (perfeito daria "
                     f"{num(min(medida['margem_conteudo_px']['se_fosse_perfeito']), 1)} px).")
        else:
            texto = f"Não endireitada: {relato['motivo']}"
        pg.insert_text((MARGEM, ALTURA_PT - 20), texto, fontname="helv", fontsize=9.5)

    saida.set_metadata({"title": "Comparativo do endireitamento", "author": "", "subject":
                        "Documento fictício, gerado para teste de software", "keywords": "",
                        "creator": "comparativo_endireitar.py", "producer": "PyMuPDF", "creationDate": "",
                        "modDate": ""})
    saida.save(str(DESTINO), garbage=3, deflate=True, no_new_id=True)
    saida.close()
    print(f"Gravado: {DESTINO} ({DESTINO.stat().st_size / 1e6:.1f} MB, {len(ESCOLHA)} páginas)")


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
