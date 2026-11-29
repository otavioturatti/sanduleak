"""Testes do gerador do manifesto (Tarefa 12): `gerar`, o programa e os valores fixados
em `ia/caixa/montagem/versoes_fixadas.json`.

Tudo fictício: os artefatos são os poucos bytes de texto de `test_manifesto.CONTEUDOS`, e
o `raiz.conteudo.txt` é escrito aqui.
"""

import calendar
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from ia.caixa.hospedeiro import manifesto as modulo_manifesto
from ia.caixa.hospedeiro import publicar
from ia.caixa.hospedeiro.manifesto import (
    ARTEFATOS,
    FIXADAS,
    NOMES_DOS_ARQUIVOS,
    carregar_manifesto,
    conferir_arquivos,
    conferir_fixadas,
    serializar_manifesto,
)
from ia.caixa.montagem import gerar_manifesto
from ia.caixa.montagem.gerar_manifesto import gerar, principal
from ia.caixa.testes.marcas import requer_linux
from ia.caixa.testes.test_manifesto import CONTEUDOS, sha

RAIZ_DO_REPOSITORIO = Path(__file__).resolve().parents[3]
VERSOES_FIXADAS = RAIZ_DO_REPOSITORIO / "ia" / "caixa" / "montagem" / "versoes_fixadas.json"
# Onde o SHA-256 do jailer foi medido pela primeira vez (Tarefa 1, na nuvem, extraído do
# pacote com o SHA-256 conferido). O registro fica fora do ia.tgz: na nuvem o teste que
# o lê é pulado, e o valor continua preso pelo teste das fixadas.
REGISTRO_DA_MEDIDA = (RAIZ_DO_REPOSITORIO / "poc" / "testes" / "caixa" / "V-20261123-03"
                      / "V-20261123-03-caixa-porta-conteiner.log")

# Os valores das Global Constraints do plano da caixa.
PLANO = {
    "pacote_firecracker": "1ac8eec866dd5eea14efecf6323e22b23eea24054545338a5b34bc5bca6623cd",
    "firecracker": "b33f46cd6d88834cf6a4f8d184f08f219809c636236bffd286d233a60602a2ba",
    "nucleo": "c7f899cbd24b856bca2a6db1736a48f90b4fe1f75cd3f53e775f36d8e8b00a40",
}
JAILER_MEDIDO = "ddadbaa15b5c942271a83b7040ca7259c8ccf92a9e08d44cce0b86fa407ba460"

DENTRO = b"# programa de dentro ficticio\n"
INIT = b"#!/bin/dash\n# init ficticio\n"
IMAGEM = "sha256:" + "4a" * 32
CRIADO = "2026-11-23T22:00:00Z"
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def _conteudo_da_raiz(dentro=DENTRO, init=INIT) -> bytes:
    """Um `raiz.conteudo.txt` fictício, no formato do `sha256sum` (caminhos com `./`)."""
    linhas = [
        f"{sha(dentro)}  ./caixa/dentro.py",
        f"{sha(init)}  ./sbin/init",
        f"{sha(b'dash ficticio')}  ./usr/bin/dash",
        f"{sha(b'python ficticio')}  ./usr/bin/python3.10",
    ]
    return ("\n".join(linhas) + "\n").encode("ascii")


def montar_pasta(base: Path, conteudos=None, conteudo_da_raiz=None) -> Path:
    """A pasta de uma versão em montagem: os sete artefatos e o `raiz.conteudo.txt`."""
    conteudos = CONTEUDOS if conteudos is None else conteudos
    pasta = Path(base) / "nova"
    pasta.mkdir(parents=True)
    for nome, conteudo in conteudos.items():
        (pasta / nome).write_bytes(conteudo)
    (pasta / "raiz.conteudo.txt").write_bytes(
        _conteudo_da_raiz() if conteudo_da_raiz is None else conteudo_da_raiz)
    return pasta


