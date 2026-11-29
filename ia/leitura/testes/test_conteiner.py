"""Tarefa 8: o contêiner do serviço de leitura e o `python -m ia.leitura --verificar`.

O `--verificar` roda sem rede e sem variáveis. Ele confere as impressões dos quatro
congelados (por regras.py), as de poc/preparo/endireitar.py e poc/testes/conferir_datas.py
(fixadas em __main__.py e conferidas antes de qualquer execução), importa numpy e
opencv, passa uma matriz branca 64 x 90 por endireitar, reduzir e PNG e imprime um JSON.

Os testes que mexem em arquivos usam uma cópia da árvore que o Dockerfile leva, feita
a partir das linhas COPY do próprio Dockerfile: o que passa na cópia é o que roda na
imagem. Os testes dos roteiros só leem o texto, menos o do empacotamento, que roda o
roteiro de verdade numa cópia (precisa de bash e tar do GNU; sem eles, é pulado).
"""
from __future__ import annotations

import ast
import fnmatch
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

import ia.leitura.__main__ as principal
from ia.leitura import VERSAO, regras

RAIZ = regras.RAIZ
CONTEINER = RAIZ / "ia" / "leitura" / "conteiner"
DOCKERFILE = CONTEINER / "Dockerfile"
REQUISITOS = CONTEINER / "requisitos.txt"
MAQUINA = RAIZ / "infra" / "poc-gcp" / "maquina"
EMPACOTAR = MAQUINA / "empacotar-leitura.sh"
MONTAR = MAQUINA / "montar-imagem-leitura.sh"

SHA_REGRAS = "a648145067f68ecac72fa72185f9d6346f825a44a38a6d272ac790ad2dcebe26"
SHA_CATALOGO = "5ed5a2f6aab3c5111bfa285f07b95ca3561c2b2ddccba2a88d55093bd732e36d"
SHA_ENDIREITAR = "b562f89494619136fe234f4e07cf3c4cc71bda6c566acc081dc6afbc6c32e890"
SHA_DATAS = "1a9fab9196914e720de7d142d865b78cca94385c65f5a3ed8ffe72471c39a322"
SHA_PEDIDO = "03957624c87f14ecdcef8ccabfa366ede75fae75ca7eadad38e29346ffdecdf7"

DOCKERFILE_EXATO = """FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY ia/leitura/conteiner/requisitos.txt /tmp/requisitos.txt
RUN pip install --no-cache-dir -r /tmp/requisitos.txt && rm /tmp/requisitos.txt
WORKDIR /app
COPY ia/__init__.py ia/__init__.py
COPY ia/comum/*.py ia/comum/
COPY ia/leitura/*.py ia/leitura/
COPY poc/testes/conferir_leitura.py poc/testes/juntar_nomes.py poc/testes/medir.py poc/testes/conferir_datas.py poc/testes/
COPY poc/laudos-sinteticos/catalogo_exames.json poc/laudos-sinteticos/
COPY poc/preparo/endireitar.py poc/preparo/
USER 65534:65534
ENTRYPOINT ["python", "-X", "utf8", "-m", "ia.leitura"]
"""
REQUISITOS_EXATO = "numpy==2.4.2\nopencv-python-headless==5.0.0.93\n"

# Os registros dos três lotes das rodadas do serviço: o cliente confere o manifesto dos quadros
# contra eles na máquina com placa. Laudos fictícios, só identificadores e SHA-256.
LOTES_DO_PACOTE = ("poc/testes/lotes/L-20261121-04.json", "poc/testes/lotes/L-20261121-05.json",
                   "poc/testes/lotes/L-20261121-06.json")
# O que o codigo.tar leva de poc/, exatamente.
POC_DO_PACOTE = sorted([
    "poc/laudos-sinteticos/catalogo_exames.json", "poc/preparo/endireitar.py", "poc/testes/conferir_datas.py",
    "poc/testes/conferir_leitura.py", "poc/testes/juntar_nomes.py", "poc/testes/maquina/ler_pelo_servico.py",
    "poc/testes/medir.py", *LOTES_DO_PACOTE,
])

PROIBIDOS = "".join(chr(c) for c in range(0x2012, 0x2016))  # U+2012 a U+2015, sem escrever os caracteres
PRAZO = 240


# Apoio

