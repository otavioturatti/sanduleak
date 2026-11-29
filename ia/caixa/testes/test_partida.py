"""Testes da partida do serviço da caixa (Tarefa 10): varredura de sobras, cgroup e a
ordem da partida.

Árvores de cgroup e de /proc falsas, em tmp_path. Nenhum teste toca o cgroup nem o
/proc de verdade, nem mata processo de verdade (fixture automática `isolar`).
"""

import errno
import http.client
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from ia.caixa.hospedeiro import manifesto as modulo_manifesto
from ia.caixa.hospedeiro import partida
from ia.caixa.hospedeiro.abridor import Abridor
from ia.caixa.hospedeiro.manifesto import carregar_manifesto, versao_publica
from ia.caixa.hospedeiro.partida import (
    PartidaEmCurso,
    PartidaRecusada,
    SemConfinamento,
    SobraPresa,
    conferir_confinamento,
    preparar_cgroup,
    principal,
    soltar_trava,
    travar_partida,
    varrer_sobras,
)
from ia.caixa.limites import LIMITES
from ia.caixa.testes.executor_falso import ExecutorFalso
from ia.caixa.testes.marcas import requer_linux
from ia.caixa.testes.test_manifesto import (  # noqa: F401 (donos é fixture)
    CONTEUDOS,
    _porta_livre,
    dados_do_manifesto,
    donos,
    fixadas_de,
    montar_versao,
)

RAIZ_DO_REPOSITORIO = Path(__file__).resolve().parents[3]

ID_A = "0123456789abcdef0123456789abcdef"
ID_B = "fedcba9876543210fedcba9876543210"
COPIADOS = ["firecracker", "jailer", "raiz.ext4", "vmlinux"]


def _proc_confinado(raiz, rotulo="caixa-jailer (enforce)\n", seccomp="2", rotulo_apparmor=None):
    """`<raiz>/self` com o rótulo AppArmor e a linha Seccomp pedidos (None: sem o arquivo
    ou sem a linha)."""
    # Bytes, como no /proc: no Windows, write_text trocaria "\n" por "\r\n".
    eu = Path(raiz) / "self"
    (eu / "attr").mkdir(parents=True, exist_ok=True)
    atual = eu / "attr" / "current"
    if rotulo is not None:
        atual.write_bytes(rotulo.encode("ascii"))
    elif atual.exists():
        atual.unlink()
    if rotulo_apparmor is not None:
        (eu / "attr" / "apparmor").mkdir(exist_ok=True)
        (eu / "attr" / "apparmor" / "current").write_bytes(rotulo_apparmor.encode("ascii"))
    linhas = "Name:\tpython3\nNoNewPrivs:\t0\n"
    if seccomp is not None:
        linhas += f"Seccomp:\t{seccomp}\n"
    linhas += "Seccomp_filters:\t1\nCpus_allowed:\tf\n"
    (eu / "status").write_bytes(linhas.encode("ascii"))
    return Path(raiz)


@pytest.fixture(autouse=True)
def isolar(monkeypatch, tmp_path):
    """/proc e cgroup falsos, e um `_matar_processo` que só apaga o processo falso.

    O /proc falso tem `self` confinado como no contêiner (AppArmor `caixa-jailer` em
    modo enforce e seccomp por filtro).
    """
    proc = tmp_path / "proc-falso"
    proc.mkdir()
    _proc_confinado(proc)
    mortos = []

    def matar(pid):
        mortos.append(pid)
        shutil.rmtree(proc / str(pid), ignore_errors=True)

    monkeypatch.setattr(partida, "RAIZ_PROC", proc)
    monkeypatch.setattr(partida, "RAIZ_CGROUP", tmp_path / "cgroup-inexistente")
    monkeypatch.setattr(partida, "_matar_processo", matar)
    monkeypatch.setattr(partida, "_ESPERA_DO_CGROUP_S", 0.3)
    monkeypatch.setattr(partida, "_ESPERA_DOS_PROCESSOS_S", 0.3)
    return {"proc": proc, "mortos": mortos}


# Peças falsas


def _processo_falso(proc, pid, uids, estado="S (sleeping)"):
    if isinstance(uids, int):
        uids = (uids,) * 4
    pasta = proc / str(pid)
    pasta.mkdir()
    (pasta / "status").write_text(
        f"Name:\tfirecracker\nUmask:\t0022\nState:\t{estado}\nTgid:\t{pid}\n"
        "Uid:\t" + "\t".join(str(u) for u in uids) + "\n"
        "Gid:\t" + "\t".join(str(u) for u in uids) + "\n", encoding="ascii")


def _jaula_falsa(base, id_maquina):
    raiz = Path(base) / "firecracker" / id_maquina / "root"
    raiz.mkdir(parents=True)
    (raiz / "saida.img").write_bytes(bytes(16))
    (raiz / "maquina.json").write_text("{}", encoding="ascii")
    return raiz.parent


def _cgroup_falso(raiz_cgroup, id_maquina):
    pasta = Path(raiz_cgroup) / "caixa" / id_maquina
    pasta.mkdir(parents=True)
    (pasta / "cgroup.kill").write_text("0", encoding="ascii")
    (pasta / "cgroup.procs").write_text("", encoding="ascii")
    return pasta


def _arvore_de_cgroup(raiz, pids=(1,), controladores="cpuset cpu io memory hugetlb pids rdma misc"):
    raiz = Path(raiz)
    raiz.mkdir(parents=True, exist_ok=True)
    (raiz / "cgroup.controllers").write_text(controladores + "\n", encoding="ascii")
    (raiz / "cgroup.procs").write_text("".join(f"{p}\n" for p in pids), encoding="ascii")
    (raiz / "cgroup.subtree_control").write_text("", encoding="ascii")
    return raiz


class Remocao:
    """Espião do `remover_cgroup`: anota o `cgroup.kill` na hora de remover e apaga a pasta."""

    def __init__(self, ocupado=0):
        self.ocupado = ocupado   # vezes que responde EBUSY (-1: sempre)
        self.vistos = []

    def __call__(self, caminho):
        caminho = Path(caminho)
        self.vistos.append((caminho.name, (caminho / "cgroup.kill").read_text(encoding="ascii")))
        if self.ocupado != 0:
            self.ocupado -= 1
            raise OSError(errno.EBUSY, "ocupado", str(caminho))
        shutil.rmtree(caminho)


def _subpastas(pasta):
    pasta = Path(pasta)
    return sorted(p.name for p in pasta.iterdir() if p.is_dir()) if pasta.exists() else []


