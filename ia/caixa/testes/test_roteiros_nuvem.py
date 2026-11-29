"""Travas dos roteiros de nuvem das Tarefas 13 e 14 do plano da caixa.

`V-20261124-01-caixa-testes-linux.sh` roda a suíte da caixa no Linux, como root e com o
poppler; `V-20261124-02-caixa-montagem-publicacao.sh` monta a raiz, a imagem e o
manifesto e publica a versão passando pelo teste de saída. Os dois rodam numa máquina da
nuvem, pelo laço de tarefas. Aqui se confere, pelo texto, o que não pode faltar neles e,
com o bash do GNU (o do Git serve), as funções que decidem o resultado: o veredito do
pytest, a leitura das linhas da montagem, o hash fixado e o resultado da publicação.

O `ia.tgz` não leva `infra/`: na nuvem, estes testes são pulados com esse motivo.
"""

import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]
LACO = RAIZ / "infra" / "poc-gcp" / "maquina" / "laco-de-tarefas.sh"
TAREFAS = RAIZ / "infra" / "poc-gcp" / "maquina" / "tarefas"
T13 = TAREFAS / "V-20261124-01-caixa-testes-linux.sh"
T14 = TAREFAS / "V-20261124-02-caixa-montagem-publicacao.sh"
ROTEIROS = [pytest.param(T13, id="tarefa13"), pytest.param(T14, id="tarefa14")]

# O ia.tgz leva dois roteiros de infra/poc-gcp/maquina/ (os do módulo), mas nunca tarefas/.
pytestmark = pytest.mark.skipif(not TAREFAS.is_dir(),
                                reason="os roteiros de nuvem (infra/poc-gcp/maquina/tarefas/) não vêm no ia.tgz")

HEX64 = "a" * 64
OUTRO64 = "b" * 64


