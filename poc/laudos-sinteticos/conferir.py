"""Prova que o lote está coerente: a verdade bate com o catálogo e com a ficha, e cada valor
da verdade está impresso no PDF correspondente, na linha do exame certo.

Verificações por documento:
  1. Verdade x catálogo: exame existe, nome impresso é sinônimo cadastrado, unidade é aceita,
     valor impresso lido de volta dá o valor numérico, conversão para a unidade canônica confere.
  2. Verdade x ficha: o valor convertido bate com o valor da ficha (tolerância do arredondamento
     da unidade impressa), a data e o conjunto de exames batem com a coleta.
  3. PDF x verdade: para cada item, na ordem, o nome impresso aparece e, até o nome do item
     seguinte, aparecem o valor, a unidade e a faixa de referência. Também confere data de
     coleta, data de liberação, laboratório e paciente.
  4. Regras: frase de documento fictício e nome do paciente em toda página, nenhum travessão ou
     meia-risca, nenhuma palavra de interpretação, nenhum nome de rede real de laboratório, plano
     ou hospital, nenhum resultado impresso sem verdade.
  5. Layout: nenhuma palavra fora da página e nenhuma palavra sobreposta a outra.

Uso:
    python conferir.py --saida lote_amostra
"""
from __future__ import annotations

import argparse
import re
import unicodedata
from pathlib import Path

import fitz  # PyMuPDF

from nucleo import FRASE_RODAPE, RAIZ
from nucleo.arquivos import configurar_console, escrever_json, ler_json, resolver_saida
from nucleo.catalogo import carregar_catalogo, carregar_laboratorios, especificacao_unidade, para_canonica, todas_as_unidades
from nucleo.formatacao import ler_numero

# Caracteres U+2012 a U+2015 (travessão e meias-riscas), montados por código para não aparecerem no fonte.
TRAVESSOES = re.compile("[" + "".join(chr(c) for c in range(0x2012, 0x2016)) + "]")
# Equivalências de glifo que a fonte do PDF pode devolver com outro código.
EQUIVALENTES = {
    chr(0x03BC): chr(0x00B5),  # mi grego vira sinal de micro
    chr(0x2010): "-",          # hífen tipográfico
    chr(0x2011): "-",          # hífen sem quebra
    chr(0x00A0): " ",          # espaço sem quebra
    chr(0x202F): " ",          # espaço estreito sem quebra
    chr(0x2009): " ",          # espaço fino
}
INTERPRETACAO = re.compile(
    r"\b(alterad[oa]s?|anormal|anormalidade|normal|normais|cr[ií]tico|interpreta[cç][aã]o|"
    r"coment[aá]rio|sugestivo|sugere|compat[ií]vel|elevad[oa] para a idade|abaixo do esperado)\b",
    re.IGNORECASE,
)
# Redes de laboratório, planos de saúde e hospitais conhecidos no Brasil. Nenhum pode aparecer.
NOMES_REAIS = [
    "Fleury", "Dasa", "Pardini", "Sabin", "Delboni", "Lavoisier", "Sérgio Franco", "Bronstein",
    "Weinmann", "Richet", "Frischmann", "Aisengart", "Amaral Costa", "Alta Diagnósticos",
    "DB Diagnósticos", "Labormed", "Cientificalab", "Hermes", "Lâmina", "Unimed", "Hapvida",
    "NotreDame", "Intermédica", "Amil", "SulAmérica", "Bradesco Saúde", "Porto Seguro Saúde",
    "Prevent Senior", "Einstein", "Sírio-Libanês", "Oswaldo Cruz", "Rede D'Or", "Mater Dei",
]
FLAGS_TEXTO = fitz.TEXT_PRESERVE_WHITESPACE | fitz.TEXT_MEDIABOX_CLIP  # sem preservar ligaduras
EXTENSOES_FONTE = {".py", ".json", ".md", ".j2", ".html", ".txt"}


# ---------------------------------------------------------------- texto

def normalizar(t: str) -> str:
    t = unicodedata.normalize("NFC", t)
    for de, para in EQUIVALENTES.items():
        t = t.replace(de, para)
    return re.sub(r"\s+", " ", t).strip()


def compacto(t: str) -> str:
    return re.sub(r"\s+", "", normalizar(t))


