"""Firecracker falso para os testes do executor.

Uso: `python3 -I vmm_falso.py MODO SAIDA`, onde SAIDA é o disco de saída (já existe).

Modos:
  estado        escreve um corpo e um bloco de estado válido e dorme;
  sai           sai sem escrever nada;
  nunca         dorme para sempre, sem escrever;
  estado_e_sai  escreve o bloco válido e sai logo;
  impossivel    escreve um bloco com marca e SHA-256 certos e situação impossível, e dorme.

Só a biblioteca padrão e nada de `ia`: roda isolado (`-I`), como um processo de fora.
O bloco segue a seção de formatos: `struct.pack("<8sII32sIQ", ...)` nos bytes 0 a 59
e o SHA-256 deles nos bytes 60 a 91; o corpo começa no byte 4096.
"""

import hashlib
import os
import struct
import sys
import time

_CAMPOS = struct.Struct("<8sII32sIQ")
_INICIO_DO_CORPO = 4096
_CORPO = b"quadro ficticio do vmm falso"


def _bloco(situacao: int, total: int, bytes_corpo: int) -> bytes:
    campos = _CAMPOS.pack(b"SDLKSA01", 1, situacao, bytes(32), total, bytes_corpo)
    return campos + hashlib.sha256(campos).digest()


def _escrever(saida: str, bloco: bytes) -> None:
    # Como o programa de dentro: primeiro o corpo, depois o bloco de estado.
    with open(saida, "r+b") as arquivo:
        arquivo.seek(_INICIO_DO_CORPO)
        arquivo.write(_CORPO)
        arquivo.flush()
        os.fsync(arquivo.fileno())
        arquivo.seek(0)
        arquivo.write(bloco)
        arquivo.flush()
        os.fsync(arquivo.fileno())


def _dormir_para_sempre() -> None:
    while True:
        time.sleep(60)


def principal(argv: list) -> int:
    if len(argv) != 2:
        print("uso: vmm_falso.py MODO SAIDA", file=sys.stderr)
        return 2
    modo, saida = argv
    if modo == "estado":
        _escrever(saida, _bloco(1, 1, len(_CORPO)))
        _dormir_para_sempre()
    elif modo == "sai":
        return 0
    elif modo == "nunca":
        _dormir_para_sempre()
    elif modo == "estado_e_sai":
        _escrever(saida, _bloco(1, 1, len(_CORPO)))
        return 0
    elif modo == "impossivel":
        _escrever(saida, _bloco(9, 1, len(_CORPO)))
        _dormir_para_sempre()
    print(f"modo desconhecido: {modo}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
