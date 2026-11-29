#!/bin/bash
# Leitura do teste do módulo na nuvem (Tarefa 13 do plano do módulo, 24/11/2026).
#
# Sobe o serviço de leitura para o módulo de ingestão, que roda em outra máquina (a pequena,
# etiqueta "telas") e chama a leitura na porta TCP 8100 pelo endereço interno. Roda na fila
# "leitura-modulo", pelo laço de tarefas, na máquina com placa (etiqueta "leitura", sem
# internet). São os passos 1, 3, 4 e 6 do rodar-rodada-servico.sh do plano da leitura, com o
# passo 5 trocado: o código de acesso não nasce aqui, vem do Secret Manager (segredo
# modulo-teste-codigo-leitura), porque o módulo precisa do mesmo código.
#
# A máquina com placa nunca recebe PDF, nem em teste: o roteiro para se achar qualquer .pdf em
# /dados ou /opt/poc (no começo e de novo antes de dizer que está pronta), não traz nada da
# pasta de laudos do depósito nem pontos crus (quem manda os pontos, página por página, é o
# módulo), e não instala conversor de PDF. Ela também nunca usa o NAT: para se sair para a
# internet.
#
# Em ordem:
#   1. nenhum PDF em /dados nem em /opt/poc; os programas; sem saída para a internet; o
#      endereço interno da máquina (o primeiro de 10.10.0.0/16);
#   2. sobe o vLLM como o rodar-rodada-servico.sh (imagem e pesos do depósito,
#      -p 127.0.0.1:8000:8000, HF_HUB_OFFLINE=1, a mesma assinatura, aquecimento) e confere
#      com ss que a porta 8000 só escuta em 127.0.0.1;
#   3. carrega a imagem leitura:0.1.0 de artefatos/conteineres/, se não estiver no disco, e
#      para se o identificador não for o de leitura-0.1.0.json ou se a imagem tiver sido
#      montada de outro codigo.tar (o codigo_sha256 do registro contra o codigo.tar.sha256
#      publicado em codigo/leitura/0.1.0/; só o .sha256 é trazido);
#   4. o código de acesso: lido do segredo direto para /run/leitura-codigo/codigo-de-acesso
#      (pasta 0700 de root no tmpfs do /run, arquivo 0600 do usuário 65534): nunca em /dev/shm,
#      porque o vLLM sobe com --ipc=host e enxerga o /dev/shm do hospedeiro (decisão R32);
#      64 caracteres de [A-Za-z0-9_-], sem quebra de linha; depois confere de dentro do vLLM
#      (pelo nome e pelo inode, sem levar o código para lá) que ele não enxerga o arquivo;
#   5. sobe o contêiner leitura (rede do hospedeiro, sistema só de leitura, sem capacidades,
#      usuário 65534, o arquivo do código montado só de leitura) na porta 8100 só no endereço
#      interno; espera /saude responder 200 por até 10 minutos; confere com ss a porta 8100 e
#      que o contêiner roda a imagem conferida;
#   6. confere de novo que não há PDF e imprime "LEITURA PRONTA".
# O vLLM e o serviço ficam de pé até a máquina ser apagada: no sucesso, nada é tirado. Em
# qualquer parada antes do fim, o contêiner leitura sai e a pasta do código é apagada (o vLLM
# fica). Toda parada imprime "PARADO: <motivo>" (ou o "FALHOU" do vLLM) e o lembrete do NAT.
#
# O roteiro não liga NAT, não cria máquina e não muda a rede do projeto. É feito de funções e
# só roda quando executado (o laço roda com bash). Carregado com source, pelos testes, só
# define as funções.
set -u
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin

DEPOSITO="gs://sanduleak-exemplo-poc"
ARTEFATOS="$DEPOSITO/artefatos"
VERSAO_LEITURA="0.1.0"
MODELO="Qwen/Qwen3.5-4B"
CONTEXTO=16384
TETO_DO_MODELO=16
CODIGO_PASTA="/run/leitura-codigo"
CODIGO_ARQUIVO="$CODIGO_PASTA/codigo-de-acesso"
ERRO_DO_SEGREDO="/run/leitura-erro-do-segredo"
PASTAS_SEM_PDF=(/dados /opt/poc)
TRABALHO="/dados/leitura-modulo"
PRAZO_DO_VLLM_S=900
PRAZO_DA_SAUDE_S=600

