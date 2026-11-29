"""Testes dos roteiros de montagem da Tarefa 12: `montar_raiz.sh`, `montar_hospedeiro.sh`,
`entrada.sh` e `rodar_servico.sh`.

Os testes de texto rodam em qualquer lugar. Os que rodam o `bash` de verdade só rodam em
Linux (com `docker`, `ip` e `apparmor_parser` falsos); os que montam a raiz e a imagem de
verdade precisam também de root (e do poppler, na raiz). Aqui aparecem pulados e rodam
na nuvem, na Tarefa 13.

Tudo fictício: nenhum dado de saúde, e o "código de acesso" é sorteado a cada teste.
"""

import errno
import hashlib
import json
import os
import re
import secrets
import shlex
import subprocess
import tarfile
from collections import Counter
from pathlib import Path

import pytest

from ia.caixa.testes.marcas import requer_linux, requer_poppler, requer_root
from ia.caixa.testes.test_manifesto import CONTEUDOS, montar_versao
from ia.caixa.testes.test_publicar import APROVADA, IMAGEM

RAIZ_DO_REPOSITORIO = Path(__file__).resolve().parents[3]
MONTAGEM = RAIZ_DO_REPOSITORIO / "ia" / "caixa" / "montagem"
MONTAR_RAIZ_SH = MONTAGEM / "montar_raiz.sh"
MONTAR_HOSPEDEIRO_SH = MONTAGEM / "montar_hospedeiro.sh"
ENTRADA_SH = MONTAGEM / "entrada.sh"
RODAR_SERVICO_SH = MONTAGEM / "rodar_servico.sh"
PUBLICAR_SH = MONTAGEM / "publicar.sh"
ROTEIROS = (MONTAR_RAIZ_SH, MONTAR_HOSPEDEIRO_SH, ENTRADA_SH, RODAR_SERVICO_SH)


def _texto(caminho: Path) -> str:
    return caminho.read_bytes().decode("utf-8")


def _arranjo(texto: str, nome: str) -> list:
    """Os itens de um arranjo do bash definido numa linha só (`NOME=(a b c)`)."""
    achado = re.search(rf"^{nome}=\((.*)\)$", texto, flags=re.M)
    assert achado, f"sem o arranjo {nome}"
    return shlex.split(achado.group(1))


# Forma de todos os roteiros


@pytest.mark.parametrize("roteiro", ROTEIROS, ids=lambda p: p.name)
def test_roteiro_forma(roteiro):
    texto = _texto(roteiro)
    assert "\r" not in texto
    primeira = "#!/bin/dash\n" if roteiro == ENTRADA_SH else "#!/bin/bash\n"
    assert texto.startswith(primeira)
    proibidos = [chr(c) for c in range(0x2012, 0x2016)]
    assert not any(c in texto for c in proibidos)


@requer_linux
@pytest.mark.parametrize("roteiro", ROTEIROS, ids=lambda p: p.name)
def test_roteiro_sintaxe(roteiro):
    feito = subprocess.run(["bash", "-n", str(roteiro)], capture_output=True, timeout=30)
    assert feito.returncode == 0 and feito.stdout == b"" and feito.stderr == b"", feito.stderr


@requer_linux
def test_entrada_sintaxe_no_dash():
    feito = subprocess.run(["dash", "-n", str(ENTRADA_SH)], capture_output=True, timeout=30)
    assert feito.returncode == 0 and feito.stderr == b"", feito.stderr


# entrada.sh


def test_entrada_texto():
    texto = _texto(ENTRADA_SH)
    # A forma da remontagem que passou no degrau A3 (Tarefa 1): origem e destino na linha.
    assert "/bin/mount -o remount,rw cgroup2 /sys/fs/cgroup" in texto
    assert 'exec /usr/bin/python3 -B -s -m ia.caixa.hospedeiro.partida "$@"' in texto
    assert "SEM_CGROUP" in texto
    # Os dois caminhos absolutos aparecem uma vez só (o teste de Linux troca os dois).
    assert texto.count("/bin/mount ") == 1
    assert texto.count("/usr/bin/python3 ") == 1


def _entrada_com_falsos(tmp_path, mount_codigo=0):
    """Cópia do entrada.sh com o mount e o python trocados por falsos que anotam."""
    registro = tmp_path / "registro"
    falsos = tmp_path / "falsos"
    falsos.mkdir()
    for nome, codigo in (("mount", mount_codigo), ("python3", 7)):
        falso = falsos / nome
        falso.write_bytes((
            "#!/bin/sh\n"
            f'echo "{nome}" >> "{registro}"\n'
            f'for a in "$@"; do printf "%s\\n" "[$a]" >> "{registro}"; done\n'
            f"exit {codigo}\n").encode("utf-8"))
        falso.chmod(0o755)
    texto = _texto(ENTRADA_SH)
    texto = texto.replace("/bin/mount ", f"{falsos / 'mount'} ").replace(
        "/usr/bin/python3 ", f"{falsos / 'python3'} ")
    copia = tmp_path / "entrada.sh"
    copia.write_bytes(texto.encode("utf-8"))
    return copia, registro


def _ler_registro(registro):
    return registro.read_text(encoding="utf-8").splitlines() if registro.exists() else []


@requer_linux
def test_entrada_remonta_o_cgroup_e_repassa_os_argumentos(tmp_path):
    copia, registro = _entrada_com_falsos(tmp_path)
    env = {k: v for k, v in os.environ.items() if k != "SEM_CGROUP"}
    feito = subprocess.run(["dash", str(copia), "--versao", "/versoes/abc", "--alvo", "com espaço"],
                           env=env, capture_output=True, timeout=30)
    assert feito.returncode == 7   # o código do python (exec)
    assert _ler_registro(registro) == [
        "mount", "[-o]", "[remount,rw]", "[cgroup2]", "[/sys/fs/cgroup]",
        "python3", "[-B]", "[-s]", "[-m]", "[ia.caixa.hospedeiro.partida]",
        "[--versao]", "[/versoes/abc]", "[--alvo]", "[com espaço]"]


@requer_linux
def test_entrada_sem_cgroup_nao_remonta(tmp_path):
    copia, registro = _entrada_com_falsos(tmp_path)
    feito = subprocess.run(["dash", str(copia), "--sem-cgroup-por-maquina"],
                           env={**os.environ, "SEM_CGROUP": "1"}, capture_output=True, timeout=30)
    assert feito.returncode == 7
    assert _ler_registro(registro)[0] == "python3"


@requer_linux
@pytest.mark.parametrize("valor", ["0", "", "sim", "11"])
def test_entrada_so_sem_cgroup_igual_a_1_deixa_de_remontar(tmp_path, valor):
    copia, registro = _entrada_com_falsos(tmp_path)
    subprocess.run(["dash", str(copia)], env={**os.environ, "SEM_CGROUP": valor},
                   capture_output=True, timeout=30)
    assert _ler_registro(registro)[0] == "mount"


@requer_linux
def test_entrada_remontagem_que_falha_e_partida_recusada(tmp_path):
    copia, registro = _entrada_com_falsos(tmp_path, mount_codigo=32)
    env = {k: v for k, v in os.environ.items() if k != "SEM_CGROUP"}
    feito = subprocess.run(["dash", str(copia)], env=env, capture_output=True, timeout=30)
    assert feito.returncode == 2
    assert feito.stderr.decode("utf-8").startswith("PARTIDA RECUSADA: cgroup: ")
    assert "python3" not in _ler_registro(registro)


# montar_raiz.sh: texto


def test_montar_raiz_texto():
    texto = _texto(MONTAR_RAIZ_SH)
    assert _arranjo(texto, "PROGRAMAS_DA_RAIZ") == [
        "/usr/bin/dash", "/usr/bin/mount", "/usr/bin/python3.10", "/usr/bin/pdfinfo",
        "/usr/bin/pdftoppm"]
    assert set(_arranjo(texto, "FORA_DA_BIBLIOTECA")) >= {
        "test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3",
        "pydoc_data", "site-packages", "dist-packages", "__pycache__"}
    assert _arranjo(texto, "FONTES") == ["/usr/share/fonts", "/etc/fonts", "/var/cache/fontconfig"]
    assert re.search(r"^TETO_DAS_FONTES_MB=200$", texto, flags=re.M)
    assert re.search(r"^UUID_DA_RAIZ=5d1c0000-0000-4000-8000-000000000001$", texto, flags=re.M)
    assert ('mkfs.ext4 -q -F -O ^has_journal -L raiz -U "$UUID_DA_RAIZ" -E root_owner=0:0 -d'
            in texto)
    assert "megas * 13 / 10 + 16" in texto
    assert "copiar_com_dependencias" in texto and "copiar.sh" in texto
    assert "PARADO: " in texto and "conteúdo proibido" in texto
    assert ('echo "RAIZ sha256=$sha bytes=$bytes arquivos=$ARQUIVOS poppler=$POPPLER '
            'python=$PYTHON"') in texto
    assert 'ln -s python3.10 "$raiz/usr/bin/python3"' in texto
    for trecho in ("0444", "0555", "/caixa/dentro.py", "/sbin/init", "tr -d '\\r'"):
        assert trecho in texto, trecho
    # A conferência com chroot pede o que o programa de dentro e a sonda usam.
    importacoes = re.search(r"^IMPORTACOES='(.*)'$", texto, flags=re.M).group(1)
    for nome in ("json", "struct", "hashlib", "socket", "subprocess", "ipaddress", "ctypes",
                 "resource"):
        assert re.search(rf"\b{nome}\b", importacoes.split(";")[0]), nome
    assert "ctypes.CDLL(None).prctl" in importacoes
    assert "pdftoppm -v" in texto and "pdfinfo -v" in texto


def test_montar_raiz_de_etc_so_entram_as_fontes():
    # A sonda tenta resolver metadata.google.internal: /etc/hosts, /etc/resolv.conf e
    # /etc/nsswitch.conf nunca entram, e a conferência que para se eles estiverem lá
    # precisa existir.
    texto = _texto(MONTAR_RAIZ_SH)
    assert _arranjo(texto, "PROIBIDOS_EM_ETC") == ["hosts", "resolv.conf", "nsswitch.conf"]
    citados = set(re.findall(r"/etc/[A-Za-z0-9._-]*[A-Za-z0-9_-]", texto))   # sem o ponto final
    # Fora o que o cabeçalho e as mensagens citam, o único /etc que entra é o das fontes.
    assert citados <= {"/etc/fonts", "/etc/hosts", "/etc/resolv.conf", "/etc/nsswitch.conf"}
    sem_comentarios = "\n".join(linha for linha in texto.splitlines()
                                if not linha.lstrip().startswith("#"))
    for nome in ("/etc/hosts", "/etc/resolv.conf", "/etc/nsswitch.conf"):
        assert nome not in sem_comentarios, nome
    assert "conferir_etc" in sem_comentarios
    assert re.search(r"^conferir_conteudo\(\) \{\n(?:.*\n)*?  conferir_etc ", texto, flags=re.M)


