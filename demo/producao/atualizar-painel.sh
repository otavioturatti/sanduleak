#!/usr/bin/env bash
# Atualiza só o painel da demonstração (o serviço "painel" do demo/compose.yaml) na máquina da demonstração.
#
# Envia só a pasta demo/painel, guarda o que está no ar (a imagem, com a etiqueta "retorno", e a pasta),
# reconstrói e sobe só o serviço painel, e confere na própria máquina: a página inicial, as três entradas
# diretas nela, as páginas e os arquivos do guia (/demo/guia/), uma entrada direta de verdade
# (GET /demo/entrar/mae) e o app respondendo com o cookie dela.
# Se alguma conferência falhar, volta a imagem e a pasta que estavam no ar. Os outros serviços não são
# tocados, e os acessos preparados ficam: o estoque mora num volume.
#
# A conferência gasta um acesso fictício do estoque e uma das reservas por hora do endereço da máquina.
# Enquanto o serviço troca de contêiner, /demo/ fica alguns segundos sem responder.
#
# uso:  SANDULEAK_PROJETO=<projeto de nuvem> bash atualizar-painel.sh
# opcional: SANDULEAK_MAQUINA (demo), SANDULEAK_ZONA (us-central1-b),
#           SANDULEAK_TUNEL=1 para entrar pelo túnel do Google (IAP) quando a rede barra a porta 22,
#           SANDULEAK_ENDERECO (https://demo.sanduleak.org) para a última conferência, feita daqui,
#           SANDULEAK_SEM_TESTES=1 para não rodar os testes do painel antes de enviar.
set -euo pipefail

: "${SANDULEAK_PROJETO:?defina SANDULEAK_PROJETO com o projeto de nuvem}"
maquina="${SANDULEAK_MAQUINA:-demo}"
zona="${SANDULEAK_ZONA:-us-central1-b}"
endereco="${SANDULEAK_ENDERECO:-https://demo.sanduleak.org}"
alvo=(--project="$SANDULEAK_PROJETO" --zone="$zona")
if [ "${SANDULEAK_TUNEL:-0}" = "1" ]; then alvo+=(--tunnel-through-iap); fi

aqui="$(cd "$(dirname "$0")" && pwd)"
demo="$aqui/.."
for arquivo in servidor.py entrada.py guia.py Dockerfile paginas/inicio.html paginas/sem-entrada.html \
               paginas/guia.html paginas/guia-escolha.html paginas/guia.css paginas/guia.js; do
  [ -f "$demo/painel/$arquivo" ] || { echo "não achei $demo/painel/$arquivo"; exit 1; }
done

if [ "${SANDULEAK_SEM_TESTES:-0}" != "1" ]; then
  python -X utf8 -m pytest "$demo/painel" -q -p no:cacheprovider
fi

# O envio no Windows só aceita caminho local relativo, por isso o pacote nasce na pasta atual.
cd "$aqui"
pacote="painel-$$.tar.gz"
trap 'rm -f "$aqui/$pacote"' EXIT
tar -czf "$pacote" -C "$demo" --exclude=__pycache__ --exclude=.pytest_cache painel

gcloud compute scp "$pacote" "$maquina:painel.tar.gz" "${alvo[@]}"
gcloud compute ssh "$maquina" "${alvo[@]}" --command='set -euo pipefail
raiz=/opt/sanduleak
guardado=/opt/sanduleak-painel-anterior
compose() { sudo docker compose -f "$raiz/demo/compose.yaml" --env-file "$raiz/demo/.env" "$@"; }

novo=$(mktemp -d)
rascunho=$(mktemp -d)
trap "rm -rf \"$novo\" \"$rascunho\"" EXIT
tar -xzf ~/painel.tar.gz -C "$novo"
rm -f ~/painel.tar.gz
if [ ! -f "$novo/painel/servidor.py" ] || [ ! -f "$novo/painel/entrada.py" ] || [ ! -f "$novo/painel/guia.py" ]; then
  echo "o pacote não trouxe o painel novo; nada foi mudado"
  exit 1
fi

# A conferência fala com o Caddy desta máquina pelo nome do site, sem depender do caminho de fora.
origem=$(sudo sed -n "s/^ORIGEM=//p" "$raiz/demo/.env")
case "$origem" in
  https://*) ;;
  *) echo "ORIGEM do demo/.env não é https ($origem); este roteiro é para a máquina com domínio"; exit 1 ;;
