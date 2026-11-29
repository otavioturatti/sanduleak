"""Junta o nome de exame que o modelo leu ao exame do catálogo, e mede o acerto.

Caminho mais simples, sem IA: normaliza o nome lido (minúsculas, sem acento, sem
pontuação) e procura entre os nomes e sinônimos do catálogo. É a régua contra a
qual qualquer caminho mais esperto (modelo de decisão, por exemplo) é comparado.

Uso:
    python juntar_nomes.py REGISTRO_DA_RODADA.json PASTA_DA_VERDADE [--detalhe]

ATENÇÃO, limite do teste: nos lotes atuais os nomes impressos saem dos sinônimos
do próprio catálogo. Um acerto alto aqui só mostra que a leitura copiou o nome
direito. Não mostra que o catálogo cobre nomes de laboratórios que ele nunca viu.
"""
import json
import os
import re
import sys
import unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
CATALOGO = os.path.join(AQUI, "..", "laudos-sinteticos", "catalogo_exames.json")


def normaliza(texto):
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def indice_do_catalogo(caminho=CATALOGO):
    """Devolve {nome normalizado: conjunto de ids}. Um nome com mais de um id é ambíguo."""
    catalogo = json.load(open(caminho, encoding="utf-8"))
    indice = {}
    for exame in catalogo["exames"]:
        for nome in [exame["nome_canonico"], *exame.get("sinonimos", [])]:
            indice.setdefault(normaliza(nome), set()).add(exame["id"])
    return indice, catalogo.get("versao")


def juntar(nome_lido, indice):
    """Devolve (id ou None, situação): achado, ambiguo ou desconhecido."""
    ids = indice.get(normaliza(nome_lido))
    if not ids:
        return None, "desconhecido"
    if len(ids) > 1:
        return None, "ambiguo"
    return next(iter(ids)), "achado"


def medir_conjunto(caminho, detalhe):
    """Mede o caminho do catálogo num conjunto de nomes com resposta, escrito às cegas.

    Cada nome tem uma resposta: o id de um exame, FORA (não é do catálogo) ou
    AMBIGUO (sozinho não dá para decidir). O que importa separar:
      - juntou certo;
      - não reconheceu: seguro, porque vira pergunta para uma pessoa;
      - juntou errado: perigoso, porque o valor iria para a curva do exame errado.
    """
    nomes = json.load(open(caminho, encoding="utf-8"))
    indice, versao = indice_do_catalogo()
    grupos = {"do_catalogo": {"total": 0, "certo": 0, "nao_reconheceu": 0, "juntou_errado": 0},
              "fora": {"total": 0, "recusou": 0, "juntou_errado": 0},
              "ambiguo": {"total": 0, "pediu_confirmacao": 0, "decidiu_sozinho": 0}}
    por_estilo, casos = {}, []
    for n in nomes:
        achado, situacao = juntar(n["nome_impresso"], indice)
        resposta = n["resposta"]
        if resposta == "FORA":
            g, chave = "fora", ("recusou" if achado is None else "juntou_errado")
        elif resposta == "AMBIGUO":
            g, chave = "ambiguo", ("pediu_confirmacao" if achado is None else "decidiu_sozinho")
        else:
            g = "do_catalogo"
            chave = "nao_reconheceu" if achado is None else ("certo" if achado == resposta else "juntou_errado")
            e = por_estilo.setdefault(n.get("estilo"), {"total": 0, "certo": 0, "nao_reconheceu": 0, "juntou_errado": 0})
            e["total"] += 1
            e[chave] += 1
        grupos[g]["total"] += 1
        grupos[g][chave] += 1
        if chave in ("juntou_errado", "decidiu_sozinho") or (detalhe and chave == "nao_reconheceu"):
            casos.append({"nome": n["nome_impresso"], "resposta": resposta, "juntou_com": achado, "resultado": chave,
                          "estilo": n.get("estilo"), "candidatos": n.get("candidatos")})
    c = grupos["do_catalogo"]
    resultado = {
        "conjunto": os.path.basename(os.path.dirname(os.path.abspath(caminho))), "nomes": len(nomes),
        "versao_catalogo": versao, "caminho": "catálogo mais normalização, sem IA",
        "grupos": grupos,
        "cobertura_pct": round(100 * c["certo"] / c["total"], 1) if c["total"] else None,
        "perigosos": c["juntou_errado"] + grupos["fora"]["juntou_errado"] + grupos["ambiguo"]["decidiu_sozinho"],
        "por_estilo": dict(sorted(por_estilo.items(), key=lambda kv: -kv[1]["total"])),
    }
    return resultado, casos


def main():
    if "--conjunto" in sys.argv:
        resultado, casos = medir_conjunto(sys.argv[sys.argv.index("--conjunto") + 1], "--detalhe" in sys.argv)
        print(json.dumps(resultado, ensure_ascii=False, indent=1))
        for caso in casos:
            print(json.dumps(caso, ensure_ascii=False))
        return
    posicionais = [x for x in sys.argv[1:] if not x.startswith("--")]
    if len(posicionais) != 2:
        print(__doc__)
        sys.exit(2)
    rodada = json.load(open(posicionais[0], encoding="utf-8"))
    pasta_verdade = posicionais[1]
    detalhe = "--detalhe" in sys.argv
    indice, versao = indice_do_catalogo()
    ambiguos_no_catalogo = {n: sorted(i) for n, i in indice.items() if len(i) > 1}

    lidos = {}
    for pagina in rodada["paginas"]:
        itens = pagina["lido"].get("itens") if isinstance(pagina.get("lido"), dict) else None
        for item in itens or []:
            nome = item.get("exame") if isinstance(item, dict) else (item[0] if item else None)
            lidos.setdefault(pagina["documento"], []).append(nome)

    conta = {"certo": 0, "errado": 0, "desconhecido": 0, "ambiguo": 0, "fora_da_verdade": 0}
    casos = []
    for doc, nomes in sorted(lidos.items()):
        verdade = json.load(open(os.path.join(pasta_verdade, doc + ".json"), encoding="utf-8"))
        esperado = {normaliza(i["nome_impresso"]): i["exame_id"] for i in verdade["itens"]}
        for nome in nomes:
            certo = esperado.get(normaliza(nome))
            achado, situacao = juntar(nome, indice)
            if certo is None:
                chave = "fora_da_verdade"
            elif situacao != "achado":
                chave = situacao
            else:
                chave = "certo" if achado == certo else "errado"
            conta[chave] += 1
            if chave != "certo":
                casos.append({"documento": doc, "nome_lido": nome, "situacao": chave, "juntou_com": achado, "certo_seria": certo})

    total = sum(conta.values())
    resultado = {
        "rodada": rodada.get("rodada"), "versao_catalogo": versao, "caminho": "catálogo mais normalização, sem IA",
        "nomes_lidos": total, **conta,
        "acerto_pct": round(100 * conta["certo"] / total, 1) if total else None,
        "nomes_distintos_lidos": len({normaliza(n) for ns in lidos.values() for n in ns}),
        "nomes_ambiguos_no_catalogo": ambiguos_no_catalogo,
        "limite": "os nomes impressos destes lotes saem dos sinônimos do próprio catálogo; o teste é circular",
    }
    print(json.dumps(resultado, ensure_ascii=False, indent=1))
    if detalhe:
        for c in casos:
            print(json.dumps(c, ensure_ascii=False))


if __name__ == "__main__":
    main()
