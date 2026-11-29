#!/bin/bash
# Rodada R-20261124-620: leitura pelo serviço com os quadros da caixa a 200 pontos por polegada, lote L-20261121-04 (PDF limpo), passada 2 de 3
export RODADA="R-20261124-620" LOTE="L-20261121-04" DPI="200" MODELO="Qwen/Qwen3.5-4B" PARALELO="16" CONTEXTO="16384" VERSAO_LEITURA="0.1.0" REINICIAR="1"
export PRECO="0.7068" FONTE_PRECO="catalogo oficial de precos do Google, sob demanda, g2-standard-4 com uma placa L4, lido em 21/11/2026 (mesmo preco em us-central1, us-east1 e us-west1)"
export OBSERVACAO="leitura pelo servico de leitura 0.1.0 (conteiner, o mesmo servico do produto, sem variavel de teste) com os quadros que a caixa gravou a 200 pontos por polegada; terceiro lote as cegas, condicao: PDF limpo; servidor vLLM, modelo de 4B com pesos originais, quente, 16 paginas ao mesmo tempo, pedido v3; compara com a R-20261124-520, mudando so a resolucao da caixa (a 200 pontos por polegada a pagina chega ao modelo reduzida a no maximo 1242 por 1757); passada 2 de 3 deste cenario; o vLLM sobe do zero nesta rodada"
mkdir -p /dados && gcloud storage cp gs://sanduleak-exemplo-poc/codigo/rodar-rodada-servico.sh /dados/rodar-rodada-servico.sh >/dev/null 2>&1 || { echo "PARADO: não trouxe codigo/rodar-rodada-servico.sh do depósito"; exit 1; }
bash /dados/rodar-rodada-servico.sh
