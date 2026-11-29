"""Conferências por código sobre o que o modelo leu de uma página de laudo.

O modelo de leitura erra de um jeito difícil de ver: lê o número certo e o
atribui ao exame da linha vizinha (troca de linha). Este módulo não corrige a
leitura. Ele decide, item a item, se o valor pode seguir para a curva sem
conferência ou se uma pessoa precisa confirmar antes, e diz por quê.

Não é alerta clínico. Nenhuma destas conferências aparece para o médico como
"valor alterado": elas medem a confiança na LEITURA, e não a saúde da criança
(decisão D78 do cofre, o sistema mostra e nunca indica). Valor fora da faixa
plausível não é apagado: vai para confirmação.

Regras, versão 1, de 19/11/2026. Cada uma pode ser ligada ou desligada:
  nome          do nome lido vale só a primeira linha, sem "Material:" e
                "Método:" (o modelo às vezes cola essa linha no nome). Nome que
                o catálogo não reconhece, ou reconhece em mais de um exame, vai
                para confirmação.
  filtro_valor  número com texto grudado ("4,51 milhões/mm3") vira o número, e o
                texto vira a unidade se ela veio vazia.
  estrutura     título de seção lido como exame, valor sem nome, exame sem valor
                e valor que não é número.
  unidade       unidade lida que o catálogo não conhece para aquele exame.
  faixa         número fora da faixa plausível do exame, na unidade lida.
  contagio      um sinal de troca de linha numa página manda a página inteira
                para confirmação, porque a troca arrasta as linhas vizinhas.

Regras a mais da versão 2, de 21/11/2026 (lista REGRAS_V2). Nasceram do teste em
laudos que a versão 1 nunca tinha visto: ela segurou todos os valores errados,
mas mandou valor certo demais para confirmação.
  unidade_parecida  unidade que só difere de uma unidade do exame por caractere
                    parecido na impressão ("f1" por "fl") é aceita como ela.
  linha_resultado   quando o modelo devolve o nome do exame sem valor e, na linha
                    seguinte, um rótulo "Resultado" com o valor, as duas linhas
                    são juntadas. O valor juntado passa pelas outras regras.
  nome_parecido     nome que difere de um nome do catálogo por uma letra, numa
                    palavra longa e sem número, é aceito como ele. Sigla e palavra
                    curta nunca são corrigidas (TGO e TGP diferem por uma letra).
E uma conferência dos campos do documento: conferir_documento, para a data da coleta.

Uso, por código:
    catalogo = carregar_catalogo()
    itens = conferir_pagina(itens_lidos_da_pagina, catalogo)
    # cada item ganha a chave "conferencia": situacao (aceitar, confirmar ou
    # descartar), motivos, ajustes, exame_id, valor e unidade depois do filtro.

Limites: as faixas e as unidades vêm do catálogo fictício, que não foi validado
por médico nem por laboratório. Os laudos de teste foram gerados a partir do
mesmo catálogo, então aqui nenhuma unidade impressa é desconhecida e nenhum
valor certo cai fora da faixa. Com laudo de verdade, as duas coisas acontecem.
"""
import datetime
import json
import re
import unicodedata

from juntar_nomes import CATALOGO, normaliza
from medir import numero

VERSAO = "1"
REGRAS = ("nome", "filtro_valor", "estrutura", "unidade", "faixa", "contagio")
VERSAO_V2 = "2"
REGRAS_V2 = REGRAS + ("unidade_parecida", "linha_resultado", "nome_parecido")
CAMPOS = ("exame", "valor", "unidade", "referencia")

# Rótulos que alguns modelos de laudo imprimem antes do valor, numa linha só deles.
ROTULOS_DE_VALOR = frozenset({"resultado", "resultados", "valor", "valor encontrado"})
# Só palavra deste tamanho para cima pode ter uma letra corrigida no nome do exame.
PALAVRA_LONGA = 7

# Sinais de que as linhas da página podem ter sido trocadas.
CONTAMINAM = frozenset({"titulo_de_secao_com_valor", "valor_sem_nome", "exame_sem_valor",
                        "unidade_incompativel", "fora_da_faixa_plausivel"})

# Folga nas pontas da faixa plausível, para o arredondamento do valor impresso.
FOLGA = 0.02

