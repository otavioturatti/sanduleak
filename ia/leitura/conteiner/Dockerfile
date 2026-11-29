FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY ia/leitura/conteiner/requisitos.txt /tmp/requisitos.txt
RUN pip install --no-cache-dir -r /tmp/requisitos.txt && rm /tmp/requisitos.txt
WORKDIR /app
COPY ia/__init__.py ia/__init__.py
COPY ia/comum/*.py ia/comum/
COPY ia/leitura/*.py ia/leitura/
COPY poc/testes/conferir_leitura.py poc/testes/juntar_nomes.py poc/testes/medir.py poc/testes/conferir_datas.py poc/testes/
COPY poc/laudos-sinteticos/catalogo_exames.json poc/laudos-sinteticos/
COPY poc/preparo/endireitar.py poc/preparo/
USER 65534:65534
ENTRYPOINT ["python", "-X", "utf8", "-m", "ia.leitura"]
