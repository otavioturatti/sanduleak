#!/usr/bin/env bash
# Encerra uma sessão de preparo: apaga a máquina com GPU (e o disco dela) e
# desliga o NAT da sub-preparo.
#
# A máquina é descartável. Antes de rodar isto, confira que o que importa já
# está no depósito: registros das rodadas, saídas das tarefas e, se algo novo
# foi baixado, os artefatos (contêineres e pesos).
#
# O script gera o plano, confere que o plano só apaga a máquina e o NAT (não
# cria nem altera nada) e aplica.
#
# Uso:
#   ./desligar-maquina.sh
#   MANTER_NAT=1 ./desligar-maquina.sh     (apaga só a máquina)
set -uo pipefail
cd "$(dirname "$0")"

PLANO="C:/.sanduleak-poc/estado/desliga-maquina.plano"
NAT="false"
[ "${MANTER_NAT:-0}" = "1" ] && NAT="true"

saida="$(./tofu-poc.sh plan -no-color -var maquina_gpu_ligada=false -var "nat_preparo_ligado=$NAT" -out="$PLANO" 2>&1)" || {
  echo "$saida" | tail -n 25
  echo "ERRO no plano. Parei."
  exit 2
}
resumo="$(echo "$saida" | grep -E '^Plan:|^No changes' | head -n 1)"
echo "$resumo"
echo "$saida" | grep -E "will be destroyed|will be created|will be updated|must be replaced"
case "$resumo" in
  "No changes"*)
    echo "Nada a apagar."
    exit 0
    ;;
  "Plan: 0 to add, 0 to change, "*) ;;
  *)
    echo "RECUSADO: o plano faz mais do que apagar. Rode o plano à mão e leia antes."
    exit 2
    ;;
esac
if echo "$saida" | grep -E "will be destroyed" | grep -vqE "google_compute_instance\.gpu\[0\]|google_compute_router_nat\.preparo\[0\]"; then
  echo "RECUSADO: o plano apagaria algo além da máquina e do NAT."
  exit 2
fi

./tofu-poc.sh apply -no-color "$PLANO" 2>&1 | grep -E "Apply complete|Error" | head -n 5
