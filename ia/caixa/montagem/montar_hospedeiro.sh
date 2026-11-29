#!/bin/bash
# Monta a imagem do contêiner do serviço da caixa, o hospedeiro (Tarefa 12 do plano da
# caixa), e põe na pasta da versão os perfis com que o contêiner roda.
#
# Uso: montar_hospedeiro.sh DESTINO REPO
#
# DESTINO é a pasta da versão em montagem (na Tarefa 14, /opt/caixa/montagem/nova); REPO é
# a raiz do repositório aberto na máquina. Precisa de root (chroot, e tudo na imagem é de
# root), do python3.10 do sistema e do Docker. Carrega o montar_raiz.sh e usa as mesmas
# funções: o mesmo esqueleto e a mesma biblioteca padrão aparada.
#
# Em ordem, numa pasta temporária que sai no fim (em qualquer saída):
#   1. raiz da imagem: esqueleto com /usr unificado; dash, unshare, mount e python3.10
#      (com o copiar.sh); /usr/lib/python3.10 aparada como na raiz da máquina virtual;
#      /usr/bin/python3 ligado a python3.10; /etc/mtab ligado a /proc/self/mounts (o
#      libmount do mount precisa); pontos de montagem /run/caixa, /run/segredo e /versoes;
#   2. em /app: ia/__init__.py, ia/comum/ e ia/caixa/, sem testes/ (em nenhum nível),
#      dentro/, montagem/ e __pycache__; e o entrada.sh em /app/entrada.sh, sem \r;
#   3. tudo de root, sem escrita para grupo e outros e sem bit setuid ou setgid; nenhum
#      caminho proibido (as regras do montar_raiz.sh);
#   4. conferência com chroot: dash -n no entrada.sh; unshare e mount rodam; o Python é o
#      3.10 e importa ia.caixa.hospedeiro.partida a partir de /app;
#   5. os perfis do contêiner na pasta da versão (0444): seccomp-caixa.json só se for
#      igual ao que o gerar_seccomp.py produz a partir do perfil padrão do Docker 29.1.3
#      (base com o SHA-256 conferido), e apparmor-caixa sem \r, que precisa definir o
#      perfil caixa-jailer;
#   6. docker import com WORKDIR /app e ENTRYPOINT ["/bin/dash", "/app/entrada.sh"], como
#      caixa-hospedeiro:montagem, e docker save para hospedeiro.tar (0444). O serviço e a
#      sonda nunca rodam por essa etiqueta (o docker load religa a etiqueta): rodam pelo id
#      que vai para o manifesto.
# Imprime, por último, "IMAGEM id=<sha256:...>". Qualquer falha imprime
# "PARADO: <motivo>" e devolve 1. Nenhum segredo passa por aqui.
set -u
MONTAGEM_DO_HOSPEDEIRO="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
# shellcheck source=montar_raiz.sh
source "$MONTAGEM_DO_HOSPEDEIRO/montar_raiz.sh" || { echo "PARADO: não carregou o montar_raiz.sh"; exit 1; }

NOME_DO_ROTEIRO=montar_hospedeiro.sh
PROGRAMAS_DO_HOSPEDEIRO=(/usr/bin/dash /usr/bin/unshare /usr/bin/mount /usr/bin/python3.10)
ETIQUETA=caixa-hospedeiro:montagem
PERFIL_ESPERADO=caixa-jailer
IMAGEM_MONTADA=""

copiar_aplicacao() {
  # /app: ia/__init__.py, ia/comum e ia/caixa, sem testes, dentro, montagem nem
  # __pycache__; e /app/entrada.sh.
  local raiz="$1"
  mkdir -p -- "$raiz/app" || parar "não criou /app na imagem"
  tar -C "$REPO" --exclude=testes --exclude=ia/caixa/dentro --exclude=ia/caixa/montagem \
    --exclude=__pycache__ --exclude='*.pyc' -cf - ia/__init__.py ia/comum ia/caixa \
    | tar -C "$raiz/app" -xf - || parar "não copiou o código do hospedeiro para /app"
  tr -d '\r' < "$REPO/ia/caixa/montagem/entrada.sh" > "$raiz/app/entrada.sh" \
    || parar "não copiou o entrada.sh para /app/entrada.sh"
}

conferir_hospedeiro_com_chroot() {
  local raiz="$1" saida python
  saida="$(na_raiz "$raiz" /bin/dash -n /app/entrada.sh 2>&1)" \
    || parar "o entrada.sh não passa no dash -n: $(ultima_linha "$saida")"
  saida="$(na_raiz "$raiz" /usr/bin/unshare --version 2>&1)" \
    || parar "unshare não roda na imagem: $(ultima_linha "$saida")"
  saida="$(na_raiz "$raiz" /bin/mount --version 2>&1)" \
    || parar "/bin/mount não roda na imagem: $(ultima_linha "$saida")"
  python="$(na_raiz "$raiz" /usr/bin/python3 -I -B -S -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>&1)" \
    || parar "o Python da imagem não disse a versão: $(ultima_linha "$python")"
  [[ "$python" =~ ^3\.10\.[0-9]+$ ]] || parar "o Python da imagem não é o 3.10 ($python)"
  saida="$(na_raiz "$raiz" /bin/dash -c 'cd /app && exec /usr/bin/python3 -B -s -c "import ia.caixa.hospedeiro.partida"' 2>&1)" \
    || parar "o hospedeiro não carrega na imagem: $(ultima_linha "$saida")"
}

