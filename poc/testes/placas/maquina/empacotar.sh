#!/bin/bash
# Junta /dados/saida num .tar.gz pronto para scp, com a lista de SHA-256.
#
# Uso: empacotar.sh [--forcar] [nome]
#   nome      nome do pacote sem extensão (padrão: <PREFIXO ou saida>-<hora UTC>)
#   --forcar  empacota mesmo com servidor ou telemetria ainda gravando
#
# Produz, em /dados (fora de /dados/saida, para o pacote não conter a si mesmo):
#   <nome>.tar.gz          a pasta saida inteira, com saida/SHA256SUMS dentro
#   <nome>.tar.gz.sha256   o SHA-256 do próprio .tar.gz
# Na chegada, na máquina do time:
#   sha256sum -c <nome>.tar.gz.sha256
#   tar -xzf <nome>.tar.gz && (cd saida && sha256sum -c SHA256SUMS)
set -u -o pipefail
source "$(dirname "${BASH_SOURCE[0]}")/comum.sh"

FORCAR=0
NOME=""
for a in "$@"; do
  case "$a" in
    --forcar) FORCAR=1;;
    -*) echo "uso: empacotar.sh [--forcar] [nome]" >&2; exit 2;;
    *) NOME="$a";;
  esac
done
NOME="${NOME:-${PREFIXO:-saida}-$(marca_arquivo)}"
[ -d "$SAIDA" ] || { echo "FALHOU: $SAIDA não existe" >&2; exit 1; }

# Quem ainda escreve em /dados/saida muda os arquivos entre a lista e o pacote.
ATIVOS=""
for f in "$ESTADO"/vllm-*.pid "$ESTADO"/telemetria.pids; do
  [ -s "$f" ] || continue
  for p in $(cat "$f"); do
    vivo "$p" && ATIVOS="$ATIVOS $(basename "$f"):$p"
  done
done
if [ -n "$ATIVOS" ] && [ "$FORCAR" = 0 ]; then
  echo "FALHOU: ainda há processos gravando em $SAIDA:$ATIVOS" >&2
  echo "rode descer-vllm.sh 8000, descer-vllm.sh 8001 e telemetria.sh parar, ou use --forcar" >&2
  exit 1
fi

LISTA_TMP="$ESTADO/SHA256SUMS.tmp"
mkdir -p "$ESTADO"
( cd "$SAIDA" && find . -type f ! -path ./SHA256SUMS -print0 | sort -z | xargs -0 -r sha256sum ) > "$LISTA_TMP" \
  || { echo "FALHOU: não consegui calcular a lista de SHA-256" >&2; exit 1; }
mv "$LISTA_TMP" "$SAIDA/SHA256SUMS"

PACOTE_TAR="$DADOS/$NOME.tar.gz"
tar -C "$(dirname "$SAIDA")" -czf "$PACOTE_TAR" "$(basename "$SAIDA")" \
  || { echo "FALHOU: tar não terminou" >&2; exit 1; }
( cd "$DADOS" && sha256sum "$NOME.tar.gz" > "$NOME.tar.gz.sha256" )

echo "pacote: $PACOTE_TAR ($(du -h "$PACOTE_TAR" | cut -f1), $(grep -c . "$SAIDA/SHA256SUMS") arquivos na lista)"
echo "SHA-256: $(cut -d' ' -f1 "$DADOS/$NOME.tar.gz.sha256")"
echo "trazer: $PACOTE_TAR e $PACOTE_TAR.sha256"
echo "na chegada: sha256sum -c $NOME.tar.gz.sha256; tar -xzf $NOME.tar.gz; (cd saida && sha256sum -c SHA256SUMS)"
