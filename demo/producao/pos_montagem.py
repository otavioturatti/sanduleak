"""Camada técnica da página do projeto, aplicada depois da montagem e antes de publicar.

uso: python -X utf8 demo/producao/pos_montagem.py <pasta do site> [--originais <pasta>] [--como-testar <pasta>]

O que faz, sem tocar no texto visível:
  1. troca o pedido de "noindex" (e o comentário que o explica) pela liberação para os buscadores;
  2. põe no <head> os dados estruturados (JSON-LD), tirados do texto da própria página;
  3. adianta as duas fontes com <link rel="preload"> estático e tira o trecho de script que fazia o mesmo;
  4. gera robots.txt, sitemap.xml, llms.txt, llms-full.txt e a versão em Markdown de cada página;
     com o roteiro em como-testar/ (pt.md, en.md, es.md, ao lado deste arquivo) gera também as páginas
     "como testar" nas três línguas, e com demonstracao/rotas.json dentro do site põe a demonstração
     guiada no sitemap e no llms.txt. No llms.txt entram inteiras as duas primeiras partes do roteiro.
     Esses dois insumos são opcionais: sem eles o script faz o resto e avisa no resumo;
  5. tira comentários e recuos do HTML e do CSS embutido (o script da página fica como está);
  6. reduz as fontes aos caracteres que as páginas usam e marca cada arquivo de assets/ com ?v=<resumo>,
     para o servidor poder guardar em cache por um ano sem risco de servir arquivo velho.

Pode rodar quantas vezes for: o resultado é o mesmo. A fonte original fica guardada fora da pasta do
site (por padrão em fontes-originais/, ao lado deste arquivo), e a redução sempre parte dela.
Só usa a biblioteca padrão, mais fontTools e brotli na parte das fontes.
"""
import argparse
import gzip
import hashlib
import html
import json
import re
import shutil
import sys
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from xml.sax.saxutils import escape as xml_escape

DOMINIO = "https://sanduleak.org"
REPOSITORIO = "https://github.com/otavioturatti/sanduleak"
LOGO = DOMINIO + "/icone-app-512.png"

PRINCIPAIS = ["index.html", "en/index.html", "es/index.html"]
PRIVACIDADE = ["privacidade.html", "en/privacy.html", "es/privacidad.html"]

MARCA_FONTE = "subconjunto pos_montagem"
ROBOTS_NOVO = '<meta name="robots" content="index, follow, max-snippet:-1, max-image-preview:large">'
MARCA_CEDO = ("<!-- pos_montagem: fontes e Markdown -->", "<!-- pos_montagem: fim das fontes -->")
MARCA_DADOS = ("<!-- pos_montagem: dados estruturados -->", "<!-- pos_montagem: fim dos dados -->")

ROBOS = ["Googlebot", "Bingbot", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-User",
         "Claude-SearchBot", "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot-Extended",
         "CCBot", "FirecrawlAgent"]

# Rótulos dos arquivos para modelos de linguagem. O resto do texto sai das páginas.
ROTULOS = {
    "pt": {"docs": "Documentos", "linguas": "Outros idiomas", "opcional": "Opcional", "completo": "Texto completo da página"},
    "en": {"docs": "Docs", "linguas": "Other languages", "opcional": "Optional", "completo": "Full text of the page"},
    "es": {"docs": "Documentos", "linguas": "Otros idiomas", "opcional": "Opcional", "completo": "Texto completo de la página"},
}
NOME_LINGUA = {"pt-BR": "Português", "pt": "Português", "en": "English", "es": "Español"}

# Recursos OpenType que o navegador aplica sem ninguém pedir. Os que o CSS pede entram pela varredura.
RECURSOS_PADRAO = ["calt", "ccmp", "clig", "curs", "kern", "liga", "locl", "mark", "mkmk", "rclt", "rlig", "rvrn"]
RECURSOS_DO_CSS = {
    "tabular-nums": "tnum", "proportional-nums": "pnum", "lining-nums": "lnum", "oldstyle-nums": "onum",
    "slashed-zero": "zero", "ordinal": "ordn", "diagonal-fractions": "frac", "stacked-fractions": "afrc",
    "small-caps": "smcp", "all-small-caps": "c2sc", "super": "sups", "sub": "subs",
}


def n(valor):
    """Número com ponto de milhar."""
    return f"{valor:,}".replace(",", ".")


def falha(mensagem):
    sys.exit("pos_montagem: " + mensagem)


# --------------------------------------------------------------------------------------------------
# Leitura do HTML: uma árvore simples, só para extrair texto. As trocas são feitas no texto do arquivo.
# --------------------------------------------------------------------------------------------------

VAZIOS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
BLOCOS = {"address", "article", "aside", "blockquote", "body", "dd", "details", "div", "dl", "dt", "fieldset",
          "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li",
          "main", "nav", "ol", "p", "section", "summary", "table", "tbody", "thead", "tr", "ul"}
FORA = {"script", "style", "svg", "noscript", "template", "head", "nav", "input", "select", "textarea"}


class No:
    __slots__ = ("tag", "attrs", "filhos", "pai")

    def __init__(self, tag, attrs=None, pai=None):
        self.tag, self.attrs, self.filhos, self.pai = tag, dict(attrs or {}), [], pai

    def classes(self):
        return (self.attrs.get("class") or "").split()

    def todos(self, tag=None):
        for f in self.filhos:
            if isinstance(f, No):
                if tag is None or f.tag == tag:
                    yield f
                yield from f.todos(tag)

    def primeiro(self, tag):
        return next(self.todos(tag), None)


class Leitor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.raiz = No("#raiz")
        self.atual = self.raiz

    def handle_starttag(self, tag, attrs):
        no = No(tag, attrs, self.atual)
        self.atual.filhos.append(no)
        if tag not in VAZIOS:
            self.atual = no

    def handle_startendtag(self, tag, attrs):
        self.atual.filhos.append(No(tag, attrs, self.atual))

    def handle_endtag(self, tag):
        no = self.atual
        while no is not None and no.tag != tag:
            no = no.pai
        if no is not None and no.pai is not None:
            self.atual = no.pai

    def handle_data(self, dados):
        self.atual.filhos.append(dados)


def ler_arvore(texto):
    leitor = Leitor()
    leitor.feed(texto)
    leitor.close()
    return leitor.raiz


def escondido(no):
    return no.tag in FORA or no.attrs.get("aria-hidden") == "true" or "idioma" in no.classes()


def limpo(texto):
    return re.sub(r"\s+", " ", texto).strip()


def texto_puro(no):
    """O texto de um elemento, sem marcação, pulando o que não é lido."""
    if isinstance(no, str):
        return no
    if escondido(no):
        return ""
    if no.tag == "br":
        return " "
    return "".join(texto_puro(f) for f in no.filhos)


def tem_bloco(no):
    for f in no.filhos:
        if isinstance(f, No) and not escondido(f) and (f.tag in BLOCOS or tem_bloco(f)):
            return True
    return False


def em_linha(no, base):
    """Texto de um trecho em Markdown: negrito, ênfase e links."""
    if isinstance(no, str):
        return no
    if escondido(no):
        return ""
    if no.tag == "br":
        return " "
    dentro = "".join(em_linha(f, base) for f in no.filhos)
    miolo = limpo(dentro)
    if not miolo:
        return dentro
    antes = " " if dentro[:1].isspace() else ""
    depois = " " if dentro[-1:].isspace() else ""
    if no.tag == "a" and no.attrs.get("href"):
        return f"{antes}[{miolo}]({urljoin(base, no.attrs['href'])}){depois}"
    if no.tag in ("b", "strong"):
        return f"{antes}**{miolo}**{depois}"
    if no.tag in ("em", "i"):
        return f"{antes}*{miolo}*{depois}"
    return dentro


