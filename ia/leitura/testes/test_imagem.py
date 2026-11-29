"""Testes de ia/leitura/imagem.py: quadro para matriz, endireitar, reduzir e PNG.

Só imagens fictícias geradas por código. A foto de folha vem de compor_cena, do
teste do endireitador em poc/preparo (só lido, nada é escrito em poc/). Toda cópia
alterada de arquivo de poc/ é feita numa pasta temporária.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import marshal
import os
import shutil
import struct
import subprocess
import sys
import tracemalloc
from pathlib import Path

import cv2
import numpy as np
import pytest

from ia.comum.pontos import Cabecalho, FormatoInvalido, ler_cabecalho, montar_cabecalho
import ia.leitura.imagem as imagem
from ia.leitura.imagem import (
    ALTURA_MAXIMA,
    LARGURA_MAXIMA,
    SHA256_ENDIREITAR,
    VERSAO_ENDIREITAR,
    endireitar_pagina,
    png_base64,
    quadro_para_bgr,
    reduzir,
)
# Calculados aqui, sem importar ia.leitura.regras: imagem.py não depende das regras congeladas.
RAIZ = Path(__file__).resolve().parents[3]
POC = RAIZ / "poc"
ENDIREITAR = POC / "preparo" / "endireitar.py"


def _importar_compor_cena():
    """compor_cena de poc/preparo/teste_endireitar.py, só para montar a cena de teste.

    Sem gravar bytecode em poc/ e devolvendo o caminho de importação e o
    sys.dont_write_bytecode (que o teste do endireitador liga) como estavam.
    """
    caminho_antes, bytecode_antes = list(sys.path), sys.dont_write_bytecode
    sys.path.insert(0, str(POC / "preparo"))
    sys.dont_write_bytecode = True
    try:
        from teste_endireitar import compor_cena as funcao
    finally:
        sys.path[:] = caminho_antes
        sys.dont_write_bytecode = bytecode_antes
    return funcao


compor_cena = _importar_compor_cena()


def quadro(largura: int, altura: int, corpo: bytes) -> tuple[Cabecalho, bytes]:
    """Cabeçalho lido de volta do formato, como o serviço recebe."""
    return ler_cabecalho(montar_cabecalho(largura, altura, 1, 1, 300)), corpo


def test_constantes():
    assert (LARGURA_MAXIMA, ALTURA_MAXIMA) == (1242, 1757)
    assert VERSAO_ENDIREITAR == "1"
    assert SHA256_ENDIREITAR == hashlib.sha256(ENDIREITAR.read_bytes()).hexdigest()


def test_endireitar_vem_de_poc_preparo():
    assert imagem.POC == POC
    assert os.path.samefile(imagem._endireitar.__file__, ENDIREITAR)


# Importação de imagem.py num processo separado, isolado (-I) e sem gravar bytecode (-B).

CODIGO_IMPORTA = r"""
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
#ANTES
import ia.leitura.imagem as imagem
preparo = (Path(sys.argv[1]) / "poc" / "preparo").resolve()
print(json.dumps({
    "versao": imagem.VERSAO_ENDIREITAR,
    "sha256": imagem.SHA256_ENDIREITAR,
    "arquivo": imagem._endireitar.__file__,
    "marca": getattr(imagem._endireitar, "MARCA_EXECUTADA", False),
    "registrado": sys.modules.get("endireitar") is imagem._endireitar,
    "preparo_no_caminho": any(p and Path(p).resolve() == preparo for p in sys.path),
    "poc": str(imagem.POC),
    "regras_carregado": "ia.leitura.regras" in sys.modules,
    "congelados_carregados": [n for n in ("medir", "juntar_nomes", "conferir_leitura", "conferir_datas")
                              if n in sys.modules],
}))
"""

CODIGO_IMPORTA_REGRAS = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
try:
    from ia.leitura import regras
except Exception as e:
    print(json.dumps({"erro": type(e).__name__}))
else:
    print(json.dumps({"erro": None}))
"""


def importar_em(raiz: Path, antes: str = "", codigo: str = CODIGO_IMPORTA) -> subprocess.CompletedProcess:
    """Roda o código com raiz no começo do caminho; antes entra logo depois disso."""
    codigo = codigo.replace("#ANTES\n", antes)
    return subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", codigo, str(raiz)],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=120)


def importar_direto(pasta: Path) -> subprocess.CompletedProcess:
    """Controle: import comum de endireitar, com a pasta no começo do caminho."""
    codigo = "import sys\nsys.path.insert(0, sys.argv[1])\nimport endireitar\n"
    return subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", codigo, str(pasta)],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=120)


