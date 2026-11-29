#!/bin/bash
# Sobe o serviço da caixa num contêiner (Tarefa 12 do plano da caixa).
#
# Uso: [ENDERECO_PUBLICADO=IP] rodar_servico.sh DIR_DA_VERSAO ARQUIVO_DO_CODIGO [PORTA]
#
# DIR_DA_VERSAO é a versão em uso: /opt/caixa/em-uso, ou a pasta para onde ela aponta em
# /opt/caixa/versoes/<versao>. Só ela sobe, porque só ela passou pelo teste de saída do
# publicar.sh. ARQUIVO_DO_CODIGO é o arquivo com o código de acesso, fora do repositório, de
# root e sem nenhum acesso para grupo e outros (0400): ele entra no contêiner só por
# montagem, só de leitura, em /run/segredo/codigo, e a partida lê o caminho em
# CAIXA_CODIGO_ARQUIVO. O código nunca passa pela linha de comando nem pelo docker inspect,
# que mostra só o caminho, e este roteiro nunca lê o arquivo. PORTA é a porta publicada no
# hospedeiro (padrão 8090), sempre com endereço: ENDERECO_PUBLICADO, padrão 127.0.0.1 (o
# módulo na mesma máquina), ou o IP interno da VPC (o módulo em outra máquina). Só IPv4 de
# 127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12 ou 192.168.0.0/16: nunca o "qualquer endereço"
# 0.0.0.0, nunca um IP público.
#
# Em ordem; qualquer falha imprime "SERVIÇO NÃO SUBIU: <motivo>" e devolve 1:
#   1. argumentos; root; o arquivo do código: caminho absoluto, arquivo comum, não vazio,
#      fora do repositório, sem ':' nem ',' no caminho (o docker -v não aceita), de root e
#      sem acesso para grupo e outros;
#   2. a pasta e os artefatos como no publicar.sh (este roteiro carrega o publicar.sh e usa
#      as funções dele): o nome da pasta é sha256(manifesto.json)[:16], dentro de
#      /opt/caixa/versoes, de root e sem escrita para grupo e outros; a pasta é a da versão
#      em uso (/opt/caixa/em-uso); o manifesto, os valores fixados e o SHA-256 de cada
#      artefato (inclusive os perfis seccomp e AppArmor), pelo publicar.py conferir, antes
#      de usar qualquer um;
#   3. nenhum contêiner com o nome caixa: tirar o antigo é decisão de quem opera;
#   4. o perfil AppArmor caixa-jailer da versão, carregado (apparmor_parser -r), e a
#      imagem caixa-hospedeiro:<versao> com o id do manifesto (carrega hospedeiro.tar se
#      faltar), como no publicar.sh;
#   5. a rede em ponte caixa-rede, 172.31.255.0/29 (fora da faixa interna 10.10.0.0/16 e
#      da ponte padrão do Docker), sem mascaramento (enable_ip_masquerade=false: sem NAT de
#      saída, decisão R43), criada se faltar; se já existe, precisa ser em ponte, sem
#      mascaramento e ter só essa faixa;
#   6. docker run -d --name caixa --restart no, com as opções de segurança da sonda do
#      publicar.sh (degrau A3 da Tarefa 1: --read-only, capacidades, /dev/kvm,
#      no-new-privileges, AppArmor caixa-jailer, seccomp-caixa.json da versão, cgroup por
#      máquina virtual, sem modo privilegiado), a versão em /versoes/<versao> só de
#      leitura, na caixa-rede com o IP 172.31.255.2, a imagem pelo id do manifesto (nunca
#      pela etiqueta da montagem, que o docker load religa), o --cidfile numa pasta
#      temporária e a partida com --versao /versoes/<versao> --porta 8090 --endereco
#      172.31.255.2;
#   7. de dentro do contêiner (docker exec), uma conexão TCP a 169.254.169.254:80 (os
#      metadados da máquina, com a credencial) com prazo de PRAZO_DA_SAIDA_S: se responder,
#      o serviço sai e o roteiro para (R43);
#   8. espera a partida, até ESPERA_DA_PARTIDA_S: a linha {"evento": "partida", ...} no
#      registro do contêiner, com ele rodando. Se o contêiner parar antes, o motivo vem da
#      linha "PARTIDA RECUSADA" do registro.
# No fim, imprime "SERVICO caixa versao=<versao>".
#
# Mudar uma opção de segurança aqui pede mudar a sonda do publicar.sh também, e o
# contrário: um teste compara as duas listas. Se o roteiro falhar depois de carregar o
# perfil, o perfil volta ao da versão em uso, como no publicar.sh. O contêiner só sai se
# foi este roteiro que o criou, e sai pelo id (do --cidfile), nunca pelo nome: um run que
# falha sem criar nada (o nome já existe, por exemplo) não remove o caixa de outro.
# Precisa de root, Docker e do repositório (este roteiro fica em ia/caixa/montagem/).
set -u
MONTAGEM_DO_SERVICO="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
# shellcheck source=publicar.sh
source "$MONTAGEM_DO_SERVICO/publicar.sh" || { echo "SERVIÇO NÃO SUBIU: não carregou o publicar.sh"; exit 1; }