def fixadas_da(conteudos=None) -> dict:
    """Fixadas que batem com os artefatos fictícios (as quatro chaves do JSON)."""
    conteudos = CONTEUDOS if conteudos is None else conteudos
    return {
        "pacote_firecracker": "1f" * 32,
        "firecracker": sha(conteudos["firecracker"]),
        "jailer": sha(conteudos["jailer"]),
        "nucleo": sha(conteudos["vmlinux"]),
    }


def extras(**mudancas) -> dict:
    valores = {
        "imagem": IMAGEM,
        "poppler": "22.02.0",
        "python": "3.10.12",
        "dentro_sha256": sha(DENTRO),
        "init_sha256": sha(INIT),
        "criado_utc": CRIADO,
    }
    valores.update(mudancas)
    return {chave: valor for chave, valor in valores.items() if valor is not None}


# Os valores fixados do repositório


def test_fixadas_tem_os_valores():
    bruto = VERSOES_FIXADAS.read_bytes()
    fixadas = json.loads(bruto.decode("utf-8"))
    # As três das Global Constraints, iguais às da partida, e o jailer da primeira medida.
    assert set(fixadas) == {"pacote_firecracker", "firecracker", "nucleo", "jailer"}
    assert {nome: fixadas[nome] for nome in PLANO} == PLANO
    assert fixadas["jailer"] == JAILER_MEDIDO
    # Igual, chave por chave, ao que a partida e o publicar conferem.
    assert fixadas == FIXADAS
    # Forma: chaves em ordem, um espaço de recuo, LF e quebra de linha no fim.
    assert bruto == (json.dumps(fixadas, sort_keys=True, indent=1) + "\n").encode("ascii")


def test_jailer_fixado_e_o_do_registro_da_medida():
    if not REGISTRO_DA_MEDIDA.exists():
        pytest.skip("o registro da medida (poc/testes/caixa/V-20261123-03) não vem no ia.tgz")
    texto = REGISTRO_DA_MEDIDA.read_text(encoding="utf-8")
    medidas = re.findall(r"^sha256 jailer-v1\.18\.0-x86_64 ([0-9a-f]{64}) \(do pacote conferido\)$",
                         texto, flags=re.M)
    assert medidas == [JAILER_MEDIDO]
    # E o pacote de onde ele saiu é o fixado.
    assert f"sha256 firecracker-v1.18.0-x86_64.tgz {PLANO['pacote_firecracker']}" in texto


# gerar


def test_gerar_manifesto_versao_e_hash(tmp_path):
    pasta = montar_pasta(tmp_path)
    fixadas = fixadas_da()
    versao = gerar(pasta, fixadas, extras())
    bruto = (pasta / "manifesto.json").read_bytes()
    assert versao == hashlib.sha256(bruto).hexdigest()[:16]
    destino = tmp_path / "versoes" / versao
    destino.parent.mkdir()
    pasta.rename(destino)
    m = carregar_manifesto(destino)
    conferir_arquivos(m, destino)
    conferir_fixadas(m, fixadas)
    assert m.versao == versao
    esperado = {
        "versao_do_manifesto": 1,
        "criado_utc": CRIADO,
        "pacote_firecracker_sha256": "1f" * 32,
    }
    for nome in ARTEFATOS:
        arquivo = NOMES_DOS_ARQUIVOS[nome]
        esperado[nome] = {"arquivo": arquivo, "sha256": sha(CONTEUDOS[arquivo])}
    esperado["raiz"].update({"dentro_sha256": sha(DENTRO), "init_sha256": sha(INIT),
                             "poppler": "22.02.0", "python": "3.10.12"})
    esperado["hospedeiro"]["imagem"] = IMAGEM
    assert m.bruto == esperado
    assert bruto == serializar_manifesto(esperado)


