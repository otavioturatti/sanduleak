#!/bin/bash
# Gera as tarefas da leitura pelo serviço (Tarefa 10 do plano da leitura, 23/11/2026).
#
# Roda no computador do time (Git Bash no Windows ou bash no Linux), da raiz do repositório.
# Uso:
#   bash infra/poc-gcp/maquina/gerar-tarefas-leitura.sh AAAAMMDD [PASTA]
#
# Escreve em PASTA (padrão: infra/poc-gcp/maquina/tarefas/, que precisa existir):
#   - V-AAAAMMDD-01-montar-imagem-leitura.sh, para a máquina de preparo, na fila
#     leitura-imagem: monta a imagem do serviço (montar-imagem-leitura.sh, Tarefa 8), com o
#     NAT da faixa de preparo ligado só durante essa sessão;
#   - as 18 rodadas R-AAAAMMDD-510 a 532 e 610 a 632, para a máquina com placa, na fila
#     leitura-rodadas, sem NAT (rodar-rodada-servico.sh).
# Cada tarefa é como as R-*.sh de hoje: as variáveis em export, depois a cópia do roteiro do
# depósito e a chamada dele. Os valores exportados ficam sem acento, como nas rodadas
# registradas, porque vão para o registro da rodada.
#
# As 18 rodadas. Último dígito: 0 = L-20261121-04 (PDF limpo), 1 = L-20261121-05 (foto ruim,
# endireitada pelo serviço), 2 = L-20261121-06 (foto endireitada antes). Dígito do meio:
# passada 1, 2 ou 3. Série 5 a 150 pontos por polegada (comparam com as registradas
# R-20261121-340 a 342: muda só o caminho); série 6 a 200 (comparam com as de 150 do mesmo
# lote e passada: muda só a resolução da caixa). REINICIAR=1 na primeira de cada passada.
#
# Para, sem escrever nada, se a data não for um dia válido, se a pasta não existir ou se
# algum dos 19 arquivos já existir. No fim, imprime o passo a passo do coordenador; o último
# comando impresso é o que desliga o NAT da faixa de preparo, e toda parada imprime o mesmo
# lembrete. Não chama gcloud, tofu, docker nem nada da nuvem.
set -uo pipefail

DEPOSITO="gs://sanduleak-exemplo-poc"
VERSAO_LEITURA="0.1.0"
MODELO="Qwen/Qwen3.5-4B"
PARALELO="16"
CONTEXTO="16384"
PRECO="0.7068"
FONTE_PRECO="catalogo oficial de precos do Google, sob demanda, g2-standard-4 com uma placa L4, lido em 21/11/2026 (mesmo preco em us-central1, us-east1 e us-west1)"
FILA_IMAGEM="leitura-imagem"
FILA_RODADAS="leitura-rodadas"

# sufixo, lote, pontos por polegada, REINICIAR
RODADAS=(
"510 L-20261121-04 150 1"
"511 L-20261121-05 150 0"
"512 L-20261121-06 150 0"
"520 L-20261121-04 150 1"
"521 L-20261121-05 150 0"
"522 L-20261121-06 150 0"
"530 L-20261121-04 150 1"
"531 L-20261121-05 150 0"
"532 L-20261121-06 150 0"
"610 L-20261121-04 200 1"
"611 L-20261121-05 200 0"
"612 L-20261121-06 200 0"
"620 L-20261121-04 200 1"
"621 L-20261121-05 200 0"
"622 L-20261121-06 200 0"
"630 L-20261121-04 200 1"
"631 L-20261121-05 200 0"
"632 L-20261121-06 200 0"
)

