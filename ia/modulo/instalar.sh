#!/bin/bash
# Instala o módulo de ingestão na máquina pequena (Tarefa 11 do plano do módulo, 23/11/2026).
#
# É o comando único de instalação (D83, regra 1): roda como root na máquina pequena, ao lado da
# aplicação, e sobe o contêiner do módulo atrás da trava de saída. Tudo por variável, sem argumento:
#   IMAGEM_TAR=... IMAGEM_JSON=... CAIXA_IP=... LEITURA_IP=... SEGREDOS=... [DADOS=...] \
#     bash ia/modulo/instalar.sh
#
# Variáveis:
#   IMAGEM_TAR   o modulo-0.1.0.tar do depósito (docker save). Só é carregado se a imagem faltar, e
#                só depois de o sha256 dele bater com o tar_sha256 do IMAGEM_JSON.
#   IMAGEM_JSON  o modulo-0.1.0.json do depósito: a imagem no disco tem de ter o imagem_id dele.
#   CAIXA_IP     IPv4 literal da caixa na rede interna (10/8, 172.16/12 ou 192.168/16, fora de
#                172.31.250.0/24). Nome de máquina não passa: nada depende de DNS.
#   LEITURA_IP   o mesmo, da leitura.
#   SEGREDOS     pasta em memória (tmpfs) com exatamente quatro arquivos: codigo (o código da
#                aplicação), codigo-caixa, codigo-leitura e chave (a chave mestra em base64). A pasta
#                é do usuário 65534, com modo 0500 ou 0700; cada arquivo é do 65534, com modo 0400.
#                Vai montada só de leitura em /run/segredos: o contêiner recebe só os caminhos.
#   DADOS        pasta da guarda (padrão /var/lib/sanduleak-modulo), do usuário 65534, modo 0700;
#                criada se faltar. Nem DADOS dentro de SEGREDOS, nem SEGREDOS dentro de DADOS: quem
#                levasse a pasta dos dados levaria a chave junto.
#
# Em ordem:
#   1. confere as variáveis, a pasta dos segredos e a dos dados;
#   2. carrega a imagem modulo:0.1.0 se faltar e para se o identificador não for o do IMAGEM_JSON;
#   3. tira o contêiner modulo anterior, se houver (a guarda fica em DADOS e o módulo retoma o
#      pendente ao subir);
#   4. cria a rede modulo-rede (ponte, 172.31.250.0/24, ponte em .1) se faltar, e para se ela
#      existir com outra faixa, com IPv6 ou com algum contêiner ligado;
#   5. trava de saída (abaixo);
#   6. sobe o contêiner modulo, sem política de reinício (Limites, abaixo), e confere no docker
#      inspect que nenhum segredo aparece nele;
#   7. espera até 30 s o /saude em 127.0.0.1:8080 responder 401 (sem o código, que não vai na
#      pergunta: é a prova de que o serviço atende, e não só o docker-proxy); de dentro do
#      contêiner, confere que o IPv6 está desligado e sem endereço, que 169.254.169.254:80 não
#      responde e que nomes de fora não resolvem; e imprime "MODULO INSTALADO imagem=<id>".
# Toda parada imprime "PARADO: <motivo>". Depois que o contêiner é criado, qualquer saída antes do
# fim (parada, erro ou sinal no meio das conferências) passa pelo trap de saída, que o tira.
#
# Trava de saída (iptables, refeita do zero a cada instalação, sem duplicar nada):
#   - cadeia SANDULEAK-MODULO-SAIDA, com um salto no topo de DOCKER-USER para o que sai de
#     172.31.250.0/24 rumo a fora da máquina: descarta 169.254.169.254 (metadados), aceita
#     ESTABLISHED,RELATED, aceita a caixa só na TCP 8090 e a leitura só na TCP 8100, e descarta
#     todo o resto;
#   - cadeia SANDULEAK-MODULO-ENTRADA, com um salto no topo de INPUT para o que vem de
#     172.31.250.0/24 para a própria máquina: aceita ESTABLISHED,RELATED (as respostas ao
#     docker-proxy da porta 8080) e descarta o resto (ssh, serviços da máquina, DNS da máquina);
#   - DNS: o resolvedor interno do docker repassa as perguntas de fora para 172.31.250.1 (--dns),
#     de dentro do contêiner, e a entrada da máquina descarta. Assim nenhum resolvedor da máquina
#     (nem o 127.0.0.53 do systemd, que o docker consultaria pelo lado da máquina) vira saída.
#   - a FORWARD tem de saltar para a DOCKER-USER antes de qualquer regra que possa aceitar (só
#     registro ou descarte antes dela); senão a trava nem seria consultada, e a instalação para.
#   As cadeias são esvaziadas e refeitas com o contêiner fora do ar e a rede sem ninguém ligado:
#   não há janela aberta.
#
# Limites, ditos às claras:
#   - as regras do iptables não sobrevivem a um reinício da máquina. Por isso o contêiner não tem
#     política de reinício (R42): depois de reiniciar a máquina, ele não volta sozinho, e quem
#     roda este instalar.sh de novo sobe a trava junto. Um "docker start modulo" à mão subiria o
#     contêiner sem a trava: não deve ser usado; para subir de novo, só este comando;
#   - IPv6: não há regra de ip6tables. A rede é criada sem IPv6 (a instalação para se ela tiver),
#     o contêiner sobe com o IPv6 desligado (--sysctl, em all e default), e a instalação confere,
#     de dentro dele, que vale 1 e que nenhuma interface tem endereço IPv6 (nem o fe80::, com o
#     qual ele alcançaria serviços da máquina que escutam em ::, como o ssh);
#   - o registro do contêiner fica limitado a 3 arquivos de 10 MB, e a memória a 6 GB sem swap.
#
# Nenhum segredo passa por argumento, variável do contêiner, saída ou docker inspect: só caminhos.
# Os arquivos dos segredos só são lidos pelo grep -F -f, para conferir que nada vazou.
set -uo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
umask 077

