"""Roda uma rodada de leitura de laudos na máquina com GPU e registra tudo.

Segue o protocolo de testes do cofre: mede por página e por rodada, separa a
partida a frio do modelo já carregado, e guarda todas as entradas (arquivos com
impressão digital, modelo, servidor, pedido, parâmetros, máquina e código).

Só usa a biblioteca padrão do Python. Fala com o servidor local, que pode ser o
Ollama (padrão) ou o vLLM (--servidor vllm). O pedido e as páginas são os mesmos
nos dois. Mudam o programa que serve o modelo e o formato dos pesos.

Exemplo:
    python3 ler_laudos.py --rodada R-20261119-01 --lote L-20261119-01 \
        --modelo qwen3.5:9b --paralelo 1 --frio --preco-hora 0.71 \
        --fonte-preco "agregador, preço de lista us-central1, lido em 19/11/2026"
"""
import argparse
import base64
import concurrent.futures
import datetime
import glob
import hashlib
import json
import os
import re
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.request

VERSAO_PROTOCOLO = "2026-11-19"
PEDIDO_V1 = (
    "A imagem é uma página de um laudo de exames laboratoriais em português. "
    "Extraia todas as linhas de resultado que aparecem na página. "
    "Responda somente com JSON neste formato: "
    '{"laboratorio": texto ou null, "paciente": texto ou null, "data_coleta": "AAAA-MM-DD" ou null, '
    '"itens": [{"exame": nome como impresso, "valor": valor como impresso, '
    '"unidade": unidade como impressa ou null, "referencia": faixa de referência como impressa ou null}]}. '
    "Copie os textos exatamente como estão impressos. Não invente nada, não interprete e não comente os resultados. "
    "Se a página não tiver resultados, devolva a lista de itens vazia."
)
# Versão 2: mesmo conteúdo, mas cada linha de resultado vira uma lista curta em vez de
# um objeto com quatro nomes de campo. Serve para medir quanto tempo se ganha
# quando o modelo escreve menos.
PEDIDO_V2 = (
    "A imagem é uma página de um laudo de exames laboratoriais em português. "
    "Extraia todas as linhas de resultado que aparecem na página. "
    "Responda somente com JSON neste formato: "
    '{"laboratorio": texto ou null, "paciente": texto ou null, "data_coleta": "AAAA-MM-DD" ou null, '
    '"itens": [[nome do exame como impresso, valor como impresso, unidade como impressa ou null, '
    "faixa de referência como impressa ou null]]}. "
    "Cada item é uma lista com exatamente quatro posições, nessa ordem. "
    "Copie os textos exatamente como estão impressos. Não invente nada, não interprete e não comente os resultados. "
    "Se a página não tiver resultados, devolva a lista de itens vazia."
)
# Versão 3, de 21/11/2026: igual à versão 1 nas linhas de resultado. Muda só as datas.
# Nos testes daquele dia o modelo usou a data de liberação quando o laudo não imprimia
# a da coleta, trocou dia e mês e pegou a data de nascimento. Aqui ele devolve a coleta
# e a liberação em campos separados, para o código cruzar uma com a outra.
PEDIDO_V3 = (
    "A imagem é uma página de um laudo de exames laboratoriais em português. "
    "Extraia todas as linhas de resultado que aparecem na página. "
    "Responda somente com JSON neste formato: "
    '{"laboratorio": texto ou null, "paciente": texto ou null, "data_coleta": "AAAA-MM-DD" ou null, '
    '"data_liberacao": "AAAA-MM-DD" ou null, '
    '"itens": [{"exame": nome como impresso, "valor": valor como impresso, '
    '"unidade": unidade como impressa ou null, "referencia": faixa de referência como impressa ou null}]}. '
    "As datas do laudo estão impressas como dia/mês/ano: ao converter, o primeiro número é o dia e o segundo é o mês. "
    "data_coleta é só a data impressa como data da coleta. data_liberacao é a data de liberação ou de emissão do laudo. "
    "Se a página não imprimir a data da coleta, devolva null em data_coleta: não ponha no lugar a data de liberação, "
    "a de nascimento nem nenhuma outra. "
    "Copie os textos exatamente como estão impressos. Não invente nada, não interprete e não comente os resultados. "
    "Se a página não tiver resultados, devolva a lista de itens vazia."
)
PEDIDOS = {"v1": PEDIDO_V1, "v2": PEDIDO_V2, "v3": PEDIDO_V3}
PEDIDO = PEDIDO_V1
VERSAO_PEDIDO = "v1"
ENTRADA, PAGINAS, SAIDA = "/dados/entrada", "/dados/paginas", "/dados/saida"
SERVIDOR = "ollama"
VLLM = "http://127.0.0.1:8000"
PESOS_HF = "/dados/hf/hub"


