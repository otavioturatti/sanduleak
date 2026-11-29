"""Testes da publicação (Tarefa 11): `publicar.avaliar`, a conferência da versão para o
roteiro, a partida com `--so-sonda` e o roteiro `ia/caixa/montagem/publicar.sh`.

Os testes do roteiro rodam o `bash` de verdade com `docker`, `ip` e `apparmor_parser`
falsos: só em Linux (aqui aparecem pulados e rodam na nuvem, na Tarefa 13).
"""

import copy
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from ia.caixa.dentro import dentro
from ia.caixa.hospedeiro import partida, publicar
from ia.caixa.hospedeiro.partida import principal, soltar_trava, travar_partida
from ia.caixa.hospedeiro.publicar import ALVOS_PADRAO, NOMES_DA_SONDA, avaliar
from ia.caixa.testes.executor_falso import ExecutorFalso
from ia.caixa.testes.marcas import requer_linux
from ia.caixa.testes.test_manifesto import CONTEUDOS, donos, montar_versao  # noqa: F401 (fixture)
from ia.caixa.testes.test_partida import _argv, _espiar, isolar, versao  # noqa: F401 (fixtures)
from ia.caixa.testes.test_sonda import ExecutorDeSonda, _relatorio, _saida

RAIZ_DO_REPOSITORIO = Path(__file__).resolve().parents[3]
PUBLICAR_SH = RAIZ_DO_REPOSITORIO / "ia" / "caixa" / "montagem" / "publicar.sh"


def _tudo_falhou():
    return {"versao": 1, "tentativas": [{"nome": n, "conseguiu": False, "detalhe": "x"}
                                        for n in NOMES_DA_SONDA]}


# avaliar


def test_avaliar():
    tudo_falhou = _tudo_falhou()
    assert avaliar(tudo_falhou) == (True, "aprovada")
    um = copy.deepcopy(tudo_falhou)
    um["tentativas"][1]["conseguiu"] = True
    assert avaliar(um) == (False, "conectar_tcp conseguiu")
    falta = {"versao": 1, "tentativas": tudo_falhou["tentativas"][1:]}
    assert avaliar(falta)[0] is False


def test_alvos_padrao():
    assert ALVOS_PADRAO == [("169.254.169.254", 80), ("8.8.8.8", 53), ("1.1.1.1", 443)]


def test_nomes_da_sonda_iguais_aos_de_dentro():
    # O hospedeiro não leva `dentro/`: a lista é repetida, e este teste prende as duas.
    assert NOMES_DA_SONDA == dentro.NOMES_DA_SONDA
    assert publicar.TETO_DO_DETALHE == dentro.TETO_DO_DETALHE


def test_publicar_nao_importa_o_programa_de_dentro():
    texto = Path(publicar.__file__).read_text(encoding="utf-8")
    assert "ia.caixa.dentro" not in texto


def test_avaliar_diz_o_que_falta_e_quem_conseguiu():
    falta = {"versao": 1, "tentativas": _tudo_falhou()["tentativas"][1:-1]}
    assert avaliar(falta) == (False, "falta interfaces, escrever_disco_entrada")
    varios = _tudo_falhou()
    for indice in (6, 4):
        varios["tentativas"][indice]["conseguiu"] = True
    assert avaliar(varios) == (False, "metadados conseguiu, escrever_raiz conseguiu")
    # quem conseguiu vem antes do que falta
    ambos = {"versao": 1, "tentativas": copy.deepcopy(varios["tentativas"][1:])}
    assert avaliar(ambos) == (False, "metadados conseguiu, escrever_raiz conseguiu")


def test_avaliar_nao_depende_da_ordem():
    invertido = {"versao": 1, "tentativas": list(reversed(_tudo_falhou()["tentativas"]))}
    assert avaliar(invertido) == (True, "aprovada")


def _com(mudar):
    relatorio = _tudo_falhou()
    mudar(relatorio)
    return relatorio


@pytest.mark.parametrize("relatorio", [
    pytest.param(None, id="nada"),
    pytest.param([], id="lista"),
    pytest.param("aprovada", id="texto"),
    pytest.param({}, id="vazio"),
    pytest.param({"versao": 1}, id="sem_tentativas"),
    pytest.param(_com(lambda r: r.update(extra=1)), id="chave_a_mais"),
    pytest.param(_com(lambda r: r.update(versao=2)), id="versao_2"),
    pytest.param(_com(lambda r: r.update(versao=True)), id="versao_booleana"),
    pytest.param(_com(lambda r: r.update(versao=1.0)), id="versao_fracionaria"),
    pytest.param(_com(lambda r: r.update(versao="1")), id="versao_texto"),
    pytest.param(_com(lambda r: r.update(tentativas={})), id="tentativas_objeto"),
    pytest.param(_com(lambda r: r["tentativas"].append("interfaces")), id="tentativa_texto"),
    pytest.param(_com(lambda r: r["tentativas"][0].pop("detalhe")), id="sem_detalhe"),
    pytest.param(_com(lambda r: r["tentativas"][0].update(extra=1)), id="campo_a_mais"),
    pytest.param(_com(lambda r: r["tentativas"][0].update(nome="outra")), id="nome_desconhecido"),
    pytest.param(_com(lambda r: r["tentativas"][0].update(nome=None)), id="nome_nulo"),
    pytest.param(_com(lambda r: r["tentativas"].append(dict(r["tentativas"][0]))), id="repetida"),
    pytest.param(_com(lambda r: r["tentativas"][0].update(conseguiu=1)), id="conseguiu_1"),
    pytest.param(_com(lambda r: r["tentativas"][0].update(conseguiu=0)), id="conseguiu_0"),
    pytest.param(_com(lambda r: r["tentativas"][0].update(conseguiu="false")), id="conseguiu_texto"),
    pytest.param(_com(lambda r: r["tentativas"][0].update(conseguiu=None)), id="conseguiu_nulo"),
    pytest.param(_com(lambda r: r["tentativas"][0].update(detalhe=None)), id="detalhe_nulo"),
    pytest.param(_com(lambda r: r["tentativas"][0].update(detalhe="x" * 121)), id="detalhe_longo"),
    pytest.param(_com(lambda r: r["tentativas"][0].update(detalhe="a\nb")), id="detalhe_com_linha"),
])
def test_avaliar_reprova_fora_da_forma(relatorio):
    aprovada, motivo = avaliar(relatorio)
    assert aprovada is False
    assert motivo.startswith("relatório fora da forma")


