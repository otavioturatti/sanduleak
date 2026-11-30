# Gera web/maquetes/ceu.css: o céu das telas, feito com a estrela da marca em três profundidades.
# Uso (da raiz do repositório): python -I web/maquetes/geradores/gerar-ceu.py .
#
# Por que existe: no padrão da marca as estrelas do fundo têm o tamanho e o tom das três estrelas da
# constelação (família, saúde, escola), e as duas coisas se confundiam. Aqui o fundo vira céu de verdade:
# estrelas bem menores e mais apagadas, espalhadas sem grade, em três camadas que andam em velocidades
# diferentes, e algumas poucas cintilam devagar. As três da constelação ficam sozinhas no tamanho e na luz.
# As posições saem de uma semente fixa: o céu é sempre o mesmo.
import random
import re
import sys
import urllib.parse
from pathlib import Path

raiz = Path(sys.argv[1])
estrela = (raiz / 'identidade' / 'marca' / 'elementos' / 'sanduleak-estrela.svg').read_text(encoding='utf-8')
caminho = re.search(r'<path[^>]* d="([^"]+)"', estrela).group(1)
LADO = 608  # a estrela da marca vem numa caixa de 608 x 608


def ladrilho(tam: int, quantas: int, menor: float, maior: float, cor: str, semente: int, folga: float) -> str:
    """Um ladrilho quadrado com estrelas espalhadas, sem duas coladas e sem nenhuma cortada na borda."""
    r = random.Random(semente)
    postas: list[tuple[float, float, float]] = []
    tentativas = 0
    while len(postas) < quantas and tentativas < 4000:
        tentativas += 1
        t = round(r.uniform(menor, maior), 1)
        x = round(r.uniform(2, tam - t - 2), 1)
        y = round(r.uniform(2, tam - t - 2), 1)
        if all((x - a) ** 2 + (y - b) ** 2 > (folga + (t + c) / 2) ** 2 for a, b, c in postas):
            postas.append((x, y, t))
    partes = [
        f"<path fill='{cor}' transform='translate({x} {y}) scale({round(t / LADO, 5)})' d='{caminho}'/>"
        for x, y, t in postas
    ]
    svg = f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {tam} {tam}'>{''.join(partes)}</svg>"
    return 'data:image/svg+xml,' + urllib.parse.quote(svg, safe=" =:/;,'()")


# Três profundidades. Cores sobre o Petróleo escuro #0E2F33: todas bem abaixo da estrela apagada da constelação.
LONGE = dict(tam=420, quantas=32, menor=3, maior=5.5, cor='#1F4A4F', semente=11, folga=30)     # poeira
MEIO = dict(tam=610, quantas=17, menor=6, maior=9, cor='#2A6065', semente=23, folga=64)        # céu
PERTO = dict(tam=730, quantas=9, menor=8, maior=13, cor='#2F6A6C', semente=37, folga=130)      # as que cintilam

longe, meio, perto = (ladrilho(**c) for c in (LONGE, MEIO, PERTO))

css = f"""/* Céu das telas. Gerado por geradores/gerar-ceu.py; não editar à mão.
   Entra por fio.css. Troca o padrão de estrelas grandes por um céu em três profundidades,
   para as três estrelas da constelação (família, saúde, escola) ficarem sozinhas no tamanho e na luz. */

/* Os três ladrilhos, uma vez só. */
:root {{
  --ceu-longe: url("{longe}");
  --ceu-meio: url("{meio}");
  --ceu-perto: url("{perto}");
}}

/* Parado: duas camadas no fundo do próprio elemento. */
.ceu-fundo, .ceu-noite {{
  background-image: var(--ceu-meio), var(--ceu-longe);
  background-size: {MEIO['tam']}px {MEIO['tam']}px, {LONGE['tam']}px {LONGE['tam']}px;
  background-position: 40px 12px, 0 0;
}}

/* Andando: a poeira fica parada no fundo, e duas camadas próprias deslizam em velocidades diferentes,
   como céu visto de baixo; a da frente cintila devagar. As camadas andam por transform e mudam por opacidade,
   que o navegador faz sem repintar. Um ladrilho inteiro por volta, para a emenda não aparecer.
   Só onde a tela é a casa da criança ou a entrada. */
.ceu-anda {{ background-image: var(--ceu-longe); background-size: {LONGE['tam']}px {LONGE['tam']}px; background-position: 0 0; isolation: isolate; }}
.ceu-anda::before, .ceu-anda::after {{ content: ''; position: absolute; left: 0; top: 0; bottom: 0; z-index: -1; pointer-events: none; will-change: transform, opacity; }}
.ceu-anda::before {{ width: calc(100% + {MEIO['tam']}px); background: var(--ceu-meio) 40px 12px / {MEIO['tam']}px {MEIO['tam']}px; animation: sl-anda-a 280s linear infinite, sl-cintila-a 11s ease-in-out infinite; }}
.ceu-anda::after {{ width: calc(100% + {PERTO['tam']}px); background: var(--ceu-perto) 120px 30px / {PERTO['tam']}px {PERTO['tam']}px; animation: sl-anda-b 200s linear infinite, sl-cintila-b 7s ease-in-out -3s infinite; }}
@keyframes sl-anda-a {{ to {{ transform: translateX(-{MEIO['tam']}px); }} }}
@keyframes sl-anda-b {{ to {{ transform: translateX(-{PERTO['tam']}px); }} }}
@keyframes sl-cintila-a {{ 0%, 100% {{ opacity: .7; }} 50% {{ opacity: 1; }} }}
@keyframes sl-cintila-b {{ 0%, 100% {{ opacity: .25; }} 50% {{ opacity: 1; }} }}

html.parado .ceu-anda::after {{ opacity: .7; }}
@media (prefers-reduced-motion: reduce) {{
  .ceu-anda::before, .ceu-anda::after {{ animation: none !important; }}
  .ceu-anda::after {{ opacity: .7; }}
}}
"""
saida = raiz / 'web' / 'maquetes' / 'ceu.css'
saida.write_text(css, encoding='utf-8', newline='\n')
print('ceu.css gerado:', len(css), 'caracteres')
