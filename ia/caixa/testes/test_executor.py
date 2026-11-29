"""Testes do executor: jaula, processo, supervisão e limpeza.

Rodam em qualquer sistema: a supervisão com `vmm_falso.py` (um processo de verdade) e
o `executar` com um lançador falso, que guarda os argumentos. Nesses, `os.chown` e
`os.chmod` são trocados por espiões, para a jaula de verdade ser montada sem root e
no Windows; os donos e modos de verdade, e o processo de verdade num espaço de rede
vazio, são conferidos em Linux como root (na nuvem, Tarefa 13).
"""

import copy
import errno
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from ia.caixa.hospedeiro import executor
from ia.caixa.hospedeiro.envelope import EnvelopeInvalido, ler_estado, montar_entrada
from ia.caixa.hospedeiro.executor import (
    UNSHARE,
    Encerramento,
    ExecutorFirecracker,
    ler_oom_kill,
    preparar_jaula,
    supervisionar,
)
from ia.caixa.hospedeiro.maquina import comando_do_jailer, configuracao_da_maquina
from ia.caixa.limites import LIMITES, Limites, tamanho_do_disco_de_saida
from ia.caixa.testes.marcas import requer_linux, requer_root

VMM_FALSO = Path(__file__).with_name("vmm_falso.py")
CODIGO = "C0d1g0-de-teste-" + "x" * 32
# Limites pequenos: fora do Linux o disco de saída de 2 GiB não seria esparso.
PEQUENOS = Limites(saida_max_bytes=64 * 1024, tempo_s=5.0)
ENTRADA = montar_entrada(b"%PDF-1.7 documento ficticio", PEQUENOS)
ID_DE_MAQUINA = re.compile(r"[0-9a-f]{32}")

_LANCADOS = []


@pytest.fixture(autouse=True)
def _matar_sobras():
    """Nenhum processo falso sobra, nem se um teste falhar no meio."""
    yield
    while _LANCADOS:
        processo = _LANCADOS.pop()
        if processo.poll() is None:
            processo.kill()
        processo.wait()


def _lancar_falso(tmp_path, modo, saida=None):
    if saida is None:
        saida = tmp_path / "saida.img"
        saida.write_bytes(bytes(4096))
    processo = subprocess.Popen([sys.executable, "-I", str(VMM_FALSO), modo, str(saida)])
    _LANCADOS.append(processo)
    return processo, saida


def _valor(cmd, opcao):
    return cmd[cmd.index(opcao) + 1]


class ProcessoFalso:
    """Processo que já saiu: `poll` e `wait` devolvem o código, `kill` não faz nada."""

    def __init__(self, codigo=0):
        self.returncode = codigo

    def poll(self):
        return self.returncode

    def kill(self):
        pass

    def wait(self, timeout=None):
        return self.returncode


class LancadorFalso:
    """Faz o papel de `subprocess.Popen`: guarda os argumentos e não roda o jailer."""

    def __init__(self, ao_lancar=None):
        self.chamadas = []
        self._ao_lancar = ao_lancar

    def __call__(self, args, **kwargs):
        self.chamadas.append((list(args), dict(kwargs)))
        if self._ao_lancar is not None:
            return self._ao_lancar(list(args))
        return ProcessoFalso()


@pytest.fixture
def donos(monkeypatch):
    """Troca `os.chown` e `os.chmod` por espiões e devolve o que foi pedido, por nome."""
    pedidos = {"chown": {}, "chmod": {}}

    def chown(caminho, uid, gid, *args, **kwargs):
        pedidos["chown"][Path(caminho).name] = (uid, gid)

    def chmod(caminho, modo, *args, **kwargs):
        pedidos["chmod"][Path(caminho).name] = modo

    monkeypatch.setattr(os, "chown", chown, raising=False)
    monkeypatch.setattr(os, "chmod", chmod)
    return pedidos


@pytest.fixture
def versao(tmp_path):
    pasta = tmp_path / "versao"
    pasta.mkdir()
    (pasta / "vmlinux").write_bytes(b"nucleo ficticio")
    (pasta / "raiz.ext4").write_bytes(b"raiz ficticia")
    return pasta


def _executor(tmp_path, versao, lancar, raiz_cgroup=None, remover_cgroup=os.rmdir):
    return ExecutorFirecracker(versao=versao, base_jaulas=tmp_path / "jaulas",
                               raiz_cgroup=raiz_cgroup, lancar=lancar,
                               remover_cgroup=remover_cgroup)


def _com_cgroup_falso(raiz_cgroup):
    """Lançador que imita o jailer criando o cgroup e devolve um processo que já saiu."""

    def ao_lancar(cmd):
        _cgroup_falso(raiz_cgroup, cmd)
        return ProcessoFalso()

    return LancadorFalso(ao_lancar)


def _jaula(tmp_path, cmd):
    return tmp_path / "jaulas" / "firecracker" / _valor(cmd, "--id")


def _saida_da_jaula(tmp_path, cmd):
    return _jaula(tmp_path, cmd) / "root" / "saida.img"


