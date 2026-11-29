#!/bin/bash
# Monta a raiz da máquina virtual da caixa (Tarefa 12 do plano da caixa).
#
# Uso: montar_raiz.sh DESTINO REPO
#
# DESTINO é a pasta da versão em montagem (na Tarefa 14, /opt/caixa/montagem/nova); REPO é
# a raiz do repositório aberto na máquina (com ia/caixa/dentro/ e ia/caixa/montagem/). Precisa
# de root (chroot, e tudo na raiz é de root), do python3.10, do poppler (pdfinfo e pdftoppm)
# e do mkfs.ext4 do sistema: o Ubuntu 22.04 da imagem poc-base.
#
# Em ordem, numa pasta temporária que sai no fim (em qualquer saída):
#   1. esqueleto com /usr unificado, como no Ubuntu: bin, lib e lib64 são ligações para
#      usr/bin, usr/lib e usr/lib64 (assim /bin/dash e /bin/mount existem); sbin é pasta (o
#      init fica em /sbin/init); pastas vazias dev, proc, sys, tmp e trabalho;
#   2. com o copiar.sh, dash, mount, python3.10, pdfinfo e pdftoppm, nos caminhos de
#      /usr/bin, com as bibliotecas que o ldd lista;
#   3. /usr/lib/python3.10 sem test, tests, idlelib, tkinter, turtledemo, ensurepip,
#      lib2to3, pydoc_data, site-packages, dist-packages e __pycache__ (nem o
#      sitecustomize.py, que no Ubuntu é uma ligação para fora da biblioteca), com as
#      bibliotecas de cada módulo de lib-dynload (o _ctypes precisa do libffi.so.8, que o
#      ldd do python não lista); /usr/bin/python3 ligado a python3.10;
#   4. /usr/share/poppler, se existir; as fontes (/usr/share/fonts, /etc/fonts e
#      /var/cache/fontconfig) só se somarem até 200 MB, com as ligações resolvidas;
#   5. tudo de root, legível, nada gravável por grupo e outros, sem bit setuid ou setgid;
#      dentro.py em /caixa/dentro.py (0444) e init em /sbin/init (0555), os dois sem \r;
#   6. conferência do conteúdo, que para com "PARADO: conteúdo proibido: ..." se algum
#      caminho (ou o alvo de uma ligação) tiver /root/, /home/, gcloud, .ssh ou
#      credentials, ou terminar em .pem ou .key; e se /etc tiver qualquer coisa além de
#      fonts. Em especial, hosts, resolv.conf e nsswitch.conf nunca entram em /etc: a
#      sonda do teste de saída tenta resolver metadata.google.internal, e o arquivo de
#      nomes das máquinas do Google lista esse nome. E para com "PARADO: bit setuid ou
#      setgid ..." se sobrar algum;
#   7. conferência com chroot (ambiente vazio): o Python da raiz importa json, struct,
#      hashlib, socket, subprocess, ipaddress, ctypes e resource e acha o prctl da libc; o
#      dentro.py carrega (--help); pdftoppm -v, pdfinfo -v, mount --version e o dash
#      rodam; o Python é 3.10. Uma ligação quebrada na raiz só gera um AVISO;
#   8. raiz.ext4 com mkfs.ext4 -q -F -O ^has_journal -L raiz -U <UUID_DA_RAIZ> -E
#      root_owner=0:0 -d, do tamanho da raiz vezes 1,3 mais 16 MB (0444), e
#      raiz.conteudo.txt (0444): o SHA-256 de cada arquivo comum, por caminho, na forma do
#      sha256sum e a partir da raiz (./caixa/dentro.py), o que permite conferir a raiz
#      montada com sha256sum -c.
# Imprime "RAIZ PROGRAMAS dentro_sha256=<...> init_sha256=<...>" (o que o
# gerar_manifesto.py recebe em --dentro-sha e --init-sha) e, por último,
#   RAIZ sha256=<...> bytes=<...> arquivos=<n> poppler=<v> python=<v>
# com o sha256 e o tamanho do raiz.ext4 e o número de arquivos comuns da raiz. Qualquer
# falha imprime "PARADO: <motivo>" e devolve 1.
#
# O roteiro é feito de funções e só monta quando executado. Carregado com source (pelos
# testes e pelo montar_hospedeiro.sh, que reaproveita as funções), só define as funções.
# Nenhum segredo passa por aqui.
set -u
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
umask 022