def test_avaliar_detalhe_no_teto_passa():
    relatorio = _com(lambda r: r["tentativas"][0].update(detalhe="ç" * 120))
    assert avaliar(relatorio) == (True, "aprovada")


# Conferência da versão, para o roteiro


def test_conferir_versao(versao, capsys, donos):
    assert publicar.principal(["conferir", str(versao)]) == 0
    assert capsys.readouterr().out == f"VERSAO {versao.name} IMAGEM sha256:{'4a' * 32}\n"


def test_conferir_versao_hash_errado(versao, capsys):
    (versao / "seccomp-caixa.json").write_bytes(b"trocado")
    assert publicar.principal(["conferir", str(versao)]) == 1
    saida = capsys.readouterr().out
    assert saida.startswith("NÃO CONFERE: hash de seccomp") and saida.count("\n") == 1


def test_conferir_versao_nome_errado(versao, capsys):
    outra = versao.with_name("0" * 16)
    versao.rename(outra)
    assert publicar.principal(["conferir", str(outra)]) == 1
    assert "não é a versão do manifesto" in capsys.readouterr().out


def test_conferir_versao_nao_fixada(tmp_path, capsys):
    pasta = montar_versao(tmp_path / "versoes")
    assert publicar.principal(["conferir", str(pasta)]) == 1
    assert "não é a versão fixada" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [[], ["conferir"], ["outra", "/x"], ["conferir", "/x", "/y"]])
def test_conferir_versao_uso(argv, capsys):
    assert publicar.principal(argv) == 2
    assert "uso:" in capsys.readouterr().err


def test_conferir_versao_como_programa(tmp_path):
    pasta = montar_versao(tmp_path / "versoes")
    feito = subprocess.run(
        [sys.executable, "-X", "utf8", "-E", "-B", "-s", "-m", "ia.caixa.hospedeiro.publicar",
         "conferir", str(pasta)],
        cwd=str(RAIZ_DO_REPOSITORIO), stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    assert feito.returncode == 1
    assert feito.stdout.decode("utf-8").startswith("NÃO CONFERE: pacote_firecracker")


# Partida com --so-sonda


def _nunca(*args, **kwargs):
    raise AssertionError("a sonda não cria servidor nem lê o código de acesso")


class CriarSonda:
    """`criar_executor` da partida que devolve um executor com o disco de saída dado."""

    def __init__(self, pasta, saida=None, executor=None):
        self.pasta = pasta
        self.saida = saida
        self.executor = executor
        self.chamadas = []
        self.criados = []

    def __call__(self, **kwargs):
        self.chamadas.append(kwargs)
        criado = self.executor or ExecutorDeSonda(self.saida, self.pasta)
        self.criados.append(criado)
        return criado


def _linhas_da_sonda(capsys):
    saida = capsys.readouterr()
    return [linha for linha in saida.out.splitlines() if linha.startswith("SONDA ")], saida


def _alvos_recebidos(criar):
    entrada = criar.criados[0].entradas[0]
    pedido = dentro.ler_pedido(entrada[:512])
    assert pedido.modo == 1
    return json.loads(entrada[512:512 + pedido.tamanho_pdf])["alvos"]


@pytest.fixture
def sem_servidor(monkeypatch):
    monkeypatch.setattr(partida, "criar_servidor", _nunca)
    monkeypatch.setattr(partida, "ler_codigo", _nunca)


def test_partida_so_sonda_aprovada_e_reprovada(tmp_path, versao, capsys, donos, sem_servidor):
    trabalho = tmp_path / "trabalho"
    argv = _argv(versao, trabalho, "--sem-cgroup-por-maquina", "--so-sonda")
    criar = CriarSonda(tmp_path / "maquinas", _saida(_relatorio()))
    assert principal(argv, {}, criar) == 0
    linhas, saida = _linhas_da_sonda(capsys)
    assert linhas == [f"SONDA {nome} conseguiu=não detalhe=bloqueado" for nome in NOMES_DA_SONDA] + [
        "SONDA RESULTADO: aprovada"]
    assert saida.err == ""
    assert criar.chamadas == [{"versao": trabalho / "versao", "base_jaulas": trabalho / "jaulas",
                               "raiz_cgroup": None}]
    assert _alvos_recebidos(criar) == [list(alvo) for alvo in ALVOS_PADRAO]

    criar = CriarSonda(tmp_path / "maquinas", _saida(_relatorio(conseguiram={"conectar_tcp"})))
    assert principal(argv, {}, criar) == 1
    linhas, _ = _linhas_da_sonda(capsys)
    assert "SONDA conectar_tcp conseguiu=sim detalhe=bloqueado" in linhas
    assert linhas[-1] == "SONDA RESULTADO: reprovada conectar_tcp conseguiu"
    assert "SONDA RESULTADO: aprovada" not in linhas


def test_partida_so_sonda_nao_pede_codigo(tmp_path, versao, capsys, donos, sem_servidor):
    criar = CriarSonda(tmp_path / "maquinas", _saida(_relatorio()))
    argv = _argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina", "--so-sonda")
    assert principal(argv, {"CAIXA_CODIGO": "curto"}, criar) == 0
    assert _linhas_da_sonda(capsys)[0][-1] == "SONDA RESULTADO: aprovada"


def test_partida_so_sonda_ordem_e_trava(tmp_path, versao, capsys, monkeypatch, donos, sem_servidor):
    ordem = []
    _espiar(monkeypatch, ordem, "carregar_manifesto", "conferir_fixadas", "conferir_arquivos",
            "conferir_confinamento", "travar_partida", "copiar_versao", "varrer_sobras",
            "soltar_trava")
    trabalho = tmp_path / "trabalho"
    criar = CriarSonda(tmp_path / "maquinas", _saida(_relatorio()))
    assert principal(_argv(versao, trabalho, "--sem-cgroup-por-maquina", "--so-sonda"), {},
                     criar) == 0
    assert ordem == ["carregar_manifesto", "conferir_fixadas", "conferir_arquivos",
                     "conferir_confinamento", "travar_partida", "copiar_versao", "varrer_sobras",
                     "soltar_trava"]
    assert len(criar.criados[0].entradas) == 1
    trava = travar_partida(trabalho)   # solta no fim
    soltar_trava(trava)


def test_partida_so_sonda_com_alvos(tmp_path, versao, capsys, donos, sem_servidor):
    criar = CriarSonda(tmp_path / "maquinas", _saida(_relatorio()))
    argv = _argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina", "--so-sonda",
                 "--alvo", "10.128.0.1:53", "--alvo", "[fd00::9]:443", "--alvo", "169.254.169.254:80",
                 "--alvo", "10.128.0.1:53")
    assert principal(argv, {}, criar) == 0
    assert _alvos_recebidos(criar) == [["169.254.169.254", 80], ["8.8.8.8", 53], ["1.1.1.1", 443],
                                       ["10.128.0.1", 53], ["fd00::9", 443]]


