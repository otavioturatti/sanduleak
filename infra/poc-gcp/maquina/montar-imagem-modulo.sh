#!/bin/bash
# Monta a imagem do módulo de ingestão (Tarefa 11 do plano do módulo, 23/11/2026).
#
# O módulo roda em contêiner (D83, regra 1) na máquina pequena, que não tem saída para a
# internet. A imagem é montada antes, aqui, numa máquina da faixa de preparo com o NAT ligado,
# e vai para o depósito pronta para o docker load do instalar.sh.
#
# Roda como tarefa do laço (root), com VERSAO_MODULO no ambiente (por exemplo 0.1.0).
# Em ordem:
#   1. para se artefatos/conteineres/modulo-<versão>.tar ou .json já existirem: não sobrescreve;
#   2. para se não houver saída para a internet (NAT da faixa de preparo desligado);
#   3. baixa codigo/modulo/<versão>/codigo.tar e o .sha256 e para se não baterem;
#   4. monta o contexto só com os arquivos que o serviço usa (ARQUIVOS_DA_IMAGEM, abaixo), mais
#      o Dockerfile e o requisitos.txt, e monta a imagem modulo:<versão> sobre a base
#      python:3.12-slim-bookworm, trazida antes e conferida pelas camadas;
#   5. confere a imagem: --verificar dentro dela, sem rede, só leitura e com o usuário 65534,
#      com a versão do código igual a VERSAO_MODULO, Python 3.12 e cryptography 50.0.0; em
#      /app, exatamente os arquivos da lista, sem __pycache__ nem .pyc; usuário 65534:65534;
#      nenhuma variável MODULO_* nem INGESTAO_*; só a porta 8080; o ponto de entrada certo;
#      cryptography==50.0.0 no pip freeze de dentro da imagem;
#   6. envia o docker save direto para o depósito; apaga a imagem local, traz o .tar de volta,
#      carrega, e confere o identificador e o --verificar de novo;
#   7. grava modulo-<versão>.json no depósito: imagem, imagem_id, base com RepoDigests,
#      pip_freeze, a saída do --verificar, codigo_sha256 e o sha256 do .tar (tar_sha256, que o
#      instalar.sh confere antes do docker load).
# Se falhar depois de começar a enviar o .tar, apaga o .tar desta execução (o passo 1
# conferiu que não existia), para a próxima tentativa não parar no passo 1.
# Termina com a linha "IMAGEM MONTADA modulo:<versão> id=<imagem_id>". Toda saída passa pelo trap
# de EXIT: o sucesso (marca TERMINOU=1), toda parada ("PARADO") e um sinal ou erro fora das
# conferências ("PARADO: saída inesperada") imprimem o lembrete de apagar a máquina e desligar o
# NAT (passo 5 abaixo); fora do sucesso, o .tar desta execução também é apagado. O docker pull da
# base e o docker build têm prazo (timeout), para nada travado segurar a máquina e o NAT ligados.
#
# Nenhum segredo entra na imagem: códigos e chave mestra vêm, ao rodar, de arquivos montados
# (as variáveis *_ARQUIVO que o instalar.sh passa). A montagem não publica porta.
#
# PASSO A PASSO DO COORDENADOR (no computador do time, da raiz do repositório; nada disto
# roda nesta máquina):
#   1. Suíte inteira verde. Empacotar e enviar o código e este roteiro:
#        bash infra/poc-gcp/maquina/empacotar-modulo.sh <pasta temporária fora do repositório>
#        infra/poc-gcp/gcloud-poc.sh storage cp --no-clobber <pasta>/codigo.tar <pasta>/codigo.tar.sha256 \
#          gs://sanduleak-exemplo-poc/codigo/modulo/0.1.0/
#        infra/poc-gcp/gcloud-poc.sh storage cp infra/poc-gcp/maquina/montar-imagem-modulo.sh \
#          gs://sanduleak-exemplo-poc/codigo/
#   2. Ligar o NAT da faixa de preparo pelo código (D84), só durante esta sessão (cobra por hora;
#      pode ser a mesma sessão da imagem da leitura):
#        cd infra/poc-gcp/tofu
#        ./tofu-poc.sh plan -no-color -var nat_preparo_ligado=true -out=C:/.sanduleak-poc/estado/liga-nat.plano
#      Aplicar só se o plano criar apenas google_compute_router_nat.preparo[0]
#      ("Plan: 1 to add, 0 to change, 0 to destroy."; se mostrar outra coisa, não aplicar):
#        ./tofu-poc.sh apply -no-color C:/.sanduleak-poc/estado/liga-nat.plano
#      Com o NAT ligado, toda máquina da sub-preparo sai para a internet: nenhuma máquina
#      de rodada fica ligada nesse intervalo.
#   3. Pôr numa fila própria uma tarefa V-AAAAMMDD-NN-montar-imagem-modulo.sh com estas três linhas
#      e ligar uma máquina de preparo nessa fila:
#        export VERSAO_MODULO=0.1.0
#        mkdir -p /dados && gcloud storage cp gs://sanduleak-exemplo-poc/codigo/montar-imagem-modulo.sh /dados/montar-imagem-modulo.sh >/dev/null 2>&1 || { echo "PARADO: não trouxe codigo/montar-imagem-modulo.sh do depósito"; echo "LEMBRETE para o coordenador: apagar esta máquina e desligar o NAT da faixa de preparo pelo código."; exit 1; }
#        bash /dados/montar-imagem-modulo.sh
#      Depois:
#        infra/poc-gcp/gcloud-poc.sh storage cp <tarefa> gs://sanduleak-exemplo-poc/tarefas/modulo-imagem/
#        cd infra/poc-gcp && FILA=modulo-imagem ./maquina.sh ligar preparo-modulo
#   4. Esperar saidas/modulo-imagem/<tarefa>.log com a linha "IMAGEM MONTADA" (ou "PARADO", com
#      o motivo).
#   5. Na mesma sessão, depois de qualquer fim (IMAGEM MONTADA ou PARADO), apagar a máquina e
#      desligar o NAT pelo código:
#        cd infra/poc-gcp && ./maquina.sh desligar preparo-modulo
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
BASE=/opt/modulo-imagem
IMAGEM_BASE="python:3.12-slim-bookworm"

