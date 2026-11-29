"""Corte automático de gasto da prova de conceito.

Recebe as notificações do orçamento pelo Pub/Sub e age em dois degraus:
  1. em PARAR_EM (fração do orçamento), para todas as máquinas do projeto;
  2. em CORTAR_EM, também desliga o faturamento do projeto.

O projeto é fixo no código de propósito. A conta de serviço que roda esta
função só tem papéis nesse projeto, então ela não alcança mais nada.
"""
import base64
import json
import os

import functions_framework
import google.auth
from googleapiclient import discovery

PROJETO = "sanduleak-exemplo"
PARAR_EM = float(os.environ.get("PARAR_EM", "0.90"))
CORTAR_EM = float(os.environ.get("CORTAR_EM", "1.00"))
ENSAIO = os.environ.get("ENSAIO", "0") == "1"
LIGADAS = ("RUNNING", "PROVISIONING", "STAGING")


def _parar_maquinas(compute, poupar_demo=False):
    """Para as máquinas ligadas. Com poupar_demo, pula a máquina da demo do Hack Brasil (rótulo demo=sim):
    só a parada noturna faz isso; o corte por valor continua parando tudo."""
    paradas = []
    pedido = compute.instances().aggregatedList(project=PROJETO)
    while pedido is not None:
        resposta = pedido.execute()
        for zona, grupo in resposta.get("items", {}).items():
            for maquina in grupo.get("instances", []):
                if maquina.get("status") not in LIGADAS:
                    continue
                if poupar_demo and maquina.get("labels", {}).get("demo") == "sim":
                    continue
                nome_zona = zona.split("/")[-1]
                if not ENSAIO:
                    compute.instances().stop(
                        project=PROJETO, zone=nome_zona, instance=maquina["name"]
                    ).execute()
                paradas.append(f"{nome_zona}/{maquina['name']}")
        pedido = compute.instances().aggregatedList_next(
            previous_request=pedido, previous_response=resposta
        )
    return paradas


def _cortar_faturamento(billing):
    nome = f"projects/{PROJETO}"
    info = billing.projects().getBillingInfo(name=nome).execute()
    if not info.get("billingEnabled"):
        return "faturamento já estava desligado"
    if ENSAIO:
        return "ENSAIO: desligaria o faturamento"
    billing.projects().updateBillingInfo(
        name=nome, body={"billingAccountName": ""}
    ).execute()
    return "faturamento desligado"


@functions_framework.cloud_event
def corte(evento):
    bruto = base64.b64decode(evento.data["message"]["data"]).decode("utf-8")
    dados = json.loads(bruto)
    custo = float(dados.get("costAmount", 0))
    orcamento = float(dados.get("budgetAmount", 0))
    registro = {
        "projeto": PROJETO,
        "custo": custo,
        "orcamento": orcamento,
        "moeda": dados.get("currencyCode"),
        "ensaio": ENSAIO,
    }
    # Parada agendada de toda noite: mensagem enviada pelo agendador, sem valores.
    if dados.get("comando") == "parar-tudo":
        credencial, _ = google.auth.default()
        compute = discovery.build("compute", "v1", credentials=credencial, cache_discovery=False)
        registro["maquinas_paradas"] = _parar_maquinas(compute, poupar_demo=True)
        registro["acao"] = "parada agendada"
        print(json.dumps(registro, ensure_ascii=False))
        return

    if orcamento <= 0:
        registro["acao"] = "ignorado: orçamento sem valor"
        print(json.dumps(registro, ensure_ascii=False))
        return

    fracao = custo / orcamento
    registro["fracao"] = round(fracao, 4)
    if fracao < PARAR_EM:
        registro["acao"] = "nenhuma"
        print(json.dumps(registro, ensure_ascii=False))
        return

    credencial, _ = google.auth.default()
    compute = discovery.build("compute", "v1", credentials=credencial, cache_discovery=False)
    registro["maquinas_paradas"] = _parar_maquinas(compute)
    registro["acao"] = "máquinas paradas"

    if fracao >= CORTAR_EM:
        billing = discovery.build("cloudbilling", "v1", credentials=credencial, cache_discovery=False)
        registro["faturamento"] = _cortar_faturamento(billing)
        registro["acao"] = "máquinas paradas e faturamento tratado"

    print(json.dumps(registro, ensure_ascii=False))
