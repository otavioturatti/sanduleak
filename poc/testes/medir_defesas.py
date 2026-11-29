"""Mede o que as conferências por código (conferir_leitura.py) fazem numa rodada já lida.

Não lê laudo nenhum e não precisa de placa: pega o que o modelo devolveu numa
rodada registrada, passa pelas conferências e compara com a ficha de verdade.
A pergunta é uma só: dos números errados, quantos seguiriam para a curva sem
aviso, e quanto trabalho de confirmação isso custa.

Uso:
    python medir_defesas.py PASTA_DA_RODADA [--regras nome,estrutura,...] [--detalhe] [--sem-gravar]

A rodada precisa já ter sido medida pelo medir.py (é ele que confere as
impressões digitais das entradas). O lote e a pasta da verdade saem do registro
da rodada. O resultado fica em rodada.defesas.json, ao lado da medição.

Como ler o resultado, por exame da ficha:
  certo_aceito       valor certo, seguiu sem conferência. É o que se quer.
  certo_confirmar    valor certo, mandado para confirmação. Custa trabalho.
  errado_pego        valor errado, mandado para confirmação. A defesa funcionou.
  errado_passa       valor errado, seguiu sem aviso. É o erro perigoso que sobra.
  nao_achado         o exame não foi lido, nem pelo nome impresso nem pelo exame
                     do catálogo.
E, do que o modelo leu a mais (linhas que não são da ficha):
  sobra_aceita       seguiria para alguma curva sem aviso. Perigoso.

O medidor de acerto (medir.py) casa cada exame da ficha com o item lido pelo
nome impresso. Aqui há uma segunda passada: o que sobrou é casado pelo exame
do catálogo, porque é assim que o valor chega à curva. Serve para o caso em
que o modelo escreve o nome de outro jeito ("Triglicerídeos" no lugar de
"Triglicérides") e o catálogo junta certo mesmo assim.

Limite: as regras foram escritas depois de olhar os erros destas mesmas
rodadas. Não é um teste às cegas. Para valer como número, falta medir em laudos
que as regras nunca viram.
"""
import hashlib
import json
import os
import sys

from conferir_leitura import REGRAS, VERSAO, carregar_catalogo, conferir_pagina
from medir import achar_item, classe_do_valor, mesmo_valor, pct

AQUI = os.path.dirname(os.path.abspath(__file__))
SINTETICOS = os.path.join(AQUI, "..", "laudos-sinteticos")


def sha256(caminho):
    return hashlib.sha256(open(caminho, "rb").read()).hexdigest()


def onde_esta_a_verdade(lote):
    """Pasta das fichas de verdade do lote: a do lote limpo ou a da condição de imagem.

    Lote registrado de 21/11/2026 em diante traz a própria pasta no registro. Os
    anteriores são achados pela condição, como sempre foram.
    """
    if lote.get("pasta"):
        return os.path.join(SINTETICOS, *lote["pasta"].split("/"), "verdade")
    condicao = (lote.get("variacao") or {}).get("condicao")
    if condicao:
        return os.path.join(SINTETICOS, "lotes_dificeis", condicao, "verdade")
    return os.path.join(SINTETICOS, "lote_amostra", "verdade")


def achar_item_e_marcar(item, lidos, usados):
    """Casa pelo nome impresso, como o medidor de acerto, e marca o item lido como usado."""
    achado = achar_item(item["nome_impresso"], lidos, usados)
    if achado is not None:
        usados.add(achado)
    return achado


