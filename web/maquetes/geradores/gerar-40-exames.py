# Gera web/maquetes/40-exames.html. As contas de cada ponto saem daqui e são impressas no console, para conferir.
# Uso (da raiz do repositório): python -I web/maquetes/geradores/gerar-40-exames.py web/maquetes/40-exames.html
# Grava só o arquivo de saída.
# Rodada 2 (28/11/2026): a tela é desenhada para o back corrigido (os pedidos enviados ao Kristen em 28/11), e a
# legenda de cada quadro afetado diz o que o back de hoje ainda não faz. Na lista, o fio vira o eixo do tempo.
import math
import sys
import unicodedata
from datetime import date
from pathlib import Path

SAIDA = Path(sys.argv[1])

# ------------------------------------------------------------------ dados fictícios (os de ideias/LEIA.md)
QUEL = 'Laboratório Quelvara de Análises Clínicas'
LUME = 'Lumeral Medicina Diagnóstica'
D1, D2, D3 = date(2023, 4, 11), date(2023, 10, 17), date(2024, 8, 12)
DC = date(2024, 3, 19)  # coleta do laudo da cena (Quelvara), que entra em Exames quando o laudo é confirmado
DATAS = [D1, D2, D3]
MEDICA = 'Dra. Iolanda Ferraz Quintal'
SEM_MEDICO = 'ainda sem conferência do médico'
PEDIDO = 'a tela conta com o pedido enviado ao Kristen em 28/11.'

EXAMES = [  # nome e unidade do catálogo (a unidade que o back manda), em ordem alfabética
    dict(id='colesterol_total', nome='Colesterol total', un='mg/dL', casas=0, v=[151, 160, 146]),
    dict(id='glicose_jejum', nome='Glicose de jejum', un='mg/dL', casas=0, v=[84, 80, 89]),
    dict(id='hemoglobina', nome='Hemoglobina', un='g/dL', casas=1, v=[12.9, 13.0, 13.2]),
    dict(id='hemoglobina_glicada', nome='Hemoglobina glicada (HbA1c)', un='%', casas=1, v=[5.2, 5.0, 5.4]),
]
A1C = EXAMES[3]

# Pontos da hemoglobina glicada, vistos pela médica. Com o back corrigido, cada ponto traz quem enviou e o que
# quem olha pode fazer com o laudo: a médica vê a página dos laudos da família (ela confere também) e baixa só o que enviou.
A1C_PONTOS = [
    dict(d=D1, v=5.2, lab=QUEL, ref='4,0 a 5,6 %', quem='Família', nota=SEM_MEDICO, ver=True, baixa=False),
    dict(d=D2, v=5.0, lab=QUEL, ref='4,0 a 5,6 %', quem='Família', nota=SEM_MEDICO, ver=True, baixa=False),
    dict(d=D3, v=5.4, lab=LUME, ref='4,0 - 5,6', quem='Você', nota='', ver=True, baixa=True),
]
A1C_CENA = sorted(A1C_PONTOS + [dict(d=DC, v=5.1, lab=QUEL, ref='4,0 a 5,6 %', quem='Você', nota='', ver=True, baixa=True)],
                  key=lambda p: p['d'])

UM_PONTO = [  # laudo da Lumeral (coleta 12/08/2024), nome e unidade do catálogo, valor na unidade padrão
    ('Aspartato aminotransferase (AST, TGO)', '36', 'U/L'),
    ('Colesterol HDL', '55', 'mg/dL'),
    ('Colesterol LDL', '79', 'mg/dL'),
    ('Hemácias (eritrócitos)', '4,62', 'milhões/mm³'),
    ('Hematócrito', '39,2', '%'),
    ('Leucócitos', '5.210', '/mm³'),
    ('Neutrófilos (contagem absoluta)', '2.690', '/mm³'),
    ('Plaquetas', '323.000', '/mm³'),
    ('Triglicerídeos', '60', 'mg/dL'),
    ('Volume corpuscular médio (VCM)', '84,9', 'fL'),
]


def num(v, casas):
    s = f'{v:,.{casas}f}'
    return s.replace(',', 'X').replace('.', ',').replace('X', '.')


def dbr(d):
    return d.strftime('%d/%m/%Y')


def chave(nome):  # ordem alfabética do português, sem olhar acento (o back ordena pelo código; quem ordena é o front)
    return ''.join(c for c in unicodedata.normalize('NFD', nome.casefold()) if not unicodedata.combining(c))


TODOS = sorted([(e['nome'], num(e['v'][-1], e['casas']), e['un']) for e in EXAMES] + UM_PONTO, key=lambda t: chave(t[0]))


# ------------------------------------------------------------------ escalas
T0, T1 = date(2023, 3, 22), date(2024, 9, 1)   # coletas com 20 dias de folga de cada lado
DIAS = (T1 - T0).days                           # 529
ANO = date(2024, 1, 1)                          # a única virada de ano dentro do tempo dos gráficos

# O tempo ocupa o mesmo x na lista e no gráfico aberto: no computador de 184 a 1216, no telefone de 56 a 318.
CX0, CX1 = 184, 1216
TX0, TX1 = 56, 318


def tx(d, x0, x1):
    return x0 + (d - T0).days / DIAS * (x1 - x0)


def escala(vals):
    """A regra, igual em todo exame e dita na tela: de um quarto abaixo do menor valor a um quarto acima do maior.
    Piso de amplitude: com valores iguais, o eixo ainda tem metade do valor de altura. Nunca fica abaixo de zero."""
    lo, hi = 0.75 * min(vals), 1.25 * max(vals)
    if hi <= lo:
        hi = lo + 1
    return lo, hi


def marcas(lo, hi, maximo=4):
    """Marcas redondas dentro do eixo, no máximo quatro. Só marcam a régua: nenhuma vira linha de grade."""
    for k in range(-3, 8):
        for m in (1, 2, 5):
            passo = m * 10 ** k
            primeiro = math.ceil(lo / passo - 1e-9)
            lista = [round(i * passo, 6) for i in range(primeiro, int(math.floor(hi / passo + 1e-9)) + 1)]
            if 2 <= len(lista) <= maximo:
                return lista
    return [lo, hi]


def ty(v, lo, hi, y0, y1):  # y0 topo, y1 base
    return y1 - (v - lo) / (hi - lo) * (y1 - y0)


def lado(vals, i):
    """Rótulo em cima (True) ou embaixo, para não cair na linha."""
    v = vals[i]
    if len(vals) == 1:
        return True
    if i == 0:
        return v >= vals[1]
    if i == len(vals) - 1:
        return v >= vals[i - 1]
    return v >= (vals[i - 1] + vals[i + 1]) / 2


def trecho(a, b, ga, gb):
    (x1, y1), (x2, y2) = a, b
    dx, dy = x2 - x1, y2 - y1
    L = (dx * dx + dy * dy) ** 0.5
    ux, uy = dx / L, dy / L
    return (x1 + ux * ga, y1 + uy * ga), (x2 - ux * gb, y2 - uy * gb)


def f(x):
    return f'{x:.1f}'.rstrip('0').rstrip('.')


CONTAS = []  # registro das posições, para conferir


