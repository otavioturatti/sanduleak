#!/bin/bash
# Rodada R-20261119-22: lote dificil (escaneado_forte), servidor Ollama, modelo de 4B em 4 bits, 16 paginas ao mesmo tempo
export RODADA="R-20261119-22" LOTE="L-20261119-03" SERVIDOR="ollama" MODELO="qwen3.5:4b" PARALELO="16" FRIO="0" CONTEXTO="16384" PEDIDO="v1"
export PRECO="0.71" FONTE_PRECO="agregadores de preco, lista sob demanda em us-central1, meados de 2026, nao conferido na tabela oficial"
export OBSERVACAO="lote dificil, condicao escaneado_forte: servidor Ollama, modelo de 4B em 4 bits, quente, 16 paginas ao mesmo tempo, pedido v1; compara com a R-20261119-08, mudando so o lote (mesmos laudos, outra condicao de imagem); servidor reaproveitado entre rodadas da mesma serie"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada-v2.sh /dados/rodar-rodada-v2.sh >/dev/null 2>&1
bash /dados/rodar-rodada-v2.sh
