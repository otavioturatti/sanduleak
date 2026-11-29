"""Testes do endireitador (endireitar.py) com cenas sintéticas feitas aqui mesmo, sem depender
dos lotes.

As cenas são desenhadas com superamostragem (4x) e reduzidas pela média da área, como no
gerador de fotos; assim a borda da folha é antisserrilhada e os cantos verdadeiros são
conhecidos com precisão abaixo do pixel. Coordenadas dos cantos com origem no canto superior
esquerdo da imagem, a mesma convenção do relato.

Uso (na pasta poc/preparo):
    python -X utf8 -m pytest -p no:cacheprovider teste_endireitar.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from endireitar import PROPORCAO_A4, endireitar  # noqa: E402

SUPER = 4
TOLERANCIA_CANTO_PX = 1.0


def folha_com_texto(largura: int, altura: int, tom: int = 228) -> np.ndarray:
    """Folha clara com blocos escuros imitando título, linhas de tabela e texto, longe das bordas."""
    f = np.full((altura, largura), tom, np.uint8)
    m = int(0.07 * largura)
    cv2.rectangle(f, (m, int(0.05 * altura)), (int(0.6 * largura), int(0.08 * altura)), 40, -1)
    y = int(0.15 * altura)
    while y < int(0.88 * altura):
        cv2.line(f, (m, y), (largura - m, y), 70, max(1, altura // 600))
        for x0 in (m, int(0.45 * largura), int(0.65 * largura)):
            cv2.rectangle(f, (x0 + 4, y + altura // 120), (x0 + int(0.18 * largura), y + altura // 50), 30, -1)
        y += int(0.045 * altura)
    return f


def compor_cena(largura: int, altura: int, cantos, fundo: int = 70, sombra: bool = False,
                semente: int = 7) -> np.ndarray:
    """Folha A4 projetada nos cantos dados (coordenadas da imagem final) sobre um fundo escuro."""
    ruido = np.random.default_rng(semente)
    W, H = largura * SUPER, altura * SUPER
    hs = 1400 * SUPER // 2
    ws = int(round(hs * PROPORCAO_A4))
    folha = folha_com_texto(ws, hs)
    origem = np.float64([[0, 0], [ws, 0], [ws, hs], [0, hs]])
    destino = np.asarray(cantos, np.float64) * SUPER
    m = cv2.getPerspectiveTransform(origem.astype(np.float32), destino.astype(np.float32)).astype(np.float64)
    meio = np.array([[1, 0, 0.5], [0, 1, 0.5], [0, 0, 1]], np.float64)
    menos_meio = np.array([[1, 0, -0.5], [0, 1, -0.5], [0, 0, 1]], np.float64)
    m_centro = menos_meio @ m @ meio
    papel = cv2.warpPerspective(folha, m_centro, (W, H), flags=cv2.INTER_LINEAR, borderValue=0)
    masc = cv2.warpPerspective(np.full_like(folha, 255), m_centro, (W, H), flags=cv2.INTER_LINEAR, borderValue=0)
    papel = cv2.resize(papel, (largura, altura), interpolation=cv2.INTER_AREA).astype(np.float32)
    masc = cv2.resize(masc, (largura, altura), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    mesa = fundo + 6 * cv2.GaussianBlur(ruido.normal(0, 1, (altura, largura)).astype(np.float32), (0, 0), 1.5)
    cena = papel + (1 - masc) * mesa  # o papel já vem multiplicado pela máscara
    if sombra:  # faixa de sombra suave atravessando folha e fundo
        yy, xx = np.mgrid[0:altura, 0:largura].astype(np.float32)
        dist = np.abs((xx - largura * 0.5) * 0.6 - (yy - altura * 0.45) * 0.8)
        faixa = np.clip((0.12 * altura - dist) / (0.02 * altura) + 0.5, 0, 1)
        cena *= 1 - 0.4 * faixa * faixa * (3 - 2 * faixa)
    cena = cv2.GaussianBlur(cena, (0, 0), 0.6) + ruido.normal(0, 3, cena.shape).astype(np.float32)
    cinza = np.clip(np.rint(cena), 0, 255).astype(np.uint8)
    return cv2.cvtColor(cinza, cv2.COLOR_GRAY2BGR)


def erro_cantos(relato: dict, cantos) -> np.ndarray:
    return np.linalg.norm(np.array(relato["cantos_px"]) - np.asarray(cantos, float), axis=1)


def test_homografia_conhecida_volta_com_os_cantos():
    cantos = [[262.3, 171.6], [1018.8, 246.2], [938.4, 1418.9], [151.7, 1331.2]]  # girada e em perspectiva
    cena = compor_cena(1200, 1600, cantos)
    saida, relato = endireitar(cena)
    assert relato["endireitou"], relato["motivo"]
    erro = erro_cantos(relato, cantos)
    assert erro.max() < TOLERANCIA_CANTO_PX, f"erro de canto {erro.round(3)}"
    h, w = saida.shape[:2]
    assert abs(w / h - PROPORCAO_A4) < 0.002
    assert relato["imagem_saida_px"] == [w, h]
    # Sem aumentar a resolução: a altura de saída não passa da altura média da folha na foto.
    assert h <= relato["altura_media_px"] + 0.5


def test_homografia_conhecida_com_faixa_de_sombra():
    cantos = [[180.4, 140.2], [1040.6, 205.9], [990.1, 1480.3], [120.8, 1405.5]]
    cena = compor_cena(1200, 1600, cantos, sombra=True, semente=11)
    _, relato = endireitar(cena)
    assert relato["endireitou"], relato["motivo"]
    erro = erro_cantos(relato, cantos)
    assert erro.max() < TOLERANCIA_CANTO_PX, f"erro de canto {erro.round(3)}"


def test_sem_borda_de_folha_visivel_nao_mexe():
    # Folha ocupando a foto inteira: não há mesa, então não há borda da folha para achar.
    cheia = cv2.cvtColor(folha_com_texto(900, 1270), cv2.COLOR_GRAY2BGR)
    # Só mesa, sem folha.
    ruido = np.random.default_rng(3)
    mesa = np.clip(90 + 12 * cv2.GaussianBlur(ruido.normal(0, 1, (1200, 900)).astype(np.float32), (0, 0), 3), 0, 255)
    so_mesa = cv2.cvtColor(mesa.astype(np.uint8), cv2.COLOR_GRAY2BGR)
    for imagem in (cheia, so_mesa):
        copia = imagem.copy()
        saida, relato = endireitar(imagem)
        assert not relato["endireitou"]
        assert relato["motivo"].startswith("não mexi: ") and len(relato["motivo"]) > len("não mexi: ") + 10
        assert saida is imagem and np.array_equal(saida, copia)
        assert relato["imagem_saida_px"] == relato["imagem_entrada_px"]


def test_folha_cortada_pela_borda_da_foto_nao_mexe():
    cantos = [[-120.0, 150.0], [760.0, 150.0], [760.0, 1394.6], [-120.0, 1394.6]]  # lado esquerdo fora da foto
    cena = compor_cena(900, 1500, cantos)
    saida, relato = endireitar(cena)
    assert not relato["endireitou"]
    assert relato["motivo"].startswith("não mexi: ")
    assert saida is cena


def test_folha_ja_reta_continua_praticamente_igual():
    x0, y0, largura = 100.0, 105.0, 700.0
    altura = largura / PROPORCAO_A4  # 990 px
    cantos = [[x0, y0], [x0 + largura, y0], [x0 + largura, y0 + altura], [x0, y0 + altura]]
    cena = compor_cena(900, 1200, cantos, semente=5)
    saida, relato = endireitar(cena)
    assert relato["endireitou"], relato["motivo"]
    assert erro_cantos(relato, cantos).max() < 0.5
    h, w = saida.shape[:2]
    assert abs(w - largura) <= 1 and abs(h - altura) <= 1
    recorte = cena[int(y0):int(y0) + h, int(x0):int(x0) + w].astype(np.float32)
    diferenca = np.abs(saida.astype(np.float32) - recorte)[3:-3, 3:-3]  # sem a moldura de transição
    assert diferenca.mean() < 2.5, f"diferença média {diferenca.mean():.2f}"
    assert np.percentile(diferenca, 99) < 25
