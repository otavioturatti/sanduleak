"""Travas do roteiro de nuvem da Tarefa 15 do plano da caixa (V-20261124-03).

O roteiro roda numa máquina da nuvem, pelo laço de tarefas: sobe o serviço da caixa, roda
o medidor ponta a ponta, gera os quadros a 150 num contêiner separado e envia os quadros.
Aqui se confere, pelo texto, o que não pode faltar nele (as mesmas travas das Tarefas 13
e 14, o código de acesso fora de argumento e do depósito, as opções de segurança iguais às
do serviço, só quadros e registros no depósito) e, com o bash do GNU (o do Git serve) e o
Python local, os trechos que decidem: o comando do contêiner dos quadros, a avaliação da
saída dele, os argumentos do medidor, a conferência de vazamento, a das pastas de quadros
e a lista do código do hospedeiro.

O `ia.tgz` não leva `infra/`: na nuvem, estes testes são pulados com esse motivo.
"""

import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from ia.caixa.hospedeiro.servico import PORTA
from ia.caixa.limites import LIMITES
from ia.caixa.testes import medir_ponta_a_ponta as medir
from ia.comum import pontos as medir_pontos

RAIZ = Path(__file__).resolve().parents[3]
TAREFAS = RAIZ / "infra" / "poc-gcp" / "maquina" / "tarefas"
ROTEIRO = TAREFAS / "V-20261124-03-caixa-ponta-a-ponta.sh"
RODAR_SERVICO_SH = RAIZ / "ia" / "caixa" / "montagem" / "rodar_servico.sh"

pytestmark = pytest.mark.skipif(not TAREFAS.is_dir(),
                                reason="os roteiros de nuvem (infra/poc-gcp/maquina/tarefas/) não vêm no ia.tgz")

VERSAO = "0123456789abcdef"


def _bash():
    """O bash do GNU, ou None (aí os testes que rodam bash são pulados)."""
    bash = shutil.which("bash")
    if bash is None:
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


def _texto() -> str:
    return ROTEIRO.read_bytes().decode("utf-8")


def _codigo(texto: str) -> str:
    """O texto sem as linhas que são só comentário."""
    return "\n".join(l for l in texto.splitlines() if not l.lstrip().startswith("#"))


def _funcao(texto: str, nome: str) -> str:
    achado = re.search(r"^" + re.escape(nome) + r"\(\) \{\n(.*?)^\}$", texto, flags=re.M | re.S)
    assert achado, f"função {nome} não achada"
    return achado.group(1)


def _trecho_python(nome: str) -> str:
    """O programa Python de uma variável NOME='...' do roteiro."""
    achado = re.search(r"^" + nome + r"='(.*?)'$", _texto(), flags=re.M | re.S)
    assert achado, f"sem a variável {nome}"
    return achado.group(1)


