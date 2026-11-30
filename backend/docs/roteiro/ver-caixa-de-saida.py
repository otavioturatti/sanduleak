"""
Mostra, ao vivo, cada aviso novo que cai em deploy/caixa-de-saida/ (o simulador de e-mail e SMS do back real).

Serve para testar o login (e qualquer outro envio: convite, código do dia) pelo navegador de verdade, sem precisar
abrir os arquivos à mão: use a tela normal do front, peça o link, e o conteúdo aparece aqui, pronto para copiar.

Uso:
    python docs/roteiro/ver-caixa-de-saida.py
Ctrl+C para sair. Não apaga nem lê nada que já tinha antes de abrir: só avisa os arquivos novos a partir de agora.
"""

import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

OUTBOX = Path(__file__).resolve().parents[2] / "deploy" / "caixa-de-saida"


def main():
    if not OUTBOX.exists():
        print(f"Pasta não existe ainda: {OUTBOX}. O back real precisa estar de pé (docker compose).")
        return
    vistos = set(OUTBOX.glob("*.txt"))
    print(f"Observando {OUTBOX}. Peça o link ou o código pela tela normal do front.\n", flush=True)
    try:
        while True:
            agora = set(OUTBOX.glob("*.txt"))
            for arquivo in sorted(agora - vistos):
                print(f"--- {arquivo.name} ---", flush=True)
                print(arquivo.read_text(encoding="utf-8"), flush=True)
                print(flush=True)
            vistos = agora
            time.sleep(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
