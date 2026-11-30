# Captura cada quadro de uma maquete com o Chrome sem janela, no tamanho exato da tela.
# Uso (da raiz do repositório):
#   python -I web/maquetes/capturar.py web/maquetes/07-o-fio.html <pasta de saída> [--parado] [--fundo=papel] [--so=codigo1,codigo2]
# Acha os quadros sozinho: <section class="quadro" data-tela="codigo"> com <div class="tela c ..."> (1440 x 900)
# ou <div class="tela t ..."> (390 x 844). Sai um PNG por quadro, com o nome do código.
# --parado captura com ?still=1 (sem animação), que é a captura confiável para revisar.
import re
import subprocess
import sys
import tempfile
from pathlib import Path

CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
TAMANHOS = {'c': (1440, 900), 't': (390, 844)}

arquivo = Path(sys.argv[1]).resolve()
saida = Path(sys.argv[2]).resolve()
opcoes = sys.argv[3:]
parado = '--parado' in opcoes
fundo = next((o.split('=', 1)[1] for o in opcoes if o.startswith('--fundo=')), None)
so = next((o.split('=', 1)[1].split(',') for o in opcoes if o.startswith('--so=')), None)

texto = arquivo.read_text(encoding='utf-8')
quadros = re.findall(r'data-tela="([^"]+)"[^>]*>.*?<div class="tela ([ct])\b', texto, flags=re.S)
if not quadros:
    sys.exit('nenhum quadro encontrado em ' + str(arquivo))

saida.mkdir(parents=True, exist_ok=True)
for codigo, tipo in quadros:
    if so and codigo not in so:
        continue
    largura, altura = TAMANHOS[tipo]
    destino = saida / f'{codigo}.png'
    url = arquivo.as_uri() + f'?tela={codigo}' + ('&still=1' if parado else '') + (f'&fundo={fundo}' if fundo else '')
    with tempfile.TemporaryDirectory() as tmp:
        temporario = Path(tmp) / 'x.png'
        subprocess.run(
            [CHROME, '--headless=new', '--disable-gpu', '--no-first-run', f'--user-data-dir={tmp}/perfil',
             '--hide-scrollbars', f'--window-size={largura},{altura}', '--force-device-scale-factor=1',
             '--virtual-time-budget=5000', f'--screenshot={temporario}', url],
            capture_output=True, timeout=120)
        if temporario.exists():
            destino.write_bytes(temporario.read_bytes())
            print('ok', destino.name)
        else:
            print('FALHOU', codigo)
