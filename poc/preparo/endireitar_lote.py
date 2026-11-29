"""Transforma um lote de fotos de laudo num lote endireitado, sem tocar no lote de origem.

Para cada condição pedida (por exemplo foto_forte), lê lotes_dificeis/<condição>/ e cria
lotes_dificeis/<condição>_endireitada/, no mesmo formato de lote:
    laudos/    um PDF por laudo, mesmo nome e mesmo número de páginas. Cada página é a foto
               endireitada por endireitar.py (folha em pé, proporção A4), com a mesma altura de
               página em pontos da origem. Página que o endireitador não teve confiança para
               mexer entra com o JPEG original, byte a byte, e o tamanho de página original.
    verdade/   a verdade da origem com a etapa "endireitar" acrescentada pelo contrato de
               variacoes/base.py (registrar_etapa), com o relato de cada página: endireitou ou
               não, motivo, confiança e cantos achados
    fichas/    cópia exata das fichas da origem
    lote.json  o lote.json da origem com "variacao" descrevendo a condição nova, de qual
               condição ela deriva e que a única mudança é o endireitamento por código
    previas/   PNG de todas as páginas do lote novo, a 150 dpi (o dpi do leitor)

A imagem de cada página sai do PDF de origem na resolução original da imagem embutida
(PyMuPDF extract_image). O endireitamento só olha os pixels: não lê a verdade, os parâmetros de
geração nem o nome do arquivo. A verdade só é lida para ser copiada com a etapa nova.

JPEG de saída: qualidade 95, sem subamostragem de cor (4:4:4), porque a foto já passou por um
JPEG no gerador. Página não endireitada não é recodificada.

Efeito colateral, gravado em lote.json (variacao.efeito_na_leitura) e por página na verdade: a
folha endireitada ocupa a página inteira, então, lida a 150 dpi, fica maior na imagem do modelo
do que na foto de origem (sem detalhe novo: o leitor amplia a imagem) e a mesa sai do quadro.
Geometria e escala da folha mudam juntas.

O lote de origem só é lido. Os SHA-256 dos PDFs e das verdades de origem são conferidos antes
e depois; se mudarem, o comando falha. Se a origem tiver registro em poc/testes/lotes/, o
identificador entra no lote.json novo (o lote novo não é registrado aqui).

Uso (na pasta poc/preparo):
    python -X utf8 endireitar_lote.py --condicoes foto_forte,foto_leve
    python -X utf8 endireitar_lote.py --condicoes foto_forte --limpar
"""
from __future__ import annotations

import argparse
import io
import json
import platform
import shutil
import sys
import time
from pathlib import Path

import cv2
import fitz  # PyMuPDF
import numpy as np
import PIL
from PIL import Image

AQUI = Path(__file__).resolve().parent
GERADOR = AQUI.parent / "laudos-sinteticos"
LOTES = GERADOR / "lotes_dificeis"
REGISTROS = AQUI.parent / "testes" / "lotes"
sys.dont_write_bytecode = True  # não deixar __pycache__ novo dentro da pasta do gerador
sys.path.insert(0, str(GERADOR))
sys.path.insert(0, str(AQUI))

from endireitar import LIMITES, PROPORCAO_A4, VERSAO, endireitar  # noqa: E402
from nucleo import FRASE_RODAPE  # noqa: E402
from nucleo.arquivos import configurar_console, escrever_json, ler_json, limpar_pasta_de_lote  # noqa: E402
from variacoes.base import registrar_etapa  # noqa: E402
from variacoes.imagem import sha256_arquivo  # noqa: E402

NOME_ETAPA = "endireitar"
SUFIXO = "_endireitada"
JPEG_QUALIDADE = 95
DPI_LEITOR = 150  # dpi padrão do leitor (ler_laudos.py, pdftoppm -r 150)
DPI_PREVIAS = DPI_LEITOR  # a prévia mostra o que o modelo vê

