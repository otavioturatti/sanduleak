#!/bin/bash
# Publicação de uma versão da caixa, com o teste de saída (Tarefa 11 do plano da caixa).
#
# Uso: publicar.sh [--so-sonda] DIR_DA_VERSAO
#
# O teste de saída é a prova, a cada publicação, de que a máquina virtual da caixa não
# sai para a rede: a imagem da versão roda a partida com --so-sonda, que sobe uma
# máquina virtual nova no modo 1. Lá dentro, o programa de dentro tenta listar
# interfaces, conectar aos alvos, mandar UDP, resolver nome, pegar credencial no
# servidor de metadados (169.254.169.254), falar com o hospedeiro por vsock, escrever
# na raiz e nos discos de raiz e de entrada, e relata pelo disco de saída.
#
# Em ordem; qualquer falha aborta sem tocar em /opt/caixa/em-uso:
#   1. a pasta da versão (DIR_DA_VERSAO com as ligações resolvidas, então o próprio
#      /opt/caixa/em-uso serve) fica em /opt/caixa/versoes/<versao>, o nome dela é
#      sha256(manifesto.json)[:16], e ela e o que tem dentro são de root, sem escrita
#      para grupo e outros;
#   2. o manifesto, os valores fixados e o SHA-256 de cada artefato, antes de usar
#      qualquer um deles (python3 -m ia.caixa.hospedeiro.publicar conferir);
#   3. o perfil AppArmor caixa-jailer da versão, carregado com apparmor_parser -r (o
#      contêiner da sonda precisa dele, e é o da versão que vale);
#   4. a imagem caixa-hospedeiro:<versao>: carrega hospedeiro.tar se ela não existir e
#      confere o id com o manifesto;
#   5. o teste de saída: a imagem da versão (pelo id), com as opções de segurança do
#      serviço (as do rodar_servico.sh, degrau A3 da Tarefa 1), sem porta publicada e
#      sem código de acesso, num contêiner próprio (nome, tmpfs, cgroup e espaço de
#      processos dele, ao lado do serviço, sem mexer nele), em rede em ponte, com
#      --so-sonda, um --alvo para o roteador padrão (ip route show default, porta 53) e
#      um para cada IP:PORTA de ALVO_EXTRA (separados por espaço). A sonda só passa com
#      o código 0 e a linha exata "SONDA RESULTADO: aprovada";
#   6. com a sonda aprovada e sem --so-sonda, troca /opt/caixa/em-uso de forma atômica
#      (ln -sfn num nome novo e mv -T) e imprime "PUBLICADA <versao>". Com --so-sonda,
#      não toca em em-uso e imprime "TESTE DE SAÍDA APROVADO <versao>".
# Senão, imprime "PUBLICAÇÃO ABORTADA: <motivo>" e devolve 1.
#
# Perfil AppArmor: o passo 3 troca o caixa-jailer pelo da versão nova. Quando a versão
# nova não fica em uso (aborto, --so-sonda, ou o roteiro morto por um sinal), o perfil
# volta ao da versão em uso, conferida antes; uma linha "PERFIL ..." diz se voltou e,
# sem versão em uso, que ficou o da versão nova.
# O contêiner da sonda tem nome próprio e sai pelo nome em qualquer saída do roteiro
# (trap), e o docker run tem prazo com SIGKILL depois (timeout -k).
#
# Nas etapas 1 e 2 do projeto, publicar troca a versão na máquina de teste (decisão R5):
# o serviço que já roda continua com a versão com que subiu até ser recriado.
# Precisa de root, Docker, /dev/kvm e do repositório (este roteiro fica em
# ia/caixa/montagem/). Nenhum segredo passa por aqui.
set -u
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
umask 022

BASE=/opt/caixa
PERFIL=caixa-jailer
PORTA_DO_ROTEADOR=53
PRAZO_DA_SONDA_S=600
ESPERA_PARA_MATAR_S=30
REPO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../../.." && pwd)"
PERFIL_TROCADO=0
NOME_DA_SONDA=""

abortar() {
  devolver_perfil
  echo "PUBLICAÇÃO ABORTADA: $*"
  exit 1
}

