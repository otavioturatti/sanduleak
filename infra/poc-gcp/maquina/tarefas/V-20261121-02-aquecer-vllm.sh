#!/bin/bash
# Traz a imagem do vLLM e os pesos do modelo de 4B do deposito para o disco,
# para a primeira rodada nao esperar por isso. Nao le laudo nenhum.
ARTEFATOS="gs://sanduleak-exemplo-poc/artefatos"
mkdir -p /dados/hf
if [ -z "$(docker images -q vllm/vllm-openai:latest 2>/dev/null)" ]; then gcloud storage cat "$ARTEFATOS/conteineres/vllm-openai.tar" | docker load | tail -1; fi
if [ ! -d /dados/hf/hub/models--Qwen--Qwen3.5-4B ]; then gcloud storage cat "$ARTEFATOS/pesos/hf-hub.tar" | tar -C /dados/hf -xf -; fi
echo "pronto $(date -u +%H:%M:%S), pesos em disco: $(du -sh /dados/hf/hub | cut -f1)"
