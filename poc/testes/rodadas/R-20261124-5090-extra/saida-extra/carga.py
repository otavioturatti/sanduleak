"""Programa de carga do teste com duas RTX 5090: capacidade e as duas formas de fila.

Segue os passos 4, 5 e 6 de sessao/testes-placas/plano-5090-enxuto.md:
  capacidade       quantos laudos D10 por minuto a placa aguenta sem nenhum passar de 60 s
                   (degraus crescentes, para no primeiro que falha);
  fila-separada    a outra placa lê a pasta de 150 páginas enquanto esta recebe laudos;
  fila-prioridade  a mesma placa lê a pasta (prioridade baixa) e recebe os laudos
                   (prioridade alta).

Um laudo D10 são as 10 páginas do conjunto d10 mandadas ao mesmo tempo, cada uma num
pedido próprio e com cache_salt próprio. O laudo fica pronto quando acaba a página mais
lenta: o tempo do laudo vai da chegada até o fim da última página, no relógio monotônico.

Chegadas por sorteio (processo de Poisson): os intervalos saem de
random.Random(semente).expovariate(ritmo / 60). Cada degrau e cada medição começa um
gerador novo com a mesma semente; assim o mesmo ritmo dá sempre as mesmas chegadas, em
qualquer modo, e ritmos diferentes dão o mesmo desenho em outra escala de tempo.

Critério de um degrau ou de uma medição: passa se nenhum laudo que chegou depois do
primeiro minuto passou de 60 s nem teve página com erro. Os laudos do primeiro minuto
são relatados à parte. Sem nenhum laudo depois do primeiro minuto, o degrau não decide.
Validade, relatada à parte: reaproveitamento zero pelos contadores do servidor
(ler_metricas antes e depois) e todas as respostas aproveitáveis.

Só usa a biblioteca padrão. O leitor (ler_laudos_v4) é procurado na pasta deste arquivo
e em poc/testes/maquina/; a variável de ambiente LER_LAUDOS_V4_DIR, se existir, vem antes
das duas (serve para testar com um leitor provisório).

Exemplos:
    python3 carga.py --modo capacidade --pacote /dados/pacote --modelo M \\
        --url-laudos http://127.0.0.1:8000 --ritmos 1,2,3,4,6,8,12 --degrau-min 3 \\
        --semente 20261123 --saida /dados/saida --rodada R-20261124-01
    python3 carga.py --modo fila-separada ... --url-laudos http://127.0.0.1:8000 \\
        --url-pasta http://127.0.0.1:8001 --ritmo 4 --duracao-min 10 --paralelo-pasta 32
    python3 carga.py --modo fila-prioridade ... --url-laudos http://127.0.0.1:8000 \\
        --ritmo 4 --duracao-min 10 --prioridade-laudo 0 --prioridade-pasta 10

A última linha impressa é CAPACIDADE=<maior ritmo que passou> no modo capacidade e
RESULTADO=passa, RESULTADO=falha ou RESULTADO=sem-laudos-contados nos modos de fila.
A penúltima é VALIDA=sim, VALIDA=nao ou VALIDA=nao-conferida (reaproveitamento zero e
todas as respostas aproveitáveis, em todas as medições, inclusive as páginas da pasta).
"""
import argparse
import concurrent.futures
import datetime
import functools
import hashlib
import json
import os
import platform
import random
import sys
import threading
import time
import uuid

L = None  # o módulo ler_laudos_v4, carregado em main()
TRAVA_SAIDA = threading.Lock()


def avisar(*partes):
    with TRAVA_SAIDA:
        print(*partes, flush=True)


def importar_leitor():
    aqui = os.path.dirname(os.path.abspath(__file__))
    pastas = [os.environ.get("LER_LAUDOS_V4_DIR"), aqui,
              os.path.normpath(os.path.join(aqui, "..", "maquina"))]
    for pasta in reversed([p for p in pastas if p]):
        while pasta in sys.path:
            sys.path.remove(pasta)
        sys.path.insert(0, pasta)
    import ler_laudos_v4
    return ler_laudos_v4


def sha256_arquivo(caminho):
    h = hashlib.sha256()
    try:
        with open(caminho, "rb") as f:
            for bloco in iter(lambda: f.read(1 << 20), b""):
                h.update(bloco)
        return h.hexdigest()
    except OSError:
        return None


def num(x):
    """Ritmo e minutos sem casas inúteis: 3.0 vira 3, 0.5 continua 0.5."""
    if x is None:
        return "-"
    x = float(x)
    return str(int(x)) if x.is_integer() else ("%.2f" % x).rstrip("0").rstrip(".")


def seg(x):
    return "-" if x is None else "%.1f" % x


def percentil(valores, p):
    """Mesmo cálculo do ler_laudos.py: posição mais próxima na lista ordenada."""
    if not valores:
        return None
    v = sorted(valores)
    i = min(len(v) - 1, max(0, int(round(p / 100 * (len(v) - 1)))))
    return round(v[i], 2)


