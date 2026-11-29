#!/bin/bash
# Sobe um servidor vLLM preso a uma placa, em segundo plano.
#
# Uso: subir-vllm.sh <placa> <porta> [prioridade]
#   placa       índice da placa na ordem do barramento (o mesmo do nvidia-smi)
#   porta       porta em 127.0.0.1 (8000 para os laudos, 8001 para a pasta)
#   prioridade  acrescenta --scheduling-policy priority (passo 6 do plano)
#
# Os argumentos do servidor são os do roteiro da L4
# (infra/poc-gcp/maquina/rodar-rodada-v3.sh), com quatro diferenças: aqui não há
# Docker, então o servidor roda direto no contêiner, ouvindo em 127.0.0.1:<porta>;
# a revisão dos pesos é fixada com --revision; a placa é escolhida com
# CUDA_VISIBLE_DEVICES, na ordem do barramento (CUDA_DEVICE_ORDER=PCI_BUS_ID),
# para o índice ser o mesmo da telemetria. O cache do processador multimodal
# fica ligado, como na L4 (explicado abaixo).
#
# Registro do servidor: /dados/saida/vllm-<porta>.log (o anterior, se houver, é
# guardado com a hora no nome). Tempo até /health responder: /dados/saida/subidas.csv
# e /dados/saida/vllm-<porta>.subida-s. Lista de modelos servidos:
# /dados/saida/vllm-<porta>.modelos.json.
set -u -o pipefail
source "$(dirname "${BASH_SOURCE[0]}")/comum.sh"

PLACA="${1:-}"; PORTA="${2:-}"; MODO="${3:-}"
ESPERA_MAX="${ESPERA_MAX:-1200}"
if ! [[ "$PLACA" =~ ^[0-9]+$ && "$PORTA" =~ ^[0-9]+$ ]] || ! [[ "$MODO" =~ ^(|prioridade)$ ]]; then
  echo "uso: subir-vllm.sh <placa> <porta> [prioridade]" >&2
  exit 2
fi
POLITICA=fcfs
[ "$MODO" = prioridade ] && POLITICA=priority
mkdir -p "$SAIDA" "$ESTADO"

command -v vllm >/dev/null 2>&1 || { echo "FALHOU: o comando vllm não existe nesta máquina" >&2; exit 1; }
[ -d "$PASTA_PESOS" ] || { echo "FALHOU: pesos fora do disco ($PASTA_PESOS); rode preparar.sh" >&2; exit 1; }
if http_ok "http://127.0.0.1:$PORTA/health" || vivo "$(cat "$ESTADO/vllm-$PORTA.pid" 2>/dev/null)"; then
  echo "FALHOU: já há um servidor na porta $PORTA; rode descer-vllm.sh $PORTA antes" >&2
  exit 1
fi

LOG="$SAIDA/vllm-$PORTA.log"
[ -s "$LOG" ] && mv "$LOG" "$SAIDA/vllm-$PORTA.anterior-$(marca_arquivo).log"

ARGS=(
  serve "$MODELO"
  --revision "$REVISAO"
  --host 127.0.0.1 --port "$PORTA"
  --trust-remote-code --reasoning-parser qwen3
  --max-model-len "$CONTEXTO" --gpu-memory-utilization "$MEMORIA_VLLM"
  --default-chat-template-kwargs '{"enable_thinking": false}'
  # Sem --mm-processor-cache-gb 0: na 5090, em 24/11/2026, o servidor não subiu
  # com ela, porque o front-end em Rust (VLLM_USE_RUST_FRONTEND=1, o mesmo da L4)
  # diz "The following arguments are not implemented in Rust frontend yet:
  # mm_processor_cache_gb". Ficou o front-end igual ao da L4, com o cache do
  # processador multimodal ligado (padrão). Efeito estimado pequeno: o preparo da
  # imagem é parte da fase de entrada, cerca de 2% do tempo de uma página cheia
  # na L4. A rodada de aquecimento lê as imagens pela primeira vez e serve de
  # comparação com as seguintes.
)
[ "$POLITICA" = priority ] && ARGS+=(--scheduling-policy priority)

