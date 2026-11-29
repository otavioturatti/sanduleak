"""Testes do manifesto da versão (Tarefa 10): carga, hashes, versões fixadas, cópia e
versão pública.

Tudo fictício: os "artefatos" são poucos bytes de texto gerados aqui, e o manifesto é
montado por `montar_versao`, que dá à pasta o nome `sha256(manifesto.json)[:16]`.
"""

import hashlib
import json
import os
import secrets
import socket
import stat
import sys
import threading
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from ia.caixa.hospedeiro import manifesto as modulo
from ia.caixa.hospedeiro.abridor import Abridor
from ia.caixa.hospedeiro.manifesto import (
    ARTEFATOS,
    FIXADAS,
    MODOS_DA_COPIA,
    NOMES_DOS_ARQUIVOS,
    Artefato,
    Manifesto,
    ManifestoInvalido,
    carregar_manifesto,
    conferir_arquivos,
    conferir_fixadas,
    copiar_versao,
    serializar_manifesto,
    versao_publica,
)
from ia.caixa.hospedeiro.servico import criar_servidor
from ia.caixa.limites import LIMITES
from ia.caixa.testes.executor_falso import ExecutorFalso
from ia.caixa.testes.marcas import requer_linux, requer_root

LINUX = sys.platform.startswith("linux")

# Um arquivo fictício por artefato, com o nome fixo de cada um na pasta da versão.
CONTEUDOS = {
    "firecracker": b"firecracker ficticio\n",
    "jailer": b"jailer ficticio\n",
    "vmlinux": b"nucleo ficticio\n",
    "raiz.ext4": b"raiz ficticia\n",
    "hospedeiro.tar": b"imagem ficticia do hospedeiro\n",
    "seccomp-caixa.json": b'{"defaultAction": "SCMP_ACT_ERRNO"}\n',
    "apparmor-caixa": b"profile caixa-jailer {}\n",
}

COPIADOS = ["firecracker", "jailer", "raiz.ext4", "vmlinux"]


def sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def dados_do_manifesto(conteudos=None) -> dict:
    """O dicionário de um manifesto que bate com `conteudos` (com hashes fictícios)."""
    conteudos = CONTEUDOS if conteudos is None else conteudos
    dados = {
        "versao_do_manifesto": 1,
        "criado_utc": "2026-11-23T21:00:00Z",
        "pacote_firecracker_sha256": "1f" * 32,
    }
    for nome in ARTEFATOS:
        arquivo = NOMES_DOS_ARQUIVOS[nome]
        dados[nome] = {"arquivo": arquivo, "sha256": sha(conteudos[arquivo])}
    dados["raiz"].update({"dentro_sha256": "d0" * 32, "init_sha256": "1e" * 32,
                          "poppler": "22.02.0", "python": "3.10.12"})
    dados["hospedeiro"]["imagem"] = "sha256:" + "4a" * 32
    return dados


def montar_versao(base, dados=None, conteudos=None, bruto=None) -> Path:
    """Grava uma versão fictícia em `base/<versao>/` e devolve a pasta."""
    conteudos = CONTEUDOS if conteudos is None else conteudos
    if bruto is None:
        bruto = serializar_manifesto(dados_do_manifesto(conteudos) if dados is None else dados)
    pasta = Path(base) / hashlib.sha256(bruto).hexdigest()[:16]
    pasta.mkdir(parents=True)
    (pasta / "manifesto.json").write_bytes(bruto)
    for nome, conteudo in conteudos.items():
        (pasta / nome).write_bytes(conteudo)
    return pasta


def fixadas_de(dados: dict) -> dict:
    """Valores "fixados" que batem com um manifesto fictício (para trocar `FIXADAS`)."""
    return {"pacote_firecracker": dados["pacote_firecracker_sha256"],
            "firecracker": dados["firecracker"]["sha256"],
            "nucleo": dados["nucleo"]["sha256"],
            "jailer": dados["jailer"]["sha256"]}


def _pasta_de_root(caminho):
    """Como `os.lstat`, mas a pasta aparece de root e sem escrita para grupo e outros."""
    info = os.lstat(caminho)
    return SimpleNamespace(st_uid=0, st_mode=info.st_mode & ~0o022)


