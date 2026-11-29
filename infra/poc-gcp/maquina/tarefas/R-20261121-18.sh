#!/bin/bash
# Rodada R-20261121-18: laudos nunca vistos, foto ruim endireitada por codigo, servidor Ollama, modelo de 4B em 4 bits, 16 paginas ao mesmo tempo
export RODADA="R-20261121-18" LOTE="L-20261121-03" SERVIDOR="ollama" MODELO="qwen3.5:4b" PARALELO="16" FRIO="0" CONTEXTO="16384" PEDIDO="v1"
export PRECO="0.7068" FONTE_PRECO="catalogo oficial de precos do Google, sob demanda, g2-standard-4 com uma placa L4, lido em 21/11/2026 (mesmo preco em us-central1, us-east1 e us-west1)"
export OBSERVACAO="laudos que as regras de conferencia nunca viram (2 laboratorios e 4 criancas novos, criados as cegas), condicao: foto ruim endireitada por codigo; servidor Ollama, modelo de 4B em 4 bits, quente, 16 paginas ao mesmo tempo, pedido v1; regras e catalogo congelados antes de o lote existir; servidor reaproveitado da rodada anterior da mesma serie, com paginas novas para ele"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada-v2.sh /dados/rodar-rodada-v2.sh >/dev/null 2>&1
bash /dados/rodar-rodada-v2.sh
