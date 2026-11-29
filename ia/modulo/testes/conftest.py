"""Fixtures dos testes do módulo de ingestão (Tarefa 8; a Tarefa 9 acrescenta as do despachante).

Nada aqui importa a guarda no topo: ela precisa da cryptography, e este conftest vale também para os
testes que não precisam dela. Quem usa `guarda` ou `comandante` pula com "requer cryptography" se ela
faltar. Os laudos são os PDFs fictícios do lote L-20261121-04, lidos como bytes e nunca interpretados.
"""
from __future__ import annotations

import dataclasses
import hashlib
import secrets
import time
from pathlib import Path

import pytest

from ia.comum.ficticios import esta_na_lista
from ia.modulo.limites import Limites
from ia.modulo.testes.falsos import CaixaFalsa, LeituraFalsa

PASTA_DOS_LAUDOS = (Path(__file__).resolve().parents[3] / "poc" / "laudos-sinteticos" / "lote_nunca_visto_2"
                    / "laudos")
# Esperas curtas, para os testes do despachante (Tarefa 9) terminarem logo. O plano pedia 0,05, 0,2 e 0,1 s;
# encurtadas na revisão da Tarefa 9 para a pasta ficar abaixo de 50 s (só os testes; os padrões de Limites não mudam).
LIMITES_DE_TESTE = Limites(espera_inicial_s=0.02, espera_maxima_s=0.05, saude_intervalo_s=0.05)


@pytest.fixture
def codigo() -> str:
    return secrets.token_urlsafe(48)


@pytest.fixture
def caixa_falsa(codigo):
    with CaixaFalsa(codigo) as caixa:
        yield caixa


@pytest.fixture
def leitura_falsa(codigo):
    with LeituraFalsa(codigo) as leitura:
        yield leitura


@pytest.fixture
def guarda(tmp_path):
    pytest.importorskip("cryptography", reason="requer cryptography")
    from ia.modulo.guarda import Guarda

    nova = Guarda(tmp_path / "guarda", secrets.token_bytes(32))
    nova.conferir_chave()
    return nova


@pytest.fixture
def novo_comandante(guarda, caixa_falsa, leitura_falsa, codigo):
    """Fábrica de comandantes sobre a mesma guarda e os mesmos falsos, sem `iniciar`.

    Os campos de `Limites` passados por nome trocam os de LIMITES_DE_TESTE; `relogio` e `registrar`,
    quando dados, trocam os padrões do comandante.
    """
    from ia.modulo.clientes import ClienteCaixa, ClienteLeitura
    from ia.modulo.comandante import Comandante

    def fazer(*, relogio=None, registrar=None, **campos_dos_limites):
        opcionais = {}
        if relogio is not None:
            opcionais["relogio"] = relogio
        if registrar is not None:
            opcionais["registrar"] = registrar
        return Comandante(guarda, ClienteCaixa(caixa_falsa.endereco, codigo),
                          ClienteLeitura(leitura_falsa.endereco, codigo),
                          dataclasses.replace(LIMITES_DE_TESTE, **campos_dos_limites), **opcionais)

    return fazer


@pytest.fixture
def comandante(novo_comandante):
    return novo_comandante()


# Tarefa 9: o despachante.

def esperar(c, p: str, estado: str, prazo_s: float = 10) -> None:
    """Consulta `estado_publico` a cada 0,02 s até ver `estado`; falha no prazo (o plano dizia 0,05 s)."""
    fim = time.monotonic() + prazo_s
    while True:
        atual = c.estado_publico(p)
        if atual == estado:
            return
        if time.monotonic() > fim:
            pytest.fail(f"estado {atual!r}, esperado {estado!r} em {prazo_s} s")
        time.sleep(0.02)


def esperar_que(condicao, prazo_s: float = 10, o_que: str = "condição") -> None:
    """Espera `condicao()` ficar verdadeira, conferindo a cada 0,02 s; falha no prazo."""
    fim = time.monotonic() + prazo_s
    while not condicao():
        if time.monotonic() > fim:
            pytest.fail(f"{o_que} não aconteceu em {prazo_s} s")
        time.sleep(0.02)


@pytest.fixture
def iniciar_comandante(novo_comandante):
    """Fábrica de comandantes já com `retomar()` e `iniciar()`; todos param no fim do teste.

    Aceita o mesmo que `novo_comandante` (campos de `Limites`, `relogio`, `registrar`). Sem `registrar`,
    os registros vão para uma lista e não para a saída de erros: as linhas de execução do comandante
    seguem vivas entre as fases do teste (preparo, chamada, desmontagem), e uma linha escrita na troca
    de captura sairia solta na saída do pytest.
    """
    iniciados = []

    def fazer(**opcoes):
        opcoes.setdefault("registrar", [].append)
        c = novo_comandante(**opcoes)
        c.retomar()
        c.iniciar()
        iniciados.append(c)
        return c

    yield fazer
    for c in iniciados:
        c.parar(esperar_s=2)


@pytest.fixture
def comandante_iniciado(iniciar_comandante):
    """O `comandante` com `retomar()` e `iniciar()`, e `parar()` no fim."""
    return iniciar_comandante()


@pytest.fixture(scope="session")
def laudos() -> list[bytes]:
    """Três PDFs fictícios do repositório, como bytes, todos na lista de fictícios."""
    caminhos = sorted(PASTA_DOS_LAUDOS.glob("*.pdf"))[:3] if PASTA_DOS_LAUDOS.is_dir() else []
    if len(caminhos) < 3:
        pytest.skip("requer laudos fictícios do repositório")
    lidos = [caminho.read_bytes() for caminho in caminhos]
    for dados in lidos:
        assert esta_na_lista(hashlib.sha256(dados).hexdigest()), "laudo do lote fora da lista de fictícios"
    return lidos