def test_gerar_aceito_pela_conferencia_do_publicar(tmp_path, monkeypatch, capsys):
    # O mesmo código que o publicar.sh e a partida usam aceita o que o gerador grava.
    pasta = montar_pasta(tmp_path)
    fixadas = fixadas_da()
    versao = gerar(pasta, fixadas, extras())
    destino = tmp_path / "versoes" / versao
    destino.parent.mkdir()
    pasta.rename(destino)
    monkeypatch.setattr(modulo_manifesto, "FIXADAS",
                        {nome: fixadas[nome] for nome in FIXADAS})
    assert publicar.principal(["conferir", str(destino)]) == 0
    assert capsys.readouterr().out == f"VERSAO {versao} IMAGEM {IMAGEM}\n"


def test_gerar_recusa_firecracker_diferente(tmp_path):
    pasta = montar_pasta(tmp_path)
    fixadas = fixadas_da()
    fixadas["firecracker"] = "0b" * 32
    with pytest.raises(ValueError, match="firecracker"):
        gerar(pasta, fixadas, extras())
    assert not (pasta / "manifesto.json").exists()


def test_gerar_recusa_nucleo_diferente(tmp_path):
    pasta = montar_pasta(tmp_path)
    fixadas = fixadas_da()
    fixadas["nucleo"] = "0c" * 32
    with pytest.raises(ValueError, match="nucleo"):
        gerar(pasta, fixadas, extras())
    assert not (pasta / "manifesto.json").exists()


def test_gerar_recusa_jailer_diferente(tmp_path):
    pasta = montar_pasta(tmp_path)
    fixadas = fixadas_da()
    fixadas["jailer"] = "0d" * 32
    with pytest.raises(ValueError, match="jailer"):
        gerar(pasta, fixadas, extras())
    assert not (pasta / "manifesto.json").exists()


def test_gerar_recusa_artefato_trocado_depois_de_fixado(tmp_path):
    # O vmlinux da pasta não é o fixado, mesmo com o nome certo.
    pasta = montar_pasta(tmp_path)
    fixadas = fixadas_da()
    (pasta / "vmlinux").write_bytes(b"outro nucleo\n")
    with pytest.raises(ValueError, match="nucleo"):
        gerar(pasta, fixadas, extras())


def test_manifesto_deterministico(tmp_path):
    primeira = montar_pasta(tmp_path / "a")
    segunda = montar_pasta(tmp_path / "b")
    v1 = gerar(primeira, fixadas_da(), extras())
    v2 = gerar(segunda, fixadas_da(), extras())
    assert v1 == v2
    assert (primeira / "manifesto.json").read_bytes() == (segunda / "manifesto.json").read_bytes()
    # E de novo na mesma pasta: mesmos bytes, nada sobrando.
    assert gerar(primeira, fixadas_da(), extras()) == v1
    assert sorted(os.listdir(primeira)) == sorted([*CONTEUDOS, "raiz.conteudo.txt", "manifesto.json"])


def test_gerar_sem_criado_utc_usa_a_hora_em_utc(tmp_path):
    pasta = montar_pasta(tmp_path)
    antes = time.time()
    gerar(pasta, fixadas_da(), extras(criado_utc=None))
    depois = time.time()
    criado = json.loads((pasta / "manifesto.json").read_bytes())["criado_utc"]
    assert _UTC.fullmatch(criado)
    segundos = calendar.timegm(time.strptime(criado, "%Y-%m-%dT%H:%M:%SZ"))
    assert int(antes) - 1 <= segundos <= int(depois) + 1


def test_gerar_troca_manifesto_anterior(tmp_path):
    pasta = montar_pasta(tmp_path)
    (pasta / "manifesto.json").write_bytes(b"velho\n")
    versao = gerar(pasta, fixadas_da(), extras())
    assert hashlib.sha256((pasta / "manifesto.json").read_bytes()).hexdigest()[:16] == versao
    assert not any(nome.startswith("manifesto.json.") for nome in os.listdir(pasta))


