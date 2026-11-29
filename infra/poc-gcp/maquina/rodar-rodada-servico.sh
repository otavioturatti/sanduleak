#!/bin/bash
# Roda uma rodada de leitura pelo serviço de leitura, na máquina com placa (Tarefa 10 do
# plano da leitura, 23/11/2026).
#
# O caminho é o do produto: a caixa já transformou cada laudo em pontos crus e gravou os
# quadros em quadros/<lote>/<dpi>/ no depósito. Aqui, o serviço de leitura (o mesmo do
# produto, em contêiner, sem nenhuma variável de teste) lê cada página pelo vLLM local, e o
# cliente das rodadas (poc/testes/maquina/ler_pelo_servico.py, de dentro do codigo.tar)
# grava o registro com as chaves do ler_laudos.py, para os medidores de sempre e para o
# oráculo de paridade.
#
# A máquina com placa nunca recebe PDF, nem em teste: a rodada para se achar qualquer .pdf em
# /dados ou /opt/poc, não traz nada da pasta de laudos do depósito e não instala conversor de
# PDF. Ela também nunca usa o NAT da faixa de preparo: a rodada para se a máquina sair para a
# internet.
#
# Roda como tarefa do laço (root). Recebe por variáveis de ambiente (as tarefas saem do
# gerar-tarefas-leitura.sh):
#   RODADA          identificador, R-AAAAMMDD-NNN
#   LOTE            lote registrado, L-AAAAMMDD-NN
#   DPI             150 ou 200: a pasta quadros/<lote>/<dpi>/ que a caixa gravou
#   MODELO          Qwen/Qwen3.5-4B, o único que o serviço chama
#   PARALELO        páginas ao mesmo tempo (16)
#   CONTEXTO        max-model-len do vLLM (16384)
#   REINICIAR       1 para subir o vLLM do zero mesmo com a mesma configuração
#   VERSAO_LEITURA  versão do código e da imagem do serviço (0.1.0)
#   PRECO, FONTE_PRECO  preço por hora da máquina e de onde veio
#   OBSERVACAO      o que a rodada mede
#
# Passos, nesta ordem:
#   1. para se houver .pdf em /dados ou /opt/poc, se faltar ou estiver fora da forma alguma
#      variável, se a máquina sair para a internet ou se a rodada já existir (no depósito ou
#      nesta máquina);
#   2. baixa e confere codigo/leitura/<versão>/codigo.tar (pelo .sha256) e
#      codigo/ler_laudos_v3.py (pelo SHA-256 fixado em SHA_LEITOR, o leitor das
#      R-20261121-340 a 342); baixa só os .quadros e o manifesto.json de quadros/<lote>/<dpi>/;
#   3. sobe o vLLM como o rodar-rodada-v3.sh (as linhas 60 a 118 de lá, sem mudança: imagem e
#      pesos do depósito, -p 127.0.0.1:8000:8000, HF_HUB_OFFLINE=1, a mesma assinatura,
#      REINICIAR, aquecimento) e confere com ss que a porta 8000 só escuta em 127.0.0.1;
#   4. carrega a imagem leitura:<versão> de artefatos/conteineres/, se não estiver no disco, e
#      para se o identificador não for o de leitura-<versão>.json ou se a imagem tiver sido
#      montada de outro codigo.tar;
#   5. gera o código de acesso na própria máquina, só em memória, em /run/leitura-codigo/ (pasta
#      0700 de root no tmpfs do /run, arquivo 0600 do usuário 65534): nunca no depósito, nunca
#      em argumento, nunca em variável de contêiner, e nunca em /dev/shm, porque o vLLM sobe com
#      --ipc=host (a linha do v3, sem mudança) e enxerga o /dev/shm do hospedeiro (decisão R32);
#      depois confere de dentro do vLLM (docker exec, pelo nome e pelo inode do arquivo, sem
#      levar o código para lá) que ele não enxerga o arquivo em /dev/shm nem em /run;
#   6. sobe o contêiner leitura (rede do hospedeiro, sistema só de leitura, sem capacidades,
#      usuário 65534), o único que recebe o arquivo, montado como arquivo e só leitura; espera
#      /saude por até 60 s e confere com ss que a porta 8100 só escuta no endereço interno;
#   7. roda o cliente das rodadas, com a saída num arquivo;
#   8. confere que o código de acesso não aparece na saída do cliente, no log do serviço nem no
#      registro (o grep que não consegue ler conta como falha) e só então imprime e envia
#      rodadas/<rodada>/servico.log (o docker logs do serviço, só números e motivos) e
#      rodadas/<rodada>/rodada.json. Não sobrescreve rodada existente.
# Tudo o que a tarefa imprime vai para o depósito pelo laço (saidas/<fila>/): nada que possa
# conter o código é impresso antes de conferido. Ao sair, por qualquer motivo, apaga a pasta do
# código e o contêiner leitura (o vLLM fica de pé para a próxima rodada). Toda parada imprime
# "PARADO: <motivo>" (ou o "FALHOU" do vLLM) e o lembrete do NAT; o sucesso termina com
# "RODADA FEITA <rodada>".
set -uo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
DEPOSITO="gs://sanduleak-exemplo-poc"
ARTEFATOS="$DEPOSITO/artefatos"
SHA_LEITOR="17cc87e36e471fb280f65e9c77f775901e350570a793feaa97b7d0230a118dc7"
CODIGO_PASTA="/run/leitura-codigo"
CODIGO_ARQUIVO="$CODIGO_PASTA/codigo-de-acesso"
PASTAS_SEM_PDF=(/dados /opt/poc)

