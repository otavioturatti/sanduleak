#!/bin/bash
# Descobre onde o vLLM guardou os pesos de verdade. A cópia que foi para o
# depósito saiu com 10 MB: a pasta do modelo só tinha atalhos.
echo "== tamanho de cada pasta em /dados/hf"; du -sh /dados/hf/* /dados/hf/hub/* 2>/dev/null
echo "== blobs do modelo"; ls -la /dados/hf/hub/models--Qwen--Qwen3.5-4B/blobs | head -20
echo "== arquivos grandes em /dados/hf"; find /dados/hf -type f -size +50M -printf "%s %p\n" 2>/dev/null | sort -rn | head -20
echo "== atalhos que apontam para fora da pasta do modelo"; find /dados/hf/hub/models--Qwen--Qwen3.5-4B -type l -printf "%p -> %l\n" | head -20
echo "== disco"; df -h / | tail -1
