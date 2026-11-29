#!/bin/bash
# Derruba só o servidor vLLM de uma porta, com todos os processos filhos dele.
#
# Uso: descer-vllm.sh <porta>
#
# Pede para parar (TERM), espera até 60 s e, se preciso, força (KILL). Depois
# espera a memória da placa voltar abaixo de 1 GiB, para outro servidor poder
# subir nela logo em seguida.
set -u -o pipefail
source "$(dirname "${BASH_SOURCE[0]}")/comum.sh"

PORTA="${1:-}"
[[ "$PORTA" =~ ^[0-9]+$ ]] || { echo "uso: descer-vllm.sh <porta>" >&2; exit 2; }

PID=$(cat "$ESTADO/vllm-$PORTA.pid" 2>/dev/null)
PLACA=$(cat "$ESTADO/vllm-$PORTA.placa" 2>/dev/null)

if ! vivo "$PID"; then
  # Sem arquivo de PID válido: procura pela linha de comando.
  PID=""
  for d in /proc/[0-9]*; do
    cmd=$(tr '\0' ' ' < "$d/cmdline" 2>/dev/null) || continue
    case "$cmd" in
      *"vllm serve "*"--port $PORTA "*) PID=${d#/proc/}; break;;
    esac
  done
fi

if [ -z "$PID" ]; then
  echo "nenhum servidor vLLM na porta $PORTA"
else
  GRUPO=$(ps -o pgid= -p "$PID" 2>/dev/null | tr -d ' ')
  [ -n "$GRUPO" ] || GRUPO=$(cut -d' ' -f5 "/proc/$PID/stat" 2>/dev/null)
  ALVO="-$GRUPO"
  [ -n "$GRUPO" ] && [ "$GRUPO" != "0" ] || ALVO="$PID"
  echo "descendo o vLLM da porta $PORTA (PID $PID, grupo ${GRUPO:-?}) em $(agora_iso)"
  kill -TERM -- "$ALVO" 2>/dev/null
  for _ in $(seq 1 60); do
    kill -0 -- "$ALVO" 2>/dev/null || break
    sleep 1
  done
  if kill -0 -- "$ALVO" 2>/dev/null; then
    echo "não parou em 60 s; forçando"
    kill -KILL -- "$ALVO" 2>/dev/null
    sleep 2
  fi
fi
rm -f "$ESTADO/vllm-$PORTA.pid" "$ESTADO/vllm-$PORTA.politica"

if [[ "$PLACA" =~ ^[0-9]+$ ]]; then
  for _ in $(seq 1 60); do
    USADA=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i "$PLACA" 2>/dev/null | tr -d ' ')
    [[ "$USADA" =~ ^[0-9]+$ ]] && [ "$USADA" -lt 1024 ] && break
    sleep 1
  done
  echo "placa $PLACA com ${USADA:-?} MiB em uso"
fi
rm -f "$ESTADO/vllm-$PORTA.placa"
if http_ok "http://127.0.0.1:$PORTA/health"; then
  echo "FALHOU: a porta $PORTA ainda responde" >&2
  exit 1
fi
echo "porta $PORTA livre"
