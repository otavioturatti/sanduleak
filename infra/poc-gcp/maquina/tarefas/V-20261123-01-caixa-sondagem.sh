#!/bin/bash
# Sondagem do teste de partida da caixa isolada (rascunho de teste, descartável, 23/11/2026).
#
# Roda numa máquina sem placa, com virtualização aninhada, na fila "caixa". Não precisa
# de internet: o código, o Firecracker, o núcleo da caixa e os laudos sintéticos vêm do
# depósito. Diz o que a máquina tem, monta a raiz mínima, a imagem de contêiner e a imagem
# de disco, e roda um documento de cada lote em cada arranjo, falando tudo, para conferir
# que os três funcionam antes da medição.
DEPOSITO="gs://sanduleak-exemplo-poc"
BASE=/opt/caixa
mkdir -p "$BASE/codigo" "$BASE/artefatos" "$BASE/lotes/L-20261121-04" "$BASE/lotes/L-20261121-01"
meta() { curl -sf -H 'Metadata-Flavor: Google' "http://metadata.google.internal/computeMetadata/v1/instance/$1"; }

echo "== máquina"
echo "tipo: $(meta machine-type | sed 's#.*/##')  zona: $(meta zone | sed 's#.*/##')"
uname -a
. /etc/os-release; echo "sistema: $PRETTY_NAME"
echo "processadores: $(nproc)  memória: $(free -m | awk '/^Mem/ {print $2}') MB"
grep -m1 "model name" /proc/cpuinfo
echo "processadores com vmx: $(grep -cw vmx /proc/cpuinfo)"

echo "== kvm"
[ -e /dev/kvm ] || modprobe kvm_intel 2>&1
ls -la /dev/kvm 2>&1
lsmod | grep -E "^kvm" 2>&1

echo "== docker"
docker version --format 'servidor {{.Server.Version}}' 2>&1
docker info --format 'runtime padrão: {{.DefaultRuntime}}  armazenamento: {{.Driver}}' 2>&1

echo "== poppler"
pdftoppm -v 2>&1 | head -n 1
python3 --version 2>&1

echo "== trazendo código, artefatos e lotes do depósito"
gcloud storage cp "$DEPOSITO/codigo/caixa/*" "$BASE/codigo/" >/dev/null 2>&1 || echo "FALHA ao trazer o código"
gcloud storage cp "$DEPOSITO/artefatos/caixa/*" "$BASE/artefatos/" >/dev/null 2>&1 || echo "FALHA ao trazer os artefatos"
for lote in L-20261121-04 L-20261121-01; do
  gcloud storage cp "$DEPOSITO/entrada/$lote/*.pdf" "$BASE/lotes/$lote/" >/dev/null 2>&1 || echo "FALHA ao trazer o lote $lote"
  echo "lote $lote: $(ls "$BASE/lotes/$lote"/*.pdf | wc -l) laudos"
done
sed -i 's/\r$//' "$BASE"/codigo/*
ls -la "$BASE/codigo" "$BASE/artefatos"
echo "== somas dos artefatos"
( cd "$BASE/artefatos" && sha256sum * )

echo "== fontes dos PDFs (quantas não vêm embutidas)"
total=0; fora=0
for pdf in "$BASE"/lotes/*/*.pdf; do
  n="$(pdffonts "$pdf" 2>/dev/null | tail -n +3 | wc -l)"
  f="$(pdffonts "$pdf" 2>/dev/null | tail -n +3 | awk '$(NF-4)=="no"' | wc -l)"
  total=$((total + n)); fora=$((fora + f))
done
echo "fontes citadas: $total, não embutidas: $fora"
paginas() { for pdf in "$1"/*.pdf; do pdfinfo "$pdf" 2>/dev/null | awk '/^Pages/ {print $2}'; done | awk '{s+=$1} END {print s+0}'; }
echo "páginas: $(paginas "$BASE/lotes/L-20261121-04") no L-20261121-04, $(paginas "$BASE/lotes/L-20261121-01") no L-20261121-01"

echo "== montagem"
BASE="$BASE" bash "$BASE/codigo/montar_caixa.sh" || { echo "PARADO: a montagem falhou"; exit 1; }

echo "== sonda"
OPCOES=""
[ -e /dev/kvm ] || { echo "SEM /dev/kvm: a máquina virtual leve fica de fora"; OPCOES="--sem-microvm"; }
python3 "$BASE/codigo/medir_partida.py" --base "$BASE" --sonda $OPCOES \
  --lote "L-20261121-04=$BASE/lotes/L-20261121-04" --lote "L-20261121-01=$BASE/lotes/L-20261121-01" \
  --saida "$BASE/sonda.json"
echo "sonda terminou com código $?"
gcloud storage cp "$BASE/sonda.json" "$DEPOSITO/saidas/caixa/partida_da_caixa/sonda.json" >/dev/null 2>&1
echo "== fim da sondagem $(date -u +%H:%M:%S)"