@pytest.fixture
def donos(monkeypatch):
    """Troca `os.chown` por um espião (nenhum dono muda de verdade) e espia `os.chmod`.

    Em Linux o `chmod` de verdade também roda, para conferir os modos; no Windows não
    (lá um arquivo só de leitura não sai na limpeza). A pasta de trabalho aparece como
    de root e sem escrita para grupo e outros (aqui não há root, e no Windows o modo
    não diz nada); os testes da conferência dela trocam isso.
    """
    pedidos = {"chown": [], "chmod": []}
    chmod_real = os.chmod

    def chown(caminho, uid, gid, *args, **kwargs):
        pedidos["chown"].append((Path(caminho), uid, gid))

    def chmod(caminho, modo, *args, **kwargs):
        pedidos["chmod"].append((Path(caminho), modo))
        if LINUX:
            chmod_real(caminho, modo, *args, **kwargs)

    monkeypatch.setattr(os, "chown", chown, raising=False)
    monkeypatch.setattr(os, "chmod", chmod)
    monkeypatch.setattr(modulo, "_estado_da_pasta", _pasta_de_root)
    return pedidos


def _porta_livre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# Formato


def test_artefatos_da_versao():
    assert ARTEFATOS == ("firecracker", "jailer", "nucleo", "raiz", "hospedeiro",
                         "seccomp", "apparmor")
    assert NOMES_DOS_ARQUIVOS == {
        "firecracker": "firecracker", "jailer": "jailer", "nucleo": "vmlinux",
        "raiz": "raiz.ext4", "hospedeiro": "hospedeiro.tar",
        "seccomp": "seccomp-caixa.json", "apparmor": "apparmor-caixa"}
    assert MODOS_DA_COPIA == {"firecracker": 0o555, "jailer": 0o555,
                              "nucleo": 0o444, "raiz": 0o444}


def test_fixadas_tem_os_valores_do_plano():
    assert FIXADAS == {
        "pacote_firecracker": "1ac8eec866dd5eea14efecf6323e22b23eea24054545338a5b34bc5bca6623cd",
        "firecracker": "b33f46cd6d88834cf6a4f8d184f08f219809c636236bffd286d233a60602a2ba",
        "nucleo": "c7f899cbd24b856bca2a6db1736a48f90b4fe1f75cd3f53e775f36d8e8b00a40",
        # Medido na Tarefa 1 (V-20261123-03), extraído do pacote conferido.
        "jailer": "ddadbaa15b5c942271a83b7040ca7259c8ccf92a9e08d44cce0b86fa407ba460",
    }


def test_serializar_manifesto_forma():
    assert serializar_manifesto({"b": 1, "a": "çã"}) == '{\n "a": "çã",\n "b": 1\n}\n'.encode("utf-8")


# carregar_manifesto


def test_carregar_manifesto_valido(tmp_path):
    dados = dados_do_manifesto()
    pasta = montar_versao(tmp_path, dados=dados)
    bruto = (pasta / "manifesto.json").read_bytes()
    m = carregar_manifesto(pasta)
    assert isinstance(m, Manifesto)
    assert m.versao == pasta.name == sha(bruto)[:16]
    assert tuple(m.artefatos) == ARTEFATOS
    assert m.artefatos["nucleo"] == Artefato("vmlinux", sha(CONTEUDOS["vmlinux"]))
    assert m.artefatos["seccomp"] == Artefato("seccomp-caixa.json", sha(CONTEUDOS["seccomp-caixa.json"]))
    assert m.artefatos["apparmor"] == Artefato("apparmor-caixa", sha(CONTEUDOS["apparmor-caixa"]))
    assert m.bruto == dados


def test_pasta_com_nome_errado(tmp_path):
    pasta = montar_versao(tmp_path / "v")
    errada = pasta.with_name("0123456789abcdef")
    pasta.rename(errada)
    with pytest.raises(ManifestoInvalido, match="nome da pasta"):
        carregar_manifesto(errada)


def test_pasta_montada_como_versao_diz_como_montar(tmp_path):
    # O `-v DIR:/versao:ro` perde o nome da pasta: a recusa diz o caminho certo.
    pasta = montar_versao(tmp_path / "v")
    montada = tmp_path / "montada" / "versao"
    montada.parent.mkdir()
    pasta.rename(montada)
    with pytest.raises(ManifestoInvalido) as erro:
        carregar_manifesto(montada)
    assert f"/versoes/{pasta.name}" in str(erro.value)


def test_manifesto_mudado_depois_de_nomear_a_pasta(tmp_path):
    pasta = montar_versao(tmp_path)
    caminho = pasta / "manifesto.json"
    caminho.write_bytes(caminho.read_bytes().replace(b'"22.02.0"', b'"22.02.1"'))
    with pytest.raises(ManifestoInvalido, match="nome da pasta"):
        carregar_manifesto(pasta)


def test_sem_manifesto(tmp_path):
    pasta = montar_versao(tmp_path)
    (pasta / "manifesto.json").unlink()
    with pytest.raises(ManifestoInvalido, match="manifesto.json"):
        carregar_manifesto(pasta)


def test_manifesto_que_e_pasta(tmp_path):
    pasta = tmp_path / "0123456789abcdef"
    (pasta / "manifesto.json").mkdir(parents=True)
    with pytest.raises(ManifestoInvalido):
        carregar_manifesto(pasta)


def test_manifesto_grande_demais(tmp_path):
    pasta = montar_versao(tmp_path, bruto=b" " * (64 * 1024 + 1))
    with pytest.raises(ManifestoInvalido, match="grande"):
        carregar_manifesto(pasta)


MUTACOES = {
    "chave_a_mais": lambda d: d.__setitem__("extra", 1),
    "sem_seccomp": lambda d: d.pop("seccomp"),
    "sem_apparmor": lambda d: d.pop("apparmor"),
    "sem_criado": lambda d: d.pop("criado_utc"),
    "versao_2": lambda d: d.__setitem__("versao_do_manifesto", 2),
    "versao_booleana": lambda d: d.__setitem__("versao_do_manifesto", True),
    "versao_texto": lambda d: d.__setitem__("versao_do_manifesto", "1"),
    "versao_real": lambda d: d.__setitem__("versao_do_manifesto", 1.0),
    "criado_com_fuso": lambda d: d.__setitem__("criado_utc", "2026-11-23T21:00:00+00:00"),
    "criado_numero": lambda d: d.__setitem__("criado_utc", 20261123),
    "pacote_maiusculo": lambda d: d.__setitem__("pacote_firecracker_sha256", "1F" * 32),
    "pacote_curto": lambda d: d.__setitem__("pacote_firecracker_sha256", "1f" * 31),
    "arquivo_trocado": lambda d: d["nucleo"].__setitem__("arquivo", "raiz.ext4"),
    "arquivo_com_caminho": lambda d: d["nucleo"].__setitem__("arquivo", "../vmlinux"),
    "arquivo_absoluto": lambda d: d["jailer"].__setitem__("arquivo", "/usr/bin/jailer"),
    "sha_nao_hex": lambda d: d["jailer"].__setitem__("sha256", "zz" * 32),
    "sha_numero": lambda d: d["jailer"].__setitem__("sha256", 1),
    "campo_a_mais_no_artefato": lambda d: d["firecracker"].__setitem__("modo", "0555"),
    "extra_de_outro_artefato": lambda d: d["jailer"].__setitem__("imagem", "sha256:" + "4a" * 32),
    "raiz_sem_poppler": lambda d: d["raiz"].pop("poppler"),
    "poppler_com_espaco": lambda d: d["raiz"].__setitem__("poppler", "22 02"),
    "poppler_vazio": lambda d: d["raiz"].__setitem__("poppler", ""),
    "python_numero": lambda d: d["raiz"].__setitem__("python", 3.10),
    "dentro_nao_hex": lambda d: d["raiz"].__setitem__("dentro_sha256", "x" * 64),
    "init_ausente": lambda d: d["raiz"].pop("init_sha256"),
    "imagem_sem_prefixo": lambda d: d["hospedeiro"].__setitem__("imagem", "4a" * 32),
    "hospedeiro_sem_imagem": lambda d: d["hospedeiro"].pop("imagem"),
    "artefato_lista": lambda d: d.__setitem__("seccomp", ["seccomp-caixa.json"]),
    "artefato_nulo": lambda d: d.__setitem__("apparmor", None),
}


@pytest.mark.parametrize("nome", sorted(MUTACOES))
def test_manifesto_fora_do_combinado_e_recusado(tmp_path, nome):
    dados = dados_do_manifesto()
    MUTACOES[nome](dados)
    pasta = montar_versao(tmp_path, dados=dados)
    with pytest.raises(ManifestoInvalido):
        carregar_manifesto(pasta)


def _canonico() -> bytes:
    return serializar_manifesto(dados_do_manifesto())


