#!/bin/bash
# Rodada R-20261121-92: repeticao 3 de 3 do cenario da R-20261121-01 (foto ruim endireitada), com as mesmas entradas
export RODADA="R-20261121-92" LOTE="L-20261119-06" SERVIDOR="vllm" MODELO="Qwen/Qwen3.5-4B" PARALELO="16" FRIO="0" CONTEXTO="16384" PEDIDO="v1" REINICIAR="1"
export PRECO="0.7068" FONTE_PRECO="catalogo oficial de precos do Google, sob demanda, g2-standard-4 com uma placa L4, lido em 21/11/2026 (mesmo preco em us-central1, us-east1 e us-west1)"
export OBSERVACAO="repeticao 3 de 3 do cenario da R-20261121-01: lote endireitado por codigo antes da leitura, condicao foto_forte_endireitada, quente, 16 paginas ao mesmo tempo, pedido v1; mesmas entradas, fora o preco por hora, agora o do catalogo oficial; o servidor sobe do zero nesta rodada, para nenhuma pagina chegar como ja vista"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada-v2.sh /dados/rodar-rodada-v2.sh >/dev/null 2>&1
bash /dados/rodar-rodada-v2.sh