sem_pdf() {
  # Para se houver qualquer .pdf (maiúsculas também) nas pastas desta máquina.
  local onde=() pasta achado
  for pasta in "${PASTAS_SEM_PDF[@]}"; do
    [ -d "$pasta" ] && onde+=("$pasta")
  done
  [ "${#onde[@]}" -gt 0 ] || return 0
  achado="$(find "${onde[@]}" \( -name '*.pdf' -o -iname '*.pdf' \) -print -quit)" \
    || parar "não consegui procurar PDF em ${onde[*]}"
  [ -z "$achado" ] || parar "há PDF nesta máquina ($achado); a máquina com placa nunca recebe PDF, nem em teste"
}

lembrete_nat() {
  echo "LEMBRETE para o coordenador: a máquina com placa roda sem NAT. Depois de qualquer parada, conferir que o NAT da faixa de preparo está desligado (o último comando que o gerar-tarefas-leitura.sh imprime) e apagar esta máquina se a fila não for continuar."
}

limpar() {
  local saida=$?
  rm -rf "$CODIGO_PASTA"
  docker rm -f leitura >/dev/null 2>&1
  if [ -e "$CODIGO_PASTA" ]; then
    echo "AVISO: não apaguei a pasta do código de acesso em /run"
  fi
  if [ "$saida" -ne 0 ]; then
    lembrete_nat
  fi
}

parar() {
  echo "PARADO: $*"
  exit 1
}

sem_codigo() {
  # Para se o código de acesso aparecer em algum dos arquivos. O grep que devolve 2 (arquivo
  # que não se lê) é falha, não "não achou".
  local arquivo estado
  [ -s "$CODIGO_ARQUIVO" ] || parar "o arquivo do código de acesso sumiu ou está vazio; nada foi impresso nem enviado"
  for arquivo in "$@"; do
    grep -qF -f "$CODIGO_ARQUIVO" -- "$arquivo" 2>/dev/null
    estado=$?
    case "$estado" in
      1) ;;
      0) parar "o código de acesso apareceu em $(basename "$arquivo"); nada foi impresso nem enviado" ;;
      *) parar "não consegui conferir $(basename "$arquivo") (grep saiu com $estado); nada foi impresso nem enviado" ;;
    esac
  done
}

trap limpar EXIT
trap 'exit 1' HUP INT TERM

echo "== início $(date -u +%H:%M:%S), rodada ${RODADA:-?}, lote ${LOTE:-?}, ${DPI:-?} pontos por polegada"
sem_pdf
echo "nenhum PDF em ${PASTAS_SEM_PDF[*]}"

for variavel in RODADA LOTE DPI MODELO PARALELO VERSAO_LEITURA PRECO FONTE_PRECO OBSERVACAO; do
  [ -n "${!variavel:-}" ] || parar "falta a variável $variavel"
