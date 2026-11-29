#!/bin/bash
# Liga ou desliga a telemetria das placas e do processador.
#
# Uso: telemetria.sh iniciar|parar
#
# Grava em /dados/saida/telemetria/, com a hora de início no nome:
#   placas-<hora>.csv       a cada 500 ms, de todas as placas: horário, índice,
#                           estado de energia, relógio gráfico, do multiprocessador
#                           e da memória, potência e limite, temperatura, uso,
#                           memória usada, geração e largura do PCIe e o motivo de
#                           redução de velocidade (máscara em hexadecimal).
#   placas-<hora>.campos    os campos que de fato foram pedidos ao nvidia-smi.
#   processador-<hora>.csv  a cada 1 s: uso de cada núcleo, lido de /proc/stat,
#                           mais o uso e o tempo estrangulado do contêiner (cgroup)
#                           e a memória disponível.
#
# Motivo de redução (clocks_event_reasons.active; nos drivers antigos o nome é
# clocks_throttle_reasons.active), bits da máscara:
#   0x1 placa ociosa            0x2 relógio fixado por aplicação
#   0x4 limite de potência      0x8 redução por hardware
#   0x10 sincronia de reforço   0x20 limite térmico por software
#   0x40 limite térmico do hardware   0x80 freio de potência do hardware
#   0x100 relógio do monitor
#
# Atenção: /proc/stat dentro do contêiner mostra os núcleos da máquina física
# inteira, inclusive os de outros clientes. O que é do contêiner é a coluna
# conteiner_nucleos_em_uso (uso medido pelo cgroup, em núcleos) e
# conteiner_estrangulado_s (tempo em que o limite de processador segurou o
# contêiner naquele segundo).
set -u -o pipefail
source "$(dirname "${BASH_SOURCE[0]}")/comum.sh"

DIR="$SAIDA/telemetria"
PIDS="$ESTADO/telemetria.pids"

alguem_vivo() {
  [ -s "$PIDS" ] || return 1
  local p
  for p in $(cat "$PIDS"); do vivo "$p" && return 0; done
  return 1
}

IFS= read -r -d '' CODIGO_PROCESSADOR <<'PY'
import sys, time, datetime

arquivo = sys.argv[1]

def ler_stat():
    nucleos = {}
    with open("/proc/stat") as f:
        for linha in f:
            if not linha.startswith("cpu"):
                continue
            p = linha.split()
            v = [int(x) for x in p[1:9]]          # user..steal; guest já está em user
            ocioso = v[3] + v[4]                   # idle + iowait
            nucleos[p[0]] = (ocioso, sum(v))
    return nucleos

def ler_cgroup():
    """Segundos de processador usados pelo contêiner e segundos estrangulado."""
    try:
        kv = dict(l.split() for l in open("/sys/fs/cgroup/cpu.stat"))
        return int(kv["usage_usec"]) / 1e6, int(kv.get("throttled_usec", 0)) / 1e6
    except Exception:
        pass
    for base in ("/sys/fs/cgroup/cpuacct", "/sys/fs/cgroup/cpu,cpuacct"):
        try:
            uso = int(open(base + "/cpuacct.usage").read()) / 1e9
            try:
                kv = dict(l.split() for l in open(base.replace("cpuacct", "cpu") + "/cpu.stat"))
                estr = int(kv.get("throttled_time", 0)) / 1e9
            except Exception:
                estr = 0.0
            return uso, estr
        except Exception:
            continue
    return None, None

def memoria_disponivel_mb():
    for linha in open("/proc/meminfo"):
        if linha.startswith("MemAvailable:"):
            return int(linha.split()[1]) // 1024
    return ""

