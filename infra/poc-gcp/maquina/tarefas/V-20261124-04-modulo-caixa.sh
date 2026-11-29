#!/bin/bash
# Caixa do teste do módulo na nuvem (Tarefa 13 do plano do módulo, 24/11/2026).
#
# Sobe o serviço da caixa para o módulo de ingestão, que roda em outra máquina (a pequena,
# etiqueta "telas") e chama a caixa na porta TCP 8090 pelo endereço interno. Roda na fila
# "caixa-modulo", pelo laço de tarefas, numa máquina com virtualização aninhada, etiqueta
# "caixa" e sem internet. São os passos de partida da Tarefa 15 do plano da caixa
# (V-20261124-03), com uma troca: o código de acesso não nasce aqui, vem do Secret Manager
# (segredo modulo-teste-codigo-caixa), porque o módulo precisa do mesmo código.
#
# Em ordem:
#   1. a máquina: root, /dev/kvm, Docker, AppArmor, Python 3.10 ou mais novo, ss; nenhum
#      contêiner caixa de antes, nada montado em /run/caixa-segredo; o endereço interno da
#      máquina (o primeiro de 10.10.0.0/16);
#   2. pastas de trabalho novas; traz o código (codigo/caixa-v1/ia.tgz) para /opt/caixa/repo;
#   3. sem /opt/caixa/em-uso: traz a versão de artefatos/caixa/versoes/ultima-publicada.txt e
#      roda o publicar.sh, que repete o teste de saída e só então liga em-uso. Confere a
#      versão em uso (manifesto, valores fixados e hashes) pelo publicar.py;
#   4. monta um tmpfs próprio em /run/caixa-segredo e lê o segredo direto para o arquivo
#      do código (umask 077, depois 0400, de root): 64 caracteres de [A-Za-z0-9_-], sem
#      quebra de linha. O código nunca é impresso, nunca vai a argumento nem ao depósito;
#   5. carrega o perfil AppArmor da versão e roda o rodar_servico.sh com /opt/caixa/em-uso,
#      o arquivo do código e a porta 8090, publicada só no endereço interno
#      (ENDERECO_PUBLICADO); confere com ss que a 8090 só escuta nesse endereço;
#   6. espera GET /saude responder 200 por até 30 s e imprime "CAIXA PRONTA versao=<v>".
# O serviço fica de pé até a máquina ser apagada: no sucesso, nada é tirado. Em qualquer
# parada antes do fim, o contêiner sai, o código é apagado e o tmpfs desmonta. Toda parada
# imprime "PARADO: <motivo>".
#
# Nenhum PDF passa por aqui neste roteiro (quem manda é o módulo, depois). O roteiro não liga
# NAT, não cria máquina e não muda a rede do projeto.
#
# O roteiro é feito de funções e só roda quando executado (o laço roda com bash). Carregado
# com source, pelos testes, só define as funções.
set -u
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
umask 022

DEPOSITO="gs://sanduleak-exemplo-poc"
BASE="/opt/caixa"
REPO="$BASE/repo"
VERSOES="$BASE/versoes"
EM_USO="$BASE/em-uso"
TRABALHO="$BASE/modulo"
BAIXADOS="$TRABALHO/baixados"
SAIDA="$TRABALHO/saida"
PASTA_DO_CODIGO="/run/caixa-segredo"
ARQUIVO_DO_CODIGO="$PASTA_DO_CODIGO/codigo"
ERRO_DO_SEGREDO="/run/caixa-erro-do-segredo"
PORTA_DO_SERVICO=8090
PERFIL=caixa-jailer
NOME_DO_SERVICO=caixa
PRAZO_DA_SAUDE_S=30
# Os alvos da sonda do publicar.sh são os padrão da partida mais o roteador padrão; nada disso
# vem do ambiente. O endereço publicado é o interno desta máquina, posto só no comando do serviço.
unset ALVO_EXTRA ENDERECO_PUBLICADO

# GET /saude no serviço (python3 -I -B -S -c ... IP PORTA): imprime o corpo e sai com 0 só com 200.
SAUDE='import http.client, sys
conexao = http.client.HTTPConnection(sys.argv[1], int(sys.argv[2]), timeout=3)
conexao.request("GET", "/saude")
resposta = conexao.getresponse()
corpo = resposta.read(4096)
print(corpo.decode("utf-8", "replace"))
sys.exit(0 if resposta.status == 200 else 1)'

