"""Gera a verdade do lote, antes de qualquer laudo existir.

Para cada criança fictícia: ficha com nome, nascimento, perfil e linha do tempo de coletas,
com o valor de cada exame na unidade canônica. Para cada coleta: um arquivo de verdade do
documento, com cada linha exatamente como o laboratório vai imprimir (nome, valor, unidade,
faixa de referência) e o valor convertido para a unidade canônica.

Determinístico: a mesma semente gera os mesmos arquivos.

Uso:
    python gerar_fichas.py --saida lote_amostra --perfis a,c --coletas 6 --semente 2026 --limpar
"""
from __future__ import annotations

import argparse
import math
import random
from datetime import date, datetime, time, timedelta

from nucleo import AVISO_CLINICO
from nucleo.arquivos import MARCADOR_LOTE, configurar_console, escrever_json, limpar_pasta_de_lote, resolver_saida
from nucleo.catalogo import carregar_catalogo, carregar_laboratorios, especificacao_unidade, para_canonica, para_unidade
from nucleo.formatacao import (
    arredondar,
    formatar_data,
    formatar_numero,
    idade_em_anos,
    ler_numero,
    texto_idade,
    texto_referencia,
)

# Nomes inventados. Sobrenomes escolhidos para não formar nomes de pessoas conhecidas.
PRENOMES = {
    "M": ["Davi", "Theo", "Benício", "Caio", "Heitor", "Ravi", "Joaquim", "Otto", "Bento", "Gael"],
    "F": ["Lis", "Cecília", "Aurora", "Helena", "Maitê", "Lívia", "Alice", "Clara", "Iara", "Antonela"],
}
SOBRENOMES = [
    "Arandela", "Moirão", "Velasquim", "Tamandi", "Corbalho", "Quintanel", "Ourivel", "Caldenho",
    "Pedrassi", "Brandimar", "Sarnelho", "Fontarel", "Gravanço", "Lisboel", "Tavolim", "Ervedal",
]
MEDICOS = {
    "psiquiatria": [("Dra. Renata Olmedilha Castrel", 11), ("Dr. Abel Moncorvo Tiscate", 12)],
    "pediatria": [("Dra. Ivone Sarzedo Pelim", 21), ("Dra. Lúcia Vandrel Amaranto", 22)],
    "neurologia_pediatrica": [("Dr. Fausto Brenhal Ancora", 31), ("Dra. Noêmia Fervedal Quist", 32)],
}
NOME_ESPECIALIDADE = {
    "psiquiatria": "Psiquiatria da infância e adolescência",
    "pediatria": "Pediatria",
    "neurologia_pediatrica": "Neurologia pediátrica",
}

INICIO_MAIS_CEDO = date(2024, 1, 8)
FIM_MAIS_TARDE = date(2026, 10, 30)
INTERVALO_PADRAO_DIAS = (115, 150)  # 6 coletas ficam espalhadas por cerca de 2 anos


# ---------------------------------------------------------------- linha do tempo

def sem_domingo(d: date) -> date:
    return d + timedelta(days=1) if d.weekday() == 6 else d


def gerar_datas(rng: random.Random, n: int, bagunca: dict | None) -> list[date]:
    faixa = tuple(bagunca["intervalo_dias"]) if bagunca else INTERVALO_PADRAO_DIAS
    intervalos = [rng.randint(*faixa) for _ in range(n - 1)]
    inicio = INICIO_MAIS_CEDO + timedelta(days=rng.randint(0, 100))
    total = sum(intervalos)
    if inicio + timedelta(days=total + 1) > FIM_MAIS_TARDE:
        inicio = FIM_MAIS_TARDE - timedelta(days=total + 1)
    datas = [inicio]
    for iv in intervalos:
        datas.append(datas[-1] + timedelta(days=iv))
    return [sem_domingo(d) for d in datas]


