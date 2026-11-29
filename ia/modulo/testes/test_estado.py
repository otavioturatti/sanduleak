"""Diário de eventos de cada envio: dados fechados, só acréscimo, ordem só para a frente, retomada do disco.

Só dados sintéticos: conta, resumos e nomes inventados aqui, chave mestra sorteada a cada teste.
"""
from __future__ import annotations

import ast
import dataclasses
import gc
import json
import os
import sys
import threading
import weakref
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytest.importorskip("cryptography", reason="requer cryptography")

from ia.contrato.esquema import RECUSAS  # noqa: E402
from ia.modulo import estado as modulo_estado  # noqa: E402
from ia.modulo import registro  # noqa: E402
from ia.modulo.estado import (  # noqa: E402
    DADOS_POR_TIPO,
    TIPOS,
    Diario,
    DiarioInvalido,
    Documento,
    Evento,
)
from ia.modulo.guarda import Guarda  # noqa: E402

P = "3f2c8a1e-5b7d-4c9a-8e21-0d4b6f9a7c13"
P2 = "0a1b2c3d-4e5f-4a6b-9c7d-8e9f0a1b2c3d"
P3 = "ffffffff-ffff-4fff-bfff-ffffffffffff"
AGORA = datetime(2026, 11, 23, 15, 0, tzinfo=timezone.utc)
QUANDO = "2026-11-23T15:00:00.000000+00:00"

SHA = "ab" * 32
REC = {"conta": "conta-a", "dia": "2026-11-23", "tamanho": 1234, "sha256": SHA,
       "nome_original": "originais/" + "0f" * 16}
REC_SEM_ORIGINAL = {"conta": "conta-a", "dia": "2026-11-23", "tamanho": 12, "sha256": None, "nome_original": None}
ABERTO_1 = {"paginas": 1, "versao_caixa": "0123456789abcdef", "isolamento": "microvm", "quadros_sha256": "cd" * 32}
ABERTO_2 = dict(ABERTO_1, paginas=2)

# Um caminho válido até o ponto em que cada tipo pode entrar, e os dados válidos daquele tipo.
PREFIXO_DE = {
    "recebido": [],
    "abrindo": [("recebido", REC)],
    "queda_da_caixa": [("recebido", REC), ("abrindo", {})],
    "aberto": [("recebido", REC), ("abrindo", {})],
    "pagina_enviada": [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_1)],
    "pagina_lida": [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_1), ("pagina_enviada", {"numero": 1})],
    "documento_conferido": [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_1),
                            ("pagina_enviada", {"numero": 1}), ("pagina_lida", {"numero": 1, "estado": "pronta"})],
    "pronto": [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_1), ("pagina_enviada", {"numero": 1}),
               ("pagina_lida", {"numero": 1, "estado": "pronta"}), ("documento_conferido", {})],
    "recusado": [("recebido", REC)],
}
VALIDOS = {
    "recebido": REC, "abrindo": {}, "queda_da_caixa": {}, "aberto": ABERTO_2, "pagina_enviada": {"numero": 1},
    "pagina_lida": {"numero": 1, "estado": "falhou"}, "documento_conferido": {}, "pronto": {},
    "recusado": {"motivo": "nao_abriu"},
}

# Para cada chave, valores de tipo errado e valores do tipo certo fora do formato.
ERRADOS = {
    "conta": [123, None, True, b"conta-a", "conta com espaco", "", "c" * 129, "conta-a\n", "Zyxw Paciente"],
    "dia": [20261123, None, "23/11/2026", "2026-13-01", "2026-11-31", "20261123", "2026-W48-1", "2026-11-23\n"],
    "tamanho": ["1234", 12.0, True, None, -1, 2**63],
    "sha256": [123, True, "AB" * 32, "ab" * 31, "zz" * 32, "ab" * 32 + "\n", b"ab" * 32],
    "nome_original": [123, True, "controle/chave", "eventos/x/000001", "originais/" + "0F" * 16,
                      "originais/" + "0f" * 15, "originais/../controle", "originais/" + "0f" * 16 + "/x"],
    "paginas": ["2", 2.0, True, None, 0, -1, 101],
    "versao_caixa": [123, None, "0123456789ABCDEF", "0123456789abcde", "0123456789abcdef0"],
    "isolamento": [123, None, "processo", "MICROVM", "microvm "],
    "quadros_sha256": [123, None, "CD" * 32, "cd" * 33],
    "numero": ["1", 1.0, True, None, 0, -1, 101],
    "estado": [1, None, "lendo", "aguardando", "PRONTA", "pronto"],
    "motivo": [1, None, "inventado", "Zyxw", "limite_diario "],
}


def diario(pasta: Path) -> Diario:
    return Diario(Guarda(pasta, os.urandom(32)))


def escrever(d: Diario, protocolo: str, passos) -> None:
    for tipo, dados in passos:
        d.acrescentar(protocolo, tipo, dados, AGORA)