BRUTOS_RECUSADOS = {
    "compacto": lambda: json.dumps(dados_do_manifesto()).encode("utf-8"),
    "chaves_fora_de_ordem": lambda: (json.dumps(dados_do_manifesto(), indent=1, ensure_ascii=False)
                                     + "\n").encode("utf-8"),
    "crlf": lambda: _canonico().replace(b"\n", b"\r\n"),
    "sem_quebra_no_fim": lambda: _canonico()[:-1],
    "duas_quebras_no_fim": lambda: _canonico() + b"\n",
    "bom": lambda: b"\xef\xbb\xbf" + _canonico(),
    "chave_repetida": lambda: _canonico().replace(
        b' "criado_utc": "2026-11-23T21:00:00Z",\n',
        b' "criado_utc": "2026-11-23T21:00:00Z",\n "criado_utc": "2026-11-23T21:00:00Z",\n'),
    "nan": lambda: _canonico().replace(b'"versao_do_manifesto": 1', b'"versao_do_manifesto": NaN'),
    "infinito": lambda: _canonico().replace(b'"versao_do_manifesto": 1', b'"versao_do_manifesto": 1e400'),
    "nao_utf8": lambda: _canonico().replace(b"22.02.0", b"22.02.\xff"),
    "lista": lambda: b"[]\n",
    "vazio": lambda: b"",
    "texto": lambda: b"versao 1\n",
}


@pytest.mark.parametrize("nome", sorted(BRUTOS_RECUSADOS))
def test_manifesto_fora_da_forma_combinada(tmp_path, nome):
    pasta = montar_versao(tmp_path, bruto=BRUTOS_RECUSADOS[nome]())
    with pytest.raises(ManifestoInvalido):
        carregar_manifesto(pasta)


def test_chave_repetida_e_dita(tmp_path):
    pasta = montar_versao(tmp_path, bruto=BRUTOS_RECUSADOS["chave_repetida"]())
    with pytest.raises(ManifestoInvalido, match="repetida"):
        carregar_manifesto(pasta)


# conferir_arquivos


def test_conferir_arquivos_aceita_a_versao_montada(tmp_path):
    pasta = montar_versao(tmp_path)
    conferir_arquivos(carregar_manifesto(pasta), pasta)


@pytest.mark.parametrize("nome", ARTEFATOS)
def test_conferir_arquivos_hash_errado(tmp_path, nome):
    pasta = montar_versao(tmp_path)
    m = carregar_manifesto(pasta)
    (pasta / NOMES_DOS_ARQUIVOS[nome]).write_bytes(b"trocado")
    with pytest.raises(ManifestoInvalido) as erro:
        conferir_arquivos(m, pasta)
    assert str(erro.value).startswith(f"hash de {nome} ")


def test_conferir_arquivos_so_os_nomes_pedidos(tmp_path):
    pasta = montar_versao(tmp_path)
    m = carregar_manifesto(pasta)
    (pasta / "hospedeiro.tar").write_bytes(b"trocado")
    conferir_arquivos(m, pasta, ("firecracker", "jailer", "nucleo", "raiz"))
    with pytest.raises(ManifestoInvalido, match="hospedeiro"):
        conferir_arquivos(m, pasta)


def test_conferir_arquivo_ausente(tmp_path):
    pasta = montar_versao(tmp_path)
    m = carregar_manifesto(pasta)
    (pasta / "apparmor-caixa").unlink()
    with pytest.raises(ManifestoInvalido, match="apparmor"):
        conferir_arquivos(m, pasta)


def test_conferir_arquivo_que_e_pasta(tmp_path):
    pasta = montar_versao(tmp_path)
    m = carregar_manifesto(pasta)
    (pasta / "seccomp-caixa.json").unlink()
    (pasta / "seccomp-caixa.json").mkdir()
    with pytest.raises(ManifestoInvalido, match="seccomp"):
        conferir_arquivos(m, pasta)


def test_conferir_nome_fora_do_manifesto(tmp_path):
    pasta = montar_versao(tmp_path)
    with pytest.raises(ManifestoInvalido, match="outro"):
        conferir_arquivos(carregar_manifesto(pasta), pasta, ("outro",))


@requer_linux
def test_conferir_recusa_ligacao_simbolica(tmp_path):
    pasta = montar_versao(tmp_path / "v")
    m = carregar_manifesto(pasta)
    fora = tmp_path / "fora"
    fora.write_bytes(CONTEUDOS["vmlinux"])   # mesmo conteúdo: só a ligação é recusada
    (pasta / "vmlinux").unlink()
    (pasta / "vmlinux").symlink_to(fora)
    with pytest.raises(ManifestoInvalido, match="nucleo"):
        conferir_arquivos(m, pasta)


