"""Traz do depósito o registro de uma ou mais rodadas, mede e mostra uma linha por rodada.

Para cada rodada pedida:
  1. copia rodadas/<RODADA>/rodada.json do depósito para poc/testes/rodadas/<RODADA>/
     (rodada já trazida não é sobrescrita: o registro de uma rodada não muda);
  2. roda o medidor de acerto (medir.py), que confere as impressões digitais das
     entradas contra o lote registrado e se recusa a medir se não baterem;
  3. roda a medida das conferências por código (medir_defesas.py);
  4. mostra o resumo: velocidade, acerto e o que as conferências fizeram.

O gcloud é chamado só pelo envoltório da prova de conceito (infra/poc-gcp/gcloud-poc.sh).

Uso:
    python -X utf8 trazer_e_medir.py R-20261121-01 R-20261121-02
    python -X utf8 trazer_e_medir.py --so-resumo R-20261119-16      (não traz nem mede de novo)
"""
import json
import os
import subprocess
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, "..", ".."))
GCLOUD = os.path.join(RAIZ, "infra", "poc-gcp", "gcloud-poc.sh")
DEPOSITO = "gs://sanduleak-exemplo-poc"
SINTETICOS = os.path.join(AQUI, "..", "laudos-sinteticos")


def pasta_da_verdade(lote):
    """A mesma regra do medir_defesas.py: o lote novo diz a pasta; o antigo é achado pela condição."""
    if lote.get("pasta"):
        return os.path.join(SINTETICOS, *lote["pasta"].split("/"), "verdade")
    condicao = (lote.get("variacao") or {}).get("condicao")
    if condicao:
        return os.path.join(SINTETICOS, "lotes_dificeis", condicao, "verdade")
    return os.path.join(SINTETICOS, "lote_amostra", "verdade")


def roda(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=AQUI)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def trazer(rodada):
    pasta = os.path.join(AQUI, "rodadas", rodada)
    destino = os.path.join(pasta, "rodada.json")
    if os.path.exists(destino):
        return destino, "já estava aqui"
    os.makedirs(pasta, exist_ok=True)
    codigo, saida = roda(["bash", GCLOUD, "storage", "cp", f"{DEPOSITO}/rodadas/{rodada}/rodada.json", destino.replace("\\", "/")])
    if codigo != 0 or not os.path.exists(destino):
        if not os.listdir(pasta):
            os.rmdir(pasta)
        return None, saida.strip().splitlines()[-1] if saida.strip() else "falhou"
    return destino, "trazida do depósito"


def resumo(rodada):
    pasta = os.path.join(AQUI, "rodadas", rodada)
    r = json.load(open(os.path.join(pasta, "rodada.json"), encoding="utf-8"))
    linha = {"rodada": rodada, "lote": r["entradas"]["lote"], "modelo": r["entradas"].get("modelo", {}).get("nome") if isinstance(r["entradas"].get("modelo"), dict) else r["entradas"].get("modelo"),
             "maquina": "%s em %s" % (r["entradas"].get("maquina", {}).get("tipo"), r["entradas"].get("maquina", {}).get("zona")),
             "codigo": (r["entradas"].get("codigo_sha256") or "")[:12]}
    q = r["resumo"].get("quente") or {}
    linha.update({"cenario": q.get("cenario"), "paginas": r["resumo"].get("paginas"), "aproveitaveis": r["resumo"].get("respostas_aproveitaveis"),
                  "paginas_por_minuto": q.get("paginas_por_minuto"), "tempo_do_lote_s": q.get("tempo_do_lote_s"),
                  "usd_por_mil_paginas": (r["resumo"].get("custo") or {}).get("usd_por_mil_paginas"),
                  "partida_a_frio": r["resumo"].get("partida_a_frio")})
    caminho = os.path.join(pasta, "rodada.medicao.json")
    if os.path.exists(caminho):
        m = json.load(open(caminho, encoding="utf-8"))
        t = m["total"]
        linha.update({"itens": t["itens"], "achou_pct": t["achou_pct"], "numeros_errados": t.get("numeros_errados"),
                      "com_texto_junto": t.get("valores_com_texto_junto"), "sobras": t["sobras"],
                      "unidade_pct": t["unidade_pct"], "referencia_pct": t["referencia_pct"], "campos": m["campos_do_documento"]})
    caminho = os.path.join(pasta, "rodada.defesas.json")
    if os.path.exists(caminho):
        d = json.load(open(caminho, encoding="utf-8"))
        tc = d["trabalho_de_confirmacao"]
        linha.update({"passam_sem_aviso": d["passam_sem_aviso"], "errado_pego": d["resultado"]["errado_pego"],
                      "para_confirmar": tc["para_confirmar"], "itens_lidos": tc["itens_lidos"], "para_confirmar_pct": tc["para_confirmar_pct"],
                      "certos_para_confirmar": tc["certos_mandados_para_confirmar"], "paginas_suspeitas": tc["paginas_suspeitas"],
                      "nao_achado": d["resultado"]["nao_achado"], "sobra_aceita": d["resultado"]["sobra_aceita"]})
    return linha


