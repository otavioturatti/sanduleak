"""Gera a lista de laudos fictícios (ia/comum/ficticios.json).

Para cada registro de lote (L-*.json), confere o SHA-256 de cada PDF contra o
registrado e grava só o SHA-256, o lote e o documento. Não abre nenhum PDF:
só lê os bytes para calcular o SHA-256.

Uso, da raiz do repositório:
    python -X utf8 -m ia.comum.gerar_ficticios --lotes poc/testes/lotes \\
        --laudos poc/laudos-sinteticos --saida ia/comum/ficticios.json
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

AVISO = "Laudos fictícios para teste de software. Só o SHA-256 de cada PDF, sem conteúdo."
PEDACO = 1024 * 1024


class ListaInvalida(Exception):
    """Algum PDF falta ou não bate com o SHA-256 do registro."""

    def __init__(self, problemas: list[str]):
        self.problemas = list(problemas)
        super().__init__("lista de fictícios inválida:\n" + "\n".join(self.problemas))


def pasta_do_lote(registro: dict) -> str:
    """Pasta do lote dentro de poc/laudos-sinteticos, relativa."""
    if "pasta" in registro:
        return registro["pasta"]
    variacao = registro.get("variacao")
    if not variacao:
        return "lote_amostra"
    return "lotes_dificeis/" + variacao["condicao"]


def _sha256_do_arquivo(caminho: Path) -> str:
    resumo = hashlib.sha256()
    with open(caminho, "rb") as arquivo:
        while True:
            pedaco = arquivo.read(PEDACO)
            if not pedaco:
                break
            resumo.update(pedaco)
    return resumo.hexdigest()


def _texto(valor: object) -> bool:
    return isinstance(valor, str) and valor != ""


# Mesma regra que o simulador aplica ao acervo (ia/simulador/material.py), para todo nome que vira parte
# de caminho: lote, id, cada parte de pasta e condicao. Só a busca dos reservados ignora maiúsculas, e
# ela roda depois de o nome passar pela regra de caracteres em ASCII.
_NOME = re.compile(r"[A-Za-z0-9_.-]{1,100}")
_RESERVADOS = frozenset({"CON", "PRN", "AUX", "NUL"}
                        | {f"COM{n}" for n in range(1, 10)} | {f"LPT{n}" for n in range(1, 10)})


def _problema_do_nome(nome: str) -> str | None:
    """Descreve por que o nome não serve como parte de caminho, ou None se serve."""
    if not _NOME.fullmatch(nome):
        return "vazio, fora de [A-Za-z0-9_.-] ou com mais de 100 caracteres"
    if nome.startswith("."):
        return "começa por ponto"
    if nome.endswith("."):
        return "termina em ponto"
    if nome.split(".")[0].upper() in _RESERVADOS:
        return "nome reservado do Windows"
    return None


def _problema_do_registro(registro: object) -> str | None:
    """Descreve o que falta no registro, ou None se a forma estiver certa."""
    if not isinstance(registro, dict):
        return "registro não é um objeto JSON"
    if not _texto(registro.get("lote")):
        return "registro sem 'lote' em texto"
    defeito = _problema_do_nome(registro["lote"])
    if defeito:
        return f"'lote' {ascii(registro['lote'][:120])} recusado: {defeito}"
    if "pasta" in registro:
        if not _texto(registro["pasta"]):
            return "'pasta' não é texto"
        for parte in registro["pasta"].split("/"):
            defeito = _problema_do_nome(parte)
            if defeito:
                return f"'pasta' {ascii(registro['pasta'][:120])} recusada: parte {ascii(parte[:120])} {defeito}"
    variacao = registro.get("variacao")
    if "pasta" not in registro and variacao:
        if not (isinstance(variacao, dict) and _texto(variacao.get("condicao"))):
            return "'variacao' sem 'condicao' em texto"
        defeito = _problema_do_nome(variacao["condicao"])
        if defeito:
            return f"'condicao' {ascii(variacao['condicao'][:120])} recusada: {defeito}"
    documentos = registro.get("documentos")
    if not isinstance(documentos, list):
        return "registro sem lista 'documentos'"
    for posicao, documento in enumerate(documentos, start=1):
        if not isinstance(documento, dict) or not _texto(documento.get("id")) or not _texto(documento.get("pdf_sha256")):
            return f"documento {posicao} sem 'id' e 'pdf_sha256' em texto"
        defeito = _problema_do_nome(documento["id"])
        if defeito:
            return f"documento {posicao}: 'id' {ascii(documento['id'][:120])} recusado: {defeito}"
    return None


def gerar_lista(pasta_lotes: Path, pasta_laudos: Path) -> dict:
    pasta_lotes, pasta_laudos = Path(pasta_lotes), Path(pasta_laudos)
    if not pasta_lotes.is_dir():
        raise ListaInvalida([f"pasta de lotes inexistente: {pasta_lotes}"])
    registros = sorted(pasta_lotes.glob("L-*.json"), key=lambda p: p.name)
    if not registros:
        raise ListaInvalida([f"nenhum registro L-*.json em {pasta_lotes}"])
    laudos = []
    problemas = []
    for caminho_registro in registros:
        try:
            registro = json.loads(caminho_registro.read_text(encoding="utf-8"))
        except (OSError, ValueError) as erro:
            problemas.append(f"{caminho_registro.name}: registro ilegível ({erro})")
            continue
        defeito = _problema_do_registro(registro)
        if defeito:
            problemas.append(f"{caminho_registro.name}: {defeito}")
            continue
        lote = registro["lote"]
        pasta = pasta_laudos / pasta_do_lote(registro) / "laudos"
        for documento in registro["documentos"]:
            ident = documento["id"]
            pdf = pasta / f"{ident}.pdf"
            if not pdf.is_file():
                problemas.append(f"{lote} {ident}: PDF ausente ({pdf})")
                continue
            calculado = _sha256_do_arquivo(pdf)
            if calculado != documento["pdf_sha256"].lower():
                problemas.append(f"{lote} {ident}: SHA-256 diferente do registro ({pdf})")
                continue
            laudos.append({"sha256": calculado, "lote": lote, "documento": ident})
    chaves = [(l["lote"], l["documento"]) for l in laudos]
    for chave in sorted({c for c in chaves if chaves.count(c) > 1}):
        problemas.append(f"{chave[0]} {chave[1]}: documento repetido no lote")
    if problemas:
        raise ListaInvalida(problemas)
    laudos.sort(key=lambda l: (l["lote"], l["documento"]))
    return {"aviso": AVISO, "laudos": laudos}


def principal(argv: list[str] | None = None) -> int:
    analisador = argparse.ArgumentParser(description="Gera a lista de laudos fictícios.")
    analisador.add_argument("--lotes", required=True, type=Path, help="pasta com os registros L-*.json")
    analisador.add_argument("--laudos", required=True, type=Path, help="pasta poc/laudos-sinteticos")
    analisador.add_argument("--saida", required=True, type=Path, help="arquivo JSON a gravar")
    args = analisador.parse_args(argv)
    try:
        lista = gerar_lista(args.lotes, args.laudos)
    except ListaInvalida as erro:
        for problema in erro.problemas:
            print(problema, file=sys.stderr)
        print(f"{len(erro.problemas)} problema(s); nada foi gravado.", file=sys.stderr)
        return 1
    texto = json.dumps(lista, ensure_ascii=False, indent=2) + "\n"
    with open(args.saida, "w", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write(texto)
    lotes = len({l["lote"] for l in lista["laudos"]})
    print(f"{len(lista['laudos'])} laudos em {lotes} lotes gravados em {args.saida}")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
