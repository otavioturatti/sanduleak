#!/bin/bash
# Lê os laudos em PDF do depósito com o modelo local e mede tempo por página.
# Cada página vira imagem antes de ser lida, como no desenho do produto.
export DEBIAN_FRONTEND=noninteractive
MODELO="${MODELO:-qwen3.5:9b}"
DEPOSITO="gs://sanduleak-exemplo-poc"
command -v pdftoppm >/dev/null 2>&1 || apt-get install -y -qq poppler-utils >/dev/null
rm -rf /dados/entrada /dados/paginas && mkdir -p /dados/entrada /dados/paginas /dados/saida
gcloud storage cp "$DEPOSITO/entrada/*.pdf" /dados/entrada/ >/dev/null 2>&1
echo "laudos recebidos: $(ls /dados/entrada/*.pdf | wc -l)"
for pdf in /dados/entrada/*.pdf; do
  pdftoppm -r 150 -png "$pdf" "/dados/paginas/$(basename "$pdf" .pdf)"
done
echo "páginas: $(ls /dados/paginas/*.png | wc -l)"

cat > /dados/ler.py <<'PYEOF'
import base64, glob, json, os, sys, time, urllib.request

MODELO = sys.argv[1]
PEDIDO = (
    "A imagem é uma página de um laudo de exames laboratoriais em português. "
    "Extraia todas as linhas de resultado que aparecem na página. "
    "Responda somente com JSON neste formato: "
    '{"laboratorio": texto ou null, "paciente": texto ou null, "data_coleta": "AAAA-MM-DD" ou null, '
    '"itens": [{"exame": nome como impresso, "valor": valor como impresso, '
    '"unidade": unidade como impressa ou null, "referencia": faixa de referência como impressa ou null}]}. '
    "Copie os textos exatamente como estão impressos. Não invente nada, não interprete e não comente os resultados. "
    "Se a página não tiver resultados, devolva a lista de itens vazia."
)


def chamar(imagem_b64, pensar):
    corpo = {
        "model": MODELO,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0, "num_ctx": 16384, "num_predict": 6000},
        "messages": [{"role": "user", "content": PEDIDO, "images": [imagem_b64]}],
    }
    if pensar is not None:
        corpo["think"] = pensar
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps(corpo).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read().decode("utf-8"))


resultados = []
pensar = False
for caminho in sorted(glob.glob("/dados/paginas/*.png")):
    with open(caminho, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    t0 = time.time()
    erro = None
    try:
        try:
            resp = chamar(b64, pensar)
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode("utf-8", "replace")[:300]
            if pensar is not None:
                pensar = None
                resp = chamar(b64, None)
            else:
                raise RuntimeError(detalhe)
    except Exception as e:  # registra e segue para a próxima página
        erro = str(e)[:300]
        resp = {}
    parede = time.time() - t0
    texto = (resp.get("message") or {}).get("content", "")
    try:
        lido = json.loads(texto)
    except Exception:
        lido = None
    reg = {
        "pagina": os.path.basename(caminho),
        "segundos": round(parede, 2),
        "carga_s": round(resp.get("load_duration", 0) / 1e9, 2),
        "tokens_entrada": resp.get("prompt_eval_count"),
        "tokens_saida": resp.get("eval_count"),
        "tokens_por_s": round(resp.get("eval_count", 0) / (resp.get("eval_duration", 1) / 1e9), 1) if resp.get("eval_duration") else None,
        "json_valido": lido is not None,
        "itens": len((lido or {}).get("itens") or []) if isinstance(lido, dict) else None,
        "erro": erro,
        "lido": lido if lido is not None else texto[:2000],
    }
    resultados.append(reg)
    print(reg["pagina"], reg["segundos"], "s", "itens:", reg["itens"], "tok/s:", reg["tokens_por_s"], "erro:" + erro if erro else "", flush=True)

with open("/dados/saida/leitura.json", "w", encoding="utf-8") as f:
    json.dump({"modelo": MODELO, "paginas": resultados}, f, ensure_ascii=False, indent=1)
validos = [r for r in resultados if r["json_valido"]]
if resultados:
    sem_primeira = [r["segundos"] for r in resultados[1:]] or [resultados[0]["segundos"]]
    print("RESUMO paginas:", len(resultados), "json valido:", len(validos),
          "media s/pagina (sem a primeira):", round(sum(sem_primeira) / len(sem_primeira), 2))
PYEOF

echo "== capacidades do modelo"
docker exec ollama ollama show "$MODELO" 2>/dev/null | sed -n '1,25p'
echo "== leitura"
python3 /dados/ler.py "$MODELO"
NOME="leitura-$(echo "$MODELO" | tr ':/' '--').json"
gcloud storage cp /dados/saida/leitura.json "$DEPOSITO/saidas/$NOME" >/dev/null 2>&1 && echo "resultado em saidas/$NOME"
echo "== placa durante o uso"
nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader
