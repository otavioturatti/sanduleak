#!/bin/bash
# Suíte no Linux, como root, com o poppler e no Python 3.10 (Tarefa 13 do plano da caixa,
# 24/11/2026; escopo da decisão R44).
#
# Mais de 100 testes da caixa só rodam em Linux, como root e com o poppler (as marcas de
# ia/caixa/testes/marcas.py); no computador do time eles aparecem pulados. E a regra de
# Python 3.10 do módulo, do contrato e do simulador só fica provada rodando no 3.10. Este
# roteiro roda essas pastas numa máquina da nuvem, com o python3 do Ubuntu 22.04 (3.10), e
# reprova se algum teste ficar pulado por falta de ambiente, de pacote ou de laudo.
#
# Roda na fila "caixa", pelo laço de tarefas, numa máquina sem internet. Do depósito vêm o
# código (codigo/caixa-v1/ia.tgz, com o ia/, os laudos fictícios e os quatro arquivos de
# EXTRAS_DO_PACOTE) e as rodas para cp310 em Linux (artefatos/caixa/rodas-py310/: pytest,
# pypdf, cryptography, Pillow, PyMuPDF e as dependências). Em ordem, em /opt/caixa-testes:
#   1. a máquina: root e Python 3.10 (senão para); núcleo, poppler, /dev/kvm e as opções de
#      montagem do /tmp, só para o registro;
#   2. traz e abre o código em repo/, sem o dono e o modo de dentro do tar, sem escrita para
#      grupo e outros (umask 022); para se faltar arquivo do pacote ou se houver menos de 3
#      laudos fictícios; avisa, sem mudar nada, roteiros .sh com fim de linha CRLF;
#   3. traz as rodas, para se houver duas do mesmo pacote, e abre cada uma com
#      python3 -m zipfile -e em py310/; confere que cada pacote de PACOTES_FIXADOS vem de
#      py310/, na versão fixada, e que as partes binárias de cryptography, Pillow e PyMuPDF
#      carregam;
#   4. grava em saida/pdfinfo-amostra.txt a saída de pdfinfo -box -f 1 -l 1 de um
#      pdf_simples(1, rotacao=90) (a página girada da Review Focus);
#   5. em repo/, roda como root
#        PYTHONPATH=/opt/caixa-testes/py310 python3 -X utf8 -m pytest ia/caixa ia/comum \
#          ia/contrato ia/modulo ia/simulador -q -p no:cacheprovider -rs
#      com prazo, guardando tudo em saida/pytest.log (que também vai para este registro);
#   6. envia pytest.log e pdfinfo-amostra.txt para saidas/caixa/<tarefa>/;
#   7. imprime "RESULTADO TESTES LINUX: <última linha do pytest>" e o veredito: "APROVADO: ..."
#      ou "PARADO: reprovado: <motivos>". Reprova (código 1) com falha ou erro, com o pytest
#      saindo diferente de 0, sem nenhum teste passado, ou com algum teste pulado por um motivo
#      fora da lista permitida (PULOS_PERMITIDOS, motivo exatamente igual): "requer Linux",
#      "requer root", "requer cryptography", "requer /usr/bin/unshare", "sem bash do GNU",
#      um importorskip sem o pacote, ou qualquer motivo novo, reprovam.
#   As cópias do depósito que falham dizem a última linha do erro do gcloud.
#
# ia/leitura fica de fora: ela roda no próprio contêiner, com numpy e cv2 (R44).
#
# A última linha do registro diz o resultado: "APROVADO: ..." ou "PARADO: ...".
#
# Nenhum dado de saúde, nenhum documento real e nenhum segredo passam por aqui: os PDFs dos
# testes são fictícios, gerados por código. O roteiro não liga NAT nem cria máquina.
#
# O roteiro é feito de funções e só roda quando executado (o laço roda com bash). Carregado
# com source, pelos testes, só define as funções.
set -u
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
umask 022

