#!/bin/bash
# Roda os passos 1 a 6 do plano enxuto das duas RTX 5090
# (sessao/testes-placas/plano-5090-enxuto.md), nesta ordem:
#   1. preparar a máquina; subir a placa 0 na porta 8000 e a placa 1 na 8001;
#   2. M1: d10 na 8000, 10 laudos juntos, 1 de aquecimento descartado, 10 repetições
#      com 30 s de pausa;
#   3. ponte na 8000: "ponte" com 32 em voo e "denso" com 16, 3 repetições de cada;
#   4. capacidade na 8000: laudos d10 chegando por sorteio, degraus de 3 min;
#      guarda a CAPACIDADE (maior ritmo que passou);
#   5. fila separada: laudos na 8000 e a pasta de 150 páginas na 8001, no ritmo da
#      CAPACIDADE;
#   6. a 8000 sobe de novo com prioridade; uma rodada de controle do d10; depois
#      laudos (prioridade 0) e pasta (prioridade 10) juntos na 8000, no mesmo ritmo.
# A telemetria fica ligada do passo 2 ao 6. Ao fim, o roteiro desce os servidores,
# para a telemetria e chama empacotar.sh. O passo 7 (trazer e apagar) é feito de fora.
#
# Uso: rodar.sh [--desde N] [--uma-placa]
#   --desde N    começa no passo N (1 a 6). Servidores que faltarem sobem sozinhos.
#   --uma-placa  máquina com uma placa: não sobe a 8001 e pula o passo 5.
#
# Variáveis (todas opcionais):
#   DATA        data das rodadas, AAAAMMDD (padrão: hoje, em UTC)
#   PREFIXO     prefixo das rodadas (padrão R-<DATA>-5090)
#   RODADA_M1, RODADA_PONTE, RODADA_DENSO, RODADA_CAPACIDADE, RODADA_SEPARADA,
#   RODADA_CONTROLE, RODADA_PRIORIDADE
#               identificador de cada rodada (padrão <PREFIXO>-m1, -ponte, -denso,
#               -capacidade, -separada, -controle, -prioridade)
#   RITMO       ritmo dos passos 5 e 6; sem ele, vale a CAPACIDADE do passo 4
#   RITMOS, DEGRAU_MIN, DURACAO_MIN, SEMENTE, PARALELO_PASTA, PEDIDO
#               parâmetros do programa de carga e do leitor (padrões abaixo)
#
# Registro de cada passo: /dados/saida/passos.csv (início, fim ou falha, código de
# saída, duração) e /dados/saida/passos/passo-<N>-<item>-<hora>.log. O roteiro todo
# vai para /dados/saida/rodar.log. Contadores do /metrics antes e depois de cada
# rodada: /dados/saida/metricas/; reaproveitamento: /dados/saida/reaproveitamento.csv.
# Nomes das métricas de cache logo depois da subida: metricas/nomes-cache-<porta>.txt.
# Linhas finais do carga.py (VALIDA, RESULTADO, CAPACIDADE): resumo-carga.csv.
# VALIDA=nao torna a rodada inválida mesmo com RESULTADO=passa; fica marcada em
# passos.csv e o roteiro termina com código diferente de zero.
#
# Um passo que falha é registrado e o roteiro segue, exceto no passo 1: se a máquina
# não passar no preparar.sh ou a 8000 não subir, nada mais roda.
set -u -o pipefail
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$AQUI/comum.sh"