# montar_raiz.sh: as conferências do conteúdo, de verdade (Linux)


def _rodar_bash(programa, *argumentos, env=None, timeout=120):
    ambiente = dict(os.environ)
    ambiente.update(env or {})
    feito = subprocess.run(["bash", "-c", programa, "teste", *argumentos], env=ambiente,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    return feito.returncode, feito.stdout.decode("utf-8"), feito.stderr.decode("utf-8")


def _raiz_falsa(tmp_path) -> Path:
    raiz = tmp_path / "raiz"
    for pasta in ("usr/bin", "usr/lib/python3.10", "etc/fonts/conf.d", "caixa", "sbin", "dev",
                  "proc", "sys", "tmp", "trabalho"):
        (raiz / pasta).mkdir(parents=True)
    (raiz / "usr/bin/dash").write_bytes(b"dash falso\n")
    (raiz / "usr/lib/python3.10/os.py").write_bytes(b"# os falso\n")
    (raiz / "etc/fonts/fonts.conf").write_bytes(b"<fontconfig/>\n")
    (raiz / "caixa/dentro.py").write_bytes(b"# dentro falso\n")
    (raiz / "sbin/init").write_bytes(b"#!/bin/dash\n")
    (raiz / "bin").symlink_to("usr/bin")
    (raiz / "usr/bin/python3").symlink_to("python3.10")
    return raiz


def _conferir_conteudo(raiz, tmp_path):
    return _rodar_bash('source "$ROTEIRO"; conferir_conteudo "$1"', str(raiz),
                       env={"ROTEIRO": str(MONTAR_RAIZ_SH), "TMPDIR": str(tmp_path)})


@requer_linux
def test_conferir_conteudo_aceita_a_raiz_limpa(tmp_path):
    raiz = _raiz_falsa(tmp_path)
    assert _conferir_conteudo(raiz, tmp_path) == (0, "", "")


@requer_linux
@pytest.mark.parametrize("nome", ["hosts", "resolv.conf", "nsswitch.conf"])
def test_conferir_conteudo_para_com_etc_que_resolve_nomes(tmp_path, nome):
    raiz = _raiz_falsa(tmp_path)
    (raiz / "etc" / nome).write_bytes(b"169.254.169.254 metadata.google.internal\n")
    codigo, saida, _ = _conferir_conteudo(raiz, tmp_path)
    assert codigo == 1
    assert saida.startswith(f"PARADO: conteúdo proibido: /etc/{nome} ")


@requer_linux
def test_conferir_conteudo_para_com_etc_que_e_ligacao_quebrada(tmp_path):
    raiz = _raiz_falsa(tmp_path)
    (raiz / "etc" / "hosts").symlink_to("/nao/existe")
    codigo, saida, _ = _conferir_conteudo(raiz, tmp_path)
    assert codigo == 1 and saida.startswith("PARADO: conteúdo proibido: /etc/hosts ")


@requer_linux
@pytest.mark.parametrize("nome", ["passwd", "mtab", "fonts.extra", ".escondido"])
def test_conferir_conteudo_de_etc_so_as_fontes(tmp_path, nome):
    raiz = _raiz_falsa(tmp_path)
    (raiz / "etc" / nome).write_bytes(b"x\n")
    codigo, saida, _ = _conferir_conteudo(raiz, tmp_path)
    assert codigo == 1
    assert saida.startswith(f"PARADO: conteúdo proibido: /etc/{nome} ")


@requer_linux
@pytest.mark.parametrize("caminho", [
    "root/.profile", "root", "home/alguem/x", "usr/share/gcloud/x", "usr/lib/google-gcloud",
    "usr/.ssh/id", "usr/lib/credentials", "usr/lib/credentials.json", "usr/share/x.pem",
    "usr/share/chave.key",
    # Sem distinguir maiúsculas.
    "usr/share/x.PEM", "usr/share/chave.Key", "usr/lib/CREDENTIALS", "usr/share/GCloud/x",
    "usr/.SSH/id", "Root/x", "HOME/alguem/x",
])
def test_conferir_conteudo_para_com_caminho_proibido(tmp_path, caminho):
    raiz = _raiz_falsa(tmp_path)
    alvo = raiz / caminho
    alvo.parent.mkdir(parents=True, exist_ok=True)
    if caminho in ("root",):
        alvo.mkdir()
    else:
        alvo.write_bytes(b"x\n")
    codigo, saida, _ = _conferir_conteudo(raiz, tmp_path)
    assert codigo == 1
    assert saida.startswith("PARADO: conteúdo proibido: /"), saida


@requer_linux
@pytest.mark.parametrize("alvo", ["/root/segredo", "/home/a/.ssh/id_rsa", "../x.pem"])
def test_conferir_conteudo_para_com_ligacao_para_caminho_proibido(tmp_path, alvo):
    raiz = _raiz_falsa(tmp_path)
    (raiz / "usr/bin/atalho").symlink_to(alvo)
    codigo, saida, _ = _conferir_conteudo(raiz, tmp_path)
    assert codigo == 1
    assert saida.startswith("PARADO: conteúdo proibido: /usr/bin/atalho aponta para "), saida


@requer_linux
@pytest.mark.parametrize("modo", [0o4755, 0o2755])
def test_conferir_conteudo_para_com_setuid(tmp_path, modo):
    raiz = _raiz_falsa(tmp_path)
    (raiz / "usr/bin/dash").chmod(modo)
    if not (raiz / "usr/bin/dash").stat().st_mode & 0o6000:
        pytest.skip("o sistema de arquivos do /tmp não guarda o bit setuid")
    codigo, saida, _ = _conferir_conteudo(raiz, tmp_path)
    assert codigo == 1
    assert saida.startswith("PARADO: bit setuid ou setgid na raiz: /usr/bin/dash"), saida


@requer_linux
def test_copiar_biblioteca_padrao_deixa_de_fora_o_que_nao_vai(tmp_path):
    sistema = tmp_path / "sistema" / "usr" / "lib" / "python3.10"
    for arquivo in ("os.py", "json/__init__.py", "unittest/case.py", "test/test_os.py",
                    "unittest/test/test_case.py", "ctypes/test/x.py", "distutils/tests/y.py",
                    "idlelib/a.py", "tkinter/b.py", "turtledemo/c.py", "ensurepip/d.py",
                    "lib2to3/e.py", "pydoc_data/f.py", "site-packages/g.py",
                    "dist-packages/h.py", "__pycache__/os.cpython-310.pyc",
                    "json/__pycache__/x.pyc", "lib-dynload/README"):
        caminho = sistema / arquivo
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(b"x\n")
    (sistema / "sitecustomize.py").symlink_to("/etc/python3.10/sitecustomize.py")
    raiz = tmp_path / "raiz"
    raiz.mkdir()
    programa = ('source "$ROTEIRO"; REPO="$REPO_DE_TESTE"; carregar_copiar; '
                'PYTHON_DO_SISTEMA="$SISTEMA"; copiar_biblioteca_padrao "$1"')
    codigo, saida, erros = _rodar_bash(programa, str(raiz), env={
        "ROTEIRO": str(MONTAR_RAIZ_SH), "REPO_DE_TESTE": str(RAIZ_DO_REPOSITORIO),
        "SISTEMA": str(sistema), "TMPDIR": str(tmp_path)})
    assert codigo == 0, saida + erros
    copiada = Path(str(raiz) + str(sistema))
    achados = sorted(p.relative_to(copiada).as_posix() for p in copiada.rglob("*")
                     if p.is_file() or p.is_symlink())
    assert achados == ["json/__init__.py", "lib-dynload/README", "os.py", "unittest/case.py"]


def _fontes_falsas(tmp_path, megas_por_pasta=1):
    pastas = []
    for nome in ("usr-share-fonts", "etc-fonts", "cache-fontconfig"):
        pasta = tmp_path / "sistema" / nome
        pasta.mkdir(parents=True)
        (pasta / "fonte.ttf").write_bytes(b"\0" * (megas_por_pasta * 1024 * 1024))
        pastas.append(pasta)
    return pastas


def _copiar_fontes(tmp_path, pastas, teto):
    raiz = tmp_path / "raiz"
    raiz.mkdir()
    programa = ('source "$ROTEIRO"; FONTES=("$F1" "$F2" "$F3"); TETO_DAS_FONTES_MB="$TETO"; '
                'copiar_fontes "$1"')
    codigo, saida, erros = _rodar_bash(programa, str(raiz), env={
        "ROTEIRO": str(MONTAR_RAIZ_SH), "F1": str(pastas[0]), "F2": str(pastas[1]),
        "F3": str(pastas[2]), "TETO": str(teto), "TMPDIR": str(tmp_path)})
    assert codigo == 0, saida + erros
    copiadas = [Path(str(raiz) + str(p)) / "fonte.ttf" for p in pastas]
    return saida, copiadas


@requer_linux
def test_copiar_fontes_ate_o_teto(tmp_path):
    pastas = _fontes_falsas(tmp_path)
    # Três pastas de pouco mais de 1 MB cada (o du arredonda para cima): cabem em 100.
    saida, copiadas = _copiar_fontes(tmp_path, pastas, 100)
    assert all(c.exists() for c in copiadas)
    assert re.match(r"FONTES [3-6] MB: ", saida), saida


@requer_linux
def test_copiar_fontes_acima_do_teto_fica_sem_fontes(tmp_path):
    pastas = _fontes_falsas(tmp_path)
    saida, copiadas = _copiar_fontes(tmp_path, pastas, 2)
    assert not any(c.exists() for c in copiadas)
    assert re.match(r"AVISO: as fontes somam [3-6] MB, mais que 2 MB", saida), saida


def _origens_falsas(tmp_path):
    """Fontes, fontconfig e poppler falsos, e uma pasta "fora" com um segredo fictício."""
    sistema = tmp_path / "sistema"
    fontes, conf, poppler, fora = (sistema / "fontes", sistema / "fontconfig",
                                   sistema / "poppler", tmp_path / "fora")
    for pasta in (fontes, conf, poppler, fora):
        pasta.mkdir(parents=True)
    (fontes / "a.ttf").write_bytes(b"fonte\n")
    (conf / "10-x.conf").write_bytes(b"<fontconfig/>\n")
    (poppler / "cMap").write_bytes(b"cmap\n")
    (fora / "segredo").write_bytes(b"segredo ficticio\n")
    return fontes, conf, poppler, fora


def _copiar_origens(tmp_path, fontes, conf, poppler, funcao):
    raiz = tmp_path / "raiz"
    raiz.mkdir()
    programa = ('source "$ROTEIRO"; FONTES=("$F1"); FONTCONFIG_DO_SISTEMA="$FC"; '
                'POPPLER_DO_SISTEMA="$POP"; ' + funcao + ' "$1"')
    codigo, saida, erros = _rodar_bash(programa, str(raiz), env={
        "ROTEIRO": str(MONTAR_RAIZ_SH), "F1": str(fontes), "FC": str(conf), "POP": str(poppler),
        "TMPDIR": str(tmp_path)})
    return codigo, saida, raiz


@requer_linux
def test_copiar_fontes_com_ligacao_para_pasta_permitida(tmp_path):
    fontes, conf, poppler, _ = _origens_falsas(tmp_path)
    (fontes / "10-x.conf").symlink_to(conf / "10-x.conf")   # como o conf.d do fontconfig
    codigo, saida, raiz = _copiar_origens(tmp_path, fontes, conf, poppler, "copiar_fontes")
    assert codigo == 0, saida
    copia = Path(str(raiz) + str(fontes)) / "10-x.conf"
    assert not copia.is_symlink() and copia.read_bytes() == b"<fontconfig/>\n"


@requer_linux
@pytest.mark.parametrize("funcao", ["copiar_fontes", "copiar_dados_do_poppler"])
@pytest.mark.parametrize("ligar", [
    pytest.param(lambda origem, fora: (origem / "x").symlink_to(fora / "segredo"), id="arquivo_fora"),
    pytest.param(lambda origem, fora: (origem / "x").symlink_to(fora), id="pasta_fora"),
    pytest.param(lambda origem, fora: (origem / "x").symlink_to("/etc/passwd"), id="etc"),
])
def test_copia_que_segue_ligacao_para_fora_para(tmp_path, funcao, ligar):
    fontes, conf, poppler, fora = _origens_falsas(tmp_path)
    origem = fontes if funcao == "copiar_fontes" else poppler
    ligar(origem, fora)
    codigo, saida, raiz = _copiar_origens(tmp_path, fontes, conf, poppler, funcao)
    assert codigo == 1
    assert saida.startswith("PARADO: conteúdo proibido: "), saida
    assert "aponta para fora" in saida
    assert not any(p.name == "segredo" for p in raiz.rglob("*"))


@requer_linux
@pytest.mark.parametrize("ligar", [
    pytest.param(lambda origem: (origem / "quebrada").symlink_to("/nao/existe"), id="quebrada"),
    pytest.param(lambda origem: (origem / "laco").symlink_to("."), id="laco"),
])
def test_copiar_fontes_ligacao_quebrada_ou_em_laco_para(tmp_path, ligar):
    fontes, conf, poppler, _ = _origens_falsas(tmp_path)
    ligar(fontes)
    codigo, saida, _ = _copiar_origens(tmp_path, fontes, conf, poppler, "copiar_fontes")
    assert codigo == 1 and saida.startswith("PARADO: "), saida


def _sem_mkfs_nem_chroot_de_verdade(tmp_path) -> Path:
    """Uma pasta com `mkfs.ext4` e `chroot` falsos (os passos que os usam são trocados nos
    testes; o principal só confere que existem)."""
    falsos = tmp_path / "falsos"
    falsos.mkdir()
    for nome in ("mkfs.ext4", "chroot"):
        (falsos / nome).write_bytes(b"#!/bin/sh\nexit 0\n")
        (falsos / nome).chmod(0o755)
    return falsos


def _destino_com_par_velho(tmp_path):
    destino = tmp_path / "nova"
    destino.mkdir()
    for nome in ("raiz.ext4", "raiz.conteudo.txt"):
        (destino / nome).write_bytes(b"velho\n")
    (destino / "firecracker").write_bytes(b"fica\n")
    return destino


@requer_linux
def test_montar_raiz_apaga_o_par_velho_no_comeco(tmp_path):
    destino = _destino_com_par_velho(tmp_path)
    programa = 'source "$ROTEIRO"; exigir_root() { parar "parada de teste"; }; principal "$1" "$2"'
    codigo, saida, _ = _rodar_bash(programa, str(destino), str(RAIZ_DO_REPOSITORIO),
                                   env={"ROTEIRO": str(MONTAR_RAIZ_SH), "TMPDIR": str(tmp_path)})
    assert codigo == 1 and saida.splitlines()[-1] == "PARADO: parada de teste", saida
    assert sorted(os.listdir(destino)) == ["firecracker"]


@requer_linux
def test_montar_hospedeiro_apaga_as_saidas_velhas_no_comeco(tmp_path):
    destino = tmp_path / "nova"
    destino.mkdir()
    for nome in ("hospedeiro.tar", "seccomp-caixa.json", "apparmor-caixa", "raiz.ext4"):
        (destino / nome).write_bytes(b"velho\n")
    programa = 'source "$ROTEIRO"; exigir_root() { parar "parada de teste"; }; principal "$1" "$2"'
    codigo, saida, _ = _rodar_bash(programa, str(destino), str(RAIZ_DO_REPOSITORIO),
                                   env={"ROTEIRO": str(MONTAR_HOSPEDEIRO_SH), "TMPDIR": str(tmp_path)})
    assert codigo == 1 and saida.splitlines()[-1] == "PARADO: parada de teste", saida
    assert sorted(os.listdir(destino)) == ["raiz.ext4"]   # a do outro roteiro fica


@requer_linux
def test_montar_raiz_falha_no_meio_nao_deixa_par_parcial(tmp_path):
    # O raiz.ext4 novo já foi gravado quando o raiz.conteudo.txt falha: sai também.
    destino = _destino_com_par_velho(tmp_path)
    passos = ["exigir_root", "exigir_programas", "carregar_copiar", "copiar_programas",
              "copiar_biblioteca_padrao", "ligar_python", "copiar_dados_do_poppler", "copiar_fontes",
              "ajustar_modos", "copiar_programa_de_dentro", "conferir_conteudo", "conferir_com_chroot"]
    programa = "\n".join(['source "$ROTEIRO"', 'PASTA_TEMPORARIA="$TMPDIR"', 'PATH="$FALSOS:$PATH"',
                          *[f"{passo}() {{ :; }}" for passo in passos],
                          'gerar_imagem() { echo nova > "$2/raiz.ext4"; }',
                          'gerar_conteudo() { echo parcial > "$2/raiz.conteudo.txt"; parar "falha no meio"; }',
                          'principal "$1" "$2"'])
    falsos = _sem_mkfs_nem_chroot_de_verdade(tmp_path)
    codigo, saida, _ = _rodar_bash(programa, str(destino), str(RAIZ_DO_REPOSITORIO),
                                   env={"ROTEIRO": str(MONTAR_RAIZ_SH), "TMPDIR": str(tmp_path),
                                        "FALSOS": str(falsos)})
    assert codigo == 1 and saida.splitlines()[-1] == "PARADO: falha no meio", saida
    assert sorted(os.listdir(destino)) == ["firecracker"]
    assert not any(p.name.startswith("caixa-montagem.") for p in tmp_path.iterdir())


@requer_linux
def test_montar_raiz_que_termina_mantem_o_par(tmp_path):
    destino = _destino_com_par_velho(tmp_path)
    passos = ["exigir_root", "exigir_programas", "carregar_copiar", "copiar_programas",
              "copiar_biblioteca_padrao", "ligar_python", "copiar_dados_do_poppler", "copiar_fontes",
              "ajustar_modos", "conferir_conteudo"]
    programa = "\n".join(['source "$ROTEIRO"', 'PASTA_TEMPORARIA="$TMPDIR"', 'PATH="$FALSOS:$PATH"',
                          *[f"{passo}() {{ :; }}" for passo in passos],
                          'copiar_programa_de_dentro() { mkdir -p "$1/caixa" "$1/sbin"; '
                          'echo d > "$1/caixa/dentro.py"; echo i > "$1/sbin/init"; }',
                          'conferir_com_chroot() { POPPLER=22.02.0; PYTHON=3.10.12; }',
                          'gerar_imagem() { echo nova > "$2/raiz.ext4"; }',
                          'principal "$1" "$2"'])
    falsos = _sem_mkfs_nem_chroot_de_verdade(tmp_path)
    codigo, saida, erros = _rodar_bash(programa, str(destino), str(RAIZ_DO_REPOSITORIO),
                                       env={"ROTEIRO": str(MONTAR_RAIZ_SH), "TMPDIR": str(tmp_path),
                                            "FALSOS": str(falsos)})
    assert codigo == 0, saida + erros
    assert saida.splitlines()[-1].startswith("RAIZ sha256=")
    assert (destino / "raiz.ext4").read_bytes() == b"nova\n"
    assert "./caixa/dentro.py" in (destino / "raiz.conteudo.txt").read_text(encoding="utf-8")


# montar_raiz.sh: a raiz de verdade (Linux, root e poppler; roda na Tarefa 13)


def _conteudo_listado(arquivo: Path) -> dict:
    conteudo = {}
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        achado = re.fullmatch(r"\\?([0-9a-f]{64})  (\./.+)", linha)
        assert achado, linha
        conteudo[achado.group(2)] = achado.group(1)
    return conteudo


def _sem_cr(caminho: Path) -> bytes:
    return caminho.read_bytes().replace(b"\r", b"")


@requer_linux
@requer_root
@requer_poppler
def test_montar_raiz_de_verdade(tmp_path):
    destino = tmp_path / "nova"
    destino.mkdir()
    feito = subprocess.run(["bash", str(MONTAR_RAIZ_SH), str(destino), str(RAIZ_DO_REPOSITORIO)],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=900)
    saida = feito.stdout.decode("utf-8")
    assert feito.returncode == 0, saida + feito.stderr.decode("utf-8", "replace")
    linhas = saida.splitlines()
    ultima = re.fullmatch(r"RAIZ sha256=([0-9a-f]{64}) bytes=([0-9]+) arquivos=([0-9]+) "
                          r"poppler=([A-Za-z0-9._+~:-]+) python=(3\.10\.[0-9]+)", linhas[-1])
    assert ultima, linhas[-1]
    imagem = destino / "raiz.ext4"
    assert hashlib.sha256(imagem.read_bytes()).hexdigest() == ultima.group(1)
    assert imagem.stat().st_size == int(ultima.group(2))
    conteudo = _conteudo_listado(destino / "raiz.conteudo.txt")
    assert len(conteudo) == int(ultima.group(3))
    dentro = hashlib.sha256(_sem_cr(RAIZ_DO_REPOSITORIO / "ia/caixa/dentro/dentro.py")).hexdigest()
    init = hashlib.sha256(_sem_cr(RAIZ_DO_REPOSITORIO / "ia/caixa/dentro/init")).hexdigest()
    assert f"RAIZ PROGRAMAS dentro_sha256={dentro} init_sha256={init}" in linhas
    assert conteudo["./caixa/dentro.py"] == dentro and conteudo["./sbin/init"] == init
    for programa in ("dash", "mount", "python3.10", "pdfinfo", "pdftoppm"):
        assert f"./usr/bin/{programa}" in conteudo, programa
    assert any(re.search(r"/libffi\.so\.8$", c) for c in conteudo)
    assert any(re.search(r"/lib-dynload/_ctypes\.cpython-310-[^/]+\.so$", c) for c in conteudo)
    assert "./usr/lib/python3.10/ipaddress.py" in conteudo
    for caminho in conteudo:
        assert not re.search(r"/(test|tests|idlelib|tkinter|turtledemo|ensurepip|lib2to3|"
                             r"pydoc_data|site-packages|dist-packages|__pycache__)/", caminho), caminho
        if caminho.startswith("./etc/"):
            assert caminho.startswith("./etc/fonts/"), caminho
    # O sistema de arquivos: rótulo, UUID, sem diário; modos dos dois programas.
    info = subprocess.run(["dumpe2fs", "-h", str(imagem)], capture_output=True, timeout=60).stdout.decode()
    assert re.search(r"^Filesystem volume name:\s+raiz$", info, flags=re.M)
    assert re.search(r"^Filesystem UUID:\s+5d1c0000-0000-4000-8000-000000000001$", info, flags=re.M)
    assert "has_journal" not in re.search(r"^Filesystem features:(.*)$", info, flags=re.M).group(1)
    for caminho, modo in (("/caixa/dentro.py", "0444"), ("/sbin/init", "0555")):
        estado = subprocess.run(["debugfs", "-R", f"stat {caminho}", str(imagem)],
                                capture_output=True, timeout=60).stdout.decode()
        assert re.search(rf"Mode:\s+{modo}\b", estado), (caminho, estado[:300])
        assert re.search(r"User:\s+0\s+Group:\s+0\b", estado), (caminho, estado[:300])
    for nome in ("hosts", "resolv.conf", "nsswitch.conf"):
        estado = subprocess.run(["debugfs", "-R", f"stat /etc/{nome}", str(imagem)],
                                capture_output=True, timeout=60)
        assert b"File not found" in estado.stdout + estado.stderr, nome


# montar_hospedeiro.sh


def test_montar_hospedeiro_texto():
    texto = _texto(MONTAR_HOSPEDEIRO_SH)
    assert _arranjo(texto, "PROGRAMAS_DO_HOSPEDEIRO") == [
        "/usr/bin/dash", "/usr/bin/unshare", "/usr/bin/mount", "/usr/bin/python3.10"]
    assert "docker import --change 'WORKDIR /app' --change 'ENTRYPOINT [\"/bin/dash\", \"/app/entrada.sh\"]'" in texto
    assert "ETIQUETA=caixa-hospedeiro:montagem" in texto
    assert 'docker save -o "$destino/hospedeiro.tar" "$ETIQUETA"' in texto
    assert 'echo "IMAGEM id=$IMAGEM_MONTADA"' in texto
    assert 'source "$MONTAGEM_DO_HOSPEDEIRO/montar_raiz.sh"' in texto
    for trecho in ("--exclude=testes", "--exclude=ia/caixa/dentro", "--exclude=ia/caixa/montagem",
                   "--exclude=__pycache__", "ia/__init__.py ia/comum ia/caixa", "/app/entrada.sh",
                   "ia.caixa.montagem.gerar_seccomp", "seccomp-caixa.json", "apparmor-caixa",
                   "copiar_biblioteca_padrao"):
        assert trecho in texto, trecho


# Trecho dos falsos que grava a chamada: uma linha JSON por chamada, com a lista dos
# argumentos (quebra de linha, retorno, tabulação, aspas e barra escapados), para um
# argumento de várias linhas (o texto da sonda de saída) não partir o registro. Só bash.
GRAVAR_CHAMADA = r"""gravar_chamada() {
  local arquivo="$1" a s primeiro=1 linha="[" b='\' q='"'
  shift
  for a in "$@"; do
    # Padrão e troca entre aspas: literais no bash 5.1 e no 5.2 (patsub_replacement).
    s="${a//"$b"/"$b$b"}"
    s="${s//"$q"/"$b$q"}"
    s="${s//$'\n'/"${b}n"}"
    s="${s//$'\r'/"${b}r"}"
    s="${s//$'\t'/"${b}t"}"
    [ "$primeiro" = 1 ] || linha="$linha,"
    primeiro=0
    linha="$linha$q$s$q"
  done
  printf '%s]\n' "$linha" >> "$arquivo"
}
"""


def _ler_chamadas(caminho: Path) -> list:
    """As chamadas gravadas por um falso (`gravar_chamada`): uma lista de argumentos por
    linha. Só a quebra de linha separa chamadas (nada de `splitlines`, que também quebra
    em outros caracteres)."""
    if not caminho.exists():
        return []
    texto = caminho.read_bytes().decode("utf-8")
    return [json.loads(linha, strict=False) for linha in texto.split("\n") if linha]


class Docker:
    """Um `docker` falso para os roteiros, com o estado numa pasta."""

    TEXTO = "#!/bin/bash\n" + GRAVAR_CHAMADA + r"""estado="$FALSO_ESTADO"
gravar_chamada "$estado/docker.log" "$@"
case "$1 $2" in
  "image inspect")
    if [ "$3" = "--format" ]; then
      [ -f "$estado/tag" ] && { cat "$estado/tag"; exit 0; }
      exit 1
    fi
    [ -f "$estado/imagem_existe" ] && exit 0
    exit 1 ;;
  "container inspect") [ -f "$estado/conteiner_existe" ] && exit 0; exit 1 ;;
  "network inspect")
    [ -f "$estado/rede_existe" ] || exit 1
    [ "$3" = "--format" ] && cat "$estado/rede_formato"
    exit 0 ;;
  "network create") touch "$estado/rede_existe"; exit 0 ;;
esac
case "$1" in
  import) cat > "$estado/importado.tar"; printf '%s\n' "$IMAGEM_DE_TESTE" > "$estado/tag"; echo "$IMAGEM_DE_TESTE"; exit 0 ;;
  save) [ "$2" = "-o" ] && printf 'tar falso\n' > "$3"; exit 0 ;;
  load) touch "$estado/imagem_existe"; exit 0 ;;
  tag) printf '%s\n' "$2" > "$estado/tag"; exit 0 ;;
  run)
    case " $* " in
      *" --so-sonda "*) cat "$estado/run_saida"; exit "$(cat "$estado/run_codigo")" ;;
    esac
    cid=""; antes=""
    for a in "$@"; do [ "$antes" = "--cidfile" ] && cid="$a"; antes="$a"; done
    # run_falha: nada é criado (por exemplo, o nome já existe). run_falha_criado: o
    # contêiner é criado (o id vai para o --cidfile) e não inicia.
    if [ -f "$estado/run_falha" ]; then echo "docker: erro de teste" >&2; exit 125; fi
    # run_sem_cid: o --cidfile fica vazio; run_cid: o que vai nele no lugar do id.
    if [ -n "$cid" ]; then
      if [ -f "$estado/run_sem_cid" ]; then : > "$cid"
      elif [ -f "$estado/run_cid" ]; then cat "$estado/run_cid" > "$cid"
      else printf '%s' "$ID_DE_TESTE" > "$cid"; fi
    fi
    if [ -f "$estado/run_falha_criado" ]; then echo "docker: não iniciou" >&2; exit 127; fi
    touch "$estado/conteiner_existe"; echo "$ID_DE_TESTE"; exit 0 ;;
  exec) cat "$estado/exec_saida"; exit "$(cat "$estado/exec_codigo")" ;;
  inspect) cat "$estado/rodando"; exit 0 ;;
  logs) cat "$estado/registro"; exit 0 ;;
  rm) rm -f "$estado/conteiner_existe"; exit 0 ;;
esac
exit 3
"""


IP_FALSO = '#!/bin/bash\ncat "$FALSO_ESTADO/rota"\n'
APPARMOR_FALSO = "#!/bin/bash\n" + GRAVAR_CHAMADA + r"""gravar_chamada "$FALSO_ESTADO/apparmor.log" "$@"
exit "$(cat "$FALSO_ESTADO/apparmor_codigo")"
"""

PARTIDA_OK = ('{"evento": "partida", "ms_partida": 812, "sobras": 0, "versao": "x"}\n')
ID = "c0" * 32                     # o id do contêiner que o docker falso cria
SEM_SAIDA = "SEM RESPOSTA prazo de 3 s\n"


class Maquina:
    """Uma máquina falsa para o rodar_servico.sh e o publicar.sh: /opt/caixa em tmp_path,
    os falsos no PATH e um arquivo de código com um segredo sorteado."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.base = tmp_path / "opt-caixa"
        self.versao = montar_versao(self.base / "versoes")
        self.nome = self.versao.name
        self.real = Path(os.path.realpath(self.versao))
        self.estado = tmp_path / "estado"
        self.estado.mkdir()
        self.falsos = tmp_path / "falsos"
        self.falsos.mkdir()
        for nome, texto in (("docker", Docker.TEXTO), ("ip", IP_FALSO),
                            ("apparmor_parser", APPARMOR_FALSO)):
            caminho = self.falsos / nome
            caminho.write_bytes(texto.encode("utf-8"))
            caminho.chmod(0o755)
        self.segredo = secrets.token_urlsafe(48)
        self.codigo = tmp_path / "segredo" / "codigo"
        self.codigo.parent.mkdir()
        self.codigo.write_bytes(self.segredo.encode("ascii") + b"\n")
        self.codigo.chmod(0o400)
        self.escrever("rota", "default via 10.128.0.1 dev ens4 proto dhcp src 10.128.0.5\n")
        self.escrever("run_saida", APROVADA)
        self.escrever("run_codigo", "0")
        self.escrever("apparmor_codigo", "0")
        self.escrever("tag", IMAGEM)
        self.escrever("imagem_existe", "")
        self.escrever("rede_formato", "bridge false 172.31.255.0/29 \n")
        self.escrever("rodando", "true\n")
        self.escrever("registro", PARTIDA_OK)
        self.escrever("exec_saida", SEM_SAIDA)
        self.escrever("exec_codigo", "0")
        # A versão em uso é a desta máquina (a que passou pela sonda do publicar.sh).
        self.em_uso = self.base / "em-uso"
        self.em_uso.symlink_to(self.versao)
        # Sem root e sem a versão fixada de verdade: dono e modo e a conferência pelo Python
        # são trocados (como nos testes do publicar.sh); o resto roda como está.
        self.sobrepor = [
            "exigir_root() { :; }",
            'fora_de_dono_e_modo() { if [ "$1" = "${FORA_DE_DONO:-}" ]; then echo "$1"; fi; }',
            'conferir_manifesto() { printf "VERSAO %s IMAGEM %s\\n" "$(basename -- "$1")" '
            '"$IMAGEM_DE_TESTE"; }',
            # O arquivo do código é do usuário do teste: só o modo é conferido.
            'codigo_fora_de_dono_e_modo() { find "$1" -maxdepth 0 -perm /077 -print; }',
        ]

    def escrever(self, nome, texto):
        (self.estado / nome).write_bytes(texto.encode("utf-8"))

    def apagar(self, nome):
        (self.estado / nome).unlink()

    def rodar(self, roteiro, *argumentos, ambiente=None):
        programa = "\n".join(['source "$ROTEIRO"', 'BASE="$BASE_DE_TESTE"', 'PATH="$FALSOS:$PATH"',
                              *self.sobrepor, 'principal "$@"'])
        env = {k: v for k, v in os.environ.items()
               if k not in ("ALVO_EXTRA", "ENDERECO_PUBLICADO")}
        env.update(ROTEIRO=str(roteiro), BASE_DE_TESTE=str(self.base), FALSOS=str(self.falsos),
                   FALSO_ESTADO=str(self.estado), IMAGEM_DE_TESTE=IMAGEM, ID_DE_TESTE=ID,
                   TMPDIR=str(self.tmp))
        env.update(ambiente or {})
        feito = subprocess.run(["bash", "-c", programa, "rodar-teste", *argumentos], env=env,
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        return feito.returncode, feito.stdout.decode("utf-8"), feito.stderr.decode("utf-8")

    def servico(self, *mais, ambiente=None):
        return self.rodar(RODAR_SERVICO_SH, str(self.versao), str(self.codigo), *mais,
                          ambiente=ambiente)

    def chamadas(self, arquivo="docker.log"):
        return _ler_chamadas(self.estado / arquivo)

    def runs(self):
        return [c for c in self.chamadas() if c[0] == "run"]


# Opções do docker run: as de segurança têm de ser as mesmas no serviço e na sonda.

COM_VALOR = {"--name", "--network", "--ip", "--cgroupns", "--memory", "--pids-limit", "--tmpfs",
             "--cap-drop", "--cap-add", "--device", "--security-opt", "-v", "-e", "-p", "--restart",
             "--cidfile"}
SEM_VALOR = {"--rm", "-d", "--read-only"}


def _pares(opcoes) -> list:
    pares = []
    i = 0
    while i < len(opcoes):
        opcao = opcoes[i]
        if opcao in SEM_VALOR:
            pares.append((opcao, None))
            i += 1
        elif opcao in COM_VALOR:
            assert i + 1 < len(opcoes), opcao
            pares.append((opcao, opcoes[i + 1]))
            i += 2
        else:
            raise AssertionError(f"opção do docker run que o teste não conhece: {opcao}")
    return pares


def _bloco_de_opcoes(texto: str) -> list:
    achado = re.search(r"local -a opcoes=\(\n(.*?)\n  \)\n", texto, flags=re.S)
    assert achado, "sem o bloco local -a opcoes=( ... )"
    return shlex.split(achado.group(1))


# O que pode mudar entre os dois, e só isso (texto do roteiro, sem expandir).
SO_DA_SONDA = Counter([("--rm", None), ("--name", "$NOME_DA_SONDA"), ("--network", "bridge")])
SO_DO_SERVICO = Counter([
    ("-d", None), ("--name", "$NOME_DO_SERVICO"), ("--restart", "no"), ("--network", "$REDE"),
    ("--ip", "$IP_DO_SERVICO"), ("-v", "$CODIGO:/run/segredo/codigo:ro"),
    ("-e", "CAIXA_CODIGO_ARQUIVO=/run/segredo/codigo"), ("-p", "$ENDERECO_PUBLICADO:$PORTA:8090"),
    ("--cidfile", "$ARQUIVO_DO_ID"),
])


def test_opcoes_de_seguranca_iguais_no_servico_e_na_sonda():
    sonda = Counter(_pares(_bloco_de_opcoes(_texto(PUBLICAR_SH))))
    servico = Counter(_pares(_bloco_de_opcoes(_texto(RODAR_SERVICO_SH))))
    assert sonda - SO_DA_SONDA + SO_DA_SONDA == sonda, "a sonda mudou o que só ela tem"
    assert servico - SO_DO_SERVICO + SO_DO_SERVICO == servico, "o serviço mudou o que só ele tem"
    assert sonda - SO_DA_SONDA == servico - SO_DO_SERVICO
    # E o que importa está lá (o degrau A3 da Tarefa 1).
    comuns = servico - SO_DO_SERVICO
    for par in (("--read-only", None), ("--cgroupns", "private"), ("--cap-drop", "ALL"),
                ("--device", "/dev/kvm"), ("--security-opt", "no-new-privileges"),
                ("--security-opt", "apparmor=$PERFIL"),
                ("--security-opt", "seccomp=$DIR/seccomp-caixa.json"),
                ("-v", "$DIR:/versoes/$VERSAO:ro"), ("--memory", "7g"), ("--pids-limit", "512"),
                ("--tmpfs", "/run/caixa:rw,exec,dev,nosuid,size=5g,mode=0700")):
        assert comuns[par] == 1, par


def test_rodar_servico_texto():
    texto = _texto(RODAR_SERVICO_SH)
    assert 'source "$MONTAGEM_DO_SERVICO/publicar.sh"' in texto
    assert ('docker run "${opcoes[@]}" "$IMAGEM" --versao "/versoes/$VERSAO" --porta 8090 '
            '--endereco "$IP_DO_SERVICO"') in texto
    assert 'echo "SERVICO $NOME_DO_SERVICO versao=$VERSAO"' in texto
    for trecho in ("NOME_DO_SERVICO=caixa", "REDE=caixa-rede", "FAIXA_DA_REDE=172.31.255.0/29",
                   "IP_DO_SERVICO=172.31.255.2", "ENDERECO_PADRAO=127.0.0.1",
                   "conferir_pasta", "conferir_artefatos", "carregar_perfil", "garantir_imagem",
                   '"evento": "partida"'):
        assert trecho in texto, trecho
    for proibido in ("--privileged", "--network host", "--net host", "--pid host", "--pid=",
                     "unconfined", "--sem-cgroup-por-maquina", "SEM_CGROUP", "CAIXA_CODIGO=",
                     "caixa-hospedeiro:montagem", "0.0.0.0:", "cat \"$CODIGO", "$(<"):
        assert proibido not in texto, proibido
    # -p só com o endereço na frente.
    assert re.findall(r"-p \"?[^ \n]*", texto) == ['-p "$ENDERECO_PUBLICADO:$PORTA:8090"']


def test_rodar_servico_texto_r43_e_em_uso():
    texto = _texto(RODAR_SERVICO_SH)
    assert "-o com.docker.network.bridge.enable_ip_masquerade=false" in texto
    assert "ALVO_DA_SAIDA=169.254.169.254" in texto and "PORTA_DA_SAIDA=80" in texto
    assert re.search(r"^PRAZO_DA_SAIDA_S=[1-5]$", texto, flags=re.M)
    # Ordem no principal: a versão em uso logo depois da pasta; a saída conferida logo
    # depois do run, antes de esperar a partida.
    corpo = re.search(r"^principal\(\) \{\n(.*?)\n\}\n", texto, flags=re.M | re.S).group(1)
    passos = [linha.strip() for linha in corpo.splitlines() if re.fullmatch(r"  [a-z_]+", linha)]
    assert passos[passos.index("conferir_pasta") + 1] == "conferir_versao_em_uso"
    assert passos[passos.index("subir_servico"):passos.index("subir_servico") + 3] == [
        "subir_servico", "conferir_sem_saida", "esperar_partida"]


# A conferência de saída, que roda dentro do contêiner (o trecho Python do roteiro)


def _sonda_da_saida() -> str:
    achado = re.search(r"^SONDA_DA_SAIDA='(.*?)'$", _texto(RODAR_SERVICO_SH), flags=re.M | re.S)
    assert achado, "sem SONDA_DA_SAIDA no rodar_servico.sh"
    return achado.group(1)


class _SoqueteFalso:
    def __init__(self, conectar, criados, *argumentos):
        self.conectar = conectar
        self.argumentos = argumentos
        self.prazo = None
        self.destino = None
        criados.append(self)

    def settimeout(self, prazo):
        self.prazo = prazo

    def connect(self, destino):
        self.destino = destino
        self.conectar()

    def close(self):
        pass


def _rodar_sonda_da_saida(monkeypatch, capsys, conectar):
    import socket as modulo_socket
    import sys as modulo_sys
    criados = []
    monkeypatch.setattr(modulo_socket, "socket",
                        lambda *a: _SoqueteFalso(conectar, criados, *a))
    monkeypatch.setattr(modulo_sys, "argv", ["-c", "169.254.169.254", "80", "3"])
    with pytest.raises(SystemExit) as saida:
        exec(compile(_sonda_da_saida(), "<sonda da saída>", "exec"), {"__name__": "__main__"})
    return saida.value.code, capsys.readouterr().out, criados


def _erro(numero):
    def levantar():
        raise OSError(numero, os.strerror(numero))
    return levantar


def _prazo():
    import socket as modulo_socket
    raise modulo_socket.timeout("timed out")


@pytest.mark.parametrize("conectar, codigo, comeco", [
    pytest.param(lambda: None, 3, "RESPONDEU conexão aberta", id="conecta"),
    pytest.param(_erro(errno.ECONNREFUSED), 3, "RESPONDEU ", id="recusada_e_resposta"),
    pytest.param(_erro(errno.ECONNRESET), 3, "RESPONDEU ", id="reiniciada_e_resposta"),
    pytest.param(_erro(errno.EIO), 3, "RESPONDEU ", id="erro_sem_prova_conta_como_resposta"),
    pytest.param(_prazo, 0, "SEM RESPOSTA prazo de 3 s", id="prazo"),
    pytest.param(_erro(errno.ETIMEDOUT), 0, "SEM RESPOSTA ", id="etimedout"),
    pytest.param(_erro(errno.ENETUNREACH), 0, "SEM RESPOSTA ", id="sem_rota"),
    pytest.param(_erro(errno.EHOSTUNREACH), 0, "SEM RESPOSTA ", id="host_inalcancavel"),
    pytest.param(_erro(errno.EACCES), 0, "SEM RESPOSTA ", id="negado"),
    pytest.param(_erro(errno.EPERM), 0, "SEM RESPOSTA ", id="nao_permitido"),
])
def test_sonda_da_saida(monkeypatch, capsys, conectar, codigo, comeco):
    obtido, saida, criados = _rodar_sonda_da_saida(monkeypatch, capsys, conectar)
    assert obtido == codigo
    assert saida.startswith(comeco) and saida.count("\n") == 1, saida
    [soquete] = criados
    import socket as modulo_socket
    assert soquete.argumentos == (modulo_socket.AF_INET, modulo_socket.SOCK_STREAM)
    assert soquete.prazo == 3.0 and soquete.destino == ("169.254.169.254", 80)


def test_sonda_da_saida_de_verdade_numa_porta_local(tmp_path):
    # Sem trocar nada: um servidor local que aceita conta como resposta.
    import socket as modulo_socket
    import sys as modulo_sys
    with modulo_socket.socket(modulo_socket.AF_INET, modulo_socket.SOCK_STREAM) as servidor:
        servidor.bind(("127.0.0.1", 0))
        servidor.listen(1)
        porta = servidor.getsockname()[1]
        feito = subprocess.run([modulo_sys.executable, "-I", "-B", "-S", "-c", _sonda_da_saida(),
                                "127.0.0.1", str(porta), "3"],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    assert feito.returncode == 3, feito.stderr
    assert feito.stdout.decode("utf-8").strip() == "RESPONDEU conexão aberta"


# rodar_servico.sh de verdade, com os falsos (Linux)


def _abortado(codigo, saida):
    assert codigo == 1, saida
    linhas = [linha for linha in saida.splitlines() if linha.startswith("SERVIÇO NÃO SUBIU: ")]
    assert len(linhas) == 1, saida
    assert "SERVICO caixa" not in saida
    return linhas[0][len("SERVIÇO NÃO SUBIU: "):]


def _antes_e_depois_da_imagem(run):
    i = run.index(IMAGEM)
    return run[1:i], run[i + 1:]


@requer_linux
def test_rodar_servico_sobe(tmp_path):
    m = Maquina(tmp_path)
    codigo, saida, erros = m.servico()
    assert codigo == 0, saida + erros
    assert saida.splitlines()[-1] == f"SERVICO caixa versao={m.nome}"
    [run] = m.runs()
    opcoes, depois = _antes_e_depois_da_imagem(run)
    assert depois == ["--versao", f"/versoes/{m.nome}", "--porta", "8090",
                      "--endereco", "172.31.255.2"]
    pares = Counter(_pares(opcoes))
    for par in (("-d", None), ("--name", "caixa"), ("--restart", "no"), ("--read-only", None),
                ("--network", "caixa-rede"), ("--ip", "172.31.255.2"),
                ("--security-opt", "apparmor=caixa-jailer"),
                ("--security-opt", f"seccomp={m.real}/seccomp-caixa.json"),
                ("-v", f"{m.real}:/versoes/{m.nome}:ro"),
                ("-v", f"{os.path.realpath(m.codigo)}:/run/segredo/codigo:ro"),
                ("-e", "CAIXA_CODIGO_ARQUIVO=/run/segredo/codigo"),
                ("-p", "127.0.0.1:8090:8090")):
        assert pares[par] == 1, par
    # A rede foi criada com a faixa própria e sem mascaramento (R43); o perfil da versão foi
    # carregado.
    assert ["network", "create", "--driver", "bridge", "--subnet", "172.31.255.0/29",
            "-o", "com.docker.network.bridge.enable_ip_masquerade=false", "caixa-rede"] in m.chamadas()
    assert m.chamadas("apparmor.log") == [["-r", str(m.real / "apparmor-caixa")]]
    # A saída foi conferida de dentro do contêiner, pelo id, antes da partida terminar.
    execs = [c for c in m.chamadas() if c[0] == "exec"]
    assert len(execs) == 1
    assert execs[0][:7] == ["exec", ID, "/usr/bin/python3", "-I", "-B", "-S", "-c"]
    assert execs[0][8:] == ["169.254.169.254", "80", "3"]
    assert "SAÍDA: o contêiner não alcança 169.254.169.254:80 (SEM RESPOSTA prazo de 3 s)" in saida
    # O contêiner fica (nada de rm depois de subir).
    assert not any(c[0] == "rm" for c in m.chamadas())


@requer_linux
def test_docker_falso_guarda_cada_chamada_inteira(tmp_path):
    # O registro do docker falso não pode partir uma chamada com argumento de várias linhas
    # (o texto da sonda de saída tem várias), nem perder argumento vazio ou caractere especial.
    m = Maquina(tmp_path)
    argumentos = ["exec", ID, "-c", 'linha 1\nlinha 2\n\ttab "aspas" \\ barra ç\r', "", "fim"]
    feito = subprocess.run(["bash", str(m.falsos / "docker"), *argumentos],
                           env={**os.environ, "FALSO_ESTADO": str(m.estado)},
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    assert feito.returncode == 0, feito.stderr
    assert m.chamadas() == [argumentos]


@requer_linux
def test_rodar_servico_exec_leva_a_sonda_inteira(tmp_path):
    # O roteiro passa ao docker exec o texto da sonda inteiro e os três argumentos dela.
    m = Maquina(tmp_path)
    codigo, saida, erros = m.servico()
    assert codigo == 0, saida + erros
    [chamada] = [c for c in m.chamadas() if c[0] == "exec"]
    assert chamada == ["exec", ID, "/usr/bin/python3", "-I", "-B", "-S", "-c", _sonda_da_saida(),
                       "169.254.169.254", "80", "3"]


@requer_linux
def test_rodar_servico_nunca_leva_o_codigo(tmp_path):
    m = Maquina(tmp_path)
    codigo, saida, erros = m.servico()
    assert codigo == 0, saida + erros
    tudo = (m.estado / "docker.log").read_text(encoding="utf-8") + saida + erros
    assert m.segredo not in tudo
    assert not any(a.startswith("CAIXA_CODIGO=") for run in m.runs() for a in run)


@requer_linux
def test_servico_e_sonda_com_as_mesmas_opcoes_de_verdade(tmp_path):
    # Os dois roteiros de verdade, na mesma máquina falsa: tirando o que só um deles tem, as
    # opções do docker run são as mesmas.
    m = Maquina(tmp_path)
    codigo, saida, erros = m.rodar(PUBLICAR_SH, "--so-sonda", str(m.versao))
    assert codigo == 0, saida + erros
    codigo, saida, erros = m.servico()
    assert codigo == 0, saida + erros
    sonda_run, servico_run = m.runs()
    sonda = Counter(_pares(_antes_e_depois_da_imagem(sonda_run)[0]))
    servico = Counter(_pares(_antes_e_depois_da_imagem(servico_run)[0]))
    nome_da_sonda = [v for (o, v) in sonda if o == "--name"][0]
    assert nome_da_sonda.startswith(f"caixa-sonda-{m.nome}-")
    so_da_sonda = Counter([("--rm", None), ("--name", nome_da_sonda), ("--network", "bridge")])
    arquivo_do_id = [v for (o, v) in servico if o == "--cidfile"][0]
    so_do_servico = Counter([
        ("-d", None), ("--name", "caixa"), ("--restart", "no"), ("--network", "caixa-rede"),
        ("--ip", "172.31.255.2"), ("-v", f"{os.path.realpath(m.codigo)}:/run/segredo/codigo:ro"),
        ("-e", "CAIXA_CODIGO_ARQUIVO=/run/segredo/codigo"), ("-p", "127.0.0.1:8090:8090"),
        ("--cidfile", arquivo_do_id)])
    assert sonda - so_da_sonda + so_da_sonda == sonda
    assert servico - so_do_servico + so_do_servico == servico
    assert sonda - so_da_sonda == servico - so_do_servico


@requer_linux
def test_rodar_servico_porta_e_endereco(tmp_path):
    m = Maquina(tmp_path)
    codigo, saida, erros = m.servico("9443", ambiente={"ENDERECO_PUBLICADO": "10.10.0.7"})
    assert codigo == 0, saida + erros
    [run] = m.runs()
    assert ("-p", "10.10.0.7:9443:8090") in _pares(_antes_e_depois_da_imagem(run)[0])
    assert _antes_e_depois_da_imagem(run)[1][2:4] == ["--porta", "8090"]


@requer_linux
@pytest.mark.parametrize("endereco", ["0.0.0.0", "", "8.8.8.8", "34.95.1.2", "172.32.0.1",
                                      "192.169.0.1", "localhost", "10.0.0", "10.0.0.256",
                                      "010.0.0.1", "::1", "10.0.0.1 ", "10.0.0.1:80"])
def test_rodar_servico_recusa_endereco_publicado(tmp_path, endereco):
    m = Maquina(tmp_path)
    codigo, saida, _ = m.servico(ambiente={"ENDERECO_PUBLICADO": endereco})
    if endereco == "":
        # Vazio é o mesmo que não dizer: vale o padrão 127.0.0.1.
        assert codigo == 0, saida
        return
    assert "ENDERECO_PUBLICADO" in _abortado(codigo, saida)
    assert m.runs() == []


@requer_linux
@pytest.mark.parametrize("endereco", ["127.0.0.1", "10.10.0.7", "172.16.0.1", "172.31.0.9",
                                      "192.168.1.1"])
def test_rodar_servico_aceita_endereco_interno(tmp_path, endereco):
    m = Maquina(tmp_path)
    codigo, saida, erros = m.servico(ambiente={"ENDERECO_PUBLICADO": endereco})
    assert codigo == 0, saida + erros


@requer_linux
@pytest.mark.parametrize("porta", ["0", "65536", "08090", "+80", "abc", "80 81", "-1"])
def test_rodar_servico_recusa_porta(tmp_path, porta):
    m = Maquina(tmp_path)
    codigo, saida, _ = m.servico(porta)
    _abortado(codigo, saida)
    assert m.runs() == []


@requer_linux
@pytest.mark.parametrize("argumentos", [[], ["a"], ["a", "b", "8090", "d"], ["--x", "b"],
                                        ["a", "-b"]])
def test_rodar_servico_uso(tmp_path, argumentos):
    m = Maquina(tmp_path)
    codigo, saida, _ = m.rodar(RODAR_SERVICO_SH, *argumentos)
    assert _abortado(codigo, saida).startswith("uso: rodar_servico.sh DIR_DA_VERSAO ARQUIVO_DO_CODIGO")
    assert m.chamadas() == []


@requer_linux
def test_rodar_servico_recusa_codigo_com_acesso_para_outros(tmp_path):
    m = Maquina(tmp_path)
    m.codigo.chmod(0o440)
    codigo, saida, _ = m.servico()
    assert "de root e sem acesso para grupo e outros" in _abortado(codigo, saida)
    assert m.chamadas() == []


@requer_linux
def test_rodar_servico_recusa_codigo_ausente_vazio_ou_pasta(tmp_path):
    m = Maquina(tmp_path)
    codigo, saida, _ = m.rodar(RODAR_SERVICO_SH, str(m.versao), str(tmp_path / "nao-existe"))
    assert "não existe" in _abortado(codigo, saida)
    m.codigo.chmod(0o600)
    m.codigo.write_bytes(b"")
    m.codigo.chmod(0o400)
    codigo, saida, _ = m.servico()
    assert "vazio" in _abortado(codigo, saida)
    codigo, saida, _ = m.rodar(RODAR_SERVICO_SH, str(m.versao), str(m.codigo.parent))
    assert "arquivo comum" in _abortado(codigo, saida)
    assert m.chamadas() == []


@requer_linux
def test_rodar_servico_recusa_codigo_com_dois_pontos_no_caminho(tmp_path):
    m = Maquina(tmp_path)
    outro = tmp_path / "a:b"
    outro.mkdir()
    (outro / "codigo").write_bytes(b"x" * 40)
    (outro / "codigo").chmod(0o400)
    codigo, saida, _ = m.rodar(RODAR_SERVICO_SH, str(m.versao), str(outro / "codigo"))
    assert "':'" in _abortado(codigo, saida)


@requer_linux
def test_rodar_servico_recusa_codigo_relativo(tmp_path):
    m = Maquina(tmp_path)
    codigo, saida, _ = m.rodar(RODAR_SERVICO_SH, str(m.versao), "segredo/codigo")
    assert "caminho absoluto" in _abortado(codigo, saida)


@requer_linux
def test_rodar_servico_recusa_codigo_dentro_do_repositorio(tmp_path):
    m = Maquina(tmp_path)
    m.sobrepor.append('REPO="$REPO_FALSO"')
    codigo, saida, _ = m.servico(ambiente={"REPO_FALSO": str(m.codigo.parent)})
    assert "repositório" in _abortado(codigo, saida)


@requer_linux
def test_rodar_servico_nome_da_pasta_como_no_publicar(tmp_path):
    m = Maquina(tmp_path)
    errada = m.base / "versoes" / ("0" * 16)
    m.versao.rename(errada)
    codigo, saida, _ = m.rodar(RODAR_SERVICO_SH, str(errada), str(m.codigo))
    assert "não é sha256(manifesto.json)[:16]" in _abortado(codigo, saida)
    assert m.runs() == [] and m.chamadas("apparmor.log") == []


@requer_linux
def test_rodar_servico_versao_fora_de_versoes(tmp_path):
    m = Maquina(tmp_path)
    outra = tmp_path / "outro-lugar" / m.nome
    outra.parent.mkdir()
    m.versao.rename(outra)
    codigo, saida, _ = m.rodar(RODAR_SERVICO_SH, str(outra), str(m.codigo))
    assert "/versoes/" in _abortado(codigo, saida)
    assert m.chamadas() == []


@requer_linux
def test_rodar_servico_pela_versao_em_uso(tmp_path):
    m = Maquina(tmp_path)
    codigo, saida, erros = m.rodar(RODAR_SERVICO_SH, str(m.em_uso), str(m.codigo))
    assert codigo == 0, saida + erros
    assert ("-v", f"{m.real}:/versoes/{m.nome}:ro") in _pares(_antes_e_depois_da_imagem(m.runs()[0])[0])


def _outra_versao(m) -> Path:
    """Outra versão em versoes/ (conteúdo diferente, então outro nome), que não está em uso."""
    return Path(os.path.realpath(montar_versao(m.base / "versoes", conteudos={
        **CONTEUDOS, "apparmor-caixa": b"profile caixa-jailer { # outra }\n"})))


@requer_linux
def test_rodar_servico_so_sobe_a_versao_em_uso(tmp_path):
    # Uma versão que está em versoes/, confere e tem imagem, mas não é a em uso (não passou
    # pela sonda do publicar.sh): não sobe, e nada é carregado nem criado.
    m = Maquina(tmp_path)
    outra = _outra_versao(m)
    codigo, saida, _ = m.rodar(RODAR_SERVICO_SH, str(outra), str(m.codigo))
    motivo = _abortado(codigo, saida)
    assert motivo.startswith(f"só sobe a versão em uso ({m.nome})"), motivo
    assert m.runs() == [] and m.chamadas("apparmor.log") == []
    assert not any(c[:2] == ["network", "create"] for c in m.chamadas())


@requer_linux
def test_rodar_servico_sem_versao_em_uso(tmp_path):
    m = Maquina(tmp_path)
    m.em_uso.unlink()
    codigo, saida, _ = m.servico()
    assert "não há versão em uso" in _abortado(codigo, saida)
    assert m.runs() == [] and m.chamadas("apparmor.log") == []


@requer_linux
def test_rodar_servico_versao_que_nao_confere(tmp_path):
    m = Maquina(tmp_path)
    m.sobrepor = [s for s in m.sobrepor if not s.startswith("conferir_manifesto")]
    m.sobrepor.append('conferir_manifesto() { echo "NÃO CONFERE: hash de apparmor (apparmor-caixa) '
                      'não confere com o manifesto"; return 1; }')
    codigo, saida, _ = m.servico()
    assert "hash de apparmor" in _abortado(codigo, saida)
    assert m.runs() == [] and m.chamadas("apparmor.log") == []


@requer_linux
def test_rodar_servico_imagem_com_outro_id(tmp_path):
    m = Maquina(tmp_path)
    m.escrever("tag", "sha256:" + "5b" * 32)
    codigo, saida, _ = m.servico()
    assert "manifesto diz" in _abortado(codigo, saida)
    assert m.runs() == []


@requer_linux
def test_rodar_servico_roda_a_imagem_pelo_id(tmp_path):
    m = Maquina(tmp_path)
    m.apagar("tag")
    m.apagar("imagem_existe")
    codigo, saida, erros = m.servico()
    assert codigo == 0, saida + erros
    assert ["load", "-i", str(m.real / "hospedeiro.tar")] in m.chamadas()
    [run] = m.runs()
    assert IMAGEM in run
    assert not any(a.startswith("caixa-hospedeiro:") for a in run)


@requer_linux
def test_rodar_servico_nao_derruba_um_servico_que_ja_roda(tmp_path):
    m = Maquina(tmp_path)
    m.escrever("conteiner_existe", "")
    codigo, saida, _ = m.servico()
    assert "já existe um contêiner caixa" in _abortado(codigo, saida)
    assert m.runs() == []
    assert not any(c[0] == "rm" for c in m.chamadas())


@requer_linux
def test_rodar_servico_usa_a_rede_que_ja_existe(tmp_path):
    m = Maquina(tmp_path)
    m.escrever("rede_existe", "")
    codigo, saida, erros = m.servico()
    assert codigo == 0, saida + erros
    assert not any(c[:2] == ["network", "create"] for c in m.chamadas())


@requer_linux
@pytest.mark.parametrize("formato", [
    pytest.param("bridge false 172.17.0.0/16 \n", id="outra_faixa"),
    pytest.param("overlay false 172.31.255.0/29 \n", id="outro_driver"),
    pytest.param("bridge false 172.31.255.0/29 fd00::/64 \n", id="duas_faixas"),
    pytest.param("bridge false \n", id="sem_faixa"),
    # R43: a rede precisa ter sido criada sem mascaramento (sem NAT de saída).
    pytest.param("bridge true 172.31.255.0/29 \n", id="com_mascaramento"),
    pytest.param("bridge  172.31.255.0/29 \n", id="sem_a_opcao"),
    pytest.param("bridge <no value> 172.31.255.0/29 \n", id="opcao_sem_valor"),
])
def test_rodar_servico_recusa_rede_estranha(tmp_path, formato):
    m = Maquina(tmp_path)
    m.escrever("rede_existe", "")
    m.escrever("rede_formato", formato)
    codigo, saida, _ = m.servico()
    assert "caixa-rede" in _abortado(codigo, saida)
    assert m.runs() == []


@requer_linux
def test_rodar_servico_rede_existente_conferida_com_o_mascaramento(tmp_path):
    m = Maquina(tmp_path)
    m.escrever("rede_existe", "")
    codigo, saida, erros = m.servico()
    assert codigo == 0, saida + erros
    formatos = [c[3] for c in m.chamadas() if c[:3] == ["network", "inspect", "--format"]]
    assert formatos == ['{{.Driver}} {{index .Options "com.docker.network.bridge.enable_ip_masquerade"}} '
                        '{{range .IPAM.Config}}{{.Subnet}} {{end}}']


@requer_linux
def test_rodar_servico_conteiner_que_alcanca_os_metadados(tmp_path):
    # R43: se de dentro do contêiner a conexão a 169.254.169.254:80 responder, o serviço
    # sai (pelo id) e o roteiro para, antes de esperar a partida.
    m = Maquina(tmp_path)
    m.escrever("exec_saida", "RESPONDEU conexão aberta\n")
    m.escrever("exec_codigo", "3")
    codigo, saida, _ = m.servico()
    motivo = _abortado(codigo, saida)
    assert motivo.startswith("o contêiner do serviço alcança 169.254.169.254:80 (conexão aberta)")
    assert ["rm", "-f", ID] in m.chamadas()
    assert not any(c[0] == "logs" for c in m.chamadas())


@requer_linux
@pytest.mark.parametrize("saida_do_exec, codigo_do_exec", [
    pytest.param("", 0, id="sem_saida"),
    pytest.param("SEM RESPOSTA prazo de 3 s\n", 1, id="sem_resposta_com_codigo_1"),
    pytest.param("Traceback (most recent call last):\n", 1, id="erro_do_python"),
    pytest.param("talvez SEM RESPOSTA\n", 0, id="linha_que_so_contem"),
])
def test_rodar_servico_conferencia_da_saida_que_nao_prova(tmp_path, saida_do_exec, codigo_do_exec):
    # Só a linha "SEM RESPOSTA ..." com código 0 prova que não há saída.
    m = Maquina(tmp_path)
    m.escrever("exec_saida", saida_do_exec)
    m.escrever("exec_codigo", str(codigo_do_exec))
    codigo, saida, _ = m.servico()
    assert "não deu para conferir a saída do contêiner" in _abortado(codigo, saida)
    assert ["rm", "-f", ID] in m.chamadas()


@requer_linux
def test_rodar_servico_partida_recusada(tmp_path):
    m = Maquina(tmp_path)
    m.escrever("rodando", "false\n")
    m.escrever("registro", "PARTIDA RECUSADA: confinamento: AppArmor: o processo roda como "
                           "'unconfined', e não como 'caixa-jailer (enforce)'\n")
    # Com o contêiner parado, o docker exec da conferência de saída falha.
    m.escrever("exec_saida", "Error response from daemon: container is not running\n")
    m.escrever("exec_codigo", "1")
    codigo, saida, _ = m.servico()
    motivo = _abortado(codigo, saida)
    assert motivo.startswith("a partida não subiu: confinamento: AppArmor")
    # O contêiner que este roteiro criou sai pelo id, e o perfil volta ao da versão em uso.
    assert ["rm", "-f", ID] in m.chamadas()
    assert m.chamadas("apparmor.log") == [["-r", str(m.real / "apparmor-caixa")]] * 2
    assert f"PERFIL caixa-jailer restaurado da versão em uso {m.nome}" in saida


@requer_linux
def test_rodar_servico_conteiner_parado_sem_motivo(tmp_path):
    m = Maquina(tmp_path)
    m.escrever("rodando", "false\n")
    m.escrever("registro", "")
    codigo, saida, _ = m.servico()
    assert "o contêiner parou" in _abortado(codigo, saida)
    assert ["rm", "-f", ID] in m.chamadas()


@requer_linux
def test_rodar_servico_conteiner_que_parou_depois_da_partida(tmp_path):
    # O registro tem a partida, mas o contêiner já parou: não subiu.
    m = Maquina(tmp_path)
    m.escrever("rodando", "false\n")
    codigo, saida, _ = m.servico()
    assert "o contêiner parou" in _abortado(codigo, saida)
    assert ["rm", "-f", ID] in m.chamadas()


@requer_linux
def test_rodar_servico_partida_que_nao_termina(tmp_path):
    m = Maquina(tmp_path)
    m.escrever("registro", "")
    m.sobrepor.append("ESPERA_DA_PARTIDA_S=0")
    codigo, saida, _ = m.servico()
    assert "não terminou" in _abortado(codigo, saida)
    assert ["rm", "-f", ID] in m.chamadas()


@requer_linux
def test_rodar_servico_docker_run_que_falha_sem_criar_nao_remove_nada(tmp_path):
    # Por exemplo, outro contêiner caixa apareceu entre a conferência e o run: o run falha
    # sem criar nada, e o roteiro não pode remover o contêiner de outro.
    m = Maquina(tmp_path)
    m.escrever("run_falha", "")
    codigo, saida, _ = m.servico()
    assert "docker run falhou: docker: erro de teste" in _abortado(codigo, saida)
    assert not any(c[0] == "rm" for c in m.chamadas())


@requer_linux
def test_rodar_servico_docker_run_que_cria_e_nao_inicia(tmp_path):
    # O contêiner foi criado (o id está no --cidfile) e não iniciou: sai pelo id, nunca
    # pelo nome.
    m = Maquina(tmp_path)
    m.escrever("run_falha_criado", "")
    codigo, saida, _ = m.servico()
    assert "docker run falhou: docker: não iniciou" in _abortado(codigo, saida)
    remocoes = [c for c in m.chamadas() if c[0] == "rm"]
    assert remocoes == [["rm", "-f", ID]]


@requer_linux
@pytest.mark.parametrize("estado, conteudo", [
    pytest.param("run_sem_cid", "", id="cidfile_vazio"),
    pytest.param("run_cid", "lixo\n", id="cidfile_ilegivel"),
    pytest.param("run_cid", "c0" * 31, id="cidfile_curto"),
])
def test_rodar_servico_run_sem_id_para_sem_remover_nada(tmp_path, estado, conteudo):
    # O run deu certo (e até escreveu um id na saída), mas o --cidfile não traz um id: o
    # roteiro para sem remover nada, nem pelo nome, e manda conferir à mão.
    m = Maquina(tmp_path)
    m.escrever(estado, conteudo)
    codigo, saida, _ = m.servico()
    assert codigo == 1, saida
    [linha] = [l for l in saida.splitlines() if l.startswith("PARADO: ")]
    assert linha.startswith("PARADO: sem id do serviço")
    assert "confira à mão" in linha
    assert "SERVICO caixa" not in saida and "SERVIÇO NÃO SUBIU" not in saida
    assert not any(c[0] == "rm" for c in m.chamadas())
    assert not any(c[0] in ("exec", "logs") for c in m.chamadas())


@requer_linux
def test_rodar_servico_nao_deixa_o_arquivo_do_id(tmp_path):
    for falha in (None, "run_falha_criado"):
        pasta = tmp_path / (falha or "ok")
        pasta.mkdir()
        m = Maquina(pasta)
        if falha:
            m.escrever(falha, "")
        m.servico()
        [run] = m.runs()
        arquivo = Path([v for (o, v) in _pares(_antes_e_depois_da_imagem(run)[0]) if o == "--cidfile"][0])
        assert arquivo.parent.parent == m.tmp   # a pasta é criada no TMPDIR
        assert not arquivo.parent.exists()


@requer_linux
def test_rodar_servico_perfil_que_nao_carrega(tmp_path):
    m = Maquina(tmp_path)
    m.escrever("apparmor_codigo", "1")
    codigo, saida, _ = m.servico()
    assert "AppArmor" in _abortado(codigo, saida)
    assert m.runs() == []


@requer_linux
def test_rodar_servico_sigterm_no_meio_tira_o_conteiner(tmp_path):
    m = Maquina(tmp_path)
    m.escrever("registro", "")
    m.sobrepor.append('sleep() { kill -TERM $$; }')
    codigo, saida, _ = m.servico()
    assert codigo == 143, saida
    assert "SERVICO caixa" not in saida
    assert ["rm", "-f", ID] in m.chamadas()


# montar_hospedeiro.sh de verdade (Linux e root; docker falso)


@requer_linux
@requer_root
def test_montar_hospedeiro_de_verdade(tmp_path):
    destino = tmp_path / "nova"
    destino.mkdir()
    estado = tmp_path / "estado"
    estado.mkdir()
    falsos = tmp_path / "falsos"
    falsos.mkdir()
    (falsos / "docker").write_bytes(Docker.TEXTO.encode("utf-8"))
    (falsos / "docker").chmod(0o755)
    env = dict(os.environ, PATH=f"{falsos}:{os.environ.get('PATH', '')}",
               FALSO_ESTADO=str(estado), IMAGEM_DE_TESTE=IMAGEM)
    programa = 'source "$1"; PATH="$FALSOS:$PATH"; principal "$2" "$3"'
    feito = subprocess.run(["bash", "-c", programa, "teste", str(MONTAR_HOSPEDEIRO_SH), str(destino),
                            str(RAIZ_DO_REPOSITORIO)],
                           env={**env, "FALSOS": str(falsos)}, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=900)
    saida = feito.stdout.decode("utf-8")
    assert feito.returncode == 0, saida + feito.stderr.decode("utf-8", "replace")
    assert saida.splitlines()[-1] == f"IMAGEM id={IMAGEM}"
    chamadas = _ler_chamadas(estado / "docker.log")
    assert ["import", "--change", "WORKDIR /app", "--change",
            'ENTRYPOINT ["/bin/dash", "/app/entrada.sh"]', "-", "caixa-hospedeiro:montagem"] in chamadas
    assert ["save", "-o", str(destino / "hospedeiro.tar"), "caixa-hospedeiro:montagem"] in chamadas
    assert (destino / "hospedeiro.tar").exists()
    assert (destino / "seccomp-caixa.json").read_bytes() == _sem_cr(MONTAGEM / "seccomp-caixa.json")
    assert (destino / "apparmor-caixa").read_bytes() == _sem_cr(MONTAGEM / "apparmor-caixa")
    with tarfile.open(estado / "importado.tar") as tar:
        membros = {m.name.lstrip("./"): m for m in tar.getmembers()}
        entrada = tar.extractfile(membros["app/entrada.sh"]).read()
    assert entrada == _sem_cr(ENTRADA_SH)
    for nome in ("usr/bin/dash", "usr/bin/unshare", "usr/bin/mount", "usr/bin/python3.10",
                 "app/ia/__init__.py", "app/ia/comum/pontos.py", "app/ia/caixa/limites.py",
                 "app/ia/caixa/hospedeiro/partida.py", "usr/lib/python3.10/http/server.py"):
        assert nome in membros, nome
    assert membros["bin"].issym() and membros["bin"].linkname == "usr/bin"
    assert membros["usr/bin/python3"].issym() and membros["usr/bin/python3"].linkname == "python3.10"
    assert all(m.uid == 0 and m.gid == 0 for m in membros.values())
    assert not any(m.mode & 0o6000 for m in membros.values())
    for nome in membros:
        assert not re.match(r"app/ia/caixa/(testes|dentro|montagem)(/|$)", nome), nome
        assert "__pycache__" not in nome and not nome.endswith(".pyc"), nome
        assert not re.match(r"app/ia/(leitura|modulo|simulador|contrato)(/|$)", nome), nome
