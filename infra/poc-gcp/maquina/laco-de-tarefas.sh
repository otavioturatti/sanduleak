#!/bin/bash
# Script de inicialização da máquina de preparo.
#
# A máquina não tem endereço público nem acesso por SSH. Ela busca tarefas
# (scripts .sh) numa pasta do depósito do projeto, executa cada uma uma única
# vez e devolve a saída em outra pasta. Só é usado na fase de preparo e nos
# testes com dados sintéticos.
#
# A marca de "tarefa já feita" fica no depósito, e não no disco: a máquina é
# descartável, e uma máquina nova não pode repetir o que outra já fez. A marca é
# gravada antes de rodar. Tarefa interrompida não roda de novo sozinha: para
# repetir, apague a marca dela no depósito.
#
# Várias máquinas podem trabalhar ao mesmo tempo, cada uma na sua fila. A fila
# vem do atributo "fila" da máquina:
#   sem fila:   tarefas/        feitas/        saidas/         (fila geral)
#   fila "x":   tarefas/x/      feitas/x/      saidas/x/
# Duas máquinas na mesma fila poderiam pegar a mesma tarefa. Uma fila, uma máquina.
DEPOSITO="gs://sanduleak-exemplo-poc"
BASE="/opt/poc"
mkdir -p "$BASE/saidas"

FILA="$(curl -sf -H 'Metadata-Flavor: Google' 'http://metadata.google.internal/computeMetadata/v1/instance/attributes/fila' 2>/dev/null)"
case "$FILA" in *[!a-z0-9-]*) FILA="" ;; esac
SUFIXO="${FILA:+/$FILA}"
echo "laço de tarefas: fila '${FILA:-geral}'"

while true; do
  feitas="$(gcloud storage ls "$DEPOSITO/feitas$SUFIXO/" 2>/dev/null | sed 's#.*/##')"
  for caminho in $(gcloud storage ls "$DEPOSITO/tarefas$SUFIXO/*.sh" 2>/dev/null | sort); do
    nome="$(basename "$caminho" .sh)"
    echo "$feitas" | grep -qxF "$nome" && continue
    gcloud storage cp "$caminho" "$BASE/$nome.sh" >/dev/null 2>&1 || continue
    # Sem conseguir gravar a marca, a tarefa não roda.
    echo "$(hostname) $(date -u +%Y-%m-%dT%H:%M:%SZ)" | gcloud storage cp - "$DEPOSITO/feitas$SUFIXO/$nome" >/dev/null 2>&1 || continue
    echo "inicio $(date -u +%H:%M:%S) maquina=$(hostname) fila=${FILA:-geral}" > "$BASE/saidas/$nome.log"
    bash "$BASE/$nome.sh" >> "$BASE/saidas/$nome.log" 2>&1
    codigo=$?
    echo "fim $(date -u +%H:%M:%S) saida=$codigo" >> "$BASE/saidas/$nome.log"
    gcloud storage cp "$BASE/saidas/$nome.log" "$DEPOSITO/saidas$SUFIXO/$nome.log" >/dev/null 2>&1
    # Volta a listar depois de cada tarefa, para enxergar as marcas novas.
    break
  done
  sleep 5
done
