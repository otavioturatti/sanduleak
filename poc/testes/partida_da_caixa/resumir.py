"""RASCUNHO DE TESTE, DESCARTÁVEL (23/11/2026).

Refaz, a partir das medidas brutas, o resumo do teste de partida da caixa, sem usar
o resumo que o medidor gravou. Serve para conferir os números antes de citar.

Uso: python -X utf8 resumir.py V-20261123-02-partida-da-caixa.json
"""
import collections
import json
import math
import statistics
import sys


def p95(valores):
    ordenados = sorted(valores)
    return ordenados[max(0, math.ceil(0.95 * len(ordenados)) - 1)]


def trio(valores):
    return "%7.1f %7.1f %7.1f" % (statistics.median(valores), p95(valores), max(valores))


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        dados = json.load(f)
    medidas = dados["medidas"]
    validas = [m for m in medidas if not m["aquecimento"]]
    print("medidas: %d (aquecimento: %d, com falha: %d)" % (
        len(medidas), len(medidas) - len(validas), sum(1 for m in medidas if not m["ok"])))
    print("ambiente:", json.dumps(dados["ambiente"], ensure_ascii=False))
    print("console da máquina virtual leve:", dados["console_da_microvm"])
    print("início e fim (UTC):", dados["inicio_utc"], dados["fim_utc"])

    grupos = collections.defaultdict(list)
    for m in validas:
        grupos[(m["lote"], m["arranjo"], m["passada"])].append(m)
        grupos[(m["lote"], m["arranjo"], "todas")].append(m)
    print()
    print("tempos em milissegundos: mediana, percentil 95 e pior caso")
    print("%-14s %-9s %-7s %3s | %-23s | %-23s | %-23s" % (
        "lote", "arranjo", "passada", "n", "caixa de pé", "primeira página", "última página"))
    for chave in sorted(grupos, key=lambda c: (c[0], c[1], str(c[2]))):
        itens = grupos[chave]
        de_pe = [m["ms_caixa_de_pe"] for m in itens if m.get("ms_caixa_de_pe") is not None]
        print("%-14s %-9s %-7s %3d | %-23s | %-23s | %-23s" % (
            chave[0], chave[1], chave[2], len(itens),
            trio(de_pe) if de_pe else "-",
            trio([m["ms_primeira_pagina"] for m in itens]),
            trio([m["ms_ultima_pagina"] for m in itens])))

    print()
    print("páginas por lote (uma passada):", {
        lote: sum(m["paginas"] for m in validas if m["lote"] == lote and m["arranjo"] == "processo" and m["passada"] == 1)
        for lote in sorted({m["lote"] for m in validas})})

    somas = collections.defaultdict(set)
    for m in medidas:
        somas[(m["lote"], m["documento"])].add(m["sha256"])
    print("documentos: %d, com pontos de imagem idênticos em todos os arranjos e passadas: %d" % (
        len(somas), sum(1 for v in somas.values() if len(v) == 1)))

    regras = collections.Counter(r for m in validas if m["arranjo"] == "microvm" for r in m["regra_de_pagina_pronta"])
    print("máquina virtual leve, regra que deu a página por pronta:", dict(regras))

    microvm = [m for m in validas if m["arranjo"] == "microvm"]
    print("máquina virtual leve, da caixa de pé até a primeira página:", trio(
        [m["ms_primeira_pagina"] - m["ms_caixa_de_pe"] for m in microvm]))
    print("máquina virtual leve, do início até o comando de partida dado:", trio(
        [m["ms_comando_dado"] for m in microvm]))
    print("máquina virtual leve, até a caixa destruída:", trio([m["ms_caixa_destruida"] for m in microvm]))
    conteiner = [m for m in validas if m["arranjo"] == "conteiner"]
    print("contêiner, até o contêiner encerrado e removido:", trio([m["ms_caixa_encerrada"] for m in conteiner]))
    print("aquecimento (fora das contas):", [
        (m["lote"], m["arranjo"], m["ms_primeira_pagina"]) for m in medidas if m["aquecimento"]])


if __name__ == "__main__":
    main()