def montar_arvore_minima(destino: Path) -> None:
    """Cópia do que imagem.py precisa (pacotes, pontos.py, imagem.py e o endireitar.py).

    O regras.py vai junto, mas sem nenhum arquivo congelado de poc/: importar as regras
    nesta árvore levanta CongelamentoViolado. Assim cada importação de imagem.py aqui
    também prova que ela não passa pelas regras.
    """
    relativos = ("ia/__init__.py", "ia/comum/__init__.py", "ia/comum/pontos.py", "ia/leitura/__init__.py",
                 "ia/leitura/regras.py", "ia/leitura/imagem.py", "poc/preparo/endireitar.py")
    for relativo in relativos:
        (destino / relativo).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(RAIZ / relativo, destino / relativo)


def forjar_pyc(fonte: Path, outro_codigo: bytes, variante: str) -> Path:
    """Grava em __pycache__ o bytecode de outro código, com o cabeçalho que o import aceita para o fonte intacto."""
    codigo = compile(outro_codigo, str(fonte), "exec", dont_inherit=True)
    pyc = Path(importlib.util.cache_from_source(str(fonte)))
    pyc.parent.mkdir(parents=True, exist_ok=True)
    if variante == "data_e_tamanho":
        estado = fonte.stat()
        cabeca = struct.pack("<III", 0, int(estado.st_mtime) & 0xFFFFFFFF, estado.st_size & 0xFFFFFFFF)
    elif variante == "hash_sem_conferencia":
        cabeca = struct.pack("<I", 0b01) + importlib.util.source_hash(fonte.read_bytes())
    else:
        raise AssertionError(variante)
    pyc.write_bytes(importlib.util.MAGIC_NUMBER + cabeca + marshal.dumps(codigo))
    return pyc


