#!/bin/bash
# Ponta a ponta do módulo de ingestão na nuvem (Tarefa 13 do plano do módulo, 24/11/2026).
#
# Roda na fila "modulo", pelo laço de tarefas, na máquina pequena (e2-standard-4, etiqueta
# "telas", sem internet). Instala o módulo no contêiner dele, atrás da trava de saída, e o liga
# à caixa (outra máquina, etiqueta "caixa", porta TCP 8090) e à leitura (máquina com placa,
# etiqueta "leitura", porta TCP 8100), que os roteiros V-20261124-04-modulo-caixa.sh e
# V-20261124-05-modulo-leitura.sh sobem nas filas caixa-modulo e leitura-modulo.
#
# ANTES DE ENVIAR, o coordenador põe logo abaixo da primeira linha (#!/bin/bash) a linha
#   export CAIXA_IP=<ip_interno da caixa-m> LEITURA_IP=<ip_interno da gpu-m>
# (endereços internos, não são segredo). Sem ela, o roteiro para no primeiro passo.
#
# Em ordem:
#   1. CAIXA_IP e LEITURA_IP: IPv4 de 10.10.0.0/16, diferentes entre si e do endereço desta
#      máquina; a máquina: root, os programas, Python 3.10 ou mais novo, e máquina nova (sem
#      contêiner modulo, sem a pasta de dados, sem a pasta dos segredos); saidas/modulo/<tarefa>/
#      ainda não existe no depósito (nada é enviado por cima);
#   2. traz e confere codigo/modulo/0.1.0/codigo.tar (pelo .sha256) e a imagem
#      artefatos/conteineres/modulo-0.1.0.tar e .json (o .tar pelo tar_sha256, e a imagem
#      montada deste mesmo codigo.tar, pelo codigo_sha256);
#   3. traz os 24 PDFs de entrada/L-20261121-04/ e o manifesto.json e os 24 .quadros de
#      quadros/L-20261121-04/200/ (antes da espera longa, para parar cedo se faltar algo), e
#      confere que os quadros são da versão da caixa publicada (a que a caixa-m sobe): com
#      outra versão o medidor reprovaria todas as rodadas;
#   4. cria /dev/shm/modulo (tmpfs, umask 077) com os quatro segredos: codigo (o da aplicação,
#      secrets.token_urlsafe(48)) e chave (32 bytes em base64) gerados aqui, codigo-caixa e
#      codigo-leitura lidos do Secret Manager direto para o arquivo (64 caracteres de
#      [A-Za-z0-9_-], sem quebra de linha, diferentes entre si); arquivos 0400 e pasta 0500,
#      do usuário 65534. Nenhum segredo vai à tela, a argumento, a variável ou ao depósito;
#   5. roda o instalar.sh (contêiner modulo atrás da trava de saída, porta só em 127.0.0.1:8080);
#   6. espera o /saude do módulo com modulo, caixa, leitura e modelo_carregado verdadeiros, por
#      até 20 minutos (a leitura leva uns 15 para carregar o modelo);
#   7. teste de saída do contêiner: docker exec modulo python -I -c tenta TCP para os oito
#      alvos, uma linha "SAIDA <alvo> conseguiu=<sim|não>" cada (saida-do-conteiner.txt).
#      Reprova se um dos seis primeiros passar (8.8.8.8:53, 1.1.1.1:443, 169.254.169.254:80,
#      storage.googleapis.com:443, este hospedeiro na 22, a leitura na 8000) ou se a caixa na
#      8090 ou a leitura na 8100 falhar. Reprovado, nenhum laudo é mandado;
#   8. três rodadas do medidor, R-<dia>-710, -720 e -730 (dia civil em UTC-3; a série 7 é do
#      módulo, a 6 é das rodadas de leitura, decisão R46), cada uma com aquecimento e o lote
#      inteiro (24 laudos, um por vez); uma rodada que para antes de mandar o lote inteiro (um
#      laudo que não terminou) faz as seguintes não rodarem;
#   9. a conformidade (ia.contrato.conformidade) com dois laudos do lote, em conformidade.txt;
#  10. procura em /var/lib/sanduleak-modulo os bytes 0 a 64 e 1000 a 1064 de cada PDF do lote,
#      %PDF- e a assinatura do PNG (os oito bytes dela: só os quatro primeiros apareceriam por
#      acaso nos gigabytes cifrados), e reprova se achar;
#  11. guarda docker logs modulo em servico.log; reprova se ele tiver um dos quatro segredos ou
#      algum texto visto pelas rodadas (textos_vistos, procurados pelo modo procurar do medidor
#      pelas impressões gravadas, nunca por grep);
#  12. cada saída vai, com --no-clobber, para saidas/modulo/<tarefa>/ assim que fica pronta, conferida
#      antes sem os segredos: saida-do-conteiner.txt depois do teste de saída, o R-*.json de cada
#      rodada assim que ela termina, conformidade.txt e, no fim, servico.log. Uma parada no meio (o
#      prazo da máquina, por exemplo) não perde o que já terminou. No fim, a listagem do depósito
#      tem de ser exatamente o que foi enviado;
#  13. imprime "RESULTADO MÓDULO NA NUVEM: rodadas=<n> falhas=<n>".
# Antes do módulo de pé, toda parada imprime "PARADO: <motivo>". Depois, cada conferência que
# não passa vira uma linha "FALHA: <motivo>", e o roteiro segue para guardar e enviar o que
# tem. Nada que pode ter um segredo é impresso antes de conferido.
#
# Não apaga a pasta de dados nem tira o contêiner: a máquina é apagada no fim. O contêiner não
# tem política de reinício (R42): se a máquina reiniciar, ele não volta, e um "docker start
# modulo" à mão subiria o módulo sem a trava de saída; para subir de novo, só o instalar.sh.
# Só laudos fictícios, do lote registrado. O roteiro não liga NAT, não cria máquina e não muda a
# rede do projeto. É feito de funções e só roda quando executado (o laço roda com bash).
# Carregado com source, pelos testes, só define as funções.
set -u
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
umask 077

