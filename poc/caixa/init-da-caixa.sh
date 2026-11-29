#!/bin/dash
# RASCUNHO DE TESTE, DESCARTÁVEL (23/11/2026). Não é código do produto.
#
# Primeiro e único programa da máquina virtual leve do teste de partida da caixa.
# A máquina virtual não tem dispositivo de rede. Ela recebe três discos:
#   /dev/vda  a raiz, só de leitura (a mesma imagem para todos os documentos)
#   /dev/vdb  o PDF, só de leitura (o tamanho vem na variável pdf_len, pela linha do núcleo)
#   /dev/vdc  a saída, onde vão os pontos de imagem crus de cada página
# O que sai, em sequência: a marca de início, uma imagem PPM por página e a marca de fim
# com o código de saída do pdftoppm. Cada pedaço é gravado com sincronização, para o lado
# de fora enxergar a página assim que ela termina.
[ -b /dev/vdb ] || /bin/mount -t devtmpfs dev /dev 2>/dev/null
ENT=/dev/vdb
SAI=/dev/vdc
if [ "$(/bin/head -c 4 /dev/vdc 2>/dev/null)" = "%PDF" ]; then
  ENT=/dev/vdc
  SAI=/dev/vdb
fi
{
  printf 'CAIXA-INICIO\n'
  /bin/head -c "${pdf_len:-0}" "$ENT" | /bin/pdftoppm -r 150 -
  printf 'CAIXA-FIM %s\n' "$?"
} | /bin/dd of="$SAI" bs=64k oflag=dsync 2>/dev/null
/bin/sync
# Ao sair daqui o núcleo reinicia (panic=-1) e o Firecracker encerra. O medidor
# mata o processo antes disso, assim que lê a marca de fim.
