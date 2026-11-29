"""Contrato das etapas de variação. Etapas concretas já construídas: as de imagem, em
escaneado.py e foto_celular.py (condições escaneado_leve, escaneado_forte, foto_leve e
foto_forte). As de texto e de lote continuam só previstas.

Três tipos de etapa:
  texto   muda o que é impresso. Copia a verdade, altera os campos impressos (por exemplo
          valor_impresso ou data_coleta_impressa), registra a etapa e chama de novo
          nucleo.renderizar.RenderizadorPDF.renderizar_pdf(verdade, destino).
  imagem  muda só a aparência do arquivo (PDF vira imagem escaneada ou foto). Os valores da
          verdade ficam iguais; a etapa registra os parâmetros usados.
  lote    mexe em mais de um documento (duplicar laudo, misturar páginas de outra pessoa) e
          devolve a lista de documentos resultantes.

Regra de ouro: a verdade de saída precisa continuar sendo a resposta certa para o arquivo de
saída. Se a etapa muda o que está impresso, ela muda a verdade junto.
"""
from __future__ import annotations

import copy
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass
class DocumentoGerado:
    arquivo: Path   # PDF ou imagem
    verdade: dict   # mesmo formato de <lote>/verdade/<id>.json


class Etapa(Protocol):
    nome: str
    tipo: str  # "texto", "imagem" ou "lote"

    def aplicar(self, entrada: DocumentoGerado, pasta_saida: Path, rng: random.Random) -> list[DocumentoGerado]:
        ...


def registrar_etapa(verdade: dict, nome: str, parametros: dict) -> dict:
    """Devolve uma cópia da verdade com a etapa anotada. Nunca altera a verdade original."""
    nova = copy.deepcopy(verdade)
    nova["documento"]["origem"] = "variacao"
    nova["documento"]["etapas"].append({"etapa": nome, "parametros": parametros})
    return nova


def aplicar_etapas(entrada: DocumentoGerado, etapas: list[Etapa], pasta_saida: Path, semente: int) -> list[DocumentoGerado]:
    """Encadeia etapas. Cada etapa recebe cada documento produzido pela anterior."""
    atuais = [entrada]
    for etapa in etapas:
        rng = random.Random(f"{semente}:{entrada.verdade['documento']['id']}:{etapa.nome}")
        proximos: list[DocumentoGerado] = []
        for doc in atuais:
            proximos.extend(etapa.aplicar(doc, pasta_saida, rng))
        atuais = proximos
    return atuais


# Variações combinadas. Só escaneado e foto_celular estão implementadas (implementada=True).
PREVISTAS = {
    "escaneado": {
        "tipo": "imagem",
        "muda_verdade": False,
        "implementada": True,
        "condicoes": ["escaneado_leve", "escaneado_forte"],
        "descricao": "PDF rasterizado em tons de cinza, leve inclinação, ruído e compressão, como saída de scanner.",
    },
    "foto_celular": {
        "tipo": "imagem",
        "muda_verdade": False,
        "implementada": True,
        "condicoes": ["foto_leve", "foto_forte"],
        "descricao": "Foto de celular: perspectiva torta, sombra, iluminação desigual, desfoque e fundo de mesa.",
    },
    "letra_de_mao": {
        "tipo": "imagem",
        "muda_verdade": True,
        "descricao": "Anotações à mão sobre o laudo (ou laudo copiado à mão). A verdade marca o que é anotação e não resultado.",
    },
    "unidade_diferente": {
        "tipo": "texto",
        "muda_verdade": True,
        "descricao": "Um exame impresso em unidade alternativa do catálogo, com valor e referência convertidos.",
    },
    "virgula_ponto_trocados": {
        "tipo": "texto",
        "muda_verdade": True,
        "descricao": "Separador decimal e de milhar trocados em alguns valores (por exemplo 5.2 ou 250,000).",
    },
    "data_outro_formato": {
        "tipo": "texto",
        "muda_verdade": True,
        "descricao": "Data de coleta em outro formato (2025-03-14, 14.03.25, 14 mar 2025).",
    },
    "laudo_duplicado": {
        "tipo": "lote",
        "muda_verdade": True,
        "descricao": "O mesmo laudo aparece duas vezes no lote. A verdade da cópia aponta para o original.",
    },
    "outra_pessoa_no_meio": {
        "tipo": "lote",
        "muda_verdade": True,
        "descricao": "Uma página de laudo de outra criança inserida no meio. A verdade lista as páginas que não são do paciente.",
    },
}
