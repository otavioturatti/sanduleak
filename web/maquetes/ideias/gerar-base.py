# Gera web/maquetes/ideias/base.css a partir dos arquivos da marca em identidade/marca.
# Uso (da raiz do repositório): python -I web/maquetes/ideias/gerar-base.py .
# O molde é base-modelo.css, ao lado deste arquivo.
import re
import sys
import urllib.parse
from pathlib import Path

raiz = Path(sys.argv[1])
marca = raiz / 'identidade' / 'marca'
saida = raiz / 'web' / 'maquetes' / 'ideias' / 'base.css'


def svg_limpo(caminho: Path, cor: str = '#000') -> tuple[str, str]:
    """Devolve (viewBox, svg mínimo em uma cor) sem título, sem fundo."""
    s = caminho.read_text(encoding='utf-8')
    vb = re.search(r'viewBox="([^"]+)"', s).group(1)
    s = re.sub(r'<title>.*?</title>', '', s, flags=re.S)
    s = re.sub(r'<rect[^>]*/>', '', s)
    s = re.sub(r'fill="[^"]*"', f'fill="{cor}"', s)
    s = re.sub(r'\s(role|aria-label|width|height)="[^"]*"', '', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return vb, s


def uri(svg: str) -> str:
    # Aspas simples nos atributos: a dupla fecharia o url("...") do CSS.
    svg = svg.replace('"', "'")
    return 'data:image/svg+xml,' + urllib.parse.quote(svg, safe=" =:/;,'")


def proporcao(vb: str) -> str:
    _, _, w, h = vb.split()
    return f'{w} / {h}'


mascaras = {
    'marca-h': marca / 'svg' / 'sanduleak-horizontal.svg',
    'marca-v': marca / 'svg' / 'sanduleak-vertical.svg',
    'marca-palavra': marca / 'svg' / 'sanduleak-palavra.svg',
    'simbolo': marca / 'svg' / 'sanduleak-simbolo.svg',
    'reduzido': marca / 'svg' / 'sanduleak-reduzido.svg',
    'pipa': marca / 'elementos' / 'sanduleak-pipa.svg',
    'constelacao': marca / 'elementos' / 'sanduleak-constelacao.svg',
    'estrela': marca / 'elementos' / 'sanduleak-estrela.svg',
}

blocos_mascara = []
for nome, caminho in mascaras.items():
    vb, svg = svg_limpo(caminho)
    blocos_mascara.append(
        f'.{nome} {{ display: inline-block; aspect-ratio: {proporcao(vb)}; background-color: currentColor;\n'
        f'  -webkit-mask: url("{uri(svg)}") no-repeat center / contain;\n'
        f'  mask: url("{uri(svg)}") no-repeat center / contain; }}'
    )

# Céu: o ladrilho do padrão de estrelas, sem o fundo, em três tons.
_, ceu_base = svg_limpo(marca / 'padrao' / 'padrao-escuro.svg', cor='COR')
ceus = {
    'ceu-noite': '#17877A',   # estrelas Petróleo sobre Petróleo escuro (como no site)
    'ceu-fundo': '#1D4549',   # estrelas quase apagadas sobre Petróleo escuro
    'ceu-claro': '#CFE6E1',   # estrelas suaves sobre Petróleo claro
    'ceu-branco': '#FFFFFF',  # estrelas brancas, para Petróleo forte (usar com opacidade baixa no elemento)
}
blocos_ceu = []
for nome, cor in ceus.items():
    svg = ceu_base.replace('COR', cor)
    blocos_ceu.append(f'.{nome} {{ background-image: url("{uri(svg)}"); background-size: 240px 240px; }}')

css = open(Path(__file__).with_name('base-modelo.css'), encoding='utf-8').read()
css = css.replace('/*MASCARAS*/', '\n'.join(blocos_mascara)).replace('/*CEUS*/', '\n'.join(blocos_ceu))
saida.parent.mkdir(parents=True, exist_ok=True)
saida.write_text(css, encoding='utf-8', newline='\n')
print('base.css gerado:', saida, len(css), 'caracteres')
