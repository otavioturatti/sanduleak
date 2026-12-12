#!/usr/bin/env bash
# Publica a página do projeto (a pasta site/) na máquina da demonstração.
#
# O Caddy da demonstração monta a pasta de extras em /etc/caddy/extra e importa todo *.caddy de lá.
# Este script envia a página e o pagina.caddy, pede ao Caddy que valide a configuração nova e só
# então recarrega. Se a validação falhar, volta a página e a configuração que estavam no ar.
#
# uso:  SANDULEAK_PROJETO=<projeto de nuvem> bash publicar-pagina.sh
# opcional: SANDULEAK_PAGINA (pasta da página; por padrão, site/ na raiz do repositório),
#           SANDULEAK_MAQUINA (demo), SANDULEAK_ZONA (us-central1-b),
#           SANDULEAK_TUNEL=1 para entrar pelo túnel do Google (IAP) quando a rede barra a porta 22.
set -euo pipefail

: "${SANDULEAK_PROJETO:?defina SANDULEAK_PROJETO com o projeto de nuvem}"
maquina="${SANDULEAK_MAQUINA:-demo}"
zona="${SANDULEAK_ZONA:-us-central1-b}"
alvo=(--project="$SANDULEAK_PROJETO" --zone="$zona")
if [ "${SANDULEAK_TUNEL:-0}" = "1" ]; then alvo+=(--tunnel-through-iap); fi

aqui="$(cd "$(dirname "$0")" && pwd)"
pagina="$(cd "${SANDULEAK_PAGINA:-$aqui/../../site}" && pwd)"
[ -f "$pagina/index.html" ] || { echo "não achei $pagina/index.html: monte a página antes"; exit 1; }
[ -f "$aqui/pagina.caddy" ] || { echo "não achei $aqui/pagina.caddy"; exit 1; }

# O pacote leva a página com o nome "site" e o pagina.caddy ao lado.
# O envio no Windows só aceita caminho local relativo, por isso o pacote nasce na pasta atual.
cd "$aqui"
pacote="pagina-$$.tar.gz"
trap 'rm -f "$aqui/$pacote"' EXIT
tar -czf "$pacote" -C "$(dirname "$pagina")" --transform "s,^$(basename "$pagina"),site," "$(basename "$pagina")" -C "$aqui" pagina.caddy

gcloud compute scp "$pacote" "$maquina:pagina.tar.gz" "${alvo[@]}"
gcloud compute ssh "$maquina" "${alvo[@]}" --command='set -euo pipefail
extras=/opt/sanduleak-pagina
novo=$(mktemp -d)
tar -xzf ~/pagina.tar.gz -C "$novo"
rm -f ~/pagina.tar.gz
compose() { sudo docker compose -f /opt/sanduleak/demo/compose.yaml --env-file /opt/sanduleak/demo/.env "$@"; }

# guarda o que está no ar para poder voltar
sudo mkdir -p "$extras"
sudo rm -rf "$extras/site.anterior" "$extras/pagina.caddy.anterior"
if [ -d "$extras/site" ]; then sudo mv "$extras/site" "$extras/site.anterior"; fi
if [ -f "$extras/pagina.caddy" ]; then sudo mv "$extras/pagina.caddy" "$extras/pagina.caddy.anterior"; fi

sudo mv "$novo/site" "$extras/site"
sudo install -m 644 "$novo/pagina.caddy" "$extras/pagina.caddy"
sudo chmod -R a+rX "$extras/site"
rm -rf "$novo"

if compose exec -T caddy caddy validate --config /etc/caddy/Caddyfile >/tmp/validacao-caddy.txt 2>&1; then
  compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile
  sudo rm -rf "$extras/site.anterior" "$extras/pagina.caddy.anterior"
  echo "página publicada e Caddy recarregado"
else
  echo "o Caddy recusou a configuração nova; voltando ao que estava no ar"
  tail -n 8 /tmp/validacao-caddy.txt
  sudo rm -rf "$extras/site" "$extras/pagina.caddy"
  if [ -d "$extras/site.anterior" ]; then sudo mv "$extras/site.anterior" "$extras/site"; fi
  if [ -f "$extras/pagina.caddy.anterior" ]; then sudo mv "$extras/pagina.caddy.anterior" "$extras/pagina.caddy"; fi
  exit 1
fi'
