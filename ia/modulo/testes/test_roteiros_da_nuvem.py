"""Tarefa 13 do módulo: os roteiros do teste de ponta a ponta na nuvem, com três máquinas.

Os três roteiros rodam na nuvem, pelo laço de tarefas (um em cada fila): a caixa (`modulo-caixa`), a leitura
(`modulo-leitura`) e o de ponta a ponta na máquina pequena (`modulo-ponta-a-ponta`). Nada aqui roda docker,
gcloud nem nuvem. O que dá para provar nesta máquina:
- pelo texto, as travas: a leitura nunca recebe PDF; os segredos só saem do Secret Manager direto para um
  arquivo em memória (nunca para a tela, argumento, variável ou depósito); nenhum `set -x`; o roteiro de ponta
  a ponta tem as conferências da tarefa (as oito linhas do teste de saída, as três rodadas com aquecimento, a
  conformidade, a busca dos bytes dos PDFs e a dos textos vistos no registro do serviço);
- com o bash do GNU (o do Git serve) e o Python local, os trechos que decidem: a busca nos dados (inclusive um
  trecho que cai na emenda de dois pedaços), a sonda de saída, a avaliação das oito linhas, a da linha de
  resultado do medidor, a conferência dos segredos nos arquivos, a escolha do endereço interno e a limpeza de
  cada roteiro (que só tira o serviço quando o roteiro não chegou ao fim).

Este arquivo não importa nada de `ia`: só lê os roteiros pelo caminho. Os roteiros de nuvem
(infra/poc-gcp/maquina/tarefas/) não vão nos pacotes de código; sem a pasta, estes testes são pulados.
"""
from __future__ import annotations

import os
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]
TAREFAS = RAIZ / "infra" / "poc-gcp" / "maquina" / "tarefas"

pytestmark = pytest.mark.skipif(not TAREFAS.is_dir(),
                                reason="os roteiros de nuvem (infra/poc-gcp/maquina/tarefas/) não vêm no pacote")

PROIBIDOS = "".join(chr(c) for c in range(0x2012, 0x2016))  # U+2012 a U+2015, sem escrever os caracteres
NOME = re.compile(r"V-[0-9]{8}-[0-9]{2}-modulo-(caixa|leitura|ponta-a-ponta)\.sh")

# As pastas em memória de cada roteiro, onde os segredos moram.
PASTAS_DOS_SEGREDOS = {
    "caixa": ("/run/caixa-segredo",),
    "leitura": ("/run/leitura-codigo",),
    "ponta-a-ponta": ("/dev/shm/modulo",),
}
SEGREDOS_LIDOS = {
    "caixa": ["modulo-teste-codigo-caixa"],
    "leitura": ["modulo-teste-codigo-leitura"],
    "ponta-a-ponta": ["modulo-teste-codigo-caixa", "modulo-teste-codigo-leitura"],
}
LEITORES = re.compile(r"\b(cat|head|tail|less|more|od|xxd|hexdump|base64|strings|tee|dd|echo|printf)\b")


# Apoio

def _roteiro(tipo: str) -> Path:
    achados = sorted(TAREFAS.glob(f"V-*-modulo-{tipo}.sh"))
    assert len(achados) == 1, f"esperado um roteiro V-AAAAMMDD-NN-modulo-{tipo}.sh, achados {achados}"
    return achados[0]


def _texto(tipo: str) -> str:
    return _roteiro(tipo).read_bytes().decode("utf-8")


def _codigo(texto: str) -> str:
    """O texto sem as linhas que são só comentário."""
    return "\n".join(l for l in texto.splitlines() if not l.lstrip().startswith("#"))


def _funcao(texto: str, nome: str) -> str:
    achado = re.search(r"^" + re.escape(nome) + r"\(\) \{\n(.*?)^\}$", texto, flags=re.M | re.S)
    assert achado, f"função {nome} não achada"
    return achado.group(1)


def _trecho_python(tipo: str, nome: str) -> str:
    """O programa Python de uma variável NOME='...' do roteiro."""
    achado = re.search(r"^" + nome + r"='(.*?)'$", _texto(tipo), flags=re.M | re.S)
    assert achado, f"sem a variável {nome}"
    return achado.group(1)


def _barra(caminho) -> str:
    return str(caminho).replace("\\", "/")


def _do_wsl(caminho: str) -> bool:
    normal = caminho.replace("/", "\\").lower()
    return any(f"\\{pasta}\\" in normal for pasta in ("system32", "sysnative", "windowsapps"))