def _cgroup_falso(raiz_cgroup, cmd, oom_kill=0, populado=0):
    """Imita o jailer: cria `caixa/<id>` com `cgroup.kill`, `cgroup.events` e `memory.events`."""
    pasta = raiz_cgroup / "caixa" / _valor(cmd, "--id")
    pasta.mkdir(parents=True)
    (pasta / "cgroup.kill").write_text("0", encoding="ascii")
    (pasta / "cgroup.events").write_text(f"populated {populado}\nfrozen 0\n", encoding="ascii")
    (pasta / "memory.events").write_text(
        f"low 0\nhigh 0\nmax 0\noom {oom_kill}\noom_kill {oom_kill}\noom_group_kill 0\n",
        encoding="ascii")
    return pasta


class ProcessoQueNaoMorre:
    """Processo preso: nunca sai, e `wait` com prazo estoura (sem prazo, o teste falha)."""

    pid = 4242

    def __init__(self):
        self.mortes = 0
        self.esperas = []

    def poll(self):
        return None

    def kill(self):
        self.mortes += 1

    def wait(self, timeout=None):
        self.esperas.append(timeout)
        if timeout is None:
            raise AssertionError("espera sem prazo: o serviço ficaria preso aqui")
        raise subprocess.TimeoutExpired("firecracker", timeout)


# Supervisão


def test_supervisionar_estado_mata_o_processo(tmp_path):
    p, saida = _lancar_falso(tmp_path, "estado")
    assert supervisionar(p, saida, LIMITES, prazo_s=5) == "estado" and p.poll() is not None


def test_supervisionar_prazo(tmp_path):
    p, saida = _lancar_falso(tmp_path, "nunca")
    inicio = time.monotonic()
    assert supervisionar(p, saida, LIMITES, prazo_s=0.5) == "prazo" and p.poll() is not None
    assert time.monotonic() - inicio < 3


def test_supervisionar_saiu_sem_estado(tmp_path):
    p, saida = _lancar_falso(tmp_path, "sai")
    assert supervisionar(p, saida, LIMITES, prazo_s=5) == "saiu" and p.poll() is not None


def test_vmm_falso_escreve_um_bloco_que_o_hospedeiro_aceita(tmp_path):
    p, saida = _lancar_falso(tmp_path, "estado_e_sai")
    assert p.wait(timeout=10) == 0
    estado = ler_estado(saida.read_bytes()[:4096], LIMITES)
    assert estado is not None and estado.situacao == 1 and estado.total_paginas == 1


def test_supervisionar_estado_escrito_antes_de_sair(tmp_path):
    # Intervalo longo: o processo escreve e sai entre duas leituras. Na volta seguinte
    # ele já saiu, e a leitura depois disso (a última) ainda acha o estado.
    p, saida = _lancar_falso(tmp_path, "estado_e_sai")
    assert supervisionar(p, saida, LIMITES, prazo_s=10, intervalo_s=1.0) == "estado"
    assert p.poll() is not None


def test_supervisionar_bloco_completo_e_impossivel_para_logo(tmp_path):
    # Marca e SHA-256 certos com campo impossível: a máquina já deu a última palavra.
    # A supervisão para, e a conferência da saída (Tarefa 5) recusa como `nao_abriu`.
    p, saida = _lancar_falso(tmp_path, "impossivel")
    inicio = time.monotonic()
    assert supervisionar(p, saida, LIMITES, prazo_s=5) == "estado" and p.poll() is not None
    assert time.monotonic() - inicio < 4
    with pytest.raises(EnvelopeInvalido):
        ler_estado(saida.read_bytes()[:4096], LIMITES)


def test_supervisionar_mata_o_processo_mesmo_com_erro(tmp_path):
    p, _ = _lancar_falso(tmp_path, "nunca", saida=tmp_path / "nao-usado-pelo-modo-nunca")
    with pytest.raises(OSError):
        supervisionar(p, tmp_path / "nao-existe", LIMITES, prazo_s=5)
    assert p.poll() is not None


def test_supervisionar_nao_aceita_bloco_pela_metade(tmp_path):
    # Os 60 bytes de campos sem o SHA-256: o bloco ainda não foi escrito por inteiro.
    saida = tmp_path / "saida.img"
    campos = struct.pack("<8sII32sIQ", b"SDLKSA01", 1, 1, bytes(32), 1, 10)
    saida.write_bytes(campos + bytes(4096 - len(campos)))
    p, _ = _lancar_falso(tmp_path, "sai", saida=saida)
    assert supervisionar(p, saida, LIMITES, prazo_s=5) == "saiu" and p.poll() is not None


# Lançamento: ambiente vazio, `unshare` por caminho absoluto, nada herdado


@pytest.mark.parametrize("com_cgroup", [True, False])
def test_processo_nasce_com_ambiente_vazio(tmp_path, versao, donos, monkeypatch, com_cgroup):
    monkeypatch.setenv("CAIXA_CODIGO", CODIGO)
    monkeypatch.setenv("CAIXA_CODIGO_ARQUIVO", "/run/segredo/codigo-de-teste")
    lancar = LancadorFalso()
    raiz_cgroup = tmp_path / "cgroup" if com_cgroup else None
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=raiz_cgroup)
    execucao = ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    try:
        assert len(lancar.chamadas) == 1
        args, kwargs = lancar.chamadas[0]
        assert kwargs["env"] == {}
        assert kwargs["executable"] == UNSHARE == "/usr/bin/unshare"
        assert args[:4] == ["unshare", "--net", "--", (versao / "jailer").as_posix()]
        assert kwargs["stdin"] == kwargs["stdout"] == kwargs["stderr"] == subprocess.DEVNULL
        assert kwargs["close_fds"] is True
        assert set(kwargs) == {"executable", "env", "stdin", "stdout", "stderr", "close_fds"}
        tudo = repr(lancar.chamadas)
        assert CODIGO not in tudo and "/run/segredo" not in tudo and "CAIXA" not in tudo
        assert all(isinstance(x, str) for x in args)
    finally:
        execucao.limpar()


