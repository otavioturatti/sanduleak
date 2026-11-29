#!/bin/bash
# Rodada R-20261119-06: modelo menor (4B): partida a frio e depois uma pagina por vez, pedido v1; compara com a R-20261119-01, mudando so o modelo
export RODADA="R-20261119-06" LOTE="L-20261119-01" MODELO="qwen3.5:4b" PARALELO="1" FRIO="1" CONTEXTO="16384" PEDIDO="v1"
export PRECO="0.71" FONTE_PRECO="agregadores de preco, lista sob demanda em us-central1, meados de 2026, nao conferido na tabela oficial"
export OBSERVACAO="modelo menor (4B): partida a frio e depois uma pagina por vez, pedido v1; compara com a R-20261119-01, mudando so o modelo"
# Baixa o modelo antes, se ainda não estiver no disco.
docker exec ollama ollama list 2>/dev/null | grep -q "^$MODELO " || docker exec ollama ollama pull "$MODELO" >/tmp/pull.log 2>&1 || { echo "FALHA ao baixar $MODELO"; tr '\r' '\n' </tmp/pull.log | tail -2; exit 1; }
docker exec ollama ollama list
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada.sh /dados/rodar-rodada.sh >/dev/null 2>&1
bash /dados/rodar-rodada.sh
