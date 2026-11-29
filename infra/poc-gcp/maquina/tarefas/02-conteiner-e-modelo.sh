#!/bin/bash
# Instala o suporte a contêiner com GPU, sobe o servidor de modelos e baixa o primeiro modelo.
export DEBIAN_FRONTEND=noninteractive
echo "== instalando docker"
if ! command -v docker >/dev/null 2>&1; then
  apt-get update -qq
  apt-get install -y -qq docker.io >/dev/null
fi
docker --version

echo "== suporte a GPU nos contêineres"
if ! dpkg -s nvidia-container-toolkit >/dev/null 2>&1; then
  curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
    | gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
    | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
    > /etc/apt/sources.list.d/nvidia-container-toolkit.list
  apt-get update -qq
  apt-get install -y -qq nvidia-container-toolkit >/dev/null
fi
nvidia-ctk runtime configure --runtime=docker >/dev/null 2>&1
systemctl restart docker
sleep 5
docker run --rm --gpus=all ubuntu:22.04 nvidia-smi --query-gpu=name --format=csv,noheader

echo "== servidor de modelos"
mkdir -p /dados/ollama
docker rm -f ollama >/dev/null 2>&1
docker run -d --gpus=all -v /dados/ollama:/root/.ollama -p 127.0.0.1:11434:11434 \
  --name ollama --restart unless-stopped ollama/ollama >/dev/null
sleep 10
docker exec ollama ollama --version

for modelo in qwen3.5:9b qwen3.5 qwen3-vl:8b qwen2.5vl:7b; do
  echo "tentando $modelo"
  if docker exec ollama ollama pull "$modelo" >/tmp/pull.log 2>&1; then
    echo "MODELO_OK=$modelo"
    break
  fi
  tr '\r' '\n' </tmp/pull.log | tail -2
done
echo "== modelos baixados"
docker exec ollama ollama list
echo "== disco"
df -h / | tail -1