def test_comando_lancado_e_o_do_jailer(tmp_path, versao, donos):
    lancar = LancadorFalso()
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=tmp_path / "cgroup")
    ex.executar(entrada=ENTRADA, vaga=1, lim=PEQUENOS).limpar()
    args, _ = lancar.chamadas[0]
    id_maquina = _valor(args, "--id")
    assert ID_DE_MAQUINA.fullmatch(id_maquina)
    assert args == comando_do_jailer(id_maquina=id_maquina, vaga=1, lim=PEQUENOS, versao=versao,
                                     base_jaulas=tmp_path / "jaulas", com_cgroup=True)


def test_sem_cgroup_por_maquina_o_comando_nao_leva_cgroup(tmp_path, versao, donos):
    lancar = LancadorFalso()
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=None)
    ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS).limpar()
    args, _ = lancar.chamadas[0]
    assert "--cgroup" not in args and "--parent-cgroup" not in args


def test_cada_execucao_tem_maquina_e_jaula_novas(tmp_path, versao, donos):
    lancar = LancadorFalso()
    ex = _executor(tmp_path, versao, lancar)
    a = ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    b = ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    try:
        ids = [_valor(args, "--id") for args, _ in lancar.chamadas]
        assert ids[0] != ids[1] and a.saida != b.saida
    finally:
        a.limpar()
        b.limpar()


# Configuração gravada na jaula


def test_maquina_json_gravado_e_o_dicionario_conferido(tmp_path, versao, donos, monkeypatch):
    conferidos = []
    conferir_de_verdade = executor.conferir_sem_rede

    def espiao(conf):
        conferidos.append(copy.deepcopy(conf))
        return conferir_de_verdade(conf)

    monkeypatch.setattr(executor, "conferir_sem_rede", espiao)
    execucao = _executor(tmp_path, versao, LancadorFalso()).executar(
        entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    try:
        gravado = (execucao.saida.parent / "maquina.json").read_bytes()
        assert len(conferidos) == 1
        assert json.loads(gravado) == conferidos[0]
        assert gravado == json.dumps(conferidos[0]).encode("ascii")
        # E é a configuração da Tarefa 6, com os valores (raiz só de leitura, sem rede).
        assert json.loads(gravado) == configuracao_da_maquina(PEQUENOS)
    finally:
        execucao.limpar()


@pytest.mark.parametrize("chave,valor", [
    ("network-interfaces", [{"iface_id": "eth0", "host_dev_name": "tap0"}]),
    ("vsock", {"guest_cid": 3, "uds_path": "/v.sock"}),
])
def test_preparar_jaula_confere_antes_de_criar(tmp_path, versao, donos, chave, valor):
    conf = configuracao_da_maquina(PEQUENOS)
    conf[chave] = valor
    raiz = tmp_path / "jaulas" / "firecracker" / ("a" * 32) / "root"
    with pytest.raises(ValueError):
        preparar_jaula(raiz, versao, ENTRADA, conf, 64001, PEQUENOS)
    assert not (tmp_path / "jaulas").exists()
    assert donos == {"chown": {}, "chmod": {}}


class _OutraChave(str):
    """Texto igual a uma chave permitida, mas outra chave do dicionário."""

    __hash__ = object.__hash__

    def __eq__(self, outro):
        return self is outro


def test_preparar_jaula_recusa_configuracao_que_nao_volta_igual(tmp_path, versao, donos):
    # Duas chaves "is_read_only" no JSON: o Python fica com a última e passaria na
    # conferência, mas o texto gravado não seria o dicionário conferido.
    conf = configuracao_da_maquina(PEQUENOS)
    conf["drives"][0][_OutraChave("is_read_only")] = False
    assert json.dumps(conf).count('"is_read_only"') == 4
    with pytest.raises(ValueError, match="JSON"):
        preparar_jaula(tmp_path / "j" / "root", versao, ENTRADA, conf, 64001, PEQUENOS)
    assert not (tmp_path / "j").exists()


def test_preparar_jaula_pede_donos_e_modos(tmp_path, versao, donos):
    raiz = tmp_path / "jaulas" / "firecracker" / ("a" * 32) / "root"
    preparar_jaula(raiz, versao, ENTRADA, configuracao_da_maquina(PEQUENOS), 64002, PEQUENOS)
    assert donos["chown"] == {"root": (0, 0), "entrada.img": (64002, 64002),
                              "saida.img": (64002, 64002), "maquina.json": (0, 0)}
    assert donos["chmod"] == {"root": 0o700, "entrada.img": 0o400,
                              "saida.img": 0o600, "maquina.json": 0o444}
    # Núcleo e raiz: ligação física, sem `chown` nem `chmod` (mudariam o original).
    for nome in ("vmlinux", "raiz.ext4"):
        assert os.path.samefile(raiz / nome, versao / nome)
        assert os.stat(raiz / nome).st_nlink == 2
    assert (raiz / "entrada.img").read_bytes() == ENTRADA
    assert (raiz / "saida.img").stat().st_size == tamanho_do_disco_de_saida(PEQUENOS)
    assert sorted(p.name for p in raiz.iterdir()) == [
        "entrada.img", "maquina.json", "raiz.ext4", "saida.img", "vmlinux"]


def test_preparar_jaula_nunca_reusa_uma_jaula(tmp_path, versao, donos):
    raiz = tmp_path / "jaulas" / "firecracker" / ("a" * 32) / "root"
    raiz.mkdir(parents=True)
    with pytest.raises(FileExistsError):
        preparar_jaula(raiz, versao, ENTRADA, configuracao_da_maquina(PEQUENOS), 64001, PEQUENOS)


@requer_root
@requer_linux
def test_preparar_jaula(tmp_path):
    versao = tmp_path / "versao"
    versao.mkdir()
    for nome in ("vmlinux", "raiz.ext4"):
        (versao / nome).write_bytes(b"artefato ficticio " + nome.encode())
        os.chown(versao / nome, 0, 0)
        os.chmod(versao / nome, 0o444)
    raiz = tmp_path / "jaulas" / "firecracker" / ("a" * 32) / "root"
    entrada = montar_entrada(b"%PDF-1.7 documento ficticio", LIMITES)
    preparar_jaula(raiz, versao, entrada, configuracao_da_maquina(LIMITES), 64001, LIMITES)

    def dono_e_modo(caminho):
        st = os.stat(caminho)
        return st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode)

    assert dono_e_modo(raiz) == (0, 0, 0o700)
    for nome in ("vmlinux", "raiz.ext4"):
        st = os.stat(raiz / nome)
        assert st.st_nlink > 1 and os.path.samefile(raiz / nome, versao / nome)
        assert (st.st_uid, stat.S_IMODE(st.st_mode)) == (0, 0o444)
    assert os.stat(versao / "vmlinux").st_uid == 0
    assert dono_e_modo(raiz / "entrada.img") == (64001, 64001, 0o400)
    assert (raiz / "entrada.img").read_bytes() == entrada
    saida = os.stat(raiz / "saida.img")
    assert (saida.st_uid, saida.st_gid, stat.S_IMODE(saida.st_mode)) == (64001, 64001, 0o600)
    assert saida.st_size == tamanho_do_disco_de_saida(LIMITES)
    assert saida.st_blocks * 512 < 2**20   # esparso: 2 GiB declarados, quase nada ocupado
    assert dono_e_modo(raiz / "maquina.json") == (0, 0, 0o444)
    assert json.loads((raiz / "maquina.json").read_bytes()) == configuracao_da_maquina(LIMITES)


