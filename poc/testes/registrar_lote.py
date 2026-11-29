"""Registra um lote de laudos sintéticos, para que ele não mude mais.

Guarda a impressão digital (SHA-256) de cada PDF e de cada ficha de verdade,
a semente e a versão do catálogo. Um lote registrado é imutável: se os laudos
forem gerados de novo, é outro lote, com outro identificador.

Uso:
    python registrar_lote.py IDENTIFICADOR PASTA_DO_LOTE
    python registrar_lote.py L-20261119-01 ../laudos-sinteticos/lote_amostra
"""
import datetime
import hashlib
import json
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))


def sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


PASTAS_DE_LOTE = ("lote_amostra", "lotes_dificeis", "lote_nunca_visto", "lotes_nunca_vistos_dificeis", "__pycache__", "lote_nunca_visto_2", "lotes_nunca_vistos_dificeis_2")


def pasta_do_gerador(pasta_lote):
    """Sobe a partir do lote até a pasta que tem o catálogo: é a raiz do gerador.

    Um lote pode estar logo abaixo do gerador (lote_amostra) ou um nível mais
    fundo (lotes_dificeis/<condição>).
    """
    atual = pasta_lote
    for _ in range(4):
        atual = os.path.dirname(atual)
        if os.path.exists(os.path.join(atual, "catalogo_exames.json")):
            return atual
    print("RECUSADO: não achei a pasta do gerador (catalogo_exames.json) acima do lote.")
    sys.exit(2)


def digital_do_gerador(pasta_gerador):
    """Uma impressão digital só para todo o código e o catálogo do gerador.

    As pastas de lote ficam de fora: são saída do gerador, e não o gerador.
    """
    h = hashlib.sha256()
    for raiz, pastas, arquivos in os.walk(pasta_gerador):
        pastas[:] = sorted(p for p in pastas if p not in PASTAS_DE_LOTE and not p.startswith("."))
        for nome in sorted(arquivos):
            if nome.endswith((".py", ".json", ".html", ".css", ".j2")):
                caminho = os.path.join(raiz, nome)
                h.update(os.path.relpath(caminho, pasta_gerador).replace("\\", "/").encode("utf-8"))
                h.update(bytes.fromhex(sha256(caminho)))
    return h.hexdigest()


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    ident, pasta = sys.argv[1], os.path.abspath(sys.argv[2])
    destino = os.path.join(AQUI, "lotes", ident + ".json")
    if os.path.exists(destino):
        print(f"RECUSADO: o lote {ident} já está registrado. Lote registrado não muda; use outro identificador.")
        sys.exit(2)

    lote = json.load(open(os.path.join(pasta, "lote.json"), encoding="utf-8"))
    documentos = []
    for nome in sorted(os.listdir(os.path.join(pasta, "verdade"))):
        if not nome.endswith(".json"):
            continue
        doc_id = nome[:-5]
        verdade = os.path.join(pasta, "verdade", nome)
        pdf = os.path.join(pasta, "laudos", doc_id + ".pdf")
        if not os.path.exists(pdf):
            print(f"RECUSADO: falta o PDF de {doc_id}.")
            sys.exit(2)
        d = json.load(open(verdade, encoding="utf-8"))
        documentos.append({
            "id": doc_id,
            "laboratorio": d["documento"]["laboratorio_id"],
            "itens": len(d["itens"]),
            "pdf_sha256": sha256(pdf),
            "verdade_sha256": sha256(verdade),
        })

    registro = {
        "lote": ident,
        "registrado_em_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "aviso": "Dados fictícios para teste de software. Não validados por médico.",
        "semente": lote.get("semente"),
        "versao_catalogo": lote.get("versao_catalogo"),
        "gerador_sha256": digital_do_gerador(pasta_do_gerador(pasta)),
        # Onde o lote mora, a partir da pasta do gerador. É por aqui que os medidores
        # acham a ficha de resposta: lotes diferentes têm arquivos com o mesmo nome.
        "pasta": os.path.relpath(pasta, pasta_do_gerador(pasta)).replace("\\", "/"),
        "documentos": documentos,
        "total_documentos": len(documentos),
        "total_itens": sum(x["itens"] for x in documentos),
    }
    # Lote derivado de outro (escaneado, foto): guarda a condição, a semente da
    # variação e de que lote ele veio.
    variacao = lote.get("variacao")
    if variacao:
        registro["variacao"] = {k: variacao.get(k) for k in ("condicao", "tipo", "semente", "descricao", "embrulho", "origem")}
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(destino, "w", encoding="utf-8", newline="\n") as f:
        json.dump(registro, f, ensure_ascii=False, indent=1)
    print(f"lote {ident} registrado: {len(documentos)} documentos, {registro['total_itens']} itens")
    print(destino)


if __name__ == "__main__":
    main()
