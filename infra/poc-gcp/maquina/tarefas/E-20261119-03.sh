#!/bin/bash
# Rodada E-20261119-03: exploratoria: primeiro contato com o servidor vLLM, modelo de 4B com pesos originais, partida a frio e uma pagina por vez, pedido v1
export RODADA="E-20261119-03" LOTE="L-20261119-01" SERVIDOR="vllm" MODELO="Qwen/Qwen3.5-4B" PARALELO="1" FRIO="1" CONTEXTO="16384" PEDIDO="v1"
export PRECO="0.71" FONTE_PRECO="agregadores de preco, lista sob demanda em us-central1, meados de 2026, nao conferido na tabela oficial"
export OBSERVACAO="exploratoria: primeiro contato com o servidor vLLM, modelo de 4B com pesos originais, partida a frio e uma pagina por vez, pedido v1"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada.sh /dados/rodar-rodada.sh >/dev/null 2>&1
bash /dados/rodar-rodada.sh
echo "== registro do servidor"; docker logs vllm 2>&1 | grep -iE "warn|error|thinking|pixel|max_model_len|cache|concurrency|version" | tail -40
echo "== placa"; nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv,noheader
