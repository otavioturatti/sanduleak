#!/bin/bash
# Confere a placa, sobe o servidor de modelos em contêiner e baixa o primeiro modelo.
for i in $(seq 1 90); do nvidia-smi >/dev/null 2>&1 && break; sleep 10; done
echo "== placa"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
echo "== docker"
docker --version
mkdir -p /dados/ollama
docker rm -f ollama >/dev/null 2>&1
docker run -d --gpus=all -v /dados/ollama:/root/.ollama -p 127.0.0.1:11434:11434 \
  --name ollama --restart unless-stopped ollama/ollama
sleep 10
echo "== servidor de modelos"
docker exec ollama ollama --version
for modelo in qwen3.5:9b qwen3.5 qwen3-vl:8b qwen2.5vl:7b; do
  echo "tentando $modelo"
  if docker exec ollama ollama pull "$modelo" >/tmp/pull.log 2>&1; then
    echo "MODELO_OK=$modelo"
    break
  fi
  tail -c 300 /tmp/pull.log | tr '\r' '\n' | tail -2
done
echo "== modelos baixados"
docker exec ollama ollama list
echo "== disco"
df -h / | tail -1
