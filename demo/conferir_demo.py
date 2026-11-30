"""Confere, contra a pilha da demo de pé, o caminho que o jurado faz (só dado fictício).

Roda dentro do contêiner do painel:
    docker compose -f demo/compose.yaml --env-file demo/.env exec -T painel python - < demo/conferir_demo.py

Imprime uma linha por passo, OK ou FALHOU, e no fim quantos passaram.
"""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from painel import caixa as caixa_de_saida
from painel import semear

API = "http://api:8080/api/v1"
PAINEL = "http://127.0.0.1:8200"
CAIXA = Path("/caixa-de-saida")
ACERVO = Path("/acervo")
ORIGEM = os.environ["ORIGEM"]
RESULTADOS = []


def passo(nome, ok, detalhe=""):
    RESULTADOS.append(bool(ok))
    print(f"{'OK     ' if ok else 'FALHOU '} {nome}{'' if ok else ' ' + str(detalhe)}", flush=True)
    return ok


class SemSeguir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def pedir_painel(caminho, metodo="GET"):
    pedido = urllib.request.Request(PAINEL + caminho, method=metodo, data=b"" if metodo == "POST" else None,
                                    headers={"X-Forwarded-For": "198.51.100.10"})
    try:
        with urllib.request.build_opener(SemSeguir).open(pedido, timeout=10) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def entrar_por_aparelho_novo(pessoa):
    """Como um jurado num navegador novo: link no e-mail e código no SMS."""
    t0 = time.time() - 1
    pessoa.exigir(202, "POST", "/auth/link", corpo={"email": pessoa.email, "celular": pessoa.celular})
    token = caixa_de_saida.ultima_mensagem(CAIXA, pessoa.email, t0).split("#t=", 1)[1].split()[0]
    t1 = time.time() - 1
    aparelho = "navegador-do-jurado-" + os.urandom(4).hex()
    status, _ = pessoa.exigir((202, 204), "POST", "/auth/link/confirm", corpo={"token": token, "deviceId": aparelho})
    if status == 202:
        texto = caixa_de_saida.ultima_mensagem(CAIXA, pessoa.celular, t1)
        corpo = texto.split(chr(10) + chr(10), 1)[-1]
        codigo = caixa_de_saida.CODIGO.search(corpo).group(1)
        pessoa.exigir(204, "POST", "/auth/device/confirm", corpo={"token": token, "deviceId": aparelho, "codigo": codigo})
    return status


def esperar_leitura(pessoa, documento):
    estado = None
    for _ in range(90):
        estado = pessoa.chamar("GET", f"/documents/{documento}")[1].get("status")
        if estado in semear.FIM_DA_LEITURA:
            return estado
        time.sleep(2)
    return estado


