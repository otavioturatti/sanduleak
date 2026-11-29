"""Gera o perfil seccomp da caixa a partir do perfil padrão do Docker 29.1.3.

O perfil padrão do Docker (seccomp-docker-29.1.3.json, cópia byte a byte do arquivo do
repositório moby na etiqueta docker-v29.1.3) nega o pivot_root em qualquer caso, e o
jailer do Firecracker 1.18.0 chama o pivot_root para entrar na jaula
(src/jailer/src/chroot.rs). O perfil da caixa é o padrão mais uma única regra, no fim
da lista: pivot_root permitido só para quem tem CAP_SYS_ADMIN, do mesmo jeito que o
padrão já trata mount, umount2 e unshare. Nada mais muda.

Uso, a partir da raiz do repositório:
    python -m ia.caixa.montagem.gerar_seccomp [--base ARQUIVO] [--saida ARQUIVO]

Só biblioteca padrão; roda em Python 3.10 e 3.14.
"""

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent
BASE = PASTA / "seccomp-docker-29.1.3.json"
SAIDA = PASTA / "seccomp-caixa.json"

# SHA-256 do default.json de github.com/moby/profiles/seccomp v0.1.0, a versão que o
# Docker 29.1.3 usa, como está em vendor/ na etiqueta docker-v29.1.3 do repositório moby.
SHA256_DA_BASE = "01536f1d1df938ae611eba20d6349e0de7a99b6ecdee1549427a0b01b8301e28"

REGRA_ACRESCENTADA = {
    "names": ["pivot_root"],
    "action": "SCMP_ACT_ALLOW",
    "includes": {"caps": ["CAP_SYS_ADMIN"]},
}


def gerar(base: dict) -> dict:
    """Devolve uma cópia de `base` com REGRA_ACRESCENTADA no fim de `syscalls`."""
    regras = base.get("syscalls")
    if not isinstance(regras, list):
        raise ValueError("o perfil base não tem a lista syscalls")
    for regra in regras:
        if "pivot_root" in regra.get("names", []):
            raise ValueError("o perfil base já menciona pivot_root")
    perfil = copy.deepcopy(base)
    perfil["syscalls"].append(copy.deepcopy(REGRA_ACRESCENTADA))
    return perfil


def serializar(perfil: dict) -> str:
    """Mesmo formato do arquivo do Docker (tabulação), com quebra de linha no fim."""
    return json.dumps(perfil, indent="\t", ensure_ascii=False) + "\n"


def principal(argv: list) -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--base", type=Path, default=BASE)
    a.add_argument("--saida", type=Path, default=SAIDA)
    arg = a.parse_args(argv)

    # O git com core.autocrlf pode ter trocado LF por CRLF na cópia de trabalho.
    bruto = arg.base.read_bytes().replace(b"\r\n", b"\n")
    obtido = hashlib.sha256(bruto).hexdigest()
    if obtido != SHA256_DA_BASE:
        print("SECCOMP RECUSADO: o perfil base não é o do Docker 29.1.3 (sha256 %s)" % obtido, file=sys.stderr)
        return 2
    perfil = gerar(json.loads(bruto.decode("utf-8")))
    arg.saida.write_bytes(serializar(perfil).encode("utf-8"))
    print("SECCOMP %s sha256=%s" % (arg.saida.name, hashlib.sha256(arg.saida.read_bytes()).hexdigest()))
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
