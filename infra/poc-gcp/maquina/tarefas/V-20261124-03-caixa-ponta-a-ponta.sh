#!/bin/bash
# Ponta a ponta, medidas e quadros para a leitura (Tarefa 15 do plano da caixa, 24/11/2026).
#
# Manda os laudos fictícios dos lotes registrados pelo serviço da caixa, de ponta a ponta
# (HTTP, máquina virtual Firecracker nova por documento, quadros conferidos), mede os tempos
# e grava os quadros (pontos crus) que a leitura e o simulador usam: a 200 pontos por
# polegada pelo serviço (L-20261121-04, -01, -05 e -06) e a 150 pelo gerador de teste, num
# contêiner separado da mesma imagem (L-20261121-04, -05 e -06).
#
# Roda na fila "caixa", pelo laço de tarefas, numa máquina com virtualização aninhada e sem
# internet. Em ordem:
#   1. a máquina: root, /dev/kvm, Docker, AppArmor, Python 3.10, chroot, unshare e mount;
#      nenhum contêiner caixa de antes, nada montado em /mnt/raiz-caixa nem em
#      /run/caixa-segredo; o tipo de máquina e a zona (só instance/machine-type e
#      instance/zone dos metadados), para o registro; nenhuma das sete pastas
#      quadros/<lote>/<dpi>/ já no depósito (nada é enviado por cima);
#   2. pastas de trabalho novas; traz o código (codigo/caixa-v1/ia.tgz) e as rodas do Python
#      3.10 (artefatos/caixa/rodas-py310/, para o pypdf do gerador de adversos);
#   3. sem /opt/caixa/em-uso: traz a versão de artefatos/caixa/versoes/ultima-publicada.txt e
#      roda o publicar.sh, que repete o teste de saída e só então liga em-uso. Confere a
#      versão em uso (manifesto, valores fixados e hashes) pelo publicar.py;
#   4. gera um código de acesso novo em /run/caixa-segredo/codigo (tmpfs próprio, 0400, de
#      root). O código nunca sai da máquina: não vai a argumento, ao depósito nem ao
#      registro, e cada arquivo é conferido antes de ser impresso ou enviado;
#   5. carrega o perfil AppArmor da versão e roda o rodar_servico.sh com /opt/caixa/em-uso e
#      o arquivo do código (rede caixa-rede, sem saída, porta só em 127.0.0.1); espera
#      GET /saude por até 30 s;
#   6. confere que o código do hospedeiro em /opt/caixa/repo é o mesmo de /app na imagem da
#      versão (o gerador de quadros roda o hospedeiro de /repo);
#   7. traz os quatro lotes de entrada/<lote>/ (só os .pdf) e os registros de
#      codigo/caixa-v1/lotes/; monta raiz.ext4 só de leitura em /mnt/raiz-caixa e confere o
#      dentro.py com o manifesto; gera os adversos em /opt/caixa/adversos;
#   8. roda o medidor (ia.caixa.testes.medir_ponta_a_ponta), com o PYTHONPATH das rodas;
#   9. para o contêiner caixa (nada mais roda nele) e gera os quadros a 150 com docker run
#      --rm da mesma imagem, com as opções de segurança do rodar_servico.sh, sem rede, sem
#      porta e sem código de acesso, pelo mesmo Abridor e o mesmo ExecutorFirecracker
#      (ia.caixa.testes.gerar_quadros); reprova se não sair com 0 e três linhas QUADROS;
#  10. roda publicar.sh --so-sonda /opt/caixa/em-uso (o teste de saída de novo, no fim);
#  11. guarda o docker logs do caixa em servico.log e para se o log, o registro ou qualquer
#      saída tiver a marca SDLK-MARCA ou o código de acesso (nada é enviado);
#  12. envia registro.json, servico.log e esperado.json para saidas/caixa/<tarefa>/; sem
#      nenhuma falha, envia cada /opt/caixa/quadros/<lote>/<dpi>/ (só manifesto.json e
#      .quadros, conferidos, com o dpi de cada quadro, sem PDF) para quadros/<lote>/<dpi>/,
#      com --no-clobber e nunca por cima de uma pasta que já exista no depósito ("livre" só
#      com a listagem vazia ou "matched no objects"; outro erro do gcloud para); no fim,
#      confere que as sete pastas foram;
#  13. tira os contêineres, desmonta a raiz e apaga o código (também em qualquer saída).
# A última linha diz o resultado: "RESULTADO PONTA A PONTA (roteiro): ... aprovado" ou
# "PARADO: ...".
#
# Só laudos fictícios, dos lotes registrados e conferidos pelo SHA-256; os originais nunca
# saem da máquina. O roteiro não liga NAT, não cria máquina e não muda a rede do projeto.
#
# O roteiro é feito de funções e só roda quando executado (o laço roda com bash). Carregado
# com source, pelos testes, só define as funções.
set -u
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
umask 022

DEPOSITO="gs://sanduleak-exemplo-poc"
TAREFA="V-20261124-03-caixa-ponta-a-ponta"
VERIFICACAO="V-20261124-03"
BASE=/opt/caixa
REPO=$BASE/repo
VERSOES=$BASE/versoes
EM_USO=$BASE/em-uso
PY310=$BASE/py310
LOTES=$BASE/lotes
REGISTROS_DOS_LOTES=$LOTES/registros
ADVERSOS=$BASE/adversos
QUADROS=$BASE/quadros
TRABALHO=$BASE/ponta-a-ponta
BAIXADOS=$TRABALHO/baixados
RODAS=$TRABALHO/rodas
SAIDA=$TRABALHO/saida
RAIZ_MONTADA=/mnt/raiz-caixa
PASTA_DO_CODIGO=/run/caixa-segredo
ARQUIVO_DO_CODIGO=$PASTA_DO_CODIGO/codigo
PORTA_DO_SERVICO=8090
URL_DO_SERVICO="http://127.0.0.1:$PORTA_DO_SERVICO"
PERFIL=caixa-jailer
NOME_DO_SERVICO=caixa
NOME_DOS_QUADROS="caixa-quadros-$$"
LOTES_DA_TAREFA=(L-20261121-04 L-20261121-01 L-20261121-05 L-20261121-06)
LOTES_A_150=(L-20261121-04 L-20261121-05 L-20261121-06)
DPI_DO_SERVICO=200
DPI_DO_TESTE=150
DOCUMENTOS_POR_LOTE=24
MARCA=SDLK-MARCA
PACOTE_FIXADO="pypdf=6.11.0"
# Prazos (estimativas: o medidor leva de 15 a 30 minutos e os quadros a 150, de 3 a 8).
PRAZO_DA_SAUDE_S=30
PRAZO_DO_MEDIDOR_S=5400
PRAZO_DOS_QUADROS_S=3600
PRAZO_DA_PARADA_S=60
# Os alvos da sonda são os padrão da partida mais o roteador padrão, e a porta do serviço só
# em 127.0.0.1 (o padrão do rodar_servico.sh); nada disso vem do ambiente.
unset ALVO_EXTRA ENDERECO_PUBLICADO

