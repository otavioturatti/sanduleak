"""Medidor de acerto de uma rodada de leitura de laudos.

Compara o que o modelo leu com a ficha de verdade de cada laudo sintético.
Antes de medir, confere se os laudos lidos são os do lote registrado: se a
impressão digital de algum arquivo não bater, a rodada é recusada.

Uso:
    python medir.py REGISTRO_DA_RODADA.json REGISTRO_DO_LOTE.json PASTA_DA_VERDADE [--detalhe] [--exploratoria]

Com --exploratoria a conferência das impressões digitais é pulada e o resultado
sai marcado como exploratório (não vale como número de pitch).

Um "erro perigoso" é um exame encontrado com valor diferente do impresso: é o
erro que passaria sem ninguém notar se não houvesse conferência por uma pessoa.
Desde 19/11/2026 o medidor separa o perigoso em dois: "número errado" (o número
lido é outro) e "com texto junto" (o número está certo, mas veio a unidade
grudada). A soma dos dois é o perigoso pela regra estrita.
"""
import hashlib
import json
import os
import re
import sys
import unicodedata

TROCAS = str.maketrans({"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
                        "µ": "u", "μ": "u", "×": "x"})


def sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def norm(texto):
    """Minúsculas, sem acento, sem pontuação nas pontas e com um espaço só."""
    if texto is None:
        return ""
    t = unicodedata.normalize("NFKD", str(texto).translate(TROCAS))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", t).strip(" .:;,-")


def numero(texto):
    """Lê um número no padrão brasileiro (ponto de milhar, vírgula decimal)."""
    if texto is None:
        return None
    t = str(texto).strip().replace(" ", "")
    if not re.fullmatch(r"[<>]?-?[\d.,]+", t):
        return None
    t = t.lstrip("<>")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def mesmo_valor(a, b):
    if norm(a).replace(" ", "") == norm(b).replace(" ", ""):
        return True
    na, nb = numero(a), numero(b)
    return na is not None and nb is not None and abs(na - nb) < 1e-9


def classe_do_valor(lido, impresso):
    """Diz o que houve com um valor que não bateu com o impresso.

    com_texto: o número lido é o impresso, mas veio texto junto (em geral a
    unidade grudada, "4,51 milhões/mm3" no lugar de "4,51"). Um filtro no código
    resolve.
    numero_errado: o número em si é outro. É o erro perigoso de verdade.
    """
    m = re.match(r"\s*([<>]?\s*-?[\d.,]*\d)", str(lido or ""))
    if m and mesmo_valor(m.group(1), impresso):
        return "com_texto"
    return "numero_errado"


def achar_item(nome_impresso, lidos, usados):
    """Índice do item lido que corresponde a um exame da ficha, ou None.

    Primeiro o nome igual (sem acento nem caixa); depois um nome contido no
    outro. Cada item lido só casa uma vez: os já usados ficam de fora.
    """
    alvo = norm(nome_impresso)
    achado = next((i for i, x in enumerate(lidos) if i not in usados and norm(x.get("exame")) == alvo), None)
    if achado is None:
        achado = next((i for i, x in enumerate(lidos) if i not in usados and norm(x.get("exame"))
                       and (alvo in norm(x.get("exame")) or norm(x.get("exame")) in alvo)), None)
    return achado


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def main():
    posicionais = [x for x in sys.argv[1:] if not x.startswith("--")]
    if len(posicionais) != 3:
        print(__doc__)
        sys.exit(2)
    detalhe = "--detalhe" in sys.argv
    exploratoria = "--exploratoria" in sys.argv
    rodada = json.load(open(posicionais[0], encoding="utf-8"))
    lote = json.load(open(posicionais[1], encoding="utf-8"))
    pasta_verdade = posicionais[2]
    do_lote = {d["id"]: d for d in lote["documentos"]}

    # 1. Controle das entradas.
    problemas = []
    for doc_id, d in do_lote.items():
        caminho = os.path.join(pasta_verdade, doc_id + ".json")
        if not os.path.exists(caminho):
            problemas.append(f"falta a ficha de {doc_id}")
        elif sha256(caminho) != d["verdade_sha256"]:
            problemas.append(f"a ficha de {doc_id} mudou depois do registro do lote")
    if not exploratoria:
        lidos = {a["nome"][:-4]: a["sha256"] for a in rodada.get("entradas", {}).get("arquivos", [])}
        if rodada.get("entradas", {}).get("lote") != lote["lote"]:
            problemas.append(f"a rodada diz lote {rodada.get('entradas', {}).get('lote')!r}, o registro é {lote['lote']!r}")
        for doc_id, d in do_lote.items():
            if doc_id not in lidos:
                problemas.append(f"{doc_id} está no lote e não foi lido")
            elif lidos[doc_id] != d["pdf_sha256"]:
                problemas.append(f"o PDF de {doc_id} lido na rodada não é o do lote")
        for doc_id in lidos:
            if doc_id not in do_lote:
                problemas.append(f"{doc_id} foi lido e não está no lote")
    if problemas:
        print("RODADA RECUSADA: as entradas não batem com o lote registrado.")
        for p in problemas:
            print("  -", p)
        sys.exit(2)

    # 2. O que foi lido, juntando as páginas de cada documento.
    lido_itens, lido_doc, invalidas = {}, {}, 0
    for p in rodada["paginas"]:
        doc = p.get("documento") or re.sub(r"-\d+\.png$", "", p["pagina"])
        conteudo = p.get("lido") if isinstance(p.get("lido"), dict) else None
        itens = conteudo.get("itens") if conteudo else None
        if not isinstance(itens, list):
            invalidas += 1
            itens = []
        for i in itens:
            if isinstance(i, list):  # resposta enxuta: [exame, valor, unidade, referência]
                i = dict(zip(("exame", "valor", "unidade", "referencia"), i + [None] * 4))
            if isinstance(i, dict):
                lido_itens.setdefault(doc, []).append(i)
        lido_itens.setdefault(doc, [])
        if conteudo:
            campos = lido_doc.setdefault(doc, {})
            for k in ("paciente", "data_coleta", "laboratorio"):
                if conteudo.get(k) and not campos.get(k):
                    campos[k] = conteudo[k]

    # 3. Comparação com a ficha.
    chaves = ("itens", "achados", "valor", "unidade", "referencia", "perigosos", "sobras", "numero_errado", "com_texto")
    total = dict.fromkeys(chaves, 0)
    por_lab, por_doc, erros = {}, [], []
    doc_campos = dict(documentos=0, paciente=0, data_coleta=0, laboratorio=0)
    for doc_id in sorted(do_lote):
        v = json.load(open(os.path.join(pasta_verdade, doc_id + ".json"), encoding="utf-8"))
        m = list(lido_itens.get(doc_id, []))
        usados = set()
        c = dict.fromkeys(chaves, 0)
        c["itens"] = len(v["itens"])
        for item in v["itens"]:
            achado = achar_item(item["nome_impresso"], m, usados)
            if achado is None:
                erros.append({"tipo": "não achou", "documento": doc_id, "exame": item["nome_impresso"]})
                continue
            usados.add(achado)
            x = m[achado]
            c["achados"] += 1
            if mesmo_valor(x.get("valor"), item["valor_impresso"]):
                c["valor"] += 1
            else:
                c["perigosos"] += 1
                classe = classe_do_valor(x.get("valor"), item["valor_impresso"])
                c[classe] += 1
                erros.append({"tipo": "valor", "classe": classe, "documento": doc_id, "exame": item["nome_impresso"],
                              "impresso": item["valor_impresso"], "lido": x.get("valor")})
            if norm(x.get("unidade")) == norm(item["unidade_impressa"]):
                c["unidade"] += 1
            else:
                erros.append({"tipo": "unidade", "documento": doc_id, "exame": item["nome_impresso"],
                              "impresso": item["unidade_impressa"], "lido": x.get("unidade")})
            if norm(x.get("referencia")) == norm(item["faixa_referencia_impressa"]):
                c["referencia"] += 1
        c["sobras"] = len(m) - len(usados)
        for i, x in enumerate(m):
            if i not in usados:
                erros.append({"tipo": "sobra", "documento": doc_id, "exame": x.get("exame"), "lido": x.get("valor")})
        lab = v["documento"]["laboratorio_id"]
        alvo_lab = por_lab.setdefault(lab, dict.fromkeys(chaves, 0))
        for k in chaves:
            total[k] += c[k]
            alvo_lab[k] += c[k]
        por_doc.append({"documento": doc_id, "laboratorio": lab, **c})

        d, lido = v["documento"], lido_doc.get(doc_id, {})
        doc_campos["documentos"] += 1
        if norm(lido.get("paciente")) == norm(d["paciente"]["nome"]):
            doc_campos["paciente"] += 1
        if str(lido.get("data_coleta") or "")[:10] == d["data_coleta"]:
            doc_campos["data_coleta"] += 1
        nl, nv = norm(lido.get("laboratorio")), norm(d["laboratorio"])
        if nl and (nl in nv or nv in nl):
            doc_campos["laboratorio"] += 1

    def taxas(c):
        return {"itens": c["itens"], "achou_pct": pct(c["achados"], c["itens"]), "valor_pct": pct(c["valor"], c["itens"]),
                "unidade_pct": pct(c["unidade"], c["itens"]), "referencia_pct": pct(c["referencia"], c["itens"]),
                "erros_perigosos": c["perigosos"], "sobras": c["sobras"],
                "numeros_errados": c["numero_errado"], "valores_com_texto_junto": c["com_texto"]}

    medicao = {
        "rodada": rodada.get("rodada"), "lote": lote["lote"], "exploratoria": exploratoria,
        "modelo": (rodada.get("entradas", {}).get("modelo") or {}).get("nome") or rodada.get("modelo"),
        "paginas": len(rodada["paginas"]), "paginas_sem_resposta_aproveitavel": invalidas,
        "total": taxas(total),
        "por_laboratorio": {k: taxas(v) for k, v in sorted(por_lab.items())},
        "campos_do_documento": {"documentos": doc_campos["documentos"],
                                "paciente_pct": pct(doc_campos["paciente"], doc_campos["documentos"]),
                                "data_coleta_pct": pct(doc_campos["data_coleta"], doc_campos["documentos"]),
                                "laboratorio_pct": pct(doc_campos["laboratorio"], doc_campos["documentos"])},
        "por_documento": por_doc, "erros": erros,
    }
    destino = os.path.splitext(posicionais[0])[0] + ".medicao.json"
    with open(destino, "w", encoding="utf-8", newline="\n") as f:
        json.dump(medicao, f, ensure_ascii=False, indent=1)

    t = medicao["total"]
    print(("RODADA EXPLORATÓRIA (não vale como número de pitch)\n" if exploratoria else "") +
          f"Rodada {medicao['rodada']} | lote {lote['lote']} | modelo {medicao['modelo']}")
    print(f"{'':12} {'itens':>5} {'achou':>7} {'valor':>7} {'unid.':>7} {'faixa':>7} {'perig.':>6} {'sobras':>6} {'núm.err':>7} {'c/texto':>7}")
    for nome, c in list(medicao["por_laboratorio"].items()) + [("TOTAL", t)]:
        print(f"{nome:12} {c['itens']:5d} {c['achou_pct']:6.1f}% {c['valor_pct']:6.1f}% {c['unidade_pct']:6.1f}% "
              f"{c['referencia_pct']:6.1f}% {c['erros_perigosos']:6d} {c['sobras']:6d} {c['numeros_errados']:7d} {c['valores_com_texto_junto']:7d}")
    cd = medicao["campos_do_documento"]
    print(f"Campos do documento, em {cd['documentos']} laudos: paciente {cd['paciente_pct']}%, "
          f"data da coleta {cd['data_coleta_pct']}%, laboratório {cd['laboratorio_pct']}%")
    print(f"Páginas: {medicao['paginas']} (sem resposta aproveitável: {invalidas})")
    if detalhe:
        for e in erros:
            print("  ", json.dumps(e, ensure_ascii=False))
    print("medição em", destino)


if __name__ == "__main__":
    main()