DESCRICAO_METODO = (
    "Acha os quatro cantos da folha só pelos pixels (bordas nítidas com papel claro dentro e mesa escura fora, "
    "retas de Hough, escolha do quadrilátero com borda confirmada nos quatro lados, refino de cada lado na "
    "resolução original) e projeta a folha num retângulo em pé, na proporção A4 (210 x 297), por homografia com "
    "interpolação bicúbica. O tamanho de saída sai dos lados achados, sem aumentar a resolução. Sem confiança, a "
    "página fica como estava. Não corrige luz, sombra, cor nem nitidez."
)
EMBRULHO = (
    "Cada página endireitada vira uma página de PDF só de imagem (JPEG colorido, qualidade 95, 4:4:4), com a "
    "proporção da imagem endireitada e a mesma altura de página da origem. Página não endireitada mantém o JPEG e "
    "o tamanho de página da origem."
)


def codificar_jpeg(img_bgr: np.ndarray) -> bytes:
    buf = io.BytesIO()
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    Image.fromarray(rgb, "RGB").save(buf, format="JPEG", quality=JPEG_QUALIDADE, optimize=False,
                                     progressive=False, subsampling=0)
    return buf.getvalue()


def embrulhar_pdf(paginas: list[tuple[bytes, float, float]], destino: Path, titulo: str, assunto: str) -> None:
    """PDF só de imagem, uma página por JPEG, sem datas nem identificador novo (mesma entrada, mesmos bytes)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    for dados, largura_pt, altura_pt in paginas:
        pg = doc.new_page(width=largura_pt, height=altura_pt)
        pg.insert_image(pg.rect, stream=dados, keep_proportion=False)
    doc.set_metadata({
        "title": titulo, "author": "", "subject": assunto, "keywords": "",
        "creator": "endireitar_lote.py", "producer": "PyMuPDF", "creationDate": "", "modDate": "",
    })
    doc.save(str(destino), garbage=3, deflate=True, no_new_id=True)
    doc.close()


def impressoes(pasta: Path) -> dict[str, str]:
    arquivos = sorted((pasta / "laudos").glob("*.pdf")) + sorted((pasta / "verdade").glob("*.json"))
    return {f"{p.parent.name}/{p.name}": sha256_arquivo(p) for p in arquivos}


def registro_da_origem(origem: Path) -> str | None:
    """Identificador do registro (poc/testes/lotes/*.json) cujos PDFs e verdades batem com a origem."""
    if not REGISTROS.is_dir():
        return None
    for reg_caminho in sorted(REGISTROS.glob("*.json")):
        reg = ler_json(reg_caminho)
        try:
            if all(sha256_arquivo(origem / "laudos" / f"{d['id']}.pdf") == d["pdf_sha256"]
                   and sha256_arquivo(origem / "verdade" / f"{d['id']}.json") == d["verdade_sha256"]
                   for d in reg["documentos"]) and len(reg["documentos"]) == len(list((origem / "verdade").glob("*.json"))):
                return reg["lote"]
        except (FileNotFoundError, KeyError):
            continue
    return None


def endireitar_documento(origem_pdf: Path, destino_pdf: Path, doc_id: str, condicao_nova: str) -> dict:
    """Endireita cada página do PDF. Devolve os parâmetros da etapa (sem o registro na verdade)."""
    sha_origem = sha256_arquivo(origem_pdf)
    paginas_pdf: list[tuple[bytes, float, float]] = []
    relatos: list[dict] = []
    pdf = fitz.open(origem_pdf)
    try:
        pagina_pt = [round(pdf[0].rect.width, 2), round(pdf[0].rect.height, 2)]
        for numero, pagina in enumerate(pdf, start=1):
            imagens = pagina.get_images(full=True)
            if len(imagens) != 1:
                raise SystemExit(f"{doc_id} p{numero}: esperava uma imagem por página, achei {len(imagens)}")
            info = pdf.extract_image(imagens[0][0])
            if info.get("ext") not in ("jpeg", "jpg"):
                raise SystemExit(f"{doc_id} p{numero}: imagem embutida não é JPEG ({info.get('ext')})")
            dados = info["image"]
            foto = cv2.imdecode(np.frombuffer(dados, np.uint8), cv2.IMREAD_COLOR)
            if foto is None:
                raise SystemExit(f"{doc_id} p{numero}: não consegui decodificar a imagem embutida")
            saida, relato = endireitar(foto)
            altura_pt = pagina.rect.height
            altura_leitor_px = altura_pt / 72.0 * DPI_LEITOR
            leitura = None
            if relato["endireitou"]:
                h, w = saida.shape[:2]
                largura_pt = round(altura_pt * w / h, 2)
                paginas_pdf.append((codificar_jpeg(saida), largura_pt, altura_pt))
                jpeg = {"recodificado": True, "qualidade": JPEG_QUALIDADE, "subamostragem": "4:4:4"}
                # Efeito colateral: a folha passa a ocupar a página inteira na imagem do leitor.
                leitura = {"antes": round(relato["altura_media_px"] * altura_leitor_px / foto.shape[0], 1),
                           "depois": round(altura_leitor_px, 1),
                           "ampliacao_do_leitor_sobre_a_imagem": round(altura_leitor_px / h, 3)}
            else:
                largura_pt = pagina.rect.width
                paginas_pdf.append((dados, largura_pt, altura_pt))
                jpeg = {"recodificado": False, "observacao": "JPEG da origem, byte a byte"}
            relatos.append({
                "pagina": numero,
                "endireitou": relato["endireitou"],
                "motivo": relato["motivo"],
                "confianca": relato["confianca"],
                "cantos_px": relato["cantos_px"],
                "imagem_entrada_px": relato["imagem_entrada_px"],
                "imagem_saida_px": relato["imagem_saida_px"],
                "pagina_pdf_pt": [round(largura_pt, 2), round(altura_pt, 2)],
                "jpeg": jpeg,
                "altura_folha_na_leitura_150dpi_px": leitura,
                "medidas": {k: relato[k] for k in ("lados", "largura_media_px", "altura_media_px", "proporcao_medida",
                                                   "area_fracao", "angulos_cantos_graus") if k in relato},
            })
        n_paginas = len(pdf)
    finally:
        pdf.close()

    embrulhar_pdf(paginas_pdf, destino_pdf, titulo=doc_id,
                  assunto=f"{FRASE_RODAPE}. Condição de imagem: {condicao_nova}.")
    return {
        "condicao": condicao_nova,
        "tipo": "imagem",
        "versao_etapa": VERSAO,
        "sorteio": "nenhum: o endireitamento é determinístico e só usa os pixels da página",
        "metodo": DESCRICAO_METODO,
        "limites": dict(LIMITES),
        "proporcao_saida": "A4, largura/altura = 210/297 = " + f"{PROPORCAO_A4:.5f}",
        "origem": {"arquivo": origem_pdf.name, "sha256": sha_origem, "paginas": n_paginas, "pagina_pt": pagina_pt},
        "saida": {"arquivo": destino_pdf.name, "paginas": len(paginas_pdf), "embrulho": EMBRULHO},
        "paginas_endireitadas": sum(r["endireitou"] for r in relatos),
        "paginas": relatos,
    }


def gerar_previas(pasta: Path, documentos: list[dict]) -> int:
    destino = pasta / "previas"
    destino.mkdir(parents=True, exist_ok=True)
    feitas = 0
    for d in documentos:
        pdf = fitz.open(pasta / "laudos" / f"{d['id']}.pdf")
        for numero, pagina in enumerate(pdf, start=1):
            pagina.get_pixmap(dpi=DPI_PREVIAS).save(destino / f"{d['id']}_{d['laboratorio_id']}_p{numero}.png")
            feitas += 1
        pdf.close()
    return feitas


def endireitar_condicao(condicao: str, limpar: bool) -> None:
    origem = LOTES / condicao
    nova = condicao + SUFIXO
    pasta = LOTES / nova
    if not (origem / "lote.json").exists() or not (origem / "verdade").is_dir() or not (origem / "laudos").is_dir():
        raise SystemExit(f"Origem inválida: {origem} precisa ter lote.json, verdade/ e laudos/.")
    if condicao.endswith(SUFIXO):
        raise SystemExit(f"Recusado: {condicao} já é uma condição endireitada.")
    if pasta.exists() and any(pasta.iterdir()):
        if not limpar:
            raise SystemExit(f"Recusado: {pasta} já existe. Use --limpar para gerar de novo.")
        limpar_pasta_de_lote(pasta)

    antes = impressoes(origem)
    lote_registrado = registro_da_origem(origem)
    print(f"Condição {condicao} -> {pasta}" + (f" (origem registrada como {lote_registrado})" if lote_registrado else ""))
    lote_origem = ler_json(origem / "lote.json")
    inicio = time.perf_counter()
    resumo_docs, sem_mexer, leituras = [], [], []
    total_paginas = total_endireitadas = 0
    for caminho in sorted((origem / "verdade").glob("*.json")):
        verdade = ler_json(caminho)
        doc = verdade["documento"]
        parametros = endireitar_documento(origem / "laudos" / f"{doc['id']}.pdf", pasta / "laudos" / f"{doc['id']}.pdf",
                                          doc["id"], nova)
        nova_verdade = registrar_etapa(verdade, NOME_ETAPA, parametros)
        escrever_json(pasta / "verdade" / f"{doc['id']}.json", nova_verdade)
        total_paginas += parametros["saida"]["paginas"]
        total_endireitadas += parametros["paginas_endireitadas"]
        for p in parametros["paginas"]:
            if not p["endireitou"]:
                sem_mexer.append({"documento": doc["id"], "pagina": p["pagina"], "motivo": p["motivo"]})
            elif p["altura_folha_na_leitura_150dpi_px"]:
                leituras.append(p["altura_folha_na_leitura_150dpi_px"])
        resumo_docs.append({"id": doc["id"], "paginas": parametros["saida"]["paginas"],
                            "paginas_endireitadas": parametros["paginas_endireitadas"],
                            "pdf_sha256": sha256_arquivo(pasta / "laudos" / f"{doc['id']}.pdf"),
                            "origem_pdf_sha256": parametros["origem"]["sha256"]})
        confs = ", ".join(f"{p['confianca']:.2f}" for p in parametros["paginas"])
        print(f"  {nova:24} {doc['id']}  {parametros['paginas_endireitadas']}/{parametros['saida']['paginas']} "
              f"endireitadas  confiança {confs}")

    (pasta / "fichas").mkdir(parents=True, exist_ok=True)
    for ficha in sorted((origem / "fichas").glob("*.json")):
        shutil.copyfile(ficha, pasta / "fichas" / ficha.name)

    var_origem = lote_origem.get("variacao", {})
    por_id = {d["id"]: d for d in resumo_docs}
    lote = {k: v for k, v in lote_origem.items() if k != "documentos"}
    lote["variacao"] = {
        "condicao": nova,
        "deriva_de": condicao,
        "descricao": (f"As mesmas fotos de {condicao}, endireitadas por código antes da leitura: a folha achada na "
                      "foto é projetada num retângulo em pé, na proporção A4. Só geometria."),
        "tipo": "imagem",
        "semente": var_origem.get("semente"),
        "derivacao_da_semente": (f"A semente é a de {condicao}; o endireitamento não sorteia nada e não usa a "
                                 "semente."),
        "unica_mudanca": (f"Endireitamento por código (poc/preparo/endireitar.py, versão {VERSAO}). Fora isso, tudo "
                          f"igual a {condicao}: mesmas fotos, mesma luz, sombra, cor e nitidez, mesmos laudos. Ver "
                          "efeito_na_leitura: a escala da folha na imagem do modelo muda junto."),
        "conteudo": ("Os mesmos laudos da origem: itens, paciente e datas iguais. Só muda a geometria da imagem; a "
                     "verdade ganha a etapa \"endireitar\" em documento.etapas (contrato de base.py), com o relato "
                     "de cada página."),
        "metodo": DESCRICAO_METODO,
        "embrulho": EMBRULHO,
        "limites": dict(LIMITES),
        "resultado": {"paginas": total_paginas, "endireitadas": total_endireitadas,
                      "sem_mexer": len(sem_mexer), "paginas_sem_mexer": sem_mexer},
        "efeito_na_leitura": None if not leituras else {
            "descricao": ("Efeito colateral do endireitamento, não é correção de imagem: a folha passa a ocupar a "
                          f"página inteira e a mesa sai do quadro. Lida a {DPI_LEITOR} dpi, a folha fica maior na "
                          "imagem que o modelo recebe, sem detalhe novo (o leitor amplia a imagem endireitada). "
                          "Quem comparar com a condição de origem precisa saber que mudaram juntas a geometria e a "
                          "escala da folha na imagem do modelo."),
            "altura_folha_px_antes": {"media": round(float(np.mean([x["antes"] for x in leituras])), 1),
                                      "minima": min(x["antes"] for x in leituras),
                                      "maxima": max(x["antes"] for x in leituras)},
            "altura_folha_px_depois": leituras[0]["depois"],
            "ampliacao_do_leitor_sobre_a_imagem": {
                "minima": min(x["ampliacao_do_leitor_sobre_a_imagem"] for x in leituras),
                "maxima": max(x["ampliacao_do_leitor_sobre_a_imagem"] for x in leituras)},
        },
        "origem": {"pasta": f"{LOTES.name}/{condicao}", "condicao": condicao, "lote_registrado": lote_registrado,
                   "documentos": len(resumo_docs)},
        "variacao_de_origem": var_origem,
        "ambiente": {
            "python": platform.python_version(), "PyMuPDF": fitz.VersionBind, "opencv": cv2.__version__,
            "numpy": np.__version__, "Pillow": PIL.__version__,
        },
    }
    lote["documentos"] = [{**{k: v for k, v in d.items() if k not in ("pdf_sha256", "origem_pdf_sha256")},
                           **{k: v for k, v in por_id[d["id"]].items() if k != "id"},
                           "lote_amostra_pdf_sha256": d.get("origem_pdf_sha256")}
                          for d in lote_origem["documentos"]]
    escrever_json(pasta / "lote.json", lote)
    docs = [ler_json(p)["documento"] for p in sorted((origem / "verdade").glob("*.json"))]
    n_previas = gerar_previas(pasta, docs)
    print(f"  {nova}: {total_endireitadas} de {total_paginas} páginas endireitadas, {len(sem_mexer)} sem mexer, "
          f"{n_previas} prévias, {time.perf_counter() - inicio:.1f} s")
    for s in sem_mexer:
        print(f"    sem mexer: {s['documento']} p{s['pagina']}: {s['motivo']}")

    depois = impressoes(origem)
    if antes != depois:
        raise SystemExit(f"ERRO: arquivos da origem mudaram durante o endireitamento: "
                         f"{sorted(k for k in set(antes) | set(depois) if antes.get(k) != depois.get(k))}")
    print(f"  Origem intacta: {len(antes)} arquivos com o mesmo SHA-256 antes e depois.")


def main() -> None:
    configurar_console()
    ap = argparse.ArgumentParser(description="Endireita as fotos de um lote difícil e grava <condição>_endireitada.")
    ap.add_argument("--condicoes", default="foto_forte,foto_leve", help="lista separada por vírgula")
    ap.add_argument("--limpar", action="store_true", help="apaga o lote endireitado anterior, se for um lote gerado")
    ap.add_argument("--pasta", default="lotes_dificeis", help="pasta das condições, dentro do gerador (padrão: lotes_dificeis)")
    args = ap.parse_args()
    global LOTES
    LOTES = GERADOR / args.pasta
    for condicao in [c.strip() for c in args.condicoes.split(",") if c.strip()]:
        endireitar_condicao(condicao, args.limpar)


if __name__ == "__main__":
    main()
