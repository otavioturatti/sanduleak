"""Refaz do zero o pacote de imagens do teste de velocidade na placa alugada.

Regra de segurança do projeto: a máquina com placa nunca recebe PDF, só PNG.
Este script roda na máquina do time, lê os PDF sintéticos do repositório,
transforma cada página em PNG a 150 pontos por polegada e grava só PNG e
o manifesto em poc/testes/placas/pacote/. Nenhum PDF, verdade ou ficha entra
no pacote.

Programa de imagem: pypdfium2 (PDFium), porque é o que dá exatamente o mesmo
tamanho em pixels das rodadas da placa L4 (pdftoppm -r 150, poppler 22.02).
O PyMuPDF dá uma linha a menos de altura (1756 em vez de 1757).

Uso: python poc/testes/placas/fazer_pacote.py
"""

import hashlib
import io
import json
import shutil
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.version as pdfium_versao

sys.stdout.reconfigure(encoding="utf-8")

RAIZ = Path(__file__).resolve().parents[3]
SINTETICOS = RAIZ / "poc" / "laudos-sinteticos"
LOTES = RAIZ / "poc" / "testes" / "lotes"
RODADAS = RAIZ / "poc" / "testes" / "rodadas"
PACOTE = RAIZ / "poc" / "testes" / "placas" / "pacote"

DPI = 150

# Rodadas antigas da placa L4, usadas só para conferir o tamanho das imagens.
RODADAS_L4 = ["R-20261119-12", "R-20261121-310"]

LOTE_DENSO = "L-20261121-04"
LOTE_PONTE = "L-20261119-01"
LOTES_PASTA150 = ["L-20261119-01", "L-20261121-01", "L-20261121-04"]
REPETIDAS_PASTA150 = 56

# As 10 páginas mais cheias do lote denso, com a contagem de exames esperada.
D10 = {
    "crianca01_laudo01": 24,
    "crianca01_laudo03": 24,
    "crianca01_laudo05": 24,
    "crianca01_laudo02": 18,
    "crianca01_laudo04": 18,
    "crianca01_laudo06": 18,
    "crianca02_laudo03": 16,
    "crianca02_laudo04": 16,
    "crianca02_laudo05": 16,
    "crianca02_laudo06": 16,
}

divergencias = []


