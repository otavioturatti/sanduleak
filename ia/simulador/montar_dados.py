"""Roteiro do time: as rodadas gravadas viram o acervo do simulador.

Roda só na máquina do time, nunca no computador do Kristen. Nenhuma leitura é
fabricada: cada página do acervo é a resposta real do modelo gravada numa rodada de
poc/testes/rodadas (só leitura), passada pelas mesmas conferências do serviço de
leitura (ia.leitura.pos_modelo.montar_pagina e conferir_documento). O `impresso` de
cada item vira os quatro campos do contrato por ia.contrato.impresso, a mesma regra
do módulo de ingestão (R22).

Laudos de uma página usam as rodadas do pedido 3 (L-20261121-04, 05 e 06). Os de
duas e três páginas só têm leitura com o pedido 1 (L-20261121-01, três rodadas), e
entram dizendo o pedido usado e sem data de liberação, que o pedido 1 não pede.

Etapa leituras: tudo é conferido antes de gravar qualquer arquivo; com qualquer
problema, nada é gravado e sai MontagemInvalida com a lista inteira. Depois de
gravar, conferir_leituras passa cada leitura pelo simulador e pelo validador do contrato.

Etapa imagens (depois da de leituras): os quadros "pontos crus v1" que a caixa gravou
a 200 pontos por polegada viram paginas/<n>.png e copia-limpa.pdf de cada laudo, pelas
mesmas funções do módulo de ingestão (ia.comum.pontos.ler_quadros,
ia.modulo.imagens.pontos_para_png e ia.modulo.copia_limpa.montar_pdf). Nenhuma imagem é
fabricada aqui. Cada laudo é conferido inteiro antes de gravar qualquer arquivo dele.

Uso, da raiz do repositório:
    python -X utf8 -m ia.simulador.montar_dados leituras --rodadas poc/testes/rodadas \\
        --lotes poc/testes/lotes --laudos poc/laudos-sinteticos --acervo ia/simulador/acervo
    python -X utf8 -m ia.simulador.montar_dados imagens --acervo ia/simulador/acervo \\
        --quadros <pasta dos quadros> --versao-modulo <versão do módulo>

ia.leitura, ia.comum.pontos e ia.modulo só são importados dentro de `principal`, nunca no topo.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import io
import json
import math
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ia.comum.ficticios import esta_na_lista
from ia.comum.gerar_ficticios import pasta_do_lote
from ia.contrato.esquema import (ISOLAMENTO, LIMITE_DE_PAGINAS, ContratoInvalido, conferir_contra_catalogo,
                                 validar_catalogo, validar_consulta)
from ia.contrato.impresso import impresso_para_contrato
from ia.simulador.material import (FORMATO_DO_ACERVO, INICIO_DO_PDF, INICIO_DO_PNG, TEMPO_MAXIMO_DA_PAGINA_S,
                                   TEMPO_MINIMO_DA_PAGINA_S, Acervo, AcervoInvalido, Laudo, carregar_acervo,
                                   ler_leituras)
# A mesma regra de nome que carregar_acervo aplica a lote e documento: o que a montagem
# grava, o simulador aceita (nada de caminho torto nem nome reservado do Windows).
from ia.simulador.material import _NOME_SEGURO
from ia.simulador.simulacao import SemMaterial, Simulacao

# Pedido 3 primeiro (laudos de uma página); depois L-20261121-01 com o pedido 1, nas três
# gravações. Quando houver rodada do pedido 3 com laudos de várias páginas, ela entra aqui (8.7).
RODADAS = ("R-20261121-340", "R-20261121-341", "R-20261121-342", "R-20261121-10", "R-20261121-110", "R-20261121-210")

CAMPOS_DO_CABECALHO = ("laboratorio", "paciente", "data_coleta", "data_liberacao")
VERSOES_DAS_IMAGENS = ("modulo", "imagem_da_caixa", "isolamento")
# Na conferência das leituras as imagens ainda não existem: versões de marcação.
VERSOES_PENDENTES = {"modulo": "pendente", "imagem_da_caixa": "pendente", "isolamento": "microvm"}

_NOMES_DOS_SERVIDORES = {"vllm": "vLLM"}
_PEDIDO = re.compile(r"v([0-9]{1,6})")
_SHA256 = re.compile(r"[0-9a-fA-F]{64}")
_SHA256_MINUSCULO = re.compile(r"[0-9a-f]{64}")
_ESTADOS_DA_PAGINA = ("pronta", "falhou")
_CONTA_DA_CONFERENCIA = "conferencia-das-leituras"
_INICIO_DA_CONFERENCIA = 1_795_489_200.0  # 24/11/2026 00:00 em UTC-3; só para o relógio da conferência
_AVANCO_DA_CONFERENCIA_S = 10_000.0  # mais que o maior tempo aceito por página (3600 s): tudo termina


class MontagemInvalida(Exception):
    """Algum problema no material ou nas funções de fora.

    Na etapa leituras, nada foi gravado. Na etapa imagens, problema no índice ou nos
    manifestos também não grava nada; problema num laudo deixa só esse laudo incompleto.
    """

    def __init__(self, problemas: list[str]):
        self.problemas = list(problemas)
        super().__init__("montagem inválida:\n" + "\n".join(self.problemas))


def resposta_do_catalogo(bruto: dict) -> dict:
    """De catalogo_exames.json para a resposta de /catalogo, por lista branca.

    Só `versao`, `grupos` e, por exame, os cinco campos do contrato: a faixa plausível,
    as referências, os sinônimos e o resto nunca saem (8.4).
    """
    return {
        "versao": bruto["versao"],
        "grupos": dict(bruto["grupos"]),
        "exames": [{"id": exame["id"], "nome": exame["nome_canonico"], "grupo": exame["grupo"],
                    "unidade_padrao": exame["unidade_canonica"], "casas_decimais": exame["casas_decimais"]}
                   for exame in bruto["exames"]],
    }


# Tipos. Em Python, True é int: booleano nunca passa por número nem por inteiro.
def _e_inteiro(valor: object) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _e_tempo_valido(valor: object) -> bool:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return False
    return math.isfinite(valor) and TEMPO_MINIMO_DA_PAGINA_S <= valor <= TEMPO_MAXIMO_DA_PAGINA_S


def _e_texto(valor: object) -> bool:
    return isinstance(valor, str) and valor != ""


def _nome_seguro(valor: object) -> bool:
    return isinstance(valor, str) and _NOME_SEGURO.fullmatch(valor) is not None


def _ler_json(arquivo: Path) -> object:
    """Lê JSON em UTF-8. Erros sobem como OSError, UnicodeDecodeError ou json.JSONDecodeError."""
    return json.loads(arquivo.read_text(encoding="utf-8"))


def _texto_json(dados: object) -> str:
    """Como o acervo é gravado: UTF-8 sem escapar acento, recuo 2, quebra de linha no fim. NaN e infinito não passam."""
    return json.dumps(dados, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _gravar(arquivos: list[tuple[Path, str | bytes]]) -> None:
    """Grava cada arquivo, na ordem: bytes como vieram, texto em UTF-8 com quebra de linha \\n."""
    for caminho, conteudo in arquivos:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(conteudo, bytes):
            caminho.write_bytes(conteudo)
        else:
            caminho.write_text(conteudo, encoding="utf-8", newline="\n")


@dataclass
class _LaudoMontado:
    """Um laudo em montagem: o PDF lido (bytes conferidos) e as leituras, na ordem das rodadas."""

    sha256: str
    lote: str
    documento: str
    paginas: int
    corpo: bytes
    leituras: list = field(default_factory=list)


@dataclass
class _Rodada:
    """O que a montagem usa de uma rodada.json."""

    nome: str
    lote: str
    pedido: str
    modelo: str
    servidor_do_modelo: str
    arquivos: list
    conversao: dict
    paginas: list


@dataclass
class _Montagem:
    """O estado da montagem, para as funções de cada passo juntarem os problemas num lugar só."""

    lotes: Path
    laudos: Path
    catalogo: object
    versao_leitura: str
    versao_regras: str
    montar_pagina: Callable
    conferir_documento: Callable
    na_lista: Callable[[str], bool]
    problemas: list = field(default_factory=list)
    montados: dict = field(default_factory=dict)  # sha256: _LaudoMontado, na ordem em que aparecem
    por_nome: dict = field(default_factory=dict)  # (lote, documento): sha256
    registros: dict = field(default_factory=dict)  # lote: (documentos por id, pasta) ou None
    primeira: _Rodada | None = None
    pedidos: list = field(default_factory=list)


# As rodadas.

def _ler_rodada(rodadas: Path, nome: object, problemas: list[str]) -> _Rodada | None:
    """Lê e confere o cabeçalho de <rodadas>/<nome>/rodada.json. Problema: anota e devolve None."""
    if not _nome_seguro(nome):
        problemas.append(f"rodada {ascii(nome)}: nome que não serve como pasta ([A-Za-z0-9_.-], sem caminho)")
        return None
    arquivo = rodadas / nome / "rodada.json"
    if not arquivo.is_file():
        problemas.append(f"{nome}: rodada.json ausente ({arquivo})")
        return None
    try:
        dados = _ler_json(arquivo)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erro:
        problemas.append(f"{nome}: rodada.json ilegível ({type(erro).__name__})")
        return None
    entradas = dados.get("entradas") if isinstance(dados, dict) else None
    if not isinstance(entradas, dict):
        problemas.append(f"{nome}: entradas ausente ou não é objeto")
        return None

    antes = len(problemas)
    lote = entradas.get("lote")
    if not _nome_seguro(lote):
        problemas.append(f"{nome}: entradas.lote ausente ou fora de [A-Za-z0-9_.-]")
    pedido = entradas["pedido"].get("versao") if isinstance(entradas.get("pedido"), dict) else None
    casa = _PEDIDO.fullmatch(pedido) if isinstance(pedido, str) else None
    if casa is None:
        problemas.append(f"{nome}: entradas.pedido.versao ausente ou fora do formato v<número>")
    modelo = entradas["modelo"].get("nome") if isinstance(entradas.get("modelo"), dict) else None
    if not _e_texto(modelo):
        problemas.append(f"{nome}: entradas.modelo.nome ausente ou vazio")
    servidor = entradas.get("servidor")
    programa = servidor.get("programa") if isinstance(servidor, dict) else None
    versao = servidor.get("versao") if isinstance(servidor, dict) else None
    if not (_e_texto(programa) and _e_texto(versao)):
        problemas.append(f"{nome}: entradas.servidor.programa e entradas.servidor.versao ausentes ou vazios")
    arquivos = entradas.get("arquivos")
    if not isinstance(arquivos, list):
        problemas.append(f"{nome}: entradas.arquivos ausente ou não é lista")
    conversao = dados.get("conversao")
    if not isinstance(conversao, dict):
        problemas.append(f"{nome}: conversao ausente ou não é objeto")
    paginas = dados.get("paginas")
    if not isinstance(paginas, list):
        problemas.append(f"{nome}: paginas ausente ou não é lista")
    if len(problemas) > antes:
        return None
    return _Rodada(nome=nome, lote=lote, pedido=casa.group(1), modelo=modelo,
                   servidor_do_modelo=f"{_NOMES_DOS_SERVIDORES.get(programa, programa)} {versao}",
                   arquivos=arquivos, conversao=conversao, paginas=paginas)


def _conferir_mesmo_modelo(m: _Montagem, rodada: _Rodada) -> None:
    """Todas as rodadas com o mesmo modelo e o mesmo servidor do modelo: o acervo tem uma versão só."""
    if m.primeira is None:
        m.primeira = rodada
        return
    if rodada.modelo != m.primeira.modelo:
        m.problemas.append(f"{rodada.nome}: modelo {rodada.modelo} diferente do de {m.primeira.nome} ({m.primeira.modelo})")
    if rodada.servidor_do_modelo != m.primeira.servidor_do_modelo:
        m.problemas.append(f"{rodada.nome}: servidor do modelo {rodada.servidor_do_modelo} diferente do de "
                           f"{m.primeira.nome} ({m.primeira.servidor_do_modelo})")


# Os registros dos lotes.

def _registro(m: _Montagem, rodada: _Rodada) -> tuple[dict, str] | None:
    """Os documentos do registro <lotes>/<lote>.json, por id, e a pasta dos PDFs. Lido uma vez por lote."""
    lote = rodada.lote
    if lote in m.registros:
        return m.registros[lote]
    m.registros[lote] = None
    arquivo = m.lotes / f"{lote}.json"
    if not arquivo.is_file():
        m.problemas.append(f"{rodada.nome}: registro do lote {lote} ausente ({arquivo})")
        return None
    try:
        registro = _ler_json(arquivo)
        documentos = registro["documentos"]
        pasta = pasta_do_lote(registro)
        if not isinstance(documentos, list) or not _e_texto(pasta):
            raise TypeError("documentos ou pasta fora do formato")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, AttributeError) as erro:
        m.problemas.append(f"{rodada.nome}: registro do lote {lote} ilegível ou fora do formato ({type(erro).__name__})")
        return None
    if registro.get("lote") != lote:
        m.problemas.append(f"{rodada.nome}: o registro {arquivo.name} é de outro lote")
        return None
    # A pasta vira caminho de leitura: cada parte (separada por /) passa pela regra de nome seguro,
    # antes de montar o caminho. Assim não há .., raiz, unidade, contrabarra nem nome reservado.
    if not all(_nome_seguro(parte) for parte in pasta.split("/")):
        m.problemas.append(f"{rodada.nome}: pasta do registro do lote {lote} com parte que não é nome seguro "
                           "([A-Za-z0-9_.-] em cada parte separada por /, sem .., raiz nem nome reservado)")
        return None
    por_id ={d["id"]: d for d in documentos if isinstance(d, dict) and isinstance(d.get("id"), str)}
    m.registros[lote] = (por_id, pasta)
    return m.registros[lote]


# Os laudos de cada rodada.

def _pdf_conferido(m: _Montagem, rodada: _Rodada, prefixo: str, documento: str, sha_da_rodada: str,
                   registro: tuple[dict, str]) -> tuple[str, bytes] | None:
    """O SHA-256 e os bytes do PDF, se a rodada, o registro, a trava de fictícios e o arquivo concordam."""
    por_id, pasta = registro
    no_registro = por_id.get(documento)
    if no_registro is None:
        m.problemas.append(f"{prefixo}: documento fora do registro do lote {rodada.lote}")
        return None
    sha_do_registro = no_registro.get("pdf_sha256")
    if not isinstance(sha_do_registro, str) or sha_do_registro.lower() != sha_da_rodada:
        m.problemas.append(f"{prefixo}: SHA-256 da rodada diferente do registro do lote {rodada.lote}")
        return None
    try:
        na_lista = m.na_lista(sha_da_rodada) is True  # só verdadeiro de verdade passa
    except Exception as erro:  # trava que falha nunca deixa passar
        m.problemas.append(f"{prefixo}: a trava de fictícios falhou ({type(erro).__name__}); tratado como fora da lista")
        return None
    if not na_lista:
        m.problemas.append(f"{prefixo}: SHA-256 fora da lista de fictícios")
        return None
    caminho = m.laudos / pasta / "laudos" / f"{documento}.pdf"
    if not caminho.is_file():
        m.problemas.append(f"{prefixo}: PDF ausente ({caminho})")
        return None
    corpo = caminho.read_bytes()
    if hashlib.sha256(corpo).hexdigest() != sha_da_rodada:
        m.problemas.append(f"{prefixo}: o PDF {caminho} tem SHA-256 diferente do da rodada")
        return None
    if not corpo.startswith(b"%PDF-"):  # o simulador recusaria o envio (tipo_nao_aceito)
        m.problemas.append(f"{prefixo}: o arquivo {caminho} não começa com %PDF-")
        return None
    return sha_da_rodada, corpo


def _paginas_em_ordem(m: _Montagem, rodada: _Rodada, prefixo: str, documento: str,
                      gravadas: list) -> tuple[int, list] | None:
    """As páginas gravadas do documento, ordenadas pelo número de <documento>-<n>.png e numeradas de 1 a N.

    N vem de conversao[documento].paginas. Aceita também <documento>-<n> sem .png.
    """
    conversao = rodada.conversao.get(documento)
    n = conversao.get("paginas") if isinstance(conversao, dict) else None
    if not _e_inteiro(n) or not 1 <= n <= LIMITE_DE_PAGINAS:
        m.problemas.append(f"{prefixo}: conversão sem número de páginas de 1 a {LIMITE_DE_PAGINAS}")
        return None
    padrao = re.compile(re.escape(documento) + r"-([1-9][0-9]{0,5})(?:\.png)?")
    numeradas = []
    for pagina in gravadas:
        nome = pagina.get("pagina")
        casa = padrao.fullmatch(nome) if isinstance(nome, str) else None
        if casa is None:
            m.problemas.append(f"{prefixo}: nome da página fora de {documento}-<n>.png")
            return None
        numeradas.append((int(casa.group(1)), pagina))
    numeradas.sort(key=lambda par: par[0])
    numeros = [numero for numero, _ in numeradas]
    if numeros != list(range(1, n + 1)):
        m.problemas.append(f"{prefixo}: páginas gravadas {numeros} e a conversão diz {n} páginas")
        return None
    for numero, pagina in numeradas:
        if not _e_tempo_valido(pagina.get("tempo_total_s")):
            m.problemas.append(f"{prefixo} página {numero}: tempo_total_s não é número de "
                               f"{TEMPO_MINIMO_DA_PAGINA_S:g} a {TEMPO_MAXIMO_DA_PAGINA_S:g} segundos")
            return None
    return n, [pagina for _, pagina in numeradas]


def _problema_da_pagina_montada(montada: object) -> str | None:
    """O que está fora do formato de montar_pagina (estado, cabecalho, itens com impresso), ou None."""
    if not isinstance(montada, dict):
        return "algo que não é objeto"
    if montada.get("estado") not in _ESTADOS_DA_PAGINA:
        return "estado que não é pronta nem falhou"
    if not isinstance(montada.get("cabecalho"), dict):
        return "cabecalho que não é objeto"
    itens = montada.get("itens")
    if not isinstance(itens, list) or not all(isinstance(item, dict) and "impresso" in item for item in itens):
        return "itens que não são lista de objetos com impresso"
    if montada["estado"] == "falhou" and itens:
        return "página falhou com itens"
    return None


def _leitura(m: _Montagem, rodada: _Rodada, prefixo: str, paginas: list) -> dict | None:
    """A leitura do laudo nesta rodada: cada página por montar_pagina, o documento por conferir_documento."""
    montadas, cabecalhos = [], []
    for numero, pagina in enumerate(paginas, start=1):
        try:
            montada = m.montar_pagina(pagina.get("lido"), m.catalogo)
        except Exception as erro:
            m.problemas.append(f"{prefixo} página {numero}: montar_pagina levantou {type(erro).__name__}")
            return None
        problema = _problema_da_pagina_montada(montada)
        if problema is not None:
            m.problemas.append(f"{prefixo} página {numero}: montar_pagina devolveu {problema}")
            return None
        # R22: o impresso cru do modelo vira os quatro campos do contrato. descartados não entra.
        itens = [{**item, "impresso": impresso_para_contrato(item["impresso"])} for item in montada["itens"]]
        # endireitada é falso: na rodada, a leitura não endireitou página nenhuma.
        montadas.append({"numero": numero, "estado": montada["estado"], "endireitada": False, "itens": itens,
                         "tempo_total_s": pagina["tempo_total_s"]})
        cabecalhos.append(montada["cabecalho"])
    try:
        documento = m.conferir_documento(cabecalhos)
    except Exception as erro:
        m.problemas.append(f"{prefixo}: conferir_documento levantou {type(erro).__name__}")
        return None
    if not isinstance(documento, dict) or any(chave not in documento for chave in CAMPOS_DO_CABECALHO):
        m.problemas.append(f"{prefixo}: conferir_documento devolveu sem os quatro campos do cabeçalho")
        return None
    return {
        "rodada": rodada.nome,
        "versoes": {"leitura": m.versao_leitura, "modelo": rodada.modelo, "servidor_do_modelo": rodada.servidor_do_modelo,
                    "pedido": rodada.pedido, "regras": m.versao_regras, "catalogo": m.catalogo.versao},
        "documento": {chave: documento[chave] for chave in CAMPOS_DO_CABECALHO},
        "paginas": montadas,
    }


def _guardar(m: _Montagem, prefixo: str, lote: str, documento: str, sha: str, corpo: bytes, n: int, leitura: dict) -> None:
    """Acrescenta a leitura ao laudo. O mesmo PDF tem sempre o mesmo lote, documento e número de páginas."""
    if m.por_nome.setdefault((lote, documento), sha) != sha:
        m.problemas.append(f"{prefixo}: outro PDF já entrou como {lote} {documento}")
        return
    laudo = m.montados.get(sha)
    if laudo is None:
        m.montados[sha] = _LaudoMontado(sha256=sha, lote=lote, documento=documento, paginas=n, corpo=corpo,
                                        leituras=[leitura])
    elif (laudo.lote, laudo.documento) != (lote, documento):
        m.problemas.append(f"{prefixo}: o mesmo PDF já entrou como {laudo.lote} {laudo.documento}")
    elif laudo.paginas != n:
        m.problemas.append(f"{prefixo}: {n} páginas nesta rodada e {laudo.paginas} páginas em outra")
    else:
        laudo.leituras.append(leitura)


def _montar_rodada(m: _Montagem, rodada: _Rodada) -> None:
    _conferir_mesmo_modelo(m, rodada)
    m.pedidos.append(rodada.pedido)
    registro = _registro(m, rodada)

    # As páginas gravadas, por documento. Página de documento que não está em entradas.arquivos é problema.
    por_documento: dict[str, list] = {}
    for indice, pagina in enumerate(rodada.paginas):
        if not isinstance(pagina, dict) or not isinstance(pagina.get("documento"), str):
            m.problemas.append(f"{rodada.nome}: paginas[{indice}] sem documento")
            continue
        por_documento.setdefault(pagina["documento"], []).append(pagina)
    nomes = {a["nome"][:-4] for a in rodada.arquivos
             if isinstance(a, dict) and isinstance(a.get("nome"), str) and a["nome"].endswith(".pdf")}
    sobrando = sorted(set(por_documento) - nomes)
    if sobrando:
        m.problemas.append(f"{rodada.nome}: páginas de documento fora de entradas.arquivos: {', '.join(map(ascii, sobrando))}")

    vistos_documento, vistos_sha = set(), set()
    for indice, arquivo in enumerate(rodada.arquivos):
        nome = arquivo.get("nome") if isinstance(arquivo, dict) else None
        if not isinstance(nome, str) or not nome.endswith(".pdf"):
            m.problemas.append(f"{rodada.nome}: entradas.arquivos[{indice}].nome ausente ou sem .pdf no fim")
            continue
        documento = nome[:-4]
        if not _nome_seguro(documento):
            m.problemas.append(f"{rodada.nome} {ascii(documento)}: nome de documento que não serve como arquivo "
                               "([A-Za-z0-9_.-], até 100 caracteres, sem nome reservado do Windows)")
            continue
        prefixo = f"{rodada.nome} {rodada.lote} {documento}"
        if documento in vistos_documento:
            m.problemas.append(f"{prefixo}: documento repetido na rodada")
            continue
        vistos_documento.add(documento)
        sha_da_rodada = arquivo.get("sha256")
        if not isinstance(sha_da_rodada, str) or _SHA256.fullmatch(sha_da_rodada) is None:
            m.problemas.append(f"{prefixo}: sha256 da rodada ausente ou fora do formato")
            continue
        sha_da_rodada = sha_da_rodada.lower()
        if sha_da_rodada in vistos_sha:
            m.problemas.append(f"{prefixo}: SHA-256 repetido na rodada (o mesmo PDF com dois nomes)")
            continue
        vistos_sha.add(sha_da_rodada)
        if registro is None:
            continue  # o problema do registro já foi anotado
        pdf = _pdf_conferido(m, rodada, prefixo, documento, sha_da_rodada, registro)
        if pdf is None:
            continue
        ordenadas = _paginas_em_ordem(m, rodada, prefixo, documento, por_documento.get(documento, []))
        if ordenadas is None:
            continue
        n, paginas = ordenadas
        leitura = _leitura(m, rodada, prefixo, paginas)
        if leitura is not None:
            _guardar(m, prefixo, rodada.lote, documento, pdf[0], pdf[1], n, leitura)


# O catálogo e o índice antigo.

def _resposta_do_catalogo_conferida(catalogo: object, problemas: list[str]) -> dict | None:
    """A resposta de /catalogo, já conferida pelo validador do contrato e com a versão do Catalogo."""
    try:
        versao = catalogo.versao
        resposta = resposta_do_catalogo(catalogo.bruto)
    except (AttributeError, KeyError, TypeError) as erro:
        problemas.append(f"catálogo fora do formato do catalogo_exames.json ({type(erro).__name__})")
        return None
    try:
        validar_catalogo(resposta)
    except ContratoInvalido as erro:
        problemas.append(f"catálogo fora do contrato: {erro}")
        return None
    if not _e_texto(versao) or versao != resposta["versao"]:
        problemas.append("catálogo: a versão do Catalogo é diferente da versão do catalogo_exames.json")
        return None
    return resposta


def _versoes_das_imagens_antigas(acervo: Path, problemas: list[str]) -> dict:
    """modulo, imagem_da_caixa e isolamento do indice.json que já existe (a etapa de imagens os grava)."""
    arquivo = acervo / "indice.json"
    if not arquivo.exists():
        return {}
    try:
        indice = _ler_json(arquivo)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erro:
        problemas.append(f"indice.json já existe e está ilegível ({type(erro).__name__}); confira ou apague {arquivo}")
        return {}
    versao = indice.get("versao") if isinstance(indice, dict) else None
    if not isinstance(versao, dict):
        problemas.append(f"indice.json já existe e está fora do formato (sem versao); confira ou apague {arquivo}")
        return {}
    return {chave: versao[chave] for chave in VERSOES_DAS_IMAGENS if isinstance(versao.get(chave), str)}


# A montagem.

def montar_leituras(*, rodadas: Path, lotes: Path, laudos: Path, acervo: Path, catalogo, versao_leitura: str,
                    versao_regras: str, montar_pagina: Callable, conferir_documento: Callable,
                    na_lista: Callable[[str], bool] = esta_na_lista,
                    nomes_das_rodadas: tuple[str, ...] = RODADAS) -> list[str]:
    """Monta as leituras do acervo a partir das rodadas gravadas. Devolve os SHA-256 montados, na ordem.

    `catalogo` é o Catalogo do plano da leitura (usa `.versao` e `.bruto`). Confere tudo
    antes de gravar: com qualquer problema, MontagemInvalida e nada é gravado. Grava
    laudos/<sha256>/leituras.json, para-enviar/<lote>/<documento>.pdf, catalogo.json e,
    por último, indice.json (mantendo modulo, imagem_da_caixa e isolamento do antigo).
    """
    rodadas, lotes, laudos, acervo = Path(rodadas), Path(lotes), Path(laudos), Path(acervo)
    problemas: list[str] = []
    for nome, valor in (("versao_leitura", versao_leitura), ("versao_regras", versao_regras)):
        if not _e_texto(valor):
            problemas.append(f"{nome}: ausente, vazio ou não é texto")
    resposta_catalogo = _resposta_do_catalogo_conferida(catalogo, problemas)
    versoes_antigas = _versoes_das_imagens_antigas(acervo, problemas)

    m = _Montagem(lotes=lotes, laudos=laudos, catalogo=catalogo, versao_leitura=versao_leitura,
                  versao_regras=versao_regras, montar_pagina=montar_pagina, conferir_documento=conferir_documento,
                  na_lista=na_lista, problemas=problemas)
    if resposta_catalogo is not None:
        vistas: set = set()
        for nome in nomes_das_rodadas:
            if nome in vistas:  # a mesma rodada duas vezes daria rodada repetida no laudo
                problemas.append(f"{nome}: rodada repetida em nomes_das_rodadas")
                continue
            vistas.add(nome)
            rodada = _ler_rodada(rodadas, nome, problemas)
            if rodada is not None:
                _montar_rodada(m, rodada)
        if not m.montados and not problemas:
            problemas.append("nenhum laudo para montar")

    arquivos = [] if problemas else _arquivos_do_acervo(m, acervo, resposta_catalogo, versoes_antigas)
    if problemas:
        raise MontagemInvalida(problemas)
    _gravar(arquivos)
    return list(m.montados)


def _arquivos_do_acervo(m: _Montagem, acervo: Path, resposta_catalogo: dict,
                        versoes_antigas: dict) -> list[tuple[Path, str | bytes]]:
    """Cada arquivo a gravar e o conteúdo, já pronto em memória; o índice por último.

    Texto que não vira UTF-8 (substituto solto vindo de um escape no JSON do modelo) ou
    número que não é finito entram em problemas, antes de gravar qualquer coisa.
    """
    arquivos: list[tuple[Path, str | bytes]] = []

    def texto(caminho: Path, dados: object, origem: str) -> None:
        try:
            conteudo = _texto_json(dados)
            conteudo.encode("utf-8")
        except UnicodeEncodeError:
            m.problemas.append(f"{origem}: texto que não vira UTF-8 (caractere substituto solto)")
            return
        except (ValueError, TypeError) as erro:
            m.problemas.append(f"{origem}: conteúdo que não vira JSON ({type(erro).__name__})")
            return
        arquivos.append((caminho, conteudo))

    for laudo in m.montados.values():
        origem = f"laudos/{laudo.sha256}/leituras.json ({laudo.lote} {laudo.documento})"
        texto(acervo / "laudos" / laudo.sha256 / "leituras.json", laudo.leituras, origem)
        arquivos.append((acervo / "para-enviar" / laudo.lote / f"{laudo.documento}.pdf", laudo.corpo))
    texto(acervo / "catalogo.json", resposta_catalogo, "catalogo.json")
    versao = {**versoes_antigas,
              "leitura": m.versao_leitura, "regras": m.versao_regras, "catalogo": m.catalogo.versao,
              "modelo": m.primeira.modelo, "servidor_do_modelo": m.primeira.servidor_do_modelo,
              "pedido": max(m.pedidos, key=int)}
    indice = {"formato": FORMATO_DO_ACERVO, "versao": versao,
              "laudos": {laudo.sha256: {"lote": laudo.lote, "documento": laudo.documento, "paginas": laudo.paginas}
                         for laudo in m.montados.values()}}
    texto(acervo / "indice.json", indice, "indice.json")
    return arquivos


# A conferência: cada leitura gravada vira consulta válida no simulador?

class _RelogioDaConferencia:
    def __init__(self) -> None:
        self.agora = _INICIO_DA_CONFERENCIA

    def __call__(self) -> float:
        return self.agora

    def avancar(self, segundos: float) -> None:
        self.agora += segundos


def _ler_para_conferir(arquivo: Path, nome: str, problemas: list[str]) -> object | None:
    if not arquivo.is_file():
        problemas.append(f"{nome}: ausente ({arquivo}); rode antes a etapa leituras do montar_dados")
        return None
    try:
        return _ler_json(arquivo)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erro:
        problemas.append(f"{nome}: ilegível ({type(erro).__name__})")
        return None


def _entrada_do_indice(sha: object, entrada: object, problemas: list[str]) -> tuple[str, str, int] | None:
    """Lote, documento e páginas de uma entrada de indice.json; fora do formato, anota e devolve None."""
    lote = entrada.get("lote") if isinstance(entrada, dict) else None
    documento = entrada.get("documento") if isinstance(entrada, dict) else None
    paginas = entrada.get("paginas") if isinstance(entrada, dict) else None
    if not (isinstance(sha, str) and _SHA256_MINUSCULO.fullmatch(sha)):
        problemas.append(f"indice.json: laudo com chave que não é SHA-256 em minúsculas: {ascii(sha)[:80]}")
        return None
    if not (_nome_seguro(lote) and _nome_seguro(documento)) or not _e_inteiro(paginas) \
            or not 1 <= paginas <= LIMITE_DE_PAGINAS:
        problemas.append(f"{sha}: entrada do índice com lote, documento ou paginas fora do formato")
        return None
    return lote, documento, paginas


def _laudos_para_conferir(acervo: Path, laudos_do_indice: dict, problemas: list[str]) -> dict[str, Laudo]:
    """Os laudos do índice com as leituras lidas por ler_leituras e as versões de imagem pendentes."""
    laudos: dict[str, Laudo] = {}
    for sha, entrada in laudos_do_indice.items():
        conferida = _entrada_do_indice(sha, entrada, problemas)
        if conferida is None:
            continue
        lote, documento, paginas = conferida
        try:
            leituras = ler_leituras(acervo / "laudos" / sha, paginas)
        except AcervoInvalido as erro:
            problemas.append(f"{sha}: {erro}")
            continue
        laudos[sha] = Laudo(sha256=sha, lote=lote, documento=documento, paginas=paginas, leituras=leituras,
                            versoes_imagens=dict(VERSOES_PENDENTES), pasta=acervo / "laudos" / sha)
    return laudos


def conferir_leituras(acervo: Path) -> list[str]:
    """Os problemas das leituras gravadas; lista vazia quer dizer que toda leitura vira consulta válida.

    Monta em memória um Acervo (versões de imagem pendentes) e uma Simulacao que aceita
    qualquer laudo, sem cota e com relógio controlado. Cada laudo é enviado com os bytes
    de para-enviar tantas vezes quantas são as leituras; depois de 10.000 s, cada
    consulta passa por validar_consulta e conferir_contra_catalogo. Cada problema cita
    o SHA-256, a rodada e o erro.
    """
    acervo = Path(acervo)
    problemas: list[str] = []
    indice = _ler_para_conferir(acervo / "indice.json", "indice.json", problemas)
    catalogo = _ler_para_conferir(acervo / "catalogo.json", "catalogo.json", problemas)
    if indice is None or catalogo is None:
        return problemas
    try:
        validar_catalogo(catalogo)
    except ContratoInvalido as erro:
        return problemas + [f"catalogo.json fora do contrato: {erro}"]
    versao = indice.get("versao") if isinstance(indice, dict) else None
    laudos_do_indice = indice.get("laudos") if isinstance(indice, dict) else None
    if not isinstance(versao, dict) or not isinstance(laudos_do_indice, dict):
        return problemas + ["indice.json: versao ou laudos ausente ou não é objeto"]

    laudos = _laudos_para_conferir(acervo, laudos_do_indice, problemas)
    if not laudos:
        return problemas or ["indice.json: nenhum laudo para conferir"]
    relogio = _RelogioDaConferencia()
    simulacao = Simulacao(Acervo(versao={**versao, **VERSOES_PENDENTES}, catalogo=catalogo, laudos=laudos, incompletos=()),
                          relogio=relogio, cota_envios=10 ** 9, cota_paginas=10 ** 9, na_lista=lambda sha: True)
    for sha, laudo in laudos.items():
        para_enviar = f"para-enviar/{laudo.lote}/{laudo.documento}.pdf"
        caminho = acervo / "para-enviar" / laudo.lote / f"{laudo.documento}.pdf"
        if not caminho.is_file():
            problemas.append(f"{sha}: {para_enviar} ausente")
            continue
        corpo = caminho.read_bytes()
        if hashlib.sha256(corpo).hexdigest() != sha:
            problemas.append(f"{sha}: {para_enviar} tem SHA-256 diferente do laudo")
            continue
        try:
            protocolos = [simulacao.enviar(_CONTA_DA_CONFERENCIA, corpo) for _ in laudo.leituras]
        except SemMaterial:
            problemas.append(f"{sha}: o simulador não achou o material do laudo")
            continue
        relogio.avancar(_AVANCO_DA_CONFERENCIA_S)
        for leitura, protocolo in zip(laudo.leituras, protocolos):
            consulta = simulacao.consultar(protocolo)
            # A rodada que o simulador usou; sem ela (envio recusado antes de achar o laudo), a do envio.
            rodada = (consulta.get("simulado") or {}).get("rodada", leitura.rodada)
            if consulta.get("estado") != "pronto":
                problemas.append(f"{sha} {rodada}: a consulta não chegou a pronto")
            try:
                validar_consulta(consulta)
            except ContratoInvalido as erro:
                problemas.extend(f"{sha} {rodada}: {e}" for e in erro.erros)
            problemas.extend(f"{sha} {rodada}: {e}" for e in conferir_contra_catalogo(consulta, catalogo))
    return problemas


# As imagens e a cópia limpa: os quadros da caixa viram paginas/<n>.png e copia-limpa.pdf.

# O serviço da caixa abre a 200 pontos por polegada; a pasta de 150 é só do teste da leitura.
DPI_DO_SERVICO = 200
FORMATO_DOS_QUADROS = "SDLKPX01"
# Teto do `bytes` do manifesto, antes de ler o arquivo: 100 páginas do maior quadro que o
# formato aceita (ia/comum/pontos.py: PAGINAS_MAXIMAS x (TAMANHO_CABECALHO + PONTOS_MAXIMOS x
# CANAIS)), ou seja 100 x (32 + 16.000.000 x 3) = 4.800.003.200 bytes. Repetido aqui porque
# ia.comum.pontos só é importado dentro de `principal`; um teste confere que bate.
TETO_DOS_QUADROS = 100 * (32 + 16_000_000 * 3)
_MOTIVO_CURTO = re.compile(r"[a-z_]{1,32}")


@dataclass(frozen=True)
class Resumo:
    """O que a etapa de imagens gravou.

    `sem_quadros` traz "<lote> <documento>" de cada laudo do índice que não está em nenhum
    manifesto, na ordem do índice; `fora_do_indice` conta os documentos dos manifestos que
    não estão no índice (ignorados).
    """

    completos: int
    paginas: int
    sem_quadros: tuple[str, ...]
    fora_do_indice: int = 0


@dataclass(frozen=True)
class _Quadros:
    """Um documento de um manifesto: o lote (nome da pasta), a pasta de 200 e a entrada do manifesto."""

    lote: str
    pasta: Path
    item: dict


def _curto(valor: object) -> str:
    """Valor de manifesto ou de cabeçalho numa mensagem: em ASCII e curto."""
    return ascii(valor)[:40]


def _nome_do_erro(erro: Exception) -> str:
    """O tipo do erro e, se houver, o motivo curto (o vocabulário de FormatoInvalido); nunca a mensagem."""
    motivo = getattr(erro, "motivo", None)
    if isinstance(motivo, str) and _MOTIVO_CURTO.fullmatch(motivo):
        return f"{type(erro).__name__} {motivo}"
    return type(erro).__name__


def _entradas_do_indice(acervo: Path, problemas: list[str]) -> tuple[dict | None, dict[str, tuple[str, str, int]]]:
    """O indice.json lido e os laudos dele (SHA-256 para lote, documento e páginas), na ordem do arquivo."""
    indice = _ler_para_conferir(acervo / "indice.json", "indice.json", problemas)
    if indice is None:
        return None, {}
    versao = indice.get("versao") if isinstance(indice, dict) else None
    laudos = indice.get("laudos") if isinstance(indice, dict) else None
    if not isinstance(versao, dict) or not isinstance(laudos, dict) or not laudos:
        problemas.append("indice.json: versao ou laudos ausente, vazio ou não é objeto")
        return None, {}
    entradas = {}
    for sha, entrada in laudos.items():
        conferida = _entrada_do_indice(sha, entrada, problemas)
        if conferida is not None:
            entradas[sha] = conferida
    return indice, entradas


def _manifestos(quadros: Path, problemas: list[str]) -> tuple[str | None, dict[str, _Quadros]]:
    """Lê e confere cada <quadros>/<lote>/200/manifesto.json.

    Devolve a versao_da_caixa (a mesma em todos) e os documentos por pdf_sha256 em minúsculas.
    Só a pasta de DPI_DO_SERVICO entra; as outras resoluções são ignoradas.
    """
    if not quadros.is_dir():
        problemas.append(f"pasta dos quadros ausente ({quadros})")
        return None, {}
    dpi = str(DPI_DO_SERVICO)
    versoes: dict[str, str] = {}  # versao_da_caixa: o primeiro manifesto que a trouxe
    por_sha: dict[str, _Quadros] = {}
    lidos = 0
    for pasta_do_lote in sorted(p for p in quadros.iterdir() if p.is_dir()):
        pasta = pasta_do_lote / dpi
        if not pasta.is_dir():
            continue
        nome = f"{pasta_do_lote.name}/{dpi}/manifesto.json"
        arquivo = pasta / "manifesto.json"
        if not arquivo.is_file():
            problemas.append(f"{nome}: ausente, e a pasta {pasta_do_lote.name}/{dpi} existe (cópia dos quadros incompleta?)")
            continue
        try:
            manifesto = _ler_json(arquivo)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erro:
            problemas.append(f"{nome}: ilegível ({type(erro).__name__})")
            continue
        if not isinstance(manifesto, dict):
            problemas.append(f"{nome}: não é objeto")
            continue
        lidos += 1
        antes = len(problemas)
        if manifesto.get("lote") != pasta_do_lote.name:
            problemas.append(f"{nome}: lote diferente do nome da pasta")
        if manifesto.get("formato") != FORMATO_DOS_QUADROS:
            problemas.append(f"{nome}: formato diferente de {FORMATO_DOS_QUADROS}")
        if not _e_inteiro(manifesto.get("dpi")) or manifesto["dpi"] != DPI_DO_SERVICO:
            problemas.append(f"{nome}: dpi diferente de {DPI_DO_SERVICO}")
        versao = manifesto.get("versao_da_caixa")
        if _e_texto(versao):
            versoes.setdefault(versao, nome)
        else:
            problemas.append(f"{nome}: versao_da_caixa ausente, vazia ou não é texto")
        documentos = manifesto.get("documentos")
        if not isinstance(documentos, list):
            problemas.append(f"{nome}: documentos ausente ou não é lista")
        if len(problemas) > antes:
            continue
        for indice, item in enumerate(documentos):
            onde = f"{nome}: documentos[{indice}]"
            if not isinstance(item, dict):
                problemas.append(f"{onde}: não é objeto")
                continue
            pdf_sha = item.get("pdf_sha256")
            if not isinstance(pdf_sha, str) or _SHA256.fullmatch(pdf_sha) is None:
                problemas.append(f"{onde}: pdf_sha256 ausente ou fora do formato")
                continue
            pdf_sha = pdf_sha.lower()
            if pdf_sha in por_sha:
                problemas.append(f"{onde}: pdf_sha256 repetido (o mesmo PDF já está nos quadros de {por_sha[pdf_sha].lote})")
                continue
            por_sha[pdf_sha] = _Quadros(lote=pasta_do_lote.name, pasta=pasta, item=item)
    if lidos == 0:
        problemas.append(f"nenhum manifesto legível em {quadros} (<lote>/{dpi}/manifesto.json)")
    if len(versoes) > 1:
        problemas.append("versao_da_caixa diferente entre os manifestos: "
                         + "; ".join(f"{_curto(versao)} em {nome}" for versao, nome in versoes.items()))
    return (next(iter(versoes)) if len(versoes) == 1 else None), por_sha


def _quadros_conferidos(lote: str, documento: str, n: int, quadros: _Quadros, ler_quadros: Callable,
                        problemas: list[str]) -> list | None:
    """Os n pares (cabeçalho, corpo) do arquivo de quadros, se o manifesto, o arquivo e os quadros concordam."""
    prefixo = f"{lote} {documento}"
    item = quadros.item
    id_ = item.get("id")
    if not _nome_seguro(id_):
        problemas.append(f"{prefixo}: id do manifesto de {quadros.lote} que não serve como nome de arquivo "
                         "([A-Za-z0-9_.-], sem caminho nem nome reservado do Windows)")
        return None
    if (quadros.lote, id_) != (lote, documento):
        problemas.append(f"{prefixo}: o manifesto de quadros traz este PDF como {quadros.lote} {id_}")
        return None
    nome = f"{quadros.lote}/{DPI_DO_SERVICO}/{id_}.quadros"
    paginas = item.get("paginas")
    if not _e_inteiro(paginas) or paginas != n:
        problemas.append(f"{prefixo}: o manifesto diz {_curto(paginas)} páginas e o índice diz {n}")
        return None
    tamanho = item.get("bytes")
    if not _e_inteiro(tamanho) or tamanho < 1:
        problemas.append(f"{prefixo}: bytes do manifesto ausente ou não é inteiro positivo")
        return None
    if tamanho > TETO_DOS_QUADROS:
        problemas.append(f"{prefixo}: bytes do manifesto acima do teto de {TETO_DOS_QUADROS} (100 páginas do maior quadro)")
        return None
    sha_dos_quadros = item.get("quadros_sha256")
    if not isinstance(sha_dos_quadros, str) or _SHA256.fullmatch(sha_dos_quadros) is None:
        problemas.append(f"{prefixo}: quadros_sha256 do manifesto ausente ou fora do formato")
        return None
    arquivo = quadros.pasta / f"{id_}.quadros"
    # O tamanho antes de ler (arquivo enorme não entra na memória) e de novo depois (mudou no meio).
    # is_file fica dentro da proteção: no Python 3.12 ele levanta PermissionError em vez de devolver falso.
    try:
        if not arquivo.is_file():
            problemas.append(f"{prefixo}: {nome} ausente, e o manifesto o lista")
            return None
        dados = arquivo.read_bytes() if arquivo.stat().st_size == tamanho else None
    except OSError as erro:
        problemas.append(f"{prefixo}: não foi possível ler {nome} ({type(erro).__name__})")
        return None
    if dados is None or len(dados) != tamanho:
        problemas.append(f"{prefixo}: {nome} com tamanho diferente de bytes do manifesto ({tamanho})")
        return None
    if hashlib.sha256(dados).hexdigest() != sha_dos_quadros.lower():
        problemas.append(f"{prefixo}: SHA-256 de {nome} diferente do quadros_sha256 do manifesto")
        return None

    # A leitura é preguiçosa e a recusa pode vir depois da última página (bytes sobrando):
    # o iterador é esgotado antes de usar qualquer quadro. Passou de n, para ali.
    pares: list = []
    try:
        for cabecalho, corpo in ler_quadros(io.BytesIO(dados)):
            pares.append((cabecalho, corpo))
            if len(pares) > n:
                break
    except Exception as erro:
        problemas.append(f"{prefixo}: ler_quadros recusou {nome} ({_nome_do_erro(erro)})")
        return None
    if len(pares) != n:
        quantos = f"mais de {n}" if len(pares) > n else str(len(pares))
        problemas.append(f"{prefixo}: {nome} tem {quantos} quadros, e o manifesto e o índice dizem {n} páginas")
        return None
    for numero, (cabecalho, _) in enumerate(pares, start=1):
        pagina = getattr(cabecalho, "pagina", None)
        total = getattr(cabecalho, "total_paginas", None)
        if not (_e_inteiro(pagina) and pagina == numero and _e_inteiro(total) and total == n):
            problemas.append(f"{prefixo}: o quadro {numero} de {nome} diz página {_curto(pagina)} de {_curto(total)}, "
                             f"e devia ser a página {numero} de {n}")
            return None
        # O cabeçalho falso dos testes não tem dpi; o Cabecalho de ia.comum.pontos sempre tem.
        dpi = getattr(cabecalho, "dpi", DPI_DO_SERVICO)
        if not (_e_inteiro(dpi) and dpi == DPI_DO_SERVICO):
            problemas.append(f"{prefixo}: o quadro {numero} de {nome} está a dpi {_curto(dpi)}, "
                             f"e o manifesto e o serviço são de {DPI_DO_SERVICO}")
            return None
    return pares


def _arquivos_do_laudo(pasta: Path, prefixo: str, pares: list, pontos_para_png: Callable, montar_pdf: Callable,
                       texto_das_imagens: str, problemas: list[str]) -> list[tuple[Path, str | bytes]] | None:
    """As imagens, a cópia limpa e o imagens.json do laudo, prontos em memória e conferidos; nada é gravado aqui."""
    arquivos: list[tuple[Path, str | bytes]] = []
    for numero, (cabecalho, corpo) in enumerate(pares, start=1):
        try:
            png = pontos_para_png(cabecalho, corpo)
        except Exception as erro:
            problemas.append(f"{prefixo} página {numero}: pontos_para_png levantou {_nome_do_erro(erro)}")
            return None
        if not isinstance(png, (bytes, bytearray)) or not png.startswith(INICIO_DO_PNG):
            problemas.append(f"{prefixo} página {numero}: pontos_para_png devolveu algo que não começa como PNG")
            return None
        arquivos.append((pasta / "paginas" / f"{numero}.png", bytes(png)))
    try:
        pdf = montar_pdf(list(pares))
    except Exception as erro:
        problemas.append(f"{prefixo}: montar_pdf levantou {_nome_do_erro(erro)}")
        return None
    if not isinstance(pdf, (bytes, bytearray)) or not pdf.startswith(INICIO_DO_PDF):
        problemas.append(f"{prefixo}: montar_pdf devolveu algo que não começa como PDF (%PDF-)")
        return None
    arquivos.append((pasta / "copia-limpa.pdf", bytes(pdf)))
    # Por último: o imagens.json antigo já foi apagado, então, se a gravação parar no meio,
    # o laudo fica sem imagens.json, incompleto.
    arquivos.append((pasta / "imagens.json", texto_das_imagens))
    return arquivos


def _apagar_imagens_json(acervo: Path, sha: str, lote: str, documento: str, problemas: list[str]) -> None:
    """Apaga laudos/<sha>/imagens.json, se existir, e o laudo fica incompleto. Erro de disco vira problema."""
    try:
        (acervo / "laudos" / sha / "imagens.json").unlink(missing_ok=True)
    except OSError as erro:
        problemas.append(f"{lote} {documento}: não foi possível apagar laudos/{sha}/imagens.json ({type(erro).__name__})")


def _conferir_o_acervo(acervo: Path, entradas: dict, esperados: list[str], problemas: list[str]) -> None:
    """carregar_acervo precisa passar, e os incompletos são exatamente `esperados` (sem quadros e com problema)."""
    try:
        carregado = carregar_acervo(acervo)
    except AcervoInvalido as erro:
        problemas.append(f"o acervo não carrega depois das imagens: {erro}")
        return
    if carregado.incompletos == tuple(esperados):
        return
    for sha, (lote, documento, _) in entradas.items():
        if sha in esperados and sha not in carregado.incompletos:
            problemas.append(f"{lote} {documento}: devia ficar incompleto (sem quadros ou com problema) e o acervo o "
                             f"carrega completo (laudos/{sha})")
        elif sha not in esperados and sha in carregado.incompletos:
            problemas.append(f"{lote} {documento}: imagens gravadas agora e o laudo continua incompleto (laudos/{sha})")


def montar_imagens(*, acervo: Path, quadros: Path, versao_modulo: str, ler_quadros: Callable,
                   pontos_para_png: Callable, montar_pdf: Callable) -> Resumo:
    """Monta as imagens e a cópia limpa de cada laudo do acervo a partir dos quadros da caixa.

    Lê só <quadros>/<lote>/200/manifesto.json e os <id>.quadros listados. As três funções
    de fora entram por parâmetro: ler_quadros(fluxo), pontos_para_png(cabecalho, corpo) e
    montar_pdf(lista dos pares (cabecalho, corpo), em ordem).

    1. Índice ilegível, manifesto fora do formato (formato SDLKPX01, dpi 200) ou
       versao_da_caixa diferente entre os manifestos: MontagemInvalida, nada gravado.
    2. Apaga o imagens.json de todo laudo do índice (é derivado e se refaz) e grava modulo,
       imagem_da_caixa e isolamento em versao no indice.json. Daqui em diante, laudo
       completo é só o regravado agora: nenhum carrega com o rótulo de versão errado.
       Imagens.json que não apaga: MontagemInvalida antes de mexer no índice.
    3. Para cada laudo do índice que está num manifesto: o arquivo de quadros com o tamanho
       e o SHA-256 do manifesto; ler_quadros dá exatamente as N páginas do manifesto e do
       índice, de 1 a N, com total N e dpi 200; cada PNG começa como PNG e a cópia limpa
       como PDF. Tudo do laudo é conferido em memória antes de gravar paginas/<n>.png,
       copia-limpa.pdf e, por último, imagens.json. Laudo com problema (inclusive erro de
       disco ao ler ou gravar) fica incompleto; os outros seguem.
    4. Laudo do índice que não está em nenhum manifesto fica incompleto (sem_quadros).
    5. carregar_acervo precisa passar e os incompletos são exatamente os sem quadros mais
       os laudos com problema.
    Qualquer problema em 3 ou 5: MontagemInvalida no fim, com a lista dos laudos que
    ficaram incompletos por problema. Os laudos gravados ficam válidos, e rodar de novo regrava.
    """
    acervo, quadros = Path(acervo), Path(quadros)
    problemas: list[str] = []
    if not _e_texto(versao_modulo):
        problemas.append("versao_modulo: ausente, vazia ou não é texto")
    indice, entradas = _entradas_do_indice(acervo, problemas)
    versao_da_caixa, por_sha = _manifestos(quadros, problemas)
    texto_das_imagens = texto_do_indice = ""
    if not problemas:
        versoes = {"modulo": versao_modulo, "imagem_da_caixa": versao_da_caixa, "isolamento": ISOLAMENTO}
        try:
            texto_das_imagens = _texto_json({"versoes": versoes})
            texto_do_indice = _texto_json({**indice, "versao": {**indice["versao"], **versoes}})
            texto_das_imagens.encode("utf-8")
            texto_do_indice.encode("utf-8")
        except ValueError as erro:  # inclui UnicodeEncodeError: caractere substituto solto num texto
            problemas.append(f"versões ou indice.json que não viram JSON em UTF-8 ({type(erro).__name__})")
    if problemas:
        raise MontagemInvalida(problemas)

    # Nenhum imagens.json antigo sobrevive à troca de versão no índice.
    for sha, (lote, documento, _) in entradas.items():
        _apagar_imagens_json(acervo, sha, lote, documento, problemas)
    if problemas:
        raise MontagemInvalida(problemas + ["o indice.json continua o de antes e nada foi gravado, mas os imagens.json "
                                            "já apagados não voltam: esses laudos ficaram incompletos até rodar de novo"])
    try:
        _gravar([(acervo / "indice.json", texto_do_indice)])
    except OSError as erro:
        raise MontagemInvalida([f"indice.json: não foi possível gravar ({type(erro).__name__}); os imagens.json "
                                "já foram apagados e todo laudo ficou incompleto. Rode de novo."]) from None

    completos = paginas = 0
    sem_quadros: list[str] = []
    incompletos: list[str] = []  # SHA-256 dos sem quadros e dos com problema, na ordem do índice
    com_problema: list[str] = []  # "<lote> <documento>"
    for sha, (lote, documento, n) in entradas.items():
        achado = por_sha.get(sha)
        if achado is None:
            sem_quadros.append(f"{lote} {documento}")
            incompletos.append(sha)
            continue
        pares = _quadros_conferidos(lote, documento, n, achado, ler_quadros, problemas)
        arquivos = None if pares is None else _arquivos_do_laudo(
            acervo / "laudos" / sha, f"{lote} {documento}", pares, pontos_para_png, montar_pdf, texto_das_imagens,
            problemas)
        if arquivos is not None:
            try:
                _gravar(arquivos)
            except OSError as erro:
                problemas.append(f"{lote} {documento}: não foi possível gravar os arquivos do laudo "
                                 f"({type(erro).__name__})")
                # Se a falha foi no próprio imagens.json, ele pode ter ficado pela metade.
                _apagar_imagens_json(acervo, sha, lote, documento, problemas)
                arquivos = None
        if arquivos is None:
            incompletos.append(sha)
            com_problema.append(f"{lote} {documento}")
            continue
        completos += 1
        paginas += n

    _conferir_o_acervo(acervo, entradas, incompletos, problemas)
    if com_problema:
        problemas.append(f"{len(com_problema)} laudo(s) ficaram incompletos por problema: {', '.join(com_problema)}")
    if problemas:
        raise MontagemInvalida(problemas)
    return Resumo(completos=completos, paginas=paginas, sem_quadros=tuple(sem_quadros),
                  fora_do_indice=len(por_sha.keys() - entradas.keys()))


# Linha de comando.

def _contar(acervo: Path, montados: list[str]) -> tuple[int, int, int]:
    """Laudos, leituras e páginas (as dos laudos, não as das leituras) do que foi montado."""
    indice = _ler_json(acervo / "indice.json")
    leituras = sum(len(_ler_json(acervo / "laudos" / sha / "leituras.json")) for sha in montados)
    paginas = sum(indice["laudos"][sha]["paginas"] for sha in montados)
    return len(montados), leituras, paginas


def _principal_leituras(args: argparse.Namespace) -> int:
    try:
        leitura = importlib.import_module("ia.leitura")
        regras = importlib.import_module("ia.leitura.regras")
        pos_modelo = importlib.import_module("ia.leitura.pos_modelo")
        catalogo = regras.carregar()
    except Exception as erro:
        print(f"não foi possível carregar a leitura (ia.leitura): {type(erro).__name__}: {erro}", file=sys.stderr)
        return 2
    try:
        montados = montar_leituras(rodadas=args.rodadas, lotes=args.lotes, laudos=args.laudos, acervo=args.acervo,
                                   catalogo=catalogo, versao_leitura=leitura.VERSAO, versao_regras=regras.VERSAO_REGRAS,
                                   montar_pagina=pos_modelo.montar_pagina,
                                   conferir_documento=pos_modelo.conferir_documento)
    except MontagemInvalida as erro:
        for problema in erro.problemas:
            print(problema, file=sys.stderr)
        print(f"{len(erro.problemas)} problema(s); nada foi gravado.", file=sys.stderr)
        return 1
    laudos, leituras, paginas = _contar(args.acervo, montados)
    print(f"LEITURAS: {laudos} laudos, {leituras} leituras, {paginas} páginas")
    problemas = conferir_leituras(args.acervo)
    for problema in problemas:
        print(problema, file=sys.stderr)
    if problemas:
        print(f"{len(problemas)} problema(s) na conferência das leituras gravadas.", file=sys.stderr)
        return 1
    return 0


def _principal_imagens(args: argparse.Namespace) -> int:
    try:
        funcoes = {"ler_quadros": importlib.import_module("ia.comum.pontos").ler_quadros,
                   "pontos_para_png": importlib.import_module("ia.modulo.imagens").pontos_para_png,
                   "montar_pdf": importlib.import_module("ia.modulo.copia_limpa").montar_pdf}
    except Exception as erro:
        print("não foi possível carregar as funções de fora (ia.comum.pontos, ia.modulo.imagens, "
              f"ia.modulo.copia_limpa): {type(erro).__name__}: {erro}", file=sys.stderr)
        return 2
    try:
        resumo = montar_imagens(acervo=args.acervo, quadros=args.quadros, versao_modulo=args.versao_modulo, **funcoes)
    except MontagemInvalida as erro:
        for problema in erro.problemas:
            print(problema, file=sys.stderr)
        print(f"{len(erro.problemas)} problema(s). Problema no índice ou nos manifestos: nada foi gravado. Problema "
              "num laudo: ele fica incompleto (sem imagens.json), e os outros estão no acervo. Rodar de novo regrava.",
              file=sys.stderr)
        return 1
    print(f"IMAGENS: {resumo.completos} laudos completos, {resumo.paginas} páginas; {len(resumo.sem_quadros)} sem quadros")
    for nome in resumo.sem_quadros:
        print(f"sem quadros: {nome}")
    if resumo.fora_do_indice:
        print(f"{resumo.fora_do_indice} documento(s) dos manifestos fora do índice do acervo, ignorados")
    return 0


def principal(argv: list[str] | None = None) -> int:
    analisador = argparse.ArgumentParser(
        prog="python -m ia.simulador.montar_dados",
        description="Monta o acervo do simulador a partir do material gravado. Só na máquina do time.")
    comandos = analisador.add_subparsers(dest="comando", required=True)
    leituras = comandos.add_parser("leituras", help="rodadas gravadas viram as leituras do acervo")
    leituras.add_argument("--rodadas", required=True, type=Path, help="pasta das rodadas (poc/testes/rodadas)")
    leituras.add_argument("--lotes", required=True, type=Path, help="pasta dos registros de lote (poc/testes/lotes)")
    leituras.add_argument("--laudos", required=True, type=Path, help="pasta dos PDFs fictícios (poc/laudos-sinteticos)")
    leituras.add_argument("--acervo", required=True, type=Path, help="pasta do acervo (ia/simulador/acervo)")
    imagens = comandos.add_parser("imagens", help="quadros da caixa viram as imagens e a cópia limpa do acervo")
    imagens.add_argument("--acervo", required=True, type=Path,
                         help="pasta do acervo, já com a etapa leituras (ia/simulador/acervo)")
    imagens.add_argument("--quadros", required=True, type=Path,
                         help=f"pasta dos quadros da caixa (<lote>/{DPI_DO_SERVICO}/manifesto.json e <id>.quadros)")
    imagens.add_argument("--versao-modulo", required=True, help="versão do módulo de ingestão que monta as imagens")
    args = analisador.parse_args(argv)
    if args.comando == "leituras":
        return _principal_leituras(args)
    if args.comando == "imagens":
        return _principal_imagens(args)
    return 2  # pragma: no cover (argparse já recusa comando desconhecido)


if __name__ == "__main__":
    sys.exit(principal())