def main():
    so_resumo = "--so-resumo" in sys.argv
    rodadas = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not rodadas:
        print(__doc__)
        sys.exit(2)
    linhas = []
    for rodada in rodadas:
        if not so_resumo:
            destino, como = trazer(rodada)
            if not destino:
                print(f"{rodada}: ainda não está no depósito ({como})")
                continue
            reg = json.load(open(destino, encoding="utf-8"))
            lote_arquivo = os.path.join(AQUI, "lotes", reg["entradas"]["lote"] + ".json")
            lote = json.load(open(lote_arquivo, encoding="utf-8"))
            codigo, saida = roda([sys.executable, "-X", "utf8", "medir.py", destino, lote_arquivo, pasta_da_verdade(lote)])
            if not os.path.exists(os.path.join(os.path.dirname(destino), "rodada.medicao.json")):
                print(f"{rodada}: o medidor recusou ou falhou ({como}):")
                print("   " + "\n   ".join(saida.strip().splitlines()[-8:]))
                continue
            codigo, saida = roda([sys.executable, "-X", "utf8", "medir_defesas.py", os.path.dirname(destino)])
            if codigo != 0:
                print(f"{rodada}: a medida das conferências falhou:")
                print("   " + "\n   ".join(saida.strip().splitlines()[-8:]))
        try:
            linhas.append(resumo(rodada))
        except FileNotFoundError:
            print(f"{rodada}: sem registro local")
    for l in linhas:
        print(f"\n{l['rodada']} | lote {l['lote']} | {l.get('modelo')} | {l.get('cenario')} | {l['maquina']} | leitor {l['codigo']}")
        print(f"  páginas {l['paginas']} (aproveitáveis {l['aproveitaveis']}) | {l['paginas_por_minuto']} pág/min | lote em {l['tempo_do_lote_s']} s | US$ {l['usd_por_mil_paginas']} por mil páginas")
        if "itens" in l:
            print(f"  leitura: {l['itens']} exames | achou {l['achou_pct']}% | número errado {l['numeros_errados']} | com texto junto {l['com_texto_junto']} | linhas a mais {l['sobras']} | unidade {l['unidade_pct']}% | faixa {l['referencia_pct']}% | campos {l['campos']}")
        if "passam_sem_aviso" in l:
            print(f"  conferências: passam sem aviso {l['passam_sem_aviso']} | errados pegos {l['errado_pego']} | para confirmar {l['para_confirmar']} de {l['itens_lidos']} ({l['para_confirmar_pct']}%) | certos mandados para confirmar {l['certos_para_confirmar']} | páginas suspeitas {l['paginas_suspeitas']} | não achados {l['nao_achado']}")
        if l.get("partida_a_frio"):
            print(f"  partida a frio: {json.dumps(l['partida_a_frio'], ensure_ascii=False)[:300]}")


if __name__ == "__main__":
    main()
