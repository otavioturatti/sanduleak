"""Configuração da máquina virtual Firecracker e comando do jailer que a sobe.

É aqui que a regra "sem rede" vira código:
  - a configuração só tem `boot-source`, `drives` e `machine-config`; interface de
    rede, `vsock`, `mmds-config` ou qualquer outra chave é recusada por
    `conferir_sem_rede`;
  - o comando começa com `unshare --net --`, então o jailer e o Firecracker nascem
    num espaço de rede novo e vazio, e nunca recebem `--netns`;
  - nada do ambiente do serviço entra no comando. Quem lança o processo passa
    `env={}` (Tarefa 7), e o código de acesso nunca chega à máquina virtual.

Os caminhos da configuração (`/vmlinux`, `/raiz.ext4`, `/entrada.img`, `/saida.img`,
`/maquina.json`) são vistos de dentro da jaula do jailer, que faz `chroot` em
`<base_jaulas>/firecracker/<id>/root`.
"""

import re
import uuid
from pathlib import Path

from ia.caixa.limites import Limites, tamanho_do_disco_de_saida

# Linha do núcleo "sem_serial", medida em 23/11/2026: sem porta serial, sem console.
LINHA_DO_NUCLEO = (
    "8250.nr_uarts=0 quiet loglevel=0 reboot=k panic=-1 pci=off ro init=/sbin/init "
    "i8042.noaux i8042.nomux i8042.nopnp i8042.dumbkbd random.trust_cpu=on"
)

# Cada vaga roda com um usuário e um grupo próprios: 64001, 64002, ...
UID_BASE = 64001

# cgroup pai, criado na partida do serviço, onde o jailer põe `caixa/<id>`.
CGROUP_PAI = "caixa"
PERIODO_CPU_US = 100_000   # período do `cpu.max`, em microssegundos
PIDS_MAX = 32              # processos e linhas de execução do Firecracker
ARQUIVOS_ABERTOS = 256     # `no-file` do processo do Firecracker

CONFIGURACAO = "/maquina.json"

# O que a configuração pode ter, e nada mais.
_SECOES = frozenset({"boot-source", "drives", "machine-config"})
_CAMPOS = {
    "boot-source": frozenset({"kernel_image_path", "boot_args"}),
    "machine-config": frozenset({"vcpu_count", "mem_size_mib", "smt"}),
}
_CAMPOS_DO_DISCO = frozenset({"drive_id", "path_on_host", "is_root_device", "is_read_only"})

_ID_DE_MAQUINA = re.compile(r"[0-9a-f]{32}")


def uid_da_vaga(vaga: int, lim: Limites) -> int:
    """Usuário (e grupo) do Firecracker na vaga `vaga`, de 0 a `lim.simultaneos - 1`."""
    if isinstance(vaga, bool) or not isinstance(vaga, int):
        raise TypeError("a vaga precisa ser um inteiro")
    if not 0 <= vaga < lim.simultaneos:
        raise ValueError(f"vaga fora da faixa de 0 a {lim.simultaneos - 1}: {vaga}")
    return UID_BASE + vaga


def novo_id_de_maquina() -> str:
    """Identificador novo para cada máquina virtual; nunca reusado."""
    return uuid.uuid4().hex


def configuracao_da_maquina(lim: Limites) -> dict:
    """Configuração do Firecracker: núcleo, três discos e a máquina. Sem rede."""
    return {
        "boot-source": {
            "kernel_image_path": "/vmlinux",
            "boot_args": LINHA_DO_NUCLEO,
        },
        # A ordem importa: raiz em /dev/vda, entrada em /dev/vdb, saída em /dev/vdc.
        "drives": [
            {"drive_id": "raiz", "path_on_host": "/raiz.ext4",
             "is_root_device": True, "is_read_only": True},
            {"drive_id": "entrada", "path_on_host": "/entrada.img",
             "is_root_device": False, "is_read_only": True},
            {"drive_id": "saida", "path_on_host": "/saida.img",
             "is_root_device": False, "is_read_only": False},
        ],
        "machine-config": {
            "vcpu_count": lim.processadores,
            "mem_size_mib": lim.memoria_mib,
            "smt": False,
        },
    }