def evs(*passos) -> list[Evento]:
    """Eventos montados à mão, com seq a partir de 1, para testar o `de_eventos` sem disco."""
    return [Evento(i, tipo, QUANDO, dict(dados)) for i, (tipo, dados) in enumerate(passos, start=1)]


def arquivos(pasta: Path) -> dict[str, bytes]:
    return {f.relative_to(pasta).as_posix(): f.read_bytes() for f in pasta.rglob("*") if f.is_file()}


# O teste do plano, ao pé da letra.

def test_caminho_inteiro(tmp_path):
    d = Diario(Guarda(tmp_path, os.urandom(32)))
    for tipo, dados in [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_2), ("pagina_enviada", {"numero": 1}),
                        ("pagina_lida", {"numero": 1, "estado": "pronta"}), ("pagina_enviada", {"numero": 2}),
                        ("pagina_lida", {"numero": 2, "estado": "falhou"}), ("documento_conferido", {}), ("pronto", {})]:
        d.acrescentar(P, tipo, dados, AGORA)
    doc = Documento.de_eventos(P, d.eventos(P))
    assert (doc.paginas, doc.lidas, doc.conferido, doc.pronto) == (2, {1: "pronta", 2: "falhou"}, True, True)
    assert d.guarda.listar(f"eventos/{P}/") == [f"eventos/{P}/{i:06d}" for i in range(1, 10)]


def test_documento_inteiro(tmp_path):
    d = diario(tmp_path)
    escrever(d, P, [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_2), ("pagina_enviada", {"numero": 2}),
                    ("pagina_enviada", {"numero": 1}), ("pagina_lida", {"numero": 2, "estado": "falhou"})])
    doc = Documento.de_eventos(P, d.eventos(P))
    assert doc == Documento(protocolo=P, conta="conta-a", dia="2026-11-23", recebido_em=QUANDO,
                            nome_original=REC["nome_original"], sha256=SHA, abrindo=True, quedas=0, paginas=2,
                            versao_caixa="0123456789abcdef", isolamento="microvm", enviadas={1, 2},
                            lidas={2: "falhou"}, conferido=False, pronto=False, recusa=None)


def test_acrescentar_devolve_o_evento_gravado(tmp_path):
    d = diario(tmp_path)
    ev = d.acrescentar(P, "recebido", REC, AGORA)
    assert ev == Evento(1, "recebido", QUANDO, REC)
    assert d.acrescentar(P, "abrindo", {}, AGORA) == Evento(2, "abrindo", QUANDO, {})
    assert d.eventos(P) == [Evento(1, "recebido", QUANDO, REC), Evento(2, "abrindo", QUANDO, {})]


def test_evento_e_imutavel():
    ev = Evento(1, "abrindo", QUANDO, {})
    with pytest.raises(dataclasses.FrozenInstanceError):
        ev.seq = 2  # type: ignore[misc]


# Dados fechados.

def test_tipos_e_dados_como_no_plano():
    assert TIPOS == ("recebido", "abrindo", "queda_da_caixa", "aberto", "pagina_enviada", "pagina_lida",
                     "documento_conferido", "pronto", "recusado")
    assert {tipo: set(DADOS_POR_TIPO[tipo]) for tipo in TIPOS} == {
        "recebido": {"conta", "dia", "tamanho", "sha256", "nome_original"}, "abrindo": set(),
        "queda_da_caixa": set(), "aberto": {"paginas", "versao_caixa", "isolamento", "quadros_sha256"},
        "pagina_enviada": {"numero"}, "pagina_lida": {"numero", "estado"}, "documento_conferido": set(),
        "pronto": set(), "recusado": {"motivo"}}
    assert set(DADOS_POR_TIPO) == set(TIPOS)
    with pytest.raises(TypeError):
        DADOS_POR_TIPO["pronto"] = {"paciente": (str,)}  # type: ignore[index]


def test_tipos_registrados_pelo_registro():
    assert set(TIPOS) <= registro.EVENTOS


def _casos_errados():
    for tipo in TIPOS:
        validos = VALIDOS[tipo]
        yield tipo, dict(validos, paciente="Zyxw Paciente Ficticia"), "chave paciente"
        yield tipo, dict(validos, valor="987,654"), "chave valor"
        yield tipo, [], "lista no lugar do dicionário"
        yield tipo, None, "nulo no lugar do dicionário"
        for chave in validos:
            yield tipo, {k: v for k, v in validos.items() if k != chave}, f"sem {chave}"
            for errado in ERRADOS[chave]:
                yield tipo, dict(validos, **{chave: errado}), f"{chave}={errado!r}"
    yield "recebido", dict(REC, sha256=None), "nome sem sha256"
    yield "recebido", dict(REC, nome_original=None), "sha256 sem nome"