NOME_DO_ROTEIRO=montar_raiz.sh
PROGRAMAS_DA_RAIZ=(/usr/bin/dash /usr/bin/mount /usr/bin/python3.10 /usr/bin/pdfinfo /usr/bin/pdftoppm)
PYTHON_DO_SISTEMA=/usr/lib/python3.10
FORA_DA_BIBLIOTECA=(test tests idlelib tkinter turtledemo ensurepip lib2to3 pydoc_data site-packages dist-packages __pycache__ sitecustomize.py)
POPPLER_DO_SISTEMA=/usr/share/poppler
FONTES=(/usr/share/fonts /etc/fonts /var/cache/fontconfig)
# Para onde o conf.d do fontconfig aponta: uma ligação das fontes pode levar até aqui.
FONTCONFIG_DO_SISTEMA=/usr/share/fontconfig
TETO_DAS_FONTES_MB=200
PROIBIDOS_EM_ETC=(hosts resolv.conf nsswitch.conf)
UUID_DA_RAIZ=5d1c0000-0000-4000-8000-000000000001
PASTA_TEMPORARIA=/var/tmp
IMPORTACOES='import json, struct, hashlib, socket, subprocess, ipaddress, ctypes, resource; ctypes.CDLL(None).prctl'
# Roda dentro da raiz (chroot): lista as ligações que não levam a nada.
LIGACOES_QUEBRADAS='import os, sys
quebradas = []
for pasta, subpastas, arquivos in os.walk("/"):
    for nome in subpastas + arquivos:
        caminho = os.path.join(pasta, nome)
        if os.path.islink(caminho) and not os.path.exists(caminho):
            quebradas.append(caminho)
print(" ".join(sorted(quebradas)[:20]))
sys.exit(1 if quebradas else 0)'
TRABALHO=""
# As saídas deste roteiro em DESTINO (cada principal define as suas) e se ele terminou.
SAIDAS=()
CONCLUIU=0

parar() {
  echo "PARADO: $*"
  exit 1
}

ultima_linha() {
  # ultima_linha TEXTO: a última linha não vazia, numa linha só.
  printf '%s\n' "$1" | sed '/^[[:space:]]*$/d' | tail -n 1
}

apagar_saidas() {
  # Tira de DESTINO as saídas deste roteiro (SAIDAS). Devolve 1 se alguma não saiu.
  local nome resto=0
  [ -n "${DESTINO:-}" ] || return 0
  for nome in "${SAIDAS[@]}"; do
    rm -f -- "$DESTINO/$nome" || resto=1
  done
  return "$resto"
}

limpar_trabalho() {
  # Sem ter terminado, nenhuma saída fica em DESTINO: nem uma velha, nem uma nova pela
  # metade.
  if [ "${CONCLUIU:-0}" != "1" ]; then
    apagar_saidas || true
  fi
  if [ -n "${TRABALHO:-}" ] && [ -d "$TRABALHO" ]; then
    rm -rf --one-file-system -- "$TRABALHO"
  fi
}

preparar_trabalho() {
  # Pasta temporária de root que sai em qualquer saída; os temporários do mktemp também
  # ficam nela (TMPDIR).
  TRABALHO="$(mktemp -d "$PASTA_TEMPORARIA/caixa-montagem.XXXXXX")" \
    || parar "não deu para criar a pasta temporária em $PASTA_TEMPORARIA"
  trap limpar_trabalho EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
  export TMPDIR="$TRABALHO"
}