NOME_DO_SERVICO=caixa
REDE=caixa-rede
FAIXA_DA_REDE=172.31.255.0/29
IP_DO_SERVICO=172.31.255.2
PORTA_PADRAO=8090
ENDERECO_PADRAO=127.0.0.1
ESPERA_DA_PARTIDA_S=180
USO="uso: rodar_servico.sh DIR_DA_VERSAO ARQUIVO_DO_CODIGO [PORTA]"
# R43: de dentro do contêiner, uma conexão TCP aos metadados da máquina (a credencial)
# não pode voltar.
ALVO_DA_SAIDA=169.254.169.254
PORTA_DA_SAIDA=80
PRAZO_DA_SAIDA_S=3
# O id do contêiner que este roteiro criou (vazio enquanto não há um): é por ele, e nunca
# pelo nome, que o contêiner sai numa falha.
ID_DO_SERVICO=""
PASTA_DO_ID=""
ARQUIVO_DO_ID=""

# Roda dentro do contêiner (python3 -I -B -S -c ... IP PORTA PRAZO): uma conexão TCP com
# prazo. Só o que prova que nada voltou (prazo, ou um erro de bloqueio) imprime
# "SEM RESPOSTA ..." e sai com 0; conexão aberta, recusa (RST), qualquer outro erro
# imprimem "RESPONDEU ..." e saem com 3.
SONDA_DA_SAIDA='import errno, socket, sys
sys.stdout.reconfigure(encoding="utf-8")
SEM_VOLTA = {errno.ETIMEDOUT, errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN,
             errno.EADDRNOTAVAIL, errno.EACCES, errno.EPERM}
ip, porta, prazo = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
soquete = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
soquete.settimeout(prazo)
try:
    soquete.connect((ip, porta))
except socket.timeout:
    print("SEM RESPOSTA prazo de %g s" % prazo)
    sys.exit(0)
except OSError as erro:
    nome = errno.errorcode.get(erro.errno, str(erro.errno))
    if erro.errno in SEM_VOLTA:
        print("SEM RESPOSTA " + nome)
        sys.exit(0)
    print("RESPONDEU " + nome)
    sys.exit(3)
finally:
    soquete.close()
print("RESPONDEU conexão aberta")
sys.exit(3)'

# As funções do publicar.sh chamam abortar: aqui ela tira o contêiner que este roteiro
# criou, devolve o perfil (como no publicar.sh) e diz que o serviço não subiu.
abortar() {
  remover_servico_criado
  devolver_perfil
  echo "SERVIÇO NÃO SUBIU: $*"
  exit 1
}

remover_servico_criado() {
  # Só o contêiner que este roteiro criou, pelo id (um caixa de outro nunca sai).
  local id="${ID_DO_SERVICO:-}"
  if [ -n "$id" ]; then
    ID_DO_SERVICO=""
    docker rm -f "$id" >/dev/null 2>&1 || true
  fi
}

ao_sair_do_servico() {
  remover_servico_criado
  devolver_perfil
  if [ -n "${PASTA_DO_ID:-}" ]; then
    rm -rf -- "$PASTA_DO_ID"
    PASTA_DO_ID=""
  fi
}