# Títulos de seção comuns em laudos. Lista inicial, escrita à mão: um título que
# não esteja aqui cai em "nome não reconhecido" e vai para confirmação do mesmo
# jeito, só não levanta a suspeita sobre a página. Os rótulos de grupo e de
# painel do catálogo entram também (ver carregar_catalogo).
TITULOS_COMUNS = (
    "hemograma", "hemograma completo", "eritrograma", "leucograma", "plaquetograma", "serie vermelha",
    "serie branca", "serie plaquetaria", "hematologia", "bioquimica", "hormonios", "endocrinologia",
    "imunologia", "sorologia", "vitaminas", "vitaminas e minerais", "vitaminas e oligoelementos",
    "perfil lipidico", "lipidograma", "dosagem de medicamentos", "monitoramento terapeutico",
    "urinalise", "urina tipo 1", "exames", "resultado", "resultados",
)


def norm_unidade(texto):
    """Unidade sem diferenças de notação: caixa, acento, micro, expoente e espaço."""
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = t.replace("μ", "u").replace("µ", "u").replace("×", "x")
    return re.sub(r"[\s^.*]", "", t)


def carregar_catalogo(caminho=CATALOGO):
    """Lê o catálogo e monta o que as conferências consultam."""
    bruto = json.load(open(caminho, encoding="utf-8"))
    indice, exames = {}, {}
    for exame in bruto["exames"]:
        for nome in [exame["nome_canonico"], *exame.get("sinonimos", [])]:
            indice.setdefault(normaliza(nome), set()).add(exame["id"])
        unidades = [(norm_unidade(exame["unidade_canonica"]), 1.0, 0.0)]
        for alt in exame.get("unidades_alternativas", []):
            unidades.append((norm_unidade(alt["unidade"]), float(alt.get("fator", 1)), float(alt.get("deslocamento", 0))))
        faixa = exame.get("faixa_plausivel_crianca") or {}
        exames[exame["id"]] = {"unidades": unidades, "min": faixa.get("min"), "max": faixa.get("max")}
    titulos = {normaliza(t) for t in TITULOS_COMUNS}
    titulos |= {normaliza(t) for t in [*bruto.get("grupos", {}).values(), *bruto.get("paineis", {}).values()]}
    titulos -= set(indice)  # um nome que é exame nunca é tratado como título
    return {"versao": bruto.get("versao"), "indice": indice, "exames": exames, "titulos": titulos}


def unidade_parecida(unidade_norm, conhecidas):
    """A unidade conhecida que só difere da lida por caractere parecido na impressão, ou None."""
    def borrar(texto):
        return texto.replace("1", "l").replace("i", "l").replace("0", "o")
    iguais = [c for c in conhecidas if borrar(c) == borrar(unidade_norm)]
    return iguais[0] if len(iguais) == 1 else None


def a_uma_letra(a, b):
    """As duas palavras diferem por uma letra trocada, a mais, a menos ou por duas vizinhas invertidas?"""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        dif = [i for i in range(len(a)) if a[i] != b[i]]
        return len(dif) == 1 or (len(dif) == 2 and dif[1] == dif[0] + 1 and a[dif[0]] == b[dif[1]] and a[dif[1]] == b[dif[0]])
    menor, maior = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(menor) and menor[i] == maior[i]:
        i += 1
    return menor[i:] == maior[i + 1:]


def nome_parecido(nome_norm, indice):
    """O exame do catálogo cujo nome difere do lido por uma letra, numa palavra longa e sem número, ou None.

    As outras palavras do nome têm de ser iguais. Se mais de um exame servir, não corrige.
    """
    palavras, ids = nome_norm.split(), set()
    for chave, exames in indice.items():
        outras = chave.split()
        if len(outras) != len(palavras):
            continue
        dif = [(p, o) for p, o in zip(palavras, outras) if p != o]
        if len(dif) != 1:
            continue
        p, o = dif[0]
        if min(len(p), len(o)) >= PALAVRA_LONGA and not any(ch.isdigit() for ch in p + o) and a_uma_letra(p, o):
            ids |= exames
    return next(iter(ids)) if len(ids) == 1 else None


def limpar_nome(nome):
    """Só a primeira linha do nome, sem o trecho de material e método que às vezes vem colado."""
    return re.split(r"[\r\n]|\s+Material\s*:|\s+M[ée]todo\s*:", str(nome or "").strip(), maxsplit=1)[0].strip()