ler_argumentos() {
  [ "$#" -eq 2 ] || parar "uso: $NOME_DO_ROTEIRO DESTINO REPO"
  case "$1" in /*) ;; *) parar "DESTINO precisa ser caminho absoluto: $1" ;; esac
  case "$2" in /*) ;; *) parar "REPO precisa ser caminho absoluto: $2" ;; esac
  DESTINO="$(readlink -e -- "$1")" && [ -d "$DESTINO" ] || parar "DESTINO não é uma pasta: $1"
  [ "$DESTINO" != / ] || parar "DESTINO não pode ser /"
  REPO="$(readlink -e -- "$2")" && [ -d "$REPO" ] || parar "REPO não é uma pasta: $2"
  [ -f "$REPO/ia/__init__.py" ] && [ -f "$REPO/ia/caixa/montagem/copiar.sh" ] \
    || parar "REPO não é a raiz do repositório (falta ia/caixa/montagem/copiar.sh): $2"
}

exigir_root() {
  [ "$(id -u)" = "0" ] || parar "precisa rodar como root"
}

exigir_programas() {
  # exigir_programas PROGRAMA...: cada um precisa existir e ser executável no sistema.
  local programa
  for programa in "$@"; do
    [ -f "$programa" ] && [ -x "$programa" ] || parar "o sistema não tem $programa"
  done
}

carregar_copiar() {
  # O copiar.sh do repositório, sem \r (o ia.tgz sai de uma cópia no Windows).
  source <(tr -d '\r' < "$REPO/ia/caixa/montagem/copiar.sh") || parar "não carregou o copiar.sh"
  declare -F copiar_com_dependencias >/dev/null || parar "o copiar.sh não definiu copiar_com_dependencias"
}

na_raiz() {
  # na_raiz RAIZ PROGRAMA [ARGUMENTO...]: roda o programa dentro da raiz, com o ambiente vazio.
  local raiz="$1"
  shift
  env -i PATH=/usr/bin:/bin "$CHROOT" "$raiz" "$@"
}

listar() {
  # listar ARQUIVO PASTA [EXPRESSÃO DO FIND...]: grava a lista, separada por NUL, ou para.
  local arquivo="$1" pasta="$2"
  shift 2
  find "$pasta" "$@" -print0 > "$arquivo" || parar "o find falhou em $pasta"
}

# Montagem

criar_esqueleto() {
  # criar_esqueleto RAIZ: /usr unificado (bin, lib e lib64 ligados a usr/...) e as pastas
  # vazias que toda raiz leva.
  local raiz="$1" pasta
  for pasta in usr/bin usr/lib usr/lib64 dev proc sys tmp; do
    mkdir -p -- "$raiz/$pasta" || parar "não criou /$pasta na raiz"
  done
  ln -s usr/bin "$raiz/bin" && ln -s usr/lib "$raiz/lib" && ln -s usr/lib64 "$raiz/lib64" \
    || parar "não criou as ligações bin, lib e lib64 na raiz"
}

copiar_programas() {
  # copiar_programas RAIZ PROGRAMA...: os programas e as bibliotecas que o ldd lista.
  local raiz="$1"
  shift
  copiar_com_dependencias "$raiz" "$@" || parar "o copiar.sh falhou em: $*"
}

copiar_biblioteca_padrao() {
  # copiar_biblioteca_padrao RAIZ: PYTHON_DO_SISTEMA sem o que está em FORA_DA_BIBLIOTECA
  # (pelo nome, em qualquer nível), e as bibliotecas de cada módulo .so que ficou.
  local raiz="$1" nome pai lista modulo
  local -a fora=() modulos=()
  [ -d "$PYTHON_DO_SISTEMA" ] || parar "o sistema não tem $PYTHON_DO_SISTEMA"
  for nome in "${FORA_DA_BIBLIOTECA[@]}"; do
    fora+=("--exclude=$nome")
  done
  pai="$(dirname -- "$PYTHON_DO_SISTEMA")"
  mkdir -p -- "$raiz$pai" || parar "não criou $pai na raiz"
  tar -C "$pai" "${fora[@]}" -cf - "$(basename -- "$PYTHON_DO_SISTEMA")" \
    | tar -C "$raiz$pai" -xf - || parar "não copiou $PYTHON_DO_SISTEMA"
  lista="$(mktemp)" || parar "sem arquivo temporário"
  listar "$lista" "$raiz$PYTHON_DO_SISTEMA" -type f -name '*.so'
  while IFS= read -r -d '' modulo; do
    modulos+=("${modulo#"$raiz"}")
  done < "$lista"
  rm -f -- "$lista"
  if [ "${#modulos[@]}" -gt 0 ]; then
    copiar_programas "$raiz" "${modulos[@]}"
  fi
}

ligar_python() {
  local raiz="$1"
  ln -s python3.10 "$raiz/usr/bin/python3" || parar "não ligou /usr/bin/python3 a python3.10"
}

conferir_origem() {
  # conferir_origem PASTA: tudo o que um cp -rL copiaria de PASTA, seguindo as ligações,
  # fica, pelo caminho real, dentro das pastas permitidas (FONTES, FONTCONFIG_DO_SISTEMA e
  # POPPLER_DO_SISTEMA). Senão, ou com ligação quebrada ou em laço, para.
  local origem="$1" lista reais caminho pasta real dentro
  local -a permitidas=()
  for pasta in "${FONTES[@]}" "$FONTCONFIG_DO_SISTEMA" "$POPPLER_DO_SISTEMA"; do
    if real="$(readlink -e -- "$pasta" 2>/dev/null)"; then
      permitidas+=("$real")
    fi
  done
  lista="$(mktemp)" && reais="$(mktemp)" || parar "sem arquivo temporário"
  find -L "$origem" -print0 > "$lista" 2>/dev/null \
    || { rm -f -- "$lista" "$reais"; parar "o find falhou em $origem (ligação em laço?)"; }
  xargs -0 -r realpath -e -z -- < "$lista" > "$reais" 2>/dev/null \
    || { rm -f -- "$lista" "$reais"; parar "ligação quebrada em $origem"; }
  while IFS= read -r -d '' caminho; do
    dentro=0
    for real in "${permitidas[@]}"; do
      case "$caminho" in
        "$real" | "$real"/*) dentro=1; break ;;
      esac
    done
    if [ "$dentro" != "1" ]; then
      rm -f -- "$lista" "$reais"
      parar "conteúdo proibido: $origem aponta para fora das pastas permitidas ($caminho)"
    fi
  done < "$reais"
  rm -f -- "$lista" "$reais"
}

copiar_dados_do_poppler() {
  local raiz="$1"
  if [ ! -d "$POPPLER_DO_SISTEMA" ]; then
    echo "AVISO: o sistema não tem $POPPLER_DO_SISTEMA; a raiz fica sem os dados do poppler"
    return 0
  fi
  conferir_origem "$POPPLER_DO_SISTEMA"
  mkdir -p -- "$raiz$(dirname -- "$POPPLER_DO_SISTEMA")" \
    && cp -rL --preserve=timestamps -- "$POPPLER_DO_SISTEMA" "$raiz$POPPLER_DO_SISTEMA" \
    || parar "não copiou $POPPLER_DO_SISTEMA"
}

copiar_fontes() {
  # copiar_fontes RAIZ: as pastas de FONTES que existem, se somarem até
  # TETO_DAS_FONTES_MB, com as ligações resolvidas (nenhuma aponta para fora da raiz).
  local raiz="$1" fonte megas
  local -a existentes=()
  for fonte in "${FONTES[@]}"; do
    if [ -e "$fonte" ]; then
      existentes+=("$fonte")
    fi
  done
  if [ "${#existentes[@]}" -eq 0 ]; then
    echo "AVISO: o sistema não tem fontes em ${FONTES[*]}; a raiz fica sem fontes do sistema"
    return 0
  fi
  megas="$(du -scLm -- "${existentes[@]}" | tail -n 1 | cut -f1)" || parar "não mediu as fontes"
  if [ "$megas" -gt "$TETO_DAS_FONTES_MB" ]; then
    echo "AVISO: as fontes somam $megas MB, mais que $TETO_DAS_FONTES_MB MB; a raiz fica sem fontes do sistema"
    return 0
  fi
  for fonte in "${existentes[@]}"; do
    conferir_origem "$fonte"
    mkdir -p -- "$raiz$(dirname -- "$fonte")" \
      && cp -rL --preserve=timestamps -- "$fonte" "$raiz$fonte" || parar "não copiou $fonte"
  done
  echo "FONTES $megas MB: ${existentes[*]}"
}

ajustar_modos() {
  # ajustar_modos RAIZ: tudo de root, legível, nada gravável por grupo e outros, e nenhum
  # bit setuid ou setgid (as ligações não mudam).
  local raiz="$1"
  chown -hR 0:0 -- "$raiz" && chmod -R a+rX,go-w,ug-s -- "$raiz" && chmod 0755 -- "$raiz" \
    || parar "não ajustou dono e modos da raiz"
}

copiar_programa_de_dentro() {
  # dentro.py em /caixa/dentro.py (0444) e init em /sbin/init (0555), os dois sem \r.
  local raiz="$1"
  mkdir -p -- "$raiz/caixa" "$raiz/sbin" || parar "não criou /caixa e /sbin na raiz"
  tr -d '\r' < "$REPO/ia/caixa/dentro/dentro.py" > "$raiz/caixa/dentro.py" \
    || parar "não copiou ia/caixa/dentro/dentro.py"
  tr -d '\r' < "$REPO/ia/caixa/dentro/init" > "$raiz/sbin/init" || parar "não copiou ia/caixa/dentro/init"
  chown 0:0 -- "$raiz/caixa/dentro.py" "$raiz/sbin/init" \
    && chmod 0444 -- "$raiz/caixa/dentro.py" && chmod 0555 -- "$raiz/sbin/init" \
    || parar "não ajustou dono e modos de /caixa/dentro.py e /sbin/init"
}

# Conferências

caminho_proibido() {
  # caminho_proibido CAMINHO: verdadeiro se o caminho não pode estar na raiz. Sem
  # distinguir maiúsculas (.PEM, /ROOT/, Credentials).
  local minusculo="${1,,}"
  case "$minusculo/" in
    */root/* | */home/* | *gcloud* | *.ssh* | *credentials*) return 0 ;;
  esac
  case "$minusculo" in
    *.pem | *.key) return 0 ;;
  esac
  return 1
}

conferir_etc() {
  # De /etc só entra /etc/fonts. Nomes resolvidos pela raiz fariam a sonda "conseguir".
  local raiz="$1" nome sobra
  for nome in "${PROIBIDOS_EM_ETC[@]}"; do
    if [ -e "$raiz/etc/$nome" ] || [ -L "$raiz/etc/$nome" ]; then
      parar "conteúdo proibido: /etc/$nome na raiz (a sonda resolveria nomes por ele; de /etc só entra /etc/fonts)"
    fi
  done
  if [ -L "$raiz/etc" ] || { [ -e "$raiz/etc" ] && [ ! -d "$raiz/etc" ]; }; then
    parar "conteúdo proibido: /etc na raiz não é uma pasta"
  fi
  if [ -d "$raiz/etc" ]; then
    sobra="$(find "$raiz/etc" -mindepth 1 -maxdepth 1 ! -name fonts -print -quit)" \
      || parar "o find falhou em /etc da raiz"
    [ -z "$sobra" ] || parar "conteúdo proibido: /etc/${sobra##*/} na raiz (de /etc só entra /etc/fonts)"
  fi
}

