#!/bin/bash
# Preparo dos pesos originais do modelo de 9B para o vLLM. Precisa da saida para
# a internet ligada (NAT da sub-preparo, em us-central1).
#
# Baixa numa pasta so dele e guarda no deposito num arquivo proprio, para cada
# maquina trazer so o modelo que vai usar. A imagem do vLLM vem do deposito.
MODELO="${MODELO:-Qwen/Qwen3.5-9B}"
APELIDO="${APELIDO:-qwen35-9b}"
IMAGEM="vllm/vllm-openai:latest"
ARTEFATOS="gs://sanduleak-exemplo-poc/artefatos"
CACHE="/dados/hf-$APELIDO"
livre_gb() { df --output=avail -BG / | tail -1 | tr -dc '0-9'; }

echo "== disco antes"; df -h / | tail -1
if [ "$(livre_gb)" -lt "${MINIMO_LIVRE_GB:-70}" ]; then echo "PARADO: pouco disco livre para a imagem do vLLM mais os pesos."; exit 1; fi
mkdir -p "$CACHE"
if [ -z "$(docker images -q "$IMAGEM" 2>/dev/null)" ]; then
  echo "== imagem do vLLM vinda do deposito $(date -u +%H:%M:%S)"
  gcloud storage cat "$ARTEFATOS/conteineres/vllm-openai.tar" | docker load | tail -1
fi
echo "== baixando pesos de $MODELO $(date -u +%H:%M:%S)"
docker run --rm --entrypoint python3 -v "$CACHE":/root/.cache/huggingface "$IMAGEM" \
  -c "from huggingface_hub import snapshot_download; print('pasta:', snapshot_download('$MODELO'))" 2>&1 | tail -2
echo "== fim do download $(date -u +%H:%M:%S)"
PASTA="$CACHE/hub/models--$(echo "$MODELO" | sed 's#/#--#g')"
if [ ! -d "$PASTA/snapshots" ]; then echo "PARADO: os pesos nao chegaram ao disco."; exit 1; fi
REVISAO="$(ls "$PASTA/snapshots" | tr '\n' ' ')"
echo "tamanho em disco: $(du -shL "$PASTA/snapshots" | cut -f1) | revisao: $REVISAO"
CFG="$(ls "$PASTA"/snapshots/*/config.json 2>/dev/null | head -1)"
[ -n "$CFG" ] && python3 -c "
import json,sys
def tipo(c):
    if not isinstance(c, dict): return None
    for k in ('torch_dtype', 'dtype'):
        if isinstance(c.get(k), str): return c[k]
    for v in c.values():
        t = tipo(v)
        if t: return t
c = json.load(open(sys.argv[1])); print('tipo dos pesos:', tipo(c), '| arquitetura:', c.get('architectures'))" "$CFG"
echo "== guardando no deposito $(date -u +%H:%M:%S)"
tar -C "$CACHE" -cf - hub | gcloud storage cp - "$ARTEFATOS/pesos/hf-hub-$APELIDO.tar" 2>&1 | tail -1
gcloud storage cat "$ARTEFATOS/LEIA.txt" > /tmp/artefatos.txt 2>/dev/null
echo "pesos=$(basename "$PASTA") revisao=$REVISAO arquivo=pesos/hf-hub-$APELIDO.tar (pasta hub so deste modelo) guardado_em=$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> /tmp/artefatos.txt
gcloud storage cp /tmp/artefatos.txt "$ARTEFATOS/LEIA.txt" >/dev/null 2>&1
echo "== fim $(date -u +%H:%M:%S). No deposito:"; gcloud storage ls -l "$ARTEFATOS/pesos/" 2>&1 | tail -5