IP=""
IMAGEM_ID=""
TERMINOU=0
PAROU=0

parar() {
  echo "PARADO: $*"
  PAROU=1
  exit 1
}

agora() {
  date -u +%H:%M:%S
}

lembrete_nat() {
  echo "LEMBRETE para o coordenador: a máquina com placa roda sem NAT. Depois de qualquer parada, conferir que o NAT da faixa de preparo está desligado e apagar esta máquina."
}

limpar() {
  # Toda saída passa aqui (trap de EXIT). No sucesso (TERMINOU=1) nada sai: o vLLM e o serviço
  # ficam de pé até a máquina ser apagada. Fora do sucesso: a pasta do código e o contêiner
  # leitura saem (o vLLM fica), e o lembrete do NAT.
  local codigo=$?
  trap - EXIT
  if [ "$TERMINOU" != 1 ]; then
    rm -rf "$CODIGO_PASTA"
    rm -f "$ERRO_DO_SEGREDO"
    docker rm -f leitura >/dev/null 2>&1
    if [ -e "$CODIGO_PASTA" ]; then
      echo "AVISO: não apaguei a pasta do código de acesso em /run"
    fi
    [ "$PAROU" = 1 ] || echo "PARADO: saída inesperada (código $codigo), por sinal ou por erro fora das conferências"
    lembrete_nat
    [ "$codigo" -ne 0 ] || codigo=1
  fi
  exit "$codigo"
}

ip_da_faixa() {
  # ip_da_faixa "ENDEREÇOS": o primeiro IPv4 de 10.10.0.0/16 (a sub-preparo de toda região, em
  # tofu/rede.tf), escrito sem zero à esquerda; nada, e saída 1, se não houver.
  local endereco
  for endereco in $1; do
    if [[ "$endereco" =~ ^10\.10\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})$ ]] \
        && [ "${BASH_REMATCH[1]}" -le 255 ] && [ "${BASH_REMATCH[2]}" -le 255 ]; then
      printf '%s\n' "$endereco"
      return 0
    fi
  done
  return 1
}

sem_pdf() {
  # Para se houver qualquer .pdf (maiúsculas também) nas pastas desta máquina.
  local onde=() pasta achado
  for pasta in "${PASTAS_SEM_PDF[@]}"; do
    [ -d "$pasta" ] && onde+=("$pasta")
  done
  [ "${#onde[@]}" -gt 0 ] || return 0
  achado="$(find "${onde[@]}" \( -name '*.pdf' -o -iname '*.pdf' \) -print -quit)" \
    || parar "não consegui procurar PDF em ${onde[*]}"
  [ -z "$achado" ] || parar "há PDF nesta máquina ($achado); a máquina com placa nunca recebe PDF, nem em teste"
  echo "nenhum PDF em ${PASTAS_SEM_PDF[*]}"
}

conferir_maquina() {
  local programa resposta
  echo "== máquina ($(agora))"
  [ "$(id -u)" = 0 ] || parar "precisa rodar como root"
  for programa in docker python3 curl ss sha256sum find hostname awk chown stat; do
    command -v "$programa" >/dev/null 2>&1 || parar "falta o programa $programa"
  done
  resposta="$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 5 --max-time 10 https://pypi.org/simple/ 2>/dev/null)"
  case "$resposta" in
    ""|000) echo "sem saída para a internet, como deve ser" ;;
    *) parar "esta máquina sai para a internet (HTTP $resposta): o NAT da faixa de preparo está ligado? A máquina com placa nunca usa o NAT" ;;
  esac
  IP="$(ip_da_faixa "$(hostname -I 2>/dev/null)")" \
    || parar "nenhum endereço desta máquina fica em 10.10.0.0/16 (hostname -I: $(hostname -I 2>/dev/null))"
  echo "endereço interno: $IP"
  mkdir -p /dados/hf "$TRABALHO" || parar "não criei as pastas em /dados"
}