# ------------------------------------------------------------------ gráfico pequeno da lista
# Cada linha da lista tem o próprio svg, do tamanho da linha e da largura da tela, com x igual ao x da tela.
G_C = dict(W=1440, H=100, X0=CX0, X1=CX1, y0=48, y1=84, esq=12, sobre=10, sob=21, desloca=-88, traco=None)
G_T = dict(W=390, H=100, X0=TX0, X1=TX1, y0=50, y1=82, esq=9, sobre=9, sob=19, desloca=-16, traco=(36, 100))


def mini(ex, quadro, R, g):
    """R é o y da tela no alto da linha. O primeiro valor fica escrito à esquerda do ponto (em cima ficaria no nome);
    os do meio, em cima ou embaixo, para não cair na linha; o último fica escrito uma vez só, na coluna do último valor."""
    vals = ex['v']
    lo, hi = escala(vals)
    pts = [(tx(d, g['X0'], g['X1']), ty(v, lo, hi, g['y0'], g['y1'])) for d, v in zip(DATAS, vals)]
    p, rot = [], []
    if g['traco']:  # no telefone o traço do ano passa só na faixa do gráfico: o nome da linha cruza o x do ano
        xa = tx(ANO, g['X0'], g['X1'])
        p.append(f'<path class="ano" d="M{f(xa)} {g["traco"][0]}V{g["traco"][1]}"/>')
    for i in range(len(pts) - 1):
        a, b = trecho(pts[i], pts[i + 1], 10, 10)
        p.append(f'<path class="trecho" d="M{f(a[0])} {f(a[1])}L{f(b[0])} {f(b[1])}"/>')
    for i, (x, y) in enumerate(pts):
        p.append(f'<circle class="pt" cx="{f(x)}" cy="{f(y)}" r="5"/>')
        if i == 0:
            lx, ly, anc = x - g['esq'], y + 5, 'end'
        elif i < len(pts) - 1:
            lx, ly, anc = x, (y - g['sobre'] if lado(vals, i) else y + g['sob']), 'middle'
        else:
            continue
        p.append(f'<text class="v" x="{f(lx)}" y="{f(ly)}" text-anchor="{anc}">{num(vals[i], ex["casas"])}</text>')
        rot.append(f'{num(vals[i], ex["casas"])} escrito em ({f(lx)}, {f(ly + R)})')
    CONTAS.append(f'{quadro} {ex["id"]}: valores de {num(lo, 3)} a {num(hi, 3)}, linha em y {R}; '
                  + ', '.join(f'{num(v, ex["casas"])} em {dbr(d)} -> ({f(x)}, {f(y + R)})' for d, v, (x, y) in zip(DATAS, vals, pts))
                  + '; ' + ', '.join(rot))
    nome = 'hemoglobina glicada' if ex['id'] == 'hemoglobina_glicada' else ex['nome'].lower()
    aria = (f'Gráfico de {nome}, em {ex["un"]}: ' + ', '.join(f'{num(v, ex["casas"])} em {dbr(d)}' for d, v in zip(DATAS, vals)))
    return (f'<svg class="mini" width="{g["W"]}" height="{g["H"]}" viewBox="0 0 {g["W"]} {g["H"]}" '
            f'style="left:{g["desloca"]}px" role="img" aria-label="{aria}">' + ''.join(p) + '</svg>')


# ------------------------------------------------------------------ o gráfico grande
def grafico(pontos, W, H, x0, x1, py0, py1, ye, T, quadro, sel=None, labs=True, xm=None, raio=6):
    """Coordenadas locais do svg: x é o x da tela; y soma T para virar y da tela.
    O eixo do tempo é o fio (desenhado pela entrada, em y = ye); aqui ficam os tiques, as datas, as marcas e os pontos."""
    vals = [p['v'] for p in pontos]
    lo, hi = escala(vals)
    pts = [(tx(p['d'], x0, x1), ty(p['v'], lo, hi, py0, py1)) for p in pontos]
    CONTAS.append(f'{quadro} gráfico: eixo {num(lo, 2)} a {num(hi, 2)}, y {py0 + T} (topo) a {py1 + T} (base) na tela; '
                  + ', '.join(f'{dbr(p["d"])} {num(p["v"], 1)} -> x {f(x)}, y {f(y + T)}' for p, (x, y) in zip(pontos, pts)))
    s, rotulos = [], []
    # tiques e datas, pendurados no eixo do tempo
    for (x, _), p in zip(pts, pontos):
        rotulos.append(f'<path class="tique" d="M{f(x)} {f(ye + 2)}v7"/>')
        rotulos.append(f'<text class="data" x="{f(x)}" y="{f(ye + 28)}" text-anchor="middle">{dbr(p["d"])}</text>')
        if labs:
            nome = 'Laboratório Quelvara' if p['lab'] == QUEL else 'Lumeral'
            rotulos.append(f'<text class="lab" x="{f(x)}" y="{f(ye + 47)}" text-anchor="middle">{nome}</text>')
    # régua de valor, à direita, sem linha de grade
    xm = x1 + 34 if xm is None else xm
    ms = marcas(lo, hi)
    for m in ms:
        y = ty(m, lo, hi, py0, py1)
        rotulos.append(f'<path class="tique" d="M{f(xm - 16)} {f(y)}h7"/>')
        rotulos.append(f'<text class="marca" x="{f(xm - 2)}" y="{f(y + 5)}">{num(m, 1)}</text>')
    rotulos.append(f'<text class="marca" x="{f(xm - 2)}" y="{f(ty(ms[-1], lo, hi, py0, py1) - 22)}">em %</text>')
    # trechos do fio entre os pontos, parando antes de cada um
    gap = [18 if i == sel else 12 for i in range(len(pts))]
    for i in range(len(pts) - 1):
        a, b = trecho(pts[i], pts[i + 1], gap[i], gap[i + 1])
        s.append(f'<path class="trecho" pathLength="1" style="--d:{2.2 + i * .35:.2f}s" d="M{f(a[0])} {f(a[1])}L{f(b[0])} {f(b[1])}"/>')
    # pontos: cada um com alvo de 44 px, focável, e o valor escrito ao lado
    for i, ((x, y), p) in enumerate(zip(pts, pontos)):
        nome = 'Laboratório Quelvara' if p['lab'] == QUEL else 'Lumeral'
        quem = 'enviado por você' if p['quem'] == 'Você' else f'enviado pela família, {p["nota"]}'
        rot = f'{num(p["v"], 1)} %, coleta em {dbr(p["d"])}, {nome}, {quem}. Abrir este valor'
        miolo = f'<circle class="alvo" cx="{f(x)}" cy="{f(y)}" r="22"/>'
        if i == sel:
            miolo += f'<circle class="anel" cx="{f(x)}" cy="{f(y)}" r="13"/><circle class="pt aceso" cx="{f(x)}" cy="{f(y)}" r="{raio + 2}"/>'
        else:
            miolo += f'<circle class="pt" cx="{f(x)}" cy="{f(y)}" r="{raio}"/>'
        estado = ' aria-expanded="true"' if i == sel else ''
        s.append(f'<g class="ponto-g" role="button" tabindex="0" aria-label="{rot}"{estado}>{miolo}</g>')
        cima = lado(vals, i) and i != sel  # o ponto escolhido leva o rótulo embaixo: em cima fica o balão
        r_ = (13 if i == sel else raio)
        yy = y - (r_ + 10) if cima else y + (r_ + 30)
        rotulos.append(f'<text class="v" x="{f(x)}" y="{f(yy)}" text-anchor="middle">{num(p["v"], 1)}</text>')
    svg = (f'<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="group" '
           f'aria-label="Gráfico da hemoglobina glicada, em %. Os mesmos valores estão na tabela.">'
           + '<g aria-hidden="true">' + ''.join(rotulos) + '</g>' + ''.join(s) + '</svg>')
    return svg, pts, (lo, hi)