lembrete_nat() {
  echo
  echo "== POR ÚLTIMO, SEMPRE (também depois de qualquer parada): o NAT da faixa de preparo desligado"
  echo "   O NAT só fica ligado durante a montagem da imagem. Conferir; se a lista não vier vazia, desligar pelo"
  echo "   código, aplicando só se o resumo for \"Plan: 0 to add, 0 to change, 1 to destroy.\" e o único recurso"
  echo "   apagado for google_compute_router_nat.preparo[0]:"
  echo "     infra/poc-gcp/gcloud-poc.sh compute routers nats list --router=roteador-poc --region=us-central1"
  echo "     ( cd infra/poc-gcp/tofu && ./tofu-poc.sh plan -no-color -var nat_preparo_ligado=false -out=C:/.sanduleak-poc/estado/desliga-nat.plano )"
  echo "     ( cd infra/poc-gcp/tofu && ./tofu-poc.sh apply -no-color C:/.sanduleak-poc/estado/desliga-nat.plano )"
}

parar() {
  echo "PARADO: $*"
  lembrete_nat
  exit 1
}

if [ $# -lt 1 ] || [ $# -gt 2 ]; then
  echo "uso: bash infra/poc-gcp/maquina/gerar-tarefas-leitura.sh AAAAMMDD [PASTA]"
  lembrete_nat
  exit 2
fi
DATA="$1"
PASTA="${2:-$(dirname "$0")/tarefas}"
PASTA="${PASTA%/}"
[[ "$DATA" =~ ^20[0-9]{2}(0[1-9]|1[0-2])(0[1-9]|[12][0-9]|3[01])$ ]] || parar "data fora do formato AAAAMMDD: '$DATA'"
[ "$(date -u -d "${DATA:0:4}-${DATA:4:2}-${DATA:6:2}" +%Y%m%d 2>/dev/null)" = "$DATA" ] \
  || parar "a data $DATA não é um dia do calendário"
[ -d "$PASTA" ] || parar "a pasta $PASTA não existe"

V_NOME="V-$DATA-01-montar-imagem-leitura.sh"
NOMES=("$V_NOME")
for linha in "${RODADAS[@]}"; do
  read -r sufixo _ _ _ <<< "$linha"
  NOMES+=("R-$DATA-$sufixo.sh")
done
for nome in "${NOMES[@]}"; do
  [ -e "$PASTA/$nome" ] && parar "$PASTA/$nome já existe; nenhuma tarefa foi escrita (uma tarefa não sobrescreve outra)"
done

condicao() {
  case "$1" in
    L-20261121-04) echo "PDF limpo" ;;
    L-20261121-05) echo "foto ruim (foto_forte), endireitada pelo servico depois de virar pontos" ;;
    L-20261121-06) echo "foto ruim endireitada por codigo antes de virar pontos (foto_forte_endireitada)" ;;
  esac
}

compara() {
  # compara SUFIXO DPI: com o que a rodada se compara e o que muda.
  local passada="${1:1:1}" ultimo="${1:2:1}"
  if [ "$2" = 200 ]; then
    echo "compara com a R-$DATA-5$passada$ultimo, mudando so a resolucao da caixa (a 200 pontos por polegada a pagina chega ao modelo reduzida a no maximo 1242 por 1757)"
    return
  fi
  case "$ultimo" in
    0) echo "compara com a R-20261121-340 (pedido v3), mudando o caminho: quadros da caixa e o servico de leitura" ;;
    1) echo "compara com a R-20261121-342 (endireitada antes de virar imagem) e com a R-20261121-341 (sem endireitar), mudando o caminho da foto: endireitar depois de virar pontos" ;;
    2) echo "compara com a R-20261121-342, mudando o caminho (paginas de 1243 pontos perdem 1 na reducao)" ;;
  esac
}

escrever() {
  # escrever ARQUIVO: grava a entrada padrão em ARQUIVO, sem sobrescrever.
  ( set -o noclobber; cat > "$1" ) 2>/dev/null || parar "não consegui escrever $1 (apareceu durante a geração?)"
}

