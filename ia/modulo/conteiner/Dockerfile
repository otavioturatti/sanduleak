FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY ia/modulo/conteiner/requisitos.txt /tmp/requisitos.txt
RUN pip install --no-cache-dir --only-binary=:all: -r /tmp/requisitos.txt && rm /tmp/requisitos.txt
WORKDIR /app
COPY ia/__init__.py ia/__init__.py
COPY ia/comum/__init__.py ia/comum/pontos.py ia/comum/ficticios.py ia/comum/ficticios.json ia/comum/
COPY ia/contrato/__init__.py ia/contrato/esquema.py ia/contrato/acesso.py ia/contrato/impresso.py ia/contrato/
COPY ia/modulo/*.py ia/modulo/
USER 65534:65534
EXPOSE 8080
ENTRYPOINT ["python", "-X", "utf8", "-m", "ia.modulo"]
