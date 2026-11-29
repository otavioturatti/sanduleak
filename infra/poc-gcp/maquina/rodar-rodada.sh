#!/bin/bash
# Roda uma rodada de leitura na máquina com GPU, seguindo o protocolo de testes.
#
# Recebe por variáveis de ambiente:
#   RODADA   identificador, por exemplo R-20261119-01
#   LOTE     identificador do lote registrado
#   SERVIDOR programa que serve o modelo: ollama (padrão) ou vllm
#   MODELO   nome do modelo no servidor (no vLLM, o nome do repositório dos pesos)
#   PARALELO quantas páginas ao mesmo tempo (1 = uma por vez)
#   FRIO     1 para medir a partida a frio na primeira página
#   PRECO, FONTE_PRECO  preço por hora da máquina e de onde veio
#   PEDIDO   versão do pedido ao modelo (v1 ou v2)
#   IMAGEM_VLLM  imagem do contêiner do vLLM (só com SERVIDOR=vllm)
#   MEMORIA_VLLM fração da memória da placa que o vLLM pode usar (só com SERVIDOR=vllm)
DEPOSITO="gs://sanduleak-exemplo-poc"
CONTEXTO="${CONTEXTO:-16384}"
SERVIDOR="${SERVIDOR:-ollama}"
IMAGEM_VLLM="${IMAGEM_VLLM:-vllm/vllm-openai:latest}"
MEMORIA_VLLM="${MEMORIA_VLLM:-0.90}"
mkdir -p /dados/codigo /dados/entrada /dados/saida /dados/ollama /dados/hf
command -v pdftoppm >/dev/null 2>&1 || apt-get install -y -qq poppler-utils >/dev/null

gcloud storage cp "$DEPOSITO/codigo/ler_laudos.py" /dados/codigo/ler_laudos.py >/dev/null 2>&1
rm -f /dados/entrada/*.pdf
gcloud storage cp "$DEPOSITO/entrada/*.pdf" /dados/entrada/ >/dev/null 2>&1
echo "laudos: $(ls /dados/entrada/*.pdf | wc -l)"

# O servidor sobe de novo a cada rodada, com a configuração escrita aqui.
# Só um servidor fica de pé por vez, para a placa inteira ser de quem está sendo medido.
docker rm -f ollama vllm >/dev/null 2>&1
ARGS=""

if [ "$SERVIDOR" = "vllm" ]; then
  # Receita: https://recipes.vllm.ai/Qwen/Qwen3.5-4B (lida em 19/11/2026).
  # A máquina é descartável: se a imagem do servidor ou os pesos não estiverem no
  # disco, vêm do nosso depósito, e não da internet.
  ARTEFATOS="$DEPOSITO/artefatos"
  if [ -z "$(docker images -q "$IMAGEM_VLLM" 2>/dev/null)" ]; then
    echo "imagem do vLLM fora do disco: trazendo do depósito $(date -u +%H:%M:%S)"
    gcloud storage cat "$ARTEFATOS/conteineres/vllm-openai.tar" | docker load | tail -1
  fi
  PASTA_PESOS="models--$(echo "$MODELO" | sed 's#/#--#g')"
  if [ ! -d "/dados/hf/hub/$PASTA_PESOS" ]; then
    echo "pesos de $MODELO fora do disco: trazendo do depósito $(date -u +%H:%M:%S)"
    mkdir -p /dados/hf/hub
    gcloud storage cat "$ARTEFATOS/pesos/$PASTA_PESOS.tar" | tar -C /dados/hf/hub -xf -
    echo "pesos no disco $(date -u +%H:%M:%S)"
  fi
  # Sem internet: os pesos já estão no disco e o servidor não consulta o repositório.
  inicio=$(date +%s.%N)
  docker run -d --gpus all --ipc=host -p 127.0.0.1:8000:8000 \
    -v /dados/hf:/root/.cache/huggingface \
    -e HF_HUB_OFFLINE=1 -e VLLM_USE_RUST_FRONTEND=1 \
    --name vllm "$IMAGEM_VLLM" "$MODELO" \
    --trust-remote-code --reasoning-parser qwen3 \
    --max-model-len "$CONTEXTO" --gpu-memory-utilization "$MEMORIA_VLLM" \
    --default-chat-template-kwargs '{"enable_thinking": false}' >/dev/null
  pronto=0
  for i in $(seq 1 900); do
    if curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1; then pronto=1; break; fi
    if [ -z "$(docker ps -q -f name=^vllm$)" ]; then break; fi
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
else
  docker run -d --gpus=all -v /dados/ollama:/root/.ollama -p 127.0.0.1:11434:11434 \
    -e OLLAMA_NUM_PARALLEL="$PARALELO" -e OLLAMA_KEEP_ALIVE=30m \
    --name ollama ollama/ollama >/dev/null
  for i in $(seq 1 30); do curl -s http://127.0.0.1:11434/api/version >/dev/null 2>&1 && break; sleep 1; done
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