escrever "$PASTA/$V_NOME" << FIM
#!/bin/bash
# Monta a imagem do serviço de leitura $VERSAO_LEITURA (Tarefa 8 do plano da leitura). Máquina de preparo, fila $FILA_IMAGEM, com o NAT da faixa de preparo ligado só durante esta sessão.
export VERSAO_LEITURA="$VERSAO_LEITURA"
mkdir -p /dados && gcloud storage cp $DEPOSITO/codigo/montar-imagem-leitura.sh /dados/montar-imagem-leitura.sh >/dev/null 2>&1 || { echo "PARADO: não trouxe codigo/montar-imagem-leitura.sh do depósito"; echo "LEMBRETE para o coordenador: apagar esta máquina e desligar o NAT da faixa de preparo pelo código."; exit 1; }
bash /dados/montar-imagem-leitura.sh
FIM

for linha in "${RODADAS[@]}"; do
  read -r sufixo lote dpi reiniciar <<< "$linha"
  passada="${sufixo:1:1}"
  if [ "$reiniciar" = 1 ]; then
    servidor="o vLLM sobe do zero nesta rodada"
  else
    servidor="vLLM reaproveitado da rodada anterior, com paginas novas para ele"
  fi
  observacao="leitura pelo servico de leitura $VERSAO_LEITURA (conteiner, o mesmo servico do produto, sem variavel de teste) com os quadros que a caixa gravou a $dpi pontos por polegada; terceiro lote as cegas, condicao: $(condicao "$lote"); servidor vLLM, modelo de 4B com pesos originais, quente, $PARALELO paginas ao mesmo tempo, pedido v3; $(compara "$sufixo" "$dpi"); passada $passada de 3 deste cenario; $servidor"
  escrever "$PASTA/R-$DATA-$sufixo.sh" << FIM
#!/bin/bash
# Rodada R-$DATA-$sufixo: leitura pelo serviço com os quadros da caixa a $dpi pontos por polegada, lote $lote ($(condicao "$lote")), passada $passada de 3
export RODADA="R-$DATA-$sufixo" LOTE="$lote" DPI="$dpi" MODELO="$MODELO" PARALELO="$PARALELO" CONTEXTO="$CONTEXTO" VERSAO_LEITURA="$VERSAO_LEITURA" REINICIAR="$reiniciar"
export PRECO="$PRECO" FONTE_PRECO="$FONTE_PRECO"
export OBSERVACAO="$observacao"
mkdir -p /dados && gcloud storage cp $DEPOSITO/codigo/rodar-rodada-servico.sh /dados/rodar-rodada-servico.sh >/dev/null 2>&1 || { echo "PARADO: não trouxe codigo/rodar-rodada-servico.sh do depósito"; exit 1; }
bash /dados/rodar-rodada-servico.sh
FIM
done

LISTA_R=""
TODAS_R=""
for nome in "${NOMES[@]:1}"; do
  LISTA_R="$LISTA_R       \"$PASTA/$nome\""$'\n'
  TODAS_R="$TODAS_R ${nome%.sh}"
done
TODAS_R="${TODAS_R# }"
por_lote() {
  # As rodadas de um lote (último dígito do sufixo), na ordem.
  local saida="" linha sufixo
  for linha in "${RODADAS[@]}"; do
    read -r sufixo _ _ _ <<< "$linha"
    [ "${sufixo:2:1}" = "$1" ] && saida="$saida R-$DATA-$sufixo"
  done
  echo "${saida# }"
}

IFS= read -r -d '' PASSOS << 'FIM'
== tarefas escritas em @PASTA@
   @V_NOME@  (fila leitura-imagem, máquina de preparo)
   R-@DATA@-510.sh a R-@DATA@-632.sh, 18 rodadas  (fila leitura-rodadas, máquina com placa, sem NAT)