@pytest.mark.parametrize("variante", ["data_e_tamanho", "hash_sem_conferencia"])
def test_pyc_forjado_nunca_e_executado(tmp_path, variante):
    # Fonte intacto e um .pyc forjado em poc/preparo/__pycache__, com o mesmo código mais um marcador.
    montar_arvore_minima(tmp_path)
    marcador = tmp_path / "pyc-forjado-executou.txt"
    fonte = tmp_path / "poc/preparo/endireitar.py"
    original = fonte.read_bytes()
    forjar_pyc(fonte, original + f"\nopen({str(marcador)!r}, 'w').close()\n".encode("utf-8"), variante)
    assert fonte.read_bytes() == original

    r = importar_em(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    saida = json.loads(r.stdout)
    assert saida["versao"] == "1"
    assert saida["sha256"] == hashlib.sha256(original).hexdigest()
    assert Path(saida["arquivo"]).resolve() == fonte.resolve()
    assert not marcador.exists()

    # Controle: pelo import comum, o .pyc forjado roda. Então o marcador funciona.
    controle = importar_direto(tmp_path / "poc" / "preparo")
    assert controle.returncode == 0, controle.stderr
    assert marcador.exists()


def test_importa_sem_passar_pelas_regras(tmp_path):
    # Árvore sem os arquivos congelados: as regras não sobem, e imagem.py sobe mesmo assim,
    # com POC calculado do próprio caminho e sem carregar regras nem congelados.
    montar_arvore_minima(tmp_path)
    r = importar_em(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    saida = json.loads(r.stdout)
    assert Path(saida["poc"]).resolve() == (tmp_path / "poc").resolve()
    assert saida["regras_carregado"] is False
    assert saida["congelados_carregados"] == []
    assert saida["versao"] == "1"

    # Controle: nesta árvore, importar as regras levanta CongelamentoViolado.
    controle = importar_em(tmp_path, codigo=CODIGO_IMPORTA_REGRAS)
    assert controle.returncode == 0, controle.stderr
    assert json.loads(controle.stdout) == {"erro": "CongelamentoViolado"}


def test_sha_e_dos_bytes_que_rodaram(tmp_path):
    # Uma cópia com uma linha a mais: a impressão informada é a desses bytes, e foram eles que rodaram.
    montar_arvore_minima(tmp_path)
    fonte = tmp_path / "poc/preparo/endireitar.py"
    fonte.write_bytes(fonte.read_bytes() + b"MARCA_EXECUTADA = True\n")
    r = importar_em(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    saida = json.loads(r.stdout)
    assert saida["marca"] is True
    assert saida["sha256"] == hashlib.sha256(fonte.read_bytes()).hexdigest() != SHA256_ENDIREITAR


def test_nao_usa_caminho_de_importacao_nem_sys_modules(tmp_path):
    # Um impostor de mesmo nome no começo do caminho e outro já em sys.modules: nenhum é usado,
    # poc/preparo não entra no caminho e o módulo carregado não é registrado com o nome.
    marcador = tmp_path / "impostor-executou.txt"
    pasta = tmp_path / "impostor"
    pasta.mkdir()
    (pasta / "endireitar.py").write_text(f"open({str(marcador)!r}, 'w').close()\nVERSAO = 'impostor'\n",
                                         encoding="utf-8")
    antes = (f"sys.path.insert(0, {str(pasta)!r})\n"
             "import types\n"
             "sys.modules['endireitar'] = types.ModuleType('endireitar')\n")
    r = importar_em(RAIZ, antes=antes)
    assert r.returncode == 0, r.stdout + r.stderr
    saida = json.loads(r.stdout)
    assert saida["versao"] == "1"
    assert saida["sha256"] == SHA256_ENDIREITAR
    assert os.path.samefile(saida["arquivo"], ENDIREITAR)
    assert saida["registrado"] is False
    assert saida["preparo_no_caminho"] is False
    assert saida["regras_carregado"] is False and saida["congelados_carregados"] == []
    assert not marcador.exists()

    # Controle: pelo import comum, o impostor roda. Então o marcador funciona.
    controle = importar_direto(pasta)
    assert controle.returncode == 0, controle.stderr
    assert marcador.exists()


def test_nao_grava_bytecode_de_poc(tmp_path):
    # Todo bytecode do processo vai para tmp_path: o de ia/ aparece, o de endireitar não.
    codigo = (
        "import sys\n"
        "import ia.leitura.imagem\n"
        "assert sys.dont_write_bytecode is False\n"
    )
    saida = subprocess.run([sys.executable, "-X", "utf8", "-X", f"pycache_prefix={tmp_path}", "-c", codigo],
                           cwd=str(RAIZ), stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           encoding="utf-8", timeout=120)
    assert saida.returncode == 0, saida.stderr
    gravados = [p.name for p in tmp_path.rglob("*.pyc")]
    assert any(nome.startswith("imagem.") for nome in gravados), gravados
    assert not any(nome.startswith("endireitar.") for nome in gravados), gravados


def test_ordem_dos_canais():
    cab, corpo = quadro(1, 1, bytes([10, 20, 30]))
    bgr = quadro_para_bgr(cab, corpo)
    assert bgr.shape == (1, 1, 3) and bgr.dtype == np.uint8
    assert bgr[0, 0].tolist() == [30, 20, 10]
    assert bgr.flags["C_CONTIGUOUS"] and bgr.flags["WRITEABLE"]


def test_linhas_de_cima_para_baixo():
    # Ponto (x, y) com RGB (x, y, 100): confere largura, altura e a ordem das linhas.
    largura, altura = 3, 2
    corpo = bytes(v for y in range(altura) for x in range(largura) for v in (x, y, 100))
    bgr = quadro_para_bgr(*quadro(largura, altura, corpo))
    assert bgr.shape == (altura, largura, 3)
    for y in range(altura):
        for x in range(largura):
            assert bgr[y, x].tolist() == [100, y, x]
    assert bgr.flags["C_CONTIGUOUS"] and bgr.flags["WRITEABLE"]
    bgr[0, 0, 0] = 7  # gravável de fato


@pytest.mark.parametrize("tamanho,motivo", [(11, "truncado"), (13, "sobra"), (0, "truncado")])
def test_corpo_de_tamanho_errado(tamanho, motivo):
    cab, _ = quadro(2, 2, b"")
    with pytest.raises(FormatoInvalido) as erro:
        quadro_para_bgr(cab, bytes(tamanho))
    assert erro.value.motivo == motivo


@pytest.mark.parametrize("tamanho", [0, 10, 5000 * 3200 * 3 - 1])
def test_teto_com_corpo_curto_recusa_sem_alocar(tamanho):
    # Cabeçalho no teto (5000 x 3200 = 16.000.000 pontos, matriz de 48.000.000 bytes) e corpo
    # curto: a recusa vem antes de qualquer matriz. O tracemalloc vê as alocações da numpy.
    cab = ler_cabecalho(montar_cabecalho(5000, 3200, 1, 1, 300))
    assert cab.largura * cab.altura == 16_000_000
    corpo = bytes(tamanho)  # criado antes da medição
    ja_media = tracemalloc.is_tracing()
    if ja_media:
        tracemalloc.reset_peak()
    else:
        tracemalloc.start()
    try:
        antes = tracemalloc.get_traced_memory()[0]
        with pytest.raises(FormatoInvalido) as erro:
            quadro_para_bgr(cab, corpo)
        pico = tracemalloc.get_traced_memory()[1] - antes
    finally:
        if not ja_media:
            tracemalloc.stop()
    assert erro.value.motivo == "truncado"
    assert pico < 1_000_000, pico


@pytest.mark.parametrize("entrada,saida", [
    ((1242, 1757), (1242, 1757)), ((1243, 1757), (1242, 1756)), ((1317, 1757), (1242, 1657)),
    ((1654, 2339), (1242, 1756)), ((1656, 2343), (1242, 1757)), ((1756, 2343), (1242, 1657)),
    ((2484, 3514), (1242, 1757)), ((1000, 1000), (1000, 1000)), ((1, 5000), (1, 1757)),
    ((5000, 1), (1242, 1)), ((1, 1), (1, 1))])
def test_reduzir(entrada, saida):
    largura, altura = entrada
    reduzida = reduzir(np.zeros((altura, largura, 3), np.uint8))
    assert reduzida.shape == (saida[1], saida[0], 3)
    assert reduzida.dtype == np.uint8


@pytest.mark.parametrize("largura,altura", [(1242, 1757), (1000, 1000), (1, 1)])
def test_nunca_amplia_e_nao_copia_o_que_cabe(largura, altura):
    x = np.zeros((altura, largura, 3), np.uint8)
    assert reduzir(x) is x


def test_png_sem_perda():
    matriz = np.random.default_rng(37).integers(0, 256, (37, 53, 3), dtype=np.uint8)
    texto, tamanho = png_base64(matriz)
    assert isinstance(texto, str) and isinstance(tamanho, int)
    dados = base64.b64decode(texto, validate=True)
    assert len(dados) == tamanho
    assert dados.startswith(b"\x89PNG\r\n\x1a\n")
    volta = cv2.imdecode(np.frombuffer(dados, np.uint8), cv2.IMREAD_UNCHANGED)
    assert volta.shape == matriz.shape and np.array_equal(volta, matriz)


def test_endireita_foto_ficticia():
    cena = compor_cena(1200, 1600, [[262.3, 171.6], [1018.8, 246.2], [938.4, 1418.9], [151.7, 1331.2]])
    saida, estado = endireitar_pagina(cena)
    assert estado == "endireitou" and saida.shape[0] <= 1600 and abs(saida.shape[1] / saida.shape[0] - 210 / 297) < 0.002


def test_pagina_sem_mesa_nao_mexe():
    branca = np.full((1757, 1242, 3), 255, np.uint8)
    saida, estado = endireitar_pagina(branca)
    assert estado == "sem_confianca"
    assert saida is branca


def test_excecao_do_endireitar_vira_erro(monkeypatch):
    def quebra(_imagem, limites=None):
        raise RuntimeError("falha qualquer")

    monkeypatch.setattr(imagem._endireitar, "endireitar", quebra)
    pagina = np.full((40, 30, 3), 200, np.uint8)
    copia = pagina.copy()
    saida, estado = endireitar_pagina(pagina)
    assert estado == "erro"
    assert saida is pagina and np.array_equal(saida, copia)


@pytest.mark.parametrize("largura,altura", [(1, 5000), (5000, 1), (1, 1), (3, 3)])
def test_tamanhos_degenerados(largura, altura):  # Foco da revisão 1
    saida, estado = endireitar_pagina(np.full((altura, largura, 3), 255, np.uint8))
    assert estado in ("sem_confianca", "erro") and saida.shape == (altura, largura, 3)
    png_base64(reduzir(saida))  # não levanta


@pytest.mark.parametrize("largura,altura", [(1, 5000), (5000, 1), (1, 1)])
def test_caminho_inteiro_com_quadro_degenerado(largura, altura):
    # Do quadro ao PNG, como o serviço faz, sem nenhuma exceção.
    corpo = bytes([255]) * (largura * altura * 3)
    bgr = quadro_para_bgr(*quadro(largura, altura, corpo))
    saida, estado = endireitar_pagina(bgr)
    assert estado in ("sem_confianca", "erro")
    reduzida = reduzir(saida)
    assert reduzida.shape[1] <= LARGURA_MAXIMA and reduzida.shape[0] <= ALTURA_MAXIMA
    texto, tamanho = png_base64(reduzida)
    assert tamanho == len(base64.b64decode(texto))