endereco_interno() {
  # endereco_interno IP: verdadeiro se é um IPv4 escrito sem zero à esquerda, de
  # 127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12 ou 192.168.0.0/16.
  local octeto
  local -a partes
  [[ "$1" =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || return 1
  partes=("${BASH_REMATCH[@]:1}")
  for octeto in "${partes[@]}"; do
    [[ "$octeto" =~ ^(0|[1-9][0-9]*)$ ]] && [ "$octeto" -le 255 ] || return 1
  done
  case "${partes[0]}" in
    127 | 10) return 0 ;;
    172) [ "${partes[1]}" -ge 16 ] && [ "${partes[1]}" -le 31 ] && return 0 ;;
    192) [ "${partes[1]}" = 168 ] && return 0 ;;
  esac
  return 1
}

ler_argumentos_do_servico() {
  local argumento
  if [ "$#" -lt 2 ] || [ "$#" -gt 3 ]; then
    abortar "$USO"
  fi
  for argumento in "$@"; do
    if [ -z "$argumento" ] || [ "${argumento#-}" != "$argumento" ]; then
      abortar "$USO"
    fi
  done
  ARGUMENTO="$1"
  ARGUMENTO_DO_CODIGO="$2"
  PORTA="${3:-$PORTA_PADRAO}"
  if ! [[ "$PORTA" =~ ^[1-9][0-9]{0,4}$ ]] || [ "$PORTA" -gt 65535 ]; then
    abortar "a porta vai de 1 a 65535, sem zero à esquerda: $PORTA"
  fi
  ENDERECO_PUBLICADO="${ENDERECO_PUBLICADO:-$ENDERECO_PADRAO}"
  endereco_interno "$ENDERECO_PUBLICADO" \
    || abortar "ENDERECO_PUBLICADO precisa ser um IPv4 da rede interna (127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12 ou 192.168.0.0/16), nunca o qualquer endereço nem um IP público: '$ENDERECO_PUBLICADO'"
}

codigo_fora_de_dono_e_modo() {
  # Imprime o arquivo se ele não for de root ou tiver algum acesso para grupo e outros.
  find "$1" -maxdepth 0 \( ! -user 0 -o -perm /077 \) -print
}

