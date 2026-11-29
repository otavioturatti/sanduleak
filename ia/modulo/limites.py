"""Limites do módulo num lugar só, o fuso das cotas e o dia civil.

As cotas contam por dia civil em UTC-3 fixo (São Paulo, sem horário de verão), como no
contrato do simulador. Só biblioteca padrão.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass(frozen=True)
class Limites:
    # Porta e cotas (D71).
    entrada_max_bytes: int = 52_428_800  # 50 MB lido como 52.428.800 bytes, igual a LIMITE_DE_BYTES do contrato
    envios_por_dia: int = 50
    paginas_por_dia: int = 300
    falhas_seguidas_para_reduzir: int = 5  # a confirmar pelo João (D71: "muitas vezes seguidas")
    envios_por_dia_reduzido: int = 10  # a confirmar pelo João (D71: "muitas vezes seguidas")
    paginas_por_dia_reduzido: int = 60  # a confirmar pelo João (D71: "muitas vezes seguidas")
    recebendo_ao_mesmo_tempo: int = 4
    # Caixa.
    caixa_simultaneos: int = 2
    # Prazo de cada espera no soquete da caixa. A chamada inteira para antes, em CAIXA_PRAZO_TOTAL_S
    # (180 s, abaixo); os 420 s vinham da pior resposta com espera na fila da caixa (360 s).
    caixa_prazo_s: float = 420.0
    caixa_quedas_maximas: int = 3
    caixa_resposta_max_bytes: int = 2_147_483_648
    # Leitura.
    leitura_simultaneos: int = 16
    leitura_prazo_s: float = 660.0  # o prazo do modelo é 600 s, mais folga
    leitura_tentativas_por_pagina: int = 3
    leitura_resposta_max_bytes: int = 2_097_152
    impresso_max_bytes: int = 4096
    itens_max: int = 500
    # Esperas do despachante.
    espera_inicial_s: float = 5.0
    espera_maxima_s: float = 60.0
    espera_fila_cheia_s: float = 2.0
    saude_intervalo_s: float = 10.0
    # Leitura e descarte de corpos em pedaços.
    pedaco_bytes: int = 65_536


LIMITES = Limites()

# Prazo total de uma chamada à caixa (decisão do coordenador, Tarefa 7): o tempo-limite de parede
# da caixa (120 s, em ia/caixa/limites.py) mais 60 s de folga para subir a máquina virtual,
# conferir e mandar os quadros. Conta só o tempo esperando a caixa; corta quem goteja um byte por
# vez sem nunca estourar o prazo por operação (caixa_prazo_s). Fora de Limites para não mudar os
# campos que test_configuracao confere.
CAIXA_PRAZO_TOTAL_S = 120.0 + 60.0

FUSO = timezone(timedelta(hours=-3))


def agora_utc() -> datetime:
    """O instante atual, com fuso UTC."""
    return datetime.now(timezone.utc)


def dia_de(instante: datetime) -> str:
    """O dia civil (AAAA-MM-DD) do instante no FUSO. Instante sem fuso é recusado, para não valer o fuso da máquina."""
    if instante.tzinfo is None or instante.utcoffset() is None:
        raise ValueError("instante sem fuso")
    return instante.astimezone(FUSO).date().isoformat()
