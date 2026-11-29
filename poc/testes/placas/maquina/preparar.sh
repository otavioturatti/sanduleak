#!/bin/bash
# Prepara a máquina alugada antes de qualquer rodada (passo 1 do plano enxuto).
#
# Uso: preparar.sh [placas_esperadas]     (padrão 2)
#
# Para tudo (código de saída diferente de zero) se:
#   - o driver for menor que 580 (a imagem do vLLM 0.34.0 usa CUDA 13.0.2);
#   - houver menos placas que o esperado;
#   - houver qualquer .pdf dentro de /dados (a máquina com placa nunca recebe PDF);
#   - faltar ler_laudos_v4.py ou carga.py em /dados/codigo;
#   - um PNG do pacote faltar, não for PNG ou tiver SHA-256 diferente do manifesto;
#   - os pesos pedirem login para baixar (o download é sempre sem token).
# Grava em /dados/saida/maquina/: pip freeze, nvidia-smi -q, topologia das placas,
# processador e limite de processador do contêiner, memória, /dev/shm, disco,
# limite de potência, versões do vLLM e do torch, SHA-256 de cada arquivo de pesos
# e o resultado da conferência do pacote.
set -u -o pipefail
source "$(dirname "${BASH_SOURCE[0]}")/comum.sh"

PLACAS_ESPERADAS="${1:-2}"
MAQ="$SAIDA/maquina"
mkdir -p "$MAQ" "$ESTADO"

parar() { echo "PARADO: $*" | tee -a "$MAQ/preparar.txt" >&2; exit 1; }
nota() { echo "$*" | tee -a "$MAQ/preparar.txt"; }

nota "preparar.sh em $(agora_iso), placas esperadas: $PLACAS_ESPERADAS"

# 1. Registros da máquina, antes de qualquer conferência: se algo parar, fica o retrato.
command -v nvidia-smi >/dev/null 2>&1 || parar "nvidia-smi não existe nesta máquina"
nvidia-smi -q > "$MAQ/nvidia-smi-q.txt" 2>&1
nvidia-smi > "$MAQ/nvidia-smi.txt" 2>&1
nvidia-smi topo -m > "$MAQ/nvidia-smi-topo.txt" 2>&1
nvidia-smi --query-gpu=index,name,pci.bus_id,driver_version,compute_cap,memory.total,power.limit,power.default_limit,power.min_limit,power.max_limit,enforced.power.limit,pcie.link.gen.max,pcie.link.width.max,clocks.max.sm,clocks.max.mem \
  --format=csv > "$MAQ/placas-potencia.csv" 2>&1 \
  || nvidia-smi --query-gpu=index,name,driver_version,power.limit,power.default_limit,power.max_limit,enforced.power.limit \
       --format=csv > "$MAQ/placas-potencia.csv" 2>&1
# A imagem do vLLM instala os pacotes com uv; pip pode não existir.
python3 -m pip freeze > "$MAQ/pip-freeze.txt" 2>/dev/null \
  || uv pip freeze --system > "$MAQ/pip-freeze.txt" 2>/dev/null \
  || python3 - > "$MAQ/pip-freeze.txt" <<'PY'
import importlib.metadata as m
print("\n".join(sorted({f"{d.metadata['Name']}=={d.version}" for d in m.distributions()}, key=str.lower)))
PY
{
  echo "# lscpu"; lscpu 2>&1 || grep -E 'model name|^processor' /proc/cpuinfo
  echo; echo "# nproc: $(nproc 2>&1)"
  echo "# limite de processador do contêiner (cgroup)"
  cat /sys/fs/cgroup/cpu.max 2>/dev/null \
    || cat /sys/fs/cgroup/cpu/cpu.cfs_quota_us /sys/fs/cgroup/cpu/cpu.cfs_period_us 2>/dev/null \
    || echo "sem cgroup legível"
  echo "# conjunto de núcleos permitido"
  cat /sys/fs/cgroup/cpuset.cpus.effective 2>/dev/null || grep Cpus_allowed_list /proc/self/status
} > "$MAQ/processador.txt"
{
  echo "# /proc/meminfo"; head -n 5 /proc/meminfo
  echo "# limite de memória do contêiner"
  cat /sys/fs/cgroup/memory.max 2>/dev/null || cat /sys/fs/cgroup/memory/memory.limit_in_bytes 2>/dev/null || echo "sem cgroup legível"
} > "$MAQ/memoria.txt"
df -h /dev/shm > "$MAQ/shm.txt" 2>&1
df -h "$DADOS" / > "$MAQ/disco.txt" 2>&1
{
  echo "horario_utc: $(agora_iso)"
  echo "uname: $(uname -a)"
  echo "vllm: $(python3 -c 'import vllm; print(vllm.__version__)' 2>&1 | tail -n 1)"
  echo "torch: $(python3 -c 'import torch; print(torch.__version__, "cuda", torch.version.cuda)' 2>&1 | tail -n 1)"
  echo "huggingface_hub: $(python3 -c 'import huggingface_hub; print(huggingface_hub.__version__)' 2>&1 | tail -n 1)"
  echo "python: $(python3 --version 2>&1)"
  echo "# variáveis da imagem (só VLLM_, CUDA_ e NVIDIA_; nada com chave, token ou senha)"
  env | grep -E '^(VLLM|CUDA|NVIDIA)_' | grep -viE 'key|token|secret|senha|password' | sort
} > "$MAQ/versoes.txt"
VERSAO_VLLM=$(sed -n 's/^vllm: //p' "$MAQ/versoes.txt")
nota "vLLM $VERSAO_VLLM"
case "$VERSAO_VLLM" in
  0.34.0*) ;;
  *) nota "AVISO: o vLLM esperado é 0.34.0 (imagem vllm/vllm-openai:v0.34.0)";;
