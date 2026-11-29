"""Testes da configuração da máquina virtual e do comando do jailer.

A regra "sem rede" vira código aqui: a configuração só tem `boot-source`, `drives`
e `machine-config`, e o processo nasce num espaço de rede vazio (`unshare --net`),
sem `--netns` e sem nada do ambiente do serviço na linha de comando.
"""

import copy
import json
import re
import sys
from pathlib import Path

import pytest

from ia.caixa.hospedeiro.maquina import (
    LINHA_DO_NUCLEO,
    UID_BASE,
    comando_do_jailer,
    conferir_sem_rede,
    configuracao_da_maquina,
    memoria_do_processo_bytes,
    novo_id_de_maquina,
    uid_da_vaga,
)
from ia.caixa.limites import LIMITES, Limites, tamanho_do_disco_de_saida


def _comando(**mudancas):
    argumentos = dict(id_maquina="a" * 32, vaga=0, lim=LIMITES, versao=Path("/v"),
                      base_jaulas=Path("/j"), com_cgroup=True)
    argumentos.update(mudancas)
    return comando_do_jailer(**argumentos)


def _valores(cmd, opcao):
    """Valores que vêm logo depois de cada ocorrência de `opcao`, antes do `--` do jailer."""
    fim = len(cmd) - 4   # o `--` que separa as opções do Firecracker
    return [cmd[i + 1] for i in range(fim) if cmd[i] == opcao]


# Configuração da máquina virtual


def test_configuracao_sem_rede():
    conf = configuracao_da_maquina(LIMITES)
    assert set(conf) == {"boot-source", "drives", "machine-config"}
    assert "network" not in json.dumps(conf) and "vsock" not in json.dumps(conf)


def test_configuracao_sem_mmds_logger_nem_metricas():
    texto = json.dumps(configuracao_da_maquina(LIMITES))
    for proibido in ("mmds", "logger", "metrics", "socket", "balloon", "entropy"):
        assert proibido not in texto


def test_configuracao_passa_na_propria_conferencia():
    assert conferir_sem_rede(configuracao_da_maquina(LIMITES)) is None


def test_discos():
    d = {x["drive_id"]: x for x in configuracao_da_maquina(LIMITES)["drives"]}
    assert d["raiz"] == {"drive_id": "raiz", "path_on_host": "/raiz.ext4",
                         "is_root_device": True, "is_read_only": True}
    assert d["entrada"]["is_read_only"] is True and d["entrada"]["path_on_host"] == "/entrada.img"
    assert d["saida"]["is_read_only"] is False and d["saida"]["path_on_host"] == "/saida.img"


def test_discos_completos_e_na_ordem_do_programa_de_dentro():
    # O `init` lê a entrada em /dev/vdb e escreve a saída em /dev/vdc: a ordem importa.
    discos = configuracao_da_maquina(LIMITES)["drives"]
    assert [x["drive_id"] for x in discos] == ["raiz", "entrada", "saida"]
    assert discos[1] == {"drive_id": "entrada", "path_on_host": "/entrada.img",
                         "is_root_device": False, "is_read_only": True}
    assert discos[2] == {"drive_id": "saida", "path_on_host": "/saida.img",
                         "is_root_device": False, "is_read_only": False}


def test_maquina_e_nucleo():
    conf = configuracao_da_maquina(LIMITES)
    assert conf["machine-config"] == {"vcpu_count": 1, "mem_size_mib": 512, "smt": False}
    assert conf["boot-source"] == {"kernel_image_path": "/vmlinux", "boot_args": LINHA_DO_NUCLEO}


def test_linha_do_nucleo_sem_serial():
    assert LINHA_DO_NUCLEO == (
        "8250.nr_uarts=0 quiet loglevel=0 reboot=k panic=-1 pci=off ro init=/sbin/init "
        "i8042.noaux i8042.nomux i8042.nopnp i8042.dumbkbd random.trust_cpu=on")
    assert "console=" not in LINHA_DO_NUCLEO and "ip=" not in LINHA_DO_NUCLEO


def test_configuracao_segue_os_limites():
    conf = configuracao_da_maquina(Limites(memoria_mib=256, processadores=2))
    assert conf["machine-config"] == {"vcpu_count": 2, "mem_size_mib": 256, "smt": False}


def test_configuracao_nova_a_cada_chamada():
    a = configuracao_da_maquina(LIMITES)
    a["drives"][0]["is_read_only"] = False
    assert configuracao_da_maquina(LIMITES)["drives"][0]["is_read_only"] is True


# Conferência da configuração


@pytest.mark.parametrize("chave,valor", [
    ("network-interfaces", [{"iface_id": "eth0", "host_dev_name": "tap0"}]),
    ("vsock", {"guest_cid": 3, "uds_path": "/v.sock"}),
    ("mmds-config", {"network_interfaces": ["eth0"]}),
])
def test_conferir_sem_rede_recusa(chave, valor):
    conf = configuracao_da_maquina(LIMITES)
    conf[chave] = valor
    with pytest.raises(ValueError):
        conferir_sem_rede(conf)


