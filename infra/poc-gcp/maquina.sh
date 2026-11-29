#!/usr/bin/env bash
# Liga, desliga e lista máquinas com GPU da prova de conceito. Várias podem
# existir ao mesmo tempo: cada uma tem o próprio estado e, se quiser, a própria
# fila de tarefas.
#
#   ./maquina.sh ligar NOME      cria a máquina na primeira zona que tiver placa
#   ./maquina.sh desligar NOME   apaga a máquina e o disco dela
#   ./maquina.sh listar          mostra as máquinas que existem na nuvem
#
# Opções do "ligar", por variável de ambiente:
#   FILA           fila de tarefas da máquina (tarefas/<fila>/). Vazio = fila geral
#   TIPO           tipo de máquina (padrão g2-standard-4, com uma placa L4)
#   ZONAS          zonas a tentar, em ordem. Podem ser de regiões diferentes, desde
#                  que a região tenha a sub-preparo (us-central1, us-east1 e us-west1)
#   VOLTAS, ESPERA quantas voltas pelas zonas, e segundos entre voltas
#   PRAZO_MINUTOS  prazo de vida (padrão 105)
#   DISCO_GB, DISCO_TIPO   disco (padrão 250 GB pd-ssd)
#   ANINHADA       1 liga a virtualização aninhada (só para o teste da caixa isolada)
#   ETIQUETAS      etiqueta de rede, uma só: telas, caixa ou leitura (teste do módulo)
#
# Exemplos:
#   FILA=dificil ./maquina.sh ligar gpu-b
#   TIPO=a2-highgpu-1g ZONAS="us-central1-a us-central1-b us-central1-c us-central1-f" ./maquina.sh ligar gpu-a100
#
# Travas: o projeto tem cota de 4 placas no total, toda máquina nasce com prazo
# de vida, e o plano é conferido antes de aplicar (ligar só cria; desligar só
# apaga a própria máquina). A saída para a internet (NAT) é do código principal:
# quem precisa baixar algo liga o NAT por lá.
set -uo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"
ACAO="${1:-}"
NOME="${2:-}"

tofu_da_maquina() { TOFU_PASTA="$AQUI/tofu-maquina" TOFU_ESTADO="maquina-$NOME" "$AQUI/tofu/tofu-poc.sh" "$@"; }

confere_nome() {
  case "$NOME" in
    ""|*[!a-z0-9-]*|-*) echo "Uso: ./maquina.sh $ACAO NOME   (letras minúsculas, números e hífen)"; exit 2 ;;
  esac
}

# ETIQUETAS vira -var 'etiquetas=["telas"]', conferida antes de qualquer chamada
# ao tofu. O texto do usuário nunca vira código (sem eval): só passam letras
# minúsculas e espaços, no máximo uma palavra (decisão R35: uma máquina "caixa"
# que também fosse "telas" alcançaria a leitura), e ela precisa ser telas, caixa
# ou leitura.
confere_etiquetas() {
  local pedidas=() etiqueta lista=""
  case "${ETIQUETAS:-}" in
    *[!a-z\ ]*) echo "RECUSADO: ETIQUETAS aceita só um destes nomes: telas, caixa ou leitura."; exit 2 ;;
  esac
  read -r -a pedidas <<< "${ETIQUETAS:-}"
  if [ "${#pedidas[@]}" -gt 1 ]; then
    echo "RECUSADO: no máximo uma etiqueta por máquina. Use só uma: telas, caixa ou leitura."; exit 2
  fi
  for etiqueta in ${pedidas[@]+"${pedidas[@]}"}; do
    case "$etiqueta" in
      telas|caixa|leitura) lista="\"$etiqueta\"" ;;
      *) echo "RECUSADO: etiqueta '$etiqueta' fora da lista. Use só uma: telas, caixa ou leitura."; exit 2 ;;
    esac
  done
  if [ -n "$lista" ]; then
    VARS+=(-var "etiquetas=[$lista]")
  fi
}

