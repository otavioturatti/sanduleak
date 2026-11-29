#!/bin/bash
# Rodada R-20261121-05: lote endireitado (foto_forte_endireitada), servidor Ollama, modelo de 4B em 4 bits, 16 paginas ao mesmo tempo
export RODADA="R-20261121-05" LOTE="L-20261119-06" SERVIDOR="ollama" MODELO="qwen3.5:4b" PARALELO="16" FRIO="0" CONTEXTO="16384" PEDIDO="v1"
export PRECO="0.71" FONTE_PRECO="agregadores de preco, lista sob demanda em us-central1, meados de 2026, nao conferido na tabela oficial"
export OBSERVACAO="lote endireitado por codigo antes da leitura, condicao foto_forte_endireitada: servidor Ollama, modelo de 4B em 4 bits, quente, 16 paginas ao mesmo tempo, pedido v1; compara com a R-20261119-24, mudando so o lote (as mesmas fotos, agora endireitadas; a folha tambem passa a ocupar a imagem inteira, entao o texto chega de 20% a 30% maior); servidor reaproveitado entre rodadas da mesma serie"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada-v2.sh /dados/rodar-rodada-v2.sh >/dev/null 2>&1
bash /dados/rodar-rodada-v2.sh
