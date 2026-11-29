#!/bin/dash
# Porta do contêiner com o jailer, lado de dentro (Tarefa 1 do plano da caixa).
#
# Roda como primeiro processo de um contêiner da imagem caixa-porta:1, lançado pelo
# roteiro V-20261123-03-caixa-porta-conteiner.sh, uma vez por degrau. Responde se, com
# as opções do docker run daquele degrau, o hospedeiro consegue fazer o que a caixa faz:
#   (a) com COM_CGROUP=1: remonta /sys/fs/cgroup com escrita, passa todos os processos
#       para /sys/fs/cgroup/servico, liga memory, cpu e pids na raiz e cria
#       /sys/fs/cgroup/caixa com os mesmos controladores;
#   (b) copia /versao/{firecracker,jailer,vmlinux,raiz-porta.ext4} para /run/caixa/versao/
#       e monta a jaula /run/caixa/jaulas/firecracker/<id>/root/ com o núcleo e a raiz
#       por ligação física, um disco de saída de 1 MiB do usuário 64001 e a configuração
#       da máquina virtual, com dois discos e sem rede;
#   (c) roda o jailer num espaço de rede vazio, com prazo de 20 s;
#   (d) passa se o disco de saída começa com VIVA, que o /sbin/init da raiz grava;
#   (e) apaga a jaula e o cgroup.
# Termina com uma única linha de resultado:
#   PORTA-DENTRO ok ms=<n>
#   PORTA-DENTRO falhou etapa=<etapa> erro=<mensagem curta>
# Se a máquina virtual não gravou VIVA, imprime antes até 20 linhas do que o jailer e o
# Firecracker escreveram, com o prefixo "PORTA-DENTRO registro:".
#
# Só usa o que a imagem tem: dash, unshare, mount, mkdir, ln, cp, rm, rmdir, cat, chown,
# chmod, truncate, head, sleep e timeout. Nenhum segredo nem dado de saúde passa aqui.
set -u
umask 022
PATH=/usr/bin:/bin
export PATH

TRABALHO=/run/caixa
VERSAO=$TRABALHO/versao
JAULAS=$TRABALHO/jaulas
CG=/sys/fs/cgroup
ERROS=$TRABALHO/erros.txt
REGISTRO=$TRABALHO/jailer.log
UID_DA_MAQUINA=64001
PRAZO_S=20
COM_CGROUP=${COM_CGROUP:-1}
# A linha "sem_serial" medida em 23/11, a mesma da Tarefa 6.
LINHA_DO_NUCLEO="8250.nr_uarts=0 quiet loglevel=0 reboot=k panic=-1 pci=off ro init=/sbin/init i8042.noaux i8042.nomux i8042.nopnp i8042.dumbkbd random.trust_cpu=on"

etapa=inicio
ID=
RAIZ_DA_JAULA=
cgroup_da_caixa=0
motivo_da_limpeza=
u1= u2= u3= u4= u5=