# varrer_sobras


def test_varrer_sobras(tmp_path):
    base = tmp_path / "jaulas"
    cg = tmp_path / "cgroup"
    for id_maquina in (ID_A, ID_B):
        _jaula_falsa(base, id_maquina)
        _cgroup_falso(cg, id_maquina)
    remocao = Remocao()
    assert varrer_sobras(base, cg, remover_cgroup=remocao) == sorted([ID_A, ID_B])
    assert _subpastas(base / "firecracker") == []
    assert _subpastas(cg / "caixa") == []
    assert sorted(remocao.vistos) == sorted([(ID_A, "1"), (ID_B, "1")])


def test_varrer_sobras_com_rmtree(tmp_path):
    base = tmp_path / "jaulas"
    cg = tmp_path / "cgroup"
    for id_maquina in (ID_A, ID_B):
        _jaula_falsa(base, id_maquina)
        _cgroup_falso(cg, id_maquina)
    assert varrer_sobras(base, cg, remover_cgroup=shutil.rmtree) == sorted([ID_A, ID_B])
    assert _subpastas(base / "firecracker") == [] and _subpastas(cg / "caixa") == []


def test_varrer_sobras_cgroup_sem_jaula(tmp_path):
    # Vaga em quarentena: a jaula já foi apagada, o cgroup ficou.
    cg = tmp_path / "cgroup"
    _cgroup_falso(cg, ID_B)
    remocao = Remocao()
    assert varrer_sobras(tmp_path / "jaulas", cg, remover_cgroup=remocao) == [ID_B]
    assert remocao.vistos == [(ID_B, "1")]
    assert _subpastas(cg / "caixa") == []


def test_varrer_sobras_jaula_sem_cgroup(tmp_path):
    base = tmp_path / "jaulas"
    _jaula_falsa(base, ID_A)
    remocao = Remocao()
    assert varrer_sobras(base, tmp_path / "cgroup", remover_cgroup=remocao) == [ID_A]
    assert remocao.vistos == []
    assert _subpastas(base / "firecracker") == []


def test_varrer_sobras_sem_cgroup_por_maquina(tmp_path):
    base = tmp_path / "jaulas"
    _jaula_falsa(base, ID_A)
    remocao = Remocao()
    assert varrer_sobras(base, None, remover_cgroup=remocao) == [ID_A]
    assert remocao.vistos == []


def test_varrer_sobras_sem_nada(tmp_path):
    assert varrer_sobras(tmp_path / "nao-existe", tmp_path / "cg-nao-existe") == []
    (tmp_path / "jaulas" / "firecracker").mkdir(parents=True)
    (tmp_path / "cg" / "caixa").mkdir(parents=True)
    assert varrer_sobras(tmp_path / "jaulas", tmp_path / "cg") == []


def test_varrer_sobras_ignora_os_arquivos_de_controle_do_cgroup(tmp_path):
    cg = tmp_path / "cgroup"
    (cg / "caixa").mkdir(parents=True)
    for nome in ("cgroup.procs", "cgroup.subtree_control", "memory.max"):
        (cg / "caixa" / nome).write_text("", encoding="ascii")
    _cgroup_falso(cg, ID_A)
    assert varrer_sobras(tmp_path / "jaulas", cg, remover_cgroup=Remocao()) == [ID_A]
    assert sorted(os.listdir(cg / "caixa")) == ["cgroup.procs", "cgroup.subtree_control",
                                                "memory.max"]


@pytest.mark.parametrize("onde", ["jaula", "cgroup", "jaula_maiuscula"])
def test_varrer_sobras_nome_inesperado(tmp_path, onde):
    base = tmp_path / "jaulas"
    cg = tmp_path / "cgroup"
    if onde == "jaula":
        (base / "firecracker" / "nao-e-id").mkdir(parents=True)
    elif onde == "cgroup":
        (cg / "caixa" / "outro").mkdir(parents=True)
    else:
        (base / "firecracker" / ID_A.upper()).mkdir(parents=True)
    with pytest.raises(SobraPresa, match="nome inesperado"):
        varrer_sobras(base, cg, remover_cgroup=Remocao())


def test_varrer_sobras_espera_o_cgroup_ocupado(tmp_path):
    cg = tmp_path / "cgroup"
    _cgroup_falso(cg, ID_A)
    remocao = Remocao(ocupado=2)
    assert varrer_sobras(tmp_path / "jaulas", cg, remover_cgroup=remocao) == [ID_A]
    assert len(remocao.vistos) == 3
    assert _subpastas(cg / "caixa") == []


def test_varrer_sobras_cgroup_que_nao_sai(tmp_path):
    base = tmp_path / "jaulas"
    cg = tmp_path / "cgroup"
    _jaula_falsa(base, ID_A)
    _cgroup_falso(cg, ID_A)
    with pytest.raises(SobraPresa, match=ID_A):
        varrer_sobras(base, cg, remover_cgroup=Remocao(ocupado=-1))
    # Os outros passos rodam mesmo assim.
    assert _subpastas(base / "firecracker") == []


def test_varrer_sobras_erro_que_nao_e_ebusy(tmp_path):
    cg = tmp_path / "cgroup"
    _cgroup_falso(cg, ID_A)

    def negado(caminho):
        raise PermissionError(errno.EACCES, "negado", str(caminho))

    with pytest.raises(SobraPresa, match=ID_A):
        varrer_sobras(tmp_path / "jaulas", cg, remover_cgroup=negado)


def test_varrer_sobras_mata_os_processos_das_vagas(tmp_path, isolar):
    proc = isolar["proc"]
    _processo_falso(proc, 1, 0)
    _processo_falso(proc, 300, 64001)
    _processo_falso(proc, 301, 64002, estado="Z (zombie)")
    _processo_falso(proc, 302, 1000)
    _processo_falso(proc, 303, (0, 0, 64002, 0))
    _processo_falso(proc, 304, 64003)          # fora das vagas pedidas
    assert (proc / "self").is_dir()            # nome que não é processo (vem da fixture)
    assert varrer_sobras(tmp_path / "jaulas", None, raiz_proc=proc, uids=(64001, 64002)) == []
    assert isolar["mortos"] == [300, 303]
    assert sorted(os.listdir(proc)) == ["1", "301", "302", "304", "self"]


