"""Etapa foto de celular: cada página vira a foto de uma folha sobre a mesa, boa (leve) ou ruim
(forte). Só muda a aparência; o que está impresso continua igual.

Passos por página, nesta ordem:
  1. calcula onde ficam os quatro cantos da folha na foto: trapézio de perspectiva (vertical e
     horizontal), rotação, tamanho da folha na foto, posição e um tremor pequeno em cada canto;
     se algum canto ficaria a menos de 1,5% da borda da foto, a folha diminui até caber inteira;
  2. rasteriza a página em cor com o dobro da resolução que ela terá na foto, projeta a folha
     nos quatro cantos (homografia) numa foto com o dobro do tamanho e reduz pela média da área;
  3. mesa de fundo (textura sorteada pelo gerador de ruído) com a sombra fina da folha;
  4. luz: exposição, gradiente, vinheta e, no forte, uma faixa de sombra atravessando a folha;
     depois a cor da luz (ganho por canal RGB; no forte, amarelada);
  5. desfoque gaussiano, ruído do sensor e JPEG colorido com subamostragem 4:2:0.

A foto é sempre em retrato, proporção 3:4. Embrulho no PDF: o leitor (ler_laudos.py) só aceita
PDF, então cada foto vira uma página de PDF com a proporção da foto e a mesma altura da página
de origem (842,88 pontos). Lido a 150 dpi, cada página dá cerca de 1317 x 1756 pixels, perto
dos 1242 x 1756 da página A4 limpa; o detalhe real fica limitado pela resolução da foto.
"""
from __future__ import annotations

import math
import random

import cv2
import fitz  # PyMuPDF
import numpy as np

from .imagem import EtapaImagem, com_sinal, inteiro, para_uint8, rampa, rasterizar, uniforme

SUPERAMOSTRAGEM = 2
MARGEM_MINIMA_FRACAO = 0.015

MESAS = {
    "madeira_clara": {"cor_rgb": [0.70, 0.55, 0.38], "veios": 0.10},
    "madeira_escura": {"cor_rgb": [0.40, 0.27, 0.18], "veios": 0.12},
    "cinza_fosco": {"cor_rgb": [0.44, 0.45, 0.46], "veios": 0.0},
    "azul_acinzentado": {"cor_rgb": [0.32, 0.37, 0.43], "veios": 0.0},
}

FAIXAS = {
    "leve": {
        "descricao": ("Foto de celular boa: leve perspectiva, luz razoável e levemente desigual, um pouco de "
                      "mesa em volta da folha."),
        "lado_maior_px": [2000, 2400],
        "fracao_altura_papel": [0.84, 0.90],
        "angulo_graus": [0.5, 2.5],
        "trapezio_vertical": [0.02, 0.05],
        "trapezio_horizontal": [0.0, 0.02],
        "deslocamento_centro_fracao": [-0.02, 0.02],
        "tremor_cantos_fracao": 0.004,
        "mesas": sorted(MESAS),
        "papel_tom": [0.93, 0.97],
        "exposicao": [0.96, 1.03],
        "gradiente_luz": [0.04, 0.10],
        "gradiente_direcao_graus": [0.0, 360.0],
        "vinheta": [0.04, 0.10],
        "ganho_rgb": {"r": [0.99, 1.02], "g": [1.0, 1.0], "b": [0.94, 1.0]},
        "sombra": None,
        "desfoque_sigma_px": [0.35, 0.65],
        "ruido_sigma": [1.5, 3.0],
        "jpeg_qualidade": [85, 92],
    },
    "forte": {
        "descricao": ("Foto de celular ruim: folha girada vários graus, perspectiva forte, sombra atravessando a "
                      "página, desfoque leve, luz amarelada, mesa visível, resolução mais baixa."),
        "lado_maior_px": [1700, 1900],
        "fracao_altura_papel": [0.78, 0.85],
        "angulo_graus": [4.0, 9.0],
        "trapezio_vertical": [0.08, 0.15],
        "trapezio_horizontal": [0.02, 0.06],
        "deslocamento_centro_fracao": [-0.04, 0.04],
        "tremor_cantos_fracao": 0.008,
        "mesas": sorted(MESAS),
        "papel_tom": [0.90, 0.96],
        "exposicao": [0.88, 0.98],
        "gradiente_luz": [0.15, 0.28],
        "gradiente_direcao_graus": [0.0, 360.0],
        "vinheta": [0.10, 0.20],
        "ganho_rgb": {"r": [1.0, 1.04], "g": [0.90, 0.94], "b": [0.68, 0.78]},
        "sombra": {"ponto_na_folha_fracao": [0.25, 0.75], "angulo_graus": [0.0, 180.0],
                   "largura_fracao_da_folha": [0.18, 0.35], "borda_fracao_da_foto": [0.01, 0.03],
                   "multiplicador": [0.55, 0.70]},
        "desfoque_sigma_px": [0.45, 0.65],
        "ruido_sigma": [3.0, 5.0],
        "jpeg_qualidade": [68, 80],
    },
}