# GET /saude no serviço (python3 -I -B -S -c ... PORTA): imprime o corpo e sai com 0 só com 200.
SAUDE='import http.client, sys
conexao = http.client.HTTPConnection("127.0.0.1", int(sys.argv[1]), timeout=3)
conexao.request("GET", "/saude")
resposta = conexao.getresponse()
corpo = resposta.read(4096)
print(corpo.decode("utf-8", "replace"))
sys.exit(0 if resposta.status == 200 else 1)'

# O código do hospedeiro numa árvore (python3 -I -B -S -c ... RAIZ): uma linha "sha256  caminho"
# por arquivo de ia/__init__.py, ia/comum e ia/caixa, sem testes, dentro, montagem e
# __pycache__, como o montar_hospedeiro.sh copia para /app.
LISTA_DO_CODIGO='import hashlib, os, sys
raiz = sys.argv[1]
linhas = []
for topo in ("ia/__init__.py", "ia/comum", "ia/caixa"):
    if os.path.isfile(os.path.join(raiz, topo)):
        arquivos = [topo]
    else:
        arquivos = []
        for pasta, subpastas, nomes in os.walk(os.path.join(raiz, topo)):
            relativa = os.path.relpath(pasta, raiz).replace(os.sep, "/")
            subpastas[:] = [s for s in subpastas if s not in ("testes", "__pycache__")
                            and relativa + "/" + s not in ("ia/caixa/dentro", "ia/caixa/montagem")]
            arquivos += [relativa + "/" + n for n in nomes if n != "testes" and not n.endswith(".pyc")]
    for relativo in arquivos:
        with open(os.path.join(raiz, relativo), "rb") as arquivo:
            linhas.append(hashlib.sha256(arquivo.read()).hexdigest() + "  " + relativo)
print("\n".join(sorted(linhas)))'

# Vazamento (python3 -I -B -S -c ... ARQUIVO_DO_CODIGO MARCA ARQUIVO...): diz só qual arquivo
# tem o código de acesso ou a marca, nunca o conteúdo. 0 limpo, 1 com vazamento, 2 sem ler.
VAZAMENTO='import sys
with open(sys.argv[1], "rb") as arquivo:
    codigo = arquivo.read().rstrip(b"\r\n")
marca = sys.argv[2].encode("ascii")
if len(codigo) < 32:
    print("VAZAMENTO não conferido: o arquivo do código não pôde ser lido")
    sys.exit(2)
achados = 0
for caminho in sys.argv[3:]:
    try:
        with open(caminho, "rb") as arquivo:
            dados = arquivo.read()
    except OSError:
        print("VAZAMENTO não conferido: %s não pôde ser lido" % caminho)
        sys.exit(2)
    if codigo in dados:
        print("VAZAMENTO em %s: o código de acesso" % caminho)
        achados += 1
    if marca in dados:
        print("VAZAMENTO em %s: a marca %s" % (caminho, sys.argv[2]))
        achados += 1
sys.exit(1 if achados else 0)'

# Uma pasta de quadros antes do envio (python3 -I -B -S -c ... PASTA LOTE DPI ORIGEM VERSAO
# DOCUMENTOS): só manifesto.json e .quadros; o manifesto na forma, com o lote, o dpi, a origem
# e a versão esperados; um .quadros por documento, com o tamanho e o SHA-256 do manifesto, e
# cada quadro dele com a marca SDLKPX01, RGB de 8 bits e o dpi da pasta, até o fim do arquivo.
PASTA_DE_QUADROS='import hashlib, json, os, struct, sys
pasta, lote, dpi, origem, versao, documentos = sys.argv[1:7]
nomes = sorted(os.listdir(pasta))
estranhos = [n for n in nomes if n != "manifesto.json" and not n.endswith(".quadros")]
if estranhos or any(not os.path.isfile(os.path.join(pasta, n)) or os.path.islink(os.path.join(pasta, n)) for n in nomes):
    sys.exit("arquivo fora do combinado em %s: %s" % (pasta, (estranhos or ["?"])[0]))
with open(os.path.join(pasta, "manifesto.json"), "rb") as arquivo:
    manifesto = json.loads(arquivo.read().decode("utf-8"))
esperado = {"lote": lote, "dpi": int(dpi), "formato": "SDLKPX01", "versao_da_caixa": versao, "origem": origem}
for chave, valor in esperado.items():
    if manifesto.get(chave) != valor:
        sys.exit("manifesto de %s/%s: %s diferente do esperado" % (lote, dpi, chave))
itens = manifesto.get("documentos")
if not isinstance(itens, list) or len(itens) != int(documentos):
    sys.exit("manifesto de %s/%s: não tem %s documentos" % (lote, dpi, documentos))
quadros = sorted(n[:-len(".quadros")] for n in nomes if n.endswith(".quadros"))
if quadros != sorted(item["id"] for item in itens):
    sys.exit("manifesto de %s/%s: os .quadros não são os documentos do manifesto" % (lote, dpi))
paginas = 0
for item in itens:
    with open(os.path.join(pasta, item["id"] + ".quadros"), "rb") as arquivo:
        dados = arquivo.read()
    if len(dados) != item["bytes"] or hashlib.sha256(dados).hexdigest() != item["quadros_sha256"]:
        sys.exit("%s/%s %s: tamanho ou SHA-256 diferente do manifesto" % (lote, dpi, item["id"]))
    posicao = 0
    quadros_lidos = 0
    while posicao < len(dados):
        if len(dados) - posicao < 32:
            sys.exit("%s/%s %s: quadro truncado" % (lote, dpi, item["id"]))
        marca, largura, altura, canais, bits, _, _, _, dpi_do_quadro = struct.unpack_from("<8sIIBBHIII", dados, posicao)
        if marca != b"SDLKPX01" or canais != 3 or bits != 8:
            sys.exit("%s/%s %s: quadro fora do formato" % (lote, dpi, item["id"]))
        if dpi_do_quadro != int(dpi):
            sys.exit("%s/%s %s: quadro a %d dpi, e a pasta é de %s dpi" % (lote, dpi, item["id"], dpi_do_quadro, dpi))
        posicao += 32 + largura * altura * 3
        quadros_lidos += 1
    if posicao != len(dados) or quadros_lidos != item["paginas"]:
        sys.exit("%s/%s %s: os quadros não são as páginas do manifesto" % (lote, dpi, item["id"]))
    paginas += item["paginas"]
