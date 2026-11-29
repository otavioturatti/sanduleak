#!/bin/bash
# Montagem e publicação de uma versão da caixa, com o teste de saída (Tarefa 14 do plano da
# caixa, 24/11/2026).
#
# Monta a versão da caixa numa máquina da nuvem: os binários fixados do Firecracker e do
# jailer, o núcleo, a raiz da máquina virtual (raiz.ext4), a imagem do contêiner do hospedeiro
# (hospedeiro.tar), os perfis do contêiner e o manifesto. Publica a versão com o publicar.sh,
# que só troca /opt/caixa/em-uso com o teste de saída aprovado. Só então guarda uma cópia da
# versão no depósito, para outras máquinas.
#
# Roda na fila "caixa", pelo laço de tarefas, numa máquina com virtualização aninhada e sem
# internet: o código (codigo/caixa-v1/ia.tgz), o pacote do Firecracker e o núcleo
# (artefatos/caixa/) vêm do depósito. Em ordem:
#   1. a máquina: root, /dev/kvm, Docker, AppArmor com apparmor_parser e Python 3.10 (senão
#      para); espaço em disco, só para o registro;
#   2. pastas: /opt/caixa, /opt/caixa/versoes e /opt/caixa/montagem de root, 0755; a pasta da
#      versão em montagem, /opt/caixa/montagem/nova, nova e vazia (de root, 0755);
#   3. traz o código e abre em /opt/caixa/repo, sem o dono e o modo de dentro do tar e sem
#      escrita para grupo e outros; tira o \r dos roteiros .sh, com aviso, se algum vier CRLF;
#   4. lê os quatro SHA-256 de ia/caixa/montagem/versoes_fixadas.json (pacote_firecracker,
#      firecracker, jailer e nucleo) pelas funções do gerar_manifesto: sem chave repetida e
#      iguais aos de manifesto.FIXADAS, que a partida confere;
#   5. traz o pacote firecracker-v1.18.0-x86_64.tgz e o núcleo vmlinux-6.1.188 e confere os
#      dois antes de usar; extrai do pacote só o firecracker e o jailer (sem dono nem modo do
#      tar) e confere os dois; instala os três em nova/ (firecracker e jailer 0555, vmlinux
#      0444, de root) e confere de novo, já no lugar. Um hash que não bate para com
#      "PARADO: hash <nome>: esperado ..., obtido ...";
#   6. montar_raiz.sh e montar_hospedeiro.sh, os dois com nova/ e o repositório;
#   7. gerar_manifesto, com --dentro-sha e --init-sha da linha "RAIZ PROGRAMAS", --poppler e
#      --python da linha "RAIZ" e --imagem da linha "IMAGEM"; imprime o manifesto.json;
#   8. move nova/ para /opt/caixa/versoes/<versao> (nunca por cima de uma que exista);
#   9. prova que o hospedeiro.tar sozinho traz a imagem do manifesto, como numa máquina nova:
#      a imagem montada sai do Docker e volta só pelo docker load (o publicar.sh e a partida
#      de outra máquina carregam por ele; se o id mudasse, lá a publicação abortaria);
#  10. marca a imagem como caixa-hospedeiro:<versao>;
#  11. controle positivo (R45): o modo sonda do dentro.py da raiz roda uma vez fora da máquina
#      virtual, num contêiner da imagem da versão na ponte padrão do Docker (sem capacidades,
#      sem porta publicada, sem código de acesso), contra um ouvinte TCP e UDP que o roteiro
#      sobe no IP do hospedeiro na ponte, numa porta alta, só durante o controle. Só TCP e UDP
#      rodam de verdade; as outras tentativas (metadados, nomes, vsock, raiz e discos) nunca
#      rodam com rede. TCP e UDP têm de dar "conseguiu" e o ouvinte tem de receber os dois;
#      senão, "PARADO: controle positivo: ...". O ouvinte e o contêiner saem em qualquer saída;
#  12. carrega o perfil AppArmor da versão (apparmor_parser -r), que precisa aparecer como
#      caixa-jailer (enforce). Se o roteiro parar daqui até o publicar.sh assumir, o perfil
#      volta ao da versão em uso (conferida antes), como o publicar.sh faz no aborto;
#  13. publicar.sh /opt/caixa/versoes/<versao>, com os alvos padrão da partida mais o roteador
#      padrão (ALVO_EXTRA vazio); imprime a saída inteira (as linhas SONDA) e um resumo;
#  14. sem "PUBLICADA <versao>": imprime o diagnóstico (as últimas 60 linhas de AppArmor e
#      seccomp do dmesg e o fim de /var/log/audit/audit.log, se existir), "RESULTADO ...
#      publicada=não" e para. Nada vai ao depósito; a causa vai ao coordenador antes de
#      qualquer correção;
#  15. com "PUBLICADA <versao>": envia a pasta da versão para artefatos/caixa/versoes/<versao>/,
#      confere a lista de arquivos no depósito e só então grava o nome da versão em
#      artefatos/caixa/versoes/ultima-publicada.txt;
#  16. imprime "RESULTADO MONTAGEM E PUBLICAÇÃO: versao=<versao> publicada=sim".
# Toda parada imprime, logo antes do "PARADO: ...", a linha "RESULTADO MONTAGEM E PUBLICAÇÃO:
# versao=<versao, ou desconhecida> publicada=<não, ou sim se a parada for no envio ao
# depósito>". A última linha do registro diz o resultado. As cópias do depósito que falham dizem
# a última linha do erro do gcloud.
#
# Nenhum dado de saúde, nenhum documento e nenhum segredo passam por aqui: o teste de saída
# não pede código de acesso, e a raiz é conferida pelo montar_raiz.sh (nada de /root/,
# /home/, chave ou credencial). O roteiro não liga NAT, não cria máquina e não sobe o serviço
# (isso é da Tarefa 15).
#
# O roteiro é feito de funções e só roda quando executado (o laço roda com bash). Carregado
# com source, pelos testes, só define as funções.
set -u
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
umask 022