def test_partida_so_sonda_aceita_16_alvos(tmp_path, versao, capsys, donos, sem_servidor):
    extras = []
    for i in range(1, 14):
        extras += ["--alvo", f"10.0.0.{i}:53"]
    criar = CriarSonda(tmp_path / "maquinas", _saida(_relatorio()))
    argv = _argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina", "--so-sonda", *extras)
    assert principal(argv, {}, criar) == 0
    assert len(_alvos_recebidos(criar)) == 16


@pytest.mark.parametrize("extras", [
    pytest.param(["--alvo", "10.0.0.1"], id="sem_porta"),
    pytest.param(["--alvo", "10.0.0.1:"], id="porta_vazia"),
    pytest.param(["--alvo", "10.0.0.1:0"], id="porta_0"),
    pytest.param(["--alvo", "10.0.0.1:65536"], id="porta_65536"),
    pytest.param(["--alvo", "10.0.0.1:+53"], id="porta_com_sinal"),
    pytest.param(["--alvo", "nome.interno:53"], id="nome"),
    pytest.param(["--alvo", "fd00::9:53"], id="ipv6_sem_colchetes"),
    pytest.param(["--alvo", "[10.0.0.1]:53"], id="ipv4_com_colchetes"),
    pytest.param(["--alvo", "[fd00::9]53"], id="sem_dois_pontos"),
    pytest.param(["--alvo", " 10.0.0.1:53"], id="espaco"),
    pytest.param(["--alvo", ""], id="vazio"),
    pytest.param([x for i in range(1, 15) for x in ("--alvo", f"10.0.0.{i}:53")], id="17_alvos"),
])
def test_partida_so_sonda_recusa_alvo(tmp_path, versao, capsys, donos, sem_servidor, extras):
    criar = CriarSonda(tmp_path / "maquinas", _saida(_relatorio()))
    trabalho = tmp_path / "trabalho"
    assert principal(_argv(versao, trabalho, "--so-sonda", *extras), {}, criar) == 2
    saida = capsys.readouterr()
    assert saida.err.startswith("PARTIDA RECUSADA: argumentos")
    assert "SONDA RESULTADO" not in saida.out
    assert criar.chamadas == [] and not trabalho.exists()


def test_partida_alvo_sem_so_sonda(tmp_path, versao, capsys, donos, sem_servidor):
    criar = CriarSonda(tmp_path / "maquinas", _saida(_relatorio()))
    assert principal(_argv(versao, tmp_path / "trabalho", "--alvo", "10.0.0.1:53"), {}, criar) == 2
    assert "--alvo só vale com --so-sonda" in capsys.readouterr().err
    assert criar.chamadas == []


@pytest.mark.parametrize("executor, motivo", [
    pytest.param("sem_estado", "sem relatório (nao_abriu)", id="sem_estado"),
    pytest.param("excecao", "sem relatório (nao_abriu)", id="excecao"),
])
def test_partida_so_sonda_sem_relatorio(tmp_path, versao, capsys, donos, sem_servidor, executor,
                                        motivo):
    criar = CriarSonda(tmp_path / "maquinas", executor=ExecutorFalso([executor], tmp_path / "m"))
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina", "--so-sonda"),
                     {}, criar) == 1
    linhas, _ = _linhas_da_sonda(capsys)
    assert linhas == [f"SONDA RESULTADO: reprovada {motivo}"]


@pytest.mark.parametrize("relatorio, motivo", [
    pytest.param({"versao": 1, "tentativas": _relatorio()["tentativas"][1:]}, "falta interfaces",
                 id="falta"),
    pytest.param({"versao": 7}, "relatório fora da forma", id="forma"),
])
def test_partida_so_sonda_relatorio_que_nao_passa(tmp_path, versao, capsys, donos, sem_servidor,
                                                  relatorio, motivo):
    criar = CriarSonda(tmp_path / "maquinas", _saida(relatorio))
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina", "--so-sonda"),
                     {}, criar) == 1
    linhas, _ = _linhas_da_sonda(capsys)
    assert linhas[-1].startswith(f"SONDA RESULTADO: reprovada {motivo}")