print("PASTA %s/%s documentos=%d paginas=%d origem=%s" % (lote, dpi, len(itens), paginas, origem))'

DIR=""
VERSAO=""
VERSAO_PUBLICADA=""
IMAGEM=""
TIPO=desconhecido
ZONA=desconhecida
CODIGO_DO_MEDIDOR=""
RESULTADO_DO_MEDIDOR=""
SITUACAO_DOS_QUADROS="não rodou"
SITUACAO_DA_SONDA="não rodou"
ENVIADOS=não
FALHAS=()
CRIOU_O_SERVICO=0
CRIOU_OS_QUADROS=0
MONTOU_A_RAIZ=0
MONTOU_O_CODIGO=0
VERSAO_BAIXANDO=""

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

limpar() {
  # Em qualquer saída, e uma vez só cada coisa: os contêineres deste roteiro, a raiz montada
  # (com o que o medidor tiver deixado montado dentro dela) e o código de acesso. Calado: a
  # última linha do registro é o resultado.
  if [ "$CRIOU_OS_QUADROS" = 1 ]; then
    CRIOU_OS_QUADROS=0
    docker rm -f "$NOME_DOS_QUADROS" >/dev/null 2>&1
  fi
  if [ "$CRIOU_O_SERVICO" = 1 ]; then
    CRIOU_O_SERVICO=0
    docker rm -f "$NOME_DO_SERVICO" >/dev/null 2>&1
  fi
  if [ "$MONTOU_A_RAIZ" = 1 ]; then
    MONTOU_A_RAIZ=0
    umount -R "$RAIZ_MONTADA" >/dev/null 2>&1 || umount -R -l "$RAIZ_MONTADA" >/dev/null 2>&1
  fi
  if [ "$MONTOU_O_CODIGO" = 1 ]; then
    MONTOU_O_CODIGO=0
    rm -f -- "$ARQUIVO_DO_CODIGO"
    umount "$PASTA_DO_CODIGO" >/dev/null 2>&1 || umount -l "$PASTA_DO_CODIGO" >/dev/null 2>&1
  fi
  if [ -n "$VERSAO_BAIXANDO" ]; then
    rm -rf --one-file-system -- "$VERSAO_BAIXANDO"
    VERSAO_BAIXANDO=""
  fi
  return 0
}

falhar() {
  # falhar MOTIVO: anota uma falha que não impede os passos seguintes (o resultado sai no fim).
  echo "FALHA: $*"
  FALHAS+=("$*")
}

ler_metadado() {
  # ler_metadado CAMPO: o último trecho de instance/CAMPO dos metadados da máquina (só
  # machine-type e zone), ou "desconhecido".
  local valor
  case "$1" in
    machine-type | zone) ;;
    *) parar "ler_metadado só lê machine-type e zone" ;;
  esac
  valor="$(curl -sf -m 5 -H 'Metadata-Flavor: Google' "http://metadata.google.internal/computeMetadata/v1/instance/$1" 2>/dev/null)" || valor=""
  valor="${valor##*/}"
  [[ "$valor" =~ ^[A-Za-z0-9._-]{1,64}$ ]] || valor=desconhecido
  printf '%s\n' "$valor"
}

conferir_maquina() {
  local python docker programa
  echo "== máquina ($(agora))"
  [ "$(id -u)" = 0 ] || parar "precisa rodar como root"
  echo "núcleo: $(uname -r)"
  echo "sistema: $(. /etc/os-release && echo "$PRETTY_NAME")"
  echo "processador: $(grep -m 1 '^model name' /proc/cpuinfo | cut -d: -f2- | sed 's/^ *//')"
  echo "processadores: $(nproc)  memória: $(free -m | awk '/^Mem/ {print $2}') MB"
  [ -e /dev/kvm ] || modprobe kvm_intel 2>&1
  [ -e /dev/kvm ] || parar "sem /dev/kvm (a máquina precisa de virtualização aninhada)"
  docker="$(docker version --format '{{.Server.Version}}' 2>&1)" || parar "o Docker não responde: $docker"
  echo "docker: $docker"
  command -v apparmor_parser >/dev/null || parar "sem apparmor_parser"
  [ "$(cat /sys/module/apparmor/parameters/enabled 2>/dev/null)" = Y ] || parar "o AppArmor está desligado"
  for programa in chroot unshare mount umount curl sha256sum; do
    command -v "$programa" >/dev/null || parar "sem $programa"
  done
  python="$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>&1)" \
    || parar "o python3 do sistema não roda: $python"
  echo "python3: $python"
  [[ "$python" =~ ^3\.10\.[0-9]+$ ]] || parar "o python3 do sistema não é o 3.10 ($python)"
  if docker container inspect "$NOME_DO_SERVICO" >/dev/null 2>&1; then
    parar "já existe um contêiner $NOME_DO_SERVICO de antes; este roteiro só tira o que ele mesmo cria"
  fi
  if mountpoint -q "$RAIZ_MONTADA" 2>/dev/null || mountpoint -q "$PASTA_DO_CODIGO" 2>/dev/null; then
    parar "$RAIZ_MONTADA ou $PASTA_DO_CODIGO já está montado (sobra de uma execução anterior)"
  fi
  TIPO="$(ler_metadado machine-type)"
  ZONA="$(ler_metadado zone)"
  echo "tipo de máquina: $TIPO  zona: $ZONA"
  df -h /opt
}

