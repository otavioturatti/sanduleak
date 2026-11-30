# Simulador do módulo de ingestão: só biblioteca padrão do Python. O acervo entra por volume.
FROM python:3.12-slim
WORKDIR /app
COPY ia/ /app/ia/
RUN find /app/ia -type d \( -name testes -o -name __pycache__ \) -prune -exec rm -rf {} +
USER nobody
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8120
ENTRYPOINT ["python", "-m", "ia.simulador"]