DATA="${DATA:-$(date -u +%Y%m%d)}"
PREFIXO="${PREFIXO:-R-$DATA-5090}"
RODADA_M1="${RODADA_M1:-$PREFIXO-m1}"
RODADA_PONTE="${RODADA_PONTE:-$PREFIXO-ponte}"
RODADA_DENSO="${RODADA_DENSO:-$PREFIXO-denso}"
RODADA_CAPACIDADE="${RODADA_CAPACIDADE:-$PREFIXO-capacidade}"
RODADA_SEPARADA="${RODADA_SEPARADA:-$PREFIXO-separada}"
RODADA_CONTROLE="${RODADA_CONTROLE:-$PREFIXO-controle}"
RODADA_PRIORIDADE="${RODADA_PRIORIDADE:-$PREFIXO-prioridade}"
RITMO="${RITMO:-}"
RITMOS="${RITMOS:-1,2,3,4,6,8,12}"
DEGRAU_MIN="${DEGRAU_MIN:-3}"
DURACAO_MIN="${DURACAO_MIN:-10}"
SEMENTE="${SEMENTE:-20261123}"
PARALELO_PASTA="${PARALELO_PASTA:-32}"
PEDIDO="${PEDIDO:-v1}"
URL_LAUDOS="http://127.0.0.1:8000"
URL_PASTA="http://127.0.0.1:8001"

uso() { sed -n '2,/^set -u/p' "$0" | sed '$d; s/^# \{0,1\}//'; }

DESDE=1
UMA_PLACA=0
while [ $# -gt 0 ]; do
  case "$1" in
    --desde) DESDE="${2:-}"; shift 2 || shift;;
    --desde=*) DESDE="${1#*=}"; shift;;
    --uma-placa) UMA_PLACA=1; shift;;
    -h|--help) uso; exit 0;;
    *) echo "opção desconhecida: $1" >&2; uso >&2; exit 2;;
  esac
done
[[ "$DESDE" =~ ^[1-6]$ ]] || { echo "--desde precisa ser de 1 a 6" >&2; exit 2; }
PLACAS=2
[ "$UMA_PLACA" = 1 ] && PLACAS=1

mkdir -p "$SAIDA/passos" "$SAIDA/metricas" "$SAIDA/rodadas" "$ESTADO"
# Tudo o que o roteiro escreve vai também para rodar.log. As saídas originais
# ficam guardadas em 3 e 4 para fechar o registro antes de empacotar (senão
# rodar.log muda depois da lista de SHA-256 e não bate na chegada).
exec 3>&1 4>&2
exec > >(tee -a "$SAIDA/rodar.log") 2>&1
TEE_PID=$!
fechar_registro() {
  exec 1>&3 2>&4
  local _
  for _ in $(seq 1 50); do kill -0 "$TEE_PID" 2>/dev/null || break; sleep 0.2; done
}

PASSOS="$SAIDA/passos.csv"
[ -f "$PASSOS" ] || echo "horario_utc,passo,item,evento,codigo_saida,duracao_s,observacao" > "$PASSOS"
REAPROVEITAMENTO="$SAIDA/reaproveitamento.csv"
[ -f "$REAPROVEITAMENTO" ] || echo "passo,item,porta,prefix_cache_hits,prefix_cache_queries" > "$REAPROVEITAMENTO"
RESUMO_CARGA="$SAIDA/resumo-carga.csv"
[ -f "$RESUMO_CARGA" ] || echo "horario_utc,passo,item,rodada,valida,resultado,capacidade,conclusao" > "$RESUMO_CARGA"
FALHAS=0
INVALIDAS=0
TELEMETRIA_LIGADA=0

# marcar PASSO ITEM EVENTO [CODIGO] [DURACAO] [OBSERVACAO]
marcar() {
  local obs="${6:-}"
  obs="${obs//,/;}"
  printf '%s,%s,%s,%s,%s,%s,%s\n' "$(agora_iso)" "$1" "$2" "$3" "${4:-}" "${5:-}" "$obs" >> "$PASSOS"
  echo "[$(agora_iso)] passo $1, $2: $3${6:+ ($6)}"
}

