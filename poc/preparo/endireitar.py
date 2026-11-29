"""Endireita a foto de uma folha: acha os quatro cantos da folha na foto e projeta a folha num
retângulo em pé, na proporção A4. Só geometria: não mexe em luz, sombra, cor nem nitidez.

Trabalha só com os pixels da imagem recebida. Não lê parâmetros de geração, ficha de verdade
nem nome de arquivo. Quando não tem confiança, devolve a imagem sem mexer e diz o motivo.

Como acha a folha:
  1. brilho em escala log: a luz (exposição, gradiente, vinheta, faixa de sombra) multiplica
     papel e mesa por igual, então no log ela vira soma e o contraste papel/mesa fica parecido
     em qualquer ponto da foto, com ou sem sombra por cima;
  2. numa cópia reduzida (lado maior com cerca de 900 px), bordas de Canny filtradas: só fica
     a borda nítida em que o lado claro é bem mais claro que o escuro e continua claro logo
     depois. Letras e linhas da tabela são finas e somem; a borda da faixa de sombra é larga
     e suave e também some;
  3. retas por Hough, separadas em quase horizontais e quase verticais;
  4. testa os quadriláteros formados por duas horizontais e duas verticais e fica com o que tem
     "dentro claro, fora escuro, transição nítida" ao longo dos quatro lados;
  5. refina cada lado na resolução original: em pontos ao longo do lado, procura a descida de
     brilho mais forte na perpendicular (no brilho linear: no log o pico escorrega para o lado
     escuro e a folha sai uns 0,3 px maior), ajusta uma reta robusta e cruza as retas vizinhas
     para achar os cantos (duas passadas, a segunda com janela mais estreita);
  6. confere: área, cantos dentro da foto, ângulos, lados opostos, proporção, resíduo e apoio
     de cada lado (fração do lado em que a borda foi confirmada). Qualquer falha: não mexe.

Coordenadas dos cantos no relato: pixels da imagem de entrada, origem no canto superior
esquerdo da imagem (o centro do primeiro pixel fica em 0,5; 0,5). Ordem: superior esquerdo,
superior direito, inferior direito, inferior esquerdo.

Tamanho de saída: sai dos lados do quadrilátero achado, sem aumentar a resolução. A altura é
a menor entre a altura média da folha na foto e a largura média dividida pela proporção A4; a
largura é a altura vezes a proporção A4.

Uso:
    import cv2
    from endireitar import endireitar
    imagem, relato = endireitar(cv2.imread("foto.jpg"))
    print(relato["endireitou"], relato["motivo"], relato["confianca"])
"""
from __future__ import annotations

import math

import cv2
import numpy as np

VERSAO = "1"
PROPORCAO_A4 = 210.0 / 297.0       # largura / altura da folha em pé
LADO_TRABALHO_PX = 900             # lado maior da cópia reduzida usada para achar as retas
SOMA_ANTES_DO_LOG = 8.0            # evita que o ruído das partes escuras exploda no log
NOMES_LADOS = ("superior", "direito", "inferior", "esquerdo")

LIMITES = {
    "contraste_minimo_log": 0.18,        # dentro pelo menos uns 20% mais claro que fora
    "confianca_minima": 0.60,            # fração mínima de cada lado com a borda confirmada
    "area_minima_fracao": 0.20,          # folha ocupando pelo menos 20% da foto
    "proporcao_minima": 0.55,            # largura média / altura média, folha em pé
    "proporcao_maxima": 0.90,
    "angulo_canto_minimo_graus": 60.0,
    "angulo_canto_maximo_graus": 120.0,
    "razao_lados_opostos_minima": 0.70,  # lado menor / lado maior, de cada par de lados opostos
    "residuo_maximo_px": 1.5,            # desvio médio dos pontos de borda em relação à reta ajustada
    "tolerancia_borda_foto_px": 2.0,     # quanto um canto pode passar da borda da foto
}


# ---------------------------------------------------------------- amostragem