def para_markdown(raiz, base):
    """A página em Markdown: títulos, parágrafos, listas, perguntas e respostas."""
    saida = []

    def solta(texto, prefixo=""):
        texto = limpo(texto)
        if texto:
            saida.append(prefixo + texto)

    def anda(no, nivel_lista=False):
        corrido = []

        def despeja():
            if corrido:
                solta("".join(corrido), "- " if nivel_lista else "")
                corrido.clear()

        for f in no.filhos:
            if isinstance(f, str):
                corrido.append(f)
                continue
            if escondido(f):
                continue
            if f.attrs.get("role") == "img":
                despeja()
                solta(f.attrs.get("aria-label", ""), "*")
                if saida and saida[-1].startswith("*") and not saida[-1].endswith("*"):
                    saida[-1] += "*"
                continue
            if re.fullmatch(r"h[1-6]", f.tag):
                despeja()
                solta("".join(em_linha(x, base) for x in f.filhos), "#" * int(f.tag[1]) + " ")
            elif f.tag == "summary":
                despeja()
                solta(texto_puro(f), "### ")
            elif f.tag == "li":
                despeja()
                if tem_bloco(f):
                    anda(f)
                else:
                    solta("".join(em_linha(x, base) for x in f.filhos), "- ")
            elif f.tag == "tr":
                despeja()
                celulas = [limpo(texto_puro(c)) for c in f.filhos if isinstance(c, No) and c.tag in ("td", "th")]
                solta(" | ".join(celulas))
            elif f.tag in BLOCOS or tem_bloco(f):
                despeja()
                anda(f)
            else:
                corrido.append(em_linha(f, base))
        despeja()

    for alvo in ("main", "footer"):
        for no in raiz.todos(alvo):
            anda(no)

    # itens de lista seguidos ficam juntos; o resto é separado por linha em branco
    linhas = []
    for i, bloco in enumerate(saida):
        if i and not (bloco.startswith("- ") and saida[i - 1].startswith("- ")):
            linhas.append("")
        linhas.append(bloco)
    return "\n".join(linhas) + "\n"


# --------------------------------------------------------------------------------------------------
# O que se sabe de cada página
# --------------------------------------------------------------------------------------------------

class Pagina:
    def __init__(self, site, relativo):
        self.relativo = relativo
        self.caminho = site / relativo
        if not self.caminho.is_file():
            falha(f"não achei {relativo} em {site}")
        self.texto = self.caminho.read_text(encoding="utf-8")
        self.original = self.texto
        self.mudancas = []
        self.atualiza()

    def atualiza(self):
        t = self.texto
        self.lingua = self.busca(r'<html[^>]*\blang="([^"]+)"', "o atributo lang")
        self.titulo = html.unescape(self.busca(r"<title>(.*?)</title>", "o <title>"))
        self.canonico = self.busca(r'<link rel="canonical" href="([^"]+)"', "o link canônico")
        m = re.search(r'<meta name="description" content="([^"]*)"', t)
        self.descricao = html.unescape(m.group(1)) if m else ""
        m = re.search(r'<meta property="og:site_name" content="([^"]*)"', t)
        self.nome = html.unescape(m.group(1)) if m else "Sanduleak"
        self.alternativas = [(a, b) for a, b in re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)"', t)]
        self.arvore = ler_arvore(t)

    def busca(self, padrao, o_que):
        m = re.search(padrao, self.texto, re.S)
        if not m:
            falha(f"{self.relativo}: não achei {o_que}")
        return m.group(1).strip()

    def idioma(self):
        return self.lingua.split("-")[0].lower()

    def perguntas(self):
        pares = []
        for no in self.arvore.todos():
            if "faq" in no.classes():
                for d in no.todos("details"):
                    resumo = d.primeiro("summary")
                    if resumo is None:
                        continue
                    resposta = limpo(" ".join(texto_puro(f) for f in d.filhos if f is not resumo))
                    pergunta = limpo(texto_puro(resumo))
                    if pergunta and resposta:
                        pares.append((pergunta, resposta))
        return pares


# --------------------------------------------------------------------------------------------------
# Passos sobre o HTML
# --------------------------------------------------------------------------------------------------

def libera_buscadores(p):
    padrao = re.compile(r'(?:<!--(?:(?!-->).)*-->[ \t]*\r?\n?[ \t]*)?<meta\s+name="robots"\s+content="[^"]*noindex[^"]*"\s*/?>', re.S)
    novo, n = padrao.subn(ROBOTS_NOVO, p.texto, count=1)
    if n:
        p.texto = novo
        p.mudancas.append("noindex trocado por index, follow")
    elif ROBOTS_NOVO not in p.texto:
        falha(f'{p.relativo}: não achei <meta name="robots" content="noindex"> nem a linha nova')
    if re.search(r'<meta\s+name="robots"[^>]*noindex', p.texto):
        falha(f"{p.relativo}: sobrou um noindex")


def enxuga(p):
    """Tira comentários e recuos do HTML e do CSS embutido. O script da página fica como está."""
    partes = re.split(r"(<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>)", p.texto, flags=re.S)
    saida = []
    for parte in partes:
        if parte.startswith("<script"):
            saida.append(parte)
            continue
        if parte.startswith("<style"):
            parte = re.sub(r"/\*.*?\*/", "", parte, flags=re.S)
        else:
            parte = re.sub(r"<!--(?!\s*pos_montagem).*?-->", "", parte, flags=re.S)
        parte = re.sub(r"[ \t]*\n[ \t]+", "\n", parte)
        saida.append(re.sub(r"\n{2,}", "\n", parte))
    novo = "".join(saida)
    if novo != p.texto:
        p.mudancas.append(f"comentários e recuos retirados do HTML e do CSS ({n(len(p.texto) - len(novo))} caracteres)")
        p.texto = novo


# Etiquetas que um conversor de HTML para texto já separa por conta própria.
SEPARAM = {"address", "article", "aside", "blockquote", "body", "br", "button", "dd", "details", "div", "dl", "dt",
           "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr",
           "li", "main", "nav", "ol", "option", "p", "pre", "script", "section", "style", "summary", "table", "tbody",
           "td", "th", "thead", "tr", "ul"}
PEDACO = re.compile(r"<!--.*?-->|<(script|style|svg|pre|textarea)\b[^>]*>.*?</\1>|<[^>]+>|[^<]+", re.S)


def separa_colados(p):
    """Põe uma quebra de linha onde dois textos vizinhos ficam colados, como em </b><small> ou </span>texto.

    Na tela nada muda onde os vizinhos são itens de um flex, de uma grade ou blocos, que é o caso das
    ilustrações de tela. Para quem lê só o texto (conversor para Markdown, leitor de tela, buscador),
    os rótulos deixam de sair emendados. Rodar de novo não acrescenta nada."""
    t = p.texto
    cortes, ultimo, etiquetas, espaco, abre = [], "", 0, True, None
    for m in PEDACO.finditer(t, max(t.find("<body"), 0)):
        pedaco = m.group(0)
        if pedaco.startswith("<!--"):
            continue
        if pedaco.startswith("<"):
            nome = re.match(r"</?\s*([a-zA-Z0-9]+)", pedaco)
            if nome and nome.group(1).lower() in SEPARAM:
                espaco = True
            etiquetas += 1
            if abre is None and not pedaco.startswith("</"):
                abre = m.start()
            continue
        if not pedaco.strip():
            espaco = True
            continue
        colado = ultimo and etiquetas and not espaco and not pedaco[0].isspace()
        # sinal sozinho (o ponto de interrogação de abertura do espanhol, por exemplo) fica junto da palavra
        letras = any(c.isalnum() for c in ultimo) and any(c.isalnum() for c in pedaco)
        if colado and letras and ultimo[-1] not in "([{«“‘¿¡" and pedaco[0] not in ".,;:!?)]}%»”’":
            cortes.append(abre if abre is not None else m.start())
        ultimo, etiquetas, abre, espaco = pedaco.strip(), 0, None, pedaco[-1].isspace()
    if cortes:
        for onde in reversed(cortes):
            t = t[:onde] + "\n" + t[onde:]
        p.texto = t
        p.mudancas.append(f"{len(cortes)} textos vizinhos separados por quebra de linha")


def tira_bloco(texto, marca):
    return re.sub(r"[ \t]*" + re.escape(marca[0]) + r".*?" + re.escape(marca[1]) + r"\r?\n?", "", texto, flags=re.S)


def tira_script_das_fontes(p):
    """O script que criava os <link rel="preload"> sai: o link estático faz o mesmo, sem esperar o script."""
    padrao = re.compile(
        r"/\* Adianta as duas fontes(?:(?!\*/).)*\*/\s*"
        r"if \(/\^https\?:\$/\.test\(location\.protocol\)\) \{\s*"
        r"\[[^\]]*\]\.forEach\(function \(arquivo\) \{(?:(?!\}\);).)*\}\);\s*\}\s*\n", re.S)
    novo, n = padrao.subn("", p.texto, count=1)
    if n:
        p.texto = novo
        p.mudancas.append("script que adiantava as fontes retirado")
    elif re.search(r"rel\s*=\s*'preload'", p.texto):
        print(f"  aviso: {p.relativo} tem um script de preload que não reconheci; ficou como estava "
              "(o navegador não baixa a fonte duas vezes, o pedido é o mesmo)")