def svg_entrada(ident, W, Hs, htopo, d):
    return f'''
    <svg class="fio-entrada" width="{W}" height="{Hs}" viewBox="0 0 {W} {Hs}" aria-hidden="true">
      <defs>
        <clipPath id="{ident}-ce"><rect x="0" y="0" width="{W}" height="{htopo}"/></clipPath>
        <clipPath id="{ident}-cc"><rect x="0" y="{htopo}" width="{W}" height="{Hs - htopo}"/></clipPath>
      </defs>
      <path class="no-escuro" clip-path="url(#{ident}-ce)" d="{d}"/>
      <path class="no-claro" clip-path="url(#{ident}-cc)" d="{d}"/>
    </svg>'''


def caminho_eixo(fx, fy, ye, xfim, raio, vaos=()):
    """O fio desce da pipa pela margem, dobra com o raio dado e vira o eixo do tempo em y = ye, até xfim.
    vaos: alturas de pontos pendurados no trecho que desce; o fio para antes de cada um (18 px, ponto aceso)."""
    y = ye - .25  # meio traço acima, como nas outras entradas
    d, topo = f'M{f(fx)} {f(fy)}', fy
    for py in vaos:
        d += f'L{f(fx)} {f(py - 18)}M{f(fx)} {f(py + 18)}'
    return d + f'L{f(fx)} {f(y - raio)}Q{f(fx)} {f(y)} {f(fx + raio)} {f(y)}L{f(xfim)} {f(y)}'


def entrada_eixo(ident, W, Hs, htopo, fx, fy, ye, xfim, raio, vaos=()):
    return svg_entrada(ident, W, Hs, htopo, caminho_eixo(fx, fy, ye, xfim, raio, vaos))


# ------------------------------------------------------------------ peças de tela
def nav(atual='Exames'):
    atual_attr = ' aria-current="page"'
    return '<nav class="nav" aria-label="Seções">' + ''.join(
        f'<a href="#"{atual_attr if i == atual else ""}>{i}</a>' for i in ('Linha do tempo', 'Exames')) + '</nav>'


def conta_c(quem=MEDICA):
    return (f'<div class="conta"><span class="ficticio">Só dado fictício</span><span>{quem}</span>'
            f'<a href="#">Crianças</a><a href="#">Sair</a></div>')


def topo_c(contexto, com_nav=True, quem=MEDICA):
    return f'''
    <header class="topo escuro ceu-fundo">
      <span class="pipa" aria-hidden="true"></span>
      <div class="doc">
        <h1 class="r">Benício Pedrassi Ervedal</h1>
        <p>{contexto}</p>
      </div>
      <div class="topo-dir">{nav() if com_nav else ''}{conta_c(quem)}</div>
    </header>'''


def topo_t(contexto):
    return f'''
    <header class="topo escuro ceu-fundo">
      <span class="pipa" aria-hidden="true"></span>
      <div class="doc">
        <h1 class="r">Benício</h1>
        <p>{contexto}</p>
      </div>
      <div class="conta"><span class="ficticio">Só dado fictício</span><a href="#">Conta</a></div>
    </header>'''


DOCA_T = '''
    <div class="doca escuro">
      <nav class="nav" aria-label="Seções"><a href="#">Linha do tempo</a><a href="#" aria-current="page">Exames</a></nav>
      <button class="btn">Enviar documento</button>
    </div>'''


def quadro(codigo, legenda, classes, corpo, atraso=None):
    a = f' data-fio-atraso="{atraso}"' if atraso else ''
    return f'''
  <section class="quadro" data-tela="{codigo}"><p class="legenda">{legenda}</p>
  <div class="tela {classes}"{a}>{corpo}
  </div></section>
'''


# ------------------------------------------------------------------ a lista, computador: o fio vira o eixo do tempo
# Alturas fixas (iguais às do css), para o fio de entrada acabar exatamente no eixo:
#   aviso (só em aguardando-c): 20 de margem e 68 de altura, com o ponto aceso no meio;
#   cabeçalho: 22 de margem e 36 de altura; eixo: 46 de altura, com o fio em 38; linhas de 100.
def eixo_svg(W, H, ye_local, xs, xano, fonte_ano, col=None):
    """Marcas de ano acima do fio: "2023" no começo do tempo, e na virada para 2024 um tique que encosta no fio,
    com "2024" logo depois. O traço do ano desce daí pelas linhas (no computador, inteiro; no telefone, por linha)."""
    yb = ye_local - (8 if fonte_ano == 'c' else 9)
    t = [f'<text class="ano" x="{f(xs)}" y="{f(yb)}">2023</text>',
         f'<path class="marca-ano" d="M{f(xano)} {f(ye_local - (22 if fonte_ano == "c" else 18))}V{f(ye_local + 6)}"/>',
         f'<text class="ano" x="{f(xano + (8 if fonte_ano == "c" else 6))}" y="{f(yb)}">2024</text>']
    if col:
        t.append(f'<text class="col" x="{f(col)}" y="{f(yb)}">Último valor</text>')
    return f'<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" aria-hidden="true">' + ''.join(t) + '</svg>'


def aviso_c():
    return '''
    <div class="fio-item aceso aviso-l">
      <span class="ponto pulsa"></span>
      <div class="folha aviso">
        <span class="selo aconferir">Aguardando confirmação</span>
        <p><strong>Laudo de exames, Laboratório Quelvara</strong>, coleta em 19/03/2024, enviado hoje por você. Os valores dele aparecem aqui quando você confirmar o laudo.</p>
        <a class="btn" href="#">Conferir 2 valores</a>
      </div>
    </div>'''


def um_secao_c(codigo):
    um = ''.join(f'<li><a class="n" href="#">{n}</a><span class="val">{v}</span><span class="un">{u}</span><span class="dt">{dbr(D3)}</span></li>'
                 for n, v, u in UM_PONTO)
    return f'''
    <section class="um-sec" aria-labelledby="{codigo}-um">
      <div class="um-cab"><h2 class="r" id="{codigo}-um">Com um valor só</h2><p>10 exames. O gráfico aparece quando chegar o segundo valor.</p></div>
      <ul class="um-grade">{um}</ul>
    </section>'''