# Execução e encerramento


def test_executar_ve_o_estado_do_vmm_falso(tmp_path, versao, donos):
    def ao_lancar(cmd):
        saida = _jaula(tmp_path, cmd) / "root" / "saida.img"
        return _lancar_falso(tmp_path, "estado", saida=saida)[0]

    execucao = _executor(tmp_path, versao, LancadorFalso(ao_lancar)).executar(
        entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    jaula = execucao.saida.parent.parent
    try:
        assert execucao.encerramento.como == "estado"
        assert execucao.encerramento.sem_memoria is False
        assert execucao.encerramento.ms_maquina > 0
        assert execucao.saida.name == "saida.img" and execucao.saida.parent.name == "root"
        assert ler_estado(execucao.saida.read_bytes()[:4096], PEQUENOS) is not None
        assert all(p.poll() is not None for p in _LANCADOS)
    finally:
        execucao.limpar()
    assert not jaula.exists()


@pytest.mark.parametrize("oom_kill,sem_memoria", [(1, True), (0, False)])
def test_executar_le_oom_kill_do_cgroup(tmp_path, versao, donos, oom_kill, sem_memoria):
    raiz_cgroup = tmp_path / "cgroup"

    def ao_lancar(cmd):
        _cgroup_falso(raiz_cgroup, cmd, oom_kill=oom_kill)
        return ProcessoFalso(codigo=-9)

    ex = _executor(tmp_path, versao, LancadorFalso(ao_lancar), raiz_cgroup=raiz_cgroup,
                   remover_cgroup=shutil.rmtree)
    execucao = ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    try:
        assert execucao.encerramento.como == "saiu"
        assert execucao.encerramento.sem_memoria is sem_memoria
    finally:
        execucao.limpar()


def test_executar_sem_memory_events_nao_e_falta_de_memoria(tmp_path, versao, donos):
    # O jailer pode falhar antes de criar o cgroup: o processo sai e nada foi medido.
    ex = _executor(tmp_path, versao, LancadorFalso(), raiz_cgroup=tmp_path / "cgroup")
    execucao = ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    try:
        assert execucao.encerramento.como == "saiu"
        assert execucao.encerramento.sem_memoria is False
    finally:
        execucao.limpar()


def test_encerramento_so_com_os_tres_jeitos():
    for como in ("estado", "saiu", "prazo"):
        assert Encerramento(como, False, 1.0).como == como
    with pytest.raises(ValueError):
        Encerramento("outro", False, 1.0)


# Limpeza


def test_limpar_e_idempotente(tmp_path, versao, donos):
    raiz_cgroup = tmp_path / "cgroup"
    kill_visto = []

    def remover(caminho):
        kill_visto.append((Path(caminho) / "cgroup.kill").read_text(encoding="ascii"))
        shutil.rmtree(caminho)

    lancar = _com_cgroup_falso(raiz_cgroup)
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=raiz_cgroup, remover_cgroup=remover)
    execucao = ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    cmd, _ = lancar.chamadas[0]
    jaula = _jaula(tmp_path, cmd)
    cgroup = raiz_cgroup / "caixa" / _valor(cmd, "--id")
    assert jaula.exists() and cgroup.exists()
    execucao.limpar()
    execucao.limpar()
    assert not jaula.exists() and not cgroup.exists()
    assert kill_visto == ["1"]
    assert list((tmp_path / "jaulas" / "firecracker").iterdir()) == []