def regex_nome(nome: str) -> re.Pattern:
    return re.compile(r"(?<!\w)" + re.escape(normalizar(nome)) + r"(?!\w)")


def regex_valor(valor: str) -> re.Pattern:
    return re.compile(r"(?<![\w.,:/^])" + re.escape(valor) + r"(?!\w|[.,:/]\d)")


# ---------------------------------------------------------------- verificações

class Relatorio:
    def __init__(self) -> None:
        self.erros: list[str] = []
        self.verificacoes = 0
        # Nomes impressos que o catálogo não tem como sinônimo, em laboratório criado
        # às cegas ("nomes_livres": true no JSON dele). Conta, e não reprova.
        self.nomes_fora_do_catalogo: list[str] = []

    def checar(self, condicao: bool, mensagem: str) -> bool:
        self.verificacoes += 1
        if not condicao:
            self.erros.append(mensagem)
        return condicao


def conferir_catalogo(catalogo: dict, labs: dict, rel: Relatorio) -> None:
    for exame in catalogo["exames"]:
        eid = exame["id"]
        for campo in ("nome_canonico", "unidade_canonica", "sinonimos", "material", "faixa_plausivel_crianca", "referencias"):
            rel.checar(campo in exame, f"catálogo: {eid} sem o campo {campo}")
        lim = exame["faixa_plausivel_crianca"]
        if "faixa_tipica_crianca" in exame:
            tip = exame["faixa_tipica_crianca"]
            rel.checar(lim["min"] <= tip["min"] <= tip["max"] <= lim["max"], f"catálogo: {eid} faixa típica fora da plausível")
        for idade in range(2, 18):
            for sexo in ("M", "F"):
                ok = any(
                    f.get("idade_min", 0) <= idade <= f.get("idade_max", 200) and f.get("sexo", sexo) == sexo
                    for f in exame["referencias"]
                )
                rel.checar(ok, f"catálogo: {eid} sem referência para {idade} anos, sexo {sexo}")
    for pid, perfil in catalogo["perfis"].items():
        for entrada in perfil["exames"]:
            rel.checar(entrada["id"] in catalogo["por_id"], f"catálogo: perfil {pid} cita exame desconhecido {entrada['id']}")
        for eid in perfil.get("tendencias", {}):
            rel.checar(eid in catalogo["por_id"], f"catálogo: perfil {pid} tem tendência de exame desconhecido {eid}")
    for lab in labs.values():
        rel.checar(set(lab["ordem_grupos"]) == set(catalogo["grupos"]), f"laboratório {lab['id']}: ordem_grupos incompleta")
        for eid, nome in lab["nomes"].items():
            exame = catalogo["por_id"].get(eid)
            if rel.checar(exame is not None, f"laboratório {lab['id']}: exame desconhecido {eid}"):
                if lab.get("nomes_livres"):
                    if nome not in exame["sinonimos"]:
                        rel.nomes_fora_do_catalogo.append(f"{lab['id']}: {eid} = {nome!r}")
                else:
                    rel.checar(nome in exame["sinonimos"], f"laboratório {lab['id']}: nome {nome!r} não está nos sinônimos de {eid}")
        for eid, unidade in lab["unidades"].items():
            exame = catalogo["por_id"].get(eid)
            if rel.checar(exame is not None, f"laboratório {lab['id']}: exame desconhecido {eid}"):
                rel.checar(unidade in todas_as_unidades(exame), f"laboratório {lab['id']}: unidade {unidade!r} não cadastrada em {eid}")


