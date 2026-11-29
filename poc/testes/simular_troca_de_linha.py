"""Teste de esforço das conferências por código: trocas de linha simuladas.

As conferências (conferir_leitura.py) foram escritas depois de olhar os erros de
três rodadas. Medir nelas mesmas diz pouco. Este programa cria, por código,
muitas trocas de linha que o modelo não fez, e conta quantos valores errados
passariam sem aviso.

Como funciona: parte de uma rodada em que o modelo leu tudo certo. Em cada
página, separa os blocos de exames (linhas seguidas do mesmo grupo do catálogo)
e desloca as linhas de um bloco por vez, de sete jeitos. Os quatro primeiros
apareceram nas rodadas de foto ruim de 19/11/2026. Os três últimos são piores
do que o que foi visto: não deixam nenhuma pista de estrutura.

  titulo_engole               o título da seção fica com o primeiro valor, cada
                              exame fica com o valor da linha de baixo e o último
                              exame some
  rodizio                     cada exame fica com o valor da linha de cima, e o
                              primeiro exame vai para o fim com o último valor
  valor_sem_nome_no_fim       cada exame fica com o valor da linha de cima, e o
                              último valor sobra sem nome
  primeiro_sem_valor          o primeiro exame fica sem valor, os outros com o
                              valor da linha de cima, e o último valor sobra
  titulo_desconhecido_engole  como titulo_engole, com um título que a lista de
                              títulos não conhece
  desliza_para_baixo          a partir de uma linha qualquer do bloco, cada exame
                              fica com o valor da linha de cima; nada sobra
  desliza_para_cima           a partir de uma linha qualquer do bloco, cada exame
                              fica com o valor da linha de baixo; nada sobra

Uso:
    python simular_troca_de_linha.py PASTA_DA_RODADA_BASE [--id S-AAAAMMDD-NN] [--detalhe]

Com --id, o resultado é gravado em simulacoes/<id>.json.

Limites: é simulação, e não erro de modelo. As faixas e as unidades vêm do
catálogo fictício, o mesmo que gerou os laudos. Mostra onde as conferências são
fracas, e não quantas vezes o modelo vai errar.
"""
import hashlib
import json
import os
import sys

from conferir_leitura import CAMPOS, REGRAS, VERSAO, carregar_catalogo, conferir_pagina
from juntar_nomes import CATALOGO, normaliza
from medir import mesmo_valor

AQUI = os.path.dirname(os.path.abspath(__file__))
TITULO_DESCONHECIDO = "SETOR TÉCNICO 3"
PADROES = ("titulo_engole", "rodizio", "valor_sem_nome_no_fim", "primeiro_sem_valor",
           "titulo_desconhecido_engole", "desliza_para_baixo", "desliza_para_cima")
VISTOS = PADROES[:4]

CONJUNTOS = {
    "todas as regras": REGRAS,
    "sem contágio": tuple(r for r in REGRAS if r != "contagio"),
    "sem unidade": tuple(r for r in REGRAS if r != "unidade"),
    "sem faixa": tuple(r for r in REGRAS if r != "faixa"),
    "sem estrutura": tuple(r for r in REGRAS if r != "estrutura"),
    "só unidade, com contágio": ("nome", "filtro_valor", "unidade", "contagio"),
    "só faixa, com contágio": ("nome", "filtro_valor", "faixa", "contagio"),
    "só estrutura, com contágio": ("nome", "filtro_valor", "estrutura", "contagio"),
}


def cauda(item):
    return {k: item.get(k) for k in ("valor", "unidade", "referencia")}


def linha(nome, c):
    return {"exame": nome, **(c or {"valor": None, "unidade": None, "referencia": None})}