remover_sonda() {
  if [ -n "${NOME_DA_SONDA:-}" ]; then
    docker rm -f "$NOME_DA_SONDA" >/dev/null 2>&1 || true
  fi
}

ao_sair() {
  # Em qualquer saída: o contêiner da sonda sai pelo nome, e o perfil volta se a versão
  # nova não ficou em uso (por exemplo, roteiro morto por um sinal no meio da sonda).
  remover_sonda
  devolver_perfil
}

ler_argumentos() {
  SO_SONDA=0
  if [ "$#" -eq 2 ] && [ "$1" = "--so-sonda" ]; then
    SO_SONDA=1
    shift
  fi
  if [ "$#" -ne 1 ] || [ -z "$1" ] || [ "${1#-}" != "$1" ]; then
    abortar "uso: publicar.sh [--so-sonda] DIR_DA_VERSAO"
  fi
  ARGUMENTO="$1"
}

exigir_root() {
  [ "$(id -u)" = "0" ] || abortar "precisa rodar como root"
}

fora_de_dono_e_modo() {
  # fora_de_dono_e_modo PASTA: imprime o primeiro item (a pasta ou o que tem dentro) que
  # não é de root ou tem escrita para grupo ou outros (uma ligação simbólica lá dentro
  # também conta); sai com o código do find.
  find "$1" -maxdepth 1 \( ! -user 0 -o -perm /022 \) -print -quit
}

conferir_dono_e_modo() {
  local fora
  fora="$(fora_de_dono_e_modo "$DIR")" \
    || abortar "não deu para conferir o dono e o modo de $DIR (o find falhou)"
  [ -z "$fora" ] || abortar "$fora não é de root ou tem escrita para grupo ou outros"
}

conferir_pasta() {
  local versoes hash
  DIR="$(readlink -e -- "$ARGUMENTO")" || abortar "a pasta da versão não existe: $ARGUMENTO"
  [ -d "$DIR" ] || abortar "não é uma pasta: $ARGUMENTO"
  VERSAO="$(basename -- "$DIR")"
  [[ "$VERSAO" =~ ^[0-9a-f]{16}$ ]] \
    || abortar "o nome da pasta ($VERSAO) não é uma versão (16 hexadecimais)"
  versoes="$(readlink -e -- "$BASE/versoes")" || abortar "$BASE/versoes não existe"
  [ "$DIR" = "$versoes/$VERSAO" ] \
    || abortar "a versão precisa estar em $BASE/versoes/<versao>, e não em $DIR"
  [ -f "$DIR/manifesto.json" ] && [ ! -L "$DIR/manifesto.json" ] \
    || abortar "sem manifesto.json em $DIR"
  hash="$(sha256sum -- "$DIR/manifesto.json" | cut -c1-16)"
  [ "$hash" = "$VERSAO" ] \
    || abortar "o nome da pasta ($VERSAO) não é sha256(manifesto.json)[:16] ($hash)"
  conferir_dono_e_modo
}

conferir_manifesto() {
  # conferir_manifesto PASTA: manifesto na forma exata, valores fixados e SHA-256 de cada
  # artefato (inclusive os perfis do contêiner e hospedeiro.tar), pelo mesmo código que a
  # partida usa. Imprime "VERSAO <versao> IMAGEM <id>" ou "NÃO CONFERE: <motivo>".
  (cd "$REPO" && python3 -E -B -s -m ia.caixa.hospedeiro.publicar conferir "$1") 2>&1
}

conferir_artefatos() {
  local saida
  saida="$(conferir_manifesto "$DIR")" \
    || abortar "a versão não confere: $(printf '%s\n' "$saida" | tail -n 1)"
  IMAGEM="$(printf '%s\n' "$saida" \
    | sed -n "s/^VERSAO $VERSAO IMAGEM \(sha256:[0-9a-f]\{64\}\)\$/\1/p")"
  [ -n "$IMAGEM" ] || abortar "a conferência da versão não devolveu o id da imagem"
}