@pytest.mark.parametrize("tipo,dados,caso", list(_casos_errados()), ids=lambda x: x if isinstance(x, str) else "")
def test_dados_fechados(tmp_path, tipo, dados, caso):
    d = diario(tmp_path)
    escrever(d, P, PREFIXO_DE[tipo])
    antes = d.guarda.listar("eventos/")
    with pytest.raises(ValueError) as erro:
        d.acrescentar(P, tipo, dados, AGORA)
    assert "Zyxw" not in str(erro.value) and "987" not in str(erro.value)
    assert d.guarda.listar("eventos/") == antes
    # Com os dados certos, o mesmo evento entra: o ValueError foi pelos dados e não pela ordem.
    assert d.acrescentar(P, tipo, VALIDOS[tipo], AGORA).seq == len(PREFIXO_DE[tipo]) + 1


@pytest.mark.parametrize("tipo", ["inventado", "Recebido", "", None, 1, "pagina"])
def test_tipo_fora_da_lista(tmp_path, tipo):
    d = diario(tmp_path)
    with pytest.raises(ValueError):
        d.acrescentar(P, tipo, {}, AGORA)
    assert d.protocolos() == []


def test_dados_aceitos_nos_limites(tmp_path):
    d = diario(tmp_path)
    d.acrescentar(P, "recebido", dict(REC, tamanho=0, conta="c" * 128), AGORA)
    d.acrescentar(P, "abrindo", {}, AGORA)
    d.acrescentar(P, "aberto", dict(ABERTO_1, paginas=100), AGORA)
    d.acrescentar(P, "pagina_enviada", {"numero": 100}, AGORA)
    d.acrescentar(P2, "recebido", REC_SEM_ORIGINAL, AGORA)
    for motivo in RECUSAS:
        p = f"{RECUSAS.index(motivo):08x}-0000-4000-8000-000000000000"
        d.acrescentar(p, "recebido", REC, AGORA)
        d.acrescentar(p, "recusado", {"motivo": motivo}, AGORA)
        assert Documento.de_eventos(p, d.eventos(p)).recusa == motivo


def test_de_eventos_confere_os_dados():
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(("recebido", dict(REC, paciente="Zyxw"))))
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(("recebido", REC), ("aberto", dict(ABERTO_1, isolamento="processo"))))
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(("recebido", REC), ("inventado", {})))


@pytest.mark.parametrize("quando", [datetime(2026, 11, 23, 15, 0), "2026-11-23T15:00:00+00:00", None, 0])
def test_quando_precisa_de_fuso(tmp_path, quando):
    d = diario(tmp_path)
    with pytest.raises(ValueError):
        d.acrescentar(P, "recebido", REC, quando)
    assert d.protocolos() == []


def test_quando_guardado_em_utc(tmp_path):
    d = diario(tmp_path)
    sao_paulo = timezone(timedelta(hours=-3))
    d.acrescentar(P, "recebido", REC, datetime(2026, 11, 23, 23, 30, 1, 5, tzinfo=sao_paulo))
    doc = Documento.de_eventos(P, d.eventos(P))
    assert doc.recebido_em == "2026-11-24T02:30:01.000005+00:00"


@pytest.mark.parametrize("quando", ["2026-11-23T15:00:00+00:00", "2026-11-23T15:00:00.000000Z",
                                    "2026-11-23T12:00:00.000000-03:00", "2026-11-23 15:00:00.000000+00:00",
                                    "2026-11-23T15:00:00.000000", 0, None])
def test_de_eventos_confere_o_quando(quando):
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, [Evento(1, "recebido", quando, dict(REC))])


@pytest.mark.parametrize("protocolo", ["", "x", "../eventos", P.upper(), P + "\n", "eventos/" + P, None, 1,
                                       "3f2c8a1e-5b7d-1c9a-8e21-0d4b6f9a7c13"])
def test_protocolo_invalido(tmp_path, protocolo):
    d = diario(tmp_path)
    with pytest.raises(ValueError):
        d.acrescentar(protocolo, "recebido", REC, AGORA)
    with pytest.raises(ValueError):
        d.eventos(protocolo)
    with pytest.raises(ValueError):
        Documento.de_eventos(protocolo, evs(("recebido", REC)))
    assert d.protocolos() == [] and list((tmp_path / "objetos").rglob("*")) == []


# A ordem: o primeiro, o fim, as páginas.

def test_primeiro_tem_de_ser_recebido(tmp_path):
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, [])
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(("abrindo", {}), ("recebido", REC)))
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(("recebido", REC), ("recebido", REC)))
    d = diario(tmp_path)
    with pytest.raises(DiarioInvalido):
        d.acrescentar(P, "abrindo", {}, AGORA)
    d.acrescentar(P, "recebido", REC, AGORA)
    with pytest.raises(DiarioInvalido):
        d.acrescentar(P, "recebido", REC, AGORA)
    assert len(d.eventos(P)) == 1


def test_evento_depois_do_fim(tmp_path):
    ate_pronto = PREFIXO_DE["pronto"] + [("pronto", {})]
    ate_recusado = [("recebido", REC), ("recusado", {"motivo": "nao_abriu"})]
    for caminho in (ate_pronto, ate_recusado):
        Documento.de_eventos(P, evs(*caminho))  # até o fim, vale
        for tipo in TIPOS:
            with pytest.raises(DiarioInvalido):
                Documento.de_eventos(P, evs(*caminho, (tipo, VALIDOS[tipo])))
    d = diario(tmp_path)
    escrever(d, P, ate_pronto)
    escrever(d, P2, ate_recusado)
    for protocolo, n in ((P, len(ate_pronto)), (P2, len(ate_recusado))):
        for tipo in TIPOS:
            with pytest.raises(DiarioInvalido):
                d.acrescentar(protocolo, tipo, VALIDOS[tipo], AGORA)
        assert len(d.eventos(protocolo)) == n


def test_recusado_so_antes_de_aberto(tmp_path):
    """Contrato: `recusado` só a partir de `recebido` ou `abrindo` (tabela do plano do simulador)."""
    recusa = ("recusado", {"motivo": "nao_abriu"})
    for antes in ([("recebido", REC)], [("recebido", REC), ("abrindo", {})],
                  [("recebido", REC), ("abrindo", {}), ("queda_da_caixa", {}), ("queda_da_caixa", {})]):
        assert Documento.de_eventos(P, evs(*antes, recusa)).recusa == "nao_abriu"
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_1), recusa))
    d = diario(tmp_path)
    escrever(d, P, [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_1)])
    with pytest.raises(DiarioInvalido):
        d.acrescentar(P, *recusa, AGORA)
    assert len(d.eventos(P)) == 3


def test_aberto_uma_vez_e_abrindo_uma_vez():
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(("recebido", REC), ("aberto", ABERTO_1), ("aberto", ABERTO_1)))
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(("recebido", REC), ("abrindo", {}), ("abrindo", {})))
    for depois in (("abrindo", {}), ("queda_da_caixa", {})):
        with pytest.raises(DiarioInvalido):
            Documento.de_eventos(P, evs(("recebido", REC), ("aberto", ABERTO_1), depois))


def test_sem_original_so_cabe_recusa(tmp_path):
    for tipo in ("abrindo", "queda_da_caixa", "aberto"):
        with pytest.raises(DiarioInvalido):
            Documento.de_eventos(P, evs(("recebido", REC_SEM_ORIGINAL), (tipo, VALIDOS[tipo])))
    d = diario(tmp_path)
    d.acrescentar(P, "recebido", REC_SEM_ORIGINAL, AGORA)
    with pytest.raises(DiarioInvalido):
        d.acrescentar(P, "abrindo", {}, AGORA)
    d.acrescentar(P, "recusado", {"motivo": "limite_diario"}, AGORA)
    doc = Documento.de_eventos(P, d.eventos(P))
    assert (doc.sha256, doc.nome_original, doc.recusa) == (None, None, "limite_diario")


def test_pagina_fora_do_intervalo(tmp_path):
    base = [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_2)]
    for tipo, dados in (("pagina_enviada", {"numero": 3}), ("pagina_lida", {"numero": 3, "estado": "pronta"})):
        with pytest.raises(DiarioInvalido):
            Documento.de_eventos(P, evs(*base, (tipo, dados)))
        with pytest.raises(DiarioInvalido):  # página antes de `aberto`
            Documento.de_eventos(P, evs(("recebido", REC), ("abrindo", {}), (tipo, dict(dados, numero=1))))
    d = diario(tmp_path)
    escrever(d, P, base)
    with pytest.raises(DiarioInvalido):
        d.acrescentar(P, "pagina_enviada", {"numero": 3}, AGORA)
    with pytest.raises(DiarioInvalido):
        d.acrescentar(P, "pagina_lida", {"numero": 3, "estado": "falhou"}, AGORA)
    with pytest.raises(ValueError):
        d.acrescentar(P, "pagina_enviada", {"numero": 0}, AGORA)
    assert len(d.eventos(P)) == 3
    d.acrescentar(P, "pagina_enviada", {"numero": 2}, AGORA)
    assert Documento.de_eventos(P, d.eventos(P)).enviadas == {2}


def test_pagina_lida_duas_vezes(tmp_path):
    base = [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_2), ("pagina_enviada", {"numero": 1}),
            ("pagina_lida", {"numero": 1, "estado": "falhou"})]
    for estado in ("pronta", "falhou"):
        with pytest.raises(DiarioInvalido):
            Documento.de_eventos(P, evs(*base, ("pagina_lida", {"numero": 1, "estado": estado})))
    d = diario(tmp_path)
    escrever(d, P, base)
    with pytest.raises(DiarioInvalido):
        d.acrescentar(P, "pagina_lida", {"numero": 1, "estado": "pronta"}, AGORA)
    assert Documento.de_eventos(P, d.eventos(P)).lidas == {1: "falhou"}