def cantos_da_folha(largura: int, altura: int, aspecto: float, fracao: float, angulo: float, kv: float,
                    kh: float, centro: list, tremor: list) -> np.ndarray:
    """Cantos da folha na foto, em pixels, na ordem: superior esquerdo, superior direito,
    inferior direito, inferior esquerdo (os mesmos cantos da página de origem)."""
    h = fracao * altura
    w = h * aspecto
    p = np.array([[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]], dtype=np.float64)
    p[0, 0] *= 1 - kv / 2
    p[1, 0] *= 1 - kv / 2
    p[2, 0] *= 1 + kv / 2
    p[3, 0] *= 1 + kv / 2
    p[0, 1] *= 1 - kh / 2
    p[3, 1] *= 1 - kh / 2
    p[1, 1] *= 1 + kh / 2
    p[2, 1] *= 1 + kh / 2
    t = math.radians(angulo)
    rot = np.array([[math.cos(t), math.sin(t)], [-math.sin(t), math.cos(t)]])
    p = p @ rot.T
    p[:, 0] += centro[0] * largura
    p[:, 1] += centro[1] * altura
    p += np.array(tremor, dtype=np.float64) * altura
    return p


def posicionar_folha(largura, altura, aspecto, fracao, angulo, kv, kh, centro, tremor):
    """Diminui a folha de 0,005 em 0,005 até os quatro cantos ficarem dentro da foto com margem."""
    margem = MARGEM_MINIMA_FRACAO * altura
    while True:
        p = np.round(cantos_da_folha(largura, altura, aspecto, fracao, angulo, kv, kh, centro, tremor), 2)
        folga = float(min(p[:, 0].min(), p[:, 1].min(), largura - p[:, 0].max(), altura - p[:, 1].max()))
        if folga >= margem:
            return p, fracao, round(folga, 1)
        if fracao <= 0.5:
            raise ValueError("a folha não cabe na foto nem ocupando metade da altura")
        fracao = round(fracao - 0.005, 3)


