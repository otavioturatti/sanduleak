#!/bin/bash
# Monta a imagem do serviço de leitura (Tarefa 8 do plano da leitura, 23/11/2026).
#
# O serviço de leitura roda em contêiner (D83, regra 1) na máquina com placa, que não tem
# saída para a internet. A imagem é montada antes, aqui, numa máquina da faixa de preparo
# com o NAT ligado, e vai para o depósito pronta para o docker load da rodada.
#
# Roda como tarefa do laço (root), com VERSAO_LEITURA no ambiente (por exemplo 0.1.0).
# Em ordem:
#   1. para se artefatos/conteineres/leitura-<versão>.tar ou .json já existirem: não sobrescreve;
#   2. para se não houver saída para a internet (NAT da faixa de preparo desligado);
#   3. baixa codigo/leitura/<versão>/codigo.tar e o .sha256 e para se não baterem;
#   4. monta o contexto só com os arquivos que o serviço usa (ARQUIVOS_DA_IMAGEM, abaixo),
#      mais o Dockerfile e o requisitos.txt, e monta a imagem leitura:<versão> sobre a base
#      python:3.12-slim-bookworm, trazida antes e conferida pelas camadas;
#   5. confere a imagem: --verificar dentro dela, sem rede, só leitura e com o usuário 65534,
#      com a versão do código igual a VERSAO_LEITURA; em /app, exatamente os arquivos da
#      lista, sem __pycache__ nem .pyc; usuário 65534:65534; nenhuma variável LEITURA_*;
#      numpy e opencv nas versões fixadas, no pip freeze de dentro da imagem;
#   6. envia o docker save direto para o depósito; apaga a imagem local, traz o .tar de
#      volta, carrega, e confere o identificador e o --verificar de novo;
#   7. grava leitura-<versão>.json no depósito: imagem_id, base com RepoDigests, pip_freeze,
#      a saída do --verificar, codigo_sha256 e o sha256 do .tar.
# Se falhar depois de começar a enviar o .tar, apaga o .tar desta execução (o passo 1
# conferiu que não existia), para a próxima tentativa não parar no passo 1.
# Termina com a linha "IMAGEM MONTADA leitura:<versão> id=<imagem_id>". Toda parada ("PARADO")
# e o sucesso imprimem o lembrete de apagar a máquina e desligar o NAT (passo 5 abaixo).
#
# Nenhum segredo entra na imagem: o código de acesso do serviço vem, ao rodar, de um
# arquivo montado (LEITURA_CODIGO_ARQUIVO). A imagem não publica porta. O serviço só chama
# o vLLM em http://127.0.0.1:8000, e o vLLM, na máquina com placa, escuta só em 127.0.0.1
# (-p 127.0.0.1:8000:8000, conferido com ss pela rodada da tarefa 10).
#
# PASSO A PASSO DO COORDENADOR (no computador do time, da raiz do repositório; nada disto
# roda nesta máquina):
#   1. Suíte inteira verde. Empacotar e enviar o código e este roteiro:
#        bash infra/poc-gcp/maquina/empacotar-leitura.sh <pasta temporária fora do repositório>
#        infra/poc-gcp/gcloud-poc.sh storage cp --no-clobber <pasta>/codigo.tar <pasta>/codigo.tar.sha256 \
#          gs://sanduleak-exemplo-poc/codigo/leitura/0.1.0/
#        infra/poc-gcp/gcloud-poc.sh storage cp infra/poc-gcp/maquina/montar-imagem-leitura.sh \
#          gs://sanduleak-exemplo-poc/codigo/
#   2. Ligar o NAT da faixa de preparo pelo código (D84), só durante esta sessão (cobra por hora):
#        cd infra/poc-gcp/tofu
#        ./tofu-poc.sh plan -no-color -var nat_preparo_ligado=true -out=C:/.sanduleak-poc/estado/liga-nat.plano
#      Aplicar só se o plano criar apenas google_compute_router_nat.preparo[0]
#      ("Plan: 1 to add, 0 to change, 0 to destroy."; se mostrar outra coisa, não aplicar):
#        ./tofu-poc.sh apply -no-color C:/.sanduleak-poc/estado/liga-nat.plano
#      Com o NAT ligado, toda máquina da sub-preparo sai para a internet: nenhuma máquina
#      de rodada fica ligada nesse intervalo.
#   3. Pôr a tarefa V-AAAAMMDD-01-montar-imagem-leitura.sh (gerada pela tarefa 10) numa fila
#      própria e ligar uma máquina de preparo nessa fila:
#        infra/poc-gcp/gcloud-poc.sh storage cp <tarefa> gs://sanduleak-exemplo-poc/tarefas/leitura-imagem/
#        cd infra/poc-gcp && FILA=leitura-imagem ./maquina.sh ligar preparo-leitura
#   4. Esperar saidas/leitura-imagem/V-AAAAMMDD-01-montar-imagem-leitura.log com a linha
#      "IMAGEM MONTADA" (ou "PARADO", com o motivo).
#   5. Na mesma sessão, depois de qualquer fim (IMAGEM MONTADA ou PARADO), apagar a máquina e
#      desligar o NAT pelo código:
#        cd infra/poc-gcp && ./maquina.sh desligar preparo-leitura
#        cd tofu
#        ./tofu-poc.sh plan -no-color -var nat_preparo_ligado=false -out=C:/.sanduleak-poc/estado/desliga-nat.plano
#      Aplicar só se o plano apagar apenas google_compute_router_nat.preparo[0]
#      ("Plan: 0 to add, 0 to change, 1 to destroy."):
#        ./tofu-poc.sh apply -no-color C:/.sanduleak-poc/estado/desliga-nat.plano
#      e conferir que não sobrou NAT:
#        infra/poc-gcp/gcloud-poc.sh compute routers nats list --router=roteador-poc --region=us-central1
set -uo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
DEPOSITO="gs://sanduleak-exemplo-poc"
BASE=/opt/leitura-imagem
IMAGEM_BASE="python:3.12-slim-bookworm"
SHA_REGRAS="a648145067f68ecac72fa72185f9d6346f825a44a38a6d272ac790ad2dcebe26"