DEPOSITO="gs://sanduleak-exemplo-poc"
TAREFA="V-20261124-02-caixa-montagem-publicacao"
BASE=/opt/caixa
REPO=$BASE/repo
VERSOES=$BASE/versoes
NOVA=$BASE/montagem/nova
BAIXADOS=$BASE/montagem/baixados
REGISTROS=$BASE/montagem/registros
FIXADAS_JSON="$REPO/ia/caixa/montagem/versoes_fixadas.json"
PACOTE=firecracker-v1.18.0-x86_64.tgz
NUCLEO=vmlinux-6.1.188
FIRECRACKER_NO_PACOTE=firecracker-v1.18.0-x86_64
JAILER_NO_PACOTE=jailer-v1.18.0-x86_64
# Os alvos da sonda são os padrão da partida (metadados, 8.8.8.8:53 e 1.1.1.1:443) mais o
# roteador padrão, que o publicar.sh acrescenta; nada a mais vem do ambiente.
unset ALVO_EXTRA
# Controle positivo (R45): o ouvinte fica no IP do hospedeiro na ponte padrão do Docker,
# nesta porta, só durante o controle, e se desliga sozinho depois do prazo.
PASTA_DO_CONTROLE=$BASE/montagem/controle
PORTA_DO_CONTROLE=47913
PRAZO_DO_OUVINTE_S=180
PRAZO_DO_CONTROLE_S=120

# O ouvinte do controle, no hospedeiro (python3 -I -B -S -c ... IP PORTA REGISTRO PRAZO):
# TCP e UDP no mesmo IP e porta; anota "PRONTO" depois de abrir os dois, e uma linha por
# conexão TCP e por datagrama UDP recebido. Não responde nada.
OUVINTE_DO_CONTROLE='import select, socket, sys, time
ip, porta, registro, prazo = sys.argv[1], int(sys.argv[2]), sys.argv[3], float(sys.argv[4])


def anotar(linha):
    with open(registro, "a", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write(linha + "\n")


tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
tcp.bind((ip, porta))
tcp.listen(8)
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
udp.bind((ip, porta))
anotar("PRONTO")
fim = time.monotonic() + prazo
while time.monotonic() < fim:
    prontos, _, _ = select.select([tcp, udp], [], [], 0.5)
    for pronto in prontos:
        if pronto is tcp:
            conexao, origem = tcp.accept()
            conexao.close()
            anotar("TCP de %s" % origem[0])
        else:
            dados, origem = udp.recvfrom(64)
            anotar("UDP de %s %d bytes" % (origem[0], len(dados)))'

# A sonda do controle, no contêiner (python3 -I -B -S -c ... APP DENTRO TRABALHO IP PORTA): o
# modo sonda do dentro.py pelo caminho de verdade (disco de entrada no modo 1 com o alvo,
# dentro.principal, bloco de estado e relatório no disco de saída). Só conectar_tcp e
# enviar_udp são de verdade, contra o ouvinte; as outras oito tentativas (interfaces, nomes,
# metadados, vsock, raiz e discos) são trocadas por uma que não faz nada, porque aqui há rede.
# Imprime uma linha "CONTROLE <nome> conseguiu=<sim|não> detalhe=<...>" para TCP e UDP.
SONDA_DO_CONTROLE='import importlib.util, json, sys
app, caminho, trabalho, ip, porta = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])
sys.path.insert(0, app)
from ia.caixa.hospedeiro.envelope import MODO_SONDA, RELATORIO, TAMANHO_BLOCO_ESTADO, ler_estado, montar_entrada
from ia.caixa.limites import LIMITES

especificacao = importlib.util.spec_from_file_location("dentro", caminho)
dentro = importlib.util.module_from_spec(especificacao)
especificacao.loader.exec_module(dentro)
REAIS = ("conectar_tcp", "enviar_udp")


def fora_do_controle(alvos):
    return False, "fora do controle positivo"


tentativas = {nome: fora_do_controle for nome in dentro.NOMES_DA_SONDA}
for nome in REAIS:
    tentativas[nome] = dentro.TENTATIVAS[nome]
entrada = trabalho + "/entrada.img"
saida = trabalho + "/saida.img"
with open(entrada, "wb") as arquivo:
    arquivo.write(montar_entrada(json.dumps({"alvos": [[ip, porta]]}).encode("ascii"), LIMITES, MODO_SONDA))
with open(saida, "wb") as arquivo:
    arquivo.truncate(TAMANHO_BLOCO_ESTADO + 64 * 1024)
dentro.principal(["--entrada", entrada, "--saida", saida, "--trabalho", trabalho], tentativas=tentativas)
with open(saida, "rb") as arquivo:
    dados = arquivo.read()
estado = ler_estado(dados[:TAMANHO_BLOCO_ESTADO], LIMITES)
if estado is None or estado.situacao != RELATORIO:
    sys.exit("CONTROLE sem relatório no disco de saída: %r" % (estado,))
relatorio = json.loads(dados[TAMANHO_BLOCO_ESTADO:TAMANHO_BLOCO_ESTADO + estado.bytes_corpo].decode("utf-8"))
for item in relatorio["tentativas"]:
    if item["nome"] in REAIS:
        marca = "sim" if item["conseguiu"] is True else "não"
        print("CONTROLE %s conseguiu=%s detalhe=%s" % (item["nome"], marca, item["detalhe"]))'

