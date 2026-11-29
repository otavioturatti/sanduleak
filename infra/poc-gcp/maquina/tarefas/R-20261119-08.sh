#!/bin/bash
# Rodada R-20261119-08: modelo menor (4B), quente, 16 paginas ao mesmo tempo, pedido v1; compara com a R-20261119-07, mudando so o paralelismo
export RODADA="R-20261119-08" LOTE="L-20261119-01" MODELO="qwen3.5:4b" PARALELO="16" FRIO="0" CONTEXTO="16384" PEDIDO="v1"
export PRECO="0.71" FONTE_PRECO="agregadores de preco, lista sob demanda em us-central1, meados de 2026, nao conferido na tabela oficial"
export OBSERVACAO="modelo menor (4B): quente, 16 paginas ao mesmo tempo, pedido v1; compara com a R-20261119-07, mudando so o paralelismo"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada.sh /dados/rodar-rodada.sh >/dev/null 2>&1
bash /dados/rodar-rodada.sh