def estatisticas(valores):
    return {"minimo": round(min(valores), 2) if valores else None, "mediana": percentil(valores, 50),
            "p95": percentil(valores, 95), "maximo": round(max(valores), 2) if valores else None}


# ---------------------------------------------------------------- leitura de uma página

def ler_uma(url, modelo, pagina, parametros, prioridade):
    """Lê uma página com salt novo. Nunca levanta exceção: o erro vai para o registro."""
    salt = uuid.uuid4().hex
    enviado = time.monotonic()
    try:
        r = dict(L.ler_png(url, modelo, pagina, parametros, prioridade=prioridade, salt=salt))
    except Exception as e:
        fim = time.monotonic()
        r = {"pagina": pagina.get("nome"), "documento": pagina.get("documento"),
             "tempo_total_s": round(fim - enviado, 3), "inicio_mono": enviado, "fim_mono": fim,
             "resposta_aproveitavel": False, "erro": ("exceção no leitor: %s" % e)[:300],
             "tokens_saida": None, "lido": None}
    if r.get("inicio_mono") is None:
        r["inicio_mono"] = enviado
    if r.get("fim_mono") is None:
        r["fim_mono"] = time.monotonic()
    r["salt_enviado"] = salt
    r["prioridade_enviada"] = prioridade
    r["enviado_mono"] = enviado
    r["url"] = url
    return r


def pagina_json(r, t0):
    """Acrescenta os tempos contados do início da medição. inicio_s e fim_s do leitor
    (hora de parede) ficam como vieram."""
    d = dict(r)
    for chave, nova in (("inicio_mono", "inicio_na_medicao_s"), ("fim_mono", "fim_na_medicao_s"),
                        ("enviado_mono", "enviado_na_medicao_s")):
        if isinstance(r.get(chave), (int, float)):
            d[nova] = round(r[chave] - t0, 3)
    return d


# ---------------------------------------------------------------- laudos

class Laudo:
    def __init__(self, numero, rotulo, chegada_planejada_s, chegada_mono, t0, n_paginas, contado):
        self.numero, self.rotulo = numero, rotulo
        self.chegada_planejada_s, self.chegada_mono, self.t0 = chegada_planejada_s, chegada_mono, t0
        self.contado = contado
        self.paginas = [None] * n_paginas
        self.pendentes = n_paginas
        self.trava = threading.Lock()
        self.pronto = threading.Event()
        self.fim_mono = None

    def registrar(self, indice, futuro):
        try:
            r = futuro.result()
        except BaseException as e:  # não deve acontecer (ler_uma segura tudo), mas o laudo não pode travar
            agora = time.monotonic()
            r = {"tempo_total_s": None, "inicio_mono": agora, "fim_mono": agora,
                 "resposta_aproveitavel": False, "erro": ("falha na tarefa: %s" % e)[:300], "lido": None}
        r["indice_no_laudo"] = indice
        with self.trava:
            self.paginas[indice] = r
            self.pendentes -= 1
            ultimo = self.pendentes == 0
        if ultimo:
            self.fim_mono = max(p["fim_mono"] for p in self.paginas)
            lenta = max(self.paginas, key=lambda p: p["fim_mono"])
            avisar("  [%s] laudo %d, chegou em %s s: %s s (mais lenta: %s)%s%s" % (
                self.rotulo, self.numero, seg(self.chegada_mono - self.t0), seg(self.tempo_s),
                lenta.get("pagina") or lenta.get("nome") or "?",
                ", %d página(s) com erro" % self.erros() if self.erros() else "",
                "" if self.contado else ", primeiro minuto"))
            self.pronto.set()

    @property
    def tempo_s(self):
        return None if self.fim_mono is None else self.fim_mono - self.chegada_mono

    def erros(self):
        return sum(1 for p in self.paginas if p is not None and p.get("erro"))

    def nao_aproveitaveis(self):
        return sum(1 for p in self.paginas if p is not None and not p.get("resposta_aproveitavel"))

    def espera_no_cliente_s(self):
        """Do momento da chegada até o leitor começar o pedido: deve ser quase zero."""
        esperas = [p["inicio_mono"] - self.chegada_mono for p in self.paginas if p is not None]
        return max(esperas) if esperas else None

    def falhou(self, agora, limite_s):
        if self.pronto.is_set():
            return self.tempo_s > limite_s or self.erros() > 0
        return agora - self.chegada_mono > limite_s

    def json(self):
        return {"numero": self.numero, "contado": self.contado,
                "chegada_planejada_s": round(self.chegada_planejada_s, 3),
                "chegada_s": round(self.chegada_mono - self.t0, 3),
                "fim_s": None if self.fim_mono is None else round(self.fim_mono - self.t0, 3),
                "tempo_laudo_s": None if self.tempo_s is None else round(self.tempo_s, 3),
                "tempo_paginas_s": [p.get("tempo_total_s") if p else None for p in self.paginas],
                "erros": self.erros(), "nao_aproveitaveis": self.nao_aproveitaveis(),
                "espera_no_cliente_max_s": (None if self.espera_no_cliente_s() is None
                                            else round(self.espera_no_cliente_s(), 3)),
                "paginas": [pagina_json(p, self.t0) for p in self.paginas if p is not None]}


