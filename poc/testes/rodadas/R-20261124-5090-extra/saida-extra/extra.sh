#!/usr/bin/env bash
# Medidas extras de 24/11/2026, depois do rodar.sh: a capacidade de 12 laudos por
# minuto passou em degrau de 3 min, mas falhou em 10 min. Aqui:
#   placa 1 (8000, prioridade): fila com prioridade a 6 laudos por minuto, 10 min;
#   placa 2 (8001, fcfs): capacidade contínua, degraus de 10 min a 8 e 10 por minuto;
#   depois, na placa 2: laudos chegando juntos (rajada.py).
# As duas primeiras rodam ao mesmo tempo: no passo 5 o mesmo sorteio deu tempos
# idênticos com e sem a outra placa trabalhando.
set -u
cd /dados/codigo
ok() { python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$1/health',timeout=3)" 2>/dev/null; }
until ok 8000 && ok 8001; do sleep 5; done
echo "servidores prontos $(date -u +%FT%TZ)"
M=Qwen/Qwen3.5-4B; P=/dados/pacote; X=/dados/saida-extra; R=$X/rodadas
mkdir -p "$R/R-20261124-5090-prioridade6" "$R/R-20261124-5090-capacidade10"
bash telemetria.sh iniciar
python3 carga.py --modo fila-prioridade --pacote $P --modelo $M --url-laudos http://127.0.0.1:8000 \
  --url-pasta http://127.0.0.1:8000 --ritmo 6 --duracao-min 10 --semente 20261123 --prioridade-laudo 0 \
  --prioridade-pasta 10 --paralelo-pasta 32 --repetir-pasta --saida "$R/R-20261124-5090-prioridade6" \
  --rodada R-20261124-5090-prioridade6 > "$X/prioridade6.log" 2>&1 &
A=$!
python3 carga.py --modo capacidade --pacote $P --modelo $M --url-laudos http://127.0.0.1:8001 \
  --ritmos 8,10 --degrau-min 10 --semente 20261123 --saida "$R/R-20261124-5090-capacidade10" \
  --rodada R-20261124-5090-capacidade10 > "$X/capacidade10.log" 2>&1 &
B=$!
wait $A $B
echo "fila e capacidade terminaram $(date -u +%FT%TZ)"
python3 rajada.py http://127.0.0.1:8001 $M "$X/rajada.json" > "$X/rajada.log" 2>&1
bash telemetria.sh parar
echo "FIM_EXTRA $(date -u +%FT%TZ)"