carregar_perfil() {
  local erro
  # Daqui em diante, se a versão nova não ficar em uso, o perfil volta (devolver_perfil).
  PERFIL_TROCADO=1
  erro="$(apparmor_parser -r "$DIR/apparmor-caixa" 2>&1)" \
    || abortar "o perfil AppArmor $PERFIL da versão não carregou: $(printf '%s\n' "$erro" | tail -n 1)"
}

restaurar_perfil() {
  # Recarrega o perfil da versão em uso, depois de conferir a versão como a nova foi
  # conferida (lugar, dono e modo, manifesto e hashes). Imprime uma linha "PERFIL ...".
  local em_uso versoes fora erro
  em_uso="$(readlink -e -- "$BASE/em-uso" 2>/dev/null)" || em_uso=""
  if [ -z "$em_uso" ]; then
    echo "PERFIL $PERFIL não restaurado: não há versão em uso ($BASE/em-uso); fica carregado o da versão ${VERSAO:-?}"
    return 0
  fi
  versoes="$(readlink -e -- "$BASE/versoes" 2>/dev/null)" || versoes=""
  fora="$(fora_de_dono_e_modo "$em_uso")" || fora="(o find falhou)"
  if [ -z "$versoes" ] || [ "$(dirname -- "$em_uso")" != "$versoes" ] || [ -n "$fora" ] \
      || ! conferir_manifesto "$em_uso" >/dev/null; then
    echo "PERFIL $PERFIL não restaurado: a versão em uso ($em_uso) não confere; pode ter ficado o da versão ${VERSAO:-?}"
    return 0
  fi
  if erro="$(apparmor_parser -r "$em_uso/apparmor-caixa" 2>&1)"; then
    echo "PERFIL $PERFIL restaurado da versão em uso $(basename -- "$em_uso")"
  else
    echo "PERFIL $PERFIL não restaurado: o apparmor_parser falhou ($(printf '%s\n' "$erro" | tail -n 1)); pode ter ficado o da versão ${VERSAO:-?}"
  fi
}

devolver_perfil() {
  # Só se o passo 3 trocou o perfil e a versão nova não ficou em uso; uma vez só.
  if [ "${PERFIL_TROCADO:-0}" = "1" ]; then
    PERFIL_TROCADO=0
    restaurar_perfil
  fi
}

garantir_imagem() {
  local nome="caixa-hospedeiro:$VERSAO" atual
  atual="$(docker image inspect --format '{{.Id}}' "$nome" 2>/dev/null)" || atual=""
  if [ -z "$atual" ]; then
    if ! docker image inspect "$IMAGEM" >/dev/null 2>&1; then
      # hospedeiro.tar já teve o SHA-256 conferido contra o manifesto (passo 2).
      docker load -i "$DIR/hospedeiro.tar" >/dev/null 2>&1 \
        || abortar "docker load de hospedeiro.tar falhou"
    fi
    docker image inspect "$IMAGEM" >/dev/null 2>&1 \
      || abortar "hospedeiro.tar não trouxe a imagem $IMAGEM do manifesto"
    docker tag "$IMAGEM" "$nome" >/dev/null 2>&1 || abortar "docker tag $nome falhou"
    atual="$(docker image inspect --format '{{.Id}}' "$nome" 2>/dev/null)" || atual=""
  fi
  [ "$atual" = "$IMAGEM" ] \
    || abortar "a imagem $nome tem o id ${atual:-?}, e o manifesto diz $IMAGEM"
}

montar_alvos() {
  local roteador alvo
  roteador="$(ip route show default 2>/dev/null \
    | awk '$1 == "default" { for (i = 2; i < NF; i++) if ($i == "via") { print $(i + 1); exit } }')"
  [ -n "$roteador" ] || abortar "sem roteador padrão (ip route show default)"
  ALVOS=(--alvo "$roteador:$PORTA_DO_ROTEADOR")
  # A partida confere cada alvo (IP:PORTA, IPv6 como [IP]:PORTA) e recusa o que não for.
  set -f
  for alvo in ${ALVO_EXTRA:-}; do
    ALVOS+=(--alvo "$alvo")
  done
  set +f
}