antes, cg_antes, t_antes = ler_stat(), ler_cgroup(), time.monotonic()
nomes = ["cpu"] + sorted((k for k in antes if k != "cpu"), key=lambda k: int(k[3:]))
with open(arquivo, "w", buffering=1) as saida:
    saida.write("horario_utc,total_pct," + ",".join(n + "_pct" for n in nomes[1:])
                + ",conteiner_nucleos_em_uso,conteiner_estrangulado_s,memoria_disponivel_mb\n")
    proximo = time.monotonic() + 1.0
    while True:
        time.sleep(max(0.0, proximo - time.monotonic()))
        proximo += 1.0
        agora, cg_agora, t_agora = ler_stat(), ler_cgroup(), time.monotonic()
        valores = []
        for n in nomes:
            o0, t0 = antes.get(n, (0, 0))
            o1, t1 = agora.get(n, (0, 0))
            dt = t1 - t0
            valores.append(f"{100.0 * (1 - (o1 - o0) / dt):.1f}" if dt > 0 else "")
        if cg_agora[0] is not None and cg_antes[0] is not None:
            nucleos = f"{(cg_agora[0] - cg_antes[0]) / (t_agora - t_antes):.2f}"
            estr = f"{cg_agora[1] - cg_antes[1]:.3f}"
        else:
            nucleos, estr = "", ""
        horario = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")
        saida.write(f"{horario},{','.join(valores)},{nucleos},{estr},{memoria_disponivel_mb()}\n")
        antes, cg_antes, t_antes = agora, cg_agora, t_agora
PY

iniciar() {
  if alguem_vivo; then
    echo "a telemetria já está gravando (PIDs $(tr '\n' ' ' < "$PIDS"))"
    return 0
  fi
  local marca ajuda motivo campos validos c
  mkdir -p "$DIR" "$ESTADO"
  marca=$(marca_arquivo)
  ajuda=$(nvidia-smi --help-query-gpu 2>/dev/null)
  case "$ajuda" in
    *clocks_event_reasons.active*) motivo=clocks_event_reasons.active;;
    *) motivo=clocks_throttle_reasons.active;;
  esac
  campos="timestamp,index,pstate,clocks.gr,clocks.sm,clocks.mem,power.draw,power.limit,enforced.power.limit,temperature.gpu,utilization.gpu,utilization.memory,memory.used,memory.total,pcie.link.gen.current,pcie.link.width.current,$motivo"
  # Se algum campo não existir nesta versão do nvidia-smi, fica só o que funciona.
  if ! nvidia-smi --query-gpu="$campos" --format=csv,noheader >/dev/null 2>&1; then
    validos=""
    for c in ${campos//,/ }; do
      if nvidia-smi --query-gpu="$c" --format=csv,noheader >/dev/null 2>&1; then
        validos="${validos:+$validos,}$c"
      else
        echo "AVISO: o nvidia-smi não aceita o campo $c; segue sem ele"
      fi
    done
    campos="$validos"
  fi
  [ -n "$campos" ] || { echo "FALHOU: nenhum campo aceito pelo nvidia-smi" >&2; return 1; }
  echo "$campos" > "$DIR/placas-$marca.campos"

  : > "$PIDS"
  TZ=UTC setsid nvidia-smi --query-gpu="$campos" --format=csv,nounits -lms 500 \
    -f "$DIR/placas-$marca.csv" < /dev/null > /dev/null 2>> "$DIR/placas-$marca.erros" &
  echo $! >> "$PIDS"
  setsid python3 -u -c "$CODIGO_PROCESSADOR" "$DIR/processador-$marca.csv" \
    < /dev/null > /dev/null 2>> "$DIR/processador-$marca.erros" &
  echo $! >> "$PIDS"
  sleep 2
  if ! alguem_vivo; then
    echo "FALHOU: a telemetria não ficou de pé; veja $DIR/*-$marca.erros" >&2
    return 1
  fi
  echo "telemetria gravando desde $(agora_iso): $DIR/placas-$marca.csv e $DIR/processador-$marca.csv"
}

parar() {
  if [ ! -s "$PIDS" ]; then
    echo "a telemetria não estava gravando"
    return 0
  fi
  local p
  for p in $(cat "$PIDS"); do
    kill -TERM -- "-$p" 2>/dev/null || kill -TERM "$p" 2>/dev/null
  done
  sleep 1
  for p in $(cat "$PIDS"); do
    vivo "$p" && kill -KILL "$p" 2>/dev/null
  done
  rm -f "$PIDS"
  echo "telemetria parada em $(agora_iso)"
}

case "${1:-}" in
  iniciar) iniciar;;
  parar) parar;;
  *) echo "uso: telemetria.sh iniciar|parar" >&2; exit 2;;
esac