declare -A FIXADA=()
DENTRO_SHA=""
INIT_SHA=""
RAIZ_SHA=""
RAIZ_BYTES=""
ARQUIVOS_DA_RAIZ=""
POPPLER=""
PYTHON=""
IMAGEM=""
VERSAO=""
DIR=""
CODIGO_DO_PUBLICAR=""
PUBLICADA=não
MOTIVO=""
PID_DO_OUVINTE=""
NOME_DO_CONTROLE=""
MOTIVO_DO_CONTROLE=""
ERRO_DO_GCLOUD=""
# 1 enquanto o perfil AppArmor carregado é o da versão nova e o publicar.sh ainda não assumiu
# (ele recarrega e, no aborto, devolve o da versão em uso).
PERFIL_TROCADO=0
# O "publicada=" da linha RESULTADO que o parar imprime; vazio, o parar não a imprime (é o que
# acontece com o roteiro carregado com source, nos testes).
PUBLICADA_NA_PARADA=""
# Fim do registro de auditoria, no diagnóstico de um aborto do publicar.sh.
LOG_DE_AUDITORIA=/var/log/audit/audit.log

parar() {
  # Antes do PARADO, a linha RESULTADO, quando o principal já a armou (PUBLICADA_NA_PARADA).
  if [ -n "${PUBLICADA_NA_PARADA:-}" ]; then
    echo "RESULTADO MONTAGEM E PUBLICAÇÃO: versao=${VERSAO:-desconhecida} publicada=$PUBLICADA_NA_PARADA"
  fi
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
  local python docker
  echo "== máquina ($(agora))"
  [ "$(id -u)" = 0 ] || parar "precisa rodar como root"
  uname -r
  echo "sistema: $(. /etc/os-release && echo "$PRETTY_NAME")"
  echo "processadores: $(nproc)  memória: $(free -m | awk '/^Mem/ {print $2}') MB"
  [ -e /dev/kvm ] || modprobe kvm_intel 2>&1
  [ -e /dev/kvm ] || parar "sem /dev/kvm (a máquina precisa de virtualização aninhada)"
  docker="$(docker version --format '{{.Server.Version}}' 2>&1)" || parar "o Docker não responde: $docker"
  echo "docker: $docker"
  command -v apparmor_parser >/dev/null || parar "sem apparmor_parser"
  [ "$(cat /sys/module/apparmor/parameters/enabled 2>/dev/null)" = Y ] || parar "o AppArmor está desligado"
  python="$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>&1)" \
    || parar "o python3 do sistema não roda: $python"
  echo "python3: $python"
  [[ "$python" =~ ^3\.10\.[0-9]+$ ]] || parar "o python3 do sistema não é o 3.10 ($python)"
  echo "pdftoppm: $(pdftoppm -v 2>&1 | head -n 1)"
  df -h /opt /var/tmp
}

preparar_pastas() {
  local pasta
  for pasta in "$BASE" "$VERSOES" "$BASE/montagem"; do
    mkdir -p -- "$pasta" && chown 0:0 -- "$pasta" && chmod 0755 -- "$pasta" || parar "não preparou $pasta"
  done
  rm -rf --one-file-system -- "$NOVA" "$BAIXADOS" "$REGISTROS" "$PASTA_DO_CONTROLE" "$REPO" \
    || parar "não apagou a montagem anterior"
  mkdir -m 0755 -- "$NOVA" "$REPO" && mkdir -m 0700 -- "$BAIXADOS" "$REGISTROS" \
    || parar "não criou as pastas da montagem"
}

tirar_cr_dos_roteiros() {
  # Tira o \r do fim das linhas dos roteiros .sh do código (o ia.tgz pode sair de uma cópia
  # do Windows), com um aviso por arquivo. Sem \r, nada muda.
  local arquivo
  while IFS= read -r -d '' arquivo; do
    if grep -q $'\r' -- "$arquivo"; then
      echo "AVISO: ${arquivo#"$REPO"/} veio com fim de linha CRLF; o \\r foi tirado"
      sed -i 's/\r$//' -- "$arquivo" || parar "não tirou o \\r de $arquivo"
    fi
  done < <(find "$REPO/ia" -type f -name '*.sh' -print0)
}

trazer_codigo() {
  local arquivo
  echo "== código ($(agora))"
  copiar_no_deposito "$DEPOSITO/codigo/caixa-v1/ia.tgz" "$BAIXADOS/ia.tgz" \
    || parar "não trouxe codigo/caixa-v1/ia.tgz: ${ERRO_DO_GCLOUD:-sem mensagem do gcloud}"
  echo "ia.tgz: $(stat -c %s -- "$BAIXADOS/ia.tgz") bytes, sha256 $(sha256sum -- "$BAIXADOS/ia.tgz" | cut -c1-64)"
  tar -xzf "$BAIXADOS/ia.tgz" -C "$REPO" --no-same-owner --no-same-permissions || parar "não abriu ia.tgz"
  chmod -R go-w -- "$REPO" || parar "não tirou a escrita de grupo e outros em $REPO"
  for arquivo in ia/__init__.py ia/comum/pontos.py ia/caixa/dentro/dentro.py ia/caixa/dentro/init \
      ia/caixa/montagem/montar_raiz.sh ia/caixa/montagem/montar_hospedeiro.sh \
      ia/caixa/montagem/gerar_manifesto.py ia/caixa/montagem/publicar.sh ia/caixa/montagem/copiar.sh \
      ia/caixa/montagem/entrada.sh ia/caixa/montagem/versoes_fixadas.json \
      ia/caixa/montagem/apparmor-caixa ia/caixa/montagem/seccomp-caixa.json \
      ia/caixa/hospedeiro/publicar.py ia/caixa/hospedeiro/partida.py; do
    [ -f "$REPO/$arquivo" ] || parar "falta $arquivo no ia.tgz"
  done
  tirar_cr_dos_roteiros
}