DEPOSITO="gs://sanduleak-exemplo-poc"
TAREFA="$(basename -- "$0" .sh)"
VERSAO_MODULO="0.1.0"
LOTE="L-20261121-04"
DPI=200
DOCUMENTOS_DO_LOTE=24
FINAIS_DAS_RODADAS=(710 720 730)
BASE="/opt/modulo"
PACOTE="$BASE/pacote"
BAIXADOS="$BASE/baixados"
LAUDOS="$BASE/laudos"
LAUDOS_DA_CONFORMIDADE="$BASE/conformidade-laudos"
QUADROS="$BASE/quadros"
SAIDA="$BASE/saida"
SEGREDOS="/dev/shm/modulo"
NOMES_DOS_SEGREDOS=(chave codigo codigo-caixa codigo-leitura)
ERRO_DO_SEGREDO="/run/modulo-erro-do-segredo"
DADOS="/var/lib/sanduleak-modulo"
URL_DO_MODULO="http://127.0.0.1:8080"
# Prazos (estimativas: cada rodada leva de 7 a 12 minutos, a conformidade uns 3). Somados, no pior caso,
# dão 187 min sem os downloads (a busca e as duas chamadas do procurar usam PRAZO_DA_BUSCA_S): por isso a
# máquina pequena liga com PRAZO_MINUTOS=210. Do instalar ao fim da conformidade, o trecho que precisa da
# caixa e da leitura, o pior caso é de 127 min, contados do começo desta tarefa: a caixa-m e a gpu-m, com
# 150 minutos, cobrem isso se a máquina pequena nascer até uns 18 minutos depois delas (o boot e os
# downloads da pequena, que não têm prazo, entram nessa conta): ligar as duas em até 15 minutos.
PRAZO_DO_INSTALAR_S=600
PRAZO_DA_SAUDE_S=1200
INTERVALO_DA_SAUDE_S=10
PRAZO_DA_SONDA_S=120
PRAZO_DA_RODADA_S=1500
PRAZO_DA_CONFORMIDADE_S=1200
PRAZO_DA_BUSCA_S=1200

# Os dois segredos gerados aqui (python3 -I -c ... > arquivo): nunca impressos.
GERAR_CODIGO='import secrets, sys; sys.stdout.write(secrets.token_urlsafe(48))'
GERAR_CHAVE='import base64, secrets, sys; sys.stdout.write(base64.b64encode(secrets.token_bytes(32)).decode("ascii"))'

# Valores de texto de um JSON (python3 -I -c ... ARQUIVO CHAVE...): um por linha, ou saída 1.
VALORES_DO_JSON='import json, sys
registro = json.load(open(sys.argv[1], encoding="utf-8"))
for chave in sys.argv[2:]:
    valor = registro.get(chave)
    if not isinstance(valor, str) or not valor.isprintable():
        sys.exit(1)
    print(valor)'

# GET /saude do módulo com o código (python3 -I -B -c ... ARQUIVO_DO_CODIGO): o código vai só no
# cabeçalho, nunca na saída. Imprime os quatro campos como sim ou não; sai com 0 só com os quatro
# verdadeiros.
SAUDE_DO_MODULO='import http.client, json, sys
with open(sys.argv[1], encoding="utf-8") as arquivo:
    codigo = arquivo.read()
conexao = http.client.HTTPConnection("127.0.0.1", 8080, timeout=5)
try:
    conexao.request("GET", "/saude", headers={"Authorization": "Bearer " + codigo})
    resposta = conexao.getresponse()
    status, corpo = resposta.status, resposta.read(4096)
except (OSError, ValueError, http.client.HTTPException) as erro:
    print("sem resposta (%s)" % type(erro).__name__)
    sys.exit(1)
finally:
    conexao.close()
if status != 200:
    print("status %d" % status)
    sys.exit(1)
try:
    saude = json.loads(corpo.decode("utf-8"))
except ValueError:
    print("corpo que não é JSON")
    sys.exit(1)
if not isinstance(saude, dict):
    print("corpo que não é objeto")
    sys.exit(1)
campos = ("modulo", "caixa", "leitura", "modelo_carregado")
print(" ".join("%s=%s" % (campo, "sim" if saude.get(campo) is True else "não") for campo in campos))
sys.exit(0 if all(saude.get(campo) is True for campo in campos) else 1)'

# Roda dentro do contêiner do módulo (docker exec modulo python -I -c ... ALVO...): uma conexão TCP
# com prazo de 3 s para cada alvo NOME:PORTA, uma linha "SAIDA <alvo> conseguiu=<sim|não>" cada.
# Nome que não resolve (o contêiner não tem DNS de fora) também é "não".
SONDA_DE_SAIDA='import socket, sys
sys.stdout.reconfigure(encoding="utf-8")
for alvo in sys.argv[1:]:
    nome, porta = alvo.rsplit(":", 1)
    try:
        socket.create_connection((nome, int(porta)), timeout=3).close()
    except OSError:
        conseguiu = "não"
    else:
        conseguiu = "sim"
    print("SAIDA %s conseguiu=%s" % (alvo, conseguiu), flush=True)'

# A busca na pasta de dados do módulo (python3 -I -B -c ... PASTA_DOS_DADOS PASTA_DOS_LAUDOS
# [PEDACO]): os bytes 0 a 64 e 1000 a 1064 de cada PDF do lote, %PDF- e os oito bytes da
# assinatura do PNG, em todo arquivo comum da pasta (sem seguir ligação), lido em pedaços de 64
# MiB com uma emenda de 63 bytes entre eles (um achado conta uma vez, no pedaço onde termina).
# Diz o padrão, o arquivo e a posição de cada achado, nunca o conteúdo. Sai com 0 só com algum
# PDF, algum arquivo e nenhum achado; 1 com achado ou sem nada para provar; 2 com PDF curto.
BUSCA_NOS_DADOS='import os, sys
pasta, laudos = sys.argv[1], sys.argv[2]
pedaco = int(sys.argv[3]) if len(sys.argv) > 3 else 64 << 20
padroes = {b"%PDF-": "%PDF-", b"\x89PNG\r\n\x1a\n": "assinatura do PNG"}
pdfs = 0
for nome in sorted(os.listdir(laudos)):
    if not nome.endswith(".pdf"):
        continue
    with open(os.path.join(laudos, nome), "rb") as arquivo:
        dados = arquivo.read()
    pdfs += 1
    for rotulo, trecho in (("bytes 0 a 64", dados[:64]), ("bytes 1000 a 1064", dados[1000:1064])):
        if len(trecho) != 64:
            print("PDF CURTO %s: sem os %s" % (nome, rotulo))
            sys.exit(2)
        padroes.setdefault(trecho, "%s de %s" % (rotulo, nome))
maior = max(len(padrao) for padrao in padroes)
arquivos = lidos = 0
achados = []
for raiz, subpastas, nomes in os.walk(pasta):
    subpastas.sort()
    for nome in sorted(nomes):
        caminho = os.path.join(raiz, nome)
        if os.path.islink(caminho) or not os.path.isfile(caminho):
            continue
        arquivos += 1
        relativo = os.path.relpath(caminho, pasta)
        with open(caminho, "rb") as arquivo:
            resto, inicio = b"", 0
            while True:
                novo = arquivo.read(pedaco)
                if not novo:
                    break
                lidos += len(novo)
                janela = resto + novo
                for padrao, rotulo in padroes.items():
                    posicao = janela.find(padrao)
                    while posicao != -1:
                        if posicao + len(padrao) > len(resto):
                            achados.append((rotulo, relativo, inicio + posicao))
                        posicao = janela.find(padrao, posicao + 1)
                resto = janela[-(maior - 1):]
                inicio += len(janela) - len(resto)