@requer_linux
def test_conferir_recusa_fifo_sem_travar(tmp_path):
    pasta = montar_versao(tmp_path)
    m = carregar_manifesto(pasta)
    (pasta / "apparmor-caixa").unlink()
    os.mkfifo(pasta / "apparmor-caixa")
    resultado = []

    def conferir():
        try:
            conferir_arquivos(m, pasta)
        except ManifestoInvalido as erro:
            resultado.append(str(erro))

    linha = threading.Thread(target=conferir, daemon=True)
    linha.start()
    linha.join(5)
    assert not linha.is_alive(), "a conferência travou abrindo um FIFO"
    assert resultado and "apparmor" in resultado[0]


@requer_linux
@requer_root
def test_conferir_recusa_dispositivo_sem_travar(tmp_path):
    # Um dispositivo como o /dev/zero no lugar de um artefato nunca acabaria de ser lido.
    pasta = montar_versao(tmp_path)
    m = carregar_manifesto(pasta)
    (pasta / "vmlinux").unlink()
    os.mknod(pasta / "vmlinux", 0o444 | stat.S_IFCHR, os.makedev(1, 5))
    resultado = []

    def conferir():
        try:
            conferir_arquivos(m, pasta)
        except ManifestoInvalido as erro:
            resultado.append(str(erro))

    linha = threading.Thread(target=conferir, daemon=True)
    linha.start()
    linha.join(5)
    assert not linha.is_alive(), "a conferência travou lendo um dispositivo"
    assert resultado and "nucleo" in resultado[0]


# conferir_fixadas


def _manifesto_fixado(tmp_path, troca=None) -> Manifesto:
    dados = dados_do_manifesto()
    dados["pacote_firecracker_sha256"] = FIXADAS["pacote_firecracker"]
    dados["firecracker"]["sha256"] = FIXADAS["firecracker"]
    dados["nucleo"]["sha256"] = FIXADAS["nucleo"]
    dados["jailer"]["sha256"] = FIXADAS["jailer"]
    if troca == "pacote_firecracker":
        dados["pacote_firecracker_sha256"] = "ab" * 32
    elif troca is not None:
        dados[troca]["sha256"] = "ab" * 32
    return carregar_manifesto(montar_versao(tmp_path, dados=dados))


def test_conferir_fixadas_aceita(tmp_path):
    conferir_fixadas(_manifesto_fixado(tmp_path))


@pytest.mark.parametrize("nome", ["pacote_firecracker", "firecracker", "nucleo", "jailer"])
def test_conferir_fixadas_recusa(tmp_path, nome):
    with pytest.raises(ManifestoInvalido, match=nome):
        conferir_fixadas(_manifesto_fixado(tmp_path, troca=nome))


@pytest.mark.parametrize("mudar", [
    pytest.param(lambda f: f.pop("jailer"), id="tres_chaves_sem_jailer"),
    pytest.param(lambda f: f.pop("nucleo"), id="tres_chaves_sem_nucleo"),
    pytest.param(lambda f: f.update(outra="ab" * 32), id="chave_a_mais"),
])
def test_conferir_fixadas_recusa_dicionario_fora_das_chaves(tmp_path, mudar):
    # Exatamente as chaves de FIXADAS: com uma a menos (inclusive sem o jailer) ou a mais,
    # o dicionário é recusado, mesmo que os valores que ele traz batam.
    fixadas = dict(FIXADAS)
    mudar(fixadas)
    with pytest.raises(ManifestoInvalido, match="fixadas"):
        conferir_fixadas(_manifesto_fixado(tmp_path), fixadas)


def test_conferir_fixadas_le_o_valor_do_modulo_na_hora(tmp_path, monkeypatch):
    dados = dados_do_manifesto()
    m = carregar_manifesto(montar_versao(tmp_path, dados=dados))
    with pytest.raises(ManifestoInvalido):
        conferir_fixadas(m)
    monkeypatch.setattr(modulo, "FIXADAS", fixadas_de(dados))
    conferir_fixadas(m)


# copiar_versao


