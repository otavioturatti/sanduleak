#!/bin/bash
# Porta do contêiner com o jailer (Tarefa 1 do plano da caixa, 23/11/2026).
#
# Responde se o hospedeiro da caixa, que monta uma jaula do jailer e sobe uma máquina
# virtual Firecracker por documento, roda num contêiner Docker sem --privileged.
#
# Roda na fila "caixa", numa máquina com virtualização aninhada e sem internet: o código
# (codigo/caixa-v1/ia.tgz) e os artefatos (artefatos/caixa/) vêm do depósito. Em ordem:
# confere as versões fixadas; monta a raiz da máquina virtual da porta, cujo /sbin/init
# só grava VIVA no disco de saída e sai; monta a imagem de contêiner caixa-porta:1 com o
# roteiro de dentro (ia/caixa/montagem/porta/dentro-do-conteiner.sh); carrega o perfil
# AppArmor caixa-jailer; confere o perfil seccomp da caixa (ia/caixa/montagem/
# seccomp-caixa.json, o padrão do Docker 29.1.3 mais só o pivot_root) contra o gerador;
# roda os seis degraus, cada um com um conjunto de opções do docker run; e termina com
# a linha
#   RESULTADO PORTA: A1=<ok|falhou> A2=... A3=... D1=... D2=... D3=...
# que a regra de decisão da tarefa lê. A saída de cada degrau, as negações do núcleo de
# cada degrau e os perfis usados vão para saidas/caixa/V-20261123-03-caixa-porta-conteiner/.
#
# Nenhum dado de saúde, nenhum documento e nenhum segredo passam por aqui.
set -u
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
DEPOSITO="gs://sanduleak-exemplo-poc"
TAREFA="V-20261123-03-caixa-porta-conteiner"
BASE=/opt/caixa-porta
VERSAO=$BASE/versao
SAIDA=$BASE/saida
PACOTE=firecracker-v1.18.0-x86_64.tgz
NUCLEO=vmlinux-6.1.188
SHA_PACOTE=1ac8eec866dd5eea14efecf6323e22b23eea24054545338a5b34bc5bca6623cd
SHA_FIRECRACKER=b33f46cd6d88834cf6a4f8d184f08f219809c636236bffd286d233a60602a2ba
SHA_NUCLEO=c7f899cbd24b856bca2a6db1736a48f90b4fe1f75cd3f53e775f36d8e8b00a40
IMAGEM=caixa-porta:1
PERFIL=caixa-jailer

parar() {
  echo "PARADO: $*"
  exit 1
}

conferir_hash() {
  # conferir_hash ARQUIVO SHA256_ESPERADO: para com "PARADO: hash" se não bater.
  local obtido
  obtido="$(sha256sum "$1" | cut -d' ' -f1)"
  echo "sha256 $(basename "$1") $obtido"
  [ "$obtido" = "$2" ] || parar "hash de $(basename "$1"): esperado $2, obtido $obtido"
}

negacoes_desde() {
  # Linhas de negação do AppArmor e do seccomp no registro do núcleo, a partir do
  # instante $1 (segundos desde a partida, de /proc/uptime), com 1 s de folga.
  dmesg 2>/dev/null | grep -E 'apparmor="DENIED"|audit.*seccomp' | awk -v t0="$1" '
    {
      if (match($0, /^\[ *[0-9]+\.[0-9]+\]/)) {
        s = substr($0, 2, RLENGTH - 2)
        if (s + 0 < t0 - 1) next
      }
      print
    }'
}

echo "== início $(date -u +%H:%M:%S)"
rm -rf "$BASE"
mkdir -p "$BASE/artefatos" "$BASE/repo" "$VERSAO" "$SAIDA"

echo "== máquina"
uname -r
echo "sistema: $(. /etc/os-release && echo "$PRETTY_NAME")"
echo "docker: $(docker version --format '{{.Server.Version}}' 2>&1)"
echo "opções de segurança do docker: $(docker info --format '{{.SecurityOptions}}' 2>&1)"
echo "sistema de arquivos em /sys/fs/cgroup: $(stat -fc %T /sys/fs/cgroup)"
echo "AppArmor ligado: $(cat /sys/module/apparmor/parameters/enabled 2>/dev/null || echo desconhecido)"
echo "apparmor_parser: $(command -v apparmor_parser || echo ausente)"
if pgrep -x auditd >/dev/null; then
  echo "AVISO: o auditd está rodando; as negações podem estar só em /var/log/audit/audit.log, e não no dmesg"