@pytest.mark.parametrize("arquivo", sorted(CONTEUDOS))
def test_gerar_recusa_artefato_ausente(tmp_path, arquivo):
    pasta = montar_pasta(tmp_path)
    (pasta / arquivo).unlink()
    with pytest.raises(ValueError, match=re.escape(arquivo)):
        gerar(pasta, fixadas_da(), extras())
    assert not (pasta / "manifesto.json").exists()


def test_gerar_recusa_artefato_que_e_pasta(tmp_path):
    pasta = montar_pasta(tmp_path)
    (pasta / "seccomp-caixa.json").unlink()
    (pasta / "seccomp-caixa.json").mkdir()
    with pytest.raises(ValueError, match="seccomp"):
        gerar(pasta, fixadas_da(), extras())


@requer_linux
def test_gerar_recusa_artefato_que_e_ligacao(tmp_path):
    pasta = montar_pasta(tmp_path)
    fora = tmp_path / "fora.json"
    fora.write_bytes(CONTEUDOS["seccomp-caixa.json"])
    (pasta / "seccomp-caixa.json").unlink()
    (pasta / "seccomp-caixa.json").symlink_to(fora)
    with pytest.raises(ValueError, match="seccomp"):
        gerar(pasta, fixadas_da(), extras())


@pytest.mark.parametrize("mudar", [
    pytest.param(lambda f: f.pop("jailer"), id="sem_jailer"),
    pytest.param(lambda f: f.pop("pacote_firecracker"), id="sem_pacote"),
    pytest.param(lambda f: f.update(outro="ab" * 32), id="chave_a_mais"),
    pytest.param(lambda f: f.update(pacote_firecracker="AB" * 32), id="maiusculo"),
    pytest.param(lambda f: f.update(pacote_firecracker="ab" * 31), id="curto"),
    pytest.param(lambda f: f.update(pacote_firecracker=None), id="nulo"),
    pytest.param(lambda f: f.update(jailer=1), id="numero"),
])
def test_gerar_recusa_fixadas_fora_da_forma(tmp_path, mudar):
    pasta = montar_pasta(tmp_path)
    fixadas = fixadas_da()
    mudar(fixadas)
    with pytest.raises(ValueError, match="fixadas"):
        gerar(pasta, fixadas, extras())
    assert not (pasta / "manifesto.json").exists()


def test_gerar_recusa_fixadas_que_nao_e_dicionario(tmp_path):
    pasta = montar_pasta(tmp_path)
    with pytest.raises(ValueError, match="fixadas"):
        gerar(pasta, [("firecracker", "ab" * 32)], extras())


@pytest.mark.parametrize("mudancas, trecho", [
    pytest.param({"imagem": None}, "extras", id="sem_imagem"),
    pytest.param({"poppler": None}, "extras", id="sem_poppler"),
    pytest.param({"dentro_sha256": None}, "extras", id="sem_dentro"),
    pytest.param({"outro": "x"}, "extras", id="chave_a_mais"),
    pytest.param({"imagem": "4a" * 32}, "imagem", id="imagem_sem_prefixo"),
    pytest.param({"imagem": "sha256:" + "4A" * 32}, "imagem", id="imagem_maiuscula"),
    pytest.param({"poppler": "22.02 .0"}, "poppler", id="poppler_com_espaco"),
    pytest.param({"poppler": ""}, "poppler", id="poppler_vazio"),
    pytest.param({"python": "3.10.12\n"}, "python", id="python_com_linha"),
    pytest.param({"python": 3.10}, "python", id="python_numero"),
    pytest.param({"dentro_sha256": 12}, "dentro_sha256", id="dentro_numero"),
    pytest.param({"criado_utc": "2026-11-23 22:00:00"}, "criado_utc", id="data_fora_do_formato"),
    pytest.param({"criado_utc": "2026-11-23T22:00:00+00:00"}, "criado_utc", id="data_com_fuso"),
])
def test_gerar_recusa_extras_fora_da_forma(tmp_path, mudancas, trecho):
    pasta = montar_pasta(tmp_path)
    with pytest.raises(ValueError, match=trecho):
        gerar(pasta, fixadas_da(), extras(**mudancas))
    assert not (pasta / "manifesto.json").exists()