def test_copiar_versao(tmp_path, donos):
    origem = montar_versao(tmp_path / "versoes")
    m = carregar_manifesto(origem)
    destino = tmp_path / "trabalho" / "versao"
    copiar_versao(m, origem, destino)
    assert sorted(os.listdir(destino)) == COPIADOS
    for nome in COPIADOS:
        assert (destino / nome).read_bytes() == CONTEUDOS[nome]
    assert {p.name: modo for p, modo in donos["chmod"]} == {
        "versao": 0o755, "firecracker": 0o555, "jailer": 0o555, "vmlinux": 0o444,
        "raiz.ext4": 0o444}
    assert sorted((p.name, uid, gid) for p, uid, gid in donos["chown"]) == sorted(
        (nome, 0, 0) for nome in ["versao"] + COPIADOS)
    if LINUX:
        assert stat.S_IMODE(os.stat(destino).st_mode) == 0o755
        for nome, modo in (("firecracker", 0o555), ("jailer", 0o555), ("vmlinux", 0o444),
                           ("raiz.ext4", 0o444)):
            assert stat.S_IMODE(os.stat(destino / nome).st_mode) == modo


def test_copiar_versao_confere_o_hash_depois_de_copiar(tmp_path, donos):
    origem = montar_versao(tmp_path / "versoes")
    m = carregar_manifesto(origem)
    (origem / "vmlinux").write_bytes(b"trocado depois da conferencia")
    destino = tmp_path / "trabalho" / "versao"
    with pytest.raises(ManifestoInvalido, match="nucleo"):
        copiar_versao(m, origem, destino)
    assert not destino.exists()


def test_copiar_versao_confere_o_que_ficou_no_disco(tmp_path, donos, monkeypatch):
    origem = montar_versao(tmp_path / "versoes")
    m = carregar_manifesto(origem)
    real = modulo._escrever_tudo

    def escrever_estragado(fd, dados):
        real(fd, bytes(dados).replace(b"raiz", b"RAIZ"))

    monkeypatch.setattr(modulo, "_escrever_tudo", escrever_estragado)
    destino = tmp_path / "trabalho" / "versao"
    with pytest.raises(ManifestoInvalido, match="raiz"):
        copiar_versao(m, origem, destino)
    assert not destino.exists()


def test_copiar_versao_sem_arquivo_na_origem(tmp_path, donos):
    origem = montar_versao(tmp_path / "versoes")
    m = carregar_manifesto(origem)
    (origem / "jailer").unlink()
    destino = tmp_path / "trabalho" / "versao"
    with pytest.raises(OSError):
        copiar_versao(m, origem, destino)
    assert not destino.exists()


def test_copiar_versao_troca_a_copia_anterior(tmp_path, donos):
    origem = montar_versao(tmp_path / "versoes")
    destino = tmp_path / "trabalho" / "versao"
    copiar_versao(carregar_manifesto(origem), origem, destino)
    outros = dict(CONTEUDOS, vmlinux=b"outro nucleo ficticio\n")
    origem2 = montar_versao(tmp_path / "versoes2", conteudos=outros)
    copiar_versao(carregar_manifesto(origem2), origem2, destino)
    assert sorted(os.listdir(destino)) == COPIADOS
    assert (destino / "vmlinux").read_bytes() == b"outro nucleo ficticio\n"


def test_copiar_versao_nao_apaga_o_que_nao_e_dela(tmp_path, donos):
    origem = montar_versao(tmp_path / "versoes")
    destino = tmp_path / "trabalho" / "versao"
    destino.mkdir(parents=True)
    (destino / "outro.txt").write_text("de outra pessoa", encoding="utf-8")
    with pytest.raises(OSError):
        copiar_versao(carregar_manifesto(origem), origem, destino)
    assert (destino / "outro.txt").read_text(encoding="utf-8") == "de outra pessoa"


def test_copiar_versao_recusa_destino_que_e_arquivo(tmp_path, donos):
    origem = montar_versao(tmp_path / "versoes")
    destino = tmp_path / "versao"
    destino.write_text("arquivo", encoding="utf-8")
    with pytest.raises(OSError):
        copiar_versao(carregar_manifesto(origem), origem, destino)
    assert destino.read_text(encoding="utf-8") == "arquivo"


PASTAS_INSEGURAS = {
    "de_outro_dono": (1000, stat.S_IFDIR | 0o700),
    "gravavel_pelo_grupo": (0, stat.S_IFDIR | 0o770),
    "gravavel_por_outros": (0, stat.S_IFDIR | 0o757),
    "como_o_tmp": (0, stat.S_IFDIR | 0o1777),
    "ligacao_simbolica": (0, stat.S_IFLNK | 0o777),
    "arquivo": (0, stat.S_IFREG | 0o600),
}


