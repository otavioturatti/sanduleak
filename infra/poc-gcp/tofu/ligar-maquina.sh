#!/usr/bin/env bash
# Liga uma sessão de preparo: o NAT da sub-preparo e a máquina com GPU, criada
# na primeira zona que tiver placa.
#
# A máquina é descartável e nasce da imagem base, então serve qualquer zona da
# região. Este script tenta uma zona por vez. Em cada tentativa ele gera o
# plano, confere que o plano só cria (não altera nem apaga nada) e aplica.
# Falta de placa numa zona não é erro: passa para a próxima.
#
# Uso:
#   ./ligar-maquina.sh
#   VOLTAS=20 ESPERA=90 ./ligar-maquina.sh        (insiste por mais tempo)
#   ZONAS="us-central1-a" ./ligar-maquina.sh      (força uma zona)
#   PRAZO_MINUTOS=180 ./ligar-maquina.sh          (prazo de vida maior)
#   TIPO=a2-highgpu-1g NOME=preparo-a100 ZONAS="us-central1-a us-central1-b us-central1-c us-central1-f" ./ligar-maquina.sh
#                                                 (placa A100 de 40 GB, cerca de cinco vezes o preço da L4)
#
# Sai com 0 se a máquina está ligada, 3 se nenhuma zona tinha placa, 2 em
# qualquer outro problema.
set -uo pipefail
cd "$(dirname "$0")"

ZONAS="${ZONAS:-us-central1-c us-central1-a us-central1-b}"
VOLTAS="${VOLTAS:-1}"
ESPERA="${ESPERA:-60}"
PLANO="C:/.sanduleak-poc/estado/liga-maquina.plano"
EXTRA=()
[ -n "${PRAZO_MINUTOS:-}" ] && EXTRA+=(-var "maquina_gpu_prazo_minutos=$PRAZO_MINUTOS")
# Outra placa: o tipo de máquina já traz a placa (g2 = L4, a2-highgpu-1g = A100 de 40 GB).
[ -n "${TIPO:-}" ] && EXTRA+=(-var "maquina_gpu_tipo=$TIPO")
[ -n "${NOME:-}" ] && EXTRA+=(-var "maquina_gpu_nome=$NOME")

for volta in $(seq 1 "$VOLTAS"); do
  for zona in $ZONAS; do
    echo "== $(date +%H:%M:%S) tentando $zona (volta $volta de $VOLTAS)"
    saida="$(./tofu-poc.sh plan -no-color -var-file=preparo-ligado.tfvars \
      -var "maquina_gpu_zona=$zona" "${EXTRA[@]}" -out="$PLANO" 2>&1)" || {
      echo "$saida" | tail -n 25
      echo "ERRO no plano. Parei."
      exit 2
    }
    resumo="$(echo "$saida" | grep -E '^Plan:|^No changes' | head -n 1)"
    echo "   $resumo"
    case "$resumo" in
      "No changes"*)
        echo "Nada a criar: a máquina já existe."
        exit 0
        ;;
      *"0 to change, 0 to destroy."*) ;;
      *)
        echo "RECUSADO: o plano faz mais do que criar. Rode o plano à mão e leia antes."
        exit 2
        ;;
    esac

    saida="$(./tofu-poc.sh apply -no-color "$PLANO" 2>&1)"
    codigo=$?
    if [ "$codigo" -eq 0 ]; then
      echo "$saida" | grep -E "Apply complete" | head -n 1
      echo "LIGADA em $zona às $(date +%H:%M:%S)"
      exit 0
    fi
    if echo "$saida" | grep -qiE "ZONE_RESOURCE_POOL_EXHAUSTED|STOCKOUT|does not have enough resources|resource_availability"; then
      echo "   sem placa em $zona"
      continue
    fi
    echo "$saida" | tail -n 25
    echo "ERRO que não é falta de placa. Parei."
    exit 2
  done
  [ "$volta" -lt "$VOLTAS" ] && sleep "$ESPERA"
done

echo "SEM PLACA em nenhuma zona ($ZONAS), às $(date +%H:%M:%S)."
exit 3
