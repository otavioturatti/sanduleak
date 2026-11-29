#!/bin/bash
# Rodada R-20261119-09: servidor vLLM, modelo de 4B com pesos originais, partida a frio e uma pagina por vez, pedido v1; compara com a R-20261119-06, mudando o servidor e, junto, o formato dos pesos
export RODADA="R-20261119-09" LOTE="L-20261119-01" SERVIDOR="vllm" MODELO="Qwen/Qwen3.5-4B" PARALELO="1" FRIO="1" CONTEXTO="16384" PEDIDO="v1"
export PRECO="0.71" FONTE_PRECO="agregadores de preco, lista sob demanda em us-central1, meados de 2026, nao conferido na tabela oficial"
export OBSERVACAO="servidor vLLM, modelo de 4B com pesos originais, partida a frio e uma pagina por vez, pedido v1; compara com a R-20261119-06, mudando o servidor e, junto, o formato dos pesos"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada.sh /dados/rodar-rodada.sh >/dev/null 2>&1
bash /dados/rodar-rodada.sh