# O que o serviço usa: o fecho das importações de ia/leitura/__main__.py dentro de ia/, mais
# o que ele lê de poc/. O contexto do docker build leva só estes arquivos (e o Dockerfile e
# o requisitos.txt), e /app na imagem tem de ter exatamente estes. O teste
# test_imagem_leva_so_o_que_o_servico_usa confere esta lista contra o código.
ARQUIVOS_DA_IMAGEM=(
ia/__init__.py
ia/comum/__init__.py
ia/comum/pontos.py
ia/leitura/__init__.py
ia/leitura/__main__.py
ia/leitura/acesso.py
ia/leitura/imagem.py
ia/leitura/modelo.py
ia/leitura/pos_modelo.py
ia/leitura/registro.py
ia/leitura/regras.py
ia/leitura/servico.py
poc/laudos-sinteticos/catalogo_exames.json
poc/preparo/endireitar.py
poc/testes/conferir_datas.py
poc/testes/conferir_leitura.py
poc/testes/juntar_nomes.py
poc/testes/medir.py
)

ENVIOU_TAR=0
ENVIOU_JSON=0
DESTINO_TAR=""

desfazer_envio() {
  # Só apaga o .tar que esta execução começou a enviar, e só se o .json não foi junto.
  if [ "$ENVIOU_TAR" = 1 ] && [ "$ENVIOU_JSON" != 1 ]; then
    if gcloud storage rm "$DESTINO_TAR" >/dev/null 2>&1; then
      echo "apagado o .tar que esta execução enviou: $DESTINO_TAR"
    else
      echo "AVISO: não apaguei $DESTINO_TAR (talvez nem tenha sido criado); confira antes de tentar de novo"
    fi
  fi
}

lembrete_nat() {
  echo "LEMBRETE para o coordenador: depois de qualquer parada, e não só do sucesso, apagar esta máquina e desligar o NAT da faixa de preparo pelo código (passo 5 do cabeçalho)."
}

parar() {
  echo "PARADO: $*"
  desfazer_envio
  lembrete_nat
  exit 1
}

