"""Adaptador das regras congeladas: a única porta do serviço para poc/testes.

As conferências por código da versão 2 (conferir_leitura.py, juntar_nomes.py,
medir.py e o catálogo) estão congeladas: nenhuma linha muda. Este módulo não
copia nem reescreve nada delas. Ele confere a impressão digital (SHA-256) de
cada arquivo congelado e só depois os carrega. Se uma impressão não bater,
inclusive por fim de linha CRLF numa cópia vinda do Windows, a importação deste
módulo levanta CongelamentoViolado e o serviço não sobe. O arquivo alterado nem
chega a ser executado.

Os congelados não passam pelo import comum, que pode carregar outra coisa no
lugar do fonte conferido: bytecode de __pycache__ (forjado ou velho), biblioteca
compilada de mesmo nome (.pyd, .so) ou módulo de mesmo nome em outra pasta do
caminho. Cada arquivo é lido uma vez; a impressão é conferida sobre esses bytes,
e são esses mesmos bytes que são compilados e executados, num módulo registrado
em sys.modules com o nome de sempre. Assim conferir_leitura acha juntar_nomes e
medir já carregados, e nada é gravado em poc/. Se um dos quatro nomes já estiver
em sys.modules antes da conferência, a importação se recusa.

conferir_datas.py não está no congelamento v2: é carregado pelo mesmo caminho,
sem impressão de referência, e hashes() informa a impressão dos bytes executados.

As impressões de referência ficam aqui no código. O teste é que as compara com
poc/testes/laudos_nunca_vistos/congelamento-v2.json, então o contêiner não
precisa desse JSON.

Só biblioteca padrão.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
POC = RAIZ / "poc"

VERSAO_REGRAS = "2"

ARQUIVO_REGRAS = "testes/conferir_leitura.py"
ARQUIVO_CATALOGO = "laudos-sinteticos/catalogo_exames.json"
ARQUIVO_DATAS = "testes/conferir_datas.py"

# Impressões da versão 2, as mesmas de congelamento-v2.json. Chaves relativas a poc/.
HASHES_CONGELADOS = {
    ARQUIVO_REGRAS: "a648145067f68ecac72fa72185f9d6346f825a44a38a6d272ac790ad2dcebe26",
    "testes/juntar_nomes.py": "e1f5055b6ce87fb881ffbe86cd26db696f2f04aa32c3e8368b797cb8b0ea5942",
    ARQUIVO_CATALOGO: "5ed5a2f6aab3c5111bfa285f07b95ca3561c2b2ddccba2a88d55093bd732e36d",
    "testes/medir.py": "6e88ee4922ede90495ed64bdf81c1bd4962401053df59fc87f321ddfc44108b2",
}

# Módulos carregados de poc/testes, na ordem em que precisam existir: conferir_leitura
# usa juntar_nomes e medir, e conferir_datas usa conferir_leitura. Arquivos relativos a poc/.
MODULOS_CARREGADOS = (
    ("medir", "testes/medir.py"),
    ("juntar_nomes", "testes/juntar_nomes.py"),
    ("conferir_leitura", ARQUIVO_REGRAS),
    ("conferir_datas", ARQUIVO_DATAS),
)


class CongelamentoViolado(RuntimeError):
    """Um arquivo congelado não bate com a impressão digital de referência, falta ou não pôde ser carregado dele."""

    def __init__(self, arquivo: str, detalhe: str = "impressão digital diferente da congelada"):
        super().__init__(f"arquivo congelado violado: {arquivo} ({detalhe})")
        self.arquivo = arquivo
        self.detalhe = detalhe


def _ler_conferido(caminho: Path, arquivo: str, esperada: str | None) -> tuple[bytes, str]:
    """Lê os bytes do arquivo uma vez e confere a impressão, sem nenhuma conversão de fim de linha.

    Devolve (bytes, impressão). Sem impressão esperada, só calcula.
    """
    try:
        dados = Path(caminho).read_bytes()
    except OSError as erro:
        raise CongelamentoViolado(arquivo, f"não foi possível ler: {type(erro).__name__}") from None
    encontrada = hashlib.sha256(dados).hexdigest()
    if esperada is not None and encontrada != esperada:
        raise CongelamentoViolado(arquivo, f"esperado {esperada}, encontrado {encontrada}")
    return dados, encontrada


def conferir_congelamento(poc: Path = POC) -> dict[str, str]:
    """Confere os quatro arquivos congelados dentro de poc. Devolve as impressões ou levanta CongelamentoViolado."""
    return {arquivo: _ler_conferido(Path(poc) / arquivo, arquivo, esperada)[1]
            for arquivo, esperada in HASHES_CONGELADOS.items()}


def _conferir_nomes_livres() -> None:
    """Nenhum dos nomes pode estar carregado antes: o que já está lá não passou por esta conferência."""
    for nome, arquivo in MODULOS_CARREGADOS:
        if nome in sys.modules:
            raise CongelamentoViolado(arquivo, f"o módulo {nome} já estava carregado antes da conferência")


def _carregar_dos_bytes(poc: Path) -> tuple[dict, dict[str, str]]:
    """Carrega os módulos de poc/testes executando os bytes conferidos. Devolve (módulos, impressões)."""
    carregados, impressoes = {}, {}
    try:
        for nome, arquivo in MODULOS_CARREGADOS:
            caminho = str(Path(poc) / arquivo)
            dados, impressao = _ler_conferido(Path(caminho), arquivo, HASHES_CONGELADOS.get(arquivo))
            spec = importlib.util.spec_from_file_location(nome, caminho)
            modulo = importlib.util.module_from_spec(spec)
            # dont_inherit: o código congelado compila como no import, sem o "annotations" deste módulo.
            codigo = compile(dados, caminho, "exec", dont_inherit=True)
            sys.modules[nome] = modulo
            carregados[nome] = modulo
            exec(codigo, modulo.__dict__)
            impressoes[arquivo] = impressao
        for nome, arquivo in MODULOS_CARREGADOS:
            if sys.modules.get(nome) is not carregados[nome]:
                raise CongelamentoViolado(arquivo, f"o módulo {nome} foi trocado durante a carga")
    except BaseException:
        for nome, modulo in carregados.items():
            if sys.modules.get(nome) is modulo:
                del sys.modules[nome]
        raise
    return carregados, impressoes


# Primeiro as conferências, depois a carga: um arquivo alterado nunca é executado.
_conferir_nomes_livres()
_IMPRESSOES = conferir_congelamento(POC)
_MODULOS, _IMPRESSOES_EXECUTADAS = _carregar_dos_bytes(POC)

medir = _MODULOS["medir"]
conferir_leitura = _MODULOS["conferir_leitura"]

conferir_datas = _MODULOS["conferir_datas"].conferir_datas
norm_unidade = conferir_leitura.norm_unidade
unidade_parecida = conferir_leitura.unidade_parecida
numero = medir.numero


@dataclass(frozen=True)
class Catalogo:
    """O catálogo congelado: o que as conferências consultam (cat) e o JSON lido (bruto)."""

    cat: dict = field(repr=False)
    bruto: dict = field(repr=False)
    versao: str
    sha256: str


def carregar() -> Catalogo:
    """Lê o catálogo congelado, conferindo a impressão antes e depois da leitura das conferências.

    carregar_catalogo lê o arquivo de novo por conta própria. A segunda conferência
    garante que cat e bruto vieram do mesmo conteúdo congelado.
    """
    caminho = POC / ARQUIVO_CATALOGO
    esperada = HASHES_CONGELADOS[ARQUIVO_CATALOGO]
    dados, sha = _ler_conferido(caminho, ARQUIVO_CATALOGO, esperada)
    bruto = json.loads(dados.decode("utf-8"))
    cat = conferir_leitura.carregar_catalogo(str(caminho))
    _ler_conferido(caminho, ARQUIVO_CATALOGO, esperada)
    return Catalogo(cat=cat, bruto=bruto, versao=bruto["versao"], sha256=sha)


def conferir_pagina_v2(itens: list, cat: dict) -> list[dict]:
    """As conferências da versão 2 sobre os itens lidos de uma página, sem mudar nada."""
    return conferir_leitura.conferir_pagina(itens, cat, conferir_leitura.REGRAS_V2)


def hashes() -> dict:
    """Impressões do que este processo carregou: regras, catálogo e conferência de datas."""
    return {
        "regras": _IMPRESSOES_EXECUTADAS[ARQUIVO_REGRAS],
        "catalogo": _IMPRESSOES[ARQUIVO_CATALOGO],
        "conferencia_de_datas": _IMPRESSOES_EXECUTADAS[ARQUIVO_DATAS],
    }