# O que o serviço usa: o fecho das importações de ia/modulo/__main__.py dentro de ia/, mais a
# lista de fictícios que ia/comum/ficticios.py lê. O contexto do docker build leva só estes
# arquivos (e o Dockerfile e o requisitos.txt), e /app na imagem tem de ter exatamente estes. O
# teste test_imagem_leva_so_o_que_o_servico_usa confere esta lista contra o código.
ARQUIVOS_DA_IMAGEM=(
ia/__init__.py
ia/comum/__init__.py
ia/comum/ficticios.json
ia/comum/ficticios.py
ia/comum/pontos.py
ia/contrato/__init__.py
ia/contrato/acesso.py
ia/contrato/esquema.py
ia/contrato/impresso.py
ia/modulo/__init__.py
ia/modulo/__main__.py
ia/modulo/clientes.py
ia/modulo/comandante.py
ia/modulo/configuracao.py
ia/modulo/consulta.py
ia/modulo/copia_limpa.py
ia/modulo/cotas.py
ia/modulo/esquema_leitura.py
ia/modulo/estado.py
ia/modulo/guarda.py
ia/modulo/imagens.py
ia/modulo/limites.py
ia/modulo/registro.py
ia/modulo/servico.py
)

# Prazos da base e da montagem: um docker pull ou build que trava não segura a máquina e o NAT ligados.
PRAZO_PULL_S=900
PRAZO_BUILD_S=1800

ENVIOU_TAR=0
ENVIOU_JSON=0
DESTINO_TAR=""
PAROU=0
TERMINOU=0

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
  PAROU=1
  exit 1
}

ao_sair() {
  # Toda saída passa aqui (trap de EXIT): a de sucesso (marca TERMINOU=1), a de parar e a de um
  # sinal ou erro fora das conferências. Fora do sucesso, desfaz o envio desta execução; sempre,
  # imprime o lembrete do NAT.
  local codigo=$?
  trap - EXIT
  if [ "$TERMINOU" != 1 ]; then
    [ "$PAROU" = 1 ] || echo "PARADO: saída inesperada (código $codigo), por sinal ou por erro fora das conferências"
    desfazer_envio
    [ "$codigo" -ne 0 ] || codigo=1
  fi
  lembrete_nat
  exit "$codigo"
}

