"""Módulo de ingestão: recebe o arquivo da aplicação sem nunca abri-lo, guarda cifrado e comanda a caixa e a leitura.

Desenho da camada de IA, seções 2, 8, 9 e 10. Roda em contêiner próprio na máquina pequena.
"""

VERSAO = "0.1.0"


class ConfiguracaoInvalida(Exception):
    """Configuração recusada na partida. A mensagem é só um nome de vocabulário fechado, nunca um segredo."""
