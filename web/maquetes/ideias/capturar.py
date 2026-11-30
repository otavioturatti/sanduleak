# Captura as quatro telas de uma ideia com o Chrome sem janela, cada uma no tamanho exato.
# Uso (da raiz do repositório): python -I web/maquetes/ideias/capturar.py web/maquetes/ideias/ideia-1-o-fio.html <pasta de saída> [--parado]
# Saída: inicio-c.png, conferir-c.png (1440 x 900), inicio-t.png, conferir-t.png (390 x 844).
import subprocess
import sys
import tempfile
from pathlib import Path

CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
TELAS = {
    'inicio-c': (1440, 900),
    'conferir-c': (1440, 900),
    'inicio-t': (390, 844),
    'conferir-t': (390, 844),
}

arquivo = Path(sys.argv[1]).resolve()
saida = Path(sys.argv[2]).resolve()
parado = '--parado' in sys.argv
saida.mkdir(parents=True, exist_ok=True)
for nome, (largura, altura) in TELAS.items():
    destino = saida / f'{nome}.png'
    url = arquivo.as_uri() + f'?tela={nome}' + ('&still=1' if parado else '')
    with tempfile.TemporaryDirectory() as tmp:
        temporario = Path(tmp) / 'x.png'
        subprocess.run(
            [CHROME, '--headless=new', '--disable-gpu', '--no-first-run', f'--user-data-dir={tmp}/perfil',
             '--hide-scrollbars', f'--window-size={largura},{altura}', '--force-device-scale-factor=1',
             '--virtual-time-budget=4000', f'--screenshot={temporario}', url],
            capture_output=True, timeout=120)
        if temporario.exists():
            destino.write_bytes(temporario.read_bytes())
            print('ok', destino)
        else:
            print('FALHOU', nome)