armar_saida() {
  trap ao_sair EXIT
  trap 'exit 1' HUP INT TERM
}

ja_existe() {
  # ja_existe URL: verdadeiro se o objeto existe no depósito. Para se não conseguir listar a pasta.
  local listagem
  listagem="$(gcloud storage ls "${1%/*}/" 2>/dev/null)" || parar "não consegui listar ${1%/*}/ no depósito"
  printf '%s\n' "$listagem" | grep -qxF "$1"
}

armar_saida
VERSAO="${VERSAO_MODULO:-}"
[[ "$VERSAO" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || parar "VERSAO_MODULO ausente ou fora do formato N.N.N: '$VERSAO'"
IMAGEM="modulo:$VERSAO"
ORIGEM="$DEPOSITO/codigo/modulo/$VERSAO"
DESTINO_TAR="$DEPOSITO/artefatos/conteineres/modulo-$VERSAO.tar"
DESTINO_JSON="$DEPOSITO/artefatos/conteineres/modulo-$VERSAO.json"
INICIO=$(date +%s)

echo "== início $(date -u +%H:%M:%S), $IMAGEM"
for programa in docker gcloud python3 curl sha256sum install timeout; do
  command -v "$programa" >/dev/null 2>&1 || parar "falta o programa $programa"
done
echo "docker: $(docker version --format '{{.Server.Version}}' 2>&1)"

echo "== não sobrescreve"
ja_existe "$DESTINO_TAR" && parar "já existe $DESTINO_TAR; versão nova do código pede VERSAO_MODULO nova"
ja_existe "$DESTINO_JSON" && parar "já existe $DESTINO_JSON sem o .tar; confira à mão antes de tentar de novo"
echo "nem modulo-$VERSAO.tar nem modulo-$VERSAO.json existem no depósito"

echo "== saída para a internet"
for url in https://registry-1.docker.io/v2/ https://pypi.org/simple/cryptography/; do
  resposta="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$url")"
  [ -n "$resposta" ] && [ "$resposta" != "000" ] \
    || parar "sem saída para $url: o NAT da faixa de preparo está ligado? (passo 2 do coordenador, no cabeçalho)"
  echo "$url: HTTP $resposta"
done

echo "== código"
rm -rf "$BASE"
mkdir -p "$BASE/codigo" "$BASE/contexto" "$BASE/saida" || parar "não criei $BASE"
gcloud storage cp "$ORIGEM/codigo.tar" "$ORIGEM/codigo.tar.sha256" "$BASE/" >/dev/null 2>&1 \
  || parar "não trouxe codigo.tar e codigo.tar.sha256 de codigo/modulo/$VERSAO/"
ESPERADO="$(awk 'NR == 1 {print $1}' "$BASE/codigo.tar.sha256" | tr -d '\r')"
[[ "$ESPERADO" =~ ^[0-9a-f]{64}$ ]] || parar "codigo.tar.sha256 sem impressão válida"
CODIGO_SHA="$(sha256sum "$BASE/codigo.tar" | awk '{print $1}')"
[ "$CODIGO_SHA" = "$ESPERADO" ] || parar "codigo.tar não bate: esperado $ESPERADO, obtido $CODIGO_SHA"
echo "codigo.tar sha256 $CODIGO_SHA (bate com o .sha256)"
tar -xf "$BASE/codigo.tar" -C "$BASE/codigo" --no-same-owner --no-same-permissions || parar "não abri codigo.tar"

echo "== contexto da imagem"
for arquivo in "${ARQUIVOS_DA_IMAGEM[@]}" ia/modulo/conteiner/Dockerfile ia/modulo/conteiner/requisitos.txt; do
  [ -f "$BASE/codigo/$arquivo" ] || parar "falta $arquivo no codigo.tar"
  install -D -m 0644 "$BASE/codigo/$arquivo" "$BASE/contexto/$arquivo" || parar "não copiei $arquivo"
done
(cd "$BASE/contexto" && find . -type f | LC_ALL=C sort | xargs sha256sum)

echo "== montagem $(date -u +%H:%M:%S)"
# A base é trazida antes, para ficar no disco com o digest registrado (o docker build com
# BuildKit nem sempre deixa a base marcada na lista de imagens).
timeout "$PRAZO_PULL_S" docker pull "$IMAGEM_BASE" || parar "não trouxe $IMAGEM_BASE (em até $PRAZO_PULL_S s)"
docker rmi -f "$IMAGEM" >/dev/null 2>&1
cd "$BASE/contexto" || parar "não entrei em $BASE/contexto"
timeout "$PRAZO_BUILD_S" docker build --pull -t "$IMAGEM" -f ia/modulo/conteiner/Dockerfile . \
  || parar "o docker build falhou ou passou de $PRAZO_BUILD_S s"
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
python3 - "$BASE/saida/verificar.json" "$VERSAO" << 'FIM' || parar "a saída do --verificar não confere"
import json
import sys

saida = json.load(open(sys.argv[1], encoding="utf-8"))
problemas = []
if set(saida) != {"modulo", "python", "cryptography"}:
    problemas.append("chaves %r" % sorted(saida))
if saida.get("modulo") != sys.argv[2]:
    problemas.append("versão do código %r, esperada %r" % (saida.get("modulo"), sys.argv[2]))
if not str(saida.get("python", "")).startswith("3.12."):
    problemas.append("python %r" % saida.get("python"))
if saida.get("cryptography") != "50.0.0":
    problemas.append("cryptography %r" % saida.get("cryptography"))
if problemas:
    print("não confere: " + "; ".join(problemas))
    sys.exit(1)
print("confere: módulo %s, python %s, cryptography %s" % (saida["modulo"], saida["python"], saida["cryptography"]))
FIM

echo "== conteúdo e configuração da imagem"
docker run --rm --network none --read-only --user 65534:65534 -e PIP_NO_CACHE_DIR=1 \
  -e PIP_DISABLE_PIP_VERSION_CHECK=1 --entrypoint python "$IMAGEM" -m pip freeze --all \
  > "$BASE/saida/pip-freeze.txt" || parar "o pip freeze falhou dentro da imagem"
cat "$BASE/saida/pip-freeze.txt"
grep -qxF "cryptography==50.0.0" "$BASE/saida/pip-freeze.txt" || parar "o pip freeze não tem cryptography==50.0.0"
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
if grep -qE 'MODULO_|INGESTAO_' "$BASE/saida/env.json"; then
  parar "a imagem traz variável MODULO_* ou INGESTAO_*; configuração, códigos e chave só entram ao rodar"
fi
PORTAS="$(docker image inspect "$IMAGEM" --format '{{json .Config.ExposedPorts}}')"
[ "$PORTAS" = '{"8080/tcp":{}}' ] || parar "portas da imagem $PORTAS, esperado só a 8080/tcp"
ENTRADA="$(docker image inspect "$IMAGEM" --format '{{json .Config.Entrypoint}}')"
[ "$ENTRADA" = '["python","-X","utf8","-m","ia.modulo"]' ] || parar "ponto de entrada da imagem $ENTRADA"
echo "usuário $USUARIO; portas $PORTAS; entrada $ENTRADA; variáveis: $(cat "$BASE/saida/env.json")"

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
  python3 - "$BASE/saida" > "$BASE/saida/modulo-$VERSAO.json" << 'FIM' || parar "não montei o registro"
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
cat "$BASE/saida/modulo-$VERSAO.json"
gcloud storage cp "$BASE/saida/modulo-$VERSAO.json" "$DESTINO_JSON" >/dev/null 2>&1 || parar "não gravei $DESTINO_JSON"
ENVIOU_JSON=1
echo "enviado: $DESTINO_JSON"

echo "== fim $(date -u +%H:%M:%S), $(( $(date +%s) - INICIO )) s"
TERMINOU=1
echo "IMAGEM MONTADA $IMAGEM id=$IMAGEM_ID"