def deslocar(bloco, padrao, inicio, titulo):
    """Devolve o bloco com as linhas trocadas, do jeito do padrão."""
    nomes, caudas, n = [i["exame"] for i in bloco], [cauda(i) for i in bloco], len(bloco)
    para_cima = [linha(nomes[i + 1], caudas[i]) for i in range(n - 1)]    # exame com o valor da linha de cima
    para_baixo = [linha(nomes[i], caudas[i + 1]) for i in range(n - 1)]   # exame com o valor da linha de baixo
    if padrao == "titulo_engole":
        return [linha(titulo, caudas[0])] + para_baixo
    if padrao == "titulo_desconhecido_engole":
        return [linha(TITULO_DESCONHECIDO, caudas[0])] + para_baixo
    if padrao == "rodizio":
        return para_cima + [linha(nomes[0], caudas[-1])]
    if padrao == "valor_sem_nome_no_fim":
        return para_cima + [linha("", caudas[-1])]
    if padrao == "primeiro_sem_valor":
        return [linha(nomes[0], None)] + para_cima + [linha("", caudas[-1])]
    if padrao == "desliza_para_baixo":
        return bloco[:inicio] + para_cima[inicio:]
    if padrao == "desliza_para_cima":
        return bloco[:inicio] + para_baixo[inicio:]
    raise ValueError(padrao)


def paginas_da_base(pasta_rodada, cat, grupo_do_exame):
    """Páginas lidas da rodada base, cada uma já separada em blocos do mesmo grupo."""
    rodada = json.load(open(os.path.join(pasta_rodada, "rodada.json"), encoding="utf-8"))
    medicao = json.load(open(os.path.join(pasta_rodada, "rodada.medicao.json"), encoding="utf-8"))
    t = medicao["total"]
    if t["erros_perigosos"] or t["sobras"] or t["achou_pct"] != 100.0:
        sys.exit(f"{rodada['rodada']} não serve de base: a leitura tem erro, sobra ou exame não achado.")
    paginas = []
    for p in rodada["paginas"]:
        itens = [dict(zip(CAMPOS, i + [None] * 4)) if isinstance(i, list) else i for i in p["lido"]["itens"]]
        blocos = []
        for item in itens:
            ids = cat["indice"].get(normaliza(item["exame"])) or set()
            grupo = grupo_do_exame.get(next(iter(ids))) if len(ids) == 1 else None
            if blocos and blocos[-1]["grupo"] == grupo:
                blocos[-1]["itens"].append(item)
            else:
                blocos.append({"grupo": grupo, "itens": [item]})
        paginas.append({"pagina": p["pagina"], "blocos": blocos})
    return rodada["rodada"], paginas


def casos_simulados(paginas, titulos_dos_grupos):
    """Gera (descrição, itens da página trocada, valor certo de cada exame)."""
    for pagina in paginas:
        certo = {i["exame"]: i["valor"] for b in pagina["blocos"] for i in b["itens"]}
        for n, bloco in enumerate(pagina["blocos"]):
            if bloco["grupo"] is None or len(bloco["itens"]) < 2:
                continue
            titulo = titulos_dos_grupos[bloco["grupo"]].upper()
            for padrao in PADROES:
                inicios = range(len(bloco["itens"]) - 1) if padrao.startswith("desliza") else [0]
                for inicio in inicios:
                    trocado = deslocar(bloco["itens"], padrao, inicio, titulo)
                    itens = [i for k, b in enumerate(pagina["blocos"]) for i in (trocado if k == n else b["itens"])]
                    yield {"padrao": padrao, "pagina": pagina["pagina"], "grupo": bloco["grupo"], "inicio": inicio}, itens, certo


def avaliar(itens, certo, cat, regras):
    """Conta, na página trocada, os valores errados e quantos deles seguiriam sem aviso."""
    errados = passam = certos_confirmar = 0
    quais = []
    for i in conferir_pagina(itens, cat, regras):
        conf = i["conferencia"]
        if i["exame"] not in certo or conf["valor"] is None:
            continue
        if mesmo_valor(conf["valor"], certo[i["exame"]]):
            certos_confirmar += conf["situacao"] == "confirmar"
            continue
        errados += 1
        if conf["situacao"] == "aceitar":
            passam += 1
            quais.append(f"{i['exame']}: {conf['valor']} {conf['unidade'] or ''} (o certo é {certo[i['exame']]})")
    return errados, passam, certos_confirmar, quais