def _ambiente(**extra) -> dict:
    """O ambiente deste processo sem LEITURA_* e sem PYTHONPATH, mais o que vier."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("LEITURA_") and k != "PYTHONPATH"}
    env.update(extra)
    return env


def _rodar(argumentos: list[str], cwd: Path, env: dict | None = None, codigo: str | None = None):
    """python -B -X utf8 (-c codigo | -m ia.leitura argumentos), no diretório dado."""
    comando = [sys.executable, "-B", "-X", "utf8"]
    comando += ["-c", codigo] if codigo is not None else ["-m", "ia.leitura"]
    comando += argumentos
    return subprocess.run(comando, cwd=str(cwd), env=_ambiente() if env is None else env,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                          timeout=PRAZO)


def _copias_do_dockerfile() -> list[tuple[list[str], str]]:
    """As linhas COPY do Dockerfile, como (fontes, destino)."""
    linhas = []
    for linha in DOCKERFILE.read_text(encoding="utf-8").splitlines():
        partes = linha.split()
        if partes and partes[0] == "COPY":
            linhas.append((partes[1:-1], partes[-1]))
    return linhas


def _fontes_do_app() -> list[str]:
    """Os padrões de origem das linhas COPY que vão para /app (sem o requisitos.txt, que vai para /tmp)."""
    return [fonte for fontes, destino in _copias_do_dockerfile() if not destino.startswith("/")
            for fonte in fontes]


def _copiar_arvore_do_conteiner(destino: Path) -> list[str]:
    """Copia byte a byte, para `destino`, o que as linhas COPY do Dockerfile levam para /app."""
    copiados = []
    for padrao in _fontes_do_app():
        achados = sorted(RAIZ.glob(padrao))
        assert achados, f"o padrão {padrao} do Dockerfile não acha nada no repositório"
        for origem in achados:
            relativo = origem.relative_to(RAIZ).as_posix()
            alvo = destino / relativo
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_bytes(origem.read_bytes())
            copiados.append(relativo)
    return sorted(copiados)


def _crlf(dados: bytes) -> bytes:
    return dados.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def _marcador(pasta: Path) -> tuple[bytes, Path]:
    """Uma linha de Python que, se executada, cria o arquivo `marca` em `pasta`."""
    marca = pasta / "executou"
    linha = f"import pathlib; pathlib.Path({str(marca)!r}).write_text('sim')\n".encode("utf-8")
    return linha, marca


def _texto(caminho: Path) -> str:
    return caminho.read_text(encoding="utf-8")


def _bash() -> str | None:
    """O bash do GNU com tar do GNU que aceita --sort, ou None (aí o teste é pulado)."""
    bash = shutil.which("bash")
    if bash is None:
        return None
    try:
        versao = subprocess.run([bash, "-c", "bash --version; tar --version; tar --help"], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=60,
                                stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if versao.returncode != 0 or "GNU bash" not in versao.stdout or "GNU tar" not in versao.stdout \
            or "--sort" not in versao.stdout:
        return None
    return bash


def _barra(caminho: Path) -> str:
    """Caminho com barras normais, que o bash do Windows (Git) e o do Linux entendem."""
    return str(caminho).replace("\\", "/")


# --verificar no repositório

def test_verificar_local():
    # O do plano, com stdin=DEVNULL: no Windows, sob o pytest, herdar a entrada dá WinError 6.
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "ia.leitura", "--verificar"], cwd=RAIZ,
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["hashes"]["regras"] == SHA_REGRAS


def test_verificar_imprime_o_combinado():
    r = _rodar(["--verificar"], RAIZ)
    assert r.returncode == 0, r.stderr
    assert r.stderr == ""
    assert r.stdout.count("\n") == 1, "uma linha de JSON"
    saida = json.loads(r.stdout)
    assert set(saida) == {"leitura", "python", "numpy", "opencv", "hashes", "endireitar", "pedido_sha256"}
    assert saida["leitura"] == VERSAO
    assert saida["python"] == platform.python_version()
    import cv2
    import numpy
    assert saida["numpy"] == numpy.__version__ and saida["opencv"] == cv2.__version__
    assert saida["hashes"] == {"regras": SHA_REGRAS, "catalogo": SHA_CATALOGO, "conferencia_de_datas": SHA_DATAS}
    assert saida["pedido_sha256"] == SHA_PEDIDO
    endireitar = saida["endireitar"]
    assert endireitar["sha256"] == SHA_ENDIREITAR
    # Página branca: o endireitar não tem confiança e devolve a mesma imagem, que já cabe.
    assert endireitar["estado"] == "sem_confianca"
    assert (endireitar["largura"], endireitar["altura"]) == (64, 90)
    assert endireitar["png_bytes"] > 0


def test_impressoes_fixadas_batem_com_os_arquivos():
    assert principal.HASHES_FIXADOS == {"preparo/endireitar.py": SHA_ENDIREITAR,
                                        "testes/conferir_datas.py": SHA_DATAS}
    for arquivo, esperada in principal.HASHES_FIXADOS.items():
        assert hashlib.sha256((regras.POC / arquivo).read_bytes()).hexdigest() == esperada


def test_verificar_sem_rede():
    # Um gancho de auditoria derruba o processo na primeira operação de rede (criar soquete,
    # resolver nome, conectar, escutar). O --verificar tem de terminar sem nenhuma.
    codigo = (
        "import os, sys\n"
        "def gancho(evento, argumentos):\n"
        "    if evento.startswith('socket.') or evento == 'urllib.Request':\n"
        "        os.write(2, ('REDE: ' + evento + '\\n').encode())\n"
        "        os._exit(97)\n"
        "sys.addaudithook(gancho)\n"
        "import runpy\n"
        "sys.argv = ['ia.leitura', '--verificar']\n"
        "runpy.run_module('ia.leitura', run_name='__main__', alter_sys=True)\n"
    )
    r = _rodar([], RAIZ, codigo=codigo)
    assert r.returncode == 0, r.stderr
    assert "REDE" not in r.stderr
    assert json.loads(r.stdout)["hashes"]["regras"] == SHA_REGRAS


def test_verificar_ignora_as_variaveis_do_servico(tmp_path):
    # Sem variáveis: configuração inválida de propósito não muda nada, e nada é lido do arquivo apontado.
    sem = _rodar(["--verificar"], RAIZ)
    com = _rodar(["--verificar"], RAIZ, env=_ambiente(
        LEITURA_ENDERECO="0.0.0.0", LEITURA_PORTA="nada", LEITURA_CODIGO="curto",
        LEITURA_CODIGO_ARQUIVO=str(tmp_path / "nao-existe"), LEITURA_URL_MODELO="http://10.0.0.1:1"))
    assert sem.returncode == 0 and com.returncode == 0, com.stderr
    assert com.stdout == sem.stdout
    assert com.stderr == ""


@pytest.mark.parametrize("argumentos", [["--verificar", "--verificar"], ["--verificar", "x"], ["x", "--verificar"]])
def test_verificar_com_argumento_a_mais(argumentos):
    r = _rodar(argumentos, RAIZ)
    assert r.returncode == 2
    assert r.stdout == ""
    assert "uso" in r.stderr and "Traceback" not in r.stderr


# --verificar e o serviço numa cópia da árvore do contêiner

def test_verificar_na_arvore_do_conteiner(tmp_path):
    # A cópia leva só o que as linhas COPY do Dockerfile levam: se o --verificar passa nela,
    # nada de fora da imagem é necessário.
    _copiar_arvore_do_conteiner(tmp_path)
    r = _rodar(["--verificar"], tmp_path)
    assert r.returncode == 0, r.stderr
    assert r.stdout == _rodar(["--verificar"], RAIZ).stdout


@pytest.mark.parametrize("arquivo", [
    "poc/testes/conferir_leitura.py", "poc/testes/juntar_nomes.py", "poc/testes/medir.py",
    "poc/laudos-sinteticos/catalogo_exames.json", "poc/preparo/endireitar.py", "poc/testes/conferir_datas.py",
])
def test_verificar_recusa_copia_em_crlf(tmp_path, arquivo):
    # Foco da revisão 5: um congelado ou fixado com fim de linha CRLF, como numa cópia vinda do
    # Windows, faz o --verificar sair com 2, sem JSON, sem traceback e com o nome do arquivo.
    _copiar_arvore_do_conteiner(tmp_path)
    caminho = tmp_path / arquivo
    caminho.write_bytes(_crlf(caminho.read_bytes()))
    r = _rodar(["--verificar"], tmp_path)
    assert r.returncode == 2, r.stderr
    assert r.stdout == ""
    assert "arquivo congelado violado" in r.stderr and arquivo.removeprefix("poc/") in r.stderr
    assert "Traceback" not in r.stderr


@pytest.mark.parametrize("arquivo", ["poc/preparo/endireitar.py", "poc/testes/conferir_datas.py"])
@pytest.mark.parametrize("argumentos", [["--verificar"], []], ids=["verificar", "servico"])
def test_fixado_alterado_nunca_executa(tmp_path, arquivo, argumentos):
    # endireitar.py e conferir_datas.py têm impressão fixada em __main__.py, conferida sobre os bytes
    # antes de importar o serviço: o arquivo alterado não chega a ser executado, nem pelo --verificar
    # nem pela subida do serviço, e a saída é 2 com o nome do arquivo.
    arvore = tmp_path / "arvore"
    _copiar_arvore_do_conteiner(arvore)
    linha, marca = _marcador(tmp_path)
    caminho = arvore / arquivo
    caminho.write_bytes(linha + caminho.read_bytes())
    r = _rodar(argumentos, arvore)
    assert r.returncode == 2, r.stderr
    assert r.stdout == ""
    assert f"arquivo congelado violado: {arquivo.removeprefix('poc/')}" in r.stderr
    assert "Traceback" not in r.stderr
    assert not marca.exists(), "o arquivo alterado foi executado"


def test_conferencia_dos_bytes_executados(monkeypatch):
    # Depois da importação, as impressões dos bytes que imagem.py e regras.py executaram também
    # são conferidas (fecha a janela entre a conferência e a carga).
    from ia.leitura import imagem
    principal._conferir_executados()
    monkeypatch.setattr(imagem, "SHA256_ENDIREITAR", "0" * 64)
    with pytest.raises(principal.FixadoViolado) as erro:
        principal._conferir_executados()
    assert erro.value.arquivo == "preparo/endireitar.py"


def test_verificar_em_processo_falha_sem_json(monkeypatch, capsys):
    # Se a página branca não passar pelo endireitar (exceção dentro dele), a verificação falha.
    from ia.leitura import imagem
    monkeypatch.setattr(imagem, "endireitar_pagina", lambda bgr: (bgr, "erro"))
    assert principal._principal(["--verificar"]) == 2
    saida = capsys.readouterr()
    assert saida.out == "" and "endireitar" in saida.err


@pytest.mark.parametrize("arquivo", ["preparo/endireitar.py", "testes/conferir_datas.py"])
@pytest.mark.parametrize("argumentos", [["--verificar"], ["--nada"]], ids=["verificar", "servico"])
def test_principal_confere_os_bytes_executados(monkeypatch, capsys, arquivo, argumentos):
    # O _principal chama a conferência dos bytes executados, no --verificar e na subida do serviço.
    from ia.leitura import imagem
    if arquivo == "preparo/endireitar.py":
        monkeypatch.setattr(imagem, "SHA256_ENDIREITAR", "0" * 64)
    else:
        original = regras.hashes
        monkeypatch.setattr(regras, "hashes", lambda: {**original(), "conferencia_de_datas": "0" * 64})
    assert principal._principal(argumentos) == 2
    saida = capsys.readouterr()
    assert saida.out == ""
    assert f"arquivo congelado violado: {arquivo}" in saida.err
    assert "uso" not in saida.err, "a conferência vem antes do serviço"


@pytest.mark.parametrize("caso", ["nao_e_png", "outra_imagem"])
def test_verificar_recusa_png_que_nao_volta(monkeypatch, capsys, caso):
    # O PNG da página de teste é decodificado de volta e comparado com a matriz.
    import base64

    import cv2
    import numpy as np

    from ia.leitura import imagem
    if caso == "nao_e_png":
        dados = b"isto nao e png"
    else:
        dados = cv2.imencode(".png", np.zeros((90, 64, 3), np.uint8))[1].tobytes()
    monkeypatch.setattr(imagem, "png_base64", lambda bgr: (base64.b64encode(dados).decode("ascii"), len(dados)))
    assert principal._principal(["--verificar"]) == 2
    saida = capsys.readouterr()
    assert saida.out == "" and "PNG" in saida.err


# Dockerfile e requisitos

def test_dockerfile_e_requisitos_exatos():
    assert DOCKERFILE.read_bytes() == DOCKERFILE_EXATO.encode("utf-8")
    assert REQUISITOS.read_bytes() == REQUISITOS_EXATO.encode("utf-8")


def test_dockerfile_leva_o_necessario_e_so_isso():
    texto = _texto(DOCKERFILE)
    fontes = [fonte for fontes, _ in _copias_do_dockerfile() for fonte in fontes]
    for necessaria in ("poc/testes/conferir_leitura.py", "poc/testes/juntar_nomes.py", "poc/testes/medir.py",
                       "poc/testes/conferir_datas.py", "poc/laudos-sinteticos/catalogo_exames.json",
                       "poc/preparo/endireitar.py", "ia/__init__.py", "ia/comum/*.py", "ia/leitura/*.py"):
        assert necessaria in fontes, necessaria
    for fonte in fontes:
        assert not (fonte.startswith("ia/") and "testes/" in fonte), fonte
        assert "maquina" not in fonte, fonte
        assert "__pycache__" not in fonte and not fonte.endswith(".pyc"), fonte
    assert "USER 65534:65534" in texto.splitlines()
    assert REQUISITOS.read_text(encoding="utf-8").splitlines() == ["numpy==2.4.2", "opencv-python-headless==5.0.0.93"]
    # Nenhum segredo nem porta na imagem: o código de acesso vem de arquivo montado ao rodar.
    assert "LEITURA_" not in texto and "EXPOSE" not in texto and "ARG" not in texto


def _modulo_para_arquivo(nome: str) -> Path | None:
    base = RAIZ.joinpath(*nome.split("."))
    if base.with_suffix(".py").is_file():
        return base.with_suffix(".py")
    if (base / "__init__.py").is_file():
        return base / "__init__.py"
    return None


def _arquivos_do_servico() -> set[str]:
    """Fecho das importações de dentro de ia/ a partir de ia/leitura/__main__.py, mais os pacotes."""
    pendentes, vistos = ["ia.leitura.__main__"], set()
    while pendentes:
        nome = pendentes.pop()
        if nome in vistos:
            continue
        vistos.add(nome)
        arvore = ast.parse(_modulo_para_arquivo(nome).read_text(encoding="utf-8"))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                pendentes += [a.name for a in no.names if a.name.split(".")[0] == "ia"]
            elif isinstance(no, ast.ImportFrom) and no.level == 0 and (no.module or "").split(".")[0] == "ia":
                pendentes.append(no.module)
                pendentes += [f"{no.module}.{a.name}" for a in no.names
                              if _modulo_para_arquivo(f"{no.module}.{a.name}") is not None]
    modulos = set(vistos)
    for nome in vistos:
        partes = nome.split(".")
        modulos |= {".".join(partes[:i]) for i in range(1, len(partes))}
    return {_modulo_para_arquivo(nome).relative_to(RAIZ).as_posix() for nome in modulos}


def _arquivos_de_poc() -> set[str]:
    """O que o serviço lê de poc/: os congelados, os módulos carregados por regras.py e os fixados."""
    relativos = set(regras.HASHES_CONGELADOS) | {arquivo for _, arquivo in regras.MODULOS_CARREGADOS}
    relativos |= set(principal.HASHES_FIXADOS)
    return {f"poc/{r}" for r in relativos}


def _arquivos_da_imagem_no_roteiro() -> list[str]:
    achado = re.search(r"^ARQUIVOS_DA_IMAGEM=\(\n(.*?)\n\)$", _texto(MONTAR), re.S | re.M)
    assert achado, "montar-imagem-leitura.sh sem a lista ARQUIVOS_DA_IMAGEM"
    return achado.group(1).split()


def test_imagem_leva_so_o_que_o_servico_usa():
    # O contexto do docker build é montado só com esta lista. Ela tem de ser exatamente o fecho das
    # importações do serviço mais o que ele lê de poc/: nada a menos (a imagem não subiria) e nada a
    # mais (paridade.py, reconstruir.py, ficticios.py e afins ficam fora).
    lista = _arquivos_da_imagem_no_roteiro()
    assert lista == sorted(lista) and len(lista) == len(set(lista))
    esperado = _arquivos_do_servico() | _arquivos_de_poc()
    assert set(lista) == esperado
    assert {"ia/leitura/paridade.py", "ia/leitura/reconstruir.py", "ia/comum/ficticios.py"}.isdisjoint(lista)
    # Cada arquivo da lista é pego por uma linha COPY do Dockerfile, e cada linha COPY pega algum.
    fontes = _fontes_do_app()
    for arquivo in lista:
        assert any(fnmatch.fnmatchcase(arquivo, f) for f in fontes), arquivo
    for fonte in fontes:
        assert any(fnmatch.fnmatchcase(arquivo, fonte) for arquivo in lista), fonte


# Roteiros de nuvem

def test_roteiros_existem_sem_cr_e_sem_travessao():
    for roteiro in (EMPACOTAR, MONTAR):
        dados = roteiro.read_bytes()
        assert dados.startswith(b"#!/bin/bash\n"), roteiro.name
        assert b"\r" not in dados, roteiro.name
        assert not any(c in dados.decode("utf-8") for c in PROIBIDOS), roteiro.name
    for arquivo in (DOCKERFILE, REQUISITOS, Path(principal.__file__), Path(__file__)):
        texto = arquivo.read_text(encoding="utf-8")
        assert not any(c in texto for c in PROIBIDOS), arquivo.name


def test_roteiros_passam_no_bash_n():
    bash = _bash()
    if bash is None:
        pytest.skip("sem bash e tar do GNU")
    # Um arquivo por chamada: "bash -n a b" só confere "a" (o "b" vira argumento).
    for roteiro in (EMPACOTAR, MONTAR):
        r = subprocess.run([bash, "-n", _barra(roteiro)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, stdin=subprocess.DEVNULL)
        assert r.returncode == 0 and r.stdout == "" and r.stderr == "", (roteiro.name, r.stderr)


def _sem_comentarios(texto: str) -> str:
    return "\n".join(l for l in texto.splitlines() if not l.lstrip().startswith("#"))


def test_montar_imagem_tem_as_travas():
    texto = _texto(MONTAR)
    codigo = _sem_comentarios(texto)
    linhas_path = [l for l in codigo.splitlines() if re.match(r"\s*(export\s+)?PATH=", l)]
    assert linhas_path and all("/snap/bin" in l for l in linhas_path)
    for trecho in ('VERSAO_LEITURA', 'codigo/leitura/$VERSAO', 'codigo.tar.sha256',
                   'docker build --pull -t "$IMAGEM" -f ia/leitura/conteiner/Dockerfile .',
                   'docker run --rm --network none --read-only --user 65534:65534 "$IMAGEM" --verificar',
                   'docker save "$IMAGEM"', 'artefatos/conteineres/leitura-$VERSAO.tar',
                   'artefatos/conteineres/leitura-$VERSAO.json', 'RepoDigests', 'pip freeze',
                   'IMAGEM MONTADA'):
        assert trecho in codigo, trecho
    # O passo do coordenador: NAT da faixa de preparo ligado pelo código antes, desligado no fim da sessão.
    for trecho in ('nat_preparo_ligado=true', 'nat_preparo_ligado=false', 'google_compute_router_nat.preparo[0]'):
        assert trecho in texto, trecho
    # Não sobrescreve: a existência do .tar e do .json no depósito é conferida antes de montar e
    # de novo antes de enviar, e nada confere depois do envio.
    montagem, envio = codigo.index("docker build"), codigo.index('docker save "$IMAGEM"')
    for destino in ("$DESTINO_TAR", "$DESTINO_JSON"):
        chamadas = [m.start() for m in re.finditer(re.escape(f'ja_existe "{destino}" && parar'), codigo)]
        assert len(chamadas) == 2, destino
        assert chamadas[0] < montagem < chamadas[1] < envio, destino
    assert codigo.rindex("ja_existe") < envio
    # Nenhum segredo, nenhuma porta publicada, nada privilegiado.
    for proibido in ("LEITURA_CODIGO", "--privileged", "--network host", "secrets."):
        assert proibido not in codigo, proibido
    for linha in codigo.splitlines():
        if "docker run" in linha:
            assert not re.search(r"\s(-p|--publish)(\s|=)", linha), linha


def _funcoes_do_montar() -> str:
    """As funções lembrete_nat, desfazer_envio e parar, como estão no roteiro."""
    texto = _texto(MONTAR)
    blocos = []
    for nome in ("lembrete_nat", "desfazer_envio", "parar"):
        achado = re.search(rf"^{nome}\(\) \{{\n.*?\n\}}$", texto, re.S | re.M)
        assert achado, f"montar-imagem-leitura.sh sem a função {nome}"
        blocos.append(achado.group(0))
    return "\n".join(blocos)


def test_montar_lembra_o_nat_em_toda_parada():
    # O NAT da faixa de preparo é desligado depois de qualquer parada, não só depois do sucesso:
    # o lembrete sai dentro de parar (todo PARADO) e no fim do caminho feliz.
    codigo = _sem_comentarios(_texto(MONTAR))
    parar = re.search(r"^parar\(\) \{\n(.*?)\n\}$", codigo, re.S | re.M).group(1)
    assert "lembrete_nat" in parar
    lembrete = re.search(r"^lembrete_nat\(\) \{\n(.*?)\n\}$", codigo, re.S | re.M).group(1)
    assert "desligar o NAT" in lembrete and "qualquer parada" in lembrete
    fim = codigo[codigo.rindex("IMAGEM MONTADA") - 400:]
    assert "lembrete_nat" in fim


def test_montar_parar_imprime_o_lembrete():
    bash = _bash()
    if bash is None:
        pytest.skip("sem bash e tar do GNU")
    roteiro = _funcoes_do_montar() + '\nENVIOU_TAR=0\nENVIOU_JSON=0\nparar "motivo de teste"\necho "NAO CHEGA"\n'
    r = subprocess.run([bash, "-c", roteiro], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=60, stdin=subprocess.DEVNULL)
    assert r.returncode == 1
    linhas = r.stdout.splitlines()
    assert linhas[0] == "PARADO: motivo de teste"
    assert any("desligar o NAT" in l and "qualquer parada" in l for l in linhas[1:])
    assert "NAO CHEGA" not in r.stdout


def test_empacotar_tem_as_travas():
    texto = _texto(EMPACOTAR)
    for trecho in ("--sort=name", "--mtime='2026-11-23 00:00Z'", "--owner=0 --group=0 --numeric-owner",
                   '-X utf8 -m ia.leitura --verificar', "poc/testes/maquina/ler_pelo_servico.py",
                   "codigo.tar.sha256", "ia/leitura/conteiner"):
        assert trecho in texto, trecho
    assert "gcloud" not in texto.replace("gcloud-poc.sh", "")


# Empacotamento de verdade, numa cópia

def _arvore_para_empacotar(destino: Path) -> list[str]:
    """Cópia com o que o empacotamento leva, mais iscas que ele não pode levar. Devolve o esperado no tar."""
    esperado = set(_copiar_arvore_do_conteiner(destino))
    for padrao in ("ia/comum/*.py", "ia/leitura/*.py", "ia/leitura/conteiner/*"):
        for origem in RAIZ.glob(padrao):
            if origem.is_file():
                relativo = origem.relative_to(RAIZ).as_posix()
                (destino / relativo).parent.mkdir(parents=True, exist_ok=True)
                (destino / relativo).write_bytes(origem.read_bytes())
                esperado.add(relativo)
    cliente = destino / "poc/testes/maquina/ler_pelo_servico.py"
    cliente.parent.mkdir(parents=True, exist_ok=True)
    cliente.write_bytes('"""Cliente fictício, só para o teste do empacotamento."""\n'.encode("utf-8"))
    esperado.add("poc/testes/maquina/ler_pelo_servico.py")
    for lote in LOTES_DO_PACOTE:
        (destino / lote).parent.mkdir(parents=True, exist_ok=True)
        (destino / lote).write_bytes((RAIZ / lote).read_bytes())
        esperado.add(lote)
    # Outros registros de lote não vão: só os três das rodadas do serviço.
    for isca in ("poc/testes/lotes/L-20261121-01.json", "poc/testes/lotes/L-20261119-01.json"):
        (destino / isca).write_bytes(b'{"lote": "isca"}\n')
    roteiro = destino / "infra/poc-gcp/maquina/empacotar-leitura.sh"
    roteiro.parent.mkdir(parents=True, exist_ok=True)
    roteiro.write_bytes(EMPACOTAR.read_bytes())
    for isca in ("ia/leitura/__pycache__/servico.cpython-314.pyc", "ia/comum/__pycache__/pontos.cpython-312.pyc",
                 "ia/leitura/conteiner/__pycache__/x.pyc", "poc/testes/__pycache__/medir.cpython-314.pyc",
                 "ia/leitura/testes/test_isca.py", "poc/testes/maquina/ler_laudos.py", "poc/testes/medir_isca.py",
                 "ia/caixa/isca.py"):
        (destino / isca).parent.mkdir(parents=True, exist_ok=True)
        (destino / isca).write_bytes(b"# isca\n")
    return sorted(esperado)


def _empacotar(bash: str, arvore: Path, saida: Path):
    env = _ambiente(PYTHON=_barra(Path(sys.executable)))
    return subprocess.run([bash, _barra(arvore / "infra/poc-gcp/maquina/empacotar-leitura.sh"), _barra(saida)],
                          cwd=str(arvore), env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=PRAZO, stdin=subprocess.DEVNULL)


def test_empacotar_monta_tar_reprodutivel(tmp_path):
    bash = _bash()
    if bash is None:
        pytest.skip("sem bash e tar do GNU")
    arvore = tmp_path / "arvore"
    esperado = _arvore_para_empacotar(arvore)
    primeira = _empacotar(bash, arvore, tmp_path / "saida1")
    assert primeira.returncode == 0, primeira.stdout + primeira.stderr
    tar = tmp_path / "saida1" / "codigo.tar"
    with tarfile.open(tar) as pacote:
        membros = pacote.getmembers()
    nomes = [m.name for m in membros]
    assert nomes == esperado
    assert [n for n in nomes if n.startswith("poc/")] == POC_DO_PACOTE
    assert not any("__pycache__" in n or n.endswith(".pyc") or "/testes/test_" in n for n in nomes)
    meia_noite = datetime(2026, 11, 23, tzinfo=timezone.utc).timestamp()
    for membro in membros:
        assert membro.isfile()
        assert (membro.uid, membro.gid, membro.uname, membro.gname) == (0, 0, "", "")
        assert membro.mtime == meia_noite
        assert membro.mode & 0o444 == 0o444 and membro.mode & 0o022 == 0
    with tarfile.open(tar) as pacote:
        for nome in nomes:
            assert pacote.extractfile(nome).read() == (arvore / nome).read_bytes(), nome
    sha = hashlib.sha256(tar.read_bytes()).hexdigest()
    assert (tmp_path / "saida1" / "codigo.tar.sha256").read_bytes() == f"{sha}  codigo.tar\n".encode("ascii")
    # Reprodutível: de novo, noutra pasta, o mesmo tar byte a byte.
    segunda = _empacotar(bash, arvore, tmp_path / "saida2")
    assert segunda.returncode == 0, segunda.stdout + segunda.stderr
    assert (tmp_path / "saida2" / "codigo.tar").read_bytes() == tar.read_bytes()


def test_empacotar_recusa_saida_dentro_do_repositorio(tmp_path):
    bash = _bash()
    if bash is None:
        pytest.skip("sem bash e tar do GNU")
    arvore = tmp_path / "arvore"
    _arvore_para_empacotar(arvore)
    r = _empacotar(bash, arvore, arvore / "saida")
    assert r.returncode != 0
    assert "PARADO" in r.stdout + r.stderr
    assert not (arvore / "saida" / "codigo.tar").exists()


def test_empacotar_para_se_o_verificar_falha(tmp_path):
    bash = _bash()
    if bash is None:
        pytest.skip("sem bash e tar do GNU")
    arvore = tmp_path / "arvore"
    _arvore_para_empacotar(arvore)
    endireitar = arvore / "poc/preparo/endireitar.py"
    endireitar.write_bytes(_crlf(endireitar.read_bytes()))
    r = _empacotar(bash, arvore, tmp_path / "saida")
    assert r.returncode != 0
    assert "PARADO" in r.stdout + r.stderr
    assert not (tmp_path / "saida" / "codigo.tar").exists()


def test_empacotar_nomeia_os_tres_lotes():
    # Os três registros vão nomeados um a um, nunca por padrão sobre poc/testes/lotes/.
    codigo = _sem_comentarios(_texto(EMPACOTAR))
    for lote in LOTES_DO_PACOTE:
        assert codigo.count(lote) == 1, lote
    assert not re.search(r"poc/testes/lotes/[^\s]*[*?]", codigo)
    assert all((RAIZ / lote).is_file() for lote in LOTES_DO_PACOTE)


@pytest.mark.parametrize("lote", LOTES_DO_PACOTE)
def test_empacotar_para_sem_um_lote(tmp_path, lote):
    bash = _bash()
    if bash is None:
        pytest.skip("sem bash e tar do GNU")
    arvore = tmp_path / "arvore"
    _arvore_para_empacotar(arvore)
    (arvore / lote).unlink()
    r = _empacotar(bash, arvore, tmp_path / "saida")
    assert r.returncode != 0
    assert f"falta {lote}" in r.stdout + r.stderr
    assert not (tmp_path / "saida" / "codigo.tar").exists()


def test_empacotar_para_sem_o_cliente(tmp_path):
    bash = _bash()
    if bash is None:
        pytest.skip("sem bash e tar do GNU")
    arvore = tmp_path / "arvore"
    _arvore_para_empacotar(arvore)
    (arvore / "poc/testes/maquina/ler_pelo_servico.py").unlink()
    r = _empacotar(bash, arvore, tmp_path / "saida")
    assert r.returncode != 0
    assert "ler_pelo_servico.py" in r.stdout + r.stderr
    assert not (tmp_path / "saida" / "codigo.tar").exists()
