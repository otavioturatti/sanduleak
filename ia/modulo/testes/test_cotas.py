"""Cotas por chave opaca de conta (D71): 50 envios e 300 páginas por dia, e o limite menor.

A conta é a chave opaca do cabeçalho Conta, sem nenhum dado pessoal. Os valores do limite
menor estão em Limites e ainda serão confirmados pelo João.
"""
from __future__ import annotations

import ast
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from ia.contrato.esquema import RECUSAS
from ia.modulo.cotas import Cotas
from ia.modulo.limites import LIMITES, Limites

D = "2026-11-23"
D2 = "2026-11-24"
ARQUIVO = Path(__file__).resolve().parents[1] / "cotas.py"


def test_reserva_concorrente():
    c = Cotas()
    with ThreadPoolExecutor(20) as ex:
        res = list(ex.map(lambda _: c.reservar_paginas("conta-a", "2026-11-23", 20), range(20)))
    assert res.count(True) == 15


def test_limite_menor_depois_de_falhas_seguidas():
    c = Cotas()
    for _ in range(5):
        c.registrar_envio("x", D); c.registrar_desfecho("x", "nao_abriu")
    assert c.limites_de("x") == (10, 60)
    for _ in range(5):
        c.registrar_envio("x", D)
    assert not c.envio_permitido("x", D)
    c.registrar_desfecho("x", None)
    assert c.limites_de("x") == (50, 300)


def test_valores_dos_limites():
    # Os normais vêm de D71; os reduzidos estão marcados "a confirmar pelo João" em limites.py.
    assert (LIMITES.envios_por_dia, LIMITES.paginas_por_dia) == (50, 300)
    assert (LIMITES.falhas_seguidas_para_reduzir, LIMITES.envios_por_dia_reduzido, LIMITES.paginas_por_dia_reduzido) == (5, 10, 60)
    assert Cotas().limites_de("nova") == (50, 300)


def test_cinquenta_envios_e_o_seguinte_recusado():
    c = Cotas()
    for _ in range(50):
        assert c.envio_permitido("conta-a", D)
        c.registrar_envio("conta-a", D)
    assert not c.envio_permitido("conta-a", D)  # o 51º


def test_recusado_tambem_conta_como_envio():
    # Todo 202 conta como envio, inclusive o recusado por limite_diario.
    c = Cotas(replace(LIMITES, envios_por_dia=2))
    for _ in range(3):
        c.registrar_envio("conta-a", D)
    assert not c.envio_permitido("conta-a", D)
    assert c.falhas_seguidas("conta-a") == 0


def test_trezentas_paginas():
    c = Cotas()
    assert c.reservar_paginas("conta-a", D, 290)
    assert not c.reservar_paginas("conta-a", D, 20)  # 290 + 20 passa de 300: falso e não soma
    assert c.reservar_paginas("conta-a", D, 10)  # 290 + 10 = 300: passa, então os 20 não foram somados
    assert not c.reservar_paginas("conta-a", D, 1)


def test_paginas_e_envios_sao_contas_separadas():
    c = Cotas()
    assert c.reservar_paginas("conta-a", D, 300)
    assert c.envio_permitido("conta-a", D)
    for _ in range(50):
        c.registrar_envio("conta-a", D)
    assert not c.envio_permitido("conta-a", D)


def test_dia_novo_zera():
    c = Cotas()
    for _ in range(50):
        c.registrar_envio("conta-a", D)
    assert c.reservar_paginas("conta-a", D, 300)
    assert not c.envio_permitido("conta-a", D) and not c.reservar_paginas("conta-a", D, 1)
    assert c.envio_permitido("conta-a", D2)
    assert c.reservar_paginas("conta-a", D2, 300)


def test_dia_anterior_atrasado_nao_apaga_nenhum_dos_dois():
    # Perto da meia-noite, um pedido calculado no dia anterior pode chegar depois de um do dia novo.
    c = Cotas()
    assert c.reservar_paginas("conta-a", D, 295)
    assert c.reservar_paginas("conta-a", D2, 300)
    assert not c.reservar_paginas("conta-a", D, 6)  # a contagem de ontem continua lá
    assert c.reservar_paginas("conta-a", D, 5)
    assert not c.reservar_paginas("conta-a", D2, 1)


