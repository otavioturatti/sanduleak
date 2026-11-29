"""Etapa escaneado: o PDF limpo vira a saída de um escâner bom (leve) ou de um escâner ruim ou
cópia de cópia (forte). Só muda a aparência; o que está impresso continua igual.

Passos por página, nesta ordem:
  1. rasteriza a página em tons de cinza com o dobro do dpi do escâner (superamostragem);
  2. gira a folha em torno do centro, aplica a escala e o deslocamento;
  3. só no modo quase_pb (cópia de cópia): binariza com curva íngreme ainda na resolução
     interna, como a copiadora faz, antes do escaneamento final. Binarizar depois de reduzir
     apagava vírgulas decimais e dois-pontos, que a 150 dpi já chegam cinza-claro;
  4. reduz para o dpi do escâner pela média da área de cada pixel; onde a folha não cobre o
     vidro aparece a tampa do escâner, com uma sombra fina na borda da folha; desfoque da óptica;
  5. iluminação desigual e manchas no papel (multiplicam o tom);
  6. níveis de tom: o branco do papel vira "branco" e o preto da tinta vira "preto" (no modo
     baixo_contraste os dois ficam próximos);
  7. riscos verticais (sujeira no vidro ou no cilindro: mesma posição em todas as páginas) e
     pontos de sujeira, só longe do texto, para nunca parecerem vírgula ou ponto;
  8. ruído gaussiano e compressão JPEG em tons de cinza.

Convenção da geometria, em pontos da página: a folha gira angulo_graus em torno do centro da
página (positivo é anti-horário na imagem), é multiplicada por escala e deslocada
deslocamento_mm. A matriz é a mesma de cv2.getRotationMatrix2D. Se a folha girada deixaria
algum conteúdo a menos de 2 mm da borda da imagem, a escala diminui de 0,002 em 0,002 até caber
(como a redução de uma copiadora); escala_sorteada e escala ficam anotadas.
"""
from __future__ import annotations

import math
import random

import cv2
import fitz  # PyMuPDF
import numpy as np

from .imagem import (EtapaImagem, PT_POR_MM, caixa_do_conteudo_pt, com_sinal, inteiro, para_uint8, rampa,
                     rasterizar, uniforme)

MARGEM_MINIMA_MM = 2.0
SUPERAMOSTRAGEM = 2

FAIXAS = {
    "leve": {
        "descricao": "Escâner bom: 300 dpi, tons de cinza, inclinação de até 1 grau, ruído e compressão leves.",
        "dpi": 300,
        "angulo_graus": [0.2, 1.0],
        "deslocamento_mm": [-1.5, 1.5],
        "escala": [1.0, 1.0],
        "desfoque_sigma_px": [0.35, 0.6],
        "tom": {"cinza": {"branco": [0.93, 0.97], "preto": [0.05, 0.12]}},
        "iluminacao_variacao": [0.0, 0.03],
        "iluminacao_direcao_graus": [0.0, 360.0],
        "ruido_sigma": [1.5, 3.0],
        "jpeg_qualidade": [80, 90],
        "tampa_tom": [0.90, 0.96],
        "sombra_borda": [0.05, 0.15],
        "riscos_por_documento": [0, 0],
        "manchas_por_pagina": [0, 0],
        "sujeira_pontos_por_pagina": [0, 0],
    },
    "forte": {
        "descricao": ("Escâner ruim ou cópia de cópia: 150 dpi, baixo contraste ou quase preto e branco, ruído, "
                      "inclinação de até 3 graus, manchas ou riscos leves, JPEG agressivo."),
        "dpi": 150,
        "angulo_graus": [1.0, 3.0],
        "deslocamento_mm": [-3.0, 3.0],
        "escala": [0.96, 1.0],
        "desfoque_sigma_px": [0.45, 0.75],
        "tom": {
            "baixo_contraste": {"branco": [0.78, 0.86], "preto": [0.30, 0.40]},
            "quase_pb": {"limiar": [0.52, 0.64], "largura": [0.10, 0.16], "branco": [0.90, 0.96], "preto": [0.03, 0.10]},
        },
        "iluminacao_variacao": [0.04, 0.10],
        "iluminacao_direcao_graus": [0.0, 360.0],
        "ruido_sigma": [5.0, 9.0],
        "jpeg_qualidade": [30, 45],
        "tampa_tom": [0.78, 0.90],
        "sombra_borda": [0.20, 0.45],
        "riscos_por_documento": [0, 2],
        "risco_x_fracao": [0.05, 0.95],
        "risco_inicio_fracao": [0.0, 0.3],
        "risco_fim_fracao": [0.7, 1.0],
        "risco_largura_px": [1, 2],
        "risco_intensidade": [0.10, 0.20],
        "manchas_por_pagina": [0, 2],
        "mancha_centro_fracao": [0.1, 0.9],
        "mancha_raio_mm": [12.0, 35.0],
        "mancha_angulo_graus": [0.0, 180.0],
        "mancha_intensidade": [0.05, 0.12],
        "sujeira_pontos_por_pagina": [15, 45],
        "sujeira_raio_px": [0.6, 1.3],
        "sujeira_intensidade": [0.4, 0.8],
        "sujeira_distancia_texto_mm": 3.0,
    },
}