agora_ms() {
  # Milissegundos desde a partida do núcleo, com resolução de 10 ms (/proc/uptime).
  local segundos fracao resto
  read -r segundos resto < /proc/uptime
  fracao=${segundos#*.}
  segundos=${segundos%.*}
  fracao=${fracao#0}
  echo $((segundos * 1000 + fracao * 10))
}

ultima_linha() {
  # Imprime a última linha não vazia do arquivo $1, cortada em 160 bytes.
  local linha ultima
  ultima=
  if [ -r "$1" ]; then
    while IFS= read -r linha || [ -n "$linha" ]; do
      [ -n "$linha" ] && ultima=$linha
    done < "$1"
  fi
  [ -n "$ultima" ] || ultima="sem mensagem"
  printf '%.160s\n' "$ultima"
}

mostrar_registro() {
  # Imprime as últimas 20 linhas do que o jailer e o Firecracker escreveram.
  local total n linha
  total=0
  n=0
  [ -r "$REGISTRO" ] || return 0
  while IFS= read -r linha || [ -n "$linha" ]; do
    total=$((total + 1))
  done < "$REGISTRO"
  while IFS= read -r linha || [ -n "$linha" ]; do
    n=$((n + 1))
    if [ "$n" -gt $((total - 20)) ]; then
      printf 'PORTA-DENTRO registro: %.200s\n' "$linha"
    fi
  done < "$REGISTRO"
}

rodar() {
  # rodar COMANDO...: roda o comando e guarda a saída de erros em $ERROS.
  "$@" 2>"$ERROS"
}

escrever() {
  # escrever ARQUIVO TEXTO: grava TEXTO em ARQUIVO (um arquivo do cgroup, em geral). O
  # subprocesso faz a mensagem de erro da própria gravação cair em $ERROS.
  (printf '%s\n' "$2" > "$1") 2>"$ERROS"
}

limpar() {
  # Apaga a jaula e o cgroup da máquina virtual e o cgroup "caixa". Devolve 1, com o
  # motivo em $motivo_da_limpeza, se alguma coisa ficou.
  local tentativa sobrou
  sobrou=0
  motivo_da_limpeza=
  if [ -n "$ID" ] && [ "$cgroup_da_caixa" = 1 ] && [ -d "$CG/caixa/$ID" ]; then
    if [ -e "$CG/caixa/$ID/cgroup.kill" ]; then
      escrever "$CG/caixa/$ID/cgroup.kill" 1
    fi
    tentativa=0
    while [ -d "$CG/caixa/$ID" ] && [ "$tentativa" -lt 50 ]; do
      rmdir "$CG/caixa/$ID" 2>"$ERROS" || sleep 0.1
      tentativa=$((tentativa + 1))
    done
    if [ -d "$CG/caixa/$ID" ]; then
      sobrou=1
      motivo_da_limpeza="sobrou o cgroup caixa/$ID: $(ultima_linha "$ERROS")"
    fi
  fi
  if [ -n "$ID" ] && [ -e "$JAULAS/firecracker/$ID" ]; then
    rm -rf "$JAULAS/firecracker/$ID" 2>"$ERROS"
    if [ -e "$JAULAS/firecracker/$ID" ]; then
      sobrou=1
      motivo_da_limpeza="${motivo_da_limpeza:+$motivo_da_limpeza; }sobrou a jaula: $(ultima_linha "$ERROS")"
    fi
  fi
  if [ "$cgroup_da_caixa" = 1 ] && [ -d "$CG/caixa" ]; then
    if ! rmdir "$CG/caixa" 2>"$ERROS"; then
      sobrou=1
      motivo_da_limpeza="${motivo_da_limpeza:+$motivo_da_limpeza; }sobrou o cgroup caixa: $(ultima_linha "$ERROS")"
    fi
  fi
  return "$sobrou"
}

falhar() {
  # falhar MENSAGEM: limpa o que der e imprime a linha de falha da etapa atual.
  local mensagem
  mensagem=$1
  limpar >/dev/null 2>&1
  printf 'PORTA-DENTRO falhou etapa=%s erro=%.160s\n' "$etapa" "$mensagem"
  exit 1
}

case "$COM_CGROUP" in
  0 | 1) ;;
  *) falhar "COM_CGROUP precisa ser 0 ou 1" ;;
esac
echo "PORTA-DENTRO COM_CGROUP=$COM_CGROUP"

# (a) cgroup: o serviço sai da raiz do cgroup do contêiner e as máquinas virtuais
# ficam debaixo de /sys/fs/cgroup/caixa.
if [ "$COM_CGROUP" = 1 ]; then
  etapa=cgroup_remontar
  # Com origem e destino na linha, o mount não junta as opções da montagem atual
  # (nosuid, nodev, noexec, relatime) e a chamada leva só MS_REMOUNT, que é o que a
  # regra "mount options=(rw,remount) -> /sys/fs/cgroup/" do perfil caixa-jailer aceita.
  rodar mount -o remount,rw cgroup2 "$CG" || falhar "$(ultima_linha "$ERROS")"

  etapa=cgroup_servico
  rodar mkdir -p "$CG/servico" || falhar "$(ultima_linha "$ERROS")"
  for tentativa in 1 2 3; do
    while IFS= read -r pid; do
      (printf '%s\n' "$pid" > "$CG/servico/cgroup.procs") 2>/dev/null
    done < "$CG/cgroup.procs"
    [ -z "$(cat "$CG/cgroup.procs")" ] && break
  done
  [ -z "$(cat "$CG/cgroup.procs" 2>/dev/null)" ] || falhar "processos continuam na raiz do cgroup do contêiner"

  etapa=cgroup_controladores
  escrever "$CG/cgroup.subtree_control" "+memory +cpu +pids" || falhar "$(ultima_linha "$ERROS")"
  rodar mkdir "$CG/caixa" || falhar "$(ultima_linha "$ERROS")"
  cgroup_da_caixa=1
  escrever "$CG/caixa/cgroup.subtree_control" "+memory +cpu +pids" || falhar "$(ultima_linha "$ERROS")"
fi

