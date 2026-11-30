"""Leitura da caixa de saída do back (o simulador de e-mail e SMS).

Cada aviso é um arquivo .txt no formato do FileNotificationSender do back:
"canal: email|sms", "para: <contato>", uma linha em branco e o texto.
"""
import re
import time
from pathlib import Path

CODIGO = re.compile(r"\b(\d{6})\b")
LINK = re.compile(r"https?://\S+")


def _ler(arquivo):
    try:
        texto = arquivo.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    cabeca, _, corpo = texto.partition("\n\n")
    campos = dict(linha.split(": ", 1) for linha in cabeca.splitlines() if ": " in linha)
    return campos.get("canal"), campos.get("para"), corpo.strip(), texto


def _por_data(pasta, desde):
    arquivos = []
    for arquivo in Path(pasta).glob("*.txt"):
        try:
            quando = arquivo.stat().st_mtime
        except OSError:
            continue
        if quando >= desde:
            arquivos.append((quando, arquivo.name, arquivo))
    return sorted(arquivos, reverse=True)


def mensagens(pasta, contatos, desde, limite=20):
    """Os avisos mais novos primeiro, só para os contatos pedidos, a partir de `desde` (época em segundos)."""
    saida = []
    for quando, _, arquivo in _por_data(pasta, desde):
        lido = _ler(arquivo)
        if lido is None or lido[1] not in contatos:
            continue
        canal, para, corpo, _ = lido
        link = LINK.search(corpo)
        codigo = CODIGO.search(LINK.sub(" ", corpo))
        saida.append({"contato": para, "canal": canal, "quando": quando,
                      "link": link.group(0) if link else None, "codigo": codigo.group(1) if codigo else None})
        if len(saida) >= limite:
            break
    return saida


def ultima_mensagem(pasta, contato, desde, prazo_s=30.0, intervalo_s=0.2):
    """O texto inteiro do aviso mais novo para `contato` desde `desde`; espera até `prazo_s`."""
    limite = time.monotonic() + prazo_s
    while True:
        for _, _, arquivo in _por_data(pasta, desde):
            lido = _ler(arquivo)
            if lido is not None and lido[1] == contato:
                return lido[3]
        if time.monotonic() >= limite:
            raise TimeoutError(f"nenhum aviso para {contato}")
        time.sleep(intervalo_s)