conferir_caminhos() {
  # Nenhum caminho da raiz, nem o alvo de uma ligação, pode ser proibido (caminho_proibido).
  local raiz="$1" lista caminho relativo alvo
  lista="$(mktemp)" || parar "sem arquivo temporário"
  listar "$lista" "$raiz" -mindepth 1
  while IFS= read -r -d '' caminho; do
    relativo="/${caminho#"$raiz"/}"
    if caminho_proibido "$relativo"; then
      rm -f -- "$lista"
      parar "conteúdo proibido: $relativo"
    fi
    if [ -L "$caminho" ]; then
      alvo="$(readlink -- "$caminho")"
      if caminho_proibido "$alvo"; then
        rm -f -- "$lista"
        parar "conteúdo proibido: $relativo aponta para $alvo"
      fi
    fi
  done < "$lista"
  rm -f -- "$lista"
}

conferir_bits() {
  local raiz="$1" achado
  achado="$(find "$raiz" -perm /6000 -print -quit)" || parar "o find falhou em $raiz"
  [ -z "$achado" ] || parar "bit setuid ou setgid na raiz: /${achado#"$raiz"/}"
}

conferir_conteudo() {
  # conferir_conteudo RAIZ: /etc, caminhos proibidos e bits setuid e setgid.
  conferir_etc "$1"
  conferir_caminhos "$1"
  conferir_bits "$1"
}

