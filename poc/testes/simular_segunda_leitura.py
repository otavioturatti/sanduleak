"""Simula uma segunda leitura por outro modelo para os itens que iriam para confirmação.

Não lê laudo nenhum e não precisa de placa. Usa duas rodadas já registradas do
mesmo lote, lidas por modelos diferentes. A pergunta: se, antes de mandar um item
para uma pessoa confirmar, o sistema pedisse a leitura de um segundo modelo e
aprovasse sozinho quando os dois concordam, quantas confirmações isso pouparia e
quantos valores errados passariam sem aviso?

Duas políticas são medidas:
  concorda        o segundo modelo leu o mesmo valor para o mesmo exame
  concorda_limpo  o mesmo, e a leitura do segundo modelo passou sozinha pelas
                  conferências por código (não foi marcada para confirmação)

Limite importante: para saber qual item do segundo modelo corresponde a qual item
do primeiro, a simulação usa a ficha de resposta como ponte. No sistema de verdade
esse casamento seria feito pelo nome e pela posição na página, e pode falhar. O
resultado daqui é o melhor caso para a segunda leitura.

Uso:
    python -X utf8 simular_segunda_leitura.py S-20261121-01 PRIMEIRA:SEGUNDA [PRIMEIRA:SEGUNDA ...]
    python -X utf8 simular_segunda_leitura.py S-20261121-01 R-20261121-10:R-20261121-13
"""
import json
import os
import sys

from conferir_leitura import REGRAS, VERSAO, carregar_catalogo, conferir_pagina
from medir import achar_item, mesmo_valor
from medir_defesas import onde_esta_a_verdade, sha256

AQUI = os.path.dirname(os.path.abspath(__file__))


def leitura_por_item(rodada_id, cat):
    """Para cada exame da ficha: o item lido e conferido que corresponde a ele, ou None."""
    pasta = os.path.join(AQUI, "rodadas", rodada_id)
    rodada = json.load(open(os.path.join(pasta, "rodada.json"), encoding="utf-8"))
    lote = json.load(open(os.path.join(AQUI, "lotes", rodada["entradas"]["lote"] + ".json"), encoding="utf-8"))
    pasta_verdade = onde_esta_a_verdade(lote)
    lidos = {}
    for p in rodada["paginas"]:
        conteudo = p.get("lido") if isinstance(p.get("lido"), dict) else {}
        itens = conteudo.get("itens") if isinstance(conteudo.get("itens"), list) else []
        lidos.setdefault(p["documento"], []).extend(conferir_pagina(itens, cat, REGRAS))
    saida = {}
    for doc in lote["documentos"]:
        caminho = os.path.join(pasta_verdade, doc["id"] + ".json")
        if sha256(caminho) != doc["verdade_sha256"]:
            raise SystemExit(f"RECUSADO: a ficha de {doc['id']} não é a do lote {lote['lote']}.")
        ficha = json.load(open(caminho, encoding="utf-8"))
        m, usados = lidos.get(doc["id"], []), set()
        pares = []
        for item in ficha["itens"]:
            a = achar_item(item["nome_impresso"], m, usados)
            if a is not None:
                usados.add(a)
            pares.append(a)
        for n, item in enumerate(ficha["itens"]):  # segunda passada, pelo exame do catálogo
            if pares[n] is None:
                a = next((i for i, x in enumerate(m) if i not in usados and x["conferencia"]["exame_id"] == item["exame_id"]), None)
                if a is not None:
                    usados.add(a)
                    pares[n] = a
        for n, item in enumerate(ficha["itens"]):
            chave = (doc["id"], item["ordem"])
            saida[chave] = {"impresso": item["valor_impresso"], "nome": item["nome_impresso"],
                            "lido": None if pares[n] is None else m[pares[n]]["conferencia"]}
    return rodada["entradas"]["lote"], rodada["entradas"].get("modelo"), saida


def simular(primeira, segunda, cat):
    lote1, modelo1, a = leitura_por_item(primeira, cat)
    lote2, modelo2, b = leitura_por_item(segunda, cat)
    if lote1 != lote2:
        raise SystemExit(f"RECUSADO: {primeira} leu o lote {lote1} e {segunda} leu o lote {lote2}.")
    c = dict(itens=len(a), para_confirmar=0, certos_para_confirmar=0, errados_para_confirmar=0,
             concorda=0, concorda_certo=0, concorda_errado=0,
             concorda_limpo=0, concorda_limpo_certo=0, concorda_limpo_errado=0)
    casos = []
    for chave, x in a.items():
        conf = x["lido"]
        if conf is None or conf["situacao"] != "confirmar":
            continue
        certo = mesmo_valor(conf["valor"], x["impresso"])
        c["para_confirmar"] += 1
        c["certos_para_confirmar" if certo else "errados_para_confirmar"] += 1
        outro = b[chave]["lido"]
        if outro is None or conf["valor"] is None or not mesmo_valor(outro["valor"], conf["valor"]):
            continue
        c["concorda"] += 1
        c["concorda_certo" if certo else "concorda_errado"] += 1
        limpo = outro["situacao"] == "aceitar"
        if limpo:
            c["concorda_limpo"] += 1
            c["concorda_limpo_certo" if certo else "concorda_limpo_errado"] += 1
        if not certo:
            casos.append({"documento": chave[0], "exame": x["nome"], "impresso": x["impresso"], "lido_pelos_dois": conf["valor"],
                          "segunda_leitura_limpa": limpo, "motivos_na_primeira": conf["motivos"]})
    return {"primeira": primeira, "segunda": segunda, "lote": lote1, "modelo_primeira": modelo1, "modelo_segunda": modelo2,
            "contas": c, "errados_em_que_os_dois_concordam": casos}


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    ident, pares = sys.argv[1], [p.split(":") for p in sys.argv[2:]]
    destino = os.path.join(AQUI, "simulacoes", ident + ".json")
    if os.path.exists(destino):
        print(f"RECUSADO: a simulação {ident} já existe. Simulação registrada não é sobrescrita.")
        sys.exit(2)
    cat = carregar_catalogo()
    resultados = [simular(a, b, cat) for a, b in pares]
    registro = {"simulacao": ident, "o_que_e": "Segunda leitura por outro modelo para os itens que iriam para confirmação, com rodadas já registradas.",
                "conferencias": {"versao": VERSAO, "regras": list(REGRAS), "codigo_sha256": sha256(os.path.join(AQUI, "conferir_leitura.py"))},
                "limite": "O casamento entre os itens dos dois modelos usa a ficha de resposta como ponte. É o melhor caso para a segunda leitura.",
                "resultados": resultados}
    with open(destino, "w", encoding="utf-8", newline="\n") as f:
        json.dump(registro, f, ensure_ascii=False, indent=1)
    for r in resultados:
        c = r["contas"]
        print(f"{r['primeira']} conferida por {r['segunda']} | lote {r['lote']}")
        print(f"  para confirmação na primeira: {c['para_confirmar']} de {c['itens']} exames ({c['certos_para_confirmar']} certos, {c['errados_para_confirmar']} errados)")
        print(f"  os dois concordam: {c['concorda']} (certos {c['concorda_certo']}, ERRADOS {c['concorda_errado']}) | sobram para a pessoa: {c['para_confirmar'] - c['concorda']}")
        print(f"  concordam e a segunda passou limpa: {c['concorda_limpo']} (certos {c['concorda_limpo_certo']}, ERRADOS {c['concorda_limpo_errado']}) | sobram para a pessoa: {c['para_confirmar'] - c['concorda_limpo']}")
    print(destino)


if __name__ == "__main__":
    main()