def gerar_mesa(largura: int, altura: int, tipo: str, ruido: np.random.Generator) -> np.ndarray:
    m = MESAS[tipo]
    media = cv2.resize(ruido.normal(0, 1, (8, 6)).astype(np.float32), (largura, altura), interpolation=cv2.INTER_CUBIC)
    fina = cv2.GaussianBlur(ruido.normal(0, 1, (altura, largura)).astype(np.float32), (0, 0), 1.2)
    lum = 1 + 0.05 * media + 0.04 * fina
    if m["veios"]:
        veios = cv2.resize(ruido.normal(0, 1, (max(altura // 5, 2), 4)).astype(np.float32), (largura, altura),
                           interpolation=cv2.INTER_CUBIC)
        lum += m["veios"] * veios
    return np.array(m["cor_rgb"], np.float32)[None, None, :] * lum[:, :, None]


def campo_da_sombra(largura: int, altura: int, ponto: list, angulo: float, largura_px: float,
                    borda_px: float, multiplicador: float) -> np.ndarray:
    """Faixa de sombra que passa pelo ponto, na direção dada, com bordas suaves (penumbra)."""
    t = math.radians(angulo)
    x = np.arange(largura, dtype=np.float32)[None, :] - ponto[0]
    y = np.arange(altura, dtype=np.float32)[:, None] - ponto[1]
    dist = np.abs(-x * math.sin(t) + y * math.cos(t))
    m = np.clip((largura_px / 2 - dist) / borda_px + 0.5, 0, 1)
    m = m * m * (3 - 2 * m)
    return 1 - (1 - multiplicador) * m


class EtapaFotoCelular(EtapaImagem):
    embrulho = ("A foto (JPEG colorido) vira uma página de PDF só de imagem, com a proporção da foto (3:4) e a "
                "mesma altura da página de origem, porque o leitor só aceita PDF e rasteriza com pdftoppm.")

    def __init__(self, nivel: str, semente: int):
        super().__init__(f"foto_{nivel}", FAIXAS[nivel], semente)
        self.nivel = nivel

    def sortear_documento(self, rng: random.Random) -> dict:
        f = self.faixas
        lado = inteiro(rng, f["lado_maior_px"])
        lado -= lado % 4
        return {
            "foto_px": [lado * 3 // 4, lado],
            "orientacao": "retrato, proporção 3:4",
            "superamostragem": SUPERAMOSTRAGEM,
            "mesa": rng.choice(f["mesas"]),
            "papel_tom": uniforme(rng, f["papel_tom"]),
            "ganho_rgb": [uniforme(rng, f["ganho_rgb"][c]) for c in "rgb"],
            "ruido_sigma": uniforme(rng, f["ruido_sigma"], 2),
            "jpeg_qualidade": inteiro(rng, f["jpeg_qualidade"]),
            "jpeg_subamostragem": "4:2:0",
        }

    def processar_pagina(self, pagina: fitz.Page, d: dict, rng: random.Random, ruido: np.random.Generator):
        f = self.faixas
        largura, altura = d["foto_px"]
        angulo = com_sinal(rng, f["angulo_graus"])
        fracao_sorteada = uniforme(rng, f["fracao_altura_papel"])
        kv = uniforme(rng, f["trapezio_vertical"])
        kv = kv if rng.random() < 0.75 else -kv  # quase sempre a borda de cima fica mais longe da câmera
        kh = com_sinal(rng, f["trapezio_horizontal"])
        centro = [round(0.5 + uniforme(rng, f["deslocamento_centro_fracao"], 4), 4),
                  round(0.5 + uniforme(rng, f["deslocamento_centro_fracao"], 4), 4)]
        j = f["tremor_cantos_fracao"]
        tremor = [[uniforme(rng, (-j, j), 4), uniforme(rng, (-j, j), 4)] for _ in range(4)]
        exposicao = uniforme(rng, f["exposicao"])
        gradiente = {"intensidade": uniforme(rng, f["gradiente_luz"]),
                     "direcao_graus": uniforme(rng, f["gradiente_direcao_graus"], 1)}
        vinheta = uniforme(rng, f["vinheta"])
        desfoque = uniforme(rng, f["desfoque_sigma_px"])
        sombra = None
        if f["sombra"]:
            s = f["sombra"]
            sombra = {
                "ponto_na_folha_fracao": [uniforme(rng, s["ponto_na_folha_fracao"]), uniforme(rng, s["ponto_na_folha_fracao"])],
                "angulo_graus": uniforme(rng, s["angulo_graus"], 1),
                "largura_fracao_da_folha": uniforme(rng, s["largura_fracao_da_folha"]),
                "borda_fracao_da_foto": uniforme(rng, s["borda_fracao_da_foto"]),
                "multiplicador": uniforme(rng, s["multiplicador"]),
            }

        largura_pt, altura_pt = pagina.rect.width, pagina.rect.height
        cantos, fracao, folga = posicionar_folha(largura, altura, largura_pt / altura_pt, fracao_sorteada,
                                                 angulo, kv, kh, centro, tremor)
        altura_folha_px = float((np.linalg.norm(cantos[3] - cantos[0]) + np.linalg.norm(cantos[2] - cantos[1])) / 2)
        dpi_efetivo = altura_folha_px / (altura_pt / 72.0)

        # Folha projetada com superamostragem e reduzida pela média da área.
        sup = d["superamostragem"]
        dpi_origem = int(math.ceil(sup * dpi_efetivo * 1.05))
        papel = rasterizar(pagina, dpi_origem, cinza=False)
        hs, ws = papel.shape[:2]
        origem = np.array([[0, 0], [ws, 0], [ws, hs], [0, hs]], dtype=np.float32)
        homog = cv2.getPerspectiveTransform(origem, (cantos * sup).astype(np.float32))
        papel_g = cv2.warpPerspective(papel, homog, (largura * sup, altura * sup), flags=cv2.INTER_LINEAR,
                                      borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
        masc_g = cv2.warpPerspective(np.full((hs, ws), 255, np.uint8), homog, (largura * sup, altura * sup),
                                     flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        del papel
        folha = cv2.resize(papel_g, (largura, altura), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        masc = cv2.resize(masc_g, (largura, altura), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        del papel_g, masc_g

        # Mesa com a sombra fina da folha (constantes fixas, iguais em todas as condições).
        mesa = gerar_mesa(largura, altura, d["mesa"], ruido)
        desloc = np.float32([[1, 0, 0.002 * altura], [0, 1, 0.003 * altura]])
        sombra_folha = cv2.GaussianBlur(cv2.warpAffine(masc, desloc, (largura, altura)), (0, 0), 0.004 * altura)
        mesa *= (1 - 0.35 * sombra_folha)[:, :, None]
        cena = folha * d["papel_tom"] + (1 - masc)[:, :, None] * mesa  # a folha já vem multiplicada pela máscara

        # Luz.
        luz = exposicao * (1 - gradiente["intensidade"] * rampa(largura, altura, gradiente["direcao_graus"]))
        xx = (np.arange(largura, dtype=np.float32)[None, :] - largura / 2) / (largura / 2)
        yy = (np.arange(altura, dtype=np.float32)[:, None] - altura / 2) / (altura / 2)
        luz = luz * (1 - vinheta * (xx ** 2 + yy ** 2) / 2)
        if sombra:
            unit = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32)
            h_unit = cv2.getPerspectiveTransform(unit, cantos.astype(np.float32))
            u, v = sombra["ponto_na_folha_fracao"]
            pt = h_unit @ np.array([u, v, 1.0])
            ponto = [round(float(pt[0] / pt[2]), 1), round(float(pt[1] / pt[2]), 1)]
            largura_px = round(sombra["largura_fracao_da_folha"] * altura_folha_px, 1)
            borda_px = round(sombra["borda_fracao_da_foto"] * altura, 1)
            sombra.update({"ponto_px": ponto, "largura_px": largura_px, "borda_px": borda_px})
            luz = luz * campo_da_sombra(largura, altura, ponto, sombra["angulo_graus"], largura_px, borda_px,
                                        sombra["multiplicador"])
        cena *= luz[:, :, None] * np.array(d["ganho_rgb"], np.float32)[None, None, :]

        cena = cv2.GaussianBlur(cena, (0, 0), desfoque)
        cena = cena + ruido.normal(0.0, d["ruido_sigma"] / 255.0, cena.shape).astype(np.float32)

        params = {
            "angulo_graus": angulo,
            "fracao_altura_papel_sorteada": fracao_sorteada,
            "fracao_altura_papel": fracao,
            "trapezio_vertical": kv,
            "trapezio_horizontal": kh,
            "centro_fracao": centro,
            "tremor_cantos_fracao": tremor,
            "cantos_papel_px": cantos.tolist(),
            "folga_minima_folha_px": folga,
            "dpi_efetivo_folha": round(dpi_efetivo, 1),
            "dpi_rasterizacao_origem": dpi_origem,
            "exposicao": exposicao,
            "gradiente_luz": gradiente,
            "vinheta": vinheta,
            "sombra": sombra,
            "desfoque_sigma_px": desfoque,
        }
        altura_pdf = altura_pt
        largura_pdf = round(altura_pt * largura / altura, 2)
        return para_uint8(cena), largura_pdf, altura_pdf, params