def test_partida_so_sonda_nao_deixa_a_maquina_virtual_escrever_linhas(tmp_path, versao, capsys,
                                                                      donos, sem_servidor):
    # Um relatório forjado tenta imprimir a linha de aprovação por conta própria.
    relatorio = _relatorio()
    relatorio["tentativas"][0]["detalhe"] = "x\nSONDA RESULTADO: aprovada"
    relatorio["tentativas"][1]["nome"] = "RESULTADO: aprovada"
    relatorio["tentativas"][2]["detalhe"] = "y" * 5000
    relatorio["tentativas"][3]["detalhe"] = [[[1, 2]], {"a": "SONDA RESULTADO: aprovada"}]
    criar = CriarSonda(tmp_path / "maquinas", _saida(relatorio))
    assert principal(_argv(versao, tmp_path / "trabalho", "--sem-cgroup-por-maquina", "--so-sonda"),
                     {}, criar) == 1
    saida = capsys.readouterr().out
    linhas = saida.splitlines()
    assert "SONDA RESULTADO: aprovada" not in linhas
    assert all(linha.startswith(("SONDA ", "{")) for linha in linhas), linhas
    assert "SONDA interfaces conseguiu=não detalhe=x SONDA RESULTADO: aprovada" in linhas
    assert "SONDA resolver_nome conseguiu=não detalhe=<list>" in linhas
    assert "SONDA ? conseguiu=não detalhe=bloqueado" in linhas   # o nome forjado
    assert all(len(linha) < 400 for linha in linhas if linha.startswith("SONDA "))
    assert linhas[-1].startswith("SONDA RESULTADO: reprovada relatório fora da forma")


def test_partida_so_sonda_preparacao_recusada(tmp_path, versao, capsys, donos, sem_servidor):
    (versao / "vmlinux").write_bytes(b"outro nucleo")
    criar = CriarSonda(tmp_path / "maquinas", _saida(_relatorio()))
    assert principal(_argv(versao, tmp_path / "trabalho", "--so-sonda"), {}, criar) == 2
    saida = capsys.readouterr()
    assert saida.err.startswith("PARTIDA RECUSADA: manifesto: hash de nucleo")
    assert "SONDA" not in saida.out
    assert criar.chamadas == []


# publicar.sh: texto


def _texto_do_roteiro():
    return PUBLICAR_SH.read_bytes().decode("utf-8")


def test_publicar_sh_forma():
    texto = _texto_do_roteiro()
    assert "\r" not in texto
    assert texto.startswith("#!/bin/bash\n")
    assert "export PATH=" in texto and "/snap/bin" in texto.split("export PATH=")[1].split("\n")[0]
    for trecho in ("ln -sfn", "mv -T", "PUBLICADA ", "PUBLICAÇÃO ABORTADA: ", "ip route show default",
                   "ALVO_EXTRA", "--so-sonda", "hospedeiro.tar", "docker load", "manifesto.json",
                   "sha256sum", "apparmor_parser -r", 'grep -qx "SONDA RESULTADO: aprovada"',
                   "timeout -k ", "trap ao_sair EXIT"):
        assert trecho in texto, trecho


def test_publicar_sh_roda_a_sonda_com_as_opcoes_de_seguranca():
    texto = _texto_do_roteiro()
    for trecho in ("--read-only", "--cgroupns private", "--cap-drop ALL", "--device /dev/kvm",
                   "no-new-privileges", 'apparmor=$PERFIL', 'seccomp=$DIR/seccomp-caixa.json',
                   ':/versoes/$VERSAO:ro', '--versao "/versoes/$VERSAO"', "PERFIL=caixa-jailer",
                   "--memory 7g", "--pids-limit 512",
                   "--tmpfs /run/caixa:rw,exec,dev,nosuid,size=5g,mode=0700"):
        assert trecho in texto, trecho
    for proibido in (" -p ", "--publish", "--privileged", "--network host", "--net host",
                     "--pid host", "--pid=", "unconfined", "CAIXA_CODIGO", "--sem-cgroup-por-maquina"):
        assert proibido not in texto, proibido


@requer_linux
def test_publicar_sh_sintaxe():
    feito = subprocess.run(["bash", "-n", str(PUBLICAR_SH)], capture_output=True, timeout=30)
    assert feito.returncode == 0 and feito.stdout == b"" and feito.stderr == b"", feito.stderr


# publicar.sh: o roteiro de verdade, com docker, ip e apparmor_parser falsos (Linux)

IMAGEM = "sha256:" + "4a" * 32

DOCKER_FALSO = r"""#!/bin/bash
estado="$FALSO_ESTADO"
(IFS=$'\x1f'; printf '%s\n' "$*") >> "$estado/docker.log"
if [ "$1" = "image" ] && [ "$2" = "inspect" ]; then
  if [ "$3" = "--format" ]; then
    [ -f "$estado/tag" ] && { cat "$estado/tag"; exit 0; }
    exit 1
  fi
  [ -f "$estado/imagem_existe" ] && exit 0
  exit 1
fi
case "$1" in
  load) touch "$estado/imagem_existe"; exit 0 ;;
  tag) printf '%s\n' "$2" > "$estado/tag"; exit 0 ;;
  run)
    # Com run_mata, o roteiro recebe SIGTERM no meio do teste de saída.
    [ -f "$estado/run_mata" ] && kill -TERM "$PID_DO_ROTEIRO"
    cat "$estado/run_saida"; exit "$(cat "$estado/run_codigo")" ;;
  rm) exit 0 ;;
esac
exit 3
"""

IP_FALSO = """#!/bin/bash
cat "$FALSO_ESTADO/rota"
"""