def conferir_sem_rede(conf: dict) -> None:
    """Levanta ValueError se a configuração tiver qualquer coisa além do permitido.

    Lista do que pode, e não do que não pode: interface de rede, `vsock`,
    `mmds-config`, registro, métricas, disco ligado a soquete (`socket`) e qualquer
    chave desconhecida são recusados.
    """
    if not isinstance(conf, dict):
        raise ValueError("a configuração da máquina virtual precisa ser um dicionário")
    if set(conf) != _SECOES:
        sobra = sorted(set(conf) - _SECOES)
        falta = sorted(_SECOES - set(conf))
        raise ValueError(f"configuração fora do permitido: sobra {sobra}, falta {falta}")
    for secao, permitidos in _CAMPOS.items():
        _conferir_campos(conf[secao], permitidos, secao)
    discos = conf["drives"]
    if not isinstance(discos, list):
        raise ValueError("`drives` precisa ser uma lista")
    for disco in discos:
        _conferir_campos(disco, _CAMPOS_DO_DISCO, "drives")


def _conferir_campos(secao, permitidos: frozenset, nome: str) -> None:
    if not isinstance(secao, dict):
        raise ValueError(f"`{nome}` precisa ser um dicionário")
    sobra = sorted(set(secao) - permitidos)
    if sobra:
        raise ValueError(f"campo fora do permitido em `{nome}`: {sobra}")


def memoria_do_processo_bytes(lim: Limites) -> int:
    """Teto de memória do cgroup do Firecracker.

    Soma a memória da máquina virtual, a folga do processo e o disco de saída, porque
    as páginas do disco em memória (`tmpfs`) escritas pelo Firecracker contam no
    cgroup dele.
    """
    return (lim.memoria_mib + lim.memoria_extra_mib) * 2**20 + tamanho_do_disco_de_saida(lim)


def comando_do_jailer(*, id_maquina: str, vaga: int, lim: Limites, versao: Path,
                      base_jaulas: Path, com_cgroup: bool) -> list[str]:
    """Linha de comando que sobe uma máquina virtual num espaço de rede vazio.

    `versao` é a pasta com `jailer` e `firecracker`; `base_jaulas` é a base das
    jaulas (`--chroot-base-dir`). Com `com_cgroup`, o Firecracker fica no cgroup
    `caixa/<id>` com teto de memória, sem troca, um teto de processador e de
    processos. Sem ele, nenhuma opção de cgroup é passada.
    """
    if not isinstance(id_maquina, str) or not _ID_DE_MAQUINA.fullmatch(id_maquina):
        raise ValueError("identificador de máquina inválido (esperado uuid4().hex)")
    uid = str(uid_da_vaga(vaga, lim))
    versao = _absoluto(versao, "versao")
    base_jaulas = _absoluto(base_jaulas, "base_jaulas")

    cmd = [
        "unshare", "--net", "--",
        (versao / "jailer").as_posix(),
        "--id", id_maquina,
        "--exec-file", (versao / "firecracker").as_posix(),
        "--uid", uid,
        "--gid", uid,
        "--chroot-base-dir", base_jaulas.as_posix(),
    ]
    if com_cgroup:
        cmd += [
            "--cgroup-version", "2",
            "--parent-cgroup", CGROUP_PAI,
            "--cgroup", f"memory.max={memoria_do_processo_bytes(lim)}",
            "--cgroup", "memory.swap.max=0",
            "--cgroup", f"cpu.max={lim.processadores * PERIODO_CPU_US} {PERIODO_CPU_US}",
            "--cgroup", f"pids.max={PIDS_MAX}",
        ]
    cmd += [
        "--resource-limit", f"fsize={tamanho_do_disco_de_saida(lim)}",
        "--resource-limit", f"no-file={ARQUIVOS_ABERTOS}",
        "--", "--no-api", "--config-file", CONFIGURACAO,
    ]
    return cmd


def _absoluto(caminho: Path, nome: str) -> Path:
    """Recusa caminho relativo: o processo não tem diretório de trabalho fixo.

    Aceita o caminho absoluto da plataforma (no Windows, `C:/...`, usado pelos
    testes sobre `tmp_path`) e o que começa com `/` na forma POSIX (no Windows,
    `Path("/v")` não é absoluto, mas é o caminho que o comando leva ao Linux).
    """
    caminho = Path(caminho)
    if not (caminho.is_absolute() or caminho.as_posix().startswith("/")):
        raise ValueError(f"`{nome}` precisa ser um caminho absoluto: {caminho.as_posix()}")
    return caminho