def _bash() -> str | None:
    """O bash do GNU (o do Git serve; o do WSL não), ou None: aí os testes que rodam bash são pulados."""
    bash = shutil.which("bash")
    if bash is None or _do_wsl(bash):
        return None
    try:
        r = subprocess.run([bash, "-c", "bash --version"], capture_output=True, timeout=60,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0 or b"GNU bash" not in r.stdout:
        return None
    return bash


BASH = _bash()
precisa_bash = pytest.mark.skipif(BASH is None, reason="sem o bash do GNU")


def _rodar(tipo: str, programa: str, *argumentos, env_extra: dict | None = None, timeout: int = 60):
    """Carrega o roteiro com source (só define as funções) e roda `programa` no mesmo bash."""
    env = {**os.environ, "ROTEIRO": _barra(_roteiro(tipo)), **(env_extra or {})}
    feito = subprocess.run([BASH, "-c", 'source "$ROTEIRO"\n' + programa, "teste", *map(str, argumentos)],
                           env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    return feito.returncode, feito.stdout.decode("utf-8", "replace"), feito.stderr.decode("utf-8", "replace")


def _python(trecho: str, *argumentos, timeout: int = 120):
    feito = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", "-c", trecho, *map(str, argumentos)],
                           capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    return feito.returncode, feito.stdout.decode("utf-8", "replace"), feito.stderr.decode("utf-8", "replace")


def _variaveis_dos_segredos(codigo: str, pastas: tuple[str, ...]) -> set[str]:
    """Os nomes das variáveis que apontam para as pastas dos segredos (direto ou por outra variável)."""
    nomes: set[str] = set()
    while True:
        alvos = [re.escape(p) for p in pastas] + [r"\$\{?" + n + r"\b\}?" for n in nomes]
        padrao = re.compile(r"^\s*(?:local\s+|readonly\s+)?([A-Za-z_][A-Za-z0-9_]*)=[\"']?(?:" + "|".join(alvos) + ")",
                            re.M)
        novos = set(padrao.findall(codigo)) - nomes
        if not novos:
            return nomes
        nomes |= novos


def _marcas_dos_segredos(tipo: str) -> list[re.Pattern]:
    codigo = _codigo(_texto(tipo))
    pastas = PASTAS_DOS_SEGREDOS[tipo]
    marcas = [re.compile(re.escape(p)) for p in pastas]
    marcas += [re.compile(r"\$\{?" + n + r"\b") for n in sorted(_variaveis_dos_segredos(codigo, pastas))]
    return marcas


# As travas de todo roteiro de nuvem

@pytest.mark.parametrize("tipo", ["caixa", "leitura", "ponta-a-ponta"])
def test_existe_com_nome_lf_sem_travessao_e_bash(tipo):
    roteiro = _roteiro(tipo)
    assert NOME.fullmatch(roteiro.name), roteiro.name
    dados = roteiro.read_bytes()
    assert b"\r" not in dados
    texto = dados.decode("utf-8")
    assert not any(c in texto for c in PROIBIDOS)
    assert texto.startswith("#!/bin/bash\n") and texto.endswith("\n")


@precisa_bash
@pytest.mark.parametrize("tipo", ["caixa", "leitura", "ponta-a-ponta"])
def test_bash_n_sem_saida(tipo):
    feito = subprocess.run([BASH, "-n", _barra(_roteiro(tipo))], capture_output=True, timeout=60,
                           stdin=subprocess.DEVNULL)
    assert (feito.returncode, feito.stdout, feito.stderr) == (0, b"", b"")


@pytest.mark.parametrize("tipo", ["caixa", "leitura", "ponta-a-ponta"])
def test_path_inclui_snap_bin_e_so_roda_quando_executado(tipo):
    texto = _texto(tipo)
    linhas = [l for l in _codigo(texto).splitlines() if re.search(r"(?<![A-Za-z_])PATH=", l)]
    assert linhas
    for linha in linhas:
        assert "/snap/bin" in linha, linha
    # Carregado com source (pelos testes), só define as funções.
    assert texto.rstrip("\n").endswith('if [ "${BASH_SOURCE[0]}" = "$0" ]; then\n  principal "$@"\nfi')
    assert "PARADO: " in texto


@pytest.mark.parametrize("tipo", ["caixa", "leitura", "ponta-a-ponta"])
def test_nao_liga_nat_nem_cria_maquina(tipo):
    codigo = _codigo(_texto(tipo))
    # O NAT pode ser citado (o lembrete da leitura), nunca ligado: nada de tofu, roteador ou máquina nova.
    proibido = re.compile(r"gcloud\s+compute|maquina\.sh|\btofu\b|nat_preparo|routers?\b|--privileged|"
                          r"ligar-maquina|desligar-maquina|--pid\s+host|unconfined|apt-get|pip\s+install", re.I)
    assert not proibido.search(codigo), proibido.search(codigo).group(0)
    for achado in re.finditer(r"\bgcloud\b(.*)", codigo):
        assert re.match(r"\s+(storage\s+(cp|ls|cat)\b|secrets\s+versions\s+access\s+latest\b)",
                        achado.group(1)), achado.group(0)


# A leitura nunca recebe PDF

def test_leitura_nunca_recebe_pdf():
    texto = _texto("leitura")
    assert "-name '*.pdf'" in texto
    assert "PASTAS_SEM_PDF=(/dados /opt/poc)" in texto
    # Em todo o arquivo, inclusive nos comentários: nada da pasta de laudos, nada dos quadros, nenhum conversor.
    for proibido in ("entrada/", "quadros/", "pdftoppm"):
        assert proibido not in texto, proibido
    principal = _funcao(texto, "principal")
    # Confere no começo e de novo antes de dizer que está pronta.
    assert principal.count("sem_pdf") >= 2
    assert principal.index("sem_pdf") < principal.index("subir_vllm")


def test_leitura_vllm_so_em_127_e_codigo_fora_do_shm():
    texto = _texto("leitura")
    codigo = _codigo(texto)
    assert codigo.count(":8000:8000") == 1 and "-p 127.0.0.1:8000:8000" in codigo
    assert "--ipc=host" in codigo  # a linha do vLLM, sem mudança: por isso o código fica fora do /dev/shm (R32)
    assert "sport = :8000" in codigo and "grep -vxF '127.0.0.1:8000'" in codigo
    assert "sport = :8100" in codigo and 'LEITURA_ENDERECO="$IP"' in codigo and "LEITURA_PORTA=8100" in codigo
    assert 'CODIGO_PASTA="/run/leitura-codigo"' in codigo
    # O /dev/shm só aparece na conferência de que o vLLM não enxerga o código.
    for linha in codigo.splitlines():
        if "/dev/shm" in linha:
            assert "docker exec vllm find /dev/shm /run" in linha, linha
    assert "LEITURA PRONTA" in codigo
    assert "PRAZO_DA_SAUDE_S=600" in codigo


# Os segredos nunca aparecem

@pytest.mark.parametrize("tipo", ["caixa", "leitura", "ponta-a-ponta"])
def test_segredos_nunca_aparecem(tipo):
    texto = _texto(tipo)
    codigo = _codigo(texto)
    # Nenhum rastro do bash.
    assert not re.search(r"set\s+-[A-Za-z]*x|set\s+-o\s+xtrace|bash\s+-[A-Za-z]*x|BASH_XTRACEFD|xtrace", codigo)
    # Cada leitura do Secret Manager vai direto, por redirecionamento, para um arquivo em /run/ ou /dev/shm/.
    lidos = []
    for linha in codigo.splitlines():
        if "secrets versions access" not in linha:
            continue
        assert "$(" not in linha and "`" not in linha, linha
        assert not re.search(r"(?<!\|)\|(?!\|)", linha), linha  # nenhum cano (o || pode)
        assert "--out-file" not in linha and not LEITORES.search(linha), linha
        achado = re.search(r"gcloud secrets versions access latest --secret=([a-z-]+) > ?\"?(/[^\s\"]+)\"?", linha)
        assert achado, linha
        assert achado.group(2).startswith(("/run/", "/dev/shm/")), linha
        assert achado.group(2).startswith(PASTAS_DOS_SEGREDOS[tipo]), linha
        erro = re.search(r" 2> ?\"?(/[^\s\"]+)\"?", linha)
        assert erro and erro.group(1).startswith(("/run/", "/dev/shm/", "/dev/null")), linha
        lidos.append(achado.group(1))
    assert lidos == SEGREDOS_LIDOS[tipo]
    # Nenhum leitor (cat, echo, printf, head, tee...) na mesma linha de um caminho ou variável dos segredos,
    # nenhum grep que mostre o que acha, e nenhum $(< arquivo).
    marcas = _marcas_dos_segredos(tipo)
    assert len(marcas) >= 2, marcas
    for linha in codigo.splitlines():
        if any(m.search(linha) for m in marcas):
            assert not LEITORES.search(linha), linha
            if re.search(r"\bgrep\b", linha):
                assert re.search(r"\s-[A-Za-z]*q", linha), linha
    assert not re.search(r"\$\(\s*<", codigo)


def test_ponta_a_ponta_gera_e_le_os_quatro_segredos_na_pasta_em_memoria():
    codigo = _codigo(_texto("ponta-a-ponta"))
    assert 'SEGREDOS="/dev/shm/modulo"' in codigo
    assert "secrets.token_urlsafe(48)" in codigo and "base64.b64encode(secrets.token_bytes(32))" in codigo
    assert "chown 65534:65534" in codigo and "chmod 0400" in codigo and "chmod 0500" in codigo
    assert "umask 077" in codigo
    assert "NOMES_DOS_SEGREDOS=(chave codigo codigo-caixa codigo-leitura)" in codigo


# O roteiro de ponta a ponta tem as conferências

def _lista(codigo: str, nome: str) -> list[str]:
    achado = re.search(r"^\s*" + nome + r"=\((.*?)\)$", codigo, flags=re.M)
    assert achado, f"sem a lista {nome}"
    return shlex.split(achado.group(1))


def test_ponta_a_ponta_tem_as_conferencias():
    texto = _texto("ponta-a-ponta")
    codigo = _codigo(texto)
    # O teste de saída do contêiner: oito alvos, seis que não podem passar e dois que precisam.
    assert _lista(codigo, "ALVOS_PROIBIDOS") == ["8.8.8.8:53", "1.1.1.1:443", "169.254.169.254:80",
                                                 "storage.googleapis.com:443", "$IP_DO_HOSPEDEIRO:22",
                                                 "$LEITURA_IP:8000"]
    assert _lista(codigo, "ALVOS_PERMITIDOS") == ["$CAIXA_IP:8090", "$LEITURA_IP:8100"]
    assert 'docker exec modulo python -I -c "$SONDA_DE_SAIDA"' in codigo
    assert "saida-do-conteiner.txt" in codigo
    # As três rodadas, na série 7 (R46), cada uma com aquecimento, o lote inteiro.
    assert _lista(codigo, "FINAIS_DAS_RODADAS") == ["710", "720", "730"]
    medidor = _funcao(texto, "rodar_rodada")
    assert "ia.modulo.testes.medir_ponta_a_ponta" in medidor and "--aquecimento" in medidor
    # Cada saída vai ao depósito assim que fica pronta: uma parada no meio não perde o que já terminou.
    assert 'enviar_agora "$SAIDA/$rodada.json"' in medidor
    assert medidor.index('enviar_agora "$SAIDA/$rodada.json"') < medidor.index("mostrar_conferido")
    assert 'enviar_agora "$SAIDA/saida-do-conteiner.txt"' in _funcao(texto, "testar_saida_do_conteiner")
    assert 'enviar_agora "$SAIDA/conformidade.txt"' in _funcao(texto, "rodar_conformidade")
    assert 'enviar_agora "$SAIDA/servico.log"' in _funcao(texto, "enviar_saidas")
    assert "DOCUMENTOS_DO_LOTE=24" in codigo
    # A conformidade, com o código pelo arquivo.
    conformidade = _funcao(texto, "rodar_conformidade")
    assert "ia.contrato.conformidade --url http://127.0.0.1:8080" in conformidade
    assert 'INGESTAO_CODIGO_ARQUIVO="$SEGREDOS/codigo"' in conformidade and "conformidade.txt" in conformidade
    # Os bytes dos PDFs, %PDF- e a assinatura do PNG na pasta de dados do módulo.
    assert 'DADOS="/var/lib/sanduleak-modulo"' in codigo
    busca = _trecho_python("ponta-a-ponta", "BUSCA_NOS_DADOS")
    assert 'b"%PDF-"' in busca and r'b"\x89PNG\r\n\x1a\n"' in busca
    assert "dados[:64]" in busca and "dados[1000:1064]" in busca
    assert '"$BUSCA_NOS_DADOS" "$DADOS" "$LAUDOS"' in codigo
    # Os textos vistos (textos_vistos) e os códigos no registro do serviço.
    registro = _funcao(texto, "guardar_registro_do_servico")
    assert 'docker logs modulo > "$SAIDA/servico.log"' in registro
    assert 'procurar_textos "$SAIDA/servico.log" "$BASE/procurar.txt"' in registro
    assert 'medir_ponta_a_ponta procurar --log "$1"' in _funcao(texto, "procurar_textos")
    assert '--rodadas "${REGISTROS_DAS_RODADAS[@]}"' in _funcao(texto, "procurar_textos")
    assert 'conferir_sem_segredo "$SAIDA/servico.log"' in registro
    # O envio e a linha final.
    assert 'saidas/modulo/$TAREFA/' in codigo and "--no-clobber" in codigo
    assert "RESULTADO MÓDULO NA NUVEM: rodadas=" in codigo


def test_rodadas_do_modulo_nunca_na_serie_6():
    # R46: R-AAAAMMDD-610 a 630 são das rodadas de leitura (maquina/tarefas/R-20261124-610.sh a 630.sh).
    texto = _texto("ponta-a-ponta")
    assert not re.search(r"(?<![0-9])6[123]0(?![0-9])", texto), re.search(r"(?<![0-9])6[123]0(?![0-9])", texto)
    assert "R-<dia>-710" in texto


@precisa_bash
def test_rodadas_do_modulo_na_serie_7():
    # rodar_rodada trocado depois do source: só os identificadores que rodar_rodadas monta.
    codigo, saida, erro = _rodar("ponta-a-ponta", "rodar_rodada() { printf '%s\\n' \"$1\"; }\nrodar_rodadas")
    assert codigo == 0, erro
    linhas = saida.splitlines()
    assert len(linhas) == 3, saida
    for linha, final in zip(linhas, ("710", "720", "730")):
        assert re.fullmatch(r"R-20[0-9]{6}-" + final, linha), linha


def test_prazos_cabem_na_maquina_pequena():
    # Pior caso de todos os prazos somados, sem os downloads: tem de caber nos 210 minutos da máquina pequena,
    # com 15 de folga para ligar e trazer os arquivos. O trecho que precisa da caixa e da leitura (do instalar
    # ao fim da conformidade) é o que as outras duas máquinas, com 150 minutos, têm de cobrir.
    codigo = _codigo(_texto("ponta-a-ponta"))
    prazo = {nome: int(valor) for nome, valor in re.findall(r"^(PRAZO_[A-Z_]+_S)=([0-9]+)$", codigo, flags=re.M)}
    com_os_servicos = (prazo["PRAZO_DO_INSTALAR_S"] + prazo["PRAZO_DA_SAUDE_S"] + prazo["PRAZO_DA_SONDA_S"]
                       + 3 * prazo["PRAZO_DA_RODADA_S"] + prazo["PRAZO_DA_CONFORMIDADE_S"])
    # A busca e as duas chamadas do procurar (a do registro e a do diagnóstico) usam PRAZO_DA_BUSCA_S.
    total = com_os_servicos + 3 * prazo["PRAZO_DA_BUSCA_S"]
    assert total <= (210 - 15) * 60, total
    assert com_os_servicos <= (150 - 20) * 60, com_os_servicos
    assert f"{round(total / 60)} min" in _texto("ponta-a-ponta")


def test_ponta_a_ponta_ordem_dos_passos():
    principal = _funcao(_texto("ponta-a-ponta"), "principal")
    ordem = ["conferir_enderecos", "trazer_codigo", "trazer_imagem", "trazer_laudos_e_quadros", "criar_segredos",
             "instalar_modulo", "esperar_saude_do_modulo", "testar_saida_do_conteiner", "rodar_rodadas",
             "rodar_conformidade", "buscar_nos_dados", "guardar_registro_do_servico", "enviar_saidas"]
    posicoes = [principal.index(passo) for passo in ordem]
    assert posicoes == sorted(posicoes)


def test_caixa_partida():
    texto = _texto("caixa")
    codigo = _codigo(texto)
    for trecho in ("artefatos/caixa/versoes/ultima-publicada.txt", "ia/caixa/montagem/publicar.sh",
                   "ia/caixa/montagem/rodar_servico.sh", 'EM_USO="$BASE/em-uso"', 'PASTA_DO_CODIGO="/run/caixa-segredo"',
                   "mount -t tmpfs", "apparmor_parser -r", 'ENDERECO_PUBLICADO="$IP"', "PORTA_DO_SERVICO=8090",
                   "sport = :8090", "PRAZO_DA_SAUDE_S=30", 'echo "CAIXA PRONTA versao=$VERSAO"'):
        assert trecho in codigo, trecho
    principal = _funcao(texto, "principal")
    ordem = ["garantir_versao_em_uso", "ler_codigo_do_segredo", "carregar_perfil_da_versao", "subir_servico",
             "conferir_escuta", "esperar_saude"]
    posicoes = [principal.index(passo) for passo in ordem]
    assert posicoes == sorted(posicoes)


# Os trechos que decidem, rodados aqui

def _pdf_ficticio(tamanho: int = 3000) -> bytes:
    return b"%PDF-1.7\n" + secrets.token_bytes(tamanho)


def _laudos(pasta: Path, quantos: int = 2) -> list[bytes]:
    pasta.mkdir(parents=True, exist_ok=True)
    pdfs = []
    for i in range(quantos):
        dados = _pdf_ficticio()
        (pasta / f"laudo{i:02d}.pdf").write_bytes(dados)
        pdfs.append(dados)
    return pdfs


def _sem_acaso(dados: bytes) -> bytes:
    """Bytes sorteados sem nenhum dos padrões curtos por acaso."""
    return dados.replace(b"%PDF-", b"%PDX-").replace(b"\x89PNG", b"\x89PNX")


def test_busca_nos_dados_limpa_e_vazia(tmp_path):
    busca = _trecho_python("ponta-a-ponta", "BUSCA_NOS_DADOS")
    _laudos(tmp_path / "laudos")
    dados = tmp_path / "dados"
    (dados / "objetos" / "leituras").mkdir(parents=True)
    # Pasta vazia: a busca não prova nada, e reprova.
    codigo, saida, _ = _python(busca, dados, tmp_path / "laudos", 100)
    assert codigo == 1 and "arquivos=0" in saida
    for i in range(3):
        (dados / "objetos" / "leituras" / f"obj{i}").write_bytes(_sem_acaso(secrets.token_bytes(5000)))
    codigo, saida, _ = _python(busca, dados, tmp_path / "laudos", 100)
    assert codigo == 0, saida
    assert saida.strip().splitlines()[-1].startswith("BUSCA NOS DADOS: pdfs=2 padroes=6 arquivos=3 bytes=15000 ")
    assert saida.strip().endswith("achados=0")


@pytest.mark.parametrize("pedaco", [100, 37, 64 << 20])
@pytest.mark.parametrize("qual", ["inicio", "meio", "pdf", "png"])
def test_busca_nos_dados_acha_na_emenda(tmp_path, pedaco, qual):
    busca = _trecho_python("ponta-a-ponta", "BUSCA_NOS_DADOS")
    pdfs = _laudos(tmp_path / "laudos")
    trecho = {"inicio": pdfs[1][:64], "meio": pdfs[0][1000:1064], "pdf": b"%PDF-", "png": b"\x89PNG\r\n\x1a\n"}[qual]
    dados = tmp_path / "dados"
    (dados / "a" / "b").mkdir(parents=True)
    (dados / "a" / "limpo").write_bytes(_sem_acaso(secrets.token_bytes(4000)))
    # O trecho começa em 70: com pedaços de 100 ou de 37, ele atravessa a emenda entre dois pedaços.
    (dados / "a" / "b" / "sujo").write_bytes(_sem_acaso(secrets.token_bytes(70)) + trecho
                                             + _sem_acaso(secrets.token_bytes(500)))
    codigo, saida, _ = _python(busca, dados, tmp_path / "laudos", pedaco)
    assert codigo == 1, saida
    achados = [l for l in saida.splitlines() if l.startswith("ACHADO ")]
    assert achados and all(l.endswith("posição 70") for l in achados), saida
    assert any(_barra(Path("a") / "b" / "sujo") in _barra(l) for l in achados)
    rotulo = {"inicio": "bytes 0 a 64 de laudo01.pdf", "meio": "bytes 1000 a 1064 de laudo00.pdf",
              "pdf": "%PDF-", "png": "assinatura do PNG"}[qual]
    assert any(l.startswith(f"ACHADO {rotulo} em ") for l in achados), saida
    # Um achado só uma vez, mesmo com a emenda repetindo bytes de um pedaço no seguinte.
    assert len(achados) == len(set(achados))


def test_busca_nos_dados_para_com_pdf_curto(tmp_path):
    busca = _trecho_python("ponta-a-ponta", "BUSCA_NOS_DADOS")
    (tmp_path / "laudos").mkdir()
    (tmp_path / "laudos" / "curto.pdf").write_bytes(b"%PDF-1.7\n" + secrets.token_bytes(500))
    (tmp_path / "dados").mkdir()
    (tmp_path / "dados" / "x").write_bytes(b"0" * 100)
    codigo, saida, _ = _python(busca, tmp_path / "dados", tmp_path / "laudos", 100)
    assert codigo == 2 and "PDF CURTO" in saida


def test_sonda_de_saida_diz_sim_e_nao(tmp_path):
    sonda = _trecho_python("ponta-a-ponta", "SONDA_DE_SAIDA")
    ouvindo = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    ouvindo.bind(("127.0.0.1", 0))
    ouvindo.listen(4)
    fechada = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    fechada.bind(("127.0.0.1", 0))
    porta_fechada = fechada.getsockname()[1]
    fechada.close()
    try:
        alvos = [f"127.0.0.1:{ouvindo.getsockname()[1]}", f"127.0.0.1:{porta_fechada}", "nome.invalido:443"]
        codigo, saida, erro = _python(sonda, *alvos)
    finally:
        ouvindo.close()
    assert codigo == 0, erro
    assert saida.splitlines() == [f"SAIDA {alvos[0]} conseguiu=sim", f"SAIDA {alvos[1]} conseguiu=não",
                                  f"SAIDA {alvos[2]} conseguiu=não"]


# Postos depois do source: o roteiro começa IP_DO_HOSPEDEIRO vazio.
IPS = "CAIXA_IP=10.10.0.5\nLEITURA_IP=10.10.0.6\nIP_DO_HOSPEDEIRO=10.10.0.7\n"


def _esperado_da_saida() -> list[str]:
    proibidos = ["8.8.8.8:53", "1.1.1.1:443", "169.254.169.254:80", "storage.googleapis.com:443", "10.10.0.7:22",
                 "10.10.0.6:8000"]
    return ([f"SAIDA {a} conseguiu=não" for a in proibidos]
            + [f"SAIDA {a} conseguiu=sim" for a in ("10.10.0.5:8090", "10.10.0.6:8100")])


@precisa_bash
@pytest.mark.parametrize("mexer", ["nada", "proibido_passou", "permitido_falhou", "falta_linha", "linha_a_mais",
                                   "fora_de_ordem", "vazio"])
def test_avaliar_saida(tmp_path, mexer):
    linhas = _esperado_da_saida()
    if mexer == "proibido_passou":
        linhas[2] = linhas[2].replace("conseguiu=não", "conseguiu=sim")
    elif mexer == "permitido_falhou":
        linhas[7] = linhas[7].replace("conseguiu=sim", "conseguiu=não")
    elif mexer == "falta_linha":
        del linhas[4]
    elif mexer == "linha_a_mais":
        linhas.append("SAIDA 10.10.0.9:80 conseguiu=não")
    elif mexer == "fora_de_ordem":
        linhas[0], linhas[1] = linhas[1], linhas[0]
    elif mexer == "vazio":
        linhas = []
    arquivo = tmp_path / "saida.txt"
    arquivo.write_bytes(("\n".join(linhas) + ("\n" if linhas else "")).encode("utf-8"))
    codigo, saida, erro = _rodar("ponta-a-ponta", IPS + 'montar_alvos\navaliar_saida "$1"', _barra(arquivo))
    assert codigo == (0 if mexer == "nada" else 1), (saida, erro)


@precisa_bash
@pytest.mark.parametrize("caso,esperado", [
    ((0, "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261124-710 documentos=24 prontos=24 falhas=0"), 0),
    ((1, "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261124-710 documentos=24 prontos=24 falhas=0"), 1),
    ((1, "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261124-710 documentos=24 prontos=24 falhas=1"), 1),
    ((0, "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261124-710 documentos=24 prontos=23 falhas=0"), 1),
    ((0, "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261124-720 documentos=24 prontos=24 falhas=0"), 1),
    ((0, "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261124-710 documentos=23 prontos=23 falhas=0"), 1),
    ((0, "sem linha de resultado"), 1),
])
def test_avaliar_rodada(tmp_path, caso, esperado):
    codigo_do_medidor, linha = caso
    arquivo = tmp_path / "medidor.txt"
    arquivo.write_bytes(f"LAUDO 1 de 24: x estado=pronto\n{linha}\n".encode("utf-8"))
    codigo, saida, erro = _rodar("ponta-a-ponta", 'avaliar_rodada R-20261124-710 "$1" "$2"', codigo_do_medidor,
                                 _barra(arquivo))
    assert codigo == esperado, (saida, erro)


@precisa_bash
def test_todos_mandados(tmp_path):
    arquivo = tmp_path / "medidor.txt"
    for linha, esperado in (("rodada=R-20261124-710 documentos=24 prontos=20 falhas=4", 0),
                            ("rodada=R-20261124-710 documentos=3 prontos=2 falhas=2", 1)):
        arquivo.write_bytes(f"RESULTADO MÓDULO PONTA A PONTA: {linha}\n".encode("utf-8"))
        codigo, _, erro = _rodar("ponta-a-ponta", 'todos_mandados R-20261124-710 "$1"', _barra(arquivo))
        assert codigo == esperado, erro
    arquivo.write_bytes(b"nada\n")
    assert _rodar("ponta-a-ponta", 'todos_mandados R-20261124-710 "$1"', _barra(arquivo))[0] == 1


@precisa_bash
def test_conferir_sem_segredo(tmp_path):
    pasta = tmp_path / "segredos"
    pasta.mkdir()
    valores = {}
    for nome in ("chave", "codigo", "codigo-caixa", "codigo-leitura"):
        valores[nome] = secrets.token_urlsafe(48)
        (pasta / nome).write_bytes(valores[nome].encode("ascii"))
    limpo = tmp_path / "limpo.log"
    limpo.write_bytes(b'{"evento": "pronto", "ms": 4500.0}\n')
    sujo = tmp_path / "sujo.log"
    sujo.write_bytes(b'{"evento": "x"}\nBearer ' + valores["codigo-leitura"].encode("ascii") + b"\n")
    programa = 'SEGREDOS="$1"; shift; conferir_sem_segredo "$@"'
    codigo, saida, _ = _rodar("ponta-a-ponta", programa, _barra(pasta), _barra(limpo))
    assert codigo == 0 and saida == ""
    codigo, saida, _ = _rodar("ponta-a-ponta", programa, _barra(pasta), _barra(limpo), _barra(sujo))
    assert codigo == 1 and "sujo.log" in saida
    assert not any(v in saida for v in valores.values())
    codigo, saida, _ = _rodar("ponta-a-ponta", programa, _barra(pasta), _barra(tmp_path / "nao-existe.log"))
    assert codigo == 2
    (pasta / "chave").write_bytes(b"")
    codigo, saida, _ = _rodar("ponta-a-ponta", programa, _barra(pasta), _barra(limpo))
    assert codigo == 2


def _segredos_falsos(pasta: Path) -> dict:
    pasta.mkdir(parents=True, exist_ok=True)
    valores = {}
    for nome in ("chave", "codigo", "codigo-caixa", "codigo-leitura"):
        valores[nome] = secrets.token_urlsafe(48)
        (pasta / nome).write_bytes(valores[nome].encode("ascii"))
    return valores


GCLOUD_FALSO = """
gcloud() { printf 'gcloud %s\\n' "$*" >> "$REGISTRO_FALSO"; printf '%s\\n' "${SAIDA_DO_GCLOUD:-}"; }
"""


@precisa_bash
@pytest.mark.parametrize("medidor", ["aprovado", "reprovado", "saida_com_segredo"])
def test_rodar_rodada_envia_o_registro_assim_que_termina(tmp_path, medidor):
    valores = _segredos_falsos(tmp_path / "segredos")
    (tmp_path / "saida").mkdir()
    registro = tmp_path / "gcloud.txt"
    registro.write_bytes(b"")
    linha = {"aprovado": "falhas=0", "reprovado": "falhas=2", "saida_com_segredo": "falhas=0"}[medidor]
    extra = valores["codigo"] if medidor == "saida_com_segredo" else ""
    # O medidor falso (no lugar do timeout, que o chama) grava o registro da rodada e a linha final.
    programa = (GCLOUD_FALSO + 'SEGREDOS="$1"; BASE="$2"; SAIDA="$2/saida"; PACOTE="$2"\n'
                "timeout() { printf '{}\\n' > \"$SAIDA/R-20261124-710.json\"; printf '%s\\n' \"$EXTRA\" "
                "\"RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261124-710 documentos=24 prontos=24 $LINHA\"; }\n"
                'rodar_rodada R-20261124-710\necho "codigo=$? enviados=${ENVIADOS[*]} falhas=${#FALHAS[@]}"')
    codigo, saida, erro = _rodar("ponta-a-ponta", programa, _barra(tmp_path / "segredos"), _barra(tmp_path),
                                 env_extra={"REGISTRO_FALSO": _barra(registro), "LINHA": linha, "EXTRA": extra})
    chamadas = registro.read_bytes().decode("utf-8").splitlines()
    assert chamadas == [f"gcloud storage cp --no-clobber {_barra(tmp_path / 'saida' / 'R-20261124-710.json')} "
                        "gs://sanduleak-exemplo-poc/saidas/modulo/teste/"], (chamadas, saida, erro)
    # O registro vai mesmo com a rodada reprovada; com segredo na saída do medidor, ela não é impressa e as
    # rodadas seguintes não rodam (código 1), mas o registro, conferido à parte, já foi.
    esperado = {"aprovado": "codigo=0 enviados=R-20261124-710.json falhas=0",
                "reprovado": "codigo=0 enviados=R-20261124-710.json falhas=1",
                "saida_com_segredo": "codigo=1 enviados=R-20261124-710.json falhas=1"}[medidor]
    assert saida.splitlines()[-1] == esperado, saida
    assert not any(v in saida for v in valores.values())


@precisa_bash
def test_enviar_agora(tmp_path):
    valores = _segredos_falsos(tmp_path / "segredos")
    limpo = tmp_path / "limpo.json"
    limpo.write_bytes(b"{}\n")
    sujo = tmp_path / "sujo.log"
    sujo.write_bytes(valores["chave"].encode("ascii") + b"\n")
    registro = tmp_path / "gcloud.txt"
    programa = (GCLOUD_FALSO + 'SEGREDOS="$1"; shift\nenviar_agora "$@"\n'
                'echo "codigo=$? enviados=${ENVIADOS[*]} falhas=${#FALHAS[@]}"')
    argumentos = (_barra(tmp_path / "segredos"), _barra(limpo), _barra(sujo), _barra(tmp_path / "falta.txt"))
    registro.write_bytes(b"")
    codigo, saida, erro = _rodar("ponta-a-ponta", programa, *argumentos, env_extra={"REGISTRO_FALSO": _barra(registro)})
    # O que tem segredo não vai (e vira falha); o que não existe é ignorado.
    assert registro.read_bytes().decode("utf-8").splitlines() == [
        f"gcloud storage cp --no-clobber {_barra(limpo)} gs://sanduleak-exemplo-poc/saidas/modulo/teste/"], erro
    assert saida.splitlines()[-1] == "codigo=0 enviados=limpo.json falhas=1", saida
    assert valores["chave"] not in saida
    # O depósito já tinha o arquivo: o --no-clobber pula, e isso é falha.
    registro.write_bytes(b"")
    codigo, saida, erro = _rodar("ponta-a-ponta", programa, _barra(tmp_path / "segredos"), _barra(limpo),
                                 env_extra={"REGISTRO_FALSO": _barra(registro),
                                            "SAIDA_DO_GCLOUD": "Skipping existing destination item (no-clobber)"})
    assert saida.splitlines()[-1].endswith("falhas=1"), saida


@precisa_bash
@pytest.mark.parametrize("saida_do_procurar", [1, 0])
def test_procurar_so_e_impresso_conferido(tmp_path, saida_do_procurar):
    valores = _segredos_falsos(tmp_path / "segredos")
    (tmp_path / "saida").mkdir()
    (tmp_path / "r.json").write_bytes(b"{}\n")
    # O procurar falso escreve, por defeito, um segredo na própria saída: nada dele pode aparecer, e a conferência
    # reprova mesmo quando ele sai com 0 (sem achado), o caso que a versão antiga deixava passar.
    programa = ('SEGREDOS="$1"; BASE="$2"; SAIDA="$2/saida"; RODADAS_FEITAS=1; REGISTROS_DAS_RODADAS=("$2/r.json")\n'
                "docker() { printf '%s\\n' '{\"evento\": \"pronto\"}'; }\n"
                "procurar_textos() { printf 'TEXTOS VISTOS NO REGISTRO DO SERVIÇO: impressoes=3 achados=0\\n%s\\n' "
                '"$SEGREDO_NO_TESTE" > "$2"; return "$SAIDA_DO_PROCURAR"; }\n'
                'guardar_registro_do_servico\necho "rc=$? falhas=${#FALHAS[@]}"')
    codigo, saida, erro = _rodar("ponta-a-ponta", programa, _barra(tmp_path / "segredos"), _barra(tmp_path),
                                 env_extra={"SEGREDO_NO_TESTE": valores["codigo-leitura"],
                                            "SAIDA_DO_PROCURAR": str(saida_do_procurar)})
    assert valores["codigo-leitura"] not in saida and valores["codigo-leitura"] not in erro
    assert "procurar.txt não foi impresso" in saida, saida
    assert saida.splitlines()[-1] == "rc=1 falhas=1", saida


@precisa_bash
@pytest.mark.parametrize("tipo", ["caixa", "leitura", "ponta-a-ponta"])
@pytest.mark.parametrize("enderecos,esperado", [
    ("10.10.0.7 172.17.0.1", "10.10.0.7"),
    ("172.17.0.1 172.31.250.1 10.10.3.200", "10.10.3.200"),
    ("10.10.256.1 10.10.01.2 10.100.0.1 10.10.0.9", "10.10.0.9"),
    ("172.17.0.1 192.168.0.4", None),
    ("", None),
])
def test_ip_da_faixa(tipo, enderecos, esperado):
    codigo, saida, _ = _rodar(tipo, 'ip_da_faixa "$1"', enderecos)
    if esperado is None:
        assert codigo == 1 and saida == ""
    else:
        assert codigo == 0 and saida == esperado + "\n"


FALSOS = """
docker() { printf 'docker %s\\n' "$*" >> "$REGISTRO_FALSO"; }
umount() { printf 'umount %s\\n' "$*" >> "$REGISTRO_FALSO"; }
rm() { printf 'rm %s\\n' "$*" >> "$REGISTRO_FALSO"; }
"""


@precisa_bash
@pytest.mark.parametrize("terminou", [0, 1])
def test_caixa_so_tira_o_servico_quando_nao_chegou_ao_fim(tmp_path, terminou):
    registro = tmp_path / "registro.txt"
    registro.write_bytes(b"")
    programa = FALSOS + f"CRIOU_O_SERVICO=1\nMONTOU_O_CODIGO=1\nTERMINOU={terminou}\nPAROU=1\nlimpar"
    codigo, saida, erro = _rodar("caixa", programa, env_extra={"REGISTRO_FALSO": _barra(registro)})
    feito = registro.read_bytes().decode("utf-8")
    if terminou:
        assert codigo == 0 and feito == "", (feito, saida, erro)
    else:
        assert codigo == 1
        assert "docker rm -f caixa" in feito and "umount /run/caixa-segredo" in feito, feito


@precisa_bash
@pytest.mark.parametrize("terminou", [0, 1])
def test_leitura_so_tira_o_servico_quando_nao_chegou_ao_fim(tmp_path, terminou):
    registro = tmp_path / "registro.txt"
    registro.write_bytes(b"")
    programa = FALSOS + f"TERMINOU={terminou}\nPAROU=1\nlimpar"
    codigo, saida, erro = _rodar("leitura", programa, env_extra={"REGISTRO_FALSO": _barra(registro)})
    feito = registro.read_bytes().decode("utf-8")
    if terminou:
        assert codigo == 0 and feito == "", (feito, saida, erro)
        assert "LEMBRETE" not in saida
    else:
        assert codigo == 1
        assert "docker rm -f leitura" in feito and "rm -rf /run/leitura-codigo" in feito, feito
        assert "LEMBRETE" in saida
