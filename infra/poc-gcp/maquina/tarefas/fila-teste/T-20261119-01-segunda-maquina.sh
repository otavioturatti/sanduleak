#!/bin/bash
# Teste da segunda máquina: prova que ela nasce da imagem, lê só a fila dela e
# mede a velocidade de leitura do disco novo (250 GB pd-ssd).
echo "== máquina $(hostname), fila '$(curl -sf -H 'Metadata-Flavor: Google' http://metadata.google.internal/computeMetadata/v1/instance/attributes/fila)', zona $(curl -sf -H 'Metadata-Flavor: Google' http://metadata.google.internal/computeMetadata/v1/instance/zone | sed 's#.*/##')"
echo "== placa: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader)"
echo "== disco: $(df -h / | tail -1)"
echo "== docker: $(docker --version)"; docker images --format '   {{.Repository}}:{{.Tag}} {{.Size}}'
echo "== modelos do ollama no disco: $(du -sh /dados/ollama | cut -f1)"
f="$(find /dados/ollama -type f -size +3G | head -1)"
echo "== arquivo de teste: $(ls -la "$f" | awk '{print $5}') bytes"
echo "== primeira leitura (o disco novo ainda busca os blocos na imagem)"; dd if="$f" of=/dev/null bs=4M 2>&1 | tail -1
sync; echo 3 > /proc/sys/vm/drop_caches
echo "== segunda leitura, sem cache (velocidade do disco em si)"; dd if="$f" of=/dev/null bs=4M 2>&1 | tail -1
echo "== escrita de 4 GB"; dd if=/dev/zero of=/dados/teste-escrita bs=4M count=1000 oflag=direct 2>&1 | tail -1; rm -f /dados/teste-escrita
echo "== tarefas que esta máquina enxerga na fila dela:"; gcloud storage ls "gs://sanduleak-exemplo-poc/tarefas/teste/" 2>&1 | sed 's#.*/##'