@pytest.mark.parametrize("chave", ["logger", "metrics", "balloon", "entropy", "cpu-config"])
def test_conferir_recusa_qualquer_outra_chave(chave):
    conf = configuracao_da_maquina(LIMITES)
    conf[chave] = {}
    with pytest.raises(ValueError):
        conferir_sem_rede(conf)


@pytest.mark.parametrize("chave", ["boot-source", "drives", "machine-config"])
def test_conferir_recusa_configuracao_incompleta(chave):
    conf = configuracao_da_maquina(LIMITES)
    del conf[chave]
    with pytest.raises(ValueError):
        conferir_sem_rede(conf)


def test_conferir_recusa_disco_ligado_a_soquete():
    # `socket` liga o disco a um processo do hospedeiro (vhost-user): um canal para fora.
    conf = configuracao_da_maquina(LIMITES)
    conf["drives"][2]["socket"] = "/saida.sock"
    with pytest.raises(ValueError):
        conferir_sem_rede(conf)


@pytest.mark.parametrize("secao,chave", [
    ("boot-source", "initrd_path"),
    ("machine-config", "track_dirty_pages"),
])
def test_conferir_recusa_campo_fora_da_lista(secao, chave):
    conf = configuracao_da_maquina(LIMITES)
    conf[secao][chave] = "x"
    with pytest.raises(ValueError):
        conferir_sem_rede(conf)


@pytest.mark.parametrize("estragar", [
    lambda c: c.__setitem__("drives", {}),
    lambda c: c["drives"].append("disco"),
    lambda c: c.__setitem__("boot-source", []),
    lambda c: c.__setitem__("machine-config", None),
])
def test_conferir_recusa_tipos_errados(estragar):
    conf = copy.deepcopy(configuracao_da_maquina(LIMITES))
    estragar(conf)
    with pytest.raises(ValueError):
        conferir_sem_rede(conf)


def test_conferir_recusa_o_que_nao_e_dicionario():
    with pytest.raises(ValueError):
        conferir_sem_rede([("boot-source", {})])


# Comando do jailer


def test_comando_comeca_num_espaco_de_rede_vazio():
    cmd = comando_do_jailer(id_maquina="a" * 32, vaga=0, lim=LIMITES, versao=Path("/v"),
                            base_jaulas=Path("/j"), com_cgroup=True)
    assert cmd[:3] == ["unshare", "--net", "--"] and "--netns" not in cmd
    assert cmd[cmd.index("--uid") + 1] == "64001" and cmd[cmd.index("--gid") + 1] == "64001"
    assert cmd[cmd.index("--exec-file") + 1] == "/v/firecracker"
    assert cmd[-4:] == ["--", "--no-api", "--config-file", "/maquina.json"]


@pytest.mark.parametrize("com_cgroup", [True, False])
def test_comando_sem_rede_nos_dois_modos(com_cgroup):
    cmd = _comando(com_cgroup=com_cgroup)
    assert cmd[:4] == ["unshare", "--net", "--", "/v/jailer"]
    assert cmd.count("--") == 2 and "--netns" not in cmd
    assert not any("net" in x for x in cmd[3:])
    assert "--daemonize" not in cmd and "--new-pid-ns" not in cmd


def test_comando_jaula_e_identificador():
    cmd = _comando(id_maquina="0123456789abcdef" * 2)
    assert _valores(cmd, "--id") == ["0123456789abcdef" * 2]
    assert _valores(cmd, "--chroot-base-dir") == ["/j"]
    assert _valores(cmd, "--exec-file") == ["/v/firecracker"]


def test_comando_com_cgroup():
    cmd = _comando(com_cgroup=True)
    assert _valores(cmd, "--cgroup-version") == ["2"]
    assert _valores(cmd, "--parent-cgroup") == ["caixa"]
    assert _valores(cmd, "--cgroup") == [
        f"memory.max={memoria_do_processo_bytes(LIMITES)}",
        "memory.swap.max=0",
        "cpu.max=100000 100000",
        "pids.max=32",
    ]


def test_comando_com_cgroup_segue_os_limites():
    lim = Limites(memoria_mib=256, memoria_extra_mib=64, processadores=2, saida_max_bytes=1000)
    cmd = _comando(lim=lim)
    valores = _valores(cmd, "--cgroup")
    assert f"memory.max={320 * 2**20 + 4096 + 1000}" in valores
    assert "cpu.max=200000 100000" in valores


def test_comando_sem_cgroup():
    cmd = _comando(com_cgroup=False)
    assert not any(x.startswith("--cgroup") or x == "--parent-cgroup" for x in cmd)
    assert not any(x.startswith(("memory.", "cpu.", "pids.")) for x in cmd)
    assert cmd[-4:] == ["--", "--no-api", "--config-file", "/maquina.json"]


