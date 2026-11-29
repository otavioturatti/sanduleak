#!/bin/bash
# Rodada R-20261121-82: repeticao 3 de 3 do cenario da R-20261119-14, com as mesmas entradas
export RODADA="R-20261121-82" LOTE="L-20261119-03" SERVIDOR="vllm" MODELO="Qwen/Qwen3.5-4B" PARALELO="16" FRIO="0" CONTEXTO="16384" PEDIDO="v1"
export PRECO="0.71" FONTE_PRECO="agregadores de preco, lista sob demanda em us-central1, meados de 2026, nao conferido na tabela oficial"
export OBSERVACAO="repeticao 3 de 3 do cenario da R-20261119-14, com as mesmas entradas e outra maquina; servidor reaproveitado da rodada anterior da mesma serie, com paginas novas para ele; roteiro de rodada na versao 2; cenario original: lote dificil, condicao escaneado_forte: servidor vLLM, modelo de 4B com pesos originais, quente, 16 paginas ao mesmo tempo, pedido v1; compara com a R-20261119-11, mudando so o lote (mesmos laudos, outra condicao de imagem); servidor reaproveitado entre rodadas da mesma serie"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada-v2.sh /dados/rodar-rodada-v2.sh >/dev/null 2>&1
bash /dados/rodar-rodada-v2.sh
