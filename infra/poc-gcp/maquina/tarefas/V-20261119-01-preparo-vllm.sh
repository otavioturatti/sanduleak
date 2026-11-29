#!/bin/bash
# Preparo do servidor vLLM na máquina com GPU. Precisa da saída para a internet ligada.
#
# Baixa a imagem do contêiner e os pesos originais dos modelos para o disco, e
# anota tudo o que identifica o que foi baixado (versão, impressão digital da
# imagem, revisão dos pesos). As rodadas depois sobem o servidor sem internet.
#
# Receita seguida: https://recipes.vllm.ai/Qwen/Qwen3.5-4B (lida em 19/11/2026).
IMAGEM="vllm/vllm-openai:latest"
livre_gb() { df --output=avail -BG / | tail -1 | tr -dc '0-9'; }

echo "== disco antes"; df -h /
echo "== uso em /dados"; du -sh /dados/* 2>/dev/null
echo "== placa"; nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv,noheader

if [ "$(livre_gb)" -lt 40 ]; then
  echo "PARADO: menos de 40 GB livres, não cabe a imagem do vLLM mais os pesos do modelo de 4B."
  exit 1
fi

mkdir -p /dados/hf
echo "== baixando a imagem $(date -u +%H:%M:%S)"
docker pull -q "$IMAGEM" || { echo "PARADO: falha ao baixar a imagem"; exit 1; }
echo "== imagem baixada $(date -u +%H:%M:%S)"
docker image inspect "$IMAGEM" --format 'id={{.Id}} digests={{.RepoDigests}} bytes={{.Size}} criada={{.Created}}'
echo "== versão do vLLM"
docker run --rm --entrypoint python3 "$IMAGEM" -c "import vllm; print(vllm.__version__)" 2>/dev/null | tail -1

baixar() {
  echo "== baixando pesos de $1 $(date -u +%H:%M:%S)"
  docker run --rm --entrypoint python3 -v /dados/hf:/root/.cache/huggingface "$IMAGEM" \
    -c "from huggingface_hub import snapshot_download; print('pasta:', snapshot_download('$1'))" 2>&1 | tail -2
  echo "== fim de $1 $(date -u +%H:%M:%S)"
}

# Só o modelo que vai ser medido agora. O de 9B só é baixado se o de 4B
# justificar, para não pagar download do que pode não ser usado.
baixar "Qwen/Qwen3.5-4B"
echo "== livre depois do 4B: $(livre_gb) GB"

echo "== o que ficou no disco"
du -sh /dados/hf/hub/models--* 2>/dev/null
for m in /dados/hf/hub/models--*; do
  echo "$(basename "$m") revisao=$(ls "$m/snapshots" 2>/dev/null | tr '\n' ' ')"
  cfg="$(ls "$m"/snapshots/*/config.json 2>/dev/null | head -1)"
  [ -n "$cfg" ] && python3 -c "import json,sys; c=json.load(open(sys.argv[1])); print('  tipo dos pesos:', c.get('torch_dtype') or c.get('dtype'), '| arquitetura:', c.get('architectures'))" "$cfg"
  ls -la "$m"/snapshots/*/ 2>/dev/null | grep -E "safetensors|gguf" | awk '{print "  ", $NF}'
done
echo "== disco depois"; df -h /

# A máquina é descartável. O que foi baixado vai para o depósito, para a próxima
# máquina não depender da internet nem desta zona.
ARTEFATOS="gs://sanduleak-exemplo-poc/artefatos"
echo "== guardando a imagem do vLLM no depósito $(date -u +%H:%M:%S)"
docker save "$IMAGEM" | gcloud storage cp - "$ARTEFATOS/conteineres/vllm-openai.tar" 2>&1 | tail -1
for m in /dados/hf/hub/models--*; do
  nome="$(basename "$m")"
  echo "== guardando os pesos $nome $(date -u +%H:%M:%S)"
  tar -C /dados/hf/hub -cf - "$nome" | gcloud storage cp - "$ARTEFATOS/pesos/$nome.tar" 2>&1 | tail -1
done
{
  echo "guardado_em=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  docker image inspect "$IMAGEM" --format 'imagem={{index .RepoTags 0}} id={{.Id}} digests={{.RepoDigests}}'
  for m in /dados/hf/hub/models--*; do echo "pesos=$(basename "$m") revisao=$(ls "$m/snapshots" | tr '\n' ' ')"; done
} > /tmp/artefatos.txt
gcloud storage cp /tmp/artefatos.txt "$ARTEFATOS/LEIA.txt" >/dev/null 2>&1
echo "== fim $(date -u +%H:%M:%S). No depósito:"; gcloud storage ls -l "$ARTEFATOS/**" 2>&1 | tail -8
