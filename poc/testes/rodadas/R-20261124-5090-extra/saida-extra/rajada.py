"""Laudos chegando juntos: k laudos D10 mandados no mesmo instante, para k = 5, 10, 15 e 20.

Mede quanto tempo o laudo mais lento leva para ficar pronto quando k médicos mandam
laudo no mesmo segundo. Cada página vai com salt próprio (sem reaproveitamento).
uso: python3 rajada.py <url> <modelo> <saida.json>
"""
import concurrent.futures as cf
import json
import sys
import time

sys.path.insert(0, "/dados/codigo")
import ler_laudos_v4 as L  # noqa: E402

url, modelo, destino = sys.argv[1], sys.argv[2], sys.argv[3]
d10 = L.carregar_conjunto("/dados/pacote", "d10")
parametros = L.parametros_padrao()
resultado = {}
for k in (5, 10, 15, 20):
    antes = L.ler_metricas(url)
    inicio = time.monotonic()
    with cf.ThreadPoolExecutor(max_workers=k * len(d10)) as fila:
        pedidos = [(i, fila.submit(L.ler_png, url, modelo, p, parametros)) for i in range(k) for p in d10]
        respostas = [(i, f.result()) for i, f in pedidos]
    por_laudo = {}
    for i, r in respostas:
        por_laudo.setdefault(i, []).append(r)
    tempos = sorted(max(x["fim_mono"] for x in v) - inicio for v in por_laudo.values())
    problemas = sum(1 for _, r in respostas if r.get("erro") or not r.get("resposta_aproveitavel"))
    time.sleep(2)
    depois = L.ler_metricas(url)
    resultado[str(k)] = {
        "laudos_s": [round(t, 2) for t in tempos],
        "mais_lento_s": round(tempos[-1], 2),
        "mediana_s": round(tempos[len(tempos) // 2], 2),
        "paginas_com_erro_ou_nao_aproveitaveis": problemas,
        "reaproveitamento_de_prefixo": (depois.get("acertos") or 0) - (antes.get("acertos") or 0),
    }
    print(f"{k} laudos juntos: mais lento {tempos[-1]:.1f} s; mediana {tempos[len(tempos) // 2]:.1f} s; "
          f"problemas {problemas}", flush=True)
    time.sleep(20)
with open(destino, "w", encoding="utf-8") as f:
    json.dump({"url": url, "modelo": modelo, "rajadas": resultado}, f, ensure_ascii=False, indent=1)
print("registro em", destino)