IP=""
DIR=""
VERSAO=""
VERSAO_PUBLICADA=""
IMAGEM=""
CRIOU_O_SERVICO=0
MONTOU_O_CODIGO=0
VERSAO_BAIXANDO=""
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

ultima_linha_de() {
  # ultima_linha_de ARQUIVO: a última linha não vazia.
  sed '/^[[:space:]]*$/d' -- "$1" | tail -n 1
}

limpar() {
  # Toda saída passa aqui (trap de EXIT). No sucesso (TERMINOU=1) nada sai: o serviço fica de
  # pé até a máquina ser apagada. Fora do sucesso, e uma vez só cada coisa: o contêiner do
  # serviço, o código de acesso e o tmpfs dele, e a versão baixada pela metade.
  local codigo=$?
  trap - EXIT
  if [ "$TERMINOU" != 1 ]; then
    if [ "$CRIOU_O_SERVICO" = 1 ]; then
      CRIOU_O_SERVICO=0
      docker rm -f "$NOME_DO_SERVICO" >/dev/null 2>&1
    fi
    if [ "$MONTOU_O_CODIGO" = 1 ]; then
      MONTOU_O_CODIGO=0
      rm -f -- "$ARQUIVO_DO_CODIGO"
      umount "$PASTA_DO_CODIGO" >/dev/null 2>&1 || umount -l "$PASTA_DO_CODIGO" >/dev/null 2>&1
    fi
    if [ -n "$VERSAO_BAIXANDO" ]; then
      rm -rf --one-file-system -- "$VERSAO_BAIXANDO"
      VERSAO_BAIXANDO=""
    fi
    rm -f -- "$ERRO_DO_SEGREDO"
    [ "$PAROU" = 1 ] || echo "PARADO: saída inesperada (código $codigo), por sinal ou por erro fora das conferências"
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

conferir_maquina() {
  local python docker programa
  echo "== máquina ($(agora))"
  [ "$(id -u)" = 0 ] || parar "precisa rodar como root"
  echo "núcleo: $(uname -r)"
  echo "processadores: $(nproc)  memória: $(free -m | awk '/^Mem/ {print $2}') MB"
  [ -e /dev/kvm ] || modprobe kvm_intel 2>&1
  [ -e /dev/kvm ] || parar "sem /dev/kvm (a máquina precisa de virtualização aninhada)"
  docker="$(docker version --format '{{.Server.Version}}' 2>&1)" || parar "o Docker não responde: $docker"
  echo "docker: $docker"
  command -v apparmor_parser >/dev/null || parar "sem apparmor_parser"
  [ "$(cat /sys/module/apparmor/parameters/enabled 2>/dev/null)" = Y ] || parar "o AppArmor está desligado"
  for programa in curl sha256sum tar mount umount mountpoint stat ss hostname awk sed grep; do
    command -v "$programa" >/dev/null || parar "sem $programa"
  done
  python="$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>&1)" \
    || parar "o python3 do sistema não roda: $python"
  echo "python3: $python"
  [[ "$python" =~ ^3\.(1[0-9]|[2-9][0-9])\.[0-9]+$ ]] || parar "o python3 do sistema é anterior ao 3.10 ($python)"
  if docker container inspect "$NOME_DO_SERVICO" >/dev/null 2>&1; then
    parar "já existe um contêiner $NOME_DO_SERVICO de antes; este roteiro só tira o que ele mesmo cria"
  fi
  if mountpoint -q "$PASTA_DO_CODIGO" 2>/dev/null; then
    parar "a pasta do código já está montada (sobra de uma execução anterior); use uma máquina nova"
  fi
  IP="$(ip_da_faixa "$(hostname -I 2>/dev/null)")" \
    || parar "nenhum endereço desta máquina fica em 10.10.0.0/16 (hostname -I: $(hostname -I 2>/dev/null))"
  echo "endereço interno: $IP"
}

preparar_pastas() {
  local pasta
  for pasta in "$BASE" "$VERSOES"; do
    mkdir -p -- "$pasta" && chown 0:0 -- "$pasta" && chmod 0755 -- "$pasta" || parar "não preparou $pasta"
  done
  rm -rf --one-file-system -- "$TRABALHO" "$REPO" || parar "não apagou as pastas de uma execução anterior"
  mkdir -m 0755 -- "$REPO" "$TRABALHO" && mkdir -m 0700 -- "$BAIXADOS" "$SAIDA" \
    || parar "não criou as pastas de trabalho"
}

tirar_cr_dos_roteiros() {
  # Tira o \r do fim das linhas dos roteiros .sh do código (o ia.tgz pode sair de uma cópia
  # do Windows), com um aviso por arquivo. Sem \r, nada muda.
  local arquivo
  while IFS= read -r -d '' arquivo; do
    if grep -q $'\r' -- "$arquivo"; then
      echo "AVISO: ${arquivo#"$REPO"/} veio com fim de linha CRLF; o \\r foi tirado"
      sed -i 's/\r$//' -- "$arquivo" || parar "não tirou o \\r de $arquivo"
    fi
  done < <(find "$REPO/ia" -type f -name '*.sh' -print0)
}

trazer_codigo() {
  local arquivo
  echo "== código ($(agora))"
  gcloud storage cp "$DEPOSITO/codigo/caixa-v1/ia.tgz" "$BAIXADOS/ia.tgz" >/dev/null 2>&1 \
    || parar "não trouxe codigo/caixa-v1/ia.tgz"
  echo "ia.tgz: $(stat -c %s -- "$BAIXADOS/ia.tgz") bytes, sha256 $(sha256sum -- "$BAIXADOS/ia.tgz" | cut -c1-64)"
  tar -xzf "$BAIXADOS/ia.tgz" -C "$REPO" --no-same-owner --no-same-permissions || parar "não abriu ia.tgz"
  chmod -R go-w -- "$REPO" || parar "não tirou a escrita de grupo e outros em $REPO"
  for arquivo in ia/__init__.py ia/comum/pontos.py ia/caixa/limites.py ia/caixa/hospedeiro/partida.py \
      ia/caixa/hospedeiro/publicar.py ia/caixa/hospedeiro/acesso.py ia/caixa/montagem/publicar.sh \
      ia/caixa/montagem/rodar_servico.sh; do
    [ -f "$REPO/$arquivo" ] || parar "falta $arquivo no ia.tgz"
  done
  tirar_cr_dos_roteiros
}

trazer_versao_publicada() {
  # Sem versão em uso: traz a última publicada (pelo nome em ultima-publicada.txt) para
  # /opt/caixa/versoes/<versao>, se ainda não estiver lá. VERSAO_PUBLICADA recebe o nome.
  local nome destino
  echo "== versão publicada ($(agora))"
  gcloud storage cp "$DEPOSITO/artefatos/caixa/versoes/ultima-publicada.txt" "$BAIXADOS/ultima-publicada.txt" >/dev/null 2>&1 \
    || parar "não trouxe artefatos/caixa/versoes/ultima-publicada.txt"
  nome="$(tr -d '\r\n ' < "$BAIXADOS/ultima-publicada.txt")"
  [[ "$nome" =~ ^[0-9a-f]{16}$ ]] || parar "ultima-publicada.txt fora da forma (16 hexadecimais)"
  VERSAO_PUBLICADA="$nome"
  destino="$VERSOES/$nome"
  if [ -e "$destino" ] || [ -L "$destino" ]; then
    echo "a versão $nome já está em $destino (o publicar.sh confere)"
    return 0
  fi
  VERSAO_BAIXANDO="$VERSOES/.baixando-$nome-$$"
  mkdir -m 0755 -- "$VERSAO_BAIXANDO" || parar "não criou $VERSAO_BAIXANDO"
  gcloud storage cp "$DEPOSITO/artefatos/caixa/versoes/$nome/*" "$VERSAO_BAIXANDO/" >/dev/null 2>&1 \
    || parar "não trouxe artefatos/caixa/versoes/$nome/"
  chown -R 0:0 -- "$VERSAO_BAIXANDO" && chmod -R go-w -- "$VERSAO_BAIXANDO" \
    || parar "não ajustou dono e modo da versão baixada"
  [ "$(sha256sum -- "$VERSAO_BAIXANDO/manifesto.json" | cut -c1-16)" = "$nome" ] \
    || parar "o manifesto.json baixado não é o da versão $nome"
  mv -T -- "$VERSAO_BAIXANDO" "$destino" || parar "não moveu a versão para $destino"
  VERSAO_BAIXANDO=""
  echo "versão $nome em $destino: $(ls -- "$destino" | tr '\n' ' ')"
}

publicar_a_versao() {
  local codigo
  echo "== publicar.sh $VERSOES/$VERSAO_PUBLICADA ($(agora))"
  bash "$REPO/ia/caixa/montagem/publicar.sh" "$VERSOES/$VERSAO_PUBLICADA" > "$SAIDA/publicar.txt" 2>&1
  codigo=$?
  cat -- "$SAIDA/publicar.txt"
  [ "$codigo" = 0 ] && grep -qxF -e "PUBLICADA $VERSAO_PUBLICADA" -- "$SAIDA/publicar.txt" \
    || parar "o publicar.sh não publicou a versão $VERSAO_PUBLICADA (código $codigo): $(ultima_linha_de "$SAIDA/publicar.txt")"
}

garantir_versao_em_uso() {
  local versoes saida
  if [ ! -e "$EM_USO" ] && [ ! -L "$EM_USO" ]; then
    trazer_versao_publicada
    publicar_a_versao
  fi
  echo "== versão em uso ($(agora))"
  DIR="$(readlink -e -- "$EM_USO")" || parar "$EM_USO não leva a uma pasta"
  VERSAO="$(basename -- "$DIR")"
  versoes="$(readlink -e -- "$VERSOES")" || parar "$VERSOES não existe"
  [[ "$VERSAO" =~ ^[0-9a-f]{16}$ ]] && [ "$DIR" = "$versoes/$VERSAO" ] \
    || parar "a versão em uso ($DIR) não está em $VERSOES/<versao>"
  saida="$(cd "$REPO" && python3 -E -B -s -m ia.caixa.hospedeiro.publicar conferir "$DIR" 2>&1)" \
    || parar "a versão em uso não confere: $(printf '%s\n' "$saida" | tail -n 1)"
  IMAGEM="$(printf '%s\n' "$saida" | sed -n "s/^VERSAO $VERSAO IMAGEM \(sha256:[0-9a-f]\{64\}\)\$/\1/p")"
  [ -n "$IMAGEM" ] || parar "a conferência da versão não devolveu o id da imagem"
  echo "versão em uso: $VERSAO, imagem $IMAGEM"
}

ler_codigo_do_segredo() {
  # O código vem do Secret Manager direto para o arquivo, num tmpfs próprio: nunca pela tela,
  # por argumento, por variável ou pelo depósito. Do erro do gcloud (se houver) sai só a última
  # linha, que nunca traz o valor.
  echo "== código de acesso ($(agora))"
  mkdir -p -m 0700 -- "$PASTA_DO_CODIGO" && chown 0:0 -- "$PASTA_DO_CODIGO" && chmod 0700 -- "$PASTA_DO_CODIGO" \
    || parar "não criou a pasta do código em /run"
  mount -t tmpfs -o size=64k,mode=0700,nosuid,nodev,noexec tmpfs "$PASTA_DO_CODIGO" \
    || parar "não montou o tmpfs da pasta do código"
  MONTOU_O_CODIGO=1
  ( umask 077 && gcloud secrets versions access latest --secret=modulo-teste-codigo-caixa > /run/caixa-segredo/codigo 2> /run/caixa-erro-do-segredo ) \
    || parar "não li o segredo modulo-teste-codigo-caixa (o coordenador pôs um valor nele? a API e a permissão existem?): $(ultima_linha_de "$ERRO_DO_SEGREDO")"
  rm -f -- "$ERRO_DO_SEGREDO"
  chmod 0400 -- "$ARQUIVO_DO_CODIGO" || parar "não ajustou o modo do arquivo do código"
  [ "$(stat -c '%s %a %u' -- "$ARQUIVO_DO_CODIGO")" = "64 400 0" ] \
    || parar "o segredo não ficou com 64 bytes, 0400 e de root (o passo 2 do coordenador grava secrets.token_urlsafe(48) sem quebra de linha)"
  grep -qxE '[A-Za-z0-9_-]{64}' -- "$ARQUIVO_DO_CODIGO" \
    || parar "o segredo não tem 64 caracteres de [A-Za-z0-9_-]"
  echo "código de acesso: lido do segredo modulo-teste-codigo-caixa, só em memória (tmpfs, 0400, de root)"
}

carregar_perfil_da_versao() {
  local erro
  erro="$(apparmor_parser -r "$DIR/apparmor-caixa" 2>&1)" \
    || parar "o apparmor_parser recusou o perfil da versão: $(printf '%s\n' "$erro" | tail -n 1)"
  grep -qxF -e "$PERFIL (enforce)" -- /sys/kernel/security/apparmor/profiles \
    || parar "o perfil $PERFIL não aparece em enforce em /sys/kernel/security/apparmor/profiles"
  echo "perfil AppArmor: $PERFIL (enforce), o da versão $VERSAO"
}

mostrar_conferido() {
  # mostrar_conferido ARQUIVO: imprime o arquivo só depois de conferir que ele não tem o código
  # (o grep que não consegue ler conta como falha); com o código, para sem imprimir.
  local estado
  grep -qF -f "$ARQUIVO_DO_CODIGO" -- "$1" 2>/dev/null
  estado=$?
  case "$estado" in
    1) cat -- "$1" ;;
    0) parar "$(basename -- "$1") não foi impresso: o código de acesso apareceu nele" ;;
    *) parar "$(basename -- "$1") não foi impresso: não deu para conferir (grep saiu com $estado)" ;;
  esac
}