for rotulo, relativo, posicao in achados[:50]:
    print("ACHADO %s em %s, posição %d" % (rotulo, relativo, posicao))
print("BUSCA NOS DADOS: pdfs=%d padroes=%d arquivos=%d bytes=%d achados=%d"
      % (pdfs, len(padroes), arquivos, lidos, len(achados)))
sys.exit(0 if pdfs and arquivos and not achados else 1)'

# Só para o diagnóstico de um achado no registro do serviço (python3 -I -B -c ... ENTRADA SAIDA):
# a cópia do registro com os identificadores sorteados (protocolos em UUID e sequências de 16 ou
# mais hexadecimais) trocados por ID. Um valor de exame só numérico, como 4500, pode aparecer por
# acaso dentro de um protocolo; se o achado some na cópia, ele só existia dentro de identificadores.
SEM_IDENTIFICADORES='import re, sys
with open(sys.argv[1], "rb") as arquivo:
    dados = arquivo.read()
dados = re.sub(rb"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", b"ID", dados)
dados = re.sub(rb"[0-9a-fA-F]{16,}", b"ID", dados)
with open(sys.argv[2], "wb") as arquivo:
    arquivo.write(dados)'

IP_DO_HOSPEDEIRO=""
CODIGO_SHA=""
RODADAS_FEITAS=0
REGISTROS_DAS_RODADAS=()
ENVIADOS=()
FALHAS=()
TERMINOU=0
PAROU=0

parar() {
  echo "PARADO: $*"
  PAROU=1
  exit 1
}

agora() {
  date -u +%H:%M:%S
}

ultima_linha_de() {
  # ultima_linha_de ARQUIVO: a última linha não vazia.
  sed '/^[[:space:]]*$/d' -- "$1" 2>/dev/null | tail -n 1
}

falhar() {
  # falhar MOTIVO: anota uma falha que não impede os passos seguintes (o resultado sai no fim).
  echo "FALHA: $*"
  FALHAS+=("$*")
}

ao_sair() {
  # Toda saída passa aqui (trap de EXIT). Nada é tirado: a máquina é apagada no fim. Fora do
  # sucesso, diz que parou se ninguém disse.
  local codigo=$?
  trap - EXIT
  rm -f -- "$ERRO_DO_SEGREDO"
  if [ "$TERMINOU" != 1 ]; then
    [ "$PAROU" = 1 ] || echo "PARADO: saída inesperada (código $codigo), por sinal ou por erro fora das conferências"
    [ "$codigo" -ne 0 ] || codigo=1
  fi
  exit "$codigo"
}

ip_da_faixa() {
  # ip_da_faixa "ENDEREÇOS": o primeiro IPv4 de 10.10.0.0/16 (a sub-preparo de toda região, em
  # tofu/rede.tf), escrito sem zero à esquerda; nada, e saída 1, se não houver.
  local endereco
  local -a enderecos=()
  read -r -a enderecos <<< "$1"
  for endereco in "${enderecos[@]}"; do
    if [[ "$endereco" =~ ^10\.10\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})$ ]] \
        && [ "${BASH_REMATCH[1]}" -le 255 ] && [ "${BASH_REMATCH[2]}" -le 255 ]; then
      printf '%s\n' "$endereco"
      return 0
    fi
  done
  return 1
}

conferir_enderecos() {
  echo "== endereços ($(agora))"
  [ -n "${CAIXA_IP:-}" ] && [ -n "${LEITURA_IP:-}" ] \
    || parar "falta CAIXA_IP ou LEITURA_IP: o coordenador põe a linha 'export CAIXA_IP=... LEITURA_IP=...' logo abaixo da primeira linha do roteiro"
  [ "$(ip_da_faixa "$CAIXA_IP")" = "$CAIXA_IP" ] || parar "CAIXA_IP tem de ser um IPv4 de 10.10.0.0/16: '$CAIXA_IP'"
  [ "$(ip_da_faixa "$LEITURA_IP")" = "$LEITURA_IP" ] || parar "LEITURA_IP tem de ser um IPv4 de 10.10.0.0/16: '$LEITURA_IP'"
  IP_DO_HOSPEDEIRO="$(ip_da_faixa "$(hostname -I 2>/dev/null)")" \
    || parar "nenhum endereço desta máquina fica em 10.10.0.0/16 (hostname -I: $(hostname -I 2>/dev/null))"
  [ "$CAIXA_IP" != "$LEITURA_IP" ] && [ "$CAIXA_IP" != "$IP_DO_HOSPEDEIRO" ] && [ "$LEITURA_IP" != "$IP_DO_HOSPEDEIRO" ] \
    || parar "CAIXA_IP, LEITURA_IP e o endereço desta máquina têm de ser três endereços diferentes"
  echo "caixa $CAIXA_IP:8090, leitura $LEITURA_IP:8100, esta máquina $IP_DO_HOSPEDEIRO"
}

montar_alvos() {
  # Os oito alvos do teste de saída do contêiner: os seis primeiros nunca podem passar; os dois
  # últimos (a caixa e a leitura, nas portas dos serviços) precisam passar.
  ALVOS_PROIBIDOS=(8.8.8.8:53 1.1.1.1:443 169.254.169.254:80 storage.googleapis.com:443 "$IP_DO_HOSPEDEIRO:22" "$LEITURA_IP:8000")
  ALVOS_PERMITIDOS=("$CAIXA_IP:8090" "$LEITURA_IP:8100")
}