def lista_c(codigo, legenda, aviso=False):
    top = 108
    vaos = ()
    if aviso:
        vaos = (top + 20 + 34,)
        top += 20 + 68
    top += 22 + 36
    eixo_top, ye = top, top + 38
    linhas_top = top + 46
    xano = tx(ANO, CX0, CX1)
    itens = []
    for i, ex in enumerate(EXAMES):
        R = linhas_top + i * G_C['H']
        itens.append(f'''
        <li class="linha">
          <div class="nome"><h3 class="r"><a href="#">{ex["nome"]}</a></h3><p class="meta">3 valores, em {ex["un"]}</p></div>
          {mini(ex, codigo, R, G_C)}
          <div class="ult"><p><span class="so-leitor">Último valor: </span><span class="r">{num(ex["v"][-1], ex["casas"])}</span><span class="un">{ex["un"]}</span></p><p class="meta">{dbr(D3)}</p></div>
        </li>''')
    fim_linhas = linhas_top + len(EXAMES) * G_C['H']
    CONTAS.append(f'{codigo}: fio desce em x 72 até y {f(ye - 24)}, dobra com raio 24 e corre em y {f(ye)} de x 96 a {CX1}; '
                  f'marca de 2024 em x {f(xano)} (285 de {DIAS} dias); traço do ano de y {f(ye + 2)} a {fim_linhas}; '
                  f'linhas de y {linhas_top} a {fim_linhas}' + (f'; ponto aceso do aviso em (72, {vaos[0]})' if aviso else ''))
    corpo = (topo_c('Exames. Só valores conferidos')
             + entrada_eixo(codigo, 1440, 900, 108, 72, 82, ye, CX1, 24, vaos)
             + '\n    <main>' + (aviso_c() if aviso else '') + f'''
    <div class="cab-l"><h2 class="r">Exames com mais de um valor</h2><p>4 exames, em ordem alfabética, no mesmo tempo. Cada gráfico tem a escala do seu exame, pela regra do gráfico grande.</p></div>
    <div class="partitura">
      <div class="eixo-tempo">{eixo_svg(1440, 46, 38, CX0, xano, 'c', col=1248)}</div>
      <span class="ano-traco" style="left:{f(xano - .5)}px;top:{f(ye + 2 - eixo_top)}px;height:{f(fim_linhas - ye - 2)}px" aria-hidden="true"></span>
      <ul class="linhas">{''.join(itens)}
      </ul>
    </div>''' + um_secao_c(codigo) + '\n    </main>')
    return quadro(codigo, legenda, 'c ex-c ls', corpo, '.5')


# ------------------------------------------------------------------ lista com o back de hoje, computador
def tabela_hoje():
    linhas = ''.join(f'<tr><th scope="row"><a href="#">{n}</a></th><td class="d val">{v}</td><td class="un">{u}</td><td class="dt">{dbr(D3)}</td></tr>'
                     for n, v, u in TODOS)
    return f'''<div class="folha hoje-tab"><table>
          <caption class="so-leitor">{len(TODOS)} exames, com o último valor de cada um</caption>
          <thead><tr><th scope="col">Exame</th><th scope="col" class="d">Último valor</th><th scope="col">Unidade</th><th scope="col">Coleta</th></tr></thead>
          <tbody>{linhas}</tbody>
        </table></div>'''


def lista_hoje_c(codigo, legenda):
    corpo = topo_c('Exames. Só valores conferidos') + svg_entrada(codigo, 1440, 900, 108, 'M72 82 L72 204') + f'''
    <main>
    <div class="cab-l"><h2 class="r">Exames</h2><p>{len(TODOS)} exames, em ordem alfabética, com o último valor de cada um. O nome abre o gráfico do exame.</p></div>
    <div class="eixo-l"></div>
    <ol class="fio">
      <li class="fio-item fim hoje">
        <span class="ponto"></span>
        {tabela_hoje()}
      </li>
    </ol>
    </main>'''
    return quadro(codigo, legenda, 'c ex-c ls lh', corpo, '.5')


# ------------------------------------------------------------------ a lista, telefone
def lista_t():
    top = 84 + 14 + 52                      # topo curto, margem e cabeçalho
    eixo_top, ye = top, top + 34
    linhas_top = top + 42
    xano = tx(ANO, TX0, TX1)
    itens = []
    for i, ex in enumerate(EXAMES):
        R = linhas_top + i * G_T['H']
        itens.append(f'''
        <li class="linha">
          <div class="topo-l"><h3><a href="#">{ex["nome"]}</a></h3><p class="ult"><span class="so-leitor">Último valor: </span><span class="r">{num(ex["v"][-1], ex["casas"])}</span><span class="un">{ex["un"]}</span></p></div>
          <p class="meta dt"><span class="so-leitor">Coleta do último valor: </span>{dbr(D3)}</p>
          {mini(ex, 'lista-t', R, G_T)}
        </li>''')
    fim_linhas = linhas_top + len(EXAMES) * G_T['H']
    CONTAS.append(f'lista-t: fio desce em x 28 até y {f(ye - 16)}, dobra com raio 16 e corre em y {f(ye)} de x 44 a {TX1}; '
                  f'marca de 2024 em x {f(xano)}; linhas de y {linhas_top} a {fim_linhas}')
    corpo = topo_t('Exames') + entrada_eixo('lt', 390, 844, 84, 28, 66, ye, TX1, 16) + f'''
    <main>
    <div class="cab-l"><h2 class="r">Exames</h2><p>4 com mais de um valor, em ordem alfabética</p></div>
    <div class="partitura">
      <div class="eixo-tempo">{eixo_svg(390, 42, 34, TX0, xano, 't')}</div>
      <ul class="linhas">{''.join(itens)}
        <li class="linha um-t"><p><strong>10 com um valor só</strong>O gráfico aparece com o segundo valor</p><button class="btn fraco" aria-label="Ver os 10 exames com um valor só">Ver os 10</button></li>
      </ul>
    </div>
    </main>''' + DOCA_T
    leg = ('Lista de exames, telefone, 390 x 844. A mãe, responsável. O mesmo arranjo do computador, apertado: o fio desce da pipa, dobra '
           'e vira o eixo do tempo no alto, com 2023 e 2024 escritos; cada exame é uma linha com o nome e o último valor em cima, a data '
           'do último valor embaixo dele, e o gráfico pequeno pendurado no eixo, nas mesmas posições x do gráfico aberto (de 56 a 318). '
           'O traço do ano passa só na faixa do gráfico de cada linha, porque o nome cruza o x do ano. Os 10 exames de um valor só ficam '
           'numa linha, a um toque. Hoje o back manda só o último valor de cada exame, e os pontos pedem uma leitura por exame; ' + PEDIDO)
    return quadro('lista-t', leg, 't ex-t ls', corpo, '.5')


# ------------------------------------------------------------------ o gráfico aberto, computador
T_C, H_C = 228, 470          # o gráfico começa em y 228 da tela
PY0_C, PY1_C, YE_C = 52, 372, 402   # área dos valores de y 280 a 600 na tela (320 px); o eixo do tempo em 630


def cab_c(n, d0, dn):
    return f'''
    <div class="cab">
      <a class="volta" href="#">Todos os exames</a>
      <h2 class="r">Hemoglobina glicada (HbA1c)</h2>
      <p class="meta">Em %. {n} valores, de {dbr(d0)} a {dbr(dn)}.</p>
    </div>'''


def escala_c(lo, hi):
    return (f'<p class="escala">Escala: o eixo vai de um quarto abaixo do menor valor a um quarto acima do maior '
            f'(aqui, de {num(lo, 2)} a {num(hi, 2)} %), em todo exame. Não começa em zero, então diferenças pequenas '
            f'parecem maiores do que são: leia os números escritos.</p>')


def enviado(p):
    if p['quem'] == 'Você':
        return 'Você'
    return f'{p["quem"]}<span class="nota">{p["nota"]}</span>' if p['nota'] else p['quem']


