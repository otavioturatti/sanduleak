#!/bin/bash
# Valores e funções comuns aos roteiros da máquina alugada (duas RTX 5090, RunPod).
# Lido com "source" pelos outros roteiros; não roda sozinho.
#
# A máquina roda a imagem vllm/vllm-openai:v0.34.0 com o ponto de entrada trocado
# por bash. Não há gcloud, Docker nem depósito do Google: nada aqui depende disso.
#
# Layout fixo dentro da máquina (outros programas usam os mesmos caminhos):
#   /dados/codigo/  ler_laudos_v4.py, carga.py e estes roteiros
#   /dados/pacote/  só PNG e manifesto.json
#   /dados/hf/      pesos (HF_HOME)
#   /dados/saida/   resultados (tudo o que volta para a máquina do time)
# Os arquivos de controle (PID dos servidores e da telemetria) ficam em /tmp, que
# some se a máquina reiniciar, junto com os processos a que eles se referem.

DADOS="${DADOS:-/dados}"
CODIGO="${CODIGO:-$DADOS/codigo}"
PACOTE="${PACOTE:-$DADOS/pacote}"
SAIDA="${SAIDA:-$DADOS/saida}"
ESTADO="${ESTADO:-/tmp/roteiros-5090}"
export HF_HOME="${HF_HOME:-$DADOS/hf}"

# Modelo e revisão fixos (sessao/testes-placas/plano-placas-alugadas.md).
MODELO="${MODELO:-Qwen/Qwen3.5-4B}"
REVISAO="${REVISAO:-851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a}"
PASTA_PESOS="$HF_HOME/hub/models--${MODELO//\//--}/snapshots/$REVISAO"

# Mesmos valores padrão do roteiro da L4 (infra/poc-gcp/maquina/rodar-rodada-v3.sh).
CONTEXTO="${CONTEXTO:-16384}"
MEMORIA_VLLM="${MEMORIA_VLLM:-0.90}"

# Pedidos a 127.0.0.1 nunca passam por proxy.
export NO_PROXY="127.0.0.1,localhost${NO_PROXY:+,$NO_PROXY}"
export no_proxy="$NO_PROXY"

agora_iso() { date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }
marca_arquivo() { date -u +%Y%m%dT%H%M%SZ; }

# http_ok URL: verdadeiro se a URL responde 200 em até 3 s.
# Usa Python, que a imagem garante; curl pode não existir.
http_ok() {
  python3 - "$1" >/dev/null 2>&1 <<'PY'
import sys, urllib.request
abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
try:
    with abrir(sys.argv[1], timeout=3) as r:
        sys.exit(0 if r.status == 200 else 1)
except Exception:
    sys.exit(1)
PY
}

# vivo PID: verdadeiro se o processo existe e não é zumbi.
vivo() {
  [ -n "${1:-}" ] || return 1
  kill -0 "$1" 2>/dev/null || return 1
  local estado=""
  if [ -r "/proc/$1/stat" ]; then
    estado=$(sed -E 's/^.*\) ([A-Za-z]).*$/\1/' "/proc/$1/stat" 2>/dev/null)
  fi
  [ "$estado" != "Z" ]
}