def afim_pagina(largura_pt: float, altura_pt: float, angulo_graus: float, escala: float,
                dx_mm: float, dy_mm: float) -> np.ndarray:
    """Matriz 2x3 em pontos da página (mesma forma de cv2.getRotationMatrix2D, mais o deslocamento)."""
    cx, cy = largura_pt / 2.0, altura_pt / 2.0
    t = math.radians(angulo_graus)
    a, b = escala * math.cos(t), escala * math.sin(t)
    return np.array([
        [a, b, (1 - a) * cx - b * cy + dx_mm * PT_POR_MM],
        [-b, a, b * cx + (1 - a) * cy + dy_mm * PT_POR_MM],
    ], dtype=np.float64)


def folga_minima_pt(matriz: np.ndarray, caixa: tuple, largura_pt: float, altura_pt: float) -> float:
    x0, y0, x1, y1 = caixa
    cantos = np.array([[x0, y0, 1], [x1, y0, 1], [x1, y1, 1], [x0, y1, 1]], dtype=np.float64) @ matriz.T
    return float(min(cantos[:, 0].min(), cantos[:, 1].min(),
                     largura_pt - cantos[:, 0].max(), altura_pt - cantos[:, 1].max()))


def ajustar_escala(caixa, largura_pt, altura_pt, angulo, escala, dx_mm, dy_mm) -> tuple[float, float]:
    """Reduz a escala até todo o conteúdo ficar a pelo menos MARGEM_MINIMA_MM da borda da imagem."""
    while True:
        folga = folga_minima_pt(afim_pagina(largura_pt, altura_pt, angulo, escala, dx_mm, dy_mm), caixa, largura_pt, altura_pt)
        if folga >= MARGEM_MINIMA_MM * PT_POR_MM:
            return escala, round(folga / PT_POR_MM, 2)
        if escala <= 0.8:
            raise ValueError("o conteúdo não cabe na imagem nem com escala 0,8")
        escala = round(escala - 0.002, 3)


def para_pixels(matriz_pt: np.ndarray, kx: float, ky: float) -> np.ndarray:
    k = np.array([[kx, 0, 0], [0, ky, 0], [0, 0, 1]], dtype=np.float64)
    m3 = np.vstack([matriz_pt, [0, 0, 1]])
    return (k @ m3 @ np.linalg.inv(k))[:2]


def forma_da_mancha(largura: int, altura: int, mancha: dict, dpi: int, ruido: np.random.Generator) -> np.ndarray:
    """Mancha elíptica de borda irregular, mais escura no anel da borda, como mancha de café seca."""
    px_mm = dpi / 25.4
    cx, cy = mancha["centro_fracao"][0] * largura, mancha["centro_fracao"][1] * altura
    rx, ry = mancha["raio_mm"][0] * px_mm, mancha["raio_mm"][1] * px_mm
    t = math.radians(mancha["angulo_graus"])
    yy, xx = np.mgrid[0:altura, 0:largura].astype(np.float32)
    u = (xx - cx) * math.cos(t) + (yy - cy) * math.sin(t)
    v = -(xx - cx) * math.sin(t) + (yy - cy) * math.cos(t)
    r = np.sqrt((u / rx) ** 2 + (v / ry) ** 2)
    irregular = cv2.resize(ruido.normal(0, 1, (6, 6)).astype(np.float32), (largura, altura), interpolation=cv2.INTER_CUBIC)
    r = r * (1 + 0.18 * irregular)
    corpo = 0.65 * np.exp(-0.5 * (r / 0.7) ** 2)
    anel = 0.45 * np.exp(-0.5 * ((r - 1.0) / 0.06) ** 2)
    return np.clip(corpo + anel, 0, 1).astype(np.float32)