def test_varrer_sobras_processo_que_nao_morre(tmp_path, isolar):
    _processo_falso(isolar["proc"], 300, 64001)
    tentativas = []
    inicio = time.monotonic()
    with pytest.raises(SobraPresa, match="processo"):
        varrer_sobras(tmp_path / "jaulas", None, raiz_proc=isolar["proc"], uids=(64001,),
                      matar=tentativas.append)
    assert time.monotonic() - inicio < 3
    assert tentativas and set(tentativas) == {300}


def test_varrer_sobras_sem_proc_recusa(tmp_path):
    with pytest.raises(SobraPresa, match="proc"):
        varrer_sobras(tmp_path / "jaulas", None, raiz_proc=tmp_path / "nao-existe",
                      uids=(64001,))


def test_varrer_sobras_status_sem_uid_recusa(tmp_path, isolar):
    (isolar["proc"] / "400").mkdir()
    (isolar["proc"] / "400" / "status").write_text("Name:\tx\nState:\tS\n", encoding="ascii")
    with pytest.raises(SobraPresa):
        varrer_sobras(tmp_path / "jaulas", None, raiz_proc=isolar["proc"], uids=(64001,))


def test_varrer_sobras_ordem_cgroup_processos_e_jaula(tmp_path, isolar):
    # O cgroup.kill vem antes da conferência dos processos, e a remoção do cgroup depois.
    base = tmp_path / "jaulas"
    cg = tmp_path / "cgroup"
    _jaula_falsa(base, ID_A)
    _cgroup_falso(cg, ID_A)
    _processo_falso(isolar["proc"], 300, 64001)
    eventos = []

    def matar(pid):
        eventos.append(("matar", (cg / "caixa" / ID_A / "cgroup.kill").read_text(encoding="ascii")))
        shutil.rmtree(isolar["proc"] / str(pid))

    def remover(caminho):
        eventos.append(("remover", (base / "firecracker" / ID_A).exists()))
        shutil.rmtree(caminho)

    varrer_sobras(base, cg, remover_cgroup=remover, raiz_proc=isolar["proc"], uids=(64001,),
                  matar=matar)
    assert eventos == [("matar", "1"), ("remover", True)]
    assert _subpastas(base / "firecracker") == []


@requer_linux
def test_varrer_sobras_nao_segue_ligacao_simbolica(tmp_path):
    base = tmp_path / "jaulas"
    (base / "firecracker").mkdir(parents=True)
    fora = tmp_path / "fora"
    fora.mkdir()
    (fora / "importante").write_text("fica", encoding="utf-8")
    (base / "firecracker" / ID_A).symlink_to(fora, target_is_directory=True)
    assert varrer_sobras(base, None) == [ID_A]
    assert not os.path.lexists(base / "firecracker" / ID_A)
    assert (fora / "importante").read_text(encoding="utf-8") == "fica"


@requer_linux
def test_varrer_sobras_recusa_base_que_e_ligacao(tmp_path):
    base = tmp_path / "jaulas"
    base.mkdir()
    fora = tmp_path / "fora"
    (fora / ID_A).mkdir(parents=True)
    (base / "firecracker").symlink_to(fora, target_is_directory=True)
    with pytest.raises(SobraPresa):
        varrer_sobras(base, None)
    assert (fora / ID_A).is_dir()


# preparar_cgroup


def test_preparar_cgroup(tmp_path):
    raiz = _arvore_de_cgroup(tmp_path / "cgroup", pids=(1, 7))
    preparar_cgroup(raiz, [1, 7])
    assert (raiz / "servico" / "cgroup.procs").read_text(encoding="ascii") == "1\n7\n"
    assert (raiz / "cgroup.subtree_control").read_text(encoding="ascii") == "+memory +cpu +pids"
    assert (raiz / "caixa" / "cgroup.subtree_control").read_text(encoding="ascii") == "+memory +cpu +pids"


def test_preparar_cgroup_duas_vezes(tmp_path):
    raiz = _arvore_de_cgroup(tmp_path / "cgroup")
    preparar_cgroup(raiz, [1])
    preparar_cgroup(raiz, [1])
    assert (raiz / "caixa" / "cgroup.subtree_control").read_text(encoding="ascii") == "+memory +cpu +pids"


@pytest.mark.parametrize("controladores", ["cpu pids", "memory pids", "cpu memory", ""])
def test_preparar_cgroup_sem_controlador(tmp_path, controladores):
    raiz = _arvore_de_cgroup(tmp_path / "cgroup", controladores=controladores)
    with pytest.raises(ValueError, match="controlador"):
        preparar_cgroup(raiz, [1])
    assert not (raiz / "servico").exists()
    assert not (raiz / "caixa").exists()


def test_preparar_cgroup_fora_de_um_cgroup(tmp_path):
    (tmp_path / "pasta").mkdir()
    with pytest.raises(OSError):
        preparar_cgroup(tmp_path / "pasta", [1])
    assert not (tmp_path / "pasta" / "servico").exists()


@pytest.mark.parametrize("pid", [0, -1, True, "1"])
def test_preparar_cgroup_pid_invalido(tmp_path, pid):
    raiz = _arvore_de_cgroup(tmp_path / "cgroup")
    with pytest.raises((ValueError, TypeError)):
        preparar_cgroup(raiz, [pid])


def test_preparar_cgroup_confere_lendo_de_volta(tmp_path, monkeypatch):
    # O núcleo pode aceitar a escrita e não ligar: a leitura de volta é que decide.
    raiz = _arvore_de_cgroup(tmp_path / "cgroup")
    real = partida._escrever

    def escrever(arquivo, dados):
        if Path(arquivo).name == "cgroup.subtree_control":
            dados = b"+cpu +pids"
        real(arquivo, dados)

    monkeypatch.setattr(partida, "_escrever", escrever)
    with pytest.raises(ValueError, match="memory"):
        preparar_cgroup(raiz, [1])


def test_preparar_cgroup_controladores_que_nao_ligam(tmp_path):
    raiz = _arvore_de_cgroup(tmp_path / "cgroup")
    (raiz / "caixa").mkdir()
    (raiz / "caixa" / "cgroup.subtree_control").mkdir()   # a escrita falha
    with pytest.raises(OSError):
        preparar_cgroup(raiz, [1])


# Confinamento


def test_confinamento_aceito(tmp_path):
    conferir_confinamento(_proc_confinado(tmp_path / "proc"))


def test_confinamento_aceito_com_empilhamento_de_lsm(tmp_path):
    # Com empilhamento, `attr/current` mostra o LSM principal; o do AppArmor fica à parte.
    conferir_confinamento(_proc_confinado(tmp_path / "proc", rotulo="outro_lsm_t\n",
                                          rotulo_apparmor="caixa-jailer (enforce)\n"))