# item PASSO NOME COMANDO...: roda o comando, grava início e fim (ou falha) e o
# registro próprio, e devolve o código de saída do comando.
ULTIMO_LOG=""
item() {
  local passo="$1" nome="$2"; shift 2
  local inicio codigo duracao
  ULTIMO_LOG="$SAIDA/passos/passo-$passo-$nome-$(marca_arquivo).log"
  marcar "$passo" "$nome" inicio "" "" "${ULTIMO_LOG#"$SAIDA"/}"
  inicio=$(date +%s.%N)
  "$@" < /dev/null 2>&1 | tee -a "$ULTIMO_LOG"
  codigo=${PIPESTATUS[0]}
  duracao=$(awk -v a="$inicio" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}')
  if [ "$codigo" -eq 0 ]; then
    marcar "$passo" "$nome" fim "$codigo" "$duracao"
  else
    marcar "$passo" "$nome" falha "$codigo" "$duracao"
    FALHAS=$((FALHAS + 1))
  fi
  return "$codigo"
}

# metricas PORTA ROTULO: guarda o /metrics do servidor.
metricas() {
  python3 - "$1" "$SAIDA/metricas/$2-$1.txt" <<'PY' || echo "AVISO: /metrics da porta $1 não respondeu"
import sys, urllib.request
porta, arquivo = sys.argv[1], sys.argv[2]
abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
with abrir(f"http://127.0.0.1:{porta}/metrics", timeout=10) as r:
    dados = r.read()
open(arquivo, "wb").write(dados)
PY
}

# reaproveitamento PASSO ITEM PORTA ANTES DEPOIS: quanto o vLLM diz ter
# reaproveitado entre as duas fotos do /metrics (deve ser zero).
reaproveitamento() {
  python3 - "$1" "$2" "$3" "$SAIDA/metricas/$4-$3.txt" "$SAIDA/metricas/$5-$3.txt" "$REAPROVEITAMENTO" <<'PY'
import sys
passo, item, porta, antes, depois, csv = sys.argv[1:7]

def soma(arquivo, nome):
    total, achou = 0.0, False
    try:
        for linha in open(arquivo):
            if linha.startswith("#"):
                continue
            chave = linha.split("{")[0].split(" ")[0]
            if chave in (nome, nome + "_total"):
                total += float(linha.rsplit(" ", 1)[1])
                achou = True
    except OSError:
        return None
    return total if achou else None

def diferenca(nome):
    a, d = soma(antes, nome), soma(depois, nome)
    return "" if a is None or d is None else f"{d - a:.0f}"

hits, consultas = diferenca("vllm:prefix_cache_hits"), diferenca("vllm:prefix_cache_queries")
open(csv, "a").write(f"{passo},{item},{porta},{hits},{consultas}\n")
aviso = "" if hits in ("", "0") else "  AVISO: houve reaproveitamento"
print(f"reaproveitamento na porta {porta}: {hits or '?'} tokens de {consultas or '?'} consultados{aviso}")
PY
}

# rodada PASSO NOME PORTAS COMANDO...: item com foto do /metrics antes e depois.
rodada() {
  local passo="$1" nome="$2" portas="$3"; shift 3
  local p codigo
  for p in ${portas//,/ }; do metricas "$p" "passo$passo-$nome-antes"; done
  item "$passo" "$nome" "$@"
  codigo=$?
  for p in ${portas//,/ }; do
    metricas "$p" "passo$passo-$nome-depois"
    reaproveitamento "$passo" "$nome" "$p" "passo$passo-$nome-antes" "passo$passo-$nome-depois"
  done
  return "$codigo"
}

# ultima CHAVE: valor da última linha CHAVE=... no registro do último item.
ultima() {
  grep -a "^$1=" "$ULTIMO_LOG" 2>/dev/null | tail -n 1 | tr -d '\r ' | sed "s/^$1=//"
}

# resumir_carga PASSO ITEM RODADA: grava as linhas finais do carga.py (VALIDA,
# RESULTADO, CAPACIDADE) em resumo-carga.csv. VALIDA=nao torna a rodada
# inválida, mesmo com RESULTADO=passa: o resultado não conta e a rodada tem de
# ser repetida (plano enxuto, "rodada válida").
resumir_carga() {
  local passo="$1" nome="$2" id="$3" valida resultado capacidade conclusao
  valida=$(ultima VALIDA)
  resultado=$(ultima RESULTADO)
  capacidade=$(ultima CAPACIDADE)
  case "$valida" in
    sim) conclusao="válida";;
    nao) conclusao="inválida: o resultado não conta; repetir a rodada";;
    nao-conferida) conclusao="não conferida";;
    *) conclusao="sem linha VALIDA no registro";;
  esac
  printf '%s,%s,%s,%s,%s,%s,%s,%s\n' "$(agora_iso)" "$passo" "$nome" "$id" \
    "$valida" "$resultado" "$capacidade" "$conclusao" >> "$RESUMO_CARGA"
  echo "resumo de $nome: VALIDA=${valida:-?} RESULTADO=${resultado:--} CAPACIDADE=${capacidade:--}; $conclusao"
  if [ "$valida" = nao ]; then
    INVALIDAS=$((INVALIDAS + 1))
    marcar "$passo" "$nome" invalida "" "" "VALIDA=nao; RESULTADO=${resultado:--} e CAPACIDADE=${capacidade:--} não contam"
  fi
}