def sortear_chegadas(semente, ritmo, duracao_s):
    """Processo de Poisson: intervalos exponenciais com média de 60/ritmo segundos."""
    rng = random.Random(semente)
    chegadas, t = [], 0.0
    while True:
        t += rng.expovariate(ritmo / 60.0)
        if t >= duracao_s:
            return chegadas
        chegadas.append(t)


def rodar_laudos(exe, d10, url, arg, parametros, ritmo, duracao_s, prioridade, rotulo, parar_cedo, t0=None):
    """Manda os laudos no horário sorteado e espera todos terminarem.

    parar_cedo: no modo capacidade, para de mandar laudos quando um laudo contado já
    falhou (passou do limite, ou teve erro). O degrau falha do mesmo jeito; só não gasta
    placa à toa. Os laudos já mandados são esperados até o fim.
    """
    chegadas = sortear_chegadas(arg.semente, ritmo, duracao_s)
    t0 = time.monotonic() if t0 is None else t0
    laudos, parado_cedo = [], False
    for numero, chegada in enumerate(chegadas, 1):
        alvo = t0 + chegada
        while True:
            agora = time.monotonic()
            if parar_cedo and any(l.contado and l.falhou(agora, arg.limite_s) for l in laudos):
                parado_cedo = True
                break
            if agora >= alvo:
                break
            time.sleep(min(0.5, alvo - agora))
        if parado_cedo:
            avisar("  [%s] um laudo contado já falhou: parei de mandar laudos (%d de %d mandados)"
                   % (rotulo, len(laudos), len(chegadas)))
            break
        laudo = Laudo(numero, rotulo, chegada, time.monotonic(), t0, len(d10), chegada >= arg.janela_inicial_s)
        laudos.append(laudo)
        for i, pagina in enumerate(d10):
            futuro = exe.submit(ler_uma, url, arg.modelo, pagina, parametros, prioridade)
            futuro.add_done_callback(functools.partial(laudo.registrar, i))
    fim_chegadas = time.monotonic()
    for laudo in laudos:
        laudo.pronto.wait()
    return {"t0": t0, "chegadas": chegadas, "laudos": laudos, "parado_cedo": parado_cedo,
            "fim_chegadas_mono": fim_chegadas, "fim_mono": time.monotonic()}


def bloco_laudos(laudos, limite_s):
    tempos = [l.tempo_s for l in laudos if l.tempo_s is not None]
    esperas = [l.espera_no_cliente_s() for l in laudos if l.espera_no_cliente_s() is not None]
    return {"laudos": len(laudos), "tempo_laudo_s": estatisticas(tempos),
            "acima_do_limite": sum(1 for t in tempos if t > limite_s),
            "com_erro": sum(1 for l in laudos if l.erros()),
            "paginas_com_erro": sum(l.erros() for l in laudos),
            "paginas_nao_aproveitaveis": sum(l.nao_aproveitaveis() for l in laudos),
            "espera_no_cliente_max_s": round(max(esperas), 3) if esperas else None}


def resumir_laudos(execucao, arg):
    laudos = execucao["laudos"]
    contados = [l for l in laudos if l.contado]
    iniciais = [l for l in laudos if not l.contado]
    c = bloco_laudos(contados, arg.limite_s)
    if not contados:
        passa, motivo = None, "nenhum laudo chegou depois de %s s: o degrau não decide" % num(arg.janela_inicial_s)
    elif c["acima_do_limite"] or c["com_erro"]:
        passa, motivo = False, "%d laudo(s) acima de %s s e %d com erro, entre os que chegaram depois de %s s" % (
            c["acima_do_limite"], num(arg.limite_s), c["com_erro"], num(arg.janela_inicial_s))
    else:
        passa, motivo = True, "nenhum dos %d laudos que chegaram depois de %s s passou de %s s" % (
            len(contados), num(arg.janela_inicial_s), num(arg.limite_s))
    return {"passa": passa, "motivo": motivo, "laudos_mandados": len(laudos),
            "chegadas_sorteadas": len(execucao["chegadas"]), "parado_cedo": execucao["parado_cedo"],
            "contados": c, "primeiro_minuto": bloco_laudos(iniciais, arg.limite_s)}


def imprimir_resumo(res, arg):
    for nome, chave in (("depois de %s s (contam)" % num(arg.janela_inicial_s), "contados"),
                        ("antes de %s s (à parte)" % num(arg.janela_inicial_s), "primeiro_minuto")):
        b = res[chave]
        t = b["tempo_laudo_s"]
        avisar("  laudos que chegaram %s: %d; tempo do laudo mín %s, mediana %s, p95 %s, máx %s s; "
               "acima de %s s: %d; com erro: %d; páginas não aproveitáveis: %d"
               % (nome, b["laudos"], seg(t["minimo"]), seg(t["mediana"]), seg(t["p95"]), seg(t["maximo"]),
                  num(arg.limite_s), b["acima_do_limite"], b["com_erro"], b["paginas_nao_aproveitaveis"]))
    esperas = [res[k]["espera_no_cliente_max_s"] for k in ("contados", "primeiro_minuto")
               if res[k]["espera_no_cliente_max_s"] is not None]
    if esperas and max(esperas) > 1.0:
        avisar("  ATENÇÃO: uma página esperou %.1f s no cliente antes de ir ao servidor; aumente --max-threads"
               % max(esperas))
    rotulo = {True: "PASSA", False: "FALHA", None: "NÃO DECIDE"}[res["passa"]]
    avisar("  %s: %s" % (rotulo, res["motivo"]))