subir_servico() {
  local codigo
  echo "== serviço ($(agora))"
  CRIOU_O_SERVICO=1
  ENDERECO_PUBLICADO="$IP" bash "$REPO/ia/caixa/montagem/rodar_servico.sh" "$EM_USO" "$ARQUIVO_DO_CODIGO" "$PORTA_DO_SERVICO" \
    > "$SAIDA/rodar_servico.txt" 2>&1
  codigo=$?
  mostrar_conferido "$SAIDA/rodar_servico.txt"
  [ "$codigo" = 0 ] && grep -qxF -e "SERVICO $NOME_DO_SERVICO versao=$VERSAO" -- "$SAIDA/rodar_servico.txt" \
    || parar "o serviço não subiu (código $codigo): $(ultima_linha_de "$SAIDA/rodar_servico.txt")"
}

conferir_escuta() {
  # A porta 8090 só escuta no endereço interno: nem 0.0.0.0, nem outro endereço.
  local escuta fora
  escuta="$(ss -ltnH 'sport = :8090' | awk '{print $4}')" || parar "o ss falhou na porta $PORTA_DO_SERVICO"
  escuta="$(printf '%s\n' "$escuta" | sed '/^[[:space:]]*$/d')"
  [ -n "$escuta" ] || parar "ninguém escuta na porta $PORTA_DO_SERVICO"
  fora="$(printf '%s\n' "$escuta" | grep -vxF "$IP:$PORTA_DO_SERVICO")"
  [ -z "$fora" ] || parar "a porta $PORTA_DO_SERVICO escuta fora de $IP: $(printf '%s' "$fora" | tr '\n' ' ')"
  echo "porta $PORTA_DO_SERVICO: só $IP:$PORTA_DO_SERVICO"
}

