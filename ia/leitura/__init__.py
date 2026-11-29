"""Serviço de leitura: recebe uma página em pontos crus e devolve os itens lidos e conferidos.

Este arquivo fica leve de propósito: importar o pacote não importa as regras
congeladas nem nada de fora da biblioteca padrão.
"""

VERSAO = "0.1.0"


class ConfiguracaoInvalida(Exception):
    """A configuração do serviço de leitura é inválida e o serviço não sobe."""