def simular(pasta_rodada, detalhe=False):
    cat = carregar_catalogo()
    bruto = json.load(open(CATALOGO, encoding="utf-8"))
    grupo_do_exame = {e["id"]: e["grupo"] for e in bruto["exames"]}
    base, paginas = paginas_da_base(pasta_rodada, cat, grupo_do_exame)
    casos = [c for c in casos_simulados(paginas, bruto["grupos"])]

    resultado = {}
    for nome, regras in CONJUNTOS.items():
        por_padrao = {p: {"casos": 0, "casos_com_valor_errado_passando": 0, "valores_errados": 0,
                          "valores_errados_que_passam": 0} for p in PADROES}
        furos = []
        for descricao, itens, certo in casos:
            errados, passam, _, quais = avaliar(itens, certo, cat, regras)
            if not errados:
                continue  # a troca não mudou nenhum valor (linhas vizinhas com o mesmo número)
            r = por_padrao[descricao["padrao"]]
            r["casos"] += 1
            r["casos_com_valor_errado_passando"] += passam > 0
            r["valores_errados"] += errados
            r["valores_errados_que_passam"] += passam
            if passam:
                furos.append({**descricao, "passam": quais})
        soma = lambda chave, quais_padroes: sum(por_padrao[p][chave] for p in quais_padroes)
        resultado[nome] = {
            "regras": list(regras), "por_padrao": por_padrao,
            "padroes_vistos": {k: soma(k, VISTOS) for k in ("casos", "casos_com_valor_errado_passando",
                                                           "valores_errados", "valores_errados_que_passam")},
            "todos_os_padroes": {k: soma(k, PADROES) for k in ("casos", "casos_com_valor_errado_passando",
                                                              "valores_errados", "valores_errados_que_passam")},
            "furos": furos,
        }

    print(f"Base: {base}, {len(paginas)} páginas. Conferências versão {VERSAO}, catálogo {cat['versao']}.")
    print(f"{'regras ligadas':28} | {'padrões vistos na foto ruim':^34} | {'todos os sete padrões':^34}")
    print(f"{'':28} | {'trocas':>7} {'com furo':>9} {'erros':>7} {'passam':>7} | {'trocas':>7} {'com furo':>9} {'erros':>7} {'passam':>7}")
    for nome, r in resultado.items():
        v, t = r["padroes_vistos"], r["todos_os_padroes"]
        print(f"{nome:28} | {v['casos']:7d} {v['casos_com_valor_errado_passando']:9d} {v['valores_errados']:7d} "
              f"{v['valores_errados_que_passam']:7d} | {t['casos']:7d} {t['casos_com_valor_errado_passando']:9d} "
              f"{t['valores_errados']:7d} {t['valores_errados_que_passam']:7d}")
    print("\nCom todas as regras, por padrão:")
    for p, r in resultado["todas as regras"]["por_padrao"].items():
        print(f"  {p:28} {r['casos']:5d} trocas, {r['casos_com_valor_errado_passando']:4d} com furo, "
              f"{r['valores_errados_que_passam']:5d} de {r['valores_errados']} valores errados passam")
    if detalhe:
        for furo in resultado["todas as regras"]["furos"]:
            print("  ", json.dumps(furo, ensure_ascii=False))
    return {"rodada_base": base, "paginas": len(paginas),
            "conferencias": {"versao": VERSAO, "versao_catalogo": cat["versao"],
                             "codigo_sha256": hashlib.sha256(open(os.path.join(AQUI, "conferir_leitura.py"), "rb").read()).hexdigest()},
            "simulador_sha256": hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest(),
            "padroes": list(PADROES), "padroes_vistos_na_foto_ruim": list(VISTOS),
            "limite": "trocas criadas por código, e não erros de modelo; faixas e unidades do catálogo fictício",
            "resultado": resultado}


def main():
    posicionais = [x for x in sys.argv[1:] if not x.startswith("--")]
    identificador = sys.argv[sys.argv.index("--id") + 1] if "--id" in sys.argv else None
    posicionais = [x for x in posicionais if x != identificador]
    if len(posicionais) != 1:
        print(__doc__)
        sys.exit(2)
    r = simular(posicionais[0], "--detalhe" in sys.argv)
    if identificador:
        os.makedirs(os.path.join(AQUI, "simulacoes"), exist_ok=True)
        destino = os.path.join(AQUI, "simulacoes", identificador + ".json")
        if os.path.exists(destino):
            sys.exit(f"{destino} já existe. Uma simulação registrada não é sobrescrita: use outro identificador.")
        with open(destino, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"simulacao": identificador, **r}, f, ensure_ascii=False, indent=1)
        print("resultado em", destino)


if __name__ == "__main__":
    main()