ja_existe() {
  # ja_existe URL: verdadeiro se o objeto existe no depósito. Para se não conseguir listar a pasta.
  local listagem
  listagem="$(gcloud storage ls "${1%/*}/" 2>/dev/null)" || parar "não consegui listar ${1%/*}/ no depósito"
  printf '%s\n' "$listagem" | grep -qxF "$1"
}

VERSAO="${VERSAO_LEITURA:-}"
[[ "$VERSAO" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || parar "VERSAO_LEITURA ausente ou fora do formato N.N.N: '$VERSAO'"
IMAGEM="leitura:$VERSAO"
ORIGEM="$DEPOSITO/codigo/leitura/$VERSAO"
DESTINO_TAR="$DEPOSITO/artefatos/conteineres/leitura-$VERSAO.tar"
DESTINO_JSON="$DEPOSITO/artefatos/conteineres/leitura-$VERSAO.json"
INICIO=$(date +%s)

echo "== início $(date -u +%H:%M:%S), $IMAGEM"
for programa in docker gcloud python3 curl sha256sum install; do
  command -v "$programa" >/dev/null 2>&1 || parar "falta o programa $programa"
done
echo "docker: $(docker version --format '{{.Server.Version}}' 2>&1)"

echo "== não sobrescreve"
ja_existe "$DESTINO_TAR" && parar "já existe $DESTINO_TAR; versão nova do código pede VERSAO_LEITURA nova"
ja_existe "$DESTINO_JSON" && parar "já existe $DESTINO_JSON sem o .tar; confira à mão antes de tentar de novo"
echo "nem leitura-$VERSAO.tar nem leitura-$VERSAO.json existem no depósito"

echo "== saída para a internet"
for url in https://registry-1.docker.io/v2/ https://pypi.org/simple/numpy/; do
  resposta="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$url")"
  [ -n "$resposta" ] && [ "$resposta" != "000" ] \
    || parar "sem saída para $url: o NAT da faixa de preparo está ligado? (passo 2 do coordenador, no cabeçalho)"
  echo "$url: HTTP $resposta"
done

echo "== código"
rm -rf "$BASE"
mkdir -p "$BASE/codigo" "$BASE/contexto" "$BASE/saida" || parar "não criei $BASE"
gcloud storage cp "$ORIGEM/codigo.tar" "$ORIGEM/codigo.tar.sha256" "$BASE/" >/dev/null 2>&1 \
  || parar "não trouxe codigo.tar e codigo.tar.sha256 de codigo/leitura/$VERSAO/"
ESPERADO="$(awk 'NR == 1 {print $1}' "$BASE/codigo.tar.sha256" | tr -d '\r')"
[[ "$ESPERADO" =~ ^[0-9a-f]{64}$ ]] || parar "codigo.tar.sha256 sem impressão válida"
CODIGO_SHA="$(sha256sum "$BASE/codigo.tar" | awk '{print $1}')"
[ "$CODIGO_SHA" = "$ESPERADO" ] || parar "codigo.tar não bate: esperado $ESPERADO, obtido $CODIGO_SHA"
echo "codigo.tar sha256 $CODIGO_SHA (bate com o .sha256)"
tar -xf "$BASE/codigo.tar" -C "$BASE/codigo" --no-same-owner --no-same-permissions || parar "não abri codigo.tar"

echo "== contexto da imagem"
for arquivo in "${ARQUIVOS_DA_IMAGEM[@]}" ia/leitura/conteiner/Dockerfile ia/leitura/conteiner/requisitos.txt; do
  [ -f "$BASE/codigo/$arquivo" ] || parar "falta $arquivo no codigo.tar"
  install -D -m 0644 "$BASE/codigo/$arquivo" "$BASE/contexto/$arquivo" || parar "não copiei $arquivo"
done
(cd "$BASE/contexto" && find . -type f | LC_ALL=C sort | xargs sha256sum)

echo "== montagem $(date -u +%H:%M:%S)"
# A base é trazida antes, para ficar no disco com o digest registrado (o docker build com
# BuildKit nem sempre deixa a base marcada na lista de imagens).
docker pull "$IMAGEM_BASE" || parar "não trouxe $IMAGEM_BASE"
docker rmi -f "$IMAGEM" >/dev/null 2>&1
cd "$BASE/contexto" || parar "não entrei em $BASE/contexto"
docker build --pull -t "$IMAGEM" -f ia/leitura/conteiner/Dockerfile . || parar "o docker build falhou"
cd "$BASE" || parar "não entrei em $BASE"
IMAGEM_ID="$(docker image inspect "$IMAGEM" --format '{{.Id}}')" || parar "não li o identificador de $IMAGEM"
BASE_ID="$(docker image inspect "$IMAGEM_BASE" --format '{{.Id}}')" || parar "não li o identificador de $IMAGEM_BASE"
docker image inspect "$IMAGEM_BASE" --format '{{json .RepoDigests}}' > "$BASE/saida/base-digests.json" \
  || parar "não li RepoDigests de $IMAGEM_BASE"
grep -q '@sha256:' "$BASE/saida/base-digests.json" || parar "$IMAGEM_BASE sem RepoDigests"
# A imagem foi montada sobre exatamente esta base: as camadas da base abrem as da imagem.
docker image inspect "$IMAGEM_BASE" --format '{{json .RootFS.Layers}}' > "$BASE/saida/camadas-base.json" \
  && docker image inspect "$IMAGEM" --format '{{json .RootFS.Layers}}' > "$BASE/saida/camadas-imagem.json" \
  || parar "não li as camadas da base e da imagem"
python3 -c 'import json, sys; b, i = (json.load(open(a)) for a in sys.argv[1:]); sys.exit(0 if b and i[:len(b)] == b else 1)' \
  "$BASE/saida/camadas-base.json" "$BASE/saida/camadas-imagem.json" \
  || parar "a imagem não foi montada sobre a $IMAGEM_BASE registrada (a marca mudou durante a montagem?)"
echo "imagem $IMAGEM id=$IMAGEM_ID"
echo "base $IMAGEM_BASE id=$BASE_ID digests=$(cat "$BASE/saida/base-digests.json")"

echo "== --verificar dentro da imagem"
docker run --rm --network none --read-only --user 65534:65534 "$IMAGEM" --verificar \
  > "$BASE/saida/verificar.json" 2> "$BASE/saida/verificar.erro"
codigo=$?
cat "$BASE/saida/verificar.json"
sed 's/^/  erro: /' "$BASE/saida/verificar.erro"
[ "$codigo" -eq 0 ] || parar "o --verificar falhou dentro da imagem (saída $codigo)"
python3 - "$BASE/saida/verificar.json" "$VERSAO" "$SHA_REGRAS" << 'FIM' || parar "a saída do --verificar não confere"
import json
import sys

saida = json.load(open(sys.argv[1], encoding="utf-8"))
problemas = []
if saida.get("leitura") != sys.argv[2]:
    problemas.append("versão do código %r, esperada %r" % (saida.get("leitura"), sys.argv[2]))
if saida.get("hashes", {}).get("regras") != sys.argv[3]:
    problemas.append("impressão das regras")
if not str(saida.get("python", "")).startswith("3.12."):
    problemas.append("python %r" % saida.get("python"))
if saida.get("numpy") != "2.4.2":
    problemas.append("numpy %r" % saida.get("numpy"))
if problemas:
    print("não confere: " + "; ".join(problemas))
    sys.exit(1)
print("confere: leitura %s, python %s, numpy %s, opencv %s" % (
    saida["leitura"], saida["python"], saida["numpy"], saida["opencv"]))
FIM

echo "== conteúdo e configuração da imagem"
docker run --rm --network none --read-only --user 65534:65534 -e PIP_NO_CACHE_DIR=1 \
  -e PIP_DISABLE_PIP_VERSION_CHECK=1 --entrypoint python "$IMAGEM" -m pip freeze --all \
  > "$BASE/saida/pip-freeze.txt" || parar "o pip freeze falhou dentro da imagem"
cat "$BASE/saida/pip-freeze.txt"
for fixado in numpy==2.4.2 opencv-python-headless==5.0.0.93; do
  grep -qxF "$fixado" "$BASE/saida/pip-freeze.txt" || parar "o pip freeze não tem $fixado"
done
docker run --rm --network none --read-only --user 65534:65534 --entrypoint find "$IMAGEM" \
  /app -mindepth 1 ! -type d -printf '%P\n' | LC_ALL=C sort > "$BASE/saida/app.txt" \
  || parar "não listei /app na imagem"
printf '%s\n' "${ARQUIVOS_DA_IMAGEM[@]}" | LC_ALL=C sort > "$BASE/saida/app-esperado.txt"
if ! cmp -s "$BASE/saida/app.txt" "$BASE/saida/app-esperado.txt"; then
  diff "$BASE/saida/app-esperado.txt" "$BASE/saida/app.txt"
  parar "/app na imagem não tem exatamente os arquivos da lista"
fi
sobras="$(docker run --rm --network none --read-only --user 65534:65534 --entrypoint find "$IMAGEM" \
  /app \( -name __pycache__ -o -name '*.pyc' \) -print)" || parar "não procurei __pycache__ em /app"
[ -z "$sobras" ] || parar "há __pycache__ ou .pyc em /app: $sobras"
echo "/app: $(wc -l < "$BASE/saida/app.txt") arquivos, exatamente os da lista, sem __pycache__ nem .pyc"
USUARIO="$(docker image inspect "$IMAGEM" --format '{{.Config.User}}')"
[ "$USUARIO" = "65534:65534" ] || parar "usuário da imagem $USUARIO, esperado 65534:65534"
docker image inspect "$IMAGEM" --format '{{json .Config.Env}}' > "$BASE/saida/env.json" || parar "não li as variáveis da imagem"
if grep -q 'LEITURA_' "$BASE/saida/env.json"; then
  parar "a imagem traz variável LEITURA_*; configuração e código de acesso só entram ao rodar"
fi
echo "usuário $USUARIO; variáveis: $(cat "$BASE/saida/env.json")"

echo "== docker save para o depósito $(date -u +%H:%M:%S)"
ja_existe "$DESTINO_TAR" && parar "$DESTINO_TAR apareceu durante a montagem; não sobrescrevo"
ja_existe "$DESTINO_JSON" && parar "$DESTINO_JSON apareceu durante a montagem; não sobrescrevo"
ENVIOU_TAR=1
docker save "$IMAGEM" | gcloud storage cp - "$DESTINO_TAR" >/dev/null 2>&1 || parar "o envio do docker save falhou"
echo "enviado: $DESTINO_TAR"

echo "== de volta do depósito"
docker rmi "$IMAGEM" >/dev/null || parar "não apaguei a imagem local para conferir a cópia do depósito"
gcloud storage cp "$DESTINO_TAR" "$BASE/devolta.tar" >/dev/null 2>&1 || parar "não trouxe o .tar de volta"
TAR_SHA="$(sha256sum "$BASE/devolta.tar" | awk '{print $1}')"
TAR_BYTES="$(stat -c %s "$BASE/devolta.tar")"
docker load -i "$BASE/devolta.tar" || parar "o docker load do .tar do depósito falhou"
[ "$(docker image inspect "$IMAGEM" --format '{{.Id}}' 2>/dev/null)" = "$IMAGEM_ID" ] \
  || parar "a imagem carregada do depósito não tem o identificador da montada"
docker run --rm --network none --read-only --user 65534:65534 "$IMAGEM" --verificar \
  > "$BASE/saida/verificar-devolta.json" 2>/dev/null || parar "o --verificar falhou na imagem carregada"
cmp -s "$BASE/saida/verificar.json" "$BASE/saida/verificar-devolta.json" \
  || parar "o --verificar da imagem carregada difere do da montada"
echo "carregada do depósito: mesmo identificador, mesmo --verificar; tar sha256 $TAR_SHA, $TAR_BYTES bytes"

echo "== registro"
REG_IMAGEM="$IMAGEM" REG_IMAGEM_ID="$IMAGEM_ID" REG_BASE="$IMAGEM_BASE" REG_BASE_ID="$BASE_ID" \
  REG_CODIGO_SHA="$CODIGO_SHA" REG_TAR_SHA="$TAR_SHA" REG_TAR_BYTES="$TAR_BYTES" \
  REG_DOCKER="$(docker version --format '{{.Server.Version}}' 2>/dev/null)" \
  python3 - "$BASE/saida" > "$BASE/saida/leitura-$VERSAO.json" << 'FIM' || parar "não montei o registro"
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

saida = Path(sys.argv[1])
registro = {
    "imagem": os.environ["REG_IMAGEM"],
    "imagem_id": os.environ["REG_IMAGEM_ID"],
    "base": {
        "nome": os.environ["REG_BASE"],
        "id": os.environ["REG_BASE_ID"],
        "repo_digests": json.loads((saida / "base-digests.json").read_text(encoding="utf-8")),
    },
    "pip_freeze": [l for l in (saida / "pip-freeze.txt").read_text(encoding="utf-8").splitlines() if l.strip()],
    "verificar": json.loads((saida / "verificar.json").read_text(encoding="utf-8")),
    "codigo_sha256": os.environ["REG_CODIGO_SHA"],
    "tar_sha256": os.environ["REG_TAR_SHA"],
    "tar_bytes": int(os.environ["REG_TAR_BYTES"]),
    "arquivos_em_app": (saida / "app.txt").read_text(encoding="utf-8").split(),
    "docker": os.environ["REG_DOCKER"],
    "montada_em": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
}
print(json.dumps(registro, ensure_ascii=False, indent=2, sort_keys=True))
FIM
cat "$BASE/saida/leitura-$VERSAO.json"
gcloud storage cp "$BASE/saida/leitura-$VERSAO.json" "$DESTINO_JSON" >/dev/null 2>&1 || parar "não gravei $DESTINO_JSON"
ENVIOU_JSON=1
echo "enviado: $DESTINO_JSON"

echo "== fim $(date -u +%H:%M:%S), $(( $(date +%s) - INICIO )) s"
lembrete_nat
echo "IMAGEM MONTADA $IMAGEM id=$IMAGEM_ID"