== passo a passo do coordenador (Git Bash, da raiz do repositório; este roteiro não chamou a nuvem)
0. Na mesma janela do Git Bash, definir uma vez as duas conferências usadas abaixo (sem_cr para antes de enviar
   roteiro com CR, porque o core.autocrlf está ligado e não há .gitattributes; nat_desligado para se houver NAT):
     sem_cr() { local f n; for f in "$@"; do n="$( [ -f "$f" ] && [ -r "$f" ] && tr -dc '\r' < "$f" | wc -c | tr -d ' ' )"; [ "$n" = 0 ] || { echo "PARE: $f tem CR ou não foi lido; não enviar"; return 1; }; done; echo "sem CR: $# arquivos"; }
     nat_desligado() { local n; n="$(infra/poc-gcp/gcloud-poc.sh compute routers nats list --router=roteador-poc --region=us-central1 --format='value(name)')" || { echo "PARE: a lista de NAT falhou"; return 1; }; [ -z "$n" ] || { echo "PARE: NAT ligado: $n"; return 1; }; echo "NAT desligado"; }
1. Suíte inteira verde:
     python -X utf8 -m pytest ia -q -p no:cacheprovider
     ( cd poc/testes && python -X utf8 -m pytest teste_conferir_leitura.py teste_conferir_leitura_v2.py teste_conferir_datas.py -q -p no:cacheprovider )
     ( cd poc/preparo && python -X utf8 -m pytest teste_endireitar.py -q -p no:cacheprovider )
2. Empacotar e enviar o código e os dois roteiros que rodam na nuvem (o --no-clobber não troca versão já publicada):
     PASTA_PACOTE="$(mktemp -d)/leitura-0.1.0"
     bash infra/poc-gcp/maquina/empacotar-leitura.sh "$PASTA_PACOTE"
     infra/poc-gcp/gcloud-poc.sh storage cp --no-clobber "$PASTA_PACOTE/codigo.tar" "$PASTA_PACOTE/codigo.tar.sha256" gs://sanduleak-exemplo-poc/codigo/leitura/0.1.0/
     infra/poc-gcp/gcloud-poc.sh storage cat gs://sanduleak-exemplo-poc/codigo/leitura/0.1.0/codigo.tar.sha256
     sem_cr infra/poc-gcp/maquina/montar-imagem-leitura.sh infra/poc-gcp/maquina/rodar-rodada-servico.sh && infra/poc-gcp/gcloud-poc.sh storage cp infra/poc-gcp/maquina/montar-imagem-leitura.sh infra/poc-gcp/maquina/rodar-rodada-servico.sh gs://sanduleak-exemplo-poc/codigo/
     infra/poc-gcp/gcloud-poc.sh storage cat gs://sanduleak-exemplo-poc/codigo/ler_laudos_v3.py | sha256sum
   O sha256 do codigo.tar tem de ser o que o empacotar imprimiu; o do leitor, 17cc87e36e471fb280f65e9c77f775901e350570a793feaa97b7d0230a118dc7.