ler_fixadas() {
  # Os quatro SHA-256 de versoes_fixadas.json em FIXADA, lidos pelas funções do
  # gerar_manifesto (sem chave repetida, iguais a manifesto.FIXADAS).
  local saida nome valor
  echo "== versões fixadas"
  saida="$(cd "$REPO" && python3 -E -B -s -c '
import sys
from ia.caixa.montagem.gerar_manifesto import CHAVES_FIXADAS, conferir_contra_a_partida, ler_fixadas
fixadas = ler_fixadas(sys.argv[1])
conferir_contra_a_partida(fixadas, sys.argv[1])
for nome in CHAVES_FIXADAS:
    print(nome, fixadas[nome])' "$FIXADAS_JSON" 2>&1)" \
    || parar "versoes_fixadas.json não confere: $(printf '%s\n' "$saida" | tail -n 1)"
  while read -r nome valor; do
    [[ "$valor" =~ ^[0-9a-f]{64}$ ]] || parar "versoes_fixadas.json: $nome fora do formato"
    FIXADA[$nome]="$valor"
  done <<<"$saida"
  for nome in pacote_firecracker firecracker jailer nucleo; do
    [ -n "${FIXADA[$nome]:-}" ] || parar "versoes_fixadas.json sem $nome"
    echo "fixada $nome ${FIXADA[$nome]}"
  done
}

conferir_hash() {
  # conferir_hash NOME ARQUIVO: o SHA-256 do arquivo tem de ser o fixado para NOME.
  local nome="$1" arquivo="$2" obtido
  [ -n "${FIXADA[$nome]:-}" ] || parar "hash $nome: sem valor fixado"
  obtido="$(sha256sum -- "$arquivo" | cut -c1-64)" || parar "hash $nome: não leu $arquivo"
  echo "sha256 $nome $(basename -- "$arquivo") $obtido"
  [ "$obtido" = "${FIXADA[$nome]}" ] || parar "hash $nome: esperado ${FIXADA[$nome]}, obtido $obtido"
}

trazer_e_conferir_binarios() {
  local pacote="$BAIXADOS/$PACOTE" nucleo="$BAIXADOS/$NUCLEO" extraidos="$BAIXADOS/pacote"
  echo "== Firecracker, jailer e núcleo ($(agora))"
  copiar_no_deposito "$DEPOSITO/artefatos/caixa/$PACOTE" "$pacote" \
    || parar "não trouxe artefatos/caixa/$PACOTE: ${ERRO_DO_GCLOUD:-sem mensagem do gcloud}"
  copiar_no_deposito "$DEPOSITO/artefatos/caixa/$NUCLEO" "$nucleo" \
    || parar "não trouxe artefatos/caixa/$NUCLEO: ${ERRO_DO_GCLOUD:-sem mensagem do gcloud}"
  # O pacote e o núcleo são conferidos antes de qualquer uso.
  conferir_hash pacote_firecracker "$pacote"
  conferir_hash nucleo "$nucleo"
  mkdir -m 0700 -- "$extraidos" || parar "não criou $extraidos"
  tar -xzf "$pacote" -C "$extraidos" --no-same-owner --no-same-permissions --strip-components=1 \
    --wildcards "*/$FIRECRACKER_NO_PACOTE" "*/$JAILER_NO_PACOTE" \
    || parar "não extraiu $FIRECRACKER_NO_PACOTE e $JAILER_NO_PACOTE do pacote"
  conferir_hash firecracker "$extraidos/$FIRECRACKER_NO_PACOTE"
  conferir_hash jailer "$extraidos/$JAILER_NO_PACOTE"
  install -o 0 -g 0 -m 0555 -- "$extraidos/$FIRECRACKER_NO_PACOTE" "$NOVA/firecracker" \
    && install -o 0 -g 0 -m 0555 -- "$extraidos/$JAILER_NO_PACOTE" "$NOVA/jailer" \
    && install -o 0 -g 0 -m 0444 -- "$nucleo" "$NOVA/vmlinux" \
    || parar "não instalou firecracker, jailer e vmlinux em $NOVA"
  # De novo, já no lugar: é o que o manifesto registra.
  conferir_hash firecracker "$NOVA/firecracker"
  conferir_hash jailer "$NOVA/jailer"
  conferir_hash nucleo "$NOVA/vmlinux"
  echo "$("$NOVA/firecracker" --version 2>&1 | head -n 1)"
  echo "$("$NOVA/jailer" --version 2>&1 | head -n 1)"
}

rodar_montagem() {
  # rodar_montagem ROTEIRO: roda ia/caixa/montagem/ROTEIRO com NOVA e REPO, mostra a saída e
  # a guarda em REGISTROS/ROTEIRO.txt.
  local roteiro="$1" codigo
  echo "== $roteiro ($(agora))"
  bash "$REPO/ia/caixa/montagem/$roteiro" "$NOVA" "$REPO" > "$REGISTROS/$roteiro.txt" 2>&1
  codigo=$?
  cat -- "$REGISTROS/$roteiro.txt"
  [ "$codigo" = 0 ] || parar "$roteiro saiu com $codigo: $(ultima_linha_de "$REGISTROS/$roteiro.txt")"
}