def test_limpar_mata_o_processo_vivo_quando_executar_falha(tmp_path, versao, donos, monkeypatch):
    def supervisao_que_quebra(*args, **kwargs):
        raise RuntimeError("falha de teste na supervisão")

    monkeypatch.setattr(executor, "supervisionar", supervisao_que_quebra)

    def ao_lancar(cmd):
        return _lancar_falso(tmp_path, "nunca", saida=_jaula(tmp_path, cmd) / "root" / "saida.img")[0]

    lancar = LancadorFalso(ao_lancar)
    with pytest.raises(RuntimeError):
        _executor(tmp_path, versao, lancar).executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    assert _LANCADOS and all(p.poll() is not None for p in _LANCADOS)
    assert not _jaula(tmp_path, lancar.chamadas[0][0]).exists()


def test_qualquer_erro_do_executar_leva_a_execucao(tmp_path, versao, donos, monkeypatch):
    # Não só `MaquinaNaoMorreu`: o abridor tenta o `limpar` de novo por qualquer erro.
    def supervisao_que_quebra(*args, **kwargs):
        raise RuntimeError("falha de teste na supervisão")

    monkeypatch.setattr(executor, "supervisionar", supervisao_que_quebra)
    lancar = LancadorFalso()
    with pytest.raises(RuntimeError) as erro:
        _executor(tmp_path, versao, lancar).executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    assert isinstance(erro.value.execucao, executor.ExecucaoFirecracker)
    assert erro.value.execucao.saida == _saida_da_jaula(tmp_path, lancar.chamadas[0][0])
    erro.value.execucao.limpar()   # a limpeza de dentro terminou: não faz nada


def test_falha_da_limpeza_dentro_do_executar_leva_a_execucao(tmp_path, versao, donos,
                                                             monkeypatch):
    # A supervisão quebra e o `limpar` de dentro falha (remoção do cgroup negada): o erro
    # que sobe é o da limpeza, com a execução, e o `limpar` por ela termina o serviço.
    def supervisao_que_quebra(*args, **kwargs):
        raise RuntimeError("falha de teste na supervisão")

    monkeypatch.setattr(executor, "supervisionar", supervisao_que_quebra)
    raiz_cgroup = tmp_path / "cgroup"
    tentativas = []

    def remover(caminho):
        tentativas.append(caminho)
        if len(tentativas) == 1:
            raise PermissionError(errno.EACCES, "falha de teste", str(caminho))
        shutil.rmtree(caminho)

    lancar = _com_cgroup_falso(raiz_cgroup)
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=raiz_cgroup, remover_cgroup=remover)
    with pytest.raises(PermissionError) as erro:
        ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    cmd = lancar.chamadas[0][0]
    assert isinstance(erro.value.execucao, executor.ExecucaoFirecracker)
    assert isinstance(erro.value.__context__, RuntimeError)
    assert (raiz_cgroup / "caixa" / _valor(cmd, "--id")).exists()
    erro.value.execucao.limpar()
    assert not (raiz_cgroup / "caixa" / _valor(cmd, "--id")).exists()
    assert not _jaula(tmp_path, cmd).exists()


def test_executar_limpa_e_repassa_keyboard_interrupt(tmp_path, versao, donos, monkeypatch):
    # `BaseException` também limpa: interrupção no meio não deixa máquina nem jaula.
    def supervisao_interrompida(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(executor, "supervisionar", supervisao_interrompida)
    lancar = LancadorFalso(
        lambda cmd: _lancar_falso(tmp_path, "nunca", saida=_saida_da_jaula(tmp_path, cmd))[0])
    with pytest.raises(KeyboardInterrupt) as erro:
        _executor(tmp_path, versao, lancar).executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    assert _LANCADOS and all(p.poll() is not None for p in _LANCADOS)
    assert not _jaula(tmp_path, lancar.chamadas[0][0]).exists()
    assert isinstance(erro.value.execucao, executor.ExecucaoFirecracker)


def test_executar_respeita_o_prazo_dos_limites(tmp_path, versao, donos):
    lim = Limites(saida_max_bytes=64 * 1024, tempo_s=0.5)
    lancar = LancadorFalso(
        lambda cmd: _lancar_falso(tmp_path, "nunca", saida=_saida_da_jaula(tmp_path, cmd))[0])
    execucao = _executor(tmp_path, versao, lancar).executar(entrada=ENTRADA, vaga=0, lim=lim)
    jaula = _jaula(tmp_path, lancar.chamadas[0][0])
    try:
        assert execucao.encerramento.como == "prazo"
        # Nem antes do prazo de `lim`, nem muito depois dele.
        assert 450 <= execucao.encerramento.ms_maquina < 3000
        assert _LANCADOS and all(p.poll() is not None for p in _LANCADOS)
    finally:
        execucao.limpar()
    assert not jaula.exists()


def test_supervisionar_espera_a_morte_com_prazo_e_erro_explicito(tmp_path):
    saida = tmp_path / "saida.img"
    saida.write_bytes(bytes(4096))
    preso = ProcessoQueNaoMorre()
    with pytest.raises(executor.MaquinaNaoMorreu):
        supervisionar(preso, saida, LIMITES, prazo_s=0.05)
    assert preso.mortes >= 1
    assert preso.esperas and all(t is not None and 0 < t <= 60 for t in preso.esperas)


def test_executar_com_processo_que_nao_morre_mata_o_cgroup_e_apaga_a_jaula(tmp_path, versao,
                                                                           donos):
    raiz_cgroup = tmp_path / "cgroup"
    kill_visto = []

    def ao_lancar(cmd):
        _cgroup_falso(raiz_cgroup, cmd)
        return ProcessoQueNaoMorre()

    def remover(caminho):
        kill_visto.append((Path(caminho) / "cgroup.kill").read_text(encoding="ascii"))
        shutil.rmtree(caminho)

    lancar = LancadorFalso(ao_lancar)
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=raiz_cgroup, remover_cgroup=remover)
    with pytest.raises(executor.MaquinaNaoMorreu):
        ex.executar(entrada=ENTRADA, vaga=0, lim=Limites(saida_max_bytes=64 * 1024, tempo_s=0.05))
    assert kill_visto == ["1"]
    assert not _jaula(tmp_path, lancar.chamadas[0][0]).exists()


