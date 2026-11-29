#!/bin/bash
# Rodada R-20261121-342: pedido na versao 3 (data da coleta e de liberacao em campos separados), terceiro lote, foto ruim endireitada por codigo
export RODADA="R-20261121-342" LOTE="L-20261121-06" SERVIDOR="vllm" MODELO="Qwen/Qwen3.5-4B" PARALELO="16" FRIO="0" CONTEXTO="16384" PEDIDO="v3" LEITOR="codigo/ler_laudos_v3.py"
export PRECO="0.7068" FONTE_PRECO="catalogo oficial de precos do Google, sob demanda, g2-standard-4 com uma placa L4, lido em 21/11/2026 (mesmo preco em us-central1, us-east1 e us-west1)"
export OBSERVACAO="pedido na versao 3: igual a versao 1 nas linhas de resultado, e pede a data da coleta e a de liberacao em campos separados; terceiro lote as cegas, condicao: foto ruim endireitada por codigo; servidor vLLM, modelo de 4B com pesos originais, quente, 16 paginas ao mesmo tempo; compara com a R-20261121-312, mudando o pedido (o leitor muda junto: versao nova do programa, que so acrescenta o pedido v3 e corrige o registro do tipo dos pesos); servidor reaproveitado da rodada anterior, com paginas novas para ele"
gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada-v3.sh /dados/rodar-rodada-v3.sh >/dev/null 2>&1
bash /dados/rodar-rodada-v3.sh