preparar_pastas() {
  local pasta
  for pasta in "$BASE" "$VERSOES"; do
    mkdir -p -- "$pasta" && chown 0:0 -- "$pasta" && chmod 0755 -- "$pasta" || parar "não preparou $pasta"
  done
  rm -rf --one-file-system -- "$TRABALHO" "$LOTES" "$ADVERSOS" "$QUADROS" "$PY310" "$REPO" \
    || parar "não apagou as pastas de uma execução anterior"
  mkdir -m 0755 -- "$REPO" "$LOTES" "$REGISTROS_DOS_LOTES" "$QUADROS" "$PY310" "$TRABALHO" \
    && mkdir -m 0700 -- "$BAIXADOS" "$RODAS" "$SAIDA" \
    || parar "não criou as pastas de trabalho"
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
  gcloud storage cp "$DEPOSITO/codigo/caixa-v1/ia.tgz" "$BAIXADOS/ia.tgz" >/dev/null 2>&1 \
    || parar "não trouxe codigo/caixa-v1/ia.tgz"
  echo "ia.tgz: $(stat -c %s -- "$BAIXADOS/ia.tgz") bytes, sha256 $(sha256sum -- "$BAIXADOS/ia.tgz" | cut -c1-64)"
  tar -xzf "$BAIXADOS/ia.tgz" -C "$REPO" --no-same-owner --no-same-permissions || parar "não abriu ia.tgz"
  chmod -R go-w -- "$REPO" || parar "não tirou a escrita de grupo e outros em $REPO"
  for arquivo in ia/__init__.py ia/comum/pontos.py ia/caixa/limites.py ia/caixa/hospedeiro/partida.py \
      ia/caixa/hospedeiro/publicar.py ia/caixa/montagem/publicar.sh ia/caixa/montagem/rodar_servico.sh \
      ia/caixa/testes/__init__.py ia/caixa/testes/gerar_pdfs.py ia/caixa/testes/medir_ponta_a_ponta.py \
      ia/caixa/testes/gerar_quadros.py; do
    [ -f "$REPO/$arquivo" ] || parar "falta $arquivo no ia.tgz"
  done
  tirar_cr_dos_roteiros
  echo "medidor: sha256 $(sha256sum -- "$REPO/ia/caixa/testes/medir_ponta_a_ponta.py" | cut -c1-64)"
  echo "gerador de quadros: sha256 $(sha256sum -- "$REPO/ia/caixa/testes/gerar_quadros.py" | cut -c1-64)"
}

