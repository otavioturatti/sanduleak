"""Variações dos laudos. Implementadas: as quatro condições de imagem (escaneado e foto de celular,
cada uma leve e forte). As demais variações de base.PREVISTAS continuam só previstas.

A geração base não muda: gerar_fichas.py cria a verdade, gerar_laudos.py cria o PDF limpo.
Cada variação entra depois como uma etapa separada que recebe um documento pronto (arquivo e
verdade) e devolve um ou mais documentos novos, com a verdade ajustada e a etapa registrada em
verdade["documento"]["etapas"]. O contrato está em variacoes/base.py; quem gera os lotes é
gerar_variacoes.py.
"""
from .base import PREVISTAS, DocumentoGerado, Etapa, aplicar_etapas, registrar_etapa
from .escaneado import EtapaEscaneado
from .foto_celular import EtapaFotoCelular

# Condição -> construtor da etapa (recebe a semente). O nome da condição é o nome da etapa e
# entra na derivação da semente de cada documento.
CONDICOES = {
    "escaneado_leve": lambda semente: EtapaEscaneado("leve", semente),
    "escaneado_forte": lambda semente: EtapaEscaneado("forte", semente),
    "foto_leve": lambda semente: EtapaFotoCelular("leve", semente),
    "foto_forte": lambda semente: EtapaFotoCelular("forte", semente),
}


def criar_etapa(condicao: str, semente: int):
    if condicao not in CONDICOES:
        raise KeyError(f"condição desconhecida: {condicao}. Conhecidas: {', '.join(CONDICOES)}")
    return CONDICOES[condicao](semente)


__all__ = [
    "PREVISTAS", "CONDICOES", "DocumentoGerado", "Etapa", "EtapaEscaneado", "EtapaFotoCelular",
    "aplicar_etapas", "criar_etapa", "registrar_etapa",
]
