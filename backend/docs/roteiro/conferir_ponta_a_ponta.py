"""Confere, contra a pilha local de pé, o mesmo caminho do guia de teste do Arthur (só dado fictício).

Uso, na pasta backend, com a API (docker compose) e o simulador do motor rodando:
    python docs/roteiro/conferir_ponta_a_ponta.py

Lê os links e códigos que caem em deploy/caixa-de-saida (o simulador de e-mail e SMS), cria a conta de revisor
pelo comando "criar-revisor" e imprime uma linha por passo: OK ou FALHOU com o status recebido.
Respeita o limite de 5 pedidos de login por minuto: espera e repete quando a API responde 429.
"""
import http.cookiejar
import json
import pathlib
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = "http://localhost:8080/api/v1"
ORIGIN = "http://localhost:8080"
ROOT = pathlib.Path(__file__).resolve().parents[2]
OUTBOX = ROOT / "deploy" / "caixa-de-saida"
PROOF = ROOT / "docs" / "exemplos" / "prova-ficticia.png"
LAUDOS = ROOT.parent / "sanduleak-simulador-2026-11-24-v2" / "sanduleak-simulador" / "ia" / "simulador" / "acervo" / "para-enviar"
RESULTS = []


class Person:
    def __init__(self, label):
        self.label = label
        self.email = f"{label}-{secrets.token_hex(4)}@exemplo.invalid"
        self.phone = "+55349" + str(10_000_000 + secrets.randbelow(89_999_999))
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method, path, body=None, raw=None, content_type=None, expect=None):
        data, headers = None, {"Origin": ORIGIN}
        if raw is not None:
            data, headers["Content-Type"] = raw, content_type
        elif body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        for _ in range(6):
            req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
            try:
                with self.opener.open(req, timeout=180) as r:
                    status, payload, ctype = r.status, r.read(), r.headers.get("Content-Type", "")
            except urllib.error.HTTPError as e:
                status, payload, ctype = e.code, e.read(), e.headers.get("Content-Type", "")
            if status != 429:
                break
            print(f"      (429: limite de 5 por minuto, esperando 61 s)")
            time.sleep(61)
        parsed = json.loads(payload) if payload and "json" in ctype else payload
        return status, parsed


def step(name, status, expected, detail=""):
    ok = status in (expected if isinstance(expected, tuple) else (expected,))
    RESULTS.append(ok)
    print(f"{'OK     ' if ok else 'FALHOU '} {name}: {status}{'' if ok else f' (esperado {expected}) {detail}'}")
    return ok


def last_message(contact, after):
    for _ in range(30):
        files = sorted(OUTBOX.glob("*.txt"), key=lambda f: f.stat().st_mtime)
        for f in reversed(files):
            if f.stat().st_mtime < after:
                break
            text = f.read_text(encoding="utf-8")
            if f"para: {contact}" in text:
                return text
        time.sleep(1)
    raise RuntimeError(f"nenhum aviso para {contact}")


def code_in(text):
    return re.search(r"\b(\d{6})\b", text.split("\n", 3)[-1]).group(1)


def login(p, device="aparelho-teste"):
    t0 = time.time() - 1
    step(f"{p.label}: pedir link", p.call("POST", "/auth/link", {"email": p.email, "celular": p.phone})[0], 202)
    token = last_message(p.email, t0).split("#t=")[1].strip()
    t1 = time.time() - 1
    status, _ = p.call("POST", "/auth/link/confirm", {"token": token, "deviceId": device})
    step(f"{p.label}: confirmar link (aparelho novo pede código)", status, (202, 204))
    if status == 202:
        code = code_in(last_message(p.phone, t1))
        step(f"{p.label}: confirmar código do aparelho", p.call("POST", "/auth/device/confirm",
             {"token": token, "deviceId": device, "codigo": code})[0], 204)


def step_up(p):
    t0 = time.time() - 1
    step(f"{p.label}: pedir código do dia", p.call("POST", "/auth/step-up", {})[0], 202)
    step(f"{p.label}: confirmar código do dia", p.call("POST", "/auth/step-up", {"codigo": code_in(last_message(p.phone, t0))})[0], 204)


def multipart(fields, files):
    boundary = "fronteira" + secrets.token_hex(8)
    out = b""
    for k, v in fields.items():
        out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    for k, (name, data) in files.items():
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{name}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + b"\r\n"
    return out + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def accept_invite(guardian, child, invited, kind, level):
    t0 = time.time() - 1
    step(f"família: convidar {invited.label}", guardian.call("POST", f"/children/{child}/invites",
         {"contato": invited.email, "tipoContato": "email", "tipoUsuario": kind, "nivel": level})[0], 201)
    token = last_message(invited.email, t0).split("#c=")[1].strip()
    t1 = time.time() - 1
    step(f"{invited.label}: aceitar convite, passo 1 (pede o código)",
         invited.call("POST", f"/invites/{token}/accept", {"contato": invited.email})[0], 202)
    code = code_in(last_message(invited.email, t1))
    body = {"codigo": code, "nome": f"{invited.label.capitalize()} Fictício", "email": invited.email,
            "celular": invited.phone, "deviceId": "aparelho-teste"}
    t2 = time.time() - 1
    status, answer = invited.call("POST", f"/invites/{token}/accept", body)
    asked = isinstance(answer, dict) and answer.get("precisaCodigo") is True and answer.get("canal") == "sms"
    step(f"{invited.label}: aceitar convite, passo 2 (conta nova pede o código do celular)", status if asked else 0, 202)
    if status == 202:
        other = code_in(last_message(invited.phone, t2))
        step(f"{invited.label}: aceitar convite, passo 3 (com o código do celular)", invited.call(
            "POST", f"/invites/{token}/accept", {**body, "codigoDoOutroContato": other})[0], 204)