# nomes_metricas PORTA: guarda as linhas do /metrics sobre cache, para conferir
# os nomes (com ou sem _total) logo depois da subida.
nomes_metricas() {
  metricas "$1" "passo1-subida"
  grep -E 'prefix_cache|mm_cache|encoder_cache' "$SAIDA/metricas/passo1-subida-$1.txt" 2>/dev/null \
    | tee "$SAIDA/metricas/nomes-cache-$1.txt" \
    || echo "AVISO: nenhuma métrica com prefix_cache, mm_cache ou encoder_cache na porta $1"
  return 0
}

politica_de() { cat "$ESTADO/vllm-$1.politica" 2>/dev/null; }

# garantir PASSO PLACA PORTA POLITICA: o servidor está de pé com essa política;
# se não estiver, desce o que houver e sobe de novo.
garantir() {
  local passo="$1" placa="$2" porta="$3" politica="$4"
  if http_ok "http://127.0.0.1:$porta/health" && [ "$(politica_de "$porta")" = "$politica" ]; then
    return 0
  fi
  item "$passo" "descer-$porta" bash "$AQUI/descer-vllm.sh" "$porta"
  if [ "$politica" = priority ]; then
    item "$passo" "subir-$porta-prioridade" bash "$AQUI/subir-vllm.sh" "$placa" "$porta" prioridade
  else
    item "$passo" "subir-$porta" bash "$AQUI/subir-vllm.sh" "$placa" "$porta"
  fi
}

# sonda PORTA: manda um pedido mínimo com priority=5. Sem a política de
# prioridade o vLLM deve recusar (mostra que o campo chega ao escalonador);
# com ela, deve aceitar.
sonda() {
  python3 - "$1" "$MODELO" <<'PY'
import json, sys, urllib.error, urllib.request
porta, modelo = sys.argv[1], sys.argv[2]
corpo = json.dumps({"model": modelo, "messages": [{"role": "user", "content": "oi"}],
                    "max_tokens": 1, "priority": 5}).encode()
pedido = urllib.request.Request(f"http://127.0.0.1:{porta}/v1/chat/completions", data=corpo,
                                headers={"Content-Type": "application/json"})
abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
try:
    with abrir(pedido, timeout=120) as r:
        print(f"porta {porta}: HTTP {r.status}, aceitou priority=5")
except urllib.error.HTTPError as e:
    print(f"porta {porta}: HTTP {e.code}, recusou priority=5: {e.read().decode(errors='replace')[:300]}")
except Exception as e:
    print(f"porta {porta}: erro {e}")
PY
}

ler() { # ler RODADA CONJUNTO ARGUMENTOS...
  local id="$1" conjunto="$2"; shift 2
  mkdir -p "$SAIDA/rodadas/$id"
  python3 "$CODIGO/ler_laudos_v4.py" --rodada "$id" --conjunto "$conjunto" --pacote "$PACOTE" \
    --modelo "$MODELO" --saida "$SAIDA/rodadas/$id" --pedido "$PEDIDO" "$@"
}