IMAGEM="modulo:0.1.0"
CONTEINER="modulo"
REDE="modulo-rede"
FAIXA="172.31.250.0/24"
PONTE="172.31.250.1"
METADADOS="169.254.169.254"
CADEIA_SAIDA="SANDULEAK-MODULO-SAIDA"
CADEIA_ENTRADA="SANDULEAK-MODULO-ENTRADA"
USUARIO=65534
DADOS_PADRAO="/var/lib/sanduleak-modulo"
SEGREDOS_ESPERADOS=(chave codigo codigo-caixa codigo-leitura)
ESPERA_S=30
IMAGEM_ID=""
SEGREDOS_REAL=""
DADOS_REAL=""
CONTEINER_CRIADO=0
TERMINOU=0

parar() {
  echo "PARADO: $*"
  exit 1
}

ao_sair() {
  # Toda saída do principal passa aqui (trap de EXIT). Se o contêiner chegou a ser criado e a
  # instalação não chegou à marca de sucesso (parada, erro ou sinal no meio das conferências), ele
  # sai: nunca fica um módulo de pé sem as conferências.
  local codigo=$?
  trap - EXIT
  if [ "$TERMINOU" != 1 ] && [ "$CONTEINER_CRIADO" = 1 ]; then
    if docker rm -f "$CONTEINER" >/dev/null 2>&1; then
      echo "contêiner $CONTEINER tirado: a instalação não chegou ao fim"
    else
      echo "AVISO: não tirei o contêiner $CONTEINER; tire à mão (docker rm -f $CONTEINER)"
    fi
    [ "$codigo" -ne 0 ] || codigo=1
  fi
  exit "$codigo"
}

# Conferências de forma.

ipv4_interno() {
  # Verdadeiro se $1 é um IPv4 literal, escrito sem zero à esquerda, da rede interna (10/8,
  # 172.16/12, 192.168/16) e fora da faixa do contêiner. Nome de máquina não passa: sem DNS.
  local a b c d
  [[ "$1" =~ ^(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})$ ]] || return 1
  a=${BASH_REMATCH[1]} b=${BASH_REMATCH[2]} c=${BASH_REMATCH[3]} d=${BASH_REMATCH[4]}
  [ "$a" -le 255 ] && [ "$b" -le 255 ] && [ "$c" -le 255 ] && [ "$d" -le 255 ] || return 1
  if [ "$a" -eq 172 ] && [ "$b" -eq 31 ] && [ "$c" -eq 250 ]; then
    return 1
  fi
  [ "$a" -eq 10 ] && return 0
  [ "$a" -eq 172 ] && [ "$b" -ge 16 ] && [ "$b" -le 31 ] && return 0
  [ "$a" -eq 192 ] && [ "$b" -eq 168 ] && return 0
  return 1
}

