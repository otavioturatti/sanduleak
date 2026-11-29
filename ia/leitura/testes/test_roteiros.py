"""Roteiros das rodadas com placa (Tarefa 10): rodar-rodada-servico.sh e gerar-tarefas-leitura.sh.

Nada aqui toca a nuvem. O texto dos roteiros é conferido direto; o gerador roda de verdade
numa pasta temporária; e o roteiro da rodada roda num ensaio, numa cópia em que só mudam o
PATH (programas falsos de docker, gcloud, curl, ss, stat, hostname, chown, sleep e python3
na frente) e as pastas /dados, /opt/poc e /dev/shm (para dentro da pasta temporária). O
depósito do ensaio é uma pasta; o cliente das rodadas é um falso que grava um registro
mínimo. Os testes que rodam bash precisam do bash e do tar do GNU; sem eles, são pulados.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]
MAQUINA = RAIZ / "infra" / "poc-gcp" / "maquina"
RODAR = MAQUINA / "rodar-rodada-servico.sh"
GERAR = MAQUINA / "gerar-tarefas-leitura.sh"
V3 = MAQUINA / "rodar-rodada-v3.sh"
LER_LAUDOS = RAIZ / "poc" / "testes" / "maquina" / "ler_laudos.py"

# Os caracteres proibidos, montados pelo código para não aparecerem neste arquivo.
PROIBIDOS = "".join(chr(c) for c in range(0x2012, 0x2016))
SHA_LEITOR = "17cc87e36e471fb280f65e9c77f775901e350570a793feaa97b7d0230a118dc7"
DEPOSITO = "gs://sanduleak-exemplo-poc"
DATA = "20261124"
IP = "10.10.1.5"
LINHA_PATH = "export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin"

# A tabela da tarefa: (sufixo, lote, dpi, reiniciar). Último dígito: 0 = L-04, 1 = L-05,
# 2 = L-06; dígito do meio: passada; série 5 a 150 pontos por polegada, série 6 a 200;
# REINICIAR=1 na primeira de cada passada.
TABELA = [
    ("510", "L-20261121-04", 150, True), ("511", "L-20261121-05", 150, False), ("512", "L-20261121-06", 150, False),
    ("520", "L-20261121-04", 150, True), ("521", "L-20261121-05", 150, False), ("522", "L-20261121-06", 150, False),
    ("530", "L-20261121-04", 150, True), ("531", "L-20261121-05", 150, False), ("532", "L-20261121-06", 150, False),
    ("610", "L-20261121-04", 200, True), ("611", "L-20261121-05", 200, False), ("612", "L-20261121-06", 200, False),
    ("620", "L-20261121-04", 200, True), ("621", "L-20261121-05", 200, False), ("622", "L-20261121-06", 200, False),
    ("630", "L-20261121-04", 200, True), ("631", "L-20261121-05", 200, False), ("632", "L-20261121-06", 200, False),
]


def _texto(caminho: Path) -> str:
    return caminho.read_text(encoding="utf-8")


def _sem_comentarios(texto: str) -> str:
    return "\n".join(l for l in texto.splitlines() if not l.lstrip().startswith("#"))


def _comando_juntado(codigo: str, comeco: str) -> str:
    """O comando que começa com `comeco`, com as linhas de continuação (barra no fim) juntadas."""
    linhas = codigo.splitlines()
    for i, linha in enumerate(linhas):
        if linha.strip().startswith(comeco):
            partes = [linha.strip()]
            while partes[-1].endswith("\\"):
                partes[-1] = partes[-1][:-1].strip()
                i += 1
                partes.append(linhas[i].strip())
            return " ".join(partes)
    raise AssertionError(f"comando não achado: {comeco}")


def _bash() -> str | None:
    """O bash do GNU com tar do GNU, ou None (aí os testes que rodam bash são pulados)."""
    bash = shutil.which("bash")
    if bash is None:
        return None
    try:
        r = subprocess.run([bash, "-c", "bash --version; tar --version"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0 or "GNU bash" not in r.stdout or "GNU tar" not in r.stdout:
        return None
    return bash


BASH = _bash()
precisa_bash = pytest.mark.skipif(BASH is None, reason="sem bash e tar do GNU")


def _barra(caminho) -> str:
    """Caminho com barras normais (C:/...), que o bash do Git e o Python do Windows entendem."""
    return str(caminho).replace("\\", "/")


def _posix(caminho) -> str:
    """C:/x vira /c/x, a forma que serve no PATH do bash do Git (no PATH, o "C:" quebraria)."""
    texto = _barra(caminho)
    if re.match(r"^[A-Za-z]:/", texto):
        return "/" + texto[0].lower() + texto[2:]
    return texto


def _sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


# Texto do roteiro da rodada

def test_rodar_rodada_servico_tem_as_travas():
    texto = (MAQUINA / "rodar-rodada-servico.sh").read_text(encoding="utf-8")
    # Correção 1 (R32): o arquivo do código saiu de /dev/shm (o vLLM com --ipc=host enxerga o /dev/shm do
    # hospedeiro) e foi para /run/leitura-codigo/.
    for trecho in ("-name '*.pdf'", "127.0.0.1:8000:8000", "--read-only", "--cap-drop ALL", "--network host",
                   "/run/leitura-codigo", "LEITURA_CODIGO_ARQUIVO", "sport = :8000", "quadros/$LOTE/$DPI/"):
        assert trecho in texto
    assert "pdftoppm" not in texto and "entrada/" not in texto and "LEITURA_DEVOLVER" not in texto


def test_roteiros_existem_sem_cr_e_sem_travessao():
    for roteiro in (RODAR, GERAR):
        dados = roteiro.read_bytes()
        assert dados.startswith(b"#!/bin/bash\n"), roteiro.name
        assert b"\r" not in dados, roteiro.name
        assert not any(c in dados.decode("utf-8") for c in PROIBIDOS), roteiro.name
    assert not any(c in _texto(Path(__file__)) for c in PROIBIDOS)


@precisa_bash
@pytest.mark.parametrize("roteiro", [RODAR, GERAR], ids=lambda r: r.name)
def test_roteiros_passam_no_bash_n(roteiro):
    # Um arquivo por chamada: "bash -n a b" só confere "a" (o "b" vira argumento).
    r = subprocess.run([BASH, "-n", _barra(roteiro)], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60, stdin=subprocess.DEVNULL)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == "", r.stderr


def test_path_inclui_snap_bin():
    # O gcloud das máquinas fica em /snap/bin: um PATH sem ele quebra toda cópia do depósito.
    for roteiro in (RODAR, GERAR):
        codigo = _sem_comentarios(_texto(roteiro))
        for linha in codigo.splitlines():
            if re.match(r"\s*(export\s+)?PATH=", linha):
                assert "/snap/bin" in linha, (roteiro.name, linha)
    assert LINHA_PATH in _texto(RODAR)


def test_vllm_copiado_sem_mudanca_do_v3():
    # Passo 3: as linhas 60 a 118 do rodar-rodada-v3.sh, sem mudança e na mesma ordem.
    v3 = _texto(V3).splitlines()
    assert v3[59].startswith("assinatura_de()") and v3[117] == "  fi"
    trecho = "\n".join(v3[59:118]) + "\n"
    texto = _texto(RODAR)
    assert texto.count(trecho) == 1
    # O ramo do vLLM fica fechado logo depois do trecho copiado.
    depois = texto[texto.index(trecho) + len(trecho):]
    assert depois.startswith("fi\n")
    codigo = _sem_comentarios(texto)
    for trecho in ('SERVIDOR="vllm"', 'FRIO="0"', 'IMAGEM_VLLM="vllm/vllm-openai:latest"', 'MEMORIA_VLLM="0.90"',
                   'PESOS_TAR="pesos/hf-hub.tar"', 'CACHE_HF="/dados/hf"', 'ARTEFATOS="$DEPOSITO/artefatos"',
                   'CONTEXTO="${CONTEXTO:-16384}"'):
        assert trecho in codigo, trecho


def test_ordem_dos_passos():
    codigo = _sem_comentarios(_texto(RODAR))

    def em(trecho: str) -> int:
        assert trecho in codigo, trecho
        return codigo.index(trecho)

    passos = [
        em("-name '*.pdf'"),                                   # 1. nenhum PDF na máquina
        em("codigo/leitura/$VERSAO_LEITURA/codigo.tar"),       # 2. código
        em("codigo/ler_laudos_v3.py"),
        em("quadros/$LOTE/$DPI/"),
        em("docker run -d --gpus all --ipc=host -p 127.0.0.1:8000:8000"),  # 3. vLLM
        em("ss -ltnH 'sport = :8000'"),
        em("leitura-$VERSAO_LEITURA.json"),                    # 4. imagem do serviço
        em("docker load -i"),
        em("import secrets"),                                  # 5. código de acesso
        em("docker run -d --name leitura"),                    # 6. serviço
        em("/saude"),
        em("ss -ltnH 'sport = :8100'"),
        em('python3 -I -B "$CLIENTE"'),                        # 7. cliente
        em('"$DEPOSITO/rodadas/$RODADA/rodada.json"'),          # 8. envio
    ]
    assert passos == sorted(passos)
    # Nenhuma cópia do depósito antes da busca por PDF.
    assert codigo.index("-name '*.pdf'") < codigo.index("gcloud storage cp")


def test_codigo_de_acesso_so_em_memoria():
    texto = _texto(RODAR)
    codigo = _sem_comentarios(texto)
    assert 'CODIGO_PASTA="/run/leitura-codigo"' in codigo
    assert 'CODIGO_ARQUIVO="$CODIGO_PASTA/codigo-de-acesso"' in codigo
    gerar = """python3 -c 'import secrets; print(secrets.token_urlsafe(48), end="")' > "$CODIGO_ARQUIVO\""""
    assert gerar in codigo
    # umask 077, a pasta 0700 nova e o trap que apaga a pasta vêm antes de o arquivo nascer.
    pasta = 'mkdir -m 0700 "$CODIGO_PASTA"'
    assert codigo.index("umask 077") < codigo.index(pasta) < codigo.index(gerar)
    assert codigo.index("trap limpar EXIT") < codigo.index(gerar)
    limpar = re.search(r"^limpar\(\) \{\n(.*?)\n\}$", codigo, re.S | re.M).group(1)
    assert 'rm -rf "$CODIGO_PASTA"' in limpar and 'docker rm -f leitura' in limpar
    assert 'chown 65534:65534 "$CODIGO_ARQUIVO"' in codigo and 'chmod 0600 "$CODIGO_ARQUIVO"' in codigo
    assert codigo.index(gerar) < codigo.index('chown 65534:65534 "$CODIGO_ARQUIVO"') < codigo.index(
        "docker run -d --name leitura")
    # Só o caminho do arquivo circula: o código nunca é lido para variável, argumento ou ambiente.
    assert "LEITURA_CODIGO=" not in codigo and "LEITURA_CODIGO " not in codigo
    for linha in codigo.splitlines():
        if "CODIGO_ARQUIVO" in linha:
            assert not re.search(r"\bcat\b|\$\(<|\bread\b|\becho\b|printf|docker exec", linha), linha
    assert '--codigo-arquivo "$CODIGO_ARQUIVO"' in codigo
    # Só o contêiner do serviço recebe o arquivo, montado como arquivo e só leitura.
    montagens = [l for l in codigo.splitlines() if "$CODIGO_" in l and re.search(r"\s-v\s|--mount", l)]
    assert montagens == ['  --user 65534:65534 --memory 8g --pids-limit 256 -v "$CODIGO_ARQUIVO":/run/segredos/codigo:ro \\']