# ---------------------------------------------------------------- contadores do servidor

def metricas(url, depois_de_pedidos=False):
    """Contadores do servidor pelo ler_metricas. Na leitura "depois", espera o mesmo tempo
    que o leitor espera (ESPERA_METRICAS_S) para o servidor registrar o último passo."""
    if depois_de_pedidos:
        time.sleep(getattr(L, "ESPERA_METRICAS_S", 2.0))
    try:
        m = L.ler_metricas(url)
        return m if isinstance(m, dict) else {"erro": "ler_metricas devolveu %r" % (m,)}
    except Exception as e:
        return {"erro": str(e)[:200]}


def bloco_metricas(url, antes, depois):
    """Reaproveitamento = diferença de "acertos" (prefixo, em tokens), o mesmo critério do
    validar do ler_laudos_v4. O cache de imagem (mm_acertos) fica só como informação."""
    numeros = lambda m: {k: v for k, v in (m or {}).items()
                         if isinstance(v, (int, float)) and not isinstance(v, bool) and k != "lido_em_mono"}
    a, d = numeros(antes), numeros(depois)
    dif = {k: round(d[k] - a[k], 3) for k in d if k in a}
    return {"url": url, "antes": antes, "depois": depois, "diferenca": dif,
            "reaproveitamento": dif.get("acertos"),
            "reaproveitamento_multimodal_imagens": dif.get("mm_acertos"),
            "erro": (antes or {}).get("erro") or (depois or {}).get("erro")}


def validade(blocos_metricas, paginas):
    motivos = []
    for b in blocos_metricas:
        if b["reaproveitamento"] is None:
            motivos.append("contador de reaproveitamento não lido em %s (%s)" % (b["url"], b["erro"]))
        elif b["reaproveitamento"] != 0:
            motivos.append("reaproveitamento de %s em %s" % (num(b["reaproveitamento"]), b["url"]))
    ruins = sum(1 for p in paginas if not p.get("resposta_aproveitavel"))
    erros = sum(1 for p in paginas if p.get("erro"))
    if ruins:
        motivos.append("%d resposta(s) não aproveitável(is), %d com erro" % (ruins, erros))
    if motivos and all("não lido" in m for m in motivos):
        valida = None
    else:
        valida = not motivos
    return {"valida": valida, "motivos": motivos}


def imprimir_validade(v, blocos):
    for b in blocos:
        avisar("  reaproveitamento de prefixo em %s: %s" % (b["url"], num(b["reaproveitamento"])))
    texto = {True: "válida", False: "INVÁLIDA, repetir e relatar", None: "validade não conferida"}[v["valida"]]
    avisar("  rodada %s%s" % (texto, (": " + "; ".join(v["motivos"])) if v["motivos"] else ""))


def avisar_erros_da_pasta(erros):
    if erros:
        avisar("  ATENÇÃO: %d página(s) da pasta com erro; essas páginas não disputaram a placa com os laudos"
               % erros)


def linha_validade(validades):
    """VALIDA=sim só se toda medição foi conferida e válida."""
    if any(v["valida"] is False for v in validades):
        return "VALIDA=nao"
    if not validades or any(v["valida"] is None for v in validades):
        return "VALIDA=nao-conferida"
    return "VALIDA=sim"


def paginas_dos_laudos(execucao):
    return [p for l in execucao["laudos"] for p in l.paginas if p is not None]


def medicao_json(rotulo, ritmo, duracao_s, prioridade, execucao, resumo, blocos, valid, url):
    t0 = execucao["t0"]
    return {"rotulo": rotulo, "url_laudos": url, "ritmo_laudos_por_min": ritmo,
            "duracao_s": duracao_s, "prioridade_laudo": prioridade,
            "chegadas_planejadas_s": [round(c, 3) for c in execucao["chegadas"]],
            "fim_das_chegadas_s": round(execucao["fim_chegadas_mono"] - t0, 3),
            "fim_s": round(execucao["fim_mono"] - t0, 3),
            "resumo": resumo, "metricas": blocos, "validade": valid,
            "laudos": [l.json() for l in execucao["laudos"]]}


# ---------------------------------------------------------------- pasta

