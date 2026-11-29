# shellcheck shell=sh
# Copia programas do sistema para dentro de uma raiz nova, junto com as bibliotecas
# de que eles dependem. Usado pelas Tarefas 1, 12 e 14 do plano da caixa.
#
# Uso, de bash ou de dash:
#   . ia/caixa/montagem/copiar.sh
#   copiar_com_dependencias RAIZ PROGRAMA...
#
# RAIZ é o caminho absoluto de uma pasta que já existe (não pode ser /). Cada PROGRAMA
# é um nome, procurado nas pastas absolutas do PATH, ou um caminho absoluto. O programa
# vai para o mesmo caminho dentro de RAIZ (/usr/bin/dash vira RAIZ/usr/bin/dash),
# seguindo ligações simbólicas: o que chega à raiz é o arquivo de verdade, com o nome
# pedido. Cada biblioteca que o ldd lista vai do mesmo jeito, no caminho que o ldd
# mostra. Programa estático não tem biblioteca a copiar.
#
# Nenhum destino pode cair fora de RAIZ: se uma ligação já existente dentro de RAIZ
# apontar para fora, a cópia para com erro em vez de escrever no sistema.
#
# Devolve 0 quando copiou tudo; 1 quando falta programa, biblioteca ou a pasta RAIZ,
# ou quando um destino cairia fora de RAIZ; 2 quando o uso está errado. As mensagens
# vão para a saída de erros.

_copiar_achar_programa() {
  # Imprime o caminho absoluto do programa $1, procurando nas pastas absolutas do PATH
  # quando $1 é só um nome.
  local resto pasta
  case "$1" in
    /*)
      [ -f "$1" ] || return 1
      printf '%s\n' "$1"
      return 0
      ;;
    */* | '')
      return 1
      ;;
  esac
  resto="$PATH"
  while [ -n "$resto" ]; do
    pasta="${resto%%:*}"
    case "$resto" in
      *:*) resto="${resto#*:}" ;;
      *) resto="" ;;
    esac
    case "$pasta" in
      /*) ;;
      *) continue ;;
    esac
    if [ -f "$pasta/$1" ] && [ -x "$pasta/$1" ]; then
      printf '%s\n' "$pasta/$1"
      return 0
    fi
  done
  return 1
}

_copiar_bibliotecas() {
  # Imprime, uma por linha, as bibliotecas que o ldd lista para o programa $1. Uma
  # biblioteca que o ldd não acha sai como "FALTA:<nome>".
  ldd "$1" 2>/dev/null | awk '
    /=> not found/ { print "FALTA:" $1; next }
    $2 == "=>" && $3 ~ /^\// { print $3; next }
    $1 ~ /^\// { print $1 }'
}

_copiar_um_arquivo() {
  # _copiar_um_arquivo RAIZ_REAL ORIGEM: copia ORIGEM para o mesmo caminho dentro de
  # RAIZ_REAL, seguindo ligações, sem nunca escrever fora de RAIZ_REAL.
  local raiz origem pasta destino
  raiz="$1"
  origem="$2"
  pasta="${origem%/*}"
  destino="$(realpath -m -- "$raiz$pasta")" || return 1
  case "$destino" in
    "$raiz" | "$raiz"/*) ;;
    *)
      echo "copiar_com_dependencias: o destino de $origem cairia fora da raiz ($destino)" >&2
      return 1
      ;;
  esac
  mkdir -p -- "$destino" || return 1
  cp -L --remove-destination -- "$origem" "$destino/${origem##*/}" || return 1
}

copiar_com_dependencias() {
  local raiz programa caminho bibliotecas biblioteca
  if [ "$#" -lt 2 ]; then
    echo "uso: copiar_com_dependencias RAIZ PROGRAMA..." >&2
    return 2
  fi
  case "$1" in
    /*) ;;
    *)
      echo "copiar_com_dependencias: RAIZ precisa ser caminho absoluto: $1" >&2
      return 2
      ;;
  esac
  if [ ! -d "$1" ]; then
    echo "copiar_com_dependencias: a pasta RAIZ não existe: $1" >&2
    return 1
  fi
  raiz="$(realpath -e -- "$1")" || return 1
  if [ "$raiz" = / ]; then
    echo "copiar_com_dependencias: RAIZ não pode ser a raiz do sistema" >&2
    return 2
  fi
  shift
  for programa in "$@"; do
    if ! caminho="$(_copiar_achar_programa "$programa")"; then
      echo "copiar_com_dependencias: programa não encontrado: $programa" >&2
      return 1
    fi
    _copiar_um_arquivo "$raiz" "$caminho" || return 1
    bibliotecas="$(_copiar_bibliotecas "$caminho")"
    case "$bibliotecas" in
      *FALTA:*)
        echo "copiar_com_dependencias: o ldd não achou bibliotecas de $caminho:" $bibliotecas >&2
        return 1
        ;;
    esac
    while IFS= read -r biblioteca; do
      [ -n "$biblioteca" ] || continue
      _copiar_um_arquivo "$raiz" "$biblioteca" || return 1
    done <<FIM_DAS_BIBLIOTECAS
$bibliotecas
FIM_DAS_BIBLIOTECAS
  done
  return 0
}