def sha256_arquivo(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def roda(cmd, limite=60):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=limite).stdout.strip()
    except Exception as e:
        return f"erro: {e}"


def metadado(caminho):
    try:
        req = urllib.request.Request("http://metadata.google.internal/computeMetadata/v1/" + caminho,
                                     headers={"Metadata-Flavor": "Google"})
        return urllib.request.urlopen(req, timeout=3).read().decode().split("/")[-1]
    except Exception:
        return None


def ambiente(modelo):
    placa = roda("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader")
    env = roda("docker inspect ollama --format '{{range .Config.Env}}{{println .}}{{end}}'")
    conf = {l.split("=", 1)[0]: l.split("=", 1)[1] for l in env.splitlines() if l.startswith("OLLAMA_") and "=" in l}
    mostra = roda(f"docker exec ollama ollama show {modelo}")
    campos = {}
    for chave in ("architecture", "parameters", "context length", "quantization"):
        m = re.search(rf"^\s*{chave}\s+(\S+)", mostra, re.M)
        if m and chave not in campos:
            campos[chave] = m.group(1)
    lista = roda("docker exec ollama ollama list")
    ident = None
    for linha in lista.splitlines():
        p = linha.split()
        if p and p[0] == modelo:
            ident = p[1]
    return {
        "maquina": {"tipo": metadado("instance/machine-type"), "zona": metadado("instance/zone"),
                    "nome": metadado("instance/name"), "placa": placa,
                    "nucleos": os.cpu_count(), "sistema": roda("lsb_release -ds")},
        "servidor": {"programa": "ollama", "versao": roda("docker exec ollama ollama --version"),
                     "imagem_do_conteiner": roda("docker inspect ollama --format '{{.Image}}'"),
                     "configuracao": conf},
        "modelo": {"nome": modelo, "identificador": ident, "arquitetura": campos.get("architecture"),
                   "parametros": campos.get("parameters"), "quantizacao": campos.get("quantization"),
                   "contexto_maximo": campos.get("context length")},
    }


def tipo_dos_pesos(conf):
    """Tipo numérico dos pesos (por exemplo bfloat16). Em modelo de imagem e texto ele fica dentro de uma parte do config."""
    if not isinstance(conf, dict):
        return None
    for chave in ("torch_dtype", "dtype"):
        if isinstance(conf.get(chave), str):
            return conf[chave]
    for parte in conf.values():
        achado = tipo_dos_pesos(parte)
        if achado:
            return achado
    return None