def marca_assets(p, resumos):
    """Põe ?v=<resumo> em cada referência a assets/, para o cache longo nunca servir arquivo velho."""
    pasta = p.caminho.parent

    def troca(m):
        caminho = (pasta / m.group(1)).resolve()
        resumo = resumos.get(caminho)
        if resumo is None:
            return m.group(0)
        return f"{m.group(1)}?v={resumo}"

    novo = re.sub(r"((?:\.\./)*assets/[A-Za-z0-9_./-]+\.[a-z0-9]+)(?:\?v=[0-9a-f]{8})?", troca, p.texto)
    if novo != p.texto:
        p.texto = novo


def fontes_da_pagina(p):
    achadas = []
    for m in re.finditer(r"@font-face\s*\{[^}]*\}", p.texto):
        u = re.search(r"url\(\s*['\"]?([^'\")]+\.woff2[^'\")]*)['\"]?\s*\)", m.group(0))
        if u and u.group(1) not in achadas:
            achadas.append(u.group(1))
    return achadas


def dados_estruturados(p, principal):
    org = {"@type": "Organization", "@id": DOMINIO + "/#organizacao", "name": p.nome, "url": DOMINIO + "/",
           "logo": LOGO, "sameAs": [REPOSITORIO]}
    sitio = {"@type": "WebSite", "@id": DOMINIO + "/#site", "name": p.nome, "url": DOMINIO + "/",
             "inLanguage": p.lingua, "publisher": {"@id": org["@id"]}}
    pagina = {"@type": "WebPage", "@id": p.canonico + "#pagina", "url": p.canonico, "name": p.titulo,
              "inLanguage": p.lingua, "isPartOf": {"@id": sitio["@id"]}}
    if p.descricao:
        pagina["description"] = p.descricao
    grafo = [org, sitio, pagina]
    if principal:
        if not p.descricao:
            falha(f"{p.relativo}: não achei a meta description")
        app = {"@type": "SoftwareApplication", "@id": p.canonico + "#aplicativo", "name": p.nome,
               "applicationCategory": "HealthApplication", "operatingSystem": "Web",
               "description": p.descricao, "url": p.canonico, "inLanguage": p.lingua,
               "publisher": {"@id": org["@id"]}}
        pagina["about"] = {"@id": app["@id"]}
        grafo.append(app)
        perguntas = p.perguntas()
        if not perguntas:
            falha(f"{p.relativo}: não achei perguntas em .faq details")
        grafo.append({"@type": "FAQPage", "@id": p.canonico + "#perguntas", "inLanguage": p.lingua,
                      "isPartOf": {"@id": pagina["@id"]},
                      "mainEntity": [{"@type": "Question", "name": q,
                                      "acceptedAnswer": {"@type": "Answer", "text": r}} for q, r in perguntas]})
    texto = json.dumps({"@context": "https://schema.org", "@graph": grafo}, ensure_ascii=False, separators=(",", ":"))
    return texto.replace("</", "<\\/")


def injeta(p, principal, tem_markdown):
    p.texto = tira_bloco(tira_bloco(p.texto, MARCA_CEDO), MARCA_DADOS)
    linhas = [MARCA_CEDO[0]]
    for fonte in fontes_da_pagina(p):
        linhas.append(f'<link rel="preload" as="font" type="font/woff2" href="{fonte}" crossorigin>')
    if tem_markdown:
        linhas.append(f'<link rel="alternate" type="text/markdown" href="{Path(p.relativo).with_suffix(".md").name}">')
    linhas.append(MARCA_CEDO[1])
    if ROBOTS_NOVO not in p.texto:
        falha(f"{p.relativo}: perdi a linha dos buscadores")
    p.texto = p.texto.replace(ROBOTS_NOVO, ROBOTS_NOVO + "\n" + "\n".join(linhas), 1)
    p.texto = re.sub(re.escape(MARCA_CEDO[1]) + r"\n\n+", MARCA_CEDO[1] + "\n\n", p.texto, count=1)

    dados = "\n".join([MARCA_DADOS[0], '<script type="application/ld+json">' + dados_estruturados(p, principal) + "</script>",
                       MARCA_DADOS[1]]) + "\n"
    # Os dados estruturados vão no começo do <head>, antes do CSS embutido: um coletor que corta o HTML
    # por tamanho ainda os encontra.
    if p.texto.count(MARCA_CEDO[1] + "\n") != 1:
        falha(f"{p.relativo}: perdi o bloco do começo do <head>")
    p.texto = p.texto.replace(MARCA_CEDO[1] + "\n", MARCA_CEDO[1] + "\n" + dados, 1)
    # O texto alternativo da imagem de compartilhamento descreve a página, em vez de repetir só o nome.
    titulo = re.search(r"<title>(.*?)</title>", p.texto, re.S)
    if titulo:
        p.texto = re.sub(r'(<meta property="og:image:alt" content=")[^"]*(">)',
                         lambda m: m.group(1) + titulo.group(1).strip().replace('"', "&quot;") + m.group(2), p.texto, count=1)
    p.mudancas.append("preload das fontes, link para o Markdown e JSON-LD no começo do <head>")


# --------------------------------------------------------------------------------------------------
# Fontes
# --------------------------------------------------------------------------------------------------

def sha(dados, n=None):
    h = hashlib.sha256(dados).hexdigest()
    return h[:n] if n else h


def caracteres_usados(paginas, outros=()):
    """Tudo o que aparece no código das páginas, mais as faixas latinas e a pontuação geral."""
    usados = set()
    for bruto in [p.texto for p in paginas] + list(outros):
        usados.update(bruto)
        usados.update(html.unescape(bruto))
        for m in re.finditer(r"\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})|\\([0-9a-fA-F]{2,6})", bruto):
            try:
                usados.add(chr(int(next(g for g in m.groups() if g), 16)))
            except (ValueError, OverflowError):
                pass
    for c in list(usados):
        usados.update(c.upper())
        usados.update(c.lower())
    pontos = {ord(c) for c in usados}
    for inicio, fim in ((0x20, 0x7E), (0xA0, 0xFF), (0x100, 0x17F), (0x2000, 0x206F)):
        pontos.update(range(inicio, fim + 1))
    pontos.update((0x20AC, 0x2122, 0x2212, 0x2190, 0x2191, 0x2192, 0x2193, 0x2022, 0xFEFF))
    return {c for c in pontos if c >= 0x20}


def recursos_pedidos(paginas):
    pedidos = set(RECURSOS_PADRAO)
    for p in paginas:
        for m in re.finditer(r"font-variant(?:-[a-z]+)?\s*:\s*([^;}]+)", p.texto):
            for palavra in m.group(1).split():
                if palavra in RECURSOS_DO_CSS:
                    pedidos.add(RECURSOS_DO_CSS[palavra])
        for m in re.finditer(r"font-feature-settings\s*:\s*([^;}]+)", p.texto):
            pedidos.update(re.findall(r"['\"]([A-Za-z0-9]{4})['\"]", m.group(1)))
    return sorted(pedidos)


def reduz(dados, pontos, recursos):
    """Subconjunto da fonte, mantendo os eixos variáveis. Mesma entrada, mesma saída."""
    from io import BytesIO
    from fontTools import subset
    from fontTools.ttLib import TTFont

    opcoes = subset.Options()
    opcoes.layout_features = recursos
    opcoes.flavor = "woff2"
    opcoes.notdef_outline = True
    opcoes.name_IDs = ["*"]
    opcoes.name_languages = ["*"]
    fonte = TTFont(BytesIO(dados), recalcTimestamp=False)
    cmap = set(fonte.getBestCmap())
    quero = sorted(pontos & cmap)
    redutor = subset.Subsetter(opcoes)
    redutor.populate(unicodes=quero)
    redutor.subset(fonte)
    # a marca no nome de versão diz, nas próximas vezes, que este arquivo já é a redução
    versao = fonte["name"].getDebugName(5) or ""
    fonte["name"].setName((versao + "; " + MARCA_FONTE).lstrip("; "), 5, 3, 1, 0x409)
    fonte.flavor = "woff2"
    saida = BytesIO()
    fonte.save(saida)
    return saida.getvalue(), len(quero), fonte["maxp"].numGlyphs


def ja_reduzida(dados):
    from io import BytesIO
    from fontTools.ttLib import TTFont
    nomes = TTFont(BytesIO(dados), lazy=True)["name"].names
    return any(r.nameID == 5 and MARCA_FONTE in r.toUnicode() for r in nomes)


def trata_fontes(site, paginas, guarda, outros=()):
    pasta = site / "assets" / "fontes"
    if not pasta.is_dir():
        falha(f"não achei {pasta}")
    pontos = caracteres_usados(paginas, outros)
    recursos = recursos_pedidos(paginas)
    relato = []
    for arq in sorted(pasta.glob("*.woff2")):
        atual = arq.read_bytes()
        copia = guarda / arq.name
        try:
            reduzida_antes = ja_reduzida(atual)
        except ImportError as e:
            falha(f"a redução das fontes precisa de fontTools e brotli ({e})")
        if reduzida_antes:
            # o que está no site é a redução feita antes: a original é a cópia guardada
            if not copia.is_file():
                falha(f"{arq.name} já está reduzida e a original não está em {guarda}. "
                      "Traga a original de volta (git checkout do arquivo) e rode de novo.")
            origem = copia.read_bytes()
        else:
            # o que está no site é a original (primeira vez, ou alguém trouxe uma fonte nova)
            origem = atual
            if not copia.is_file() or copia.read_bytes() != origem:
                guarda.mkdir(parents=True, exist_ok=True)
                copia.write_bytes(origem)
        try:
            reduzida, n_pontos, n_glifos = reduz(origem, pontos, recursos)
        except ImportError as e:
            falha(f"a redução das fontes precisa de fontTools e brotli ({e})")
        if len(reduzida) < len(origem) * 0.9:
            escolhida = reduzida
            nota = f"{n(len(origem))} -> {n(len(reduzida))} bytes ({n_pontos} caracteres, {n_glifos} glifos)"
        else:
            escolhida = origem
            nota = f"mantida inteira, {n(len(origem))} bytes (a redução ganharia menos de 10%)"
        if escolhida != atual:
            arq.write_bytes(escolhida)
        relato.append(f"assets/fontes/{arq.name}: {nota}")
    return relato, recursos


# --------------------------------------------------------------------------------------------------
# Arquivos novos
# --------------------------------------------------------------------------------------------------

def escreve(caminho, texto, relato, site):
    dados = texto.encode("utf-8")
    antes = caminho.read_bytes() if caminho.is_file() else None
    if antes != dados:
        caminho.write_bytes(dados)
    estado = "igual" if antes == dados else ("atualizado" if antes is not None else "criado")
    relato.append(f"{caminho.relative_to(site).as_posix()}: {estado}, {n(len(dados))} bytes")


def faz_robots():
    linhas = ["# Página do projeto Sanduleak. Tudo liberado, para buscadores e para modelos de linguagem.",
              "# Resumo para modelos de linguagem: " + DOMINIO + "/llms.txt", "",
              "User-agent: *", "Allow: /", ""]
    for robo in ROBOS:
        linhas += [f"User-agent: {robo}", "Allow: /", ""]
    linhas += [f"Sitemap: {DOMINIO}/sitemap.xml", ""]
    return "\n".join(linhas)


def faz_sitemap(paginas, novas=(), soltas=()):
    linhas = ['<?xml version="1.0" encoding="UTF-8"?>',
              '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for p in paginas:
        linhas.append("  <url>")
        linhas.append(f"    <loc>{xml_escape(p.canonico)}</loc>")
        for lingua, endereco in p.alternativas:
            linhas.append(f'    <xhtml:link rel="alternate" hreflang="{xml_escape(lingua)}" href="{xml_escape(endereco)}"/>')
        linhas.append("  </url>")
    for endereco, alternativas in novas:
        linhas.append("  <url>")
        linhas.append(f"    <loc>{xml_escape(endereco)}</loc>")
        for lingua, outro in alternativas:
            linhas.append(f'    <xhtml:link rel="alternate" hreflang="{xml_escape(lingua)}" href="{xml_escape(outro)}"/>')
        linhas.append("  </url>")
    for endereco in soltas:
        linhas += ["  <url>", f"    <loc>{xml_escape(endereco)}</loc>", "  </url>"]
    linhas.append("</urlset>")
    return "\n".join(linhas) + "\n"


def secoes(p):
    """Os links do menu da página, cada um com o título da seção a que leva."""
    nav = next((n for n in p.arvore.todos("nav") if "nav" in n.classes()), None)
    if nav is None:
        return "", []
    por_id = {n.attrs["id"]: n for n in p.arvore.todos() if n.attrs.get("id")}
    itens = []
    for a in nav.todos("a"):
        alvo = por_id.get((a.attrs.get("href") or "").lstrip("#"))
        titulo = ""
        if alvo is not None:
            h = alvo.primeiro("h2") or alvo.primeiro("h3")
            titulo = limpo(texto_puro(h)) if h is not None else ""
        itens.append((limpo(texto_puro(a)), urljoin(p.canonico, a.attrs.get("href", "")), titulo))
    return nav.attrs.get("aria-label", ""), itens


def faz_llms(p, privacidade, todas_principais, testar=(), roteiro=None):
    r = ROTULOS.get(p.idioma(), ROTULOS["en"])
    base = p.canonico
    linhas = [f"# {p.nome}", "", f"> {p.descricao}", ""]
    apoio = next((n for n in p.arvore.todos("p") if "heroi-apoio" in n.classes()), None)
    if apoio is not None:
        linhas += [limpo(texto_puro(apoio)), ""]
    selo = next((n for n in p.arvore.todos("p") if "selo" in n.classes()), None)
    if selo is not None:
        linhas += [limpo(texto_puro(selo)), ""]
    linhas += list(testar)
    linhas += [f"## {r['docs']}", "",
               f"- [{p.titulo}]({urljoin(base, 'index.md')}): {p.descricao}",
               f"- [{r['completo']}]({urljoin(base, 'llms-full.txt')})"]
    if privacidade is not None:
        linhas.append(f"- [{privacidade.titulo}]({privacidade.canonico.rsplit('.', 1)[0]}.md)")
    if roteiro is not None:
        linhas.append(f"- [{roteiro.titulo}]({DOMINIO}/{Path(COMO_TESTAR[roteiro.lingua][1]).with_suffix('.md').as_posix()})"
                      + (f": {roteiro.resumo}" if roteiro.resumo else ""))
    linhas.append("")
    rotulo_nav, itens = secoes(p)
    if rotulo_nav and itens:
        linhas += [f"## {rotulo_nav}", ""]
        for nome, endereco, titulo in itens:
            linhas.append(f"- [{nome}]({endereco})" + (f": {titulo}" if titulo else ""))
        linhas.append("")
    outras = [o for o in todas_principais if o is not p]
    if outras:
        linhas += [f"## {r['linguas']}", ""]
        for o in outras:
            linhas.append(f"- [{NOME_LINGUA.get(o.lingua, o.lingua)}]({urljoin(o.canonico, 'llms.txt')}): {o.titulo}")
        linhas.append("")
    demo = next((a for a in p.arvore.todos("a") if (a.attrs.get("href") or "").startswith("https://demo.")), None)
    if demo is not None:
        linhas += [f"## {r['opcional']}", "", f"- [{limpo(texto_puro(demo))}]({demo.attrs['href']})", ""]
    return "\n".join(linhas)


# --------------------------------------------------------------------------------------------------
# Como testar: o roteiro de entrada no aplicativo e a demonstração guiada.
# Os dois insumos são opcionais. Sem eles o script faz o resto e avisa no resumo.
# --------------------------------------------------------------------------------------------------

DEMO_GUIADA = DOMINIO + "/demonstracao/"
# língua: (arquivo de origem, página gerada, página que empresta a casca)
COMO_TESTAR = {
    "pt": ("pt.md", "como-testar.html", "privacidade.html"),
    "en": ("en.md", "en/how-to-test.html", "en/privacy.html"),
    "es": ("es.md", "es/como-probar.html", "es/privacidad.html"),
}
HREFLANG = {"pt": "pt-BR", "en": "en", "es": "es"}
PAPEIS = {
    "mae": {"pt": "Mãe", "en": "Mother", "es": "Madre"},
    "familia": {"pt": "Família", "en": "Family", "es": "Familia"},
    "profissional": {"pt": "Profissional de saúde", "en": "Health professional", "es": "Profesional de salud"},
    "escola": {"pt": "Escola", "en": "School", "es": "Escuela"},
}
ROTULOS_TESTAR = {
    "pt": {"titulo": "Como testar", "guiada": "Demonstração guiada", "roteiro": "Roteiro completo", "app": "Aplicativo",
           "todas": "Todas as telas, a partir do início",
           "sim_guiada": "Na demonstração guiada, tudo é simulado no navegador.",
           "sim_app": "No aplicativo, a leitura do laudo é simulada."},
    "en": {"titulo": "How to test", "guiada": "Guided demo", "roteiro": "Full walkthrough", "app": "App",
           "todas": "Every screen, from the start",
           "sim_guiada": "In the guided demo, everything is simulated in the browser.",
           "sim_app": "In the app, the reading of the medical report is simulated."},
    "es": {"titulo": "Cómo probar", "guiada": "Demostración guiada", "roteiro": "Guion completo", "app": "Aplicación",
           "todas": "Todas las pantallas, desde el inicio",
           "sim_guiada": "En la demostración guiada, todo se simula en el navegador.",
           "sim_app": "En la aplicación, la lectura del informe médico es simulada."},
}
# O que a casca das páginas de privacidade não tem: listas, subtítulo, tabela. Mesmas medidas do texto de lá.
ESTILO_ROTEIRO = (
    "ol, ul { margin: 16px 0 0; padding-left: 1.5em; max-width: 40rem; }\n"
    "li { margin-top: 8px; }\n"
    "li > ol, li > ul { margin-top: 8px; }\n"
    "h3 { margin: 32px 0 0; font-size: 1.1875rem; line-height: 1.3; }\n"
    "a, code { overflow-wrap: anywhere; }\n"
    "pre { margin: 16px 0 0; max-width: 40rem; overflow-x: auto; }\n"
    "pre code { overflow-wrap: normal; }\n"
    "blockquote { margin: 16px 0 0; padding-left: 16px; border-left: 3px solid var(--claro); }\n"
    "table { display: block; max-width: 100%; overflow-x: auto; margin-top: 16px; border-collapse: collapse; font-size: .9375rem; }\n"
    "th, td { min-width: 9rem; padding: 6px 12px 6px 0; text-align: left; vertical-align: top; border-bottom: 1px solid rgba(14, 47, 51, .13); }\n"
)
TROCA_DE_PAGINA = {"privacidade.html": "pt", "privacy.html": "en", "privacidad.html": "es"}

# Quantas partes do roteiro (subtítulos de segundo nível) entram inteiras no llms.txt. As outras viram links.
PARTES_NO_LLMS = 2

AVISOS = []


def aviso(mensagem):
    AVISOS.append(mensagem)


MARCADOR = re.compile(r"(\s*)(\d+[.)]|[-*+])\s+")


def comeca_bloco(linha):
    return bool(re.match(r"\s*(#{1,6}\s|```|>)", linha) or MARCADOR.match(linha)
                or re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", linha))


def celulas(linha):
    """As células de uma linha de tabela. Barra vertical dentro de crase, ou escapada, não separa."""
    partes, atual, crase, i = [], [], False, 0
    linha = linha.strip()
    while i < len(linha):
        c = linha[i]
        if c == "\\" and linha[i + 1:i + 2] == "|":
            atual.append("|")
            i += 2
            continue
        if c == "`":
            crase = not crase
        if c == "|" and not crase:
            partes.append("".join(atual))
            atual = []
        else:
            atual.append(c)
        i += 1
    partes.append("".join(atual))
    if partes and not partes[0].strip():
        partes = partes[1:]
    if partes and not partes[-1].strip():
        partes = partes[:-1]
    return [parte.strip() for parte in partes]


def md_blocos(linhas):
    """Markdown simples em blocos: títulos, parágrafos, listas (com níveis), citação, código e tabela."""
    blocos, i = [], 0
    while i < len(linhas):
        linha = linhas[i]
        if not linha.strip():
            i += 1
            continue
        m = re.match(r"\s*(#{1,6})\s+(.*)", linha)
        if m:
            blocos.append(("h", len(m.group(1)), m.group(2).strip().rstrip("#").strip()))
            i += 1
            continue
        if linha.lstrip().startswith("```"):
            corpo, i = [], i + 1
            while i < len(linhas) and not linhas[i].lstrip().startswith("```"):
                corpo.append(linhas[i])
                i += 1
            blocos.append(("pre", "\n".join(corpo)))
            i += 1
            continue
        if re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", linha):
            blocos.append(("hr",))
            i += 1
            continue
        if linha.lstrip().startswith(">"):
            corpo = []
            while i < len(linhas) and linhas[i].lstrip().startswith(">"):
                corpo.append(re.sub(r"^\s*>\s?", "", linhas[i]))
                i += 1
            blocos.append(("citacao", md_blocos(corpo)))
            continue
        m = MARCADOR.match(linha)
        if m:
            recuo, ordenada, itens = len(m.group(1)), m.group(2)[0].isdigit(), []
            while i < len(linhas):
                m = MARCADOR.match(linhas[i])
                if not (m and len(m.group(1)) == recuo and m.group(2)[0].isdigit() == ordenada):
                    break
                corpo, largura, i = [linhas[i][m.end():]], m.end(), i + 1
                while i < len(linhas):
                    atual = linhas[i]
                    if not atual.strip():
                        k = i
                        while k < len(linhas) and not linhas[k].strip():
                            k += 1
                        if k < len(linhas) and len(linhas[k]) - len(linhas[k].lstrip()) > recuo:
                            corpo.append("")
                            i = k
                            continue
                        break
                    dentro = len(atual) - len(atual.lstrip())
                    if dentro > recuo:
                        corpo.append(atual[min(dentro, largura):])
                    elif comeca_bloco(atual):
                        break
                    else:
                        corpo.append(atual.strip())
                    i += 1
                itens.append(md_blocos(corpo))
                k = i
                while k < len(linhas) and not linhas[k].strip():
                    k += 1
                m = MARCADOR.match(linhas[k]) if k < len(linhas) else None
                if m and len(m.group(1)) == recuo and m.group(2)[0].isdigit() == ordenada:
                    i = k
            blocos.append(("ol" if ordenada else "ul", itens))
            continue
        if "|" in linha and i + 1 < len(linhas) and re.fullmatch(r"\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*", linhas[i + 1]):
            tabela = []
            while i < len(linhas) and "|" in linhas[i]:
                tabela.append(celulas(linhas[i]))
                i += 1
            blocos.append(("tabela", [tabela[0]] + tabela[2:]))
            continue
        corpo, i = [linha.strip()], i + 1
        while i < len(linhas) and linhas[i].strip() and not comeca_bloco(linhas[i]):
            corpo.append(linhas[i].strip())
            i += 1
        blocos.append(("p", " ".join(corpo)))
    return blocos


def md_linha(texto):
    """Um trecho de Markdown em HTML: código, links, endereços soltos, negrito e ênfase."""
    guardados = []

    def guarda(pedaco):
        guardados.append(pedaco)
        return f"\x00{len(guardados) - 1}\x00"

    def link(endereco, dentro):
        return guarda(f'<a href="{html.escape(endereco)}">{dentro}</a>')

    t = re.sub(r"`([^`]+)`", lambda m: guarda("<code>" + html.escape(m.group(1), quote=False) + "</code>"), texto)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: link(m.group(2), md_linha(m.group(1))), t)
    t = re.sub(r"<(https?://[^>\s]+)>", lambda m: link(m.group(1), html.escape(m.group(1), quote=False)), t)
    t = re.sub(r"https?://[^\s<>()\x00]*[^\s<>()\x00.,;:!?\"']",
               lambda m: link(m.group(0), html.escape(m.group(0), quote=False)), t)
    t = html.escape(t, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)
    return re.sub(r"\x00(\d+)\x00", lambda m: guardados[int(m.group(1))], t)


def md_texto(texto):
    """O mesmo trecho em texto puro. O endereço de um link fica entre parênteses."""
    t = re.sub(r"`([^`]+)`", r"\1", texto)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)",
               lambda m: m.group(1) if m.group(1) == m.group(2) else f"{m.group(1)} ({m.group(2)})", t)
    t = re.sub(r"<(https?://[^>\s]+)>", r"\1", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", t)
    return limpo(t)


def blocos_texto(blocos):
    partes = []
    for b in blocos:
        if b[0] == "p":
            partes.append(md_texto(b[1]))
        elif b[0] == "h":
            partes.append(md_texto(b[2]))
        elif b[0] in ("ol", "ul"):
            partes += [blocos_texto(item) for item in b[1]]
        elif b[0] == "citacao":
            partes.append(blocos_texto(b[1]))
        elif b[0] == "pre":
            partes.append(limpo(b[1]))
        elif b[0] == "tabela":
            partes += [", ".join(md_texto(c) for c in linha) + "." for linha in b[1]]
    return limpo(" ".join(p for p in partes if p))


def ancora(texto, usadas):
    """Um id para o subtítulo, sem acento nem espaço, para o llms.txt apontar direto para a parte."""
    base = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:60].strip("-") or "parte"
    nome, k = base, 2
    while nome in usadas:
        nome, k = f"{base}-{k}", k + 1
    usadas.add(nome)
    return nome


def blocos_html(blocos, abre=False, usadas=None):
    """Os blocos em HTML. O primeiro parágrafo depois do título leva a classe do parágrafo de abertura.
    Com usadas, cada subtítulo ganha um id."""
    partes, depois_do_titulo = [], False
    for b in blocos:
        if b[0] == "h":
            ident = f' id="{ancora(md_texto(b[2]), usadas)}"' if usadas is not None and b[1] > 1 else ""
            partes.append(f"<h{b[1]}{ident}>{md_linha(b[2])}</h{b[1]}>")
            depois_do_titulo = abre and b[1] == 1
            continue
        if b[0] == "p":
            classe = ' class="abre"' if depois_do_titulo else ""
            partes.append(f"<p{classe}>{md_linha(b[1])}</p>")
        elif b[0] in ("ol", "ul"):
            itens = []
            for item in b[1]:
                if item and item[0][0] == "p":
                    resto = blocos_html(item[1:])
                    itens.append("<li>" + md_linha(item[0][1]) + ("\n" + resto + "\n" if resto else "") + "</li>")
                else:
                    itens.append("<li>\n" + blocos_html(item) + "\n</li>")
            partes.append(f"<{b[0]}>\n" + "\n".join(itens) + f"\n</{b[0]}>")
        elif b[0] == "citacao":
            partes.append("<blockquote>\n" + blocos_html(b[1]) + "\n</blockquote>")
        elif b[0] == "pre":
            partes.append("<pre><code>" + html.escape(b[1], quote=False) + "</code></pre>")
        elif b[0] == "hr":
            partes.append("<hr>")
        elif b[0] == "tabela":
            cab = "<tr>" + "".join(f"<th>{md_linha(c)}</th>" for c in b[1][0]) + "</tr>"
            corpo = ["<tr>" + "".join(f"<td>{md_linha(c)}</td>" for c in linha) + "</tr>" for linha in b[1][1:]]
            partes.append("<table>\n" + "\n".join([cab] + corpo) + "\n</table>")
        depois_do_titulo = False
    return "\n".join(partes)


class Roteiro:
    """O roteiro de uma língua: título, resumo e os passos numerados, agrupados pelo subtítulo de cima."""

    def __init__(self, lingua, texto):
        self.lingua = lingua
        self.texto = texto.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿").strip() + "\n"
        self.blocos = md_blocos(self.texto.split("\n"))
        primeiro = next((b for b in self.blocos if b[0] == "h" and b[1] == 1), None)
        self.titulo = md_texto(primeiro[2]) if primeiro else ROTULOS_TESTAR[lingua]["titulo"]
        self.resumo = ""
        achou = primeiro is None
        for b in self.blocos:
            if b is primeiro:
                achou = True
            elif achou and b[0] in ("p", "citacao"):
                self.resumo = md_texto(b[1]) if b[0] == "p" else blocos_texto(b[1])
                break
            elif achou and b[0] != "hr":
                break
        self.grupos, cabecalho = [], ""
        for b in self.blocos:
            if b[0] == "h" and b[1] > 1:
                cabecalho = md_texto(b[2])
            elif b[0] == "ol":
                passos = [(limpo(item[0][1]) if item and item[0][0] == "p" else "", blocos_texto(item)) for item in b[1]]
                self.grupos.append((cabecalho, [p for p in passos if p[1]]))
                cabecalho = ""
        # as partes (subtítulos de segundo nível): título, id na página e o texto de origem
        usadas, de_parte = set(), []
        for b in self.blocos:
            if b[0] == "h" and b[1] > 1:
                ident = ancora(md_texto(b[2]), usadas)
                if b[1] == 2:
                    de_parte.append(ident)
        self.partes, cerca = [], False
        for linha in self.texto.split("\n"):
            if linha.lstrip().startswith("```"):
                cerca = not cerca
            m = None if cerca else re.match(r"##\s+(.*)", linha)
            if m and len(self.partes) < len(de_parte):
                self.partes.append((md_texto(m.group(1).strip().rstrip("#").strip()), de_parte[len(self.partes)], []))
            elif self.partes:
                self.partes[-1][2].append(linha)


def carrega_roteiros(pasta):
    roteiros = {}
    for lingua, (arquivo, pagina, _) in COMO_TESTAR.items():
        caminho = pasta / arquivo
        if not caminho.is_file():
            aviso(f"sem {caminho}: {pagina} não foi gerada")
            continue
        try:
            texto = caminho.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            aviso(f"não consegui ler {caminho} ({e}): {pagina} não foi gerada")
            continue
        if not texto.strip():
            aviso(f"{caminho} está vazio: {pagina} não foi gerada")
            continue
        roteiros[lingua] = Roteiro(lingua, texto)
    return roteiros


def carrega_rotas(site):
    """Diz se a demonstração guiada está no site e devolve as rotas do rotas.json, já com endereço inteiro."""
    pasta = site / "demonstracao"
    if not (pasta / "index.html").is_file():
        aviso("sem demonstracao/index.html no site: a demonstração guiada ficou fora do sitemap e do llms.txt")
        return False, []
    if re.search(r'<meta\s+name="robots"[^>]*noindex', (pasta / "index.html").read_text(encoding="utf-8", errors="replace")):
        aviso("demonstracao/index.html tem noindex: os buscadores não vão incluir a demonstração guiada")
    arquivo = pasta / "rotas.json"
    if not arquivo.is_file():
        aviso("sem demonstracao/rotas.json: só o endereço inicial da demonstração guiada entrou")
        return True, []
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        aviso(f"demonstracao/rotas.json não é JSON válido ({e}): só o endereço inicial entrou")
        return True, []
    if isinstance(dados, dict):
        dados = next((v for v in dados.values() if isinstance(v, list)), [])
    rotas, vistos = [], set()
    for r in dados if isinstance(dados, list) else []:
        if not (isinstance(r, dict) and isinstance(r.get("url"), str)):
            continue
        endereco = urljoin(DEMO_GUIADA, r["url"].strip())
        if not endereco.startswith(DEMO_GUIADA) or endereco in vistos or endereco == DEMO_GUIADA:
            continue
        vistos.add(endereco)
        rotas.append({"url": endereco, "papel": limpo(str(r.get("papel") or "")),
                      "titulo": limpo(str(r.get("titulo") or "")), "descricao": limpo(str(r.get("descricao") or ""))})
    if not rotas:
        aviso("demonstracao/rotas.json não trouxe nenhuma rota com url: só o endereço inicial entrou")
    return True, rotas


def guiada_linhas(lingua, rotas, nivel):
    """Os links da demonstração guiada, agrupados por papel. nivel 0 usa negrito no lugar de subtítulo."""
    r = ROTULOS_TESTAR.get(lingua, ROTULOS_TESTAR["en"])

    def rotulo(texto, n):
        return f"{'#' * n} {texto}" if nivel else f"**{texto}**"

    linhas = [rotulo(r["guiada"], nivel), ""] + ([r["sim_guiada"], ""] if nivel else [])
    linhas += [f"- [{r['todas']}]({DEMO_GUIADA})", ""]
    papeis = []
    for rota in rotas:
        if rota["papel"] not in papeis:
            papeis.append(rota["papel"])
    for papel in papeis:
        nome = PAPEIS.get(papel, {}).get(lingua, papel)
        if nome:
            linhas += [rotulo(f"{r['guiada']}: {nome}" if not nivel else nome, nivel + 1), ""]
        for rota in rotas:
            if rota["papel"] == papel:
                linhas.append(f"- [{rota['titulo'] or rota['url']}]({rota['url']})" + (f": {rota['descricao']}" if rota["descricao"] else ""))
        linhas.append("")
    return linhas


