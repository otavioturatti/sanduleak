"""Transforma cada arquivo de verdade do lote em um PDF de laudo.

Lê <lote>/verdade/*.json e grava <lote>/laudos/<id>.pdf. O PDF sai do Chrome instalado na
máquina, em modo headless, via Playwright. Nada é baixado e nenhum pedido de rede é feito.

Uso:
    python gerar_laudos.py --saida lote_amostra
    python gerar_laudos.py --saida lote_amostra --html --previas
"""
from __future__ import annotations

import argparse
import time

from nucleo.arquivos import configurar_console, ler_json, resolver_saida
from nucleo.renderizar import RenderizadorPDF


def gerar_previas(saida, verdades, dpi: int) -> list:
    """PNG de todas as páginas do primeiro laudo de cada laboratório, para conferência visual."""
    import fitz  # PyMuPDF

    pasta = saida / "previas"
    pasta.mkdir(parents=True, exist_ok=True)
    vistos: set[str] = set()
    gerados = []
    for caminho in verdades:
        doc = ler_json(caminho)["documento"]
        if doc["laboratorio_id"] in vistos:
            continue
        vistos.add(doc["laboratorio_id"])
        pdf = fitz.open(saida / "laudos" / f"{doc['id']}.pdf")
        for n, pagina in enumerate(pdf, start=1):
            destino = pasta / f"{doc['id']}_{doc['laboratorio_id']}_p{n}.png"
            pagina.get_pixmap(dpi=dpi).save(destino)
            gerados.append(destino)
        pdf.close()
    return gerados


def main() -> None:
    configurar_console()
    ap = argparse.ArgumentParser(description="Gera os PDFs dos laudos a partir da verdade.")
    ap.add_argument("--saida", default="lote_amostra", help="pasta do lote (relativa a esta pasta)")
    ap.add_argument("--html", action="store_true", help="guarda também o HTML intermediário em <lote>/html")
    ap.add_argument("--previas", action="store_true", help="gera PNG do primeiro laudo de cada laboratório")
    ap.add_argument("--dpi", type=int, default=110)
    args = ap.parse_args()

    saida = resolver_saida(args.saida)
    verdades = sorted((saida / "verdade").glob("*.json"))
    if not verdades:
        raise SystemExit(f"Nenhum arquivo de verdade em {saida / 'verdade'}. Rode gerar_fichas.py antes.")

    inicio = time.perf_counter()
    with RenderizadorPDF() as r:
        for caminho in verdades:
            verdade = ler_json(caminho)
            doc_id = verdade["documento"]["id"]
            pdf = r.renderizar_pdf(
                verdade,
                saida / "laudos" / f"{doc_id}.pdf",
                html_destino=(saida / "html" / f"{doc_id}.html") if args.html else None,
            )
            print(f"{doc_id}  {verdade['documento']['laboratorio_id']:9}  {len(verdade['itens']):2} itens  {pdf.name}")
    print(f"PDFs gerados: {len(verdades)} em {time.perf_counter() - inicio:.1f} s")

    if args.previas:
        for png in gerar_previas(saida, verdades, args.dpi):
            print(f"Prévia: {png}")


if __name__ == "__main__":
    main()