trazer_rodas() {
  local roda versao
  local -a rodas=()
  echo "== rodas do Python 3.10 ($(agora))"
  gcloud storage cp "$DEPOSITO/artefatos/caixa/rodas-py310/*" "$RODAS/" >/dev/null 2>&1 \
    || parar "não trouxe artefatos/caixa/rodas-py310/"
  for roda in "$RODAS"/*.whl; do
    [ -f "$roda" ] && rodas+=("$roda")
  done
  [ "${#rodas[@]}" -gt 0 ] || parar "artefatos/caixa/rodas-py310/ não tem nenhuma roda (.whl)"
  for roda in "${rodas[@]}"; do
    python3 -m zipfile -e "$roda" "$PY310/" || parar "não abriu $(basename -- "$roda")"
  done
  versao="$(cd "$REPO" && PYTHONPATH="$PY310" python3 -c '
import sys
import pypdf
if not pypdf.__file__.startswith(sys.argv[1] + "/"):
    sys.exit("pypdf veio de %s, e não de %s" % (pypdf.__file__, sys.argv[1]))
print("pypdf=" + pypdf.__version__)' "$PY310" 2>&1)" || parar "o pypdf das rodas não carrega: $(printf '%s\n' "$versao" | tail -n 1)"
  [ "$versao" = "$PACOTE_FIXADO" ] || parar "o pypdf das rodas não é o fixado ($versao, e não $PACOTE_FIXADO)"
  echo "rodas: ${#rodas[@]}, $versao"
}

trazer_versao_publicada() {
  # Sem versão em uso: traz a última publicada (pelo nome em ultima-publicada.txt) para
  # /opt/caixa/versoes/<versao>, se ainda não estiver lá. VERSAO_PUBLICADA recebe o nome.
  local nome destino
  echo "== versão publicada ($(agora))"
  gcloud storage cp "$DEPOSITO/artefatos/caixa/versoes/ultima-publicada.txt" "$BAIXADOS/ultima-publicada.txt" >/dev/null 2>&1 \
    || parar "não trouxe artefatos/caixa/versoes/ultima-publicada.txt"
  nome="$(tr -d '\r\n ' < "$BAIXADOS/ultima-publicada.txt")"
  [[ "$nome" =~ ^[0-9a-f]{16}$ ]] || parar "ultima-publicada.txt fora da forma (16 hexadecimais)"
  VERSAO_PUBLICADA="$nome"
  destino="$VERSOES/$nome"
  if [ -e "$destino" ] || [ -L "$destino" ]; then
    echo "a versão $nome já está em $destino (o publicar.sh confere)"
    return 0
  fi
  VERSAO_BAIXANDO="$VERSOES/.baixando-$nome-$$"
  mkdir -m 0755 -- "$VERSAO_BAIXANDO" || parar "não criou $VERSAO_BAIXANDO"
  gcloud storage cp "$DEPOSITO/artefatos/caixa/versoes/$nome/*" "$VERSAO_BAIXANDO/" >/dev/null 2>&1 \
    || parar "não trouxe artefatos/caixa/versoes/$nome/"
  chown -R 0:0 -- "$VERSAO_BAIXANDO" && chmod -R go-w -- "$VERSAO_BAIXANDO" \
    || parar "não ajustou dono e modo da versão baixada"
  [ "$(sha256sum -- "$VERSAO_BAIXANDO/manifesto.json" | cut -c1-16)" = "$nome" ] \
    || parar "o manifesto.json baixado não é o da versão $nome"
  mv -T -- "$VERSAO_BAIXANDO" "$destino" || parar "não moveu a versão para $destino"
  VERSAO_BAIXANDO=""
  echo "versão $nome em $destino: $(ls -- "$destino" | tr '\n' ' ')"
}

publicar_a_versao() {
  local codigo
  echo "== publicar.sh $VERSOES/$VERSAO_PUBLICADA ($(agora))"
  bash "$REPO/ia/caixa/montagem/publicar.sh" "$VERSOES/$VERSAO_PUBLICADA" > "$SAIDA/publicar.txt" 2>&1
  codigo=$?
  cat -- "$SAIDA/publicar.txt"
  [ "$codigo" = 0 ] && grep -qxF -e "PUBLICADA $VERSAO_PUBLICADA" -- "$SAIDA/publicar.txt" \
    || parar "o publicar.sh não publicou a versão $VERSAO_PUBLICADA (código $codigo): $(ultima_linha_de "$SAIDA/publicar.txt")"
}

garantir_versao_em_uso() {
  local versoes saida
  if [ ! -e "$EM_USO" ] && [ ! -L "$EM_USO" ]; then
    trazer_versao_publicada
    publicar_a_versao
  fi
  echo "== versão em uso ($(agora))"
  DIR="$(readlink -e -- "$EM_USO")" || parar "$EM_USO não leva a uma pasta"
  VERSAO="$(basename -- "$DIR")"
  versoes="$(readlink -e -- "$VERSOES")" || parar "$VERSOES não existe"
  [[ "$VERSAO" =~ ^[0-9a-f]{16}$ ]] && [ "$DIR" = "$versoes/$VERSAO" ] \
    || parar "a versão em uso ($DIR) não está em $VERSOES/<versao>"
  saida="$(cd "$REPO" && python3 -E -B -s -m ia.caixa.hospedeiro.publicar conferir "$DIR" 2>&1)" \
    || parar "a versão em uso não confere: $(printf '%s\n' "$saida" | tail -n 1)"
  IMAGEM="$(printf '%s\n' "$saida" | sed -n "s/^VERSAO $VERSAO IMAGEM \(sha256:[0-9a-f]\{64\}\)\$/\1/p")"
  [ -n "$IMAGEM" ] || parar "a conferência da versão não devolveu o id da imagem"
  echo "versão em uso: $VERSAO, imagem $IMAGEM"
}

gerar_codigo() {
  # Um código novo, só desta execução, num tmpfs próprio: nunca em argumento, nunca no
  # depósito. O python3 escreve direto no arquivo (0600 pelo umask, depois 0400).
  echo "== código de acesso ($(agora))"
  mkdir -p -m 0700 -- "$PASTA_DO_CODIGO" && chown 0:0 -- "$PASTA_DO_CODIGO" && chmod 0700 -- "$PASTA_DO_CODIGO" \
    || parar "não criou $PASTA_DO_CODIGO"
  mount -t tmpfs -o size=64k,mode=0700,nosuid,nodev,noexec tmpfs "$PASTA_DO_CODIGO" \
    || parar "não montou o tmpfs em $PASTA_DO_CODIGO"
  MONTOU_O_CODIGO=1
  (umask 077 && python3 -I -B -S -c "import secrets; print(secrets.token_urlsafe(48))" > "$ARQUIVO_DO_CODIGO") \
    || parar "não gerou o código de acesso"
  chmod 0400 -- "$ARQUIVO_DO_CODIGO" || parar "não ajustou o modo do arquivo do código"
  [ "$(stat -c '%s %a %u' -- "$ARQUIVO_DO_CODIGO")" = "65 400 0" ] \
    || parar "o arquivo do código não ficou com 64 caracteres, 0400 e de root"
  echo "código de acesso: novo, em $ARQUIVO_DO_CODIGO (tmpfs, 0400, de root); não sai desta máquina"
}

conferir_vazamento() {
  # conferir_vazamento ARQUIVO...: 0 se nenhum tem o código nem a marca; senão diz qual.
  python3 -I -B -S -c "$VAZAMENTO" "$ARQUIVO_DO_CODIGO" "$MARCA" "$@"
}

mostrar_conferido() {
  # mostrar_conferido ARQUIVO: imprime o arquivo só depois de conferir que ele não tem o
  # código nem a marca; com vazamento, para sem imprimir.
  local saida
  saida="$(conferir_vazamento "$1")" || parar "$(basename -- "$1") não foi impresso: ${saida:-sem resposta da conferência}"
  cat -- "$1"
}

carregar_perfil_da_versao() {
  local erro
  erro="$(apparmor_parser -r "$DIR/apparmor-caixa" 2>&1)" \
    || parar "o apparmor_parser recusou o perfil da versão: $(printf '%s\n' "$erro" | tail -n 1)"
  grep -qxF -e "$PERFIL (enforce)" -- /sys/kernel/security/apparmor/profiles \
    || parar "o perfil $PERFIL não aparece em enforce em /sys/kernel/security/apparmor/profiles"
  echo "perfil AppArmor: $PERFIL (enforce), o da versão $VERSAO"
}

subir_servico() {
  local codigo
  echo "== serviço ($(agora))"
  CRIOU_O_SERVICO=1
  bash "$REPO/ia/caixa/montagem/rodar_servico.sh" "$EM_USO" "$ARQUIVO_DO_CODIGO" > "$SAIDA/rodar_servico.txt" 2>&1
  codigo=$?
  mostrar_conferido "$SAIDA/rodar_servico.txt"
  [ "$codigo" = 0 ] && grep -qxF -e "SERVICO $NOME_DO_SERVICO versao=$VERSAO" -- "$SAIDA/rodar_servico.txt" \
    || parar "o serviço não subiu (código $codigo): $(ultima_linha_de "$SAIDA/rodar_servico.txt")"
}

esperar_saude() {
  local inicio="$SECONDS" saida
  while :; do
    if saida="$(python3 -I -B -S -c "$SAUDE" "$PORTA_DO_SERVICO" 2>/dev/null)"; then
      echo "SAÚDE: $saida"
      return 0
    fi
    [ $((SECONDS - inicio)) -lt "$PRAZO_DA_SAUDE_S" ] || parar "GET /saude não respondeu 200 em $PRAZO_DA_SAUDE_S s"
    sleep 1
  done
}

conferir_codigo_da_imagem() {
  # O gerador de quadros roda o hospedeiro de /repo (o código trazido); ele tem de ser o
  # mesmo de /app na imagem da versão, senão os quadros a 150 sairiam de outro código.
  local na_imagem no_repo diferentes
  echo "== código do hospedeiro: repositório e imagem ($(agora))"
  na_imagem="$(docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --user 65534:65534 --memory 512m --pids-limit 64 --entrypoint /usr/bin/python3 "$IMAGEM" \
    -I -B -S -c "$LISTA_DO_CODIGO" /app 2>&1)" || parar "não listou o código de /app na imagem: $(printf '%s\n' "$na_imagem" | tail -n 1)"
  no_repo="$(python3 -I -B -S -c "$LISTA_DO_CODIGO" "$REPO" 2>&1)" \
    || parar "não listou o código de $REPO: $(printf '%s\n' "$no_repo" | tail -n 1)"
  if [ "$na_imagem" != "$no_repo" ]; then
    diferentes="$(diff <(printf '%s\n' "$na_imagem") <(printf '%s\n' "$no_repo") | sed -n 's/^[<>] [0-9a-f]\{64\}  //p' | sort -u | head -n 5 | tr '\n' ' ')"
    parar "o código do hospedeiro em $REPO não é o da imagem da versão $VERSAO (diferem: $diferentes)"
  fi
  echo "código do hospedeiro igual ao da imagem: $(printf '%s\n' "$no_repo" | wc -l) arquivos"
}

trazer_lotes() {
  local lote quantos
  echo "== lotes ($(agora))"
  for lote in "${LOTES_DA_TAREFA[@]}"; do
    mkdir -m 0755 -- "$LOTES/$lote" || parar "não criou $LOTES/$lote"
    gcloud storage cp "$DEPOSITO/entrada/$lote/*.pdf" "$LOTES/$lote/" >/dev/null 2>&1 \
      || parar "não trouxe entrada/$lote/*.pdf"
    gcloud storage cp "$DEPOSITO/codigo/caixa-v1/lotes/$lote.json" "$REGISTROS_DOS_LOTES/$lote.json" >/dev/null 2>&1 \
      || parar "não trouxe codigo/caixa-v1/lotes/$lote.json"
    quantos="$(find "$LOTES/$lote" -maxdepth 1 -type f -name '*.pdf' | wc -l)"
    echo "lote $lote: $quantos PDFs, registro sha256 $(sha256sum -- "$REGISTROS_DOS_LOTES/$lote.json" | cut -c1-64)"
    [ "$quantos" -ge "$DOCUMENTOS_POR_LOTE" ] || parar "o lote $lote veio com $quantos PDFs, menos de $DOCUMENTOS_POR_LOTE"
  done
}

montar_a_raiz() {
  local esperado obtido
  echo "== raiz da máquina virtual ($(agora))"
  mkdir -p -- "$RAIZ_MONTADA" || parar "não criou $RAIZ_MONTADA"
  mount -o loop,ro,nosuid,nodev -- "$DIR/raiz.ext4" "$RAIZ_MONTADA" || parar "não montou raiz.ext4 em $RAIZ_MONTADA"
  MONTOU_A_RAIZ=1
  esperado="$(python3 -I -B -S -c 'import json, sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["raiz"]["dentro_sha256"])' "$DIR/manifesto.json" 2>&1)" \
    || parar "não leu raiz.dentro_sha256 do manifesto"
  obtido="$(sha256sum -- "$RAIZ_MONTADA/caixa/dentro.py" | cut -c1-64)" || parar "a raiz montada não tem /caixa/dentro.py"
  [ "$obtido" = "$esperado" ] || parar "o dentro.py da raiz montada ($obtido) não é o do manifesto ($esperado)"
  echo "raiz.ext4 só de leitura em $RAIZ_MONTADA; dentro.py sha256 $obtido, o do manifesto"
}

gerar_os_adversos() {
  local saida
  echo "== adversos ($(agora))"
  saida="$(cd "$REPO" && PYTHONPATH="$PY310" python3 -B -m ia.caixa.testes.gerar_pdfs --pasta "$ADVERSOS" 2>&1)" \
    || parar "o gerador de adversos falhou: $(printf '%s\n' "$saida" | tail -n 1)"
  printf '%s\n' "$saida"
  [[ "$(printf '%s\n' "$saida" | tail -n 1)" =~ ^ADVERSOS\ [0-9]+$ ]] && [ -f "$ADVERSOS/esperado.json" ] \
    || parar "o gerador de adversos não terminou com a linha ADVERSOS e o esperado.json"
}

argumentos_do_medidor() {
  # Os argumentos do medidor, um por linha (o código vai pelo caminho do arquivo, nunca pelo valor).
  local lote
  printf '%s\n' --url "$URL_DO_SERVICO" --codigo-arquivo "$ARQUIVO_DO_CODIGO" --adversos "$ADVERSOS" \
    --raiz "$RAIZ_MONTADA" --quadros "$QUADROS" --registro "$SAIDA/registro.json" \
    --verificacao "$VERIFICACAO" --maquina-tipo "$TIPO" --zona "$ZONA" --conteiner "$NOME_DO_SERVICO"
  for lote in "${LOTES_DA_TAREFA[@]}"; do
    printf '%s\n' --lote "$lote=$LOTES/$lote:$REGISTROS_DOS_LOTES/$lote.json"
  done
}

rodar_medidor() {
  local -a argumentos=()
  echo "== medidor ($(agora)), prazo de $PRAZO_DO_MEDIDOR_S s"
  mapfile -t argumentos < <(argumentos_do_medidor)
  (cd "$REPO" && PYTHONPATH="$PY310" timeout -k 30 "$PRAZO_DO_MEDIDOR_S" python3 -B -m ia.caixa.testes.medir_ponta_a_ponta \
    "${argumentos[@]}") > "$SAIDA/medidor.txt" 2>&1
  CODIGO_DO_MEDIDOR=$?
  mostrar_conferido "$SAIDA/medidor.txt"
  RESULTADO_DO_MEDIDOR="$(grep '^RESULTADO PONTA A PONTA: falhas=[0-9]*$' -- "$SAIDA/medidor.txt" | tail -n 1)"
  echo "o medidor saiu com $CODIGO_DO_MEDIDOR ($(agora))"
  if [ "$CODIGO_DO_MEDIDOR" != 0 ] || [ "$RESULTADO_DO_MEDIDOR" != "RESULTADO PONTA A PONTA: falhas=0" ]; then
    falhar "medidor: código $CODIGO_DO_MEDIDOR, ${RESULTADO_DO_MEDIDOR:-sem a linha RESULTADO}"
  fi
  [ -f "$SAIDA/registro.json" ] || falhar "o medidor não gravou o registro.json"
}

parar_servico() {
  local rodando
  echo "== parada do serviço ($(agora))"
  docker stop -t "$PRAZO_DA_PARADA_S" "$NOME_DO_SERVICO" >/dev/null 2>&1 || parar "docker stop $NOME_DO_SERVICO falhou"
  rodando="$(docker inspect --format '{{.State.Running}}' "$NOME_DO_SERVICO" 2>/dev/null)" || rodando="?"
  [ "$rodando" = false ] || parar "o contêiner $NOME_DO_SERVICO não parou (rodando=$rodando)"
  echo "contêiner $NOME_DO_SERVICO parado: nada mais roda nele"
}

comando_dos_quadros() {
  # A linha de comando do dash no contêiner dos quadros: remonta o cgroup com escrita (como
  # o entrada.sh, degrau A3) e roda o gerador, com cgroup por máquina virtual.
  local comando lote
  comando="/bin/mount -o remount,rw cgroup2 /sys/fs/cgroup && exec /usr/bin/python3 -B -s -m ia.caixa.testes.gerar_quadros"
  comando+=" --versao /versoes/$VERSAO --trabalho /run/caixa --dpi $DPI_DO_TESTE"
  for lote in "${LOTES_A_150[@]}"; do
    comando+=" --lote $lote=/lotes/$lote:/lotes/registros/$lote.json"
  done
  comando+=" --destino /quadros"
  printf '%s\n' "$comando"
}

avaliar_quadros() {
  # avaliar_quadros SAIDA CODIGO: 0 só com o código 0, "RESULTADO QUADROS: dpi=150 falhas=0" e
  # uma linha "QUADROS <lote> dpi=150 documentos=24 paginas=<p>" por lote de LOTES_A_150.
  local saida="$1" codigo="$2" lote
  [ "$codigo" = 0 ] || return 1
  grep -qxF -e "RESULTADO QUADROS: dpi=$DPI_DO_TESTE falhas=0" -- "$saida" || return 1
  for lote in "${LOTES_A_150[@]}"; do
    grep -qE "^QUADROS $lote dpi=$DPI_DO_TESTE documentos=$DOCUMENTOS_POR_LOTE paginas=[0-9]+$" -- "$saida" || return 1
  done
  return 0
}

gerar_quadros_a_150() {
  # Contêiner próprio da mesma imagem, com as opções de segurança do rodar_servico.sh, sem
  # rede (--network none), sem porta publicada e sem código de acesso; nome próprio, que sai
  # em qualquer saída do roteiro.
  local codigo comando
  local -a opcoes=(
    --rm --name "$NOME_DOS_QUADROS" --read-only
    --network none
    --cgroupns private --memory 7g --pids-limit 512
    --tmpfs /run/caixa:rw,exec,dev,nosuid,size=5g,mode=0700
    --cap-drop ALL --cap-add SYS_ADMIN --cap-add MKNOD --cap-add CHOWN --cap-add SETUID
    --cap-add SETGID --cap-add SYS_CHROOT --cap-add DAC_OVERRIDE --cap-add FOWNER --cap-add KILL
    --device /dev/kvm
    --security-opt no-new-privileges --security-opt "apparmor=$PERFIL"
    --security-opt "seccomp=$DIR/seccomp-caixa.json"
    -v "$DIR:/versoes/$VERSAO:ro"
    -v "$REPO/ia:/repo/ia:ro" -w /repo -v "$LOTES:/lotes:ro" -v "$QUADROS:/quadros"
    --entrypoint /bin/dash
  )
  comando="$(comando_dos_quadros)"
  echo "== quadros a $DPI_DO_TESTE ($(agora)), prazo de $PRAZO_DOS_QUADROS_S s"
  echo "comando: $comando"
  CRIOU_OS_QUADROS=1
  timeout -k 30 "$PRAZO_DOS_QUADROS_S" docker run "${opcoes[@]}" "$IMAGEM" -c "$comando" > "$SAIDA/quadros-150.txt" 2>&1
  codigo=$?
  # Com o prazo estourado, o contêiner pode ter ficado: sai à força (o trap faz o mesmo).
  docker rm -f "$NOME_DOS_QUADROS" >/dev/null 2>&1
  CRIOU_OS_QUADROS=0
  mostrar_conferido "$SAIDA/quadros-150.txt"
  echo "o gerador de quadros saiu com $codigo ($(agora))"
  if avaliar_quadros "$SAIDA/quadros-150.txt" "$codigo"; then
    SITUACAO_DOS_QUADROS=ok
  else
    SITUACAO_DOS_QUADROS=falhou
    falhar "quadros a $DPI_DO_TESTE: código $codigo, $(ultima_linha_de "$SAIDA/quadros-150.txt")"
  fi
}

rodar_sonda() {
  local codigo
  echo "== teste de saída no fim ($(agora))"
  bash "$REPO/ia/caixa/montagem/publicar.sh" --so-sonda "$EM_USO" > "$SAIDA/sonda.txt" 2>&1
  codigo=$?
  mostrar_conferido "$SAIDA/sonda.txt"
  if [ "$codigo" = 0 ] && grep -qxF -e "SONDA RESULTADO: aprovada" -- "$SAIDA/sonda.txt" \
      && grep -qxF -e "TESTE DE SAÍDA APROVADO $VERSAO" -- "$SAIDA/sonda.txt"; then
    SITUACAO_DA_SONDA=aprovada
  else
    SITUACAO_DA_SONDA=reprovada
    falhar "teste de saída no fim: código $codigo, $(ultima_linha_de "$SAIDA/sonda.txt")"
  fi
}

guardar_registro_do_servico() {
  local saida arquivo
  local -a conferidos=()
  echo "== registro do serviço ($(agora))"
  docker logs "$NOME_DO_SERVICO" > "$SAIDA/servico.log" 2>&1 || parar "docker logs $NOME_DO_SERVICO falhou"
  echo "servico.log: $(wc -l < "$SAIDA/servico.log") linhas"
  # O registro, o log e as saídas: nenhum pode ter o código de acesso nem a marca dos PDFs.
  for arquivo in "$SAIDA/servico.log" "$SAIDA/registro.json" "$ADVERSOS/esperado.json" "$SAIDA/medidor.txt" \
      "$SAIDA/quadros-150.txt" "$SAIDA/sonda.txt" "$SAIDA/rodar_servico.txt"; do
    [ -f "$arquivo" ] && conferidos+=("$arquivo")
  done
  saida="$(conferir_vazamento "${conferidos[@]}")" || parar "nada foi enviado: ${saida:-sem resposta da conferência}"
  echo "nenhuma saída tem o código de acesso nem a marca $MARCA (${#conferidos[@]} arquivos conferidos)"
}

enviar_saidas() {
  local arquivo
  local -a enviados=()
  echo "== saídas ($(agora))"
  for arquivo in "$SAIDA/registro.json" "$SAIDA/servico.log" "$ADVERSOS/esperado.json"; do
    if [ -f "$arquivo" ]; then
      enviados+=("$arquivo")
    else
      falhar "falta $(basename -- "$arquivo") para enviar"
    fi
  done
  [ "${#enviados[@]}" -gt 0 ] || return 0
  if gcloud storage cp "${enviados[@]}" "$DEPOSITO/saidas/caixa/$TAREFA/" >/dev/null 2>&1; then
    echo "ENVIADAS saidas/caixa/$TAREFA/: $(for arquivo in "${enviados[@]}"; do basename -- "$arquivo"; done | tr '\n' ' ')"
  else
    falhar "não enviou as saídas para saidas/caixa/$TAREFA/"
  fi
}

pastas_de_quadros() {
  # Uma linha "LOTE DPI ORIGEM" por pasta de quadros que vai ao depósito.
  local lote
  for lote in "${LOTES_DA_TAREFA[@]}"; do
    printf '%s %s %s\n' "$lote" "$DPI_DO_SERVICO" servico
  done
  for lote in "${LOTES_A_150[@]}"; do
    printf '%s %s %s\n' "$lote" "$DPI_DO_TESTE" abridor_de_teste
  done
}

estado_no_deposito() {
  # estado_no_deposito LOTE DPI: ESTADO_NO_DEPOSITO=existe (a listagem trouxe algum objeto) ou
  # livre (a listagem saiu vazia, ou o gcloud disse "matched no objects"). Qualquer outro erro
  # do gcloud (rede, credencial, cota) não é "livre": para, com a última linha do erro. O
  # gcloud lê de /dev/null: chamado num laço "while read", ele não come as linhas do laço.
  local saida codigo
  ESTADO_NO_DEPOSITO=""
  saida="$(gcloud storage ls "$DEPOSITO/quadros/$1/$2/" 2>&1 </dev/null)"
  codigo=$?
  if [ "$codigo" = 0 ]; then
    if [ -n "$(printf '%s\n' "$saida" | sed '/^[[:space:]]*$/d')" ]; then
      ESTADO_NO_DEPOSITO=existe
    else
      ESTADO_NO_DEPOSITO=livre
    fi
    return 0
  fi
  if grep -qi 'matched no objects' <<<"$saida"; then
    ESTADO_NO_DEPOSITO=livre
    return 0
  fi
  parar "não deu para saber se quadros/$1/$2/ existe no depósito (a listagem saiu com $codigo): $(printf '%s\n' "$saida" | sed '/^[[:space:]]*$/d' | tail -n 1)"
}

conferir_deposito_livre() {
  # Nenhuma das pastas de quadros pode existir no depósito: nada é enviado por cima (decisão
  # do coordenador). Conferido no começo, para não gastar a máquina à toa, e de novo no envio.
  local lote dpi origem
  while read -r lote dpi origem; do
    estado_no_deposito "$lote" "$dpi"
    if [ "$ESTADO_NO_DEPOSITO" != livre ]; then
      parar "quadros/$lote/$dpi/ já existe no depósito; nada é enviado por cima (decisão do coordenador)"
    fi
  done < <(pastas_de_quadros)
}

enviar_quadros() {
  # Só sem nenhuma falha. Antes de enviar qualquer uma: cada pasta conferida, nenhum PDF em
  # /opt/caixa/quadros e nenhuma das pastas já no depósito. O envio é com --no-clobber (nada
  # por cima, nem numa corrida com outro envio) e para se o gcloud pulou algum arquivo. Todo
  # comando dentro dos laços lê de /dev/null, e no fim as sete pastas têm de ter ido.
  local lote dpi origem saida aqui la enviadas=0
  echo "== quadros para o depósito ($(agora))"
  [ -z "$(find "$QUADROS" -iname '*.pdf' -print -quit)" ] || parar "há PDF em $QUADROS: nada vai ao depósito"
  while read -r lote dpi origem; do
    saida="$(python3 -I -B -S -c "$PASTA_DE_QUADROS" "$QUADROS/$lote/$dpi" "$lote" "$dpi" "$origem" \
      "$VERSAO" "$DOCUMENTOS_POR_LOTE" 2>&1 </dev/null)" || parar "quadros $lote/$dpi não conferem: $(printf '%s\n' "$saida" | tail -n 1)"
    printf '%s\n' "$saida"
  done < <(pastas_de_quadros)
  conferir_deposito_livre
  while read -r lote dpi origem; do
    saida="$(gcloud storage cp --no-clobber "$QUADROS/$lote/$dpi/"* "$DEPOSITO/quadros/$lote/$dpi/" 2>&1 </dev/null)" \
      || parar "não enviou quadros/$lote/$dpi/: $(printf '%s\n' "$saida" | sed '/^[[:space:]]*$/d' | tail -n 1)"
    if grep -qi 'skipping' <<<"$saida"; then
      parar "quadros/$lote/$dpi/: o depósito já tinha arquivo, e o --no-clobber não o trocou: $(grep -i -m 1 'skipping' <<<"$saida")"
    fi
    aqui="$(cd "$QUADROS/$lote/$dpi" && find . -maxdepth 1 -type f -printf '%f\n' | LC_ALL=C sort)"
    la="$(gcloud storage ls "$DEPOSITO/quadros/$lote/$dpi/" 2>/dev/null </dev/null | sed 's#.*/##; /^$/d' | LC_ALL=C sort)"
    [ -n "$aqui" ] && [ "$aqui" = "$la" ] || parar "quadros/$lote/$dpi/ no depósito não tem os mesmos arquivos daqui"
    echo "ENVIADOS quadros/$lote/$dpi/ ($(printf '%s\n' "$aqui" | wc -l) arquivos, $origem)"
    enviadas=$((enviadas + 1))
  done < <(pastas_de_quadros)
  [ "$enviadas" = "$(pastas_de_quadros | wc -l)" ] \
    || parar "só $enviadas das $(pastas_de_quadros | wc -l) pastas de quadros foram enviadas"
  echo "QUADROS ENVIADOS: $enviadas de $(pastas_de_quadros | wc -l) pastas"
  ENVIADOS=sim
}