@pytest.mark.parametrize("nome", sorted(PASTAS_INSEGURAS))
def test_copiar_versao_recusa_pasta_de_trabalho_insegura(tmp_path, donos, monkeypatch, nome):
    uid, modo = PASTAS_INSEGURAS[nome]
    origem = montar_versao(tmp_path / "versoes")
    trabalho = tmp_path / "trabalho"
    destino = trabalho / "versao"
    copiar_versao(carregar_manifesto(origem), origem, destino)   # uma cópia anterior, que fica
    vistos = []

    def estado(caminho):
        vistos.append(Path(caminho))
        return SimpleNamespace(st_uid=uid, st_mode=modo)

    monkeypatch.setattr(modulo, "_estado_da_pasta", estado)
    with pytest.raises(PermissionError, match="pasta de trabalho"):
        copiar_versao(carregar_manifesto(origem), origem, destino)
    assert vistos == [trabalho]
    assert sorted(os.listdir(destino)) == COPIADOS


@pytest.mark.parametrize("modo", [0o700, 0o755, 0o500, 0o711])
def test_copiar_versao_aceita_pasta_de_trabalho_de_root(tmp_path, donos, monkeypatch, modo):
    monkeypatch.setattr(modulo, "_estado_da_pasta",
                        lambda caminho: SimpleNamespace(st_uid=0, st_mode=stat.S_IFDIR | modo))
    origem = montar_versao(tmp_path / "versoes")
    copiar_versao(carregar_manifesto(origem), origem, tmp_path / "trabalho" / "versao")


@requer_linux
@requer_root
def test_copiar_versao_pasta_de_trabalho_de_verdade(tmp_path):
    origem = montar_versao(tmp_path / "versoes")
    m = carregar_manifesto(origem)
    trabalho = tmp_path / "trabalho"
    copiar_versao(m, origem, trabalho / "versao")
    assert stat.S_IMODE(os.stat(trabalho).st_mode) == 0o700   # criada só para root
    assert os.stat(trabalho).st_uid == 0
    os.chmod(trabalho, 0o777)
    with pytest.raises(PermissionError, match="pasta de trabalho"):
        copiar_versao(m, origem, trabalho / "versao")


@requer_linux
def test_copiar_versao_recusa_destino_que_e_ligacao(tmp_path, donos):
    origem = montar_versao(tmp_path / "versoes")
    alvo = tmp_path / "alvo"
    alvo.mkdir()
    (alvo / "vmlinux").write_bytes(b"de fora")
    destino = tmp_path / "versao"
    destino.symlink_to(alvo, target_is_directory=True)
    with pytest.raises(OSError):
        copiar_versao(carregar_manifesto(origem), origem, destino)
    assert (alvo / "vmlinux").read_bytes() == b"de fora"


# versao_publica


def test_versao_publica(tmp_path):
    m = carregar_manifesto(montar_versao(tmp_path))
    v = versao_publica(m, LIMITES)
    assert set(v) == {"versao", "artefatos", "raiz", "limites", "formato", "envelope",
                      "isolamento"}
    assert v["isolamento"] == "microvm"
    assert v["versao"] == m.versao
    assert v["formato"] == "SDLKPX01"
    assert v["envelope"] == 1
    assert v["limites"] == asdict(LIMITES)
    assert v["raiz"] == {"poppler": "22.02.0", "python": "3.10.12"}
    assert v["artefatos"] == {
        nome: {"arquivo": NOMES_DOS_ARQUIVOS[nome], "sha256": m.artefatos[nome].sha256}
        for nome in ARTEFATOS}
    json.dumps(v, allow_nan=False)
    assert versao_publica(m, replace(LIMITES, dpi=150))["limites"]["dpi"] == 150


def test_versao_publica_aceita_pelo_servico(tmp_path):
    m = carregar_manifesto(montar_versao(tmp_path / "v"))
    abridor = Abridor(ExecutorFalso(["pronto:1"], tmp_path / "maquinas"))
    codigo = secrets.token_urlsafe(48).encode("ascii")
    servidor = criar_servidor(abridor, codigo, versao_publica(m, abridor.limites),
                              ("127.0.0.1", _porta_livre()))
    servidor.server_close()
