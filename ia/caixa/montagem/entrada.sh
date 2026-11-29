#!/bin/dash
# Entrada do contêiner do serviço da caixa (Tarefa 12 do plano da caixa). Fica em
# /app/entrada.sh na imagem caixa-hospedeiro e roda como ENTRYPOINT, com
# /bin/dash /app/entrada.sh e os argumentos do docker run depois da imagem.
#
# Sem SEM_CGROUP=1 no ambiente (o degrau A3 da Tarefa 1, cgroup por máquina virtual),
# remonta /sys/fs/cgroup com escrita, na forma que passou na Tarefa 1: com origem e
# destino na linha, o mount não junta as opções da montagem atual e a chamada leva só
# MS_REMOUNT, que é o que a regra "mount options=(rw,remount) -> /sys/fs/cgroup/" do
# perfil caixa-jailer aceita. Se a remontagem falha, sai com 2 e uma linha
# "PARTIDA RECUSADA: cgroup: ...", como a partida faz.
#
# Depois, exec do Python: a partida vira o processo 1 do contêiner, recebe o SIGTERM do
# docker stop, e quando ela termina o espaço de processos do contêiner morre junto com
# qualquer máquina virtual. Os argumentos passam como vieram ("$@").
set -u

if [ "${SEM_CGROUP:-}" != "1" ]; then
  if ! /bin/mount -o remount,rw cgroup2 /sys/fs/cgroup; then
    echo "PARTIDA RECUSADA: cgroup: não deu para remontar /sys/fs/cgroup com escrita" >&2
    exit 2
  fi
fi

exec /usr/bin/python3 -B -s -m ia.caixa.hospedeiro.partida "$@"