def ambiente_vllm(modelo):
    """Mesmo registro do ambiente, lido do contêiner do vLLM e da pasta dos pesos."""
    def pega(caminho):
        try:
            return json.loads(urllib.request.urlopen(VLLM + caminho, timeout=10).read().decode("utf-8"))
        except Exception as e:
            return {"erro": str(e)[:200]}

    placa = roda("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader")
    pasta = f"{PESOS_HF}/models--{modelo.replace('/', '--')}"
    conf_pesos = {}
    try:
        with open(sorted(glob.glob(f"{pasta}/snapshots/*/config.json"))[0], encoding="utf-8") as f:
            conf_pesos = json.load(f)
    except Exception:
        pass
    env = roda("docker inspect vllm --format '{{range .Config.Env}}{{println .}}{{end}}'")
    conf = {l.split("=", 1)[0]: l.split("=", 1)[1] for l in env.splitlines()
            if l.startswith(("VLLM_", "HF_")) and "=" in l}
    modelos = pega("/v1/models")
    servido = (modelos.get("data") or [{}])[0]
    return {
        "maquina": {"tipo": metadado("instance/machine-type"), "zona": metadado("instance/zone"),
                    "nome": metadado("instance/name"), "placa": placa,
                    "nucleos": os.cpu_count(), "sistema": roda("lsb_release -ds")},
        "servidor": {"programa": "vllm", "versao": pega("/version").get("version"),
                     "imagem_do_conteiner": roda("docker inspect vllm --format '{{.Image}}'"),
                     "nome_da_imagem": roda("docker inspect vllm --format '{{.Config.Image}}'"),
                     "argumentos": roda("docker inspect vllm --format '{{json .Config.Cmd}}'"),
                     "configuracao": conf},
        "modelo": {"nome": modelo, "identificador": roda(f"ls {pasta}/snapshots"),
                   "arquitetura": (conf_pesos.get("architectures") or [None])[0], "parametros": None,
                   "quantizacao": "pesos originais, %s" % (tipo_dos_pesos(conf_pesos) or "tipo não informado no config.json"),
                   "contexto_maximo": servido.get("max_model_len"),
                   "tamanho_em_disco": roda(f"du -shL {pasta}/snapshots").split("\t")[0]},
    }


def dimensoes_png(caminho):
    with open(caminho, "rb") as f:
        cab = f.read(24)
    largura, altura = struct.unpack(">II", cab[16:24])
    return largura, altura


class AmostradorDaPlaca(threading.Thread):
    """Lê o uso da placa uma vez por segundo durante a rodada."""

    def __init__(self):
        super().__init__(daemon=True)
        self.parar = threading.Event()
        self.memoria, self.uso = [], []

    def run(self):
        while not self.parar.is_set():
            s = roda("nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits", 5)
            try:
                m, u = [float(x) for x in s.split(",")[:2]]
                self.memoria.append(m)
                self.uso.append(u)
            except Exception:
                pass
            self.parar.wait(1.0)


def chamar(modelo, imagem_b64, parametros, pensar):
    corpo = {"model": modelo, "stream": False, "format": "json", "options": parametros,
             "messages": [{"role": "user", "content": PEDIDO, "images": [imagem_b64]}]}
    if pensar is not None:
        corpo["think"] = pensar
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat", data=json.dumps(corpo).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.loads(r.read().decode("utf-8"))