fi
[ -e /dev/kvm ] || modprobe kvm_intel 2>&1
[ -e /dev/kvm ] || parar "sem /dev/kvm"
ls -la /dev/kvm

echo "== trazendo código e artefatos do depósito"
gcloud storage cp "$DEPOSITO/codigo/caixa-v1/ia.tgz" "$BASE/ia.tgz" >/dev/null 2>&1 \
  || parar "não trouxe codigo/caixa-v1/ia.tgz"
gcloud storage cp "$DEPOSITO/artefatos/caixa/$PACOTE" "$DEPOSITO/artefatos/caixa/$NUCLEO" "$BASE/artefatos/" >/dev/null 2>&1 \
  || parar "não trouxe $PACOTE e $NUCLEO de artefatos/caixa/"
tar -xzf "$BASE/ia.tgz" -C "$BASE/repo" || parar "não abriu ia.tgz"
MONTAGEM=$BASE/repo/ia/caixa/montagem
for arquivo in copiar.sh apparmor-caixa porta/dentro-do-conteiner.sh seccomp-caixa.json \
  seccomp-docker-29.1.3.json gerar_seccomp.py; do
  [ -f "$MONTAGEM/$arquivo" ] || parar "falta ia/caixa/montagem/$arquivo no ia.tgz"
  sed -i 's/\r$//' "$MONTAGEM/$arquivo"
done
sha256sum "$BASE/ia.tgz" "$MONTAGEM/copiar.sh" "$MONTAGEM/apparmor-caixa" "$MONTAGEM/porta/dentro-do-conteiner.sh" \
  "$MONTAGEM/seccomp-docker-29.1.3.json" "$MONTAGEM/seccomp-caixa.json"

echo "== versões fixadas"
conferir_hash "$BASE/artefatos/$PACOTE" "$SHA_PACOTE"
conferir_hash "$BASE/artefatos/$NUCLEO" "$SHA_NUCLEO"
FC=$BASE/fc
mkdir -p "$FC"
tar -xzf "$BASE/artefatos/$PACOTE" -C "$FC" --strip-components=1 --wildcards \
  '*/firecracker-v1.18.0-x86_64' '*/jailer-v1.18.0-x86_64' \
  || parar "não extraiu firecracker-v1.18.0-x86_64 e jailer-v1.18.0-x86_64 do pacote"
conferir_hash "$FC/firecracker-v1.18.0-x86_64" "$SHA_FIRECRACKER"
echo "sha256 jailer-v1.18.0-x86_64 $(sha256sum "$FC/jailer-v1.18.0-x86_64" | cut -d' ' -f1) (do pacote conferido)"
install -m 0555 "$FC/firecracker-v1.18.0-x86_64" "$VERSAO/firecracker"
install -m 0555 "$FC/jailer-v1.18.0-x86_64" "$VERSAO/jailer"
install -m 0444 "$BASE/artefatos/$NUCLEO" "$VERSAO/vmlinux"
"$VERSAO/firecracker" --version 2>&1 | head -n 1
"$VERSAO/jailer" --version 2>&1 | head -n 1

echo "== raiz da máquina virtual da porta"
. "$MONTAGEM/copiar.sh"
RV=$BASE/raiz-vm
mkdir -p "$RV"
copiar_com_dependencias "$RV" dash mount dd || parar "copiar.sh falhou na raiz da máquina virtual"
mkdir -p "$RV/dev" "$RV/proc" "$RV/sys" "$RV/sbin"
[ -e "$RV/bin" ] || ln -s usr/bin "$RV/bin"
for programa in dash mount dd; do
  [ -x "$RV/bin/$programa" ] || parar "a raiz da máquina virtual não tem /bin/$programa"
done
cat > "$RV/sbin/init" << 'FIM_DO_INIT'
#!/bin/dash
# Primeiro e único programa da máquina virtual da porta (Tarefa 1 do plano da caixa).
# Grava VIVA no começo do disco de saída (/dev/vdb) e sai; o núcleo então reinicia
# (panic=-1, reboot=k) e o Firecracker encerra.
[ -b /dev/vdb ] || /bin/mount -t devtmpfs dev /dev 2>/dev/null
printf 'VIVA' | /bin/dd of=/dev/vdb bs=512 count=1 conv=sync,fsync 2>/dev/null
FIM_DO_INIT
chmod 0555 "$RV/sbin/init"
chmod -R a+rX "$RV"
megas=$(($(du -sm "$RV" | cut -f1) * 13 / 10 + 16))
truncate -s "${megas}M" "$VERSAO/raiz-porta.ext4"
mkfs.ext4 -q -F -O ^has_journal -L raiz-porta -E root_owner=0:0 -d "$RV" "$VERSAO/raiz-porta.ext4" \
  || parar "mkfs.ext4 falhou na raiz da máquina virtual"