@pytest.mark.parametrize("com_cgroup", [True, False])
def test_limites_de_recurso(com_cgroup):
    cmd = _comando(com_cgroup=com_cgroup)
    assert _valores(cmd, "--resource-limit") == ["fsize=2147487744", "no-file=256"]
    assert 2147487744 == tamanho_do_disco_de_saida(LIMITES)


def test_limite_de_arquivo_segue_o_disco_de_saida():
    cmd = _comando(lim=Limites(saida_max_bytes=12345))
    assert "fsize=" + str(4096 + 12345) in _valores(cmd, "--resource-limit")


def test_comando_usa_o_uid_da_vaga():
    cmd = _comando(vaga=1)
    assert _valores(cmd, "--uid") == ["64002"] and _valores(cmd, "--gid") == ["64002"]


def test_comando_recusa_vaga_fora_do_limite():
    with pytest.raises(ValueError):
        _comando(vaga=LIMITES.simultaneos)


@pytest.mark.parametrize("id_ruim", [
    "", "a" * 31, "a" * 33, "A" * 32, "../" + "a" * 29, "a" * 30 + "/x", "g" * 32, "a" * 31 + "\n",
])
def test_comando_recusa_id_invalido(id_ruim):
    with pytest.raises(ValueError):
        _comando(id_maquina=id_ruim)


@pytest.mark.parametrize("campo", ["versao", "base_jaulas"])
def test_comando_recusa_caminho_relativo(campo):
    with pytest.raises(ValueError):
        _comando(**{campo: Path("relativo")})


def test_comando_aceita_caminho_absoluto_da_plataforma(tmp_path):
    # No Windows, `tmp_path` é `C:/...`: absoluto, mas sem `/` no começo.
    cmd = _comando(versao=tmp_path / "versao", base_jaulas=tmp_path / "jaulas")
    assert cmd[3] == (tmp_path / "versao" / "jailer").as_posix()
    assert _valores(cmd, "--exec-file") == [(tmp_path / "versao" / "firecracker").as_posix()]
    assert _valores(cmd, "--chroot-base-dir") == [(tmp_path / "jaulas").as_posix()]


@pytest.mark.skipif(sys.platform != "win32", reason="caminho com letra de unidade só no Windows")
def test_comando_no_windows_aceita_unidade_e_recusa_relativo_a_unidade():
    cmd = _comando(versao=Path("C:/caixa/v"), base_jaulas=Path("C:/caixa/j"))
    assert _valores(cmd, "--exec-file") == ["C:/caixa/v/firecracker"]
    with pytest.raises(ValueError):
        _comando(versao=Path("C:relativo"))


def test_comando_e_configuracao_nao_levam_o_ambiente(monkeypatch):
    codigo = "C0d1g0-de-teste-" + "x" * 32
    monkeypatch.setenv("CAIXA_CODIGO", codigo)
    monkeypatch.setenv("CAIXA_CODIGO_ARQUIVO", "/run/segredo/codigo-de-teste")
    for com_cgroup in (True, False):
        cmd = _comando(com_cgroup=com_cgroup)
        assert all(isinstance(x, str) for x in cmd)
        juntos = "\n".join(cmd)
        assert codigo not in juntos and "/run/segredo" not in juntos
        assert "CAIXA" not in juntos and "=" not in "".join(cmd[:4])
    texto = json.dumps(configuracao_da_maquina(LIMITES))
    assert codigo not in texto and "CAIXA" not in texto


def test_comando_e_lista_nova_a_cada_chamada():
    a = _comando()
    a.append("--netns")
    assert "--netns" not in _comando()


# Memória, identificador e vaga


def test_memoria_do_processo():
    assert memoria_do_processo_bytes(LIMITES) == 640 * 2**20 + 4096 + 2**31


def test_id_novo_a_cada_chamada():
    a, b = novo_id_de_maquina(), novo_id_de_maquina()
    assert a != b
    assert re.fullmatch(r"[0-9a-f]{32}", a) and re.fullmatch(r"[0-9a-f]{32}", b)


def test_id_novo_serve_no_comando():
    assert _valores(_comando(id_maquina=novo_id_de_maquina()), "--id")


def test_uid_por_vaga():
    assert UID_BASE == 64001
    assert uid_da_vaga(0, LIMITES) == 64001
    assert uid_da_vaga(1, LIMITES) == 64002
    with pytest.raises(ValueError):
        uid_da_vaga(2, Limites(simultaneos=2))


@pytest.mark.parametrize("vaga", [-1, 4])
def test_uid_recusa_vaga_fora_da_faixa(vaga):
    with pytest.raises(ValueError):
        uid_da_vaga(vaga, Limites(simultaneos=4))


@pytest.mark.parametrize("vaga", [True, 1.0, "1", None])
def test_uid_recusa_vaga_que_nao_e_inteiro(vaga):
    with pytest.raises(TypeError):
        uid_da_vaga(vaga, LIMITES)