def medir_rodada(pasta_rodada, regras=REGRAS, cat=None):
    """Aplica as conferências a uma rodada e compara com a ficha. Devolve o resultado."""
    cat = cat or carregar_catalogo()
    rodada = json.load(open(os.path.join(pasta_rodada, "rodada.json"), encoding="utf-8"))
    medicao = json.load(open(os.path.join(pasta_rodada, "rodada.medicao.json"), encoding="utf-8"))
    lote = json.load(open(os.path.join(AQUI, "lotes", rodada["entradas"]["lote"] + ".json"), encoding="utf-8"))
    pasta_verdade = onde_esta_a_verdade(lote)

    lidos, paginas_suspeitas, paginas = {}, 0, 0
    for p in rodada["paginas"]:
        paginas += 1
        conteudo = p.get("lido") if isinstance(p.get("lido"), dict) else {}
        itens = conteudo.get("itens") if isinstance(conteudo.get("itens"), list) else []
        conferidos = conferir_pagina(itens, cat, regras)
        if any("pagina_suspeita" in i["conferencia"]["motivos"] for i in conferidos):
            paginas_suspeitas += 1
        for i in conferidos:
            i["_pagina"] = p["pagina"]
        lidos.setdefault(p["documento"], []).extend(conferidos)

    chaves = ("itens", "certo_aceito", "certo_confirmar", "errado_pego", "errado_passa", "descartado_indevido",
              "nao_achado", "casados_pelo_catalogo", "corrigidos_pelo_filtro", "errados_antes", "com_texto_antes",
              "sobras_pelo_nome", "sobras", "sobra_aceita", "sobra_confirmar", "sobra_descartada")
    c = dict.fromkeys(chaves, 0)
    casos, motivos_dos_certos = [], {}
    for doc in lote["documentos"]:
        doc_id = doc["id"]
        caminho_ficha = os.path.join(pasta_verdade, doc_id + ".json")
        if sha256(caminho_ficha) != doc["verdade_sha256"]:
            print(f"RECUSADO: a ficha de {doc_id} em {pasta_verdade} não é a do lote {lote['lote']}.")
            sys.exit(2)
        ficha = json.load(open(caminho_ficha, encoding="utf-8"))
        m, usados = lidos.get(doc_id, []), set()
        c["itens"] += len(ficha["itens"])
        pares = [(item, achar_item_e_marcar(item, m, usados)) for item in ficha["itens"]]
        c["sobras_pelo_nome"] += len(m) - len(usados)
        for item, a in pares:  # a conta do medidor de acerto, antes de qualquer conferência
            if a is not None and not mesmo_valor(m[a].get("valor"), item["valor_impresso"]):
                c["errados_antes"] += 1
                c["com_texto_antes"] += classe_do_valor(m[a].get("valor"), item["valor_impresso"]) == "com_texto"
        for n, (item, achado) in enumerate(pares):  # segunda passada, pelo exame do catálogo
            if achado is None:
                achado = next((i for i, x in enumerate(m) if i not in usados
                               and x["conferencia"]["exame_id"] == item["exame_id"]), None)
                if achado is not None:
                    usados.add(achado)
                    pares[n] = (item, achado)
                    c["casados_pelo_catalogo"] += 1
        for item, achado in pares:
            if achado is None:
                c["nao_achado"] += 1
                continue
            x, conf = m[achado], m[achado]["conferencia"]
            certo_antes = mesmo_valor(x.get("valor"), item["valor_impresso"])
            certo = mesmo_valor(conf["valor"], item["valor_impresso"])
            if conf["situacao"] == "descartar":
                chave = "descartado_indevido"
            elif conf["situacao"] == "aceitar":
                chave = "certo_aceito" if certo else "errado_passa"
                c["corrigidos_pelo_filtro"] += certo and not certo_antes
            else:
                chave = "certo_confirmar" if certo else "errado_pego"
            c[chave] += 1
            if chave == "certo_confirmar":
                for motivo in conf["motivos"]:
                    motivos_dos_certos[motivo] = motivos_dos_certos.get(motivo, 0) + 1
            if chave in ("errado_passa", "errado_pego", "descartado_indevido"):
                casos.append({"resultado": chave, "documento": doc_id, "pagina": x["_pagina"],
                              "exame": item["nome_impresso"], "impresso": item["valor_impresso"],
                              "lido": x.get("valor"), "unidade_lida": x.get("unidade"), "motivos": conf["motivos"]})
        for i, x in enumerate(m):
            if i in usados:
                continue
            situacao = x["conferencia"]["situacao"]
            c["sobras"] += 1
            c[{"aceitar": "sobra_aceita", "confirmar": "sobra_confirmar", "descartar": "sobra_descartada"}[situacao]] += 1
            if situacao == "aceitar":
                casos.append({"resultado": "sobra_aceita", "documento": doc_id, "pagina": x["_pagina"],
                              "exame": x.get("exame"), "lido": x.get("valor"), "motivos": []})

    # Trava: sem defesa nenhuma, a conta de erros tem de ser a do medidor.
    if c["errados_antes"] != medicao["total"]["erros_perigosos"] or c["sobras_pelo_nome"] != medicao["total"]["sobras"]:
        raise SystemExit(f"{rodada['rodada']}: a conta não bate com a medição registrada "
                         f"({c['errados_antes']} erros e {c['sobras_pelo_nome']} sobras aqui, "
                         f"{medicao['total']['erros_perigosos']} e {medicao['total']['sobras']} lá).")

    lidos_total = sum(len(v) for v in lidos.values())
    para_confirmar = c["certo_confirmar"] + c["errado_pego"] + c["sobra_confirmar"]
    return {
        "rodada": rodada["rodada"], "lote": lote["lote"],
        "condicao": (lote.get("variacao") or {}).get("condicao") or "pdf_limpo",
        "modelo": medicao.get("modelo"),
        "conferencias": {"versao": VERSAO, "regras": list(regras), "versao_catalogo": cat["versao"],
                         "codigo_sha256": sha256(os.path.join(AQUI, "conferir_leitura.py"))},
        "exames_da_ficha": c["itens"],
        "numeros_errados_na_leitura": c["errados_antes"] - c["com_texto_antes"],
        "valores_com_texto_junto_na_leitura": c["com_texto_antes"],
        "resultado": {k: c[k] for k in chaves if k not in ("itens", "errados_antes", "com_texto_antes", "sobras_pelo_nome")},
        "passam_sem_aviso": c["errado_passa"] + c["sobra_aceita"],
        "trabalho_de_confirmacao": {"itens_lidos": lidos_total, "para_confirmar": para_confirmar,
                                    "para_confirmar_pct": pct(para_confirmar, lidos_total),
                                    "certos_mandados_para_confirmar": c["certo_confirmar"],
                                    "motivos_dos_certos": dict(sorted(motivos_dos_certos.items(), key=lambda kv: -kv[1])),
                                    "paginas": paginas, "paginas_suspeitas": paginas_suspeitas},
        "limite": "regras escritas depois de olhar os erros destas rodadas; não é teste às cegas",
        "casos": casos,
    }