def chamar_vllm(modelo, imagem_b64, parametros):
    """Chama o vLLM pela interface compatível com a OpenAI e devolve no formato do Ollama.

    Lê a resposta em fluxo para medir no cliente o tempo até o primeiro token. Esse
    tempo inclui a espera na fila do servidor, então não é igual ao tempo de entrada
    que o Ollama informa. O vLLM não informa tempo de carga por pedido.
    """
    corpo = {"model": modelo, "stream": True, "stream_options": {"include_usage": True},
             "temperature": parametros["temperature"], "max_tokens": parametros["num_predict"],
             "response_format": {"type": "json_object"},
             "chat_template_kwargs": {"enable_thinking": False},
             "messages": [{"role": "user", "content": [
                 {"type": "image_url", "image_url": {"url": "data:image/png;base64," + imagem_b64}},
                 {"type": "text", "text": PEDIDO}]}]}
    req = urllib.request.Request(VLLM + "/v1/chat/completions", data=json.dumps(corpo).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    inicio = time.time()
    primeiro, texto, raciocinio, uso = None, [], 0, {}
    with urllib.request.urlopen(req, timeout=1800) as r:
        for bruto in r:
            linha = bruto.decode("utf-8", "replace").strip()
            if not linha.startswith("data:"):
                continue
            dado = linha[5:].strip()
            if dado == "[DONE]":
                break
            parte = json.loads(dado)
            if parte.get("usage"):
                uso = parte["usage"]
            for escolha in parte.get("choices") or []:
                delta = escolha.get("delta") or {}
                pensado = delta.get("reasoning_content") or delta.get("reasoning") or ""
                raciocinio += len(pensado)
                if (delta.get("content") or pensado) and primeiro is None:
                    primeiro = time.time()
                if delta.get("content"):
                    texto.append(delta["content"])
    fim = time.time()
    primeiro = primeiro or fim
    return {"message": {"content": "".join(texto)},
            "prompt_eval_count": uso.get("prompt_tokens"), "eval_count": uso.get("completion_tokens"),
            "prompt_eval_duration": int((primeiro - inicio) * 1e9), "eval_duration": int((fim - primeiro) * 1e9),
            "load_duration": None, "total_duration": int((fim - inicio) * 1e9),
            "raciocinio_caracteres": raciocinio}


def ler_pagina(modelo, pagina, parametros, cenario):
    with open(pagina["caminho"], "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    inicio = time.time()
    erro, resp = None, {}
    try:
        resp = chamar_vllm(modelo, b64, parametros) if SERVIDOR == "vllm" else chamar(modelo, b64, parametros, False)
    except urllib.error.HTTPError as e:
        erro = "HTTP %s: %s" % (e.code, e.read().decode("utf-8", "replace")[:300])
    except Exception as e:
        erro = str(e)[:300]
    fim = time.time()
    texto = (resp.get("message") or {}).get("content", "")
    try:
        lido = json.loads(texto)
    except Exception:
        lido = None
    ns = lambda k: round(resp.get(k, 0) / 1e9, 3) if resp.get(k) is not None else None
    saida_s = ns("eval_duration")
    return {
        "pagina": pagina["nome"], "documento": pagina["documento"], "cenario": cenario,
        "largura": pagina["largura"], "altura": pagina["altura"], "bytes": pagina["bytes"],
        "inicio_s": round(inicio, 3), "fim_s": round(fim, 3),
        "tempo_total_s": round(fim - inicio, 3),
        "tempo_carga_s": ns("load_duration"), "tempo_entrada_s": ns("prompt_eval_duration"),
        "tempo_saida_s": saida_s, "tempo_servidor_s": ns("total_duration"),
        "tokens_entrada": resp.get("prompt_eval_count"), "tokens_saida": resp.get("eval_count"),
        "tokens_por_s": round((resp.get("eval_count") or 0) / saida_s, 1) if saida_s else None,
        "raciocinio_caracteres": resp.get("raciocinio_caracteres"),
        "resposta_aproveitavel": isinstance(lido, dict) and isinstance(lido.get("itens"), list),
        "itens": len(lido["itens"]) if isinstance(lido, dict) and isinstance(lido.get("itens"), list) else None,
        "erro": erro, "lido": lido if lido is not None else texto[:3000],
    }


def percentil(valores, p):
    if not valores:
        return None
    v = sorted(valores)
    i = min(len(v) - 1, max(0, int(round(p / 100 * (len(v) - 1)))))
    return round(v[i], 2)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--rodada", required=True)
    a.add_argument("--lote", required=True)
    a.add_argument("--modelo", required=True)
    a.add_argument("--paralelo", type=int, default=1)
    a.add_argument("--dpi", type=int, default=150)
    a.add_argument("--frio", action="store_true", help="descarrega o modelo antes e lê a primeira página sozinha")
    a.add_argument("--contexto", type=int, default=16384)
    a.add_argument("--limite-saida", type=int, default=6000)
    a.add_argument("--preco-hora", type=float, default=None)
    a.add_argument("--fonte-preco", default=None)
    a.add_argument("--observacao", default="")
    a.add_argument("--pedido", default="v1", choices=sorted(PEDIDOS))
    a.add_argument("--servidor", default="ollama", choices=["ollama", "vllm"])
    a.add_argument("--carga-servidor-s", type=float, default=None,
                   help="vLLM: segundos entre subir o contêiner e o servidor responder, medidos por quem o subiu")
    arg = a.parse_args()
    global PEDIDO, VERSAO_PEDIDO, SERVIDOR
    PEDIDO, VERSAO_PEDIDO, SERVIDOR = PEDIDOS[arg.pedido], arg.pedido, arg.servidor

    parametros = {"temperature": 0, "num_ctx": arg.contexto, "num_predict": arg.limite_saida}
    os.makedirs(SAIDA, exist_ok=True)
    roda(f"rm -rf {PAGINAS} && mkdir -p {PAGINAS}")

    arquivos = [{"nome": os.path.basename(p), "sha256": sha256_arquivo(p)} for p in sorted(glob.glob(f"{ENTRADA}/*.pdf"))]
    paginas = []
    conversao = {}
    for pdf in sorted(glob.glob(f"{ENTRADA}/*.pdf")):
        doc = os.path.basename(pdf)[:-4]
        t0 = time.time()
        roda(f'pdftoppm -r {arg.dpi} -png "{pdf}" "{PAGINAS}/{doc}"', 300)
        gasto = time.time() - t0
        feitas = sorted(glob.glob(f"{PAGINAS}/{doc}-*.png"))
        conversao[doc] = {"segundos": round(gasto, 3), "paginas": len(feitas)}
        for c in feitas:
            larg, alt = dimensoes_png(c)
            paginas.append({"caminho": c, "nome": os.path.basename(c), "documento": doc,
                            "largura": larg, "altura": alt, "bytes": os.path.getsize(c)})

    if arg.servidor == "vllm":
        # No vLLM o modelo carrega quando o servidor sobe. A partida a frio é medida por
        # quem sobe o contêiner e chega aqui em --carga-servidor-s.
        amb = ambiente_vllm(arg.modelo)
        carregados_antes = None
    else:
        amb = ambiente(arg.modelo)
        if arg.frio:
            roda(f"docker exec ollama ollama stop {arg.modelo}")
            time.sleep(3)
        carregados_antes = roda("docker exec ollama ollama ps")

    amostrador = AmostradorDaPlaca()
    amostrador.start()
    resultados = []
    restantes = list(paginas)
    if arg.frio and restantes:
        resultados.append(ler_pagina(arg.modelo, restantes.pop(0), parametros, "C1 partida a frio"))
    cenario_quente = "C2 quente, uma página por vez" if arg.paralelo == 1 else f"C3 quente, {arg.paralelo} páginas ao mesmo tempo"
    inicio_quente = time.time()
    if arg.paralelo == 1:
        for p in restantes:
            resultados.append(ler_pagina(arg.modelo, p, parametros, cenario_quente))
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=arg.paralelo) as fila:
            resultados.extend(fila.map(lambda p: ler_pagina(arg.modelo, p, parametros, cenario_quente), restantes))
    parede_quente = time.time() - inicio_quente
    amostrador.parar.set()
    amostrador.join(timeout=5)

    quentes = [r for r in resultados if not r["cenario"].startswith("C1")]
    tempos = [r["tempo_total_s"] for r in quentes]
    por_minuto = round(len(quentes) / parede_quente * 60, 2) if quentes and parede_quente > 0 else None
    frio = None
    if arg.frio and resultados:
        if arg.servidor == "vllm":
            carga = arg.carga_servidor_s
            frio = {"tempo_total_s": round((carga or 0) + resultados[0]["tempo_total_s"], 3),
                    "tempo_carga_s": carga, "tempo_primeira_pagina_s": resultados[0]["tempo_total_s"],
                    "como_foi_medido": "carga = do comando que sobe o contêiner até o servidor responder; total = carga mais a primeira página"}
        else:
            frio = {"tempo_total_s": resultados[0]["tempo_total_s"], "tempo_carga_s": resultados[0]["tempo_carga_s"]}
    resumo = {
        "paginas": len(resultados),
        "respostas_aproveitaveis": sum(1 for r in resultados if r["resposta_aproveitavel"]),
        "erros": sum(1 for r in resultados if r["erro"]),
        "partida_a_frio": frio,
        "raciocinio_caracteres": sum(r.get("raciocinio_caracteres") or 0 for r in resultados),
        "quente": {
            "cenario": cenario_quente, "paginas": len(quentes), "tempo_do_lote_s": round(parede_quente, 2),
            "paginas_por_minuto": por_minuto,
            "tempo_por_pagina_s": {"media": round(sum(tempos) / len(tempos), 2) if tempos else None,
                                   "mediana": percentil(tempos, 50), "p95": percentil(tempos, 95),
                                   "minimo": round(min(tempos), 2) if tempos else None,
                                   "maximo": round(max(tempos), 2) if tempos else None},
            "tokens_por_s_media": (round(sum(r["tokens_por_s"] for r in quentes if r["tokens_por_s"]) /
                                         max(1, sum(1 for r in quentes if r["tokens_por_s"])), 1) if quentes else None),
            "tokens_entrada_media": (round(sum(r["tokens_entrada"] or 0 for r in quentes) / len(quentes)) if quentes else None),
            "tokens_saida_media": (round(sum(r["tokens_saida"] or 0 for r in quentes) / len(quentes)) if quentes else None),
        },
        "placa": {"memoria_pico_mib": max(amostrador.memoria) if amostrador.memoria else None,
                  "uso_medio_pct": round(sum(amostrador.uso) / len(amostrador.uso), 1) if amostrador.uso else None,
                  "amostras": len(amostrador.memoria)},
        "conversao_pdf_em_imagem_s": round(sum(c["segundos"] for c in conversao.values()), 2),
    }
    if arg.preco_hora and por_minuto:
        resumo["custo"] = {"preco_hora_usd": arg.preco_hora, "fonte": arg.fonte_preco,
                           "usd_por_mil_paginas": round(arg.preco_hora / (por_minuto * 60) * 1000, 3)}

    registro = {
        "rodada": arg.rodada, "protocolo": VERSAO_PROTOCOLO,
        "data_hora_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "observacao": arg.observacao,
        "entradas": {
            "lote": arg.lote, "arquivos": arquivos,
            "pedido": {"versao": VERSAO_PEDIDO, "sha256": hashlib.sha256(PEDIDO.encode("utf-8")).hexdigest(), "texto": PEDIDO},
            "parametros": dict(parametros, raciocinio=False, formato="json", paralelo=arg.paralelo, partida_a_frio=arg.frio),
            "medida_dos_tempos": ("no cliente: entrada = até o primeiro token, com a espera na fila do servidor"
                                  if arg.servidor == "vllm" else "informada pelo servidor"),
            "imagem": {"dpi": arg.dpi, "formato": "png"},
            "codigo_sha256": sha256_arquivo(os.path.abspath(__file__)),
            **amb,
        },
        "modelos_carregados_antes": carregados_antes,
        "conversao": conversao, "resumo": resumo, "paginas": resultados,
    }
    destino = f"{SAIDA}/{arg.rodada}.json"
    with open(destino, "w", encoding="utf-8") as f:
        json.dump(registro, f, ensure_ascii=False, indent=1)
    print(json.dumps(resumo, ensure_ascii=False, indent=1))
    print("registro em", destino)


if __name__ == "__main__":
    main()