carga() { # carga RODADA ARGUMENTOS...
  local id="$1"; shift
  mkdir -p "$SAIDA/rodadas/$id"
  python3 "$CODIGO/carga.py" --pacote "$PACOTE" --modelo "$MODELO" --semente "$SEMENTE" \
    --saida "$SAIDA/rodadas/$id" --rodada "$id" "$@"
}

telemetria_ligar() {
  if [ "$TELEMETRIA_LIGADA" = 0 ]; then
    bash "$AQUI/telemetria.sh" iniciar && TELEMETRIA_LIGADA=1
  fi
}
telemetria_desligar() {
  if [ "$TELEMETRIA_LIGADA" = 1 ]; then
    bash "$AQUI/telemetria.sh" parar
    TELEMETRIA_LIGADA=0
  fi
}
trap 'echo "interrompido em $(agora_iso); os servidores continuam de pé"; telemetria_desligar; exit 130' INT TERM

# Ritmo dos passos 5 e 6: RITMO, se dado; senão a CAPACIDADE gravada no passo 4;
# se nenhum degrau passou, o menor ritmo da lista. Sem passo 4 e sem RITMO, vazio.
RITMO_USADO=""
ORIGEM_RITMO=""
resolver_ritmo() {
  if [ -n "$RITMO" ]; then
    RITMO_USADO="$RITMO"; ORIGEM_RITMO="variável RITMO"
    return 0
  fi
  [ -f "$SAIDA/capacidade.txt" ] || return 1
  local cap situacao valida
  cap=$(sed -n 's/^CAPACIDADE=//p' "$SAIDA/capacidade.txt")
  situacao=$(sed -n 's/^situacao=//p' "$SAIDA/capacidade.txt")
  valida=$(sed -n 's/^valida=//p' "$SAIDA/capacidade.txt")
  if [ -n "$cap" ]; then
    RITMO_USADO="$cap"; ORIGEM_RITMO="capacidade do passo 4"
  else
    RITMO_USADO="${RITMOS%%,*}"; ORIGEM_RITMO="passo 4: $situacao; usado o menor ritmo da lista"
  fi
  [ "$valida" = nao ] && ORIGEM_RITMO="$ORIGEM_RITMO; ATENÇÃO: a medição do passo 4 foi inválida"
  return 0
}

# ---------------------------------------------------------------- passos

passo1() {
  marcar 1 passo inicio
  if ! item 1 preparar bash "$AQUI/preparar.sh" "$PLACAS"; then
    marcar 1 passo falha "" "" "preparar.sh parou: nada mais roda"
    exit 1
  fi
  if ! item 1 subir-8000 bash "$AQUI/subir-vllm.sh" 0 8000; then
    marcar 1 passo falha "" "" "a 8000 não subiu: nada mais roda"
    exit 1
  fi
  item 1 metricas-8000 nomes_metricas 8000
  if [ "$UMA_PLACA" = 0 ]; then
    if item 1 subir-8001 bash "$AQUI/subir-vllm.sh" 1 8001; then
      item 1 metricas-8001 nomes_metricas 8001
    else
      echo "a 8001 não subiu: o passo 5 tenta de novo e, se falhar, é pulado"
    fi
  fi
  marcar 1 passo fim
}

passo2() {
  marcar 2 passo inicio
  garantir 2 0 8000 fcfs || { marcar 2 passo falha "" "" "a 8000 não está de pé"; return 1; }
  # Sem --prioridade: o pedido vai sem o campo priority, como na L4.
  rodada 2 m1 8000 ler "$RODADA_M1" d10 --url "$URL_LAUDOS" \
    --paralelo 10 --repeticoes 10 --aquecimento --pausa-s 30
  marcar 2 passo fim
}

passo3() {
  marcar 3 passo inicio
  garantir 3 0 8000 fcfs || { marcar 3 passo falha "" "" "a 8000 não está de pé"; return 1; }
  rodada 3 ponte 8000 ler "$RODADA_PONTE" ponte --url "$URL_LAUDOS" \
    --paralelo 32 --repeticoes 3
  rodada 3 denso 8000 ler "$RODADA_DENSO" denso --url "$URL_LAUDOS" \
    --paralelo 16 --repeticoes 3
  marcar 3 passo fim
}

passo4() {
  marcar 4 passo inicio
  garantir 4 0 8000 fcfs || { marcar 4 passo falha "" "" "a 8000 não está de pé"; return 1; }
  [ -f "$SAIDA/capacidade.txt" ] && mv "$SAIDA/capacidade.txt" "$SAIDA/capacidade.anterior-$(marca_arquivo).txt"
  rodada 4 capacidade 8000 carga "$RODADA_CAPACIDADE" --modo capacidade \
    --url-laudos "$URL_LAUDOS" --ritmos "$RITMOS" --degrau-min "$DEGRAU_MIN"
  local codigo=$? valor valida
  resumir_carga 4 capacidade "$RODADA_CAPACIDADE"
  valor=$(ultima CAPACIDADE)
  valida=$(ultima VALIDA)
  if ! grep -aq '^CAPACIDADE=' "$ULTIMO_LOG"; then
    marcar 4 passo falha "$codigo" "" "carga.py não imprimiu CAPACIDADE="
    return 1
  fi
  if [[ "$valor" =~ ^[0-9]+([.][0-9]+)?$ ]] && awk -v v="$valor" 'BEGIN{exit !(v > 0)}'; then
    printf 'CAPACIDADE=%s\nsituacao=passou\nvalida=%s\nrodada=%s\nhorario_utc=%s\n' \
      "$valor" "${valida:-?}" "$RODADA_CAPACIDADE" "$(agora_iso)" > "$SAIDA/capacidade.txt"
    marcar 4 passo fim "$codigo" "" "CAPACIDADE=$valor; VALIDA=${valida:-?}"
  else
    printf 'CAPACIDADE=\nsituacao=nenhum degrau passou (CAPACIDADE=%s)\nvalida=%s\nrodada=%s\nhorario_utc=%s\n' \
      "$valor" "${valida:-?}" "$RODADA_CAPACIDADE" "$(agora_iso)" > "$SAIDA/capacidade.txt"
    marcar 4 passo fim "$codigo" "" "nenhum degrau passou (CAPACIDADE=$valor); VALIDA=${valida:-?}"
  fi
}

passo5() {
  marcar 5 passo inicio
  if [ "$UMA_PLACA" = 1 ]; then
    marcar 5 passo pulado "" "" "--uma-placa"
    return 0
  fi
  if ! resolver_ritmo; then
    marcar 5 passo pulado "" "" "sem ritmo: o passo 4 não gravou capacidade e RITMO não foi dado"
    return 1
  fi
  garantir 5 0 8000 fcfs || { marcar 5 passo falha "" "" "a 8000 não está de pé"; return 1; }
  garantir 5 1 8001 fcfs || { marcar 5 passo pulado "" "" "a 8001 não subiu"; return 1; }
  marcar 5 ritmo info "" "" "ritmo $RITMO_USADO ($ORIGEM_RITMO)"
  # Os dois servidores estão sem a política de prioridade, que pode recusar
  # prioridade diferente de zero. O carga.py já não manda prioridade neste modo;
  # o 0 nas duas filas é só garantia. Neste modo a pasta já se repete sozinha
  # até o fim dos laudos (PastaContinua no carga.py); --repetir-pasta é só da
  # fila-prioridade.
  rodada 5 separada 8000,8001 carga "$RODADA_SEPARADA" --modo fila-separada \
    --url-laudos "$URL_LAUDOS" --url-pasta "$URL_PASTA" --ritmo "$RITMO_USADO" \
    --duracao-min "$DURACAO_MIN" --prioridade-laudo 0 --prioridade-pasta 0 \
    --paralelo-pasta "$PARALELO_PASTA"
  resumir_carga 5 separada "$RODADA_SEPARADA"
  marcar 5 passo fim
}

passo6() {
  marcar 6 passo inicio
  if http_ok "$URL_LAUDOS/health" && [ "$(politica_de 8000)" = fcfs ]; then
    item 6 sonda-sem-prioridade sonda 8000
  fi
  item 6 descer-8000 bash "$AQUI/descer-vllm.sh" 8000
  if ! item 6 subir-8000-prioridade bash "$AQUI/subir-vllm.sh" 0 8000 prioridade; then
    marcar 6 passo falha "" "" "a 8000 não subiu com prioridade"
    return 1
  fi
  item 6 sonda-com-prioridade sonda 8000
  rodada 6 controle 8000 ler "$RODADA_CONTROLE" d10 --url "$URL_LAUDOS" \
    --paralelo 10 --repeticoes 1 --aquecimento --prioridade 0
  if ! resolver_ritmo; then
    marcar 6 fila-prioridade pulado "" "" "sem ritmo: o passo 4 não gravou capacidade e RITMO não foi dado"
    marcar 6 passo fim
    return 1
  fi
  marcar 6 ritmo info "" "" "ritmo $RITMO_USADO ($ORIGEM_RITMO)"
  # --repetir-pasta: a pasta volta ao começo quando acaba, para disputar a placa
  # durante os 10 minutos inteiros (a 5090 pode terminar as 150 páginas em 2 ou 3).
  rodada 6 prioridade 8000 carga "$RODADA_PRIORIDADE" --modo fila-prioridade \
    --url-laudos "$URL_LAUDOS" --url-pasta "$URL_LAUDOS" --ritmo "$RITMO_USADO" \
    --duracao-min "$DURACAO_MIN" --prioridade-laudo 0 --prioridade-pasta 10 \
    --paralelo-pasta "$PARALELO_PASTA" --repetir-pasta
  resumir_carga 6 prioridade "$RODADA_PRIORIDADE"
  marcar 6 passo fim
}

# ---------------------------------------------------------------- execução

echo "=== rodar.sh em $(agora_iso): desde o passo $DESDE, $PLACAS placa(s), prefixo $PREFIXO"
echo "rodadas: $RODADA_M1 $RODADA_PONTE $RODADA_DENSO $RODADA_CAPACIDADE $RODADA_SEPARADA $RODADA_CONTROLE $RODADA_PRIORIDADE"
marcar 0 rodar inicio "" "" "desde $DESDE; placas $PLACAS; prefixo $PREFIXO"

[ "$DESDE" -le 1 ] && passo1
telemetria_ligar || echo "AVISO: a telemetria não ligou; as rodadas seguem sem ela"
[ "$DESDE" -le 2 ] && passo2
[ "$DESDE" -le 3 ] && passo3
[ "$DESDE" -le 4 ] && passo4
[ "$DESDE" -le 5 ] && passo5
passo6
telemetria_desligar

echo "=== fim das rodadas em $(agora_iso): descendo os servidores"
bash "$AQUI/descer-vllm.sh" 8000
[ "$UMA_PLACA" = 0 ] && bash "$AQUI/descer-vllm.sh" 8001
marcar 0 rodar fim "" "" "$FALHAS falha(s); $INVALIDAS rodada(s) de carga inválida(s)"
echo "=== resumo (passos.csv)"
grep -E ',(fim|falha|pulado|info|invalida),' "$PASSOS" | tail -n 40
echo "=== resumo da carga (resumo-carga.csv)"
cat "$RESUMO_CARGA"

# Daqui em diante nada mais é escrito em /dados/saida.
fechar_registro
bash "$AQUI/empacotar.sh" "$PREFIXO-$(marca_arquivo)"
[ "$FALHAS" -eq 0 ] && [ "$INVALIDAS" -eq 0 ]