def tabela_c(codigo, pontos):
    linhas = []
    for p in pontos:
        acoes = []
        if p['ver']:
            acoes.append(f'<a href="#" aria-label="Ver o laudo de {dbr(p["d"])}">Ver o laudo</a>')
        if p['baixa']:
            acoes.append(f'<a href="#" aria-label="Baixar o laudo de {dbr(p["d"])}">Baixar o laudo</a>')
        linhas.append(f'<tr><th scope="row">{dbr(p["d"])}</th><td class="d">{num(p["v"], 1)}</td><td>{p["lab"]}</td>'
                      f'<td>{p["ref"]}</td><td class="quem">{enviado(p)}</td><td class="acoes-l">{"".join(acoes)}</td></tr>')
    return f'''
    <section class="tab-sec" aria-labelledby="{codigo}-tab">
      <h3 class="r" id="{codigo}-tab">Os {len(pontos)} valores, em tabela</h3>
      <div class="folha tabela">
        <table>
          <thead><tr><th scope="col">Data da coleta</th><th scope="col" class="d">Valor, em %</th><th scope="col">Laboratório</th><th scope="col">Referência impressa no laudo</th><th scope="col">Enviado por</th><th scope="col">Laudo</th></tr></thead>
          <tbody>{''.join(linhas)}</tbody>
        </table>
      </div>
    </section>'''


def tela_grafico_c(codigo, legenda, pontos=A1C_PONTOS, sel=None, balao_fn=None, abaixo='tabela'):
    svg, pts, (lo, hi) = grafico(pontos, 1440, H_C, CX0, CX1, PY0_C, PY1_C, YE_C, T_C, codigo, sel=sel)
    balao = balao_fn(pts, pontos) if balao_fn else ''
    # unidades-c: as duas referências ficam no alto, à direita, acima da linha do gráfico; a tabela segue embaixo
    corpo = (topo_c('Exames. Só valores conferidos')
             + entrada_eixo(codigo, 1440, 900, 108, 72, 82, YE_C + T_C, CX1, 24)
             + '\n    <main>'
             + cab_c(len(pontos), pontos[0]['d'], pontos[-1]['d'])
             + (REFS_C if abaixo == 'refs' else '')
             + f'\n    <figure class="grafico" style="height:{H_C}px">{svg}{balao}</figure>'
             + escala_c(lo, hi) + tabela_c(codigo, pontos) + '\n    </main>')
    return quadro(codigo, legenda, 'c ex-c cv', corpo, '.4')


def balao_em(x, y_baixo, liga_ate, esquerda, largura, miolo, ident, cls=''):
    """Balão de papel acima da linha, preso ao ponto por um traço de 1 px. Posição em coordenadas do gráfico:
    o pé do balão fica em y_baixo e o traço desce dali até liga_ate, logo acima do rótulo ou do anel do ponto."""
    CONTAS.append(f'balão{cls}: pé em y {f(y_baixo + T_C)} da tela, de x {f(esquerda)} a {f(esquerda + largura)}; traço até y {f(liga_ate + T_C)}')
    return f'''
      <span class="ligacao" style="left:{f(x - .5)}px;top:{f(y_baixo)}px;height:{f(liga_ate - y_baixo)}px" aria-hidden="true"></span>
      <div class="folha balao{cls}" style="left:{f(esquerda)}px;bottom:{f(H_C - y_baixo)}px;width:{largura}px" role="dialog" aria-labelledby="{ident}">
        {miolo}
      </div>'''


def topo_balao(ident, titulo, dt):
    return (f'<div class="b-topo"><h3 class="r" id="{ident}">{titulo}</h3>'
            f'<button class="btn fraco" aria-label="Fechar o valor de {dt}">Fechar</button></div>')


def meio_balao(p):
    return (f'<div class="b-meio"><p class="b-val"><span class="r">{num(p["v"], 1)}</span><span class="un">%</span></p>'
            f'<div><p class="b-linha">{p["lab"]}</p><p class="b-linha">Referência impressa neste laudo: {p["ref"]}</p></div></div>')


def balao_ponto(pts, pontos):
    x, y = pts[2]
    p = pontos[2]
    miolo = (topo_balao('pc-tit', dbr(p['d']), dbr(p['d'])) + meio_balao(p)
             + '<p class="b-texto">Enviado por você.</p>'
             + '<div class="b-acoes"><a class="btn" href="#">Ver o laudo</a><button class="btn sec">Baixar o laudo</button></div>')
    # o rótulo do ponto escolhido desce: o balão para 28 px acima do ponto, com o canto direito 28 px depois dele
    return balao_em(x, y - 28, y - 15, x + 28 - 480, 480, miolo, 'pc-tit')


def balao_familia(pts, pontos):
    x, y = pts[1]
    p = pontos[1]
    miolo = (topo_balao('pf-tit', dbr(p['d']), dbr(p['d'])) + meio_balao(p)
             + f'<p class="b-texto">Enviado pela família, {SEM_MEDICO}. No laudo, você confere também.</p>'
             + '<div class="b-acoes"><a class="btn" href="#">Ver o laudo</a></div>')
    # o rótulo "5,0" fica embaixo do ponto: o balão para acima do anel e abre para a direita, sem cobrir a linha
    return balao_em(x, y - 44, y - 16, x - 24, 520, miolo, 'pf-tit')


def balao_baixar(estado):
    def fn(pts, pontos):
        x, y = pts[2]
        p = pontos[2]
        fecha = 'Fechar' if estado in ('travado', 'muitos') else 'Cancelar'
        rot_fecha = 'Fechar o aviso de download' if fecha == 'Fechar' else 'Cancelar o download'
        topo = (f'<div class="b-topo"><h3 class="r" id="bx-{estado}">Baixar o laudo de {dbr(p["d"])}</h3>'
                f'<button class="btn fraco" aria-label="{rot_fecha}">{fecha}</button></div>')
        if estado == 'pedir':
            miolo = '''
        <p class="b-texto">Mandamos agora um código de 6 números por SMS para o celular da sua conta. Ele vale por 10&nbsp;minutos.</p>
        <label class="rotulo-campo" for="bx-c">Código do SMS</label>
        <div class="b-campo"><div class="campo em-uso"><input id="bx-c" inputmode="numeric" autocomplete="one-time-code" enterkeyhint="done" placeholder="000000"></div><button class="btn">Confirmar e baixar</button><button class="linkish">Mandar outro código</button></div>
        <p class="meta">Neste aparelho, os downloads de hoje não pedem o código de novo. Cada download fica no registro de acessos que a família vê, com o seu nome e a hora.</p>'''
        elif estado == 'erro':
            miolo = '''
        <p class="b-texto">Mandamos um código de 6 números por SMS para o celular da sua conta. Ele vale por 10&nbsp;minutos.</p>
        <label class="rotulo-campo" for="bx-e">Código do SMS</label>
        <div class="b-campo"><div class="campo errado"><input id="bx-e" inputmode="numeric" value="482193" aria-describedby="bx-em" aria-invalid="true"></div><button class="btn">Confirmar e baixar</button><button class="linkish">Mandar outro código</button></div>
        <p class="b-erro" id="bx-em" role="alert"><strong>Código não aceito.</strong> Pode estar errado ou vencido. Depois de 5 erros, o código para de valer, e um novo só sai 10 minutos depois.</p>'''
        elif estado == 'muitos':
            miolo = '''
        <p class="b-erro" role="alert"><strong>Muitos pedidos a partir desta rede agora.</strong></p>
        <p class="b-texto">Entrar e pedir código contam juntos, e passaram do limite do último minuto. Espere um minuto e peça o código de novo. Ver o laudo continua liberado.</p>
        <div class="b-acoes"><button class="btn sec">Pedir o código de novo</button><a class="btn fraco" href="#">Ver o laudo</a></div>'''
        else:
            miolo = '''
        <p class="b-erro"><strong>Downloads parados por enquanto.</strong></p>
        <p class="b-texto">Um contato da sua conta foi trocado nas últimas 24 horas. Os downloads voltam 24 horas depois da troca, e o código do SMS não muda esse prazo. Ver o laudo continua liberado.</p>
        <div class="b-acoes"><a class="btn sec" href="#">Ver o laudo</a></div>'''
        return balao_em(x, y - 28, y - 15, x + 28 - 600, 600, topo + miolo, f'bx-{estado}', ' baixar')
    return fn