class PastaContinua:
    """Fila separada: `paralelo` páginas em voo o tempo todo, repetindo a pasta se ela acabar."""

    def __init__(self, url, arg, paginas, parametros, paralelo):
        self.url, self.arg, self.paginas, self.parametros = url, arg, paginas, parametros
        self.paralelo = paralelo
        self.trava = threading.Lock()
        self.parar = threading.Event()
        self.proxima = 0
        self.resultados = []
        self.linhas = []

    def _trabalhar(self):
        while not self.parar.is_set():
            with self.trava:
                indice = self.proxima
                self.proxima += 1
            r = ler_uma(self.url, self.arg.modelo, self.paginas[indice % len(self.paginas)], self.parametros, None)
            r["ordem_na_pasta"] = indice
            r["volta"] = indice // len(self.paginas)
            with self.trava:
                self.resultados.append(r)

    def iniciar(self):
        self.inicio_mono = time.monotonic()
        for _ in range(self.paralelo):
            t = threading.Thread(target=self._trabalhar)
            t.start()
            self.linhas.append(t)

    def encerrar(self, t0, janela_ini_mono, janela_fim_mono):
        self.parada_mono = time.monotonic()
        self.parar.set()
        for t in self.linhas:
            t.join()
        self.fim_mono = time.monotonic()
        rs = self.resultados
        ate_parada = [r for r in rs if r["fim_mono"] <= self.parada_mono]
        na_janela = [r for r in rs if janela_ini_mono <= r["fim_mono"] <= janela_fim_mono]
        minutos = (self.parada_mono - self.inicio_mono) / 60
        minutos_janela = (janela_fim_mono - janela_ini_mono) / 60
        resumo = {
            "forma": "contínua, %d páginas em voo, repetindo a pasta" % self.paralelo,
            "url": self.url, "paginas_na_pasta": len(self.paginas),
            "paginas_lidas": len(rs), "voltas_iniciadas": (self.proxima - 1) // len(self.paginas) + 1 if rs else 0,
            "inicio_s": round(self.inicio_mono - t0, 3), "parada_s": round(self.parada_mono - t0, 3),
            "fim_s": round(self.fim_mono - t0, 3),
            "paginas_por_minuto": round(len(ate_parada) / minutos, 2) if minutos > 0 else None,
            "paginas_por_minuto_na_janela_contada": (round(len(na_janela) / minutos_janela, 2)
                                                    if minutos_janela > 0 else None),
            "janela_contada_s": [round(janela_ini_mono - t0, 3), round(janela_fim_mono - t0, 3)],
            "tempo_pagina_s": estatisticas([r["tempo_total_s"] for r in rs if r.get("tempo_total_s") is not None]),
            "erros": sum(1 for r in rs if r.get("erro")),
            "nao_aproveitaveis": sum(1 for r in rs if not r.get("resposta_aproveitavel")),
        }
        return resumo, [pagina_json(r, t0) for r in sorted(rs, key=lambda r: r["ordem_na_pasta"])]


class PastaInteira(threading.Thread):
    """Fila com prioridade: a pasta inteira mandada de uma vez; com repetir, manda de novo ao acabar."""

    def __init__(self, exe, url, arg, paginas, parametros, prioridade, repetir):
        super().__init__()
        self.exe, self.url, self.arg, self.paginas = exe, url, arg, paginas
        self.parametros, self.prioridade, self.repetir = parametros, prioridade, repetir
        self.parar = threading.Event()
        self.voltas = []

    def run(self):
        volta = 0
        while True:
            inicio = time.monotonic()
            futuros = [self.exe.submit(ler_uma, self.url, self.arg.modelo, p, self.parametros, self.prioridade)
                       for p in self.paginas]
            avisar("  [pasta] volta %d: %d páginas mandadas de uma vez, prioridade %s"
                   % (volta + 1, len(futuros), self.prioridade))
            resultados = [f.result() for f in futuros]
            fim = time.monotonic()
            for i, r in enumerate(resultados):
                r["ordem_na_pasta"], r["volta"] = i, volta
            self.voltas.append({"inicio_mono": inicio, "fim_mono": fim, "paginas": resultados})
            avisar("  [pasta] volta %d terminou em %s s" % (volta + 1, seg(fim - inicio)))
            volta += 1
            if not self.repetir or self.parar.is_set():
                return

    def resumir(self, t0, laudos):
        voltas = []
        for i, v in enumerate(self.voltas):
            rs = v["paginas"]
            dur = v["fim_mono"] - v["inicio_mono"]
            voltas.append({
                "volta": i + 1, "inicio_s": round(v["inicio_mono"] - t0, 3), "fim_s": round(v["fim_mono"] - t0, 3),
                "tempo_da_pasta_s": round(dur, 3), "paginas": len(rs),
                "paginas_por_minuto": round(len(rs) / dur * 60, 2) if dur > 0 else None,
                "tempo_pagina_s": estatisticas([r["tempo_total_s"] for r in rs if r.get("tempo_total_s") is not None]),
                "erros": sum(1 for r in rs if r.get("erro")),
                "nao_aproveitaveis": sum(1 for r in rs if not r.get("resposta_aproveitavel"))})
        fim_pasta = self.voltas[-1]["fim_mono"] if self.voltas else None
        contados = [l for l in laudos if l.contado]
        com_pasta = [l for l in contados if fim_pasta is not None and l.chegada_mono < fim_pasta]
        resumo = {"forma": "inteira de uma vez" + (", repetida ao acabar" if self.repetir else ""),
                  "url": self.url, "prioridade": self.prioridade, "paginas_na_pasta": len(self.paginas),
                  "voltas": voltas,
                  "pasta_terminou_em_s": None if fim_pasta is None else round(fim_pasta - t0, 3),
                  "laudos_contados_com_pasta_em_voo": len(com_pasta),
                  "laudos_contados_depois_da_pasta": len(contados) - len(com_pasta)}
        paginas = [pagina_json(r, t0) for v in self.voltas for r in v["paginas"]]
        return resumo, paginas


