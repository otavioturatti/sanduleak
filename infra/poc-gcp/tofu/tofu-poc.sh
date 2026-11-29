#!/usr/bin/env bash
# Envoltório do OpenTofu para a prova de conceito.
#
# Faz o OpenTofu enxergar só a chave da conta de serviço poc-operador e só o
# projeto sanduleak-exemplo. Nenhuma credencial padrão da máquina é usada: as
# variáveis de ambiente que poderiam apontar para outra conta são apagadas
# antes da chamada, e a chave é conferida antes de qualquer comando.
#
# O estado fica fora do repositório, em C:/.sanduleak-poc/estado. Os arquivos
# de trabalho do OpenTofu (provedores baixados) ficam em C:/.sanduleak-poc/tofu-dados,
# para não encher a pasta sincronizada.
#
# Uso:
#   ./tofu-poc.sh init
#   ./tofu-poc.sh validate
#   ./tofu-poc.sh plan
#   ./tofu-poc.sh plan -var nat_preparo_ligado=true -var maquina_gpu_ligada=true
set -euo pipefail

PROJETO="sanduleak-exemplo"
CHAVE="C:/.sanduleak-poc/poc-operador.json"
PASTA_ESTADO="C:/.sanduleak-poc/estado"
# Por padrão atua no código principal, nesta pasta, com o estado poc-gcp. O
# maquina.sh usa as duas variáveis abaixo para apontar para o código de uma
# máquina avulsa (../tofu-maquina), com um estado por máquina.
NOME_ESTADO="${TOFU_ESTADO:-poc-gcp}"
case "$NOME_ESTADO" in
  *[!a-z0-9-]*|"") echo "RECUSADO: nome de estado inválido: '$NOME_ESTADO'." >&2; exit 2 ;;
esac
ESTADO="$PASTA_ESTADO/$NOME_ESTADO.tfstate"
PASTA_DADOS="C:/.sanduleak-poc/tofu-dados${TOFU_ESTADO:+-$TOFU_ESTADO}"
TOFU_WINGET="/c/Users/dumdu/AppData/Local/Microsoft/WinGet/Packages/OpenTofu.Tofu_Microsoft.Winget.Source_8wekyb3d8bbwe/tofu.exe"

if command -v tofu >/dev/null 2>&1; then
  TOFU="tofu"
else
  TOFU="$TOFU_WINGET"
fi

# Apaga tudo que o provedor do Google leria antes da variável abaixo, ou que
# trocaria a identidade, o projeto ou a cobrança por outro caminho.
unset GOOGLE_CREDENTIALS GOOGLE_CLOUD_KEYFILE_JSON GCLOUD_KEYFILE_JSON \
  GOOGLE_OAUTH_ACCESS_TOKEN GOOGLE_IMPERSONATE_SERVICE_ACCOUNT \
  GOOGLE_PROJECT GOOGLE_CLOUD_PROJECT GCLOUD_PROJECT CLOUDSDK_CORE_PROJECT \
  GOOGLE_BILLING_PROJECT GOOGLE_USER_PROJECT_OVERRIDE \
  GOOGLE_REGION GOOGLE_ZONE TF_VAR_projeto

if [ ! -f "$CHAVE" ]; then
  echo "RECUSADO: chave não encontrada em $CHAVE." >&2
  exit 2
fi

# Lê só o campo project_id da chave. Nada mais do arquivo é exibido.
projeto_da_chave="$(grep -o '"project_id"[[:space:]]*:[[:space:]]*"[^"]*"' "$CHAVE" \
  | head -n 1 | sed 's/.*"\([^"]*\)"$/\1/' || true)"
if [ "$projeto_da_chave" != "$PROJETO" ]; then
  echo "RECUSADO: a chave não pertence ao projeto $PROJETO (project_id lido: '$projeto_da_chave')." >&2
  exit 2
fi

export GOOGLE_APPLICATION_CREDENTIALS="$CHAVE"
export TF_VAR_projeto="$PROJETO"
export TF_DATA_DIR="$PASTA_DADOS"

cd "${TOFU_PASTA:-$(dirname "$0")}"
mkdir -p "$PASTA_ESTADO" "$PASTA_DADOS"
if [ -n "${TOFU_ESTADO:-}" ]; then
  # Estados avulsos dividem uma pasta de provedores já baixados, para não
  # baixar o provedor de novo a cada máquina.
  export TF_PLUGIN_CACHE_DIR="C:/.sanduleak-poc/tofu-plugins"
  mkdir -p "$TF_PLUGIN_CACHE_DIR"
fi

if [ "${1:-}" = "init" ]; then
  shift
  exec "$TOFU" init -backend-config="path=$ESTADO" "$@"
fi

exec "$TOFU" "$@"