def test_gerar_recusa_hash_de_dentro_que_nao_e_o_da_raiz(tmp_path):
    # O manifesto não pode dizer que a raiz leva um dentro.py que ela não leva.
    pasta = montar_pasta(tmp_path)
    with pytest.raises(ValueError, match="dentro.py"):
        gerar(pasta, fixadas_da(), extras(dentro_sha256=sha(b"outro programa\n")))
    with pytest.raises(ValueError, match="sbin/init"):
        gerar(pasta, fixadas_da(), extras(init_sha256=sha(b"outro init\n")))
    assert not (pasta / "manifesto.json").exists()


@pytest.mark.parametrize("conteudo", [
    pytest.param(b"", id="vazio"),
    pytest.param(f"{sha(INIT)}  ./sbin/init\n".encode("ascii"), id="sem_dentro"),
    pytest.param(f"{sha(DENTRO)}  ./caixa/dentro.py\n".encode("ascii"), id="sem_init"),
    pytest.param(_conteudo_da_raiz() + f"{sha(b'y')}  ./caixa/dentro.py\n".encode("ascii"),
                 id="dentro_duas_vezes"),
    # Repetida com o mesmo hash: só a conferência de repetição recusa.
    pytest.param(_conteudo_da_raiz() + f"{sha(b'dash ficticio')}  ./usr/bin/dash\n".encode("ascii"),
                 id="linha_repetida_igual"),
    pytest.param(_conteudo_da_raiz().replace(b"  ./", b" ./"), id="formato_errado"),
    pytest.param(_conteudo_da_raiz() + b"isto nao e uma linha do sha256sum\n", id="linha_a_mais"),
    pytest.param(_conteudo_da_raiz() + f"{sha(b'z')}  /usr/bin/fora\n".encode("ascii"),
                 id="caminho_sem_ponto"),
])
def test_gerar_recusa_conteudo_da_raiz_estranho(tmp_path, conteudo):
    pasta = montar_pasta(tmp_path, conteudo_da_raiz=conteudo)
    with pytest.raises(ValueError, match="raiz.conteudo.txt"):
        gerar(pasta, fixadas_da(), extras())


def test_gerar_recusa_sem_conteudo_da_raiz(tmp_path):
    pasta = montar_pasta(tmp_path)
    (pasta / "raiz.conteudo.txt").unlink()
    with pytest.raises(ValueError, match="raiz.conteudo.txt"):
        gerar(pasta, fixadas_da(), extras())


def test_gerar_nao_muda_os_dicionarios_recebidos(tmp_path):
    pasta = montar_pasta(tmp_path)
    fixadas = fixadas_da()
    valores = extras()
    copia_f, copia_e = dict(fixadas), dict(valores)
    gerar(pasta, fixadas, valores)
    assert fixadas == copia_f and valores == copia_e


# O programa


def _gravar_fixadas(tmp_path, fixadas=None, bruto=None) -> Path:
    arquivo = tmp_path / "fixadas.json"
    if bruto is None:
        bruto = (json.dumps(fixadas_da() if fixadas is None else fixadas, sort_keys=True, indent=1)
                 + "\n").encode("ascii")
    arquivo.write_bytes(bruto)
    return arquivo


def _argv(pasta, fixadas, **mudancas):
    valores = {"--pasta": str(pasta), "--fixadas": str(fixadas), "--imagem": IMAGEM,
               "--poppler": "22.02.0", "--python": "3.10.12", "--dentro-sha": sha(DENTRO),
               "--init-sha": sha(INIT)}
    valores.update(mudancas)
    argv = []
    for opcao, valor in valores.items():
        if valor is not None:
            argv += [opcao, valor]
    return argv