conferir_com_chroot() {
  # Roda, dentro da raiz, o que a máquina virtual vai rodar. Define POPPLER e PYTHON.
  local raiz="$1" saida
  saida="$(na_raiz "$raiz" /usr/bin/python3 -I -B -S -c "$IMPORTACOES" 2>&1)" \
    || parar "o Python da raiz não importa o que o programa de dentro usa: $(ultima_linha "$saida")"
  saida="$(na_raiz "$raiz" /usr/bin/python3 -I -B -S /caixa/dentro.py --help 2>&1)" \
    || parar "o dentro.py não carrega na raiz: $(ultima_linha "$saida")"
  saida="$(na_raiz "$raiz" /usr/bin/pdftoppm -v 2>&1)" \
    || parar "pdftoppm -v não roda na raiz: $(ultima_linha "$saida")"
  POPPLER="$(printf '%s\n' "$saida" | sed -n 's/^pdftoppm version \([A-Za-z0-9._+~:-]\{1,64\}\)$/\1/p' | sed -n 1p)"
  [ -n "$POPPLER" ] || parar "pdftoppm -v não disse a versão: $(ultima_linha "$saida")"
  saida="$(na_raiz "$raiz" /usr/bin/pdfinfo -v 2>&1)" \
    || parar "pdfinfo -v não roda na raiz: $(ultima_linha "$saida")"
  saida="$(na_raiz "$raiz" /bin/mount --version 2>&1)" \
    || parar "/bin/mount não roda na raiz: $(ultima_linha "$saida")"
  na_raiz "$raiz" /bin/dash -c 'exit 0' || parar "/bin/dash não roda na raiz"
  PYTHON="$(na_raiz "$raiz" /usr/bin/python3 -I -B -S -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>&1)" \
    || parar "o Python da raiz não disse a versão: $(ultima_linha "$PYTHON")"
  [[ "$PYTHON" =~ ^3\.10\.[0-9]+$ ]] || parar "o Python da raiz não é o 3.10 ($PYTHON)"
  # Uma ligação quebrada não impede nada do que foi conferido acima: só avisa.
  saida="$(na_raiz "$raiz" /usr/bin/python3 -I -B -S -c "$LIGACOES_QUEBRADAS" 2>&1)" \
    || echo "AVISO: ligação quebrada na raiz: $(ultima_linha "$saida")"
}