esac

# 2. Driver e número de placas.
SAIDA_DRIVER=$(nvidia-smi --query-gpu=index,driver_version --format=csv,noheader 2>&1) \
  || parar "nvidia-smi falhou: $SAIDA_DRIVER"
PLACAS=$(printf '%s\n' "$SAIDA_DRIVER" | grep -c .)
DRIVER=$(printf '%s\n' "$SAIDA_DRIVER" | sed -n '1s/^[^,]*, *//p')
MAIOR=${DRIVER%%.*}
nota "driver $DRIVER, $PLACAS placa(s)"
[[ "$MAIOR" =~ ^[0-9]+$ ]] || parar "não consegui ler a versão do driver: '$DRIVER'"
[ "$MAIOR" -ge 580 ] || parar "driver $DRIVER é menor que 580; a imagem do vLLM 0.34.0 pede 580 ou mais novo"
[ "$PLACAS" -ge "$PLACAS_ESPERADAS" ] || parar "$PLACAS placa(s), menos que as $PLACAS_ESPERADAS esperadas"

# 3. Nenhum PDF em /dados.
PDFS=$(find "$DADOS" -iname '*.pdf' -print 2>/dev/null)
if [ -n "$PDFS" ]; then
  printf '%s\n' "$PDFS" | head -n 20 >&2
  parar "achei PDF em $DADOS; a máquina com placa nunca recebe PDF. Apague e confira a origem antes de seguir"
fi
nota "nenhum PDF em $DADOS"

# 4. Programas que os passos chamam.
for programa in ler_laudos_v4.py carga.py; do
  [ -f "$CODIGO/$programa" ] || parar "falta $CODIGO/$programa"
done

# 5. Pacote: cada PNG do manifesto existe, começa como PNG e tem o SHA-256 anotado.
[ -f "$PACOTE/manifesto.json" ] || parar "falta $PACOTE/manifesto.json"
python3 - "$PACOTE" "$MAQ/pacote-conferencia.txt" <<'PY' || parar "o pacote não bate com o manifesto (veja $MAQ/pacote-conferencia.txt)"
import hashlib, json, os, re, sys

pacote, relatorio = sys.argv[1], sys.argv[2]
manifesto = json.load(open(os.path.join(pacote, "manifesto.json"), encoding="utf-8"))
HEX = re.compile(r"^[0-9a-fA-F]{64}$")
ASSINATURA_PNG = b"\x89PNG\r\n\x1a\n"

def de_origem(chave):
    c = chave.lower()
    return "pdf" in c or "origem" in c

def sha_do_objeto(obj):
    """SHA-256 do PNG num objeto do manifesto, ignorando o do PDF de origem."""
    candidatos = [(k, v) for k, v in obj.items()
                  if isinstance(v, str) and HEX.match(v) and "sha" in k.lower() and not de_origem(k)]
    if len(candidatos) > 1:
        candidatos = [kv for kv in candidatos if "png" in kv[0].lower()] or candidatos[:1]
    return candidatos[0][1].lower() if candidatos else None

itens = []
def andar(o):
    if isinstance(o, dict):
        caminho = next((v for k, v in o.items() if isinstance(v, str)
                        and v.lower().endswith(".png") and not de_origem(k)), None)
        sha = sha_do_objeto(o)
        if caminho and sha:
            itens.append((caminho, sha))
        for k, v in o.items():
            # Forma {"d10/p01.png": "<sha>"} ou {"d10/p01.png": {"sha256": ...}}
            if isinstance(k, str) and k.lower().endswith(".png"):
                if isinstance(v, str) and HEX.match(v):
                    itens.append((k, v.lower()))
                    continue
                if isinstance(v, dict) and sha_do_objeto(v):
                    itens.append((k, sha_do_objeto(v)))
                    continue
            andar(v)
    elif isinstance(o, list):
        for v in o:
            andar(v)

andar(manifesto)
itens = sorted(set(itens))
problemas, conferidos, vistos = [], 0, set()
for caminho, sha in itens:
    cheio = caminho if os.path.isabs(caminho) else os.path.join(pacote, caminho)
    cheio = os.path.normpath(cheio)
    vistos.add(cheio)
    if not os.path.isfile(cheio):
        problemas.append(f"falta: {caminho}")
        continue
    h = hashlib.sha256()
    with open(cheio, "rb") as f:
        if f.read(8) != ASSINATURA_PNG:
            problemas.append(f"não é PNG: {caminho}")
            continue
        f.seek(0)
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    if h.hexdigest() != sha:
        problemas.append(f"SHA-256 diferente: {caminho} (manifesto {sha}, arquivo {h.hexdigest()})")
    else:
        conferidos += 1

fora = []
for raiz, _, arquivos in os.walk(pacote):
    for nome in arquivos:
        cheio = os.path.normpath(os.path.join(raiz, nome))
        if nome == "manifesto.json":
            continue
        if not nome.lower().endswith(".png"):
            fora.append(f"arquivo que não é PNG no pacote: {os.path.relpath(cheio, pacote)}")
        elif cheio not in vistos:
            fora.append(f"PNG fora do manifesto: {os.path.relpath(cheio, pacote)}")

with open(relatorio, "w", encoding="utf-8") as r:
    r.write(f"itens no manifesto: {len(itens)}\nconferidos: {conferidos}\n")
    for p in problemas:
        r.write(f"PROBLEMA {p}\n")
    for p in fora:
        r.write(f"AVISO {p}\n")
print(f"pacote: {conferidos} de {len(itens)} PNG conferidos; {len(problemas)} problema(s); {len(fora)} aviso(s)")
for p in (problemas + fora)[:20]:
    print("  " + p)
sys.exit(1 if problemas or not itens else 0)
PY
nota "$(head -n 2 "$MAQ/pacote-conferencia.txt" | tr '\n' ' ')"

# 6. Pesos: baixa sem token, na revisão fixa, e grava o SHA-256 de cada arquivo.
nota "pesos: $MODELO na revisão $REVISAO, em $HF_HOME"
mkdir -p "$HF_HOME"
env -u HF_TOKEN -u HUGGING_FACE_HUB_TOKEN -u HF_HUB_OFFLINE HF_HUB_DISABLE_TELEMETRY=1 \
  python3 - "$MODELO" "$REVISAO" <<'PY'
import sys
from huggingface_hub import snapshot_download

repo, revisao = sys.argv[1], sys.argv[2]
try:
    caminho = snapshot_download(repo_id=repo, revision=revisao, token=False)
except Exception as e:
    texto = f"{type(e).__name__}: {e}"
    if any(s in texto for s in ("GatedRepo", "RepositoryNotFound", "401", "403")) or "login" in texto.lower():
        print(f"PEDE_LOGIN {texto}", file=sys.stderr)
        sys.exit(3)
    print(f"FALHA_DOWNLOAD {texto}", file=sys.stderr)
    sys.exit(2)
print(f"pesos em {caminho}")
PY
codigo=$?
[ "$codigo" -eq 3 ] && parar "o repositório pediu login; o download é sem token, então paro aqui"
[ "$codigo" -eq 0 ] || parar "o download dos pesos falhou (código $codigo)"
[ -d "$PASTA_PESOS" ] || parar "os pesos não ficaram em $PASTA_PESOS"

# O servidor sobe com --revision fixa; refs/main aponta para a mesma revisão para
# qualquer parte que procure a revisão padrão sem rede (tokenizador, processador).
REFS="$HF_HOME/hub/models--${MODELO//\//--}/refs"
mkdir -p "$REFS"
ANTERIOR=$(cat "$REFS/main" 2>/dev/null)
if [ "$ANTERIOR" != "$REVISAO" ]; then
  [ -n "$ANTERIOR" ] && nota "refs/main apontava para $ANTERIOR; agora aponta para $REVISAO"
  printf '%s' "$REVISAO" > "$REFS/main"
fi

( cd "$PASTA_PESOS" && find -L . -type f -print0 | sort -z | xargs -0 sha256sum ) > "$MAQ/pesos-sha256.txt" \
  || parar "não consegui calcular o SHA-256 dos pesos"
du -shL "$PASTA_PESOS" > "$MAQ/pesos-tamanho.txt" 2>&1
nota "pesos: $(grep -c . "$MAQ/pesos-sha256.txt") arquivos, $(cut -f1 "$MAQ/pesos-tamanho.txt"); SHA-256 em $MAQ/pesos-sha256.txt"

nota "PRONTO: máquina preparada em $(agora_iso)"