def test_codigo_fora_do_dev_shm_e_conferido_de_dentro_do_vllm():
    # R32: o vLLM sobe com --ipc=host (linha do v3, sem mudança) e enxerga o /dev/shm do hospedeiro;
    # o código não pode voltar para lá, e o roteiro confere de dentro do vLLM que não o vê.
    codigo = _sem_comentarios(_texto(RODAR))
    atribuicoes = [l for l in codigo.splitlines() if re.match(r"\s*\w*CODIGO\w*=", l)]
    assert atribuicoes
    for linha in atribuicoes:
        assert "/dev/shm" not in linha, linha
    assert "--ipc=host" in _comando_juntado(codigo, "docker run -d --gpus all")
    exec_ = _comando_juntado(codigo, "DENTRO_DO_VLLM=")
    assert "docker exec vllm find /dev/shm /run" in exec_
    for trecho in ("-name 'leitura-codigo*'", "-name 'codigo-de-acesso*'", '-inum "$INODE_CODIGO"', "-printf"):
        assert trecho in exec_, trecho
    # A conferência fica entre o nascimento do código e a subida do serviço, e para com mensagem clara.
    posicao = codigo.index("DENTRO_DO_VLLM=")
    assert codigo.index('chmod 0600 "$CODIGO_ARQUIVO"') < posicao < codigo.index("docker run -d --name leitura")
    depois = codigo[posicao:codigo.index("docker run -d --name leitura")]
    assert 'parar "o vLLM enxerga o arquivo do código de acesso' in depois
    assert 'parar "não consegui conferir de dentro do vLLM' in depois
    # Nada do código entra no contêiner do vLLM: nem por argumento nem pela entrada.
    assert "docker exec -i" not in codigo and "docker exec --interactive" not in codigo


def test_conferencia_de_vazamento_antes_de_imprimir_e_de_enviar():
    codigo = _sem_comentarios(_texto(RODAR))
    funcao = re.search(r"^sem_codigo\(\) \{\n(.*?)\n\}$", codigo, re.S | re.M).group(1)
    assert 'grep -qF -f "$CODIGO_ARQUIVO"' in funcao
    # A saída do cliente e o docker logs vão para arquivos e só são impressos depois de conferidos.
    assert '> "$SAIDA_CLIENTE" 2>&1' in _comando_juntado(codigo, 'python3 -I -B "$CLIENTE"')
    assert 'docker logs leitura > "$LOG_LOCAL" 2>&1' in codigo
    assert 'docker logs --tail 30 leitura > "$LOG_FALHA" 2>&1' in codigo
    assert codigo.index('sem_codigo "$LOG_FALHA"') < codigo.index('cat "$LOG_FALHA"')
    assert codigo.index('sem_codigo "$SAIDA_CLIENTE" "$LOG_LOCAL"') < codigo.index('cat "$SAIDA_CLIENTE"')
    assert codigo.index('sem_codigo "$SAIDA_CLIENTE" "$LOG_LOCAL"') < codigo.index('tail -n 30 "$LOG_LOCAL"')
    assert codigo.index('sem_codigo "$SAIDA_LOCAL"') < codigo.index("gcloud storage cp --no-clobber")
    # Nenhum docker logs do serviço vai direto para a saída da tarefa.
    for linha in codigo.splitlines():
        if "docker logs" in linha and "leitura" in linha:
            assert ">" in linha, linha


@precisa_bash
@pytest.mark.parametrize("caso", ["achou", "nao_achou", "alvo_ausente", "codigo_vazio", "codigo_ausente"])
def test_sem_codigo_conta_erro_do_grep_como_falha(tmp_path, caso):
    # O grep que devolve 2 (arquivo que não se lê) é falha, não "não achou".
    funcoes = _sem_comentarios(_texto(RODAR))
    blocos = [re.search(rf"^{n}\(\) \{{\n.*?\n\}}$", funcoes, re.S | re.M).group(0) for n in ("parar", "sem_codigo")]
    codigo = "Ab3" + "x" * 61
    arquivo_codigo = tmp_path / "codigo"
    if caso != "codigo_ausente":
        arquivo_codigo.write_bytes(b"" if caso == "codigo_vazio" else codigo.encode("ascii"))
    alvo = tmp_path / "alvo.txt"
    if caso != "alvo_ausente":
        alvo.write_bytes((f"linha antes\n{codigo} no meio\n" if caso == "achou" else "só números: 200 12\n").encode())
    roteiro = ("\n".join(blocos) + f'\nCODIGO_ARQUIVO="{_barra(arquivo_codigo)}"\n'
               f'sem_codigo "{_barra(alvo)}"\necho "CONFERIDO"\n')
    r = subprocess.run([BASH, "-c", roteiro], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=60, stdin=subprocess.DEVNULL)
    if caso == "nao_achou":
        assert r.returncode == 0 and r.stdout.strip() == "CONFERIDO"
    else:
        assert r.returncode == 1 and r.stdout.startswith("PARADO: ") and "CONFERIDO" not in r.stdout, r.stdout
        assert codigo not in r.stdout + r.stderr


def test_docker_run_do_servico_exato():
    codigo = _sem_comentarios(_texto(RODAR))
    run = _comando_juntado(codigo, "docker run -d --name leitura")
    esperado = ('docker run -d --name leitura --network host --read-only --cap-drop ALL '
                '--security-opt no-new-privileges --user 65534:65534 --memory 8g --pids-limit 256 '
                '-v "$CODIGO_ARQUIVO":/run/segredos/codigo:ro -e LEITURA_ENDERECO="$IP" -e LEITURA_PORTA=8100 '
                '-e LEITURA_CODIGO_ARQUIVO=/run/segredos/codigo -e LEITURA_TETO_MODELO=16 '
                '"leitura:$VERSAO_LEITURA" >/dev/null || parar "o docker run do serviço de leitura falhou"')
    assert run == esperado
    # O mesmo serviço do produto: nenhuma variável além das quatro, nada privilegiado, nenhuma porta publicada.
    assert len(re.findall(r"\s-e\s", run)) == 4
    assert "--privileged" not in codigo
    runs = [_comando_juntado(codigo[m.start():], "docker run")
            for m in re.finditer(r"^\s*docker run .*$", codigo, re.M)]
    assert len(runs) == 2  # o do vLLM (copiado do v3) e o do serviço
    for run in runs:
        if re.search(r"\s(-p|--publish)(\s|=)", run):
            assert re.findall(r"\s(?:-p|--publish)[\s=](\S+)", run) == ["127.0.0.1:8000:8000"], run
    assert 'IP="$(hostname -I | awk \'{print $1}\')"' in codigo
    assert '--imagem-servico "$IMAGEM_SERVICO"' in codigo
    # M2: os dois identificadores saem do mesmo comando (docker image inspect) antes de comparar.
    assert "IMAGEM_DO_CONTEINER=\"$(docker inspect leitura --format '{{.Image}}')\"" in codigo
    assert "IMAGEM_SERVICO=\"$(docker image inspect \"$IMAGEM_DO_CONTEINER\" --format '{{.Id}}'" in codigo
    assert "IMAGEM_ID=\"$(docker image inspect \"$IMAGEM_LEITURA\" --format '{{.Id}}'" in codigo
    assert '[ "$IMAGEM_SERVICO" = "$IMAGEM_ID" ]' in codigo