# Saídas

gerar_imagem() {
  # raiz.ext4 do tamanho da raiz vezes 1,3 mais 16 MB, sem diário, só de leitura.
  local raiz="$1" destino="$2" megas
  megas="$(du -sm -- "$raiz" | cut -f1)" || parar "não mediu a raiz"
  megas=$((megas * 13 / 10 + 16))
  rm -f -- "$destino/raiz.ext4"
  truncate -s "${megas}M" "$destino/raiz.ext4" || parar "não criou raiz.ext4 com $megas MB"
  mkfs.ext4 -q -F -O ^has_journal -L raiz -U "$UUID_DA_RAIZ" -E root_owner=0:0 -d "$raiz" "$destino/raiz.ext4" \
    || parar "mkfs.ext4 falhou em raiz.ext4 ($megas MB)"
  chmod 0444 -- "$destino/raiz.ext4" || parar "não ajustou o modo de raiz.ext4"
}

gerar_conteudo() {
  # raiz.conteudo.txt: sha256sum de cada arquivo comum, em ordem de caminho, a partir da
  # raiz. Define ARQUIVOS (quantos são).
  local raiz="$1" destino="$2" lista
  lista="$(mktemp)" || parar "sem arquivo temporário"
  (cd "$raiz" && find . -type f -print0) > "$lista" || parar "o find falhou na raiz"
  rm -f -- "$destino/raiz.conteudo.txt"
  (cd "$raiz" && LC_ALL=C sort -z < "$lista" | xargs -0 -r sha256sum --) > "$destino/raiz.conteudo.txt" \
    || parar "não gerou raiz.conteudo.txt"
  chmod 0444 -- "$destino/raiz.conteudo.txt" || parar "não ajustou o modo de raiz.conteudo.txt"
  ARQUIVOS="$(tr -cd '\0' < "$lista" | wc -c)"
  rm -f -- "$lista"
}

