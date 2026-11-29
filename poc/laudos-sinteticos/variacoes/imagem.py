"""Ferramentas comuns às etapas de imagem (escaneado e foto de celular).

Uma etapa de imagem não muda nada do que está impresso: lê o PDF limpo, transforma cada página
em imagem, degrada a imagem e embrulha o resultado num PDF só de imagem, com uma imagem JPEG
por página, o mesmo número de páginas e o mesmo nome de arquivo. A verdade sai igual, com a
etapa anotada em documento.etapas junto com todos os parâmetros usados e o SHA-256 do PDF de
origem.

Determinismo: aplicar_etapas (base.py) cria um random.Random a partir de
"<semente>:<documento>:<etapa>". Todos os parâmetros saem dele, já arredondados, e só então são
usados; assim o valor anotado é exatamente o valor aplicado. O que é aleatório em grande número
(ruído de cada pixel, textura da mesa, forma irregular das manchas, posição dos pontos de
sujeira) vem de um gerador do numpy cuja semente também sai desse random.Random e fica anotada
em semente_ruido.
"""
from __future__ import annotations

import hashlib
import io
import math
import random
from pathlib import Path

import cv2
import fitz  # PyMuPDF
import numpy as np
from PIL import Image

from nucleo import FRASE_RODAPE

from .base import DocumentoGerado, registrar_etapa

VERSAO_ETAPAS_IMAGEM = "1"
PT_POR_MM = 72.0 / 25.4


# ---------------------------------------------------------------- sorteio

def uniforme(rng: random.Random, faixa, casas: int = 3) -> float:
    a, b = faixa
    return round(rng.uniform(a, b), casas)


def inteiro(rng: random.Random, faixa) -> int:
    a, b = faixa
    return rng.randint(a, b)


def com_sinal(rng: random.Random, faixa, casas: int = 3) -> float:
    """Sorteia o módulo dentro da faixa e o sinal à parte, meio a meio."""
    modulo = uniforme(rng, faixa, casas)
    return modulo if rng.random() < 0.5 else -modulo


def gerador_de_ruido(rng: random.Random) -> tuple[np.random.Generator, int]:
    semente = rng.getrandbits(63)
    return np.random.default_rng(semente), semente