DEPOSITO="gs://sanduleak-exemplo-poc"
TAREFA="V-20261124-01-caixa-testes-linux"
BASE=/opt/caixa-testes
REPO=$BASE/repo
RODAS=$BASE/rodas
PY310=$BASE/py310
SAIDA=$BASE/saida
ALVOS_DO_PYTEST=(ia/caixa ia/comum ia/contrato ia/modulo ia/simulador)
# Os laudos fictícios que os testes do módulo usam (só dado sintético), no pacote de código.
LAUDOS_FICTICIOS=poc/laudos-sinteticos/lote_nunca_visto_2/laudos
# Os arquivos de fora do ia/ que os testes do módulo e do simulador leem, também no pacote:
# o registro do lote do teste do módulo, os dois roteiros de máquina do módulo e o guia.
EXTRAS_DO_PACOTE=(poc/testes/lotes/L-20261121-04.json infra/poc-gcp/maquina/empacotar-modulo.sh
  infra/poc-gcp/maquina/montar-imagem-modulo.sh docs/simulador.html)
# Prazo do pytest, em segundos (estimativa: as cinco pastas levam de 10 a 30 minutos; no
# computador do time, contrato, comum, módulo e simulador levaram 11 min 47 s).
PRAZO_DO_PYTEST_S=3600
# Os pacotes de fora que os testes importam, com a versão fixada (o nome é o do import).
PACOTES_FIXADOS="pytest=9.0.2 pypdf=6.11.0 cryptography=50.0.0 PIL=12.1.1 pymupdf=1.27.2"
# Lista permitida de pulos: só estes motivos, exatamente iguais, podem ficar pulados; qualquer
# outro reprova. O porquê de cada um:
#   requer /dev/kvm: a máquina desta tarefa não precisa de virtualização aninhada;
#   o registro da medida ...: o pacote não leva poc/testes/caixa/ (o hash do jailer é
#     conferido de novo pela Tarefa 14, contra versoes_fixadas.json);
#   caminho com letra de unidade ...: teste só do Windows;
#   como root, a permissão ...: o teste prova uma recusa por permissão, que root não tem;
#   os roteiros de nuvem ...: o pacote nunca leva infra/poc-gcp/maquina/tarefas/.
PULOS_PERMITIDOS=(
  "requer /dev/kvm"
  "o registro da medida (poc/testes/caixa/V-20261123-03) não vem no ia.tgz"
  "caminho com letra de unidade só no Windows"
  "como root, a permissão do arquivo não barra a escrita"
  "os roteiros de nuvem (infra/poc-gcp/maquina/tarefas/) não vêm no ia.tgz"
)
CODIGO_DO_PYTEST=""
ERRO_DO_GCLOUD=""

parar() {
  echo "PARADO: $*"
  exit 1
}

agora() {
  date -u +%H:%M:%S
}

ultima_linha_de() {
  # ultima_linha_de ARQUIVO: a última linha não vazia.
  sed '/^[[:space:]]*$/d' -- "$1" | tail -n 1
}

copiar_no_deposito() {
  # copiar_no_deposito ORIGEM... DESTINO: gcloud storage cp, sem a saída normal. Na falha, a
  # última linha não vazia do erro fica em ERRO_DO_GCLOUD (o gcloud aqui só copia arquivos do
  # projeto: a mensagem não tem segredo) e devolve 1.
  local erro
  if erro="$(gcloud storage cp "$@" 2>&1 >/dev/null)"; then
    ERRO_DO_GCLOUD=""
    return 0
  fi
  ERRO_DO_GCLOUD="$(printf '%s\n' "$erro" | sed '/^[[:space:]]*$/d' | tail -n 1)"
  return 1
}

conferir_maquina() {
  local python
  echo "== máquina ($(agora))"
  [ "$(id -u)" = 0 ] || parar "precisa rodar como root"
  uname -r
  echo "sistema: $(. /etc/os-release && echo "$PRETTY_NAME")"
  echo "processadores: $(nproc)  memória: $(free -m | awk '/^Mem/ {print $2}') MB"
  python="$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>&1)" \
    || parar "o python3 do sistema não roda: $python"
  echo "python3: $python"
  [[ "$python" =~ ^3\.10\.[0-9]+$ ]] || parar "o python3 do sistema não é o 3.10 ($python)"
  echo "pdftoppm: $(pdftoppm -v 2>&1 | head -n 1)"
  command -v pdfinfo >/dev/null && command -v pdftoppm >/dev/null \
    || echo "AVISO: sem pdfinfo ou pdftoppm; os testes do poppler vão ficar pulados, e isso reprova"
  [ -e /dev/kvm ] || modprobe kvm_intel 2>&1
  echo "/dev/kvm: $([ -e /dev/kvm ] && echo existe || echo ausente)"
  echo "opções do /tmp: $(findmnt -no OPTIONS --target /tmp 2>&1)"
}

