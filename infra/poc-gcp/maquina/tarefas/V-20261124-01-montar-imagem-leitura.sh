#!/bin/bash
# Monta a imagem do serviço de leitura 0.1.0 (Tarefa 8 do plano da leitura). Máquina de preparo, fila leitura-imagem, com o NAT da faixa de preparo ligado só durante esta sessão.
export VERSAO_LEITURA="0.1.0"
mkdir -p /dados && gcloud storage cp gs://sanduleak-exemplo-poc/codigo/montar-imagem-leitura.sh /dados/montar-imagem-leitura.sh >/dev/null 2>&1 || { echo "PARADO: não trouxe codigo/montar-imagem-leitura.sh do depósito"; echo "LEMBRETE para o coordenador: apagar esta máquina e desligar o NAT da faixa de preparo pelo código."; exit 1; }
bash /dados/montar-imagem-leitura.sh