subir_vllm() {
  # O trecho do rodar-rodada-servico.sh (que é o do rodar-rodada-v3.sh), com o servidor vLLM,
  # quente, e os mesmos valores padrão das rodadas registradas.
  local imagem_vllm="vllm/vllm-openai:latest" memoria_vllm="0.90" cache_hf="/dados/hf" assinatura pasta_pesos
  local inicio carga pronto i
  echo "== vLLM ($(agora))"
  # Receita: https://recipes.vllm.ai/Qwen/Qwen3.5-4B (lida em 19/11/2026).
  assinatura="vllm|$imagem_vllm|$MODELO|$CONTEXTO|$memoria_vllm"
  docker rm -f ollama >/dev/null 2>&1
  if [ -n "$(docker ps -q -f "name=^vllm$")" ] \
      && [ "$(docker inspect vllm --format '{{index .Config.Labels "poc.assinatura"}}' 2>/dev/null)" = "$assinatura" ] \
      && curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1; then
    echo "servidor reaproveitado (mesma configuração, já de pé)"
    return 0
  fi
  docker rm -f vllm >/dev/null 2>&1
  # A máquina é descartável: se a imagem do servidor ou os pesos não estiverem no disco, vêm
  # do nosso depósito, e não da internet.
  if [ -z "$(docker images -q "$imagem_vllm" 2>/dev/null)" ]; then
    echo "imagem do vLLM fora do disco: trazendo do depósito $(agora)"
    gcloud storage cat "$ARTEFATOS/conteineres/vllm-openai.tar" | docker load | tail -1
  fi
  pasta_pesos="models--$(echo "$MODELO" | sed 's#/#--#g')"
  if [ ! -d "$cache_hf/hub/$pasta_pesos" ]; then
    echo "pesos de $MODELO fora do disco: trazendo do depósito $(agora)"
    gcloud storage cat "$ARTEFATOS/pesos/hf-hub.tar" | tar -C "$cache_hf" -xf -
    echo "pesos no disco $(agora)"
  fi
  # Sem internet: os pesos já estão no disco e o servidor não consulta o repositório.
  inicio=$(date +%s.%N)
  docker run -d --gpus all --ipc=host -p 127.0.0.1:8000:8000 \
    -v "$cache_hf":/root/.cache/huggingface \
    -e HF_HUB_OFFLINE=1 -e VLLM_USE_RUST_FRONTEND=1 \
    --label "poc.assinatura=$assinatura" \
    --name vllm "$imagem_vllm" "$MODELO" \
    --trust-remote-code --reasoning-parser qwen3 \
    --max-model-len "$CONTEXTO" --gpu-memory-utilization "$memoria_vllm" \
    --default-chat-template-kwargs '{"enable_thinking": false}' >/dev/null
  pronto=0
  for i in $(seq 1 "$PRAZO_DO_VLLM_S"); do
    if curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1; then pronto=1; break; fi
    [ -n "$(docker ps -q -f "name=^vllm$")" ] || break
    sleep 1
  done
  carga=$(awk -v a="$inicio" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}')
  if [ "$pronto" != "1" ]; then
    echo "FALHOU: o vLLM não ficou pronto em ${carga}s. Fim do registro do contêiner:"
    docker logs --tail 60 vllm 2>&1
    PAROU=1
    exit 1
  fi
  echo "vllm pronto em ${carga}s"
  # Aquece com um pedido mínimo, para a primeira página do teste não pagar a partida.
  curl -s http://127.0.0.1:8000/v1/chat/completions -H "Content-Type: application/json" \
    -d "{\"model\":\"$MODELO\",\"messages\":[{\"role\":\"user\",\"content\":\"oi\"}],\"max_tokens\":1}" >/dev/null
  echo "modelo aquecido"
}

conferir_vllm_so_local() {
  local escuta fora
  echo "== vLLM só em 127.0.0.1"
  escuta="$(ss -ltnH 'sport = :8000' | awk '{print $4}')" || parar "o ss falhou na porta 8000"
  escuta="$(printf '%s\n' "$escuta" | sed '/^[[:space:]]*$/d')"
  [ -n "$escuta" ] || parar "ninguém escuta na porta 8000 (o docker-proxy do vLLM não aparece no ss)"
  fora="$(printf '%s\n' "$escuta" | grep -vxF '127.0.0.1:8000')"
  [ -z "$fora" ] || parar "a porta 8000 escuta fora de 127.0.0.1: $(printf '%s' "$fora" | tr '\n' ' ')"
  echo "porta 8000: só 127.0.0.1:8000"
}