3. Montar a imagem: a única sessão com o NAT da faixa de preparo ligado. Antes de ligar o NAT, nenhuma máquina pode
   existir (a lista de máquinas vem vazia):
     ( cd infra/poc-gcp && ./maquina.sh listar )
     ( cd infra/poc-gcp/tofu && ./tofu-poc.sh plan -no-color -var nat_preparo_ligado=true -out=C:/.sanduleak-poc/estado/liga-nat.plano )
   Aplicar só se o resumo for "Plan: 1 to add, 0 to change, 0 to destroy." e o único recurso criado for google_compute_router_nat.preparo[0]:
     ( cd infra/poc-gcp/tofu && ./tofu-poc.sh apply -no-color C:/.sanduleak-poc/estado/liga-nat.plano )
   Com o NAT ligado, conferir de novo que nenhuma máquina existe na faixa de preparo; se houver alguma, não seguir e ir
   direto ao desligamento abaixo:
     ( cd infra/poc-gcp && ./maquina.sh listar )
     sem_cr "@PASTA@/@V_NOME@" && infra/poc-gcp/gcloud-poc.sh storage cp "@PASTA@/@V_NOME@" gs://sanduleak-exemplo-poc/tarefas/leitura-imagem/
     ( cd infra/poc-gcp && FILA=leitura-imagem ./maquina.sh ligar preparo-leitura )
     infra/poc-gcp/gcloud-poc.sh storage cat gs://sanduleak-exemplo-poc/saidas/leitura-imagem/V-@DATA@-01-montar-imagem-leitura.log | tail -n 5
   A sessão acaba no primeiro destes fins, e todos levam ao desligamento logo abaixo, na mesma sessão:
     o ligar termina com "SEM PLACA", "SEM COTA" ou "RECUSADO" (não há máquina a apagar, só o NAT);
     o ligar termina com "ERRO": o tofu pode ter criado parte da máquina; apagar o que houver antes de desligar o NAT:
       ( cd infra/poc-gcp && ./maquina.sh desligar preparo-leitura )
     o registro mostra "IMAGEM MONTADA leitura:0.1.0 id=sha256:..." ou "PARADO: <motivo>";
     o registro não aparece em 30 minutos depois do "LIGADA" (o normal é cerca de 10 minutos, estimativa).
   Desligamento: apagar a máquina e desligar o NAT pelo código:
     ( cd infra/poc-gcp && ./maquina.sh desligar preparo-leitura )
     ( cd infra/poc-gcp/tofu && ./tofu-poc.sh plan -no-color -var nat_preparo_ligado=false -out=C:/.sanduleak-poc/estado/desliga-nat.plano )
   Aplicar só se o resumo for "Plan: 0 to add, 0 to change, 1 to destroy." e o único recurso apagado for google_compute_router_nat.preparo[0]:
     ( cd infra/poc-gcp/tofu && ./tofu-poc.sh apply -no-color C:/.sanduleak-poc/estado/desliga-nat.plano )
     nat_desligado
   Tem de dizer "NAT desligado". O registro da imagem tem de ter imagem_id e codigo_sha256 igual ao sha256 do passo 2:
     infra/poc-gcp/gcloud-poc.sh storage cat gs://sanduleak-exemplo-poc/artefatos/conteineres/leitura-0.1.0.json
4. Quadros dos três lotes no depósito, gravados pela caixa: cada pasta com o manifesto.json e os .quadros, e nenhum PDF.
     infra/poc-gcp/gcloud-poc.sh storage ls gs://sanduleak-exemplo-poc/quadros/L-20261121-04/150/ gs://sanduleak-exemplo-poc/quadros/L-20261121-05/150/ gs://sanduleak-exemplo-poc/quadros/L-20261121-06/150/
     infra/poc-gcp/gcloud-poc.sh storage ls gs://sanduleak-exemplo-poc/quadros/L-20261121-04/200/ gs://sanduleak-exemplo-poc/quadros/L-20261121-05/200/ gs://sanduleak-exemplo-poc/quadros/L-20261121-06/200/