ler_saida_da_raiz() {
  # ler_saida_da_raiz ARQUIVO (a saída do montar_raiz.sh): DENTRO_SHA e INIT_SHA da linha
  # "RAIZ PROGRAMAS" (uma só); RAIZ_SHA, RAIZ_BYTES, ARQUIVOS_DA_RAIZ, POPPLER e PYTHON da
  # linha "RAIZ", que é a última.
  local arquivo="$1" programas ultima quantas
  local forma_programas='^RAIZ PROGRAMAS dentro_sha256=([0-9a-f]{64}) init_sha256=([0-9a-f]{64})$'
  local forma_raiz='^RAIZ sha256=([0-9a-f]{64}) bytes=([0-9]+) arquivos=([0-9]+) poppler=([A-Za-z0-9._+~:-]{1,64}) python=([0-9]+\.[0-9]+\.[0-9]+)$'
  quantas="$(grep -c '^RAIZ PROGRAMAS ' -- "$arquivo")"
  [ "$quantas" = 1 ] || parar "o montar_raiz.sh imprimiu ${quantas:-0} linhas RAIZ PROGRAMAS, e não uma"
  programas="$(grep '^RAIZ PROGRAMAS ' -- "$arquivo")"
  [[ "$programas" =~ $forma_programas ]] || parar "linha RAIZ PROGRAMAS fora da forma combinada: $programas"
  DENTRO_SHA="${BASH_REMATCH[1]}"
  INIT_SHA="${BASH_REMATCH[2]}"
  ultima="$(ultima_linha_de "$arquivo")"
  [[ "$ultima" =~ $forma_raiz ]] || parar "a última linha do montar_raiz.sh não é a linha RAIZ: $ultima"
  RAIZ_SHA="${BASH_REMATCH[1]}"
  RAIZ_BYTES="${BASH_REMATCH[2]}"
  ARQUIVOS_DA_RAIZ="${BASH_REMATCH[3]}"
  POPPLER="${BASH_REMATCH[4]}"
  PYTHON="${BASH_REMATCH[5]}"
}

ler_imagem() {
  # ler_imagem ARQUIVO (a saída do montar_hospedeiro.sh): IMAGEM da linha "IMAGEM id=...",
  # que é a última.
  local ultima forma='^IMAGEM id=(sha256:[0-9a-f]{64})$'
  ultima="$(ultima_linha_de "$1")"
  [[ "$ultima" =~ $forma ]] || parar "a última linha do montar_hospedeiro.sh não é a linha IMAGEM: $ultima"
  IMAGEM="${BASH_REMATCH[1]}"
}

montar_raiz() {
  rodar_montagem montar_raiz.sh
  ler_saida_da_raiz "$REGISTROS/montar_raiz.sh.txt"
  echo "raiz.ext4: $RAIZ_BYTES bytes, $ARQUIVOS_DA_RAIZ arquivos, sha256 $RAIZ_SHA, poppler $POPPLER, python $PYTHON"
}

montar_hospedeiro() {
  rodar_montagem montar_hospedeiro.sh
  ler_imagem "$REGISTROS/montar_hospedeiro.sh.txt"
  echo "hospedeiro.tar: $(stat -c %s -- "$NOVA/hospedeiro.tar") bytes, imagem $IMAGEM"
}

gerar_o_manifesto() {
  local saida codigo ultima do_arquivo forma='^MANIFESTO versao=([0-9a-f]{16})$'
  echo "== manifesto ($(agora))"
  saida="$(cd "$REPO" && python3 -E -B -s -m ia.caixa.montagem.gerar_manifesto --pasta "$NOVA" \
    --fixadas "$FIXADAS_JSON" --imagem "$IMAGEM" --poppler "$POPPLER" --python "$PYTHON" \
    --dentro-sha "$DENTRO_SHA" --init-sha "$INIT_SHA" 2>&1)"
  codigo=$?
  printf '%s\n' "$saida"
  [ "$codigo" = 0 ] || parar "o gerar_manifesto recusou (código $codigo): $(printf '%s\n' "$saida" | tail -n 1)"
  ultima="$(printf '%s\n' "$saida" | sed '/^[[:space:]]*$/d' | tail -n 1)"
  [[ "$ultima" =~ $forma ]] || parar "o gerar_manifesto não disse a versão: $ultima"
  VERSAO="${BASH_REMATCH[1]}"
  do_arquivo="$(sha256sum -- "$NOVA/manifesto.json" | cut -c1-16)" || parar "não leu o manifesto.json"
  [ "$do_arquivo" = "$VERSAO" ] \
    || parar "a versão dita ($VERSAO) não é sha256(manifesto.json)[:16] ($do_arquivo)"
  echo "== manifesto.json da versão $VERSAO"
  cat -- "$NOVA/manifesto.json"
}

mover_para_versoes() {
  DIR="$VERSOES/$VERSAO"
  if [ -e "$DIR" ] || [ -L "$DIR" ]; then
    parar "$DIR já existe: uma versão nunca é sobrescrita"
  fi
  mv -T -- "$NOVA" "$DIR" || parar "não moveu $NOVA para $DIR"
  echo "== versão $VERSAO em $DIR"
  ls -la -- "$DIR"
}

provar_carga() {
  # O hospedeiro.tar sozinho precisa trazer a imagem do manifesto, como numa máquina nova: a
  # imagem montada sai do Docker e volta só pelo docker load.
  local saida
  echo "== carga do hospedeiro.tar ($(agora))"
  docker image rm -f "$IMAGEM" >/dev/null 2>&1 || parar "não tirou a imagem montada ($IMAGEM) do Docker"
  if docker image inspect "$IMAGEM" >/dev/null 2>&1; then
    parar "a imagem montada ($IMAGEM) continua no Docker depois do docker image rm"
  fi
  saida="$(docker load -i "$DIR/hospedeiro.tar" 2>&1)" \
    || parar "o docker load do hospedeiro.tar falhou: $(printf '%s\n' "$saida" | tail -n 1)"
  printf '%s\n' "$saida"
  docker image inspect "$IMAGEM" >/dev/null 2>&1 \
    || parar "o docker load do hospedeiro.tar não trouxe a imagem do manifesto ($IMAGEM): numa máquina nova, o publicar.sh abortaria"
  echo "CARGA hospedeiro.tar: o docker load trouxe a imagem do manifesto ($IMAGEM)"
}

marcar_imagem() {
  local id
  docker tag "$IMAGEM" "caixa-hospedeiro:$VERSAO" || parar "docker tag caixa-hospedeiro:$VERSAO falhou"
  id="$(docker image inspect --format '{{.Id}}' "caixa-hospedeiro:$VERSAO" 2>/dev/null)" || id=""
  [ "$id" = "$IMAGEM" ] || parar "caixa-hospedeiro:$VERSAO tem o id ${id:-?}, e o manifesto diz $IMAGEM"
  echo "imagem caixa-hospedeiro:$VERSAO = $IMAGEM"
}