principal() {
  # Em qualquer saída, os contêineres saem, a raiz desmonta e o código é apagado; um sinal
  # vira parada.
  trap limpar EXIT
  trap 'parar "recebeu o sinal HUP"' HUP
  trap 'parar "recebeu o sinal INT"' INT
  trap 'parar "recebeu o sinal TERM"' TERM
  echo "== início $(agora) ($TAREFA)"
  conferir_maquina
  conferir_deposito_livre
  preparar_pastas
  trazer_codigo
  trazer_rodas
  garantir_versao_em_uso
  gerar_codigo
  carregar_perfil_da_versao
  subir_servico
  esperar_saude
  conferir_codigo_da_imagem
  trazer_lotes
  montar_a_raiz
  gerar_os_adversos
  rodar_medidor
  parar_servico
  gerar_quadros_a_150
  rodar_sonda
  guardar_registro_do_servico
  enviar_saidas
  if [ "${#FALHAS[@]}" -eq 0 ]; then
    enviar_quadros
  else
    echo "quadros não enviados: houve falha"
  fi
  limpar
  [ ! -e "$ARQUIVO_DO_CODIGO" ] || parar "o arquivo do código não foi apagado"
  echo "contêineres tirados, raiz desmontada e código de acesso apagado"
  echo "== fim $(agora)"
  if [ "${#FALHAS[@]}" -gt 0 ]; then
    local IFS=';'
    echo "RESULTADO PONTA A PONTA (roteiro): versao=$VERSAO ${RESULTADO_DO_MEDIDOR:-medidor sem resultado} quadros150=$SITUACAO_DOS_QUADROS sonda=$SITUACAO_DA_SONDA enviados=$ENVIADOS reprovado"
    parar "reprovado: ${FALHAS[*]}"
  fi
  echo "RESULTADO PONTA A PONTA (roteiro): versao=$VERSAO $RESULTADO_DO_MEDIDOR quadros150=$SITUACAO_DOS_QUADROS sonda=$SITUACAO_DA_SONDA enviados=$ENVIADOS aprovado"
}

# Rodado como programa (e não carregado com source, como nos testes), mede e grava.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  principal "$@"
fi
