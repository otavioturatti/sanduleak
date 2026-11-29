#!/bin/bash
# RASCUNHO DE TESTE, DESCARTÁVEL (23/11/2026). Não é código do produto.
#
# Monta, na máquina de teste e sem internet, o que os três arranjos do teste de
# partida da caixa usam:
#   1. uma raiz mínima, copiada do próprio sistema: o pdftoppm, o que ele precisa
#      para rodar e um interpretador de comandos pequeno;
#   2. a imagem de contêiner "caixa-pdf:1", importada dessa raiz;
#   3. a imagem de disco raiz.ext4, com a mesma raiz, para a máquina virtual leve.
# O mesmo pdftoppm roda nos três arranjos, então os pontos de imagem têm de sair iguais.
#
# Uso: BASE=/opt/caixa bash montar_caixa.sh
set -u
BASE="${BASE:-/opt/caixa}"
R="$BASE/raiz"
rm -rf "$R"
mkdir -p "$R/dev" "$R/proc" "$R/sys" "$R/tmp" "$R/sbin" "$R/bin" "$R/usr/bin" "$R/etc"

copiar() {
  # Copia o arquivo para o mesmo caminho dentro da raiz, seguindo ligações.
  [ -e "$1" ] || return 0
  mkdir -p "$R$(dirname "$1")"
  [ -e "$R$1" ] || cp -L "$1" "$R$1"
}

for nome in pdftoppm dash head dd sync mount; do
  caminho="$(command -v "$nome")"
  [ -n "$caminho" ] || { echo "FALTA o programa $nome no sistema"; exit 1; }
  cp -L "$caminho" "$R/bin/$nome"
  cp -L "$caminho" "$R/usr/bin/$nome"
  for dep in $(ldd "$caminho" 2>/dev/null | grep -oE '/[^ ]+'); do copiar "$dep"; done
done
copiar /etc/ld.so.cache

# Dados do poppler e fontes do sistema, para a página sair igual à do processo comum
# quando o PDF não traz a fonte embutida.
[ -d /usr/share/poppler ] && { mkdir -p "$R/usr/share"; cp -a /usr/share/poppler "$R/usr/share/"; }
tamanho_fontes="$(du -sm /usr/share/fonts 2>/dev/null | cut -f1)"
if [ -n "$tamanho_fontes" ] && [ "$tamanho_fontes" -le 200 ]; then
  mkdir -p "$R/usr/share" "$R/var/cache"
  cp -a /usr/share/fonts "$R/usr/share/"
  [ -d /etc/fonts ] && cp -a /etc/fonts "$R/etc/"
  [ -d /var/cache/fontconfig ] && cp -a /var/cache/fontconfig "$R/var/cache/"
  echo "fontes copiadas: ${tamanho_fontes} MB"
else
  echo "fontes NÃO copiadas (tamanho: ${tamanho_fontes:-desconhecido} MB)"
fi

cp "$BASE/codigo/init-da-caixa.sh" "$R/sbin/init"
sed -i 's/\r$//' "$R/sbin/init"
chmod 755 "$R/sbin/init"
chmod -R a+rX "$R"

echo "raiz: $(du -sm "$R" | cut -f1) MB, $(find "$R" -type f | wc -l) arquivos"

echo "== imagem de contêiner"
docker rmi -f caixa-pdf:1 >/dev/null 2>&1
tar -C "$R" -c . | docker import - caixa-pdf:1 || { echo "FALHA ao importar a imagem de contêiner"; exit 1; }
docker image inspect caixa-pdf:1 --format 'caixa-pdf:1 id={{.Id}} bytes={{.Size}}'

echo "== imagem de disco da máquina virtual leve"
megas=$(( $(du -sm "$R" | cut -f1) * 13 / 10 + 16 ))
rm -f "$BASE/raiz.ext4"
truncate -s "${megas}M" "$BASE/raiz.ext4"
mkfs.ext4 -q -F -O ^has_journal -L raiz -d "$R" "$BASE/raiz.ext4" || { echo "FALHA ao criar a imagem de disco"; exit 1; }
ls -la "$BASE/raiz.ext4"
sha256sum "$BASE/raiz.ext4"

echo "== Firecracker"
mkdir -p "$BASE/fc"
tar -xzf "$BASE/artefatos/firecracker-v1.18.0-x86_64.tgz" -C "$BASE/fc" --strip-components=1 || { echo "FALHA ao abrir o pacote do Firecracker"; exit 1; }
cp "$BASE/fc/firecracker-v1.18.0-x86_64" "$BASE/firecracker"
chmod 755 "$BASE/firecracker"
"$BASE/firecracker" --version 2>&1 | head -n 2
echo "montagem concluída"