conferir_codigo() {
  local fora
  [[ "$ARGUMENTO_DO_CODIGO" == /* ]] || abortar "ARQUIVO_DO_CODIGO precisa ser caminho absoluto"
  CODIGO="$(readlink -e -- "$ARGUMENTO_DO_CODIGO")" \
    || abortar "o arquivo do código não existe: $ARGUMENTO_DO_CODIGO"
  [ -f "$CODIGO" ] || abortar "o código precisa estar num arquivo comum: $ARGUMENTO_DO_CODIGO"
  [ -s "$CODIGO" ] || abortar "o arquivo do código está vazio: $ARGUMENTO_DO_CODIGO"
  case "$CODIGO" in
    *:* | *,*) abortar "o caminho do arquivo do código não pode ter ':' nem ','" ;;
  esac
  case "$CODIGO" in
    "$REPO"/*) abortar "o arquivo do código não pode ficar dentro do repositório" ;;
  esac
  fora="$(codigo_fora_de_dono_e_modo "$CODIGO")" \
    || abortar "não deu para conferir o dono e o modo do arquivo do código (o find falhou)"
  [ -z "$fora" ] \
    || abortar "o arquivo do código precisa ser de root e sem acesso para grupo e outros (0400): $CODIGO"
}

conferir_versao_em_uso() {
  # Só sobe a versão em uso: a que passou pelo teste de saída do publicar.sh.
  local em_uso
  em_uso="$(readlink -e -- "$BASE/em-uso" 2>/dev/null)" \
    || abortar "não há versão em uso ($BASE/em-uso): publique com o publicar.sh, que roda o teste de saída, antes de subir o serviço"
  [ "$em_uso" = "$DIR" ] \
    || abortar "só sobe a versão em uso ($(basename -- "$em_uso")), a que passou pelo teste de saída do publicar.sh; $VERSAO não é ela"
}

conferir_sem_servico() {
  if docker container inspect "$NOME_DO_SERVICO" >/dev/null 2>&1; then
    abortar "já existe um contêiner $NOME_DO_SERVICO; tire o antigo antes (docker rm -f $NOME_DO_SERVICO)"
  fi
}

garantir_rede() {
  local descricao
  local -a partes
  # R43: sem mascaramento, a ponte não tem NAT de saída: o contêiner não fala com fora da
  # máquina (nem com os metadados), e a porta publicada continua chegando nele.
  if ! docker network inspect "$REDE" >/dev/null 2>&1; then
    docker network create --driver bridge --subnet "$FAIXA_DA_REDE" -o com.docker.network.bridge.enable_ip_masquerade=false "$REDE" >/dev/null 2>&1 \
      || abortar "não deu para criar a rede $REDE ($FAIXA_DA_REDE)"
  fi
  descricao="$(docker network inspect --format '{{.Driver}} {{index .Options "com.docker.network.bridge.enable_ip_masquerade"}} {{range .IPAM.Config}}{{.Subnet}} {{end}}' "$REDE" 2>/dev/null)" \
    || abortar "não deu para ler a rede $REDE"
  read -r -a partes <<<"$descricao"
  [ "${partes[*]}" = "bridge false $FAIXA_DA_REDE" ] \
    || abortar "a rede $REDE precisa ser em ponte, sem mascaramento (enable_ip_masquerade=false) e só com a faixa $FAIXA_DA_REDE, e é: ${partes[*]} (tire-a com docker network rm $REDE)"
}

subir_servico() {
  # As opções de segurança são as da sonda do publicar.sh (um teste compara as duas). A
  # mais, só o que é do serviço: nome, reinício, rede e IP, código, porta publicada e o
  # arquivo do id.
  local saida id
  PASTA_DO_ID="$(mktemp -d)" || abortar "sem pasta temporária para o arquivo do id do contêiner"
  ARQUIVO_DO_ID="$PASTA_DO_ID/id"
  local -a opcoes=(
    -d --name "$NOME_DO_SERVICO" --restart no --read-only
    --network "$REDE" --ip "$IP_DO_SERVICO"
    --cgroupns private --memory 7g --pids-limit 512
    --tmpfs /run/caixa:rw,exec,dev,nosuid,size=5g,mode=0700
    --cap-drop ALL --cap-add SYS_ADMIN --cap-add MKNOD --cap-add CHOWN --cap-add SETUID
    --cap-add SETGID --cap-add SYS_CHROOT --cap-add DAC_OVERRIDE --cap-add FOWNER --cap-add KILL
    --device /dev/kvm
    --security-opt no-new-privileges --security-opt "apparmor=$PERFIL"
    --security-opt "seccomp=$DIR/seccomp-caixa.json"
    -v "$DIR:/versoes/$VERSAO:ro"
    -v "$CODIGO:/run/segredo/codigo:ro" -e CAIXA_CODIGO_ARQUIVO=/run/segredo/codigo
    -p "$ENDERECO_PUBLICADO:$PORTA:8090"
    --cidfile "$ARQUIVO_DO_ID"
  )
  if saida="$(docker run "${opcoes[@]}" "$IMAGEM" --versao "/versoes/$VERSAO" --porta 8090 --endereco "$IP_DO_SERVICO" 2>&1)"; then
    # Deu certo: o contêiner é deste roteiro, e o id dele vem só do --cidfile.
    id="$(cat -- "$ARQUIVO_DO_ID" 2>/dev/null)" || id=""
    if ! [[ "$id" =~ ^[0-9a-f]{64}$ ]]; then
      # Sem o id, nada sai: remover pelo nome poderia levar o caixa de outro. O trap ainda
      # devolve o perfil e apaga a pasta do id.
      echo "PARADO: sem id do serviço: o docker run deu certo, mas o --cidfile veio vazio ou ilegível; nada foi removido; confira à mão (docker ps -a --filter name=$NOME_DO_SERVICO) e tire o contêiner se for deste roteiro"
      exit 1
    fi
    ID_DO_SERVICO="$id"
    return 0
  fi
  # Falhou. Se chegou a criar o contêiner (o id está no --cidfile), ele é deste roteiro e
  # sai pelo id; se não criou (por exemplo, o nome já existe), nada sai.
  id="$(cat -- "$ARQUIVO_DO_ID" 2>/dev/null)" || id=""
  if [[ "$id" =~ ^[0-9a-f]{64}$ ]]; then
    ID_DO_SERVICO="$id"
  fi
  abortar "docker run falhou: $(printf '%s\n' "$saida" | tail -n 1)"
}

conferir_sem_saida() {
  # R43: de dentro do contêiner (mesma rede, mesmos perfis), uma conexão TCP a
  # ALVO_DA_SAIDA:PORTA_DA_SAIDA não pode voltar. Só a linha "SEM RESPOSTA ..." com
  # código 0 prova isso; "RESPONDEU" derruba o serviço e para.
  local saida codigo ultima rodando
  if saida="$(timeout -k 5 30 docker exec "$ID_DO_SERVICO" /usr/bin/python3 -I -B -S -c "$SONDA_DA_SAIDA" "$ALVO_DA_SAIDA" "$PORTA_DA_SAIDA" "$PRAZO_DA_SAIDA_S" 2>&1)"; then
    codigo=0
  else
    codigo=$?
  fi
  ultima="$(printf '%s\n' "$saida" | sed '/^[[:space:]]*$/d' | tail -n 1)"
  case "$ultima" in
    "RESPONDEU "*)
      abortar "o contêiner do serviço alcança $ALVO_DA_SAIDA:$PORTA_DA_SAIDA (${ultima#RESPONDEU }); a rede $REDE não pode ter saída"
      ;;
  esac
  if [ "$codigo" = "0" ] && [[ "$ultima" == "SEM RESPOSTA "* ]]; then
    echo "SAÍDA: o contêiner não alcança $ALVO_DA_SAIDA:$PORTA_DA_SAIDA ($ultima)"
    return 0
  fi
  # O contêiner parou (a partida recusou, por exemplo): o motivo está no registro, e a
  # espera da partida para com ele.
  rodando="$(docker inspect --format '{{.State.Running}}' "$ID_DO_SERVICO" 2>/dev/null)" || rodando="?"
  if [ "$rodando" != "true" ]; then
    esperar_partida
  fi
  abortar "não deu para conferir a saída do contêiner: ${ultima:-sem saída} (código $codigo)"
}

esperar_partida() {
  # Até ESPERA_DA_PARTIDA_S: o registro "partida" com o contêiner rodando, ou o motivo de
  # ele ter parado.
  local inicio="$SECONDS" rodando registro motivo
  while :; do
    rodando="$(docker inspect --format '{{.State.Running}}' "$ID_DO_SERVICO" 2>/dev/null)" || rodando="?"
    registro="$(docker logs "$ID_DO_SERVICO" 2>&1)" || registro=""
    if [ "$rodando" = "true" ] && grep -qF '"evento": "partida"' <<<"$registro"; then
      return 0
    fi
    if [ "$rodando" != "true" ]; then
      motivo="$(sed -n 's/^PARTIDA RECUSADA: //p' <<<"$registro" | sed -n 1p)"
      abortar "a partida não subiu: ${motivo:-o contêiner parou (rodando=$rodando), sem motivo no registro}"
    fi
    if [ $((SECONDS - inicio)) -ge "$ESPERA_DA_PARTIDA_S" ]; then
      abortar "a partida não terminou em $ESPERA_DA_PARTIDA_S s"
    fi
    sleep 1
  done
}

principal() {
  # Qualquer saída passa por ao_sair_do_servico; um sinal vira saída (e o EXIT roda).
  trap ao_sair_do_servico EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
  ler_argumentos_do_servico "$@"
  exigir_root
  conferir_codigo
  conferir_pasta
  conferir_versao_em_uso
  conferir_artefatos
  conferir_sem_servico
  carregar_perfil
  garantir_imagem
  garantir_rede
  echo "SERVIÇO: versão $VERSAO, imagem $IMAGEM, publicado em $ENDERECO_PUBLICADO:$PORTA"
  subir_servico
  conferir_sem_saida
  esperar_partida
  # Subiu: o contêiner fica, e o perfil da versão também.
  ID_DO_SERVICO=""
  PERFIL_TROCADO=0
  echo "SERVICO $NOME_DO_SERVICO versao=$VERSAO"
}

# Rodado como programa (e não carregado com source, como nos testes), sobe o serviço.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  principal "$@"
fi