def _rodar(programa: str, *argumentos, timeout=60):
    """Carrega o roteiro com source (só define as funções) e roda `programa`."""
    feito = subprocess.run([BASH, "-c", 'source "$ROTEIRO"\n' + programa, "teste", *argumentos],
                           env={**os.environ, "ROTEIRO": str(ROTEIRO).replace("\\", "/")},
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    return (feito.returncode, feito.stdout.decode("utf-8", "replace"),
            feito.stderr.decode("utf-8", "replace"))


def _python(trecho: str, *argumentos):
    feito = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", "-S", "-c", trecho, *map(str, argumentos)],
                           capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    return feito.returncode, feito.stdout.decode("utf-8", "replace"), feito.stderr.decode("utf-8", "replace")


# As travas de todo roteiro de nuvem (as mesmas das Tarefas 13 e 14)


def test_existe_com_lf_sem_travessao_e_bash():
    dados = ROTEIRO.read_bytes()
    assert b"\r" not in dados
    texto = dados.decode("utf-8")
    assert not any(chr(c) in texto for c in range(0x2012, 0x2016))
    assert texto.startswith("#!/bin/bash\n") and texto.endswith("\n")


@precisa_bash
def test_bash_n_sem_saida():
    feito = subprocess.run([BASH, "-n", str(ROTEIRO).replace("\\", "/")], capture_output=True,
                           timeout=60, stdin=subprocess.DEVNULL)
    assert (feito.returncode, feito.stdout, feito.stderr) == (0, b"", b"")


def test_tarefa_e_verificacao_sao_o_nome_do_arquivo():
    texto = _texto()
    assert re.search(r'^TAREFA="' + re.escape(ROTEIRO.stem) + r'"$', texto, flags=re.M)
    assert re.search(r'^VERIFICACAO="V-20261124-03"$', texto, flags=re.M)
    assert ROTEIRO.stem.startswith("V-20261124-03-")


def test_path_inclui_snap_bin():
    linhas = [l for l in _codigo(_texto()).splitlines() if re.search(r"(?<![A-Za-z_])PATH=", l)
              and "PYTHONPATH" not in l]
    assert linhas
    for linha in linhas:
        assert "/snap/bin" in linha, linha


def test_nao_liga_nat_nem_cria_maquina():
    codigo = _codigo(_texto())
    proibido = re.compile(r"gcloud\s+compute|maquina\.sh|\btofu|\bnats?\b|routers?\b|--privileged|"
                          r"ip_masquerade|ligar-maquina|desligar-maquina|--network\s+host|"
                          r"--net\s+host|--pid\s+host|unconfined", re.I)
    assert not proibido.search(codigo), proibido.search(codigo).group(0)
    for achado in re.finditer(r"\bgcloud\b(.*)", codigo):
        assert re.match(r"\s+storage\s+(cp|ls)\b", achado.group(1)), achado.group(0)


def test_toda_parada_imprime_parado_e_sai_com_1():
    texto = _texto()
    assert [l.strip() for l in _funcao(texto, "parar").strip().splitlines()] == ['echo "PARADO: $*"', "exit 1"]
    codigo = _codigo(texto)
    assert len(re.findall(r"(?<![.\w])exit\b", codigo)) == 1
    assert codigo.rstrip().endswith('if [ "${BASH_SOURCE[0]}" = "$0" ]; then\n  principal "$@"\nfi')


def test_tar_abre_sem_dono_nem_modo_do_arquivo():
    codigo = _codigo(_texto())
    extracoes = [l for l in codigo.splitlines() if re.search(r"\btar\s+-x", l)]
    assert extracoes
    for comando in extracoes:
        assert "--no-same-owner" in comando and "--no-same-permissions" in comando, comando
    assert "chmod -R go-w" in codigo
    assert re.search(r"^umask 022$", codigo, flags=re.M)


def test_exige_root():
    assert re.search(r'\[ "\$\(id -u\)" = 0 \] \|\| parar "precisa rodar como root"', _texto())


# A ordem dos passos


def test_ordem_dos_passos():
    corpo = _funcao(_texto(), "principal")
    passos = ["conferir_maquina", "conferir_deposito_livre", "preparar_pastas", "trazer_codigo", "trazer_rodas",
              "garantir_versao_em_uso", "gerar_codigo", "carregar_perfil_da_versao", "subir_servico",
              "esperar_saude", "conferir_codigo_da_imagem", "trazer_lotes", "montar_a_raiz",
              "gerar_os_adversos", "rodar_medidor", "parar_servico", "gerar_quadros_a_150",
              "rodar_sonda", "guardar_registro_do_servico", "enviar_saidas", "enviar_quadros", "limpar"]
    posicoes = [re.search(r"^\s+" + passo + r"$", corpo, flags=re.M) for passo in passos]
    assert all(posicoes), [p for p, achado in zip(passos, posicoes) if not achado]
    inicios = [achado.start() for achado in posicoes]
    assert inicios == sorted(inicios)
    # A limpeza também roda em qualquer saída, e os quadros só vão sem nenhuma falha.
    assert "trap limpar EXIT" in corpo
    assert re.search(r'if \[ "\$\{#FALHAS\[@\]\}" -eq 0 \]; then\n\s+enviar_quadros\n', corpo)


def test_sem_versao_em_uso_traz_a_publicada_e_publica():
    corpo = _funcao(_texto(), "garantir_versao_em_uso")
    assert re.search(r'if \[ ! -e "\$EM_USO" \] && \[ ! -L "\$EM_USO" \]; then\n\s+trazer_versao_publicada\n'
                     r'\s+publicar_a_versao\n', corpo)
    assert "ia.caixa.hospedeiro.publicar conferir" in corpo
    publicar = _funcao(_texto(), "publicar_a_versao")
    assert 'bash "$REPO/ia/caixa/montagem/publicar.sh" "$VERSOES/$VERSAO_PUBLICADA"' in publicar
    assert 'grep -qxF -e "PUBLICADA $VERSAO_PUBLICADA"' in publicar
    trazer = _funcao(_texto(), "trazer_versao_publicada")
    assert "artefatos/caixa/versoes/ultima-publicada.txt" in trazer
    assert "^[0-9a-f]{16}$" in trazer


# O código de acesso


def test_codigo_de_acesso_nasce_na_maquina_e_nunca_vai_a_argumento():
    texto = _texto()
    codigo = _codigo(texto)
    gerar = _funcao(texto, "gerar_codigo")
    # Num tmpfs próprio, de root, 0400; o python3 escreve direto no arquivo.
    assert "mount -t tmpfs -o size=64k,mode=0700,nosuid,nodev,noexec tmpfs \"$PASTA_DO_CODIGO\"" in gerar
    assert ('(umask 077 && python3 -I -B -S -c "import secrets; print(secrets.token_urlsafe(48))" '
            '> "$ARQUIVO_DO_CODIGO")') in gerar
    assert 'chmod 0400 -- "$ARQUIVO_DO_CODIGO"' in gerar
    assert re.search(r"^PASTA_DO_CODIGO=/run/caixa-segredo$", texto, flags=re.M)
    # O token só aparece na geração; o valor nunca é lido pelo bash.
    assert [l for l in codigo.splitlines() if re.search(r"token|secrets", l)] == [
        l for l in gerar.splitlines() if re.search(r"token|secrets", l)]
    for proibido in ('cat -- "$ARQUIVO_DO_CODIGO"', 'cat "$ARQUIVO_DO_CODIGO"', "$(<", "CAIXA_CODIGO",
                     "grep -f", "grep -qF -f", "/dev/shm", "Authorization", "Bearer"):
        assert proibido not in codigo, proibido
    # Só o caminho vai adiante: ao rodar_servico.sh, ao medidor e à conferência de vazamento.
    assert 'rodar_servico.sh" "$EM_USO" "$ARQUIVO_DO_CODIGO"' in codigo
    assert '--codigo-arquivo "$ARQUIVO_DO_CODIGO"' in codigo
    assert 'python3 -I -B -S -c "$VAZAMENTO" "$ARQUIVO_DO_CODIGO" "$MARCA" "$@"' in codigo
    # E é apagado na limpeza, que roda em qualquer saída.
    limpar = _funcao(texto, "limpar")
    assert 'rm -f -- "$ARQUIVO_DO_CODIGO"' in limpar and 'umount "$PASTA_DO_CODIGO"' in limpar


def test_metadados_so_tipo_e_zona():
    codigo = _codigo(_texto())
    assert "service-accounts" not in codigo and "/token" not in codigo
    urls = re.findall(r"computeMetadata/v1/[^\"' ]*", codigo)
    assert urls == ["computeMetadata/v1/instance/$1"]
    ler = _funcao(_texto(), "ler_metadado")
    assert re.search(r"case \"\$1\" in\n\s+machine-type \| zone\) ;;\n\s+\*\) parar ", ler)
    assert re.findall(r"ler_metadado (\S+)\)", codigo) == ["machine-type", "zone"]


@precisa_bash
def test_ler_metadado_recusa_outro_campo():
    codigo, saida, _ = _rodar("ler_metadado instance/service-accounts")
    assert codigo == 1 and "PARADO:" in saida


def test_saidas_conferidas_antes_de_imprimir_e_de_enviar():
    texto = _texto()
    for funcao, arquivo in (("subir_servico", "rodar_servico.txt"), ("rodar_medidor", "medidor.txt"),
                            ("gerar_quadros_a_150", "quadros-150.txt"), ("rodar_sonda", "sonda.txt")):
        corpo = _funcao(texto, funcao)
        assert f'mostrar_conferido "$SAIDA/{arquivo}"' in corpo, funcao
        assert f'cat -- "$SAIDA/{arquivo}"' not in corpo, funcao
    guardar = _funcao(texto, "guardar_registro_do_servico")
    for arquivo in ("servico.log", "registro.json", "medidor.txt", "quadros-150.txt", "sonda.txt",
                    "rodar_servico.txt"):
        assert f'"$SAIDA/{arquivo}"' in guardar, arquivo
    assert '"$ADVERSOS/esperado.json"' in guardar
    assert 'parar "nada foi enviado' in guardar
    assert re.search(r"^MARCA=SDLK-MARCA$", texto, flags=re.M)


# O depósito: só registros e quadros, nunca PDF


def _envios(codigo: str) -> list:
    """Os `gcloud storage cp` cujo último argumento é o depósito: (origens, destino), sem as
    opções e os redirecionamentos."""
    envios = []
    for linha in codigo.splitlines():
        if "gcloud storage cp" not in linha:
            continue
        resto = linha.split("gcloud storage cp", 1)[1]
        partes = []
        for parte in re.findall(r'"[^"]*"\*?|[^\s"]+', resto):
            if re.match(r"^(\d?[<>]|&>|\|\||;|then$|\\$|\))", parte):
                break   # o fim dos argumentos: redirecionamento, fim do $( ), da linha ou do if
            if not parte.startswith("--"):
                partes.append(parte)
        destino = partes[-1]
        if destino.startswith('"$DEPOSITO/'):
            envios.append((partes[:-1], destino))
    return envios


def test_so_envia_registros_e_quadros():
    envios = _envios(_codigo(_texto()))
    assert envios == [
        (['"${enviados[@]}"'], '"$DEPOSITO/saidas/caixa/$TAREFA/"'),
        (['"$QUADROS/$lote/$dpi/"*'], '"$DEPOSITO/quadros/$lote/$dpi/"'),
    ]
    saidas = _funcao(_texto(), "enviar_saidas")
    assert ('for arquivo in "$SAIDA/registro.json" "$SAIDA/servico.log" "$ADVERSOS/esperado.json"; do'
            in saidas)
    quadros = _funcao(_texto(), "enviar_quadros")
    # Conferidos antes, nenhum PDF, nada por cima do que já existe.
    assert "find \"$QUADROS\" -iname '*.pdf'" in quadros
    assert '"$PASTA_DE_QUADROS"' in quadros
    # A conferência de que nada vai por cima roda no começo e de novo antes do primeiro envio,
    # e o próprio envio não sobrescreve (--no-clobber).
    assert quadros.index("conferir_deposito_livre") < quadros.index("gcloud storage cp")
    assert 'gcloud storage cp --no-clobber "$QUADROS/$lote/$dpi/"* "$DEPOSITO/quadros/$lote/$dpi/"' in quadros
    estado = _funcao(_texto(), "estado_no_deposito")
    assert 'gcloud storage ls "$DEPOSITO/quadros/$1/$2/"' in estado
    assert "conferir_deposito_livre" in _funcao(_texto(), "principal")


def test_gcloud_nos_lacos_sem_a_entrada_do_laco():
    # Dentro de "while read ... < <(pastas_de_quadros)", um comando que lê a entrada padrão
    # comeria as linhas seguintes do laço: todo gcloud e python3 ali dentro leem de /dev/null.
    texto = _texto()
    livre = _funcao(texto, "conferir_deposito_livre")
    assert "estado_no_deposito \"$lote\" \"$dpi\"" in livre
    assert not re.search(r"\b(gcloud|python3)\b", livre)
    for nome in ("enviar_quadros", "estado_no_deposito"):
        # As linhas continuadas (barra no fim) juntas: o redirecionamento pode estar na seguinte.
        corpo = re.sub(r"\\\n\s*", " ", _funcao(texto, nome))
        chamadas = [l for l in corpo.splitlines()
                    if re.search(r"\b(gcloud|python3)\b", l) and not l.lstrip().startswith("#")]
        assert chamadas, nome
        for linha in chamadas:
            assert "</dev/null" in linha, (nome, linha)


@precisa_bash
def test_pastas_de_quadros_que_vao_ao_deposito():
    codigo, saida, erro = _rodar("pastas_de_quadros")
    assert codigo == 0, erro
    assert saida.splitlines() == [
        "L-20261121-04 200 servico", "L-20261121-01 200 servico", "L-20261121-05 200 servico",
        "L-20261121-06 200 servico", "L-20261121-04 150 abridor_de_teste",
        "L-20261121-05 150 abridor_de_teste", "L-20261121-06 150 abridor_de_teste"]


def test_lotes_e_valores_iguais_aos_do_medidor():
    texto = _texto()
    assert re.search(r"^LOTES_DA_TAREFA=\(" + " ".join(medir.LOTES) + r"\)$", texto, flags=re.M)
    assert re.search(r"^DPI_DO_SERVICO=" + str(LIMITES.dpi) + "$", texto, flags=re.M)
    assert re.search(r"^PORTA_DO_SERVICO=" + str(PORTA) + "$", texto, flags=re.M)
    assert re.search(r"^DOCUMENTOS_POR_LOTE=" + str(medir.DOCUMENTOS_POR_LOTE) + "$", texto, flags=re.M)
    assert re.search(r'^URL_DO_SERVICO="http://127\.0\.0\.1:\$PORTA_DO_SERVICO"$', texto, flags=re.M)
    # Os lotes só dos quadros a 150 são os do plano (sem o L-20261121-01).
    assert re.search(r"^LOTES_A_150=\(L-20261121-04 L-20261121-05 L-20261121-06\)$", texto, flags=re.M)


# O depósito: o que é "livre", e o envio de verdade com um gcloud falso


GCLOUD_FALSO = r"""
gcloud() {
  # Lê a entrada padrão, como um programa que lê: sem </dev/null, comeria o laço.
  cat >/dev/null
  local destino="${@: -1}" marca arquivo
  marca="$ESTADO/$(printf '%s' "$destino" | tr '/:' '__')"
  echo "$*" >> "$ESTADO/chamadas"
  case "$2" in
    ls)
      if [ -f "$marca" ]; then cat -- "$marca"; return 0; fi
      case "${FALHA_DO_LS:-}" in
        rede) echo "ERROR: (gcloud.storage.ls) HTTPError 503: servidor indisponível" >&2; return 1 ;;
        vazio) return 0 ;;
      esac
      echo "ERROR: (gcloud.storage.ls) One or more URLs matched no objects." >&2
      return 1
      ;;
    cp)
      [ "$3" = --no-clobber ] || { echo "sem --no-clobber" >&2; return 9; }
      if [ -n "${PULAR:-}" ] && [ "$destino" = "$PULAR" ]; then
        echo "Skipping existing destination item (no-clobber): ${destino}x.quadros" >&2
        return 0
      fi
      for arquivo in "${@:4:$#-4}"; do
        printf '%s%s\n' "$destino" "$(basename -- "$arquivo")" >> "$marca"
      done
      return 0
      ;;
  esac
  return 7
}
python3() {
  cat >/dev/null
  echo "PASTA conferida"
}
"""


def _estado(tmp_path):
    estado = tmp_path / "estado"
    estado.mkdir()
    return str(estado).replace("\\", "/")


@precisa_bash
@pytest.mark.parametrize("falha, esperado", [("nada", "livre"), ("vazio", "livre")])
def test_estado_no_deposito_livre(tmp_path, falha, esperado):
    programa = GCLOUD_FALSO + 'ESTADO="$1"; FALHA_DO_LS="$2"; DEPOSITO=gs://teste\n' \
        'estado_no_deposito L-20261121-04 200; echo "ESTADO=$ESTADO_NO_DEPOSITO"'
    codigo, saida, erro = _rodar(programa, _estado(tmp_path), falha)
    assert codigo == 0, (saida, erro)
    assert saida.strip().splitlines()[-1] == f"ESTADO={esperado}"


@precisa_bash
def test_estado_no_deposito_outro_erro_para(tmp_path):
    programa = GCLOUD_FALSO + 'ESTADO="$1"; FALHA_DO_LS=rede; DEPOSITO=gs://teste\n' \
        'estado_no_deposito L-20261121-04 200; echo "ESTADO=$ESTADO_NO_DEPOSITO"'
    codigo, saida, _ = _rodar(programa, _estado(tmp_path))
    assert codigo == 1
    ultima = saida.strip().splitlines()[-1]
    assert ultima.startswith("PARADO: não deu para saber se quadros/L-20261121-04/200/ existe no depósito")
    assert "HTTPError 503: servidor indisponível" in ultima
    assert "ESTADO=" not in saida


@precisa_bash
def test_conferir_deposito_livre_consulta_as_sete(tmp_path):
    estado = _estado(tmp_path)
    programa = GCLOUD_FALSO + 'ESTADO="$1"; DEPOSITO=gs://teste\nconferir_deposito_livre; echo LIVRE'
    codigo, saida, erro = _rodar(programa, estado)
    assert codigo == 0, (saida, erro)
    assert saida.strip().splitlines()[-1] == "LIVRE"
    chamadas = (tmp_path / "estado" / "chamadas").read_text(encoding="utf-8").splitlines()
    assert len(chamadas) == 7 and all(c.startswith("storage ls gs://teste/quadros/") for c in chamadas)


@precisa_bash
def test_conferir_deposito_livre_para_se_existe(tmp_path):
    estado = _estado(tmp_path)
    (tmp_path / "estado" / "gs___teste_quadros_L-20261121-05_150_").write_text(
        "gs://teste/quadros/L-20261121-05/150/manifesto.json\n", encoding="utf-8")
    programa = GCLOUD_FALSO + 'ESTADO="$1"; DEPOSITO=gs://teste\nconferir_deposito_livre; echo LIVRE'
    codigo, saida, _ = _rodar(programa, estado)
    assert codigo == 1 and "LIVRE" not in saida
    assert saida.strip().splitlines()[-1] == (
        "PARADO: quadros/L-20261121-05/150/ já existe no depósito; nada é enviado por cima "
        "(decisão do coordenador)")


def _quadros_locais(tmp_path):
    quadros = tmp_path / "quadros"
    for lote, dpi in [("L-20261121-04", 200), ("L-20261121-01", 200), ("L-20261121-05", 200),
                      ("L-20261121-06", 200), ("L-20261121-04", 150), ("L-20261121-05", 150),
                      ("L-20261121-06", 150)]:
        pasta = quadros / lote / str(dpi)
        pasta.mkdir(parents=True)
        (pasta / "manifesto.json").write_text("{}", encoding="utf-8")
        (pasta / "laudo.quadros").write_bytes(b"x")
    return str(quadros).replace("\\", "/")


@precisa_bash
def test_enviar_quadros_envia_as_sete(tmp_path):
    programa = GCLOUD_FALSO + ('ESTADO="$1"; QUADROS="$2"; VERSAO=0123456789abcdef; DEPOSITO=gs://teste\n'
                               'enviar_quadros; echo "ENVIADOS=$ENVIADOS"')
    codigo, saida, erro = _rodar(programa, _estado(tmp_path), _quadros_locais(tmp_path))
    assert codigo == 0, (saida, erro)
    linhas = saida.strip().splitlines()
    assert linhas[-1] == "ENVIADOS=sim"
    assert len([l for l in linhas if l.startswith("ENVIADOS quadros/")]) == 7
    assert "QUADROS ENVIADOS: 7 de 7 pastas" in linhas
    cps = [c for c in (tmp_path / "estado" / "chamadas").read_text(encoding="utf-8").splitlines()
           if c.startswith("storage cp")]
    assert len(cps) == 7 and all(c.startswith("storage cp --no-clobber ") for c in cps)


@precisa_bash
def test_enviar_quadros_para_se_o_no_clobber_pulou(tmp_path):
    programa = GCLOUD_FALSO + ('ESTADO="$1"; QUADROS="$2"; VERSAO=0123456789abcdef; DEPOSITO=gs://teste\n'
                               'PULAR=gs://teste/quadros/L-20261121-01/200/\n'
                               'enviar_quadros; echo "ENVIADOS=$ENVIADOS"')
    codigo, saida, _ = _rodar(programa, _estado(tmp_path), _quadros_locais(tmp_path))
    assert codigo == 1
    ultima = saida.strip().splitlines()[-1]
    assert ultima.startswith("PARADO: quadros/L-20261121-01/200/: o depósito já tinha arquivo")
    assert "ENVIADOS=sim" not in saida


def test_enviar_quadros_confere_as_sete_no_fim():
    corpo = _funcao(_texto(), "enviar_quadros")
    assert 'enviadas=$((enviadas + 1))' in corpo
    assert re.search(r'\[ "\$enviadas" = "\$\(pastas_de_quadros \| wc -l\)" \] \\\n\s+\|\| parar ', corpo)
    assert corpo.index('[ "$enviadas" =') < corpo.index("ENVIADOS=sim")


# A terceira chamada de pastas_de_quadros (o laço do envio) sai com uma pasta a menos.
UMA_PASTA_A_MENOS = r"""
pastas_de_quadros() {
  local n
  n="$(cat "$ESTADO/vezes" 2>/dev/null || echo 0)"
  n=$((n + 1))
  echo "$n" > "$ESTADO/vezes"
  printf '%s\n' "L-20261121-04 200 servico" "L-20261121-01 200 servico" "L-20261121-05 200 servico" \
    "L-20261121-06 200 servico" "L-20261121-04 150 abridor_de_teste" "L-20261121-05 150 abridor_de_teste"
  [ "$n" = 3 ] || printf '%s\n' "L-20261121-06 150 abridor_de_teste"
}
"""


@precisa_bash
def test_enviar_quadros_para_se_faltou_pasta(tmp_path):
    programa = GCLOUD_FALSO + UMA_PASTA_A_MENOS + (
        'ESTADO="$1"; QUADROS="$2"; VERSAO=0123456789abcdef; DEPOSITO=gs://teste\n'
        'enviar_quadros; echo "ENVIADOS=$ENVIADOS"')
    codigo, saida, _ = _rodar(programa, _estado(tmp_path), _quadros_locais(tmp_path))
    assert codigo == 1
    assert saida.strip().splitlines()[-1] == "PARADO: só 6 das 7 pastas de quadros foram enviadas"
    assert "ENVIADOS=sim" not in saida


def test_pasta_de_quadros_confere_o_dpi_de_cada_quadro(tmp_path):
    trecho = _trecho_python("PASTA_DE_QUADROS")
    pasta = tmp_path / "L-20261121-04" / "150"
    pasta.mkdir(parents=True)
    documentos = []
    for n, dpi in ((1, 150), (2, 200)):
        dados = medir_pontos.montar_cabecalho(2, 1, 1, 1, dpi) + bytes(6)
        (pasta / f"laudo{n}.quadros").write_bytes(dados)
        documentos.append({"id": f"laudo{n}", "pdf_sha256": "1" * 64, "paginas": 1, "bytes": len(dados),
                           "quadros_sha256": hashlib.sha256(dados).hexdigest()})
    medir.gravar_manifesto_de_quadros(pasta, "L-20261121-04", 150, VERSAO, "abridor_de_teste", documentos)
    resultado, saida, erro = _python(trecho, pasta, "L-20261121-04", "150", "abridor_de_teste", VERSAO, "2")
    assert resultado != 0
    assert "laudo2" in erro and "dpi" in erro


# O contêiner dos quadros a 150


COM_VALOR = {"--name", "--network", "--ip", "--cgroupns", "--memory", "--pids-limit", "--tmpfs",
             "--cap-drop", "--cap-add", "--device", "--security-opt", "-v", "-e", "-p", "--restart",
             "--cidfile", "-w", "--entrypoint"}
SEM_VALOR = {"--rm", "-d", "--read-only"}


def _pares(opcoes) -> list:
    pares = []
    i = 0
    while i < len(opcoes):
        opcao = opcoes[i]
        if opcao in SEM_VALOR:
            pares.append((opcao, None))
            i += 1
        elif opcao in COM_VALOR:
            pares.append((opcao, opcoes[i + 1]))
            i += 2
        else:
            raise AssertionError(f"opção do docker run que o teste não conhece: {opcao}")
    return pares


def _bloco_de_opcoes(texto: str) -> list:
    achado = re.search(r"local -a opcoes=\(\n(.*?)\n  \)\n", texto, flags=re.S)
    assert achado, "sem o bloco local -a opcoes=( ... )"
    return shlex.split(achado.group(1))


SO_DO_SERVICO = Counter([
    ("-d", None), ("--name", "$NOME_DO_SERVICO"), ("--restart", "no"), ("--network", "$REDE"),
    ("--ip", "$IP_DO_SERVICO"), ("-v", "$CODIGO:/run/segredo/codigo:ro"),
    ("-e", "CAIXA_CODIGO_ARQUIVO=/run/segredo/codigo"), ("-p", "$ENDERECO_PUBLICADO:$PORTA:8090"),
    ("--cidfile", "$ARQUIVO_DO_ID"),
])
SO_DOS_QUADROS = Counter([
    ("--rm", None), ("--name", "$NOME_DOS_QUADROS"), ("--network", "none"),
    ("-v", "$REPO/ia:/repo/ia:ro"), ("-w", "/repo"), ("-v", "$LOTES:/lotes:ro"),
    ("-v", "$QUADROS:/quadros"), ("--entrypoint", "/bin/dash"),
])


def test_quadros_com_as_opcoes_de_seguranca_do_servico():
    quadros = Counter(_pares(_bloco_de_opcoes(_funcao(_texto(), "gerar_quadros_a_150") + "\n")))
    servico = Counter(_pares(_bloco_de_opcoes(RODAR_SERVICO_SH.read_bytes().decode("utf-8"))))
    assert servico - SO_DO_SERVICO + SO_DO_SERVICO == servico, "o serviço mudou o que só ele tem"
    assert quadros - SO_DOS_QUADROS + SO_DOS_QUADROS == quadros, "os quadros mudaram o que só eles têm"
    assert quadros - SO_DOS_QUADROS == servico - SO_DO_SERVICO
    # O que importa está lá (degrau A3), e nada de porta, código ou rede.
    for par in (("--read-only", None), ("--cap-drop", "ALL"), ("--device", "/dev/kvm"),
                ("--security-opt", "no-new-privileges"), ("--security-opt", "apparmor=$PERFIL"),
                ("--security-opt", "seccomp=$DIR/seccomp-caixa.json"), ("-v", "$DIR:/versoes/$VERSAO:ro"),
                ("--network", "none")):
        assert quadros[par] == 1, par
    assert not any(opcao in ("-p", "-e", "--ip") for opcao, _ in quadros)


def test_quadros_pela_imagem_da_versao_e_saem_sempre():
    corpo = _funcao(_texto(), "gerar_quadros_a_150")
    assert ('timeout -k 30 "$PRAZO_DOS_QUADROS_S" docker run "${opcoes[@]}" "$IMAGEM" -c "$comando"'
            in corpo)
    assert 'docker rm -f "$NOME_DOS_QUADROS"' in corpo
    assert re.search(r'^NOME_DOS_QUADROS="caixa-quadros-\$\$"$', _texto(), flags=re.M)
    assert 'docker rm -f "$NOME_DOS_QUADROS"' in _funcao(_texto(), "limpar")
    # O serviço para antes (nada mais roda nele), e o log é guardado depois.
    parar = _funcao(_texto(), "parar_servico")
    assert 'docker stop -t "$PRAZO_DA_PARADA_S" "$NOME_DO_SERVICO"' in parar


@precisa_bash
def test_comando_dos_quadros():
    codigo, saida, erro = _rodar('VERSAO=' + VERSAO + '\ncomando_dos_quadros')
    assert codigo == 0, erro
    assert saida == (
        "/bin/mount -o remount,rw cgroup2 /sys/fs/cgroup && exec /usr/bin/python3 -B -s -m "
        "ia.caixa.testes.gerar_quadros --versao /versoes/" + VERSAO + " --trabalho /run/caixa --dpi 150"
        " --lote L-20261121-04=/lotes/L-20261121-04:/lotes/registros/L-20261121-04.json"
        " --lote L-20261121-05=/lotes/L-20261121-05:/lotes/registros/L-20261121-05.json"
        " --lote L-20261121-06=/lotes/L-20261121-06:/lotes/registros/L-20261121-06.json"
        " --destino /quadros\n")
    # Sem --sem-cgroup-por-maquina: o degrau A3, com o cgroup por máquina virtual.
    assert "--sem-cgroup-por-maquina" not in saida


QUADROS_OK = "".join(f"QUADROS {lote} dpi=150 documentos=24 paginas=24\n"
                     for lote in ("L-20261121-04", "L-20261121-05", "L-20261121-06")) + \
    "RESULTADO QUADROS: dpi=150 falhas=0\n"


@precisa_bash
@pytest.mark.parametrize("texto, codigo, esperado", [
    (QUADROS_OK, 0, 0),
    (QUADROS_OK, 1, 1),
    (QUADROS_OK.replace("RESULTADO QUADROS: dpi=150 falhas=0", "RESULTADO QUADROS: dpi=150 falhas=2"), 0, 1),
    (QUADROS_OK.replace("QUADROS L-20261121-05 dpi=150 documentos=24 paginas=24\n", ""), 0, 1),
    (QUADROS_OK.replace("L-20261121-06 dpi=150 documentos=24", "L-20261121-06 dpi=150 documentos=23"), 0, 1),
    (QUADROS_OK.replace("dpi=150", "dpi=200"), 0, 1),
])
def test_avaliar_quadros(tmp_path, texto, codigo, esperado):
    arquivo = tmp_path / "quadros.txt"
    arquivo.write_bytes(texto.encode("utf-8"))
    resultado, _, erro = _rodar('avaliar_quadros "$1" "$2"', str(arquivo).replace("\\", "/"), str(codigo))
    assert resultado == esperado, erro


# O medidor


@precisa_bash
def test_argumentos_do_medidor():
    codigo, saida, erro = _rodar("TIPO=n2-standard-4\nZONA=us-central1-a\nargumentos_do_medidor")
    assert codigo == 0, erro
    argumentos = saida.splitlines()
    pares = dict(zip(argumentos[::2], argumentos[1::2]))
    assert pares["--url"] == "http://127.0.0.1:8090"
    assert pares["--codigo-arquivo"] == "/run/caixa-segredo/codigo"
    assert pares["--raiz"] == "/mnt/raiz-caixa" and pares["--quadros"] == "/opt/caixa/quadros"
    assert pares["--adversos"] == "/opt/caixa/adversos"
    assert pares["--verificacao"] == "V-20261124-03" and pares["--conteiner"] == "caixa"
    assert [v for k, v in zip(argumentos[::2], argumentos[1::2]) if k == "--lote"] == [
        f"{lote}=/opt/caixa/lotes/{lote}:/opt/caixa/lotes/registros/{lote}.json" for lote in medir.LOTES]
    # E o medidor aceita esses argumentos.
    args = medir._ler_argumentos(argumentos)
    assert [nome for nome, _, _ in args.lote] == list(medir.LOTES)


def test_medidor_com_as_rodas_e_prazo():
    corpo = _funcao(_texto(), "rodar_medidor")
    assert ('PYTHONPATH="$PY310" timeout -k 30 "$PRAZO_DO_MEDIDOR_S" python3 -B -m '
            'ia.caixa.testes.medir_ponta_a_ponta') in corpo
    assert '"RESULTADO PONTA A PONTA: falhas=0"' in corpo


# Os trechos em Python do roteiro


def test_vazamento(tmp_path):
    trecho = _trecho_python("VAZAMENTO")
    codigo = "Ab3-" * 16
    arquivo_do_codigo = tmp_path / "codigo"
    arquivo_do_codigo.write_text(codigo + "\n", encoding="ascii")
    limpo = tmp_path / "limpo.log"
    limpo.write_text('{"evento": "abrir"}\n', encoding="utf-8")
    com_codigo = tmp_path / "com-codigo.log"
    com_codigo.write_text("cabeçalho Bearer " + codigo + "\n", encoding="utf-8")
    com_marca = tmp_path / "com-marca.log"
    com_marca.write_bytes(b"%SDLK-MARCA-QUE-NAO-PODE-VAZAR\n")
    assert _python(trecho, arquivo_do_codigo, "SDLK-MARCA", limpo)[0] == 0
    resultado, saida, erro = _python(trecho, arquivo_do_codigo, "SDLK-MARCA", limpo, com_codigo, com_marca)
    assert resultado == 1
    assert "com-codigo.log: o código de acesso" in saida and "com-marca.log: a marca SDLK-MARCA" in saida
    assert codigo not in saida and codigo not in erro
    # Sem conseguir ler, não passa.
    assert _python(trecho, arquivo_do_codigo, "SDLK-MARCA", tmp_path / "nao-existe.log")[0] == 2
    vazio = tmp_path / "vazio"
    vazio.write_text("", encoding="ascii")
    assert _python(trecho, vazio, "SDLK-MARCA", limpo)[0] == 2


def _pasta_de_quadros(tmp_path, origem="servico", dpi=200):
    pasta = tmp_path / "L-20261121-04" / str(dpi)
    pasta.mkdir(parents=True)
    documentos = []
    for n in (1, 2):
        dados = medir_pontos.montar_cabecalho(n, 1, 1, 1, dpi) + bytes(3 * n)
        (pasta / f"laudo{n}.quadros").write_bytes(dados)
        documentos.append({"id": f"laudo{n}", "pdf_sha256": "1" * 64, "paginas": 1, "bytes": len(dados),
                           "quadros_sha256": hashlib.sha256(dados).hexdigest()})
    medir.gravar_manifesto_de_quadros(pasta, "L-20261121-04", dpi, VERSAO, origem, documentos)
    return pasta


def test_pasta_de_quadros(tmp_path):
    trecho = _trecho_python("PASTA_DE_QUADROS")
    pasta = _pasta_de_quadros(tmp_path)
    argumentos = (pasta, "L-20261121-04", "200", "servico", VERSAO, "2")
    resultado, saida, erro = _python(trecho, *argumentos)
    assert resultado == 0, erro
    assert saida.strip() == "PASTA L-20261121-04/200 documentos=2 paginas=2 origem=servico"
    # Origem, versão ou contagem diferentes do esperado não passam.
    assert _python(trecho, pasta, "L-20261121-04", "200", "abridor_de_teste", VERSAO, "2")[0] != 0
    assert _python(trecho, pasta, "L-20261121-04", "200", "servico", "f" * 16, "2")[0] != 0
    assert _python(trecho, pasta, "L-20261121-04", "200", "servico", VERSAO, "24")[0] != 0


@pytest.mark.parametrize("estragar", ["pdf", "outro", "sobra", "bytes"])
def test_pasta_de_quadros_recusa(tmp_path, estragar):
    trecho = _trecho_python("PASTA_DE_QUADROS")
    pasta = _pasta_de_quadros(tmp_path)
    if estragar == "pdf":
        (pasta / "laudo1.pdf").write_bytes(b"%PDF-1.7\n")
    elif estragar == "outro":
        (pasta / "notas.txt").write_text("x", encoding="ascii")
    elif estragar == "sobra":
        (pasta / "laudo3.quadros").write_bytes(b"x")
    else:
        with open(pasta / "laudo1.quadros", "ab") as arquivo:
            arquivo.write(b"x")
    assert _python(trecho, pasta, "L-20261121-04", "200", "servico", VERSAO, "2")[0] != 0


def test_lista_do_codigo_e_a_copia_do_montar_hospedeiro():
    trecho = _trecho_python("LISTA_DO_CODIGO")
    resultado, saida, erro = _python(trecho, RAIZ)
    assert resultado == 0, erro
    caminhos = [linha.split("  ", 1)[1] for linha in saida.splitlines()]
    assert all(re.fullmatch(r"[0-9a-f]{64}", linha.split("  ", 1)[0]) for linha in saida.splitlines())
    for presente in ("ia/__init__.py", "ia/caixa/limites.py", "ia/caixa/hospedeiro/partida.py",
                     "ia/caixa/hospedeiro/executor.py", "ia/comum/pontos.py"):
        assert presente in caminhos, presente
    for caminho in caminhos:
        partes = caminho.split("/")
        assert "testes" not in partes and "__pycache__" not in partes, caminho
        assert not caminho.startswith(("ia/caixa/dentro/", "ia/caixa/montagem/")), caminho
        assert not caminho.endswith(".pyc") and partes[1] in ("__init__.py", "comum", "caixa"), caminho
    # Em ordem, para a comparação com a lista da imagem ser texto contra texto.
    assert saida.splitlines() == sorted(saida.splitlines())
    assert len(caminhos) == len(set(caminhos))
    # O mesmo critério do montar_hospedeiro.sh (tar com essas exclusões).
    montar = (RAIZ / "ia" / "caixa" / "montagem" / "montar_hospedeiro.sh").read_bytes().decode("utf-8")
    assert ("--exclude=testes --exclude=ia/caixa/dentro --exclude=ia/caixa/montagem \\\n"
            "    --exclude=__pycache__ --exclude='*.pyc' -cf - ia/__init__.py ia/comum ia/caixa") in montar


def test_conferencia_do_codigo_da_imagem_sem_rede_e_sem_capacidades():
    corpo = _funcao(_texto(), "conferir_codigo_da_imagem")
    assert ("docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \\\n"
            "    --user 65534:65534 --memory 512m --pids-limit 64 --entrypoint /usr/bin/python3 \"$IMAGEM\"") in corpo
    assert '-I -B -S -c "$LISTA_DO_CODIGO" /app' in corpo
    assert 'python3 -I -B -S -c "$LISTA_DO_CODIGO" "$REPO"' in corpo
    assert 'parar "o código do hospedeiro em $REPO não é o da imagem' in corpo


def test_raiz_montada_so_de_leitura_e_conferida():
    corpo = _funcao(_texto(), "montar_a_raiz")
    assert 'mount -o loop,ro,nosuid,nodev -- "$DIR/raiz.ext4" "$RAIZ_MONTADA"' in corpo
    assert '["raiz"]["dentro_sha256"]' in corpo
    assert re.search(r"^RAIZ_MONTADA=/mnt/raiz-caixa$", _texto(), flags=re.M)
    assert 'umount -R "$RAIZ_MONTADA"' in _funcao(_texto(), "limpar")