conferir_imagem() {
  local imagem="leitura:$VERSAO_LEITURA" registro="$TRABALHO/leitura-$VERSAO_LEITURA.json" valores
  local id_esperado codigo_da_imagem tar_esperado codigo_publicado tar_sha
  echo "== imagem do serviço de leitura ($(agora))"
  gcloud storage cp "$ARTEFATOS/conteineres/leitura-$VERSAO_LEITURA.json" "$registro" >/dev/null 2>&1 \
    || parar "não trouxe artefatos/conteineres/leitura-$VERSAO_LEITURA.json (a tarefa de montar a imagem rodou?)"
  valores="$(python3 -I -c '
import json, sys
registro = json.load(open(sys.argv[1], encoding="utf-8"))
for chave in ("imagem_id", "codigo_sha256", "tar_sha256"):
    print(registro[chave])
' "$registro")" || parar "leitura-$VERSAO_LEITURA.json sem imagem_id, codigo_sha256 e tar_sha256"
  id_esperado="$(printf '%s\n' "$valores" | sed -n 1p)"
  codigo_da_imagem="$(printf '%s\n' "$valores" | sed -n 2p)"
  tar_esperado="$(printf '%s\n' "$valores" | sed -n 3p)"
  [[ "$id_esperado" =~ ^sha256:[0-9a-f]{64}$ ]] || parar "imagem_id fora da forma no registro da imagem"
  [[ "$tar_esperado" =~ ^[0-9a-f]{64}$ ]] || parar "tar_sha256 fora da forma no registro da imagem"
  # A imagem tem de ter sido montada do codigo.tar publicado: só o .sha256 dele vem para cá.
  gcloud storage cp "$DEPOSITO/codigo/leitura/$VERSAO_LEITURA/codigo.tar.sha256" "$TRABALHO/codigo.tar.sha256" >/dev/null 2>&1 \
    || parar "não trouxe codigo/leitura/$VERSAO_LEITURA/codigo.tar.sha256"
  codigo_publicado="$(awk 'NR == 1 {print $1}' "$TRABALHO/codigo.tar.sha256" | tr -d '\r')"
  [[ "$codigo_publicado" =~ ^[0-9a-f]{64}$ ]] || parar "codigo.tar.sha256 sem impressão válida"
  [ "$codigo_da_imagem" = "$codigo_publicado" ] \
    || parar "a imagem foi montada de outro codigo.tar ($codigo_da_imagem); o publicado é $codigo_publicado"
  if [ -z "$(docker images -q "$imagem" 2>/dev/null)" ]; then
    echo "imagem $imagem fora do disco: trazendo do depósito $(agora)"
    gcloud storage cp "$ARTEFATOS/conteineres/leitura-$VERSAO_LEITURA.tar" "$TRABALHO/imagem.tar" >/dev/null 2>&1 \
      || parar "não trouxe artefatos/conteineres/leitura-$VERSAO_LEITURA.tar"
    tar_sha="$(sha256sum < "$TRABALHO/imagem.tar" | awk '{print $1}')"
    [ "$tar_sha" = "$tar_esperado" ] \
      || parar "leitura-$VERSAO_LEITURA.tar não bate com o registro: esperado $tar_esperado, obtido $tar_sha"
    docker load -i "$TRABALHO/imagem.tar" >/dev/null || parar "o docker load de leitura-$VERSAO_LEITURA.tar falhou"
    rm -f "$TRABALHO/imagem.tar"
  fi
  IMAGEM_ID="$(docker image inspect "$imagem" --format '{{.Id}}' 2>/dev/null)"
  [ "$IMAGEM_ID" = "$id_esperado" ] \
    || parar "a imagem $imagem no disco ($IMAGEM_ID) não é a do registro ($id_esperado)"
  echo "imagem $imagem id=$IMAGEM_ID (a do registro, montada do codigo.tar publicado)"
}