esperar_saude() {
  local inicio="$SECONDS" saida
  while :; do
    if saida="$(python3 -I -B -S -c "$SAUDE" "$IP" "$PORTA_DO_SERVICO" 2>/dev/null)"; then
      echo "SAÚDE: $saida"
      return 0
    fi
    [ $((SECONDS - inicio)) -lt "$PRAZO_DA_SAUDE_S" ] || parar "GET /saude não respondeu 200 em $PRAZO_DA_SAUDE_S s"
    sleep 1
  done
}

principal() {
  # Em qualquer saída antes do fim, o contêiner sai e o código é apagado; um sinal vira parada.
  trap limpar EXIT
  trap 'parar "recebeu o sinal HUP"' HUP
  trap 'parar "recebeu o sinal INT"' INT
  trap 'parar "recebeu o sinal TERM"' TERM
  echo "== início $(agora) (caixa do teste do módulo)"
  conferir_maquina
  preparar_pastas
  trazer_codigo
  garantir_versao_em_uso
  ler_codigo_do_segredo
  carregar_perfil_da_versao
  subir_servico
  conferir_escuta
  esperar_saude
  TERMINOU=1
  echo "== fim $(agora): o serviço fica de pé em $IP:$PORTA_DO_SERVICO até a máquina ser apagada"
  echo "CAIXA PRONTA versao=$VERSAO"
}

# Rodado como programa (e não carregado com source, como nos testes), sobe a caixa.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  principal "$@"
fi