# ---------------------------------------------------------------- modos

def modo_capacidade(exe, d10, arg, parametros, registro, salvar):
    ritmos = [float(x) for x in arg.ritmos.split(",") if x.strip()]
    duracao_s = arg.degrau_min * 60
    capacidade = 0.0
    registro["degraus"] = []
    for k, ritmo in enumerate(ritmos, 1):
        rotulo = "%s/min" % num(ritmo)
        avisar("\ndegrau %d de %d: %s laudos por minuto por %s min em %s"
               % (k, len(ritmos), num(ritmo), num(arg.degrau_min), arg.url_laudos))
        antes = metricas(arg.url_laudos)
        execucao = rodar_laudos(exe, d10, arg.url_laudos, arg, parametros, ritmo, duracao_s, None, rotulo,
                                parar_cedo=not arg.degrau_inteiro)
        blocos = [bloco_metricas(arg.url_laudos, antes, metricas(arg.url_laudos, depois_de_pedidos=True))]
        resumo = resumir_laudos(execucao, arg)
        valid = validade(blocos, paginas_dos_laudos(execucao))
        registro["degraus"].append(medicao_json(rotulo, ritmo, duracao_s, None, execucao, resumo, blocos,
                                                valid, arg.url_laudos))
        imprimir_resumo(resumo, arg)
        imprimir_validade(valid, blocos)
        if resumo["passa"]:
            capacidade = max(capacidade, ritmo)
        registro["capacidade_laudos_por_min"] = capacidade
        salvar()
        if resumo["passa"] is False:
            avisar("  primeiro degrau que falha: paro aqui")
            break
    return "CAPACIDADE=%s" % num(capacidade)


def modo_fila_separada(exe, d10, pasta, arg, parametros, registro, salvar):
    duracao_s = arg.duracao_min * 60
    rotulo = "%s/min" % num(arg.ritmo)
    avisar("\nfila separada: pasta em %s com %d páginas em voo; laudos em %s, %s por minuto por %s min"
           % (arg.url_pasta, arg.paralelo_pasta, arg.url_laudos, num(arg.ritmo), num(arg.duracao_min)))
    antes_l, antes_p = metricas(arg.url_laudos), metricas(arg.url_pasta)
    t0 = time.monotonic()
    leitor = PastaContinua(arg.url_pasta, arg, pasta, parametros, arg.paralelo_pasta)
    leitor.iniciar()
    execucao = rodar_laudos(exe, d10, arg.url_laudos, arg, parametros, arg.ritmo, duracao_s, None, rotulo,
                            parar_cedo=False, t0=t0)
    janela_ini = t0 + arg.janela_inicial_s
    janela_fim = max(janela_ini, execucao["fim_chegadas_mono"])
    avisar("  laudos terminaram; parando a pasta e esperando as páginas em voo")
    resumo_pasta, paginas_pasta = leitor.encerrar(t0, janela_ini, janela_fim)
    blocos = [bloco_metricas(arg.url_laudos, antes_l, metricas(arg.url_laudos, depois_de_pedidos=True)),
              bloco_metricas(arg.url_pasta, antes_p, metricas(arg.url_pasta))]
    resumo = resumir_laudos(execucao, arg)
    valid = validade(blocos, paginas_dos_laudos(execucao) + leitor.resultados)
    registro["medicao"] = medicao_json(rotulo, arg.ritmo, duracao_s, None, execucao, resumo, blocos, valid,
                                       arg.url_laudos)
    registro["pasta"] = dict(resumo_pasta, paginas_lidas_detalhe=paginas_pasta)
    salvar()
    imprimir_resumo(resumo, arg)
    avisar_erros_da_pasta(resumo_pasta["erros"])
    t = resumo_pasta["tempo_pagina_s"]
    avisar("  pasta: %d páginas lidas, %s páginas por minuto (%s na janela contada); página mín %s, mediana %s, "
           "p95 %s, máx %s s; erros %d"
           % (resumo_pasta["paginas_lidas"], num(resumo_pasta["paginas_por_minuto"]),
              num(resumo_pasta["paginas_por_minuto_na_janela_contada"]), seg(t["minimo"]), seg(t["mediana"]),
              seg(t["p95"]), seg(t["maximo"]), resumo_pasta["erros"]))
    imprimir_validade(valid, blocos)
    return "RESULTADO=%s" % {True: "passa", False: "falha", None: "sem-laudos-contados"}[resumo["passa"]]


