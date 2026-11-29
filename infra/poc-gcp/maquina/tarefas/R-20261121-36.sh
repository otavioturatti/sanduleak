#!/bin/bash
# Rodada R-20261121-36: repeticao 2 de 3 do cenario da R-20261119-06, com as mesmas entradas
export RODADA="R-20261121-36" LOTE="L-20261119-01" SERVIDOR="ollama" MODELO="qwen3.5:4b" PARALELO="1" FRIO="1" CONTEXTO="16384" PEDIDO="v1"
export PRECO="0.71" FONTE_PRECO="agregadores de preco, lista sob demanda em us-central1, meados de 2026, nao conferido na tabela oficial"
export OBSERVACAO="repeticao 2 de 3 do cenario da R-20261119-06, com as mesmas entradas e outra maquina; o servidor sobe do zero nesta rodada; roteiro de rodada na versao 2; cenario original: modelo menor (4B): partida a frio e depois uma pagina por vez, pedido v1; compara com a R-20261119-01, mudando so o modelo"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada-v2.sh /dados/rodar-rodada-v2.sh >/dev/null 2>&1
bash /dados/rodar-rodada-v2.sh