preparar_pastas() {
  rm -rf --one-file-system -- "$BASE" || parar "não apagou $BASE"
  mkdir -p -- "$REPO" "$RODAS" "$PY310" "$SAIDA" || parar "não criou as pastas em $BASE"
}

avisar_cr_dos_roteiros() {
  # Avisa, sem mudar nada, os roteiros .sh do pacote que vieram com fim de linha CRLF (o
  # ia.tgz pode sair de uma cópia do Windows). Aqui o código é o que está sendo testado: há
  # testes que procuram o \r, e tirá-lo esconderia o defeito.
  local arquivo
  while IFS= read -r -d '' arquivo; do
    if grep -q $'\r' -- "$arquivo"; then
      echo "AVISO: ${arquivo#"$REPO"/} veio com fim de linha CRLF; os testes que rodam ou leem esse roteiro vão falhar"
    fi
  done < <(find "$REPO" -type f -name '*.sh' -print0)
}

trazer_codigo() {
  local arquivo laudos
  echo "== código ($(agora))"
  copiar_no_deposito "$DEPOSITO/codigo/caixa-v1/ia.tgz" "$BASE/ia.tgz" \
    || parar "não trouxe codigo/caixa-v1/ia.tgz: ${ERRO_DO_GCLOUD:-sem mensagem do gcloud}"
  echo "ia.tgz: $(stat -c %s -- "$BASE/ia.tgz") bytes, sha256 $(sha256sum -- "$BASE/ia.tgz" | cut -c1-64)"
  tar -xzf "$BASE/ia.tgz" -C "$REPO" --no-same-owner --no-same-permissions || parar "não abriu ia.tgz"
  chmod -R go-w -- "$REPO" || parar "não tirou a escrita de grupo e outros em $REPO"
  for arquivo in ia/__init__.py ia/comum/__init__.py ia/comum/pontos.py ia/caixa/testes/marcas.py \
      ia/caixa/testes/gerar_pdfs.py ia/contrato/__init__.py ia/modulo/testes/conftest.py \
      ia/simulador/__init__.py "${EXTRAS_DO_PACOTE[@]}"; do
    [ -f "$REPO/$arquivo" ] || parar "falta $arquivo no ia.tgz"
  done
  laudos="$(find "$REPO/$LAUDOS_FICTICIOS" -maxdepth 1 -type f -name '*.pdf' 2>/dev/null | wc -l)"
  echo "laudos fictícios em $LAUDOS_FICTICIOS: $laudos"
  [ "$laudos" -ge 3 ] || parar "o ia.tgz não traz os laudos fictícios de $LAUDOS_FICTICIOS (os testes do módulo precisam de 3)"
  avisar_cr_dos_roteiros
}

conferir_rodas_unicas() {
  # conferir_rodas_unicas RODA...: para se duas rodas forem do mesmo pacote (o nome antes do
  # primeiro "-", sem distinguir maiúsculas, com "." e "-" como "_"). Todas são abertas na mesma
  # pasta: duas versões do mesmo pacote se misturariam.
  local roda nome
  local -A vistas=()
  for roda in "$@"; do
    nome="$(basename -- "$roda")"
    nome="${nome%%-*}"
    nome="${nome,,}"
    nome="${nome//./_}"
    if [ -n "${vistas[$nome]:-}" ]; then
      parar "duas rodas de $nome em artefatos/caixa/rodas-py310/ ($(basename -- "${vistas[$nome]}") e $(basename -- "$roda")); deixe só uma versão de cada pacote"
    fi
    vistas[$nome]="$roda"
  done
}