def test_memoria_so_dos_dois_dias_mais_recentes():
    c = Cotas()
    dias = [f"2026-12-{d:02d}" for d in range(1, 31)]
    for dia in dias:
        c.registrar_envio("conta-a", dia)
        assert c.reservar_paginas("conta-a", dia, 300)
    assert sorted(c._uso["conta-a"]) == dias[-2:]
    assert not c.reservar_paginas("conta-a", dias[-1], 1)
    assert not c.reservar_paginas("conta-a", dias[-2], 1)
    assert not c.reservar_paginas("conta-a", dias[0], 1)  # dia que já saiu da memória: falha fechado


def test_limite_diario_nao_conta_como_falha():
    c = Cotas()
    for _ in range(4):
        c.registrar_desfecho("conta-a", "nao_abriu")
    for _ in range(3):
        c.registrar_desfecho("conta-a", "limite_diario")
    assert c.falhas_seguidas("conta-a") == 4
    assert c.limites_de("conta-a") == (50, 300)
    c.registrar_desfecho("conta-a", "senha_de_abertura")
    assert c.falhas_seguidas("conta-a") == 5
    assert c.limites_de("conta-a") == (10, 60)


@pytest.mark.parametrize("recusa", [r for r in RECUSAS if r != "limite_diario"])
def test_toda_outra_recusa_soma_falha(recusa):
    c = Cotas()
    c.registrar_desfecho("conta-a", recusa)
    assert c.falhas_seguidas("conta-a") == 1


def test_documento_aberto_zera_as_falhas():
    c = Cotas()
    for _ in range(7):
        c.registrar_desfecho("conta-a", "tempo_esgotado")
    assert c.falhas_seguidas("conta-a") == 7
    c.registrar_desfecho("conta-a", None)
    assert c.falhas_seguidas("conta-a") == 0
    for _ in range(4):
        c.registrar_desfecho("conta-a", "nao_abriu")
    assert c.limites_de("conta-a") == (50, 300)  # seguidas: a contagem recomeçou


def test_limite_menor_vale_para_paginas():
    c = Cotas()
    for _ in range(5):
        c.registrar_desfecho("conta-a", "paginas_demais")
    assert not c.reservar_paginas("conta-a", D, 61)
    assert c.reservar_paginas("conta-a", D, 60)
    assert not c.reservar_paginas("conta-a", D, 1)


def test_limite_menor_atravessa_o_dia():
    # O limite menor vale enquanto a conta não tiver um documento aberto depois das falhas, sem olhar o dia.
    c = Cotas()
    for _ in range(5):
        c.registrar_desfecho("conta-a", "nao_abriu")
    for _ in range(10):
        c.registrar_envio("conta-a", D2)
    assert not c.envio_permitido("conta-a", D2)
    assert c.limites_de("conta-a") == (10, 60)


def test_limite_menor_com_uso_ja_acima_dele():
    c = Cotas()
    assert c.reservar_paginas("conta-a", D, 100)
    for _ in range(20):
        c.registrar_envio("conta-a", D)
    for _ in range(5):
        c.registrar_desfecho("conta-a", "nao_abriu")
    assert not c.envio_permitido("conta-a", D)
    assert not c.reservar_paginas("conta-a", D, 1)


def test_contas_separadas():
    c = Cotas()
    for _ in range(50):
        c.registrar_envio("conta-a", D)
    assert c.reservar_paginas("conta-a", D, 300)
    for _ in range(5):
        c.registrar_desfecho("conta-a", "nao_abriu")
    assert not c.envio_permitido("conta-a", D)
    assert c.envio_permitido("conta-b", D)
    assert c.reservar_paginas("conta-b", D, 300)
    assert c.falhas_seguidas("conta-b") == 0
    assert c.limites_de("conta-b") == (50, 300)


