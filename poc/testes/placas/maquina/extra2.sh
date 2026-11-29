#!/usr/bin/env bash
# Fecha o máximo contínuo de uma placa: 8 por minuto passou e 10 falhou (degraus de
# 10 min). Aqui, 9 por minuto por 10 min nas duas placas ao mesmo tempo, com sementes
# diferentes (duas repetições). As duas na política fcfs, como no teste de capacidade.
set -u
cd /dados/codigo
ok() { python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$1/health',timeout=3)" 2>/dev/null; }
bash descer-vllm.sh 8000
bash subir-vllm.sh 0 8000
until ok 8000 && ok 8001; do sleep 5; done
echo "servidores prontos $(date -u +%FT%TZ)"
M=Qwen/Qwen3.5-4B; P=/dados/pacote; X=/dados/saida-extra; R=$X/rodadas
for s in 20261124 20261125; do mkdir -p "$R/R-20261124-5090-cap9-$s"; done
bash telemetria.sh iniciar
python3 carga.py --modo capacidade --pacote $P --modelo $M --url-laudos http://127.0.0.1:8000 --ritmos 9 \
  --degrau-min 10 --semente 20261124 --saida "$R/R-20261124-5090-cap9-20261124" --rodada R-20261124-5090-cap9-20261124 \
  > "$X/cap9-20261124.log" 2>&1 &
A=$!
python3 carga.py --modo capacidade --pacote $P --modelo $M --url-laudos http://127.0.0.1:8001 --ritmos 9 \
  --degrau-min 10 --semente 20261125 --saida "$R/R-20261124-5090-cap9-20261125" --rodada R-20261124-5090-cap9-20261125 \
  > "$X/cap9-20261125.log" 2>&1 &
B=$!
wait $A $B
bash telemetria.sh parar
echo "FIM_EXTRA2 $(date -u +%FT%TZ)"