def modo_fila_prioridade(exe, d10, pasta, arg, parametros, registro, salvar):
    duracao_s = arg.duracao_min * 60
    rotulo = "%s/min" % num(arg.ritmo)
    avisar("\nfila com prioridade em %s: pasta inteira com prioridade %d; laudos com prioridade %d, "
           "%s por minuto por %s min" % (arg.url_laudos, arg.prioridade_pasta, arg.prioridade_laudo,
                                         num(arg.ritmo), num(arg.duracao_min)))
    antes = metricas(arg.url_laudos)
    t0 = time.monotonic()
    mandador = PastaInteira(exe, arg.url_laudos, arg, pasta, parametros, arg.prioridade_pasta, arg.repetir_pasta)
    mandador.start()
    execucao = rodar_laudos(exe, d10, arg.url_laudos, arg, parametros, arg.ritmo, duracao_s, arg.prioridade_laudo,
                            rotulo, parar_cedo=False, t0=t0)
    avisar("  laudos terminaram; esperando a pasta acabar")
    mandador.parar.set()
    mandador.join()
    blocos = [bloco_metricas(arg.url_laudos, antes, metricas(arg.url_laudos, depois_de_pedidos=True))]
    resumo = resumir_laudos(execucao, arg)
    resumo_pasta, paginas_pasta = mandador.resumir(t0, execucao["laudos"])
    paginas_todas = paginas_dos_laudos(execucao) + [r for v in mandador.voltas for r in v["paginas"]]
    valid = validade(blocos, paginas_todas)
    registro["medicao"] = medicao_json(rotulo, arg.ritmo, duracao_s, arg.prioridade_laudo, execucao, resumo,
                                       blocos, valid, arg.url_laudos)
    registro["pasta"] = dict(resumo_pasta, paginas_lidas_detalhe=paginas_pasta)
    salvar()
    imprimir_resumo(resumo, arg)
    for v in resumo_pasta["voltas"]:
        t = v["tempo_pagina_s"]
        avisar("  pasta, volta %d: %d páginas em %s s (%s páginas por minuto); página mín %s, mediana %s, "
               "p95 %s, máx %s s; erros %d" % (v["volta"], v["paginas"], seg(v["tempo_da_pasta_s"]),
                                              num(v["paginas_por_minuto"]), seg(t["minimo"]), seg(t["mediana"]),
                                              seg(t["p95"]), seg(t["maximo"]), v["erros"]))
    avisar_erros_da_pasta(sum(v["erros"] for v in resumo_pasta["voltas"]))
    avisar("  laudos contados que chegaram com a pasta em voo: %d; depois que ela acabou: %d"
           % (resumo_pasta["laudos_contados_com_pasta_em_voo"], resumo_pasta["laudos_contados_depois_da_pasta"]))
    if resumo["contados"]["laudos"] and resumo_pasta["laudos_contados_depois_da_pasta"]:
        avisar("  ATENÇÃO: a pasta acabou antes do fim das chegadas; os laudos depois dela não disputaram a placa"
               " (use --repetir-pasta para mantê-la em voo)")
    imprimir_validade(valid, blocos)
    return "RESULTADO=%s" % {True: "passa", False: "falha", None: "sem-laudos-contados"}[resumo["passa"]]


# ---------------------------------------------------------------- principal