def conferir_verdade(verdade: dict, ficha: dict, catalogo: dict, labs: dict, rel: Relatorio) -> None:
    doc = verdade["documento"]
    did = doc["id"]
    lab = labs[doc["laboratorio_id"]]
    milhar = lab["numeros"]["separador_milhar"]
    coleta = ficha["coletas"][doc["coleta_indice"] - 1]
    rel.checar(coleta["documento_id"] == did, f"{did}: coleta da ficha aponta para outro documento")
    if coleta["data_coleta_impressa_no_laudo"]:
        rel.checar(doc["data_coleta"] == coleta["data"], f"{did}: data de coleta diferente da ficha")
    else:
        rel.checar(doc["data_coleta"] is None, f"{did}: laudo sem data deveria ter data_coleta nula")
    rel.checar(doc["paciente"]["nome"] == ficha["nome"], f"{did}: paciente diferente da ficha")

    da_ficha = {r["exame_id"]: r["valor"] for r in coleta["resultados"]}
    rel.checar(set(da_ficha) == {i["exame_id"] for i in verdade["itens"]}, f"{did}: exames diferentes dos da coleta na ficha")
    rel.checar([i["ordem"] for i in verdade["itens"]] == list(range(1, len(verdade["itens"]) + 1)), f"{did}: ordem dos itens quebrada")

    for it in verdade["itens"]:
        ref = f"{did} item {it['ordem']} ({it['exame_id']})"
        exame = catalogo["por_id"].get(it["exame_id"])
        if not rel.checar(exame is not None, f"{ref}: exame fora do catálogo"):
            continue
        rel.checar(bool(lab.get("nomes_livres")) or it["nome_impresso"] in exame["sinonimos"], f"{ref}: nome impresso fora dos sinônimos")
        try:
            spec = especificacao_unidade(exame, it["unidade_impressa"])
        except KeyError:
            rel.checar(False, f"{ref}: unidade {it['unidade_impressa']!r} não cadastrada")
            continue
        lido = ler_numero(it["valor_impresso"], milhar)
        rel.checar(abs(lido - it["valor_numerico_impresso"]) < 1e-9, f"{ref}: valor impresso não lê de volta")
        canon = para_canonica(lido, spec)
        rel.checar(abs(canon - it["valor_canonico"]) <= 10 ** -(exame["casas_decimais"] + 2), f"{ref}: conversão canônica não confere")
        tolerancia = 0.5 * 10 ** -spec["casas_decimais"] * spec["fator"] + 10 ** -(exame["casas_decimais"] + 2) + 1e-9
        rel.checar(abs(it["valor_canonico"] - da_ficha.get(it["exame_id"], float("nan"))) <= tolerancia,
                   f"{ref}: valor {it['valor_canonico']} longe do valor da ficha {da_ficha.get(it['exame_id'])}")
        lim = exame["faixa_plausivel_crianca"]
        rel.checar(lim["min"] <= da_ficha[it["exame_id"]] <= lim["max"], f"{ref}: valor da ficha fora da faixa plausível")
        rel.checar(it["laboratorio"] == lab["nome"], f"{ref}: laboratório do item difere do documento")
        rel.checar(it["data_coleta"] == doc["data_coleta"], f"{ref}: data de coleta do item difere do documento")