def test_nao_toca_pdf_nem_laudo():
    texto = _texto(RODAR)
    for proibido in ("pdftoppm", "poppler", "apt-get", "entrada/", "LEITURA_DEVOLVER", "LEITURA_MODO", "/entrada"):
        assert proibido not in texto, proibido
    codigo = _sem_comentarios(texto)
    # O cliente roda isolado, sem gravar bytecode, sobre a pasta dos quadros da rodada.
    cliente = _comando_juntado(codigo, 'python3 -I -B "$CLIENTE"')
    for trecho in ('--rodada "$RODADA"', '--lote "$LOTE"', '--quadros "$PASTA_QUADROS"', '--dpi "$DPI"',
                   '--servico "http://$IP:8100"', '--codigo-arquivo "$CODIGO_ARQUIVO"', '--modelo "$MODELO"',
                   '--paralelo "$PARALELO"', '--preco-hora "$PRECO"', '--fonte-preco "$FONTE_PRECO"',
                   '--observacao "$OBSERVACAO"', '--imagem-servico "$IMAGEM_SERVICO"', '--leitor "$LEITOR"',
                   '--saida "/dados/saida/$RODADA.json"'):
        assert trecho in cliente, trecho
    assert 'PASTA_QUADROS="/dados/quadros/$LOTE/$DPI"' in codigo
    assert f'SHA_LEITOR="{SHA_LEITOR}"' in codigo


def test_toda_parada_lembra_o_nat():
    codigo = _sem_comentarios(_texto(RODAR))
    limpar = re.search(r"^limpar\(\) \{\n(.*?)\n\}$", codigo, re.S | re.M).group(1)
    assert "lembrete_nat" in limpar
    lembrete = re.search(r"^lembrete_nat\(\) \{\n(.*?)\n\}$", codigo, re.S | re.M).group(1)
    assert "NAT" in lembrete and "qualquer parada" in lembrete
    assert "trap 'exit 1' HUP INT TERM" in codigo


# Gerador

def _tabela_do_gerador() -> list[tuple[str, str, int, bool]]:
    achados = re.findall(r'^"(\d{3}) (L-\d{8}-\d{2}) (\d{3}) ([01])"$', _texto(GERAR), re.M)
    return [(s, l, int(d), r == "1") for s, l, d, r in achados]


def test_gerador_tem_as_18_rodadas():
    assert _tabela_do_gerador() == TABELA


def _gerar(*argumentos: str, cwd: Path = RAIZ, env: dict | None = None):
    return subprocess.run([BASH, _barra(GERAR), *argumentos], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120, stdin=subprocess.DEVNULL, env=env)


def _exports(texto: str) -> dict:
    valores = {}
    for linha in texto.splitlines():
        if linha.startswith("export "):
            for nome, valor in re.findall(r'(\w+)="([^"]*)"', linha):
                valores[nome] = valor
    return valores