done
CONTEXTO="${CONTEXTO:-16384}"
REINICIAR="${REINICIAR:-0}"
[[ "$RODADA" =~ ^R-[0-9]{8}-[0-9]{3}$ ]] || parar "RODADA fora do formato R-AAAAMMDD-NNN: '$RODADA'"
[[ "$LOTE" =~ ^L-[0-9]{8}-[0-9]{2}$ ]] || parar "LOTE fora do formato L-AAAAMMDD-NN: '$LOTE'"
[ "$DPI" = 150 ] || [ "$DPI" = 200 ] || parar "DPI tem de ser 150 ou 200: '$DPI'"
[ "$MODELO" = "Qwen/Qwen3.5-4B" ] || parar "o serviço de leitura chama só o Qwen/Qwen3.5-4B: '$MODELO'"
[[ "$PARALELO" =~ ^[0-9]{1,2}$ ]] && [ "$PARALELO" -ge 1 ] && [ "$PARALELO" -le 32 ] \
  || parar "PARALELO tem de ser de 1 a 32 (o serviço atende até 32 páginas em curso): '$PARALELO'"
[[ "$CONTEXTO" =~ ^[0-9]{3,6}$ ]] || parar "CONTEXTO fora da forma: '$CONTEXTO'"
[ "$REINICIAR" = 0 ] || [ "$REINICIAR" = 1 ] || parar "REINICIAR tem de ser 0 ou 1: '$REINICIAR'"
[[ "$VERSAO_LEITURA" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || parar "VERSAO_LEITURA fora do formato N.N.N: '$VERSAO_LEITURA'"
[[ "$PRECO" =~ ^[0-9]+(\.[0-9]+)?$ ]] || parar "PRECO fora da forma: '$PRECO'"
for programa in docker gcloud python3 curl ss sha256sum tar find hostname awk chown stat; do
  command -v "$programa" >/dev/null 2>&1 || parar "falta o programa $programa"
done

echo "== sem saída para a internet"
resposta="$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 5 --max-time 10 https://pypi.org/simple/ 2>/dev/null)"
case "$resposta" in
  ""|000) echo "sem saída para a internet, como deve ser" ;;
  *) parar "esta máquina sai para a internet (HTTP $resposta): o NAT da faixa de preparo está ligado? A máquina das rodadas nunca usa o NAT" ;;
esac

echo "== não sobrescreve"
SAIDA_LOCAL="/dados/saida/$RODADA.json"
LOG_LOCAL="/dados/saida/$RODADA.servico.log"
rodada_existe() {
  # Verdadeiro se rodadas/<rodada>/ já existe no depósito. Para se não conseguir listar rodadas/.
  local listagem
  listagem="$(gcloud storage ls "$DEPOSITO/rodadas/" 2>/dev/null)" || parar "não consegui listar rodadas/ no depósito"
  printf '%s\n' "$listagem" | grep -qxF "$DEPOSITO/rodadas/$RODADA/"
}
rodada_existe && parar "rodadas/$RODADA/ já existe no depósito; uma rodada não sobrescreve outra"
[ -e "$SAIDA_LOCAL" ] && parar "$SAIDA_LOCAL já existe nesta máquina; uma rodada não sobrescreve outra"
echo "rodadas/$RODADA/ não existe no depósito"

echo "== código"
DIR_CODIGO="/dados/leitura/$VERSAO_LEITURA"
mkdir -p /dados/codigo /dados/saida /dados/hf || parar "não criei as pastas em /dados"
rm -rf "$DIR_CODIGO"
mkdir -p "$DIR_CODIGO/pacote" || parar "não criei $DIR_CODIGO"
gcloud storage cp "$DEPOSITO/codigo/leitura/$VERSAO_LEITURA/codigo.tar" \
  "$DEPOSITO/codigo/leitura/$VERSAO_LEITURA/codigo.tar.sha256" "$DIR_CODIGO/" >/dev/null 2>&1 \
  || parar "não trouxe codigo.tar e codigo.tar.sha256 de codigo/leitura/$VERSAO_LEITURA/"
ESPERADO="$(awk 'NR == 1 {print $1}' "$DIR_CODIGO/codigo.tar.sha256" | tr -d '\r')"
[[ "$ESPERADO" =~ ^[0-9a-f]{64}$ ]] || parar "codigo.tar.sha256 sem impressão válida"
CODIGO_SHA="$(sha256sum < "$DIR_CODIGO/codigo.tar" | awk '{print $1}')"
[ "$CODIGO_SHA" = "$ESPERADO" ] || parar "codigo.tar não bate com o .sha256: esperado $ESPERADO, obtido $CODIGO_SHA"
tar -xf - -C "$DIR_CODIGO/pacote" --no-same-owner --no-same-permissions < "$DIR_CODIGO/codigo.tar" \
  || parar "não abri codigo.tar"