def conferir_pdf(verdade: dict, caminho_pdf: Path, catalogo: dict, labs: dict, rel: Relatorio) -> dict:
    doc = verdade["documento"]
    did = doc["id"]
    pdf = fitz.open(caminho_pdf)
    paginas = [normalizar(p.get_text("text", flags=FLAGS_TEXTO)) for p in pdf]
    texto = " ".join(paginas)
    brutos = "".join(p.get_text("text", flags=FLAGS_TEXTO) for p in pdf)
    lab = labs[doc["laboratorio_id"]]

    # Regras de página
    for n, pag in enumerate(paginas, start=1):
        rel.checar(FRASE_RODAPE in pag, f"{did} p{n}: falta a frase de documento fictício")
        rel.checar(normalizar(doc["paciente"]["nome"]) in pag, f"{did} p{n}: falta o nome do paciente")
    rel.checar(not TRAVESSOES.search(brutos), f"{did}: PDF contém travessão ou meia-risca")
    achou = INTERPRETACAO.search(texto)
    rel.checar(achou is None, f"{did}: palavra de interpretação no PDF: {achou.group(0) if achou else ''}")
    for nome in NOMES_REAIS:
        rel.checar(not re.search(r"(?<!\w)" + re.escape(nome) + r"(?!\w)", texto, re.IGNORECASE), f"{did}: nome real {nome!r} no PDF")

    # Cabeçalho do documento
    rel.checar(normalizar(lab["nome"]) in texto, f"{did}: nome do laboratório ausente")
    rel.checar(doc["data_liberacao_impressa"] in texto, f"{did}: data de liberação ausente")
    if doc["data_coleta_impressa"]:
        rel.checar(doc["data_coleta_impressa"] in texto, f"{did}: data de coleta ausente")
    rel.checar(normalizar(lab["responsavel_tecnico"]["nome"]) in texto, f"{did}: assinatura do responsável ausente")

    # Itens, em ordem: nome, depois valor, unidade e referência antes do próximo nome.
    posicoes = []
    cursor = 0
    itens_ok = 0
    for it in verdade["itens"]:
        m = regex_nome(it["nome_impresso"]).search(texto, cursor)
        if not rel.checar(m is not None, f"{did} item {it['ordem']}: nome {it['nome_impresso']!r} não encontrado na ordem"):
            posicoes.append(None)
            continue
        posicoes.append(m)
        cursor = m.end()
    for k, it in enumerate(verdade["itens"]):
        m = posicoes[k]
        if m is None:
            continue
        fim = next((p.start() for p in posicoes[k + 1:] if p is not None), len(texto))
        trecho = texto[m.end():fim]
        ref_norm = normalizar(it["faixa_referencia_impressa"])
        ok_ref = ref_norm in trecho or compacto(it["faixa_referencia_impressa"]) in compacto(trecho)
        sem_ref = trecho.replace(ref_norm, " ", 1)
        ok_valor = regex_valor(it["valor_impresso"]).search(sem_ref) is not None
        ok_unid = compacto(it["unidade_impressa"]) in compacto(trecho)
        rotulo = f"{did} item {it['ordem']} {it['nome_impresso']!r}"
        a = rel.checar(ok_valor, f"{rotulo}: valor {it['valor_impresso']!r} não está na linha do exame")
        b = rel.checar(ok_unid, f"{rotulo}: unidade {it['unidade_impressa']!r} não está na linha do exame")
        c = rel.checar(ok_ref, f"{rotulo}: faixa de referência não está na linha do exame")
        itens_ok += a and b and c

    # Nenhum exame impresso sem verdade: tira os nomes impressos e procura sinônimos dos demais exames.
    resto = texto
    for it in verdade["itens"]:
        resto = regex_nome(it["nome_impresso"]).sub(" ", resto)
    presentes = {it["exame_id"] for it in verdade["itens"]}
    for exame in catalogo["exames"]:
        if exame["id"] in presentes:
            continue
        for sin in exame["sinonimos"]:
            if len(sin) < 4:
                continue
            rel.checar(regex_nome(sin).search(resto) is None, f"{did}: aparece {sin!r} sem item na verdade")

    # Layout: nada fora da página, nada sobreposto.
    for n, pagina in enumerate(pdf, start=1):
        largura, altura = pagina.rect.width, pagina.rect.height
        palavras = pagina.get_text("words", flags=fitz.TEXT_PRESERVE_WHITESPACE)
        fora = [w[4] for w in palavras if w[0] < -0.5 or w[1] < -0.5 or w[2] > largura + 0.5 or w[3] > altura + 0.5]
        rel.checar(not fora, f"{did} p{n}: texto cortado fora da página: {fora[:5]}")
        sobrepostas = []
        for i in range(len(palavras)):
            a = palavras[i]
            area_a = max((a[2] - a[0]) * (a[3] - a[1]), 1e-6)
            for j in range(i + 1, len(palavras)):
                b = palavras[j]
                if b[1] >= a[3] or a[1] >= b[3] or b[0] >= a[2] or a[0] >= b[2]:
                    continue
                inter = (min(a[2], b[2]) - max(a[0], b[0])) * (min(a[3], b[3]) - max(a[1], b[1]))
                area_b = max((b[2] - b[0]) * (b[3] - b[1]), 1e-6)
                if inter / min(area_a, area_b) > 0.25:
                    sobrepostas.append(f"{a[4]}/{b[4]}")
        rel.checar(not sobrepostas, f"{did} p{n}: palavras sobrepostas: {sobrepostas[:5]}")

    resumo = {"paginas": len(pdf), "itens": len(verdade["itens"]), "itens_ok": itens_ok}
    pdf.close()
    return resumo


