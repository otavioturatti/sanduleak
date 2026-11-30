# Painel da demonstração: só biblioteca padrão do Python.
FROM python:3.12-slim
WORKDIR /app
COPY painel/ /app/painel/
RUN rm -rf /app/painel/testes && mkdir -p /dados && chown nobody:nogroup /dados
USER nobody
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8200
# sem -I: o modo isolado tira /app do caminho e o pacote painel não é achado
ENTRYPOINT ["python", "-m", "painel"]