5. Rodadas: máquina com placa nova, numa fila própria, só com o NAT desligado (o ligar abaixo não roda se a lista de
   NAT não vier vazia; a rodada também para sozinha se a máquina sair para a internet). Nenhuma marca destas tarefas
   em feitas/leitura-rodadas/:
     infra/poc-gcp/gcloud-poc.sh storage ls gs://sanduleak-exemplo-poc/feitas/leitura-rodadas/
     RODADAS_SH=(
@LISTA_R@     )
     sem_cr "${RODADAS_SH[@]}" && infra/poc-gcp/gcloud-poc.sh storage cp "${RODADAS_SH[@]}" gs://sanduleak-exemplo-poc/tarefas/leitura-rodadas/
     nat_desligado && ( cd infra/poc-gcp && FILA=leitura-rodadas ./maquina.sh ligar rodadas-leitura )
   A fila roda na ordem dos nomes: 510 a 532 e depois 610 a 632 (cerca de 70 minutos de placa, estimativa; o prazo de
   vida padrão da máquina é 105 minutos). Cada registro termina com "RODADA FEITA <rodada>" ou "PARADO: <motivo>":
     infra/poc-gcp/gcloud-poc.sh storage ls gs://sanduleak-exemplo-poc/saidas/leitura-rodadas/
     infra/poc-gcp/gcloud-poc.sh storage cat gs://sanduleak-exemplo-poc/saidas/leitura-rodadas/R-@DATA@-510.log | tail -n 8
   Rodada fora da faixa não se repete para escolher resultado. Tarefa interrompida (sem RODADA FEITA e sem
   rodadas/<rodada>/ no depósito) volta à fila apagando a marca dela em feitas/leitura-rodadas/. No fim, ou se a fila
   parar, apagar a máquina:
     ( cd infra/poc-gcp && ./maquina.sh desligar rodadas-leitura )
6. Baixar e medir, no computador do time:
     for R in @TODAS_R@; do infra/poc-gcp/gcloud-poc.sh storage cp -r gs://sanduleak-exemplo-poc/rodadas/$R poc/testes/rodadas/; done
     ( cd poc/testes && for R in @LOTE_0@; do python -X utf8 medir.py rodadas/$R/rodada.json lotes/L-20261121-04.json ../laudos-sinteticos/lote_nunca_visto_2/verdade; python -X utf8 medir_defesas.py rodadas/$R; python -X utf8 medir_versao_2.py $R; done )
     ( cd poc/testes && for R in @LOTE_1@; do python -X utf8 medir.py rodadas/$R/rodada.json lotes/L-20261121-05.json ../laudos-sinteticos/lotes_nunca_vistos_dificeis_2/foto_forte/verdade; python -X utf8 medir_defesas.py rodadas/$R; python -X utf8 medir_versao_2.py $R; done )
     ( cd poc/testes && for R in @LOTE_2@; do python -X utf8 medir.py rodadas/$R/rodada.json lotes/L-20261121-06.json ../laudos-sinteticos/lotes_nunca_vistos_dificeis_2/foto_forte_endireitada/verdade; python -X utf8 medir_defesas.py rodadas/$R; python -X utf8 medir_versao_2.py $R; done )
     for R in @TODAS_R@; do python -X utf8 -m ia.leitura.paridade poc/testes/rodadas/$R/rodada.json; done
   Critérios de cada rodada, pelas regras da versão 2: passam_sem_aviso 0; para_confirmar_pct dentro da faixa já vista
   (L-04 a 150: 7,0%; L-05 e L-06 a 150: 7,2% a 11,7%; a 200: a das três de 150 do mesmo lote), e fora dela registrar
   como "fora do já visto" e relatar, sem rodar de novo para escolher; 24 de 24 respostas aproveitáveis; 24 de 24
   páginas iguais na paridade; páginas endireitadas: 0 em L-04 e L-06, contadas em L-05.
FIM
# No bash 5.2, um "&" no texto de troca viraria o trecho achado; aqui o texto entra como está.
shopt -u patsub_replacement 2>/dev/null || true
PASSOS="${PASSOS%$'\n'}"
PASSOS="${PASSOS//@PASTA@/$PASTA}"
PASSOS="${PASSOS//@V_NOME@/$V_NOME}"
PASSOS="${PASSOS//@DATA@/$DATA}"
PASSOS="${PASSOS//@LISTA_R@/$LISTA_R}"
PASSOS="${PASSOS//@TODAS_R@/$TODAS_R}"
PASSOS="${PASSOS//@LOTE_0@/$(por_lote 0)}"
PASSOS="${PASSOS//@LOTE_1@/$(por_lote 1)}"
PASSOS="${PASSOS//@LOTE_2@/$(por_lote 2)}"
printf '%s\n' "$PASSOS"
lembrete_nat