preparar_perfis() {
  # seccomp-caixa.json (igual ao gerado) e apparmor-caixa (perfil caixa-jailer) na pasta
  # da versão, 0444.
  local destino="$1" gerado="$TRABALHO/seccomp-caixa.json" perfil="$TRABALHO/apparmor-caixa"
  (cd "$REPO" && python3 -E -B -s -m ia.caixa.montagem.gerar_seccomp --saida "$gerado") >/dev/null 2>&1 \
    || parar "o gerar_seccomp.py recusou o perfil base (não é o do Docker 29.1.3?)"
  cmp -s "$gerado" <(tr -d '\r' < "$REPO/ia/caixa/montagem/seccomp-caixa.json") \
    || parar "o seccomp-caixa.json do repositório não é o que o gerar_seccomp.py produz"
  tr -d '\r' < "$REPO/ia/caixa/montagem/apparmor-caixa" > "$perfil" || parar "não leu o apparmor-caixa"
  grep -q "^profile $PERFIL_ESPERADO " "$perfil" || parar "o apparmor-caixa não define o perfil $PERFIL_ESPERADO"
  rm -f -- "$destino/seccomp-caixa.json" "$destino/apparmor-caixa"
  install -m 0444 -- "$gerado" "$destino/seccomp-caixa.json" \
    && install -m 0444 -- "$perfil" "$destino/apparmor-caixa" \
    || parar "não pôs os perfis em $destino"
}

montar_imagem() {
  # docker import da raiz (tudo de root) e docker save; define IMAGEM_MONTADA.
  local raiz="$1" destino="$2" imagem depois
  tar --numeric-owner --owner=0 --group=0 -C "$raiz" -cf - . \
    | docker import --change 'WORKDIR /app' --change 'ENTRYPOINT ["/bin/dash", "/app/entrada.sh"]' - "$ETIQUETA" >/dev/null \
    || parar "docker import falhou"
  imagem="$(docker image inspect --format '{{.Id}}' "$ETIQUETA" 2>/dev/null)" \
    || parar "docker image inspect $ETIQUETA falhou"
  [[ "$imagem" =~ ^sha256:[0-9a-f]{64}$ ]] || parar "id da imagem fora do formato: $imagem"
  rm -f -- "$destino/hospedeiro.tar"
  docker save -o "$destino/hospedeiro.tar" "$ETIQUETA" || parar "docker save falhou"
  chmod 0444 -- "$destino/hospedeiro.tar" || parar "não ajustou o modo de hospedeiro.tar"
  # A etiqueta não pode ter mudado de imagem no meio (outro import ao mesmo tempo).
  depois="$(docker image inspect --format '{{.Id}}' "$ETIQUETA" 2>/dev/null)" || depois=""
  [ "$depois" = "$imagem" ] || parar "a etiqueta $ETIQUETA mudou de imagem durante o docker save"
  IMAGEM_MONTADA="$imagem"
}

principal() {
  local raiz
  ler_argumentos "$@"
  # Como no montar_raiz.sh: as saídas velhas saem antes de tudo, e uma falha no meio não
  # deixa nenhuma (o trap tira as novas).
  SAIDAS=(hospedeiro.tar seccomp-caixa.json apparmor-caixa)
  apagar_saidas || parar "não deu para apagar hospedeiro.tar e os perfis antigos em $DESTINO"
  exigir_root
  CHROOT="$(command -v chroot)" || parar "o sistema não tem chroot"
  command -v docker >/dev/null || parar "o sistema não tem docker"
  exigir_programas "${PROGRAMAS_DO_HOSPEDEIRO[@]}"
  local arquivo
  for arquivo in ia/caixa/montagem/entrada.sh ia/caixa/montagem/seccomp-caixa.json \
      ia/caixa/montagem/apparmor-caixa ia/caixa/hospedeiro/partida.py ia/comum/pontos.py; do
    [ -f "$REPO/$arquivo" ] || parar "REPO sem $arquivo"
  done
  carregar_copiar
  preparar_trabalho
  raiz="$TRABALHO/raiz"
  mkdir -m 0755 -- "$raiz" || parar "não criou a raiz da imagem em $TRABALHO"
  criar_esqueleto "$raiz"
  mkdir -p -- "$raiz/etc" "$raiz/run/caixa" "$raiz/run/segredo" "$raiz/versoes" \
    || parar "não criou /etc, /run/caixa, /run/segredo e /versoes na imagem"
  ln -s /proc/self/mounts "$raiz/etc/mtab" || parar "não ligou /etc/mtab"
  copiar_programas "$raiz" "${PROGRAMAS_DO_HOSPEDEIRO[@]}"
  copiar_biblioteca_padrao "$raiz"
  ligar_python "$raiz"
  copiar_aplicacao "$raiz"
  ajustar_modos "$raiz"
  chmod 0555 -- "$raiz/app/entrada.sh" || parar "não ajustou o modo de /app/entrada.sh"
  conferir_caminhos "$raiz"
  conferir_bits "$raiz"
  conferir_hospedeiro_com_chroot "$raiz"
  preparar_perfis "$DESTINO"
  montar_imagem "$raiz" "$DESTINO"
  CONCLUIU=1
  echo "IMAGEM id=$IMAGEM_MONTADA"
}

# Rodado como programa (e não carregado com source), monta.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  principal "$@"
fi