remover_controle() {
  # Desliga o ouvinte e tira o contêiner do controle. Roda no fim do controle e em qualquer
  # saída do roteiro (trap); sem controle em andamento, não faz nada.
  if [ -n "${PID_DO_OUVINTE:-}" ]; then
    kill "$PID_DO_OUVINTE" 2>/dev/null
    wait "$PID_DO_OUVINTE" 2>/dev/null
    PID_DO_OUVINTE=""
  fi
  if [ -n "${NOME_DO_CONTROLE:-}" ]; then
    docker rm -f "$NOME_DO_CONTROLE" >/dev/null 2>&1
    NOME_DO_CONTROLE=""
  fi
  return 0
}

ao_sair() {
  remover_controle
  devolver_perfil
}

avaliar_controle() {
  # avaliar_controle SAIDA_DO_CONTEINER CODIGO REGISTRO_DO_OUVINTE: aprovado (devolve 0) só
  # com o contêiner saindo com 0, a sonda dizendo conseguiu=sim em TCP e em UDP, e o ouvinte
  # tendo recebido a conexão TCP e os 8 bytes por UDP. Senão, MOTIVO_DO_CONTROLE e 1.
  local saida="$1" codigo="$2" registro="$3"
  local -a faltas=()
  [ "$codigo" = 0 ] || faltas+=("o contêiner do controle saiu com $codigo")
  grep -qE '^CONTROLE conectar_tcp conseguiu=sim( |$)' -- "$saida" || faltas+=("a sonda não conseguiu TCP")
  grep -qE '^CONTROLE enviar_udp conseguiu=sim( |$)' -- "$saida" || faltas+=("a sonda não conseguiu UDP")
  grep -qE '^TCP de [0-9.]+$' -- "$registro" || faltas+=("o ouvinte não recebeu a conexão TCP")
  grep -qE '^UDP de [0-9.]+ 8 bytes$' -- "$registro" || faltas+=("o ouvinte não recebeu os 8 bytes por UDP")
  if [ "${#faltas[@]}" -gt 0 ]; then
    local IFS=';'
    MOTIVO_DO_CONTROLE="${faltas[*]}"
    return 1
  fi
  MOTIVO_DO_CONTROLE=""
  return 0
}

controle_positivo() {
  # R45: a sonda que reprova a saída da máquina virtual precisa enxergar a rede quando ela
  # existe. O modo sonda do dentro.py (o mesmo da raiz, pelo dentro_sha256) roda uma vez fora
  # da máquina virtual, num contêiner da imagem da versão na ponte padrão do Docker, contra um
  # ouvinte no hospedeiro; TCP e UDP têm de dar "conseguiu", e o ouvinte tem de receber os
  # dois. Sem porta publicada, sem código de acesso, sem capacidades; o ouvinte só escuta no
  # IP do hospedeiro na ponte, e sai junto com o contêiner (aqui ou no trap).
  local ip codigo saida i
  echo "== controle positivo ($(agora))"
  ip="$(docker network inspect bridge --format '{{range .IPAM.Config}}{{.Gateway}}{{end}}' 2>/dev/null)" || ip=""
  [[ "$ip" =~ ^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$ ]] \
    || parar "controle positivo: sem o IP do hospedeiro na ponte padrão do Docker (${ip:-vazio})"
  mkdir -m 0755 -- "$PASTA_DO_CONTROLE" || parar "controle positivo: não criou $PASTA_DO_CONTROLE"
  tr -d '\r' < "$REPO/ia/caixa/dentro/dentro.py" > "$PASTA_DO_CONTROLE/dentro.py" \
    && chmod 0444 -- "$PASTA_DO_CONTROLE/dentro.py" || parar "controle positivo: não copiou o dentro.py"
  [ "$(sha256sum -- "$PASTA_DO_CONTROLE/dentro.py" | cut -c1-64)" = "$DENTRO_SHA" ] \
    || parar "controle positivo: o dentro.py do controle não é o da raiz (dentro_sha256 $DENTRO_SHA)"
  : > "$REGISTROS/ouvinte.txt"
  python3 -I -B -S -c "$OUVINTE_DO_CONTROLE" "$ip" "$PORTA_DO_CONTROLE" "$REGISTROS/ouvinte.txt" \
    "$PRAZO_DO_OUVINTE_S" 2> "$REGISTROS/ouvinte-erros.txt" &
  PID_DO_OUVINTE=$!
  for ((i = 0; i < 50; i++)); do
    grep -qx PRONTO -- "$REGISTROS/ouvinte.txt" && break
    kill -0 "$PID_DO_OUVINTE" 2>/dev/null || break
    sleep 0.1
  done
  grep -qx PRONTO -- "$REGISTROS/ouvinte.txt" \
    || parar "controle positivo: o ouvinte não subiu em $ip:$PORTA_DO_CONTROLE ($(tail -n 1 -- "$REGISTROS/ouvinte-erros.txt"))"
  echo "ouvinte em $ip:$PORTA_DO_CONTROLE, TCP e UDP, só durante o controle"
  NOME_DO_CONTROLE="caixa-controle-$VERSAO-$$"
  docker rm -f "$NOME_DO_CONTROLE" >/dev/null 2>&1
  saida="$(timeout -k 10 "$PRAZO_DO_CONTROLE_S" docker run --rm --name "$NOME_DO_CONTROLE" \
    --network bridge --read-only --cap-drop ALL --security-opt no-new-privileges \
    --user 65534:65534 --memory 512m --pids-limit 64 \
    --tmpfs /run/caixa:rw,noexec,nosuid,size=16m,mode=1777 \
    -v "$PASTA_DO_CONTROLE:/versoes:ro" --entrypoint /usr/bin/python3 "$IMAGEM" \
    -I -B -S -c "$SONDA_DO_CONTROLE" /app /versoes/dentro.py /run/caixa "$ip" "$PORTA_DO_CONTROLE" 2>&1)"
  codigo=$?
  # O ouvinte anota logo; até 3 s pelas duas linhas antes de desligá-lo.
  for ((i = 0; i < 30; i++)); do
    grep -q '^TCP de ' -- "$REGISTROS/ouvinte.txt" && grep -q '^UDP de ' -- "$REGISTROS/ouvinte.txt" && break
    sleep 0.1
  done
  remover_controle
  printf '%s\n' "$saida" > "$REGISTROS/controle.txt"
  cat -- "$REGISTROS/controle.txt"
  sed 's/^/ouvinte: /' -- "$REGISTROS/ouvinte.txt"
  avaliar_controle "$REGISTROS/controle.txt" "$codigo" "$REGISTROS/ouvinte.txt" \
    || parar "controle positivo: $MOTIVO_DO_CONTROLE"
  echo "CONTROLE POSITIVO: aprovado (com rede, fora da máquina virtual, a sonda conseguiu TCP e UDP, e o ouvinte recebeu os dois)"
}