rodar_sonda() {
  # As opções de segurança são as do serviço (rodar_servico.sh, Tarefa 12): mudar uma
  # aqui pede mudar lá também. Sem porta publicada, sem código de acesso, sem IP fixo e
  # com nome próprio, para rodar ao lado do serviço. A sonda roda no espaço de processos
  # e no cgroup do próprio contêiner: a varredura de sobras dela não alcança o serviço.
  # O nome fica em NOME_DA_SONDA para o trap tirar o contêiner em qualquer saída.
  local codigo
  NOME_DA_SONDA="caixa-sonda-$VERSAO-$$"
  local -a opcoes=(
    --rm --name "$NOME_DA_SONDA" --read-only
    --network bridge
    --cgroupns private --memory 7g --pids-limit 512
    --tmpfs /run/caixa:rw,exec,dev,nosuid,size=5g,mode=0700
    --cap-drop ALL --cap-add SYS_ADMIN --cap-add MKNOD --cap-add CHOWN --cap-add SETUID
    --cap-add SETGID --cap-add SYS_CHROOT --cap-add DAC_OVERRIDE --cap-add FOWNER --cap-add KILL
    --device /dev/kvm
    --security-opt no-new-privileges --security-opt "apparmor=$PERFIL"
    --security-opt "seccomp=$DIR/seccomp-caixa.json"
    -v "$DIR:/versoes/$VERSAO:ro"
  )
  remover_sonda
  echo "PUBLICAR: teste de saída da versão $VERSAO (imagem $IMAGEM), alvos a mais: ${ALVOS[*]}"
  # No prazo, SIGTERM no docker run; se ele não sair, SIGKILL depois de ESPERA_PARA_MATAR_S.
  SAIDA_DA_SONDA="$(timeout -k "$ESPERA_PARA_MATAR_S" "$PRAZO_DA_SONDA_S" docker run "${opcoes[@]}" \
    "$IMAGEM" --versao "/versoes/$VERSAO" --so-sonda "${ALVOS[@]}" 2>&1)"
  codigo=$?
  # Com o prazo estourado, o contêiner pode ter ficado: sai à força (o trap faz o mesmo).
  remover_sonda
  printf '%s\n' "$SAIDA_DA_SONDA"
  if [ "$codigo" -eq 0 ] && grep -qx "SONDA RESULTADO: aprovada" <<<"$SAIDA_DA_SONDA"; then
    return 0
  fi
  MOTIVO="$(sed -n 's/^SONDA RESULTADO: reprovada //p' <<<"$SAIDA_DA_SONDA" | head -n 1)"
  [ -n "$MOTIVO" ] || MOTIVO="$(sed -n 's/^PARTIDA RECUSADA: //p' <<<"$SAIDA_DA_SONDA" | head -n 1)"
  [ -n "$MOTIVO" ] || MOTIVO="a sonda saiu com $codigo, sem resultado"
  return 1
}

trocar_em_uso() {
  local novo="$BASE/em-uso.novo.$$"
  rm -f -- "$novo"
  ln -sfn -- "$DIR" "$novo" || abortar "não deu para criar $novo"
  if ! mv -T -- "$novo" "$BASE/em-uso"; then
    rm -f -- "$novo"
    abortar "não deu para trocar $BASE/em-uso"
  fi
}

principal() {
  # Qualquer saída passa por ao_sair; um sinal vira saída (e o EXIT roda).
  trap ao_sair EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
  ler_argumentos "$@"
  exigir_root
  conferir_pasta
  conferir_artefatos
  carregar_perfil
  garantir_imagem
  montar_alvos
  rodar_sonda || abortar "$MOTIVO"
  if [ "$SO_SONDA" = "1" ]; then
    # Só o teste de saída: a versão nova não fica em uso, e o perfil volta.
    devolver_perfil
    echo "TESTE DE SAÍDA APROVADO $VERSAO"
    return 0
  fi
  trocar_em_uso
  # Em uso agora é a versão nova: o perfil dela fica.
  PERFIL_TROCADO=0
  echo "PUBLICADA $VERSAO"
}

# Rodado como programa (e não carregado com source, como nos testes), publica.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  principal "$@"
fi