def test_pagina_enviada_uma_vez_e_nunca_depois_de_lida():
    base = [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_2), ("pagina_enviada", {"numero": 1})]
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(*base, ("pagina_enviada", {"numero": 1})))
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(*base, ("pagina_lida", {"numero": 1, "estado": "pronta"}),
                                    ("pagina_enviada", {"numero": 1})))


def test_conferido_so_com_todas_lidas_e_pronto_so_depois():
    ate_uma = [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_2), ("pagina_enviada", {"numero": 1}),
               ("pagina_enviada", {"numero": 2}), ("pagina_lida", {"numero": 1, "estado": "pronta"})]
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(*ate_uma, ("documento_conferido", {})))
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(("recebido", REC), ("documento_conferido", {})))
    ate_todas = ate_uma + [("pagina_lida", {"numero": 2, "estado": "falhou"})]
    with pytest.raises(DiarioInvalido):  # `pronto` sem conferência: o cabeçalho do documento não existiria
        Documento.de_eventos(P, evs(*ate_todas, ("pronto", {})))
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, evs(*ate_todas, ("documento_conferido", {}), ("documento_conferido", {})))
    doc = Documento.de_eventos(P, evs(*ate_todas, ("documento_conferido", {}), ("pronto", {})))
    assert (doc.conferido, doc.pronto, doc.lidas) == (True, True, {1: "pronta", 2: "falhou"})


def test_quedas_contadas(tmp_path):
    d = diario(tmp_path)
    escrever(d, P, [("recebido", REC), ("abrindo", {}), ("queda_da_caixa", {}), ("queda_da_caixa", {}),
                    ("queda_da_caixa", {})])
    doc = Documento.de_eventos(P, d.eventos(P))
    assert (doc.abrindo, doc.quedas, doc.paginas, doc.recusa) == (True, 3, None, None)
    d.acrescentar(P, "aberto", ABERTO_1, AGORA)
    doc = Documento.de_eventos(P, d.eventos(P))
    assert (doc.quedas, doc.paginas, doc.versao_caixa, doc.isolamento) == (3, 1, "0123456789abcdef", "microvm")
    assert Documento.de_eventos(P2, evs(("recebido", REC))).quedas == 0


def test_queda_antes_de_abrindo(tmp_path):
    """A queda pode vir antes do `abrindo` (a chamada caiu antes de a conexão ser dada como aceita): é aceita
    e contada, e o `abrindo` ainda entra, uma vez. Nada volta: sem `abrindo`, o envio só não saiu de `recebido`.
    Depois de `aberto`, nem queda nem `abrindo`."""
    d = diario(tmp_path)
    escrever(d, P, [("recebido", REC), ("queda_da_caixa", {})])
    doc = Documento.de_eventos(P, d.eventos(P))
    assert (doc.abrindo, doc.quedas, doc.paginas) == (False, 1, None)
    escrever(d, P, [("abrindo", {}), ("queda_da_caixa", {}), ("aberto", ABERTO_1)])
    doc = Documento.de_eventos(P, d.eventos(P))
    assert (doc.abrindo, doc.quedas, doc.paginas) == (True, 2, 1)
    for tipo in ("abrindo", "queda_da_caixa"):
        with pytest.raises(DiarioInvalido):
            d.acrescentar(P, tipo, {}, AGORA)
    assert len(d.eventos(P)) == 5
    # Só quedas, sem nunca ter aberto a conexão, e a recusa no fim: também vale.
    doc = Documento.de_eventos(P2, evs(("recebido", REC), ("queda_da_caixa", {}), ("queda_da_caixa", {}),
                                       ("queda_da_caixa", {}), ("recusado", {"motivo": "nao_abriu"})))
    assert (doc.abrindo, doc.quedas, doc.recusa) == (False, 3, "nao_abriu")


@pytest.mark.parametrize("seqs", [[2], [1, 3], [1, 1], [1, 2, 2], [0, 1]])
def test_sequencia_sem_buraco(seqs):
    passos = [("recebido", REC), ("abrindo", {}), ("queda_da_caixa", {})][:len(seqs)]
    eventos = [Evento(seq, tipo, QUANDO, dict(dados)) for seq, (tipo, dados) in zip(seqs, passos)]
    with pytest.raises(DiarioInvalido):
        Documento.de_eventos(P, eventos)


def test_de_eventos_e_puro():
    eventos = evs(*PREFIXO_DE["pronto"])
    copia = [dataclasses.replace(ev, dados=dict(ev.dados)) for ev in eventos]
    um, dois = Documento.de_eventos(P, eventos), Documento.de_eventos(P, eventos)
    assert um == dois and um is not dois and um.lidas is not dois.lidas and um.enviadas is not dois.enviadas
    assert eventos == copia
    um.lidas[9] = "pronta"
    assert Documento.de_eventos(P, eventos).lidas == {1: "pronta"}


