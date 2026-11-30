"""Gera o demo/.env da pilha da demonstração, com segredos novos e aleatórios.

Uso:
    python demo/gerar_env.py --local                 # na sua máquina: http://localhost:8080
    python demo/gerar_env.py --dominio demo.exemplo  # na máquina da demo, com HTTPS automático

Nunca sobrescreve um .env que já existe: apague o antigo de propósito se quiser gerar outro (os dados do
banco foram criados com as senhas antigas).
"""
import argparse
import re
import secrets
import sys
from pathlib import Path

DOMINIO_VALIDO = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def _valores(dominio):
    segredos = {
        "SENHA_ADMIN": secrets.token_urlsafe(24),
        "SENHA_OWNER": secrets.token_urlsafe(24),
        "SENHA_APP": secrets.token_urlsafe(24),
        "SENHA_WORKER": secrets.token_urlsafe(24),
        "SENHA_REVIEW": secrets.token_urlsafe(24),
        "SENHA_AUDIT": secrets.token_urlsafe(24),
        "S3_ACCESS_KEY": secrets.token_hex(16),
        "S3_SECRET_KEY": secrets.token_hex(32),
        "INGESTAO_CODIGO": secrets.token_hex(32),
        "CHAVE_DE_INDICE": secrets.token_urlsafe(36),
    }
    if dominio is None:
        modo = {"ORIGEM": "http://localhost:8080", "COOKIE_SEGURO": "false", "AMBIENTE": "Development",
                "SITE": "http://:80", "PORTA_HTTP": "8080", "PORTA_HTTPS": "8443", "PAINEL_ALVO": "3"}
    else:
        modo = {"ORIGEM": f"https://{dominio}", "COOKIE_SEGURO": "true", "AMBIENTE": "Production",
                "SITE": dominio, "PORTA_HTTP": "80", "PORTA_HTTPS": "443", "PAINEL_ALVO": "40"}
    contatos = {"REVISOR_EMAIL": f"demo-revisor-{secrets.token_hex(3)}@exemplo.invalid",
                "REVISOR_CELULAR": "+55349" + str(10_000_000 + secrets.randbelow(89_999_999)),
                # o back conta as entradas pelo IP da conexão, e atrás do Caddy todos chegam com o mesmo IP
                "LIMITE_LOGIN": "120"}
    return {**segredos, **modo, **contatos}


def gerar(arquivo, dominio):
    arquivo = Path(arquivo)
    if dominio is not None and not DOMINIO_VALIDO.fullmatch(dominio):
        raise SystemExit(f"RECUSADO: '{dominio}' não é um nome de domínio (só o nome, sem https:// e sem barra)")
    if arquivo.exists():
        raise SystemExit(f"RECUSADO: {arquivo} já existe; apague de propósito para gerar outro")
    linhas = ["# Gerado por demo/gerar_env.py. Não versione este arquivo."]
    linhas += [f"{chave}={valor}" for chave, valor in _valores(dominio).items()]
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return arquivo


def principal(argv=None):
    analisador = argparse.ArgumentParser(description="Gera o demo/.env da demonstração.")
    modo = analisador.add_mutually_exclusive_group(required=True)
    modo.add_argument("--local", action="store_true")
    modo.add_argument("--dominio")
    analisador.add_argument("--saida", type=Path, default=Path(__file__).resolve().with_name(".env"))
    opcoes = analisador.parse_args(argv)
    arquivo = gerar(opcoes.saida, None if opcoes.local else opcoes.dominio)
    print(f"gravado: {arquivo}")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