# (b) versão e jaula.
etapa=copiar_versao
rodar mkdir -p "$VERSAO" || falhar "$(ultima_linha "$ERROS")"
for nome in firecracker jailer vmlinux raiz-porta.ext4; do
  rodar cp "/versao/$nome" "$VERSAO/$nome" || falhar "$(ultima_linha "$ERROS")"
done
rodar chmod 0555 "$VERSAO/firecracker" "$VERSAO/jailer" || falhar "$(ultima_linha "$ERROS")"
rodar chmod 0444 "$VERSAO/vmlinux" "$VERSAO/raiz-porta.ext4" || falhar "$(ultima_linha "$ERROS")"

etapa=montar_jaula
IFS=- read -r u1 u2 u3 u4 u5 < /proc/sys/kernel/random/uuid
ID=$u1$u2$u3$u4$u5
case "$ID" in
  '' | *[!0-9a-f]*)
    ID=
    falhar "identificador da máquina inválido"
    ;;
esac
RAIZ_DA_JAULA=$JAULAS/firecracker/$ID/root
rodar mkdir -p "$RAIZ_DA_JAULA" || falhar "$(ultima_linha "$ERROS")"
rodar ln "$VERSAO/vmlinux" "$RAIZ_DA_JAULA/vmlinux" || falhar "$(ultima_linha "$ERROS")"
rodar ln "$VERSAO/raiz-porta.ext4" "$RAIZ_DA_JAULA/raiz.ext4" || falhar "$(ultima_linha "$ERROS")"
rodar truncate -s 1M "$RAIZ_DA_JAULA/saida.img" || falhar "$(ultima_linha "$ERROS")"
rodar chown "$UID_DA_MAQUINA:$UID_DA_MAQUINA" "$RAIZ_DA_JAULA/saida.img" || falhar "$(ultima_linha "$ERROS")"
rodar chmod 0600 "$RAIZ_DA_JAULA/saida.img" || falhar "$(ultima_linha "$ERROS")"
(
  cat > "$RAIZ_DA_JAULA/maquina.json" << FIM_DA_CONFIGURACAO
{
 "boot-source": {"kernel_image_path": "/vmlinux", "boot_args": "$LINHA_DO_NUCLEO"},
 "drives": [
  {"drive_id": "raiz", "path_on_host": "/raiz.ext4", "is_root_device": true, "is_read_only": true},
  {"drive_id": "saida", "path_on_host": "/saida.img", "is_root_device": false, "is_read_only": false}
 ],
 "machine-config": {"vcpu_count": 1, "mem_size_mib": 512, "smt": false}
}
FIM_DA_CONFIGURACAO
) 2>"$ERROS" || falhar "$(ultima_linha "$ERROS")"
rodar chmod 0444 "$RAIZ_DA_JAULA/maquina.json" || falhar "$(ultima_linha "$ERROS")"

# (c) jailer num espaço de rede vazio. Com COM_CGROUP=1, o Firecracker fica num cgroup
# próprio debaixo de /sys/fs/cgroup/caixa, com 640 MiB e um processador.
etapa=jailer
set -- --id "$ID" --exec-file "$VERSAO/firecracker" --uid "$UID_DA_MAQUINA" --gid "$UID_DA_MAQUINA" \
  --chroot-base-dir "$JAULAS"
if [ "$COM_CGROUP" = 1 ]; then
  set -- "$@" --cgroup-version 2 --parent-cgroup caixa --cgroup memory.max=671088640 \
    --cgroup "cpu.max=100000 100000"
fi
set -- "$@" -- --no-api --config-file /maquina.json
inicio=$(agora_ms)
timeout -k 2 "$PRAZO_S" unshare --net -- "$VERSAO/jailer" "$@" < /dev/null > "$REGISTRO" 2>&1
codigo=$?
fim=$(agora_ms)
echo "PORTA-DENTRO jailer saiu com $codigo depois de $((fim - inicio)) ms"

# (d) a máquina virtual gravou VIVA?
etapa=conferir_saida
marca=$(head -c 4 "$RAIZ_DA_JAULA/saida.img" 2>"$ERROS")
if [ "$marca" != VIVA ]; then
  mostrar_registro
  case "$codigo" in
    124 | 137) falhar "prazo de $PRAZO_S s esgotado (código $codigo): $(ultima_linha "$REGISTRO")" ;;
    *) falhar "sem VIVA no disco de saída, jailer saiu com $codigo: $(ultima_linha "$REGISTRO")" ;;
  esac
fi
ms=$((fim - inicio))

# (e) limpeza.
etapa=limpeza
limpar || falhar "$motivo_da_limpeza"
echo "PORTA-DENTRO ok ms=$ms"
