#!/bin/bash
# Empacota o código do módulo de ingestão (Tarefa 11 do plano do módulo, 23/11/2026).
#
# Roda no computador do time (Git Bash no Windows ou bash no Linux). Uso:
#   bash infra/poc-gcp/maquina/empacotar-modulo.sh PASTA_DE_SAIDA
#
# PASTA_DE_SAIDA fica fora do repositório (uma pasta temporária): o tar nunca é versionado.
# Em ordem:
#   1. confere que todos os arquivos do pacote existem e que os roteiros, o Dockerfile e o
#      requisitos.txt têm fim de linha LF (com CRLF, como numa cópia vinda do Windows, o bash
#      da máquina não roda);
#   2. roda o --verificar na raiz do repositório e para se falhar (cifra e decifra em memória,
#      PNG e PDF de um quadro sintético);
#   3. monta PASTA_DE_SAIDA/codigo.tar, reprodutível (o mesmo código dá os mesmos bytes), com
#      ia/__init__.py, ia/comum/{__init__,pontos,ficticios}.py, ia/comum/ficticios.json,
#      ia/contrato/{__init__,esquema,acesso,impresso,conformidade}.py, de ia/modulo/ só os .py
#      (o serviço e os testes, onde fica o medidor da Tarefa 12) e os três arquivos do contêiner
#      (instalar.sh, conteiner/Dockerfile e conteiner/requisitos.txt), sem __pycache__, e o
#      registro do lote L-20261121-04 (o lote do teste na nuvem). Outro arquivo esquecido em
#      ia/modulo/ (um .env, um backup) fica fora, e o nome sai na linha "fora do pacote";
#   4. grava PASTA_DE_SAIDA/codigo.tar.sha256, no formato "<sha256>  codigo.tar".
# O impresso.py entra porque a consulta do módulo o importa (R22); sem ele a imagem não sobe.
#
# Não envia nada para a nuvem: quem envia é o coordenador, com o gcloud-poc.sh (os comandos
# saem no fim). Variável opcional: PYTHON (padrão python, ou python3 se não houver python).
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
  echo "uso: bash infra/poc-gcp/maquina/empacotar-modulo.sh PASTA_DE_SAIDA"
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
ARQUIVOS=(ia/__init__.py ia/comum/__init__.py ia/comum/pontos.py ia/comum/ficticios.py ia/comum/ficticios.json
  ia/contrato/__init__.py ia/contrato/esquema.py ia/contrato/acesso.py ia/contrato/impresso.py
  ia/contrato/conformidade.py)
# O registro do lote do teste na nuvem, nomeado: o medidor confere os laudos contra ele.
# Laudos fictícios, só identificadores e SHA-256.
ARQUIVOS+=(poc/testes/lotes/L-20261121-04.json)
# De ia/modulo/ só vai o que o módulo usa: todo .py e os três arquivos do contêiner, nomeados.
# Qualquer outra coisa esquecida na pasta (um .env, um backup, uma nota) nunca vai ao depósito.
DO_CONTEINER=(ia/modulo/instalar.sh ia/modulo/conteiner/Dockerfile ia/modulo/conteiner/requisitos.txt)
while IFS= read -r arquivo; do
  ARQUIVOS+=("$arquivo")
done < <(find ia/modulo -type f -name '*.py' ! -path '*/__pycache__/*' 2>/dev/null)
for necessario in ia/modulo/__main__.py ia/modulo/testes/medir_ponta_a_ponta.py "${DO_CONTEINER[@]}"; do
  ARQUIVOS+=("$necessario")
done
FORA="$(find ia/modulo -type f ! -name '*.py' ! -path '*/__pycache__/*' ! -path ia/modulo/instalar.sh \
  ! -path ia/modulo/conteiner/Dockerfile ! -path ia/modulo/conteiner/requisitos.txt 2>/dev/null | LC_ALL=C sort)"
if [ -n "$FORA" ]; then
  echo "fora do pacote: $(printf '%s\n' "$FORA" | tr '\n' ' ')"
fi
for arquivo in "${ARQUIVOS[@]}"; do
  [ -f "$arquivo" ] || parar "falta $arquivo"
  case "$arquivo" in
    *__pycache__*|*.pyc) parar "arquivo que não entra no pacote: $arquivo" ;;
    *.sh|*/Dockerfile|*/requisitos.txt)
      [ "$(tr -dc '\r' < "$arquivo" | wc -c | tr -d ' ')" = 0 ] \
        || parar "$arquivo tem fim de linha CRLF; converta para LF antes de empacotar" ;;
  esac
done

echo "== verificar"
VERIFICAR="$("$PYTHON" -X utf8 -m ia.modulo --verificar)" || parar "o --verificar falhou (motivo acima); nada foi empacotado"
echo "$VERIFICAR"
VERSAO="$(printf '%s' "$VERIFICAR" | "$PYTHON" -X utf8 -c 'import json, sys; print(json.load(sys.stdin)["modulo"])')"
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
if printf '%s\n' "$LISTA" | grep -E '__pycache__|\.pyc$|^ia/(caixa|leitura|simulador)/|^ia/(comum|contrato)/testes/|^/|\.\.' >/dev/null; then
  parar "o tar montado tem o que não devia: $(printf '%s\n' "$LISTA" | grep -E '__pycache__|\.pyc$|^ia/(caixa|leitura|simulador)/|testes/' | head -n 3)"
fi
mv "$SAIDA/codigo.tar.parcial" "$SAIDA/codigo.tar" || parar "não gravei codigo.tar"
SHA="$(sha256sum < "$SAIDA/codigo.tar" | awk '{print $1}')"
printf '%s  codigo.tar\n' "$SHA" > "$SAIDA/codigo.tar.sha256" || parar "não gravei codigo.tar.sha256"
printf '%s\n' "$LISTA"

echo "== pronto"
echo "codigo.tar: $SAIDA/codigo.tar ($(printf '%s\n' "$LISTA" | wc -l | tr -d ' ') arquivos, versão $VERSAO)"
echo "sha256: $SHA"
echo "Para enviar (coordenador, da raiz do repositório):"
echo "  infra/poc-gcp/gcloud-poc.sh storage cp --no-clobber \"$SAIDA/codigo.tar\" \"$SAIDA/codigo.tar.sha256\" gs://sanduleak-exemplo-poc/codigo/modulo/$VERSAO/"
echo "  infra/poc-gcp/gcloud-poc.sh storage cp infra/poc-gcp/maquina/montar-imagem-modulo.sh gs://sanduleak-exemplo-poc/codigo/"
