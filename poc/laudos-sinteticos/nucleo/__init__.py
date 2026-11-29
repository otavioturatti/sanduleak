"""Código compartilhado do gerador de laudos sintéticos.

Tudo aqui é fictício e roda offline. Nenhum valor clínico foi validado por médico.
"""
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

FRASE_RODAPE = "Documento fictício, gerado para teste de software"

AVISO_CLINICO = (
    "Dados fictícios para teste de software. Valores, faixas e tendências são plausíveis, "
    "mas não foram validados por médico. Não usar para nenhuma decisão clínica."
)