def pontos_de_sujeira(tinta: np.ndarray, sujeira: dict, dpi: int, ruido: np.random.Generator) -> tuple[np.ndarray, int]:
    """Pontos escuros pequenos, sorteados só onde não há tinta num raio de distancia_texto_mm."""
    altura, largura = tinta.shape
    dist = max(1, round(sujeira["distancia_texto_mm"] * dpi / 25.4))
    proibido = cv2.dilate(tinta.astype(np.uint8), np.ones((2 * dist + 1, 2 * dist + 1), np.uint8)) > 0
    mapa = np.zeros((altura, largura), np.float32)
    colocados, tentativas = 0, 0
    while colocados < sujeira["pontos"] and tentativas < sujeira["pontos"] * 60:
        tentativas += 1
        x, y = int(ruido.integers(0, largura)), int(ruido.integers(0, altura))
        if proibido[y, x]:
            continue
        mapa[y, x] = 1.0
        colocados += 1
    r = sujeira["raio_px"]
    mapa = cv2.GaussianBlur(mapa, (0, 0), r) * (2 * math.pi * r * r)
    return np.clip(mapa, 0, 1), colocados


def binarizar(img8: np.ndarray, tom: dict) -> np.ndarray:
    """Curva íngreme em torno do limiar: abaixo de limiar - largura/2 vira preto, acima de
    limiar + largura/2 vira branco, linear no meio. Aplicada na resolução interna."""
    x = img8.astype(np.float32) / 255
    return para_uint8(np.clip((x - tom["limiar"]) / tom["largura"] + 0.5, 0, 1))


def niveis_de_tom(img: np.ndarray, tom: dict) -> np.ndarray:
    return tom["preto"] + np.clip(img, 0, 1) * (tom["branco"] - tom["preto"])