# Só acréscimo, nunca sobrescrita, e a retomada do disco.

def test_dois_diarios_nao_sobrescrevem(tmp_path):
    g = Guarda(tmp_path, os.urandom(32))
    d1, d2 = Diario(g), Diario(g)
    d1.acrescentar(P, "recebido", REC, AGORA)
    d2.acrescentar(P, "abrindo", {}, AGORA)  # d2 lê o diário agora: o próximo dele é o 2
    disco = arquivos(tmp_path)
    with pytest.raises(DiarioInvalido) as erro:
        d1.acrescentar(P, "queda_da_caixa", {}, AGORA)  # d1 ainda acha que o próximo é o 2
    assert str(erro.value) == "concorrencia"
    assert arquivos(tmp_path) == disco
    assert [(e.seq, e.tipo) for e in d1.eventos(P)] == [(1, "recebido"), (2, "abrindo")]
    # Depois da recusa, d1 relê o disco e confere a ordem contra o que de fato está lá.
    d1.acrescentar(P, "queda_da_caixa", {}, AGORA)
    with pytest.raises(DiarioInvalido):
        d1.acrescentar(P, "abrindo", {}, AGORA)
    assert [(e.seq, e.tipo) for e in d2.eventos(P)] == [(1, "recebido"), (2, "abrindo"), (3, "queda_da_caixa")]


def test_retoma_depois_de_reiniciar(tmp_path):
    chave = os.urandom(32)
    d = Diario(Guarda(tmp_path, chave))
    escrever(d, P, [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_2), ("pagina_enviada", {"numero": 1})])
    escrever(d, P2, [("recebido", REC_SEM_ORIGINAL)])
    antes = d.eventos(P)

    novo = Diario(Guarda(tmp_path, chave))  # o módulo caiu e subiu de novo
    assert novo.protocolos() == sorted([P, P2]) and novo.eventos(P) == antes
    doc = Documento.de_eventos(P, novo.eventos(P))
    assert (doc.paginas, doc.enviadas, doc.lidas, doc.pronto) == (2, {1}, {}, False)
    with pytest.raises(DiarioInvalido):  # a ordem vale também para o que veio do disco
        novo.acrescentar(P, "pagina_enviada", {"numero": 1}, AGORA)
    assert novo.acrescentar(P, "pagina_lida", {"numero": 1, "estado": "pronta"}, AGORA).seq == 5
    assert novo.acrescentar(P2, "recusado", {"motivo": "limite_diario"}, AGORA).seq == 2


def test_trava_por_protocolo(tmp_path):
    d = diario(tmp_path)
    escrever(d, P, [("recebido", REC), ("abrindo", {}), ("aberto", dict(ABERTO_1, paginas=24))])
    erros: list[BaseException] = []
    largada = threading.Barrier(8)

    def enviar(primeira: int) -> None:
        try:
            largada.wait()
            for numero in range(primeira, 25, 8):
                d.acrescentar(P, "pagina_enviada", {"numero": numero}, AGORA)
        except BaseException as exc:  # pragma: no cover - aparece na asserção
            erros.append(exc)

    linhas = [threading.Thread(target=enviar, args=(i,)) for i in range(1, 9)]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join()
    assert erros == []
    eventos = d.eventos(P)
    assert [e.seq for e in eventos] == list(range(1, 28))
    assert Documento.de_eventos(P, eventos).enviadas == set(range(1, 25))


@pytest.mark.parametrize("instancias", [1, 2])
def test_mesmo_evento_ao_mesmo_tempo_so_um_vence(tmp_path, instancias):
    """Duas linhas de execução gravam a mesma `pagina_lida` ao mesmo tempo: uma grava, a outra recebe
    `DiarioInvalido` (na mesma instância, pela ordem; em instâncias diferentes, pela ordem ou pela concorrência)."""
    g = Guarda(tmp_path, os.urandom(32))
    primeiro = Diario(g)
    protocolos = [f"{i:08x}-1111-4111-8111-111111111111" for i in range(10)]
    for p in protocolos:
        escrever(primeiro, p, [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_1),
                               ("pagina_enviada", {"numero": 1})])
    diarios = [primeiro, primeiro if instancias == 1 else Diario(g)]
    estados = ("pronta", "falhou")
    for p in protocolos:
        largada = threading.Barrier(2)
        resultados: list[str | None] = [None, None]

        def ler(k: int, protocolo: str = p) -> None:
            largada.wait()
            try:
                diarios[k].acrescentar(protocolo, "pagina_lida", {"numero": 1, "estado": estados[k]}, AGORA)
                resultados[k] = "venceu"
            except DiarioInvalido as exc:
                resultados[k] = str(exc)

        linhas = [threading.Thread(target=ler, args=(k,)) for k in (0, 1)]
        for linha in linhas:
            linha.start()
        for linha in linhas:
            linha.join()
        assert resultados.count("venceu") == 1, resultados
        perdedor = resultados[1 - resultados.index("venceu")]
        assert perdedor in ("pagina_lida_repetida", "concorrencia")
        eventos = primeiro.eventos(p)
        assert [e.tipo for e in eventos].count("pagina_lida") == 1 and len(eventos) == 5
        assert Documento.de_eventos(p, eventos).lidas == {1: estados[resultados.index("venceu")]}