class ProcessoQueNaoMorreVigiado(ProcessoQueNaoMorre):
    """Anota o que havia em `cgroup.kill` a cada espera pela morte."""

    def __init__(self, cgroup_kill):
        super().__init__()
        self._cgroup_kill = cgroup_kill
        self.kill_na_espera = []

    def wait(self, timeout=None):
        existe = self._cgroup_kill.exists()
        self.kill_na_espera.append(self._cgroup_kill.read_text(encoding="ascii") if existe else None)
        return super().wait(timeout)


def _executar_com_processo_preso(tmp_path, versao, remover_cgroup=shutil.rmtree):
    """Roda o `executar` com um processo que nunca morre; devolve o erro e o processo."""
    raiz_cgroup = tmp_path / "cgroup"
    presos = []

    def ao_lancar(cmd):
        pasta = _cgroup_falso(raiz_cgroup, cmd)
        presos.append(ProcessoQueNaoMorreVigiado(pasta / "cgroup.kill"))
        return presos[0]

    lancar = LancadorFalso(ao_lancar)
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=raiz_cgroup,
                   remover_cgroup=remover_cgroup)
    with pytest.raises(executor.MaquinaNaoMorreu) as erro:
        ex.executar(entrada=ENTRADA, vaga=0, lim=Limites(saida_max_bytes=64 * 1024, tempo_s=0.05))
    return erro.value, presos[0], lancar.chamadas[0][0]


def test_maquina_que_nao_morre_leva_a_execucao(tmp_path, versao, donos):
    # O abridor põe a vaga em quarentena e tenta o `limpar` de novo pela execução.
    erro, preso, cmd = _executar_com_processo_preso(tmp_path, versao)
    assert isinstance(erro.execucao, executor.ExecucaoFirecracker)
    assert erro.execucao.saida == _saida_da_jaula(tmp_path, cmd)
    esperas = len(preso.esperas)
    with pytest.raises(executor.MaquinaNaoMorreu) as de_novo:
        erro.execucao.limpar()
    assert de_novo.value.execucao is erro.execucao
    assert len(preso.esperas) == esperas + 1   # tentou de novo, não ficou marcado como limpo


class ProcessoQueMorreTarde(ProcessoQueNaoMorre):
    """Não morre na espera da supervisão; morre na espera do `limpar`."""

    def wait(self, timeout=None):
        if self.esperas:
            self.esperas.append(timeout)
            return -9
        return super().wait(timeout)

    def poll(self):
        return -9 if len(self.esperas) > 1 else None


def test_maquina_que_morre_so_na_limpeza_tambem_leva_a_execucao(tmp_path, versao, donos):
    # O `limpar` termina sem erro, e o `MaquinaNaoMorreu` da supervisão sobe com a execução.
    lancar = LancadorFalso(lambda cmd: ProcessoQueMorreTarde())
    with pytest.raises(executor.MaquinaNaoMorreu) as erro:
        _executor(tmp_path, versao, lancar).executar(
            entrada=ENTRADA, vaga=0, lim=Limites(saida_max_bytes=64 * 1024, tempo_s=0.05))
    assert erro.value.execucao is not None
    assert not _jaula(tmp_path, lancar.chamadas[0][0]).exists()
    erro.value.execucao.limpar()   # já limpa: não faz nada


def test_limpar_mata_o_cgroup_antes_de_esperar_o_processo(tmp_path, versao, donos):
    # Primeira espera: a da supervisão, antes do `cgroup.kill`. Segunda: a do `limpar`,
    # que já encontra `1` em `cgroup.kill`.
    _, preso, _ = _executar_com_processo_preso(tmp_path, versao)
    assert preso.kill_na_espera == ["0", "1"]