def main():
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8", line_buffering=True)
        except Exception:
            pass
    a = argparse.ArgumentParser(description="Carga de laudos D10 num servidor vLLM: capacidade e filas.")
    a.add_argument("--modo", required=True, choices=["capacidade", "fila-separada", "fila-prioridade"])
    a.add_argument("--pacote", required=True, help="pasta do pacote de PNG com o manifesto")
    a.add_argument("--modelo", required=True)
    a.add_argument("--url-laudos", required=True)
    a.add_argument("--url-pasta", help="obrigatória em fila-separada; em fila-prioridade a pasta vai para --url-laudos")
    a.add_argument("--ritmos", default="1,2,3,4,6,8,12", help="capacidade: laudos por minuto de cada degrau")
    a.add_argument("--degrau-min", type=float, default=3.0)
    a.add_argument("--ritmo", type=float, help="filas: laudos por minuto")
    a.add_argument("--duracao-min", type=float, default=10.0)
    a.add_argument("--semente", type=int, default=20261123)
    a.add_argument("--prioridade-laudo", type=int, default=0)
    a.add_argument("--prioridade-pasta", type=int, default=10)
    a.add_argument("--paralelo-pasta", type=int, default=32)
    a.add_argument("--saida", required=True)
    a.add_argument("--rodada", required=True)
    # Opcionais, com os valores do plano como padrão. Os dois primeiros só mudam nos testes sem placa.
    a.add_argument("--limite-s", type=float, default=60.0, help="tempo máximo de um laudo")
    a.add_argument("--janela-inicial-s", type=float, default=60.0,
                   help="laudos que chegam antes disso, contado do início do degrau, são relatados à parte")
    a.add_argument("--limite-saida", type=int, default=6000, help="passado a parametros_padrao")
    a.add_argument("--max-threads", type=int, default=1024, help="limite folgado de pedidos em voo no cliente")
    a.add_argument("--degrau-inteiro", action="store_true",
                   help="capacidade: não parar de mandar laudos quando um laudo contado já falhou")
    a.add_argument("--repetir-pasta", action="store_true",
                   help="fila-prioridade: mandar a pasta inteira de novo quando ela acabar, até o fim dos laudos")
    # Acrescentado em 24/11/2026: medir laudos com páginas comuns, e não só as mais cheias.
    a.add_argument("--conjunto-laudo", default="d10",
                   help="conjunto do pacote usado como laudo (padrão d10, as 10 páginas mais cheias)")
    a.add_argument("--paginas-por-laudo", type=int, default=None,
                   help="usa só as primeiras N páginas do conjunto como um laudo")
    arg = a.parse_args()
    if arg.modo == "capacidade":
        try:
            ritmos = [float(x) for x in arg.ritmos.split(",") if x.strip()]
        except ValueError:
            a.error("--ritmos precisa ser uma lista de números separados por vírgula")
        if not ritmos or min(ritmos) <= 0:
            a.error("--ritmos precisa de pelo menos um ritmo maior que zero")
        if arg.degrau_min <= 0:
            a.error("--degrau-min precisa ser maior que zero")
    else:
        if not arg.ritmo or arg.ritmo <= 0:
            a.error("--ritmo é obrigatório e maior que zero em %s" % arg.modo)
        if arg.duracao_min <= 0:
            a.error("--duracao-min precisa ser maior que zero")
    if arg.modo == "fila-separada" and not arg.url_pasta:
        a.error("--url-pasta é obrigatória em fila-separada")

    global L
    L = importar_leitor()
    parametros = L.parametros_padrao(arg.limite_saida)
    try:
        d10 = L.carregar_conjunto(arg.pacote, arg.conjunto_laudo)
        if arg.paginas_por_laudo:
            d10 = d10[:arg.paginas_por_laudo]
        pasta = L.carregar_conjunto(arg.pacote, "pasta150") if arg.modo != "capacidade" else []
    except Exception as e:
        sys.exit("pacote recusado pelo leitor: %s" % e)
    if not d10:
        sys.exit("o conjunto d10 veio vazio")
    if arg.modo != "capacidade" and not pasta:
        sys.exit("o conjunto pasta150 veio vazio")

    os.makedirs(arg.saida, exist_ok=True)
    destino = os.path.join(arg.saida, "%s.json" % arg.rodada)
    resumo_conjunto = lambda ps: [{k: p.get(k) for k in ("nome", "documento", "largura", "altura", "bytes")} for p in ps]
    registro = {
        "rodada": arg.rodada, "modo": arg.modo,
        "data_hora_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "argumentos": vars(arg),
        "criterio": {"limite_s": arg.limite_s, "janela_inicial_s": arg.janela_inicial_s,
                     "texto": "passa se nenhum laudo que chegou depois da janela inicial passou do limite nem teve "
                              "página com erro; laudo pronto quando acaba a página mais lenta"},
        "sorteio": "intervalos de random.Random(semente).expovariate(ritmo / 60), gerador novo por degrau ou medição",
        "codigo": {"carga_sha256": sha256_arquivo(os.path.abspath(__file__)),
                   "leitor_caminho": getattr(L, "__file__", None),
                   "leitor_sha256": sha256_arquivo(getattr(L, "__file__", "") or "")},
        "cliente": {"python": sys.version.split()[0], "sistema": platform.platform(), "nucleos": os.cpu_count()},
        "parametros": parametros,
        "conjuntos": {"laudo": {"conjunto": arg.conjunto_laudo, "paginas": resumo_conjunto(d10)},
                      "pasta150": resumo_conjunto(pasta)},
    }

    def salvar():
        provisorio = destino + ".parcial"
        with open(provisorio, "w", encoding="utf-8") as f:
            json.dump(registro, f, ensure_ascii=False, indent=1, default=str)
        os.replace(provisorio, destino)

    avisar("rodada %s, modo %s, leitor %s" % (arg.rodada, arg.modo, registro["codigo"]["leitor_caminho"]))
    avisar("d10: %d páginas; pasta150: %d páginas" % (len(d10), len(pasta)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=arg.max_threads) as exe:
        if arg.modo == "capacidade":
            final = modo_capacidade(exe, d10, arg, parametros, registro, salvar)
        elif arg.modo == "fila-separada":
            final = modo_fila_separada(exe, d10, pasta, arg, parametros, registro, salvar)
        else:
            final = modo_fila_prioridade(exe, d10, pasta, arg, parametros, registro, salvar)
    medicoes = registro.get("degraus") or [registro["medicao"]]
    registro["valida"] = linha_validade([m["validade"] for m in medicoes])
    registro["resultado"] = final
    salvar()
    avisar("\nregistro em %s" % destino)
    avisar(registro["valida"])
    avisar(final)


if __name__ == "__main__":
    main()