REFS_C = f'''
    <section class="folha refs-c" aria-labelledby="refs-tit">
      <h3 class="r" id="refs-tit">Referência impressa em cada laudo</h3>
      <div class="refs-par">
        <div><p class="rl-nome">{QUEL}</p><p class="meta">Laudos de 11/04/2023 e 17/10/2023</p><p class="rl-txt">4,0 a 5,6 %</p></div>
        <div><p class="rl-nome">{LUME}</p><p class="meta">Laudo de 12/08/2024</p><p class="rl-txt">4,0 - 5,6</p></div>
      </div>
      <p class="meta">Cada uma como o laudo imprimiu; a da Lumeral não traz a unidade. Os valores do gráfico estão em %. A tela não escolhe uma das duas, e o gráfico não desenha nenhuma.</p>
    </section>'''


# ------------------------------------------------------------------ o gráfico aberto, telefone
T_T, H_T = 196, 286
PY0_T, PY1_T, YE_T = 40, 220, 246   # área dos valores de y 236 a 416 na tela (180 px); eixo do tempo em 442

# A mãe vê a mesma série: os laudos da família foram enviados por ela; o da Lumeral, pela médica.
A1C_MAE = [dict(p, quem='Você') if p['quem'] == 'Família' else dict(p, quem=MEDICA) for p in A1C_PONTOS]


def tabela_t(codigo, pontos):
    linhas = ''.join(
        f'<li><button class="linha-pt" aria-label="Abrir o valor de {dbr(p["d"])}: {num(p["v"], 1)} %, {p["lab"]}">'
        f'<span class="c1">{dbr(p["d"])}</span><span class="c2">{num(p["v"], 1)} %</span><span class="c3">{p["lab"]}</span></button></li>'
        for p in pontos)
    return f'''
    <section class="tab-t" aria-labelledby="{codigo}-tab">
      <h3 id="{codigo}-tab">Os {len(pontos)} valores <span>Toque numa linha para abrir</span></h3>
      <ul>{linhas}</ul>
    </section>'''


def tela_grafico_t(codigo, legenda, sel=None, folha=''):
    pontos = A1C_MAE
    svg, pts, (lo, hi) = grafico(pontos, 390, H_T, TX0, TX1, PY0_T, PY1_T, YE_T, T_T, codigo, sel=sel, labs=False, xm=348)
    corpo = (topo_t('Exames')
             + entrada_eixo(codigo, 390, 844, 84, 28, 66, YE_T + T_T, TX1, 16)
             + f'''
    <main>
    <div class="cab">
      <a class="volta" href="#">Todos os exames</a>
      <h2 class="r">Hemoglobina glicada (HbA1c)</h2>
      <p class="meta">Em %. 3 valores, de {dbr(D1)} a {dbr(D3)}</p>
    </div>'''
             + f'<figure class="grafico" style="height:{H_T}px">{svg}</figure>'
             + f'<p class="escala">O eixo vai de um quarto abaixo do menor valor a um quarto acima do maior ({num(lo, 2)} a {num(hi, 2)} %). '
               f'Não começa em zero: leia os números.</p>'
             + tabela_t(codigo, pontos) + '\n    </main>'
             + (folha if folha else DOCA_T))
    return quadro(codigo, legenda, 't ex-t cv', corpo, '.4')


def quem_t(p):
    if p['quem'] == 'Você':
        return f'Enviado por você, {p["nota"]}.' if p['nota'] else 'Enviado por você.'
    return f'Enviado por {p["quem"]}.'


def folha_ponto_t(p):
    return f'''
    <div class="doca folha-ponto" role="dialog" aria-modal="true" aria-labelledby="pt-tit">
      <div class="fp-topo"><h3 class="r" id="pt-tit">{dbr(p["d"])}</h3><button class="btn fraco" aria-label="Fechar o valor de {dbr(p["d"])}">Fechar</button></div>
      <p class="b-val"><span class="r">{num(p["v"], 1)}</span><span class="un">%</span></p>
      <p class="b-linha">{p["lab"]}</p>
      <p class="b-linha">Referência impressa neste laudo: {p["ref"]}</p>
      <p class="b-linha quem-t">{quem_t(p)}</p>
      <div class="fp-acoes"><a class="btn alto" href="#">Ver o laudo</a><button class="btn sec alto">Baixar o laudo</button></div>
    </div>'''


def folha_baixar_t(p):
    return f'''
    <div class="doca folha-ponto folha-baixar" role="dialog" aria-modal="true" aria-labelledby="bt-tit">
      <h3 class="r" id="bt-tit">Baixar o laudo de {dbr(p["d"])}</h3>
      <p class="b-texto">Mandamos agora um código de 6 números por SMS para o celular da sua conta. Ele vale por 10&nbsp;minutos.</p>
      <label class="rotulo-campo" for="bt-c">Código do SMS</label>
      <div class="campo em-uso"><input id="bt-c" inputmode="numeric" autocomplete="one-time-code" enterkeyhint="done" placeholder="000000"></div>
      <button class="btn alto cheio">Confirmar e baixar</button>
      <div class="bt-pe"><button class="linkish">Mandar outro código</button><button class="btn fraco" aria-label="Cancelar o download">Cancelar</button></div>
      <p class="meta">Neste aparelho, os downloads de hoje não pedem o código de novo.</p>
    </div>'''


# ------------------------------------------------------------------ vazio e escola
def tela_vazio_c():
    corpo = topo_c('Exames. Só valores conferidos') + svg_entrada('vc', 1440, 900, 108, 'M72 82 L72 204') + '''
    <main>
    <div class="cab-l"><h2 class="r">Exames</h2><p>Nenhum valor conferido ainda</p></div>
    <div class="eixo-l"></div>
    <ol class="fio">
      <li class="fio-item futuro fim vazio">
        <span class="ponto"></span>
        <div class="folha vazio-folha">
          <h3 class="r">Ainda não há exame conferido</h3>
          <p>Cada valor conferido vira um ponto aqui; com dois valores do mesmo exame, ele ganha gráfico. Laudo lido sem dúvida entra direto. Laudo com dúvida entra quando quem enviou confirmar o laudo, de uma vez.</p>
          <div class="acoes"><button class="btn">Enviar documento</button><span class="meta">PDF do laudo, até 50 MB</span></div>
        </div>
      </li>
    </ol>
    </main>'''
    return quadro('vazio-c', 'Nenhum valor conferido, computador, 1440 x 900. Dra. Iolanda Ferraz Quintal. Sem gráfico de exemplo. O ponto vazado é o que ainda não aconteceu. '
                  'Sem valor não há tempo para mostrar, então aqui o fio não vira eixo.',
                  'c ex-c ls', corpo, '.5')


