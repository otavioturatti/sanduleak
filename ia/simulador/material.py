"""O acervo do simulador: o material real já gravado que ele devolve.

O acervo é escrito pelo montar_dados.py, na máquina do time, e lido aqui uma vez,
quando o simulador sobe. Formato (plano do simulador, "Formato do acervo"):

    indice.json                      formato, versao (a resposta de /versao) e laudos
    catalogo.json                    a resposta de /catalogo
    laudos/<sha256>/leituras.json    lista não vazia de leituras gravadas
    laudos/<sha256>/imagens.json     versões do módulo e da caixa
    laudos/<sha256>/paginas/<n>.png  a imagem de cada página
    laudos/<sha256>/copia-limpa.pdf  a cópia limpa

Arquivo que falta deixa o laudo incompleto (o simulador não o serve); conteúdo
inválido em arquivo que existe torna o acervo inválido (o simulador não sobe), e
um acervo sem nenhum laudo completo também não sobe. Das imagens e da cópia limpa
só se conferem os primeiros bytes: nada aqui abre PDF nem imagem.

ler_leituras confere só a estrutura e deixa passar item errado (o montar_dados
precisa disso para relatar cada problema). Quem impede o simulador de servir
resposta fora do contrato é carregar_acervo: cada leitura vira a consulta pronto
que ela daria e passa por validar_consulta e conferir_contra_catalogo.

As mensagens de AcervoInvalido dizem o arquivo e o trecho, nunca o valor lido.
Só biblioteca padrão: roda no computador do Kristen.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from ia.contrato.esquema import (ISOLAMENTO, LIMITE_DE_PAGINAS, ContratoInvalido, conferir_contra_catalogo,
                                 validar_catalogo, validar_consulta, validar_versao)

FORMATO_DO_ACERVO = 1

ESTADOS_GRAVADOS = ("pronta", "falhou")
VERSOES_DA_LEITURA = ("leitura", "modelo", "pedido", "regras", "catalogo")
VERSOES_DAS_IMAGENS = ("modulo", "imagem_da_caixa", "isolamento")
CABECALHO_DO_DOCUMENTO = ("laboratorio", "paciente", "data_coleta", "data_liberacao")
INICIO_DO_PNG = b"\x89PNG\r\n\x1a\n"
INICIO_DO_PDF = b"%PDF-"

# Faixa aceita para tempo_total_s (escolha da revisão da Tarefa 4, só para pegar dado
# quebrado): nas 2482 páginas das rodadas gravadas em poc/, o menor é 4,4 s e o maior
# 300,4 s. Fora da faixa, a página terminaria na hora ou nunca.
TEMPO_MINIMO_DA_PAGINA_S = 0.1
TEMPO_MAXIMO_DA_PAGINA_S = 3600.0

# A chave do índice vira nome de pasta: só SHA-256 em minúsculas, como sai de hexdigest().
_SHA256 = re.compile(r"[0-9a-f]{64}")
# lote e documento viram para-enviar/<lote>/<documento>.pdf no montar_dados, que roda
# no Windows do Kristen: só [A-Za-z0-9_.-], de 1 a 100 caracteres, sem começar nem
# terminar por ponto, e sem nome reservado do Windows, sem diferença de maiúsculas e
# com ou sem extensão (o Windows olha a parte antes do primeiro ponto: CON.pdf é CON).
# Só a busca dos reservados ignora maiúsculas: com re.IGNORECASE no padrão inteiro,
# [A-Za-z] passaria letras de fora do ASCII, como o sinal de Kelvin.
_NOME_SEGURO = re.compile(
    r"(?!(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|\Z))"
    r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}"
    r"(?<!\.)"
)
# Imagem de página em paginas/. Outros nomes (.DS_Store, ._1.png, Thumbs.db) são ignorados.
_NOME_DE_IMAGEM = re.compile(r"[0-9]+\.png")
# Protocolo fixo, só para montar a consulta de conferência.
_PROTOCOLO_DE_CONFERENCIA = "00000000-0000-4000-8000-000000000000"
_RODAR_O_MONTAR_DADOS = "o acervo sai do montar_dados (etapas leituras e imagens)"


class AcervoInvalido(Exception):
    """Acervo com conteúdo fora do formato. A mensagem diz o arquivo e o trecho."""


@dataclass(frozen=True)
class Leitura:
    """Uma leitura gravada de um laudo (uma rodada). Quem monta resposta copia os dicionários antes de mexer."""

    rodada: str
    versoes: dict
    documento: dict
    paginas: tuple[dict, ...]


@dataclass(frozen=True)
class Laudo:
    """Um laudo completo do acervo, reconhecido pelo SHA-256 do PDF fictício."""

    sha256: str
    lote: str
    documento: str
    paginas: int
    leituras: tuple[Leitura, ...]
    versoes_imagens: dict
    pasta: Path

    def imagem(self, numero: int) -> bytes | None:
        """A imagem da página, ou None se `numero` não for inteiro de 1 a `paginas` (booleano não é número)."""
        if not _e_inteiro(numero) or not 1 <= numero <= self.paginas:
            return None
        return (self.pasta / "paginas" / f"{numero}.png").read_bytes()

    def copia_limpa(self) -> bytes:
        return (self.pasta / "copia-limpa.pdf").read_bytes()


@dataclass(frozen=True)
class Acervo:
    """O acervo carregado. `laudos` só tem os completos; `incompletos` segue a ordem do índice."""

    versao: dict
    catalogo: dict
    laudos: dict[str, Laudo]
    incompletos: tuple[str, ...]


# Tipos. Em Python, True é int: booleano nunca passa por número nem por inteiro.
def _e_inteiro(valor: object) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _e_tempo_valido(valor: object) -> bool:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return False
    return math.isfinite(valor) and TEMPO_MINIMO_DA_PAGINA_S <= valor <= TEMPO_MAXIMO_DA_PAGINA_S


def _e_texto(valor: object) -> bool:
    return isinstance(valor, str) and valor != ""


def _quantas_paginas(n: int) -> str:
    return "1 página" if n == 1 else f"{n} páginas"


def _existe_arquivo(caminho: Path, nome: str) -> bool:
    """Falso se não existe; erro se existe e não é arquivo (pasta no lugar de arquivo é conteúdo inválido)."""
    if not caminho.exists():
        return False
    if not caminho.is_file():
        raise AcervoInvalido(f"{nome}: não é arquivo")
    return True


def _existe_pasta(caminho: Path, nome: str) -> bool:
    if not caminho.exists():
        return False
    if not caminho.is_dir():
        raise AcervoInvalido(f"{nome}: não é pasta")
    return True


def _ler_json(arquivo: Path, nome: str) -> object:
    try:
        return json.loads(arquivo.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        raise AcervoInvalido(f"{nome}: não está em UTF-8") from None
    except json.JSONDecodeError as erro:
        raise AcervoInvalido(f"{nome}: não é JSON válido (linha {erro.lineno}, coluna {erro.colno})") from None


def _conferir_inicio(arquivo: Path, inicio: bytes, nome: str, tipo: str) -> None:
    with arquivo.open("rb") as fluxo:
        if fluxo.read(len(inicio)) != inicio:
            raise AcervoInvalido(f"{nome}: não começa como {tipo}")


def _conferir_pagina(pagina: object, nome: str, onde: str, esperado: int) -> None:
    def invalido(trecho: str, problema: str) -> AcervoInvalido:
        return AcervoInvalido(f"{nome}: {onde}{trecho}: {problema}")

    if not isinstance(pagina, dict):
        raise invalido("", "não é objeto")
    if not _e_inteiro(pagina.get("numero")) or pagina["numero"] != esperado:
        raise invalido(".numero", f"fora de sequência (esperado {esperado})")
    if pagina.get("estado") not in ESTADOS_GRAVADOS:
        raise invalido(".estado", "não é pronta nem falhou")
    if not isinstance(pagina.get("endireitada"), bool):
        raise invalido(".endireitada", "ausente ou não é booleano")
    if not isinstance(pagina.get("itens"), list):
        raise invalido(".itens", "ausente ou não é lista")
    if not _e_tempo_valido(pagina.get("tempo_total_s")):
        raise invalido(".tempo_total_s", f"não é número de {TEMPO_MINIMO_DA_PAGINA_S:g} a {TEMPO_MAXIMO_DA_PAGINA_S:g} segundos")


def _ler_leitura(leitura: object, nome: str, onde: str, paginas: int) -> Leitura:
    def invalido(trecho: str, problema: str) -> AcervoInvalido:
        return AcervoInvalido(f"{nome}: {onde}{trecho}: {problema}")

    if not isinstance(leitura, dict):
        raise invalido("", "não é objeto")
    if not _e_texto(leitura.get("rodada")):
        raise invalido(".rodada", "ausente, vazio ou não é texto")

    versoes = leitura.get("versoes")
    if not isinstance(versoes, dict):
        raise invalido(".versoes", "ausente ou não é objeto")
    for chave in VERSOES_DA_LEITURA:
        if not _e_texto(versoes.get(chave)):
            raise invalido(f".versoes.{chave}", "ausente, vazio ou não é texto")
    if "servidor_do_modelo" in versoes and not isinstance(versoes["servidor_do_modelo"], str):
        raise invalido(".versoes.servidor_do_modelo", "não é texto")

    # Os valores do cabeçalho (datas, situação) são conferidos na consulta de conferência.
    documento = leitura.get("documento")
    if not isinstance(documento, dict):
        raise invalido(".documento", "ausente ou não é objeto")
    for chave in CABECALHO_DO_DOCUMENTO:
        if chave not in documento:
            raise invalido(f".documento.{chave}", "ausente")

    lista = leitura.get("paginas")
    if not isinstance(lista, list):
        raise invalido(".paginas", "ausente ou não é lista")
    if len(lista) != paginas:
        raise invalido(".paginas", f"há {_quantas_paginas(len(lista))} e o índice diz {paginas}")
    for indice, pagina in enumerate(lista):
        _conferir_pagina(pagina, nome, f"{onde}.paginas[{indice}]", indice + 1)

    return Leitura(rodada=leitura["rodada"], versoes=versoes, documento=documento, paginas=tuple(lista))


def ler_leituras(pasta_do_laudo: Path, paginas: int) -> tuple[Leitura, ...]:
    """Lê e confere a estrutura de laudos/<sha256>/leituras.json de um laudo de `paginas` páginas.

    Cada leitura: `rodada` (sem repetir no laudo), `versoes` (leitura, modelo, pedido,
    regras e catalogo de texto), `documento` com as quatro chaves do cabeçalho e as
    páginas numeradas de 1 a `paginas`, cada uma `pronta` ou `falhou`, com
    `endireitada`, `itens` (lista; o conteúdo não é conferido aqui) e `tempo_total_s`
    na faixa aceita. Arquivo ausente ou fora disso: AcervoInvalido.
    """
    pasta_do_laudo = Path(pasta_do_laudo)
    nome = f"{pasta_do_laudo.parent.name}/{pasta_do_laudo.name}/leituras.json"
    arquivo = pasta_do_laudo / "leituras.json"
    if not _existe_arquivo(arquivo, nome):
        raise AcervoInvalido(f"{nome}: ausente")
    dados = _ler_json(arquivo, nome)
    if not isinstance(dados, list):
        raise AcervoInvalido(f"{nome}: não é lista")
    if not dados:
        raise AcervoInvalido(f"{nome}: lista vazia (o laudo precisa de ao menos uma leitura)")
    leituras = tuple(_ler_leitura(leitura, nome, f"[{indice}]", paginas) for indice, leitura in enumerate(dados))
    vistas: set[str] = set()
    for indice, leitura in enumerate(leituras):
        if leitura.rodada in vistas:
            raise AcervoInvalido(f"{nome}: [{indice}].rodada: repetida no laudo")
        vistas.add(leitura.rodada)
    return leituras


def _consulta_de_conferencia(leitura: Leitura, paginas: int, versoes: dict) -> dict:
    """A consulta pronto que a leitura daria, com os itens gravados de TODA página.

    É mais exigente que a simulação, que esvazia os itens de página que não está
    pronta: página falhou com itens gravados é acervo errado e precisa aparecer aqui.
    """
    p = _PROTOCOLO_DE_CONFERENCIA
    documento = {"paginas": paginas, "copia_limpa": f"/leituras/{p}/copia-limpa.pdf"}
    documento.update((chave, leitura.documento[chave]) for chave in CABECALHO_DO_DOCUMENTO)
    return {
        "protocolo": p,
        "estado": "pronto",
        "versoes": {**versoes, **leitura.versoes},
        "documento": documento,
        "paginas": [{"numero": pagina["numero"], "estado": pagina["estado"],
                     "imagem": f"/leituras/{p}/paginas/{pagina['numero']}.png",
                     "endireitada": pagina["endireitada"], "itens": pagina["itens"]} for pagina in leitura.paginas],
    }


def _conferir_consultas(leituras: tuple[Leitura, ...], nome: str, paginas: int, versoes: dict, catalogo: dict) -> None:
    for indice, leitura in enumerate(leituras):
        consulta = _consulta_de_conferencia(leitura, paginas, versoes)
        try:
            validar_consulta(consulta)
        except ContratoInvalido as erro:
            raise AcervoInvalido(f"{nome}: [{indice}] não vira consulta pronto válida: {erro}") from None
        erros = conferir_contra_catalogo(consulta, catalogo)
        if erros:
            raise AcervoInvalido(f"{nome}: [{indice}] não bate com catalogo.json: {'; '.join(erros)}")


def _ler_imagens(arquivo: Path, nome: str) -> dict:
    """imagens.json: devolve só as três versões conhecidas, já conferidas."""
    dados = _ler_json(arquivo, nome)
    versoes = dados.get("versoes") if isinstance(dados, dict) else None
    if not isinstance(versoes, dict):
        raise AcervoInvalido(f"{nome}: versoes: ausente ou não é objeto")
    for chave in ("modulo", "imagem_da_caixa"):
        if not _e_texto(versoes.get(chave)):
            raise AcervoInvalido(f"{nome}: versoes.{chave}: ausente, vazio ou não é texto")
    if versoes.get("isolamento") != ISOLAMENTO:
        raise AcervoInvalido(f"{nome}: versoes.isolamento: diferente de {ISOLAMENTO}")
    return {chave: versoes[chave] for chave in VERSOES_DAS_IMAGENS}


def _ler_entradas(laudos: object) -> dict[str, tuple[str, str, int]]:
    """Os laudos do índice: SHA-256 para (lote, documento, páginas), na ordem do arquivo."""
    if not isinstance(laudos, dict):
        raise AcervoInvalido("indice.json: laudos: ausente ou não é objeto")
    entradas = {}
    for sha, entrada in laudos.items():
        if _SHA256.fullmatch(sha) is None:
            raise AcervoInvalido("indice.json: laudos: chave que não é SHA-256 em minúsculas")
        onde = f"indice.json: laudos.{sha}"
        if not isinstance(entrada, dict):
            raise AcervoInvalido(f"{onde}: não é objeto")
        for chave in ("lote", "documento"):
            valor = entrada.get(chave)
            if not isinstance(valor, str) or _NOME_SEGURO.fullmatch(valor) is None:
                raise AcervoInvalido(
                    f"{onde}.{chave}: não é nome seguro para arquivo no Windows ([A-Za-z0-9_.-], até 100 "
                    "caracteres, sem começar nem terminar por ponto, sem nome reservado como CON ou NUL)")
        paginas = entrada.get("paginas")
        if not _e_inteiro(paginas) or not 1 <= paginas <= LIMITE_DE_PAGINAS:
            raise AcervoInvalido(f"{onde}.paginas: não é inteiro de 1 a {LIMITE_DE_PAGINAS}")
        entradas[sha] = (entrada["lote"], entrada["documento"], paginas)
    return entradas


def _ler_catalogo(pasta: Path) -> dict:
    arquivo = pasta / "catalogo.json"
    if not _existe_arquivo(arquivo, "catalogo.json"):
        raise AcervoInvalido(f"catalogo.json: ausente; {_RODAR_O_MONTAR_DADOS}")
    catalogo = _ler_json(arquivo, "catalogo.json")
    try:
        validar_catalogo(catalogo)
    except ContratoInvalido as erro:
        raise AcervoInvalido(f"catalogo.json fora do contrato: {erro}") from None
    return catalogo


def _conferir_imagens_de_pagina(pasta_de_paginas: Path, base: str, paginas: int) -> bool:
    """Confere os PNG de 1 a `paginas` que existem; devolve se estão todos lá.

    Imagem numerada que não é página do laudo (3.png num laudo de 2, 01.png) é
    material misturado e derruba o acervo; outros nomes são ignorados.
    """
    if not _existe_pasta(pasta_de_paginas, f"{base}/paginas"):
        return False
    esperados = {f"{numero}.png" for numero in range(1, paginas + 1)}
    for caminho in pasta_de_paginas.iterdir():
        if _NOME_DE_IMAGEM.fullmatch(caminho.name) and caminho.name not in esperados:
            raise AcervoInvalido(f"{base}/paginas/{caminho.name}: imagem que não é página do laudo")
    todos = True
    for numero in range(1, paginas + 1):
        nome = f"{base}/paginas/{numero}.png"
        if _existe_arquivo(pasta_de_paginas / f"{numero}.png", nome):
            _conferir_inicio(pasta_de_paginas / f"{numero}.png", INICIO_DO_PNG, nome, "PNG")
        else:
            todos = False
    return todos


def _ler_laudo(pasta: Path, sha: str, lote: str, documento: str, paginas: int, versao: dict, catalogo: dict) -> Laudo | None:
    """O laudo, se estiver completo; None se faltar arquivo. Confere todo arquivo que existe."""
    pasta_do_laudo = pasta / "laudos" / sha
    base = f"laudos/{sha}"
    if not _existe_pasta(pasta_do_laudo, base):
        return None

    versoes_imagens = None
    if _existe_arquivo(pasta_do_laudo / "imagens.json", f"{base}/imagens.json"):
        versoes_imagens = _ler_imagens(pasta_do_laudo / "imagens.json", f"{base}/imagens.json")
    leituras = None
    if _existe_arquivo(pasta_do_laudo / "leituras.json", f"{base}/leituras.json"):
        leituras = ler_leituras(pasta_do_laudo, paginas)
        # As versões que a simulação mostraria: modulo sempre do índice; imagem_da_caixa e
        # isolamento do imagens.json do laudo (do índice, enquanto o laudo não tem); por
        # cima, as da leitura (em _consulta_de_conferencia).
        versoes = {chave: versao[chave] for chave in VERSOES_DAS_IMAGENS}
        if versoes_imagens is not None:
            versoes.update(imagem_da_caixa=versoes_imagens["imagem_da_caixa"], isolamento=versoes_imagens["isolamento"])
        _conferir_consultas(leituras, f"{base}/leituras.json", paginas, versoes, catalogo)

    completo = leituras is not None and versoes_imagens is not None
    completo = _conferir_imagens_de_pagina(pasta_do_laudo / "paginas", base, paginas) and completo
    if _existe_arquivo(pasta_do_laudo / "copia-limpa.pdf", f"{base}/copia-limpa.pdf"):
        _conferir_inicio(pasta_do_laudo / "copia-limpa.pdf", INICIO_DO_PDF, f"{base}/copia-limpa.pdf", "PDF")
    else:
        completo = False
    if not completo:
        return None
    return Laudo(sha256=sha, lote=lote, documento=documento, paginas=paginas, leituras=leituras,
                 versoes_imagens=versoes_imagens, pasta=pasta_do_laudo)


def carregar_acervo(pasta: Path) -> Acervo:
    """Carrega e confere o acervo.

    Conteúdo inválido ou acervo sem nenhum laudo completo levanta AcervoInvalido;
    arquivo que falta só deixa o laudo incompleto.
    """
    pasta = Path(pasta)
    if not _existe_arquivo(pasta / "indice.json", "indice.json"):
        raise AcervoInvalido(f"indice.json: ausente em {pasta}; {_RODAR_O_MONTAR_DADOS}")
    indice = _ler_json(pasta / "indice.json", "indice.json")
    if not isinstance(indice, dict):
        raise AcervoInvalido("indice.json: não é objeto")

    formato = indice.get("formato")
    if not _e_inteiro(formato) or formato != FORMATO_DO_ACERVO:
        raise AcervoInvalido(f"indice.json: formato: ausente ou diferente de {FORMATO_DO_ACERVO}")

    versao = indice.get("versao")
    try:
        validar_versao(versao)
    except ContratoInvalido as erro:
        raise AcervoInvalido(
            f"versao de indice.json fora do contrato: {erro}. Se faltam modulo, imagem_da_caixa ou "
            "isolamento, rode a etapa de imagens do montar_dados.") from None
    if "simulador" in versao:
        raise AcervoInvalido("versao de indice.json: simulador: proibido (quem acrescenta é o próprio simulador)")

    entradas = _ler_entradas(indice.get("laudos"))
    catalogo = _ler_catalogo(pasta)
    if versao["catalogo"] != catalogo["versao"]:
        raise AcervoInvalido("versao de indice.json: catalogo: diferente da versao de catalogo.json")

    laudos: dict[str, Laudo] = {}
    incompletos: list[str] = []
    for sha, (lote, documento, paginas) in entradas.items():
        laudo = _ler_laudo(pasta, sha, lote, documento, paginas, versao, catalogo)
        if laudo is None:
            incompletos.append(sha)
        else:
            laudos[sha] = laudo
    if not laudos:
        raise AcervoInvalido(
            f"indice.json: nenhum laudo completo no acervo ({len(entradas)} no índice); {_RODAR_O_MONTAR_DADOS}")
    return Acervo(versao=versao, catalogo=catalogo, laudos=laudos, incompletos=tuple(incompletos))