CLIENTE="$DIR_CODIGO/pacote/poc/testes/maquina/ler_pelo_servico.py"
[ -f "$CLIENTE" ] || parar "codigo.tar sem poc/testes/maquina/ler_pelo_servico.py"
echo "codigo.tar sha256 $CODIGO_SHA (bate com o .sha256)"
LEITOR=/dados/codigo/ler_laudos_v3.py
rm -f "$LEITOR"
gcloud storage cp "$DEPOSITO/codigo/ler_laudos_v3.py" "$LEITOR" >/dev/null 2>&1 || parar "não trouxe codigo/ler_laudos_v3.py"
LEITOR_SHA="$(sha256sum < "$LEITOR" | awk '{print $1}')"
[ "$LEITOR_SHA" = "$SHA_LEITOR" ] || parar "codigo/ler_laudos_v3.py não bate: esperado $SHA_LEITOR, obtido $LEITOR_SHA"
echo "ler_laudos_v3.py sha256 $LEITOR_SHA (o das R-20261121-340 a 342)"

echo "== quadros"
ORIGEM_QUADROS="$DEPOSITO/quadros/$LOTE/$DPI/"
PASTA_QUADROS="/dados/quadros/$LOTE/$DPI"
LISTA_QUADROS="$(gcloud storage ls "$ORIGEM_QUADROS" 2>/dev/null)" \
  || parar "não achei quadros/$LOTE/$DPI/ no depósito (a caixa gravou os quadros deste lote?)"
if printf '%s\n' "$LISTA_QUADROS" | grep -qi '\.pdf$'; then
  parar "há PDF em quadros/$LOTE/$DPI/ no depósito; a máquina com placa nunca recebe PDF"
fi
printf '%s\n' "$LISTA_QUADROS" | grep -qxF "${ORIGEM_QUADROS}manifesto.json" \
  || parar "quadros/$LOTE/$DPI/ sem manifesto.json"
rm -rf "$PASTA_QUADROS"
mkdir -p "$PASTA_QUADROS" || parar "não criei $PASTA_QUADROS"
gcloud storage cp "${ORIGEM_QUADROS}manifesto.json" "${ORIGEM_QUADROS}*.quadros" "$PASTA_QUADROS/" >/dev/null 2>&1 \
  || parar "não trouxe o manifesto.json e os .quadros de quadros/$LOTE/$DPI/"
echo "quadros: $(find "$PASTA_QUADROS" -name '*.quadros' | wc -l) arquivos .quadros e o manifesto.json, $(du -sh "$PASTA_QUADROS" | cut -f1)"
sem_pdf

echo "== vLLM $(date -u +%H:%M:%S)"
# O trecho abaixo é o do rodar-rodada-v3.sh (linhas 60 a 118), sem mudança, com o servidor
# vLLM, quente, e os mesmos valores padrão das rodadas registradas.
SERVIDOR="vllm"
FRIO="0"
IMAGEM_VLLM="vllm/vllm-openai:latest"
MEMORIA_VLLM="0.90"
PESOS_TAR="pesos/hf-hub.tar"
CACHE_HF="/dados/hf"
ARGS=""
assinatura_de() { docker inspect "$1" --format '{{index .Config.Labels "poc.assinatura"}}' 2>/dev/null; }
de_pe() { [ -n "$(docker ps -q -f "name=^$1$")" ]; }
pode_reaproveitar() { [ "$FRIO" != "1" ] && [ "${REINICIAR:-0}" != "1" ] && de_pe "$1" && [ "$(assinatura_de "$1")" = "$2" ]; }