sha256_de() {
  sha256sum -- "$1" | cut -c1-64
}

principal() {
  local raiz sha bytes
  ler_argumentos "$@"
  # Antes de tudo, o par velho sai: uma falha daqui em diante nunca deixa um raiz.ext4 e
  # um raiz.conteudo.txt velhos, nem um par pela metade (o trap tira o que for novo).
  SAIDAS=(raiz.ext4 raiz.conteudo.txt)
  apagar_saidas || parar "não deu para apagar raiz.ext4 e raiz.conteudo.txt antigos em $DESTINO"
  exigir_root
  CHROOT="$(command -v chroot)" || parar "o sistema não tem chroot"
  command -v mkfs.ext4 >/dev/null || parar "o sistema não tem mkfs.ext4"
  exigir_programas "${PROGRAMAS_DA_RAIZ[@]}"
  [ -f "$REPO/ia/caixa/dentro/dentro.py" ] && [ -f "$REPO/ia/caixa/dentro/init" ] \
    || parar "REPO sem ia/caixa/dentro/dentro.py ou ia/caixa/dentro/init"
  carregar_copiar
  preparar_trabalho
  raiz="$TRABALHO/raiz"
  mkdir -m 0755 -- "$raiz" || parar "não criou a raiz em $TRABALHO"
  criar_esqueleto "$raiz"
  mkdir -p -- "$raiz/sbin" "$raiz/trabalho" || parar "não criou /sbin e /trabalho na raiz"
  copiar_programas "$raiz" "${PROGRAMAS_DA_RAIZ[@]}"
  copiar_biblioteca_padrao "$raiz"
  ligar_python "$raiz"
  copiar_dados_do_poppler "$raiz"
  copiar_fontes "$raiz"
  ajustar_modos "$raiz"
  copiar_programa_de_dentro "$raiz"
  conferir_conteudo "$raiz"
  conferir_com_chroot "$raiz"
  gerar_imagem "$raiz" "$DESTINO"
  gerar_conteudo "$raiz" "$DESTINO"
  sha="$(sha256_de "$DESTINO/raiz.ext4")" || parar "não leu raiz.ext4"
  bytes="$(stat -c %s -- "$DESTINO/raiz.ext4")" || parar "não leu o tamanho de raiz.ext4"
  CONCLUIU=1
  echo "RAIZ PROGRAMAS dentro_sha256=$(sha256_de "$raiz/caixa/dentro.py") init_sha256=$(sha256_de "$raiz/sbin/init")"
  echo "RAIZ sha256=$sha bytes=$bytes arquivos=$ARQUIVOS poppler=$POPPLER python=$PYTHON"
}

# Rodado como programa (e não carregado com source), monta.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  principal "$@"
fi