ler_codigo_do_segredo() {
  # Do Secret Manager direto para o arquivo, só em memória (o /run é tmpfs), numa pasta 0700 de
  # root: nunca pela tela, por argumento, por variável ou pelo depósito. Fora do /dev/shm, que o
  # vLLM (--ipc=host) enxerga. Do erro do gcloud (se houver) sai só a última linha, sem o valor.
  local tipo tamanho
  echo "== código de acesso ($(agora))"
  umask 077
  rm -rf "$CODIGO_PASTA"
  mkdir -m 0700 "$CODIGO_PASTA" || parar "não criei a pasta do código de acesso em /run"
  tipo="$(stat -f -c %T "$CODIGO_PASTA" 2>/dev/null)"
  [ "$tipo" = tmpfs ] || parar "a pasta do código de acesso não fica em memória (tipo '$tipo', esperado tmpfs)"
  gcloud secrets versions access latest --secret=modulo-teste-codigo-leitura > /run/leitura-codigo/codigo-de-acesso 2> /run/leitura-erro-do-segredo \
    || parar "não li o segredo modulo-teste-codigo-leitura (o coordenador pôs um valor nele? a API e a permissão existem?): $(sed '/^[[:space:]]*$/d' "$ERRO_DO_SEGREDO" | tail -n 1)"
  rm -f "$ERRO_DO_SEGREDO"
  chown 65534:65534 "$CODIGO_ARQUIVO" || parar "não passei o arquivo do código para o usuário 65534"
  chmod 0600 "$CODIGO_ARQUIVO" || parar "não pus a permissão 0600 no arquivo do código"
  tamanho="$(stat -c %s "$CODIGO_ARQUIVO")"
  [ "$tamanho" = 64 ] && grep -qxE '[A-Za-z0-9_-]{64}' "$CODIGO_ARQUIVO" \
    || parar "o segredo não tem 64 caracteres de [A-Za-z0-9_-] sem quebra de linha (o passo 2 do coordenador grava secrets.token_urlsafe(48))"
  echo "código de acesso: lido do segredo modulo-teste-codigo-leitura, só em memória (pasta 0700 de root, arquivo 0600 do usuário 65534)"
}

conferir_vllm_nao_enxerga() {
  # De dentro do vLLM, procura em /dev/shm e /run o arquivo pelo nome (o da pasta e o do arquivo)
  # e pelo inode (o mesmo dispositivo e o mesmo número do arquivo daqui). Só vão para lá nomes e
  # números: o código não entra no contêiner do vLLM, nem por argumento nem pela entrada.
  local dispositivo inode dentro vistos
  echo "== o vLLM não enxerga o código"
  dispositivo="$(stat -c %d "$CODIGO_ARQUIVO")" && inode="$(stat -c %i "$CODIGO_ARQUIVO")" \
    || parar "não li o dispositivo e o inode do arquivo do código"
  dentro="$(docker exec vllm find /dev/shm /run \( -name 'leitura-codigo*' -o -name 'codigo-de-acesso*' -o -inum "$inode" \) -printf '%D %i %p\n' 2>/dev/null)" \
    || parar "não consegui conferir de dentro do vLLM se ele enxerga o código (o docker exec vllm find saiu com erro)"
  vistos="$(printf '%s\n' "$dentro" | awk -v d="$dispositivo" -v i="$inode" '
    NF >= 3 {
      caminho = $0; sub(/^[^ ]+ [^ ]+ /, "", caminho)
      nome = caminho; sub(/.*\//, "", nome)
      if (nome ~ /^(leitura-codigo|codigo-de-acesso)/ || ($1 == d && $2 == i)) print caminho
    }')"
  [ -z "$vistos" ] \
    || parar "o vLLM enxerga o arquivo do código de acesso ($(printf '%s' "$vistos" | tr '\n' ' ')); a leitura não sobe"
  echo "o vLLM não enxerga o código (nem pelo nome nem pelo inode)"
}

sem_codigo() {
  # Para se o código de acesso aparecer em algum dos arquivos. O grep que devolve 2 (arquivo que
  # não se lê) é falha, não "não achou".
  local arquivo estado
  [ -s "$CODIGO_ARQUIVO" ] || parar "o arquivo do código de acesso sumiu ou está vazio; nada foi impresso"
  for arquivo in "$@"; do
    grep -qF -f "$CODIGO_ARQUIVO" -- "$arquivo" 2>/dev/null
    estado=$?
    case "$estado" in
      1) ;;
      0) parar "o código de acesso apareceu em $(basename "$arquivo"); nada foi impresso" ;;
      *) parar "não consegui conferir $(basename "$arquivo") (grep saiu com $estado); nada foi impresso" ;;
    esac
  done
}