trazer_rodas() {
  local roda versoes
  local -a rodas=()
  echo "== rodas do Python 3.10 ($(agora))"
  copiar_no_deposito "$DEPOSITO/artefatos/caixa/rodas-py310/*" "$RODAS/" \
    || parar "não trouxe artefatos/caixa/rodas-py310/: ${ERRO_DO_GCLOUD:-sem mensagem do gcloud}"
  for roda in "$RODAS"/*.whl; do
    [ -f "$roda" ] && rodas+=("$roda")
  done
  [ "${#rodas[@]}" -gt 0 ] || parar "artefatos/caixa/rodas-py310/ não tem nenhuma roda (.whl)"
  conferir_rodas_unicas "${rodas[@]}"
  for roda in "${rodas[@]}"; do
    echo "roda $(basename -- "$roda") sha256 $(sha256sum -- "$roda" | cut -c1-64)"
    python3 -m zipfile -e "$roda" "$PY310/" || parar "não abriu $(basename -- "$roda")"
  done
  # Cada pacote fixado vem de py310/, na versão fixada, e as partes binárias carregam neste
  # Python e nesta máquina.
  versoes="$(cd "$REPO" && PYTHONPATH="$PY310" python3 -c '
import importlib, sys
pasta = sys.argv[1]
for par in sys.argv[2:]:
    nome, esperada = par.split("=")
    modulo = importlib.import_module(nome)
    if not modulo.__file__.startswith(pasta + "/"):
        sys.exit("%s veio de %s, e não de %s" % (nome, modulo.__file__, pasta))
    if modulo.__version__ != esperada:
        sys.exit("%s está na versão %s, e a fixada é %s" % (nome, modulo.__version__, esperada))
    print("pacote", nome, modulo.__version__)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
AESGCM(AESGCM.generate_key(bit_length=128))
from PIL import Image
Image.new("RGB", (2, 1))
import fitz, pymupdf
pymupdf.open().close()
print("partes binárias de cryptography, PIL e pymupdf carregam")' "$PY310" $PACOTES_FIXADOS 2>&1)" \
    || parar "as rodas não carregam ou não são as fixadas ($PACOTES_FIXADOS): $(printf '%s\n' "$versoes" | tail -n 1)"
  printf '%s\n' "$versoes"
}

gerar_amostra_do_pdfinfo() {
  # A página girada (/Rotate 90) da Review Focus, para ver como o pdfinfo do sistema mostra
  # as caixas dela.
  local codigo
  echo "== amostra do pdfinfo ($(agora))"
  (cd "$REPO" && python3 -E -B -s -c '
import sys
from ia.caixa.testes.gerar_pdfs import pdf_simples
sys.stdout.buffer.write(pdf_simples(1, rotacao=90))') > "$SAIDA/girada-90.pdf" \
    || parar "não gerou o pdf_simples(1, rotacao=90)"
  if command -v pdfinfo >/dev/null; then
    pdfinfo -box -f 1 -l 1 "$SAIDA/girada-90.pdf" > "$SAIDA/pdfinfo-amostra.txt" 2>&1
    codigo=$?
    echo "pdfinfo saiu com $codigo"
  else
    echo "sem pdfinfo no sistema" > "$SAIDA/pdfinfo-amostra.txt"
  fi
  cat -- "$SAIDA/pdfinfo-amostra.txt"
}

rodar_pytest() {
  echo "== pytest ($(agora)): ${ALVOS_DO_PYTEST[*]}, como root, prazo de $PRAZO_DO_PYTEST_S s"
  (cd "$REPO" && PYTHONPATH="$PY310" timeout -k 30 "$PRAZO_DO_PYTEST_S" python3 -X utf8 -m pytest \
    "${ALVOS_DO_PYTEST[@]}" -q -p no:cacheprovider -rs) > "$SAIDA/pytest.log" 2>&1
  CODIGO_DO_PYTEST=$?
  echo "== pytest.log ($(agora)), o pytest saiu com $CODIGO_DO_PYTEST"
  cat -- "$SAIDA/pytest.log"
}

pulo_permitido() {
  # pulo_permitido MOTIVO: verdadeiro só se o motivo é, exatamente, um de PULOS_PERMITIDOS.
  local permitido
  for permitido in "${PULOS_PERMITIDOS[@]}"; do
    [ "$1" = "$permitido" ] && return 0
  done
  return 1
}

contar_pulos_fora_da_lista() {
  # contar_pulos_fora_da_lista LOG: soma dos [N] das linhas "SKIPPED [N] lugar: motivo" do
  # resumo do -rs cujo motivo não está em PULOS_PERMITIDOS.
  local linha quantos motivo total=0 forma='^SKIPPED \[([0-9]+)\] [^ ]+: (.*)$'
  while IFS= read -r linha; do
    [[ "$linha" =~ $forma ]] || continue
    quantos="${BASH_REMATCH[1]}"
    motivo="${BASH_REMATCH[2]}"
    if ! pulo_permitido "$motivo"; then
      total=$((total + quantos))
    fi
  done < "$1"
  echo "$total"
}

resumir_pulos() {
  # resumir_pulos LOG: uma linha "PULADOS <n>: <motivo>" por motivo, em ordem de motivo.
  local linha motivo forma='^SKIPPED \[([0-9]+)\] [^ ]+: (.*)$'
  local -A por_motivo=()
  while IFS= read -r linha; do
    if [[ "$linha" =~ $forma ]]; then
      motivo="${BASH_REMATCH[2]}"
      por_motivo[$motivo]=$(( ${por_motivo[$motivo]:-0} + BASH_REMATCH[1] ))
    fi
  done < "$1"
  for motivo in "${!por_motivo[@]}"; do
    printf 'PULADOS %s: %s\n' "${por_motivo[$motivo]}" "$motivo"
  done | LC_ALL=C sort -t: -k2
}

veredito_do_pytest() {
  # veredito_do_pytest LOG CODIGO: imprime "RESULTADO TESTES LINUX: <última linha>" e
  # "APROVADO: ..." (devolve 0) ou "PARADO: reprovado: <motivos>" (devolve 1).
  local log="$1" codigo="$2" ultima proibidos
  local com_falha='(^|[^0-9])[0-9]+ (failed|errors?)([^a-z]|$)'
  local com_passados='(^|[^0-9])[0-9]+ passed([^a-z]|$)'
  local -a motivos=()
  ultima="$(ultima_linha_de "$log")"
  echo "RESULTADO TESTES LINUX: ${ultima:-sem saída}"
  [ "$codigo" = 0 ] || motivos+=("o pytest saiu com $codigo")
  if [[ "$ultima" =~ $com_falha ]]; then
    motivos+=("falha ou erro no resumo do pytest")
  fi
  [[ "$ultima" =~ $com_passados ]] || motivos+=("nenhum teste passou")
  proibidos="$(contar_pulos_fora_da_lista "$log")"
  if [ "$proibidos" != 0 ]; then
    motivos+=("$proibidos pulados por motivo fora da lista permitida (PULOS_PERMITIDOS)")
  fi
  if [ "${#motivos[@]}" -gt 0 ]; then
    local IFS=';'
    echo "PARADO: reprovado: ${motivos[*]}"
    return 1
  fi
  echo "APROVADO: nenhuma falha, nenhum erro e nenhum teste de Linux, poppler ou root pulado"
  return 0
}

guardar_saidas() {
  # O pytest.log e a amostra também estão inteiros neste registro: uma falha aqui só avisa.
  if copiar_no_deposito "$SAIDA/pytest.log" "$SAIDA/pdfinfo-amostra.txt" "$DEPOSITO/saidas/caixa/$TAREFA/"; then
    echo "saídas guardadas em saidas/caixa/$TAREFA/ (pytest.log e pdfinfo-amostra.txt)"
  else
    echo "FALHA ao guardar pytest.log e pdfinfo-amostra.txt em saidas/caixa/$TAREFA/: ${ERRO_DO_GCLOUD:-sem mensagem do gcloud} (os dois estão neste registro)"
  fi
}

principal() {
  echo "== início $(agora)"
  conferir_maquina
  preparar_pastas
  trazer_codigo
  trazer_rodas
  gerar_amostra_do_pdfinfo
  rodar_pytest
  echo "== pulados"
  resumir_pulos "$SAIDA/pytest.log"
  guardar_saidas
  echo "== fim $(agora)"
  veredito_do_pytest "$SAIDA/pytest.log" "$CODIGO_DO_PYTEST"
}

# Rodado como programa (e não carregado com source, como nos testes), roda a suíte.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  principal "$@"
fi
