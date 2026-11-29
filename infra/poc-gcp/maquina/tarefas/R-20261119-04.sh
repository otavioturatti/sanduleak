#!/bin/bash
# Rodada R-20261119-04: modelo quente, uma pagina por vez, pedido v2 com resposta enxuta; compara com o cenario quente da R-20261119-01
export RODADA="R-20261119-04" LOTE="L-20261119-01" MODELO="qwen3.5:9b" PARALELO="1" FRIO="0" CONTEXTO="16384" PEDIDO="v2"
export PRECO="0.71" FONTE_PRECO="agregadores de preco, lista sob demanda em us-central1, meados de 2026, nao conferido na tabela oficial"
export OBSERVACAO="modelo quente, uma pagina por vez, pedido v2 com resposta enxuta; compara com o cenario quente da R-20261119-01"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada.sh /dados/rodar-rodada.sh >/dev/null 2>&1
bash /dados/rodar-rodada.sh
