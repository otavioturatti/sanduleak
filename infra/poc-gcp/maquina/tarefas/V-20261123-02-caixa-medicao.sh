#!/bin/bash
# Medição da partida da caixa isolada (rascunho de teste, descartável, 23/11/2026).
#
# Depende da sondagem (V-20261123-01), que deixa em /opt/caixa a raiz mínima, a imagem de
# contêiner, a imagem de disco, o Firecracker e os dois lotes. Roda três passadas completas
# de cada lote nos três arranjos (processo comum, contêiner sem rede e máquina virtual leve
# sem rede), sempre com um ambiente novo por documento, e devolve o registro no depósito.
DEPOSITO="gs://sanduleak-exemplo-poc"
BASE=/opt/caixa
CONSOLE="${CONSOLE:-sem_serial}"
[ -x "$BASE/firecracker" ] && [ -f "$BASE/raiz.ext4" ] || { echo "PARADO: a sondagem não deixou a caixa montada"; exit 1; }
gcloud storage cp "$DEPOSITO/codigo/caixa/medir_partida.py" "$BASE/codigo/medir_partida.py" >/dev/null 2>&1
sed -i 's/\r$//' "$BASE/codigo/medir_partida.py"
sha256sum "$BASE/codigo/medir_partida.py" "$BASE/raiz.ext4" "$BASE/artefatos/vmlinux-6.1.188" "$BASE/firecracker"
echo "carga antes: $(cat /proc/loadavg)"
echo "== medição, console da máquina virtual leve: $CONSOLE, início $(date -u +%H:%M:%S)"
python3 "$BASE/codigo/medir_partida.py" --base "$BASE" --passadas 3 --console "$CONSOLE" \
  --lote "L-20261121-04=$BASE/lotes/L-20261121-04" --lote "L-20261121-01=$BASE/lotes/L-20261121-01" \
  --saida "$BASE/partida-da-caixa.json"
echo "medição terminou com código $?, fim $(date -u +%H:%M:%S)"
echo "carga depois: $(cat /proc/loadavg)"
gcloud storage cp "$BASE/partida-da-caixa.json" "$DEPOSITO/saidas/caixa/partida_da_caixa/V-20261123-02-partida-da-caixa.json" >/dev/null 2>&1 \
  && echo "registro guardado no depósito" || echo "FALHA ao guardar o registro"