@precisa_bash
def test_gerador_escreve_as_19_tarefas(tmp_path):
    pasta = tmp_path / "tarefas"
    pasta.mkdir()
    r = _gerar(DATA, _barra(pasta))
    assert r.returncode == 0, r.stdout + r.stderr
    nomes = sorted(p.name for p in pasta.iterdir())
    esperados = sorted([f"V-{DATA}-01-montar-imagem-leitura.sh"] + [f"R-{DATA}-{s}.sh" for s, *_ in TABELA])
    assert nomes == esperados
    quadruplas = []
    for suf, lote, dpi, reiniciar in TABELA:
        arquivo = pasta / f"R-{DATA}-{suf}.sh"
        dados = arquivo.read_bytes()
        texto = dados.decode("utf-8")
        assert dados.startswith(b"#!/bin/bash\n") and b"\r" not in dados
        assert not any(c in texto for c in PROIBIDOS)
        v = _exports(texto)
        quadruplas.append((v["RODADA"].rsplit("-", 1)[1], v["LOTE"], int(v["DPI"]), v["REINICIAR"] == "1"))
        assert v["RODADA"] == f"R-{DATA}-{suf}"
        assert v["MODELO"] == "Qwen/Qwen3.5-4B" and v["PARALELO"] == "16" and v["CONTEXTO"] == "16384"
        assert v["VERSAO_LEITURA"] == "0.1.0" and v["PRECO"] == "0.7068"
        assert v["REINICIAR"] in ("0", "1")
        assert "g2-standard-4 com uma placa L4" in v["FONTE_PRECO"]
        assert f"{dpi} pontos por polegada" in v["OBSERVACAO"]
        for valor in v.values():
            assert not re.search(r'[$`\\"]', valor), valor
            assert valor.isascii(), valor
        linhas = texto.splitlines()
        assert len([l for l in linhas if l.startswith("export ")]) == 3
        assert linhas[-2].startswith(f"mkdir -p /dados && gcloud storage cp {DEPOSITO}/codigo/rodar-rodada-servico.sh "
                                     "/dados/rodar-rodada-servico.sh >/dev/null 2>&1 || {")
        assert linhas[-1] == "bash /dados/rodar-rodada-servico.sh"
        assert ".pdf" not in texto and "entrada/" not in texto
    assert quadruplas == TABELA
    # As de 200 comparam com a de 150 de mesmo lote e passada; as de 150, com as registradas.
    obs = {s: _exports(_texto(pasta / f"R-{DATA}-{s}.sh"))["OBSERVACAO"] for s, *_ in TABELA}
    assert "R-20261121-340" in obs["510"] and "R-20261121-342" in obs["511"] and "R-20261121-341" in obs["511"]
    assert "R-20261121-342" in obs["522"]
    for s in ("610", "621", "632"):
        assert f"R-{DATA}-5{s[1:]}" in obs[s]
    v01 = pasta / f"V-{DATA}-01-montar-imagem-leitura.sh"
    dados = v01.read_bytes()
    assert dados.startswith(b"#!/bin/bash\n") and b"\r" not in dados
    texto = dados.decode("utf-8")
    assert _exports(texto) == {"VERSAO_LEITURA": "0.1.0"}
    assert f"gcloud storage cp {DEPOSITO}/codigo/montar-imagem-leitura.sh /dados/montar-imagem-leitura.sh" in texto
    assert texto.splitlines()[-1] == "bash /dados/montar-imagem-leitura.sh"
    assert "desligar o NAT" in texto
    for arquivo in pasta.iterdir():
        n = subprocess.run([BASH, "-n", _barra(arquivo)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, stdin=subprocess.DEVNULL)
        assert n.returncode == 0 and n.stderr == "", (arquivo.name, n.stderr)


@precisa_bash
def test_gerador_imprime_o_nat_por_ultimo(tmp_path):
    pasta = tmp_path / "tarefas"
    pasta.mkdir()
    r = _gerar(DATA, _barra(pasta))
    assert r.returncode == 0, r.stdout + r.stderr
    linhas = [l.strip() for l in r.stdout.splitlines() if l.strip()]
    # O último comando impresso é o que desliga o NAT da faixa de preparo.
    assert linhas[-1] == "( cd infra/poc-gcp/tofu && ./tofu-poc.sh apply -no-color C:/.sanduleak-poc/estado/desliga-nat.plano )"
    assert linhas[-2] == ("( cd infra/poc-gcp/tofu && ./tofu-poc.sh plan -no-color -var nat_preparo_ligado=false "
                          "-out=C:/.sanduleak-poc/estado/desliga-nat.plano )")
    saida = r.stdout
    assert saida.rindex("nat_preparo_ligado=true") < saida.rindex("nat_preparo_ligado=false")
    assert "google_compute_router_nat.preparo[0]" in saida
    # O passo a passo leva as filas, os 19 arquivos e o envio dos dois roteiros de nuvem.
    for trecho in ("tarefas/leitura-imagem/", "tarefas/leitura-rodadas/", "FILA=leitura-imagem", "FILA=leitura-rodadas",
                   "empacotar-leitura.sh", "montar-imagem-leitura.sh infra/poc-gcp/maquina/rodar-rodada-servico.sh",
                   "codigo/leitura/0.1.0/", "ia.leitura.paridade", "medir_versao_2.py"):
        assert trecho in saida, trecho
    for suf, *_ in TABELA:
        assert f"R-{DATA}-{suf}.sh" in saida
    assert f"V-{DATA}-01-montar-imagem-leitura.sh" in saida
    # A máquina das rodadas liga depois do NAT desligado.
    assert saida.index("nat_preparo_ligado=false") < saida.index("FILA=leitura-rodadas")
    assert not any(c in saida for c in PROIBIDOS)


def _passo_a_passo(tmp_path: Path) -> list[str]:
    pasta = tmp_path / "tarefas"
    pasta.mkdir()
    r = _gerar(DATA, _barra(pasta))
    assert r.returncode == 0, r.stdout + r.stderr
    return [l.strip() for l in r.stdout.splitlines()]


def _indice(linhas: list[str], comeco: str, depois: int = -1) -> int:
    for i, linha in enumerate(linhas):
        if i > depois and linha.startswith(comeco):
            return i
    raise AssertionError(f"linha não achada: {comeco}")


@precisa_bash
def test_gerador_passo_a_passo_da_sessao_do_nat(tmp_path):
    linhas = _passo_a_passo(tmp_path)
    texto = "\n".join(linhas)
    # M3: todo cd fica num subshell, para um ligar que falha não deixar o diretório errado.
    for linha in linhas:
        for m in re.finditer(r"(?<![\w/.-])cd\s", linha):
            assert linha[max(0, m.start() - 2):m.start()] == "( " and linha.endswith(" )"), linha
    assert "cd .." not in texto
    liga = _indice(linhas, "( cd infra/poc-gcp/tofu && ./tofu-poc.sh apply -no-color C:/.sanduleak-poc/estado/liga-nat.plano )")
    # Com o NAT ligado, a lista de máquinas é conferida antes de ligar a máquina de preparo.
    listar = _indice(linhas, "( cd infra/poc-gcp && ./maquina.sh listar )", liga)
    ligar = _indice(linhas, "( cd infra/poc-gcp && FILA=leitura-imagem ./maquina.sh ligar preparo-leitura )")
    assert liga < listar < ligar
    # Os fins da sessão incluem o ligar que não liga e um prazo para o registro que nunca aparece.
    fins = texto[texto.index("FILA=leitura-imagem"):texto.index("nat_preparo_ligado=false")]
    for trecho in ("SEM PLACA", "SEM COTA", "ERRO", "IMAGEM MONTADA", "PARADO", "30 minutos"):
        assert trecho in fins, trecho
    desliga = _indice(linhas, "( cd infra/poc-gcp/tofu && ./tofu-poc.sh apply -no-color "
                              "C:/.sanduleak-poc/estado/desliga-nat.plano )", ligar)
    assert linhas[_indice(linhas, "nat_desligado", desliga)] == "nat_desligado"
    # No passo das rodadas, o ligar só roda se a lista de NAT vier vazia.
    rodadas = _indice(linhas, "nat_desligado && ( cd infra/poc-gcp && FILA=leitura-rodadas ./maquina.sh ligar "
                              "rodadas-leitura )")
    assert desliga < rodadas
    assert "( cd infra/poc-gcp && ./maquina.sh desligar rodadas-leitura )" in linhas[rodadas:]
    definicao = _indice(linhas, "nat_desligado() {")
    assert "compute routers nats list --router=roteador-poc --region=us-central1" in linhas[definicao]
    assert definicao < ligar  # definida antes do primeiro uso


@precisa_bash
def test_gerador_erro_no_ligar_apaga_a_maquina_antes_do_nat(tmp_path):
    # O "ERRO que não é falta de placa" do maquina.sh sai depois do apply: o tofu pode ter criado parte da
    # máquina. Então o passo a passo não diz "não há máquina" para o ERRO e manda o desligar antes do NAT.
    linhas = _passo_a_passo(tmp_path)
    ligar = _indice(linhas, "( cd infra/poc-gcp && FILA=leitura-imagem ./maquina.sh ligar preparo-leitura )")
    sem_maquina = _indice(linhas, 'o ligar termina com "SEM PLACA"', ligar)
    assert '"ERRO"' not in linhas[sem_maquina] and "não há máquina a apagar" in linhas[sem_maquina]
    erro = _indice(linhas, 'o ligar termina com "ERRO"', ligar)
    assert "pode ter criado parte da máquina" in linhas[erro] and "antes de desligar o NAT" in linhas[erro]
    assert "não há máquina" not in linhas[erro]
    assert linhas[erro + 1] == "( cd infra/poc-gcp && ./maquina.sh desligar preparo-leitura )"
    plano_nat = _indice(linhas, "( cd infra/poc-gcp/tofu && ./tofu-poc.sh plan -no-color -var nat_preparo_ligado=false", erro)
    assert erro < plano_nat


@precisa_bash
def test_gerador_confere_cr_antes_de_cada_envio_de_roteiro(tmp_path):
    # M4: core.autocrlf ligado e sem .gitattributes: nenhum roteiro vai ao depósito sem passar pelo sem_cr.
    linhas = _passo_a_passo(tmp_path)
    definicao = _indice(linhas, "sem_cr() {")

    def envia_roteiro(linha: str) -> bool:
        if "storage cp " not in linha:
            return False
        fontes = linha[linha.rindex("storage cp ") + len("storage cp "):].split()[:-1]
        return any(f.strip('"').endswith(".sh") or "RODADAS_SH" in f for f in fontes)

    envios = [i for i, l in enumerate(linhas) if envia_roteiro(l)]
    assert len(envios) == 3  # os dois roteiros de nuvem, a tarefa da imagem e as 18 rodadas
    for i in envios:
        assert i > definicao
        assert linhas[i].startswith("sem_cr ") and " && infra/poc-gcp/gcloud-poc.sh storage cp " in linhas[i], linhas[i]
        conferidos = linhas[i][len("sem_cr "):linhas[i].index(" && ")]
        assert conferidos == linhas[i][linhas[i].index("storage cp ") + len("storage cp "):].rsplit(" ", 1)[0]


@precisa_bash
@pytest.mark.parametrize("arquivos, conclui", [(["lf"], True), (["crlf"], False), (["ausente"], False),
                                               (["lf", "cr_no_fim"], False), (["lf", "lf2"], True)])
def test_sem_cr_impresso_para_se_achar_cr(tmp_path, arquivos, conclui):
    linhas = _passo_a_passo(tmp_path)
    definicao = linhas[_indice(linhas, "sem_cr() {")]
    conteudos = {"lf": b"#!/bin/bash\necho ok\n", "lf2": b"#!/bin/bash\nexit 0\n", "crlf": b"#!/bin/bash\r\necho ok\r\n",
                 "cr_no_fim": b"#!/bin/bash\necho ok\r\n"}
    caminhos = []
    for nome in arquivos:
        caminho = tmp_path / f"{nome}.sh"
        if nome in conteudos:
            caminho.write_bytes(conteudos[nome])
        caminhos.append(f'"{_barra(caminho)}"')
    roteiro = f'{definicao}\nsem_cr {" ".join(caminhos)} && echo ENVIARIA\n'
    r = subprocess.run([BASH, "-c", roteiro], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=60, stdin=subprocess.DEVNULL)
    assert ("ENVIARIA" in r.stdout) == conclui, r.stdout + r.stderr
    if not conclui:
        assert "PARE" in r.stdout


@precisa_bash
@pytest.mark.parametrize("lista, saida_gcloud, conclui", [("", 0, True), ("nat-preparo", 0, False), ("", 1, False)])
def test_nat_desligado_impresso_para_se_houver_nat(tmp_path, lista, saida_gcloud, conclui):
    linhas = _passo_a_passo(tmp_path)
    definicao = linhas[_indice(linhas, "nat_desligado() {")]
    falso = tmp_path / "raiz" / "infra" / "poc-gcp" / "gcloud-poc.sh"
    _escrever(falso, f'#!/bin/bash\n[ -n "{lista}" ] && echo "{lista}"\nexit {saida_gcloud}\n'.encode("utf-8"))
    os.chmod(falso, 0o755)
    r = subprocess.run([BASH, "-c", f"{definicao}\nnat_desligado && echo LIGARIA\n"], cwd=tmp_path / "raiz",
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                       stdin=subprocess.DEVNULL)
    assert ("LIGARIA" in r.stdout) == conclui, r.stdout + r.stderr
    if not conclui:
        assert "PARE" in r.stdout


@precisa_bash
def test_gerador_nao_chama_a_nuvem(tmp_path):
    falsos = tmp_path / "falsos"
    falsos.mkdir()
    marca = tmp_path / "chamou"
    for nome in ("gcloud", "tofu", "docker", "curl"):
        (falsos / nome).write_bytes(f'#!/bin/bash\necho "{nome} $*" >> "{_barra(marca)}"\n'.encode("utf-8"))
    pasta = tmp_path / "tarefas"
    pasta.mkdir()
    envoltorio = tmp_path / "envoltorio.sh"
    envoltorio.write_bytes(f'export PATH="{_posix(falsos)}:$PATH"\nexec bash "{_barra(GERAR)}" "$@"\n'.encode("utf-8"))
    r = subprocess.run([BASH, _barra(envoltorio), DATA, _barra(pasta)], cwd=RAIZ, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not marca.exists()


@precisa_bash
def test_gerador_nao_sobrescreve(tmp_path):
    pasta = tmp_path / "tarefas"
    pasta.mkdir()
    existente = pasta / f"R-{DATA}-521.sh"
    existente.write_bytes(b"#!/bin/bash\necho antiga\n")
    r = _gerar(DATA, _barra(pasta))
    assert r.returncode != 0
    assert "PARADO:" in r.stdout and f"R-{DATA}-521.sh" in r.stdout
    assert "nat_preparo_ligado=false" in r.stdout
    assert [p.name for p in pasta.iterdir()] == [existente.name]
    assert existente.read_bytes() == b"#!/bin/bash\necho antiga\n"


@precisa_bash
@pytest.mark.parametrize("argumentos", [(), ("2026112", "@pasta"), ("20261340", "@pasta"), ("20261131", "@pasta"),
                                        ("abcdefgh", "@pasta"), ("20261124", "@nao-existe"),
                                        ("20261124", "@pasta", "b")])
def test_gerador_recusa_argumentos(tmp_path, argumentos):
    # Toda data vai com uma pasta temporária: nem um gerador estragado escreve no repositório.
    pasta = tmp_path / "pasta"
    pasta.mkdir()
    argumentos = tuple(_barra(tmp_path / a[1:]) if a.startswith("@") else a for a in argumentos)
    antes = sorted(p.name for p in (MAQUINA / "tarefas").iterdir())
    r = _gerar(*argumentos)
    assert r.returncode != 0
    assert "PARADO:" in r.stdout or "uso:" in r.stdout
    assert "nat_preparo_ligado=false" in r.stdout
    assert list(pasta.iterdir()) == []
    assert sorted(p.name for p in (MAQUINA / "tarefas").iterdir()) == antes
    assert not (tmp_path / "nao-existe").exists()


# Ensaio do roteiro da rodada, com programas falsos

FALSO_DOCKER = r'''#!/bin/bash
# docker falso: estado em $FALSO/docker (imagem-<nome>, conteiner-<nome> com o id e o rótulo).
# Só comandos internos do bash: no Windows, cada programa de fora custa caro.
{ printf 'docker'; printf ' %s' "$@"; echo; } >> "$FALSO/chamadas.log"
E="$FALSO/docker"
[ -d "$E" ] || mkdir -p "$E"
chave() { CHAVE="${1//[\/:]/_}"; }
linhas() { L1=""; L2=""; { IFS= read -r L1; IFS= read -r L2; } < "$1"; }
case "$1" in
  images) chave "$3"; f="$E/imagem-$CHAVE"; [ -f "$f" ] && { linhas "$f"; echo "$L1"; }; exit 0 ;;
  load)
    if [ "${2:-}" = "-i" ]; then IFS= read -r conteudo < "$3"; else IFS= read -r conteudo; fi
    nome="${conteudo%% *}"; id="${conteudo##* }"; chave "$nome"
    echo "$id" > "$E/imagem-$CHAVE"
    echo "Loaded image: $nome"; exit 0 ;;
  image)
    # Por nome, por identificador, ou pelo outro identificador que o contêiner mostra (FALSO_ID_DO_CONTEINER),
    # como na loja containerd do Docker 29: o mesmo docker image inspect resolve os dois.
    alvo="$3"
    if [ -n "${FALSO_ID_DO_CONTEINER:-}" ] && [ "$alvo" = "$FALSO_ID_DO_CONTEINER" ]; then alvo="leitura:0.1.0"; fi
    chave "$alvo"; f="$E/imagem-$CHAVE"
    if [ -f "$f" ]; then linhas "$f"; echo "$L1"; exit 0; fi
    for f in "$E"/imagem-*; do
      [ -f "$f" ] || continue
      linhas "$f"; [ "$L1" = "$alvo" ] && { echo "$L1"; exit 0; }
    done
    exit 1 ;;
  exec)
    # docker exec vllm find /dev/shm /run ...: o que o vLLM enxerga, pelo nome ou pelo inode.
    [ -n "${FALSO_VLLM_EXEC_FALHA:-}" ] && { echo "OCI runtime exec failed" >&2; exit 126; }
    case "${FALSO_VLLM_VE:-}" in
      nome) echo "2049 77 /dev/shm/leitura-codigo/codigo-de-acesso" ;;
      inode)
        di="$(/usr/bin/stat -c '%d %i' "$FALSO/run/leitura-codigo/codigo-de-acesso")"
        echo "$di /run/segredos/outro-nome" ;;
      inode_de_outro_disco)
        di="$(/usr/bin/stat -c '%d %i' "$FALSO/run/leitura-codigo/codigo-de-acesso")"
        echo "99999 ${di##* } /run/udev/qualquer" ;;
    esac
    exit 0 ;;
  rm) for n in "$@"; do [ -f "$E/conteiner-$n" ] && rm -f "$E/conteiner-$n"; done; exit 0 ;;
  ps)
    n=""
    for a in "$@"; do case "$a" in name=*) n="${a#name=^}"; n="${n%\$}" ;; esac; done
    [ "$n" = vllm ] && [ -n "${FALSO_VLLM_MORRE:-}" ] && exit 0
    [ "$n" = leitura ] && [ -n "${FALSO_LEITURA_CAI:-}" ] && exit 0
    [ -f "$E/conteiner-$n" ] && echo "c0ffee"; exit 0 ;;
  inspect)
    f="$E/conteiner-$2"; [ -f "$f" ] || exit 1
    linhas "$f"
    case "$4" in *Image*) echo "$L1" ;; *assinatura*) echo "$L2" ;; *) echo ;; esac; exit 0 ;;
  logs)
    n="${!#}"
    case "$n" in
      leitura)
        echo '{"evento": "ler_pagina", "status": 200, "bytes": 6526432, "itens": 12, "motivos": []}'
        if [ -n "${FALSO_LOG_VAZA:-}" ]; then
          IFS= read -r vazado < "$FALSO/run/leitura-codigo/codigo-de-acesso"; echo "erro: $vazado"
          printf '%s' "$vazado" > "$FALSO/codigo-vazado"
        fi ;;
      vllm) echo "Prefix cache hit rate: 10.0%" ;;
    esac
    exit 0 ;;
  run)
    nome=""; rotulo=""; anterior=""
    for a in "$@"; do
      case "$anterior" in --name) nome="$a" ;; --label) rotulo="${a#poc.assinatura=}" ;; esac
      anterior="$a"
    done
    if [ "$nome" = vllm ]; then
      id="sha256:vllm"
    else
      ultimo="${!#}"; chave "$ultimo"; f="$E/imagem-$CHAVE"
      [ -f "$f" ] || { echo "sem a imagem $ultimo" >&2; exit 125; }
      linhas "$f"; id="${FALSO_ID_DO_CONTEINER:-$L1}"
    fi
    printf '%s\n%s\n' "$id" "$rotulo" > "$E/conteiner-$nome"
    echo "c0ffee"; exit 0 ;;
esac
exit 0
'''

FALSO_GCLOUD = r'''#!/bin/bash
# gcloud falso: o depósito é a pasta $FALSO/deposito.
{ printf 'gcloud'; printf ' %s' "$@"; echo; } >> "$FALSO/chamadas.log"
local_de() { case "$1" in gs://sanduleak-exemplo-poc/*) LOCAL="$FALSO/deposito/${1#gs://sanduleak-exemplo-poc/}" ;; gs://*) LOCAL="$FALSO/outro-deposito" ;; *) LOCAL="$1" ;; esac; }
[ "$1" = storage ] || exit 1
acao="$2"; shift 2
case "$acao" in
  ls)
    alvo="$1"; local_de "$alvo"; caminho="${LOCAL%/}"
    if [ -d "$caminho" ]; then
      for f in "$caminho"/*; do
        [ -e "$f" ] || continue
        if [ -d "$f" ]; then echo "${alvo%/}/${f##*/}/"; else echo "${alvo%/}/${f##*/}"; fi
      done
      exit 0
    fi
    [ -f "$caminho" ] && { echo "$alvo"; exit 0; }
    echo "ERROR: (gcloud.storage.ls) One or more URLs matched no objects." >&2; exit 1 ;;
  cat) local_de "$1"; cat "$LOCAL" ;;
  cp)
    nao=0; args=()
    for a in "$@"; do case "$a" in --no-clobber|-n) nao=1 ;; *) args+=("$a") ;; esac; done
    n=${#args[@]}; destino="${args[$((n-1))]}"; local_de "$destino"; d="$LOCAL"
    for fonte in "${args[@]:0:$((n-1))}"; do
      if [ "$fonte" = "-" ]; then [ -d "${d%/*}" ] || mkdir -p "${d%/*}"; cat > "$d"; continue; fi
      local_de "$fonte"; dir="${LOCAL%/*}"; padrao="${LOCAL##*/}"
      achou=0
      for f in "$dir"/$padrao; do
        [ -f "$f" ] || continue
        achou=1
        case "$destino" in
          */) [ -d "$d" ] || mkdir -p "$d"; alvo="$d${f##*/}" ;;
          *) if [ -d "$d" ]; then alvo="$d/${f##*/}"; else [ -d "${d%/*}" ] || mkdir -p "${d%/*}"; alvo="$d"; fi ;;
        esac
        if [ "$nao" = 1 ] && [ -e "$alvo" ]; then continue; fi
        cp "$f" "$alvo" || exit 1
      done
      [ "$achou" = 1 ] || { echo "ERROR: no matches for $fonte" >&2; exit 1; }
    done
    exit 0 ;;
esac
exit 1
'''

FALSO_CURL = r'''#!/bin/bash
{ printf 'curl'; printf ' %s' "$@"; echo; } >> "$FALSO/chamadas.log"
url=""; w=0
for a in "$@"; do case "$a" in http://*|https://*) url="$a" ;; -w) w=1 ;; esac; done
responder() { [ "$w" = 1 ] && printf '%s' "$1"; return 0; }
case "$url" in
  https://*)
    if [ "${FALSO_INTERNET:-0}" = 1 ]; then responder 200; exit 0; fi
    responder 000; exit 28 ;;
  http://127.0.0.1:8000/*)
    [ -f "$FALSO/docker/conteiner-vllm" ] && [ -z "${FALSO_VLLM_MORRE:-}" ] && exit 0
    exit 7 ;;
  */saude)
    if [ -f "$FALSO/docker/conteiner-leitura" ] && [ "${FALSO_SAUDE:-200}" = 200 ]; then responder 200; exit 0; fi
    responder 503; exit 0 ;;
esac
exit 7
'''

FALSO_SS = r'''#!/bin/bash
{ printf 'ss'; printf ' %s' "$@"; echo; } >> "$FALSO/chamadas.log"
case "$*" in
  *":8000"*)
    if [ -n "${FALSO_SS_8000:-}" ]; then printf '%s\n' "$FALSO_SS_8000"
    elif [ -f "$FALSO/docker/conteiner-vllm" ]; then echo "LISTEN 0      4096       127.0.0.1:8000      0.0.0.0:*"; fi ;;
  *":8100"*)
    if [ -n "${FALSO_SS_8100:-}" ]; then printf '%s\n' "$FALSO_SS_8100"
    elif [ -f "$FALSO/docker/conteiner-leitura" ]; then echo "LISTEN 0      5      10.10.1.5:8100      0.0.0.0:*"; fi ;;
esac
exit 0
'''

FALSO_STAT = r'''#!/bin/bash
{ printf 'stat'; printf ' %s' "$@"; echo; } >> "$FALSO/chamadas.log"
if [ "${1:-}" = "-f" ]; then echo "${FALSO_SHM_TIPO:-tmpfs}"; exit 0; fi
exec /usr/bin/stat "$@"
'''

FALSO_PYTHON3 = r'''#!/bin/bash
{ printf 'python3'; printf ' %s' "$@"; echo; } >> "$FALSO/chamadas.log"
for a in "$@"; do
  case "$a" in *ler_pelo_servico.py) exec "$FALSO_PYTHON" "$FALSO/cliente_falso.py" "$@" ;; esac
done
exec "$FALSO_PYTHON" "$@"
'''

FALSOS_SIMPLES = {
    "hostname": '#!/bin/bash\n{ printf \'hostname\'; printf \' %s\' "$@"; echo; } >> "$FALSO/chamadas.log"\n'
                'if [ "${1:-}" = "-I" ]; then echo "${FALSO_IP:-10.10.1.5} 172.17.0.1 "; else echo maquina-falsa; fi\n',
    "chown": '#!/bin/bash\n{ printf \'chown\'; printf \' %s\' "$@"; echo; } >> "$FALSO/chamadas.log"\nexit 0\n',
    "sleep": "#!/bin/bash\nexit 0\n",
}

CLIENTE_FALSO = r'''"""Cliente falso do ensaio: confere o que recebe e grava um registro mínimo."""
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
args = sys.argv[1:]
opcoes = {}
i = 0
while i < len(args):
    if args[i].startswith("--") and i + 1 < len(args):
        opcoes[args[i]] = args[i + 1]
        i += 2
    else:
        i += 1
(AQUI / "cliente-argv.json").write_text(json.dumps(args, ensure_ascii=False), encoding="utf-8")
codigo = Path(opcoes["--codigo-arquivo"]).read_bytes().decode("ascii")
(AQUI / "codigo-visto").write_text(codigo, encoding="ascii")
quadros = Path(opcoes["--quadros"])
(AQUI / "quadros-vistos.json").write_text(json.dumps(sorted(p.name for p in quadros.iterdir())), encoding="utf-8")
registro = {"rodada": opcoes["--rodada"], "resumo": {"paginas": 1, "erros": 0},
            "entradas": {"servico": {"imagem_do_conteiner": opcoes["--imagem-servico"]}}}
if (AQUI / "cliente-vaza").exists():
    registro["vazou"] = codigo
with open(opcoes["--saida"], "x", encoding="utf-8") as f:
    json.dump(registro, f)
if (AQUI / "cliente-imprime").exists():
    print("depuracao: " + codigo, file=sys.stderr)
if (AQUI / "cliente-falha").exists():
    # Falha depois de gravar: o roteiro tem de parar pelo código de saída, não pela falta do registro.
    print("ler_pelo_servico: falha de ensaio", file=sys.stderr)
    sys.exit(1)
print(json.dumps(registro["resumo"]))
'''

IMAGEM_ID = "sha256:" + "ab" * 32
FALSOS = ("docker", "gcloud", "curl", "ss", "stat", "hostname", "chown", "sleep", "python3")


def _tar(arquivos: dict[str, bytes]) -> bytes:
    saida = io.BytesIO()
    with tarfile.open(fileobj=saida, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for nome, dados in arquivos.items():
            info = tarfile.TarInfo(nome)
            info.size = len(dados)
            info.mtime = 0
            tar.addfile(info, io.BytesIO(dados))
    return saida.getvalue()


def _escrever(caminho: Path, dados: bytes) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(dados)


ASSINATURA_VLLM = "vllm|vllm/vllm-openai:latest|Qwen/Qwen3.5-4B|16384|0.90"


def _montar_ensaio(tmp_path: Path, *, rodada: str = f"R-{DATA}-510", lote: str = "L-20261121-04",
                   dpi: str = "150", extra_env: dict | None = None, preparar=None, vllm_de_pe: bool = False):
    """Monta o ensaio. vllm_de_pe: o vLLM já está no ar com a assinatura da rodada (como depois de
    uma rodada anterior), e a rodada vem com REINICIAR=0; assim o ensaio não paga a subida."""
    base = tmp_path / "e"
    bin_ = base / "bin"
    for nome, conteudo in [("docker", FALSO_DOCKER), ("gcloud", FALSO_GCLOUD), ("curl", FALSO_CURL),
                           ("ss", FALSO_SS), ("stat", FALSO_STAT), ("python3", FALSO_PYTHON3),
                           *FALSOS_SIMPLES.items()]:
        _escrever(bin_ / nome, conteudo.encode("utf-8"))
        os.chmod(bin_ / nome, 0o755)
    _escrever(base / "cliente_falso.py", CLIENTE_FALSO.encode("utf-8"))
    (base / "run").mkdir()
    _escrever(base / "opt" / "poc" / "saidas" / "R-anterior.log", b"inicio\n")

    dep = base / "deposito"
    codigo_tar = _tar({"ia/__init__.py": b"", "poc/testes/maquina/ler_pelo_servico.py": b"# cliente (falso)\n"})
    _escrever(dep / "codigo/leitura/0.1.0/codigo.tar", codigo_tar)
    _escrever(dep / "codigo/leitura/0.1.0/codigo.tar.sha256", f"{_sha(codigo_tar)}  codigo.tar\n".encode("ascii"))
    leitor = LER_LAUDOS.read_bytes().replace(b"\r\n", b"\n")
    if _sha(leitor) != SHA_LEITOR:
        pytest.skip("a cópia local do ler_laudos.py não é a do depósito")
    _escrever(dep / "codigo/ler_laudos_v3.py", leitor)
    _escrever(dep / "artefatos/conteineres/vllm-openai.tar", b"vllm/vllm-openai:latest sha256:vllm")
    _escrever(dep / "artefatos/pesos/hf-hub.tar",
              _tar({"hub/models--Qwen--Qwen3.5-4B/snapshots/s1/config.json": b'{"architectures": ["X"]}'}))
    imagem_tar = f"leitura:0.1.0 {IMAGEM_ID}".encode("ascii")
    _escrever(dep / "artefatos/conteineres/leitura-0.1.0.tar", imagem_tar)
    registro = {"imagem": "leitura:0.1.0", "imagem_id": IMAGEM_ID, "codigo_sha256": _sha(codigo_tar),
                "tar_sha256": _sha(imagem_tar), "tar_bytes": len(imagem_tar)}
    _escrever(dep / "artefatos/conteineres/leitura-0.1.0.json", json.dumps(registro).encode("utf-8"))
    for l in ("L-20261121-04", "L-20261121-05"):
        for d in ("150", "200"):
            pasta = dep / "quadros" / l / d
            _escrever(pasta / "manifesto.json", json.dumps({"formato": "SDLKPX01", "dpi": int(d), "lote": l}).encode())
            _escrever(pasta / "doc-01.quadros", b"SDLKPX01" + bytes(24))
            _escrever(pasta / "notas.txt", b"o que mais estiver na pasta do deposito nao vai para a maquina\n")
    _escrever(dep / "rodadas/R-20261121-340/rodada.json", b"{}")
    if vllm_de_pe:
        _escrever(base / "docker" / "conteiner-vllm", f"sha256:vllm\n{ASSINATURA_VLLM}\n".encode("ascii"))
    if preparar is not None:
        preparar(base)

    texto = _texto(RODAR)
    for antigo in (LINHA_PATH, "/run/leitura-codigo", "/opt/poc", "/dados"):
        assert antigo in texto, antigo
    trava = ('for p in ' + " ".join(FALSOS) + '; do [ "$(command -v "$p")" = "' + _posix(bin_) +
             '/$p" ] || { echo "ENSAIO: falso ausente: $p"; exit 99; }; done')
    texto = texto.replace(LINHA_PATH, f'export PATH="{_posix(bin_)}:/usr/bin:/bin"\n{trava}')
    texto = texto.replace("/run/leitura-codigo", _barra(base / "run" / "leitura-codigo"))
    texto = texto.replace("/opt/poc", _barra(base / "opt" / "poc"))
    texto = texto.replace("/dados", _barra(base / "dados"))
    copia = base / "rodar-rodada-servico.sh"
    _escrever(copia, texto.encode("utf-8"))

    env = dict(os.environ)
    env.update({
        "FALSO": _barra(base), "FALSO_PYTHON": _barra(sys.executable),
        "RODADA": rodada, "LOTE": lote, "DPI": dpi, "MODELO": "Qwen/Qwen3.5-4B", "PARALELO": "16",
        "CONTEXTO": "16384", "REINICIAR": "1", "VERSAO_LEITURA": "0.1.0", "PRECO": "0.7068",
        "FONTE_PRECO": "fonte do ensaio", "OBSERVACAO": "ensaio sem nuvem",
    })
    if vllm_de_pe:
        env["REINICIAR"] = "0"
    env.update(extra_env or {})
    return base, copia, env


def _rodar_ensaio(copia: Path, env: dict):
    return subprocess.run([BASH, _barra(copia)], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=300, stdin=subprocess.DEVNULL, env=env)


def _chamadas(base: Path) -> list[str]:
    arquivo = base / "chamadas.log"
    return arquivo.read_text(encoding="utf-8").splitlines() if arquivo.exists() else []


def _sem_sobras(base: Path):
    """Depois de qualquer fim: nem o arquivo do código nem o contêiner do serviço ficam."""
    assert not (base / "run" / "leitura-codigo").exists()
    assert not (base / "docker" / "conteiner-leitura").exists()


@precisa_bash
def test_ensaio_caminho_feliz(tmp_path):
    base, copia, env = _montar_ensaio(tmp_path)
    r = _rodar_ensaio(copia, env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ENSAIO" not in r.stdout
    assert r.stdout.rstrip().splitlines()[-1] == f"RODADA FEITA R-{DATA}-510"
    dep = base / "deposito" / "rodadas" / f"R-{DATA}-510"
    assert sorted(p.name for p in dep.iterdir()) == ["rodada.json", "servico.log"]
    assert json.loads((dep / "rodada.json").read_text(encoding="utf-8"))["entradas"]["servico"] == {
        "imagem_do_conteiner": IMAGEM_ID}
    assert '"evento": "ler_pagina"' in (dep / "servico.log").read_text(encoding="utf-8")
    _sem_sobras(base)
    # O vLLM fica de pé para a próxima rodada, com a assinatura do v3, e a imagem fica no disco:
    # é exatamente o estado de que parte test_ensaio_segunda_rodada_reaproveita_o_vllm_e_a_imagem.
    assert (base / "docker" / "conteiner-vllm").read_text(encoding="ascii").splitlines() == [
        "sha256:vllm", ASSINATURA_VLLM]
    assert (base / "docker" / "imagem-leitura_0.1.0").read_text(encoding="ascii").strip() == IMAGEM_ID

    # O código de acesso nasceu na máquina, com a forma do serviço, e não saiu dela.
    codigo = (base / "codigo-visto").read_text(encoding="ascii")
    assert re.fullmatch(r"[A-Za-z0-9_-]{64}", codigo)
    chamadas = _chamadas(base)
    assert chamadas
    for onde in [r.stdout, r.stderr, "\n".join(chamadas), (dep / "rodada.json").read_text(encoding="utf-8"),
                 (dep / "servico.log").read_text(encoding="utf-8")]:
        assert codigo not in onde

    shm = _barra(base / "run" / "leitura-codigo" / "codigo-de-acesso")
    leitura_run = [c for c in chamadas if c.startswith("docker run -d --name leitura")]
    assert leitura_run == [
        "docker run -d --name leitura --network host --read-only --cap-drop ALL --security-opt no-new-privileges "
        f"--user 65534:65534 --memory 8g --pids-limit 256 -v {shm}:/run/segredos/codigo:ro "
        f"-e LEITURA_ENDERECO={IP} -e LEITURA_PORTA=8100 -e LEITURA_CODIGO_ARQUIVO=/run/segredos/codigo "
        "-e LEITURA_TETO_MODELO=16 leitura:0.1.0"]
    vllm_run = [c for c in chamadas if c.startswith("docker run -d --gpus all")]
    assert len(vllm_run) == 1
    assert "-p 127.0.0.1:8000:8000" in vllm_run[0] and "HF_HUB_OFFLINE=1" in vllm_run[0]
    assert "--ipc=host" in vllm_run[0]  # a linha do v3, sem mudança
    assert f"chown 65534:65534 {shm}" in chamadas
    # De dentro do vLLM: /dev/shm e /run, pelo nome e pelo inode do arquivo; o código não entra lá.
    exec_ = [c for c in chamadas if c.startswith("docker exec")]
    assert len(exec_) == 1 and exec_[0].startswith("docker exec vllm find /dev/shm /run ( -name leitura-codigo* "
                                                    "-o -name codigo-de-acesso* -o -inum ")
    assert (base / "codigo-visto").read_text(encoding="ascii") not in exec_[0]
    # A saída do cliente só aparece depois de conferida.
    assert '{"paginas": 1, "erros": 0}' in r.stdout

    def pos(comeco: str) -> int:
        for i, c in enumerate(chamadas):
            if c.startswith(comeco):
                return i
        raise AssertionError(comeco)

    ordem = [pos("curl -s -o /dev/null -w %{http_code}"), pos("gcloud storage cp"),
             pos("docker run -d --gpus all"), pos("ss -ltnH sport = :8000"),
             pos("docker load -i"), pos("python3 -c import secrets"), pos(f"chown 65534:65534 {shm}"),
             pos("docker exec vllm find /dev/shm /run"),
             pos("docker run -d --name leitura"), pos("ss -ltnH sport = :8100"), pos("python3 -I -B"),
             pos("docker logs leitura"),
             pos(f"gcloud storage cp --no-clobber {_barra(base / 'dados')}/saida/R-{DATA}-510.json")]
    assert ordem == sorted(ordem)

    # Do depósito, só o código, o leitor, a imagem, os pesos e os quadros da rodada; nenhum PDF.
    for c in chamadas:
        if c.startswith("gcloud"):
            assert ".pdf" not in c.lower() and "entrada" not in c, c
            assert "outro-deposito" not in c
    lidos = " ".join(c for c in chamadas if c.startswith("gcloud storage cp") and "--no-clobber" not in c)
    assert f"{DEPOSITO}/quadros/L-20261121-04/150/" in lidos and "L-20261121-05" not in lidos and "/200/" not in lidos
    assert json.loads((base / "quadros-vistos.json").read_text(encoding="utf-8")) == ["doc-01.quadros",
                                                                                       "manifesto.json"]
    argv = json.loads((base / "cliente-argv.json").read_text(encoding="utf-8"))
    opcoes = dict(zip(argv[3::2], argv[4::2]))
    assert argv[:2] == ["-I", "-B"] and argv[2].endswith("/pacote/poc/testes/maquina/ler_pelo_servico.py")
    assert opcoes == {
        "--rodada": f"R-{DATA}-510", "--lote": "L-20261121-04",
        "--quadros": _barra(base / "dados" / "quadros" / "L-20261121-04" / "150"), "--dpi": "150",
        "--servico": f"http://{IP}:8100", "--codigo-arquivo": shm, "--modelo": "Qwen/Qwen3.5-4B",
        "--paralelo": "16", "--preco-hora": "0.7068", "--fonte-preco": "fonte do ensaio",
        "--observacao": "ensaio sem nuvem", "--imagem-servico": IMAGEM_ID,
        "--leitor": _barra(base / "dados" / "codigo" / "ler_laudos_v3.py"),
        "--saida": _barra(base / "dados" / "saida" / f"R-{DATA}-510.json"),
    }
    assert "LEMBRETE" not in r.stdout


@precisa_bash
def test_ensaio_segunda_rodada_reaproveita_o_vllm_e_a_imagem(tmp_path):
    # Parte do estado que a primeira rodada deixa (conferido no caminho feliz): vLLM de pé com a
    # assinatura e a imagem leitura:0.1.0 no disco.
    def imagem_no_disco(base: Path):
        _escrever(base / "docker" / "imagem-leitura_0.1.0", f"{IMAGEM_ID}\n".encode("ascii"))

    base, copia, env = _montar_ensaio(tmp_path, rodada=f"R-{DATA}-511", lote="L-20261121-05",
                                      vllm_de_pe=True, preparar=imagem_no_disco)
    r = _rodar_ensaio(copia, env)
    assert r.returncode == 0, r.stdout + r.stderr
    chamadas = _chamadas(base)
    assert not any(c.startswith("docker run -d --gpus all") for c in chamadas)
    assert not any(c.startswith("docker load") for c in chamadas)
    assert not any("leitura-0.1.0.tar" in c for c in chamadas)
    assert "docker image inspect leitura:0.1.0 --format {{.Id}}" in chamadas  # o identificador é conferido sempre
    assert "servidor reaproveitado" in r.stdout
    assert sum(c.startswith("docker run -d --name leitura") for c in chamadas) == 1
    assert (base / "deposito" / "rodadas" / f"R-{DATA}-511" / "rodada.json").exists()
    _sem_sobras(base)


def _pdf_em_dados(base: Path):
    _escrever(base / "dados" / "algum" / "laudo.pdf", b"%PDF-1.4\n")


def _pdf_maiusculo_em_opt(base: Path):
    _escrever(base / "opt" / "poc" / "LAUDO.PDF", b"%PDF-1.4\n")


def _rodada_existe(base: Path):
    _escrever(base / "deposito" / "rodadas" / f"R-{DATA}-510" / "rodada.json", b'{"antiga": true}')


def _codigo_tar_errado(base: Path):
    _escrever(base / "deposito/codigo/leitura/0.1.0/codigo.tar.sha256", ("0" * 64 + "  codigo.tar\n").encode())


def _leitor_errado(base: Path):
    _escrever(base / "deposito/codigo/ler_laudos_v3.py", b"PEDIDO_V3 = 'outro'\n")


def _sem_quadros(base: Path):
    shutil.rmtree(base / "deposito" / "quadros" / "L-20261121-04" / "150")


def _pdf_nos_quadros(base: Path):
    _escrever(base / "deposito" / "quadros" / "L-20261121-04" / "150" / "doc-01.pdf", b"%PDF-1.4\n")


def _saida_local_existe(base: Path):
    _escrever(base / "dados" / "saida" / f"R-{DATA}-510.json", b"{}")


PARADAS_ANTES_DO_VLLM = {
    "pdf_em_dados": ({}, _pdf_em_dados, "PDF"),
    "pdf_maiusculo": ({}, _pdf_maiusculo_em_opt, "PDF"),
    "internet": ({"FALSO_INTERNET": "1"}, None, "NAT"),
    "dpi_invalido": ({"DPI": "300"}, None, "DPI"),
    "modelo_outro": ({"MODELO": "Qwen/Qwen3.5-9B"}, None, "Qwen/Qwen3.5-4B"),
    "rodada_invalida": ({"RODADA": "R-1/../x"}, None, "RODADA"),
    "rodada_existe": ({}, _rodada_existe, "já existe"),
    "saida_local_existe": ({}, _saida_local_existe, "já existe"),
    "codigo_tar": ({}, _codigo_tar_errado, "codigo.tar"),
    "leitor": ({}, _leitor_errado, "ler_laudos_v3.py"),
    "sem_quadros": ({}, _sem_quadros, "quadros/L-20261121-04/150/"),
    "pdf_nos_quadros": ({}, _pdf_nos_quadros, "PDF"),
}


@precisa_bash
@pytest.mark.parametrize("caso", sorted(PARADAS_ANTES_DO_VLLM))
def test_ensaio_paradas_antes_do_vllm(tmp_path, caso):
    extra, preparar, motivo = PARADAS_ANTES_DO_VLLM[caso]
    base, copia, env = _montar_ensaio(tmp_path, extra_env=extra, preparar=preparar)
    r = _rodar_ensaio(copia, env)
    assert r.returncode == 1, r.stdout + r.stderr
    parado = [l for l in r.stdout.splitlines() if l.startswith("PARADO: ")]
    assert len(parado) == 1 and motivo in parado[0], r.stdout
    assert "LEMBRETE" in r.stdout and "NAT" in r.stdout[r.stdout.index("LEMBRETE"):]
    chamadas = _chamadas(base)
    assert not any(c.startswith("docker run") for c in chamadas)
    assert not any("--no-clobber" in c for c in chamadas)
    assert not any(c.startswith("chown") for c in chamadas)
    if caso in ("pdf_em_dados", "pdf_maiusculo", "internet", "dpi_invalido", "modelo_outro", "rodada_invalida"):
        assert not any(c.startswith("gcloud") for c in chamadas), chamadas
    if caso == "rodada_existe":
        assert (base / "deposito/rodadas" / f"R-{DATA}-510" / "rodada.json").read_bytes() == b'{"antiga": true}'
    _sem_sobras(base)


def _imagem_trocada(base: Path):
    arquivo = base / "deposito/artefatos/conteineres/leitura-0.1.0.json"
    registro = json.loads(arquivo.read_text(encoding="utf-8"))
    registro["imagem_id"] = "sha256:" + "cd" * 32
    arquivo.write_text(json.dumps(registro), encoding="utf-8")


def _imagem_de_outro_codigo(base: Path):
    arquivo = base / "deposito/artefatos/conteineres/leitura-0.1.0.json"
    registro = json.loads(arquivo.read_text(encoding="utf-8"))
    registro["codigo_sha256"] = "1" * 64
    arquivo.write_text(json.dumps(registro), encoding="utf-8")


def _tar_da_imagem_trocado(base: Path):
    _escrever(base / "deposito/artefatos/conteineres/leitura-0.1.0.tar", f"leitura:0.1.0 {IMAGEM_ID} x".encode())


def _cliente_falha(base: Path):
    _escrever(base / "cliente-falha", b"")


def _cliente_vaza(base: Path):
    _escrever(base / "cliente-vaza", b"")


def _cliente_imprime(base: Path):
    _escrever(base / "cliente-imprime", b"")


# (variáveis, preparo, motivo, o serviço chegou a subir?)
PARADAS_DEPOIS_DO_VLLM = {
    "vllm_em_todos_os_enderecos": ({"FALSO_SS_8000": "LISTEN 0 4096 0.0.0.0:8000 0.0.0.0:*"}, None, "8000", False),
    "vllm_tambem_em_ipv6": ({"FALSO_SS_8000": "LISTEN 0 4096 127.0.0.1:8000 0.0.0.0:*\nLISTEN 0 4096 [::]:8000 [::]:*"},
                            None, "8000", False),
    "vllm_sem_escuta": ({"FALSO_SS_8000": " "}, None, "8000", False),
    "imagem_trocada": ({}, _imagem_trocada, "registro", False),
    "imagem_de_outro_codigo": ({}, _imagem_de_outro_codigo, "codigo.tar", False),
    "tar_da_imagem_trocado": ({}, _tar_da_imagem_trocado, "leitura-0.1.0.tar", False),
    "codigo_fora_da_memoria": ({"FALSO_SHM_TIPO": "ext2/ext3"}, None, "memória", False),
    "ip_publico": ({"FALSO_IP": "34.1.2.3"}, None, "34.1.2.3", False),
    "ip_fora_da_rede_do_projeto": ({"FALSO_IP": "192.168.0.5"}, None, "192.168.0.5", False),
    "leitura_em_todos_os_enderecos": ({"FALSO_SS_8100": "LISTEN 0 5 0.0.0.0:8100 0.0.0.0:*"}, None, "8100", True),
    "servico_cai_antes_da_saude": ({"FALSO_SAUDE": "503", "FALSO_LEITURA_CAI": "1"}, None, "/saude", True),
    "cliente_falha": ({}, _cliente_falha, "cliente", True),
    "cliente_vaza_o_codigo": ({}, _cliente_vaza, "código de acesso", True),
    # R32: o vLLM (com --ipc=host) não pode enxergar o arquivo do código, nem pelo nome nem pelo inode.
    "vllm_ve_o_codigo_pelo_nome": ({"FALSO_VLLM_VE": "nome"}, None, "o vLLM enxerga", False),
    "vllm_ve_o_codigo_pelo_inode": ({"FALSO_VLLM_VE": "inode"}, None, "o vLLM enxerga", False),
    "vllm_sem_conferencia_possivel": ({"FALSO_VLLM_EXEC_FALHA": "1"}, None,
                                      "não consegui conferir de dentro do vLLM", False),
    # M1: o que vai ser impresso (e chega ao depósito pelo laço) é conferido antes.
    "cliente_imprime_o_codigo": ({}, _cliente_imprime, "código de acesso", True),
    "cliente_falha_e_log_vaza": ({"FALSO_LOG_VAZA": "1"}, _cliente_falha, "código de acesso", True),
    "servico_cai_e_log_vaza": ({"FALSO_SAUDE": "503", "FALSO_LEITURA_CAI": "1", "FALSO_LOG_VAZA": "1"}, None,
                               "código de acesso", True),
}


@precisa_bash
@pytest.mark.parametrize("caso", sorted(PARADAS_DEPOIS_DO_VLLM))
def test_ensaio_paradas_depois_do_vllm(tmp_path, caso):
    extra, preparar, motivo, subiu = PARADAS_DEPOIS_DO_VLLM[caso]
    base, copia, env = _montar_ensaio(tmp_path, extra_env=extra, preparar=preparar, vllm_de_pe=True)
    r = _rodar_ensaio(copia, env)
    assert r.returncode == 1, r.stdout + r.stderr
    parado = [l for l in r.stdout.splitlines() if l.startswith("PARADO: ")]
    assert len(parado) == 1 and motivo in parado[0], r.stdout
    assert "LEMBRETE" in r.stdout
    assert "servidor reaproveitado" in r.stdout
    chamadas = _chamadas(base)
    assert any(c.startswith("ss -ltnH sport = :8000") for c in chamadas)
    assert any(c.startswith("docker run -d --name leitura") for c in chamadas) == subiu
    assert not any("--no-clobber" in c for c in chamadas)
    assert not (base / "deposito" / "rodadas" / f"R-{DATA}-510").exists()
    if not subiu:
        assert not any(c.startswith("python3 -I -B") for c in chamadas)
    for visto in ("codigo-visto", "codigo-vazado"):
        if (base / visto).exists():
            codigo = (base / visto).read_text(encoding="ascii")
            assert codigo not in r.stdout + r.stderr + "\n".join(chamadas)
    if caso in ("cliente_imprime_o_codigo", "cliente_falha_e_log_vaza", "servico_cai_e_log_vaza"):
        assert (base / "codigo-visto").exists() or (base / "codigo-vazado").exists()
        assert "fim do registro do serviço" not in r.stdout  # nada do log vazado chega a ser impresso
    _sem_sobras(base)


@precisa_bash
def test_ensaio_sem_falso_alarme(tmp_path):
    # M2: com a loja containerd, o contêiner pode mostrar outro identificador da mesma imagem; os dois
    # passam pelo mesmo docker image inspect. R32: um inode de mesmo número em outro disco não é o código.
    alias = "sha256:" + "cf" * 32

    def imagem_no_disco(base: Path):
        _escrever(base / "docker" / "imagem-leitura_0.1.0", f"{IMAGEM_ID}\n".encode("ascii"))

    base, copia, env = _montar_ensaio(tmp_path, vllm_de_pe=True, preparar=imagem_no_disco,
                                      extra_env={"FALSO_ID_DO_CONTEINER": alias,
                                                 "FALSO_VLLM_VE": "inode_de_outro_disco"})
    r = _rodar_ensaio(copia, env)
    assert r.returncode == 0, r.stdout + r.stderr
    chamadas = _chamadas(base)
    assert f"docker image inspect {alias} --format {{{{.Id}}}}" in chamadas
    argv = json.loads((base / "cliente-argv.json").read_text(encoding="utf-8"))
    assert argv[argv.index("--imagem-servico") + 1] == IMAGEM_ID
    assert (base / "deposito" / "rodadas" / f"R-{DATA}-510" / "rodada.json").exists()
    _sem_sobras(base)


@precisa_bash
def test_ensaio_vllm_que_nao_sobe_tambem_lembra_o_nat(tmp_path):
    # O trecho copiado do v3 sai com "exit 1" (sem passar por parar): o lembrete sai do trap.
    base, copia, env = _montar_ensaio(tmp_path, extra_env={"FALSO_VLLM_MORRE": "1"})
    r = _rodar_ensaio(copia, env)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "FALHOU: o vLLM não ficou pronto" in r.stdout
    assert "LEMBRETE" in r.stdout
    assert not any(c.startswith("docker run -d --name leitura") for c in _chamadas(base))
    _sem_sobras(base)