def test_maquina_que_nao_morre_vence_a_falha_da_limpeza(tmp_path, versao, donos, monkeypatch):
    # O cgroup nunca esvazia e a remoção dá EBUSY: o chamador recebe `MaquinaNaoMorreu`
    # (com a execução), e a falha da limpeza vai junto, como causa.
    monkeypatch.setattr(executor, "_ESPERA_DO_CGROUP_S", 0.1)
    raiz_cgroup = tmp_path / "cgroup"

    def ao_lancar(cmd):
        _cgroup_falso(raiz_cgroup, cmd, populado=1)
        return ProcessoFalso()

    def remover_ocupado(caminho):
        raise OSError(errno.EBUSY, "ocupado", str(caminho))

    lancar = LancadorFalso(ao_lancar)
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=raiz_cgroup,
                   remover_cgroup=remover_ocupado)
    with pytest.raises(executor.MaquinaNaoMorreu) as erro:
        ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    assert erro.value.execucao is not None
    assert isinstance(erro.value.__cause__, OSError) and erro.value.__cause__.errno == errno.EBUSY
    assert not _jaula(tmp_path, lancar.chamadas[0][0]).exists()


def test_executar_mata_o_cgroup_antes_de_devolver(tmp_path, versao, donos):
    # Nenhum processo do cgroup escreve em `saida.img` enquanto o chamador lê.
    raiz_cgroup = tmp_path / "cgroup"
    lancar = _com_cgroup_falso(raiz_cgroup)
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=raiz_cgroup, remover_cgroup=shutil.rmtree)
    execucao = ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    try:
        cgroup = raiz_cgroup / "caixa" / _valor(lancar.chamadas[0][0], "--id")
        assert (cgroup / "cgroup.kill").read_text(encoding="ascii") == "1"
    finally:
        execucao.limpar()


def test_executar_espera_o_cgroup_esvaziar(tmp_path, versao, donos):
    raiz_cgroup = tmp_path / "cgroup"
    relogios = []

    def ao_lancar(cmd):
        pasta = _cgroup_falso(raiz_cgroup, cmd, populado=1)
        esvaziar = threading.Timer(0.3, (pasta / "cgroup.events").write_text,
                                   args=("populated 0\nfrozen 0\n",), kwargs={"encoding": "ascii"})
        relogios.append(esvaziar)
        esvaziar.start()
        return ProcessoFalso()

    ex = _executor(tmp_path, versao, LancadorFalso(ao_lancar), raiz_cgroup=raiz_cgroup,
                   remover_cgroup=shutil.rmtree)
    inicio = time.monotonic()
    execucao = ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    decorrido = time.monotonic() - inicio
    try:
        assert execucao.encerramento.como == "saiu"
        # O cgroup só esvazia 0,3 s depois do lançamento: o `executar` esperou por isso.
        assert decorrido >= 0.25
    finally:
        relogios[0].join()
        execucao.limpar()


def test_executar_com_cgroup_que_nao_esvazia_falha_e_limpa(tmp_path, versao, donos, monkeypatch):
    monkeypatch.setattr(executor, "_ESPERA_DO_CGROUP_S", 0.1)
    raiz_cgroup = tmp_path / "cgroup"

    def ao_lancar(cmd):
        _cgroup_falso(raiz_cgroup, cmd, populado=1)
        return ProcessoFalso()

    lancar = LancadorFalso(ao_lancar)
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=raiz_cgroup, remover_cgroup=shutil.rmtree)
    with pytest.raises(executor.MaquinaNaoMorreu) as erro:
        ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    cmd = lancar.chamadas[0][0]
    assert not _jaula(tmp_path, cmd).exists()
    assert not (raiz_cgroup / "caixa" / _valor(cmd, "--id")).exists()
    # A limpeza terminou: a execução vai junto, e chamar de novo não faz nada.
    assert erro.value.execucao.saida == _saida_da_jaula(tmp_path, cmd)
    erro.value.execucao.limpar()


def test_executar_apaga_a_jaula_se_a_montagem_falha(tmp_path, donos):
    versao_vazia = tmp_path / "versao"
    versao_vazia.mkdir()   # sem vmlinux: a ligação física falha no meio da montagem
    lancar = LancadorFalso()
    with pytest.raises(OSError):
        _executor(tmp_path, versao_vazia, lancar).executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    assert lancar.chamadas == []
    assert list((tmp_path / "jaulas" / "firecracker").iterdir()) == []


def test_executar_apaga_a_jaula_se_o_lancamento_falha(tmp_path, versao, donos):
    def ao_lancar(cmd):
        raise FileNotFoundError(UNSHARE)

    lancar = LancadorFalso(ao_lancar)
    with pytest.raises(FileNotFoundError):
        _executor(tmp_path, versao, lancar).executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    assert not _jaula(tmp_path, lancar.chamadas[0][0]).exists()


def test_executar_recusa_vaga_fora_da_faixa_sem_criar_nada(tmp_path, versao, donos):
    lancar = LancadorFalso()
    with pytest.raises(ValueError):
        _executor(tmp_path, versao, lancar).executar(entrada=ENTRADA, vaga=PEQUENOS.simultaneos,
                                                     lim=PEQUENOS)
    assert lancar.chamadas == [] and not (tmp_path / "jaulas").exists()


