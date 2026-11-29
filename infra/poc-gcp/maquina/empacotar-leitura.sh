#!/bin/bash
# Empacota o código do serviço de leitura (Tarefa 8 do plano da leitura, 23/11/2026).
#
# Roda no computador do time (Git Bash no Windows ou bash no Linux). Uso:
#   bash infra/poc-gcp/maquina/empacotar-leitura.sh PASTA_DE_SAIDA
#
# PASTA_DE_SAIDA fica fora do repositório (uma pasta temporária): o tar nunca é versionado.
# Em ordem:
#   1. confere que todos os arquivos do pacote existem;
#   2. roda o --verificar na raiz do repositório e para se falhar (impressões dos
#      congelados e dos fixados, numpy, opencv e a página de teste);
#   3. monta PASTA_DE_SAIDA/codigo.tar, reprodutível (o mesmo código dá os mesmos bytes),
#      com ia/__init__.py, ia/comum/*.py, ia/leitura/*.py, ia/leitura/conteiner/, os quatro
#      arquivos de poc/testes/, o catálogo, poc/preparo/endireitar.py,
#      poc/testes/maquina/ler_pelo_servico.py e os registros dos lotes L-20261121-04, 05 e 06
#      (poc/testes/lotes/, que o cliente usa para conferir o manifesto dos quadros). Sem
#      __pycache__, sem .pyc e sem testes;
#   4. grava PASTA_DE_SAIDA/codigo.tar.sha256, no formato "<sha256>  codigo.tar".
#
# Não envia nada para a nuvem: quem envia é o coordenador, com o gcloud-poc.sh (os
# comandos saem no fim). Variável opcional: PYTHON (padrão python, ou python3 se não
# houver python).
set -uo pipefail

parar() {
  echo "PARADO: $*"
  exit 1
}

absoluto() {
  # Caminho absoluto, sem exigir que exista. No Git Bash, C:/... vira /c/..., como no pwd.
  local caminho="$1"
  if command -v cygpath >/dev/null 2>&1; then
    caminho="$(cygpath -u -- "$caminho")"
  fi
  realpath -m -- "$caminho"
}

if [ $# -ne 1 ] || [ -z "$1" ]; then
  echo "uso: bash infra/poc-gcp/maquina/empacotar-leitura.sh PASTA_DE_SAIDA"
  exit 2
fi
RAIZ="$(absoluto "$(dirname "$0")/../../..")" || parar "não achei a raiz do repositório"
SAIDA="$(absoluto "$1")" || parar "pasta de saída inválida: $1"
shopt -s nocasematch
case "$SAIDA/" in
  "$RAIZ"/*) parar "a pasta de saída ($SAIDA) fica dentro do repositório; use uma pasta temporária fora dele" ;;
esac
shopt -u nocasematch
cd "$RAIZ" || parar "não entrei em $RAIZ"

PYTHON="${PYTHON:-}"
if [ -z "$PYTHON" ]; then
  if command -v python >/dev/null 2>&1; then PYTHON=python; else PYTHON=python3; fi
fi

echo "== arquivos"
shopt -s nullglob
ARQUIVOS=(ia/__init__.py ia/comum/*.py ia/leitura/*.py)
shopt -u nullglob
while IFS= read -r arquivo; do
  ARQUIVOS+=("$arquivo")
done < <(find ia/leitura/conteiner -type f ! -path '*/__pycache__/*' ! -name '*.pyc' 2>/dev/null)
ARQUIVOS+=(poc/testes/conferir_leitura.py poc/testes/juntar_nomes.py poc/testes/medir.py
  poc/testes/conferir_datas.py poc/laudos-sinteticos/catalogo_exames.json poc/preparo/endireitar.py
  poc/testes/maquina/ler_pelo_servico.py)
# Registros dos três lotes das rodadas do serviço, nomeados um a um: o cliente confere o
# manifesto dos quadros contra eles. Laudos fictícios, só identificadores e SHA-256.
ARQUIVOS+=(poc/testes/lotes/L-20261121-04.json poc/testes/lotes/L-20261121-05.json
  poc/testes/lotes/L-20261121-06.json)
for necessario in ia/comum/pontos.py ia/leitura/__main__.py ia/leitura/servico.py \
  ia/leitura/conteiner/Dockerfile ia/leitura/conteiner/requisitos.txt; do
  ARQUIVOS+=("$necessario")
done
for arquivo in "${ARQUIVOS[@]}"; do
  [ -f "$arquivo" ] || parar "falta $arquivo"
  case "$arquivo" in
    *__pycache__*|*.pyc|ia/*/testes/*) parar "arquivo que não entra no pacote: $arquivo" ;;
  esac
done

echo "== verificar"
VERIFICAR="$("$PYTHON" -X utf8 -m ia.leitura --verificar)" || parar "o --verificar falhou (motivo acima); nada foi empacotado"
echo "$VERIFICAR"
VERSAO="$(printf '%s' "$VERIFICAR" | "$PYTHON" -X utf8 -c 'import json, sys; print(json.load(sys.stdin)["leitura"])')"
[[ "$VERSAO" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || parar "versão do código fora do formato: '$VERSAO'"

echo "== codigo.tar"
mkdir -p "$SAIDA" || parar "não criei $SAIDA"
rm -f "$SAIDA/codigo.tar" "$SAIDA/codigo.tar.sha256" "$SAIDA/codigo.tar.parcial"
# O tar vai para a saída padrão: no Git Bash, um nome com "C:" seria lido como máquina remota.
printf '%s\n' "${ARQUIVOS[@]}" | LC_ALL=C sort -u \
  | tar --sort=name --mtime='2026-11-23 00:00Z' --owner=0 --group=0 --numeric-owner \
      --mode='go-w,a+rX' --format=gnu --no-recursion -cf - -T - > "$SAIDA/codigo.tar.parcial" \
  || parar "o tar falhou"
LISTA="$(tar -tf - < "$SAIDA/codigo.tar.parcial")" || parar "o tar montado não abre"
if printf '%s\n' "$LISTA" | grep -E '__pycache__|\.pyc$|^ia/[^/]+/testes/|^/|\.\.' >/dev/null; then
  parar "o tar montado tem o que não devia: $(printf '%s\n' "$LISTA" | grep -E '__pycache__|\.pyc$|testes/' | head -n 3)"
fi
mv "$SAIDA/codigo.tar.parcial" "$SAIDA/codigo.tar" || parar "não gravei codigo.tar"
SHA="$(sha256sum < "$SAIDA/codigo.tar" | awk '{print $1}')"
printf '%s  codigo.tar\n' "$SHA" > "$SAIDA/codigo.tar.sha256" || parar "não gravei codigo.tar.sha256"
printf '%s\n' "$LISTA"

echo "== pronto"
echo "codigo.tar: $SAIDA/codigo.tar ($(printf '%s\n' "$LISTA" | wc -l | tr -d ' ') arquivos, versão $VERSAO)"
echo "sha256: $SHA"
echo "Para enviar (coordenador, da raiz do repositório):"
echo "  infra/poc-gcp/gcloud-poc.sh storage cp --no-clobber \"$SAIDA/codigo.tar\" \"$SAIDA/codigo.tar.sha256\" gs://sanduleak-exemplo-poc/codigo/leitura/$VERSAO/"
echo "  infra/poc-gcp/gcloud-poc.sh storage cp infra/poc-gcp/maquina/montar-imagem-leitura.sh gs://sanduleak-exemplo-poc/codigo/"
