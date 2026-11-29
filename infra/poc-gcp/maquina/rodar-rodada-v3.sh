#!/bin/bash
# Roda uma rodada de leitura na máquina com GPU, seguindo o protocolo de testes.
#
# Versão 3 (21/11/2026). Igual à versão 2, mais duas variáveis: PESOS_TAR e CACHE_HF,
# para cada modelo ter o próprio arquivo de pesos no depósito e a própria pasta no
# disco (o de 9B não vem junto com o de 4B). Sem elas, faz o mesmo que a versão 2.
#
# Versão 2 (19/11/2026). Muda três coisas em relação à primeira (rodar-rodada.sh,
# que fica guardada porque as rodadas R-20261119-01 a 12 usaram ela):
#   1. os laudos vêm da pasta do lote no depósito (entrada/<LOTE>/);
#   2. o servidor fica de pé entre rodadas com a mesma configuração, em vez de
#      subir do zero a cada uma. Só sobe de novo se a configuração mudar, se a
#      rodada medir partida a frio (FRIO=1) ou se REINICIAR=1;
#   3. os pesos vêm do depósito como a pasta hub inteira, porque os arquivos
#      grandes ficam fora da pasta do modelo.
#
# Reaproveitar o servidor só é honesto se as páginas forem novas para ele: o vLLM
# guarda o começo dos pedidos que já viu. Ao fim, a saída mostra a taxa de
# reaproveitamento que o próprio servidor informa.
#
# Recebe por variáveis de ambiente:
#   RODADA   identificador, por exemplo R-20261119-13
#   LOTE     identificador do lote registrado
#   SERVIDOR programa que serve o modelo: ollama (padrão) ou vllm
#   MODELO   nome do modelo no servidor (no vLLM, o nome do repositório dos pesos)
#   PARALELO quantas páginas ao mesmo tempo (1 = uma por vez)
#   FRIO     1 para medir a partida a frio na primeira página
#   PRECO, FONTE_PRECO  preço por hora da máquina e de onde veio
#   PEDIDO   versão do pedido ao modelo (v1 ou v2)
#   IMAGEM_VLLM  imagem do contêiner do vLLM (só com SERVIDOR=vllm)
#   MEMORIA_VLLM fração da memória da placa que o vLLM pode usar (só com SERVIDOR=vllm)
#   REINICIAR    1 para subir o servidor de novo mesmo com a mesma configuração
#   PESOS_TAR    arquivo de pesos no depósito, dentro de artefatos/ (padrão pesos/hf-hub.tar, o de 4B)
#   CACHE_HF     pasta dos pesos no disco (padrão /dados/hf)
#   LEITOR       programa leitor no depósito (padrão codigo/ler_laudos.py, o das rodadas de 19 e 21/11)
DEPOSITO="gs://sanduleak-exemplo-poc"
ARTEFATOS="$DEPOSITO/artefatos"
CONTEXTO="${CONTEXTO:-16384}"
SERVIDOR="${SERVIDOR:-ollama}"
IMAGEM_VLLM="${IMAGEM_VLLM:-vllm/vllm-openai:latest}"
MEMORIA_VLLM="${MEMORIA_VLLM:-0.90}"
PESOS_TAR="${PESOS_TAR:-pesos/hf-hub.tar}"
CACHE_HF="${CACHE_HF:-/dados/hf}"
LEITOR="${LEITOR:-codigo/ler_laudos.py}"
mkdir -p /dados/codigo /dados/entrada /dados/saida /dados/ollama /dados/hf
command -v pdftoppm >/dev/null 2>&1 || apt-get install -y -qq poppler-utils >/dev/null

gcloud storage cp "$DEPOSITO/$LEITOR" /dados/codigo/ler_laudos.py >/dev/null 2>&1
echo "leitor: $LEITOR"
rm -f /dados/entrada/*.pdf
ORIGEM="$DEPOSITO/entrada/$LOTE"
gcloud storage ls "$ORIGEM/*.pdf" >/dev/null 2>&1 || ORIGEM="$DEPOSITO/entrada"
gcloud storage cp "$ORIGEM/*.pdf" /dados/entrada/ >/dev/null 2>&1
echo "origem dos laudos: $ORIGEM"
echo "laudos: $(ls /dados/entrada/*.pdf | wc -l)"

# Só um servidor fica de pé por vez, para a placa inteira ser de quem está sendo
# medido. A etiqueta poc.assinatura diz com que configuração o servidor subiu.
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
else
  # No Ollama o paralelismo é configuração do servidor: mudou, sobe de novo.
  ASSINATURA="ollama|$PARALELO"
  docker rm -f vllm >/dev/null 2>&1
  if pode_reaproveitar ollama "$ASSINATURA"; then
    echo "servidor reaproveitado (mesma configuração, já de pé)"
  else
    docker rm -f ollama >/dev/null 2>&1
    docker run -d --gpus=all -v /dados/ollama:/root/.ollama -p 127.0.0.1:11434:11434 \
      -e OLLAMA_NUM_PARALLEL="$PARALELO" -e OLLAMA_KEEP_ALIVE=30m \
      --label "poc.assinatura=$ASSINATURA" --name ollama ollama/ollama >/dev/null
    for i in $(seq 1 30); do curl -s http://127.0.0.1:11434/api/version >/dev/null 2>&1 && break; sleep 1; done
  fi
  if [ "$FRIO" = "1" ]; then
    ARGS="--frio"
  else
    # Aquece o modelo com o mesmo tamanho de contexto, para a rodada medir só o cenário quente.
    curl -s http://127.0.0.1:11434/api/generate \
      -d "{\"model\":\"$MODELO\",\"prompt\":\"oi\",\"stream\":false,\"think\":false,\"options\":{\"num_ctx\":$CONTEXTO,\"num_predict\":1}}" >/dev/null
    echo "modelo aquecido"
  fi
fi

python3 /dados/codigo/ler_laudos.py --rodada "$RODADA" --lote "$LOTE" --modelo "$MODELO" \
  --paralelo "$PARALELO" --contexto "$CONTEXTO" --preco-hora "$PRECO" --fonte-preco "$FONTE_PRECO" \
  --observacao "$OBSERVACAO" --pedido "${PEDIDO:-v1}" $ARGS
gcloud storage cp "/dados/saida/$RODADA.json" "$DEPOSITO/rodadas/$RODADA/rodada.json" >/dev/null 2>&1 \
  && echo "registro enviado: rodadas/$RODADA/rodada.json"
if [ "$SERVIDOR" = "vllm" ]; then
  echo "reaproveitamento informado pelo servidor: $(docker logs vllm 2>&1 | grep -o "Prefix cache hit rate: [0-9.]*%" | tail -1)"
fi