caminho_valido() {
  # Caminho absoluto só com letras, dígitos, ponto, hífen, sublinhado e barra (nada que o -v do
  # docker leia como separador, como dois-pontos e vírgula, nem espaço), sem componente "." ou
  # "..", e que não seja a raiz.
  [[ "$1" =~ ^/[A-Za-z0-9._/-]+$ ]] || return 1
  case "$1/" in
    */./*|*/../*) return 1 ;;
  esac
  return 0
}

dentro() {
  # Verdadeiro se o caminho $1 é $2 ou fica abaixo de $2 (os dois já resolvidos).
  case "$1/" in
    "$2"/*) return 0 ;;
  esac
  return 1
}

separados() {
  # separados DADOS SEGREDOS: nenhuma das duas pastas dentro da outra.
  dentro "$1" "$2" && parar "DADOS ($1) fica dentro de SEGREDOS ($2): a chave não pode morar com os dados"
  dentro "$2" "$1" && parar "SEGREDOS ($2) fica dentro de DADOS ($1): a chave não pode morar com os dados"
  return 0
}

# O que depende do sistema de arquivos, separado para os testes trocarem.

sistema_de_arquivos() {
  stat -f -c %T -- "$1" 2>/dev/null
}

dono_e_modo() {
  stat -c '%u %a' -- "$1" 2>/dev/null
}

criar_pasta_dados() {
  install -d -o "$USUARIO" -g "$USUARIO" -m 0700 -- "$1"
}

# Segredos e dados.

conferir_segredos() {
  # A pasta dos segredos: em memória, do usuário 65534, só com os quatro arquivos, cada um 0400 do 65534.
  local pasta="$1" tipo modo nome entrada
  [ -d "$pasta" ] && [ ! -L "$pasta" ] || parar "SEGREDOS ($pasta) não é uma pasta"
  tipo="$(sistema_de_arquivos "$pasta")"
  [ "$tipo" = tmpfs ] || parar "SEGREDOS ($pasta) não fica em memória (sistema de arquivos '$tipo', esperado tmpfs)"
  modo="$(dono_e_modo "$pasta")"
  case "$modo" in
    "$USUARIO 500"|"$USUARIO 700") ;;
    *) parar "a pasta SEGREDOS tem de ser do usuário $USUARIO, com modo 0500 ou 0700 (está '$modo')" ;;
  esac
  for nome in "${SEGREDOS_ESPERADOS[@]}"; do
    entrada="$pasta/$nome"
    [ -f "$entrada" ] && [ ! -L "$entrada" ] || parar "falta o arquivo $nome em SEGREDOS (ou não é um arquivo comum)"
    [ -s "$entrada" ] || parar "o arquivo $nome em SEGREDOS está vazio"
    modo="$(dono_e_modo "$entrada")"
    [ "$modo" = "$USUARIO 400" ] \
      || parar "o arquivo $nome em SEGREDOS tem de ser do usuário $USUARIO, com modo 0400 (está '$modo')"
  done
  while IFS= read -r nome; do
    case "$nome" in
      chave|codigo|codigo-caixa|codigo-leitura) ;;
      *) parar "SEGREDOS tem o que não devia: '$nome' (só chave, codigo, codigo-caixa e codigo-leitura)" ;;
    esac
  done < <(find "$pasta" -mindepth 1 -maxdepth 1 -printf '%f\n')
  echo "SEGREDOS em memória, do usuário $USUARIO, com os quatro arquivos 0400"
}

preparar_dados() {
  # A pasta da guarda: criada se faltar; do usuário 65534, modo 0700.
  local pasta="$1" modo
  if [ ! -e "$pasta" ] && [ ! -L "$pasta" ]; then
    criar_pasta_dados "$pasta" || parar "não criei a pasta DADOS ($pasta)"
    echo "criada a pasta DADOS $pasta (usuário $USUARIO, 0700)"
  fi
  [ -d "$pasta" ] && [ ! -L "$pasta" ] || parar "DADOS ($pasta) não é uma pasta"
  modo="$(dono_e_modo "$pasta")"
  [ "$modo" = "$USUARIO 700" ] || parar "a pasta DADOS tem de ser do usuário $USUARIO, com modo 0700 (está '$modo')"
}

contem_segredo() {
  # Verdadeiro se algum dos quatro segredos aparece no texto $1, ou se não deu para conferir (na dúvida,
  # conta como achado). Os segredos vão ao grep por arquivo (-f), nunca por argumento.
  local nome estado
  for nome in "${SEGREDOS_ESPERADOS[@]}"; do
    grep -qF -f "$SEGREDOS_REAL/$nome" <<< "$1"
    estado=$?
    [ "$estado" -eq 1 ] || return 0
  done
  return 1
}

# Imagem.

ler_registro() {
  # Do IMAGEM_JSON, uma por linha: imagem, imagem_id e tar_sha256.
  python3 -I -c '
import json
import sys

registro = json.load(open(sys.argv[1], encoding="utf-8"))
for chave in ("imagem", "imagem_id", "tar_sha256"):
    valor = registro[chave]
    if not isinstance(valor, str) or not valor.isprintable():
        sys.exit(1)
    print(valor)
' "$1" 2>/dev/null
}

conferir_imagem() {
  local valores nome id_esperado tar_esperado tar_sha
  [ -f "$IMAGEM_JSON" ] || parar "IMAGEM_JSON ($IMAGEM_JSON) não existe"
  valores="$(ler_registro "$IMAGEM_JSON")" || parar "IMAGEM_JSON sem imagem, imagem_id e tar_sha256"
  nome="$(printf '%s\n' "$valores" | sed -n 1p)"
  id_esperado="$(printf '%s\n' "$valores" | sed -n 2p)"
  tar_esperado="$(printf '%s\n' "$valores" | sed -n 3p)"
  [ "$nome" = "$IMAGEM" ] || parar "IMAGEM_JSON é da imagem '$nome', não de $IMAGEM"
  [[ "$id_esperado" =~ ^sha256:[0-9a-f]{64}$ ]] || parar "imagem_id fora da forma no IMAGEM_JSON"
  [[ "$tar_esperado" =~ ^[0-9a-f]{64}$ ]] || parar "tar_sha256 fora da forma no IMAGEM_JSON"
  if docker image inspect "$IMAGEM" >/dev/null 2>&1; then
    echo "imagem $IMAGEM já está no disco"
  else
    [ -f "$IMAGEM_TAR" ] || parar "falta a imagem $IMAGEM e IMAGEM_TAR ($IMAGEM_TAR) não existe"
    tar_sha="$(sha256sum < "$IMAGEM_TAR" | awk '{print $1}')"
    [ "$tar_sha" = "$tar_esperado" ] \
      || parar "IMAGEM_TAR não bate com o IMAGEM_JSON: esperado $tar_esperado, obtido $tar_sha"
    docker load -i "$IMAGEM_TAR" >/dev/null || parar "o docker load do IMAGEM_TAR falhou"
    echo "imagem $IMAGEM carregada do IMAGEM_TAR (sha256 $tar_sha)"
  fi
  IMAGEM_ID="$(docker image inspect "$IMAGEM" --format '{{.Id}}' 2>/dev/null)"
  [ "$IMAGEM_ID" = "$id_esperado" ] \
    || parar "a imagem $IMAGEM no disco ($IMAGEM_ID) não é a do IMAGEM_JSON ($id_esperado)"
  echo "imagem $IMAGEM id=$IMAGEM_ID (a do IMAGEM_JSON)"
}

# Contêiner anterior e rede.

tirar_conteiner_anterior() {
  if docker container inspect "$CONTEINER" >/dev/null 2>&1; then
    docker rm -f "$CONTEINER" >/dev/null || parar "não tirei o contêiner $CONTEINER anterior"
    echo "tirado o contêiner $CONTEINER anterior (a guarda fica em DADOS; o módulo retoma o pendente ao subir)"
  else
    echo "nenhum contêiner $CONTEINER anterior"
  fi
}

conferir_rede() {
  # A trava de saída vale para a faixa 172.31.250.0/24: a rede tem de ser exatamente essa, sem IPv6 e
  # sem ninguém ligado (o contêiner anterior já saiu).
  local descricao esperado
  esperado="bridge $FAIXA/$PONTE ipv6=false interna=false conteineres=0"
  if docker network inspect "$REDE" >/dev/null 2>&1; then
    echo "rede $REDE já existe"
  else
    docker network create --driver bridge --subnet "$FAIXA" --gateway "$PONTE" "$REDE" >/dev/null \
      || parar "não criei a rede $REDE"
    echo "criada a rede $REDE (ponte, $FAIXA, ponte em $PONTE)"
  fi
  descricao="$(docker network inspect "$REDE" --format '{{.Driver}} {{range .IPAM.Config}}{{.Subnet}}/{{.Gateway}} {{end}}ipv6={{.EnableIPv6}} interna={{.Internal}} conteineres={{len .Containers}}' 2>/dev/null)" \
    || parar "não li a rede $REDE"
  [ "$descricao" = "$esperado" ] \
    || parar "a rede $REDE não é a esperada ('$descricao'; esperado '$esperado'): a trava de saída só vale para $FAIXA, sem IPv6 e sem outro contêiner"
}

# Trava de saída.

regras_de_saida() {
  # As regras da cadeia de saída, em ordem, uma por linha. $1 é o IP da caixa, $2 o da leitura.
  printf '%s\n' \
    "-d $METADADOS/32 -j DROP" \
    "-m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT" \
    "-d $1/32 -p tcp -m tcp --dport 8090 -j ACCEPT" \
    "-d $2/32 -p tcp -m tcp --dport 8100 -j ACCEPT" \
    "-j DROP"
}

regras_de_entrada() {
  printf '%s\n' \
    "-m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT" \
    "-j DROP"
}

refazer_cadeia() {
  # refazer_cadeia CADEIA: cria a cadeia se faltar, esvazia e põe as regras da entrada padrão, em ordem.
  local cadeia="$1" regra
  iptables -w -L "$cadeia" -n >/dev/null 2>&1 || iptables -w -N "$cadeia" || parar "não criei a cadeia $cadeia"
  iptables -w -F "$cadeia" || parar "não esvaziei a cadeia $cadeia"
  while read -r -a regra; do
    iptables -w -A "$cadeia" "${regra[@]}" || parar "não pus a regra '${regra[*]}' em $cadeia"
  done
}

saltar() {
  # saltar CADEIA DESTINO: um salto só, de 172.31.250.0/24 para DESTINO, na primeira posição de CADEIA.
  local cadeia="$1" destino="$2" vezes=0
  while iptables -w -D "$cadeia" -s "$FAIXA" -j "$destino" 2>/dev/null; do
    vezes=$((vezes + 1))
    [ "$vezes" -le 50 ] || parar "não consegui tirar os saltos antigos de $cadeia para $destino"
  done
  iptables -w -I "$cadeia" 1 -s "$FAIXA" -j "$destino" || parar "não pus o salto de $cadeia para $destino"
}

aplicar_trava() {
  # aplicar_trava CAIXA_IP LEITURA_IP
  iptables -w -L DOCKER-USER -n >/dev/null 2>&1 \
    || parar "não há a cadeia DOCKER-USER no iptables (o docker está de pé e usa o iptables?)"
  refazer_cadeia "$CADEIA_SAIDA" < <(regras_de_saida "$1" "$2")
  refazer_cadeia "$CADEIA_ENTRADA" < <(regras_de_entrada)
  saltar DOCKER-USER "$CADEIA_SAIDA"
  saltar INPUT "$CADEIA_ENTRADA"
}

conferir_trava() {
  # conferir_trava CAIXA_IP LEITURA_IP: cada regra no lugar, nenhuma a mais, e um salto só, o primeiro.
  local regra quantas cadeia destino forward
  while read -r -a regra; do
    iptables -w -C "$CADEIA_SAIDA" "${regra[@]}" 2>/dev/null || parar "falta a regra '${regra[*]}' em $CADEIA_SAIDA"
  done < <(regras_de_saida "$1" "$2")
  while read -r -a regra; do
    iptables -w -C "$CADEIA_ENTRADA" "${regra[@]}" 2>/dev/null || parar "falta a regra '${regra[*]}' em $CADEIA_ENTRADA"
  done < <(regras_de_entrada)
  quantas="$(iptables -w -S "$CADEIA_SAIDA" | grep -c '^-A ')"
  [ "$quantas" = "$(regras_de_saida "$1" "$2" | wc -l | tr -d ' ')" ] || parar "$CADEIA_SAIDA tem $quantas regras, não as da trava"
  quantas="$(iptables -w -S "$CADEIA_ENTRADA" | grep -c '^-A ')"
  [ "$quantas" = "$(regras_de_entrada | wc -l | tr -d ' ')" ] || parar "$CADEIA_ENTRADA tem $quantas regras, não as da trava"
  for cadeia in DOCKER-USER INPUT; do
    destino="$CADEIA_SAIDA"
    [ "$cadeia" = INPUT ] && destino="$CADEIA_ENTRADA"
    quantas="$(iptables -w -S "$cadeia" | grep -c -- "-j $destino\$")"
    [ "$quantas" = 1 ] || parar "$cadeia tem $quantas saltos para $destino, e não um"
    iptables -w -S "$cadeia" | sed -n 2p | grep -q -- "-s $FAIXA -j $destino\$" \
      || parar "o salto para $destino não é a primeira regra de $cadeia"
  done
  # A DOCKER-USER só é consultada se a FORWARD saltar para ela antes de qualquer regra que possa
  # aceitar: antes do salto, só registro (LOG) ou descarte (DROP, REJECT); nem ACCEPT, nem outra cadeia.
  forward="$(iptables -w -S FORWARD)" || parar "não li a cadeia FORWARD"
  awk '
    /^-A FORWARD / {
      if ($0 == "-A FORWARD -j DOCKER-USER") { achou = 1; exit }
      if ($0 !~ / -j (DROP|REJECT|LOG)( |$)/) { antes = 1; exit }
    }
    END { if (achou && !antes) exit 0; exit 1 }
  ' <<< "$forward" \
    || parar "a FORWARD não salta para a DOCKER-USER antes de qualquer regra que possa aceitar; a trava não seria consultada"
}

# Contêiner.

tirar_e_parar() {
  # Mostra o fim do registro do contêiner (só se nenhum segredo aparece nele) e para; o trap de saída
  # (ao_sair) tira o contêiner.
  local registro
  registro="$(docker logs --tail 30 "$CONTEINER" 2>&1)"
  if contem_segredo "$registro"; then
    echo "o registro do contêiner não é mostrado: um segredo apareceu nele (ou não deu para conferir)"
  else
    echo "fim do registro do contêiner (conferido sem os segredos):"
    printf '%s\n' "$registro"
  fi
  parar "$@"
}

rodar_conteiner() {
  # Sem política de reinício (R42): depois de reiniciar a máquina o contêiner não volta sem a trava.
  # IPv6 desligado dentro do contêiner (a trava não tem ip6tables); registro e memória limitados.
  docker run -d --name modulo --network modulo-rede --dns 172.31.250.1 \
    --sysctl net.ipv6.conf.all.disable_ipv6=1 --sysctl net.ipv6.conf.default.disable_ipv6=1 \
    --read-only --tmpfs /tmp:size=64m --cap-drop ALL --security-opt no-new-privileges \
    --user 65534:65534 --memory 6g --memory-swap 6g --pids-limit 256 \
    --log-driver json-file --log-opt max-size=10m --log-opt max-file=3 \
    -v "$DADOS_REAL:/dados" -v "$SEGREDOS_REAL:/run/segredos:ro" \
    -e MODULO_ENDERECO=0.0.0.0 -e MODULO_PORTA=8080 -e MODULO_PASTA=/dados \
    -e "MODULO_URL_CAIXA=http://$CAIXA_IP:8090" -e "MODULO_URL_LEITURA=http://$LEITURA_IP:8100" \
    -e INGESTAO_CODIGO_ARQUIVO=/run/segredos/codigo \
    -e MODULO_CODIGO_CAIXA_ARQUIVO=/run/segredos/codigo-caixa \
    -e MODULO_CODIGO_LEITURA_ARQUIVO=/run/segredos/codigo-leitura \
    -e MODULO_CHAVE_MESTRA_ARQUIVO=/run/segredos/chave \
    -p 127.0.0.1:8080:8080 modulo:0.1.0 >/dev/null \
    || parar "o docker run do módulo falhou (a porta 127.0.0.1:8080 está livre?)"
  echo "contêiner $CONTEINER de pé (rede $REDE, porta 127.0.0.1:8080)"
}

conferir_conteiner() {
  # No docker inspect, nenhum segredo e nenhuma variável com segredo; e o que a trava pressupõe.
  local inspecao variaveis config estado esperado politica
  inspecao="$(docker container inspect "$CONTEINER" 2>/dev/null)" || tirar_e_parar "não li o docker inspect do contêiner"
  if contem_segredo "$inspecao"; then
    tirar_e_parar "um segredo apareceu no docker inspect do contêiner; só os caminhos podem ir"
  fi
  variaveis="$(docker container inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$CONTEINER" 2>/dev/null)" \
    || tirar_e_parar "não li as variáveis do contêiner"
  grep -qE '^(INGESTAO_CODIGO|MODULO_CHAVE_MESTRA|MODULO_CODIGO_CAIXA|MODULO_CODIGO_LEITURA)=' <<< "$variaveis"
  estado=$?
  [ "$estado" -eq 1 ] || tirar_e_parar "o contêiner recebeu um segredo por variável (ou não deu para conferir); só os caminhos (_ARQUIVO) podem ir"
  config="$(docker container inspect -f '{{.Config.User}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.Privileged}} {{.HostConfig.NetworkMode}} {{.Image}} {{json .HostConfig.PortBindings}}' "$CONTEINER" 2>/dev/null)"
  esperado="65534:65534 true false $REDE $IMAGEM_ID {\"8080/tcp\":[{\"HostIp\":\"127.0.0.1\",\"HostPort\":\"8080\"}]}"
  [ "$config" = "$esperado" ] || tirar_e_parar "o contêiner não ficou como pedido ('$config'; esperado '$esperado')"
  politica="$(docker container inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$CONTEINER" 2>/dev/null)" \
    || tirar_e_parar "não li a política de reinício do contêiner"
  case "$politica" in
    no|"") ;;
    *) tirar_e_parar "o contêiner tem a política de reinício '$politica': depois de um reinício da máquina voltaria sem a trava" ;;
  esac
  echo "docker inspect sem segredo (só os caminhos em /run/segredos) e sem política de reinício"
}

esperar_porta() {
  # Até ESPERA_S segundos pelo /saude em 127.0.0.1:8080. Sem o código, o módulo responde 401 (toda
  # rota exige o código): é a prova de que o serviço, e não só o docker-proxy, atende.
  local limite resposta estado
  limite=$(( $(date +%s) + ESPERA_S ))
  while :; do
    resposta="$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' --max-time 3 http://127.0.0.1:8080/saude)"
    if [ "$resposta" = 401 ]; then
      echo "o módulo atende em 127.0.0.1:8080 (/saude sem código: 401)"
      return 0
    fi
    estado="$(docker container inspect -f '{{.State.Running}} {{.RestartCount}}' "$CONTEINER" 2>/dev/null)"
    [ "$estado" = "true 0" ] || tirar_e_parar "o módulo não ficou de pé (estado '$estado'); o motivo da partida está acima"
    [ "$(date +%s)" -lt "$limite" ] \
      || tirar_e_parar "o módulo não respondeu em 127.0.0.1:8080 em $ESPERA_S s (última resposta '$resposta')"
    sleep 1
  done
}

conferir_sem_ipv6() {
  # A trava não tem ip6tables: de dentro do contêiner, o IPv6 tem de estar desligado (all e default
  # valendo 1) e nenhuma interface pode ter endereço IPv6, nem o fe80:: de enlace local. A raiz vai
  # por argumento (/ no contêiner), para os testes rodarem este mesmo código numa raiz falsa.
  local resultado
  resultado="$(timeout 30 docker exec "$CONTEINER" python -I -c '
import sys
from pathlib import Path

raiz = Path(sys.argv[1])
desligado = all((raiz / "proc/sys/net/ipv6/conf" / nome / "disable_ipv6").read_text().strip() == "1"
                for nome in ("all", "default"))
enderecos = raiz / "proc/net/if_inet6"
sem_endereco = not enderecos.exists() or not enderecos.read_text().split()
print("SEM IPV6" if desligado and sem_endereco else "COM IPV6")
' / 2>/dev/null)"
  [ "$resultado" = "SEM IPV6" ] \
    || tirar_e_parar "o contêiner tem IPv6 ligado ou com endereço, ou a conferência falhou ('$resultado'); a trava não cobre IPv6"
  echo "IPv6 desligado dentro do contêiner, sem endereço IPv6"
}

conferir_sem_metadados() {
  # O efeito da trava, de dentro do contêiner: uma conexão TCP a 169.254.169.254:80 não pode passar
  # (prazo de 3 s). Alvo e porta vão por argumento, para os testes rodarem este mesmo código.
  local resultado
  resultado="$(timeout 20 docker exec "$CONTEINER" python -I -c '
import socket
import sys

try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=3).close()
except OSError:
    print("BARRADO")
else:
    print("ALCANCOU")
' "$METADADOS" 80 2>/dev/null)"
  [ "$resultado" = "BARRADO" ] \
    || tirar_e_parar "de dentro do contêiner, $METADADOS:80 não ficou barrado ('$resultado'); a trava de saída não vale"
  echo "de dentro do contêiner, $METADADOS:80 não responde"
}

conferir_sem_dns() {
  # De dentro do contêiner, um nome de fora não resolve: a pergunta vai para a ponte e a entrada descarta.
  local resultado
  resultado="$(timeout 60 docker exec "$CONTEINER" python -I -c '
import socket
try:
    socket.getaddrinfo("storage.googleapis.com", 443, type=socket.SOCK_STREAM)
except OSError:
    print("SEM DNS")
else:
    print("RESOLVEU")
' 2>/dev/null)"
  [ "$resultado" = "SEM DNS" ] \
    || tirar_e_parar "o contêiner resolveu um nome de fora, ou a conferência falhou ('$resultado'); a trava pede sem DNS"
  echo "o contêiner não resolve nomes de fora"
}

principal() {
  local programa variavel
  trap ao_sair EXIT
  trap 'exit 1' HUP INT TERM
  [ $# -eq 0 ] || parar "uso: IMAGEM_TAR=... IMAGEM_JSON=... CAIXA_IP=... LEITURA_IP=... SEGREDOS=... [DADOS=...] bash ia/modulo/instalar.sh"
  [ "$(id -u)" = 0 ] || parar "o instalar.sh roda como root"
  for programa in docker iptables curl python3 sha256sum stat realpath install find timeout awk sed grep; do
    command -v "$programa" >/dev/null 2>&1 || parar "falta o programa $programa"
  done

  echo "== variáveis"
  for variavel in IMAGEM_TAR IMAGEM_JSON CAIXA_IP LEITURA_IP SEGREDOS; do
    [ -n "${!variavel:-}" ] || parar "falta a variável $variavel"
  done
  DADOS="${DADOS:-$DADOS_PADRAO}"
  ipv4_interno "$CAIXA_IP" \
    || parar "CAIXA_IP tem de ser um IPv4 literal da rede interna, fora de $FAIXA: '$CAIXA_IP'"
  ipv4_interno "$LEITURA_IP" \
    || parar "LEITURA_IP tem de ser um IPv4 literal da rede interna, fora de $FAIXA: '$LEITURA_IP'"
  caminho_valido "$SEGREDOS" || parar "SEGREDOS tem de ser um caminho absoluto simples: '$SEGREDOS'"
  caminho_valido "$DADOS" || parar "DADOS tem de ser um caminho absoluto simples: '$DADOS'"
  echo "caixa http://$CAIXA_IP:8090, leitura http://$LEITURA_IP:8100"

  echo "== segredos e dados"
  SEGREDOS_REAL="$(realpath -e -- "$SEGREDOS" 2>/dev/null)" || parar "SEGREDOS ($SEGREDOS) não existe"
  caminho_valido "$SEGREDOS_REAL" || parar "SEGREDOS resolve para um caminho fora da forma: '$SEGREDOS_REAL'"
  conferir_segredos "$SEGREDOS_REAL"
  DADOS_REAL="$(realpath -m -- "$DADOS" 2>/dev/null)" || parar "não resolvi DADOS ($DADOS)"
  separados "$DADOS_REAL" "$SEGREDOS_REAL"
  preparar_dados "$DADOS_REAL"
  DADOS_REAL="$(realpath -e -- "$DADOS_REAL" 2>/dev/null)" || parar "DADOS ($DADOS) não existe"
  caminho_valido "$DADOS_REAL" || parar "DADOS resolve para um caminho fora da forma: '$DADOS_REAL'"
  separados "$DADOS_REAL" "$SEGREDOS_REAL"
  echo "DADOS em $DADOS_REAL (usuário $USUARIO, 0700), fora de SEGREDOS"

  echo "== imagem"
  conferir_imagem

  echo "== contêiner anterior"
  tirar_conteiner_anterior

  echo "== rede"
  conferir_rede

  echo "== trava de saída"
  aplicar_trava "$CAIXA_IP" "$LEITURA_IP"
  conferir_trava "$CAIXA_IP" "$LEITURA_IP"
  iptables -w -S "$CADEIA_SAIDA"
  iptables -w -S "$CADEIA_ENTRADA"

  echo "== contêiner"
  # Daqui em diante o contêiner pode existir (até um docker run que falha o deixa criado): qualquer
  # saída antes da marca de sucesso o tira (ao_sair).
  CONTEINER_CRIADO=1
  rodar_conteiner
  conferir_conteiner
  esperar_porta
  conferir_sem_ipv6
  conferir_sem_metadados
  conferir_sem_dns
  TERMINOU=1
  echo "MODULO INSTALADO imagem=$IMAGEM_ID"
}

# Roda quando executado; carregado com "." (pelos testes), só define as funções.
if ! (return 0 2>/dev/null); then
  principal "$@"
fi