def separar_valor(valor):
    """Separa o número do texto que veio junto. Devolve (número em texto ou None, resto)."""
    t = str(valor if valor is not None else "").strip()
    m = re.match(r"^([<>]?\s*-?\d[\d.,]*)\s*(.*)$", t)
    if not m:
        return None, t
    num = m.group(1).replace(" ", "").rstrip(".,")
    if numero(num) is None:
        return None, t
    return num, m.group(2).strip()


def eh_titulo(nome, cat):
    """O nome lido é um título de seção? Ignora o que vem depois de parêntese ou dois-pontos."""
    return normaliza(re.sub(r"[(\[:].*", "", str(nome or ""))) in cat["titulos"]


def dentro_da_faixa(valor, exame, unidade_norm):
    """O valor é plausível para o exame? Sem unidade conhecida, basta ser plausível em alguma."""
    if exame["min"] is None or exame["max"] is None:
        return True
    candidatas = [u for u in exame["unidades"] if u[0] == unidade_norm] or exame["unidades"]
    minimo, maximo = exame["min"] * (1 - FOLGA), exame["max"] * (1 + FOLGA)
    return any(minimo <= valor * fator + deslocamento <= maximo for _, fator, deslocamento in candidatas)


def conferir_item(item, cat, regras=REGRAS):
    """Confere um item lido, sem olhar os vizinhos. Devolve o item com a chave "conferencia"."""
    nome = str(item.get("exame") or "").strip()
    motivos, ajustes = [], []
    if "nome" in regras and limpar_nome(nome) != nome:
        nome = limpar_nome(nome)
        ajustes.append("nome_limpo")
    bruto = item.get("valor")
    tem_valor = bruto is not None and str(bruto).strip() != ""
    valor = str(bruto).strip() if tem_valor else None
    unidade = item.get("unidade")

    num, resto = separar_valor(valor) if tem_valor else (None, "")
    if num is not None and resto:
        if "filtro_valor" in regras and not resto[0].isdigit():
            valor = num
            ajustes.append("texto_separado_do_valor")
            if not str(unidade or "").strip():
                unidade = resto
                ajustes.append("unidade_veio_do_valor")
        else:
            num = None  # sobrou texto junto: não é um número limpo

    ids = cat["indice"].get(normaliza(nome)) if nome else None
    if not ids and nome and "nome_parecido" in regras:
        parecido = nome_parecido(normaliza(nome), cat["indice"])
        if parecido:
            ids = {parecido}
            ajustes.append("nome_corrigido_por_uma_letra")
    exame_id = next(iter(ids)) if ids and len(ids) == 1 else None
    titulo = "estrutura" in regras and bool(nome) and not ids and eh_titulo(nome, cat)

    def saida(situacao):
        return {**item, "conferencia": {"situacao": situacao, "motivos": motivos, "ajustes": ajustes,
                                        "exame_id": exame_id, "nome": nome, "valor": valor, "unidade": unidade}}

    if "estrutura" in regras:
        if not nome and not tem_valor:
            motivos.append("vazio")
            return saida("descartar")
        if titulo and not tem_valor:
            motivos.append("titulo_de_secao")
            return saida("descartar")
        if titulo:
            motivos.append("titulo_de_secao_com_valor")
        elif not nome:
            motivos.append("valor_sem_nome")
        elif not tem_valor:
            motivos.append("exame_sem_valor")
        elif num is None and exame_id:
            motivos.append("valor_nao_numerico")

    if "nome" in regras and nome and not titulo:
        if not ids:
            motivos.append("nome_nao_reconhecido")
        elif len(ids) > 1:
            motivos.append("nome_ambiguo")

    if exame_id and num is not None:
        exame = cat["exames"][exame_id]
        u = norm_unidade(unidade)
        conhecidas = {x[0] for x in exame["unidades"]}
        if "unidade" in regras and u and u not in conhecidas:
            parecida = unidade_parecida(u, conhecidas) if "unidade_parecida" in regras else None
            if parecida:
                u = parecida
                ajustes.append("unidade_corrigida_por_caractere_parecido")
            else:
                motivos.append("unidade_incompativel")
        if "faixa" in regras and not dentro_da_faixa(numero(num), exame, u):
            motivos.append("fora_da_faixa_plausivel")

    return saida("confirmar" if motivos else "aceitar")


def tem_valor(item):
    return item.get("valor") is not None and str(item.get("valor")).strip() != ""


def eh_rotulo_de_valor(nome):
    return normaliza(nome) in ROTULOS_DE_VALOR