chmod 0444 "$VERSAO/raiz-porta.ext4"
echo "raiz-porta.ext4: $megas MB, $(find "$RV" -type f | wc -l) arquivos, sha256 $(sha256sum "$VERSAO/raiz-porta.ext4" | cut -d' ' -f1)"
(cd "$RV" && find . | sort)

echo "== imagem $IMAGEM"
RC=$BASE/raiz-conteiner
mkdir -p "$RC"
copiar_com_dependencias "$RC" dash unshare mount mkdir ln cp rm rmdir cat chown chmod truncate head sleep timeout \
  || parar "copiar.sh falhou na raiz do contêiner"
mkdir -p "$RC/porta" "$RC/dev" "$RC/proc" "$RC/sys" "$RC/run/caixa" "$RC/versao" "$RC/etc" "$RC/tmp"
[ -e "$RC/bin" ] || ln -s usr/bin "$RC/bin"
ln -sfn /proc/self/mounts "$RC/etc/mtab"
install -m 0555 "$MONTAGEM/porta/dentro-do-conteiner.sh" "$RC/porta/dentro-do-conteiner.sh"
[ -x "$RC/bin/dash" ] || parar "a raiz do contêiner não tem /bin/dash"
chmod -R a+rX "$RC"
echo "raiz do contêiner: $(du -sm "$RC" | cut -f1) MB, $(find "$RC" -type f | wc -l) arquivos"
docker rmi -f "$IMAGEM" >/dev/null 2>&1
tar -C "$RC" -c . | docker import - "$IMAGEM" >/dev/null || parar "docker import falhou"
docker image inspect "$IMAGEM" --format "$IMAGEM id={{.Id}} bytes={{.Size}}"

echo "== perfil AppArmor $PERFIL"
cp "$MONTAGEM/apparmor-caixa" "$SAIDA/apparmor-caixa"
if ! command -v apparmor_parser >/dev/null; then
  echo "AVISO: sem apparmor_parser; A1, A2, A3 e D1 vão falhar por falta do perfil"
elif apparmor_parser -r "$MONTAGEM/apparmor-caixa" 2>&1; then
  grep -E "^$PERFIL " /sys/kernel/security/apparmor/profiles || echo "AVISO: o perfil não aparece entre os carregados"
else
  echo "AVISO: o apparmor_parser recusou o perfil; A1, A2, A3 e D1 vão falhar por isso"
fi

echo "== perfil seccomp da caixa"
# O gerador confere o SHA-256 do perfil padrão do Docker 29.1.3 e acrescenta só a regra
# do pivot_root. O perfil que o degrau A3 usa é o que veio no código, e só se for igual
# ao que o gerador produz aqui.
SECCOMP_CAIXA=""
if (cd "$BASE/repo" && python3 -B -m ia.caixa.montagem.gerar_seccomp --saida "$SAIDA/seccomp-caixa.json"); then
  if cmp -s "$SAIDA/seccomp-caixa.json" "$MONTAGEM/seccomp-caixa.json"; then
    SECCOMP_CAIXA="$MONTAGEM/seccomp-caixa.json"
    echo "seccomp-caixa.json igual ao gerado a partir de seccomp-docker-29.1.3.json"
  else
    echo "AVISO: seccomp-caixa.json do código difere do gerado; A3 não roda"
  fi
else
  echo "AVISO: o gerador do perfil seccomp falhou; A3 não roda"
fi

# Opções de cada degrau. As comuns valem para todos.
COMUNS=(--rm --read-only --network none --cgroupns private --memory 2g --pids-limit 256
  --tmpfs /run/caixa:rw,exec,dev,nosuid,size=1g,mode=0700 -v "$VERSAO":/versao:ro)
