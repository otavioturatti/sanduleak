#!/usr/bin/env bash
# Laudos com páginas comuns (pedido do João em 24/11/2026): até aqui a capacidade foi
# medida com as 10 páginas mais cheias (16 a 24 exames por página). Aqui o laudo são as
# 10 primeiras páginas do lote antigo (L-20261119-01, cerca de 10 exames por página).
# Uma rodada do laudo sozinho em cada placa, depois capacidade por 10 min, a 12 por
# minuto na placa 1 e a 15 na placa 2, ao mesmo tempo (uma placa não atrapalha a outra).
set -u
cd /dados/codigo
ok() { python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$1/health',timeout=3)" 2>/dev/null; }
until ok 8000 && ok 8001; do sleep 5; done
M=Qwen/Qwen3.5-4B; P=/dados/pacote; X=/dados/saida-extra; R=$X/rodadas
bash telemetria.sh iniciar
for par in "8000 12 20261126" "8001 15 20261127"; do
  set -- $par
  mkdir -p "$R/R-20261124-5090-comum-$2"
  python3 carga.py --modo capacidade --pacote $P --modelo $M --url-laudos http://127.0.0.1:$1 --ritmos $2 \
    --degrau-min 10 --semente $3 --conjunto-laudo ponte --paginas-por-laudo 10 \
    --saida "$R/R-20261124-5090-comum-$2" --rodada R-20261124-5090-comum-$2 > "$X/comum-$2.log" 2>&1 &
done
wait
bash telemetria.sh parar
echo "FIM_EXTRA3 $(date -u +%FT%TZ)"