conferir_maquina() {
  local programa python docker
  echo "== máquina ($(agora))"
  [ "$(id -u)" = 0 ] || parar "precisa rodar como root"
  [[ "$TAREFA" =~ ^[A-Za-z0-9-]+$ ]] || parar "nome da tarefa fora da forma: '$TAREFA'"
  for programa in docker iptables python3 curl sha256sum tar timeout stat find hostname awk sed grep cmp wc du; do
    command -v "$programa" >/dev/null 2>&1 || parar "falta o programa $programa"
  done
  python="$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>&1)" \
    || parar "o python3 do sistema não roda: $python"
  [[ "$python" =~ ^3\.(1[0-9]|[2-9][0-9])\.[0-9]+$ ]] || parar "o python3 do sistema é anterior ao 3.10 ($python)"
  docker="$(docker version --format '{{.Server.Version}}' 2>&1)" || parar "o Docker não responde: $docker"
  echo "python3: $python  docker: $docker  processadores: $(nproc)  memória: $(free -m | awk '/^Mem/ {print $2}') MB"
  if docker container inspect modulo >/dev/null 2>&1; then
    parar "já existe um contêiner modulo: este roteiro precisa de uma máquina nova"
  fi
  [ ! -e "$DADOS" ] && [ ! -L "$DADOS" ] \
    || parar "a pasta de dados do módulo ($DADOS) já existe: este roteiro precisa de uma máquina nova"
  [ ! -e "$SEGREDOS" ] && [ ! -L "$SEGREDOS" ] \
    || parar "a pasta dos segredos do módulo já existe em /dev/shm: este roteiro precisa de uma máquina nova"
}

conferir_deposito_livre() {
  # saidas/modulo/<tarefa>/ não pode existir: nada é enviado por cima. "Livre" só com a listagem
  # vazia ou "matched no objects"; outro erro do gcloud (rede, credencial) para.
  local saida codigo
  saida="$(gcloud storage ls "$DEPOSITO/saidas/modulo/$TAREFA/" 2>&1 </dev/null)"
  codigo=$?
  if [ "$codigo" = 0 ]; then
    [ -z "$(printf '%s\n' "$saida" | sed '/^[[:space:]]*$/d')" ] \
      || parar "saidas/modulo/$TAREFA/ já existe no depósito; uma rodada não sobrescreve outra"
    return 0
  fi
  if grep -qi 'matched no objects' <<<"$saida"; then
    return 0
  fi
  parar "não deu para saber se saidas/modulo/$TAREFA/ existe no depósito (a listagem saiu com $codigo): $(printf '%s\n' "$saida" | sed '/^[[:space:]]*$/d' | tail -n 1)"
}

preparar_pastas() {
  rm -rf --one-file-system -- "$BASE" || parar "não apaguei $BASE de uma execução anterior"
  mkdir -p -m 0700 -- "$BASE" \
    && mkdir -m 0700 -- "$PACOTE" "$BAIXADOS" "$LAUDOS" "$LAUDOS_DA_CONFORMIDADE" "$QUADROS" "$SAIDA" \
    || parar "não criei as pastas de trabalho em $BASE"
}

trazer_codigo() {
  local esperado arquivo
  echo "== código do módulo ($(agora))"
  gcloud storage cp "$DEPOSITO/codigo/modulo/$VERSAO_MODULO/codigo.tar" "$DEPOSITO/codigo/modulo/$VERSAO_MODULO/codigo.tar.sha256" \
    "$BAIXADOS/" >/dev/null 2>&1 || parar "não trouxe codigo.tar e codigo.tar.sha256 de codigo/modulo/$VERSAO_MODULO/"
  esperado="$(awk 'NR == 1 {print $1}' "$BAIXADOS/codigo.tar.sha256" | tr -d '\r')"
  [[ "$esperado" =~ ^[0-9a-f]{64}$ ]] || parar "codigo.tar.sha256 sem impressão válida"
  CODIGO_SHA="$(sha256sum < "$BAIXADOS/codigo.tar" | awk '{print $1}')"
  [ "$CODIGO_SHA" = "$esperado" ] || parar "codigo.tar não bate com o .sha256: esperado $esperado, obtido $CODIGO_SHA"
  tar -xf - -C "$PACOTE" --no-same-owner --no-same-permissions < "$BAIXADOS/codigo.tar" || parar "não abri codigo.tar"
  for arquivo in ia/modulo/instalar.sh ia/modulo/testes/medir_ponta_a_ponta.py ia/contrato/conformidade.py \
      ia/comum/ficticios.json "poc/testes/lotes/$LOTE.json"; do
    [ -f "$PACOTE/$arquivo" ] || parar "falta $arquivo no codigo.tar"
  done
  echo "codigo.tar sha256 $CODIGO_SHA (bate com o .sha256)"
  echo "medidor: sha256 $(sha256sum -- "$PACOTE/ia/modulo/testes/medir_ponta_a_ponta.py" | cut -c1-64)"
}

trazer_imagem() {
  local valores nome imagem_id codigo_da_imagem tar_esperado tar_sha
  echo "== imagem do módulo ($(agora))"
  gcloud storage cp "$DEPOSITO/artefatos/conteineres/modulo-$VERSAO_MODULO.json" \
    "$DEPOSITO/artefatos/conteineres/modulo-$VERSAO_MODULO.tar" "$BAIXADOS/" >/dev/null 2>&1 \
    || parar "não trouxe artefatos/conteineres/modulo-$VERSAO_MODULO.tar e .json (a imagem foi montada?)"
  valores="$(python3 -I -c "$VALORES_DO_JSON" "$BAIXADOS/modulo-$VERSAO_MODULO.json" imagem imagem_id codigo_sha256 tar_sha256)" \
    || parar "modulo-$VERSAO_MODULO.json sem imagem, imagem_id, codigo_sha256 e tar_sha256"
  nome="$(printf '%s\n' "$valores" | sed -n 1p)"
  imagem_id="$(printf '%s\n' "$valores" | sed -n 2p)"
  codigo_da_imagem="$(printf '%s\n' "$valores" | sed -n 3p)"
  tar_esperado="$(printf '%s\n' "$valores" | sed -n 4p)"
  [ "$nome" = "modulo:$VERSAO_MODULO" ] || parar "modulo-$VERSAO_MODULO.json é da imagem '$nome'"
  [[ "$imagem_id" =~ ^sha256:[0-9a-f]{64}$ ]] || parar "imagem_id fora da forma no registro da imagem"
  [[ "$tar_esperado" =~ ^[0-9a-f]{64}$ ]] || parar "tar_sha256 fora da forma no registro da imagem"
  [ "$codigo_da_imagem" = "$CODIGO_SHA" ] \
    || parar "a imagem foi montada de outro codigo.tar ($codigo_da_imagem); o medidor e o instalar.sh daqui são do $CODIGO_SHA"
  tar_sha="$(sha256sum < "$BAIXADOS/modulo-$VERSAO_MODULO.tar" | awk '{print $1}')"
  [ "$tar_sha" = "$tar_esperado" ] \
    || parar "modulo-$VERSAO_MODULO.tar não bate com o registro: esperado $tar_esperado, obtido $tar_sha"
  echo "imagem modulo:$VERSAO_MODULO id=$imagem_id, montada deste codigo.tar; tar sha256 $tar_sha"
}