CAPACIDADES=(--cap-drop ALL --cap-add SYS_ADMIN --cap-add MKNOD --cap-add CHOWN --cap-add SETUID
  --cap-add SETGID --cap-add SYS_CHROOT --cap-add DAC_OVERRIDE --cap-add FOWNER --cap-add KILL
  --device /dev/kvm --security-opt no-new-privileges)
OPCOES_A1=("${CAPACIDADES[@]}" --security-opt "apparmor=$PERFIL")
OPCOES_A2=("${OPCOES_A1[@]}")
OPCOES_A3=("${OPCOES_A1[@]}" --security-opt "seccomp=$SECCOMP_CAIXA")
OPCOES_D1=("${OPCOES_A1[@]}" --security-opt seccomp=unconfined)
OPCOES_D2=("${CAPACIDADES[@]}" --security-opt apparmor=unconfined)
OPCOES_D3=(--privileged)

declare -A SITUACAO
declare -A OPCOES_USADAS

rodar_degrau() {
  # rodar_degrau DEGRAU COM_CGROUP OPÇÕES...: roda o contêiner da porta com as opções
  # comuns mais as do degrau e diz se passou.
  local degrau="$1" com_cgroup="$2"
  shift 2
  local nome="porta-${degrau,,}"
  local saida="$SAIDA/$degrau.txt"
  local t0 codigo situacao
  echo "== degrau $degrau"
  OPCOES_USADAS[$degrau]="${COMUNS[*]} $* -e COM_CGROUP=$com_cgroup"
  echo "OPCOES $degrau: ${OPCOES_USADAS[$degrau]}"
  t0="$(cut -d' ' -f1 /proc/uptime)"
  docker rm -f "$nome" >/dev/null 2>&1
  timeout 180 docker run --name "$nome" "${COMUNS[@]}" "$@" -e "COM_CGROUP=$com_cgroup" \
    "$IMAGEM" /bin/dash /porta/dentro-do-conteiner.sh > "$saida" 2>&1
  codigo=$?
  docker rm -f "$nome" >/dev/null 2>&1
  sed 's/^/  /' "$saida"
  if [ "$codigo" -eq 0 ] && grep -q '^PORTA-DENTRO ok ' "$saida"; then
    situacao=ok
  else
    situacao=falhou
  fi
  SITUACAO[$degrau]=$situacao
  echo "PORTA $degrau $situacao"
  negacoes_desde "$t0" > "$SAIDA/negacoes-$degrau.txt"
  if [ "$situacao" = falhou ]; then
    echo "  docker run saiu com $codigo; negações do núcleo neste degrau (últimas 20 linhas):"
    tail -n 20 "$SAIDA/negacoes-$degrau.txt" | sed 's/^/  /'
  fi
  if pgrep -x firecracker >/dev/null; then
    echo "  SOBRA: processo firecracker vivo no hospedeiro depois do degrau: $(pgrep -ax firecracker | head -n 3)"
  fi
}

rodar_degrau A1 1 "${OPCOES_A1[@]}"
rodar_degrau A2 0 "${OPCOES_A2[@]}"
if [ -n "$SECCOMP_CAIXA" ]; then
  rodar_degrau A3 1 "${OPCOES_A3[@]}"
else
  echo "== degrau A3"
  echo "PORTA A3 falhou"
  echo "  não rodou: o perfil seccomp da caixa não passou na conferência acima"
  SITUACAO[A3]=falhou
fi
rodar_degrau D1 1 "${OPCOES_D1[@]}"
rodar_degrau D2 1 "${OPCOES_D2[@]}"
rodar_degrau D3 1 "${OPCOES_D3[@]}"

echo "== resultado"
for degrau in A1 A2 A3 D1 D2 D3; do
  if [ "${SITUACAO[$degrau]}" = ok ]; then
    echo "OPCOES QUE PASSARAM $degrau: ${OPCOES_USADAS[$degrau]}"
  fi
done
gcloud storage cp "$SAIDA"/* "$DEPOSITO/saidas/caixa/$TAREFA/" >/dev/null 2>&1 \
  && echo "saídas guardadas em saidas/caixa/$TAREFA/" || echo "FALHA ao guardar as saídas no depósito"
echo "== fim $(date -u +%H:%M:%S)"
echo "RESULTADO PORTA: A1=${SITUACAO[A1]} A2=${SITUACAO[A2]} A3=${SITUACAO[A3]} D1=${SITUACAO[D1]} D2=${SITUACAO[D2]} D3=${SITUACAO[D3]}"
