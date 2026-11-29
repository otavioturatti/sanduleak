#!/bin/bash
# Rodada R-20261119-03: modelo quente, 8 paginas ao mesmo tempo
export RODADA="R-20261119-03" LOTE="L-20261119-01" MODELO="qwen3.5:9b" PARALELO="8" FRIO="0" CONTEXTO="16384"
export PRECO="0.71" FONTE_PRECO="agregadores de preco, lista sob demanda em us-central1, meados de 2026, nao conferido na tabela oficial"
export OBSERVACAO="modelo quente, 8 paginas ao mesmo tempo"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada.sh /dados/rodar-rodada.sh >/dev/null 2>&1
bash /dados/rodar-rodada.sh