def test_limites_proprios():
    c = Cotas(Limites(envios_por_dia=3, paginas_por_dia=7, falhas_seguidas_para_reduzir=2,
                      envios_por_dia_reduzido=1, paginas_por_dia_reduzido=2))
    assert c.limites_de("conta-a") == (3, 7)
    c.registrar_desfecho("conta-a", "nao_abriu"); c.registrar_desfecho("conta-a", "nao_abriu")
    assert c.limites_de("conta-a") == (1, 2)


@pytest.mark.parametrize("n", [0, -1, -300, True, 1.5, "3", None])
def test_reserva_invalida(n):
    # Número de páginas que não é inteiro positivo é erro de quem chama: nunca devolve páginas à cota.
    c = Cotas()
    with pytest.raises(ValueError):
        c.reservar_paginas("conta-a", D, n)
    assert c.reservar_paginas("conta-a", D, 300)


def test_registrar_envio_concorrente():
    c = Cotas(replace(LIMITES, envios_por_dia=200))

    def registrar_varios(_):
        for _ in range(25):
            c.registrar_envio("conta-a", D)

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(registrar_varios, range(8)))
    assert not c.envio_permitido("conta-a", D)  # 200 registrados, nenhum perdido


def test_desfecho_concorrente():
    c = Cotas()
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda _: c.registrar_desfecho("conta-a", "nao_abriu"), range(400)))
    assert c.falhas_seguidas("conta-a") == 400


def test_reserva_concorrente_entre_dois_dias_e_duas_contas():
    c = Cotas()
    pedidos = [(conta, dia) for conta in ("conta-a", "conta-b") for dia in (D, D2)] * 10
    with ThreadPoolExecutor(16) as ex:
        res = list(ex.map(lambda par: c.reservar_paginas(par[0], par[1], 40), pedidos))
    for conta in ("conta-a", "conta-b"):
        for dia in (D, D2):
            passou = sum(r for (k, d), r in zip(pedidos, res) if (k, d) == (conta, dia))
            assert passou == 7  # 7 x 40 = 280; o 8º passaria de 300


# Envio atômico (adendo do coordenador): conferir e contar de uma vez, sob a mesma trava.

def test_reservar_envio_confere_e_conta():
    c = Cotas()
    for _ in range(50):
        assert c.reservar_envio("conta-a", D)
    assert not c.reservar_envio("conta-a", D)  # o 51º
    assert not c.envio_permitido("conta-a", D)
    assert c.reservar_envio("conta-a", D2)
    assert c.reservar_envio("conta-b", D)


def test_reservar_envio_recusado_tambem_conta():
    # Todo 202 conta como envio, inclusive o recusado por limite_diario: 51 contados.
    c = Cotas()
    for _ in range(51):
        c.reservar_envio("conta-a", D)
    c.devolver_envio("conta-a", D)  # 51 - 1 = 50: ainda no limite
    assert not c.envio_permitido("conta-a", D)
    c.devolver_envio("conta-a", D)  # 49
    assert c.envio_permitido("conta-a", D)


def test_reservar_envio_soma_com_registrar_envio():
    # O comandante reserva; a retomada repassa os eventos com registrar_envio. As duas contagens são a mesma.
    c = Cotas()
    for _ in range(49):
        c.registrar_envio("conta-a", D)
    assert c.reservar_envio("conta-a", D)
    assert not c.reservar_envio("conta-a", D)


def test_reservar_envio_com_limite_menor():
    c = Cotas()
    for _ in range(5):
        c.registrar_desfecho("conta-a", "nao_abriu")
    assert [c.reservar_envio("conta-a", D) for _ in range(11)] == [True] * 10 + [False]


@pytest.fixture
def janela_alargada(monkeypatch):
    """Faz a conferência do limite demorar, como numa máquina carregada.

    Sem isso, o GIL quase nunca troca de linha de execução entre conferir e contar, e uma
    versão em dois passos (envio_permitido e depois registrar_envio) passaria nestes testes.
    Com isso, ela falha sempre; a versão sob uma trava só continua exata.
    """
    original = Cotas._limites

    def lento(self, conta):
        time.sleep(0.0005)
        return original(self, conta)

    monkeypatch.setattr(Cotas, "_limites", lento)