def secao_testar(lingua, roteiros, enderecos, tem_demo, rotas, aplicativo=""):
    """A seção curta, igual no llms.txt e no fim do Markdown da página inicial."""
    r = ROTULOS_TESTAR.get(lingua, ROTULOS_TESTAR["en"])
    roteiro = roteiros.get(lingua) or roteiros.get("pt") or roteiros.get("en") or next(iter(roteiros.values()), None)
    if roteiro is None and not tem_demo:
        return []
    simulado = ([r["sim_guiada"]] if tem_demo else []) + ([r["sim_app"]] if roteiro is not None else [])
    linhas = [f"## {r['titulo']}", "", " ".join(simulado), ""]
    if roteiro is not None:
        if aplicativo:
            linhas += [f"**{r['app']}:** {aplicativo}", ""]
        # as primeiras partes do roteiro entram inteiras; as outras viram links para a página completa
        for titulo, _, texto in roteiro.partes[:PARTES_NO_LLMS]:
            linhas += [f"**{titulo}**", ""] + "\n".join(texto).strip("\n").split("\n") + [""]
        if len(roteiro.partes) > PARTES_NO_LLMS:
            linhas += [f"- [{titulo}]({enderecos[roteiro.lingua]}#{ident})" for titulo, ident, _ in roteiro.partes[PARTES_NO_LLMS:]] + [""]
        if not roteiro.partes:
            for _, passos in roteiro.grupos:
                linhas += [f"{i}. {curto or inteiro}" for i, (curto, inteiro) in enumerate(passos, 1)] + [""]
    if tem_demo:
        linhas += guiada_linhas(lingua, rotas, 0)
    if roteiro is not None:
        linhas += [f"- [{r['roteiro']}: {roteiro.titulo}]({enderecos[roteiro.lingua]})", ""]
    return linhas


def rebaixa(texto):
    """Desce um nível cada título, para o roteiro entrar no fim de outro documento."""
    return re.sub(r"(?m)^(#{1,5})(\s)", r"#\1\2", texto)