@pytest.fixture
def partida_ficticia(monkeypatch):
    """`manifesto.FIXADAS` (o que a partida confere) trocado pelas fixadas fictícias, para o
    programa aceitar o arquivo de fixadas dos testes; devolve uma função que troca de novo."""
    def trocar(fixadas):
        monkeypatch.setattr(modulo_manifesto, "FIXADAS", dict(fixadas))
    trocar(fixadas_da())
    return trocar


def test_principal_grava_e_imprime_a_versao(tmp_path, capsys, partida_ficticia):
    pasta = montar_pasta(tmp_path)
    assert principal(_argv(pasta, _gravar_fixadas(tmp_path))) == 0
    saida = capsys.readouterr()
    versao = hashlib.sha256((pasta / "manifesto.json").read_bytes()).hexdigest()[:16]
    assert saida.out == f"MANIFESTO versao={versao}\n"
    assert saida.err == ""
    dados = json.loads((pasta / "manifesto.json").read_bytes())
    assert dados["hospedeiro"]["imagem"] == IMAGEM
    assert _UTC.fullmatch(dados["criado_utc"])


def test_principal_recusa_fixadas_que_nao_batem(tmp_path, capsys, partida_ficticia):
    pasta = montar_pasta(tmp_path)
    fixadas = fixadas_da()
    fixadas["nucleo"] = "0c" * 32
    partida_ficticia(fixadas)   # o arquivo e a partida concordam; o vmlinux é que não bate
    assert principal(_argv(pasta, _gravar_fixadas(tmp_path, fixadas))) == 1
    saida = capsys.readouterr()
    assert saida.out == ""
    assert saida.err.startswith("MANIFESTO RECUSADO: nucleo") and saida.err.count("\n") == 1
    assert not (pasta / "manifesto.json").exists()


@pytest.mark.parametrize("bruto", [
    pytest.param(b'{"firecracker": "aa", "firecracker": "bb"}\n', id="chave_repetida"),
    pytest.param(b"[]\n", id="lista"),
    pytest.param(b"nao e json\n", id="texto"),
    pytest.param(b"\xff\n", id="fora_de_utf8"),
])
def test_principal_recusa_arquivo_de_fixadas_estranho(tmp_path, capsys, bruto):
    pasta = montar_pasta(tmp_path)
    assert principal(_argv(pasta, _gravar_fixadas(tmp_path, bruto=bruto))) == 1
    assert capsys.readouterr().err.startswith("MANIFESTO RECUSADO: ")
    assert not (pasta / "manifesto.json").exists()


def test_principal_recusa_chave_repetida_mesmo_com_o_ultimo_valor_certo(tmp_path, capsys):
    # A primeira ocorrência diz outro jailer; a última, o certo. Nenhuma das duas vale.
    pasta = montar_pasta(tmp_path)
    fixadas = fixadas_da()
    texto = json.dumps(fixadas, sort_keys=True, indent=1)
    texto = texto.replace('{\n', '{\n "jailer": "' + "0d" * 32 + '",\n', 1)
    assert principal(_argv(pasta, _gravar_fixadas(tmp_path, bruto=texto.encode("ascii")))) == 1
    assert capsys.readouterr().err.startswith("MANIFESTO RECUSADO: fixadas: chave repetida: jailer")
    assert not (pasta / "manifesto.json").exists()


def test_principal_recusa_arquivo_de_fixadas_ausente(tmp_path, capsys):
    pasta = montar_pasta(tmp_path)
    assert principal(_argv(pasta, tmp_path / "nao-existe.json")) == 1
    assert capsys.readouterr().err.startswith("MANIFESTO RECUSADO: ")