class EtapaEscaneado(EtapaImagem):
    embrulho = ("PDF só de imagem: cada página vira um JPEG em tons de cinza no dpi do escâner, ocupando a "
                "página inteira, com o mesmo tamanho de página da origem (A4).")

    def __init__(self, nivel: str, semente: int):
        super().__init__(f"escaneado_{nivel}", FAIXAS[nivel], semente)
        self.nivel = nivel

    def sortear_documento(self, rng: random.Random) -> dict:
        f = self.faixas
        modo = rng.choice(sorted(f["tom"]))
        tom = {"modo": modo}
        for chave, faixa in f["tom"][modo].items():
            tom[chave] = uniforme(rng, faixa)
        riscos = []
        for _ in range(inteiro(rng, f["riscos_por_documento"])):
            riscos.append({
                "x_fracao": uniforme(rng, f["risco_x_fracao"], 4),
                "largura_px": inteiro(rng, f["risco_largura_px"]),
                "intensidade": uniforme(rng, f["risco_intensidade"]),
                "inicio_fracao": uniforme(rng, f["risco_inicio_fracao"]),
                "fim_fracao": uniforme(rng, f["risco_fim_fracao"]),
            })
        return {
            "dpi": f["dpi"],
            "superamostragem": SUPERAMOSTRAGEM,
            "cores": "tons de cinza, 8 bits",
            "desfoque_sigma_px": uniforme(rng, f["desfoque_sigma_px"]),
            "tom": tom,
            "ruido_sigma": uniforme(rng, f["ruido_sigma"], 2),
            "jpeg_qualidade": inteiro(rng, f["jpeg_qualidade"]),
            "tampa_tom": uniforme(rng, f["tampa_tom"]),
            "sombra_borda": uniforme(rng, f["sombra_borda"]),
            "riscos": riscos,
        }

    def _sortear_mancha(self, rng: random.Random) -> dict:
        f = self.faixas
        return {
            "centro_fracao": [uniforme(rng, f["mancha_centro_fracao"]), uniforme(rng, f["mancha_centro_fracao"])],
            "raio_mm": [uniforme(rng, f["mancha_raio_mm"], 1), uniforme(rng, f["mancha_raio_mm"], 1)],
            "angulo_graus": uniforme(rng, f["mancha_angulo_graus"], 1),
            "intensidade": uniforme(rng, f["mancha_intensidade"]),
        }

    def processar_pagina(self, pagina: fitz.Page, d: dict, rng: random.Random, ruido: np.random.Generator):
        f = self.faixas
        angulo = com_sinal(rng, f["angulo_graus"])
        dx, dy = uniforme(rng, f["deslocamento_mm"], 2), uniforme(rng, f["deslocamento_mm"], 2)
        escala_sorteada = uniforme(rng, f["escala"])
        luz = {"variacao": uniforme(rng, f["iluminacao_variacao"]),
               "direcao_graus": uniforme(rng, f["iluminacao_direcao_graus"], 1)}
        manchas = [self._sortear_mancha(rng) for _ in range(inteiro(rng, f["manchas_por_pagina"]))]
        if self.nivel == "forte" and not manchas and not d["riscos"]:
            manchas.append(self._sortear_mancha(rng))  # forte sempre tem ao menos uma mancha ou um risco
        n_sujeira = inteiro(rng, f["sujeira_pontos_por_pagina"])
        sujeira = None
        if n_sujeira:
            sujeira = {
                "pontos": n_sujeira,
                "raio_px": uniforme(rng, f["sujeira_raio_px"], 2),
                "intensidade": uniforme(rng, f["sujeira_intensidade"]),
                "distancia_texto_mm": f["sujeira_distancia_texto_mm"],
            }

        # Geometria em pontos, com a escala ajustada para nada sair da imagem.
        largura_pt, altura_pt = pagina.rect.width, pagina.rect.height
        caixa = caixa_do_conteudo_pt(pagina)
        escala, folga_mm = ajustar_escala(caixa, largura_pt, altura_pt, angulo, escala_sorteada, dx, dy)
        matriz_pt = afim_pagina(largura_pt, altura_pt, angulo, escala, dx, dy)

        dpi, sup = d["dpi"], d["superamostragem"]
        g8 = rasterizar(pagina, dpi * sup, cinza=True)
        alt_int, larg_int = g8.shape
        matriz = para_pixels(matriz_pt, larg_int / largura_pt, alt_int / altura_pt)
        papel8 = cv2.warpAffine(g8, matriz, (larg_int, alt_int), flags=cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_CONSTANT, borderValue=255)
        masc8 = cv2.warpAffine(np.full_like(g8, 255), matriz, (larg_int, alt_int), flags=cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        del g8
        if d["tom"]["modo"] == "quase_pb":
            papel8 = binarizar(papel8, d["tom"])
        largura, altura = round(larg_int / sup), round(alt_int / sup)
        papel = cv2.resize(papel8, (largura, altura), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        masc = cv2.resize(masc8, (largura, altura), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        del papel8, masc8

        # Tampa do escâner onde a folha não cobre, com sombra fina na borda da folha.
        borda = cv2.GaussianBlur(masc, (0, 0), 0.8 * dpi / 25.4)
        sombra = (1 - masc) * np.clip(2 * borda, 0, 1)
        img = masc * papel + (1 - masc) * d["tampa_tom"]
        img *= 1 - d["sombra_borda"] * sombra
        img = cv2.GaussianBlur(img, (0, 0), d["desfoque_sigma_px"])
        tinta = img < 0.8

        img *= 1 - luz["variacao"] * rampa(largura, altura, luz["direcao_graus"])
        for m in manchas:
            img *= 1 - m["intensidade"] * forma_da_mancha(largura, altura, m, dpi, ruido)
        img = niveis_de_tom(img, d["tom"])
        for r in d["riscos"]:
            x0 = int(round(r["x_fracao"] * (largura - 1)))
            y0, y1 = int(round(r["inicio_fracao"] * altura)), int(round(r["fim_fracao"] * altura))
            img[y0:y1, x0:x0 + r["largura_px"]] *= 1 - r["intensidade"]
        if sujeira:
            mapa, colocados = pontos_de_sujeira(tinta, sujeira, dpi, ruido)
            img *= 1 - sujeira["intensidade"] * mapa
            sujeira["pontos_colocados"] = colocados
        img = img + ruido.normal(0.0, d["ruido_sigma"] / 255.0, img.shape).astype(np.float32)

        params = {
            "angulo_graus": angulo,
            "escala_sorteada": escala_sorteada,
            "escala": escala,
            "deslocamento_mm": [dx, dy],
            "folga_minima_conteudo_mm": folga_mm,
            "iluminacao": luz,
            "manchas": manchas,
            "sujeira": sujeira,
        }
        return para_uint8(img), largura_pt, altura_pt, params
