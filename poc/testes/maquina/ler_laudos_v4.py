"""Leitor v4: lê páginas de laudo já convertidas em PNG num servidor vLLM e registra tudo.

Diferenças para o ler_laudos.py (que continua valendo para as rodadas antigas):
- A máquina com placa nunca recebe PDF. As páginas chegam prontas, em PNG, num pacote
  feito na máquina do time, com um manifesto.json (PNG, SHA-256, PDF de origem). O
  leitor confere o SHA-256 de cada PNG e aborta se houver qualquer PDF no pacote.
- Só vLLM, pela interface compatível com a OpenAI, em fluxo.
- Cada pedido leva o próprio cache_salt (valor aleatório), para o servidor não
  reaproveitar nada de um pedido no outro, e pode levar priority.
- Tempos medidos com time.monotonic().
- Registro da máquina fora do Google: nvidia-smi, /proc/cpuinfo, versão do vLLM e as
  variáveis do RunPod. Tudo tolerante a falha: o que não der para ler fica vazio.
- Rodadas repetidas, com aquecimento descartado, contadores de reaproveitamento de
  prefixo lidos do /metrics antes e depois de cada rodada.

O registro de cada rodada segue o formato do ler_laudos.py, para o medir.py continuar
funcionando: em entradas.arquivos vão os PDFs de origem com o SHA-256 do manifesto.

Só usa a biblioteca padrão do Python (a máquina alugada roda o Python da imagem do vLLM).

Exemplo:
    python3 ler_laudos_v4.py --rodada R-20261124-01 --conjunto d10 --pacote /dados/pacote \
        --modelo Qwen/Qwen3-VL-8B-Instruct --paralelo 10 --repeticoes 10 --aquecimento \
        --pausa-s 30 --saida /dados/saida --preco-hora 0.69 --fonte-preco "RunPod Community, lido em 23/11/2026"

Saída: um JSON por rodada (<rodada>-<k>.json) e um resumo (<rodada>-resumo.json).
Código de saída: 0 se todas as rodadas forem válidas, 1 se alguma for inválida,
2 se o pacote for recusado (PDF dentro, SHA-256 diferente, manifesto ruim).

Funções para importar (o programa de carga usa): carregar_conjunto, ler_png,
ler_metricas, parametros_padrao.
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import datetime
import glob
import hashlib
import json
import os
import re
import secrets
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

VERSAO_PROTOCOLO = "2026-11-19"
VERSAO_LEITOR = "v4"

# Os três pedidos são cópia exata dos do ler_laudos.py. Não mexer: mudar o texto muda
# o SHA-256 do pedido gravado no registro e quebra a comparação com as rodadas antigas.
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

CONJUNTOS = ("d10", "ponte", "denso", "pasta150")
ASSINATURA_PNG = b"\x89PNG\r\n\x1a\n"
# Espera entre o fim da última página e a leitura dos contadores "depois", para o
# servidor terminar de registrar o último passo. Não entra em nenhum tempo medido.
ESPERA_METRICAS_S = 2.0

# Nomes das métricas de reaproveitamento no vLLM 0.34.0, contadores em tokens
# (https://docs.vllm.ai/en/v0.34.0/design/metrics/ e /usage/metrics/). A documentação
# não diz se o /metrics expõe com o sufixo _total (a regra geral do Prometheus põe),
# então o leitor aceita os dois e grava o nome que achou.
METRICA_CONSULTAS = "vllm:prefix_cache_queries"
METRICA_ACERTOS = "vllm:prefix_cache_hits"
# Cache do processador de imagem (contado em imagens, não em tokens). Não entra na
# validade da rodada; fica gravado porque mostra se a mesma imagem foi preparada de novo.
METRICA_MM_CONSULTAS = "vllm:mm_cache_queries"
METRICA_MM_ACERTOS = "vllm:mm_cache_hits"
METRICA_EXT_CONSULTAS = "vllm:external_prefix_cache_queries"
METRICA_EXT_ACERTOS = "vllm:external_prefix_cache_hits"


class PacoteInvalido(Exception):
    """O pacote de imagens não pode ser usado (PDF dentro, SHA-256 diferente, manifesto ruim)."""


def sha256_arquivo(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def dimensoes_png(caminho):
    with open(caminho, "rb") as f:
        cab = f.read(24)
    if cab[:8] != ASSINATURA_PNG:
        raise PacoteInvalido(f"{caminho} não é PNG")
    largura, altura = struct.unpack(">II", cab[16:24])
    return largura, altura


def _pdfs_no_pacote(pacote):
    """Lista todo arquivo do pacote que é PDF, pelo nome ou pelo começo do conteúdo."""
    achados = []
    for raiz, _pastas, arquivos in os.walk(pacote):
        for nome in arquivos:
            caminho = os.path.join(raiz, nome)
            if nome.lower().endswith(".pdf"):
                achados.append(caminho)
                continue
            try:
                with open(caminho, "rb") as f:
                    if f.read(5) == b"%PDF-":
                        achados.append(caminho)
            except OSError:
                pass
    return achados


def carregar_conjunto(pacote: str, conjunto: str) -> list[dict]:
    """Lê o manifesto do pacote e devolve as páginas do conjunto, já conferidas.

    Cada página volta com os campos do manifesto mais caminho (absoluto), nome,
    documento, largura, altura, bytes e indice (posição no conjunto). Levanta
    PacoteInvalido se houver qualquer PDF no pacote, se um PNG faltar, sair da pasta
    do pacote, não for PNG ou tiver SHA-256, tamanho ou dimensões diferentes do manifesto.
    """
    pacote = os.path.abspath(pacote)
    if not os.path.isdir(pacote):
        raise PacoteInvalido(f"pacote não encontrado: {pacote}")
    pdfs = _pdfs_no_pacote(pacote)
    if pdfs:
        raise PacoteInvalido("o pacote tem PDF, e a máquina com placa nunca recebe PDF: " + ", ".join(pdfs[:10]))
    try:
        with open(os.path.join(pacote, "manifesto.json"), encoding="utf-8") as f:
            manifesto = json.load(f)
    except Exception as e:
        raise PacoteInvalido(f"manifesto ilegível: {e}")
    entradas = (manifesto.get("conjuntos") or {}).get(conjunto)
    if not isinstance(entradas, list) or not entradas:
        raise PacoteInvalido(f"conjunto {conjunto!r} ausente ou vazio no manifesto")

    raiz_real = os.path.realpath(pacote)
    conferidos = {}
    paginas = []
    for i, e in enumerate(entradas):
        relativo = e.get("png") or ""
        caminho = os.path.realpath(os.path.join(pacote, relativo))
        if os.path.commonpath([raiz_real, caminho]) != raiz_real:
            raise PacoteInvalido(f"{relativo!r} aponta para fora do pacote")
        if not os.path.isfile(caminho):
            raise PacoteInvalido(f"falta o PNG {relativo}")
        if caminho not in conferidos:
            conferidos[caminho] = sha256_arquivo(caminho)
        if conferidos[caminho] != e.get("sha256"):
            raise PacoteInvalido(f"SHA-256 de {relativo} não bate com o manifesto")
        largura, altura = dimensoes_png(caminho)
        tamanho = os.path.getsize(caminho)
        for campo, real in (("largura", largura), ("altura", altura), ("bytes", tamanho)):
            if e.get(campo) is not None and e.get(campo) != real:
                raise PacoteInvalido(f"{campo} de {relativo} é {real}, o manifesto diz {e.get(campo)}")
        paginas.append(dict(e, caminho=caminho, nome=os.path.basename(caminho), indice=i,
                            documento=e.get("documento") or re.sub(r"-\d+\.png$", "", os.path.basename(caminho)),
                            largura=largura, altura=altura, bytes=tamanho))
    return paginas


def parametros_padrao(limite_saida: int = 6000) -> dict:
    """Parâmetros de geração. pedido escolhe o texto (v1, v2 ou v3)."""
    return {"temperature": 0, "num_predict": limite_saida, "pedido": "v1"}


def _chamar_vllm(url, modelo, imagem_b64, texto_pedido, parametros, prioridade, salt):
    """Um pedido em fluxo. Devolve os tempos no relógio monotônico e o texto da resposta.

    O tempo até o primeiro token inclui a espera na fila do servidor. O vLLM não
    informa tempo de carga por pedido.
    """
    corpo = {"model": modelo, "stream": True, "stream_options": {"include_usage": True},
             "temperature": parametros["temperature"], "max_tokens": parametros["num_predict"],
             "response_format": {"type": "json_object"},
             "chat_template_kwargs": {"enable_thinking": False},
             "cache_salt": salt,
             "messages": [{"role": "user", "content": [
                 {"type": "image_url", "image_url": {"url": "data:image/png;base64," + imagem_b64}},
                 {"type": "text", "text": texto_pedido}]}]}
    if prioridade is not None:
        # No vLLM, número menor é atendido antes. Só vale com --scheduling-policy priority;
        # noutra política, prioridade diferente de zero é recusada pelo servidor.
        corpo["priority"] = prioridade
    req = urllib.request.Request(url.rstrip("/") + "/v1/chat/completions", data=json.dumps(corpo).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    inicio = time.monotonic()
    primeiro, texto, raciocinio, uso, motivo, erro_fluxo = None, [], 0, {}, None, None
    with urllib.request.urlopen(req, timeout=1800) as r:
        for bruto in r:
            linha = bruto.decode("utf-8", "replace").strip()
            if not linha.startswith("data:"):
                continue
            dado = linha[5:].strip()
            if dado == "[DONE]":
                break
            try:
                parte = json.loads(dado)
            except ValueError:
                erro_fluxo = "pedaço ilegível no fluxo: " + dado[:200]
                continue
            if parte.get("error"):
                erro_fluxo = "erro no fluxo: " + json.dumps(parte["error"], ensure_ascii=False)[:300]
            if parte.get("usage"):
                uso = parte["usage"]
            for escolha in parte.get("choices") or []:
                delta = escolha.get("delta") or {}
                pensado = delta.get("reasoning_content") or delta.get("reasoning") or ""
                raciocinio += len(pensado)
                if (delta.get("content") or pensado) and primeiro is None:
                    primeiro = time.monotonic()
                if delta.get("content"):
                    texto.append(delta["content"])
                if escolha.get("finish_reason"):
                    motivo = escolha["finish_reason"]
    fim = time.monotonic()
    primeiro = primeiro or fim
    return {"conteudo": "".join(texto), "tokens_entrada": uso.get("prompt_tokens"),
            "tokens_saida": uso.get("completion_tokens"),
            "entrada_s": primeiro - inicio, "saida_s": fim - primeiro, "servidor_s": fim - inicio,
            "raciocinio_caracteres": raciocinio, "motivo_fim": motivo, "erro_fluxo": erro_fluxo}


def ler_png(url: str, modelo: str, pagina: dict, parametros: dict, prioridade: int | None = None,
            salt: str | None = None) -> dict:
    """Lê uma página já em PNG. Mesmo resultado do ler_pagina do ler_laudos.py, com mais campos.

    pagina: uma entrada de carregar_conjunto (precisa de caminho; o resto é copiado
    para o resultado). parametros: de parametros_padrao. salt: None sorteia um valor
    novo para este pedido. prioridade: None não manda o campo.
    Devolve também inicio_mono e fim_mono (time.monotonic, para cruzar páginas da
    mesma rodada), salt, prioridade e motivo_fim (stop ou length).
    """
    if salt is None:
        salt = secrets.token_hex(16)
    texto_pedido = PEDIDOS[parametros.get("pedido", "v1")]
    with open(pagina["caminho"], "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    inicio_parede, inicio = time.time(), time.monotonic()
    erro, resp = None, {}
    try:
        resp = _chamar_vllm(url, modelo, b64, texto_pedido, parametros, prioridade, salt)
        erro = resp.get("erro_fluxo")
    except urllib.error.HTTPError as e:
        erro = "HTTP %s: %s" % (e.code, e.read().decode("utf-8", "replace")[:300])
    except Exception as e:
        erro = str(e)[:300] or e.__class__.__name__
    fim, fim_parede = time.monotonic(), time.time()
    texto = resp.get("conteudo", "")
    try:
        lido = json.loads(texto)
    except Exception:
        lido = None
    seg = lambda k: round(resp[k], 3) if resp.get(k) is not None else None
    saida_s = seg("saida_s")
    itens_ok = isinstance(lido, dict) and isinstance(lido.get("itens"), list)
    return {
        "pagina": pagina.get("nome") or os.path.basename(pagina["caminho"]), "documento": pagina.get("documento"),
        "cenario": pagina.get("cenario"), "lote": pagina.get("lote"), "png_sha256": pagina.get("sha256"),
        "pagina_do_pdf": pagina.get("pagina_do_pdf"), "indice": pagina.get("indice"),
        "largura": pagina.get("largura"), "altura": pagina.get("altura"), "bytes": pagina.get("bytes"),
        "inicio_s": round(inicio_parede, 3), "fim_s": round(fim_parede, 3),
        "inicio_mono": round(inicio, 4), "fim_mono": round(fim, 4),
        "tempo_total_s": round(fim - inicio, 3),
        "tempo_carga_s": None, "tempo_entrada_s": seg("entrada_s"),
        "tempo_saida_s": saida_s, "tempo_servidor_s": seg("servidor_s"),
        "tokens_entrada": resp.get("tokens_entrada"), "tokens_saida": resp.get("tokens_saida"),
        "tokens_por_s": round((resp.get("tokens_saida") or 0) / saida_s, 1) if saida_s else None,
        "raciocinio_caracteres": resp.get("raciocinio_caracteres"),
        "motivo_fim": resp.get("motivo_fim"),
        "salt": salt, "prioridade": prioridade,
        "resposta_aproveitavel": itens_ok,
        "itens": len(lido["itens"]) if itens_ok else None,
        "erro": erro, "lido": lido if lido is not None else texto[:3000],
    }


def _ler_prometheus(texto):
    """Soma os valores de cada métrica do texto do /metrics, juntando os rótulos."""
    somas = {}
    for linha in texto.splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        m = re.match(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{.*\})?\s+(\S+)", linha)
        if not m:
            continue
        try:
            valor = float(m.group(3))
        except ValueError:
            continue
        somas[m.group(1)] = somas.get(m.group(1), 0.0) + valor
    return somas


def _contador(somas, base, sufixo_procurado):
    """Valor de um contador pelo nome exato (com ou sem _total). Se não achar, procura
    um nome que termine em sufixo_procurado e devolve o primeiro, para não perder a
    medida se o nome mudar de versão. Devolve (valor, nome usado)."""
    for nome in (base + "_total", base):
        if nome in somas:
            return somas[nome], nome
    for nome in sorted(somas):
        if re.search(sufixo_procurado + r"(_total)?$", nome) and "external" not in nome:
            return somas[nome], nome
    return None, None


def ler_metricas(url: str) -> dict:
    """Lê o /metrics do servidor e devolve os contadores de reaproveitamento.

    consultas e acertos: prefixo, em tokens (vllm:prefix_cache_queries e
    vllm:prefix_cache_hits, somados entre rótulos). mm_*: cache do processador de
    imagem, em imagens. externo_*: cache entre instâncias (KV connector).
    encontradas: toda métrica com prefix_cache, mm_cache ou prompt_tokens_cached no
    nome, como veio, para conferir depois. erro: texto, se a leitura falhou.
    """
    saida = {"consultas": None, "acertos": None, "nome_consultas": None, "nome_acertos": None,
             "mm_consultas": None, "mm_acertos": None, "externo_consultas": None, "externo_acertos": None,
             "encontradas": {}, "lido_em_mono": round(time.monotonic(), 4), "erro": None}
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/metrics", timeout=15) as r:
            texto = r.read().decode("utf-8", "replace")
    except Exception as e:
        saida["erro"] = str(e)[:300] or e.__class__.__name__
        return saida
    # O cliente Prometheus do Python publica, para cada contador, uma série _created
    # com a hora de criação. Ela não é contagem e fica de fora.
    somas = {k: v for k, v in _ler_prometheus(texto).items() if not k.endswith("_created")}
    saida["consultas"], saida["nome_consultas"] = _contador(somas, METRICA_CONSULTAS, "prefix_cache_queries")
    saida["acertos"], saida["nome_acertos"] = _contador(somas, METRICA_ACERTOS, "prefix_cache_hits")
    saida["mm_consultas"], _ = _contador(somas, METRICA_MM_CONSULTAS, "mm_cache_queries")
    saida["mm_acertos"], _ = _contador(somas, METRICA_MM_ACERTOS, "mm_cache_hits")
    for chave, nome in (("externo_consultas", METRICA_EXT_CONSULTAS), ("externo_acertos", METRICA_EXT_ACERTOS)):
        saida[chave] = somas.get(nome + "_total", somas.get(nome))
    saida["encontradas"] = {k: v for k, v in sorted(somas.items())
                            if any(p in k for p in ("prefix_cache", "mm_cache", "prompt_tokens_cached"))}
    if saida["acertos"] is None:
        saida["erro"] = "contador de acertos de prefixo não encontrado no /metrics"
    return saida


def _diferenca(antes, depois, chave):
    if antes.get(chave) is None or depois.get(chave) is None:
        return None
    return round(depois[chave] - antes[chave], 3)


# ---------------------------------------------------------------------------------
# Registro do ambiente, fora do Google. Cada leitura que falha fica vazia (None).

def _roda(cmd, limite=30):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=limite)
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None
    except Exception:
        return None


def _processador():
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as f:
            for linha in f:
                if linha.lower().startswith("model name"):
                    return linha.split(":", 1)[1].strip()
    except Exception:
        pass
    return None


def _sistema():
    try:
        with open("/etc/os-release", encoding="utf-8") as f:
            for linha in f:
                if linha.startswith("PRETTY_NAME="):
                    return linha.split("=", 1)[1].strip().strip('"')
    except Exception:
        pass
    return None


def _pega_json(url, caminho):
    try:
        with urllib.request.urlopen(url.rstrip("/") + caminho, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        return {"erro": str(e)[:200]}


def tipo_dos_pesos(conf):
    """Tipo numérico dos pesos (por exemplo bfloat16), procurado também dentro das partes do config."""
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


def _config_dos_pesos(modelo):
    """config.json do modelo, se estiver no cache do Hugging Face desta máquina ou se o modelo for uma pasta."""
    hf = os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface")
    candidatos = [os.path.join(modelo, "config.json")]
    candidatos += sorted(glob.glob(os.path.join(hf, "hub", "models--" + modelo.replace("/", "--"), "snapshots", "*", "config.json")))
    for c in candidatos:
        try:
            with open(c, encoding="utf-8") as f:
                return json.load(f), os.path.dirname(c)
        except Exception:
            continue
    return {}, None


def ambiente(url, modelo):
    lista = _pega_json(url, "/v1/models").get("data") or [{}]
    servido = next((m for m in lista if m.get("id") == modelo), lista[0])
    conf_pesos, pasta_pesos = _config_dos_pesos(modelo)
    return {
        "maquina": {"placa": _roda("nvidia-smi --query-gpu=name,driver_version,power.limit,clocks.max.sm,memory.total --format=csv"),
                    "processador": _processador(), "nucleos": os.cpu_count(), "sistema": _sistema(),
                    "runpod_pod_id": os.environ.get("RUNPOD_POD_ID"),
                    "runpod_gpu_count": os.environ.get("RUNPOD_GPU_COUNT")},
        "servidor": {"programa": "vllm", "url": url,
                     "versao": _roda('python3 -c "import vllm; print(vllm.__version__)"', 120),
                     "versao_pela_api": (_pega_json(url, "/version") or {}).get("version"),
                     # Linha de comando dos servidores que estão rodando nesta máquina
                     # (política de fila, memória, porta). Vazio se não der para ler.
                     "processos": _roda("ps -eo pid,args | grep -i '[v]llm'")},
        "modelo": {"nome": modelo, "identificador": servido.get("root"),
                   "arquitetura": (conf_pesos.get("architectures") or [None])[0], "parametros": None,
                   "quantizacao": ("pesos originais, %s" % tipo_dos_pesos(conf_pesos)) if tipo_dos_pesos(conf_pesos) else None,
                   "contexto_maximo": servido.get("max_model_len"),
                   "pasta_dos_pesos": pasta_pesos},
    }


class AmostradorDaPlaca(threading.Thread):
    """Lê memória e uso de cada placa uma vez por segundo durante a rodada."""

    def __init__(self):
        super().__init__(daemon=True)
        self.parar = threading.Event()
        self.por_placa = {}

    def run(self):
        while not self.parar.is_set():
            s = _roda("nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader,nounits", 5) or ""
            for linha in s.splitlines():
                try:
                    i, m, u = [x.strip() for x in linha.split(",")[:3]]
                    d = self.por_placa.setdefault(i, {"memoria": [], "uso": []})
                    d["memoria"].append(float(m))
                    d["uso"].append(float(u))
                except Exception:
                    pass
            self.parar.wait(1.0)

    def resumo(self):
        return {i: {"memoria_pico_mib": max(d["memoria"]), "uso_medio_pct": round(sum(d["uso"]) / len(d["uso"]), 1),
                    "amostras": len(d["memoria"])} for i, d in sorted(self.por_placa.items()) if d["memoria"]}


# ---------------------------------------------------------------------------------
# Rodada

def percentil(valores, p):
    if not valores:
        return None
    v = sorted(valores)
    i = min(len(v) - 1, max(0, int(round(p / 100 * (len(v) - 1)))))
    return round(v[i], 2)


def executar_rodada(url, modelo, paginas, parametros, paralelo, prioridade, cenario):
    """Lê todas as páginas com até `paralelo` pedidos em voo. Devolve (resultados, parede_s)."""
    marcadas = [dict(p, cenario=cenario) for p in paginas]
    inicio = time.monotonic()
    if paralelo <= 1:
        resultados = [ler_png(url, modelo, p, parametros, prioridade) for p in marcadas]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=paralelo) as fila:
            resultados = list(fila.map(lambda p: ler_png(url, modelo, p, parametros, prioridade), marcadas))
    return resultados, time.monotonic() - inicio


def resumir(resultados, parede, cenario, placa, preco_hora=None, fonte_preco=None):
    tempos = [r["tempo_total_s"] for r in resultados]
    por_minuto = round(len(resultados) / parede * 60, 2) if resultados and parede > 0 else None
    resumo = {
        "paginas": len(resultados),
        "respostas_aproveitaveis": sum(1 for r in resultados if r["resposta_aproveitavel"]),
        "erros": sum(1 for r in resultados if r["erro"]),
        "cortadas_pelo_limite": sum(1 for r in resultados if r.get("motivo_fim") == "length"),
        "partida_a_frio": None,
        "raciocinio_caracteres": sum(r.get("raciocinio_caracteres") or 0 for r in resultados),
        # O laudo fica pronto quando acaba a página mais lenta. Com --paralelo menor que
        # o número de páginas, parte delas espera no cliente e laudo_s fica abaixo do
        # tempo real do laudo; laudo_parede_s (do primeiro envio ao último fim) mostra isso.
        "laudo_s": round(max(tempos), 2) if tempos else None,
        "laudo_parede_s": (round(max(r["fim_mono"] for r in resultados) - min(r["inicio_mono"] for r in resultados), 2)
                           if resultados else None),
        "quente": {
            "cenario": cenario, "paginas": len(resultados), "tempo_do_lote_s": round(parede, 2),
            "paginas_por_minuto": por_minuto,
            "tempo_por_pagina_s": {"media": round(sum(tempos) / len(tempos), 2) if tempos else None,
                                   "mediana": percentil(tempos, 50), "p95": percentil(tempos, 95),
                                   "minimo": round(min(tempos), 2) if tempos else None,
                                   "maximo": round(max(tempos), 2) if tempos else None},
            "tokens_por_s_media": (round(sum(r["tokens_por_s"] for r in resultados if r["tokens_por_s"]) /
                                         max(1, sum(1 for r in resultados if r["tokens_por_s"])), 1) if resultados else None),
            "tokens_entrada_media": (round(sum(r["tokens_entrada"] or 0 for r in resultados) / len(resultados)) if resultados else None),
            "tokens_saida_media": (round(sum(r["tokens_saida"] or 0 for r in resultados) / len(resultados)) if resultados else None),
        },
        "placa": placa,
        "conversao_pdf_em_imagem_s": None,
    }
    if preco_hora and por_minuto:
        resumo["custo"] = {"preco_hora_usd": preco_hora, "fonte": fonte_preco,
                           "usd_por_mil_paginas": round(preco_hora / (por_minuto * 60) * 1000, 3)}
    return resumo


def validar(resumo, antes, depois):
    """Rodada válida: reaproveitamento de prefixo zero, todas as respostas aproveitáveis, nenhum erro."""
    motivos = []
    acertos = _diferenca(antes, depois, "acertos")
    if acertos is None:
        motivos.append("contadores de reaproveitamento ilegíveis: " + str(antes.get("erro") or depois.get("erro")))
    elif acertos != 0:
        motivos.append(f"reaproveitamento de prefixo: {acertos:g} tokens")
    if resumo["respostas_aproveitaveis"] != resumo["paginas"]:
        motivos.append(f"{resumo['paginas'] - resumo['respostas_aproveitaveis']} respostas não aproveitáveis")
    if resumo["erros"]:
        motivos.append(f"{resumo['erros']} erros")
    return {"valida": not motivos, "motivos": motivos,
            "reaproveitamento": {"acertos_tokens": acertos, "consultas_tokens": _diferenca(antes, depois, "consultas")},
            # Informação, não critério: o cache do processador de imagem acerta quando a
            # mesma imagem volta (repetições, pasta150). Não reaproveita nada na placa.
            "reaproveitamento_multimodal": {"acertos_imagens": _diferenca(antes, depois, "mm_acertos"),
                                            "consultas_imagens": _diferenca(antes, depois, "mm_consultas")}}


def _gravar(caminho, dado):
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dado, f, ensure_ascii=False, indent=1)


def main():
    a = argparse.ArgumentParser(description="Leitor v4: PNG prontos, vLLM, rodadas repetidas.")
    a.add_argument("--rodada", required=True)
    a.add_argument("--conjunto", required=True, choices=CONJUNTOS)
    a.add_argument("--pacote", required=True, help="pasta com manifesto.json e os PNG")
    a.add_argument("--modelo", required=True)
    a.add_argument("--url", default="http://127.0.0.1:8000")
    a.add_argument("--paralelo", type=int, default=1)
    a.add_argument("--repeticoes", type=int, default=1)
    a.add_argument("--aquecimento", action="store_true", help="lê o conjunto uma vez antes e descarta")
    a.add_argument("--pausa-s", type=float, default=30, help="pausa entre o aquecimento e as rodadas, e entre rodadas")
    a.add_argument("--prioridade", type=int, default=None, help="priority do vLLM; menor é atendido antes")
    a.add_argument("--saida", default="/dados/saida")
    a.add_argument("--pedido", default="v1", choices=sorted(PEDIDOS))
    a.add_argument("--limite-saida", type=int, default=6000)
    a.add_argument("--observacao", default="")
    a.add_argument("--preco-hora", type=float, default=None)
    a.add_argument("--fonte-preco", default=None)
    arg = a.parse_args()

    try:
        paginas = carregar_conjunto(arg.pacote, arg.conjunto)
    except PacoteInvalido as e:
        print("PACOTE RECUSADO:", e, file=sys.stderr)
        sys.exit(2)
    pacote = os.path.abspath(arg.pacote)
    with open(os.path.join(pacote, "manifesto.json"), encoding="utf-8") as f:
        manifesto = json.load(f)

    parametros = parametros_padrao(arg.limite_saida)
    parametros["pedido"] = arg.pedido
    texto_pedido = PEDIDOS[arg.pedido]
    os.makedirs(arg.saida, exist_ok=True)

    # PDFs de origem, um por documento, com o SHA-256 do manifesto. O medir.py usa
    # nome sem ".pdf" como identificador do documento no lote.
    arquivos, vistos = [], set()
    for p in paginas:
        if p["documento"] not in vistos:
            vistos.add(p["documento"])
            arquivos.append({"nome": p["documento"] + ".pdf", "sha256": p.get("pdf_sha256"),
                             "pdf_origem": p.get("pdf_origem"), "lote": p.get("lote")})
    lotes = sorted({p.get("lote") for p in paginas if p.get("lote")})
    imagens = [{"png": p.get("png"), "sha256": p.get("sha256"), "documento": p["documento"],
                "pagina_do_pdf": p.get("pagina_do_pdf"), "largura": p["largura"], "altura": p["altura"],
                "bytes": p["bytes"]} for p in paginas]

    amb = ambiente(arg.url, arg.modelo)
    cenario = ("C2 quente, uma página por vez" if arg.paralelo <= 1
               else f"C3 quente, {arg.paralelo} páginas ao mesmo tempo")
    entradas = {
        "lote": lotes[0] if len(lotes) == 1 else lotes, "conjunto": arg.conjunto,
        "arquivos": arquivos, "imagens": imagens,
        "pacote": {"caminho": pacote, "manifesto_sha256": sha256_arquivo(os.path.join(pacote, "manifesto.json")),
                   "gerado_em": manifesto.get("gerado_em")},
        "pedido": {"versao": arg.pedido, "sha256": hashlib.sha256(texto_pedido.encode("utf-8")).hexdigest(),
                   "texto": texto_pedido},
        "parametros": dict(parametros, raciocinio=False, formato="json", paralelo=arg.paralelo,
                           prioridade=arg.prioridade, cache_salt="valor aleatório novo em cada pedido",
                           aquecimento=arg.aquecimento, pausa_s=arg.pausa_s, partida_a_frio=False),
        "medida_dos_tempos": ("no cliente, com time.monotonic(): entrada = até o primeiro token, "
                              "com a espera na fila do servidor"),
        "imagem": {"dpi": manifesto.get("dpi"), "formato": "png",
                   "programa_de_imagem": manifesto.get("programa_de_imagem"),
                   "convertida_em": "máquina do time, antes de subir (a máquina com placa não recebe PDF)"},
        "codigo_sha256": sha256_arquivo(os.path.abspath(__file__)),
        "leitor": VERSAO_LEITOR,
        **amb,
    }

    aquecimento = None
    if arg.aquecimento:
        resultados, parede = executar_rodada(arg.url, arg.modelo, paginas, parametros, arg.paralelo,
                                             arg.prioridade, "aquecimento, descartado")
        aquecimento = {"paginas": len(resultados), "tempo_do_lote_s": round(parede, 2),
                       "laudo_s": round(max(r["tempo_total_s"] for r in resultados), 2),
                       "erros": sum(1 for r in resultados if r["erro"]),
                       "primeiro_erro": next((r["erro"] for r in resultados if r["erro"]), None)}
        print(f"aquecimento: {len(resultados)} páginas em {parede:.1f} s, erros {aquecimento['erros']}", flush=True)
        if arg.repeticoes > 0:
            time.sleep(arg.pausa_s)

    rodadas = []
    for k in range(1, arg.repeticoes + 1):
        antes = ler_metricas(arg.url)
        amostrador = AmostradorDaPlaca()
        amostrador.start()
        data_hora = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        resultados, parede = executar_rodada(arg.url, arg.modelo, paginas, parametros, arg.paralelo,
                                             arg.prioridade, cenario)
        amostrador.parar.set()
        amostrador.join(timeout=5)
        time.sleep(ESPERA_METRICAS_S)
        depois = ler_metricas(arg.url)
        resumo = resumir(resultados, parede, cenario, {"por_indice": amostrador.resumo()},
                         arg.preco_hora, arg.fonte_preco)
        validade = validar(resumo, antes, depois)
        nome = f"{arg.rodada}-{k}"
        registro = {
            "rodada": nome, "rodada_base": arg.rodada, "repeticao": k, "repeticoes": arg.repeticoes,
            "protocolo": VERSAO_PROTOCOLO, "data_hora_utc": data_hora, "observacao": arg.observacao,
            "entradas": entradas,
            "modelos_carregados_antes": None,
            "metricas_antes": antes, "metricas_depois": depois, "validade": validade,
            "resumo": resumo, "paginas": resultados,
        }
        _gravar(os.path.join(arg.saida, nome + ".json"), registro)
        q = resumo["quente"]
        rodadas.append({"arquivo": nome + ".json", "rodada": nome, "valida": validade["valida"],
                        "motivos": validade["motivos"], "laudo_s": resumo["laudo_s"],
                        "laudo_parede_s": resumo["laudo_parede_s"], "paginas_por_minuto": q["paginas_por_minuto"],
                        "tempo_por_pagina_s": q["tempo_por_pagina_s"],
                        "reaproveitamento": validade["reaproveitamento"],
                        "reaproveitamento_multimodal": validade["reaproveitamento_multimodal"]})
        print(f"{nome}: {'válida' if validade['valida'] else 'INVÁLIDA (' + '; '.join(validade['motivos']) + ')'}, "
              f"laudo {resumo['laudo_s']} s, {q['paginas_por_minuto']} páginas/min, "
              f"mediana {q['tempo_por_pagina_s']['mediana']} s, p95 {q['tempo_por_pagina_s']['p95']} s", flush=True)
        if k < arg.repeticoes:
            time.sleep(arg.pausa_s)

    validas = [r for r in rodadas if r["valida"]]
    resumo_geral = {
        "rodada": arg.rodada, "protocolo": VERSAO_PROTOCOLO, "leitor": VERSAO_LEITOR,
        "conjunto": arg.conjunto, "lote": entradas["lote"], "paginas_por_rodada": len(paginas),
        "modelo": arg.modelo, "url": arg.url, "paralelo": arg.paralelo, "prioridade": arg.prioridade,
        "pedido": arg.pedido, "repeticoes": arg.repeticoes, "pausa_s": arg.pausa_s,
        "observacao": arg.observacao, "aquecimento": aquecimento,
        "rodadas": rodadas,
        "laudo_s_por_rodada": [r["laudo_s"] for r in rodadas],
        "rodadas_validas": len(validas), "rodadas_invalidas": len(rodadas) - len(validas),
        "laudo_s_maximo_validas": max((r["laudo_s"] for r in validas), default=None),
        "paginas_por_minuto_validas": [r["paginas_por_minuto"] for r in validas],
        "maquina": amb["maquina"], "servidor": amb["servidor"],
    }
    destino = os.path.join(arg.saida, f"{arg.rodada}-resumo.json")
    _gravar(destino, resumo_geral)
    print(f"válidas {len(validas)} de {len(rodadas)}; laudo mais lento entre as válidas: "
          f"{resumo_geral['laudo_s_maximo_validas']} s")
    print("resumo em", destino)
    sys.exit(0 if len(validas) == len(rodadas) else 1)


if __name__ == "__main__":
    main()
