"""Mede a versão 2 das conferências por código nas rodadas já lidas, ao lado da versão 1.

Não lê laudo nenhum e não precisa de placa. Para cada rodada medida:
  1. recalcula a versão 1 e confere que o resultado é o que está gravado em
     rodada.defesas.json (a versão 1 não pode mudar);
  2. calcula a versão 2 e grava em rodada.defesas.v2.json, sem tocar no registro
     da versão 1.

ATENÇÃO, limite: a versão 2 foi escrita olhando os erros das rodadas de 21/11
nos lotes L-20261121-01 a 03. Nesses lotes ela não é um teste às cegas. Só vale
como número o que for medido em laudos que ela nunca viu.

Uso:
    python -X utf8 medir_versao_2.py                 todas as rodadas medidas
    python -X utf8 medir_versao_2.py R-20261121-10   só as rodadas pedidas
"""
import collections
import glob
import json
import os
import sys

import medir_defesas as md
from conferir_leitura import REGRAS, REGRAS_V2, VERSAO_V2, carregar_catalogo

AQUI = os.path.dirname(os.path.abspath(__file__))
COMPARA = ("exames_da_ficha", "numeros_errados_na_leitura", "valores_com_texto_junto_na_leitura", "resultado",
           "passam_sem_aviso", "trabalho_de_confirmacao")


def main():
    pedidas = [a for a in sys.argv[1:] if not a.startswith("--")]
    pastas = [os.path.join(AQUI, "rodadas", r) for r in pedidas] or sorted(glob.glob(os.path.join(AQUI, "rodadas", "R-*")))
    cat = carregar_catalogo()
    linhas, diferentes = [], []
    for pasta in pastas:
        gravado = os.path.join(pasta, "rodada.defesas.json")
        if not os.path.exists(gravado):
            continue
        v1_gravada = json.load(open(gravado, encoding="utf-8"))
        v1 = md.medir_rodada(pasta, REGRAS, cat)
        if any(json.dumps(v1.get(k), sort_keys=True) != json.dumps(v1_gravada.get(k), sort_keys=True) for k in COMPARA):
            diferentes.append(os.path.basename(pasta))
        v2 = md.medir_rodada(pasta, REGRAS_V2, cat)
        v2["conferencias"]["versao"] = VERSAO_V2
        v2["limite"] = ("Versão 2 das regras. Nos lotes L-20261121-01 a 03 ela foi escrita olhando os erros destas rodadas: "
                        "não é teste às cegas.")
        with open(os.path.join(pasta, "rodada.defesas.v2.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(v2, f, ensure_ascii=False, indent=1)
        linhas.append((os.path.basename(pasta), v1["lote"], v1["modelo"], v1, v2))
    print("versão 1 recalculada igual à gravada:", "sim, em todas" if not diferentes else f"NÃO em {diferentes}")
    grupos = collections.OrderedDict()
    for rid, lote, modelo, v1, v2 in linhas:
        g = grupos.setdefault((lote, str(modelo)), collections.Counter())
        g["rodadas"] += 1
        g["itens"] += v1["exames_da_ficha"]
        for nome, v in (("v1", v1), ("v2", v2)):
            t, r = v["trabalho_de_confirmacao"], v["resultado"]
            g[nome + "_conf"] += t["para_confirmar"]
            g[nome + "_lidos"] += t["itens_lidos"]
            g[nome + "_passam"] += v["passam_sem_aviso"]
            g[nome + "_pego"] += r["errado_pego"]
            g[nome + "_susp"] += t["paginas_suspeitas"]
            g[nome + "_nao"] += r["nao_achado"]
    print(f"{'lote':14} {'modelo':16} rod. | v1: confirmar        passam pegos susp. não achados | v2: confirmar        passam pegos susp. não achados")
    tot = collections.Counter()
    for (lote, modelo), g in grupos.items():
        tot.update(g)
        print(f"{lote:14} {modelo[-16:]:16} {g['rodadas']:3}  | {g['v1_conf']:5}/{g['v1_lidos']:<6} {100 * g['v1_conf'] / g['v1_lidos']:5.1f}% {g['v1_passam']:5} {g['v1_pego']:5} {g['v1_susp']:5} {g['v1_nao']:5}"
              f"        | {g['v2_conf']:5}/{g['v2_lidos']:<6} {100 * g['v2_conf'] / g['v2_lidos']:5.1f}% {g['v2_passam']:5} {g['v2_pego']:5} {g['v2_susp']:5} {g['v2_nao']:5}")
    print(f"{'TOTAL':31} {tot['rodadas']:3}  | {tot['v1_conf']:5}/{tot['v1_lidos']:<6} {100 * tot['v1_conf'] / tot['v1_lidos']:5.1f}% {tot['v1_passam']:5} {tot['v1_pego']:5}"
          f"                    | {tot['v2_conf']:5}/{tot['v2_lidos']:<6} {100 * tot['v2_conf'] / tot['v2_lidos']:5.1f}% {tot['v2_passam']:5} {tot['v2_pego']:5}")


if __name__ == "__main__":
    main()