subir_servico() {
  local pronto=0 resposta="" inicio="$SECONDS" escuta fora imagem_do_conteiner imagem_servico registro
  echo "== serviço de leitura ($(agora))"
  docker rm -f leitura >/dev/null 2>&1
  docker run -d --name leitura --network host --read-only --cap-drop ALL --security-opt no-new-privileges \
    --user 65534:65534 --memory 8g --pids-limit 256 -v "$CODIGO_ARQUIVO":/run/segredos/codigo:ro \
    -e LEITURA_ENDERECO="$IP" -e LEITURA_PORTA=8100 -e LEITURA_CODIGO_ARQUIVO=/run/segredos/codigo \
    -e LEITURA_TETO_MODELO="$TETO_DO_MODELO" "leitura:$VERSAO_LEITURA" >/dev/null || parar "o docker run do serviço de leitura falhou"
  while [ $((SECONDS - inicio)) -lt "$PRAZO_DA_SAUDE_S" ]; do
    resposta="$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' --max-time 5 "http://$IP:8100/saude")"
    if [ "$resposta" = 200 ]; then
      pronto=1
      break
    fi
    [ -n "$(docker ps -q -f "name=^leitura$")" ] || break
    sleep 2
  done
  if [ "$pronto" != 1 ]; then
    registro="$TRABALHO/servico-falha.log"
    docker logs --tail 30 leitura > "$registro" 2>&1
    sem_codigo "$registro"
    echo "fim do registro do serviço (só números e motivos, conferido sem o código):"
    cat "$registro"
    parar "o serviço de leitura não respondeu 200 em /saude em $PRAZO_DA_SAUDE_S s (última resposta '$resposta')"
  fi
  echo "serviço pronto em http://$IP:8100 (/saude 200) em $((SECONDS - inicio)) s"
  escuta="$(ss -ltnH 'sport = :8100' | awk '{print $4}')" || parar "o ss falhou na porta 8100"
  escuta="$(printf '%s\n' "$escuta" | sed '/^[[:space:]]*$/d')"
  [ -n "$escuta" ] || parar "ninguém escuta na porta 8100"
  fora="$(printf '%s\n' "$escuta" | grep -vxF "$IP:8100")"
  [ -z "$fora" ] || parar "a porta 8100 escuta fora de $IP: $(printf '%s' "$fora" | tr '\n' ' ')"
  echo "porta 8100: só $IP:8100"
  # Os dois identificadores saem do mesmo comando (docker image inspect): com a loja containerd do
  # Docker 29, o que o contêiner mostra pode ser outra forma do identificador da mesma imagem.
  imagem_do_conteiner="$(docker inspect leitura --format '{{.Image}}')" || parar "não li a imagem do contêiner leitura"
  imagem_servico="$(docker image inspect "$imagem_do_conteiner" --format '{{.Id}}' 2>/dev/null)"
  [ -n "$imagem_servico" ] && [ "$imagem_servico" = "$IMAGEM_ID" ] \
    || parar "o contêiner leitura não roda a imagem conferida ($imagem_do_conteiner)"
}

principal() {
  # Em qualquer saída antes do fim, o contêiner leitura sai e o código é apagado; um sinal vira parada.
  trap limpar EXIT
  trap 'parar "recebeu o sinal HUP"' HUP
  trap 'parar "recebeu o sinal INT"' INT
  trap 'parar "recebeu o sinal TERM"' TERM
  echo "== início $(agora) (leitura do teste do módulo)"
  sem_pdf
  conferir_maquina
  subir_vllm
  conferir_vllm_so_local
  conferir_imagem
  ler_codigo_do_segredo
  conferir_vllm_nao_enxerga
  subir_servico
  sem_pdf
  TERMINOU=1
  echo "== fim $(agora): o vLLM e o serviço ficam de pé em $IP:8100 até a máquina ser apagada"
  echo "LEITURA PRONTA"
}

# Rodado como programa (e não carregado com source, como nos testes), sobe a leitura.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  principal "$@"
fi