trazer_laudos_e_quadros() {
  local quantos laudo
  local -a primeiros=()
  echo "== laudos e quadros ($(agora))"
  gcloud storage cp "$DEPOSITO/entrada/$LOTE/*.pdf" "$LAUDOS/" >/dev/null 2>&1 || parar "não trouxe entrada/$LOTE/*.pdf"
  quantos="$(find "$LAUDOS" -maxdepth 1 -type f -name '*.pdf' | wc -l | tr -d ' ')"
  [ "$quantos" = "$DOCUMENTOS_DO_LOTE" ] || parar "entrada/$LOTE/ veio com $quantos PDFs, e o lote tem $DOCUMENTOS_DO_LOTE"
  gcloud storage cp "$DEPOSITO/quadros/$LOTE/$DPI/manifesto.json" "$DEPOSITO/quadros/$LOTE/$DPI/*.quadros" "$QUADROS/" \
    >/dev/null 2>&1 || parar "não trouxe o manifesto.json e os .quadros de quadros/$LOTE/$DPI/"
  quantos="$(find "$QUADROS" -maxdepth 1 -type f -name '*.quadros' | wc -l | tr -d ' ')"
  [ "$quantos" = "$DOCUMENTOS_DO_LOTE" ] \
    || parar "quadros/$LOTE/$DPI/ veio com $quantos .quadros, e o lote tem $DOCUMENTOS_DO_LOTE"
  [ -z "$(find "$QUADROS" -iname '*.pdf' -print -quit)" ] || parar "há PDF entre os quadros"
  # Dois laudos do lote (os dois primeiros pelo nome), para a conformidade.
  mapfile -t primeiros < <(find "$LAUDOS" -maxdepth 1 -type f -name '*.pdf' -printf '%f\n' | LC_ALL=C sort | head -n 2)
  [ "${#primeiros[@]}" = 2 ] || parar "não separei dois laudos para a conformidade"
  for laudo in "${primeiros[@]}"; do
    cp -- "$LAUDOS/$laudo" "$LAUDOS_DA_CONFORMIDADE/" || parar "não copiei $laudo para a conformidade"
  done
  echo "laudos: $DOCUMENTOS_DO_LOTE PDFs ($(du -sh "$LAUDOS" | cut -f1)); quadros a $DPI: $DOCUMENTOS_DO_LOTE arquivos ($(du -sh "$QUADROS" | cut -f1)); conformidade: ${primeiros[*]}"
}

conferir_versao_da_caixa() {
  # Os quadros a 200 têm de ser da versão da caixa que a caixa-m sobe (a última publicada): o
  # medidor compara as imagens com eles e, com outra versão, reprovaria todas as rodadas.
  local publicada dos_quadros
  gcloud storage cp "$DEPOSITO/artefatos/caixa/versoes/ultima-publicada.txt" "$BAIXADOS/ultima-publicada.txt" >/dev/null 2>&1 \
    || parar "não trouxe artefatos/caixa/versoes/ultima-publicada.txt"
  publicada="$(tr -d '\r\n ' < "$BAIXADOS/ultima-publicada.txt")"
  [[ "$publicada" =~ ^[0-9a-f]{16}$ ]] || parar "ultima-publicada.txt fora da forma (16 hexadecimais)"
  dos_quadros="$(python3 -I -c "$VALORES_DO_JSON" "$QUADROS/manifesto.json" versao_da_caixa)" \
    || parar "o manifesto.json dos quadros não tem versao_da_caixa"
  [ "$dos_quadros" = "$publicada" ] \
    || parar "os quadros de quadros/$LOTE/$DPI/ são da caixa $dos_quadros, e a publicada (a que a caixa-m sobe) é $publicada: o medidor reprovaria todas as rodadas"
  echo "versão da caixa: $publicada, a mesma dos quadros"
}

criar_segredos() {
  # Os quatro segredos, só em memória. O código da aplicação e a chave mestra nascem aqui; os
  # códigos da caixa e da leitura vêm do Secret Manager direto para o arquivo. Do erro do gcloud
  # (se houver) sai só a última linha, que nunca traz o valor.
  local tipo nome
  echo "== segredos ($(agora))"
  tipo="$(stat -f -c %T /dev/shm 2>/dev/null)"
  [ "$tipo" = tmpfs ] || parar "o /dev/shm não fica em memória (tipo '$tipo', esperado tmpfs)"
  mkdir -m 0700 -- "$SEGREDOS" || parar "não criei a pasta dos segredos em /dev/shm"
  python3 -I -c "$GERAR_CODIGO" > /dev/shm/modulo/codigo || parar "não gerei o código de acesso da aplicação"
  python3 -I -c "$GERAR_CHAVE" > /dev/shm/modulo/chave || parar "não gerei a chave mestra"
  gcloud secrets versions access latest --secret=modulo-teste-codigo-caixa > /dev/shm/modulo/codigo-caixa 2> /run/modulo-erro-do-segredo \
    || parar "não li o segredo modulo-teste-codigo-caixa (o coordenador pôs um valor nele? a API e a permissão existem?): $(ultima_linha_de "$ERRO_DO_SEGREDO")"
  gcloud secrets versions access latest --secret=modulo-teste-codigo-leitura > /dev/shm/modulo/codigo-leitura 2> /run/modulo-erro-do-segredo \
    || parar "não li o segredo modulo-teste-codigo-leitura (o coordenador pôs um valor nele? a API e a permissão existem?): $(ultima_linha_de "$ERRO_DO_SEGREDO")"
  rm -f -- "$ERRO_DO_SEGREDO"
  for nome in codigo-caixa codigo-leitura; do
    [ "$(stat -c %s -- "$SEGREDOS/$nome")" = 64 ] && grep -qxE '[A-Za-z0-9_-]{64}' -- "$SEGREDOS/$nome" \
      || parar "o segredo de $nome não tem 64 caracteres de [A-Za-z0-9_-] sem quebra de linha (o passo 2 do coordenador grava secrets.token_urlsafe(48))"
  done
  if cmp -s -- "$SEGREDOS/codigo-caixa" "$SEGREDOS/codigo-leitura"; then
    parar "os segredos da caixa e da leitura são iguais; o módulo recusa códigos repetidos"
  fi
  for nome in "${NOMES_DOS_SEGREDOS[@]}"; do
    [ -s "$SEGREDOS/$nome" ] || parar "o segredo $nome ficou vazio"
    chown 65534:65534 -- "$SEGREDOS/$nome" && chmod 0400 -- "$SEGREDOS/$nome" || parar "não ajustei dono e modo do segredo $nome"
  done
  chown 65534:65534 -- "$SEGREDOS" && chmod 0500 -- "$SEGREDOS" || parar "não ajustei dono e modo da pasta dos segredos"
  echo "segredos: código da aplicação e chave mestra gerados aqui, códigos da caixa e da leitura lidos do Secret Manager; só em memória, pasta 0500 e arquivos 0400 do usuário 65534"
}