if [ "$SERVIDOR" = "vllm" ]; then
  # Receita: https://recipes.vllm.ai/Qwen/Qwen3.5-4B (lida em 19/11/2026).
  ASSINATURA="vllm|$IMAGEM_VLLM|$MODELO|$CONTEXTO|$MEMORIA_VLLM"
  docker rm -f ollama >/dev/null 2>&1
  if pode_reaproveitar vllm "$ASSINATURA" && curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1; then
    echo "servidor reaproveitado (mesma configuração, já de pé)"
    ARGS="--servidor vllm"
  else
    docker rm -f vllm >/dev/null 2>&1
    # A máquina é descartável: se a imagem do servidor ou os pesos não estiverem
    # no disco, vêm do nosso depósito, e não da internet.
    if [ -z "$(docker images -q "$IMAGEM_VLLM" 2>/dev/null)" ]; then
      echo "imagem do vLLM fora do disco: trazendo do depósito $(date -u +%H:%M:%S)"
      gcloud storage cat "$ARTEFATOS/conteineres/vllm-openai.tar" | docker load | tail -1
    fi
    PASTA_PESOS="models--$(echo "$MODELO" | sed 's#/#--#g')"
    if [ ! -d "$CACHE_HF/hub/$PASTA_PESOS" ]; then
      echo "pesos de $MODELO fora do disco: trazendo do depósito $(date -u +%H:%M:%S)"
      mkdir -p "$CACHE_HF"
      gcloud storage cat "$ARTEFATOS/$PESOS_TAR" | tar -C "$CACHE_HF" -xf -
      echo "pesos no disco $(date -u +%H:%M:%S)"
    fi
    # Sem internet: os pesos já estão no disco e o servidor não consulta o repositório.
    inicio=$(date +%s.%N)
    docker run -d --gpus all --ipc=host -p 127.0.0.1:8000:8000 \
      -v "$CACHE_HF":/root/.cache/huggingface \
      -e HF_HUB_OFFLINE=1 -e VLLM_USE_RUST_FRONTEND=1 \
      --label "poc.assinatura=$ASSINATURA" \
      --name vllm "$IMAGEM_VLLM" "$MODELO" \
      --trust-remote-code --reasoning-parser qwen3 \
      --max-model-len "$CONTEXTO" --gpu-memory-utilization "$MEMORIA_VLLM" \
      --default-chat-template-kwargs '{"enable_thinking": false}' >/dev/null
    pronto=0
    for i in $(seq 1 900); do
      if curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1; then pronto=1; break; fi
      if ! de_pe vllm; then break; fi
      sleep 1
    done
    CARGA=$(awk -v a="$inicio" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}')
    if [ "$pronto" != "1" ]; then
      echo "FALHOU: o vLLM não ficou pronto em ${CARGA}s. Fim do registro do contêiner:"
      docker logs --tail 60 vllm 2>&1
      exit 1
    fi
    echo "vllm pronto em ${CARGA}s"
    ARGS="--servidor vllm --carga-servidor-s $CARGA"
    if [ "$FRIO" = "1" ]; then
      ARGS="$ARGS --frio"
    else
      # Aquece com um pedido mínimo, para a rodada medir só o cenário quente.
      curl -s http://127.0.0.1:8000/v1/chat/completions -H "Content-Type: application/json" \
        -d "{\"model\":\"$MODELO\",\"messages\":[{\"role\":\"user\",\"content\":\"oi\"}],\"max_tokens\":1}" >/dev/null
      echo "modelo aquecido"
    fi
  fi
fi

echo "== vLLM só em 127.0.0.1"
ESCUTA_MODELO="$(ss -ltnH 'sport = :8000' | awk '{print $4}')" || parar "o ss falhou na porta 8000"
ESCUTA_MODELO="$(printf '%s\n' "$ESCUTA_MODELO" | sed '/^[[:space:]]*$/d')"
[ -n "$ESCUTA_MODELO" ] || parar "ninguém escuta na porta 8000 (o docker-proxy do vLLM não aparece no ss)"
FORA="$(printf '%s\n' "$ESCUTA_MODELO" | grep -vxF '127.0.0.1:8000')"
[ -z "$FORA" ] || parar "a porta 8000 escuta fora de 127.0.0.1: $(printf '%s' "$FORA" | tr '\n' ' ')"
echo "porta 8000: só 127.0.0.1:8000"

echo "== imagem do serviço de leitura"
IMAGEM_LEITURA="leitura:$VERSAO_LEITURA"
REGISTRO_IMAGEM="$DIR_CODIGO/leitura-$VERSAO_LEITURA.json"
gcloud storage cp "$ARTEFATOS/conteineres/leitura-$VERSAO_LEITURA.json" "$REGISTRO_IMAGEM" >/dev/null 2>&1 \
  || parar "não trouxe artefatos/conteineres/leitura-$VERSAO_LEITURA.json (a tarefa de montar a imagem rodou?)"
