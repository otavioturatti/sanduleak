#!/usr/bin/env bash
# Envoltório do gcloud para a prova de conceito.
#
# Usa uma pasta de configuração própria, que só contém a conta de serviço do
# projeto da prova de conceito. A configuração padrão da máquina nunca é lida
# nem alterada, e esta conta não tem nenhum papel fora do projeto abaixo.
#
# Uso: ./gcloud-poc.sh compute instances list
set -euo pipefail

export CLOUDSDK_CONFIG="C:/.sanduleak-poc/gcloud"
export CLOUDSDK_CORE_PROJECT="sanduleak-exemplo"
export CLOUDSDK_CORE_DISABLE_PROMPTS=1
CONTA_ESPERADA="poc-operador@sanduleak-exemplo.iam.gserviceaccount.com"

# Recusa qualquer comando que aponte para outro projeto.
anterior=""
for arg in "$@"; do
  case "$arg" in
    --project=*) alvo="${arg#--project=}" ;;
    *) alvo="" ; [ "$anterior" = "--project" ] && alvo="$arg" ;;
  esac
  if [ -n "$alvo" ] && [ "$alvo" != "$CLOUDSDK_CORE_PROJECT" ]; then
    echo "RECUSADO: o comando aponta para o projeto '$alvo'." >&2
    exit 2
  fi
  anterior="$arg"
done

conta="$(gcloud config get-value account 2>/dev/null || true)"
if [ "$conta" != "$CONTA_ESPERADA" ]; then
  echo "RECUSADO: a conta ativa na pasta isolada é '$conta'." >&2
  exit 2
fi

exec gcloud "$@"
