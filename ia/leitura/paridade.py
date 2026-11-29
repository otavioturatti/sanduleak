"""Oráculo de paridade: a página do serviço tem as mesmas conferências que conferir_pagina direto.

A prova de que a embalagem nova (montar_pagina) não mudou as conferências da
versão 2. Para um "lido" (o JSON do modelo) e a página montada a partir dele,
chama conferir_pagina_v2 direto e confere:
  - a sequência de "ordem" dos itens e a dos descartados;
  - por item: exame_id e ajustes iguais; os motivos da conferência como prefixo
    e o resto dentro de MOTIVOS_NOVOS, na ordem deles; a situação igual, ou
    "aceitar" virando "confirmar" só quando sobrou motivo novo; item "aceitar"
    com a unidade padrão do exame e valor_padrao dentro da faixa plausível do
    catálogo nessa unidade, com a folga de 2% da conferência, e os outros sem
    valor_padrao nem unidade_padrao;
  - por descartado: os motivos da conferência, ou entrada_nao_e_objeto;
  - o cabeçalho e o lido reconstruído a partir da página.
As diferenças saem em descrições curtas (posição e campo), nunca com valor.

Uso:
    python -m ia.leitura.paridade RODADA.json

RODADA.json é um registro de rodada cujas páginas trazem "lido" e
"servico.resposta". Imprime "N de M páginas iguais" e sai com 0 só se todas são
iguais.
"""
from __future__ import annotations

import copy
import json
import math
import sys

from ia.leitura import regras
from ia.leitura.pos_modelo import CAMPOS_CABECALHO, MOTIVO_ENTRADA_NAO_E_OBJETO, MOTIVOS_NOVOS
from ia.leitura.reconstruir import reconstruir_lido
from ia.leitura.regras import Catalogo

# valor_padrao sai arredondado em 6 casas: na borda da faixa ele pode andar até meio milionésimo.
ARREDONDAMENTO = 1e-6


def _mesmo_json(a, b) -> bool:
    """Igualdade de JSON: tipo a tipo (79 não é 79.0) e sem depender da ordem das chaves."""
    try:
        return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError):
        return False


def _lido_valido(lido) -> bool:
    return isinstance(lido, dict) and isinstance(lido.get("itens"), list)