case "$ACAO" in
  listar)
    CLOUDSDK_CONFIG="C:/.sanduleak-poc/gcloud" CLOUDSDK_CORE_DISABLE_PROMPTS=1 gcloud compute instances list \
      --project sanduleak-exemplo \
      --format="table(name,zone.basename(),status,machineType.basename(),labels.fila,creationTimestamp.date('%H:%M',tz='America/Sao_Paulo'):label=CRIADA)"
    echo "estados locais: $(ls C:/.sanduleak-poc/estado/ 2>/dev/null | grep -E '^maquina-.*\.tfstate$' | sed 's/^maquina-//; s/\.tfstate$//' | tr '\n' ' ')"
    ;;

  ligar)
    confere_nome
    ZONAS="${ZONAS:-us-central1-c us-central1-a us-central1-b}"
    VOLTAS="${VOLTAS:-1}"
    ESPERA="${ESPERA:-60}"
    PLANO="C:/.sanduleak-poc/estado/maquina-$NOME.plano"
    VARS=(-var "nome=$NOME" -var "fila=${FILA:-}")
    [ -n "${TIPO:-}" ] && VARS+=(-var "tipo=$TIPO")
    [ -n "${PRAZO_MINUTOS:-}" ] && VARS+=(-var "prazo_minutos=$PRAZO_MINUTOS")
    [ -n "${DISCO_GB:-}" ] && VARS+=(-var "disco_gb=$DISCO_GB")
    [ -n "${DISCO_TIPO:-}" ] && VARS+=(-var "disco_tipo=$DISCO_TIPO")
    [ "${ANINHADA:-}" = "1" ] && VARS+=(-var "virtualizacao_aninhada=true")
    confere_etiquetas

    tofu_da_maquina init -input=false -no-color >/dev/null 2>&1 || { tofu_da_maquina init -input=false -no-color 2>&1 | tail -n 15; echo "ERRO na inicialização. Parei."; exit 2; }
    for volta in $(seq 1 "$VOLTAS"); do
      for zona in $ZONAS; do
        echo "== $(date +%H:%M:%S) $NOME: tentando $zona (volta $volta de $VOLTAS)"
        # A região sai da zona (us-east1-b fica em us-east1). Fora da região principal,
        # a zona só serve se a sub-preparo de lá existir (variável regioes_extras do código principal).
        saida="$(tofu_da_maquina plan -no-color -input=false "${VARS[@]}" -var "zona=$zona" -var "regiao=${zona%-*}" -out="$PLANO" 2>&1)" || {
          echo "$saida" | tail -n 25; echo "ERRO no plano. Parei."; exit 2
        }
        resumo="$(echo "$saida" | grep -E '^Plan:|^No changes' | head -n 1)"
        case "$resumo" in
          "No changes"*) echo "Nada a criar: a máquina $NOME já existe."; exit 0 ;;
          "Plan: 1 to add, 0 to change, 0 to destroy.") ;;
          *) echo "   $resumo"; echo "RECUSADO: o plano faz mais do que criar uma máquina. Rode o plano à mão e leia antes."; exit 2 ;;
        esac
        saida="$(tofu_da_maquina apply -no-color -input=false "$PLANO" 2>&1)"
        codigo=$?
        if [ "$codigo" -eq 0 ]; then
          echo "LIGADA: $NOME em $zona, às $(date +%H:%M:%S), fila '${FILA:-geral}'"
          exit 0
        fi
        if echo "$saida" | grep -qiE "ZONE_RESOURCE_POOL_EXHAUSTED|STOCKOUT|does not have enough resources|resource_availability"; then
          echo "   sem placa em $zona"; continue
        fi
        if echo "$saida" | grep -qiE "QUOTA_EXCEEDED|Quota .* exceeded"; then
          echo "$saida" | grep -iE "quota" | head -n 3
          echo "SEM COTA: o projeto já usa todas as placas que a cota permite. Parei."; exit 4
        fi
        echo "$saida" | tail -n 25; echo "ERRO que não é falta de placa. Parei."; exit 2
      done
      [ "$volta" -lt "$VOLTAS" ] && sleep "$ESPERA"
    done
    echo "SEM PLACA em nenhuma zona ($ZONAS), às $(date +%H:%M:%S)."
    exit 3
    ;;

  desligar)
    confere_nome
    if [ ! -f "C:/.sanduleak-poc/estado/maquina-$NOME.tfstate" ]; then
      echo "Não há estado da máquina $NOME. Nada a apagar por aqui. (As máquinas criadas pelo código principal saem pelo tofu/desligar-maquina.sh.)"
      exit 0
    fi
    PLANO="C:/.sanduleak-poc/estado/maquina-$NOME.plano"
    saida="$(tofu_da_maquina plan -destroy -no-color -input=false -var "nome=$NOME" -var "zona=us-central1-b" -out="$PLANO" 2>&1)" || {
      echo "$saida" | tail -n 25; echo "ERRO no plano. Parei."; exit 2
    }
    resumo="$(echo "$saida" | grep -E '^Plan:|^No changes' | head -n 1)"
    echo "$resumo"
    case "$resumo" in
      "No changes"*) echo "Nada a apagar."; exit 0 ;;
      "Plan: 0 to add, 0 to change, 1 to destroy.") ;;
      *) echo "RECUSADO: o plano faz mais do que apagar uma máquina. Rode o plano à mão e leia antes."; exit 2 ;;
    esac
    if ! echo "$saida" | grep -q "google_compute_instance.maquina will be destroyed"; then
      echo "RECUSADO: o que seria apagado não é a máquina."; exit 2
    fi
    tofu_da_maquina apply -no-color -input=false "$PLANO" 2>&1 | grep -E "Apply complete|Destroy complete|Error" | head -n 5
    ;;

  *)
    sed -n '2,25p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