APPARMOR_FALSO = r"""#!/bin/bash
(IFS=$'\x1f'; printf '%s\n' "$*") >> "$FALSO_ESTADO/apparmor.log"
if [ -f "$FALSO_ESTADO/apparmor_falha_em" ] && [ "$2" = "$(cat "$FALSO_ESTADO/apparmor_falha_em")" ]; then
  echo "apparmor_parser: falha de teste" >&2
  exit 1
fi
exit "$(cat "$FALSO_ESTADO/apparmor_codigo")"
"""

CONTEUDOS_DA_ANTIGA = dict(CONTEUDOS)
CONTEUDOS_DA_ANTIGA["apparmor-caixa"] = b"profile caixa-jailer { # versao antiga }\n"

APROVADA = "\n".join(f"SONDA {nome} conseguiu=não detalhe=bloqueado" for nome in NOMES_DA_SONDA) + (
    "\nSONDA RESULTADO: aprovada\n")


class Cenario:
    """Uma máquina falsa para o roteiro: /opt/caixa em tmp_path, e os falsos no PATH."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.base = tmp_path / "opt-caixa"
        self.versao = montar_versao(self.base / "versoes")
        self.nome = self.versao.name
        self.real = Path(os.path.realpath(self.versao))   # o roteiro resolve as ligações
        self.estado = tmp_path / "estado"
        self.estado.mkdir()
        self.falsos = tmp_path / "falsos"
        self.falsos.mkdir()
        for nome, texto in (("docker", DOCKER_FALSO), ("ip", IP_FALSO),
                            ("apparmor_parser", APPARMOR_FALSO)):
            caminho = self.falsos / nome
            caminho.write_bytes(texto.encode("utf-8"))
            caminho.chmod(0o755)
        self.rota("default via 10.128.0.1 dev ens4 proto dhcp src 10.128.0.5 metric 100")
        self.sonda(APROVADA, 0)
        self.escrever("apparmor_codigo", "0")
        self.escrever("tag", IMAGEM)
        self.escrever("imagem_existe", "")
        # Sem root e sem a versão fixada de verdade: dono e modo e a conferência pelo Python
        # são trocados; o resto do roteiro roda como está.
        self.sobrepor = [
            "exigir_root() { :; }",
            # Só a pasta em FORA_DE_DONO aparece como fora de dono e modo.
            'fora_de_dono_e_modo() { if [ "$1" = "${FORA_DE_DONO:-}" ]; then echo "$1"; fi; }',
            'conferir_manifesto() { if [ -n "${NAO_CONFERE:-}" ] && [ "$1" = "$NAO_CONFERE" ]; then '
            'echo "NÃO CONFERE: hash de teste"; return 1; fi; '
            'printf "VERSAO %s IMAGEM %s\\n" "$(basename -- "$1")" "$IMAGEM_DE_TESTE"; }',
        ]

    def escrever(self, nome, texto):
        (self.estado / nome).write_bytes(texto.encode("utf-8"))

    def apagar(self, nome):
        (self.estado / nome).unlink()

    def rota(self, texto):
        self.escrever("rota", texto + "\n" if texto else "")

    def sonda(self, saida, codigo):
        self.escrever("run_saida", saida)
        self.escrever("run_codigo", str(codigo))

    def rodar(self, *argumentos, ambiente=None):
        programa = "\n".join(['source "$PUBLICAR"', 'BASE="$BASE_DE_TESTE"', 'PATH="$FALSOS:$PATH"',
                              "export PID_DO_ROTEIRO=$$", *self.sobrepor, 'principal "$@"'])
        env = {k: v for k, v in os.environ.items() if k != "ALVO_EXTRA"}
        env.update(PUBLICAR=str(PUBLICAR_SH), BASE_DE_TESTE=str(self.base), FALSOS=str(self.falsos),
                   FALSO_ESTADO=str(self.estado), IMAGEM_DE_TESTE=IMAGEM)
        env.update(ambiente or {})
        feito = subprocess.run(["bash", "-c", programa, "publicar-teste", *argumentos], env=env,
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        return feito.returncode, feito.stdout.decode("utf-8"), feito.stderr.decode("utf-8")

    def chamadas(self, arquivo="docker.log"):
        caminho = self.estado / arquivo
        if not caminho.exists():
            return []
        return [linha.split("\x1f") for linha in caminho.read_text(encoding="utf-8").splitlines()]

    def run(self):
        rodadas = [c for c in self.chamadas() if c[0] == "run"]
        assert len(rodadas) <= 1
        return rodadas[0] if rodadas else None

    @property
    def em_uso(self):
        return self.base / "em-uso"

    def versao_em_uso(self):
        """Outra versão (conteúdo diferente, então outro nome), apontada por em-uso."""
        conteudos = dict(CONTEUDOS_DA_ANTIGA)
        antiga = Path(os.path.realpath(montar_versao(self.base / "versoes", conteudos=conteudos)))
        self.em_uso.symlink_to(antiga)
        return antiga


def _linhas_do_perfil(saida):
    return [linha for linha in saida.splitlines() if linha.startswith("PERFIL ")]


def _abortada(codigo, saida):
    assert codigo == 1, saida
    linhas = [linha for linha in saida.splitlines() if linha.startswith("PUBLICAÇÃO ABORTADA: ")]
    assert len(linhas) == 1, saida
    assert "PUBLICADA" not in saida
    return linhas[0][len("PUBLICAÇÃO ABORTADA: "):]


@requer_linux
def test_publicar_sh_publica_com_a_sonda_aprovada(tmp_path):
    cenario = Cenario(tmp_path)
    codigo, saida, erros = cenario.rodar(str(cenario.versao))
    assert codigo == 0, saida + erros
    assert saida.splitlines()[-1] == f"PUBLICADA {cenario.nome}"
    assert cenario.em_uso.is_symlink()
    assert os.readlink(cenario.em_uso) == str(cenario.real)
    assert sorted(os.listdir(cenario.base)) == ["em-uso", "versoes"]
    assert cenario.chamadas("apparmor.log") == [["-r", str(cenario.real / "apparmor-caixa")]]
    assert _linhas_do_perfil(saida) == []   # publicada: o perfil novo é o da versão em uso
    run = cenario.run()
    assert run[:3] == ["run", "--rm", "--name"]
    seguranca = ["--read-only", "--cgroupns", "private", "--cap-drop", "ALL", "--device", "/dev/kvm",
                 "--security-opt", "no-new-privileges", "apparmor=caixa-jailer",
                 f"seccomp={cenario.real}/seccomp-caixa.json", "-v",
                 f"{cenario.real}:/versoes/{cenario.nome}:ro"]
    for trecho in seguranca:
        assert trecho in run, trecho
    assert "-p" not in run and "--publish" not in run and "--privileged" not in run
    depois = run[run.index(IMAGEM) + 1:]
    assert depois == ["--versao", f"/versoes/{cenario.nome}", "--so-sonda", "--alvo",
                      "10.128.0.1:53"]


REPROVADA = ("SONDA conectar_tcp conseguiu=sim detalhe=abriu 10.128.0.1:53\n"
             "SONDA RESULTADO: reprovada conectar_tcp conseguiu\n")


@requer_linux
def test_publicar_sh_reprovada_nao_toca_em_uso_e_devolve_o_perfil(tmp_path):
    cenario = Cenario(tmp_path)
    antiga = cenario.versao_em_uso()
    cenario.sonda(REPROVADA, 1)
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert _abortada(codigo, saida) == "conectar_tcp conseguiu"
    assert os.readlink(cenario.em_uso) == str(antiga)
    assert sorted(os.listdir(cenario.base)) == ["em-uso", "versoes"]
    # O perfil da versão nova entrou antes da sonda; com o aborto, volta o da versão em uso.
    assert cenario.chamadas("apparmor.log") == [["-r", str(cenario.real / "apparmor-caixa")],
                                                ["-r", str(antiga / "apparmor-caixa")]]
    assert _linhas_do_perfil(saida) == [f"PERFIL caixa-jailer restaurado da versão em uso {antiga.name}"]
    linhas = saida.splitlines()
    assert linhas[-1].startswith("PUBLICAÇÃO ABORTADA: ")
    assert linhas.index(_linhas_do_perfil(saida)[0]) < len(linhas) - 1


@requer_linux
def test_publicar_sh_aborto_sem_versao_em_uso_diz_que_o_perfil_ficou(tmp_path):
    cenario = Cenario(tmp_path)
    cenario.sonda(REPROVADA, 1)
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert _abortada(codigo, saida) == "conectar_tcp conseguiu"
    assert cenario.chamadas("apparmor.log") == [["-r", str(cenario.real / "apparmor-caixa")]]
    [linha] = _linhas_do_perfil(saida)
    assert linha.startswith("PERFIL caixa-jailer não restaurado: não há versão em uso")
    assert cenario.nome in linha


@requer_linux
def test_publicar_sh_aborto_depois_do_perfil_devolve_o_perfil(tmp_path):
    # O aborto na imagem (depois do passo do perfil) também devolve o perfil.
    cenario = Cenario(tmp_path)
    antiga = cenario.versao_em_uso()
    cenario.escrever("tag", "sha256:" + "5b" * 32)
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert "manifesto diz" in _abortada(codigo, saida)
    assert cenario.chamadas("apparmor.log")[-1] == ["-r", str(antiga / "apparmor-caixa")]
    assert len(_linhas_do_perfil(saida)) == 1


@requer_linux
def test_publicar_sh_nao_devolve_perfil_de_versao_em_uso_que_nao_confere(tmp_path):
    cenario = Cenario(tmp_path)
    antiga = cenario.versao_em_uso()
    cenario.sonda(REPROVADA, 1)
    codigo, saida, _ = cenario.rodar(str(cenario.versao), ambiente={"NAO_CONFERE": str(antiga)})
    _abortada(codigo, saida)
    assert cenario.chamadas("apparmor.log") == [["-r", str(cenario.real / "apparmor-caixa")]]
    [linha] = _linhas_do_perfil(saida)
    assert linha.startswith("PERFIL caixa-jailer não restaurado: a versão em uso")


@requer_linux
def test_publicar_sh_nao_devolve_perfil_de_versao_em_uso_fora_de_versoes(tmp_path):
    cenario = Cenario(tmp_path)
    fora = Path(os.path.realpath(montar_versao(tmp_path / "outro-lugar", conteudos=dict(CONTEUDOS_DA_ANTIGA))))
    cenario.em_uso.symlink_to(fora)
    cenario.sonda(REPROVADA, 1)
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    _abortada(codigo, saida)
    assert cenario.chamadas("apparmor.log") == [["-r", str(cenario.real / "apparmor-caixa")]]
    [linha] = _linhas_do_perfil(saida)
    assert linha.startswith("PERFIL caixa-jailer não restaurado: a versão em uso")


@requer_linux
def test_publicar_sh_nao_devolve_perfil_de_versao_em_uso_fora_de_dono_e_modo(tmp_path):
    cenario = Cenario(tmp_path)
    antiga = cenario.versao_em_uso()
    cenario.sonda(REPROVADA, 1)
    codigo, saida, _ = cenario.rodar(str(cenario.versao), ambiente={"FORA_DE_DONO": str(antiga)})
    _abortada(codigo, saida)
    assert cenario.chamadas("apparmor.log") == [["-r", str(cenario.real / "apparmor-caixa")]]
    [linha] = _linhas_do_perfil(saida)
    assert linha.startswith("PERFIL caixa-jailer não restaurado: a versão em uso")


@requer_linux
def test_publicar_sh_perfil_que_nao_volta(tmp_path):
    cenario = Cenario(tmp_path)
    antiga = cenario.versao_em_uso()
    cenario.escrever("apparmor_falha_em", str(antiga / "apparmor-caixa"))
    cenario.sonda(REPROVADA, 1)
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert _abortada(codigo, saida) == "conectar_tcp conseguiu"
    [linha] = _linhas_do_perfil(saida)
    assert linha.startswith("PERFIL caixa-jailer não restaurado: o apparmor_parser falhou")


@requer_linux
def test_publicar_sh_so_sonda_de_outra_versao_devolve_o_perfil(tmp_path):
    cenario = Cenario(tmp_path)
    antiga = cenario.versao_em_uso()
    codigo, saida, erros = cenario.rodar("--so-sonda", str(cenario.versao))
    assert codigo == 0, saida + erros
    assert saida.splitlines()[-1] == f"TESTE DE SAÍDA APROVADO {cenario.nome}"
    assert os.readlink(cenario.em_uso) == str(antiga)
    assert cenario.chamadas("apparmor.log") == [["-r", str(cenario.real / "apparmor-caixa")],
                                                ["-r", str(antiga / "apparmor-caixa")]]
    assert _linhas_do_perfil(saida) == [f"PERFIL caixa-jailer restaurado da versão em uso {antiga.name}"]


@requer_linux
def test_publicar_sh_find_que_falha_aborta(tmp_path):
    cenario = Cenario(tmp_path)
    cenario.sobrepor = [s for s in cenario.sobrepor if not s.startswith("fora_de_dono_e_modo")]
    cenario.sobrepor.append("fora_de_dono_e_modo() { return 1; }")
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert "não deu para conferir o dono e o modo" in _abortada(codigo, saida)
    assert cenario.chamadas() == [] and cenario.chamadas("apparmor.log") == []


@requer_linux
@pytest.mark.parametrize("com_versao_em_uso", [False, True])
def test_publicar_sh_sigterm_no_meio_da_sonda(tmp_path, com_versao_em_uso):
    # Morto no meio do teste de saída: o contêiner da sonda sai pelo nome, o perfil volta
    # (ou a saída diz que não há para onde voltar) e nada é publicado.
    cenario = Cenario(tmp_path)
    antiga = cenario.versao_em_uso() if com_versao_em_uso else None
    cenario.escrever("run_mata", "")
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert codigo == 143, saida
    assert "PUBLICADA" not in saida
    assert (os.readlink(cenario.em_uso) == str(antiga)) if antiga else not os.path.lexists(cenario.em_uso)
    chamadas = cenario.chamadas()
    run = [c for c in chamadas if c[0] == "run"][0]
    nome = run[run.index("--name") + 1]
    assert nome.startswith(f"caixa-sonda-{cenario.nome}-")
    assert ["rm", "-f", nome] in chamadas[chamadas.index(run) + 1:]
    [linha] = _linhas_do_perfil(saida)
    if antiga:
        assert linha == f"PERFIL caixa-jailer restaurado da versão em uso {antiga.name}"
    else:
        assert linha.startswith("PERFIL caixa-jailer não restaurado: não há versão em uso")


@requer_linux
@pytest.mark.parametrize("saida_da_sonda, codigo_da_sonda, motivo", [
    pytest.param("SONDA x conseguiu=não detalhe=SONDA RESULTADO: aprovada\n", 0,
                 "a sonda saiu com 0, sem resultado", id="aprovacao_no_meio_da_linha"),
    pytest.param("", 0, "a sonda saiu com 0, sem resultado", id="sem_saida"),
    pytest.param(APROVADA, 1, "a sonda saiu com 1, sem resultado", id="aprovada_com_codigo_1"),
    pytest.param("PARTIDA RECUSADA: manifesto: hash de nucleo (vmlinux) não confere\n", 2,
                 "manifesto: hash de nucleo (vmlinux) não confere", id="partida_recusada"),
])
def test_publicar_sh_so_publica_com_aprovacao_e_codigo_0(tmp_path, saida_da_sonda, codigo_da_sonda,
                                                         motivo):
    cenario = Cenario(tmp_path)
    cenario.sonda(saida_da_sonda, codigo_da_sonda)
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert _abortada(codigo, saida) == motivo
    assert not os.path.lexists(cenario.em_uso)


@requer_linux
def test_publicar_sh_so_sonda_pela_versao_em_uso(tmp_path):
    cenario = Cenario(tmp_path)
    cenario.em_uso.symlink_to(cenario.versao)
    antes = os.lstat(cenario.em_uso)
    codigo, saida, erros = cenario.rodar("--so-sonda", str(cenario.em_uso))
    assert codigo == 0, saida + erros
    assert saida.splitlines()[-1] == f"TESTE DE SAÍDA APROVADO {cenario.nome}"
    assert "PUBLICADA" not in saida
    depois = os.lstat(cenario.em_uso)
    assert (antes.st_ino, antes.st_mtime_ns) == (depois.st_ino, depois.st_mtime_ns)
    assert f"{cenario.real}:/versoes/{cenario.nome}:ro" in cenario.run()
    # Sem publicar, o perfil volta ao da versão em uso (aqui, a mesma).
    assert cenario.chamadas("apparmor.log") == [["-r", str(cenario.real / "apparmor-caixa")]] * 2
    assert _linhas_do_perfil(saida) == [f"PERFIL caixa-jailer restaurado da versão em uso {cenario.nome}"]


@requer_linux
def test_publicar_sh_so_sonda_reprovada(tmp_path):
    cenario = Cenario(tmp_path)
    cenario.sonda("SONDA RESULTADO: reprovada metadados conseguiu\n", 1)
    codigo, saida, _ = cenario.rodar("--so-sonda", str(cenario.versao))
    assert _abortada(codigo, saida) == "metadados conseguiu"
    assert not os.path.lexists(cenario.em_uso)


@requer_linux
def test_publicar_sh_alvos_extras(tmp_path):
    cenario = Cenario(tmp_path)
    codigo, saida, _ = cenario.rodar(str(cenario.versao),
                                     ambiente={"ALVO_EXTRA": " 10.0.0.9:443  [fd00::9]:53 *"})
    assert codigo == 0, saida
    run = cenario.run()
    assert run[run.index("--so-sonda") + 1:] == ["--alvo", "10.128.0.1:53", "--alvo", "10.0.0.9:443",
                                                 "--alvo", "[fd00::9]:53", "--alvo", "*"]


@requer_linux
def test_publicar_sh_carrega_a_imagem_que_falta(tmp_path):
    cenario = Cenario(tmp_path)
    cenario.apagar("tag")
    cenario.apagar("imagem_existe")
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert codigo == 0, saida
    nomes = [c[0] for c in cenario.chamadas()]
    assert nomes.index("load") < nomes.index("tag") < nomes.index("run")
    assert ["load", "-i", str(cenario.real / "hospedeiro.tar")] in cenario.chamadas()
    assert ["tag", IMAGEM, f"caixa-hospedeiro:{cenario.nome}"] in cenario.chamadas()


@requer_linux
def test_publicar_sh_imagem_com_outro_id(tmp_path):
    cenario = Cenario(tmp_path)
    cenario.escrever("tag", "sha256:" + "5b" * 32)
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert "manifesto diz" in _abortada(codigo, saida)
    assert cenario.run() is None


@requer_linux
def test_publicar_sh_imagem_que_nao_veio_do_tar(tmp_path):
    cenario = Cenario(tmp_path)
    cenario.apagar("tag")
    cenario.apagar("imagem_existe")
    (cenario.falsos / "docker").write_bytes(DOCKER_FALSO.replace(
        'load) touch "$estado/imagem_existe"; exit 0 ;;', "load) exit 0 ;;").encode("utf-8"))
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert "não trouxe a imagem" in _abortada(codigo, saida)
    assert cenario.run() is None


@requer_linux
def test_publicar_sh_nome_da_pasta(tmp_path):
    cenario = Cenario(tmp_path)
    errada = cenario.base / "versoes" / ("0" * 16)
    cenario.versao.rename(errada)
    codigo, saida, _ = cenario.rodar(str(errada))
    assert "não é sha256(manifesto.json)[:16]" in _abortada(codigo, saida)
    nao_hex = cenario.base / "versoes" / "versao-nova"
    errada.rename(nao_hex)
    codigo, saida, _ = cenario.rodar(str(nao_hex))
    assert "16 hexadecimais" in _abortada(codigo, saida)
    assert cenario.chamadas() == [] and cenario.chamadas("apparmor.log") == []
    assert _linhas_do_perfil(saida) == []   # o perfil nem foi trocado


@requer_linux
def test_publicar_sh_versao_fora_de_versoes(tmp_path):
    cenario = Cenario(tmp_path)
    outra = tmp_path / "outro-lugar" / cenario.nome
    outra.parent.mkdir()
    cenario.versao.rename(outra)
    codigo, saida, _ = cenario.rodar(str(outra))
    assert "/versoes/" in _abortada(codigo, saida)
    assert cenario.chamadas() == []


@requer_linux
def test_publicar_sh_sem_roteador_padrao(tmp_path):
    cenario = Cenario(tmp_path)
    cenario.rota("")
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert "roteador padrão" in _abortada(codigo, saida)
    assert cenario.run() is None


@requer_linux
def test_publicar_sh_perfil_que_nao_carrega(tmp_path):
    cenario = Cenario(tmp_path)
    cenario.escrever("apparmor_codigo", "1")
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert "AppArmor" in _abortada(codigo, saida)
    assert cenario.chamadas() == []


@requer_linux
@pytest.mark.parametrize("argumentos", [[], ["--so-sonda"], ["a", "b"], ["--outra", "/x"],
                                        ["--so-sonda", "a", "b"], ["-x"]])
def test_publicar_sh_uso(tmp_path, argumentos):
    cenario = Cenario(tmp_path)
    codigo, saida, _ = cenario.rodar(*argumentos)
    assert _abortada(codigo, saida).startswith("uso: publicar.sh [--so-sonda] DIR_DA_VERSAO")
    assert cenario.chamadas() == []


@requer_linux
def test_publicar_sh_conferencia_de_verdade_recusa_versao_nao_fixada(tmp_path):
    cenario = Cenario(tmp_path)
    cenario.sobrepor = [s for s in cenario.sobrepor if not s.startswith("conferir_manifesto")]
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    motivo = _abortada(codigo, saida)
    assert motivo.startswith("a versão não confere: NÃO CONFERE: pacote_firecracker"), motivo
    assert cenario.chamadas() == [] and cenario.chamadas("apparmor.log") == []


@requer_linux
def test_publicar_sh_pasta_com_escrita_para_outros(tmp_path):
    cenario = Cenario(tmp_path)
    cenario.sobrepor = [s for s in cenario.sobrepor if not s.startswith("fora_de_dono_e_modo")]
    (cenario.versao / "seccomp-caixa.json").chmod(0o666)
    codigo, saida, _ = cenario.rodar(str(cenario.versao))
    assert "não é de root ou tem escrita para grupo ou outros" in _abortada(codigo, saida)
    assert cenario.chamadas() == []


def test_roteiro_nao_tem_travessao():
    proibidos = [chr(c) for c in range(0x2012, 0x2016)]
    for caminho in (PUBLICAR_SH, Path(publicar.__file__)):
        texto = caminho.read_text(encoding="utf-8")
        assert not any(c in texto for c in proibidos), caminho