def main():
    family, revisor, prof, school = Person("familia"), Person("revisor"), Person("profissional"), Person("escola")

    print("== Login e histórico")
    login(family)
    proof = PROOF.read_bytes()
    body, ctype = multipart({"nome": "Criança Fictícia", "dataNascimento": "2020-03-14"},
                            {"certidao": ("certidao.png", proof), "documentoResponsavel": ("documento.png", proof)})
    status, created = family.call("POST", "/children", raw=body, content_type=ctype)
    step("família: criar histórico com as duas provas", status, 201)
    child = created["childId"]
    status, mine = family.call("GET", "/me/children")
    step("família: minhas crianças (aguardando conferência)", status, 200)
    step("família: sobre a criança antes da aprovação dá 404", family.call("GET", f"/children/{child}/about")[0], 404)

    print("== Fila do time (revisor)")
    subprocess.run(["docker", "compose", "-f", "deploy/compose.yaml", "--env-file", "deploy/.env", "run", "--rm", "api",
                    "criar-revisor", revisor.email, revisor.phone], cwd=ROOT, check=True, capture_output=True)
    login(revisor)
    status, page = revisor.call("GET", "/review/queue?tipo=vinculo")
    step("revisor: listar fila de vínculo", status, 200)
    items = page["items"]
    while page.get("nextCursor"):
        page = revisor.call("GET", f"/review/queue?tipo=vinculo&cursor={page['nextCursor']}")[1]
        items += page["items"]
    item = items[-1]
    step("revisor: ver a prova 1", revisor.call("GET", f"/review/{item['itemId']}/evidence?n=1")[0], 200)
    step("revisor: histórico da criança dá 404", revisor.call("GET", f"/children/{child}/about")[0], 404)
    step("revisor: aprovar vínculo", revisor.call("POST", f"/review/{item['itemId']}/decision",
         {"decisao": "aprovado", "base": "Certidão e documento conferem (teste)."})[0], 204)
    step("revisor: decidir de novo dá 409", revisor.call("POST", f"/review/{item['itemId']}/decision",
         {"decisao": "recusado", "base": "x"})[0], 409)

    print("== Cartão, laudo e conferência")
    step("família: escrever sobre a criança", family.call("POST", f"/children/{child}/about", {"conteudo": "Gosta de música."})[0], 201)
    step("família: ler sobre a criança", family.call("GET", f"/children/{child}/about")[0], 200)
    laudo = sorted(LAUDOS.glob("*/*.pdf"))[0].read_bytes()
    status, sent = family.call("POST", f"/children/{child}/documents", raw=laudo, content_type="application/pdf")
    step("família: enviar laudo ao motor", status, 202)
    doc = sent["documentId"]
    state = None
    for _ in range(90):
        state = family.call("GET", f"/documents/{doc}")[1]["status"]
        if state in ("aguardando_conferencia", "sem_leitura_automatica", "recusado"):
            break
        time.sleep(2)
    step(f"família: documento lido pelo motor ({state})", 200 if state == "aguardando_conferencia" else 0, 200)
    step("família: imagem da página 1", family.call("GET", f"/documents/{doc}/pages/1")[0], 200)
    status, readings = family.call("GET", f"/documents/{doc}/readings")
    step("família: leituras", status, 200)
    for pg in readings["paginas"]:
        for it in pg["itens"]:
            if it["situacao"] == "confirmar":
                decision = ({"decisao": "corrigido", "valorCorrigido": it["valor"] or 1} if it["exameId"]
                            else {"decisao": "nao_e_exame"})
                step(f"família: decidir item {it['ordem']} da página {pg['numero']}",
                     family.call("POST", f"/readings/{it['readingId']}/decision", decision)[0], 204)
        if pg["estado"] == "pronta":
            step(f"família: confirmar página {pg['numero']}", family.call("POST", f"/documents/{doc}/pages/{pg['numero']}/confirm",
                 {"dataColeta": "2026-03-14"})[0], 201)
    status, exams = family.call("GET", f"/children/{child}/exams")
    step("família: exames com o último valor", status, 200)
    if exams["items"]:
        step("família: curva de um exame", family.call("GET", f"/children/{child}/exams/{exams['items'][0]['exameId']}/series")[0], 200)
    step("família: linha do tempo", family.call("GET", f"/children/{child}/timeline")[0], 200)

    print("== Profissional, escola e alertas")
    accept_invite(family, child, prof, "profissional", "tudo")
    step("profissional: exames da criança (nível tudo)", prof.call("GET", f"/children/{child}/exams")[0], 200)
    step("profissional: código pessoal", prof.call("GET", "/me/personal-code")[0], 200)
    status, alert = prof.call("POST", f"/children/{child}/alerts", {"texto": "Retorno em 30 dias.", "destinatarios": "todos"})
    step("profissional: escrever alerta para todos", status, 201)
    step("alerta com link é recusado", prof.call("POST", f"/children/{child}/alerts", {"texto": "veja www.x.invalid", "destinatarios": "todos"})[0], 400)
    alerts = family.call("GET", f"/children/{child}/alerts")[1]["items"]
    step("família: alerta sem selo (verificado falso)", 200 if alerts and not alerts[0]["verificado"] else 0, 200)
    step("família: ciente no alerta", family.call("POST", f"/alerts/{alert['alertId']}/ack")[0], 204)
    step("família: encerrar alerta do profissional dá 404", family.call("POST", f"/alerts/{alert['alertId']}/close")[0], 404)
    seals = revisor.call("GET", "/review/queue?tipo=selo")[1]["items"]
    seal = next(s for s in seals if s["nome"] == "Profissional Fictício")
    step("revisor: aprovar selo do profissional", revisor.call("POST", f"/review/{seal['itemId']}/decision",
         {"decisao": "aprovado", "base": "Registro ativo (teste).", "conselho": "CRM", "numero": "123456", "uf": "MG"})[0], 204)
    alerts = family.call("GET", f"/children/{child}/alerts")[1]["items"]
    step("família: alerta agora verificado", 200 if alerts and alerts[0]["verificado"] else 0, 200)
    accept_invite(family, child, school, "escola", "essencial")
    step("escola: exames dá 404", school.call("GET", f"/children/{child}/exams")[0], 404)
    step("escola: escrever observação", school.call("POST", f"/children/{child}/observations", {"tema": "rotina", "texto": "Participou bem."})[0], 201)
    step("escola: visão da escola", school.call("GET", f"/children/{child}/school")[0], 200)
    status, grants = family.call("GET", f"/children/{child}/grants")
    step("família: quem tem acesso", status, 200)
    step("família: registro de acessos", family.call("GET", f"/children/{child}/audit")[0], 200)
    step("profissional: registro de acessos (só o dele)", prof.call("GET", f"/children/{child}/audit")[0], 200)

    print("== Downloads")
    step("família: baixar sem código do dia dá 403", family.call("GET", f"/documents/{doc}/download")[0], 403)
    step_up(family)
    step("família: baixar cópia limpa", family.call("GET", f"/documents/{doc}/download")[0], 200)
    step("família: baixar linha do tempo em PDF", family.call("GET", f"/children/{child}/downloads/timeline.pdf")[0], 200)
    step_up(prof)
    step("profissional: baixar documento que não enviou dá 404", prof.call("GET", f"/documents/{doc}/download")[0], 404)

    print("== Liberação, visita e revogação")
    prof_id = next(g["granteeId"] for g in grants["items"] if g["tipoUsuario"] == "profissional")
    step("família: liberar documento ao profissional", family.call("POST", f"/documents/{doc}/release", {"granteeId": prof_id})[0], (201, 204))
    step("profissional: imagem da página liberada", prof.call("GET", f"/documents/{doc}/pages/1")[0], 200)
    status, visit = family.call("POST", f"/children/{child}/visit-links")
    step("família: gerar link de visita", status, 201)
    token = visit["link"].split("#v=")[1]
    visitor, other = Person("visitante"), Person("outro-aparelho")
    step("visitante: abrir link", visitor.call("POST", f"/visit-links/{token}/open", {"deviceId": "aparelho-visita"})[0], 204)
    step("visitante: exames", visitor.call("GET", f"/children/{child}/exams")[0], 200)
    step("segundo aparelho no mesmo link dá 404", other.call("POST", f"/visit-links/{token}/open", {"deviceId": "outro"})[0], 404)
    step("família: cancelar link de visita", family.call("DELETE", f"/children/{child}/visit-links")[0], 204)
    step("visitante: depois do cancelamento dá 404", visitor.call("GET", f"/children/{child}/exams")[0], 404)
    grant_id = next(g["grantId"] for g in grants["items"] if g["granteeId"] == prof_id)
    step("família: mudar nível do profissional", family.call("PATCH", f"/children/{child}/grants/{grant_id}", {"nivel": "essencial"})[0], 204)
    step("família: revogar profissional", family.call("DELETE", f"/children/{child}/grants/{grant_id}")[0], 204)
    step("profissional: depois da revogação dá 404", prof.call("GET", f"/children/{child}/about")[0], 404)
    step("família: sair", family.call("POST", "/auth/logout")[0], 204)
    step("família: depois de sair dá 401", family.call("GET", "/me/children")[0], 401)

    print(f"\n{sum(RESULTS)} de {len(RESULTS)} passos OK")
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