class GuardaSemInstantaneo:
    """Imita a enumeração de pasta que não é um instantâneo (readdir por hash, como no ext4): o que entra
    durante a listagem pode aparecer ou não, e um evento novo pode aparecer sem o anterior.

    Armada, a próxima `listar` guarda o que havia no começo, avisa `comecou` e espera `terminar` (até 0,5 s);
    no fim, devolve o do começo mais o que entrou durante a espera, menos o primeiro desses."""

    def __init__(self, guarda: Guarda) -> None:
        self._guarda = guarda
        self.armada = False
        self.comecou = threading.Event()
        self.terminar = threading.Event()

    def __getattr__(self, nome: str):
        return getattr(self._guarda, nome)

    def listar(self, prefixo: str) -> list[str]:
        if not self.armada:
            return self._guarda.listar(prefixo)
        self.armada = False
        inicio = self._guarda.listar(prefixo)
        self.comecou.set()
        self.terminar.wait(0.5)
        novos = [nome for nome in self._guarda.listar(prefixo) if nome not in inicio]
        return sorted(inicio + novos[1:])


@pytest.mark.parametrize("instancias", [1, 2])
def test_leitura_nao_ve_buraco_de_gravacao_concorrente(tmp_path, instancias):
    """Achado da revisão: `eventos` lido durante um acréscimo nunca pode trazer o evento n+1 sem o n, nem
    quando quem lê e quem grava são instâncias diferentes de `Diario` sobre a mesma guarda."""
    g = GuardaSemInstantaneo(Guarda(tmp_path, os.urandom(32)))
    escritor_do_diario = Diario(g)  # type: ignore[arg-type]
    leitor = escritor_do_diario if instancias == 1 else Diario(g)  # type: ignore[arg-type]
    escrever(escritor_do_diario, P, [("recebido", REC), ("abrindo", {}), ("aberto", ABERTO_2)])
    erros: list[BaseException] = []

    def gravar() -> None:
        g.comecou.wait(5)
        try:
            escritor_do_diario.acrescentar(P, "pagina_enviada", {"numero": 1}, AGORA)
            escritor_do_diario.acrescentar(P, "pagina_enviada", {"numero": 2}, AGORA)
        except BaseException as exc:  # pragma: no cover - aparece na asserção
            erros.append(exc)
        finally:
            g.terminar.set()

    escritor = threading.Thread(target=gravar)
    escritor.start()
    g.armada = True
    try:
        lidos = leitor.eventos(P)
    finally:
        escritor.join(10)
    assert erros == []
    assert [e.seq for e in lidos] == list(range(1, len(lidos) + 1))
    Documento.de_eventos(P, lidos)  # sem DiarioInvalido("sequencia")
    assert [e.seq for e in leitor.eventos(P)] == [1, 2, 3, 4, 5]


def test_registro_de_travas_nao_prende_a_guarda(tmp_path):
    """As travas ficam num registro por guarda; uma guarda que deixou de ser usada não fica presa nele."""
    g = Guarda(tmp_path, os.urandom(32))
    d = Diario(g)
    d.acrescentar(P, "recebido", REC, AGORA)
    assert len(d.eventos(P)) == 1
    referencia = weakref.ref(g)
    del d, g
    gc.collect()
    assert referencia() is None


def test_leitura_concorrente_com_gravacao(tmp_path):
    """Com a guarda de verdade: uma linha grava 60 eventos enquanto outra lê o diário sem parar. Toda leitura
    é um começo sem buraco do diário, e nunca dá `DiarioInvalido`."""
    d = diario(tmp_path)
    escrever(d, P, [("recebido", REC), ("abrindo", {}), ("aberto", dict(ABERTO_1, paginas=30))])
    fim = threading.Event()
    erros: list[BaseException] = []

    def gravar() -> None:
        try:
            for numero in range(1, 31):
                d.acrescentar(P, "pagina_enviada", {"numero": numero}, AGORA)
                d.acrescentar(P, "pagina_lida", {"numero": numero, "estado": "pronta"}, AGORA)
        except BaseException as exc:  # pragma: no cover - aparece na asserção
            erros.append(exc)
        finally:
            fim.set()

    escritor = threading.Thread(target=gravar)
    escritor.start()
    tamanhos = []
    try:
        while not fim.is_set():
            lidos = d.eventos(P)
            Documento.de_eventos(P, lidos)
            tamanhos.append(len(lidos))
            fim.wait(0.002)  # deixa a vez para quem grava
    finally:
        escritor.join(30)
    assert erros == [] and tamanhos and tamanhos == sorted(tamanhos)
    assert Documento.de_eventos(P, d.eventos(P)).lidas == {n: "pronta" for n in range(1, 31)}


