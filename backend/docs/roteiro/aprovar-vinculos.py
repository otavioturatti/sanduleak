"""
Aprova, de uma vez, tudo o que está esperando o time na fila de revisão (vínculo de criança e selo de
profissional), contra o back real de pé (docker compose). Só dado fictício.

Usa uma conta de revisor fixa (revisor.local@exemplo.test), criada na primeira vez que o script roda; nas
próximas, só entra com ela de novo. Lê o link e o código do login no simulador de e-mail e SMS
(deploy/caixa-de-saida/), do mesmo jeito que a tela faria.

Uso, na pasta backend, com a API (docker compose) de pé:
    python docs/roteiro/aprovar-vinculos.py
"""

import http.cookiejar
import json
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")

import os

# A origem precisa bater com App__Origem do contêiner "api" agora de pé: http://localhost:8080 sozinho, ou
# http://localhost:5173 com a sobreposição do front (ambiente/compose.front.yaml). Troque com a variável se precisar:
#   ORIGEM_API=http://localhost:5173 python docs/roteiro/aprovar-vinculos.py
ORIGIN = os.environ.get("ORIGEM_API", "http://localhost:8080")
BASE = "http://localhost:8080/api/v1"
ROOT = pathlib.Path(__file__).resolve().parents[2]
OUTBOX = ROOT / "deploy" / "caixa-de-saida"

REVISOR_EMAIL = "revisor.local@exemplo.test"
REVISOR_PHONE = "+5511999990000"
BASE_DA_DECISAO = "Aprovado pelo script de desenvolvimento (aprovar-vinculos.py). So dado ficticio."


def chamar(jar, metodo, caminho, corpo=None):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    dados = json.dumps(corpo).encode() if corpo is not None else None
    cabecalhos = {"Origin": ORIGIN}
    if dados is not None:
        cabecalhos["Content-Type"] = "application/json"
    pedido = urllib.request.Request(BASE + caminho, data=dados, headers=cabecalhos, method=metodo)
    try:
        with opener.open(pedido, timeout=60) as r:
            status, corpo_bruto = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, corpo_bruto = e.code, e.read()
    return status, (json.loads(corpo_bruto) if corpo_bruto else None)


def ultima_mensagem(contato, desde):
    for _ in range(30):
        arquivos = sorted(OUTBOX.glob("*.txt"), key=lambda f: f.stat().st_mtime, reverse=True)
        for arquivo in arquivos:
            if arquivo.stat().st_mtime < desde:
                break
            texto = arquivo.read_text(encoding="utf-8")
            if f"para: {contato}" in texto:
                return texto
        time.sleep(1)
    raise RuntimeError(f"Nenhum aviso chegou para {contato}. A API e o worker estão de pé?")


def codigo_em(texto):
    return re.search(r"\b(\d{6})\b", texto).group(1)


def entrar_como_revisor():
    jar = http.cookiejar.CookieJar()
    agora = time.time() - 1
    status, resposta = chamar(jar, "POST", "/auth/link", {"email": REVISOR_EMAIL, "celular": REVISOR_PHONE})
    if status != 202:
        raise RuntimeError(f"Pedir o link falhou: {status} {resposta}. A origem usada foi {ORIGIN}: confira com ORIGEM_API.")
    token = ultima_mensagem(REVISOR_EMAIL, agora).split("#t=")[1].strip()
    antes_do_codigo = time.time() - 1
    status, resposta = chamar(jar, "POST", "/auth/link/confirm", {"token": token, "deviceId": "script-aprovar-vinculos"})
    if status == 202:
        codigo = codigo_em(ultima_mensagem(REVISOR_PHONE, antes_do_codigo))
        chamar(jar, "POST", "/auth/device/confirm", {"token": token, "deviceId": "script-aprovar-vinculos", "codigo": codigo})
    elif status != 204:
        raise RuntimeError(f"Login do revisor falhou: {status} {resposta}")
    return jar


def garantir_revisor():
    resultado = subprocess.run(
        ["docker", "compose", "-f", "deploy/compose.yaml", "--env-file", "deploy/.env", "run", "--rm", "api",
         "criar-revisor", REVISOR_EMAIL, REVISOR_PHONE],
        cwd=ROOT, capture_output=True, text=True,
    )
    # Aviso benigno do Npgsql em imagem sem GSSAPI (não impede nada; o mesmo passo de migrar já mostra isso).
    linhas = [l for l in (resultado.stdout + resultado.stderr).strip().splitlines() if "libgssapi" not in l and "Cannot load library" not in l]
    print(f"Conta de revisor: {linhas[-1] if linhas else '(sem saída)'}")


def aprovar_tudo(jar):
    total = 0
    for tipo in ("vinculo", "selo"):
        cursor = None
        while True:
            caminho = f"/review/queue?tipo={tipo}" + (f"&cursor={cursor}" if cursor else "")
            status, pagina = chamar(jar, "GET", caminho)
            if status != 200:
                print(f"Não consegui ler a fila de {tipo}: {status} {pagina}")
                break
            for item in pagina["items"]:
                status, _ = chamar(jar, "POST", f"/review/{item['itemId']}/decision",
                                    {"decisao": "aprovado", "base": BASE_DA_DECISAO})
                nome = item.get("nome") or item["subjectId"]
                print(f"{'aprovado' if status == 204 else f'FALHOU ({status})'}: {tipo} de {nome}")
                if status == 204:
                    total += 1
            cursor = pagina.get("nextCursor")
            if not cursor:
                break
    return total


def main():
    if not OUTBOX.exists():
        print(f"Pasta não existe: {OUTBOX}. A API precisa estar de pé (docker compose).")
        return
    garantir_revisor()
    jar = entrar_como_revisor()
    total = aprovar_tudo(jar)
    print(f"\n{total} item(ns) aprovado(s)." if total else "\nNada esperando na fila.")


if __name__ == "__main__":
    main()