def sha256_de(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def relativo(caminho: Path) -> str:
    return caminho.relative_to(RAIZ).as_posix()


def achar_pasta_do_lote(registro: dict) -> Path:
    """Usa o campo "pasta" do registro; sem ele, procura a pasta cujos PDF
    batem todos com os SHA-256 do registro. Nunca olha nada chamado privado."""
    if registro.get("pasta"):
        return SINTETICOS / registro["pasta"]
    candidatas = []
    for pasta in sorted(SINTETICOS.iterdir()):
        if not pasta.is_dir() or "privado" in pasta.name.lower():
            continue
        laudos = pasta / "laudos"
        if not laudos.is_dir():
            continue
        bate = True
        for doc in registro["documentos"]:
            pdf = laudos / f"{doc['id']}.pdf"
            if not pdf.is_file() or sha256_de(pdf.read_bytes()) != doc["pdf_sha256"]:
                bate = False
                break
        if bate:
            candidatas.append(pasta)
    if len(candidatas) != 1:
        raise SystemExit(f"Lote {registro['lote']}: pasta não encontrada sem ambiguidade: {candidatas}")
    return candidatas[0]


def renderizar(pdf: Path) -> list[bytes]:
    """Devolve os PNG (em memória) de todas as páginas do PDF, em cor, a 150 ppp."""
    documento = pdfium.PdfDocument(str(pdf))
    paginas = []
    try:
        for indice in range(len(documento)):
            imagem = documento[indice].render(scale=DPI / 72).to_pil().convert("RGB")
            saida = io.BytesIO()
            imagem.save(saida, "PNG")
            paginas.append((saida.getvalue(), imagem.width, imagem.height))
    finally:
        documento.close()
    return paginas


def carregar_lote(lote: str) -> list[dict]:
    """Confere PDF e verdade contra o registro do lote e renderiza as páginas.
    Devolve uma entrada por página, na ordem do registro."""
    registro = json.loads((LOTES / f"{lote}.json").read_text(encoding="utf-8"))
    pasta = achar_pasta_do_lote(registro)
    paginas = []
    for doc in registro["documentos"]:
        pdf = pasta / "laudos" / f"{doc['id']}.pdf"
        verdade = pasta / "verdade" / f"{doc['id']}.json"
        pdf_bytes = pdf.read_bytes()
        pdf_sha = sha256_de(pdf_bytes)
        if pdf_sha != doc["pdf_sha256"]:
            divergencias.append(f"{lote} {doc['id']}: SHA-256 do PDF diferente do registro")
        verdade_bytes = verdade.read_bytes()
        if sha256_de(verdade_bytes) != doc["verdade_sha256"]:
            divergencias.append(f"{lote} {doc['id']}: SHA-256 da verdade diferente do registro")
        exames = len(json.loads(verdade_bytes.decode("utf-8"))["itens"])
        if exames != doc["itens"]:
            divergencias.append(f"{lote} {doc['id']}: verdade tem {exames} exames, registro diz {doc['itens']}")
        renderizadas = renderizar(pdf)
        for numero, (png, largura, altura) in enumerate(renderizadas, start=1):
            paginas.append({
                "lote": lote,
                "documento": doc["id"],
                "pagina_do_pdf": numero,
                "paginas_no_pdf": len(renderizadas),
                "pdf_origem": relativo(pdf),
                "pdf_sha256": pdf_sha,
                "exames_na_verdade": exames,
                "png_bytes": png,
                "largura": largura,
                "altura": altura,
            })
    print(f"{lote}: {len(registro['documentos'])} documentos, {len(paginas)} páginas, pasta {relativo(pasta)}")
    return paginas


def gravar(conjunto: str, pagina: dict, sufixo: str = "", prefixo: str = "") -> dict:
    nome = f"{prefixo}{pagina['documento']}-{pagina['pagina_do_pdf']}{sufixo}.png"
    destino = PACOTE / conjunto / nome
    if destino.exists():
        raise SystemExit(f"Nome repetido dentro de {conjunto}: {nome}")
    destino.write_bytes(pagina["png_bytes"])
    return {
        "png": f"{conjunto}/{nome}",
        "sha256": sha256_de(pagina["png_bytes"]),
        "largura": pagina["largura"],
        "altura": pagina["altura"],
        "bytes": len(pagina["png_bytes"]),
        "pdf_origem": pagina["pdf_origem"],
        "pdf_sha256": pagina["pdf_sha256"],
        "pagina_do_pdf": pagina["pagina_do_pdf"],
        "lote": pagina["lote"],
        "documento": pagina["documento"],
        "exames_na_verdade": pagina["exames_na_verdade"],
    }


def comparar_com_l4(por_lote: dict) -> None:
    """Compara largura, altura e bytes com as mesmas páginas das rodadas da L4."""
    iguais = 0
    total = 0
    diferencas = []
    percentuais = []
    for rodada in RODADAS_L4:
        dados = json.loads((RODADAS / rodada / "rodada.json").read_text(encoding="utf-8"))
        lote = dados["entradas"]["lote"]
        nossas = {f"{p['documento']}-{p['pagina_do_pdf']}.png": p for p in por_lote[lote]}
        if len(nossas) != len(dados["paginas"]):
            divergencias.append(f"{rodada}: L4 teve {len(dados['paginas'])} páginas, aqui deram {len(nossas)}")
        for antiga in dados["paginas"]:
            nova = nossas.get(antiga["pagina"])
            if nova is None:
                divergencias.append(f"{rodada}: página {antiga['pagina']} não existe aqui")
                continue
            total += 1
            if (nova["largura"], nova["altura"]) == (antiga["largura"], antiga["altura"]):
                iguais += 1
            else:
                divergencias.append(
                    f"{rodada} {antiga['pagina']}: L4 {antiga['largura']}x{antiga['altura']}, "
                    f"aqui {nova['largura']}x{nova['altura']}")
            dif = len(nova["png_bytes"]) - antiga["bytes"]
            diferencas.append(dif)
            percentuais.append(100 * dif / antiga["bytes"])
    print(f"Comparação com a L4: {iguais} de {total} páginas com o mesmo tamanho em pixels")
    print(f"  diferença de bytes (aqui menos L4): média {statistics.mean(diferencas):+.0f}, "
          f"faixa {min(diferencas):+d} a {max(diferencas):+d}")
    print(f"  em porcentagem: média {statistics.mean(percentuais):+.1f}%, "
          f"faixa {min(percentuais):+.1f}% a {max(percentuais):+.1f}%")


def main() -> None:
    # Só apaga a pasta do próprio pacote, para refazer do zero.
    if PACOTE.exists():
        assert PACOTE.name == "pacote" and PACOTE.parent.name == "placas"
        shutil.rmtree(PACOTE)
    for conjunto in ("d10", "ponte", "denso", "pasta150"):
        (PACOTE / conjunto).mkdir(parents=True)

    por_lote = {lote: carregar_lote(lote) for lote in dict.fromkeys(LOTES_PASTA150 + [LOTE_PONTE, LOTE_DENSO])}

    # Confere que as 10 do d10 são páginas únicas, têm a contagem esperada
    # e são de fato as 10 mais cheias do lote denso.
    denso = por_lote[LOTE_DENSO]
    por_documento = {p["documento"]: p for p in denso}
    for documento, esperado in D10.items():
        pagina = por_documento[documento]
        if pagina["paginas_no_pdf"] != 1:
            divergencias.append(f"d10 {documento}: PDF tem {pagina['paginas_no_pdf']} páginas, esperado 1")
        if pagina["exames_na_verdade"] != esperado:
            divergencias.append(f"d10 {documento}: verdade tem {pagina['exames_na_verdade']} exames, esperado {esperado}")
    contagens = sorted((p["exames_na_verdade"] for p in denso), reverse=True)
    corte = contagens[9]
    fora = [p["documento"] for p in denso if p["exames_na_verdade"] > corte and p["documento"] not in D10]
    if fora:
        divergencias.append(f"d10: páginas mais cheias que ficaram de fora: {fora}")
    empatadas = [p["documento"] for p in denso if p["exames_na_verdade"] == corte and p["documento"] not in D10]
    if empatadas:
        print(f"Aviso: empatadas no corte do d10 ({corte} exames) e fora da lista: {empatadas}")

    conjuntos = {"d10": [], "ponte": [], "denso": [], "pasta150": []}
    for documento in D10:
        conjuntos["d10"].append(gravar("d10", por_documento[documento]))
    for pagina in por_lote[LOTE_PONTE]:
        conjuntos["ponte"].append(gravar("ponte", pagina))
    for pagina in denso:
        conjuntos["denso"].append(gravar("denso", pagina))

    # pasta150: os três lotes têm documentos com o mesmo nome (crianca01_laudo01
    # existe em todos), então numa pasta única o nome leva o lote na frente.
    noventa_e_quatro = [p for lote in LOTES_PASTA150 for p in por_lote[lote]]
    for pagina in noventa_e_quatro:
        conjuntos["pasta150"].append(gravar("pasta150", pagina, prefixo=f"{pagina['lote']}_"))
    for pagina in noventa_e_quatro[:REPETIDAS_PASTA150]:
        conjuntos["pasta150"].append(gravar("pasta150", pagina, prefixo=f"{pagina['lote']}_", sufixo="-r2"))

    manifesto = {
        "gerado_em": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dpi": DPI,
        "programa_de_imagem": {
            "nome": "pypdfium2 (PDFium), PNG pelo Pillow",
            "versao": f"pypdfium2 {pdfium_versao.PYPDFIUM_INFO}, PDFium {pdfium_versao.PDFIUM_INFO}",
        },
        "conjuntos": conjuntos,
    }
    (PACOTE / "manifesto.json").write_text(
        json.dumps(manifesto, ensure_ascii=False, indent=1), encoding="utf-8")

    # Trava final: dentro do pacote só pode haver PNG e o manifesto.
    for arquivo in PACOTE.rglob("*"):
        if arquivo.is_file() and arquivo.suffix != ".png" and arquivo.name != "manifesto.json":
            raise SystemExit(f"Arquivo proibido no pacote: {arquivo}")

    for nome, itens in conjuntos.items():
        print(f"{nome}: {len(itens)} PNG")
    comparar_com_l4(por_lote)
    total = sum(a.stat().st_size for a in PACOTE.rglob("*") if a.is_file())
    print(f"Tamanho total do pacote: {total / 1024 / 1024:.1f} MB")
    if divergencias:
        print("Divergências:")
        for linha in divergencias:
            print(f"  {linha}")
    else:
        print("Nenhuma divergência.")


if __name__ == "__main__":
    main()