def main():
    posicionais = [x for x in sys.argv[1:] if not x.startswith("--")]
    if len(posicionais) != 1:
        print(__doc__)
        sys.exit(2)
    regras = REGRAS
    for arg in sys.argv[1:]:
        if arg.startswith("--regras"):
            valor = arg.split("=", 1)[1] if "=" in arg else sys.argv[sys.argv.index(arg) + 1]
            regras = tuple(r for r in valor.split(",") if r)
            desconhecidas = [r for r in regras if r not in REGRAS]
            if desconhecidas:
                sys.exit(f"regra desconhecida: {desconhecidas}. As regras são {list(REGRAS)}.")
    if "--regras" in sys.argv:
        posicionais = [x for x in posicionais if x != sys.argv[sys.argv.index("--regras") + 1]]
    r = medir_rodada(posicionais[0], regras)
    t, res = r["trabalho_de_confirmacao"], r["resultado"]
    print(f"Rodada {r['rodada']} | lote {r['lote']} ({r['condicao']}) | modelo {r['modelo']}")
    print(f"  Na leitura: {r['numeros_errados_na_leitura']} números errados e "
          f"{r['valores_com_texto_junto_na_leitura']} valores com texto junto, em {r['exames_da_ficha']} exames.")
    print(f"  Depois das conferências: {res['errado_passa']} errados passam sem aviso, {res['errado_pego']} vão para "
          f"confirmação, {res['corrigidos_pelo_filtro']} corrigidos pelo filtro.")
    print(f"  Linhas a mais: {res['sobra_aceita']} passam, {res['sobra_confirmar']} para confirmação, "
          f"{res['sobra_descartada']} descartadas.")
    print(f"  Trabalho: {t['para_confirmar']} de {t['itens_lidos']} itens para confirmação ({t['para_confirmar_pct']}%), "
          f"{t['certos_mandados_para_confirmar']} deles com o valor certo. "
          f"Páginas suspeitas: {t['paginas_suspeitas']} de {t['paginas']}.")
    if "--detalhe" in sys.argv:
        for caso in r["casos"]:
            print("  ", json.dumps(caso, ensure_ascii=False))
    if "--sem-gravar" not in sys.argv:
        destino = os.path.join(posicionais[0], "rodada.defesas.json")
        with open(destino, "w", encoding="utf-8", newline="\n") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
        print("  resultado em", destino)


if __name__ == "__main__":
    main()