def tela_vazio_t():
    corpo = topo_t('Exames') + svg_entrada('vt', 390, 844, 84, 'M28 66 L28 178') + '''
    <main>
    <div class="cab-l"><h2 class="r">Exames</h2><p>Nenhum valor conferido ainda</p></div>
    <div class="eixo-l"></div>
    <ol class="fio">
      <li class="fio-item futuro fim vazio">
        <span class="ponto"></span>
        <div class="folha vazio-folha">
          <h3 class="r">Ainda não há exame conferido</h3>
          <p>Cada valor conferido vira um ponto aqui; com dois valores do mesmo exame, ele ganha gráfico.</p>
          <p>Para começar, toque em Enviar documento, aqui embaixo, e escolha o PDF do laudo.</p>
        </div>
      </li>
    </ol>
    </main>''' + DOCA_T
    return quadro('vazio-t', 'Nenhum valor conferido, telefone, 390 x 844. A mãe, responsável. A ação é a da doca.', 't ex-t ls', corpo, '.5')


def tela_escola_c():
    corpo = topo_c('Endereço não encontrado', com_nav=False, quem='Escola Girassol de Exemplo') + svg_entrada('ec', 1440, 900, 108, 'M72 82 L72 204') + '''
    <main>
    <div class="cab-l"></div>
    <div class="eixo-l"></div>
    <ol class="fio">
      <li class="fio-item fim vazio">
        <span class="ponto"></span>
        <div class="folha vazio-folha">
          <h2 class="r">Não encontramos esta página</h2>
          <p>Confira o endereço ou volte para a tela da escola.</p>
          <div class="acoes"><a class="btn" href="#">Ir para a tela da escola</a></div>
        </div>
      </li>
    </ol>
    </main>'''
    leg = ('Escola tentando abrir o endereço de Exames, computador, 1440 x 900. Escola Girassol de Exemplo. A escola não tem navegação de seções '
           '(tem uma tela só) e nunca vê exame. O back responde 404 igual para "não existe" e "sem permissão", e o texto também não revela nada. '
           'O front decide pelo perfil e nem chama a rota de exames: chamar gravaria "negado" no registro de acessos da família.')
    return quadro('escola-c', leg, 'c ex-c ls', corpo, '.5')


CSS = Path(__file__).with_name('40-exames.css').read_text(encoding='utf-8')

PONTO_HOJE = ('Cada ponto traz quem enviou e o que quem olha pode fazer com o laudo: a médica vê a página dos laudos da família, '
              'que ela confere também, e baixa só o que ela enviou. Hoje o back não traz no ponto quem enviou nem o que a pessoa pode '
              'fazer, e não mostra à médica a página do laudo da família sem a família liberar; ' + PEDIDO)
FAMILIA_HOJE = ('Os dois laudos da Quelvara foram enviados pela família e ainda não têm a conferência do médico: a tabela diz isso em '
                'texto, embaixo de "Família", sem cor e sem ícone, e o gráfico não marca nada. ')
BAIXAR_HOJE = ('Hoje o back pede o código do dia antes de conferir quem pode baixar: quem não pode recebe o SMS, digita e só então leva '
               '"não encontrado"; ' + PEDIDO)

