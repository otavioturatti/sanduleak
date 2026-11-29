"""Mudança de infraestrutura do teste do módulo na nuvem (etapa 2).

Confere, só pelo texto dos arquivos, as sete mudanças da seção "Mudança de infraestrutura que o
teste na nuvem pede" do plano do módulo: a variável e as etiquetas das máquinas avulsas, o
ETIQUETAS do maquina.sh, a variável teste_modulo_ligado, as duas regras de firewall, a API do
Secret Manager e os dois segredos sem valor. Nada aqui chama o tofu, o gcloud nem a nuvem.

Do maquina.sh, só a função confere_etiquetas roda, recortada do texto e posta num bash local com
uma lista VARS vazia; o roteiro inteiro nunca roda. Os testes que precisam do bash são pulados
quando não há bash do GNU.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

POC = Path(__file__).resolve().parents[1]
TOFU = POC / "tofu"
TOFU_MAQUINA = POC / "tofu-maquina"
MAQUINA_SH = POC / "maquina.sh"

# Os caracteres proibidos, montados pelo código para não aparecerem neste arquivo.
PROIBIDOS = "".join(chr(c) for c in range(0x2012, 0x2016))

COUNT_LIGADO = "var.teste_modulo_ligado ? 1 : 0"
REGRAS_DO_TESTE = {
    "telas_para_caixa": ("telas-para-caixa-8090", "caixa", "8090"),
    "telas_para_leitura": ("telas-para-leitura-8100", "leitura", "8100"),
}
SEGREDOS = ["modulo-teste-codigo-caixa", "modulo-teste-codigo-leitura"]
TOCADOS = [
    MAQUINA_SH,
    TOFU / "variaveis.tf",
    TOFU / "firewall.tf",
    TOFU / "apis.tf",
    TOFU / "segredos.tf",
    TOFU_MAQUINA / "variaveis.tf",
    TOFU_MAQUINA / "maquina.tf",
    POC / "README.md",
]
# Onde o Git Bash costuma ficar no Windows. Ele vem antes do que o PATH achar.
GIT_BASH = (r"C:\Program Files\Git\usr\bin\bash.exe", r"C:\Program Files\Git\bin\bash.exe")


# Leitura do HCL, o bastante para estes arquivos

def _texto(caminho: Path) -> str:
    return caminho.read_text(encoding="utf-8")


def _sem_textos(linha: str) -> str:
    """A linha com cada texto entre aspas trocado por aspas vazias."""
    return re.sub(r'"(?:[^"\\]|\\.)*"', '""', linha)


def _sem_comentario(linha: str) -> str:
    """A linha sem o comentário (# fora de texto entre aspas)."""
    em_texto = False
    i = 0
    while i < len(linha):
        c = linha[i]
        if em_texto:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                em_texto = False
        elif c == '"':
            em_texto = True
        elif c == "#":
            return linha[:i]
        i += 1
    return linha


def _codigo(texto: str) -> str:
    return "\n".join(_sem_comentario(l) for l in texto.splitlines())


def _corpo(texto: str, inicio: int) -> str:
    """O texto entre a chave aberta antes de `inicio` e a chave que a fecha."""
    profundidade = 1
    em_texto = False
    i = inicio
    while i < len(texto):
        c = texto[i]
        if em_texto:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                em_texto = False
        elif c == '"':
            em_texto = True
        elif c == "#":
            fim = texto.find("\n", i)
            i = len(texto) if fim < 0 else fim
            continue
        elif c == "{":
            profundidade += 1
        elif c == "}":
            profundidade -= 1
            if profundidade == 0:
                return texto[inicio:i]
        i += 1
    raise AssertionError("bloco sem chave de fechamento")


def _profundidade(texto: str) -> int:
    codigo = _sem_textos(_codigo(texto))
    return codigo.count("{") - codigo.count("}")


def _blocos(texto: str, tipo: str) -> dict[tuple[str, ...], str]:
    """Blocos de topo de um tipo (resource, variable), pelos rótulos, com o corpo de cada um."""
    achados: dict[tuple[str, ...], str] = {}
    for m in re.finditer(r'^' + tipo + r'((?:[ \t]+"[^"]*")+)[ \t]*\{[ \t]*$', texto, re.M):
        rotulos = tuple(re.findall(r'"([^"]*)"', m.group(1)))
        assert rotulos not in achados, f"bloco repetido: {rotulos}"
        achados[rotulos] = _corpo(texto, m.end())
    return achados


def _sub_blocos(corpo: str, nome: str) -> list[str]:
    """Corpos dos blocos internos com esse nome, só os do nível de cima do corpo."""
    achados = []
    for m in re.finditer(r'^[ \t]*' + nome + r'(?:[ \t]+"[^"]*")*[ \t]*\{[ \t]*$', corpo, re.M):
        if _profundidade(corpo[:m.start()]) == 0:
            achados.append(_corpo(corpo, m.end()))
    return achados


def _atributos(corpo: str) -> dict[str, str]:
    """Atributos do nível de cima do corpo (chave = valor), com os espaços resumidos."""
    atributos: dict[str, str] = {}
    profundidade = 0
    for linha in corpo.splitlines():
        limpa = _sem_comentario(linha).strip()
        if profundidade == 0:
            m = re.match(r'^([a-z_]+)\s*=\s*(.+)$', limpa)
            if m:
                assert m.group(1) not in atributos, f"atributo repetido: {m.group(1)}"
                atributos[m.group(1)] = " ".join(m.group(2).split())
        sem_textos = _sem_textos(limpa)
        profundidade += sem_textos.count("{") - sem_textos.count("}")
    return atributos


def _lista(valor: str) -> list[str]:
    return json.loads(valor)


def _regras_de_firewall() -> dict[str, str]:
    """Todas as regras de firewall do código principal, de todos os arquivos .tf."""
    regras: dict[str, str] = {}
    for arquivo in sorted(TOFU.glob("*.tf")):
        for rotulos, corpo in _blocos(_texto(arquivo), "resource").items():
            if rotulos[0] == "google_compute_firewall":
                assert rotulos[1] not in regras
                regras[rotulos[1]] = corpo
    return regras


# Bash

def _do_wsl(caminho: str) -> bool:
    """O bash.exe do System32 (ou do Sysnative, ou o atalho do WindowsApps) é o do WSL, não o Git Bash."""
    normal = caminho.replace("/", "\\").lower()
    return any(f"\\{pasta}\\" in normal for pasta in ("system32", "sysnative", "windowsapps"))


def _candidatos_bash(existe=os.path.isfile, achar=shutil.which) -> list[str]:
    """Primeiro o Git Bash nos lugares de costume, depois o bash que o PATH achar."""
    candidatos = [c for c in GIT_BASH if existe(c)]
    achado = achar("bash")
    # No Windows a caixa do nome não conta: bash.EXE e bash.exe são o mesmo arquivo.
    if achado and achado.lower() not in [c.lower() for c in candidatos]:
        candidatos.append(achado)
    return candidatos


def _bash(candidatos: list[str] | None = None) -> str | None:
    """O bash do GNU, ou None (aí os testes que rodam bash são pulados, nunca falham).

    O do WSL nem é chamado: sem distribuição instalada ele falha, e com uma ele rodaria os
    ensaios fora do Windows, com outros caminhos.
    """
    for bash in (_candidatos_bash() if candidatos is None else candidatos):
        if _do_wsl(bash):
            continue
        try:
            r = subprocess.run([bash, "--version"], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=60, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0 and "GNU bash" in r.stdout:
            return bash
    return None


BASH = _bash()
precisa_bash = pytest.mark.skipif(BASH is None, reason="sem bash do GNU")


def _barra(caminho) -> str:
    """Caminho com barras normais (C:/...), que o bash do Git e o Python do Windows entendem."""
    return str(caminho).replace("\\", "/")


# 4 e 5: variável do projeto e regras de firewall

def test_variavel_teste_modulo_ligado_desligada_por_padrao():
    corpo = _blocos(_texto(TOFU / "variaveis.tf"), "variable")[("teste_modulo_ligado",)]
    a = _atributos(corpo)
    assert a["type"] == "bool"
    assert a["default"] == "false"
    assert a["nullable"] == "false"


@pytest.mark.parametrize("recurso", sorted(REGRAS_DO_TESTE))
def test_regras_do_teste_so_com_a_variavel_ligada(recurso):
    nome, destino, porta = REGRAS_DO_TESTE[recurso]
    corpo = _regras_de_firewall()[recurso]
    a = _atributos(corpo)
    assert a["count"] == COUNT_LIGADO
    assert a["name"] == f'"{nome}"'
    assert a["network"] == "google_compute_network.rede.id"
    assert a["direction"] == '"INGRESS"'
    assert a["priority"] == "1000"
    assert _lista(a["source_tags"]) == ["telas"]
    assert _lista(a["target_tags"]) == [destino]
    # Só etiquetas: nenhuma faixa nem conta de serviço abre a regra para outra origem.
    for proibido in ("source_ranges", "source_service_accounts", "target_service_accounts",
                     "destination_ranges", "disabled"):
        assert proibido not in a, proibido
    assert not _sub_blocos(corpo, "deny")
    permite = _sub_blocos(corpo, "allow")
    assert len(permite) == 1
    p = _atributos(permite[0])
    assert p["protocol"] == '"tcp"'
    assert _lista(p["ports"]) == [porta]


def test_nenhuma_regra_liga_caixa_a_leitura():
    regras = _regras_de_firewall()
    assert set(REGRAS_DO_TESTE) <= set(regras)
    for nome, corpo in regras.items():
        a = _atributos(corpo)
        origem = _lista(a.get("source_tags", "[]"))
        alvo = _lista(a.get("target_tags", "[]"))
        etiquetas = set(origem) | set(alvo)
        assert not {"caixa", "leitura"} <= etiquetas, nome
        if etiquetas & {"caixa", "leitura"}:
            # Só as duas regras do teste citam caixa ou leitura, e sempre com origem telas.
            assert nome in REGRAS_DO_TESTE, nome
            assert origem == ["telas"], nome
    # Nenhuma linha de código junta as duas etiquetas, em arquivo nenhum do código principal.
    for arquivo in sorted(list(TOFU.glob("*.tf")) + list(TOFU.glob("*.tfvars"))):
        for linha in _codigo(_texto(arquivo)).splitlines():
            assert not ('"caixa"' in linha and '"leitura"' in linha), (arquivo.name, linha)


def test_nenhuma_entrada_liberada_por_faixa():
    """Nenhuma regra allow de entrada (INGRESS) com source_ranges, em especial 0.0.0.0/0.

    Varre todos os .tf do código principal e das máquinas avulsas. Entrada só se libera por
    etiqueta; faixa de origem só aparece em regra de bloqueio (nega-entrada-internet).
    """
    liberacoes = []
    for pasta in (TOFU, TOFU_MAQUINA):
        for arquivo in sorted(pasta.glob("*.tf")):
            for (tipo, nome), corpo in _blocos(_texto(arquivo), "resource").items():
                if "firewall" not in tipo:
                    continue
                # Só o tipo que esta conferência entende: outro tipo de firewall escaparia dela.
                assert tipo == "google_compute_firewall", (arquivo.name, tipo, nome)
                a = _atributos(corpo)
                # Sem direction, o Google trata a regra como de entrada.
                entrada = a.get("direction", '"INGRESS"') == '"INGRESS"'
                libera = bool(_sub_blocos(corpo, "allow")) or re.search(r'^\s*dynamic\s+"allow"', corpo, re.M)
                if entrada and libera:
                    liberacoes.append(nome)
                    assert "source_ranges" not in a, (arquivo.name, nome, a.get("source_ranges"))
                    assert "0.0.0.0/0" not in _codigo(corpo), (arquivo.name, nome)
    # As três liberações de entrada que existem: telas para modelo, para caixa e para leitura.
    assert sorted(liberacoes) == ["telas_para_caixa", "telas_para_leitura", "telas_para_modelo"]


def test_variavel_desligada_nao_muda_o_resto_do_projeto():
    """A variável só aparece na declaração e nos count das seis peças do teste."""
    usos = []
    for arquivo in sorted(list(TOFU.glob("*.tf")) + list(TOFU.glob("*.tfvars"))):
        for linha in _codigo(_texto(arquivo)).splitlines():
            if "teste_modulo_ligado" in linha:
                usos.append((arquivo.name, " ".join(linha.split())))
    esperado = ([("firewall.tf", f"count = {COUNT_LIGADO}")] * 2
                + [("segredos.tf", f"count = {COUNT_LIGADO}")] * 4
                + [("variaveis.tf", 'variable "teste_modulo_ligado" {')])
    assert sorted(usos) == sorted(esperado)


# 6: API

def test_api_do_secret_manager_no_conjunto_com_abandon():
    texto = _texto(TOFU / "apis.tf")
    m = re.search(r"apis\s*=\s*toset\(\[(.*?)\]\)", _codigo(texto), re.S)
    assert m
    nomes = re.findall(r'"([a-z]+)"', m.group(1))
    assert nomes.count("secretmanager") == 1
    a = _atributos(_blocos(texto, "resource")[("google_project_service", "apis")])
    assert a["for_each"] == "local.apis"
    assert a["deletion_policy"] == '"ABANDON"'
    assert a["disable_on_destroy"] == "false"


# 7: segredos

def test_segredos_so_com_a_variavel_e_so_na_regiao():
    recursos = _blocos(_texto(TOFU / "segredos.tf"), "resource")
    assert sorted({tipo for tipo, _ in recursos}) == [
        "google_secret_manager_secret", "google_secret_manager_secret_iam_member"]
    for rotulos, corpo in recursos.items():
        assert _atributos(corpo)["count"] == COUNT_LIGADO, rotulos

    ids = {}
    for (tipo, nome), corpo in recursos.items():
        if tipo != "google_secret_manager_secret":
            continue
        a = _atributos(corpo)
        ids[nome] = json.loads(a["secret_id"])
        assert a["depends_on"] == "[google_project_service.apis]"
        # Decisão R35: explícito, porque o passo 7 do orquestrador apaga os segredos.
        assert a["deletion_protection"] == "false"
        replicacao = _sub_blocos(corpo, "replication")
        assert len(replicacao) == 1
        assert not _sub_blocos(replicacao[0], "auto")
        gerida = _sub_blocos(replicacao[0], "user_managed")
        assert len(gerida) == 1
        replicas = _sub_blocos(gerida[0], "replicas")
        assert len(replicas) == 1
        assert _atributos(replicas[0]) == {"location": "var.regiao"}
    assert sorted(ids.values()) == SEGREDOS


def test_leitura_dos_segredos_so_para_a_poc_maquina():
    recursos = _blocos(_texto(TOFU / "segredos.tf"), "resource")
    segredos = {nome for tipo, nome in recursos if tipo == "google_secret_manager_secret"}
    lidos = []
    for (tipo, nome), corpo in recursos.items():
        if tipo != "google_secret_manager_secret_iam_member":
            continue
        a = _atributos(corpo)
        assert a["role"] == '"roles/secretmanager.secretAccessor"'
        assert a["member"] == "google_service_account.maquina.member"
        m = re.fullmatch(r"google_secret_manager_secret\.([a-z_]+)\[0\]\.secret_id", a["secret_id"])
        assert m, a["secret_id"]
        assert a["project"] == f"google_secret_manager_secret.{m.group(1)}[0].project"
        lidos.append(m.group(1))
    # Uma permissão por segredo, nem mais nem menos.
    assert sorted(lidos) == sorted(segredos)
    assert len(lidos) == 2
    # A conta citada pelo nome do recurso é a poc-maquina.
    conta = _blocos(_texto(TOFU / "contas.tf"), "resource")[("google_service_account", "maquina")]
    assert _atributos(conta)["account_id"] == '"poc-maquina"'


def test_nenhum_valor_de_segredo_no_codigo():
    arquivos = sorted(list(TOFU.glob("*.tf")) + list(TOFU.glob("*.tfvars")) + list(TOFU_MAQUINA.glob("*.tf")))
    for arquivo in arquivos:
        texto = _texto(arquivo)
        for proibido in ("secret_version", "secret_data", "google_secret_manager_secret_iam_binding",
                         "google_secret_manager_secret_iam_policy"):
            assert proibido not in texto, (arquivo.name, proibido)


# 1 e 2: máquina avulsa

def test_variavel_etiquetas_da_maquina():
    corpo = _blocos(_texto(TOFU_MAQUINA / "variaveis.tf"), "variable")[("etiquetas",)]
    a = _atributos(corpo)
    assert a["type"] == "list(string)"
    assert a["default"] == "[]"
    assert a["nullable"] == "false"
    validacoes = sorted((_atributos(v) for v in _sub_blocos(corpo, "validation")), key=lambda v: v["condition"])
    # A da especificação e a da decisão R35 (no máximo uma etiqueta por máquina).
    assert validacoes == [
        {"condition": 'alltrue([for e in var.etiquetas : contains(["telas", "caixa", "leitura"], e)])',
         "error_message": '"Etiqueta recusada: use só telas, caixa ou leitura."'},
        {"condition": "length(var.etiquetas) <= 1",
         "error_message": '"Etiqueta recusada: no máximo uma etiqueta por máquina (telas, caixa ou leitura)."'},
    ]


def test_maquina_leva_as_etiquetas_da_variavel():
    corpo = _blocos(_texto(TOFU_MAQUINA / "maquina.tf"), "resource")[("google_compute_instance", "maquina")]
    assert _atributos(corpo)["tags"] == "var.etiquetas"
    # Nenhuma etiqueta fixa: "modelo" cortaria o acesso privado ao Google pela modelo-nega-saida.
    for arquivo in sorted(TOFU_MAQUINA.glob("*.tf")):
        assert '"modelo"' not in _codigo(_texto(arquivo)), arquivo.name


# 3: maquina.sh

def _funcao_sh(texto: str, nome: str) -> str:
    m = re.search(r"^" + nome + r"\(\) \{\n.*?^\}\n", texto, re.M | re.S)
    assert m, f"função {nome} não achada"
    return m.group(0)


def _codigo_sh(texto: str) -> str:
    return "\n".join(l for l in texto.splitlines() if not l.lstrip().startswith("#"))


def _conferir(tmp_path: Path, etiquetas: str | None):
    """Roda só a função confere_etiquetas, recortada do maquina.sh, num bash local."""
    funcao = _funcao_sh(_texto(MAQUINA_SH), "confere_etiquetas")
    roteiro = ("set -uo pipefail\nVARS=()\n" + funcao + "confere_etiquetas\n"
               "for arg in ${VARS[@]+\"${VARS[@]}\"}; do printf 'ARG<%s>\\n' \"$arg\"; done\necho FIM\n")
    ensaio = tmp_path / "ensaio.sh"
    ensaio.write_bytes(roteiro.encode("utf-8"))
    # Um arquivo chamado telas na pasta: se o roteiro expandisse curingas, "tel*" viraria "telas".
    (tmp_path / "telas").write_bytes(b"")
    ambiente = {k: v for k, v in os.environ.items() if k != "ETIQUETAS"}
    if etiquetas is not None:
        ambiente["ETIQUETAS"] = etiquetas
    r = subprocess.run([BASH, _barra(ensaio)], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60, stdin=subprocess.DEVNULL, env=ambiente)
    argumentos = re.findall(r"^ARG<(.*)>$", r.stdout, re.M)
    return r, argumentos


@precisa_bash
@pytest.mark.parametrize("etiquetas, esperado", [
    (None, []),
    ("", []),
    ("   ", []),
    ("telas", ["-var", 'etiquetas=["telas"]']),
    ("caixa", ["-var", 'etiquetas=["caixa"]']),
    ("leitura", ["-var", 'etiquetas=["leitura"]']),
    ("  leitura   ", ["-var", 'etiquetas=["leitura"]']),
])
def test_maquina_sh_aceita_as_tres_etiquetas(tmp_path, etiquetas, esperado):
    r, argumentos = _conferir(tmp_path, etiquetas)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "FIM" in r.stdout
    assert argumentos == esperado


@precisa_bash
@pytest.mark.parametrize("etiquetas", [
    "modelo", "Telas", "TELAS", "telas modelo", "telas,caixa", "telas\tcaixa", "telas\ncaixa",
    '["telas"]', 'telas"', "telas'", "*", "tel*", "telas;touch marca", "$(touch marca)", "`touch marca`",
    "caixa\\", "leitura-x", "caixas", "-var",
])
def test_maquina_sh_recusa_etiqueta_fora_da_lista(tmp_path, etiquetas):
    r, argumentos = _conferir(tmp_path, etiquetas)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "RECUSADO" in r.stdout
    assert "telas, caixa" in r.stdout
    # Decisão R35: uma etiqueta só, então a mensagem não fala em lista separada por espaço.
    assert "separad" not in r.stdout
    assert "FIM" not in r.stdout
    assert argumentos == []
    assert not (tmp_path / "marca").exists()


@precisa_bash
@pytest.mark.parametrize("etiquetas", [
    "telas caixa", "  telas   caixa ", "caixa leitura", "leitura caixa", "telas telas", "telas caixa leitura",
])
def test_maquina_sh_recusa_mais_de_uma_etiqueta(tmp_path, etiquetas):
    """Decisão R35: no máximo uma etiqueta por máquina, para nenhuma máquina ser caixa e telas ao mesmo tempo."""
    r, argumentos = _conferir(tmp_path, etiquetas)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "RECUSADO" in r.stdout
    assert "no máximo uma etiqueta" in r.stdout
    assert "FIM" not in r.stdout
    assert argumentos == []


def test_maquina_sh_confere_etiquetas_antes_do_tofu():
    texto = _texto(MAQUINA_SH)
    codigo = _codigo_sh(texto)
    # Sem eval em lugar nenhum do roteiro.
    assert "eval" not in re.findall(r"[A-Za-z_]+", codigo)
    ligar = codigo[codigo.index("\n  ligar)"):codigo.index("\n  desligar)")]
    linhas = [l.strip() for l in ligar.splitlines()]
    i_vars = next(i for i, l in enumerate(linhas) if l.startswith("VARS=("))
    i_conf = next(i for i, l in enumerate(linhas) if l == "confere_etiquetas")
    i_tofu = next(i for i, l in enumerate(linhas) if "tofu_da_maquina" in l)
    assert i_vars < i_conf < i_tofu
    plano = next(l for l in linhas if "tofu_da_maquina plan" in l)
    assert '"${VARS[@]}"' in plano
    # A conferência do plano continua igual.
    assert '"Plan: 1 to add, 0 to change, 0 to destroy.") ;;' in ligar
    # O texto do usuário nunca vira código: a função não usa eval, source nem bash -c.
    funcao = _funcao_sh(texto, "confere_etiquetas")
    for proibido in ("eval", "source", "bash -c", "sh -c", "printf -v"):
        assert proibido not in _codigo_sh(funcao), proibido


def test_maquina_sh_uso_mostra_a_etiquetas():
    linhas = _texto(MAQUINA_SH).splitlines()
    m = re.search(r"sed -n '2,(\d+)p' \"\$0\"", _texto(MAQUINA_SH))
    assert m
    fim = int(m.group(1))
    uso = linhas[1:fim]
    assert all(l.startswith("#") for l in uso)
    etiquetas = [l for l in uso if l.startswith("#   ETIQUETAS")]
    assert len(etiquetas) == 1
    assert "uma só" in etiquetas[0]
    assert "telas, caixa ou leitura" in etiquetas[0]
    # O uso mostrado termina na mesma linha de antes (a primeira das Travas): só ganhou a da ETIQUETAS.
    assert linhas[fim - 1].startswith("# Travas:")


def _run_falso(chamadas: list):
    """Um subprocess.run falso que anota o programa chamado e responde como um bash do GNU."""
    def falso(argumentos, **_):
        chamadas.append(argumentos[0])
        return subprocess.CompletedProcess(argumentos, 0, stdout="GNU bash, version 5.2.37\n", stderr="")
    return falso


@pytest.mark.parametrize("wsl", [
    r"C:\Windows\System32\bash.exe", "c:/windows/system32/BASH.EXE", r"C:\Windows\Sysnative\bash.exe",
    r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\bash.exe",
])
def test_bash_do_wsl_e_pulado_sem_rodar(monkeypatch, wsl):
    chamadas: list = []
    monkeypatch.setattr(subprocess, "run", _run_falso(chamadas))
    assert _bash([wsl]) is None
    assert chamadas == []


def test_bash_prefere_o_git_bash(monkeypatch):
    chamadas: list = []
    monkeypatch.setattr(subprocess, "run", _run_falso(chamadas))
    wsl = r"C:\Windows\System32\bash.exe"
    assert _bash([wsl, GIT_BASH[0]]) == GIT_BASH[0]
    assert chamadas == [GIT_BASH[0]]
    # Os caminhos do Git Bash vêm antes do bash que o PATH achar (que pode ser o do WSL).
    candidatos = _candidatos_bash(existe=lambda c: True, achar=lambda nome: wsl)
    assert candidatos == [*GIT_BASH, wsl]
    assert _candidatos_bash(existe=lambda c: False, achar=lambda nome: None) == []
    # O mesmo Git Bash achado pelo PATH com outra caixa (bash.EXE) não entra duas vezes.
    mesmo = GIT_BASH[0].replace("bash.exe", "bash.EXE")
    assert _candidatos_bash(existe=lambda c: True, achar=lambda nome: mesmo) == list(GIT_BASH)


def test_bash_que_nao_e_do_gnu_e_pulado(monkeypatch):
    def falso(argumentos, **_):
        if argumentos[0] == "quebrado":
            raise OSError("não abre")
        saida = "GNU bash, version 5.2.37\n" if argumentos[0] == "bom" else "outro shell\n"
        return subprocess.CompletedProcess(argumentos, 0, stdout=saida, stderr="")
    monkeypatch.setattr(subprocess, "run", falso)
    assert _bash(["quebrado", "outro"]) is None
    # Um candidato que não abre ou não é do GNU não encerra a busca: o seguinte ainda vale.
    assert _bash(["quebrado", "outro", "bom"]) == "bom"


@precisa_bash
def test_maquina_sh_sem_erro_de_sintaxe():
    r = subprocess.run([BASH, "-n", _barra(MAQUINA_SH)], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60, stdin=subprocess.DEVNULL)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == "", r.stdout + r.stderr


# README

def test_readme_cita_as_pecas_do_teste_do_modulo():
    texto = _texto(POC / "README.md")
    paragrafo = next(p for p in texto.split("\n\n") if p.startswith("A pasta `tofu/` descreve"))
    for trecho in ("telas-para-caixa-8090", "telas-para-leitura-8100", "teste_modulo_ligado", "secretmanager"):
        assert trecho in paragrafo, trecho
    assert "quatro regras de firewall da `rede-poc` e um" not in paragrafo


# Forma dos arquivos

def test_arquivos_tocados_em_lf_e_sem_travessao():
    for arquivo in TOCADOS + [Path(__file__)]:
        dados = arquivo.read_bytes()
        assert b"\r" not in dados, arquivo.name
        assert dados.endswith(b"\n"), arquivo.name
        assert not any(c in dados.decode("utf-8") for c in PROIBIDOS), arquivo.name
    assert _texto(MAQUINA_SH).startswith("#!/usr/bin/env bash\n")