@pytest.mark.parametrize("ja_usados", [0, 30, 49])
def test_reservar_envio_concorrente_nunca_passa_de_cinquenta(janela_alargada, ja_usados):
    n = 64
    for _ in range(10):
        c = Cotas()
        for _ in range(ja_usados):
            c.registrar_envio("conta-a", D)
        largada = threading.Barrier(n)

        def um(_):
            largada.wait()
            return c.reservar_envio("conta-a", D)

        with ThreadPoolExecutor(n) as ex:
            res = list(ex.map(um, range(n)))
        assert res.count(True) == 50 - ja_usados
        assert not c.envio_permitido("conta-a", D)


def test_reserva_de_paginas_concorrente_com_janela_alargada(janela_alargada):
    for _ in range(5):
        c = Cotas()
        largada = threading.Barrier(20)

        def uma(_):
            largada.wait()
            return c.reservar_paginas("conta-a", D, 20)

        with ThreadPoolExecutor(20) as ex:
            assert list(ex.map(uma, range(20))).count(True) == 15


def test_dois_envios_simultaneos_com_49(janela_alargada):
    for _ in range(200):
        c = Cotas()
        for _ in range(49):
            c.registrar_envio("conta-a", D)
        largada = threading.Barrier(2)

        def um(_):
            largada.wait()
            return c.reservar_envio("conta-a", D)

        with ThreadPoolExecutor(2) as ex:
            assert sorted(ex.map(um, range(2))) == [False, True]


def test_devolver_envio_nunca_abaixo_de_zero_e_so_no_dia_e_na_conta():
    c = Cotas(replace(LIMITES, envios_por_dia=1))
    c.devolver_envio("conta-a", D)  # nada reservado: não faz nada
    c.devolver_envio("conta-a", D)
    assert c.reservar_envio("conta-a", D)
    assert not c.reservar_envio("conta-a", D)  # se tivesse ficado negativo, passaria
    assert c.reservar_envio("conta-a", D2)
    c.devolver_envio("conta-b", D)
    c.devolver_envio("conta-a", D2)
    assert not c.envio_permitido("conta-a", D)
    assert c.envio_permitido("conta-a", D2)
    assert c.falhas_seguidas("conta-a") == 0


# Adendo 2 (revisão): dia velho demais falha fechado.

D0 = "2026-11-22"


def test_dia_velho_demais_falha_fechado():
    c = Cotas()
    assert c.reservar_envio("conta-a", D) and c.reservar_envio("conta-a", D2)  # guardados: D e D2
    assert c.reservar_paginas("conta-a", D, 10)
    assert not c.reservar_envio("conta-a", D0)
    assert not c.reservar_paginas("conta-a", D0, 1)
    assert not c.envio_permitido("conta-a", D0)
    c.registrar_envio("conta-a", D0)  # a retomada pode repassar evento velho: não guarda nada
    c.devolver_envio("conta-a", D0)
    assert sorted(c._uso["conta-a"]) == [D, D2]
    assert c._uso["conta-a"][D] == [1, 10] and c._uso["conta-a"][D2] == [1, 0]
    assert c.reservar_envio("conta-b", D0)  # conta sem histórico: o dia não é velho para ela


def test_dia_entre_os_guardados_nao_e_velho():
    c = Cotas()
    assert c.reservar_envio("conta-a", "2026-11-20") and c.reservar_envio("conta-a", D2)
    assert c.reservar_envio("conta-a", D)  # mais novo que o mais velho guardado: entra, e o mais velho sai
    assert sorted(c._uso["conta-a"]) == [D, D2]
    assert not c.reservar_envio("conta-a", "2026-11-20")


def test_so_biblioteca_padrao_e_o_proprio_modulo():
    arvore = ast.parse(ARQUIVO.read_text(encoding="utf-8"), feature_version=(3, 10))
    importados = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            importados += [a.name for a in no.names]
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0
            importados.append(no.module)
    assert importados
    fora = [m for m in importados if m.split(".")[0] not in sys.stdlib_module_names and not m.startswith("ia.modulo")]
    assert fora == []
