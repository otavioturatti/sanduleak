# Procura travessão e meia-risca (U+2012 a U+2015) nos arquivos dados. Sai com 1 se achar.
# Uso: python -I web/maquetes/conferir-texto.py <arquivo> [<arquivo> ...]
import re
import sys
from pathlib import Path

achou = False
for nome in sys.argv[1:]:
    for n, linha in enumerate(Path(nome).read_text(encoding='utf-8').splitlines(), start=1):
        if re.search('[\u2012-\u2015]', linha):
            achou = True
            sys.stdout.buffer.write(f'{nome}:{n}\n'.encode('utf-8'))
print('travessão encontrado' if achou else 'sem travessão')
sys.exit(1 if achou else 0)