def faixas_para_json(faixas: dict) -> dict:
    """Tuplas viram listas, para o lote.json registrar as faixas como foram usadas."""
    def conv(v):
        if isinstance(v, dict):
            return {k: conv(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [conv(x) for x in v]
        return v
    return conv(faixas)


# ---------------------------------------------------------------- arquivos e imagem

def sha256_arquivo(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def rasterizar(pagina: fitz.Page, dpi: float, cinza: bool) -> np.ndarray:
    """Página do PDF em matriz uint8: (altura, largura) em cinza ou (altura, largura, 3) em RGB."""
    zoom = dpi / 72.0
    pix = pagina.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY if cinza else fitz.csRGB, alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    return arr[:, :, 0].copy() if cinza else arr.copy()


def caixa_do_conteudo_pt(pagina: fitz.Page) -> tuple[float, float, float, float]:
    """Retângulo, em pontos, que contém toda a tinta da página e todas as palavras do texto."""
    cinza = rasterizar(pagina, 144, cinza=True)
    ys, xs = np.nonzero(cinza < 235)
    x0, y0 = xs.min() / 2.0, ys.min() / 2.0
    x1, y1 = (xs.max() + 1) / 2.0, (ys.max() + 1) / 2.0
    for p in pagina.get_text("words"):
        x0, y0, x1, y1 = min(x0, p[0]), min(y0, p[1]), max(x1, p[2]), max(y1, p[3])
    return float(x0), float(y0), float(x1), float(y1)


def para_uint8(img: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(img * 255.0), 0, 255).astype(np.uint8)


def codificar_jpeg(img: np.ndarray, qualidade: int) -> bytes:
    """JPEG sem otimização nem modo progressivo; cor com subamostragem 4:2:0, como no celular."""
    buf = io.BytesIO()
    if img.ndim == 2:
        Image.fromarray(img, "L").save(buf, format="JPEG", quality=int(qualidade), optimize=False, progressive=False)
    else:
        Image.fromarray(img, "RGB").save(buf, format="JPEG", quality=int(qualidade), optimize=False,
                                         progressive=False, subsampling=2)
    return buf.getvalue()


def embrulhar_pdf(paginas: list[tuple[bytes, float, float]], destino: Path, titulo: str, assunto: str) -> None:
    """Grava um PDF só de imagem: uma página por JPEG, imagem ocupando a página inteira.

    O JPEG entra no PDF como está (filtro DCTDecode, sem recompressão). Sem datas nos
    metadados e sem identificador novo, para que a mesma entrada dê os mesmos bytes.
    """
    destino.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    for dados, largura_pt, altura_pt in paginas:
        pg = doc.new_page(width=largura_pt, height=altura_pt)
        pg.insert_image(pg.rect, stream=dados, keep_proportion=False)
    doc.set_metadata({
        "title": titulo, "author": "", "subject": assunto, "keywords": "",
        "creator": "gerar_variacoes.py", "producer": "PyMuPDF", "creationDate": "", "modDate": "",
    })
    doc.save(str(destino), garbage=3, deflate=True, no_new_id=True)
    doc.close()


# ---------------------------------------------------------------- campos de luz

def rampa(largura: int, altura: int, direcao_graus: float) -> np.ndarray:
    """Vale 0 num lado da imagem e 1 no lado oposto, ao longo da direção dada."""
    t = math.radians(direcao_graus)
    escala = max(largura, altura)
    x = (np.arange(largura, dtype=np.float32)[None, :] - largura / 2) / escala
    y = (np.arange(altura, dtype=np.float32)[:, None] - altura / 2) / escala
    proj = x * math.cos(t) + y * math.sin(t)
    return (proj - proj.min()) / max(float(proj.max() - proj.min()), 1e-6)


# ---------------------------------------------------------------- base das etapas

class EtapaImagem:
    """Base das etapas de imagem. A subclasse define sortear_documento e processar_pagina.

    nome   condição (escaneado_leve, foto_forte...). Entra na derivação da semente.
    faixas faixas de sorteio da condição, gravadas também no lote.json.
    """

    tipo = "imagem"
    embrulho = ""

    def __init__(self, nome: str, faixas: dict, semente: int):
        self.nome = nome
        self.faixas = faixas
        self.semente = semente

    def sortear_documento(self, rng: random.Random) -> dict:
        raise NotImplementedError

    def processar_pagina(self, pagina: fitz.Page, doc: dict, rng: random.Random,
                         ruido: np.random.Generator) -> tuple[np.ndarray, float, float, dict]:
        """Devolve (imagem uint8, largura da página em pontos, altura em pontos, parâmetros da página)."""
        raise NotImplementedError

    def aplicar(self, entrada: DocumentoGerado, pasta_saida: Path, rng: random.Random) -> list[DocumentoGerado]:
        doc_id = entrada.verdade["documento"]["id"]
        derivacao = f"{self.semente}:{doc_id}:{self.nome}"
        # Prova de que o rng recebido é mesmo o derivado da semente anotada (antes de qualquer sorteio).
        if rng.getstate() != random.Random(derivacao).getstate():
            raise ValueError(f"{doc_id}: o gerador recebido não corresponde a {derivacao!r}")

        origem = Path(entrada.arquivo).resolve()
        destino = (Path(pasta_saida) / origem.name).resolve()
        if destino == origem:
            raise ValueError(f"Recusado: a saída {destino} sobrescreveria o PDF de origem.")
        sha_origem = sha256_arquivo(origem)

        params_doc = self.sortear_documento(rng)
        ruido, semente_ruido = gerador_de_ruido(rng)
        paginas_pdf: list[tuple[bytes, float, float]] = []
        params_paginas: list[dict] = []
        pdf = fitz.open(origem)
        try:
            pagina_origem_pt = [round(pdf[0].rect.width, 2), round(pdf[0].rect.height, 2)]
            for numero, pagina in enumerate(pdf, start=1):
                img, largura_pt, altura_pt, params = self.processar_pagina(pagina, params_doc, rng, ruido)
                paginas_pdf.append((codificar_jpeg(img, params_doc["jpeg_qualidade"]), largura_pt, altura_pt))
                params_paginas.append({"pagina": numero, "imagem_px": [int(img.shape[1]), int(img.shape[0])],
                                       "pagina_pdf_pt": [round(largura_pt, 2), round(altura_pt, 2)], **params})
            n_paginas = len(pdf)
        finally:
            pdf.close()

        embrulhar_pdf(paginas_pdf, destino, titulo=doc_id,
                      assunto=f"{FRASE_RODAPE}. Condição de imagem: {self.nome}.")
        parametros = {
            "condicao": self.nome,
            "tipo": self.tipo,
            "versao_etapa": VERSAO_ETAPAS_IMAGEM,
            "semente": self.semente,
            "semente_derivada": derivacao,
            "semente_ruido": semente_ruido,
            "origem": {"arquivo": origem.name, "sha256": sha_origem, "paginas": n_paginas, "pagina_pt": pagina_origem_pt},
            "saida": {"arquivo": destino.name, "paginas": len(paginas_pdf), "embrulho": self.embrulho},
            "documento": params_doc,
            "paginas": params_paginas,
        }
        return [DocumentoGerado(destino, registrar_etapa(entrada.verdade, self.nome, parametros))]