def test_limpar_apaga_a_jaula_mesmo_se_o_cgroup_falha(tmp_path, versao, donos):
    raiz_cgroup = tmp_path / "cgroup"
    tentativas = []

    def remover(caminho):
        tentativas.append(caminho)
        if len(tentativas) == 1:
            raise PermissionError(errno.EACCES, "falha de teste", str(caminho))
        shutil.rmtree(caminho)

    lancar = _com_cgroup_falso(raiz_cgroup)
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=raiz_cgroup, remover_cgroup=remover)
    execucao = ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    cmd, _ = lancar.chamadas[0]
    with pytest.raises(PermissionError):
        execucao.limpar()
    assert not _jaula(tmp_path, cmd).exists()            # a jaula sumiu mesmo assim
    execucao.limpar()                                     # a segunda chamada termina o serviço
    assert not (raiz_cgroup / "caixa" / _valor(cmd, "--id")).exists()
    execucao.limpar()
    assert len(tentativas) == 2


def test_limpar_espera_o_cgroup_desocupar(tmp_path, versao, donos):
    raiz_cgroup = tmp_path / "cgroup"
    tentativas = []

    def remover(caminho):
        tentativas.append(caminho)
        if len(tentativas) < 3:
            raise OSError(errno.EBUSY, "ocupado", str(caminho))
        shutil.rmtree(caminho)

    lancar = _com_cgroup_falso(raiz_cgroup)
    ex = _executor(tmp_path, versao, lancar, raiz_cgroup=raiz_cgroup, remover_cgroup=remover)
    ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS).limpar()
    assert len(tentativas) == 3
    assert list((raiz_cgroup / "caixa").iterdir()) == []


# memory.events


def test_ler_oom_kill(tmp_path):
    eventos = tmp_path / "memory.events"
    eventos.write_text("low 0\nhigh 0\nmax 0\noom 1\noom_kill 1\n", encoding="ascii")
    assert ler_oom_kill(eventos) == 1


def test_ler_oom_kill_zero_e_sem_confundir_com_oom_group_kill(tmp_path):
    eventos = tmp_path / "memory.events"
    eventos.write_text("low 0\nhigh 0\nmax 3\noom 0\noom_kill 0\noom_group_kill 5\n",
                       encoding="ascii")
    assert ler_oom_kill(eventos) == 0
    eventos.write_text("oom_group_kill 5\noom_kill 2\n", encoding="ascii")
    assert ler_oom_kill(eventos) == 2


def test_ler_oom_kill_sem_a_linha_e_zero(tmp_path):
    eventos = tmp_path / "memory.events"
    eventos.write_text("low 0\nhigh 0\n", encoding="ascii")
    assert ler_oom_kill(eventos) == 0


def test_ler_oom_kill_valor_estranho_falha(tmp_path):
    eventos = tmp_path / "memory.events"
    eventos.write_text("oom_kill muitos\n", encoding="ascii")
    with pytest.raises(ValueError):
        ler_oom_kill(eventos)


# De verdade, em Linux como root: `/usr/bin/unshare`, ambiente vazio, rede vazia


_JAILER_FALSO = """#!PYTHON -IS
import hashlib, json, socket, struct, sys, time
argumentos = sys.argv[1:]
base = argumentos[argumentos.index("--chroot-base-dir") + 1]
ident = argumentos[argumentos.index("--id") + 1]
with open("/proc/self/environ", "rb") as arquivo:
    ambiente = arquivo.read().decode("latin-1")
interfaces = sorted(nome for _, nome in socket.if_nameindex())
corpo = json.dumps({"ambiente": ambiente, "interfaces": interfaces}).encode("ascii")
campos = struct.pack("<8sII32sIQ", b"SDLKSA01", 1, 3, bytes(32), 0, len(corpo))
with open(base + "/firecracker/" + ident + "/root/saida.img", "r+b") as arquivo:
    arquivo.seek(4096)
    arquivo.write(corpo)
    arquivo.flush()
    arquivo.seek(0)
    arquivo.write(campos + hashlib.sha256(campos).digest())
    arquivo.flush()
while True:
    time.sleep(60)
"""


@pytest.mark.skipif(not os.path.exists(UNSHARE), reason="requer /usr/bin/unshare")
@requer_root
@requer_linux
def test_executar_de_verdade_num_espaco_de_rede_vazio(tmp_path, monkeypatch):
    monkeypatch.setenv("CAIXA_CODIGO", CODIGO)
    versao = tmp_path / "versao"
    versao.mkdir()
    for nome in ("vmlinux", "raiz.ext4"):
        (versao / nome).write_bytes(b"artefato ficticio")
        os.chmod(versao / nome, 0o444)
    jailer = versao / "jailer"
    jailer.write_text(_JAILER_FALSO.replace("PYTHON", sys.executable), encoding="ascii")
    os.chmod(jailer, 0o755)
    ex = ExecutorFirecracker(versao=versao, base_jaulas=tmp_path / "jaulas", raiz_cgroup=None)
    execucao = ex.executar(entrada=ENTRADA, vaga=0, lim=PEQUENOS)
    jaula = execucao.saida.parent.parent
    try:
        assert execucao.encerramento.como == "estado"
        dados = execucao.saida.read_bytes()
        estado = ler_estado(dados[:4096], PEQUENOS)
        relato = json.loads(dados[4096:4096 + estado.bytes_corpo])
        assert relato["ambiente"] == ""
        assert relato["interfaces"] == ["lo"]
    finally:
        execucao.limpar()
    assert not jaula.exists()