def test_confinamento_o_rotulo_do_apparmor_prevalece(tmp_path):
    raiz = _proc_confinado(tmp_path / "proc", rotulo="caixa-jailer (enforce)\n",
                           rotulo_apparmor="unconfined\n")
    with pytest.raises(SemConfinamento, match="unconfined"):
        conferir_confinamento(raiz)


@pytest.mark.parametrize("rotulo", [
    "unconfined\n",
    "caixa-jailer (complain)\n",
    "docker-default (enforce)\n",
    "caixa-jailer (enforce) a mais\n",
    "caixa-jailer//filho (enforce)\n",
    "\n",
    None,
])
def test_confinamento_recusa_apparmor(tmp_path, rotulo):
    with pytest.raises(SemConfinamento, match="AppArmor"):
        conferir_confinamento(_proc_confinado(tmp_path / "proc", rotulo=rotulo))


@pytest.mark.parametrize("seccomp", ["0", "1", "22", None])
def test_confinamento_recusa_seccomp(tmp_path, seccomp):
    with pytest.raises(SemConfinamento, match="seccomp"):
        conferir_confinamento(_proc_confinado(tmp_path / "proc", seccomp=seccomp))


def test_confinamento_nao_confunde_seccomp_filters(tmp_path):
    raiz = _proc_confinado(tmp_path / "proc")
    (raiz / "self" / "status").write_bytes(b"Name:\tpython3\nSeccomp_filters:\t2\n")
    with pytest.raises(SemConfinamento, match="seccomp"):
        conferir_confinamento(raiz)


def test_confinamento_sem_status(tmp_path):
    raiz = _proc_confinado(tmp_path / "proc")
    (raiz / "self" / "status").unlink()
    with pytest.raises(SemConfinamento, match="seccomp"):
        conferir_confinamento(raiz)


def test_confinamento_le_o_proc_da_hora(isolar):
    conferir_confinamento()   # o /proc falso da fixture, confinado
    (isolar["proc"] / "self" / "attr" / "current").write_bytes(b"unconfined\n")
    with pytest.raises(SemConfinamento):
        conferir_confinamento()


# Trava da partida


def test_travar_partida_e_exclusiva(tmp_path):
    trabalho = tmp_path / "trabalho"
    trabalho.mkdir()
    primeira = travar_partida(trabalho)
    try:
        with pytest.raises(PartidaEmCurso, match="outra partida"):
            travar_partida(trabalho)
    finally:
        soltar_trava(primeira)
    segunda = travar_partida(trabalho)
    soltar_trava(segunda)
    assert (trabalho / "partida.lock").is_file()


def test_soltar_trava_sem_trava():
    soltar_trava(None)


# principal: apoio


@pytest.fixture
def versao(tmp_path, monkeypatch):
    """Versão fictícia, com `FIXADAS` trocado pelos hashes dela."""
    pasta = montar_versao(tmp_path / "versoes")
    monkeypatch.setattr(modulo_manifesto, "FIXADAS", fixadas_de(dados_do_manifesto()))
    return pasta


@pytest.fixture
def codigo():
    return secrets.token_urlsafe(48)


class CriarExecutor:
    def __init__(self, pasta, ordem=None):
        self.pasta = pasta
        self.ordem = ordem
        self.chamadas = []

    def __call__(self, **kwargs):
        if self.ordem is not None:
            self.ordem.append("criar_executor")
        self.chamadas.append(kwargs)
        return ExecutorFalso(["pronto:1"], self.pasta)


class ServidorFalso:
    def __init__(self, abridor, codigo, versao, endereco, kwargs, ordem):
        self.abridor = abridor
        self.codigo = codigo
        self.versao = versao
        self.endereco = endereco
        self.kwargs = kwargs
        self.ordem = ordem
        self.fechado = False

    def serve_forever(self):
        self.ordem.append("serve_forever")

    def shutdown(self):
        pass

    def server_close(self):
        self.ordem.append("server_close")
        self.fechado = True


class Servidores:
    """Troca `criar_servidor`: guarda o que recebeu e devolve um servidor falso."""

    def __init__(self, ordem=None, ao_criar=None, classe=ServidorFalso):
        self.ordem = [] if ordem is None else ordem
        self.ao_criar = ao_criar
        self.classe = classe
        self.criados = []

    def __call__(self, abridor, codigo, versao, endereco, **kwargs):
        self.ordem.append("criar_servidor")
        if self.ao_criar is not None:
            self.ao_criar()
        servidor = self.classe(abridor, codigo, versao, endereco, kwargs, self.ordem)
        self.criados.append(servidor)
        return servidor


def _argv(versao, trabalho, *extras):
    return ["--versao", str(versao), "--trabalho", str(trabalho), *extras]


def _espiar(monkeypatch, ordem, *nomes):
    for nome in nomes:
        real = getattr(partida, nome)

        def espiao(*args, _real=real, _nome=nome, **kwargs):
            ordem.append(_nome)
            return _real(*args, **kwargs)

        monkeypatch.setattr(partida, nome, espiao)


def _recusa(capsys):
    saida = capsys.readouterr()
    linhas = saida.err.splitlines()
    assert len(linhas) == 1, saida.err
    assert linhas[0].startswith("PARTIDA RECUSADA: ")
    return linhas[0], saida.out


ETAPAS = ("ler_codigo", "carregar_manifesto", "conferir_fixadas", "conferir_arquivos",
          "conferir_confinamento", "travar_partida", "copiar_versao", "varrer_sobras",
          "preparar_cgroup")


# principal: recusas


def test_partida_recusa_sem_codigo(tmp_path, versao, capsys, monkeypatch, donos):
    criar = CriarExecutor(tmp_path / "maquinas")
    servidores = Servidores()
    monkeypatch.setattr(partida, "criar_servidor", servidores)
    trabalho = tmp_path / "trabalho"
    assert principal(_argv(versao, trabalho, "--sem-cgroup-por-maquina"), ambiente={},
                     criar_executor=criar) == 2
    linha, _ = _recusa(capsys)
    assert "código de acesso" in linha
    assert criar.chamadas == []
    assert servidores.criados == []
    assert not (trabalho / "versao").exists()


@pytest.mark.parametrize("ambiente", [
    {"CAIXA_CODIGO": "a" * 40, "CAIXA_CODIGO_ARQUIVO": "/x"},
    {"CAIXA_CODIGO": "curto"},
    {"CAIXA_CODIGO": "a" * 40 + " "},
])
def test_partida_recusa_codigo_invalido(tmp_path, versao, capsys, monkeypatch, donos, ambiente):
    criar = CriarExecutor(tmp_path / "maquinas")
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    assert principal(_argv(versao, tmp_path / "trabalho"), ambiente, criar) == 2
    _recusa(capsys)
    assert criar.chamadas == []