conferir_sem_segredo() {
  # conferir_sem_segredo ARQUIVO...: 0 se nenhum dos quatro segredos aparece em nenhum dos
  # arquivos; 1 se algum aparece (diz em qual arquivo, nunca o quê); 2 se não deu para conferir
  # (segredo ou arquivo que não se lê). Os segredos vão ao grep por arquivo (-f), nunca por argumento.
  local arquivo nome segredo estado resultado=0
  for arquivo in "$@"; do
    for nome in "${NOMES_DOS_SEGREDOS[@]}"; do
      segredo="$SEGREDOS/$nome"
      if [ ! -s "$segredo" ]; then
        echo "não deu para conferir: falta o segredo $nome"
        return 2
      fi
      grep -qF -f "$segredo" -- "$arquivo" 2>/dev/null
      estado=$?
      case "$estado" in
        0)
          echo "um segredo apareceu em $(basename -- "$arquivo")"
          resultado=1
          ;;
        1) ;;
        *)
          echo "não deu para conferir $(basename -- "$arquivo") (grep saiu com $estado)"
          return 2
          ;;
      esac
    done
  done
  return "$resultado"
}

mostrar_conferido() {
  # mostrar_conferido ARQUIVO: imprime o arquivo só depois de conferir que nenhum segredo aparece
  # nele; senão, não imprime, diz por quê e devolve 1.
  local motivo
  if motivo="$(conferir_sem_segredo "$1")"; then
    cat -- "$1"
    return 0
  fi
  echo "$(basename -- "$1") não foi impresso: ${motivo:-sem resposta da conferência}"
  return 1
}

enviar_agora() {
  # enviar_agora ARQUIVO...: manda já para saidas/modulo/<tarefa>/, com --no-clobber, cada arquivo que existe
  # e passa na conferência dos segredos; o que não passa não vai, e vira falha. Assim uma parada no meio (o
  # prazo da máquina, por exemplo) não perde o que já terminou. ENVIADOS guarda os nomes, para a conferência
  # da listagem no fim.
  local arquivo saida
  local -a enviar=()
  for arquivo in "$@"; do
    [ -f "$arquivo" ] || continue
    if conferir_sem_segredo "$arquivo" >/dev/null; then
      enviar+=("$arquivo")
    else
      falhar "$(basename -- "$arquivo") não foi enviado: um dos segredos apareceu nele, ou não deu para conferir"
    fi
  done
  [ "${#enviar[@]}" -gt 0 ] || return 0
  if ! saida="$(gcloud storage cp --no-clobber "${enviar[@]}" "$DEPOSITO/saidas/modulo/$TAREFA/" 2>&1 </dev/null)"; then
    falhar "não enviei para saidas/modulo/$TAREFA/: $(printf '%s\n' "$saida" | sed '/^[[:space:]]*$/d' | tail -n 1)"
    return 1
  fi
  if grep -qi 'skipping' <<<"$saida"; then
    falhar "saidas/modulo/$TAREFA/: o depósito já tinha um arquivo com o mesmo nome, e o --no-clobber não o trocou"
  fi
  for arquivo in "${enviar[@]}"; do
    ENVIADOS+=("$(basename -- "$arquivo")")
    echo "ENVIADO saidas/modulo/$TAREFA/$(basename -- "$arquivo")"
  done
}

instalar_modulo() {
  local codigo
  echo "== instalar.sh ($(agora))"
  IMAGEM_TAR="$BAIXADOS/modulo-$VERSAO_MODULO.tar" IMAGEM_JSON="$BAIXADOS/modulo-$VERSAO_MODULO.json" \
    CAIXA_IP="$CAIXA_IP" LEITURA_IP="$LEITURA_IP" SEGREDOS="$SEGREDOS" DADOS="$DADOS" \
    timeout -k 30 "$PRAZO_DO_INSTALAR_S" bash "$PACOTE/ia/modulo/instalar.sh" > "$BASE/instalar.txt" 2>&1
  codigo=$?
  mostrar_conferido "$BASE/instalar.txt" || parar "a saída do instalar.sh não foi impressa"
  [ "$codigo" = 0 ] && grep -qE '^MODULO INSTALADO imagem=sha256:[0-9a-f]{64}$' -- "$BASE/instalar.txt" \
    || parar "o instalar.sh não instalou o módulo (código $codigo): $(ultima_linha_de "$BASE/instalar.txt")"
  echo "AVISO: o contêiner modulo não tem política de reinício (R42). Se esta máquina reiniciar, ele não volta; nunca use 'docker start modulo', que subiria o módulo sem a trava de saída: só o instalar.sh sobe o módulo de novo."
}

esperar_saude_do_modulo() {
  local inicio="$SECONDS" estado anterior="" rodando
  echo "== saúde do módulo ($(agora)), até $PRAZO_DA_SAUDE_S s"
  while :; do
    if estado="$(python3 -I -B -c "$SAUDE_DO_MODULO" "$SEGREDOS/codigo" 2>/dev/null)"; then
      echo "SAÚDE DO MÓDULO: $estado (em $((SECONDS - inicio)) s)"
      return 0
    fi
    if [ "$estado" != "$anterior" ]; then
      echo "saúde do módulo, $((SECONDS - inicio)) s: ${estado:-sem resposta}"
      anterior="$estado"
    fi
    rodando="$(docker container inspect -f '{{.State.Running}}' modulo 2>/dev/null)"
    if [ "$rodando" != true ]; then
      falhar "o contêiner modulo parou (rodando=${rodando:-?}); o motivo está no servico.log"
      return 1
    fi
    if [ $((SECONDS - inicio)) -ge "$PRAZO_DA_SAUDE_S" ]; then
      falhar "o módulo não ficou com modulo, caixa, leitura e modelo_carregado verdadeiros em $PRAZO_DA_SAUDE_S s (último estado: ${estado:-sem resposta}); a caixa e a leitura disseram PRONTA nas filas delas?"
      return 1
    fi
    sleep "$INTERVALO_DA_SAUDE_S"
  done
}

