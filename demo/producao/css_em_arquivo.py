"""Tira o CSS embutido das páginas para um arquivo em assets/. Roda depois do pos_montagem.py.

uso: python -X utf8 demo/producao/css_em_arquivo.py <pasta do site>

Em cada página com um <style> grande no <head>, o CSS vai para assets/pagina-<resumo>.css (um arquivo
por conteúdo distinto), os url(...) passam a valer a partir do arquivo novo e, no lugar do <style>, fica
um <link rel="stylesheet">. O resumo do conteúdo vai no nome e em ?v=, então o servidor pode guardar o
arquivo em cache por um ano: quando o CSS muda, o endereço muda junto.

O HTML fica menor e o texto da página chega mais cedo a quem lê só o começo do arquivo.
Rodar de novo não muda nada. A ordem é: montar, pos_montagem.py, css_em_arquivo.py. Só biblioteca padrão.
"""
import argparse
import hashlib
import posixpath
import re
import sys
from pathlib import Path

MINIMO = 8000  # em bytes: <style> menor que isso fica onde está
PASTA = "assets"
DO_SCRIPT = re.compile(r"pagina-[0-9a-f]{8}\.css")
ESTILO = re.compile(r"<style>(.*?)</style>", re.S)
URL = re.compile(r"url\(\s*(['\"]?)([^'\")]*)\1\s*\)")


def n(valor):
    return f"{valor:,}".replace(",", ".")


def falha(mensagem):
    sys.exit("css_em_arquivo: " + mensagem)


def reescreve(css, pasta_da_pagina):
    """Os url(...) relativos à página passam a ser relativos ao arquivo de CSS, que fica em assets/."""
    def troca(m):
        aspas, alvo = m.group(1), m.group(2).strip()
        if not alvo or re.match(r"[a-z][a-z0-9+.-]*:|/|#", alvo, re.I):
            return m.group(0)
        caminho, resto = re.match(r"([^?#]*)(.*)", alvo, re.S).groups()
        no_site = posixpath.normpath(posixpath.join(pasta_da_pagina, caminho))
        return f"url({aspas}{posixpath.relpath(no_site, PASTA)}{resto}{aspas})"

    return URL.sub(troca, css)


def main():
    ap = argparse.ArgumentParser(description="Tira o CSS embutido das páginas para um arquivo em assets/.")
    ap.add_argument("site", type=Path, help="pasta do site (a que tem index.html, en/ e es/)")
    args = ap.parse_args()
    site = args.site.resolve()
    if not (site / "index.html").is_file():
        falha(f"{site} não parece a pasta do site (falta index.html)")

    paginas = [f for f in sorted(site.rglob("*.html")) if f.relative_to(site).parts[0] != "demonstracao"]
    arquivos, usados, relato, avisos = {}, set(), [], []
    for caminho in paginas:
        relativo = caminho.relative_to(site).as_posix()
        pasta = posixpath.dirname(relativo)
        antes = caminho.read_bytes()
        texto = antes.decode("utf-8")
        fim_do_head = texto.find("</head>")

        def troca(m):
            css = m.group(1)
            if m.start() > fim_do_head or len(css.encode("utf-8")) < MINIMO:
                return m.group(0)
            if re.search(r"@import\s+['\"]", css):
                avisos.append(f"{relativo}: o CSS tem @import com endereço entre aspas, então ficou embutido")
                return m.group(0)
            dados = (reescreve(css, pasta).strip("\n") + "\n").encode("utf-8")
            resumo = hashlib.sha256(dados).hexdigest()[:8]
            nome = f"pagina-{resumo}.css"
            arquivos[nome] = dados
            href = posixpath.relpath(posixpath.join(PASTA, nome), pasta or ".")
            return f'<link rel="stylesheet" href="{href}?v={resumo}">'

        if fim_do_head > 0:
            texto = ESTILO.sub(troca, texto)
        depois = texto.encode("utf-8")
        if depois != antes:
            caminho.write_bytes(depois)
        usados |= set(DO_SCRIPT.findall(texto))
        if depois != antes or DO_SCRIPT.search(texto):
            h1 = texto.find("<h1")
            estado = "CSS tirado" if depois != antes else "sem mudança (já estava aplicado)"
            relato.append(f"{relativo}: {n(len(antes))} -> {n(len(depois))} bytes, <h1> no byte "
                          f"{n(len(texto[:h1].encode('utf-8'))) if h1 >= 0 else '?'}. {estado}")

    (site / PASTA).mkdir(exist_ok=True)
    for nome, dados in sorted(arquivos.items()):
        destino = site / PASTA / nome
        if not destino.is_file() or destino.read_bytes() != dados:
            destino.write_bytes(dados)
        relato.append(f"{PASTA}/{nome}: {n(len(dados))} bytes")
    # arquivo deste script que nenhuma página usa mais (o CSS mudou e o nome mudou junto)
    for velho in sorted((site / PASTA).glob("pagina-*.css")):
        if DO_SCRIPT.fullmatch(velho.name) and velho.name not in usados:
            velho.unlink()
            relato.append(f"{PASTA}/{velho.name}: apagado, nenhuma página usa mais")
    for nome in sorted(usados):
        if not (site / PASTA / nome).is_file():
            falha(f"uma página pede {PASTA}/{nome}, que não existe: monte a página de novo e rode os dois scripts")

    print("css_em_arquivo em", site)
    for linha in relato or ["nenhuma página com <style> grande no <head>: nada a fazer"]:
        print("  " + linha)
    for linha in avisos:
        print("  aviso: " + linha)


if __name__ == "__main__":
    main()