def hora_aleatoria(rng: random.Random, de_min: int, ate_min: int) -> time:
    m = rng.randint(de_min, max(de_min, ate_min))
    return time(m // 60, m % 60)


# ---------------------------------------------------------------- valores no tempo

def forma_tendencia(forma: str, fracao: float, indice_coleta: int, a_partir: int) -> float:
    if forma == "linear":
        return fracao
    if forma == "degrau":
        return 1.0 if indice_coleta >= a_partir else 0.0
    if forma == "saturacao":
        return (1 - math.exp(-3 * fracao)) / (1 - math.exp(-3))
    raise ValueError(f"Forma de tendência desconhecida: {forma}")


def arredondar_canonico(valor: float, exame: dict) -> float:
    lim = exame["faixa_plausivel_crianca"]
    valor = min(max(valor, lim["min"]), lim["max"])
    passo = exame.get("arredondar_para")
    if passo:
        valor = round(valor / passo) * passo
    return arredondar(valor, exame["casas_decimais"])


def dependencias(exame_id: str, catalogo: dict, acumulado: set[str]) -> None:
    if exame_id in acumulado:
        return
    acumulado.add(exame_id)
    for dep in catalogo["por_id"][exame_id].get("derivado", {}).get("depende_de", []):
        dependencias(dep, catalogo, acumulado)


def derivar(formula: str, k: int, series: dict, rng: random.Random) -> float:
    if formula == "hematocrito":
        return series["hemoglobina"][k] * rng.uniform(2.92, 3.02)
    if formula == "hemacias":
        return series["hematocrito"][k] * 10 / series["vcm"][k]
    if formula == "neutrofilos":
        return series["leucocitos"][k] * rng.uniform(0.40, 0.62)
    if formula == "friedewald":
        return series["colesterol_total"][k] - series["colesterol_hdl"][k] - series["triglicerides"][k] / 5
    raise ValueError(f"Fórmula desconhecida: {formula}")


def tendencias_do_perfil(catalogo: dict, perfil: dict) -> dict:
    tend: dict = {}
    for outro in perfil.get("herda_tendencias_de", []):
        tend.update(catalogo["perfis"][outro]["tendencias"])
    tend.update(perfil.get("tendencias", {}))
    return tend


def gerar_series(rng: random.Random, catalogo: dict, perfil: dict, datas: list[date]) -> dict[str, list[float]]:
    """Valor de cada exame em todas as datas, na unidade canônica, com tendência e ruído."""
    tendencias = tendencias_do_perfil(catalogo, perfil)
    necessarios: set[str] = set()
    for entrada in perfil["exames"]:
        dependencias(entrada["id"], catalogo, necessarios)
    ordenados = sorted(necessarios, key=lambda i: catalogo["ordem"][i])

    total_dias = max((datas[-1] - datas[0]).days, 1)
    fracoes = [(d - datas[0]).days / total_dias for d in datas]
    series: dict[str, list[float]] = {}

    for exame_id in ordenados:
        exame = catalogo["por_id"][exame_id]
        if "derivado" in exame:
            continue
        t = tendencias.get(exame_id, {})
        tipico = exame["faixa_tipica_crianca"]
        base = rng.uniform(*t["inicio"]) if "inicio" in t else rng.uniform(tipico["min"], tipico["max"])
        if "fim" in t:
            fim = rng.uniform(*t["fim"])
        elif "fim_mult" in t:
            fim = base * rng.uniform(*t["fim_mult"])
        else:
            fim = base
        forma = t.get("forma", "linear")
        a_partir = t.get("a_partir_da_coleta", 2)
        cv = exame["variacao_entre_coletas"]
        valores = []
        for k, f in enumerate(fracoes):
            alvo = base + (fim - base) * forma_tendencia(forma, f, k + 1, a_partir)
            valores.append(arredondar_canonico(alvo * (1 + rng.gauss(0, cv)), exame))
        series[exame_id] = valores

    pendentes = [i for i in ordenados if "derivado" in catalogo["por_id"][i]]
    while pendentes:
        avancou = False
        for exame_id in list(pendentes):
            exame = catalogo["por_id"][exame_id]
            if all(dep in series for dep in exame["derivado"]["depende_de"]):
                series[exame_id] = [
                    arredondar_canonico(derivar(exame["derivado"]["formula"], k, series, rng), exame)
                    for k in range(len(datas))
                ]
                pendentes.remove(exame_id)
                avancou = True
        if not avancou:
            raise RuntimeError(f"Dependências circulares ou ausentes: {pendentes}")
    return series


def exames_da_coleta(rng: random.Random, perfil: dict, indice: int, catalogo: dict) -> list[str]:
    escolhidos = []
    for entrada in perfil["exames"]:
        if "coletas" in entrada:
            if indice in entrada["coletas"]:
                escolhidos.append(entrada["id"])
        elif "probabilidade" in entrada:
            if rng.random() < entrada["probabilidade"]:
                escolhidos.append(entrada["id"])
        else:
            escolhidos.append(entrada["id"])
    minimo = perfil.get("bagunca", {}).get("minimo_de_exames", 1)
    faltando = [e["id"] for e in perfil["exames"] if e["id"] not in escolhidos]
    rng.shuffle(faltando)
    while len(escolhidos) < minimo and faltando:
        escolhidos.append(faltando.pop())
    return sorted(escolhidos, key=lambda i: catalogo["ordem"][i])


# ---------------------------------------------------------------- ficha da criança

def gerar_ficha(indice: int, perfil_id: str, catalogo: dict, labs: dict, ordem_labs: list[str],
                semente: int, n_coletas: int) -> dict:
    crianca_id = f"crianca{indice:02d}"
    semente_crianca = f"{semente}:{crianca_id}:{perfil_id}"
    rng = random.Random(semente_crianca)
    perfil = catalogo["perfis"][perfil_id]
    bagunca = perfil.get("bagunca")

    sexo = rng.choice(["M", "F"])
    sobrenomes = rng.sample(SOBRENOMES, 2)
    nome = f"{rng.choice(PRENOMES[sexo])} {sobrenomes[0]} {sobrenomes[1]}"
    datas = gerar_datas(rng, n_coletas, bagunca)
    nascimento = datas[0] - timedelta(days=rng.randint(5 * 365 + 40, 9 * 365))

    equipe = []
    for esp in perfil["especialidades_solicitantes"]:
        nome_medico, numero = rng.choice(MEDICOS[esp])
        equipe.append({
            "nome": nome_medico,
            "registro": f"CRM-ZZ {numero:05d}",
            "especialidade": NOME_ESPECIALIDADE[esp],
        })

    series = gerar_series(rng, catalogo, perfil, datas)
    inicio_lab = (indice - 1) % len(ordem_labs)

    coletas = []
    for k, d in enumerate(datas):
        idx = k + 1
        if bagunca and bagunca.get("laboratorio") == "aleatorio":
            lab_id = rng.choice(ordem_labs)
        else:
            lab_id = ordem_labs[(inicio_lab + k) % len(ordem_labs)]
        solicitante = rng.choice(equipe) if bagunca else equipe[k % len(equipe)]
        sem_data = bool(bagunca) and rng.random() < bagunca.get("probabilidade_sem_data_coleta", 0)
        exames = exames_da_coleta(rng, perfil, idx, catalogo)
        coletas.append({
            "indice": idx,
            "data": d.isoformat(),
            "hora": hora_aleatoria(rng, 6 * 60 + 45, 9 * 60 + 30).strftime("%H:%M"),
            "laboratorio_id": lab_id,
            "documento_id": f"{crianca_id}_laudo{idx:02d}",
            "medico_solicitante": solicitante,
            "data_coleta_impressa_no_laudo": not sem_data,
            "resultados": [
                {
                    "exame_id": e,
                    "valor": series[e][k],
                    "unidade": catalogo["por_id"][e]["unidade_canonica"],
                }
                for e in exames
            ],
        })

    return {
        "aviso": AVISO_CLINICO,
        "id": crianca_id,
        "semente": semente_crianca,
        "nome": nome,
        "data_nascimento": nascimento.isoformat(),
        "sexo": sexo,
        "perfil": perfil_id,
        "perfil_nome": perfil["nome"],
        "perfil_descricao": perfil["descricao"],
        "condicoes": perfil.get("condicoes", []),
        "medicacoes": perfil.get("medicacoes", []),
        "equipe": equipe,
        "coletas": coletas,
    }


# ---------------------------------------------------------------- verdade por documento

def liberacao(rng: random.Random, data_coleta: date, hora_coleta: time, dias: int) -> datetime:
    d = sem_domingo(data_coleta + timedelta(days=dias))
    if dias == 0:
        inicio = hora_coleta.hour * 60 + hora_coleta.minute + 150
        h = hora_aleatoria(rng, inicio, 18 * 60 + 30)
    else:
        h = hora_aleatoria(rng, 8 * 60, 18 * 60 + 30)
    return datetime.combine(d, h)


def montar_documento(ficha: dict, coleta: dict, lab: dict, catalogo: dict, semente: int) -> dict:
    rng = random.Random(f"{semente}:{coleta['documento_id']}:{lab['id']}")
    nascimento = date.fromisoformat(ficha["data_nascimento"])
    data_coleta = date.fromisoformat(coleta["data"])
    hora_coleta = time.fromisoformat(coleta["hora"])
    idade = idade_em_anos(nascimento, data_coleta)
    fmt_data = lab["formato_data"]
    milhar = lab["numeros"]["separador_milhar"]
    com_data = coleta["data_coleta_impressa_no_laudo"]

    ordem_grupos = lab["ordem_grupos"]
    resultados = sorted(
        coleta["resultados"],
        key=lambda r: (
            ordem_grupos.index(catalogo["por_id"][r["exame_id"]]["grupo"]),
            catalogo["ordem"][r["exame_id"]],
        ),
    )

    itens = []
    liberacoes: dict[str, datetime] = {}  # exames do mesmo painel saem juntos
    for ordem, res in enumerate(resultados, start=1):
        exame = catalogo["por_id"][res["exame_id"]]
        unidade = lab["unidades"].get(exame["id"], exame["unidade_canonica"])
        spec = especificacao_unidade(exame, unidade)
        valor_impresso = formatar_numero(para_unidade(res["valor"], spec), spec["casas_decimais"], milhar)
        valor_numerico = ler_numero(valor_impresso, milhar)
        valor_canonico = round(para_canonica(valor_numerico, spec), exame["casas_decimais"] + 2)
        metodos = exame["metodos"]
        metodo = lab["metodos"].get(exame["id"], metodos[lab.get("indice_metodo", 0) % len(metodos)])
        dias = lab["prazo_liberacao_dias"].get(exame["id"], lab["prazo_liberacao_dias"]["padrao"])
        chave = exame.get("painel") or exame["id"]
        if chave not in liberacoes:
            liberacoes[chave] = liberacao(rng, data_coleta, hora_coleta, dias)
        lib = liberacoes[chave]
        itens.append({
            "ordem": ordem,
            "exame_id": exame["id"],
            "nome_impresso": lab["nomes"].get(exame["id"], exame["nome_canonico"]),
            "valor_impresso": valor_impresso,
            "valor_numerico_impresso": valor_numerico,
            "unidade_impressa": unidade,
            "valor_canonico": valor_canonico,
            "unidade_canonica": exame["unidade_canonica"],
            "faixa_referencia_impressa": texto_referencia(
                exame, spec, lab["referencia"], milhar, idade, ficha["sexo"]
            ),
            "material_impresso": exame["material"],
            "metodo_impresso": metodo,
            "grupo": exame["grupo"],
            "painel": exame.get("painel"),
            "data_coleta": data_coleta.isoformat() if com_data else None,
            "laboratorio": lab["nome"],
            "data_liberacao": lib.date().isoformat(),
            "hora_liberacao": lib.strftime("%H:%M"),
        })

    liberacao_doc = max(datetime.fromisoformat(f"{i['data_liberacao']}T{i['hora_liberacao']}") for i in itens)
    medico = coleta["medico_solicitante"]
    return {
        "aviso": AVISO_CLINICO,
        "documento": {
            "id": coleta["documento_id"],
            "crianca_id": ficha["id"],
            "coleta_indice": coleta["indice"],
            "perfil": ficha["perfil"],
            "laboratorio_id": lab["id"],
            "laboratorio": lab["nome"],
            "modelo": lab["modelo"],
            "numero_pedido": f"{lab['prefixo_pedido']} {rng.randint(100, 999)}.{rng.randint(100, 999)}-{rng.randint(0, 9)}",
            "paciente": {
                "nome": ficha["nome"],
                "data_nascimento": ficha["data_nascimento"],
                "data_nascimento_impressa": formatar_data(nascimento, fmt_data),
                "sexo": ficha["sexo"],
                "sexo_impresso": lab["sexo_impresso"][ficha["sexo"]],
                "idade_impressa": texto_idade(nascimento, data_coleta, lab["formato_idade"]),
            },
            "medico_solicitante": medico,
            "convenio": lab["convenio"],
            "unidade_atendimento": lab["unidade_atendimento"],
            "data_coleta": data_coleta.isoformat() if com_data else None,
            "data_coleta_impressa": formatar_data(data_coleta, fmt_data) if com_data else None,
            "hora_coleta": coleta["hora"] if com_data else None,
            "data_liberacao": liberacao_doc.date().isoformat(),
            "data_liberacao_impressa": formatar_data(liberacao_doc.date(), fmt_data),
            "hora_liberacao": liberacao_doc.strftime("%H:%M"),
            "origem": "nativo",
            "etapas": [],
        },
        "itens": itens,
    }


# ---------------------------------------------------------------- principal

def main() -> None:
    configurar_console()
    ap = argparse.ArgumentParser(description="Gera fichas fictícias e a verdade de cada laudo.")
    ap.add_argument("--saida", default="lote_amostra", help="pasta do lote (relativa a esta pasta)")
    ap.add_argument("--perfis", default="a,c", help="um perfil por criança, por exemplo a,c ou a,b,c,d")
    ap.add_argument("--coletas", type=int, default=6, help="datas de coleta por criança")
    ap.add_argument("--semente", type=int, default=2026)
    ap.add_argument("--laboratorios", default="", help="ids na ordem de alternância; vazio usa todos")
    ap.add_argument("--limpar", action="store_true", help="apaga o lote anterior nesta pasta antes de gerar")
    args = ap.parse_args()

    catalogo = carregar_catalogo()
    labs = carregar_laboratorios()
    ordem_labs = [x.strip() for x in args.laboratorios.split(",") if x.strip()] or sorted(
        labs, key=lambda i: (labs[i].get("ordem_alternancia", 99), i)
    )
    perfis = [p.strip() for p in args.perfis.split(",") if p.strip()]
    for p in perfis:
        if p not in catalogo["perfis"]:
            raise SystemExit(f"Perfil desconhecido: {p}. Disponíveis: {', '.join(catalogo['perfis'])}")
    for lab_id in ordem_labs:
        if lab_id not in labs:
            raise SystemExit(f"Laboratório desconhecido: {lab_id}. Disponíveis: {', '.join(labs)}")

    saida = resolver_saida(args.saida)
    if args.limpar:
        limpar_pasta_de_lote(saida)
    (saida / "fichas").mkdir(parents=True, exist_ok=True)
    (saida / "verdade").mkdir(parents=True, exist_ok=True)

    manifesto = {
        "aviso": AVISO_CLINICO,
        "semente": args.semente,
        "perfis": perfis,
        "coletas_por_crianca": args.coletas,
        "laboratorios": ordem_labs,
        "versao_catalogo": catalogo["versao"],
        "criancas": [],
        "documentos": [],
    }
    total_itens = 0
    for i, perfil_id in enumerate(perfis, start=1):
        ficha = gerar_ficha(i, perfil_id, catalogo, labs, ordem_labs, args.semente, args.coletas)
        escrever_json(saida / "fichas" / f"{ficha['id']}.json", ficha)
        manifesto["criancas"].append({"id": ficha["id"], "perfil": perfil_id, "nome": ficha["nome"]})
        for coleta in ficha["coletas"]:
            doc = montar_documento(ficha, coleta, labs[coleta["laboratorio_id"]], catalogo, args.semente)
            escrever_json(saida / "verdade" / f"{doc['documento']['id']}.json", doc)
            manifesto["documentos"].append({
                "id": doc["documento"]["id"],
                "crianca_id": ficha["id"],
                "laboratorio_id": coleta["laboratorio_id"],
                "itens": len(doc["itens"]),
            })
            total_itens += len(doc["itens"])
        print(f"{ficha['id']}  perfil {perfil_id}  {ficha['nome']}  {len(ficha['coletas'])} coletas")

    escrever_json(saida / MARCADOR_LOTE, manifesto)
    print(f"Fichas: {len(perfis)}  Documentos: {len(manifesto['documentos'])}  Itens: {total_itens}")
    print(f"Saída: {saida}")


if __name__ == "__main__":
    main()