VALORES="$(python3 -c '
import json, sys
registro = json.load(open(sys.argv[1], encoding="utf-8"))
for chave in ("imagem_id", "codigo_sha256", "tar_sha256"):
    print(registro[chave])
' "$REGISTRO_IMAGEM")" || parar "leitura-$VERSAO_LEITURA.json sem imagem_id, codigo_sha256 e tar_sha256"
IMAGEM_ID_ESPERADA="$(printf '%s\n' "$VALORES" | sed -n 1p)"
CODIGO_DA_IMAGEM="$(printf '%s\n' "$VALORES" | sed -n 2p)"
TAR_SHA_ESPERADO="$(printf '%s\n' "$VALORES" | sed -n 3p)"
[[ "$IMAGEM_ID_ESPERADA" =~ ^sha256:[0-9a-f]{64}$ ]] || parar "imagem_id fora da forma no registro da imagem"
[[ "$TAR_SHA_ESPERADO" =~ ^[0-9a-f]{64}$ ]] || parar "tar_sha256 fora da forma no registro da imagem"
[ "$CODIGO_DA_IMAGEM" = "$CODIGO_SHA" ] \
  || parar "a imagem foi montada de outro codigo.tar ($CODIGO_DA_IMAGEM); o cliente desta rodada é do $CODIGO_SHA"
if [ -z "$(docker images -q "$IMAGEM_LEITURA" 2>/dev/null)" ]; then
  echo "imagem $IMAGEM_LEITURA fora do disco: trazendo do depósito $(date -u +%H:%M:%S)"
  gcloud storage cp "$ARTEFATOS/conteineres/leitura-$VERSAO_LEITURA.tar" "$DIR_CODIGO/imagem.tar" >/dev/null 2>&1 \
    || parar "não trouxe artefatos/conteineres/leitura-$VERSAO_LEITURA.tar"
  TAR_SHA="$(sha256sum < "$DIR_CODIGO/imagem.tar" | awk '{print $1}')"
  [ "$TAR_SHA" = "$TAR_SHA_ESPERADO" ] \
    || parar "leitura-$VERSAO_LEITURA.tar não bate com o registro: esperado $TAR_SHA_ESPERADO, obtido $TAR_SHA"
  docker load -i "$DIR_CODIGO/imagem.tar" >/dev/null || parar "o docker load de leitura-$VERSAO_LEITURA.tar falhou"
  rm -f "$DIR_CODIGO/imagem.tar"
fi
IMAGEM_ID="$(docker image inspect "$IMAGEM_LEITURA" --format '{{.Id}}' 2>/dev/null)"
[ "$IMAGEM_ID" = "$IMAGEM_ID_ESPERADA" ] \
  || parar "a imagem $IMAGEM_LEITURA no disco ($IMAGEM_ID) não é a do registro ($IMAGEM_ID_ESPERADA)"
echo "imagem $IMAGEM_LEITURA id=$IMAGEM_ID (a do registro, montada deste codigo.tar)"

echo "== código de acesso"
# Nasce aqui, só em memória (o /run é tmpfs), numa pasta 0700 de root, e só o caminho do arquivo
# circula: nem o depósito, nem a linha de comando, nem o docker inspect veem o código. Fora do
# /dev/shm, que o vLLM (--ipc=host) enxerga. O trap do começo apaga a pasta ao sair.
umask 077
rm -rf "$CODIGO_PASTA"
mkdir -m 0700 "$CODIGO_PASTA" || parar "não criei a pasta do código de acesso em /run"
TIPO_PASTA="$(stat -f -c %T "$CODIGO_PASTA" 2>/dev/null)"
[ "$TIPO_PASTA" = tmpfs ] || parar "a pasta do código de acesso não fica em memória (tipo '$TIPO_PASTA', esperado tmpfs)"
python3 -c 'import secrets; print(secrets.token_urlsafe(48), end="")' > "$CODIGO_ARQUIVO" \
  || parar "não gerei o código de acesso"