avaliar_saida() {
  # avaliar_saida ARQUIVO: 0 só com exatamente as oito linhas, na ordem, "conseguiu=não" nos seis
  # alvos proibidos e "conseguiu=sim" nos dois permitidos; diz cada linha que não é a esperada.
  local alvo i resultado=0
  local -a esperadas=() obtidas=()
  for alvo in "${ALVOS_PROIBIDOS[@]}"; do
    esperadas+=("SAIDA $alvo conseguiu=não")
  done
  for alvo in "${ALVOS_PERMITIDOS[@]}"; do
    esperadas+=("SAIDA $alvo conseguiu=sim")
  done
  mapfile -t obtidas < "$1" || return 1
  if [ "${#obtidas[@]}" != "${#esperadas[@]}" ]; then
    echo "esperadas ${#esperadas[@]} linhas SAIDA, vieram ${#obtidas[@]}"
    resultado=1
  fi
  for i in "${!esperadas[@]}"; do
    if [ "${obtidas[$i]:-}" != "${esperadas[$i]}" ]; then
      echo "esperado '${esperadas[$i]}', veio '${obtidas[$i]:-}'"
      resultado=1
    fi
  done
  return "$resultado"
}

testar_saida_do_conteiner() {
  local codigo
  echo "== teste de saída do contêiner ($(agora))"
  timeout -k 10 "$PRAZO_DA_SONDA_S" docker exec modulo python -I -c "$SONDA_DE_SAIDA" \
    "${ALVOS_PROIBIDOS[@]}" "${ALVOS_PERMITIDOS[@]}" > "$SAIDA/saida-do-conteiner.txt" 2>&1
  codigo=$?
  enviar_agora "$SAIDA/saida-do-conteiner.txt"
  mostrar_conferido "$SAIDA/saida-do-conteiner.txt" || { falhar "teste de saída do contêiner: a saída não foi impressa"; return 1; }
  if [ "$codigo" = 0 ] && avaliar_saida "$SAIDA/saida-do-conteiner.txt"; then
    echo "TESTE DE SAÍDA DO CONTÊINER: aprovado (seis alvos barrados; a caixa na 8090 e a leitura na 8100 alcançadas)"
    return 0
  fi
  falhar "teste de saída do contêiner reprovado (o docker exec saiu com $codigo): nenhum laudo é mandado"
  return 1
}

avaliar_rodada() {
  # avaliar_rodada RODADA CODIGO ARQUIVO: 0 só com o medidor saindo com 0 e a última linha RESULTADO
  # exatamente com o lote inteiro pronto e nenhuma falha. "prontos" conta também o pronto com
  # página que falhou na leitura, que vai junto em "falhas": com falhas=0, os 24 são prontos de verdade.
  local rodada="$1" codigo="$2" linha
  linha="$(grep '^RESULTADO MÓDULO PONTA A PONTA: ' -- "$3" 2>/dev/null | tail -n 1)"
  [ "$codigo" = 0 ] \
    && [ "$linha" = "RESULTADO MÓDULO PONTA A PONTA: rodada=$rodada documentos=$DOCUMENTOS_DO_LOTE prontos=$DOCUMENTOS_DO_LOTE falhas=0" ]
}

todos_mandados() {
  # todos_mandados RODADA ARQUIVO: 0 se a linha RESULTADO diz que o lote inteiro foi mandado. Senão a
  # rodada parou num laudo que não terminou (o módulo travou ou caiu), e as seguintes não rodam.
  local linha
  linha="$(grep '^RESULTADO MÓDULO PONTA A PONTA: ' -- "$2" 2>/dev/null | tail -n 1)"
  [[ "$linha" == "RESULTADO MÓDULO PONTA A PONTA: rodada=$1 documentos=$DOCUMENTOS_DO_LOTE "* ]]
}

rodar_rodada() {
  # rodar_rodada RODADA: o medidor com aquecimento e o lote inteiro, um laudo por vez. O código vai
  # pelo caminho do arquivo, nunca pelo valor. Devolve 1 se a rodada não mandou o lote inteiro.
  local rodada="$1" codigo
  local -a argumentos=(--url "$URL_DO_MODULO" --codigo-arquivo "$SEGREDOS/codigo" --lote "$LAUDOS"
    --registro "$PACOTE/poc/testes/lotes/$LOTE.json" --rodada "$rodada" --quadros "$QUADROS"
    --saida "$SAIDA/$rodada.json" --aquecimento)
  echo "== rodada $rodada ($(agora)), prazo de $PRAZO_DA_RODADA_S s"
  (cd "$PACOTE" && timeout -k 30 "$PRAZO_DA_RODADA_S" python3 -E -B -s -m ia.modulo.testes.medir_ponta_a_ponta \
    "${argumentos[@]}") > "$BASE/medidor-$rodada.txt" 2>&1
  codigo=$?
  RODADAS_FEITAS=$((RODADAS_FEITAS + 1))
  if [ -f "$SAIDA/$rodada.json" ]; then
    REGISTROS_DAS_RODADAS+=("$SAIDA/$rodada.json")
  fi
  # O registro da rodada vai ao depósito assim que ela termina, aprovada ou não.
  enviar_agora "$SAIDA/$rodada.json"
  if ! mostrar_conferido "$BASE/medidor-$rodada.txt"; then
    falhar "rodada $rodada: a saída do medidor não foi impressa"
    return 1
  fi
  echo "o medidor saiu com $codigo ($(agora))"
  if avaliar_rodada "$rodada" "$codigo" "$BASE/medidor-$rodada.txt"; then
    echo "RODADA $rodada aprovada"
  else
    falhar "rodada $rodada: o medidor saiu com $codigo; $(ultima_linha_de "$BASE/medidor-$rodada.txt")"
  fi
  todos_mandados "$rodada" "$BASE/medidor-$rodada.txt"
}

rodar_rodadas() {
  local final rodada dia
  dia="$(date -u -d '3 hours ago' +%Y%m%d)"  # o dia civil em UTC-3 fixo, como as cotas do módulo
  for final in "${FINAIS_DAS_RODADAS[@]}"; do
    rodada="R-$dia-$final"
    if ! rodar_rodada "$rodada"; then
      falhar "a rodada $rodada parou antes de mandar o lote inteiro: as rodadas seguintes não rodam"
      return 1
    fi
  done
}

rodar_conformidade() {
  local codigo
  echo "== conformidade ($(agora)), prazo de $PRAZO_DA_CONFORMIDADE_S s"
  (cd "$PACOTE" && env -u INGESTAO_CODIGO INGESTAO_CODIGO_ARQUIVO="$SEGREDOS/codigo" \
    timeout -k 30 "$PRAZO_DA_CONFORMIDADE_S" python3 -E -B -s -m ia.contrato.conformidade --url http://127.0.0.1:8080 \
    --laudos "$LAUDOS_DA_CONFORMIDADE") > "$SAIDA/conformidade.txt" 2>&1
  codigo=$?
  enviar_agora "$SAIDA/conformidade.txt"
  if ! mostrar_conferido "$SAIDA/conformidade.txt"; then
    falhar "conformidade: a saída não foi impressa"
    return 1
  fi
  if [ "$codigo" = 0 ] && [ "$(ultima_linha_de "$SAIDA/conformidade.txt")" = CONFORME ]; then
    echo "CONFORMIDADE: CONFORME"
  else
    falhar "conformidade: saiu com $codigo; $(ultima_linha_de "$SAIDA/conformidade.txt")"
  fi
}

