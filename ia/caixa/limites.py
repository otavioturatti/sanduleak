"""Limites da caixa, num lugar só.

Valores iniciais, a fechar por medida. Nenhum outro arquivo da caixa repete
estes números: quem precisa de um limite recebe um `Limites`.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Limites:
    dpi: int = 200                                # pontos por polegada da renderização
    entrada_max_bytes: int = 50 * 1024 * 1024     # tamanho máximo do PDF recebido
    paginas_max: int = 100                        # páginas por documento
    lado_max: int = 5000                          # pontos no maior lado de uma página
    pontos_max_por_pagina: int = 16_000_000       # largura x altura de uma página
    saida_max_bytes: int = 2 * 1024 ** 3          # quadros somados de um documento
    tempo_s: float = 120.0                        # tempo de parede por documento
    memoria_mib: int = 512                        # memória de cada máquina virtual
    memoria_extra_mib: int = 128                  # folga para o processo do Firecracker
    processadores: int = 1                        # processadores de cada máquina virtual
    simultaneos: int = 2                          # máquinas virtuais ao mesmo tempo
    espera_max: int = 4                           # pedidos na fila de espera


LIMITES = Limites()

# Bloco de estado no começo do disco de saída (o mesmo valor de
# `envelope.TAMANHO_BLOCO_ESTADO`, repetido aqui para não criar importação circular).
_BLOCO_DE_ESTADO = 4096


def tamanho_do_disco_de_saida(lim: Limites) -> int:
    """Tamanho do arquivo esparso `saida.img`: o bloco de estado mais o teto de saída."""
    return _BLOCO_DE_ESTADO + lim.saida_max_bytes