def conferir_fontes(rel: Relatorio, saida: Path) -> int:
    """Nenhum travessão ou meia-risca em código, catálogo, modelos, documentação e lote."""
    arquivos = [
        p for p in RAIZ.rglob("*")
        if p.is_file() and p.suffix.lower() in EXTENSOES_FONTE and "__pycache__" not in p.parts
    ]
    for p in arquivos:
        texto = p.read_text(encoding="utf-8", errors="replace")
        achou = TRAVESSOES.search(texto)
        rel.checar(achou is None, f"{p.relative_to(RAIZ)}: contém travessão ou meia-risca")
    return len(arquivos)


# ---------------------------------------------------------------- principal

def main() -> None:
    configurar_console()
    ap = argparse.ArgumentParser(description="Confere a coerência entre fichas, verdade e PDFs de um lote.")
    ap.add_argument("--saida", default="lote_amostra", help="pasta do lote (relativa a esta pasta)")
    args = ap.parse_args()

    saida = resolver_saida(args.saida)
    catalogo = carregar_catalogo()
    labs = carregar_laboratorios()
    geral = Relatorio()
    conferir_catalogo(catalogo, labs, geral)
    n_fontes = conferir_fontes(geral, saida)

    fichas = {p.stem: ler_json(p) for p in sorted((saida / "fichas").glob("*.json"))}
    verdades = sorted((saida / "verdade").glob("*.json"))
    pdfs = {p.stem for p in (saida / "laudos").glob("*.pdf")}
    geral.checar(bool(verdades), "lote sem arquivos de verdade")
    geral.checar(pdfs == {p.stem for p in verdades}, f"PDFs e verdades não casam: {sorted(pdfs ^ {p.stem for p in verdades})}")

    linhas = []
    totais = {"documentos": 0, "paginas": 0, "itens": 0, "itens_ok": 0}
    detalhes = []
    for caminho in verdades:
        verdade = ler_json(caminho)
        doc = verdade["documento"]
        rel = Relatorio()
        conferir_verdade(verdade, fichas[doc["crianca_id"]], catalogo, labs, rel)
        pdf = saida / "laudos" / f"{doc['id']}.pdf"
        resumo = {"paginas": 0, "itens": len(verdade["itens"]), "itens_ok": 0}
        if rel.checar(pdf.exists(), f"{doc['id']}: PDF ausente"):
            resumo = conferir_pdf(verdade, pdf, catalogo, labs, rel)
        situacao = "OK" if not rel.erros else f"FALHOU ({len(rel.erros)})"
        linhas.append(
            f"{doc['id']:18} {doc['laboratorio_id']:9} {resumo['paginas']} pág.  "
            f"{resumo['itens_ok']:2}/{resumo['itens']:2} itens  {rel.verificacoes:4} verificações  {situacao}"
        )
        totais["documentos"] += 1
        totais["paginas"] += resumo["paginas"]
        totais["itens"] += resumo["itens"]
        totais["itens_ok"] += resumo["itens_ok"]
        geral.verificacoes += rel.verificacoes
        geral.erros.extend(rel.erros)
        detalhes.append({"documento": doc["id"], **resumo, "verificacoes": rel.verificacoes, "erros": rel.erros})

    print("Conferência do lote:", saida)
    print("-" * 78)
    for linha in linhas:
        print(linha)
    print("-" * 78)
    print(
        f"Documentos: {totais['documentos']}  Páginas: {totais['paginas']}  "
        f"Itens no PDF conferidos: {totais['itens_ok']} de {totais['itens']}"
    )
    print(f"Arquivos de texto varridos por travessão: {n_fontes}")
    print(f"Verificações: {geral.verificacoes}  Falhas: {len(geral.erros)}")
    if geral.nomes_fora_do_catalogo:
        print(f"Nomes de laboratório com nomes livres que o catálogo não tem como sinônimo: {len(geral.nomes_fora_do_catalogo)}")
    for erro in geral.erros[:40]:
        print("  FALHA:", erro)
    if len(geral.erros) > 40:
        print(f"  ... e mais {len(geral.erros) - 40}")
    escrever_json(saida / "conferencia.json", {
        "totais": totais,
        "verificacoes": geral.verificacoes,
        "falhas": geral.erros,
        "nomes_fora_do_catalogo": geral.nomes_fora_do_catalogo,
        "documentos": detalhes,
    })
    print("RESULTADO:", "PASSOU" if not geral.erros else "FALHOU")
    raise SystemExit(0 if not geral.erros else 1)


if __name__ == "__main__":
    main()