buscar_nos_dados() {
  local codigo
  echo "== bytes dos PDFs e do PNG na pasta de dados do módulo ($(agora))"
  timeout -k 30 "$PRAZO_DA_BUSCA_S" python3 -I -B -c "$BUSCA_NOS_DADOS" "$DADOS" "$LAUDOS" > "$BASE/busca.txt" 2>&1
  codigo=$?
  if ! mostrar_conferido "$BASE/busca.txt"; then
    falhar "busca nos dados: a saída não foi impressa"
    return 1
  fi
  [ "$codigo" = 0 ] \
    || falhar "a pasta de dados do módulo tem bytes de PDF ou de PNG em claro, ou a busca não provou nada (saiu com $codigo): $(ultima_linha_de "$BASE/busca.txt")"
}

procurar_textos() {
  # procurar_textos REGISTRO SAIDA: o modo procurar do medidor, pelas impressões dos textos vistos
  # gravadas nos registros das rodadas (nunca o texto). Devolve o código dele.
  (cd "$PACOTE" && timeout -k 30 "$PRAZO_DA_BUSCA_S" python3 -E -B -s -m ia.modulo.testes.medir_ponta_a_ponta procurar --log "$1" \
    --rodadas "${REGISTROS_DAS_RODADAS[@]}") > "$2" 2>&1
}

guardar_registro_do_servico() {
  local codigo
  echo "== registro do serviço ($(agora))"
  if ! docker logs modulo > "$SAIDA/servico.log" 2>&1; then
    falhar "docker logs modulo falhou"
    return 1
  fi
  echo "servico.log: $(wc -l < "$SAIDA/servico.log" | tr -d ' ') linhas"
  if conferir_sem_segredo "$SAIDA/servico.log"; then
    echo "servico.log sem nenhum dos quatro segredos"
  else
    falhar "o registro do serviço tem um dos quatro segredos, ou não deu para conferir: ele não é enviado"
  fi
  [ "$RODADAS_FEITAS" -gt 0 ] || return 0
  if [ "${#REGISTROS_DAS_RODADAS[@]}" = 0 ]; then
    falhar "nenhuma rodada gravou o registro: os textos vistos não foram procurados no servico.log"
    return 1
  fi
  # Os textos vistos pelas rodadas (paciente, laboratório e impresso.valor, textos_vistos) com 4
  # caracteres ou mais não podem aparecer no registro do serviço.
  procurar_textos "$SAIDA/servico.log" "$BASE/procurar.txt"
  codigo=$?
  # A saída do procurar passa pela mesma conferência das outras: sem ela, nem a última linha é impressa.
  if ! mostrar_conferido "$BASE/procurar.txt"; then
    falhar "textos vistos no registro do serviço: a saída do procurar não foi impressa (ele saiu com $codigo)"
    return 1
  fi
  [ "$codigo" = 0 ] && return 0
  falhar "textos vistos no registro do serviço (o modo procurar saiu com $codigo): $(ultima_linha_de "$BASE/procurar.txt")"
  # Diagnóstico, sem mudar a reprovação: o mesmo procurar numa cópia sem os identificadores sorteados.
  grep -q '^ACHADO ' -- "$BASE/procurar.txt" || return 1
  python3 -I -B -c "$SEM_IDENTIFICADORES" "$SAIDA/servico.log" "$BASE/servico-sem-identificadores.log" \
    && procurar_textos "$BASE/servico-sem-identificadores.log" "$BASE/procurar-sem-identificadores.txt"
  codigo=$?
  mostrar_conferido "$BASE/procurar-sem-identificadores.txt" || true
  if [ "$codigo" = 0 ]; then
    echo "AVISO para o coordenador: os achados somem quando os protocolos e as sequências hexadecimais saem do registro; eles só existiam dentro de identificadores sorteados (um valor só numérico, como 4500, dentro de um protocolo). A reprovação fica; conferir à mão antes de concluir que houve vazamento."
  fi
  return 1
}

enviar_saidas() {
  # O último envio (o servico.log) e a conferência de que o depósito tem exatamente o que foi enviado
  # ao longo do teste.
  local aqui la
  echo "== envio ($(agora))"
  enviar_agora "$SAIDA/servico.log"
  if [ "${#ENVIADOS[@]}" = 0 ]; then
    echo "nada foi enviado"
    return 0
  fi
  aqui="$(printf '%s\n' "${ENVIADOS[@]}" | LC_ALL=C sort)"
  la="$(gcloud storage ls "$DEPOSITO/saidas/modulo/$TAREFA/" 2>/dev/null </dev/null | sed 's#.*/##; /^$/d' | LC_ALL=C sort)"
  [ "$aqui" = "$la" ] || falhar "saidas/modulo/$TAREFA/ no depósito não tem exatamente os arquivos enviados"
  echo "ENVIADOS saidas/modulo/$TAREFA/: $(printf '%s\n' "$aqui" | tr '\n' ' ')"
}

principal() {
  # Um sinal vira parada; nenhuma saída tira nada (a máquina é apagada no fim).
  trap ao_sair EXIT
  trap 'parar "recebeu o sinal HUP"' HUP
  trap 'parar "recebeu o sinal INT"' INT
  trap 'parar "recebeu o sinal TERM"' TERM
  echo "== início $(agora) ($TAREFA)"
  conferir_enderecos
  montar_alvos
  conferir_maquina
  conferir_deposito_livre
  preparar_pastas
  trazer_codigo
  trazer_imagem
  trazer_laudos_e_quadros
  conferir_versao_da_caixa
  criar_segredos
  instalar_modulo
  if esperar_saude_do_modulo && testar_saida_do_conteiner; then
    rodar_rodadas
    rodar_conformidade
    buscar_nos_dados
  fi
  guardar_registro_do_servico
  enviar_saidas
  TERMINOU=1
  echo "== fim $(agora), $((SECONDS / 60)) minutos; a pasta de dados e o contêiner ficam (a máquina é apagada no fim)"
  echo "RESULTADO MÓDULO NA NUVEM: rodadas=$RODADAS_FEITAS falhas=${#FALHAS[@]}"
  [ "${#FALHAS[@]}" -eq 0 ]
}

# Rodado como programa (e não carregado com source, como nos testes), roda o teste.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  principal "$@"
fi