def _numero_finito(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _faixa_na_unidade_padrao(catalogo: Catalogo, exame_id):
    """(unidade padrão, mínimo, máximo) do exame no catálogo, com a folga da conferência; None se o exame não existe."""
    if not isinstance(exame_id, str) or exame_id not in catalogo.cat["exames"]:
        return None
    exame = catalogo.cat["exames"][exame_id]
    unidade = next(e["unidade_canonica"] for e in catalogo.bruto["exames"] if e["id"] == exame_id)
    if exame["min"] is None or exame["max"] is None:
        return unidade, -math.inf, math.inf
    folga = regras.conferir_leitura.FOLGA
    return unidade, exame["min"] * (1 - folga) - ARREDONDAMENTO, exame["max"] * (1 + folga) + ARREDONDAMENTO


def _comparar_item(item: dict, conferencia: dict, ordem: int, catalogo: Catalogo) -> list[str]:
    difs = []
    onde = f"item {ordem}"
    if item.get("exame_id") != conferencia["exame_id"]:
        difs.append(f"{onde}: exame_id")
    if item.get("ajustes") != conferencia["ajustes"]:
        difs.append(f"{onde}: ajustes")

    base, motivos, novos = conferencia["motivos"], item.get("motivos"), None
    if not isinstance(motivos, list) or motivos[:len(base)] != base:
        difs.append(f"{onde}: motivos da conferência")
    else:
        novos = motivos[len(base):]
        if novos != [m for m in MOTIVOS_NOVOS if m in novos]:
            difs.append(f"{onde}: motivos novos")

    situacao = item.get("situacao")
    if conferencia["situacao"] == "aceitar":
        esperadas = {"confirmar"} if novos else ({"aceitar"} if novos is not None else {"aceitar", "confirmar"})
    else:
        esperadas = {conferencia["situacao"]}
        if novos:
            difs.append(f"{onde}: motivo novo em item que a conferência não aceitou")
    if situacao not in esperadas:
        difs.append(f"{onde}: situacao")

    if situacao == "aceitar":
        valor_padrao, unidade_padrao = item.get("valor_padrao"), item.get("unidade_padrao")
        faixa = _faixa_na_unidade_padrao(catalogo, item.get("exame_id"))
        if not _numero_finito(valor_padrao) or not isinstance(unidade_padrao, str) or not unidade_padrao:
            difs.append(f"{onde}: valor_padrao ou unidade_padrao ausente em item aceito")
        elif faixa is None or unidade_padrao != faixa[0]:
            difs.append(f"{onde}: unidade_padrao não é a unidade padrão do exame")
        elif not faixa[1] <= valor_padrao <= faixa[2]:
            difs.append(f"{onde}: valor_padrao fora da faixa plausível")
    elif item.get("valor_padrao") is not None or item.get("unidade_padrao") is not None:
        difs.append(f"{onde}: valor_padrao ou unidade_padrao em item que não foi aceito")
    return difs


def comparar(lido: dict, pagina: dict, catalogo: Catalogo) -> list[str]:
    """Diferenças entre a página do serviço e conferir_pagina direto sobre o lido. Lista vazia: iguais."""
    if not isinstance(pagina, dict):
        return ["pagina: não é objeto"]
    difs = []
    if not _lido_valido(lido):
        # O que montar_pagina faz com um lido que não serve: página "falhou", vazia.
        if pagina.get("estado") != "falhou":
            difs.append("estado")
        if not _mesmo_json(pagina.get("cabecalho"), dict.fromkeys(CAMPOS_CABECALHO)):
            difs.append("cabecalho")
        if pagina.get("itens") != []:
            difs.append("itens")
        if pagina.get("descartados") != []:
            difs.append("descartados")
        return difs

    if pagina.get("estado") != "pronta":
        difs.append("estado")
    if not _mesmo_json(pagina.get("cabecalho"), {k: lido.get(k) for k in CAMPOS_CABECALHO}):
        difs.append("cabecalho")
    itens, descartados = pagina.get("itens"), pagina.get("descartados")
    if not isinstance(itens, list) or not all(isinstance(i, dict) for i in itens):
        return difs + ["itens: forma"]
    if not isinstance(descartados, list) or not all(isinstance(d, dict) for d in descartados):
        return difs + ["descartados: forma"]

    # As conferências direto, sem a embalagem.
    conferidas = iter(regras.conferir_pagina_v2(copy.deepcopy(lido["itens"]), catalogo.cat))
    esperados_itens, esperados_descartados = [], []
    for ordem, entrada in enumerate(lido["itens"], start=1):
        if isinstance(entrada, (dict, list)):
            c = next(conferidas)["conferencia"]
            (esperados_descartados if c["situacao"] == "descartar" else esperados_itens).append((ordem, c))
        else:
            esperados_descartados.append((ordem, None))

    if [i.get("ordem") for i in itens] != [o for o, _ in esperados_itens]:
        difs.append("itens: ordem")
    else:
        for item, (ordem, c) in zip(itens, esperados_itens):
            difs += _comparar_item(item, c, ordem, catalogo)

    if [d.get("ordem") for d in descartados] != [o for o, _ in esperados_descartados]:
        difs.append("descartados: ordem")
    else:
        for d, (ordem, c) in zip(descartados, esperados_descartados):
            esperado = c["motivos"] if c is not None else [MOTIVO_ENTRADA_NAO_E_OBJETO]
            if d.get("motivos") != esperado:
                difs.append(f"descartado {ordem}: motivos")

    try:
        reconstruido = reconstruir_lido(pagina)
    except ValueError:
        reconstruido = None
    if reconstruido is None or not _mesmo_json(reconstruido.get("itens"), lido["itens"]):
        difs.append("reconstrução: itens")
    return difs


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 1:
        print("uso: python -m ia.leitura.paridade RODADA.json", file=sys.stderr)
        return 2
    with open(args[0], encoding="utf-8") as f:
        registro = json.load(f)
    paginas = registro.get("paginas") if isinstance(registro, dict) else None
    if not isinstance(paginas, list):
        print("o registro não tem a lista paginas", file=sys.stderr)
        return 2

    catalogo = regras.carregar()
    iguais = 0
    for n, p in enumerate(paginas, start=1):
        p = p if isinstance(p, dict) else {}
        nome = p.get("pagina") if isinstance(p.get("pagina"), str) else f"página {n}"
        servico = p.get("servico")
        resposta = servico.get("resposta") if isinstance(servico, dict) else None
        difs = comparar(p.get("lido"), resposta, catalogo) if isinstance(resposta, dict) else ["servico: sem resposta"]
        if difs:
            print(f"{nome}: {'; '.join(difs)}")
        else:
            iguais += 1
    print(f"{iguais} de {len(paginas)} páginas iguais")
    return 0 if paginas and iguais == len(paginas) else 1


if __name__ == "__main__":
    sys.exit(main())