chown 65534:65534 "$CODIGO_ARQUIVO" || parar "não passei o arquivo do código para o usuário 65534"
chmod 0600 "$CODIGO_ARQUIVO" || parar "não pus a permissão 0600 no arquivo do código"
TAMANHO="$(wc -c < "$CODIGO_ARQUIVO")"
[ "$((TAMANHO))" -eq 64 ] && grep -qxE '[A-Za-z0-9_-]{64}' "$CODIGO_ARQUIVO" \
  || parar "o código de acesso gerado não tem 64 caracteres do alfabeto permitido"
echo "código de acesso gerado nesta máquina, só em memória (pasta 0700 de root, arquivo 0600 do usuário 65534)"

echo "== o vLLM não enxerga o código"
# De dentro do vLLM, procura em /dev/shm e /run o arquivo pelo nome (o da pasta e o do arquivo)
# e pelo inode (o mesmo dispositivo e o mesmo número do arquivo daqui). Só vão para lá nomes e
# números: o código não entra no contêiner do vLLM, nem por argumento nem pela entrada.
DISPOSITIVO_CODIGO="$(stat -c %d "$CODIGO_ARQUIVO")" && INODE_CODIGO="$(stat -c %i "$CODIGO_ARQUIVO")" \
  || parar "não li o dispositivo e o inode do arquivo do código"
DENTRO_DO_VLLM="$(docker exec vllm find /dev/shm /run \( -name 'leitura-codigo*' -o -name 'codigo-de-acesso*' \
  -o -inum "$INODE_CODIGO" \) -printf '%D %i %p\n' 2>/dev/null)" \
  || parar "não consegui conferir de dentro do vLLM se ele enxerga o código (o docker exec vllm find saiu com erro)"
