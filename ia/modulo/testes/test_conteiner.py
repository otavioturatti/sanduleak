"""Tarefa 11 do módulo: o contêiner, o comando de instalação e os roteiros de empacotar e de montar a imagem.

Nada aqui roda docker, iptables nem nuvem. O que dá para provar nesta máquina:
- o Dockerfile e o requisitos.txt exatos, e que as linhas COPY levam exatamente o fecho das importações do
  serviço (`ia/modulo/__main__.py`) mais a lista de fictícios; o `--verificar` roda numa cópia só com isso;
- o `instalar.sh` por texto (as travas da tarefa) e por comportamento: o arquivo é carregado num bash com
  docker, iptables, curl e stat falsos (funções do bash), e roda inteiro; o iptables falso guarda as cadeias
  em arquivos, então dá para conferir as regras que ficam, em ordem, e que a segunda instalação não duplica;
- o `empacotar-modulo.sh` de verdade, numa cópia (precisa de bash e tar do GNU);
- o `montar-imagem-modulo.sh` por texto, e as funções de parada e de "já existe" num bash com gcloud falso.
O que só a máquina de verdade prova (docker, iptables, rede, DNS do docker) é da Tarefa 13.
"""
from __future__ import annotations

import ast
import base64
import fnmatch
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

import ia.modulo
from ia.modulo import VERSAO

PASTA = Path(ia.modulo.__file__).resolve().parent
RAIZ = PASTA.parents[1]
CONTEINER = PASTA / "conteiner"
DOCKERFILE = CONTEINER / "Dockerfile"
REQUISITOS = CONTEINER / "requisitos.txt"
INSTALAR = PASTA / "instalar.sh"
MAQUINA = RAIZ / "infra" / "poc-gcp" / "maquina"
EMPACOTAR = MAQUINA / "empacotar-modulo.sh"
MONTAR = MAQUINA / "montar-imagem-modulo.sh"
ROTEIROS = (INSTALAR, EMPACOTAR, MONTAR)

# O Dockerfile da tarefa, com ia/contrato/impresso.py a mais: a consulta mostra o `impresso` por ele (R22),
# e sem ele `python -m ia.modulo` nem importa (o teste do fecho das importações, abaixo, é a régua).
DOCKERFILE_EXATO = """FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY ia/modulo/conteiner/requisitos.txt /tmp/requisitos.txt
RUN pip install --no-cache-dir --only-binary=:all: -r /tmp/requisitos.txt && rm /tmp/requisitos.txt
WORKDIR /app
COPY ia/__init__.py ia/__init__.py
COPY ia/comum/__init__.py ia/comum/pontos.py ia/comum/ficticios.py ia/comum/ficticios.json ia/comum/
COPY ia/contrato/__init__.py ia/contrato/esquema.py ia/contrato/acesso.py ia/contrato/impresso.py ia/contrato/
COPY ia/modulo/*.py ia/modulo/
USER 65534:65534
EXPOSE 8080
ENTRYPOINT ["python", "-X", "utf8", "-m", "ia.modulo"]
"""
REQUISITOS_EXATO = "cryptography==50.0.0\n"
FONTES_DO_COPY = [
    "ia/modulo/conteiner/requisitos.txt", "ia/__init__.py", "ia/comum/__init__.py", "ia/comum/pontos.py",
    "ia/comum/ficticios.py", "ia/comum/ficticios.json", "ia/contrato/__init__.py", "ia/contrato/esquema.py",
    "ia/contrato/acesso.py", "ia/contrato/impresso.py", "ia/modulo/*.py",
]

# O que o codigo.tar leva além de ia/modulo/ inteiro (sem __pycache__).
FIXOS_DO_PACOTE = [
    "ia/__init__.py", "ia/comum/__init__.py", "ia/comum/pontos.py", "ia/comum/ficticios.py", "ia/comum/ficticios.json",
    "ia/contrato/__init__.py", "ia/contrato/esquema.py", "ia/contrato/acesso.py", "ia/contrato/impresso.py",
    "ia/contrato/conformidade.py", "poc/testes/lotes/L-20261121-04.json",
]
LOTE = "poc/testes/lotes/L-20261121-04.json"

CAIXA_IP = "10.10.0.5"
LEITURA_IP = "10.10.0.6"
FAIXA = "172.31.250.0/24"
ID_DA_IMAGEM = "sha256:" + "ab" * 32
SEGREDOS = ("chave", "codigo", "codigo-caixa", "codigo-leitura")

PROIBIDOS = "".join(chr(c) for c in range(0x2012, 0x2016))  # U+2012 a U+2015, sem escrever os caracteres
PRAZO = 240


# Apoio

def _texto(caminho: Path) -> str:
    return caminho.read_text(encoding="utf-8")


def _sem_comentarios(texto: str) -> str:
    return "\n".join(l for l in texto.splitlines() if not l.lstrip().startswith("#"))


def _barra(caminho) -> str:
    """Caminho com barras normais (C:/...), que o bash do Git e o Python do Windows entendem."""
    return str(caminho).replace("\\", "/")


def _do_wsl(caminho: str) -> bool:
    """O bash.exe do System32 (ou do Sysnative, ou o atalho do WindowsApps) é o do WSL, não o Git Bash."""
    normal = caminho.replace("/", "\\").lower()
    return any(f"\\{pasta}\\" in normal for pasta in ("system32", "sysnative", "windowsapps"))