esac
nome=${origem#https://}
pedir() { curl -sS --max-time 60 --resolve "$nome:443:127.0.0.1" "$@"; }

esperar_inicio() {
  for _ in $(seq 1 30); do
    if pedir -o "$rascunho/inicio.html" -w "%{http_code}" "$origem/demo/" 2>/dev/null | grep -qx 200; then
      return 0
    fi
    sleep 2
  done
  return 1
}

# guarda o que está no ar para poder voltar: a imagem em uso, com a etiqueta "retorno", e a pasta
conteiner=$(compose ps -q painel)
imagem=""
if [ -n "$conteiner" ]; then
  imagem=$(sudo docker inspect --format "{{.Config.Image}}" "$conteiner")
  sudo docker tag "$(sudo docker inspect --format "{{.Image}}" "$conteiner")" "${imagem%%:*}:retorno"
  echo "imagem em uso guardada como ${imagem%%:*}:retorno"
fi
sudo rm -rf "$guardado"
sudo mkdir -p "$guardado"
if [ -d "$raiz/demo/painel" ]; then sudo mv "$raiz/demo/painel" "$guardado/painel"; fi
sudo mv "$novo/painel" "$raiz/demo/painel"
sudo chown -R --reference="$raiz/demo" "$raiz/demo/painel"
sudo chmod -R a+rX "$raiz/demo/painel"

voltar() {
  echo "FALHOU: $1"
  echo "voltando ao painel que estava no ar"
  compose logs --tail 30 painel || true
  sudo rm -rf "$raiz/demo/painel"
  if [ -d "$guardado/painel" ]; then sudo mv "$guardado/painel" "$raiz/demo/painel"; fi
  if [ -n "$imagem" ]; then
    sudo docker tag "${imagem%%:*}:retorno" "$imagem"
    compose up -d --no-deps --no-build painel
    if esperar_inicio; then
      echo "o painel anterior voltou a responder"
    else
      echo "ATENÇÃO: o painel anterior não respondeu depois da volta; veja os registros do serviço painel"
    fi
  else
    echo "ATENÇÃO: não havia painel no ar antes, então não há imagem para voltar"
  fi
  exit 1
}

compose build painel || voltar "a imagem nova não foi construída"
compose up -d --no-deps --no-build painel || voltar "o serviço painel não subiu"
esperar_inicio || voltar "a página inicial não respondeu 200 em um minuto"
for papel in mae profissional escola; do
  grep -q "href=\"/demo/entrar/$papel\"" "$rascunho/inicio.html" || voltar "a página inicial não tem a entrada de $papel"
done
status=$(pedir -o /dev/null -w "%{http_code}" "$origem/demo/entrar/ninguem" || true)
[ "$status" = 404 ] || voltar "papel que não existe respondeu $status, e não 404"
for caminho in /demo/guia/ /demo/guia/mae /demo/guia/profissional /demo/guia/escola /demo/guia.css /demo/guia.js; do
  status=$(pedir -o /dev/null -w "%{http_code}" "$origem$caminho" || true)
  [ "$status" = 200 ] || voltar "$caminho respondeu $status, e não 200"
done

# A rota nova, de verdade. 503 é estoque vazio: um acesso novo fica pronto em cerca de um minuto.
status=""
for _ in $(seq 1 6); do
  status=$(pedir -o /dev/null -D "$rascunho/entrada.txt" -w "%{http_code}" "$origem/demo/entrar/mae" || true)
  if [ "$status" != 503 ]; then break; fi
  echo "estoque vazio; esperando um acesso ficar pronto"
  sleep 30
done
[ "$status" = 303 ] || voltar "GET /demo/entrar/mae respondeu $status, e não 303"
cabecalhos=$(tr -d "\r" < "$rascunho/entrada.txt")
echo "$cabecalhos" | grep -qix "location: /" || voltar "a entrada não redirecionou para o app"
linha=$(echo "$cabecalhos" | grep -i "^set-cookie: sdlk_sessao=" | head -n 1 || true)
[ -n "$linha" ] || voltar "a entrada não devolveu o cookie da sessão"
for atributo in "httponly" "secure" "samesite=strict" "path=/"; do
  echo "$linha" | grep -qi "; *$atributo" || voltar "o cookie da sessão chegou sem $atributo"
done
cookie=$(echo "$linha" | sed -n "s/^[^:]*: *\([^;]*\).*/\1/p")
status=$(pedir -o /dev/null -w "%{http_code}" -H "Cookie: $cookie" "$origem/api/v1/me/children" || true)
[ "$status" = 200 ] || voltar "com o cookie da entrada, /api/v1/me/children respondeu $status, e não 200"
status=$(pedir -o /dev/null -w "%{http_code}" "$origem/api/v1/me/children" || true)
[ "$status" != 200 ] || voltar "sem cookie, /api/v1/me/children também respondeu 200"

echo "painel atualizado e conferido: página inicial, guia, entrada direta da mãe e app com a sessão dela"
echo "para voltar à versão anterior à mão:"
echo "  sudo rm -rf $raiz/demo/painel && sudo mv $guardado/painel $raiz/demo/painel"
echo "  sudo docker tag ${imagem%%:*}:retorno ${imagem:-<imagem do painel>}"
echo "  sudo docker compose -f $raiz/demo/compose.yaml --env-file $raiz/demo/.env up -d --no-deps --no-build painel"'

# A última conferência é daqui, pelo caminho de fora. Só lê a página inicial: não gasta acesso.
if curl -fsS --max-time 30 "$endereco/demo/" | grep -q 'href="/demo/entrar/mae"' \
   && curl -fsS --max-time 30 "$endereco/demo/guia/mae" | grep -q 'Guia da mãe'; then
  echo "conferido daqui: $endereco/demo/ mostra as entradas diretas e $endereco/demo/guia/mae abre"
else
  echo "ATENÇÃO: a máquina conferiu, mas daqui $endereco/demo/ não mostrou as entradas diretas ou o guia."
  echo "Nada foi desfeito. Confira o endereço no navegador antes de divulgar."
  exit 1
fi
