"""Perfil seccomp da caixa: o padrão do Docker 29.1.3 mais só a regra do pivot_root."""

import copy
import hashlib
import json
from pathlib import Path

import pytest

from ia.caixa.montagem.gerar_seccomp import (
    BASE,
    REGRA_ACRESCENTADA,
    SAIDA,
    SHA256_DA_BASE,
    gerar,
    principal,
    serializar,
)

MONTAGEM = Path(__file__).resolve().parents[1] / "montagem"


def _ler(caminho):
    return json.loads(caminho.read_text(encoding="utf-8"))


def _bytes_lf(caminho):
    # O git com core.autocrlf pode trocar LF por CRLF na cópia de trabalho do Windows;
    # o hash fixado é o do arquivo com LF, como veio do repositório moby.
    return caminho.read_bytes().replace(b"\r\n", b"\n")


def test_caminhos_padrao():
    assert BASE == MONTAGEM / "seccomp-docker-29.1.3.json"
    assert SAIDA == MONTAGEM / "seccomp-caixa.json"


def test_base_e_a_do_docker_29_1_3():
    assert SHA256_DA_BASE == "01536f1d1df938ae611eba20d6349e0de7a99b6ecdee1549427a0b01b8301e28"
    assert hashlib.sha256(_bytes_lf(BASE)).hexdigest() == SHA256_DA_BASE


def test_pivot_root_negado_na_base():
    base = _ler(BASE)
    assert base["defaultAction"] == "SCMP_ACT_ERRNO"
    assert all("pivot_root" not in regra["names"] for regra in base["syscalls"])


def test_regra_acrescentada():
    assert REGRA_ACRESCENTADA == {
        "names": ["pivot_root"],
        "action": "SCMP_ACT_ALLOW",
        "includes": {"caps": ["CAP_SYS_ADMIN"]},
    }


def test_unica_diferenca_e_a_regra_acrescentada():
    base = _ler(BASE)
    caixa = _ler(SAIDA)
    assert set(caixa) == set(base)
    for chave in base:
        if chave != "syscalls":
            assert caixa[chave] == base[chave], chave
    assert caixa["syscalls"][:-1] == base["syscalls"]
    assert caixa["syscalls"][-1] == REGRA_ACRESCENTADA
    nomes_base = {n for regra in base["syscalls"] for n in regra["names"]}
    nomes_caixa = {n for regra in caixa["syscalls"] for n in regra["names"]}
    assert nomes_caixa - nomes_base == {"pivot_root"}


def test_arquivo_guardado_bate_com_o_gerador():
    esperado = serializar(gerar(_ler(BASE))).encode("utf-8")
    assert _bytes_lf(SAIDA) == esperado


def test_gerar_nao_altera_a_base():
    base = _ler(BASE)
    copia = copy.deepcopy(base)
    gerar(base)
    assert base == copia


def test_gerar_recusa_base_que_ja_tem_pivot_root():
    base = _ler(BASE)
    base["syscalls"].append({"names": ["pivot_root"], "action": "SCMP_ACT_ALLOW"})
    with pytest.raises(ValueError):
        gerar(base)


def test_principal_grava_a_saida(tmp_path):
    saida = tmp_path / "seccomp-caixa.json"
    assert principal(["--base", str(BASE), "--saida", str(saida)]) == 0
    assert saida.read_bytes() == _bytes_lf(SAIDA)


def test_principal_recusa_base_com_hash_errado(tmp_path):
    base = tmp_path / "base.json"
    base.write_text(json.dumps(_ler(BASE)), encoding="utf-8")
    saida = tmp_path / "seccomp-caixa.json"
    assert principal(["--base", str(base), "--saida", str(saida)]) == 2
    assert not saida.exists()