def principal():
    roteiro = json.loads((ACERVO / "roteiro.json").read_text(encoding="utf-8"))

    status, cab, _ = pedir_painel("/demo/acessos", "POST")
    passo("painel: reservar um acesso", status == 303, status)
    token = cab["Location"].rsplit("/", 1)[1]
    status, _, corpo = pedir_painel(f"/demo/a/{token}")
    passo("painel: página do acesso", status == 200, status)
    from painel.estoque import Estoque
    acesso = Estoque(Path("/dados/estoque.json")).buscar(token)

    mae = semear.Pessoa("mae", API, ORIGEM, email=acesso.mae_email, celular=acesso.mae_celular)
    pediu_codigo = entrar_por_aparelho_novo(mae) == 202
    passo("mãe: entrar por um aparelho novo, com o link e o código da caixa de saída",
          pediu_codigo and mae.chamar("GET", "/me/children")[0] == 200)
    _, _, json_codigos = pedir_painel(f"/demo/a/{token}/codigos")
    avisos = json.loads(json_codigos)["mensagens"]
    passo("painel: mostra o link e o código da entrada da mãe",
          any(a["link"] for a in avisos) and any(a["codigo"] for a in avisos), avisos[:2])

    crianca = acesso.crianca_id
    status, exames = mae.chamar("GET", f"/children/{crianca}/exams")
    passo("mãe: exames do histórico preparado", status == 200 and exames.get("items"), status)
    exame = exames["items"][0]["exameId"]
    _, serie_antes = mae.chamar("GET", f"/children/{crianca}/exams/{exame}/series")
    pontos_antes = len(serie_antes.get("pontos") or serie_antes.get("items") or [])
    passo(f"mãe: curva de {exame} com o histórico ({pontos_antes} pontos)", pontos_antes >= 2, serie_antes)

    rel = roteiro["para_o_jurado"][0]
    status, enviado = mae.chamar("POST", f"/children/{crianca}/documents",
                                 cru=(ACERVO / "para-enviar" / rel).read_bytes(), tipo="application/pdf")
    passo("mãe: enviar um laudo do jurado", status == 202, status)
    estado = esperar_leitura(mae, enviado["documentId"])
    passo(f"mãe: laudo lido pelo simulador ({estado})", estado == "aguardando_conferencia", estado)

    t0 = time.time() - 1
    falso = b"%PDF-1.7\n% laudo que nao esta na lista de ficticios\n" + os.urandom(64)
    status, recusado = mae.chamar("POST", f"/children/{crianca}/documents", cru=falso, tipo="application/pdf")
    estado_falso = esperar_leitura(mae, recusado["documentId"]) if status == 202 else status
    passo(f"mãe: PDF fora da lista é recusado ({estado_falso})", estado_falso == "recusado" or status in (400, 415, 422),
          (status, estado_falso))

    # quem envia confere: a mãe vê a leitura do laudo que enviou, decide os itens em dúvida e confirma as páginas
    status, leituras = mae.chamar("GET", f"/documents/{enviado['documentId']}/readings")
    passo("mãe: vê a leitura do laudo que enviou", status == 200, status)
    em_duvida = 0
    for pagina in leituras.get("paginas", []):
        for item in pagina["itens"]:
            if item["situacao"] != "confirmar":
                continue
            em_duvida += 1
            decisao = ({"decisao": "corrigido", "valorCorrigido": item["valor"]}
                       if item.get("exameId") and item.get("valor") is not None else {"decisao": "nao_e_exame"})
            mae.chamar("POST", f"/readings/{item['readingId']}/decision", corpo=decisao)
        status, _ = mae.chamar("POST", f"/documents/{enviado['documentId']}/pages/{pagina['numero']}/confirm",
                               corpo={"dataColeta": roteiro["datas"][rel]})
        passo(f"mãe: confere a página {pagina['numero']} ({em_duvida} itens em dúvida)", status == 201, status)

    _, serie_depois = mae.chamar("GET", f"/children/{crianca}/exams/{exame}/series")
    pontos_depois = len(serie_depois.get("pontos") or serie_depois.get("items") or [])
    passo(f"mãe: curva com o ponto novo ({pontos_antes} para {pontos_depois})", pontos_depois == pontos_antes + 1,
          serie_depois)

    prof = semear.Pessoa("profissional", API, ORIGEM, email=acesso.prof_email, celular=acesso.prof_celular)
    entrar_por_aparelho_novo(prof)
    status, serie_prof = prof.chamar("GET", f"/children/{crianca}/exams/{exame}/series")
    pontos_prof = len(serie_prof.get("pontos") or serie_prof.get("items") or [])
    passo(f"profissional: vê a curva com o ponto que a mãe conferiu ({pontos_prof} pontos)",
          status == 200 and pontos_prof == pontos_depois, (status, serie_prof))

    # a escola vê o cartão da criança e o aviso da profissional, e nunca vê exame (D79)
    if acesso.escola_email:
        escola = semear.Pessoa("escola", API, ORIGEM, email=acesso.escola_email, celular=acesso.escola_celular)
        entrar_por_aparelho_novo(escola)
        status, visao = escola.chamar("GET", f"/children/{crianca}/school")
        visao = visao if isinstance(visao, dict) else {}
        passo("escola: vê o cartão da criança e o aviso da profissional",
              status == 200 and bool(visao.get("sobre")) and len(visao.get("alertas") or []) >= 1, (status, visao))
        status, _ = escola.chamar("GET", f"/children/{crianca}/exams")
        passo(f"escola: não vê exames ({status})", status in (403, 404), status)
    else:
        passo("escola: o acesso reservado tem a conta da escola", False, "acesso preparado antes da escola")
    print(f"\n{sum(RESULTADOS)} de {len(RESULTADOS)} passos OK")


principal()