def _cinza(imagem: np.ndarray) -> np.ndarray:
    if imagem.ndim == 2:
        return imagem
    if imagem.shape[2] == 4:
        return cv2.cvtColor(imagem, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(imagem, cv2.COLOR_BGR2GRAY)


def _brilho_log(cinza: np.ndarray, sigma: float) -> np.ndarray:
    c = cinza.astype(np.float32)
    if sigma > 0:
        c = cv2.GaussianBlur(c, (0, 0), sigma)
    return np.log(c + SOMA_ANTES_DO_LOG)


def _amostrar(img: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Interpolação bilinear em coordenadas de centro de pixel; fora da imagem repete a borda."""
    forma = np.shape(xs)
    mx = np.asarray(xs, np.float32).reshape(1, -1)
    my = np.asarray(ys, np.float32).reshape(1, -1)
    saida = np.empty(mx.shape[1], np.float32)
    bloco = 30000  # remap aceita no máximo 32767 colunas por linha
    for i in range(0, mx.shape[1], bloco):
        saida[i:i + bloco] = cv2.remap(img, mx[:, i:i + bloco], my[:, i:i + bloco], cv2.INTER_LINEAR,
                                       borderMode=cv2.BORDER_REPLICATE)[0]
    return saida.reshape(forma)


# ---------------------------------------------------------------- retas candidatas (cópia reduzida)

def _mapa_de_bordas(cinza_red: np.ndarray, L: np.ndarray, tau: float) -> np.ndarray:
    """Bordas de Canny que separam um lado claro e plano de um lado escuro, com transição nítida."""
    bordas = cv2.Canny(cinza_red, 30, 90, L2gradient=True)
    ys, xs = np.nonzero(bordas)
    mapa = np.zeros_like(bordas)
    if len(xs) == 0:
        return mapa
    gx = cv2.Sobel(L, cv2.CV_32F, 1, 0, ksize=3)[ys, xs]
    gy = cv2.Sobel(L, cv2.CV_32F, 0, 1, ksize=3)[ys, xs]
    mag = np.hypot(gx, gy) + 1e-6
    ux, uy = gx / mag, gy / mag  # aponta para o lado claro
    x, y = xs.astype(np.float32), ys.astype(np.float32)
    claro_perto = _amostrar(L, x + 1.5 * ux, y + 1.5 * uy)
    escuro_perto = _amostrar(L, x - 1.5 * ux, y - 1.5 * uy)
    claro_longe = _amostrar(L, x + 5 * ux, y + 5 * uy)
    c = claro_perto - escuro_perto
    ok = (c > tau) & (np.abs(claro_longe - claro_perto) < 0.5 * c)
    mapa[ys[ok], xs[ok]] = 255
    return mapa


def _reta_canonica(rho: float, theta: float) -> tuple[str, float, float]:
    """Classe (h ou v) e forma normal x*cos(t) + y*sin(t) = rho com a normal para baixo (h) ou
    para a direita (v)."""
    if abs(math.sin(theta)) >= abs(math.cos(theta)):
        return "h", rho, theta
    if theta > math.pi / 2:
        theta -= math.pi
        rho = -rho
    return "v", rho, theta


def _apoio_ao_longo(L: np.ndarray, rho: float, theta: float, tau: float) -> dict | None:
    """Amostra a reta a cada pixel dentro da imagem e marca onde há borda de folha nítida.
    ok_menos: o lado claro fica no sentido -normal; ok_mais: no sentido +normal."""
    h, w = L.shape
    n = np.array([math.cos(theta), math.sin(theta)])
    u = np.array([-math.sin(theta), math.cos(theta)])
    p0 = rho * n
    # trecho da reta dentro da imagem
    tmin, tmax = -1e9, 1e9
    for eixo, limite in ((0, w - 1), (1, h - 1)):
        if abs(u[eixo]) < 1e-9:
            if not (0 <= p0[eixo] <= limite):
                return None
            continue
        a, b = (0 - p0[eixo]) / u[eixo], (limite - p0[eixo]) / u[eixo]
        tmin, tmax = max(tmin, min(a, b)), min(tmax, max(a, b))
    if tmax - tmin < 10:
        return None
    t = np.arange(math.ceil(tmin), math.floor(tmax) + 1, 1.0)
    px, py = p0[0] + t * u[0], p0[1] + t * u[1]
    ok_menos = np.zeros(len(t), bool)
    ok_mais = np.zeros(len(t), bool)
    for k in (-1.0, 0.0, 1.0):  # tolera a quantização do Hough
        qx, qy = px + k * n[0], py + k * n[1]
        menos1 = _amostrar(L, qx - 1.5 * n[0], qy - 1.5 * n[1])
        mais1 = _amostrar(L, qx + 1.5 * n[0], qy + 1.5 * n[1])
        menos5 = _amostrar(L, qx - 5 * n[0], qy - 5 * n[1])
        mais5 = _amostrar(L, qx + 5 * n[0], qy + 5 * n[1])
        c = menos1 - mais1
        ok_menos |= (c > tau) & (np.abs(menos5 - menos1) < 0.5 * c)
        ok_mais |= (-c > tau) & (np.abs(mais5 - mais1) < 0.5 * (-c))
    return {
        "t0": float(t[0]), "n": n, "u": u, "rho": rho, "theta": theta,
        "acum_menos": np.concatenate([[0], np.cumsum(ok_menos)]),
        "acum_mais": np.concatenate([[0], np.cumsum(ok_mais)]),
        "melhor": int(max(ok_menos.sum(), ok_mais.sum())),
    }


def _fracao_apoiada(reta: dict, p: np.ndarray, q: np.ndarray, centro: np.ndarray) -> float:
    """Fração do segmento p-q (sem 5% em cada ponta) com borda nítida e lado claro voltado ao centro."""
    tp, tq = float(p @ reta["u"]), float(q @ reta["u"])
    a, b = min(tp, tq), max(tp, tq)
    margem = 0.05 * (b - a)
    a, b = a + margem, b - margem
    if b - a < 5:
        return 0.0
    acum = reta["acum_menos"] if float(centro @ reta["n"]) - reta["rho"] < 0 else reta["acum_mais"]
    total = len(acum) - 1
    i = int(np.clip(math.ceil(a - reta["t0"]), 0, total))
    j = int(np.clip(math.floor(b - reta["t0"]) + 1, 0, total))
    return float(acum[j] - acum[i]) / (b - a + 1)


def _cruzar(r1: dict, r2: dict) -> np.ndarray | None:
    a = np.array([r1["n"], r2["n"]])
    det = np.linalg.det(a)
    if abs(det) < 1e-6:
        return None
    return np.linalg.solve(a, np.array([r1["rho"], r2["rho"]]))


def _area(cantos: np.ndarray) -> float:
    x, y = cantos[:, 0], cantos[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def _convexo(cantos: np.ndarray) -> bool:
    sinais = []
    for i in range(4):
        a, b, c = cantos[i], cantos[(i + 1) % 4], cantos[(i + 2) % 4]
        sinais.append((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]))
    return all(s > 0 for s in sinais) or all(s < 0 for s in sinais)


def _quadrilatero_grosso(cinza: np.ndarray, tau: float) -> tuple[np.ndarray | None, dict]:
    """Acha o quadrilátero da folha na cópia reduzida. Devolve os cantos em coordenadas de centro
    de pixel da imagem original (ou None) e um resumo da busca."""
    h, w = cinza.shape
    escala = min(1.0, LADO_TRABALHO_PX / max(h, w))
    red = cv2.resize(cinza, (round(w * escala), round(h * escala)), interpolation=cv2.INTER_AREA) if escala < 1 else cinza
    hr, wr = red.shape
    L = _brilho_log(red, 0.0)
    mapa = _mapa_de_bordas(red, L, tau)
    limiar = max(30, int(0.12 * min(hr, wr)))
    linhas = cv2.HoughLines(mapa, 1, np.pi / 720, limiar)
    busca = {"escala_trabalho": round(escala, 4), "pixels_de_borda": int(np.count_nonzero(mapa)),
             "retas_hough": 0 if linhas is None else int(len(linhas))}
    if linhas is None:
        return None, busca

    # Supressão de quase duplicadas, na ordem de votos que o Hough devolve.
    grupos: dict[str, list] = {"h": [], "v": []}
    for rho, theta in linhas[:400, 0, :]:
        classe, r, t = _reta_canonica(float(rho), float(theta))
        if any(abs(t - t2) < math.radians(2.0) and abs(r - r2) < 6 for r2, t2 in grupos[classe]):
            continue
        grupos[classe].append((r, t))

    candidatas: dict[str, list] = {}
    for classe, lista in grupos.items():
        apoiadas = []
        for r, t in lista:
            reta = _apoio_ao_longo(L, r, t, tau)
            if reta and reta["melhor"] >= 0.10 * min(hr, wr):
                apoiadas.append(reta)
        apoiadas.sort(key=lambda x: -x["melhor"])
        candidatas[classe] = apoiadas[:12]
    busca["candidatas_horizontais"] = len(candidatas["h"])
    busca["candidatas_verticais"] = len(candidatas["v"])
    if len(candidatas["h"]) < 2 or len(candidatas["v"]) < 2:
        return None, busca

    def pos_h(r):  # altura da reta no meio da largura
        return (r["rho"] - (wr / 2) * r["n"][0]) / r["n"][1]

    def pos_v(r):  # posição horizontal da reta no meio da altura
        return (r["rho"] - (hr / 2) * r["n"][1]) / r["n"][0]

    hs = sorted(candidatas["h"], key=pos_h)
    vs = sorted(candidatas["v"], key=pos_v)
    folga = 0.02 * max(hr, wr)
    melhor, melhor_pontos = None, -1.0
    for i in range(len(hs)):
        for j in range(i + 1, len(hs)):
            if pos_h(hs[j]) - pos_h(hs[i]) < 0.25 * hr:
                continue
            for k in range(len(vs)):
                for m in range(k + 1, len(vs)):
                    if pos_v(vs[m]) - pos_v(vs[k]) < 0.20 * wr:
                        continue
                    sup, inf, esq, dir_ = hs[i], hs[j], vs[k], vs[m]
                    pts = [_cruzar(sup, esq), _cruzar(sup, dir_), _cruzar(inf, dir_), _cruzar(inf, esq)]
                    if any(p is None for p in pts):
                        continue
                    c = np.array(pts)
                    if (c[:, 0].min() < -folga or c[:, 1].min() < -folga or c[:, 0].max() > wr - 1 + folga
                            or c[:, 1].max() > hr - 1 + folga or not _convexo(c)):
                        continue
                    centro = c.mean(axis=0)
                    apoios = [_fracao_apoiada(sup, c[0], c[1], centro), _fracao_apoiada(dir_, c[1], c[2], centro),
                              _fracao_apoiada(inf, c[2], c[3], centro), _fracao_apoiada(esq, c[3], c[0], centro)]
                    pontos = min(apoios) + 0.25 * float(np.mean(apoios)) + 0.10 * _area(c) / (hr * wr)
                    if pontos > melhor_pontos:
                        melhor_pontos, melhor = pontos, (c, apoios)
    if melhor is None:
        busca["melhor_apoio_minimo"] = 0.0
        return None, busca
    c, apoios = melhor
    busca["melhor_apoio_minimo"] = round(min(apoios), 3)
    if min(apoios) < 0.30:
        return None, busca
    # coordenadas de centro de pixel: reduzida -> original
    cantos = (c + 0.5) / escala - 0.5
    return cantos, busca


# ---------------------------------------------------------------- refino (resolução original)

def _ajustar_reta(pontos: np.ndarray, validos: np.ndarray, residuo_max: float):
    """Reta robusta por mínimos quadrados totais com descarte iterativo de pontos fora.
    Devolve (ponto, direção, inliers, rms dos inliers) ou None."""
    sel = validos.copy()
    if sel.sum() < 10:
        return None
    vx, vy, x0, y0 = cv2.fitLine(pontos[sel].astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
    ponto, direcao = np.array([x0, y0], float), np.array([vx, vy], float)
    for _ in range(4):
        normal = np.array([-direcao[1], direcao[0]])
        r = (pontos - ponto) @ normal
        mad = float(np.median(np.abs(r[sel]))) if sel.any() else 0.0
        corte = max(residuo_max, 3.0 * 1.4826 * mad)
        novo = validos & (np.abs(r) <= corte)
        if novo.sum() < 10:
            return None
        sel = novo
        ponto = pontos[sel].mean(axis=0)
        _, _, vt = np.linalg.svd(pontos[sel] - ponto, full_matrices=False)
        direcao = vt[0]
    normal = np.array([-direcao[1], direcao[0]])
    r = (pontos - ponto) @ normal
    inliers = validos & (np.abs(r) <= residuo_max)
    rms = float(np.sqrt(np.mean(r[inliers] ** 2))) if inliers.any() else float("inf")
    return ponto, direcao, inliers, rms


def _refinar_lado(G: np.ndarray, L: np.ndarray, p: np.ndarray, q: np.ndarray, centro: np.ndarray, raio: float,
                  tau: float, residuo_max: float):
    """G: brilho linear suavizado, onde a borda é localizada (no log, o pico da derivada escorrega
    para o lado escuro). L: o mesmo brilho em log, usado só para conferir contraste e nitidez."""
    d = q - p
    comprimento = float(np.hypot(*d))
    u = d / comprimento
    n = np.array([-u[1], u[0]])
    if float((centro - p) @ n) > 0:
        n = -n  # n aponta para fora da folha
    quantos = int(np.clip(comprimento / 4, 40, 400))
    ts = np.linspace(0.04, 0.96, quantos)
    base = p[None, :] + ts[:, None] * d[None, :]
    passo = 0.5
    offs = np.arange(-raio, raio + passo / 2, passo)
    xs = base[:, 0, None] + offs[None, :] * n[0]
    ys = base[:, 1, None] + offs[None, :] * n[1]
    perfil = _amostrar(G, xs, ys)
    deriv = np.gradient(perfil, passo, axis=1)  # negativa onde escurece indo para fora
    k = np.argmin(deriv, axis=1)
    k_ok = (k > 0) & (k < len(offs) - 1)
    kc = np.clip(k, 1, len(offs) - 2)
    linhas = np.arange(quantos)
    a, b, c = deriv[linhas, kc - 1], deriv[linhas, kc], deriv[linhas, kc + 1]
    den = a - 2 * b + c
    delta = np.where(np.abs(den) > 1e-9, 0.5 * (a - c) / np.where(np.abs(den) > 1e-9, den, 1), 0.0)
    delta = np.clip(delta, -0.5, 0.5)
    o = offs[kc] + delta * passo
    pontos = base + o[:, None] * n[None, :]
    dentro2 = _amostrar(L, pontos[:, 0] - 2 * n[0], pontos[:, 1] - 2 * n[1])
    fora2 = _amostrar(L, pontos[:, 0] + 2 * n[0], pontos[:, 1] + 2 * n[1])
    dentro8 = _amostrar(L, pontos[:, 0] - 8 * n[0], pontos[:, 1] - 8 * n[1])
    contraste = dentro2 - fora2
    validos = k_ok & (contraste > tau) & (np.abs(dentro8 - dentro2) < 0.5 * contraste)
    ajuste = _ajustar_reta(pontos, validos, residuo_max)
    return ajuste, quantos, float(np.median(contraste[validos])) if validos.any() else 0.0


def _cruzar_pd(r1, r2) -> np.ndarray | None:
    (p1, d1), (p2, d2) = r1, r2
    a = np.array([[d1[0], -d2[0]], [d1[1], -d2[1]]])
    if abs(np.linalg.det(a)) < 1e-9:
        return None
    s = np.linalg.solve(a, p2 - p1)
    return p1 + s[0] * d1


def _refinar(cinza: np.ndarray, cantos: np.ndarray, tau: float, residuo_max: float):
    """Duas passadas de refino. Devolve (cantos em centro de pixel, medidas por lado) ou (None, motivo)."""
    G = cv2.GaussianBlur(cinza.astype(np.float32), (0, 0), 1.0)
    L = np.log(G + SOMA_ANTES_DO_LOG)
    lados_info = []
    for raio in (14.0, 5.0):
        centro = cantos.mean(axis=0)
        retas, lados_info = [], []
        for i in range(4):
            ajuste, quantos, contraste = _refinar_lado(G, L, cantos[i], cantos[(i + 1) % 4], centro, raio, tau,
                                                       residuo_max)
            if ajuste is None:
                return None, f"o lado {NOMES_LADOS[i]} não tem pontos de borda suficientes para ajustar uma reta"
            ponto, direcao, inliers, rms = ajuste
            retas.append((ponto, direcao))
            lados_info.append({"apoio": round(float(inliers.sum()) / quantos, 3), "residuo_px": round(rms, 3),
                               "contraste_log": round(contraste, 3), "pontos": quantos})
        novos = []
        for i in range(4):  # canto i = lado i-1 cruzado com lado i
            x = _cruzar_pd(retas[(i - 1) % 4], retas[i])
            if x is None:
                return None, "dois lados vizinhos saíram paralelos"
            novos.append(x)
        cantos = np.array(novos)
    return cantos, lados_info


# ---------------------------------------------------------------- folha inteira

def _angulos(cantos: np.ndarray) -> list[float]:
    ang = []
    for i in range(4):
        a, b, c = cantos[(i - 1) % 4], cantos[i], cantos[(i + 1) % 4]
        v1, v2 = a - b, c - b
        cos = float(v1 @ v2 / (np.linalg.norm(v1) * np.linalg.norm(v2)))
        ang.append(math.degrees(math.acos(max(-1.0, min(1.0, cos)))))
    return ang


def achar_folha(imagem: np.ndarray, limites: dict | None = None) -> dict:
    """Procura a folha. Devolve um dicionário com 'confiavel', 'motivo', 'confianca',
    'cantos_px' (origem no canto da imagem, ou None) e as medidas usadas na decisão."""
    lim = {**LIMITES, **(limites or {})}
    tau = lim["contraste_minimo_log"]
    cinza = _cinza(imagem)
    h, w = cinza.shape
    res = {"confiavel": False, "motivo": "", "confianca": 0.0, "cantos_px": None}

    grosso, busca = _quadrilatero_grosso(cinza, tau)
    res["busca"] = busca
    if grosso is None:
        if busca.get("retas_hough", 0) == 0 or busca.get("candidatas_horizontais", 0) < 2 \
                or busca.get("candidatas_verticais", 0) < 2:
            res["motivo"] = ("não achei bordas retas de folha (claro dentro, escuro fora) em número suficiente: "
                             f"{busca.get('candidatas_horizontais', 0)} quase horizontais e "
                             f"{busca.get('candidatas_verticais', 0)} quase verticais")
        else:
            res["motivo"] = ("nenhum quadrilátero com borda de folha nos quatro lados (melhor apoio mínimo "
                             f"{busca.get('melhor_apoio_minimo', 0.0)})")
        return res

    cantos, lados = _refinar(cinza, grosso, tau, lim["residuo_maximo_px"])
    if cantos is None:
        res["motivo"] = f"refino falhou: {lados}"
        res["cantos_px"] = [[round(float(x) + 0.5, 2), round(float(y) + 0.5, 2)] for x, y in grosso]
        return res

    cantos_borda = cantos + 0.5  # coordenadas com origem no canto da imagem
    res["cantos_px"] = [[round(float(x), 2), round(float(y), 2)] for x, y in cantos_borda]
    comp = [float(np.linalg.norm(cantos[(i + 1) % 4] - cantos[i])) for i in range(4)]
    largura_media, altura_media = (comp[0] + comp[2]) / 2, (comp[1] + comp[3]) / 2
    angulos = _angulos(cantos)
    area_fracao = _area(cantos_borda) / (h * w)
    proporcao = largura_media / altura_media
    confianca = min(l["apoio"] for l in lados)
    res.update({
        "confianca": round(confianca, 3),
        "lados": {NOMES_LADOS[i]: {**lados[i], "comprimento_px": round(comp[i], 1)} for i in range(4)},
        "largura_media_px": round(largura_media, 1),
        "altura_media_px": round(altura_media, 1),
        "proporcao_medida": round(proporcao, 4),
        "area_fracao": round(area_fracao, 4),
        "angulos_cantos_graus": [round(a, 2) for a in angulos],
    })

    tol = lim["tolerancia_borda_foto_px"]
    pior_lado = min(range(4), key=lambda i: lados[i]["apoio"])
    if (cantos_borda[:, 0].min() < -tol or cantos_borda[:, 1].min() < -tol
            or cantos_borda[:, 0].max() > w + tol or cantos_borda[:, 1].max() > h + tol):
        res["motivo"] = "um canto cai fora da foto: a folha parece cortada pela borda da imagem"
    elif not _convexo(cantos):
        res["motivo"] = "o quadrilátero achado não é convexo"
    elif area_fracao < lim["area_minima_fracao"]:
        res["motivo"] = (f"área pequena demais: a folha ocuparia {area_fracao:.1%} da foto "
                         f"(mínimo {lim['area_minima_fracao']:.0%})")
    elif not all(lim["angulo_canto_minimo_graus"] <= a <= lim["angulo_canto_maximo_graus"] for a in angulos):
        res["motivo"] = (f"ângulo de canto fora de {lim['angulo_canto_minimo_graus']:.0f} a "
                         f"{lim['angulo_canto_maximo_graus']:.0f} graus: {[round(a, 1) for a in angulos]}")
    elif min(comp[0], comp[2]) / max(comp[0], comp[2]) < lim["razao_lados_opostos_minima"] or \
            min(comp[1], comp[3]) / max(comp[1], comp[3]) < lim["razao_lados_opostos_minima"]:
        res["motivo"] = "lados opostos com tamanhos muito diferentes para ser uma folha fotografada"
    elif not lim["proporcao_minima"] <= proporcao <= lim["proporcao_maxima"]:
        res["motivo"] = (f"proporção absurda para folha em pé: largura/altura {proporcao:.3f} "
                         f"(aceito {lim['proporcao_minima']} a {lim['proporcao_maxima']})")
    elif any(l["residuo_px"] > lim["residuo_maximo_px"] for l in lados):
        pior = max(range(4), key=lambda i: lados[i]["residuo_px"])
        res["motivo"] = (f"a borda {NOMES_LADOS[pior]} não é reta o bastante: resíduo de "
                         f"{lados[pior]['residuo_px']} px (máximo {lim['residuo_maximo_px']})")
    elif confianca < lim["confianca_minima"]:
        res["motivo"] = (f"confiança baixa: o lado {NOMES_LADOS[pior_lado]} só tem borda confirmada em "
                         f"{lados[pior_lado]['apoio']:.0%} do comprimento (mínimo {lim['confianca_minima']:.0%})")
    else:
        res["confiavel"] = True
        res["motivo"] = (f"quatro bordas confirmadas; o lado mais fraco ({NOMES_LADOS[pior_lado]}) tem borda em "
                         f"{lados[pior_lado]['apoio']:.0%} do comprimento")
    return res


def tamanho_de_saida(largura_media: float, altura_media: float) -> tuple[int, int]:
    """Folha em pé na proporção A4, sem passar da resolução que a foto tem em nenhuma direção."""
    altura = int(round(min(altura_media, largura_media / PROPORCAO_A4)))
    largura = int(round(altura * PROPORCAO_A4))
    return largura, altura


def projetar(imagem: np.ndarray, cantos_px, largura: int, altura: int) -> np.ndarray:
    """Projeta o quadrilátero (cantos com origem no canto da imagem, ordem sup. esq., sup. dir.,
    inf. dir., inf. esq.) num retângulo largura x altura. Interpolação bicúbica."""
    origem = np.array(cantos_px, np.float64)
    destino = np.array([[0, 0], [largura, 0], [largura, altura], [0, altura]], np.float64)
    m_borda = cv2.getPerspectiveTransform(origem.astype(np.float32), destino.astype(np.float32)).astype(np.float64)
    meio = np.array([[1, 0, 0.5], [0, 1, 0.5], [0, 0, 1]], np.float64)
    menos_meio = np.array([[1, 0, -0.5], [0, 1, -0.5], [0, 0, 1]], np.float64)
    m_centro = menos_meio @ m_borda @ meio  # mesma transformação em coordenadas de centro de pixel
    return cv2.warpPerspective(imagem, m_centro, (largura, altura), flags=cv2.INTER_CUBIC,
                               borderMode=cv2.BORDER_REPLICATE)


def endireitar(imagem_bgr: np.ndarray, limites: dict | None = None) -> tuple[np.ndarray, dict]:
    """Devolve (imagem, relato). Se não tiver confiança, a imagem volta sem mexer (o mesmo objeto)."""
    lim = {**LIMITES, **(limites or {})}
    h, w = imagem_bgr.shape[:2]
    achado = achar_folha(imagem_bgr, lim)
    relato = {
        "versao": VERSAO,
        "endireitou": False,
        "motivo": achado["motivo"],
        "confianca": achado["confianca"],
        "confianca_minima": lim["confianca_minima"],
        "cantos_px": achado["cantos_px"],
        "cantos_ordem": "superior esquerdo, superior direito, inferior direito, inferior esquerdo",
        "imagem_entrada_px": [w, h],
        "imagem_saida_px": [w, h],
    }
    for chave in ("lados", "largura_media_px", "altura_media_px", "proporcao_medida", "area_fracao",
                  "angulos_cantos_graus", "busca"):
        if chave in achado:
            relato[chave] = achado[chave]
    if not achado["confiavel"]:
        relato["motivo"] = "não mexi: " + achado["motivo"]
        return imagem_bgr, relato
    largura, altura = tamanho_de_saida(achado["largura_media_px"], achado["altura_media_px"])
    saida = projetar(imagem_bgr, achado["cantos_px"], largura, altura)
    relato["endireitou"] = True
    relato["motivo"] = "endireitei: " + achado["motivo"]
    relato["imagem_saida_px"] = [largura, altura]
    return saida, relato