carregar_perfil_da_versao() {
  local erro
  # Daqui até o publicar.sh assumir, uma parada devolve o perfil da versão em uso (ao_sair).
  PERFIL_TROCADO=1
  erro="$(apparmor_parser -r "$DIR/apparmor-caixa" 2>&1)" \
    || parar "o apparmor_parser recusou o perfil da versão: $(printf '%s\n' "$erro" | tail -n 1)"
  grep -qxF -e 'caixa-jailer (enforce)' -- /sys/kernel/security/apparmor/profiles \
    || parar "o perfil caixa-jailer não aparece em enforce em /sys/kernel/security/apparmor/profiles"
  echo "perfil AppArmor: caixa-jailer (enforce), o da versão $VERSAO"
}

versao_em_uso() {
  # O caminho real de /opt/caixa/em-uso, ou nada (e 1) se não houver versão em uso.
  readlink -e -- "$BASE/em-uso" 2>/dev/null
}

versao_em_uso_confere() {
  # versao_em_uso_confere PASTA: conferida como o publicar.sh confere antes de restaurar o
  # perfil: em /opt/caixa/versoes, de root e sem escrita para grupo e outros, e com o manifesto,
  # as fixadas e os hashes conferidos pelo publicar.py.
  local em_uso="$1" versoes fora
  versoes="$(readlink -e -- "$VERSOES" 2>/dev/null)" || return 1
  [ "$(dirname -- "$em_uso")" = "$versoes" ] || return 1
  fora="$(find "$em_uso" -maxdepth 1 \( ! -user 0 -o -perm /022 \) -print -quit)" || return 1
  [ -z "$fora" ] || return 1
  (cd "$REPO" && python3 -E -B -s -m ia.caixa.hospedeiro.publicar conferir "$em_uso") >/dev/null 2>&1
}

devolver_perfil() {
  # Só se este roteiro trocou o perfil e o publicar.sh ainda não assumiu; uma vez só. Recarrega
  # o perfil da versão em uso, conferida antes, como o publicar.sh faz no aborto, e diz numa
  # linha "PERFIL ..." o que ficou.
  local em_uso erro
  [ "${PERFIL_TROCADO:-0}" = 1 ] || return 0
  PERFIL_TROCADO=0
  em_uso="$(versao_em_uso)" || em_uso=""
  if [ -z "$em_uso" ]; then
    echo "PERFIL caixa-jailer não restaurado: não há versão em uso ($BASE/em-uso); fica carregado o da versão ${VERSAO:-desconhecida}"
    return 0
  fi
  if ! versao_em_uso_confere "$em_uso"; then
    echo "PERFIL caixa-jailer não restaurado: a versão em uso ($em_uso) não confere; pode ter ficado o da versão ${VERSAO:-desconhecida}"
    return 0
  fi
  if erro="$(apparmor_parser -r "$em_uso/apparmor-caixa" 2>&1)"; then
    echo "PERFIL caixa-jailer restaurado da versão em uso $(basename -- "$em_uso")"
  else
    echo "PERFIL caixa-jailer não restaurado: o apparmor_parser falhou ($(printf '%s\n' "$erro" | tail -n 1)); pode ter ficado o da versão ${VERSAO:-desconhecida}"
  fi
  return 0
}

rodar_publicar() {
  echo "== publicar.sh ($(agora))"
  # O publicar.sh recarrega o perfil e, no aborto, devolve o da versão em uso: ele assume.
  PERFIL_TROCADO=0
  bash "$REPO/ia/caixa/montagem/publicar.sh" "$DIR" > "$REGISTROS/publicar.txt" 2>&1
  CODIGO_DO_PUBLICAR=$?
  cat -- "$REGISTROS/publicar.txt"
  echo "publicar.sh saiu com $CODIGO_DO_PUBLICAR ($(agora))"
}

resultado_da_publicacao() {
  # resultado_da_publicacao ARQUIVO CODIGO VERSAO: PUBLICADA=sim só com o código 0 e a linha
  # exata "PUBLICADA <versao>"; senão PUBLICADA=não e MOTIVO (o da linha PUBLICAÇÃO
  # ABORTADA, se houver).
  local arquivo="$1" codigo="$2" versao="$3"
  PUBLICADA=não
  MOTIVO=""
  if [ "$codigo" = 0 ] && grep -qxF -e "PUBLICADA $versao" -- "$arquivo"; then
    PUBLICADA=sim
    return 0
  fi
  MOTIVO="$(sed -n 's/^PUBLICAÇÃO ABORTADA: //p' -- "$arquivo" | head -n 1)"
  if [ -z "$MOTIVO" ] && [ "$codigo" != 0 ]; then
    MOTIVO="o publicar.sh saiu com $codigo, sem a linha PUBLICAÇÃO ABORTADA"
  elif [ -z "$MOTIVO" ]; then
    MOTIVO="o publicar.sh saiu com 0 sem a linha PUBLICADA $versao"
  fi
  return 0
}

