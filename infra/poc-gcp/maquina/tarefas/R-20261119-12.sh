#!/bin/bash
# Rodada R-20261119-12: servidor vLLM, modelo de 4B com pesos originais, quente, ate 32 paginas ao mesmo tempo (o lote tem 21, entao todas de uma vez), pedido v1; compara com a R-20261119-11, mudando so o paralelismo
export RODADA="R-20261119-12" LOTE="L-20261119-01" SERVIDOR="vllm" MODELO="Qwen/Qwen3.5-4B" PARALELO="32" FRIO="0" CONTEXTO="16384" PEDIDO="v1"
export PRECO="0.71" FONTE_PRECO="agregadores de preco, lista sob demanda em us-central1, meados de 2026, nao conferido na tabela oficial"
export OBSERVACAO="servidor vLLM, modelo de 4B com pesos originais, quente, ate 32 paginas ao mesmo tempo (o lote tem 21, entao todas de uma vez), pedido v1; compara com a R-20261119-11, mudando so o paralelismo"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada.sh /dados/rodar-rodada.sh >/dev/null 2>&1
bash /dados/rodar-rodada.sh

