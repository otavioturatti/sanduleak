"""Simula a confirmação que ensina: o nome de exame confirmado uma vez num laboratório não é perguntado de novo.

Não lê laudo nenhum e não precisa de placa. Usa uma rodada já registrada e as
conferências por código na versão 2. Os laudos de cada laboratório são passados
na ordem das datas. Quando um item vai para confirmação só porque o catálogo não
conhece o nome, a simulação faz o papel da pessoa: guarda, para aquele
laboratório, que aquele nome impresso é o exame que a ficha de resposta diz. Nos
laudos seguintes do mesmo laboratório o nome já é reconhecido, e o valor passa
pelas outras regras (unidade, faixa, estrutura e contágio) como qualquer outro.

O que se mede: quantos itens vão para confirmação com e sem o aprendizado, e se
algum valor errado ou algum valor na curva do exame errado passaria sem aviso.

Limites: a pessoa da simulação nunca erra ao confirmar, e a ordem dos laudos é a
das datas de coleta das fichas. Cada laboratório tem 12 laudos, então o ganho
aparece rápido; com um laudo só por laboratório não há ganho nenhum.

Uso:
    python -X utf8 simular_aprendizado_de_nomes.py S-20261121-03 R-20261121-10 R-20261121-12
"""
import copy
import json
import os
import sys

from conferir_leitura import REGRAS_V2, VERSAO_V2, carregar_catalogo, conferir_pagina
from juntar_nomes import normaliza
from medir import achar_item, mesmo_valor
from medir_defesas import onde_esta_a_verdade, sha256

AQUI = os.path.dirname(os.path.abspath(__file__))


def simular(rodada_id, cat):
    pasta = os.path.join(AQUI, "rodadas", rodada_id)
    rodada = json.load(open(os.path.join(pasta, "rodada.json"), encoding="utf-8"))
    lote = json.load(open(os.path.join(AQUI, "lotes", rodada["entradas"]["lote"] + ".json"), encoding="utf-8"))
    pasta_verdade = onde_esta_a_verdade(lote)
    paginas = {}
    for p in rodada["paginas"]:
        conteudo = p.get("lido") if isinstance(p.get("lido"), dict) else {}
        paginas.setdefault(p["documento"], []).append(conteudo.get("itens") if isinstance(conteudo.get("itens"), list) else [])
    fichas = {}
    for doc in lote["documentos"]:
        caminho = os.path.join(pasta_verdade, doc["id"] + ".json")
        if sha256(caminho) != doc["verdade_sha256"]:
            raise SystemExit(f"RECUSADO: a ficha de {doc['id']} não é a do lote {lote['lote']}.")
        fichas[doc["id"]] = json.load(open(caminho, encoding="utf-8"))
    ordem = sorted(fichas, key=lambda d: (fichas[d]["documento"]["laboratorio_id"], fichas[d]["documento"]["data_liberacao"], d))

    def passada(aprende):
        aprendido, c, por_posicao, posicao = {}, dict(itens=0, lidos=0, confirmar=0, errado_passa=0, curva_errada=0, nomes_confirmados=0), {}, {}
        for doc_id in ordem:
            ficha = fichas[doc_id]
            lab = ficha["documento"]["laboratorio_id"]
            posicao[lab] = posicao.get(lab, 0) + 1
            catalogo = cat
            if aprende and aprendido.get(lab):
                catalogo = {**cat, "indice": {**cat["indice"]}}
                for nome, exame_id in aprendido[lab].items():
                    catalogo["indice"].setdefault(nome, set())
                    catalogo["indice"][nome] = catalogo["indice"][nome] | {exame_id}
            m = []
            for itens in paginas.get(doc_id, []):
                m.extend(conferir_pagina(copy.deepcopy(itens), catalogo, REGRAS_V2))
            usados, do_doc = set(), 0
            c["itens"] += len(ficha["itens"])
            c["lidos"] += len(m)
            for item in ficha["itens"]:
                a = achar_item(item["nome_impresso"], m, usados)
                if a is None:
                    a = next((i for i, x in enumerate(m) if i not in usados and x["conferencia"]["exame_id"] == item["exame_id"]), None)
                if a is None:
                    continue
                usados.add(a)
                conf = m[a]["conferencia"]
                if conf["situacao"] == "aceitar":
                    if not mesmo_valor(conf["valor"], item["valor_impresso"]):
                        c["errado_passa"] += 1
                    if conf["exame_id"] != item["exame_id"]:
                        c["curva_errada"] += 1
                elif aprende and "nome_nao_reconhecido" in conf["motivos"]:
                    chave = normaliza(conf["nome"])
                    if chave and chave not in aprendido.setdefault(lab, {}):
                        aprendido[lab][chave] = item["exame_id"]
                        c["nomes_confirmados"] += 1
            do_doc = sum(1 for x in m if x["conferencia"]["situacao"] == "confirmar")
            c["confirmar"] += do_doc
            faixa = "primeiro laudo do laboratório" if posicao[lab] == 1 else ("laudos 2 a 6" if posicao[lab] <= 6 else "laudos 7 a 12")
            g = por_posicao.setdefault(faixa, {"lidos": 0, "confirmar": 0})
            g["lidos"] += len(m)
            g["confirmar"] += do_doc
        return c, por_posicao

    sem, _ = passada(False)
    com, por_posicao = passada(True)
    return {"rodada": rodada_id, "lote": lote["lote"], "modelo": rodada["entradas"].get("modelo"), "sem_aprendizado": sem,
            "com_aprendizado": com, "com_aprendizado_por_posicao": por_posicao}


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    ident, rodadas = sys.argv[1], sys.argv[2:]
    destino = os.path.join(AQUI, "simulacoes", ident + ".json")
    if os.path.exists(destino):
        print(f"RECUSADO: a simulação {ident} já existe.")
        sys.exit(2)
    cat = carregar_catalogo()
    resultados = [simular(r, cat) for r in rodadas]
    with open(destino, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"simulacao": ident, "o_que_e": "Confirmação que ensina: nome de exame confirmado uma vez por laboratório.",
                   "conferencias": {"versao": VERSAO_V2, "regras": list(REGRAS_V2), "codigo_sha256": sha256(os.path.join(AQUI, "conferir_leitura.py"))},
                   "limite": "A pessoa da simulação nunca erra, e cada laboratório tem 12 laudos.", "resultados": resultados},
                  f, ensure_ascii=False, indent=1)
    for r in resultados:
        s, c = r["sem_aprendizado"], r["com_aprendizado"]
        print(f"{r['rodada']} | lote {r['lote']} | {r['modelo']}")
        print(f"  versão 2: {s['confirmar']} de {s['lidos']} para confirmação ({100 * s['confirmar'] / s['lidos']:.1f}%) | valor errado sem aviso {s['errado_passa']} | curva errada {s['curva_errada']}")
        print(f"  versão 2 com aprendizado: {c['confirmar']} de {c['lidos']} ({100 * c['confirmar'] / c['lidos']:.1f}%) | nomes confirmados uma vez: {c['nomes_confirmados']} | valor errado sem aviso {c['errado_passa']} | curva errada {c['curva_errada']}")
        print("  por posição: " + " | ".join(f"{k}: {v['confirmar']}/{v['lidos']} ({100 * v['confirmar'] / v['lidos']:.1f}%)" for k, v in r["com_aprendizado_por_posicao"].items()))
    print(destino)


if __name__ == "__main__":
    main()
