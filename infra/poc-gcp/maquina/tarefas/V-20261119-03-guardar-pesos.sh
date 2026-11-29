#!/bin/bash
# Guarda os pesos no depósito do jeito certo: a pasta hub inteira, porque os
# arquivos grandes ficam em hub/blobs, fora da pasta do modelo. Apaga a cópia
# antiga, que só tinha atalhos.
ARTEFATOS="gs://sanduleak-exemplo-poc/artefatos"
echo "== tamanho de /dados/hf/hub: $(du -sh /dados/hf/hub | cut -f1)"
echo "== enviando $(date -u +%H:%M:%S)"
tar -C /dados/hf -cf - hub | gcloud storage cp - "$ARTEFATOS/pesos/hf-hub.tar" 2>&1 | tail -1
gcloud storage rm "$ARTEFATOS/pesos/models--Qwen--Qwen3.5-4B.tar" 2>&1 | tail -1
{
  echo "guardado_em=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  docker image inspect vllm/vllm-openai:latest --format 'imagem={{index .RepoTags 0}} id={{.Id}} digests={{.RepoDigests}} arquivo=conteineres/vllm-openai.tar'
  echo "versao_vllm=0.34.0"
  for m in /dados/hf/hub/models--*; do echo "pesos=$(basename "$m") revisao=$(ls "$m/snapshots" | tr '\n' ' ') arquivo=pesos/hf-hub.tar (pasta hub inteira)"; done
} > /tmp/artefatos.txt
gcloud storage cp /tmp/artefatos.txt "$ARTEFATOS/LEIA.txt" >/dev/null 2>&1
echo "== fim $(date -u +%H:%M:%S). No depósito:"; gcloud storage ls -l "$ARTEFATOS/**" 2>&1 | tail -6
