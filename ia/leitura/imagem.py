"""Antes do modelo: pontos crus para matriz, endireitar, reduzir e PNG.

A máquina da IA nunca recebe arquivo: o PNG que vai ao modelo é montado aqui, a
partir dos pontos crus de uma página (formato de ia/comum/pontos.py).

    1. quadro_para_bgr: corpo RGB do quadro para matriz BGR (o endireitar espera BGR);
    2. endireitar_pagina: endireita o que for foto de folha, com poc/preparo/endireitar.py
       (versão 1, só lido); sem confiança ou com erro, a imagem volta sem mexer;
    3. reduzir: cabe em 1242 por 1757 pontos, proporção mantida, nunca ampliada;
    4. png_base64: PNG sem perda, em base64, e o tamanho do PNG.

O endireitar.py não passa pelo import comum, que pode carregar outra coisa no lugar
do fonte: bytecode de __pycache__ (forjado ou velho), biblioteca compilada de mesmo
nome ou módulo de mesmo nome em outra pasta do caminho. Como em regras.py, o arquivo
é lido uma vez, a impressão (SHA-256) é calculada sobre esses bytes e são esses mesmos
bytes que são compilados e executados. O sys.path não é tocado e nada é lido nem
gravado em __pycache__. O módulo também não é registrado em sys.modules: ninguém
precisa achá-lo pelo nome, e um "endireitar" que já esteja lá nunca é usado.

Único módulo do serviço que importa numpy e opencv.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import types
from pathlib import Path

import cv2
import numpy as np

from ia.comum.pontos import Cabecalho, FormatoInvalido, tamanho_do_corpo

LARGURA_MAXIMA = 1242
ALTURA_MAXIMA = 1757

# Do próprio caminho, como em regras.py, mas sem importar as regras: aquela importação
# carrega os quatro módulos congelados e pode levantar CongelamentoViolado.
POC = Path(__file__).resolve().parents[2] / "poc"
_ARQUIVO_ENDIREITAR = POC / "preparo" / "endireitar.py"


def _carregar_dos_bytes(caminho: Path, nome: str) -> tuple[types.ModuleType, str]:
    """Executa os bytes lidos do arquivo num módulo novo. Devolve (módulo, SHA-256 desses bytes)."""
    dados = Path(caminho).read_bytes()
    impressao = hashlib.sha256(dados).hexdigest()
    spec = importlib.util.spec_from_file_location(nome, str(caminho))
    modulo = importlib.util.module_from_spec(spec)
    # dont_inherit: compila como no import, sem o "annotations" deste módulo.
    codigo = compile(dados, str(caminho), "exec", dont_inherit=True)
    exec(codigo, modulo.__dict__)
    return modulo, impressao


_endireitar, SHA256_ENDIREITAR = _carregar_dos_bytes(_ARQUIVO_ENDIREITAR, "endireitar")
VERSAO_ENDIREITAR = _endireitar.VERSAO

ESTADOS = ("endireitou", "sem_confianca", "erro")


def quadro_para_bgr(cab: Cabecalho, corpo: bytes) -> np.ndarray:
    """Corpo RGB de um quadro para matriz altura x largura x 3, BGR, contígua e gravável.

    Corpo de tamanho diferente de largura x altura x 3 levanta FormatoInvalido
    ("truncado" se falta, "sobra" se passa).
    """
    tamanho = tamanho_do_corpo(cab)
    if len(corpo) < tamanho:
        raise FormatoInvalido("truncado", f"corpo com {len(corpo)} de {tamanho} bytes")
    if len(corpo) > tamanho:
        raise FormatoInvalido("sobra", f"corpo com {len(corpo)} de {tamanho} bytes")
    rgb = np.frombuffer(corpo, np.uint8).reshape(cab.altura, cab.largura, 3)
    bgr = np.ascontiguousarray(rgb[:, :, ::-1])
    if not bgr.flags["WRITEABLE"]:
        bgr = bgr.copy()
    return bgr


def endireitar_pagina(bgr: np.ndarray) -> tuple[np.ndarray, str]:
    """Endireita a foto de uma folha. Devolve (imagem, estado).

    Estado "endireitou": a imagem nova. "sem_confianca": o mesmo objeto, sem mexer.
    "erro": qualquer exceção do endireitar; o mesmo objeto, sem mexer.
    """
    try:
        saida, relato = _endireitar.endireitar(bgr)
    except Exception:
        return bgr, "erro"
    if relato.get("endireitou"):
        return saida, "endireitou"
    return bgr, "sem_confianca"


def reduzir(bgr: np.ndarray, largura_max: int = LARGURA_MAXIMA, altura_max: int = ALTURA_MAXIMA) -> np.ndarray:
    """Cabe em largura_max x altura_max, proporção mantida, nunca ampliada.

    Se já cabe, devolve o mesmo objeto. Senão, escala min(largura_max/l, altura_max/a),
    lados max(1, round(...)), com cv2.INTER_AREA.
    """
    altura, largura = bgr.shape[:2]
    if largura <= largura_max and altura <= altura_max:
        return bgr
    escala = min(largura_max / largura, altura_max / altura)
    nova_largura = max(1, round(largura * escala))
    nova_altura = max(1, round(altura * escala))
    return cv2.resize(bgr, (nova_largura, nova_altura), interpolation=cv2.INTER_AREA)


def png_base64(bgr: np.ndarray) -> tuple[str, int]:
    """PNG sem perda da matriz BGR. Devolve (texto base64, tamanho do PNG em bytes)."""
    ok, codificado = cv2.imencode(".png", bgr)
    if not ok:
        raise ValueError("o opencv não conseguiu montar o PNG")
    dados = codificado.tobytes()
    return base64.b64encode(dados).decode("ascii"), len(dados)
