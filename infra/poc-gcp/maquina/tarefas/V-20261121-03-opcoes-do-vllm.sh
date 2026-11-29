#!/bin/bash
# Lista as opcoes do servidor vLLM desta versao que falam de reaproveitamento de pedidos ja vistos
# (prefix caching), para o servidor poder ficar de pe entre repeticoes sem reaproveitar nada.
docker run --rm --entrypoint vllm vllm/vllm-openai:latest serve --help 2>&1 | grep -i -B1 -A3 "prefix" | head -40
echo "versao: $(docker run --rm --entrypoint python3 vllm/vllm-openai:latest -c "import vllm; print(vllm.__version__)" 2>/dev/null | tail -1)"