def juntar_linhas_de_resultado(itens, cat):
    """Junta o exame sem valor com a linha "Resultado" que vem logo depois dele.

    Devolve a lista de pares (item, papel): papel "juntou" para o exame que
    recebeu o valor, "juntada" para a linha de resultado e None para o resto.
    """
    saida = []
    for item in itens:
        anterior, papel = saida[-1] if saida else (None, None)
        if (anterior is not None and papel is None and eh_rotulo_de_valor(item.get("exame")) and tem_valor(item)
                and str(anterior.get("exame") or "").strip() and not tem_valor(anterior)
                and not eh_rotulo_de_valor(anterior.get("exame")) and not eh_titulo(limpar_nome(anterior.get("exame")), cat)):
            saida[-1] = ({**anterior, "valor": item.get("valor"), "unidade": item.get("unidade") or anterior.get("unidade"),
                          "referencia": item.get("referencia") or anterior.get("referencia")}, "juntou")
            saida.append((item, "juntada"))
        else:
            saida.append((item, None))
    return saida


def conferir_pagina(itens, cat, regras=REGRAS):
    """Confere os itens lidos de uma página. Aceita item como dicionário ou como lista enxuta."""
    lidos = []
    for item in itens or []:
        if isinstance(item, list):
            item = dict(zip(CAMPOS, item + [None] * 4))
        if isinstance(item, dict):
            lidos.append(item)
    pares = juntar_linhas_de_resultado(lidos, cat) if "linha_resultado" in regras else [(i, None) for i in lidos]
    conferidos = []
    for item, papel in pares:
        if papel == "juntada":
            conferidos.append({**item, "conferencia": {"situacao": "descartar", "motivos": ["linha_de_resultado_juntada"], "ajustes": [],
                                                       "exame_id": None, "nome": str(item.get("exame") or "").strip(),
                                                       "valor": None, "unidade": None}})
            continue
        conferido = conferir_item(item, cat, regras)
        if papel == "juntou":
            conferido["conferencia"]["ajustes"].append("valor_veio_da_linha_resultado")
        conferidos.append(conferido)
    if "contagio" in regras and any(CONTAMINAM & set(i["conferencia"]["motivos"]) for i in conferidos):
        for i in conferidos:
            c = i["conferencia"]
            if c["situacao"] == "aceitar":
                c["situacao"] = "confirmar"
                c["motivos"].append("pagina_suspeita")
    return conferidos


def data_padrao(texto):
    """Devolve (data no padrão AAAA-MM-DD, ajuste). Data vazia dá (None, None); data que não existe dá ("invalida", None)."""
    t = str(texto or "").strip()
    if not t:
        return None, None
    ajuste = None
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ].*)?", t)
    if m:
        ano, mes, dia = (int(x) for x in m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?:\s.*)?", t)
        if not m:
            return "invalida", None
        dia, mes, ano = (int(x) for x in m.groups())
        ajuste = "data_normalizada"
    try:
        return datetime.date(ano, mes, dia).isoformat(), ajuste
    except ValueError:
        return "invalida", None


def conferir_documento(paginas):
    """Confere os campos do documento lidos em cada página. Por enquanto, a data da coleta.

    A data é o eixo da curva: valor certo na data errada é erro que ninguém vê. O
    que dá para conferir sem ler de novo: o formato, se a data existe e se todas as
    páginas do mesmo laudo dizem a mesma data. Laudo de uma página só com a data
    lida errada passa por aqui sem aviso.
    """
    datas, ajustes = [], []
    for pagina in paginas or []:
        valor, ajuste = data_padrao((pagina or {}).get("data_coleta"))
        if valor == "invalida":
            return {"data_coleta": {"valor": None, "situacao": "confirmar", "motivos": ["data_invalida"], "ajustes": []}}
        if valor is None:
            continue
        datas.append(valor)
        if ajuste and ajuste not in ajustes:
            ajustes.append(ajuste)
    if not datas:
        return {"data_coleta": {"valor": None, "situacao": "confirmar", "motivos": ["sem_data_de_coleta"], "ajustes": []}}
    if len(set(datas)) > 1:
        return {"data_coleta": {"valor": datas[0], "situacao": "confirmar", "motivos": ["data_diferente_entre_paginas"], "ajustes": ajustes}}
    return {"data_coleta": {"valor": datas[0], "situacao": "aceitar", "motivos": [], "ajustes": ajustes}}