def test_partida_recusa_hash_errado(tmp_path, versao, codigo, capsys, monkeypatch, donos):
    (versao / "vmlinux").write_bytes(b"outro nucleo")
    criar = CriarExecutor(tmp_path / "maquinas")
    servidores = Servidores()
    monkeypatch.setattr(partida, "criar_servidor", servidores)
    trabalho = tmp_path / "trabalho"
    assert principal(_argv(versao, trabalho), {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert "hash de nucleo" in linha
    assert criar.chamadas == []
    assert servidores.criados == []
    assert not (trabalho / "versao").exists()


@pytest.mark.parametrize("nome", ["seccomp-caixa.json", "apparmor-caixa", "hospedeiro.tar"])
def test_partida_recusa_perfil_ou_imagem_trocados(tmp_path, versao, codigo, capsys, monkeypatch,
                                                  donos, nome):
    (versao / nome).write_bytes(b"trocado")
    criar = CriarExecutor(tmp_path / "maquinas")
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    assert principal(_argv(versao, tmp_path / "trabalho"), {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert "hash de" in linha
    assert criar.chamadas == []


def test_partida_recusa_versao_nao_fixada(tmp_path, codigo, capsys, monkeypatch, donos):
    pasta = montar_versao(tmp_path / "versoes")   # FIXADAS de verdade: o fictício não bate
    criar = CriarExecutor(tmp_path / "maquinas")
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    trabalho = tmp_path / "trabalho"
    assert principal(_argv(pasta, trabalho), {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert "versão fixada" in linha
    assert criar.chamadas == []
    assert not (trabalho / "versao").exists()


def test_partida_recusa_pasta_com_nome_errado(tmp_path, versao, codigo, capsys, monkeypatch, donos):
    errada = versao.with_name("0123456789abcdef")
    versao.rename(errada)
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    assert principal(_argv(errada, tmp_path / "trabalho"), {"CAIXA_CODIGO": codigo},
                     CriarExecutor(tmp_path / "maquinas")) == 2
    linha, _ = _recusa(capsys)
    assert "nome da pasta" in linha


def test_partida_recusa_versao_montada_em_barra_versao(tmp_path, versao, codigo, capsys,
                                                      monkeypatch, donos):
    # O `-v DIR:/versao:ro` do plano perde o nome: a recusa diz como montar.
    montada = tmp_path / "montagem" / "versao"
    montada.parent.mkdir()
    shutil.copytree(versao, montada)
    criar = CriarExecutor(tmp_path / "maquinas")
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    assert principal(_argv(montada, tmp_path / "trabalho"), {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert f"/versoes/{versao.name}" in linha
    assert criar.chamadas == []


def test_partida_aceita_versao_montada_com_o_nome_dela(tmp_path, versao, codigo, monkeypatch, donos):
    montada = tmp_path / "montagem" / "versoes" / versao.name
    montada.parent.mkdir(parents=True)
    shutil.copytree(versao, montada)
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    assert principal(_argv(montada, tmp_path / "trabalho", "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, CriarExecutor(tmp_path / "maquinas")) == 0


@pytest.mark.parametrize("como", ["unconfined", "complain", "seccomp_0", "seccomp_ausente"])
def test_partida_recusa_sem_confinamento(tmp_path, versao, codigo, capsys, monkeypatch, donos,
                                         isolar, como):
    proc = isolar["proc"]
    if como == "unconfined":
        _proc_confinado(proc, rotulo="unconfined\n")
    elif como == "complain":
        _proc_confinado(proc, rotulo="caixa-jailer (complain)\n")
    elif como == "seccomp_0":
        _proc_confinado(proc, seccomp="0")
    else:
        _proc_confinado(proc, seccomp=None)
    criar = CriarExecutor(tmp_path / "maquinas")
    servidores = Servidores()
    monkeypatch.setattr(partida, "criar_servidor", servidores)
    trabalho = tmp_path / "trabalho"
    assert principal(_argv(versao, trabalho, "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert "confinamento" in linha
    assert not trabalho.exists()   # antes da cópia: nada foi criado
    assert criar.chamadas == [] and servidores.criados == []


def test_partida_confinamento_injetavel(tmp_path, versao, codigo, capsys, monkeypatch, donos, isolar):
    _proc_confinado(isolar["proc"], rotulo="unconfined\n", seccomp="0")
    chamadas = []
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, CriarExecutor(tmp_path / "maquinas"),
                     confinamento=lambda: chamadas.append("conferido")) == 0
    assert chamadas == ["conferido"]

    def recusa():
        raise SemConfinamento("de teste")

    assert principal(_argv(versao, tmp_path / "trabalho2"), {"CAIXA_CODIGO": codigo},
                     CriarExecutor(tmp_path / "maquinas"), confinamento=recusa) == 2
    linha, _ = _recusa(capsys)
    assert "confinamento: de teste" in linha


def test_partida_recusa_com_outra_partida_em_curso(tmp_path, versao, codigo, capsys, monkeypatch,
                                                   donos):
    trabalho = tmp_path / "trabalho"
    sobra = _jaula_falsa(trabalho / "jaulas", ID_A)   # a máquina virtual da primeira partida
    trava = travar_partida(trabalho)
    try:
        criar = CriarExecutor(tmp_path / "maquinas")
        servidores = Servidores()
        monkeypatch.setattr(partida, "criar_servidor", servidores)
        assert principal(_argv(versao, trabalho, "--sem-cgroup-por-maquina"),
                         {"CAIXA_CODIGO": codigo}, criar) == 2
        linha, _ = _recusa(capsys)
        assert "outra partida" in linha
        assert sobra.is_dir()                       # a segunda não varreu nada
        assert not (trabalho / "versao").exists()   # nem copiou por cima
        assert criar.chamadas == [] and servidores.criados == []
    finally:
        soltar_trava(trava)


def test_partida_segura_a_trava_enquanto_serve_e_solta_no_fim(tmp_path, versao, codigo,
                                                             monkeypatch, donos):
    trabalho = tmp_path / "trabalho"
    tentativas = []

    class ServidorQueTenta(ServidorFalso):
        def serve_forever(self):
            try:
                soltar_trava(travar_partida(trabalho))
                tentativas.append("conseguiu")
            except PartidaEmCurso:
                tentativas.append("recusada")

    monkeypatch.setattr(partida, "criar_servidor", Servidores(classe=ServidorQueTenta))
    assert principal(_argv(versao, trabalho, "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, CriarExecutor(tmp_path / "maquinas")) == 0
    assert tentativas == ["recusada"]
    soltar_trava(travar_partida(trabalho))   # solta no fim


@pytest.mark.parametrize("onde", ["varredura", "servidor"])
def test_partida_recusada_depois_da_trava_solta_a_trava(tmp_path, versao, codigo, capsys,
                                                        monkeypatch, donos, onde):
    trabalho = tmp_path / "trabalho"
    if onde == "varredura":
        (trabalho / "jaulas" / "firecracker" / "nao-e-id").mkdir(parents=True)
        monkeypatch.setattr(partida, "criar_servidor", Servidores())
    else:
        def em_uso(*args, **kwargs):
            raise OSError(errno.EADDRINUSE, "endereço em uso")

        monkeypatch.setattr(partida, "criar_servidor", em_uso)
    assert principal(_argv(versao, trabalho, "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, CriarExecutor(tmp_path / "maquinas")) == 2
    _recusa(capsys)
    soltar_trava(travar_partida(trabalho))


def test_partida_recusa_pasta_de_trabalho_insegura(tmp_path, versao, codigo, capsys, monkeypatch,
                                                   donos):
    monkeypatch.setattr(modulo_manifesto, "_estado_da_pasta",
                        lambda caminho: SimpleNamespace(st_uid=0, st_mode=0o40777))
    criar = CriarExecutor(tmp_path / "maquinas")
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    trabalho = tmp_path / "trabalho"
    assert principal(_argv(versao, trabalho, "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert "pasta de trabalho" in linha
    assert not (trabalho / "partida.lock").exists()   # nem a trava é criada nela
    assert criar.chamadas == []


@pytest.mark.parametrize("extras", [
    ["--endereco", "0.0.0.0"],
    ["--endereco", "::"],
    ["--endereco", "::ffff:0.0.0.0"],
    ["--endereco", "0:0:0:0:0:0:0:0"],
    ["--endereco", "localhost"],
    ["--endereco", ""],
    ["--endereco", " 127.0.0.1"],
    ["--porta", "0"],
    ["--porta", "65536"],
    ["--porta", "abc"],
    ["--porta", "+80"],
    ["--porta", ""],
    ["--porta", "8090", "--porta", "1e3"],
    ["--qualquer-coisa"],
    ["--ver", "x"],
])
def test_partida_recusa_argumentos(tmp_path, versao, codigo, capsys, monkeypatch, donos, extras):
    ordem = []
    _espiar(monkeypatch, ordem, *ETAPAS)
    criar = CriarExecutor(tmp_path / "maquinas")
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    trabalho = tmp_path / "trabalho"
    assert principal(_argv(versao, trabalho, *extras), {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert linha.startswith("PARTIDA RECUSADA: argumentos")
    assert ordem == []   # nem o código foi lido
    assert criar.chamadas == []
    assert not trabalho.exists()


def test_partida_recusa_sem_versao(tmp_path, codigo, capsys, monkeypatch):
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    assert principal(["--trabalho", str(tmp_path)], {"CAIXA_CODIGO": codigo},
                     CriarExecutor(tmp_path / "maquinas")) == 2
    _recusa(capsys)


@pytest.mark.parametrize("qual", ["versao", "trabalho"])
def test_partida_recusa_caminho_relativo(tmp_path, versao, codigo, capsys, monkeypatch, donos, qual):
    caminhos = {"versao": str(versao), "trabalho": str(tmp_path / "trabalho")}
    caminhos[qual] = "relativo/" + qual
    criar = CriarExecutor(tmp_path / "maquinas")
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    argv = ["--versao", caminhos["versao"], "--trabalho", caminhos["trabalho"]]
    assert principal(argv, {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert "absoluto" in linha
    assert criar.chamadas == []


def test_partida_recusa_sobra_que_nao_sai(tmp_path, versao, codigo, capsys, monkeypatch, donos):
    trabalho = tmp_path / "trabalho"
    (trabalho / "jaulas" / "firecracker" / "nao-e-id").mkdir(parents=True)
    criar = CriarExecutor(tmp_path / "maquinas")
    servidores = Servidores()
    monkeypatch.setattr(partida, "criar_servidor", servidores)
    assert principal(_argv(versao, trabalho, "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert "varredura" in linha
    assert criar.chamadas == []
    assert servidores.criados == []


def test_partida_recusa_processo_da_vaga_que_nao_morre(tmp_path, versao, codigo, capsys,
                                                       monkeypatch, donos, isolar):
    _processo_falso(isolar["proc"], 300, 64001)
    monkeypatch.setattr(partida, "_matar_processo", lambda pid: None)
    criar = CriarExecutor(tmp_path / "maquinas")
    servidores = Servidores()
    monkeypatch.setattr(partida, "criar_servidor", servidores)
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert "varredura" in linha
    assert servidores.criados == []


def test_partida_recusa_cgroup_sem_controladores(tmp_path, versao, codigo, capsys, monkeypatch, donos):
    cg = _arvore_de_cgroup(tmp_path / "cgroup", controladores="cpu pids")
    monkeypatch.setattr(partida, "RAIZ_CGROUP", cg)
    criar = CriarExecutor(tmp_path / "maquinas")
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    assert principal(_argv(versao, tmp_path / "trabalho"), {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert "cgroup" in linha
    assert criar.chamadas == []


def test_partida_recusa_sem_cgroup_e_sem_a_opcao(tmp_path, versao, codigo, capsys, monkeypatch, donos):
    # Sem --sem-cgroup-por-maquina, a falta do cgroup v2 impede a partida.
    criar = CriarExecutor(tmp_path / "maquinas")
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    assert principal(_argv(versao, tmp_path / "trabalho"), {"CAIXA_CODIGO": codigo}, criar) == 2
    linha, _ = _recusa(capsys)
    assert "cgroup" in linha
    assert criar.chamadas == []


def test_partida_recusa_falha_do_servidor(tmp_path, versao, codigo, capsys, monkeypatch, donos):
    def em_uso(*args, **kwargs):
        raise OSError(errno.EADDRINUSE, "endereço em uso")

    monkeypatch.setattr(partida, "criar_servidor", em_uso)
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, CriarExecutor(tmp_path / "maquinas")) == 2
    linha, _ = _recusa(capsys)
    assert "servidor" in linha


def test_partida_recusa_endereco_recusado_pelo_servico(tmp_path, versao, codigo, capsys, monkeypatch,
                                                       donos):
    # IP literal aceito pela partida, mas que não existe nesta máquina: o bind falha.
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina",
                           "--endereco", "192.0.2.123", "--porta", str(_porta_livre())),
                     {"CAIXA_CODIGO": codigo}, CriarExecutor(tmp_path / "maquinas")) == 2
    linha, _ = _recusa(capsys)
    assert "servidor" in linha


def test_partida_codigo_nao_vaza_na_recusa(tmp_path, versao, codigo, capsys, monkeypatch, donos):
    def criar_servidor(abridor, codigo_recebido, *args, **kwargs):
        raise ValueError("falhou com " + codigo_recebido.decode("ascii"))

    monkeypatch.setattr(partida, "criar_servidor", criar_servidor)
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, CriarExecutor(tmp_path / "maquinas")) == 2
    linha, saida = _recusa(capsys)
    assert codigo not in linha and codigo not in saida


def test_partida_codigo_do_ambiente_nao_vaza_mesmo_invalido(tmp_path, versao, capsys, monkeypatch,
                                                            donos):
    invalido = "segredo-invalido-" + secrets.token_hex(8) + "!"
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    assert principal(_argv(versao, tmp_path / "trabalho", invalido),
                     {"CAIXA_CODIGO": invalido}, CriarExecutor(tmp_path / "maquinas")) == 2
    linha, saida = _recusa(capsys)
    assert invalido not in linha and invalido not in saida


def test_partida_erro_inesperado_tambem_e_recusa(tmp_path, versao, codigo, capsys, monkeypatch, donos):
    def quebra(*args, **kwargs):
        raise KeyError("inesperado")

    monkeypatch.setattr(partida, "versao_publica", quebra)
    monkeypatch.setattr(partida, "criar_servidor", Servidores())
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, CriarExecutor(tmp_path / "maquinas")) == 2
    _recusa(capsys)


def test_partida_erro_fora_das_etapas_tambem_e_recusa(tmp_path, versao, codigo, capsys,
                                                      monkeypatch, donos):
    def quebra(*args, **kwargs):
        raise RuntimeError("fora de qualquer etapa com " + codigo)

    monkeypatch.setattr(partida, "preparar", quebra)
    servidores = Servidores()
    monkeypatch.setattr(partida, "criar_servidor", servidores)
    assert principal(_argv(versao, tmp_path / "trabalho"), {"CAIXA_CODIGO": codigo},
                     CriarExecutor(tmp_path / "maquinas")) == 2
    linha, saida = _recusa(capsys)
    assert "erro inesperado" in linha
    assert codigo not in linha and codigo not in saida
    assert servidores.criados == []


# principal: partida que dá certo


def test_partida_ordem_sem_cgroup(tmp_path, versao, codigo, capsys, monkeypatch, donos):
    ordem = []
    _espiar(monkeypatch, ordem, *ETAPAS)
    criar = CriarExecutor(tmp_path / "maquinas", ordem)
    servidores = Servidores(ordem)
    monkeypatch.setattr(partida, "criar_servidor", servidores)
    trabalho = tmp_path / "trabalho"
    assert principal(_argv(versao, trabalho, "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, criar) == 0
    assert ordem == ["ler_codigo", "carregar_manifesto", "conferir_fixadas", "conferir_arquivos",
                     "conferir_confinamento", "travar_partida", "copiar_versao", "varrer_sobras",
                     "criar_executor", "criar_servidor", "serve_forever", "server_close"]
    assert criar.chamadas == [{"versao": trabalho / "versao", "base_jaulas": trabalho / "jaulas",
                               "raiz_cgroup": None}]
    servidor = servidores.criados[0]
    assert isinstance(servidor.abridor, Abridor)
    assert servidor.abridor.limites == LIMITES
    assert servidor.codigo == codigo.encode("ascii")
    assert servidor.endereco == ("127.0.0.1", 8090)
    assert servidor.versao == versao_publica(carregar_manifesto(versao), LIMITES)
    assert servidor.kwargs == {}
    assert servidor.fechado
    assert sorted(os.listdir(trabalho / "versao")) == COPIADOS
    saida = capsys.readouterr()
    assert saida.err == ""
    linhas = [json.loads(linha) for linha in saida.out.splitlines()]
    assert len(linhas) == 1
    assert linhas[0] == {"evento": "partida", "versao": versao.name, "sobras": 0,
                         "ms_partida": linhas[0]["ms_partida"]}
    assert isinstance(linhas[0]["ms_partida"], int)
    assert codigo not in saida.out


def test_partida_ordem_com_cgroup(tmp_path, versao, codigo, monkeypatch, donos):
    cg = _arvore_de_cgroup(tmp_path / "cgroup", pids=(1, 23))
    monkeypatch.setattr(partida, "RAIZ_CGROUP", cg)
    ordem = []
    _espiar(monkeypatch, ordem, *ETAPAS)
    criar = CriarExecutor(tmp_path / "maquinas", ordem)
    monkeypatch.setattr(partida, "criar_servidor", Servidores(ordem))
    trabalho = tmp_path / "trabalho"
    assert principal(_argv(versao, trabalho), {"CAIXA_CODIGO": codigo}, criar) == 0
    assert ordem == ["ler_codigo", "carregar_manifesto", "conferir_fixadas", "conferir_arquivos",
                     "conferir_confinamento", "travar_partida", "copiar_versao", "varrer_sobras",
                     "preparar_cgroup", "criar_executor", "criar_servidor", "serve_forever",
                     "server_close"]
    assert criar.chamadas == [{"versao": trabalho / "versao", "base_jaulas": trabalho / "jaulas",
                               "raiz_cgroup": cg}]
    assert (cg / "servico" / "cgroup.procs").read_text(encoding="ascii") == "1\n23\n"
    assert (cg / "cgroup.subtree_control").read_text(encoding="ascii") == "+memory +cpu +pids"
    assert (cg / "caixa" / "cgroup.subtree_control").read_text(encoding="ascii") == "+memory +cpu +pids"


def test_partida_codigo_do_arquivo(tmp_path, versao, codigo, monkeypatch, donos):
    arquivo = tmp_path / "segredo" / "codigo"
    arquivo.parent.mkdir()
    arquivo.write_text(codigo + "\n", encoding="ascii")
    servidores = Servidores()
    monkeypatch.setattr(partida, "criar_servidor", servidores)
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO_ARQUIVO": str(arquivo)}, CriarExecutor(tmp_path / "m")) == 0
    assert servidores.criados[0].codigo == codigo.encode("ascii")


@pytest.mark.parametrize("endereco", ["10.20.30.40", "172.31.255.2", "fd00::2"])
def test_partida_endereco_e_porta_configurados(tmp_path, versao, codigo, monkeypatch, donos, endereco):
    servidores = Servidores()
    monkeypatch.setattr(partida, "criar_servidor", servidores)
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina",
                           "--endereco", endereco, "--porta", "9001"),
                     {"CAIXA_CODIGO": codigo}, CriarExecutor(tmp_path / "maquinas")) == 0
    assert servidores.criados[0].endereco == (endereco, 9001)


def test_partida_varre_as_sobras_e_libera_as_vagas(tmp_path, versao, codigo, capsys, monkeypatch,
                                                   donos, isolar):
    trabalho = tmp_path / "trabalho"
    cg = _arvore_de_cgroup(tmp_path / "cgroup")
    monkeypatch.setattr(partida, "RAIZ_CGROUP", cg)
    _jaula_falsa(trabalho / "jaulas", ID_A)
    _cgroup_falso(cg, ID_A)
    _cgroup_falso(cg, ID_B)                        # vaga em quarentena: só o cgroup ficou
    _processo_falso(isolar["proc"], 4242, 64002)   # e um processo com o usuário da vaga 1
    _processo_falso(isolar["proc"], 1, 0)          # o próprio serviço
    remocao = Remocao()
    real = partida.varrer_sobras
    chamadas = []

    def varrer(*args, **kwargs):
        chamadas.append((args, dict(kwargs)))
        return real(*args, remover_cgroup=remocao, **kwargs)

    monkeypatch.setattr(partida, "varrer_sobras", varrer)
    vistos = []
    servidores = Servidores(ao_criar=lambda: vistos.append((
        _subpastas(trabalho / "jaulas" / "firecracker"), _subpastas(cg / "caixa"),
        sorted(os.listdir(isolar["proc"])))))
    monkeypatch.setattr(partida, "criar_servidor", servidores)
    assert principal(_argv(versao, trabalho), {"CAIXA_CODIGO": codigo},
                     CriarExecutor(tmp_path / "maquinas")) == 0
    # Quando o servidor é criado, nada sobrou.
    assert vistos == [([], [], ["1", "self"])]
    assert chamadas == [((trabalho / "jaulas", cg),
                         {"raiz_proc": isolar["proc"], "uids": (64001, 64002)})]
    assert isolar["mortos"] == [4242]
    assert sorted(remocao.vistos) == sorted([(ID_A, "1"), (ID_B, "1")])
    abridor = servidores.criados[0].abridor
    assert abridor.em_quarentena() == 0 and abridor.em_uso() == 0
    registro = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert registro["evento"] == "partida" and registro["sobras"] == 2


def test_partida_para_com_sigterm(tmp_path, versao, codigo, monkeypatch, donos):
    class ServidorQueEspera(ServidorFalso):
        def __init__(self, *args):
            super().__init__(*args)
            self.parado = threading.Event()

        def serve_forever(self):
            manipulador = signal.getsignal(signal.SIGTERM)
            assert callable(manipulador)
            manipulador(signal.SIGTERM, None)
            assert self.parado.wait(5), "o SIGTERM não parou o servidor"

        def shutdown(self):
            self.parado.set()

    antes = signal.getsignal(signal.SIGTERM)
    servidores = Servidores(classe=ServidorQueEspera)
    monkeypatch.setattr(partida, "criar_servidor", servidores)
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina"),
                     {"CAIXA_CODIGO": codigo}, CriarExecutor(tmp_path / "maquinas")) == 0
    assert servidores.criados[0].parado.is_set()
    assert servidores.criados[0].fechado
    assert signal.getsignal(signal.SIGTERM) == antes


def _pedir(porta, caminho, cabecalhos=None):
    conexao = http.client.HTTPConnection("127.0.0.1", porta, timeout=10)
    try:
        conexao.request("GET", caminho, headers=cabecalhos or {})
        resposta = conexao.getresponse()
        return resposta.status, resposta.read()
    finally:
        conexao.close()


def test_partida_de_verdade_responde(tmp_path, versao, codigo, monkeypatch, donos):
    porta = _porta_livre()
    criados = []
    real = partida.criar_servidor

    def criar_servidor(*args, **kwargs):
        servidor = real(*args, **kwargs)
        criados.append(servidor)
        return servidor

    monkeypatch.setattr(partida, "criar_servidor", criar_servidor)
    resultado = []
    argv = _argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina", "--porta", str(porta))
    linha = threading.Thread(target=lambda: resultado.append(principal(
        argv, {"CAIXA_CODIGO": codigo}, CriarExecutor(tmp_path / "maquinas"))), daemon=True)
    linha.start()
    try:
        limite = time.monotonic() + 10
        while not criados and linha.is_alive() and time.monotonic() < limite:
            time.sleep(0.01)
        assert criados, f"o servidor não subiu: {resultado}"
        status, corpo = _pedir(porta, "/saude")
        assert status == 200
        saude = json.loads(corpo)
        assert saude["estado"] == "ok" and saude["em_quarentena"] == 0 and saude["em_uso"] == 0
        status, _ = _pedir(porta, "/versao")
        assert status == 401
        status, corpo = _pedir(porta, "/versao", {"Authorization": "Bearer " + codigo})
        assert status == 200
        assert json.loads(corpo) == versao_publica(carregar_manifesto(versao), LIMITES)
    finally:
        if criados:
            criados[0].shutdown()
        linha.join(10)
    assert resultado == [0]


def test_entrada_como_programa(tmp_path):
    ambiente = {k: v for k, v in os.environ.items() if not k.startswith("CAIXA_")}
    feito = subprocess.run(
        [sys.executable, "-X", "utf8", "-B", "-s", "-m", "ia.caixa.hospedeiro.partida"],
        cwd=str(RAIZ_DO_REPOSITORIO), env=ambiente, stdin=subprocess.DEVNULL, capture_output=True,
        timeout=60)
    assert feito.returncode == 2
    assert feito.stderr.decode("utf-8").startswith("PARTIDA RECUSADA: argumentos")
    assert feito.stdout == b""


def test_partida_recusada_e_excecao():
    assert issubclass(PartidaRecusada, Exception)
    assert issubclass(SobraPresa, Exception)