def _bash():
    """O bash do GNU, ou None (aí os testes que rodam bash são pulados)."""
    bash = shutil.which("bash")
    if bash is None:
        return None
    try:
        r = subprocess.run([bash, "-c", "bash --version; sha256sum --version"], capture_output=True,
                           timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    saida = r.stdout.decode("utf-8", "replace")
    if r.returncode != 0 or "GNU bash" not in saida or "sha256sum" not in saida:
        return None
    return bash


BASH = _bash()
precisa_bash = pytest.mark.skipif(BASH is None, reason="sem o bash do GNU")


def _barra(caminho) -> str:
    return str(caminho).replace("\\", "/")


def _texto(caminho: Path) -> str:
    return caminho.read_bytes().decode("utf-8")


def _codigo(texto: str) -> str:
    """O texto sem as linhas que são só comentário."""
    return "\n".join(l for l in texto.splitlines() if not l.lstrip().startswith("#"))


def _funcao(texto: str, nome: str) -> str:
    """O corpo da função `nome() {` até a linha `}` que a fecha."""
    achado = re.search(r"^" + re.escape(nome) + r"\(\) \{\n(.*?)^\}$", texto, flags=re.M | re.S)
    assert achado, f"função {nome} não achada"
    return achado.group(1)


def _comando_juntado(codigo: str, trecho: str) -> str:
    """A linha que contém `trecho`, com as linhas de continuação (barra no fim) juntadas."""
    linhas = codigo.splitlines()
    for i, linha in enumerate(linhas):
        if trecho in linha:
            partes = [linha.strip()]
            while partes[-1].endswith("\\"):
                partes[-1] = partes[-1][:-1].strip()
                i += 1
                partes.append(linhas[i].strip())
            return " ".join(partes)
    raise AssertionError(f"comando não achado: {trecho}")


def _rodar(roteiro: Path, programa: str, *argumentos, timeout=60):
    """Carrega o roteiro com source (só define as funções) e roda `programa`."""
    feito = subprocess.run([BASH, "-c", 'source "$ROTEIRO"\n' + programa, "teste", *argumentos],
                           env={**os.environ, "ROTEIRO": _barra(roteiro)},
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    return (feito.returncode, feito.stdout.decode("utf-8", "replace"),
            feito.stderr.decode("utf-8", "replace"))


def _envios(codigo: str) -> list:
    """As cópias (`copiar_no_deposito`) cujo destino, o último argumento entre aspas, é o depósito."""
    envios = []
    for linha in codigo.splitlines():
        if re.search(r"(^|\|\s*|\bif\s+)copiar_no_deposito\s", linha.strip()):
            comando = _comando_juntado(codigo, linha.strip())
            argumentos = comando.split("copiar_no_deposito", 1)[1].split("||")[0].split("; then")[0]
            ultimo = re.findall(r'"[^"]*"', argumentos)[-1]
            if ultimo.startswith('"$DEPOSITO/'):
                envios.append((ultimo, comando))
    return envios


def _gravar(pasta: Path, nome: str, texto: str) -> str:
    caminho = pasta / nome
    caminho.write_bytes(texto.encode("utf-8"))
    return _barra(caminho)


# Os dois roteiros


@pytest.mark.parametrize("roteiro", ROTEIROS)
def test_existe_com_lf_sem_travessao_e_bash(roteiro):
    dados = roteiro.read_bytes()
    assert b"\r" not in dados
    texto = dados.decode("utf-8")
    assert not any(chr(c) in texto for c in range(0x2012, 0x2016))
    assert texto.startswith("#!/bin/bash\n") and texto.endswith("\n")


@precisa_bash
@pytest.mark.parametrize("roteiro", ROTEIROS)
def test_bash_n_sem_saida(roteiro):
    feito = subprocess.run([BASH, "-n", _barra(roteiro)], capture_output=True, timeout=60,
                           stdin=subprocess.DEVNULL)
    assert (feito.returncode, feito.stdout, feito.stderr) == (0, b"", b"")


@pytest.mark.parametrize("roteiro", ROTEIROS)
def test_tarefa_e_o_nome_do_arquivo(roteiro):
    assert re.search(r'^TAREFA="' + re.escape(roteiro.stem) + r'"$', _texto(roteiro), flags=re.M)


@pytest.mark.parametrize("roteiro", ROTEIROS)
def test_path_inclui_snap_bin(roteiro):
    codigo = _codigo(_texto(roteiro))
    linhas = [l for l in codigo.splitlines() if re.search(r"(?<![A-Za-z_])PATH=", l)]
    assert linhas, "o roteiro precisa fixar o PATH"
    for linha in linhas:
        assert "/snap/bin" in linha, linha


@pytest.mark.parametrize("roteiro", ROTEIROS)
def test_nao_liga_nat_nem_cria_maquina(roteiro):
    codigo = _codigo(_texto(roteiro))
    proibido = re.compile(r"gcloud\s+compute|maquina\.sh|\btofu|\bnats?\b|routers?\b|--privileged|"
                          r"ip_masquerade|ligar-maquina|desligar-maquina", re.I)
    assert not proibido.search(codigo), proibido.search(codigo).group(0)
    # O gcloud (como comando) só copia e lista no depósito.
    comandos = list(re.finditer(r"(?:^|[\s;|&(])gcloud(\s.*)", codigo, flags=re.M))
    assert comandos
    for achado in comandos:
        assert re.match(r"\s+storage\s+(cp|ls)\b", achado.group(1)), achado.group(0)


@pytest.mark.parametrize("roteiro", ROTEIROS)
def test_gcloud_nao_esconde_o_erro(roteiro):
    texto = _texto(roteiro)
    codigo = _codigo(texto)
    # O único "gcloud storage cp" é o de copiar_no_deposito; nenhum gcloud joga o erro fora.
    assert codigo.count("gcloud storage cp") == 1
    assert 'if erro="$(gcloud storage cp "$@" 2>&1 >/dev/null)"; then' in _funcao(texto, "copiar_no_deposito")
    for achado in re.finditer(r"(?:^|[\s;|&(])gcloud\s.*", codigo, flags=re.M):
        assert "2>/dev/null" not in achado.group(0) and ">/dev/null 2>&1" not in achado.group(0), achado.group(0)
    # Toda cópia que falha diz a última linha do erro.
    chamadas = [l.strip() for l in codigo.splitlines()
                if re.search(r"(^|\|\s*|\bif\s+)copiar_no_deposito\s", l.strip())]
    assert chamadas
    for chamada in chamadas:
        comando = _comando_juntado(codigo, chamada)
        if comando.startswith("if "):
            corpo = codigo[codigo.index(chamada):]
            corpo = corpo[:corpo.index("\n  fi")]
            assert "${ERRO_DO_GCLOUD" in corpo.split("else", 1)[1], comando
        else:
            assert "|| parar" in comando and "${ERRO_DO_GCLOUD" in comando, comando


@precisa_bash
@pytest.mark.parametrize("roteiro", ROTEIROS)
def test_copiar_no_deposito_guarda_a_ultima_linha_do_erro(roteiro):
    falha = ('gcloud() { echo "Copying file..."; echo "aviso qualquer" >&2; '
             'echo "ERROR: (gcloud.storage.cp) [403] sem permissão em gs://x" >&2; echo >&2; return 1; }\n'
             'copiar_no_deposito "gs://x/a" "/tmp/b"; echo "rc=$? [$ERRO_DO_GCLOUD]"')
    rc, saida, erros = _rodar(roteiro, falha)
    assert (rc, erros, saida) == (0, "", "rc=1 [ERROR: (gcloud.storage.cp) [403] sem permissão em gs://x]\n")
    certo = ('gcloud() { echo "Copying file..."; echo "progresso" >&2; return 0; }\n'
             'ERRO_DO_GCLOUD=velho; copiar_no_deposito "gs://x/a" "/tmp/b"; echo "rc=$? [$ERRO_DO_GCLOUD]"')
    rc, saida, erros = _rodar(roteiro, certo)
    assert (rc, erros, saida) == (0, "", "rc=0 []\n")


@pytest.mark.parametrize("roteiro", ROTEIROS)
def test_sem_segredo_nem_codigo_de_acesso(roteiro):
    codigo = _codigo(_texto(roteiro))
    proibido = re.compile(r"CAIXA_CODIGO|bearer|authorization|token|secrets|senha|credential|"
                          r"\.ssh|computeMetadata|service-accounts", re.I)
    assert not proibido.search(codigo), proibido.search(codigo).group(0)


@pytest.mark.parametrize("roteiro", ROTEIROS)
def test_toda_parada_imprime_parado_e_sai_com_1(roteiro):
    texto = _texto(roteiro)
    corpo = [l.strip() for l in _codigo(_funcao(texto, "parar")).strip().splitlines()]
    assert corpo[-2:] == ['echo "PARADO: $*"', "exit 1"]
    if roteiro == T13:
        assert corpo == ['echo "PARADO: $*"', "exit 1"]
    else:
        # Na Tarefa 14, antes do PARADO, a linha RESULTADO, quando o principal a armou.
        assert corpo[:-2] == ['if [ -n "${PUBLICADA_NA_PARADA:-}" ]; then',
                              'echo "RESULTADO MONTAGEM E PUBLICAÇÃO: versao=${VERSAO:-desconhecida} '
                              'publicada=$PUBLICADA_NA_PARADA"', "fi"]
    codigo = _codigo(texto)
    # O único exit do roteiro é o do parar; o resto devolve o código pelo principal (o
    # sys.exit dos trechos em Python não conta).
    assert len(re.findall(r"(?<![.\w])exit\b", codigo)) == 1
    assert codigo.rstrip().endswith('if [ "${BASH_SOURCE[0]}" = "$0" ]; then\n  principal "$@"\nfi')


@pytest.mark.parametrize("roteiro", ROTEIROS)
def test_tar_abre_sem_dono_nem_modo_do_arquivo(roteiro):
    codigo = _codigo(_texto(roteiro))
    extracoes = [_comando_juntado(codigo, l.strip()) for l in codigo.splitlines()
                 if re.search(r"\btar\s+-x", l)]
    assert extracoes
    for comando in extracoes:
        assert "--no-same-owner" in comando and "--no-same-permissions" in comando, comando
    assert re.search(r"chmod -R go-w", codigo)
    assert re.search(r"^umask 022$", codigo, flags=re.M)


@pytest.mark.parametrize("roteiro", ROTEIROS)
def test_exige_root(roteiro):
    assert re.search(r'\[ "\$\(id -u\)" = 0 \] \|\| parar "precisa rodar como root"', _texto(roteiro))


# Tarefa 13: a suíte no Linux


def test_t13_pytest_como_pedido():
    texto = _texto(T13)
    codigo = _codigo(texto)
    assert re.search(r"^BASE=/opt/caixa-testes$", codigo, flags=re.M)
    assert re.search(r"^PY310=\$BASE/py310$", codigo, flags=re.M)
    # R44: tudo menos ia/leitura, que roda no próprio contêiner (numpy e cv2).
    assert re.search(r"^ALVOS_DO_PYTEST=\(ia/caixa ia/comum ia/contrato ia/modulo ia/simulador\)$", codigo,
                     flags=re.M)
    assert re.search(r"^LAUDOS_FICTICIOS=poc/laudos-sinteticos/lote_nunca_visto_2/laudos$", codigo, flags=re.M)
    assert '[ "$laudos" -ge 3 ] || parar' in codigo
    assert re.search(r"^EXTRAS_DO_PACOTE=\(poc/testes/lotes/L-20261121-04\.json "
                     r"infra/poc-gcp/maquina/empacotar-modulo\.sh\n  infra/poc-gcp/maquina/montar-imagem-modulo\.sh "
                     r"docs/simulador\.html\)$", codigo, flags=re.M)
    assert 'ia/simulador/__init__.py "${EXTRAS_DO_PACOTE[@]}"; do' in codigo
    # Na suíte, o código é o testado: o \r só é avisado, nunca tirado.
    assert "sed -i" not in codigo
    comando = _comando_juntado(codigo, "-m pytest")
    assert re.search(r'PYTHONPATH="\$PY310" timeout -k 30 "\$PRAZO_DO_PYTEST_S" python3 -X utf8 -m pytest '
                     r'"\$\{ALVOS_DO_PYTEST\[@\]\}" -q -p no:cacheprovider -rs', comando), comando
    assert 'cd "$REPO"' in comando
    assert re.search(r'python3 -m zipfile -e "\$roda" "\$PY310/"', codigo)
    assert '"$DEPOSITO/codigo/caixa-v1/ia.tgz"' in codigo
    assert '"$DEPOSITO/artefatos/caixa/rodas-py310/*"' in codigo
    assert "ia/comum/pontos.py" in codigo


def test_t13_fixa_as_versoes_das_rodas_e_do_python():
    codigo = _codigo(_texto(T13))
    assert re.search(r'^PACOTES_FIXADOS="pytest=9\.0\.2 pypdf=6\.11\.0 cryptography=50\.0\.0 PIL=12\.1\.1 '
                     r'pymupdf=1\.27\.2"$', codigo, flags=re.M)
    assert '"$PY310" $PACOTES_FIXADOS 2>&1)"' in codigo
    assert re.search(r"3\\\.10\\\.", codigo), "precisa exigir o Python 3.10"


def test_t13_amostra_do_pdfinfo():
    codigo = _codigo(_texto(T13))
    assert "pdf_simples(1, rotacao=90)" in codigo
    assert re.search(r'pdfinfo -box -f 1 -l 1 "\$SAIDA/girada-90\.pdf" > "\$SAIDA/pdfinfo-amostra\.txt"', codigo)


def test_t13_so_envia_os_dois_arquivos_para_saidas():
    envios = _envios(_codigo(_texto(T13)))
    assert [destino for destino, _ in envios] == ['"$DEPOSITO/saidas/caixa/$TAREFA/"']
    assert '"$SAIDA/pytest.log" "$SAIDA/pdfinfo-amostra.txt" "$DEPOSITO/saidas/caixa/$TAREFA/"' in envios[0][1]


PULOS_PERMITIDOS = [
    "requer /dev/kvm",
    "o registro da medida (poc/testes/caixa/V-20261123-03) não vem no ia.tgz",
    "caminho com letra de unidade só no Windows",
    "como root, a permissão do arquivo não barra a escrita",
    "os roteiros de nuvem (infra/poc-gcp/maquina/tarefas/) não vêm no ia.tgz",
]


def test_t13_lista_permitida_de_pulos():
    codigo = _codigo(_texto(T13))
    achado = re.search(r"^PULOS_PERMITIDOS=\(\n(.*?)\n\)$", codigo, flags=re.M | re.S)
    assert achado, "falta a lista PULOS_PERMITIDOS"
    assert [l.strip()[1:-1] for l in achado.group(1).splitlines()] == PULOS_PERMITIDOS
    assert "PULOS_QUE_REPROVAM" not in codigo
    # Cada motivo permitido existe, igual, nos testes de agora (o último é o deste arquivo).
    fontes = "".join(p.read_text(encoding="utf-8") for p in sorted((RAIZ / "ia").glob("*/testes/*.py"))
                     if p.name != Path(__file__).name)
    for motivo in PULOS_PERMITIDOS[:-1]:
        assert '"' + motivo + '"' in fontes, motivo
    assert 'reason="' + PULOS_PERMITIDOS[-1] + '")' in _texto(Path(__file__))


RESUMO_OK = "1300 passed, 2 skipped in 400.00s"
PULO_KVM = "SKIPPED [1] ia/caixa/testes/test_x.py:10: requer /dev/kvm\n"
PULO_ROOT_PROPRIO = ("SKIPPED [1] ia/caixa/testes/test_sonda.py:785: como root, a permissão do arquivo "
                     "não barra a escrita\n")


@precisa_bash
@pytest.mark.parametrize("log, codigo, esperado, trechos", [
    pytest.param("....\n" + PULO_KVM + PULO_ROOT_PROPRIO + RESUMO_OK + "\n", 0, 0,
                 ["RESULTADO TESTES LINUX: " + RESUMO_OK, "APROVADO: "], id="aprovado"),
    pytest.param(PULO_KVM + "SKIPPED [3] ia/caixa/testes/test_montagem.py:20: requer Linux\n" + RESUMO_OK + "\n",
                 0, 1, ["RESULTADO TESTES LINUX: " + RESUMO_OK, "PARADO: reprovado: ", "3 pulados"],
                 id="requer_linux"),
    pytest.param("SKIPPED [2] ia/caixa/testes/test_dentro_poppler.py:30: requer o poppler (pdfinfo e "
                 "pdftoppm no PATH)\n" + RESUMO_OK + "\n", 0, 1, ["PARADO: reprovado: ", "2 pulados"],
                 id="requer_poppler"),
    pytest.param("SKIPPED [1] ia/caixa/testes/test_publicar.py:40: requer root\n"
                 "SKIPPED [4] ia/caixa/testes/test_manifesto.py:50: requer root\n" + RESUMO_OK + "\n",
                 0, 1, ["PARADO: reprovado: ", "5 pulados"], id="requer_root"),
    pytest.param("1 failed, 1299 passed in 400.00s\n", 1, 1,
                 ["RESULTADO TESTES LINUX: 1 failed, 1299 passed in 400.00s", "PARADO: reprovado: "],
                 id="falha"),
    pytest.param("1299 passed, 2 errors in 400.00s\n", 0, 1, ["PARADO: reprovado: ", "falha ou erro"],
                 id="erro_com_codigo_0"),
    pytest.param("!!!! Interrupted: 1 error during collection !!!!\n1 error in 0.50s\n", 2, 1,
                 ["RESULTADO TESTES LINUX: 1 error in 0.50s", "o pytest saiu com 2"], id="coleta"),
    pytest.param("...." + RESUMO_OK + "\n", 124, 1, ["o pytest saiu com 124"], id="prazo"),
    pytest.param("no tests ran in 0.01s\n", 5, 1, ["nenhum teste passou"], id="nada_rodou"),
    pytest.param("", 0, 1, ["RESULTADO TESTES LINUX: sem saída", "PARADO: reprovado: "], id="vazio"),
    pytest.param("SKIPPED [1] ia/x.py:1: requer rootless\n" + RESUMO_OK + "\n", 0, 1, ["PARADO: reprovado: "],
                 id="motivo_parecido_reprova"),
    pytest.param("SKIPPED [1] ia/caixa/testes/test_executor.py:911: requer /usr/bin/unshare\n" + RESUMO_OK + "\n",
                 0, 1, ["PARADO: reprovado: ", "1 pulados"], id="sem_unshare"),
    pytest.param("SKIPPED [2] ia/caixa/testes/test_montagem.py:309: o sistema de arquivos do /tmp não guarda o "
                 "bit setuid\n" + RESUMO_OK + "\n", 0, 1, ["PARADO: reprovado: ", "2 pulados"], id="tmp_sem_setuid"),
    pytest.param("SKIPPED [1] ia/caixa/testes/test_saida.py:311: sistema sem O_NOFOLLOW\n" + RESUMO_OK + "\n",
                 0, 1, ["PARADO: reprovado: "], id="sem_o_nofollow"),
    pytest.param("SKIPPED [1] ia/x.py:1: requer /dev/kvm e mais\n" + RESUMO_OK + "\n", 0, 1,
                 ["PARADO: reprovado: "], id="permitido_com_sobra_reprova"),
    pytest.param("".join(f"SKIPPED [1] ia/x.py:{n}: {m}\n" for n, m in enumerate(PULOS_PERMITIDOS)) + RESUMO_OK
                 + "\n", 0, 0, ["APROVADO: "], id="todos_os_permitidos"),
    pytest.param("SKIPPED [12] ia/modulo/testes/test_guarda.py:17: requer cryptography\n" + RESUMO_OK + "\n",
                 0, 1, ["PARADO: reprovado: ", "12 pulados"], id="requer_cryptography"),
    pytest.param("SKIPPED [6] ia/modulo/testes/conftest.py:141: requer laudos fictícios do repositório\n"
                 + RESUMO_OK + "\n", 0, 1, ["PARADO: reprovado: ", "6 pulados"], id="requer_laudos"),
    pytest.param("SKIPPED [1] ia/modulo/testes/test_imagens.py:136: could not import 'PIL': No module named "
                 "'PIL'\n" + RESUMO_OK + "\n", 0, 1, ["PARADO: reprovado: ", "1 pulados"], id="sem_pacote"),
    pytest.param("SKIPPED [1] ia/modulo/testes/test_conteiner.py:129: sem bash do GNU\n" + RESUMO_OK + "\n",
                 0, 1, ["PARADO: reprovado: "], id="sem_bash_reprova"),
])
def test_t13_veredito(tmp_path, log, codigo, esperado, trechos):
    arquivo = _gravar(tmp_path, "pytest.log", log)
    rc, saida, erros = _rodar(T13, 'veredito_do_pytest "$1" "$2"; echo "rc=$?"', arquivo, str(codigo))
    assert erros == ""
    linhas = saida.splitlines()
    assert linhas[-1] == f"rc={esperado}", saida
    for trecho in trechos:
        assert trecho in saida, (trecho, saida)
    assert linhas[0].startswith("RESULTADO TESTES LINUX: ")
    # A última linha antes do código é o veredito: APROVADO ou PARADO.
    assert linhas[-2].startswith("APROVADO: " if esperado == 0 else "PARADO: reprovado: ")


@precisa_bash
@pytest.mark.parametrize("nomes, para", [
    pytest.param(["pytest-9.0.2-py3-none-any.whl", "pypdf-6.11.0-py3-none-any.whl",
                  "typing_extensions-4.16.0-py3-none-any.whl"], None, id="uma_de_cada"),
    pytest.param(["pytest-9.0.2-py3-none-any.whl", "pytest-8.4.0-py3-none-any.whl"], "pytest", id="duas_do_pytest"),
    pytest.param(["Pillow-12.0.0-cp310-cp310-manylinux_2_28_x86_64.whl",
                  "pillow-12.1.1-cp310-cp310-manylinux_2_28_x86_64.whl"], "pillow", id="maiuscula_conta"),
    pytest.param(["typing.extensions-4.1.0-py3-none-any.whl", "typing_extensions-4.16.0-py3-none-any.whl"],
                 "typing_extensions", id="ponto_e_sublinhado"),
])
def test_t13_rodas_sem_versao_repetida(tmp_path, nomes, para):
    caminhos = []
    for nome in nomes:
        (tmp_path / nome).write_bytes(b"")
        caminhos.append(_barra(tmp_path / nome))
    rc, saida, _ = _rodar(T13, 'conferir_rodas_unicas "$@"; echo "seguiu"', *caminhos)
    if para is None:
        assert (rc, saida) == (0, "seguiu\n")
    else:
        assert rc == 1 and saida.splitlines()[-1].startswith(f"PARADO: duas rodas de {para} "), saida


def test_t13_confere_as_rodas_antes_de_abrir():
    corpo = _funcao(_texto(T13), "trazer_rodas")
    assert corpo.index('conferir_rodas_unicas "${rodas[@]}"') < corpo.index("python3 -m zipfile -e")


@precisa_bash
def test_t13_resumo_dos_pulos(tmp_path):
    arquivo = _gravar(tmp_path, "pytest.log", PULO_KVM + "SKIPPED [2] a.py:1: requer root\n"
                      "SKIPPED [3] b.py:2: requer root\n" + PULO_ROOT_PROPRIO + RESUMO_OK + "\n")
    rc, saida, erros = _rodar(T13, 'resumir_pulos "$1"', arquivo)
    assert (rc, erros) == (0, "")
    assert saida.splitlines() == [
        "PULADOS 1: como root, a permissão do arquivo não barra a escrita",
        "PULADOS 1: requer /dev/kvm",
        "PULADOS 5: requer root",
    ]


# Tarefa 14: montagem e publicação


# A ordem do passo 1 da tarefa; a prova de carga do hospedeiro.tar entra antes de marcar a
# imagem, para uma versão que não carrega numa máquina nova nunca chegar ao publicar.sh.
ORDEM_DA_T14 = ["conferir_maquina", "preparar_pastas", "trazer_codigo", "ler_fixadas",
                "trazer_e_conferir_binarios", "montar_raiz", "montar_hospedeiro", "gerar_o_manifesto",
                "mover_para_versoes", "provar_carga", "marcar_imagem", "controle_positivo",
                "carregar_perfil_da_versao", "rodar_publicar", "resultado_da_publicacao", "resumir_sonda",
                "enviar_versao"]


def test_t14_ordem_dos_passos_e_envio_so_publicada():
    corpo = _funcao(_texto(T14), "principal")
    chamadas = [l.strip().split()[0] for l in corpo.splitlines()
                if l.strip() and l.strip().split()[0] in ORDEM_DA_T14]
    assert chamadas == ORDEM_DA_T14
    trava = corpo.index('if [ "$PUBLICADA" != sim ]; then')
    bloco = corpo[trava:corpo.index("\n  fi\n", trava)]
    assert [l.strip() for l in bloco.splitlines()[1:]] == ["diagnosticar_aborto",
                                                          'parar "publicação abortada: $MOTIVO"']
    assert trava < corpo.index("enviar_versao")
    # A linha RESULTADO de uma parada: "não" desde o começo, "sim" só depois da trava.
    assert corpo.index("PUBLICADA_NA_PARADA=não") < corpo.index("conferir_maquina")
    assert trava < corpo.index("PUBLICADA_NA_PARADA=sim") < corpo.index("enviar_versao")
    assert corpo.rstrip().splitlines()[-1].strip() == (
        'echo "RESULTADO MONTAGEM E PUBLICAÇÃO: versao=$VERSAO publicada=sim"')


def test_t14_quatro_hashes_de_versoes_fixadas():
    texto = _texto(T14)
    codigo = _codigo(texto)
    assert 'FIXADAS_JSON="$REPO/ia/caixa/montagem/versoes_fixadas.json"' in codigo
    leitura = _funcao(texto, "ler_fixadas")
    assert "ler_fixadas" in leitura and "conferir_contra_a_partida" in leitura
    conferir = _funcao(texto, "conferir_hash")
    assert 'parar "hash $nome: esperado ${FIXADA[$nome]}, obtido $obtido"' in conferir
    assert 'parar "hash $nome: sem valor fixado"' in conferir
    binarios = _funcao(texto, "trazer_e_conferir_binarios")
    for nome in ("pacote_firecracker", "nucleo", "firecracker", "jailer"):
        assert re.search(r"conferir_hash " + nome + r' "', binarios), nome
    # O pacote e o núcleo são conferidos antes de qualquer extração.
    assert binarios.index("conferir_hash nucleo") < binarios.index("tar -x")
    assert binarios.index("conferir_hash pacote_firecracker") < binarios.index("tar -x")


def test_t14_manifesto_com_as_linhas_da_montagem():
    texto = _texto(T14)
    comando = _comando_juntado(_codigo(texto), "-m ia.caixa.montagem.gerar_manifesto")
    for parte in ('--pasta "$NOVA"', '--fixadas "$FIXADAS_JSON"', '--imagem "$IMAGEM"',
                  '--poppler "$POPPLER"', '--python "$PYTHON"', '--dentro-sha "$DENTRO_SHA"',
                  '--init-sha "$INIT_SHA"'):
        assert parte in comando, parte
    assert "RAIZ PROGRAMAS dentro_sha256=" in _funcao(texto, "ler_saida_da_raiz")
    assert 'cat -- "$NOVA/manifesto.json"' in _funcao(texto, "gerar_o_manifesto")


def test_t14_roteiros_da_montagem_e_publicar():
    codigo = _codigo(_texto(T14))
    assert re.search(r'^NOVA=\$BASE/montagem/nova$', codigo, flags=re.M)
    assert re.search(r'^BASE=/opt/caixa$', codigo, flags=re.M)
    assert 'bash "$REPO/ia/caixa/montagem/$roteiro" "$NOVA" "$REPO"' in codigo
    assert 'bash "$REPO/ia/caixa/montagem/publicar.sh" "$DIR"' in codigo
    assert 'mv -T -- "$NOVA" "$DIR"' in codigo
    assert 'docker tag "$IMAGEM" "caixa-hospedeiro:$VERSAO"' in codigo
    assert 'apparmor_parser -r "$DIR/apparmor-caixa"' in codigo
    assert "unset ALVO_EXTRA" in codigo
    carga = _funcao(_texto(T14), "provar_carga")
    assert carga.index('docker image rm -f "$IMAGEM"') < carga.index('docker load -i "$DIR/hospedeiro.tar"')
    assert carga.rstrip().endswith("CARGA hospedeiro.tar: o docker load trouxe a imagem do manifesto ($IMAGEM)\"")


def test_t14_so_envia_a_versao():
    destinos = [destino for destino, _ in _envios(_codigo(_texto(T14)))]
    assert destinos == ['"$DEPOSITO/artefatos/caixa/versoes/$VERSAO/"',
                        '"$DEPOSITO/artefatos/caixa/versoes/ultima-publicada.txt"']
    envio = _funcao(_texto(T14), "enviar_versao")
    assert envio.index("versoes/$VERSAO/") < envio.index("ultima-publicada.txt")


@precisa_bash
def test_t14_ler_saida_da_raiz(tmp_path):
    saida_da_raiz = ("== copiando\nFONTES 12 MB: /usr/share/fonts\n"
                     f"RAIZ PROGRAMAS dentro_sha256={HEX64} init_sha256={OUTRO64}\n"
                     f"RAIZ sha256={HEX64} bytes=123456 arquivos=789 poppler=22.02.0 python=3.10.12\n")
    arquivo = _gravar(tmp_path, "raiz.txt", saida_da_raiz)
    rc, saida, erros = _rodar(T14, 'ler_saida_da_raiz "$1"; echo "$DENTRO_SHA $INIT_SHA $POPPLER $PYTHON '
                              '$RAIZ_BYTES"', arquivo)
    assert (rc, erros) == (0, "")
    assert saida.splitlines()[-1] == f"{HEX64} {OUTRO64} 22.02.0 3.10.12 123456"


@precisa_bash
@pytest.mark.parametrize("texto", [
    pytest.param(f"RAIZ sha256={HEX64} bytes=1 arquivos=1 poppler=22.02.0 python=3.10.12\n", id="sem_programas"),
    pytest.param(f"RAIZ PROGRAMAS dentro_sha256={HEX64} init_sha256={OUTRO64}\n"
                 f"RAIZ PROGRAMAS dentro_sha256={HEX64} init_sha256={OUTRO64}\n"
                 f"RAIZ sha256={HEX64} bytes=1 arquivos=1 poppler=22.02.0 python=3.10.12\n", id="duas_programas"),
    pytest.param(f"RAIZ PROGRAMAS dentro_sha256={HEX64[:63]} init_sha256={OUTRO64}\n"
                 f"RAIZ sha256={HEX64} bytes=1 arquivos=1 poppler=22.02.0 python=3.10.12\n", id="hash_curto"),
    pytest.param(f"RAIZ PROGRAMAS dentro_sha256={HEX64} init_sha256={OUTRO64}\n"
                 f"RAIZ sha256={HEX64} bytes=1 arquivos=1 poppler=22.02.0 python=3.10.12\nmais uma linha\n",
                 id="raiz_nao_e_a_ultima"),
    pytest.param(f"RAIZ PROGRAMAS dentro_sha256={HEX64} init_sha256={OUTRO64}\n"
                 f"RAIZ sha256={HEX64} bytes=1 arquivos=1 poppler=22 02 python=3.10.12\n", id="poppler_com_espaco"),
])
def test_t14_ler_saida_da_raiz_recusa(tmp_path, texto):
    arquivo = _gravar(tmp_path, "raiz.txt", texto)
    rc, saida, _ = _rodar(T14, 'ler_saida_da_raiz "$1"; echo "não parou"', arquivo)
    assert rc == 1 and saida.splitlines()[-1].startswith("PARADO: "), saida


@precisa_bash
def test_t14_ler_imagem(tmp_path):
    ok = _gravar(tmp_path, "ok.txt", f"== imagem\nIMAGEM id=sha256:{HEX64}\n\n")
    rc, saida, _ = _rodar(T14, 'ler_imagem "$1"; echo "$IMAGEM"', ok)
    assert (rc, saida.splitlines()[-1]) == (0, f"sha256:{HEX64}")
    ruim = _gravar(tmp_path, "ruim.txt", f"IMAGEM id=sha256:{HEX64}\nPARADO: docker save falhou\n")
    rc, saida, _ = _rodar(T14, 'ler_imagem "$1"; echo "não parou"', ruim)
    assert rc == 1 and saida.splitlines()[-1].startswith("PARADO: ")


VERSAO = "0123456789abcdef"


@precisa_bash
@pytest.mark.parametrize("texto, codigo, publicada, motivo", [
    pytest.param("SONDA RESULTADO: aprovada\nPUBLICADA " + VERSAO + "\n", 0, "sim", "", id="publicada"),
    pytest.param("SONDA interfaces conseguiu=sim detalhe=lo,tunl0\nSONDA RESULTADO: reprovada interfaces "
                 "conseguiu\nPUBLICAÇÃO ABORTADA: interfaces conseguiu\nPERFIL caixa-jailer não restaurado\n",
                 1, "não", "interfaces conseguiu", id="abortada"),
    pytest.param("PUBLICADA " + VERSAO + "\n", 1, "não", "publicar.sh saiu com 1", id="codigo_diferente_de_0"),
    pytest.param("SONDA RESULTADO: aprovada\n", 0, "não", "sem a linha PUBLICADA", id="sem_linha"),
    pytest.param("PUBLICADA fedcba9876543210\n", 0, "não", "sem a linha PUBLICADA", id="outra_versao"),
    pytest.param("PUBLICADA " + VERSAO + " e mais\n", 0, "não", "sem a linha PUBLICADA", id="linha_com_sobra"),
])
def test_t14_resultado_da_publicacao(tmp_path, texto, codigo, publicada, motivo):
    arquivo = _gravar(tmp_path, "publicar.txt", texto)
    rc, saida, erros = _rodar(T14, 'resultado_da_publicacao "$1" "$2" "$3"; echo "[$PUBLICADA] [$MOTIVO]"',
                              arquivo, str(codigo), VERSAO)
    assert (rc, erros) == (0, "")
    ultima = saida.splitlines()[-1]
    assert ultima.startswith(f"[{publicada}] [") and motivo in ultima, ultima
    if publicada == "sim":
        assert ultima == "[sim] []"


@precisa_bash
def test_t14_conferir_hash(tmp_path):
    arquivo = _gravar(tmp_path, "vmlinux", "núcleo de mentira\n")
    certo = hashlib.sha256("núcleo de mentira\n".encode("utf-8")).hexdigest()
    rc, saida, _ = _rodar(T14, 'FIXADA[nucleo]="$2"; conferir_hash nucleo "$1"; echo "seguiu"', arquivo, certo)
    assert rc == 0 and saida.splitlines() == [f"sha256 nucleo vmlinux {certo}", "seguiu"]
    rc, saida, _ = _rodar(T14, 'FIXADA[nucleo]="$2"; conferir_hash nucleo "$1"; echo "seguiu"', arquivo, HEX64)
    assert rc == 1
    assert saida.splitlines()[-1] == f"PARADO: hash nucleo: esperado {HEX64}, obtido {certo}"


@precisa_bash
def test_t14_resumo_da_sonda(tmp_path):
    linhas = [f"SONDA {n} conseguiu=não detalhe=ENETUNREACH" for n in
              ("interfaces", "conectar_tcp", "enviar_udp", "resolver_nome", "metadados", "conectar_vsock",
               "escrever_raiz", "remontar_raiz", "escrever_disco_raiz", "escrever_disco_entrada")]
    arquivo = _gravar(tmp_path, "publicar.txt", "\n".join(linhas) + "\nSONDA RESULTADO: aprovada\n")
    rc, saida, _ = _rodar(T14, 'resumir_sonda "$1"', arquivo)
    assert (rc, saida.splitlines()) == (0, ["SONDA RESUMO: conseguiu=não em 10, conseguiu=sim em 0 "
                                            "(esperado: 10 e 0)"])
    linhas[0] = "SONDA interfaces conseguiu=sim detalhe=lo,tunl0,sit0"
    arquivo = _gravar(tmp_path, "publicar2.txt", "\n".join(linhas) + "\n")
    rc, saida, _ = _rodar(T14, 'resumir_sonda "$1"', arquivo)
    assert rc == 0 and "conseguiu=não em 9, conseguiu=sim em 1" in saida
    assert "AVISO: a tentativa interfaces viu interfaces além de lo" in saida


@precisa_bash
@pytest.mark.parametrize("antes, esperado", [
    pytest.param("", ["PARADO: hash nucleo: x"], id="sem_principal"),
    pytest.param("PUBLICADA_NA_PARADA=não", ["RESULTADO MONTAGEM E PUBLICAÇÃO: versao=desconhecida publicada=não",
                                             "PARADO: hash nucleo: x"], id="antes_da_versao"),
    pytest.param("PUBLICADA_NA_PARADA=não; VERSAO=0123456789abcdef",
                 ["RESULTADO MONTAGEM E PUBLICAÇÃO: versao=0123456789abcdef publicada=não",
                  "PARADO: hash nucleo: x"], id="com_a_versao"),
    pytest.param("PUBLICADA_NA_PARADA=sim; VERSAO=0123456789abcdef",
                 ["RESULTADO MONTAGEM E PUBLICAÇÃO: versao=0123456789abcdef publicada=sim",
                  "PARADO: hash nucleo: x"], id="depois_de_publicada"),
])
def test_t14_parada_imprime_o_resultado(antes, esperado):
    rc, saida, erros = _rodar(T14, antes + '\nparar "hash nucleo: x"; echo "não parou"')
    assert (rc, erros, saida.splitlines()) == (1, "", esperado)


def test_t14_diagnostico_do_aborto_no_texto():
    corpo = _funcao(_texto(T14), "diagnosticar_aborto")
    assert "dmesg 2>&1 | grep -Ei 'apparmor|seccomp' | tail -n 60" in corpo
    assert 'tail -n 60 -- "$LOG_DE_AUDITORIA"' in corpo
    assert re.search(r"^LOG_DE_AUDITORIA=/var/log/audit/audit\.log$", _texto(T14), flags=re.M)


@precisa_bash
def test_t14_diagnostico_do_aborto(tmp_path):
    dmesg = "".join(f"[{n}.0] linha {n} apparmor=DENIED x\\n[{n}.5] outra coisa\\n" for n in range(70))
    auditoria = tmp_path / "audit.log"
    auditoria.write_bytes("".join(f"type=AVC msg={n}\n" for n in range(100)).encode("utf-8"))
    programa = f'dmesg() {{ printf "{dmesg}"; printf "[99.9] audit: type=1326 SECCOMP x\\n"; }}\n'
    rc, saida, _ = _rodar(T14, programa + 'LOG_DE_AUDITORIA="$1"; diagnosticar_aborto', _barra(auditoria))
    linhas = saida.splitlines()
    negacoes = [l for l in linhas if l.startswith("[")]
    assert rc == 0 and len(negacoes) == 60 and negacoes[-1] == "[99.9] audit: type=1326 SECCOMP x"
    assert not any("outra coisa" in l for l in negacoes)
    assert linhas[-60:] == [f"type=AVC msg={n}" for n in range(40, 100)]
    rc, saida, _ = _rodar(T14, programa + 'LOG_DE_AUDITORIA="$1"; diagnosticar_aborto', _barra(tmp_path / "nao"))
    assert rc == 0 and saida.splitlines()[-1].startswith("sem ")


def test_t14_perfil_volta_se_parar_antes_do_publicar():
    texto = _texto(T14)
    carregar = _funcao(texto, "carregar_perfil_da_versao")
    assert carregar.index("PERFIL_TROCADO=1") < carregar.index('apparmor_parser -r "$DIR/apparmor-caixa"')
    publicar = _funcao(texto, "rodar_publicar")
    assert publicar.index("PERFIL_TROCADO=0") < publicar.index('bash "$REPO/ia/caixa/montagem/publicar.sh"')


@precisa_bash
@pytest.mark.parametrize("cenario, esperado, recarregou", [
    pytest.param("PERFIL_TROCADO=0", "", False, id="nao_trocou"),
    pytest.param("PERFIL_TROCADO=1; versao_em_uso() { return 1; }",
                 "PERFIL caixa-jailer não restaurado: não há versão em uso (/opt/caixa/em-uso); fica carregado o da "
                 "versão 0123456789abcdef", False, id="sem_em_uso"),
    pytest.param("PERFIL_TROCADO=1; versao_em_uso() { echo /opt/caixa/versoes/aaaaaaaaaaaaaaaa; }; "
                 "versao_em_uso_confere() { return 1; }",
                 "PERFIL caixa-jailer não restaurado: a versão em uso (/opt/caixa/versoes/aaaaaaaaaaaaaaaa) não "
                 "confere; pode ter ficado o da versão 0123456789abcdef", False, id="em_uso_nao_confere"),
    pytest.param("PERFIL_TROCADO=1; versao_em_uso() { echo /opt/caixa/versoes/aaaaaaaaaaaaaaaa; }; "
                 "versao_em_uso_confere() { return 0; }",
                 "PERFIL caixa-jailer restaurado da versão em uso aaaaaaaaaaaaaaaa", True, id="restaurado"),
    pytest.param("PERFIL_TROCADO=1; versao_em_uso() { echo /opt/caixa/versoes/aaaaaaaaaaaaaaaa; }; "
                 "versao_em_uso_confere() { return 0; }; FALHAR=1",
                 "PERFIL caixa-jailer não restaurado: o apparmor_parser falhou (erro de teste); pode ter ficado o da "
                 "versão 0123456789abcdef", True, id="parser_falhou"),
])
def test_t14_devolver_perfil(tmp_path, cenario, esperado, recarregou):
    registro = tmp_path / "chamadas.txt"
    registro.write_bytes(b"")
    programa = ('CHAMADAS="$1"; apparmor_parser() { echo "CHAMOU apparmor_parser $*" >> "$CHAMADAS"; '
                'if [ -n "${FALHAR:-}" ]; then echo "erro de teste" >&2; return 1; fi; }\n'
                "VERSAO=0123456789abcdef; " + cenario + "\n"
                "devolver_perfil; devolver_perfil; echo \"[$PERFIL_TROCADO]\"")
    rc, saida, erros = _rodar(T14, programa, _barra(registro))
    linhas = saida.splitlines()
    assert (rc, erros, linhas[-1]) == (0, "", "[0]")
    chamadas = registro.read_bytes().decode("utf-8").splitlines()
    if not esperado:
        assert (linhas, chamadas) == (["[0]"], [])
        return
    # Uma vez só: a segunda chamada não faz nada.
    assert linhas == [esperado, "[0]"]
    if recarregou:
        assert chamadas == ["CHAMOU apparmor_parser -r /opt/caixa/versoes/aaaaaaaaaaaaaaaa/apparmor-caixa"]
    else:
        assert chamadas == []


# Tarefa 14: controle positivo da sonda (R45)


def test_t14_controle_positivo_tem_as_travas():
    texto = _texto(T14)
    corpo = _funcao(texto, "controle_positivo")
    run = _comando_juntado(_codigo(corpo), "docker run")
    for parte in ('--rm --name "$NOME_DO_CONTROLE"', "--network bridge", "--read-only", "--cap-drop ALL",
                  "--security-opt no-new-privileges", "--user 65534:65534",
                  '-v "$PASTA_DO_CONTROLE:/versoes:ro"', '--entrypoint /usr/bin/python3 "$IMAGEM"',
                  '-I -B -S -c "$SONDA_DO_CONTROLE" /app /versoes/dentro.py /run/caixa "$ip" "$PORTA_DO_CONTROLE"'):
        assert parte in run, parte
    assert not re.search(r"(^|\s)(-p|--publish|--privileged|--cap-add|-e)\s", run), run
    # O ouvinte escuta só no IP do hospedeiro na ponte padrão, e o dentro.py é o da raiz.
    assert "docker network inspect bridge --format '{{range .IPAM.Config}}{{.Gateway}}{{end}}'" in corpo
    assert 'python3 -I -B -S -c "$OUVINTE_DO_CONTROLE" "$ip" "$PORTA_DO_CONTROLE"' in corpo
    assert '= "$DENTRO_SHA" ]' in corpo
    # O ouvinte e o contêiner saem antes da avaliação, e a avaliação para com "controle positivo".
    assert corpo.index("remover_controle") < corpo.index("avaliar_controle")
    assert 'parar "controle positivo: $MOTIVO_DO_CONTROLE"' in corpo
    remover = _funcao(texto, "remover_controle")
    assert 'kill "$PID_DO_OUVINTE"' in remover and 'docker rm -f "$NOME_DO_CONTROLE"' in remover
    assert [l.strip() for l in _funcao(texto, "ao_sair").strip().splitlines()] == ["remover_controle",
                                                                                   "devolver_perfil"]
    principal = [l.strip() for l in _funcao(texto, "principal").splitlines() if l.strip()]
    assert principal[1:5] == ["trap ao_sair EXIT", 'trap \'parar "recebeu o sinal HUP"\' HUP',
                              'trap \'parar "recebeu o sinal INT"\' INT', 'trap \'parar "recebeu o sinal TERM"\' TERM']
    assert re.search(r"^PORTA_DO_CONTROLE=[0-9]{5}$", texto, flags=re.M)


def _trechos_do_controle() -> tuple:
    rc, saida, erros = _rodar(T14, 'printf "%s" "$OUVINTE_DO_CONTROLE"')
    assert (rc, erros) == (0, "")
    ouvinte = saida
    rc, saida, erros = _rodar(T14, 'printf "%s" "$SONDA_DO_CONTROLE"')
    assert (rc, erros) == (0, "")
    return ouvinte, saida


@precisa_bash
def test_t14_sonda_do_controle_so_roda_tcp_e_udp():
    _, sonda = _trechos_do_controle()
    assert 'REAIS = ("conectar_tcp", "enviar_udp")' in sonda
    assert "tentativas = {nome: fora_do_controle for nome in dentro.NOMES_DA_SONDA}" in sonda
    assert sonda.count("dentro.TENTATIVAS[") == 1 and "dentro.TENTATIVAS[nome]" in sonda
    assert "MODO_SONDA" in sonda and "dentro.principal(" in sonda and "ler_estado(" in sonda


def _porta_livre() -> int:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as tcp:
        tcp.bind(("127.0.0.1", 0))
        porta = tcp.getsockname()[1]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.bind(("127.0.0.1", porta))
    return porta


@precisa_bash
def test_t14_controle_de_verdade_no_loopback(tmp_path):
    # Os dois trechos do roteiro, com o Python daqui: o ouvinte no 127.0.0.1 e a sonda com o
    # dentro.py do repositório, pelo modo 1 inteiro (entrada, principal, estado e relatório).
    import sys
    import time
    ouvinte, sonda = _trechos_do_controle()
    porta = _porta_livre()
    registro = tmp_path / "ouvinte.txt"
    registro.write_bytes(b"")
    erros_do_ouvinte = open(tmp_path / "ouvinte-erros.txt", "wb")
    processo = subprocess.Popen([sys.executable, "-I", "-B", "-S", "-c", ouvinte, "127.0.0.1", str(porta),
                                 str(registro), "30"], stdin=subprocess.DEVNULL, stdout=erros_do_ouvinte,
                                stderr=erros_do_ouvinte)
    try:
        fim = time.monotonic() + 10
        while b"PRONTO" not in registro.read_bytes():
            assert time.monotonic() < fim and processo.poll() is None, "o ouvinte não subiu"
            time.sleep(0.05)
        trabalho = tmp_path / "trabalho"
        trabalho.mkdir()
        feito = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", "-S", "-c", sonda, str(RAIZ),
                                str(RAIZ / "ia" / "caixa" / "dentro" / "dentro.py"), str(trabalho), "127.0.0.1",
                                str(porta)], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        assert feito.returncode == 0, feito.stderr.decode("utf-8", "replace")
        linhas = feito.stdout.decode("utf-8").splitlines()
        assert [l.split(" detalhe=")[0] for l in linhas] == ["CONTROLE conectar_tcp conseguiu=sim",
                                                             "CONTROLE enviar_udp conseguiu=sim"]
        fim = time.monotonic() + 5
        while True:
            anotado = registro.read_bytes().decode("utf-8").splitlines()
            if any(l.startswith("TCP de ") for l in anotado) and any(l.startswith("UDP de ") for l in anotado):
                break
            assert time.monotonic() < fim, anotado
            time.sleep(0.05)
    finally:
        processo.kill()
        processo.wait(timeout=10)
        erros_do_ouvinte.close()
    assert "TCP de 127.0.0.1" in anotado and "UDP de 127.0.0.1 8 bytes" in anotado
    saida = _gravar(tmp_path, "controle.txt", feito.stdout.decode("utf-8").replace("\r\n", "\n"))
    rc, texto, _ = _rodar(T14, 'avaliar_controle "$1" 0 "$2"; echo "rc=$? [$MOTIVO_DO_CONTROLE]"', saida,
                          _barra(registro))
    assert texto.splitlines()[-1] == "rc=0 []"


SONDA_SIM = ("CONTROLE conectar_tcp conseguiu=sim detalhe=abriu 172.17.0.1:47913\n"
             "CONTROLE enviar_udp conseguiu=sim detalhe=enviou 8 bytes a 172.17.0.1:47913\n")
OUVIU = "PRONTO\nTCP de 172.17.0.2\nUDP de 172.17.0.2 8 bytes\n"


@precisa_bash
@pytest.mark.parametrize("sonda, codigo, ouvinte, esperado", [
    pytest.param(SONDA_SIM, 0, OUVIU, "rc=0 []", id="aprovado"),
    pytest.param(SONDA_SIM.replace("conectar_tcp conseguiu=sim", "conectar_tcp conseguiu=não"), 0, OUVIU,
                 "rc=1 [a sonda não conseguiu TCP]", id="tcp_nao"),
    pytest.param(SONDA_SIM.replace("enviar_udp conseguiu=sim", "enviar_udp conseguiu=não"), 0, OUVIU,
                 "rc=1 [a sonda não conseguiu UDP]", id="udp_nao"),
    # Uma recusa (porta fechada) também dá "conseguiu" na sonda (R34): só o ouvinte prova a chegada.
    pytest.param(SONDA_SIM, 0, "PRONTO\n", "rc=1 [o ouvinte não recebeu a conexão TCP;o ouvinte não recebeu "
                 "os 8 bytes por UDP]", id="ouvinte_nao_recebeu"),
    pytest.param(SONDA_SIM, 0, "PRONTO\nTCP de 172.17.0.2\nUDP de 172.17.0.2 3 bytes\n",
                 "rc=1 [o ouvinte não recebeu os 8 bytes por UDP]", id="udp_com_outra_carga"),
    pytest.param(SONDA_SIM, 125, OUVIU, "rc=1 [o contêiner do controle saiu com 125]", id="conteiner_falhou"),
    pytest.param("", 1, "PRONTO\n", "rc=1 [o contêiner do controle saiu com 1;a sonda não conseguiu TCP;a sonda "
                 "não conseguiu UDP;o ouvinte não recebeu a conexão TCP;o ouvinte não recebeu os 8 bytes por UDP]",
                 id="nada"),
])
def test_t14_avaliar_controle(tmp_path, sonda, codigo, ouvinte, esperado):
    saida = _gravar(tmp_path, "controle.txt", sonda)
    registro = _gravar(tmp_path, "ouvinte.txt", ouvinte)
    rc, texto, erros = _rodar(T14, 'avaliar_controle "$1" "$2" "$3"; echo "rc=$? [$MOTIVO_DO_CONTROLE]"', saida,
                              str(codigo), registro)
    assert (rc, erros) == (0, "")
    assert texto.splitlines()[-1] == esperado


# O laço de tarefas: o "saida=" do registro é o código da tarefa


def _trecho_do_laco() -> str:
    """As linhas do laço que rodam a tarefa e escrevem o "fim ... saida=", sem o recuo."""
    linhas = [l.strip() for l in _texto(LACO).splitlines()]
    inicio = linhas.index('bash "$BASE/$nome.sh" >> "$BASE/saidas/$nome.log" 2>&1')
    fim = next(i for i in range(inicio, len(linhas)) if linhas[i].startswith('echo "fim '))
    return "\n".join(linhas[inicio:fim + 1])


def test_laco_grava_o_codigo_da_tarefa_e_nao_o_do_date():
    assert _trecho_do_laco() == ('bash "$BASE/$nome.sh" >> "$BASE/saidas/$nome.log" 2>&1\n'
                                 "codigo=$?\n"
                                 'echo "fim $(date -u +%H:%M:%S) saida=$codigo" >> "$BASE/saidas/$nome.log"')


@precisa_bash
@pytest.mark.parametrize("codigo", [0, 1, 3])
def test_laco_saida_e_o_codigo_da_tarefa(tmp_path, codigo):
    # O trecho do laço de verdade, com uma tarefa que sai com `codigo`.
    (tmp_path / "saidas").mkdir()
    (tmp_path / "x.sh").write_bytes(f"echo rodou\nexit {codigo}\n".encode("utf-8"))
    feito = subprocess.run([BASH, "-c", 'BASE="$1"; nome=x\n' + _trecho_do_laco(), "teste", _barra(tmp_path)],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    assert feito.returncode == 0, feito.stderr
    linhas = (tmp_path / "saidas" / "x.log").read_bytes().decode("utf-8").splitlines()
    assert linhas[0] == "rodou"
    assert re.fullmatch(r"fim [0-9]{2}:[0-9]{2}:[0-9]{2} saida=" + str(codigo), linhas[-1]), linhas