def test_protocolos(tmp_path):
    d = diario(tmp_path)
    assert d.protocolos() == []
    for p in (P3, P, P2):
        d.acrescentar(p, "recebido", REC, AGORA)
    d.acrescentar(P, "abrindo", {}, AGORA)
    d.guarda.gravar("originais/" + "11" * 16, b"%PDF-")
    d.guarda.gravar("leituras/" + P3 + "/documento.json", b"{}")
    assert d.protocolos() == sorted([P, P2, P3])
    assert d.eventos(P2) == [Evento(1, "recebido", QUANDO, REC)]
    assert d.eventos("1a2b3c4d-0000-4000-8000-000000000000") == []


def test_nome_estranho_no_diario(tmp_path):
    d = diario(tmp_path)
    d.acrescentar(P, "recebido", REC, AGORA)
    d.guarda.gravar(f"eventos/{P}/x", b"{}")
    with pytest.raises(DiarioInvalido):
        d.eventos(P)


CERTO = {"seq": 2, "tipo": "abrindo", "quando": QUANDO, "dados": {}}


@pytest.mark.parametrize("conteudo", [
    b"", b"nao e json", b"[]", b"\xff\xfe", json.dumps(dict(CERTO, seq=3)).encode(),
    json.dumps(dict(CERTO, seq="2")).encode(), json.dumps(dict(CERTO, seq=True)).encode(),
    json.dumps(dict(CERTO, dados={"paciente": "Zyxw"})).encode(), json.dumps(dict(CERTO, tipo="inventado")).encode(),
    json.dumps({k: v for k, v in CERTO.items() if k != "quando"}).encode(), json.dumps(dict(CERTO, extra=1)).encode(),
    json.dumps(dict(CERTO, quando="2026-11-23T15:00:00Z")).encode()])
def test_evento_gravado_fora_do_formato(tmp_path, conteudo):
    """Um objeto do diário que não é um evento bem formado, com o seq do próprio nome, não é aceito."""
    d = diario(tmp_path)
    d.acrescentar(P, "recebido", REC, AGORA)
    d.guarda.gravar(f"eventos/{P}/000002", conteudo)
    with pytest.raises(DiarioInvalido):
        d.eventos(P)


def test_evento_gravado_no_formato_certo(tmp_path):
    """O controle do teste acima: o mesmo caminho com o evento certo é aceito."""
    d = diario(tmp_path)
    d.acrescentar(P, "recebido", REC, AGORA)
    d.guarda.gravar(f"eventos/{P}/000002", json.dumps(CERTO).encode())
    assert d.eventos(P)[1] == Evento(2, "abrindo", QUANDO, {})


def test_evento_corrompido_no_disco(tmp_path):
    d = diario(tmp_path)
    d.acrescentar(P, "recebido", REC, AGORA)
    arquivo = tmp_path.joinpath("objetos", "eventos", P, "000001")
    bruto = bytearray(arquivo.read_bytes())
    bruto[-1] ^= 1
    arquivo.write_bytes(bytes(bruto))
    with pytest.raises(DiarioInvalido):
        d.eventos(P)


def test_formato_gravado(tmp_path):
    d = diario(tmp_path)
    d.acrescentar(P, "recebido", REC, AGORA)
    gravado = json.loads(d.guarda.ler(f"eventos/{P}/000001"))
    assert gravado == {"seq": 1, "tipo": "recebido", "quando": QUANDO, "dados": REC}


def test_nada_em_claro_no_disco(tmp_path):
    d = diario(tmp_path)
    conta = "conta-ZqXw-sintetica"
    d.acrescentar(P, "recebido", dict(REC, conta=conta), AGORA)
    d.acrescentar(P, "abrindo", {}, AGORA)
    tudo = b"".join(arquivos(tmp_path).values())
    for texto in (conta, SHA, REC["nome_original"], "recebido", "abrindo", "2026-11-23"):
        assert texto.encode() not in tudo


def test_imports_permitidos():
    """Só biblioteca padrão, o contrato e a guarda; nada de cifra direta, de PDF, de imagem ou de processo."""
    arvore = ast.parse(Path(modulo_estado.__file__).read_text(encoding="utf-8"), feature_version=(3, 10))
    importados = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            importados.update(alias.name for alias in no.names)
        elif isinstance(no, ast.ImportFrom):
            importados.add(no.module)
    de_fora = {nome for nome in importados if nome.split(".")[0] not in sys.stdlib_module_names}
    assert de_fora <= {"ia.contrato.esquema", "ia.modulo.guarda"}
    assert not importados & {"subprocess", "ctypes", "multiprocessing", "os", "pickle"}