def _bash(com_tar: bool = False) -> str | None:
    """O bash do GNU (e, se pedido, com o tar do GNU que aceita --sort), ou None: aí o teste é pulado."""
    bash = shutil.which("bash")
    if bash is None or _do_wsl(bash):
        return None
    comando = "bash --version; tar --version; tar --help" if com_tar else "bash --version"
    try:
        r = subprocess.run([bash, "-c", comando], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0 or "GNU bash" not in r.stdout:
        return None
    if com_tar and ("GNU tar" not in r.stdout or "--sort" not in r.stdout):
        return None
    return bash


def _precisa_bash(com_tar: bool = False) -> str:
    bash = _bash(com_tar)
    if bash is None:
        pytest.skip("sem bash do GNU" + (" com tar do GNU" if com_tar else ""))
    return bash


def _ambiente(**extra) -> dict:
    """O ambiente deste processo sem as variáveis do módulo e do instalar, e sem PYTHONPATH, mais o que vier."""
    fora = {"IMAGEM_TAR", "IMAGEM_JSON", "CAIXA_IP", "LEITURA_IP", "SEGREDOS", "DADOS", "PYTHONPATH", "VERSAO_MODULO"}
    env = {k: v for k, v in os.environ.items()
           if k not in fora and not k.startswith(("MODULO_", "INGESTAO_", "FALSO"))}
    env.update(extra)
    return env


def _rodar_bash(bash: str, roteiro: Path, env: dict, cwd: Path | None = None):
    return subprocess.run([bash, _barra(roteiro)], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=PRAZO, stdin=subprocess.DEVNULL, env=env,
                          cwd=None if cwd is None else str(cwd))


def _gravar_lf(caminho: Path, texto: str) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(texto.encode("utf-8"))
    return caminho


# Dockerfile e requisitos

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
    return [fonte for fontes, destino in _copias_do_dockerfile() if not destino.startswith("/") for fonte in fontes]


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


def _modulo_para_arquivo(nome: str) -> Path | None:
    base = RAIZ.joinpath(*nome.split("."))
    if base.with_suffix(".py").is_file():
        return base.with_suffix(".py")
    if (base / "__init__.py").is_file():
        return base / "__init__.py"
    return None


def _fecho(*inicio: str) -> set[str]:
    """Fecho das importações de dentro de ia/ a partir dos módulos dados, mais os pacotes, como caminhos."""
    pendentes, vistos = list(inicio), set()
    while pendentes:
        nome = pendentes.pop()
        if nome in vistos:
            continue
        vistos.add(nome)
        arquivo = _modulo_para_arquivo(nome)
        assert arquivo is not None, f"importação sem arquivo: {nome}"
        for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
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


def _arquivos_do_servico() -> set[str]:
    """O que a imagem precisa: o fecho das importações de `python -m ia.modulo` e a lista de fictícios que
    ia/comum/ficticios.py lê ao lado dele."""
    return _fecho("ia.modulo.__main__") | {"ia/comum/ficticios.json"}


def test_dockerfile_e_requisitos_exatos():
    assert DOCKERFILE.read_bytes() == DOCKERFILE_EXATO.encode("utf-8")
    assert REQUISITOS.read_bytes() == REQUISITOS_EXATO.encode("utf-8")


def test_dockerfile_leva_o_necessario_e_so_isso():
    texto = _texto(DOCKERFILE)
    fontes = [fonte for fontes, _ in _copias_do_dockerfile() for fonte in fontes]
    assert fontes == FONTES_DO_COPY
    for fonte in fontes:
        for proibido in ("testes/", "caixa", "leitura", "simulador", "__pycache__", "conformidade"):
            assert proibido not in fonte, fonte
        assert not fonte.endswith(".pyc"), fonte
    linhas = texto.splitlines()
    assert "USER 65534:65534" in linhas
    assert linhas.index("USER 65534:65534") > max(i for i, l in enumerate(linhas) if l.startswith(("COPY", "RUN")))
    assert REQUISITOS.read_text(encoding="utf-8").splitlines() == ["cryptography==50.0.0"]
    # Nenhum segredo nem configuração na imagem: tudo entra ao rodar, por arquivo montado.
    for proibido in ("MODULO_", "INGESTAO_", "ARG", "chave", "codigo"):
        assert proibido not in texto, proibido


def test_imagem_leva_so_o_que_o_servico_usa():
    # O fecho das importações do serviço é a régua: nada a menos (a imagem não subiria) e nada a mais.
    esperado = _arquivos_do_servico()
    assert "ia/contrato/impresso.py" in esperado and "ia/modulo/guarda.py" in esperado
    copiados = set()
    for padrao in _fontes_do_app():
        copiados |= {p.relative_to(RAIZ).as_posix() for p in RAIZ.glob(padrao) if p.is_file()}
    assert copiados == esperado
    # A lista do roteiro de montagem (o contexto do docker build) é a mesma, em ordem.
    lista = _arquivos_da_imagem_no_roteiro()
    assert lista == sorted(lista) and len(lista) == len(set(lista))
    assert set(lista) == esperado
    for fonte in _fontes_do_app():
        assert any(fnmatch.fnmatchcase(arquivo, fonte) for arquivo in lista), fonte


def test_verificar_na_arvore_do_conteiner(tmp_path):
    # A cópia leva só o que as linhas COPY levam: se o --verificar passa nela, nada de fora da imagem falta.
    pytest.importorskip("cryptography", reason="requer cryptography")
    _copiar_arvore_do_conteiner(tmp_path)
    comando = [sys.executable, "-B", "-X", "utf8", "-m", "ia.modulo", "--verificar"]
    na_copia = subprocess.run(comando, cwd=str(tmp_path), env=_ambiente(), capture_output=True, text=True,
                              encoding="utf-8", timeout=PRAZO, stdin=subprocess.DEVNULL)
    no_repositorio = subprocess.run(comando, cwd=str(RAIZ), env=_ambiente(), capture_output=True, text=True,
                                    encoding="utf-8", timeout=PRAZO, stdin=subprocess.DEVNULL)
    assert na_copia.returncode == 0, na_copia.stdout + na_copia.stderr
    assert json.loads(na_copia.stdout)["modulo"] == VERSAO
    assert na_copia.stdout == no_repositorio.stdout


# instalar.sh: texto

def _comando_do_docker_run(texto: str) -> list[str]:
    """Os argumentos do único `docker run` do instalar.sh, juntando as continuações de linha."""
    codigo = _sem_comentarios(texto).replace("\\\n", " ")
    linhas = [l for l in codigo.splitlines() if re.match(r"\s*docker run\b", l)]
    assert len(linhas) == 1, linhas
    comando = linhas[0].split(" >/dev/null")[0]
    return shlex.split(comando)


def _argumentos_do_run(dados: str, segredos: str, caixa: str, leitura: str) -> list[str]:
    # Sem política de reinício (R42): as regras do iptables não voltam depois de um reinício da máquina.
    return ["-d", "--name", "modulo", "--network", "modulo-rede", "--dns", "172.31.250.1",
            "--sysctl", "net.ipv6.conf.all.disable_ipv6=1", "--sysctl", "net.ipv6.conf.default.disable_ipv6=1",
            "--read-only", "--tmpfs", "/tmp:size=64m", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--user", "65534:65534", "--memory", "6g", "--memory-swap", "6g",
            "--pids-limit", "256", "--log-driver", "json-file", "--log-opt", "max-size=10m", "--log-opt", "max-file=3",
            "-v", f"{dados}:/dados", "-v", f"{segredos}:/run/segredos:ro",
            "-e", "MODULO_ENDERECO=0.0.0.0", "-e", "MODULO_PORTA=8080", "-e", "MODULO_PASTA=/dados",
            "-e", f"MODULO_URL_CAIXA=http://{caixa}:8090", "-e", f"MODULO_URL_LEITURA=http://{leitura}:8100",
            "-e", "INGESTAO_CODIGO_ARQUIVO=/run/segredos/codigo",
            "-e", "MODULO_CODIGO_CAIXA_ARQUIVO=/run/segredos/codigo-caixa",
            "-e", "MODULO_CODIGO_LEITURA_ARQUIVO=/run/segredos/codigo-leitura",
            "-e", "MODULO_CHAVE_MESTRA_ARQUIVO=/run/segredos/chave",
            "-p", "127.0.0.1:8080:8080", "modulo:0.1.0"]


def test_instalar_tem_as_travas():
    texto = _texto(INSTALAR)
    for trecho in ("--read-only", "--cap-drop ALL", "no-new-privileges", "--user 65534:65534",
                   "-p 127.0.0.1:8080:8080", "DOCKER-USER", "INPUT", "169.254.169.254", "-j DROP",
                   "--dport 8090", "--dport 8100", "tmpfs", "ESTABLISHED,RELATED", FAIXA):
        assert trecho in texto, trecho
    for proibido in ("--network host", "--privileged", "-e INGESTAO_CODIGO="):
        assert proibido not in texto, proibido
    # R42: depois de um reinício o contêiner não volta, e o "docker start" à mão está avisado no cabeçalho.
    assert "docker start modulo" in texto and "não volta" in texto
    assert "--restart" not in _sem_comentarios(texto)


def test_instalar_docker_run_exato():
    argumentos = _comando_do_docker_run(_texto(INSTALAR))
    assert argumentos == ["docker", "run", *_argumentos_do_run(
        "$DADOS_REAL", "$SEGREDOS_REAL", "$CAIXA_IP", "$LEITURA_IP")]
    assert not any(a.startswith("--restart") for a in argumentos)


def test_instalar_nunca_mostra_segredo():
    codigo = _sem_comentarios(_texto(INSTALAR))
    assert "set -x" not in codigo and "xtrace" not in codigo
    # Nada lê o conteúdo de um segredo para variável, argumento ou saída: nem cat, nem $(<...), nem read.
    assert not re.search(r"\bcat\b", codigo)
    assert "$(<" not in codigo
    # O único uso de um arquivo de segredo como entrada é o grep -F -f, que confere que ele não vazou.
    usos = [l.strip() for l in codigo.splitlines() if "$SEGREDOS_REAL/" in l]
    assert usos and all("grep -qF -f \"$SEGREDOS_REAL/$nome\"" in l for l in usos), usos
    # Para o contêiner vão só caminhos: toda variável que carrega segredo é a forma _ARQUIVO.
    argumentos = _comando_do_docker_run(_texto(INSTALAR))
    valores = [argumentos[i + 1] for i, a in enumerate(argumentos) if a == "-e"]
    for valor in valores:
        nome = valor.split("=", 1)[0]
        if "CODIGO" in nome or "CHAVE" in nome:
            assert nome.endswith("_ARQUIVO") and valor.split("=", 1)[1].startswith("/run/segredos/"), valor


def test_instalar_passos_em_ordem():
    codigo = _sem_comentarios(_texto(INSTALAR))
    principal = re.search(r"^principal\(\) \{\n(.*?)\n\}$", codigo, re.S | re.M)
    assert principal, "instalar.sh sem a função principal"
    corpo = principal.group(1)
    passos = ["trap ao_sair EXIT", "conferir_segredos", "separados", "preparar_dados", "conferir_imagem",
              "tirar_conteiner_anterior", "conferir_rede", "aplicar_trava", "conferir_trava", "CONTEINER_CRIADO=1",
              "rodar_conteiner", "conferir_conteiner", "esperar_porta", "conferir_sem_ipv6", "conferir_sem_metadados",
              "conferir_sem_dns", "TERMINOU=1", "MODULO INSTALADO imagem="]
    posicoes = [corpo.find(passo) for passo in passos]
    assert -1 not in posicoes, dict(zip(passos, posicoes))
    assert posicoes == sorted(posicoes), dict(zip(passos, posicoes))
    # O docker run fica numa função própria, e a trava vem antes dela.
    assert "docker run" not in corpo


# instalar.sh: comportamento, num bash com docker, iptables, curl e stat falsos

IPTABLES_FALSO = r'''
iptables() {
  local args=("$@") acao cadeia arquivo regra n
  if [ "${args[0]:-}" = -w ]; then args=("${args[@]:1}"); fi
  printf 'iptables %s\n' "${args[*]}" >> "$FALSO/registro"
  acao="${args[0]}"
  cadeia="${args[1]}"
  arquivo="$FALSO/cadeias/$cadeia"
  case "$acao" in
    -N) [ -e "$arquivo" ] && return 1; : > "$arquivo" ;;
    -L) [ -e "$arquivo" ] ;;
    -F) [ -e "$arquivo" ] && : > "$arquivo" ;;
    -A) [ -e "$arquivo" ] && printf '%s\n' "${args[*]:2}" >> "$arquivo" ;;
    -I) [ -e "$arquivo" ] || return 1
        n="${args[2]}"; regra="${args[*]:3}"
        awk -v n="$n" -v r="$regra" 'NR == n {print r} {print} END {if (NR < n) print r}' "$arquivo" > "$arquivo.novo" \
          && mv "$arquivo.novo" "$arquivo" ;;
    -D) [ -e "$arquivo" ] || return 1
        regra="${args[*]:2}"
        grep -qxF -- "$regra" "$arquivo" || return 1
        awk -v r="$regra" 'feito == 0 && $0 == r {feito = 1; next} {print}' "$arquivo" > "$arquivo.novo" \
          && mv "$arquivo.novo" "$arquivo" ;;
    -C) [ -e "$arquivo" ] && grep -qxF -- "${args[*]:2}" "$arquivo" ;;
    -S) [ -e "$arquivo" ] || return 1
        case "$cadeia" in INPUT|FORWARD|OUTPUT) echo "-P $cadeia ACCEPT" ;; *) echo "-N $cadeia" ;; esac
        while IFS= read -r regra; do echo "-A $cadeia $regra"; done < "$arquivo" ;;
    *) return 2 ;;
  esac
}
'''

DOCKER_FALSO = r'''
docker() {
  local chamada="$*"
  printf 'docker %s\n' "${chamada//$'\n'/ }" >> "$FALSO/registro"
  case "$1" in
    image)
      [ -e "$FALSO/imagem" ] || return 1
      case "$*" in *'{{.Id}}'*) while IFS= read -r l; do echo "$l"; done < "$FALSO/imagem" ;; esac ;;
    load)
      printf '%s\n' "$FALSO_ID_DO_TAR" > "$FALSO/imagem" ;;
    container)
      [ -e "$FALSO/conteiner" ] || return 1
      case "$*" in
        *State.Running*) echo "$FALSO_ESTADO" ;;
        *RestartPolicy*) echo "$FALSO_POLITICA" ;;
        *Config.Env*) echo "PATH=/usr/local/bin:/usr/bin:/bin"
                      awk 'pegar {print; pegar = 0} $0 == "-e" {pegar = 1}' "$FALSO/run" ;;
        *Config.User*) printf '65534:65534 true false modulo-rede %s {"8080/tcp":[{"HostIp":"127.0.0.1","HostPort":"8080"}]}\n' \
                         "$(head -n 1 "$FALSO/imagem")" ;;
        *) while IFS= read -r l; do echo "$l"; done < "$FALSO/run"; echo "$FALSO_INSPECAO_EXTRA" ;;
      esac ;;
    rm)
      rm -f "$FALSO/conteiner" ;;
    network)
      case "$2" in
        inspect) [ -e "$FALSO/rede" ] || return 1
                 case "$*" in *'{{.Driver}}'*) head -n 1 "$FALSO/rede" ;; esac ;;
        create) echo "bridge 172.31.250.0/24/172.31.250.1 ipv6=false interna=false conteineres=0" > "$FALSO/rede" ;;
        *) return 2 ;;
      esac ;;
    run)
      shift
      printf '%s\n' "$@" > "$FALSO/run"
      : > "$FALSO/conteiner"
      [ "$FALSO_RUN_SAIDA" = 0 ] || return "$FALSO_RUN_SAIDA"
      echo 0123456789ab ;;
    exec)
      case "$*" in
        *getaddrinfo*) echo "$FALSO_DNS" ;;
        *disable_ipv6*) echo "$FALSO_IPV6"
                        # Um sinal no meio das conferências, com o contêiner já de pé.
                        if [ "$FALSO_SINAL" = 1 ]; then kill -TERM $$; fi ;;
        *169.254.169.254*) echo "$FALSO_METADADOS" ;;
        *) return 2 ;;
      esac ;;
    logs)
      echo "PARTIDA RECUSADA: modulo_endereco"
      echo "$FALSO_LOGS_EXTRA" ;;
    *) return 2 ;;
  esac
}
'''

PRELUDIO = r'''set -u
. "$INSTALAR"
''' + IPTABLES_FALSO + DOCKER_FALSO + r'''
ESPERA_S=2
id() { echo 0; }
sleep() { :; }
timeout() { shift; "$@"; }
python3() { "$PYTHON_REAL" "$@"; }
curl() { printf 'curl %s\n' "$*" >> "$FALSO/registro"; printf '%s' "$FALSO_HTTP"; }
sistema_de_arquivos() { echo "$FALSO_FS"; }
dono_e_modo() {
  if [ -d "$1" ]; then echo "$FALSO_MODO_PASTA"; else echo "$FALSO_MODO_ARQUIVO"; fi
}
criar_pasta_dados() { printf 'criar_pasta_dados %s\n' "$1" >> "$FALSO/registro"; mkdir -p -- "$1"; }
for _variavel in SEGREDOS DADOS; do
  if [ -n "${!_variavel:-}" ] && command -v cygpath >/dev/null 2>&1; then
    printf -v "$_variavel" '%s' "$(cygpath -u -- "${!_variavel}")"
  fi
done
'''

CENARIO_PADRAO = {
    "FALSO_FS": "tmpfs", "FALSO_MODO_PASTA": "65534 700", "FALSO_MODO_ARQUIVO": "65534 400",
    "FALSO_ESTADO": "true 0", "FALSO_HTTP": "401", "FALSO_DNS": "SEM DNS", "FALSO_ID_DO_TAR": ID_DA_IMAGEM,
    "FALSO_INSPECAO_EXTRA": "", "FALSO_LOGS_EXTRA": "", "FALSO_RUN_SAIDA": "0",
    "FALSO_IPV6": "SEM IPV6", "FALSO_METADADOS": "BARRADO", "FALSO_SINAL": "0", "FALSO_POLITICA": "no",
}


class Instalacao:
    """Uma máquina falsa para o instalar.sh: pasta dos segredos, imagem no depósito e o estado do docker
    e do iptables em arquivos."""

    def __init__(self, raiz: Path):
        self.raiz = raiz
        self.falso = raiz / "falso"
        (self.falso / "cadeias").mkdir(parents=True)
        _gravar_lf(self.falso / "cadeias" / "DOCKER-USER", "-j RETURN\n")
        _gravar_lf(self.falso / "cadeias" / "INPUT", "-p tcp -m tcp --dport 22 -j ACCEPT\n")
        # Como o docker deixa: o salto para DOCKER-USER primeiro, depois as regras dele.
        _gravar_lf(self.falso / "cadeias" / "FORWARD",
                   "-j DOCKER-USER\n-j DOCKER-FORWARD\n-o br-modulo -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT\n")
        _gravar_lf(self.falso / "registro", "")
        self.segredos = raiz / "segredos"
        self.segredos.mkdir()
        self.valores = {}
        for nome in SEGREDOS:
            valor = base64.b64encode(secrets.token_bytes(32)).decode() if nome == "chave" else secrets.token_urlsafe(48)
            (self.segredos / nome).write_bytes(valor.encode("ascii"))
            self.valores[nome] = valor
        self.dados = raiz / "dados"
        self.tar = raiz / "deposito" / "modulo-0.1.0.tar"
        self.tar.parent.mkdir()
        self.tar.write_bytes(b"tar falso do modulo, sem CR\n" * 64)
        self.registro_da_imagem({"imagem": "modulo:0.1.0", "imagem_id": ID_DA_IMAGEM,
                                 "tar_sha256": hashlib.sha256(self.tar.read_bytes()).hexdigest()})
        self.instalar = raiz / "instalar.sh"
        self.instalar.write_bytes(INSTALAR.read_bytes())

    def registro_da_imagem(self, registro: dict) -> None:
        (self.raiz / "deposito" / "modulo-0.1.0.json").write_text(json.dumps(registro), encoding="utf-8")

    def estado(self, nome: str, conteudo: str) -> None:
        _gravar_lf(self.falso / nome, conteudo)

    def rodar(self, bash: str, final: str = "principal\n", **cenario):
        roteiro = _gravar_lf(self.raiz / "rodar.sh", PRELUDIO + final)
        env = _ambiente(
            INSTALAR=_barra(self.instalar), FALSO=_barra(self.falso), PYTHON_REAL=_barra(Path(sys.executable)),
            IMAGEM_TAR=_barra(self.tar), IMAGEM_JSON=_barra(self.raiz / "deposito" / "modulo-0.1.0.json"),
            CAIXA_IP=CAIXA_IP, LEITURA_IP=LEITURA_IP, SEGREDOS=_barra(self.segredos), DADOS=_barra(self.dados))
        env.update(CENARIO_PADRAO)
        for chave, valor in cenario.items():
            if valor is None:
                env.pop(chave, None)
            else:
                env[chave] = valor
        return _rodar_bash(bash, roteiro, env)

    def registro(self) -> list[str]:
        return (self.falso / "registro").read_text(encoding="utf-8").splitlines()

    def cadeia(self, nome: str) -> list[str]:
        return (self.falso / "cadeias" / nome).read_text(encoding="utf-8").splitlines()

    def argumentos_do_run(self) -> list[str]:
        return (self.falso / "run").read_text(encoding="utf-8").splitlines()

    def sem_segredo(self, *textos: str) -> None:
        for valor in self.valores.values():
            for texto in textos:
                assert valor not in texto


SAIDA_ESPERADA = [
    "-d 169.254.169.254/32 -j DROP",
    "-m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT",
    f"-d {CAIXA_IP}/32 -p tcp -m tcp --dport 8090 -j ACCEPT",
    f"-d {LEITURA_IP}/32 -p tcp -m tcp --dport 8100 -j ACCEPT",
    "-j DROP",
]
ENTRADA_ESPERADA = ["-m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT", "-j DROP"]


def _primeira(registro: list[str], comeco: str) -> int:
    achados = [i for i, linha in enumerate(registro) if linha.startswith(comeco)]
    assert achados, f"nada começa com {comeco!r} no registro"
    return achados[0]


def _conferir_trava(maquina: Instalacao, caixa: str = CAIXA_IP, leitura: str = LEITURA_IP) -> None:
    saida = [r.replace(CAIXA_IP, caixa).replace(LEITURA_IP, leitura) for r in SAIDA_ESPERADA]
    assert maquina.cadeia("SANDULEAK-MODULO-SAIDA") == saida
    assert maquina.cadeia("SANDULEAK-MODULO-ENTRADA") == ENTRADA_ESPERADA
    docker_user, entrada = maquina.cadeia("DOCKER-USER"), maquina.cadeia("INPUT")
    assert docker_user[0] == f"-s {FAIXA} -j SANDULEAK-MODULO-SAIDA"
    assert entrada[0] == f"-s {FAIXA} -j SANDULEAK-MODULO-ENTRADA"
    assert sum("SANDULEAK" in r for r in docker_user) == 1 and sum("SANDULEAK" in r for r in entrada) == 1
    # O que já estava nas cadeias da máquina fica, depois do salto.
    assert docker_user[1:] == ["-j RETURN"]
    assert entrada[1:] == ["-p tcp -m tcp --dport 22 -j ACCEPT"]


def test_instalar_de_ponta_a_ponta(tmp_path):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    r = maquina.rodar(bash, final='principal\necho "REAIS $DADOS_REAL|$SEGREDOS_REAL"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    linhas = r.stdout.splitlines()
    assert linhas[-2] == f"MODULO INSTALADO imagem={ID_DA_IMAGEM}"
    dados_real, segredos_real = linhas[-1].removeprefix("REAIS ").split("|")
    registro = maquina.registro()
    # Em ordem: a imagem vem do tar, a rede é criada, a trava entra, e só então o contêiner sobe.
    exec_ipv6 = [i for i, l in enumerate(registro) if l.startswith("docker exec") and "disable_ipv6" in l]
    exec_metadados = [i for i, l in enumerate(registro) if l.startswith("docker exec") and "169.254.169.254" in l]
    exec_dns = [i for i, l in enumerate(registro) if l.startswith("docker exec") and "getaddrinfo" in l]
    assert len(exec_ipv6) == len(exec_metadados) == len(exec_dns) == 1
    ordem = [_primeira(registro, "docker load -i"), _primeira(registro, "docker network create"),
             _primeira(registro, "iptables"), _primeira(registro, "docker run"),
             _primeira(registro, "curl"), exec_ipv6[0], exec_metadados[0], exec_dns[0]]
    assert ordem == sorted(ordem), ordem
    # Com sucesso, nada tira o contêiner depois de ele subir.
    assert not any(l.startswith("docker rm") for l in registro[_primeira(registro, "docker run"):])
    assert (maquina.falso / "conteiner").exists()
    assert registro[_primeira(registro, "docker network create")] == (
        "docker network create --driver bridge --subnet 172.31.250.0/24 --gateway 172.31.250.1 modulo-rede")
    assert not any(l.startswith("iptables") for l in registro[_primeira(registro, "docker run"):])
    assert maquina.argumentos_do_run() == _argumentos_do_run(dados_real, segredos_real, CAIXA_IP, LEITURA_IP)
    assert dados_real.endswith("/dados") and segredos_real.endswith("/segredos")
    assert any(l.startswith("criar_pasta_dados ") for l in registro)
    _conferir_trava(maquina)
    # A pergunta à porta não leva código: sem ele o módulo responde 401.
    perguntas = [l for l in registro if l.startswith("curl")]
    assert perguntas and all("http://127.0.0.1:8080/saude" in l and "Authorization" not in l for l in perguntas)
    maquina.sem_segredo(r.stdout, r.stderr, "\n".join(registro), "\n".join(maquina.argumentos_do_run()))


def test_instalar_de_novo_nao_duplica_e_troca_o_ip(tmp_path):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    primeira = maquina.rodar(bash)
    assert primeira.returncode == 0, primeira.stdout + primeira.stderr
    _gravar_lf(maquina.falso / "registro", "")
    # A segunda vez, com outra caixa: a imagem e a rede já existem, o contêiner anterior sai antes da trava,
    # e a regra da caixa velha não fica.
    segunda = maquina.rodar(bash, CAIXA_IP="10.10.0.9")
    assert segunda.returncode == 0, segunda.stdout + segunda.stderr
    registro = maquina.registro()
    assert not any(l.startswith(("docker load", "docker network create", "criar_pasta_dados")) for l in registro)
    assert _primeira(registro, "docker rm -f modulo") < _primeira(registro, "iptables") < _primeira(registro, "docker run")
    _conferir_trava(maquina, caixa="10.10.0.9")
    assert not any(CAIXA_IP in r for r in maquina.cadeia("SANDULEAK-MODULO-SAIDA"))


def test_instalar_poe_o_salto_no_topo(tmp_path):
    # Um salto antigo que ficou abaixo de outra regra sobe para o topo, e não fica duplicado.
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    maquina.estado("cadeias/DOCKER-USER", f"-j ACCEPT\n-s {FAIXA} -j SANDULEAK-MODULO-SAIDA\n-j RETURN\n")
    maquina.estado("cadeias/SANDULEAK-MODULO-SAIDA", "-j ACCEPT\n")
    r = maquina.rodar(bash, final=f"aplicar_trava {CAIXA_IP} {LEITURA_IP}\nconferir_trava {CAIXA_IP} {LEITURA_IP}\necho FIM\n")
    assert r.returncode == 0 and r.stdout.splitlines()[-1] == "FIM", r.stdout + r.stderr
    assert maquina.cadeia("DOCKER-USER") == [f"-s {FAIXA} -j SANDULEAK-MODULO-SAIDA", "-j ACCEPT", "-j RETURN"]
    assert maquina.cadeia("SANDULEAK-MODULO-SAIDA") == SAIDA_ESPERADA


def test_instalar_para_sem_docker_user(tmp_path):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    (maquina.falso / "cadeias" / "DOCKER-USER").unlink()
    r = maquina.rodar(bash)
    assert r.returncode == 1
    assert "PARADO" in r.stdout and "DOCKER-USER" in r.stdout
    assert not any(l.startswith("docker run") for l in maquina.registro())


@pytest.mark.parametrize("cenario, trecho", [
    ({"FALSO_FS": "ext4"}, "não fica em memória"),
    ({"FALSO_MODO_PASTA": "0 700"}, "a pasta SEGREDOS"),
    ({"FALSO_MODO_PASTA": "65534 755"}, "a pasta SEGREDOS"),
    ({"FALSO_MODO_ARQUIVO": "65534 440"}, "modo 0400"),
    ({"FALSO_MODO_ARQUIVO": "0 400"}, "modo 0400"),
    ({"CAIXA_IP": "8.8.8.8"}, "CAIXA_IP"),
    ({"LEITURA_IP": "caixa.interna"}, "LEITURA_IP"),
    ({"LEITURA_IP": "172.31.250.9"}, "LEITURA_IP"),
    ({"CAIXA_IP": None}, "falta a variável CAIXA_IP"),
    ({"SEGREDOS": None}, "falta a variável SEGREDOS"),
    ({"IMAGEM_JSON": None}, "falta a variável IMAGEM_JSON"),
    ({"DADOS": "relativo/dados"}, "DADOS"),
], ids=["nao_tmpfs", "pasta_de_outro", "pasta_aberta", "arquivo_aberto", "arquivo_de_outro", "caixa_publica",
        "leitura_por_nome", "leitura_na_faixa", "sem_caixa", "sem_segredos", "sem_json", "dados_relativo"])
def test_instalar_para_antes_de_tocar_no_docker(tmp_path, cenario, trecho):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    r = maquina.rodar(bash, **cenario)
    assert r.returncode == 1, r.stdout + r.stderr
    assert r.stdout.splitlines()[-1].startswith("PARADO:") and trecho in r.stdout, r.stdout
    assert not any(l.startswith(("docker", "iptables")) for l in maquina.registro())
    maquina.sem_segredo(r.stdout, r.stderr)


@pytest.mark.parametrize("arrumar, trecho", [
    (lambda m: (m.segredos / "codigo-leitura").unlink(), "falta o arquivo codigo-leitura"),
    (lambda m: (m.segredos / "chave").write_bytes(b""), "chave em SEGREDOS está vazio"),
    (lambda m: (m.segredos / "outro").write_bytes(b"x"), "'outro'"),
    (lambda m: (m.segredos / "codigo").unlink() or (m.segredos / "codigo").mkdir(), "falta o arquivo codigo"),
], ids=["falta_arquivo", "vazio", "arquivo_a_mais", "pasta_no_lugar"])
def test_instalar_confere_a_pasta_dos_segredos(tmp_path, arrumar, trecho):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    arrumar(maquina)
    r = maquina.rodar(bash)
    assert r.returncode == 1 and trecho in r.stdout, r.stdout + r.stderr
    assert not any(l.startswith(("docker", "iptables")) for l in maquina.registro())


@pytest.mark.parametrize("onde", ["dados_em_segredos", "segredos_em_dados", "a_mesma"])
def test_instalar_separa_dados_e_segredos(tmp_path, onde):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    if onde == "dados_em_segredos":
        cenario = {"DADOS": _barra(maquina.segredos / "dados")}
    elif onde == "segredos_em_dados":
        dentro = tmp_path / "dados" / "segredos"
        dentro.parent.mkdir()
        maquina.segredos.rename(dentro)
        cenario = {"SEGREDOS": _barra(dentro), "DADOS": _barra(tmp_path / "dados")}
    else:
        cenario = {"DADOS": _barra(maquina.segredos)}
    r = maquina.rodar(bash, **cenario)
    assert r.returncode == 1 and "a chave não pode morar com os dados" in r.stdout, r.stdout + r.stderr
    assert not any(l.startswith(("docker", "iptables", "criar_pasta_dados")) for l in maquina.registro())
    assert not (maquina.segredos / "dados").exists()


def test_instalar_para_se_a_imagem_nao_e_a_do_registro(tmp_path):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    r = maquina.rodar(bash, FALSO_ID_DO_TAR="sha256:" + "cd" * 32)
    assert r.returncode == 1 and "não é a do IMAGEM_JSON" in r.stdout, r.stdout + r.stderr
    registro = maquina.registro()
    assert any(l.startswith("docker load") for l in registro)
    assert not any(l.startswith(("docker run", "iptables")) for l in registro)


@pytest.mark.parametrize("registro, trecho", [
    ({"tar_sha256": "0" * 64}, "IMAGEM_TAR não bate"),
    ({"imagem": "leitura:0.1.0"}, "não de modulo:0.1.0"),
    ({"imagem_id": "abc"}, "imagem_id fora da forma"),
    ({"tar_sha256": None}, "IMAGEM_JSON sem imagem"),
])
def test_instalar_confere_o_registro_da_imagem(tmp_path, registro, trecho):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    original = {"imagem": "modulo:0.1.0", "imagem_id": ID_DA_IMAGEM,
                "tar_sha256": hashlib.sha256(maquina.tar.read_bytes()).hexdigest()}
    original.update(registro)
    maquina.registro_da_imagem({k: v for k, v in original.items() if v is not None})
    r = maquina.rodar(bash)
    assert r.returncode == 1 and trecho in r.stdout, r.stdout + r.stderr
    assert not any(l.startswith(("docker load", "docker run", "iptables")) for l in maquina.registro())


@pytest.mark.parametrize("rede", [
    "bridge 172.31.251.0/24/172.31.251.1 ipv6=false interna=false conteineres=0",
    "bridge 172.31.250.0/24/172.31.250.1 ipv6=true interna=false conteineres=0",
    "bridge 172.31.250.0/24/172.31.250.1 ipv6=false interna=false conteineres=1",
    "macvlan 172.31.250.0/24/172.31.250.1 ipv6=false interna=false conteineres=0",
], ids=["outra_faixa", "ipv6", "outro_conteiner", "outro_tipo"])
def test_instalar_para_com_a_rede_errada(tmp_path, rede):
    # A trava só vale para 172.31.250.0/24: uma rede com outro nome de faixa deixaria o contêiner sem trava.
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    maquina.estado("rede", rede + "\n")
    r = maquina.rodar(bash)
    assert r.returncode == 1 and "a rede modulo-rede não é a esperada" in r.stdout, r.stdout + r.stderr
    assert not any(l.startswith(("docker network create", "docker run", "iptables")) for l in maquina.registro())


def test_instalar_tira_o_conteiner_se_ele_resolve_nomes(tmp_path):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    r = maquina.rodar(bash, FALSO_DNS="RESOLVEU")
    assert r.returncode == 1 and "sem DNS" in r.stdout, r.stdout + r.stderr
    registro = maquina.registro()
    assert _primeira(registro, "docker exec") < _primeira(registro, "docker rm -f modulo")
    assert not (maquina.falso / "conteiner").exists()
    assert "MODULO INSTALADO" not in r.stdout


def test_instalar_tira_o_conteiner_que_nao_sobe(tmp_path):
    # O módulo recusou a partida e o contêiner parou: para logo, mostra o motivo e tira o contêiner.
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    r = maquina.rodar(bash, FALSO_HTTP="000", FALSO_ESTADO="false 0")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "PARTIDA RECUSADA: modulo_endereco" in r.stdout and "não ficou de pé" in r.stdout
    assert not (maquina.falso / "conteiner").exists()
    assert "MODULO INSTALADO" not in r.stdout


def test_instalar_tira_o_conteiner_se_o_run_falha(tmp_path):
    # O docker run que falha (porta ocupada, por exemplo) pode deixar o contêiner criado e parado: sai também.
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    r = maquina.rodar(bash, FALSO_RUN_SAIDA="125")
    assert r.returncode == 1 and "o docker run do módulo falhou" in r.stdout, r.stdout + r.stderr
    registro = maquina.registro()
    assert _primeira(registro, "docker run") < _primeira(registro, "docker rm -f modulo")
    assert not (maquina.falso / "conteiner").exists()
    assert not any(l.startswith(("curl", "docker exec")) for l in registro)


@pytest.mark.parametrize("cenario, trecho", [
    ({"FALSO_IPV6": "COM IPV6"}, "IPv6"),
    ({"FALSO_IPV6": ""}, "IPv6"),
    ({"FALSO_METADADOS": "ALCANCOU"}, "169.254.169.254"),
    ({"FALSO_METADADOS": ""}, "169.254.169.254"),
    ({"FALSO_POLITICA": "unless-stopped"}, "política de reinício"),
    ({"FALSO_POLITICA": "always"}, "política de reinício"),
], ids=["ipv6_ligado", "ipv6_sem_resposta", "alcanca_metadados", "metadados_sem_resposta", "reinicio_unless",
        "reinicio_always"])
def test_instalar_tira_o_conteiner_que_falha_numa_conferencia(tmp_path, cenario, trecho):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    r = maquina.rodar(bash, **cenario)
    assert r.returncode == 1 and r.stdout.count("PARADO:") == 1, r.stdout + r.stderr
    assert trecho in [l for l in r.stdout.splitlines() if l.startswith("PARADO:")][0]
    assert _primeira(maquina.registro(), "docker run") < _primeira(maquina.registro(), "docker rm -f modulo")
    assert not (maquina.falso / "conteiner").exists()
    assert "MODULO INSTALADO" not in r.stdout


def test_instalar_sinal_no_meio_derruba_o_conteiner(tmp_path):
    # Um TERM durante as conferências, com o contêiner já de pé: a saída passa pelo trap e o contêiner sai.
    # O código 1 (e não 143) mostra que o próprio roteiro tratou o sinal.
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    r = maquina.rodar(bash, FALSO_SINAL="1")
    assert r.returncode == 1, r.stdout + r.stderr
    registro = maquina.registro()
    ipv6 = [i for i, l in enumerate(registro) if l.startswith("docker exec") and "disable_ipv6" in l][0]
    assert ipv6 < _primeira(registro, "docker rm -f modulo")
    assert not (maquina.falso / "conteiner").exists()
    assert "MODULO INSTALADO" not in r.stdout and "a instalação não chegou ao fim" in r.stdout


def _python_do_instalar(funcao: str) -> str:
    """O código Python que `funcao` do instalar.sh roda dentro do contêiner (docker exec python -I -c)."""
    corpo = re.search(rf"^{funcao}\(\) \{{\n(.*?)\n\}}$", _texto(INSTALAR), re.S | re.M)
    assert corpo, f"instalar.sh sem a função {funcao}"
    codigo = re.search(r"python -I -c '\n(.*?)\n'", corpo.group(1), re.S)
    assert codigo, f"{funcao} sem o python -I -c"
    return codigo.group(1)


def _rodar_python(codigo: str, *argumentos: str):
    return subprocess.run([sys.executable, "-I", "-c", codigo, *argumentos], capture_output=True, text=True,
                          encoding="utf-8", timeout=60, stdin=subprocess.DEVNULL)


def test_instalar_passa_a_raiz_e_o_alvo_ao_python():
    # Dentro do contêiner, a raiz é / e o alvo é 169.254.169.254:80; os testes trocam por argumento.
    codigo = _sem_comentarios(_texto(INSTALAR)).replace("\\\n", " ")
    assert re.search(r"docker exec \"\$CONTEINER\" python -I -c '\n.*?disable_ipv6.*?\n' / 2>/dev/null", codigo, re.S)
    assert re.search(r"docker exec \"\$CONTEINER\" python -I -c '\n.*?create_connection.*?\n' \"\$METADADOS\" 80 2>",
                     codigo, re.S)


@pytest.mark.parametrize("arquivos, esperado", [
    ({"all": "1\n", "default": "1\n", "if_inet6": ""}, "SEM IPV6"),
    ({"all": "1\n", "default": "1\n"}, "SEM IPV6"),
    ({"all": "1\n", "default": "0\n", "if_inet6": ""}, "COM IPV6"),
    ({"all": "0\n", "default": "1\n", "if_inet6": ""}, "COM IPV6"),
    ({"all": "1\n", "default": "1\n", "if_inet6": "fe800000000000000000000000000001 02 40 20 80     eth0\n"}, "COM IPV6"),
    ({"all": "1\n", "if_inet6": ""}, None),
], ids=["desligado", "sem_if_inet6", "default_ligado", "all_ligado", "fe80_na_eth0", "sem_default"])
def test_instalar_python_do_ipv6(tmp_path, arquivos, esperado):
    for nome, conteudo in arquivos.items():
        caminho = tmp_path / ("proc/net/if_inet6" if nome == "if_inet6" else f"proc/sys/net/ipv6/conf/{nome}/disable_ipv6")
        _gravar_lf(caminho, conteudo)
    r = _rodar_python(_python_do_instalar("conferir_sem_ipv6"), str(tmp_path))
    if esperado is None:
        assert r.returncode != 0 and "SEM IPV6" not in r.stdout
    else:
        assert r.returncode == 0 and r.stdout == esperado + "\n", r.stderr


def test_instalar_python_dos_metadados():
    import socket
    codigo = _python_do_instalar("conferir_sem_metadados")
    with socket.socket() as servidor:
        servidor.bind(("127.0.0.1", 0))
        servidor.listen(1)
        aberta = servidor.getsockname()[1]
        assert _rodar_python(codigo, "127.0.0.1", str(aberta)).stdout == "ALCANCOU\n"
    assert _rodar_python(codigo, "127.0.0.1", str(aberta)).stdout == "BARRADO\n"


@pytest.mark.parametrize("forward", [
    "-o docker0 -j ACCEPT\n-j DOCKER-USER\n-j DOCKER-FORWARD\n",
    "-j ufw-before-forward\n-j DOCKER-USER\n",
    "-j DOCKER-FORWARD\n-o br-modulo -j ACCEPT\n",
    "",
], ids=["accept_antes", "outra_cadeia_antes", "sem_salto", "vazia"])
def test_instalar_confere_o_salto_da_forward(tmp_path, forward):
    # A DOCKER-USER só trava se a FORWARD saltar para ela antes de qualquer regra que possa aceitar.
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    maquina.estado("cadeias/FORWARD", forward)
    r = maquina.rodar(bash)
    assert r.returncode == 1 and "a FORWARD não salta para a DOCKER-USER" in r.stdout, r.stdout + r.stderr
    assert not any(l.startswith("docker run") for l in maquina.registro())


def test_instalar_aceita_registro_antes_do_salto_da_forward(tmp_path):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    maquina.estado("cadeias/FORWARD", "-m limit --limit 3/min -j LOG --log-prefix x\n-j DOCKER-USER\n-j ACCEPT\n")
    r = maquina.rodar(bash)
    assert r.returncode == 0, r.stdout + r.stderr


def test_instalar_espera_a_porta_e_desiste(tmp_path):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    r = maquina.rodar(bash, FALSO_HTTP="000")
    assert r.returncode == 1 and "não respondeu em 127.0.0.1:8080" in r.stdout, r.stdout + r.stderr
    assert not (maquina.falso / "conteiner").exists()


def test_instalar_para_se_um_segredo_aparece_no_inspect(tmp_path):
    bash = _precisa_bash()
    maquina = Instalacao(tmp_path)
    vazado = maquina.valores["codigo-caixa"]
    r = maquina.rodar(bash, FALSO_INSPECAO_EXTRA=f"MODULO_CODIGO_CAIXA={vazado}", FALSO_LOGS_EXTRA=vazado)
    assert r.returncode == 1 and "um segredo apareceu no docker inspect" in r.stdout, r.stdout + r.stderr
    # Nem o segredo nem o registro do contêiner que o carrega aparecem na saída.
    maquina.sem_segredo(r.stdout, r.stderr)
    assert "não é mostrado" in r.stdout
    assert not (maquina.falso / "conteiner").exists()


def _aceitos(tmp_path: Path, funcao: str, casos: dict) -> dict:
    """Roda `funcao` do instalar.sh para cada caso, num bash só; devolve {caso: aceito}."""
    bash = _precisa_bash()
    copia = tmp_path / "instalar.sh"
    copia.write_bytes(INSTALAR.read_bytes())
    env = _ambiente(INSTALAR=_barra(copia))
    linhas = ['. "$INSTALAR"']
    for i, caso in enumerate(casos):
        env[f"CASO_{i}"] = caso
        linhas.append(f'if {funcao} "$CASO_{i}"; then echo "{i} SIM"; else echo "{i} NAO"; fi')
    r = _rodar_bash(bash, _gravar_lf(tmp_path / "casos.sh", "\n".join(linhas) + "\n"), env)
    assert r.returncode == 0, r.stderr
    respostas = dict(linha.split() for linha in r.stdout.splitlines())
    return {caso: respostas[str(i)] == "SIM" for i, caso in enumerate(casos)}


def test_instalar_ip_interno(tmp_path):
    casos = {
        "10.10.0.5": True, "10.0.0.0": True, "172.16.0.1": True, "172.31.255.254": True, "192.168.1.10": True,
        "172.31.250.1": False, "172.31.250.200": False, "172.32.0.1": False, "172.15.0.1": False,
        "8.8.8.8": False, "169.254.169.254": False, "127.0.0.1": False, "10.0.0.256": False,
        "010.0.0.1": False, "10.0.0": False, "10.0.0.1.2": False, " 10.0.0.1": False, "10.0.0.1 ": False,
        "caixa": False, "": False, "10.0.0.1\n": False, "192.169.0.1": False, "10.0.0.1/8": False,
    }
    assert _aceitos(tmp_path, "ipv4_interno", casos) == casos


def test_instalar_caminho_valido(tmp_path):
    casos = {
        "/var/lib/sanduleak-modulo": True, "/dev/shm/modulo": True, "/run/segredos_1.d": True,
        "relativo": False, "/": False, "/a:b": False, "/a,b": False, "/a b": False, "/a/../b": False,
        "/a/./b": False, "/a/..": False, "/a\nb": False, "": False, "/a*": False,
    }
    assert _aceitos(tmp_path, "caminho_valido", casos) == casos


# empacotar-modulo.sh

def test_empacotar_tem_as_travas():
    texto = _texto(EMPACOTAR)
    for trecho in ("--sort=name", "--mtime='2026-11-23 00:00Z'", "--owner=0 --group=0 --numeric-owner",
                   "-X utf8 -m ia.modulo --verificar", "codigo.tar.sha256", LOTE, "codigo/modulo/",
                   "montar-imagem-modulo.sh"):
        assert trecho in texto, trecho
    assert "gcloud" not in texto.replace("gcloud-poc.sh", "")
    codigo = _sem_comentarios(texto)
    assert codigo.count(LOTE) == 1 and not re.search(r"poc/testes/lotes/[^\s]*[*?]", codigo)


ARQUIVOS_DO_CONTEINER = ("ia/modulo/instalar.sh", "ia/modulo/conteiner/Dockerfile", "ia/modulo/conteiner/requisitos.txt")
# Esquecidos na pasta do módulo que nunca podem ir ao depósito.
ESQUECIDOS = ("ia/modulo/.env", "ia/modulo/servico.py.bak", "ia/modulo/instalar.sh.orig", "ia/modulo/testes/notas.txt",
              "ia/modulo/conteiner/chave.pem", "ia/modulo/conteiner/.Dockerfile.swp", "ia/modulo/testes/dados.json")


def _pacote_esperado_no_repositorio() -> set[str]:
    """Os fixos, os três arquivos do contêiner e todo .py de ia/modulo/ (fora de __pycache__)."""
    esperado = set(FIXOS_DO_PACOTE) | set(ARQUIVOS_DO_CONTEINER)
    for origem in PASTA.rglob("*.py"):
        if origem.is_file() and "__pycache__" not in origem.parts:
            esperado.add(origem.relative_to(RAIZ).as_posix())
    return esperado


def test_empacotar_leva_o_que_a_maquina_usa():
    # Na máquina pequena, o codigo.tar é a fonte da imagem, do instalar.sh, do medidor e da conformidade.
    pacote = _pacote_esperado_no_repositorio()
    assert all((RAIZ / relativo).is_file() for relativo in FIXOS_DO_PACOTE)
    assert set(_arquivos_da_imagem_no_roteiro()) <= pacote
    assert {"ia/modulo/instalar.sh", "ia/modulo/conteiner/Dockerfile", "ia/modulo/conteiner/requisitos.txt"} <= pacote
    inicio = ["ia.modulo.__main__", "ia.contrato.conformidade"]
    if (PASTA / "testes" / "medir_ponta_a_ponta.py").is_file():
        inicio.append("ia.modulo.testes.medir_ponta_a_ponta")
    falta = _fecho(*inicio) - pacote
    assert not falta, sorted(falta)


def _arvore_para_empacotar(destino: Path) -> list[str]:
    """Cópia com o que o empacotamento leva, mais iscas que ele não pode levar. Devolve o esperado no tar."""
    esperado = set()
    for relativo in sorted(_pacote_esperado_no_repositorio()):
        alvo = destino / relativo
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes((RAIZ / relativo).read_bytes())
        esperado.add(relativo)
    for isca in ("ia/modulo/__pycache__/servico.cpython-312.pyc", "ia/modulo/testes/__pycache__/x.cpython-314.pyc",
                 "ia/modulo/conteiner/__pycache__/x.pyc", "ia/comum/gerar_ficticios.py", "ia/comum/testes/test_isca.py",
                 "ia/contrato/testes/test_isca.py", "ia/caixa/isca.py", "ia/leitura/isca.py", "ia/simulador/isca.py",
                 "poc/testes/lotes/L-20261121-05.json", "poc/testes/lotes/L-20261119-01.json", *ESQUECIDOS):
        (destino / isca).parent.mkdir(parents=True, exist_ok=True)
        (destino / isca).write_bytes(b"# isca\n")
    roteiro = destino / "infra/poc-gcp/maquina/empacotar-modulo.sh"
    roteiro.parent.mkdir(parents=True, exist_ok=True)
    roteiro.write_bytes(EMPACOTAR.read_bytes())
    return sorted(esperado)


def _empacotar(bash: str, arvore: Path, saida: Path):
    env = _ambiente(PYTHON=_barra(Path(sys.executable)))
    return subprocess.run([bash, _barra(arvore / "infra/poc-gcp/maquina/empacotar-modulo.sh"), _barra(saida)],
                          cwd=str(arvore), env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=PRAZO, stdin=subprocess.DEVNULL)


def test_empacotar_monta_tar_reprodutivel(tmp_path):
    pytest.importorskip("cryptography", reason="requer cryptography")
    bash = _precisa_bash(com_tar=True)
    arvore = tmp_path / "arvore"
    esperado = _arvore_para_empacotar(arvore)
    primeira = _empacotar(bash, arvore, tmp_path / "saida1")
    assert primeira.returncode == 0, primeira.stdout + primeira.stderr
    tar = tmp_path / "saida1" / "codigo.tar"
    with tarfile.open(tar) as pacote:
        membros = pacote.getmembers()
    nomes = [m.name for m in membros]
    assert nomes == esperado
    assert not any("__pycache__" in n or n.endswith(".pyc") or "isca" in n for n in nomes)
    assert [n for n in nomes if n.startswith("poc/")] == [LOTE]
    # Os esquecidos ficam fora, e o roteiro diz quais (só os nomes).
    assert set(ESQUECIDOS).isdisjoint(nomes)
    assert all(n.endswith(".py") or n in ARQUIVOS_DO_CONTEINER or n in FIXOS_DO_PACOTE for n in nomes)
    fora = [l for l in primeira.stdout.splitlines() if l.startswith("fora do pacote: ")]
    assert fora and all(e in fora[0] for e in ESQUECIDOS), primeira.stdout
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
    assert f"versão {VERSAO}" in primeira.stdout and f"codigo/modulo/{VERSAO}/" in primeira.stdout
    # Reprodutível: de novo, noutra pasta, o mesmo tar byte a byte.
    segunda = _empacotar(bash, arvore, tmp_path / "saida2")
    assert segunda.returncode == 0, segunda.stdout + segunda.stderr
    assert (tmp_path / "saida2" / "codigo.tar").read_bytes() == tar.read_bytes()


def test_empacotar_recusa_saida_dentro_do_repositorio(tmp_path):
    bash = _precisa_bash(com_tar=True)
    arvore = tmp_path / "arvore"
    _arvore_para_empacotar(arvore)
    r = _empacotar(bash, arvore, arvore / "saida")
    assert r.returncode != 0 and "PARADO" in r.stdout + r.stderr
    assert not (arvore / "saida" / "codigo.tar").exists()


def test_empacotar_para_se_o_verificar_falha(tmp_path):
    bash = _precisa_bash(com_tar=True)
    arvore = tmp_path / "arvore"
    _arvore_para_empacotar(arvore)
    copia_limpa = arvore / "ia/modulo/copia_limpa.py"
    copia_limpa.write_bytes(copia_limpa.read_bytes() + b"\nraise RuntimeError('isca')\n")
    r = _empacotar(bash, arvore, tmp_path / "saida")
    assert r.returncode != 0 and "--verificar falhou" in r.stdout + r.stderr
    assert not (tmp_path / "saida" / "codigo.tar").exists()


@pytest.mark.parametrize("arquivo", ["ia/modulo/instalar.sh", "ia/modulo/conteiner/Dockerfile",
                                     "ia/modulo/conteiner/requisitos.txt"])
def test_empacotar_para_com_crlf(tmp_path, arquivo):
    # Um roteiro com CRLF, como numa cópia vinda do Windows, não roda no Linux: nem entra no pacote.
    bash = _precisa_bash(com_tar=True)
    arvore = tmp_path / "arvore"
    _arvore_para_empacotar(arvore)
    caminho = arvore / arquivo
    caminho.write_bytes(caminho.read_bytes().replace(b"\n", b"\r\n"))
    r = _empacotar(bash, arvore, tmp_path / "saida")
    assert r.returncode != 0 and "CRLF" in r.stdout + r.stderr and arquivo in r.stdout + r.stderr
    assert not (tmp_path / "saida" / "codigo.tar").exists()


@pytest.mark.parametrize("arquivo", [LOTE, "ia/contrato/impresso.py", "ia/modulo/instalar.sh",
                                     "ia/modulo/testes/medir_ponta_a_ponta.py"])
def test_empacotar_para_sem_um_arquivo(tmp_path, arquivo):
    bash = _precisa_bash(com_tar=True)
    arvore = tmp_path / "arvore"
    _arvore_para_empacotar(arvore)
    (arvore / arquivo).unlink()
    r = _empacotar(bash, arvore, tmp_path / "saida")
    assert r.returncode != 0 and f"falta {arquivo}" in r.stdout + r.stderr
    assert not (tmp_path / "saida" / "codigo.tar").exists()


# montar-imagem-modulo.sh

def _arquivos_da_imagem_no_roteiro() -> list[str]:
    achado = re.search(r"^ARQUIVOS_DA_IMAGEM=\(\n(.*?)\n\)$", _texto(MONTAR), re.S | re.M)
    assert achado, "montar-imagem-modulo.sh sem a lista ARQUIVOS_DA_IMAGEM"
    return achado.group(1).split()


def test_montar_imagem_tem_as_travas():
    texto = _texto(MONTAR)
    codigo = _sem_comentarios(texto)
    linhas_path = [l for l in codigo.splitlines() if re.match(r"\s*(export\s+)?PATH=", l)]
    assert linhas_path and all("/snap/bin" in l for l in linhas_path)
    for trecho in ('VERSAO_MODULO', 'IMAGEM="modulo:$VERSAO"', 'codigo/modulo/$VERSAO', 'codigo.tar.sha256',
                   'timeout "$PRAZO_BUILD_S" docker build --pull -t "$IMAGEM" -f ia/modulo/conteiner/Dockerfile .',
                   'docker run --rm --network none --read-only --user 65534:65534 "$IMAGEM" --verificar',
                   'docker save "$IMAGEM"', 'artefatos/conteineres/modulo-$VERSAO.tar',
                   'artefatos/conteineres/modulo-$VERSAO.json', 'RepoDigests', 'pip freeze', 'cryptography==50.0.0',
                   '"imagem_id"', '"base"', '"pip_freeze"', '"verificar"', '"codigo_sha256"', '"tar_sha256"',
                   'IMAGEM MONTADA'):
        assert trecho in codigo, trecho
    # O passo do coordenador: saída ligada pelo código antes, desligada no fim da sessão.
    for trecho in ('nat_preparo_ligado=true', 'nat_preparo_ligado=false', 'google_compute_router_nat.preparo[0]'):
        assert trecho in texto, trecho
    # Nenhum segredo, nenhuma porta publicada, nada privilegiado na montagem.
    for proibido in ("INGESTAO_CODIGO", "CHAVE_MESTRA", "--privileged", "--network host", "secrets."):
        assert proibido not in codigo, proibido
    for linha in codigo.splitlines():
        if "docker run" in linha:
            assert not re.search(r"\s(-p|--publish)(\s|=)", linha), linha
            assert "--network none" in linha and "--read-only" in linha and "--user 65534:65534" in linha, linha


def test_montar_imagem_nao_sobrescreve():
    # A existência do .tar (e do .json) no depósito é conferida antes de montar e de novo antes de enviar,
    # e nada confere nem envia por cima depois.
    codigo = _sem_comentarios(_texto(MONTAR))
    montagem, envio = codigo.index("docker build"), codigo.index('docker save "$IMAGEM"')
    for destino in ("$DESTINO_TAR", "$DESTINO_JSON"):
        chamadas = [m.start() for m in re.finditer(re.escape(f'ja_existe "{destino}" && parar'), codigo)]
        assert len(chamadas) == 2, destino
        assert chamadas[0] < montagem < chamadas[1] < envio, destino
    assert codigo.rindex("ja_existe") < envio
    assert codigo.count('gcloud storage cp - "$DESTINO_TAR"') == 1
    assert codigo.count('"$DESTINO_JSON"') == codigo.count('ja_existe "$DESTINO_JSON"') + 1


def test_montar_confere_a_imagem():
    codigo = _sem_comentarios(_texto(MONTAR))
    # O --verificar de dentro da imagem tem a versão do código, o Python da base e a cryptography fixada.
    for trecho in ('saida.get("modulo") != sys.argv[2]', '.startswith("3.12.")', '"50.0.0"',
                   'grep -qxF "cryptography==50.0.0" "$BASE/saida/pip-freeze.txt" || parar',
                   "/app na imagem não tem exatamente os arquivos da lista", "__pycache__",
                   "65534:65534", "MODULO_", "INGESTAO_", '{"8080/tcp":{}}',
                   '["python","-X","utf8","-m","ia.modulo"]'):
        assert trecho in codigo, trecho


def _funcoes_do_montar(*nomes: str) -> str:
    texto = _texto(MONTAR)
    blocos = []
    for nome in nomes:
        achado = re.search(rf"^{nome}\(\) \{{\n.*?\n\}}$", texto, re.S | re.M)
        assert achado, f"montar-imagem-modulo.sh sem a função {nome}"
        blocos.append(achado.group(0))
    return "\n".join(blocos)


def test_montar_lembra_o_nat_em_toda_saida():
    # Toda saída passa pelo trap de EXIT, armado antes da primeira parada possível; a marca TERMINOU=1
    # vem logo antes da linha de sucesso, e o build tem prazo.
    codigo = _sem_comentarios(_texto(MONTAR))
    ao_sair = re.search(r"^ao_sair\(\) \{\n(.*?)\n\}$", codigo, re.S | re.M).group(1)
    assert "lembrete_nat" in ao_sair and "desfazer_envio" in ao_sair
    lembrete = re.search(r"^lembrete_nat\(\) \{\n(.*?)\n\}$", codigo, re.S | re.M).group(1)
    assert "desligar o NAT" in lembrete and "qualquer parada" in lembrete
    armar = codigo.index("\narmar_saida\n")
    assert codigo.index("\nja_existe() {") < armar < codigo.index('\nVERSAO="${VERSAO_MODULO:-}"')
    assert codigo.count("TERMINOU=1") == 1
    assert codigo.index("TERMINOU=1") < codigo.rindex("IMAGEM MONTADA") < codigo.index("TERMINOU=1") + 120
    assert "timeout" in re.search(r"for programa in ([^;]*);", codigo).group(1)
    assert re.search(r'^PRAZO_BUILD_S=[1-9][0-9]*$', codigo, re.M)


def _rodar_saida_do_montar(bash: str, tmp_path: Path, final: str):
    falso = "gcloud() { printf 'gcloud %s\\n' \"$*\"; }\n"
    roteiro = _gravar_lf(tmp_path / "saida.sh", _funcoes_do_montar("lembrete_nat", "desfazer_envio", "parar",
                                                                     "ao_sair", "armar_saida")
                         + "\n" + falso + 'ENVIOU_TAR=0\nENVIOU_JSON=0\nTERMINOU=0\nPAROU=0\nDESTINO_TAR="gs://b/x.tar"\n'
                         + "armar_saida\n" + final)
    return _rodar_bash(bash, roteiro, _ambiente())


def _lembretes(saida: str) -> int:
    return sum("desligar o NAT" in l and "qualquer parada" in l for l in saida.splitlines())


def test_montar_parar_imprime_o_lembrete(tmp_path):
    bash = _precisa_bash()
    r = _rodar_saida_do_montar(bash, tmp_path, 'parar "motivo de teste"\necho "NAO CHEGA"\n')
    assert r.returncode == 1
    linhas = r.stdout.splitlines()
    assert linhas[0] == "PARADO: motivo de teste" and r.stdout.count("PARADO") == 1
    assert _lembretes(r.stdout) == 1 and "NAO CHEGA" not in r.stdout


def test_montar_sucesso_imprime_o_lembrete(tmp_path):
    bash = _precisa_bash()
    r = _rodar_saida_do_montar(bash, tmp_path, 'TERMINOU=1\necho "IMAGEM MONTADA modulo:0.1.0 id=x"\n')
    assert r.returncode == 0, r.stdout + r.stderr
    assert "PARADO" not in r.stdout and _lembretes(r.stdout) == 1
    assert r.stdout.splitlines()[0] == "IMAGEM MONTADA modulo:0.1.0 id=x"


@pytest.mark.parametrize("final", ["kill -TERM $$\nsleep 5\necho NAO CHEGA\n", "exit 3\n", "false\nexit\n"],
                         ids=["sinal", "saida_solta", "erro_solto"])
def test_montar_saida_inesperada_imprime_o_lembrete_e_desfaz(tmp_path, final):
    # Sinal ou saída fora das conferências, no meio do envio: para, apaga o .tar desta execução e lembra o NAT.
    bash = _precisa_bash()
    r = _rodar_saida_do_montar(bash, tmp_path, "ENVIOU_TAR=1\n" + final)
    # Código 1 no sinal (e não 143): o próprio roteiro tratou o sinal; nas outras, o código da saída.
    assert r.returncode == {"kill": 1, "exit": 3, "fals": 1}[final[:4]], r.stdout + r.stderr
    assert "PARADO: saída inesperada" in r.stdout and "NAO CHEGA" not in r.stdout
    assert "apagado o .tar que esta execução enviou: gs://b/x.tar" in r.stdout
    assert _lembretes(r.stdout) == 1


@pytest.mark.parametrize("listagem, esperado", [
    ("gs://b/artefatos/conteineres/leitura-0.1.0.tar\ngs://b/artefatos/conteineres/modulo-0.1.0.tar\n", "EXISTE"),
    ("gs://b/artefatos/conteineres/leitura-0.1.0.tar\ngs://b/artefatos/conteineres/modulo-0.1.0.tar.velho\n", "NAO"),
    (None, "PARADO: não consegui listar"),
], ids=["existe", "parecido_nao_conta", "sem_listagem"])
def test_montar_ja_existe(tmp_path, listagem, esperado):
    bash = _precisa_bash()
    falso = "gcloud() { [ -n \"${LISTAGEM+x}\" ] || return 1; printf '%s' \"$LISTAGEM\"; }\n"
    roteiro = _gravar_lf(tmp_path / "existe.sh", _funcoes_do_montar("lembrete_nat", "desfazer_envio", "parar", "ja_existe")
                         + "\n" + falso + "ENVIOU_TAR=0\nENVIOU_JSON=0\n"
                         + 'if ja_existe gs://b/artefatos/conteineres/modulo-0.1.0.tar; then echo EXISTE; else echo NAO; fi\n')
    env = _ambiente() if listagem is None else _ambiente(LISTAGEM=listagem)
    r = _rodar_bash(bash, roteiro, env)
    assert r.stdout.splitlines()[0].startswith(esperado), r.stdout + r.stderr


# Os cinco arquivos

def test_arquivos_sem_cr_e_sem_travessao():
    for roteiro in ROTEIROS:
        dados = roteiro.read_bytes()
        assert dados.startswith(b"#!/bin/bash\n"), roteiro.name
        assert b"\r" not in dados, roteiro.name
    for arquivo in (*ROTEIROS, DOCKERFILE, REQUISITOS, Path(__file__)):
        dados = arquivo.read_bytes()
        assert b"\r" not in dados, arquivo.name
        assert not any(c in dados.decode("utf-8") for c in PROIBIDOS), arquivo.name


def test_roteiros_passam_no_bash_n():
    bash = _precisa_bash()
    # Um arquivo por chamada: "bash -n a b" só confere "a" (o "b" vira argumento).
    for roteiro in ROTEIROS:
        r = subprocess.run([bash, "-n", _barra(roteiro)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, stdin=subprocess.DEVNULL)
        assert r.returncode == 0 and r.stdout == "" and r.stderr == "", (roteiro.name, r.stderr)