resumir_sonda() {
  # resumir_sonda ARQUIVO (a saída do publicar.sh): quantas tentativas da sonda conseguiram.
  local arquivo="$1" nao sim
  nao="$(grep -cE '^SONDA [a-z_]+ conseguiu=não( |$)' -- "$arquivo")"
  sim="$(grep -cE '^SONDA [a-z_]+ conseguiu=sim( |$)' -- "$arquivo")"
  echo "SONDA RESUMO: conseguiu=não em ${nao:-0}, conseguiu=sim em ${sim:-0} (esperado: 10 e 0)"
  if grep -qE '^SONDA interfaces conseguiu=sim( |$)' -- "$arquivo"; then
    echo "AVISO: a tentativa interfaces viu interfaces além de lo (o núcleo de teste do Firecracker pode trazer tunl0 e sit0); hoje a regra é estrita e barra a publicação, e a decisão é do coordenador"
  fi
}

diagnosticar_aborto() {
  # No aborto do publicar.sh: as últimas negações de AppArmor e seccomp do núcleo e o fim do
  # registro de auditoria, se existir (com o auditd ligado, as negações podem estar só lá).
  echo "== diagnóstico do aborto: dmesg, últimas 60 linhas de AppArmor e seccomp"
  dmesg 2>&1 | grep -Ei 'apparmor|seccomp' | tail -n 60
  if [ -f "$LOG_DE_AUDITORIA" ]; then
    echo "== diagnóstico do aborto: fim de $LOG_DE_AUDITORIA"
    tail -n 60 -- "$LOG_DE_AUDITORIA"
  else
    echo "sem $LOG_DE_AUDITORIA"
  fi
}

enviar_versao() {
  local aqui la
  echo "== cópia no depósito ($(agora))"
  copiar_no_deposito "$DIR"/* "$DEPOSITO/artefatos/caixa/versoes/$VERSAO/" \
    || parar "não enviou a pasta da versão para artefatos/caixa/versoes/$VERSAO/: ${ERRO_DO_GCLOUD:-sem mensagem do gcloud} (a versão ficou publicada nesta máquina; ultima-publicada.txt não mudou)"
  aqui="$(cd "$DIR" && find . -maxdepth 1 -type f -printf '%f\n' | LC_ALL=C sort)" \
    || parar "não listou $DIR"
  la="$(gcloud storage ls "$DEPOSITO/artefatos/caixa/versoes/$VERSAO/" 2> "$REGISTROS/gcloud-ls-erros.txt")" \
    || parar "não listou artefatos/caixa/versoes/$VERSAO/ no depósito: $(ultima_linha_de "$REGISTROS/gcloud-ls-erros.txt") (ultima-publicada.txt não mudou)"
  la="$(printf '%s\n' "$la" | sed 's#.*/##; /^$/d' | LC_ALL=C sort)"
  if [ -z "$aqui" ] || [ "$aqui" != "$la" ]; then
    parar "a cópia em artefatos/caixa/versoes/$VERSAO/ não tem os mesmos arquivos da pasta da versão (ultima-publicada.txt não mudou)"
  fi
  printf '%s\n' "$VERSAO" | copiar_no_deposito - "$DEPOSITO/artefatos/caixa/versoes/ultima-publicada.txt" \
    || parar "não gravou artefatos/caixa/versoes/ultima-publicada.txt: ${ERRO_DO_GCLOUD:-sem mensagem do gcloud} (a cópia da versão já está no depósito)"
  echo "ENVIADA artefatos/caixa/versoes/$VERSAO/ ($(printf '%s\n' "$aqui" | wc -l) arquivos: $(printf '%s\n' "$aqui" | tr '\n' ' '))"
  echo "ENVIADA artefatos/caixa/versoes/ultima-publicada.txt = $VERSAO"
}

principal() {
  # Em qualquer saída, o ouvinte e o contêiner do controle saem; um sinal vira parada.
  trap ao_sair EXIT
  trap 'parar "recebeu o sinal HUP"' HUP
  trap 'parar "recebeu o sinal INT"' INT
  trap 'parar "recebeu o sinal TERM"' TERM
  # Até a publicação, toda parada imprime também "RESULTADO ... publicada=não".
  PUBLICADA_NA_PARADA=não
  echo "== início $(agora)"
  conferir_maquina
  preparar_pastas
  trazer_codigo
  ler_fixadas
  trazer_e_conferir_binarios
  montar_raiz
  montar_hospedeiro
  gerar_o_manifesto
  mover_para_versoes
  provar_carga
  marcar_imagem
  controle_positivo
  carregar_perfil_da_versao
  rodar_publicar
  resultado_da_publicacao "$REGISTROS/publicar.txt" "$CODIGO_DO_PUBLICAR" "$VERSAO"
  resumir_sonda "$REGISTROS/publicar.txt"
  if [ "$PUBLICADA" != sim ]; then
    diagnosticar_aborto
    parar "publicação abortada: $MOTIVO"
  fi
  # Publicada nesta máquina: uma parada no envio ao depósito diz "publicada=sim".
  PUBLICADA_NA_PARADA=sim
  enviar_versao
  echo "== fim $(agora)"
  echo "RESULTADO MONTAGEM E PUBLICAÇÃO: versao=$VERSAO publicada=sim"
}

# Rodado como programa (e não carregado com source, como nos testes), monta e publica.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  principal "$@"
fi