VISTOS="$(printf '%s\n' "$DENTRO_DO_VLLM" | awk -v d="$DISPOSITIVO_CODIGO" -v i="$INODE_CODIGO" '
  NF >= 3 {
    caminho = $0; sub(/^[^ ]+ [^ ]+ /, "", caminho)
    nome = caminho; sub(/.*\//, "", nome)
    if (nome ~ /^(leitura-codigo|codigo-de-acesso)/ || ($1 == d && $2 == i)) print caminho
  }')"
[ -z "$VISTOS" ] \
  || parar "o vLLM enxerga o arquivo do código de acesso ($(printf '%s' "$VISTOS" | tr '\n' ' ')); a rodada não segue"
echo "o vLLM não enxerga o código em /dev/shm nem em /run (nem pelo nome nem pelo inode)"

echo "== serviço de leitura"
IP="$(hostname -I | awk '{print $1}')"
# A sub-preparo de toda região fica em 10.10.0.0/16 (tofu/rede.tf e regioes_extras); o cliente
# das rodadas também só aceita essa faixa.
python3 -c '
import ipaddress, sys
ip = ipaddress.ip_address(sys.argv[1])
sys.exit(0 if ip.version == 4 and ip in ipaddress.ip_network("10.10.0.0/16") else 1)
' "$IP" 2>/dev/null || parar "o primeiro endereço da máquina não é um IPv4 da rede do projeto (10.10.0.0/16): '$IP'"
docker rm -f leitura >/dev/null 2>&1
docker run -d --name leitura --network host --read-only --cap-drop ALL --security-opt no-new-privileges \
  --user 65534:65534 --memory 8g --pids-limit 256 -v "$CODIGO_ARQUIVO":/run/segredos/codigo:ro \
  -e LEITURA_ENDERECO="$IP" -e LEITURA_PORTA=8100 -e LEITURA_CODIGO_ARQUIVO=/run/segredos/codigo \
  -e LEITURA_TETO_MODELO=16 "leitura:$VERSAO_LEITURA" >/dev/null || parar "o docker run do serviço de leitura falhou"
pronto=0
for i in $(seq 1 60); do
  if [ "$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' --max-time 2 "http://$IP:8100/saude")" = 200 ]; then
    pronto=1
    break
  fi
  [ -n "$(docker ps -q -f "name=^leitura$")" ] || break
  sleep 1
done
if [ "$pronto" != 1 ]; then
  LOG_FALHA="/dados/saida/$RODADA.servico-falha.log"
  docker logs --tail 30 leitura > "$LOG_FALHA" 2>&1
  sem_codigo "$LOG_FALHA"
  echo "fim do registro do serviço (só números e motivos, conferido sem o código):"
  cat "$LOG_FALHA"
  parar "o serviço de leitura não respondeu 200 em /saude em 60 s"
fi
echo "serviço pronto em http://$IP:8100 (/saude 200)"
ESCUTA_LEITURA="$(ss -ltnH 'sport = :8100' | awk '{print $4}')" || parar "o ss falhou na porta 8100"
ESCUTA_LEITURA="$(printf '%s\n' "$ESCUTA_LEITURA" | sed '/^[[:space:]]*$/d')"
[ -n "$ESCUTA_LEITURA" ] || parar "ninguém escuta na porta 8100"
FORA="$(printf '%s\n' "$ESCUTA_LEITURA" | grep -vxF "$IP:8100")"
[ -z "$FORA" ] || parar "a porta 8100 escuta fora de $IP: $(printf '%s' "$FORA" | tr '\n' ' ')"
echo "porta 8100: só $IP:8100"
# Os dois identificadores saem do mesmo comando (docker image inspect): com a loja containerd do
# Docker 29, o que o contêiner mostra pode ser outra forma do identificador da mesma imagem.
IMAGEM_DO_CONTEINER="$(docker inspect leitura --format '{{.Image}}')" || parar "não li a imagem do contêiner leitura"
IMAGEM_SERVICO="$(docker image inspect "$IMAGEM_DO_CONTEINER" --format '{{.Id}}' 2>/dev/null)"
[ -n "$IMAGEM_SERVICO" ] && [ "$IMAGEM_SERVICO" = "$IMAGEM_ID" ] \
  || parar "o contêiner leitura não roda a imagem conferida ($IMAGEM_DO_CONTEINER)"

echo "== rodada $(date -u +%H:%M:%S)"
sem_pdf
SAIDA_CLIENTE="/dados/saida/$RODADA.cliente.txt"
python3 -I -B "$CLIENTE" --rodada "$RODADA" --lote "$LOTE" --quadros "$PASTA_QUADROS" --dpi "$DPI" \
  --servico "http://$IP:8100" --codigo-arquivo "$CODIGO_ARQUIVO" --modelo "$MODELO" --paralelo "$PARALELO" \
  --preco-hora "$PRECO" --fonte-preco "$FONTE_PRECO" --observacao "$OBSERVACAO" \
  --imagem-servico "$IMAGEM_SERVICO" --leitor "$LEITOR" --saida "/dados/saida/$RODADA.json" > "$SAIDA_CLIENTE" 2>&1
CODIGO_CLIENTE=$?
docker logs leitura > "$LOG_LOCAL" 2>&1 || parar "não li o registro do serviço"
# Nada do cliente nem do serviço é impresso (e o que a tarefa imprime vai para o depósito pelo
# laço) antes de conferido.
sem_codigo "$SAIDA_CLIENTE" "$LOG_LOCAL"
echo "saída do cliente (conferida sem o código):"
cat "$SAIDA_CLIENTE"
if [ "$CODIGO_CLIENTE" -ne 0 ]; then
  echo "fim do registro do serviço (só números e motivos, conferido sem o código):"
  tail -n 30 "$LOG_LOCAL"
  parar "o cliente das rodadas saiu com $CODIGO_CLIENTE; nada foi enviado"
fi
[ -s "$SAIDA_LOCAL" ] || parar "o cliente não gravou $SAIDA_LOCAL"

echo "== envio $(date -u +%H:%M:%S)"
sem_codigo "$SAIDA_LOCAL" "$LOG_LOCAL"
rodada_existe && parar "rodadas/$RODADA/ apareceu no depósito durante a rodada; não sobrescrevo"
gcloud storage cp --no-clobber "$LOG_LOCAL" "$DEPOSITO/rodadas/$RODADA/servico.log" >/dev/null 2>&1 \
  || parar "não enviei rodadas/$RODADA/servico.log"
gcloud storage cp --no-clobber "$SAIDA_LOCAL" "$DEPOSITO/rodadas/$RODADA/rodada.json" >/dev/null 2>&1 \
  || parar "não enviei rodadas/$RODADA/rodada.json (o servico.log já foi; confira à mão antes de repetir)"
echo "registro enviado: rodadas/$RODADA/rodada.json e rodadas/$RODADA/servico.log"
echo "reaproveitamento informado pelo servidor: $(docker logs vllm 2>&1 | grep -o "Prefix cache hit rate: [0-9.]*%" | tail -1)"
echo "== fim $(date -u +%H:%M:%S)"
echo "RODADA FEITA $RODADA"