def pagina_como_testar(casca, inicial, roteiro, corpo_md, linguas):
    """A página do roteiro, na casca da página de privacidade da mesma língua."""
    lingua = roteiro.lingua
    destino = COMO_TESTAR[lingua][1]
    canonico = f"{DOMINIO}/{destino}"
    nome = inicial.nome
    titulo = roteiro.titulo if nome.lower() in roteiro.titulo.lower() else f"{roteiro.titulo} | {nome}"
    descricao = roteiro.resumo or roteiro.titulo
    if len(descricao) > 300:
        corte = descricao.rfind(". ", 0, 300)
        descricao = descricao[:corte + 1] if corte > 80 else descricao[:300].rsplit(" ", 1)[0]
    t = casca.texto
    for o_que, padrao in (("o <title>", r"<title>.*?</title>"), ("o link canônico", r'<link rel="canonical" href="[^"]*">'),
                          ("o <main>", r"<main\b[^>]*>.*?</main>"), ("o <style>", r"</style>")):
        if not re.search(padrao, t, re.S):
            aviso(f"{casca.relativo}: não achei {o_que}, então {destino} não foi gerada")
            return None
    t = re.sub(r'<meta name="description"[^>]*>\n?', "", t)
    t = re.sub(r'<meta (?:property="og:|name="twitter:)[^>]*>\n?', "", t)
    t = re.sub(r'<link rel="alternate" hreflang="[^"]*" href="[^"]*">\n?', "", t)
    t = re.sub(r"<title>.*?</title>",
               lambda m: f'<title>{html.escape(titulo, quote=False)}</title>\n<meta name="description" content="{html.escape(descricao)}">',
               t, count=1, flags=re.S)
    alternativas = [(HREFLANG[l], f"{DOMINIO}/{COMO_TESTAR[l][1]}") for l in COMO_TESTAR if l in linguas]
    if "en" in linguas:
        alternativas.append(("x-default", f"{DOMINIO}/{COMO_TESTAR['en'][1]}"))
    t = re.sub(r'<link rel="canonical" href="[^"]*">',
               lambda m: "\n".join([f'<link rel="canonical" href="{canonico}">']
                                   + [f'<link rel="alternate" hreflang="{a}" href="{b}">' for a, b in alternativas]),
               t, count=1)
    t = re.sub(r'(<link rel="alternate" type="text/markdown" href=")[^"]*(">)',
               lambda m: m.group(1) + Path(destino).with_suffix(".md").name + m.group(2), t, count=1)

    def troca_idiomas(m):
        nav = m.group(0)
        for antigo, l in TROCA_DE_PAGINA.items():
            novo = Path(COMO_TESTAR[l][1]).name if l in linguas else "index.html"
            nav = re.sub(r"(?<![\w-])" + re.escape(antigo), novo, nav)
        return nav

    t = re.sub(r'<nav class="idioma".*?</nav>', troca_idiomas, t, count=1, flags=re.S)
    t = t.replace("</style>", ESTILO_ROTEIRO + "</style>", 1)
    corpo = blocos_html(md_blocos(corpo_md.split("\n")), abre=True, usadas=set())
    t = re.sub(r"(<main\b[^>]*>).*?(</main>)", lambda m: m.group(1) + "\n" + corpo + "\n" + m.group(2), t, count=1, flags=re.S)

    # Open Graph nos moldes da página inicial da mesma língua, e os dados estruturados
    social = []
    for m in re.finditer(r'<meta (?:property="og:|name="twitter:)[^>]*>', inicial.texto):
        linha = m.group(0)
        for chave, valor in (("og:title", titulo), ("og:description", descricao), ("og:url", canonico)):
            if f'property="{chave}"' in linha:
                linha = f'<meta property="{chave}" content="{html.escape(valor)}">'
        social.append(linha)
    org = {"@type": "Organization", "@id": DOMINIO + "/#organizacao", "name": nome, "url": DOMINIO + "/",
           "logo": LOGO, "sameAs": [REPOSITORIO]}
    sitio = {"@type": "WebSite", "@id": DOMINIO + "/#site", "name": nome, "url": DOMINIO + "/",
             "inLanguage": casca.lingua, "publisher": {"@id": org["@id"]}}
    pagina = {"@type": "WebPage", "@id": canonico + "#pagina", "url": canonico, "name": titulo,
              "description": descricao, "inLanguage": casca.lingua, "isPartOf": {"@id": sitio["@id"]}}
    grafo = [org, sitio, pagina]
    grupos = [g for g in roteiro.grupos if g[1]]
    if grupos:
        if len(grupos) == 1 and not grupos[0][0]:
            passos = [{"@type": "HowToStep", "position": i, "text": inteiro} for i, (_, inteiro) in enumerate(grupos[0][1], 1)]
        else:
            passos = [{"@type": "HowToSection", "position": k, "name": cabecalho or roteiro.titulo,
                       "itemListElement": [{"@type": "HowToStep", "position": i, "text": inteiro}
                                           for i, (_, inteiro) in enumerate(lista, 1)]}
                      for k, (cabecalho, lista) in enumerate(grupos, 1)]
        grafo.append({"@type": "HowTo", "@id": canonico + "#roteiro", "name": roteiro.titulo, "description": descricao,
                      "inLanguage": casca.lingua, "mainEntityOfPage": {"@id": pagina["@id"]}, "step": passos})
    dados = json.dumps({"@context": "https://schema.org", "@graph": grafo}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    t = tira_bloco(t, MARCA_DADOS)
    bloco = "\n".join(social + [MARCA_DADOS[0], '<script type="application/ld+json">' + dados + "</script>", MARCA_DADOS[1]]) + "\n"
    if t.count("</head>") != 1:
        aviso(f"{casca.relativo}: esperava um </head> só, então {destino} não foi gerada")
        return None
    return t.replace("</head>", bloco + "</head>", 1)


# --------------------------------------------------------------------------------------------------

def peso(caminho):
    return caminho.stat().st_size if caminho.is_file() else 0


def peso_total(site):
    return sum(f.stat().st_size for f in site.rglob("*") if f.is_file())


def comprimido(caminho):
    return len(gzip.compress(caminho.read_bytes(), 6, mtime=0)) if caminho.is_file() else 0


def confere_travessao(nome, texto):
    if chr(0x2014) in texto or chr(0x2013) in texto:
        falha(f"{nome} saiu com travessão: confira o texto da página")


def main():
    ap = argparse.ArgumentParser(description="Camada técnica da página, depois da montagem.")
    ap.add_argument("site", type=Path, help="pasta do site (a que tem index.html, en/ e es/)")
    ap.add_argument("--originais", type=Path, default=Path(__file__).resolve().parent / "fontes-originais",
                    help="onde guardar as fontes originais, fora do site")
    ap.add_argument("--como-testar", type=Path, default=Path(__file__).resolve().parent / "como-testar",
                    help="pasta com pt.md, en.md e es.md, o roteiro de entrada no aplicativo")
    ap.add_argument("--sem-fontes", action="store_true", help="não reduz as fontes")
    ap.add_argument("--sem-enxugar", action="store_true", help="não tira comentários nem recuos do HTML e do CSS")
    args = ap.parse_args()
    site = args.site.resolve()
    if not (site / "index.html").is_file():
        falha(f"{site} não parece a pasta do site (falta index.html)")
    if site in args.originais.resolve().parents or site == args.originais.resolve():
        falha("a pasta das fontes originais tem de ficar fora do site")

    antes = {"total": peso_total(site)}
    for nome in PRINCIPAIS + PRIVACIDADE:
        antes[nome] = (peso(site / nome), comprimido(site / nome))
    fontes_antes = {f.name: f.stat().st_size for f in (site / "assets" / "fontes").glob("*.woff2")}

    principais = [Pagina(site, n) for n in PRINCIPAIS]
    privacidade = [Pagina(site, n) for n in PRIVACIDADE]
    paginas = principais + privacidade

    # 1. buscadores, e o script das fontes
    for p in paginas:
        libera_buscadores(p)
        tira_script_das_fontes(p)
        if not args.sem_enxugar:
            enxuga(p)
        separa_colados(p)

    # como testar: o roteiro (opcional) e a demonstração guiada (opcional)
    roteiros = carrega_roteiros(args.como_testar.resolve())
    tem_demo, rotas = carrega_rotas(site)
    corpos = {}
    for lingua, roteiro in roteiros.items():
        corpos[lingua] = roteiro.texto + ("\n" + "\n".join(guiada_linhas(lingua, rotas, 2)).rstrip() + "\n" if tem_demo else "")
    enderecos = {lingua: f"{DOMINIO}/{COMO_TESTAR[lingua][1]}" for lingua in roteiros}

    # 2. fontes reduzidas, e cada arquivo de assets/ marcado com o resumo do conteúdo
    relato_fontes, recursos = ([], [])
    if not args.sem_fontes:
        relato_fontes, recursos = trata_fontes(site, paginas, args.originais.resolve(), list(corpos.values()))
    resumos = {f.resolve(): sha(f.read_bytes(), 8) for f in (site / "assets").rglob("*") if f.is_file()}
    for p in paginas:
        marca_assets(p, resumos)

    # 3. <head>: preload, link para o Markdown e dados estruturados
    for p in paginas:
        p.atualiza()
        injeta(p, p in principais, True)
        p.atualiza()

    # 4. páginas do roteiro, na casca das páginas de privacidade. Língua cuja casca não serve fica de fora.
    relato_novos = []
    while True:
        textos_roteiro = {}
        for lingua, roteiro in roteiros.items():
            casca = next(p for p in privacidade if p.relativo == COMO_TESTAR[lingua][2])
            inicial = principais[PRIVACIDADE.index(casca.relativo)]
            textos_roteiro[lingua] = pagina_como_testar(casca, inicial, roteiro, corpos[lingua], set(roteiros))
        ruins = [lingua for lingua, texto in textos_roteiro.items() if texto is None]
        if not ruins:
            break
        for lingua in ruins:
            del roteiros[lingua], corpos[lingua], enderecos[lingua]
    for lingua, corpo in corpos.items():
        if chr(0x2014) in corpo or chr(0x2013) in corpo:
            aviso(f"o roteiro em {lingua} (ou o rotas.json) tem travessão: confira o texto de origem")
    novas, geradas = [], []
    for lingua, texto in textos_roteiro.items():
        destino = site / COMO_TESTAR[lingua][1]
        escreve(destino, texto, relato_novos, site)
        escreve(destino.with_suffix(".md"), corpos[lingua], relato_novos, site)
        geradas.append(destino)
        alternativas = [(HREFLANG[l], enderecos[l]) for l in COMO_TESTAR if l in roteiros]
        if "en" in roteiros:
            alternativas.append(("x-default", enderecos["en"]))
        novas.append((enderecos[lingua], alternativas))

    # 5. Markdown das páginas, llms.txt, robots.txt e sitemap.xml
    testar = {}
    for p in principais:
        demo = next((a.attrs["href"] for a in p.arvore.todos("a") if (a.attrs.get("href") or "").startswith("https://demo.")), "")
        testar[p.idioma()] = secao_testar(p.idioma(), roteiros, enderecos, tem_demo, rotas, demo)
    puro = {}
    for p in paginas:
        md = puro[p.relativo] = para_markdown(p.arvore, p.canonico)
        if not md.startswith("# "):
            falha(f"{p.relativo}: o Markdown não começou pelo título da página")
        confere_travessao(p.relativo + " em Markdown", md)
        if p in principais and testar[p.idioma()]:
            md += "\n" + "\n".join(testar[p.idioma()]).rstrip() + "\n"
        escreve(p.caminho.with_suffix(".md"), md, relato_novos, site)
    for p, priv in zip(principais, privacidade):
        pasta, lingua = p.caminho.parent, p.idioma()
        confere_travessao("llms.txt", faz_llms(p, priv, principais))
        escreve(pasta / "llms.txt", faz_llms(p, priv, principais, testar[lingua], roteiros.get(lingua)), relato_novos, site)
        completo = p.caminho.with_suffix(".md").read_text(encoding="utf-8")
        inteiro = roteiros.get(lingua) or roteiros.get("pt") or roteiros.get("en") or next(iter(roteiros.values()), None)
        if inteiro is not None:
            # o roteiro entra inteiro, então a seção curta do fim da página não se repete aqui
            completo = puro[p.relativo] + "\n" + rebaixa(corpos[inteiro.lingua])
        escreve(pasta / "llms-full.txt", completo, relato_novos, site)
    escreve(site / "robots.txt", faz_robots(), relato_novos, site)
    soltas = ([DEMO_GUIADA] + [r["url"] for r in rotas]) if tem_demo else []
    escreve(site / "sitemap.xml", faz_sitemap(paginas, novas, soltas), relato_novos, site)
    for destino in geradas:
        texto = destino.read_text(encoding="utf-8")
        for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', texto, re.S):
            json.loads(m.group(1))
        for href in re.findall(r'<link rel="(?:preload|alternate)"[^>]*href="([^":]+)"', texto):
            if not (destino.parent / href.split("?")[0]).is_file():
                aviso(f"{destino.relative_to(site).as_posix()}: o link {href} não existe no disco")

    # 6. grava as páginas e confere
    for p in paginas:
        for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', p.texto, re.S):
            json.loads(m.group(1))
        for href in re.findall(r'<link rel="(?:preload|alternate)"[^>]*href="([^":]+)"', p.texto):
            if not (p.caminho.parent / href.split("?")[0]).is_file():
                falha(f"{p.relativo}: o link novo {href} não existe no disco")
        if p.texto != p.original:
            p.caminho.write_text(p.texto, encoding="utf-8", newline="\n")

    # resumo
    print("pos_montagem em", site)
    print("\nPáginas")
    for p in paginas:
        a, ag = antes[p.relativo]
        d, dg = peso(p.caminho), comprimido(p.caminho)
        estado = "; ".join(p.mudancas) if p.texto != p.original else "sem mudança (já estava aplicado)"
        print(f"  {p.relativo}: {n(a)} -> {n(d)} bytes (gzip {n(ag)} -> {n(dg)}). {estado}")
    print("\nFontes" + (f" (recursos OpenType mantidos: {', '.join(recursos)})" if recursos else ""))
    for linha in relato_fontes or ["  não mexi nas fontes"]:
        print("  " + linha.strip())
    print("\nArquivos gerados")
    for linha in relato_novos:
        print("  " + linha)
    print("\nComo testar")
    print("  roteiro: " + (", ".join(sorted(roteiros)) if roteiros else "nenhum") + f" (lido de {args.como_testar.resolve()})")
    print("  demonstração guiada: " + (f"{len(rotas)} rotas no sitemap e no llms.txt" if tem_demo else "não está no site"))
    for linha in AVISOS:
        print("  aviso: " + linha)
    fontes_depois = {f.name: f.stat().st_size for f in (site / "assets" / "fontes").glob("*.woff2")}
    visita_antes = antes["index.html"][1] + sum(fontes_antes.values())
    visita_depois = comprimido(site / "index.html") + sum(fontes_depois.values())
    print("\nPeso")
    print(f"  pasta inteira: {n(antes['total'])} -> {n(peso_total(site))} bytes")
    print(f"  primeira visita em português (HTML com gzip, mais as duas fontes): {n(visita_antes)} -> {n(visita_depois)} bytes")


if __name__ == "__main__":
    main()