partes = [
    lista_c('lista-c',
            'Lista com gráficos pequenos, computador, 1440 x 900. Dra. Iolanda Ferraz Quintal. É o quadro principal de Exames. O fio desce da '
            'pipa, dobra e corre na horizontal como o eixo do tempo, acima das linhas, com 2023 e 2024 escritos em cima dele; da virada '
            'do ano desce um traço de 1 px por todas as linhas, para ler o tempo na vertical. Cada exame é uma linha sobre o campo (nome, '
            'gráfico pequeno, último valor e data), separada por 1 px; a folha branca aparece só na linha com o mouse ou o foco. Os gráficos '
            'pequenos ficam pendurados no eixo, nas mesmas posições x do gráfico aberto (11/04/2023 em 223, 17/10/2023 em 591,7, '
            '12/08/2024 em 1177). O eixo fica acima do primeiro nome e nunca na altura de um valor. Hoje o back manda só o último valor de '
            'cada exame, e os pontos pedem uma leitura por exame (15 leituras ao abrir, cada uma no registro de acessos da família); ' + PEDIDO),
    lista_hoje_c('lista-hoje-c',
                 'Como é com o back de hoje: lista de exames, computador, 1440 x 900. Dra. Iolanda Ferraz Quintal. Uma leitura só ao abrir '
                 '(GET /exams): o último valor e a data de cada exame, sem gráfico pequeno, sem contar valores e sem separar "um valor só". O '
                 'gráfico fica a um clique no nome, e cada gráfico aberto é uma leitura a mais no registro de acessos. A ordem alfabética é '
                 'feita no front (o back ordena pelo código). A unidade é a que o back manda em cada exame: a do catálogo, em que o valor foi '
                 'gravado, e não a impressa no laudo. Fica até o pedido enviado ao Kristen em 28/11 ser atendido.'),
    lista_t(),
    tela_grafico_c('curva-c',
                   'Hemoglobina glicada aberta, computador, 1440 x 900. Dra. Iolanda Ferraz Quintal. O fio desce da pipa pela margem, dobra '
                   'com o mesmo raio da lista e vira o eixo do tempo embaixo do gráfico; as datas ficam nas mesmas posições x da lista. A '
                   'linha do gráfico começa no primeiro ponto. Nenhum ponto em destaque. A tabela continua abaixo da dobra. ' + FAMILIA_HOJE + PONTO_HOJE),
    tela_grafico_t('curva-t',
                   'Hemoglobina glicada aberta, telefone, 390 x 844. A mãe, responsável. As datas ficam nas mesmas posições x da lista do '
                   'telefone. Cada ponto tem alvo de toque de 44 px, e cada linha da tabela abre a mesma folha do ponto.'),
    tela_grafico_c('ponto-c',
                   'Um ponto escolhido, computador, 1440 x 900. Dra. Iolanda Ferraz Quintal, que enviou o laudo de 12/08/2024: vê e baixa. O '
                   'balão fica acima da linha, preso ao ponto, e diz quem enviou. ' + PONTO_HOJE,
                   sel=2, balao_fn=balao_ponto),
    tela_grafico_c('ponto-familia-c',
                   'Ponto de um laudo da família, computador, 1440 x 900. Dra. Iolanda Ferraz Quintal escolheu o valor de 17/10/2023, de um laudo '
                   f'que a família enviou e conferiu, {SEM_MEDICO}. "Ver o laudo" abre a página, onde ela pode conferir também (20-conferir.html, '
                   'quadro familia-c). Baixar não aparece: só quem enviou baixa. ' + PONTO_HOJE,
                   sel=1, balao_fn=balao_familia),
    tela_grafico_t('ponto-t',
                   'Um ponto escolhido, telefone, 390 x 844. A mãe, responsável: abre e baixa qualquer laudo do filho, então os dois botões aparecem '
                   f'sempre para ela. O laudo é dela e está {SEM_MEDICO}. A folha prende o foco (aria-modal) e "Fechar" devolve o foco ao ponto. '
                   'Hoje o back não traz no ponto quem enviou; ' + PEDIDO,
                   sel=1, folha=folha_ponto_t(A1C_MAE[1])),
    lista_c('aguardando-c',
            'Laudo aguardando confirmação, computador, 1440 x 900. Dra. Iolanda Ferraz Quintal enviou hoje o laudo da cena (Quelvara, '
            '2 páginas, 23 valores: 17 na página 1 e 6 na página 2), e 2 valores ficaram em dúvida. O aviso pendura no fio, antes de ele '
            'virar o eixo, com o único ponto aceso da tela e o botão principal. Os valores entram em Exames de uma vez, quando ela confirmar '
            'o laudo: uma confirmação por laudo, não por página. Os 10 exames de um valor só continuam abaixo da dobra. Hoje o back não diz '
            'na linha do tempo de quem é o laudo aguardando, que laboratório, quantos valores faltam nem quem confere, e grava os valores '
            'página por página; ' + PEDIDO,
            aviso=True),
    tela_grafico_c('depois-c',
                   'Depois da cena, computador, 1440 x 900. Dra. Iolanda Ferraz Quintal confirmou o laudo da Quelvara, uma vez para as 2 páginas: '
                   '22 valores conferidos estão em Exames e 1 (o GAMA GT, de nome não reconhecido) ficou guardado sem gráfico. O 5,1 de 19/03/2024 '
                   'entrou no gráfico na data da coleta, entre 17/10/2023 e 12/08/2024, enviado por ela. O último valor continua 5,4. A escala '
                   'não mudou, porque o menor e o maior valor são os mesmos. ' + FAMILIA_HOJE + PONTO_HOJE,
                   pontos=A1C_CENA),
    tela_grafico_c('unidades-c',
                   'Referências impressas diferentes, computador, 1440 x 900. Dra. Iolanda Ferraz Quintal. As duas aparecem como texto, cada uma como '
                   'o laudo imprimiu, no alto e acima da linha do gráfico, sem escolher uma; a tabela continua abaixo da dobra. A série devolve tudo '
                   'numa unidade só (a do catálogo) e não diz em que unidade cada laudo imprimiu: avisar quando a referência vier em outra unidade '
                   'depende de o back devolver a unidade impressa em cada ponto, que não está na lista de 28/11.',
                   abaixo='refs'),
    tela_grafico_c('baixar-c',
                   'Baixar com o código do SMS, computador, 1440 x 900. Dra. Iolanda Ferraz Quintal enviou o laudo de 12/08/2024 e por isso pode '
                   'baixá-lo; o botão só aparece para quem pode. Ao tocar em Baixar, o back conferiu quem pode e pediu o código do dia, e a tela '
                   'pediu o SMS uma vez só. ' + BAIXAR_HOJE,
                   sel=2, balao_fn=balao_baixar('pedir')),
    tela_grafico_c('baixar-erro-c',
                   'Código errado, computador, 1440 x 900. O pedido de confirmação respondeu 400 codigo_invalido. O back não diz quantas tentativas '
                   'sobram (são 5): o front conta os erros. Pedir outro código não zera a conta; com os 5 erros gastos, nenhum SMS sai até 10 minutos '
                   'depois do último código, e a tela diz "Espere 10 minutos e peça outro código". Hoje o back de origin/kristina zera a conta ao '
                   'pedir outro (a correção está em origin/arthur-correcoes-back); ' + PEDIDO,
                   sel=2, balao_fn=balao_baixar('erro')),
    tela_grafico_c('baixar-travado-c',
                   'Downloads parados, computador, 1440 x 900. O download respondeu 423 downloads_travados: um contato da conta foi trocado nas últimas '
                   '24 horas. O back não diz a hora em que voltam; a tela diz a regra.',
                   sel=2, balao_fn=balao_baixar('travado')),
    tela_grafico_c('muitos-pedidos-c',
                   'Muitos pedidos, computador, 1440 x 900. Quadro novo. Dra. Iolanda tocou em Baixar e o pedido do código respondeu 429: o back '
                   'aceita 5 pedidos por minuto a partir do mesmo endereço de rede, somando entrar, pedir código e confirmar código, e não diz '
                   'quando libera. A tela diz "Espere um minuto", não pede o código sozinha de novo e deixa "Ver o laudo", que não passa pelo código. '
                   'O botão do balão é de contorno: não há principal enquanto a pessoa espera.',
                   sel=2, balao_fn=balao_baixar('muitos')),
    tela_grafico_t('baixar-t',
                   'Baixar com o código do SMS, telefone, 390 x 844. Quadro novo. A mãe, responsável, tocou em "Baixar o laudo" na folha do valor '
                   'de 17/10/2023: ela baixa qualquer laudo do filho. A folha troca de conteúdo no mesmo lugar, com o campo em uso, o botão '
                   'principal largo e "Mandar outro código" e "Cancelar" com 44 px de toque. O teclado numérico (não desenhado) abre por baixo e '
                   'empurra a folha para cima, com o campo e o botão à vista. A tela pediu o SMS uma vez só. ' + BAIXAR_HOJE,
                   sel=1, folha=folha_baixar_t(A1C_MAE[1])),
    tela_vazio_c(),
    tela_vazio_t(),
    tela_escola_c(),
]

# Conferência de um ponto: o tempo da lista e o do gráfico aberto são o mesmo.
for nome, x0, x1 in (('computador', CX0, CX1), ('telefone', TX0, TX1)):
    CONTAS.append(f'conferência, {nome}: 11/04/2023 está a {(D1 - T0).days} dias de {dbr(T0)}, x = {x0} + {(D1 - T0).days}/{DIAS} x {x1 - x0} '
                  f'= {f(tx(D1, x0, x1))}; 01/01/2024 a {(ANO - T0).days} dias, x = {f(tx(ANO, x0, x1))}; '
                  f'12/08/2024 a {(D3 - T0).days} dias, x = {f(tx(D3, x0, x1))}')

HTML = f'''<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Exames e gráficos</title>
<link rel="stylesheet" href="ideias/base.css">
<link rel="stylesheet" href="fio.css">
<script src="fio.js"></script>
<style>
{CSS}
</style>
</head>
<body>
<div class="folha-da-ideia">
  <header><h1>Exames: o gráfico de cada exame</h1><p>Fluxo 2, no sistema do fio, rodada 2 (28/11/2026), desenhado para o back corrigido: a legenda de cada quadro diz o que o back de hoje ainda não faz. Na lista, o fio desce da pipa, dobra e vira o eixo do tempo comum aos gráficos pequenos, que ficam pendurados nele; no gráfico aberto, o mesmo fio vira o eixo embaixo do gráfico, com as datas nas mesmas posições. A linha do gráfico é o mesmo traço, parando antes de cada ponto, com o valor escrito ao lado. Só valor conferido entra. A referência aparece só como texto copiado do laudo. A escala é a mesma em todo exame: de um quarto abaixo do menor valor a um quarto acima do maior. Só dado fictício.</p></header>
{''.join(partes)}
</div>
</body>
</html>
'''

SAIDA.write_text(HTML, encoding='utf-8')
for c in CONTAS:
    sys.stdout.buffer.write((c + '\n').encode('utf-8'))
sys.stdout.buffer.write(f'{len(CONTAS)} contas de posição\nok {len(HTML)}\n'.encode('utf-8'))