{
  echo "# subida em $(agora_iso): placa $PLACA, porta $PORTA, política $POLITICA"
  printf '# comando: CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=%s HF_HOME=%s HF_HUB_OFFLINE=1 VLLM_USE_RUST_FRONTEND=1 VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1 vllm' "$PLACA" "$HF_HOME"
  printf ' %q' "${ARGS[@]}"
  echo
} > "$LOG"

# setsid deixa o servidor no próprio grupo de processos: descer-vllm.sh derruba o
# grupo inteiro (o vLLM abre processos filhos para o motor).
INICIO=$(date +%s.%N)
env -u HF_TOKEN -u HUGGING_FACE_HUB_TOKEN \
  CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES="$PLACA" \
  HF_HOME="$HF_HOME" HF_HUB_OFFLINE=1 \
  VLLM_USE_RUST_FRONTEND=1 VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1 \
  setsid vllm "${ARGS[@]}" >> "$LOG" 2>&1 < /dev/null &
PID=$!
echo "$PID" > "$ESTADO/vllm-$PORTA.pid"
echo "$PLACA" > "$ESTADO/vllm-$PORTA.placa"
echo "$POLITICA" > "$ESTADO/vllm-$PORTA.politica"
echo "vLLM subindo: placa $PLACA, porta $PORTA, política $POLITICA, PID $PID, registro $LOG"

# Espera /health responder 200; para se o processo morrer ou passar de ESPERA_MAX.
SEGUNDOS=$(python3 - "$PORTA" "$PID" "$INICIO" "$ESPERA_MAX" <<'PY'
import os, sys, time, urllib.request
porta, pid, inicio, maximo = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

def vivo():
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False

while True:
    try:
        with abrir(f"http://127.0.0.1:{porta}/health", timeout=2) as r:
            if r.status == 200:
                print(f"{time.time() - inicio:.1f}")
                sys.exit(0)
    except Exception:
        pass
    if not vivo():
        print(f"{time.time() - inicio:.1f}")
        sys.exit(2)
    if time.time() - inicio > maximo:
        print(f"{time.time() - inicio:.1f}")
        sys.exit(1)
    time.sleep(0.5)
PY
)
ESPERA=$?

CSV="$SAIDA/subidas.csv"
[ -f "$CSV" ] || echo "horario_utc,placa,porta,politica,subida_s,situacao" > "$CSV"
if [ "$ESPERA" -ne 0 ]; then
  SITUACAO=$([ "$ESPERA" -eq 2 ] && echo "processo morreu" || echo "passou de ${ESPERA_MAX}s")
  echo "$(agora_iso),$PLACA,$PORTA,$POLITICA,$SEGUNDOS,falhou: $SITUACAO" >> "$CSV"
  echo "FALHOU: o vLLM da porta $PORTA não ficou pronto em ${SEGUNDOS}s ($SITUACAO). Fim do registro:" >&2
  tail -n 60 "$LOG" >&2
  bash "$(dirname "${BASH_SOURCE[0]}")/descer-vllm.sh" "$PORTA" >&2
  exit 1
fi
echo "$(agora_iso),$PLACA,$PORTA,$POLITICA,$SEGUNDOS,pronto" >> "$CSV"
echo "$SEGUNDOS" > "$SAIDA/vllm-$PORTA.subida-s"
echo "vLLM pronto na porta $PORTA em ${SEGUNDOS}s"

# Confere o nome servido: os leitores pedem pelo nome do repositório.
python3 - "$PORTA" "$MODELO" "$SAIDA/vllm-$PORTA.modelos.json" <<'PY'
import json, sys, urllib.request
porta, modelo, arquivo = sys.argv[1], sys.argv[2], sys.argv[3]
abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
try:
    with abrir(f"http://127.0.0.1:{porta}/v1/models", timeout=10) as r:
        dados = json.load(r)
except Exception as e:
    print(f"AVISO: /v1/models não respondeu: {e}")
    sys.exit(0)
json.dump(dados, open(arquivo, "w"), indent=2)
nomes = [m.get("id") for m in dados.get("data", [])]
print(f"modelos servidos: {nomes}" + ("" if modelo in nomes else f"  AVISO: {modelo} não está na lista"))
PY
exit 0