@pytest.mark.parametrize("mudar", [
    pytest.param(lambda a: a[2:], id="sem_pasta"),
    pytest.param(lambda a: a[:4] + a[6:], id="sem_imagem"),
    pytest.param(lambda a: a[:-2], id="sem_init"),
    pytest.param(lambda a: a + ["--outra", "x"], id="opcao_desconhecida"),
    pytest.param(lambda a: ["--pas"] + a[1:], id="abreviada"),
    pytest.param(lambda a: a + ["sobra"], id="argumento_solto"),
])
def test_principal_uso(tmp_path, capsys, mudar):
    pasta = montar_pasta(tmp_path)
    argv = mudar(_argv(pasta, _gravar_fixadas(tmp_path)))
    assert principal(argv) == 2
    assert "uso:" in capsys.readouterr().err
    assert not (pasta / "manifesto.json").exists()


def test_principal_com_as_fixadas_do_repositorio_recusa_artefatos_ficticios(tmp_path, capsys):
    # As fixadas do repositório batem com as da partida; os artefatos fictícios, não.
    pasta = montar_pasta(tmp_path)
    assert principal(_argv(pasta, VERSOES_FIXADAS)) == 1
    assert "firecracker não é a versão fixada" in capsys.readouterr().err


@pytest.mark.parametrize("base, mudar, chaves", [
    pytest.param(fixadas_da, lambda f: None,
                 "['firecracker', 'jailer', 'nucleo', 'pacote_firecracker']", id="todas_ficticias"),
    pytest.param(lambda: dict(FIXADAS), lambda f: f.update(jailer="0d" * 32), "['jailer']",
                 id="so_o_jailer"),
    pytest.param(lambda: dict(FIXADAS), lambda f: f.update(pacote_firecracker="0e" * 32),
                 "['pacote_firecracker']", id="so_o_pacote"),
    pytest.param(lambda: dict(FIXADAS), lambda f: f.update(outra="0f" * 32), "['outra']",
                 id="chave_a_mais"),
    pytest.param(lambda: dict(FIXADAS), lambda f: f.pop("jailer"), "['jailer']",
                 id="sem_o_jailer"),
])
def test_principal_recusa_fixadas_que_divergem_da_partida(tmp_path, capsys, base, mudar, chaves):
    # O --fixadas precisa ser igual a manifesto.FIXADAS (o de verdade, aqui): senão o
    # manifesto passaria aqui e seria recusado na partida, ou o contrário.
    pasta = montar_pasta(tmp_path)
    fixadas = base()
    mudar(fixadas)
    assert principal(_argv(pasta, _gravar_fixadas(tmp_path, fixadas))) == 1
    erro = capsys.readouterr().err
    assert erro.startswith("MANIFESTO RECUSADO: fixadas: ") and erro.count("\n") == 1
    assert "diverge de manifesto.FIXADAS" in erro and chaves in erro
    assert not (pasta / "manifesto.json").exists()


def test_como_programa(tmp_path):
    # Como programa não há como trocar manifesto.FIXADAS: com as fixadas fictícias o
    # cruzamento recusa, e com as do repositório a recusa é dos artefatos fictícios.
    pasta = montar_pasta(tmp_path)
    for fixadas, trecho in ((_gravar_fixadas(tmp_path), "fixadas: "),
                            (VERSOES_FIXADAS, "firecracker não é a versão fixada")):
        feito = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", "-m", "ia.caixa.montagem.gerar_manifesto",
             *_argv(pasta, fixadas)],
            cwd=str(RAIZ_DO_REPOSITORIO), stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        assert feito.returncode == 1, feito.stderr
        erro = feito.stderr.decode("utf-8")
        assert erro.startswith("MANIFESTO RECUSADO: ") and trecho in erro, erro
        assert feito.stdout == b""
    assert not (pasta / "manifesto.json").exists()


def test_gerador_so_usa_a_biblioteca_padrao_e_o_manifesto():
    texto = Path(gerar_manifesto.__file__).read_text(encoding="utf-8")
    importados = re.findall(r"^(?:from|import) ([A-Za-z0-9_.]+)", texto, flags=re.M)
    assert {nome for nome in importados if nome.startswith("ia")} == {"ia.caixa.hospedeiro.manifesto"}
