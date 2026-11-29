"""Tarefa 9 do módulo: o estado sobrevive a reinício e o módulo retoma o que estava pendente.

O módulo cai em cada ponto do caminho (caixa desligada, no meio da chamada à caixa, quadros gravados
pela metade, uma de três páginas lidas, resultado gravado sem evento, todas as páginas lidas sem
conferência, documento conferido sem evento): ao subir, retoma sem sobrescrever nada, sem ler duas
vezes a mesma página e chega a `pronto`, com os estados só avançando (foco 2 da revisão).
"""
from __future__ import annotations

import pytest

pytest.importorskip("cryptography", reason="requer cryptography")

import hashlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import secrets  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import uuid  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

from ia.comum.pontos import TAMANHO_CABECALHO, ler_cabecalho  # noqa: E402
from ia.contrato.esquema import ESTADOS_DOCUMENTO  # noqa: E402
from ia.modulo import comandante as modulo_comandante  # noqa: E402
from ia.modulo.comandante import Comandante  # noqa: E402
from ia.modulo.cotas import Cotas  # noqa: E402
from ia.modulo.guarda import JaExiste  # noqa: E402
from ia.modulo.imagens import pontos_para_png  # noqa: E402
from ia.modulo.limites import agora_utc, dia_de  # noqa: E402
from ia.modulo.testes import falsos  # noqa: E402
from ia.modulo.testes.conftest import esperar, esperar_que  # noqa: E402
from ia.modulo.testes.falsos import (EXEMPLO_DO_CATALOGO, VERSAO_DA_CAIXA_FALSA, documento_conferido,  # noqa: E402
                                     pagina_pronta, quadros_sinteticos)

ORDEM = {estado: i for i, estado in enumerate(ESTADOS_DOCUMENTO)}
GIF = b"GIF89a" + bytes(32)
PONTOS = ("caixa_desligada", "no_meio_da_caixa", "quadros_pela_metade", "uma_de_tres_lidas",
          "resultado_sem_evento", "todas_lidas_sem_conferir", "documento_sem_evento")


def sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def tipos(c, p: str) -> list[str]:
    return [e.tipo for e in c.diario.eventos(p)]


def em_json(objeto) -> bytes:
    return json.dumps(objeto, ensure_ascii=True, separators=(",", ":")).encode("ascii")


class EspiaoDaGuarda:
    """Troca `gravar` da guarda e anota todo `JaExiste` (nada pode ser sobrescrito nem tentado de novo)."""

    def __init__(self, guarda, monkeypatch):
        self.ja_existe: list[str] = []
        gravar = guarda.gravar

        def espiao(nome, dados):
            try:
                return gravar(nome, dados)
            except JaExiste:
                self.ja_existe.append(nome)
                raise

        monkeypatch.setattr(guarda, "gravar", espiao)


class Cenario:
    """Um primeiro comandante parado num ponto do caminho, e o que fazer depois de ele parar."""

    def __init__(self):
        self.c1: Comandante | None = None
        self.p = ""
        self.lidas_antes: set[int] = set()  # páginas que já tinham resultado: nunca vão de novo à leitura
        self.depois_de_parar = lambda: None
        self.soltar = lambda: None


def _parar_em(ponto, novo_comandante, caixa_falsa, leitura_falsa, laudos) -> Cenario:
    cen = Cenario()
    laudo = laudos[0]
    caixa_falsa.paginas_por_sha[sha(laudo)] = 3

    def iniciado(**opcoes):
        c = novo_comandante(**opcoes)
        c.retomar()
        c.iniciar()
        cen.c1 = c
        return c

    if ponto == "caixa_desligada":
        caixa_falsa.desligar()
        c = iniciado()
        cen.p = c.receber(io.BytesIO(laudo), len(laudo), "conta-a")
        time.sleep(0.2)
        assert c.estado_publico(cen.p) == "recebido"
        cen.depois_de_parar = caixa_falsa.ligar
    elif ponto == "no_meio_da_caixa":
        caixa_falsa.comportamentos.append("segura")
        c = iniciado()
        cen.p = c.receber(io.BytesIO(laudo), len(laudo), "conta-a")
        esperar(c, cen.p, "abrindo")
        esperar_que(lambda: len(caixa_falsa.pedidos) == 1, o_que="o pedido chegar à caixa")
        cen.soltar = caixa_falsa.liberar.set
    elif ponto == "quadros_pela_metade":
        # Gravados à mão, sem `aberto`: o módulo caiu no meio dos quadros. São de outro documento, para
        # provar que a sobra não é aproveitada.
        c = novo_comandante()
        cen.c1 = c
        cen.p = c.receber(io.BytesIO(laudo), len(laudo), "conta-a")
        c.diario.acrescentar(cen.p, "abrindo", {}, agora_utc())
        sobra = quadros_sinteticos(3, semente="sobra de outra tentativa")[0]
        c.guarda.gravar(f"leituras/{cen.p}/quadros/1", sobra)
        c.guarda.gravar(f"leituras/{cen.p}/paginas/1.png",
                        pontos_para_png(ler_cabecalho(sobra), sobra[TAMANHO_CABECALHO:]))
    elif ponto == "uma_de_tres_lidas":
        leitura_falsa.comportamentos += ["pronta", "segura"]
        c = iniciado(leitura_simultaneos=1)
        cen.p = c.receber(io.BytesIO(laudo), len(laudo), "conta-a")
        esperar_que(lambda: c.estados_das_paginas(cen.p).get(1) == "pronta" and leitura_falsa.em_curso == 1,
                    o_que="a página 1 lida e a 2 na leitura")
        cen.lidas_antes = {1}
        cen.soltar = leitura_falsa.liberar.set
    elif ponto in ("resultado_sem_evento",):
        leitura_falsa.comportamentos += ["segura"] * 3
        c = iniciado()
        cen.p = c.receber(io.BytesIO(laudo), len(laudo), "conta-a")
        esperar_que(lambda: leitura_falsa.em_curso == 3, o_que="as três páginas na leitura")
        cen.lidas_antes = {1}
        cen.soltar = leitura_falsa.liberar.set

        def resultado_gravado_sem_evento():
            # O módulo caiu entre gravar o resultado da página 1 e gravar o evento `pagina_lida`.
            c.guarda.gravar(f"leituras/{cen.p}/resultado/1.json", em_json(pagina_pronta()))

        cen.depois_de_parar = resultado_gravado_sem_evento
    elif ponto in ("todas_lidas_sem_conferir", "documento_sem_evento"):
        c = novo_comandante()
        solta = threading.Event()
        entrou = threading.Event()

        def conferir_que_segura(cabecalhos):
            # O módulo cai com a conferência a caminho: o pedido nunca chega à leitura.
            entrou.set()
            solta.wait(15)
            raise ConnectionError("o primeiro comandante caiu")

        c.leitura.conferir_documento = conferir_que_segura
        c.retomar()
        c.iniciar()
        cen.c1 = c
        cen.p = c.receber(io.BytesIO(laudo), len(laudo), "conta-a")
        assert entrou.wait(10)
        assert c.estados_das_paginas(cen.p) == {1: "pronta", 2: "pronta", 3: "pronta"}
        cen.lidas_antes = {1, 2, 3}
        cen.soltar = solta.set
        if ponto == "documento_sem_evento":
            def documento_gravado_sem_evento():
                cabecalhos = [pagina_pronta()["cabecalho"]] * 3
                c.guarda.gravar(f"leituras/{cen.p}/documento.json", em_json(documento_conferido(cabecalhos)))

            cen.depois_de_parar = documento_gravado_sem_evento
    else:  # pragma: no cover
        raise ValueError(ponto)
    return cen


@pytest.mark.parametrize("ponto", PONTOS)
def test_retomada(ponto, novo_comandante, caixa_falsa, leitura_falsa, laudos, guarda, monkeypatch):
    espiao = EspiaoDaGuarda(guarda, monkeypatch)
    cen = _parar_em(ponto, novo_comandante, caixa_falsa, leitura_falsa, laudos)
    p = cen.p
    c2 = None
    linhas: list[dict] = []
    try:
        antes = cen.c1.estado_publico(p)
        quadros_antes = list(leitura_falsa.quadros_recebidos)
        conferencias_antes = len(leitura_falsa.conferencias)
        cen.c1.parar(esperar_s=0)  # cai: não espera o que estava em curso
        cen.depois_de_parar()
        c2 = novo_comandante(registrar=linhas.append)
        c2.retomar()
        if ponto == "resultado_sem_evento":
            assert c2.estados_das_paginas(p)[1] == "pronta"  # o retomar já fechou a página
        if ponto == "documento_sem_evento":
            assert c2.estado_publico(p) == "pronto"  # o retomar já gravou documento_conferido e pronto
        assert ORDEM[c2.estado_publico(p)] >= ORDEM[antes]
        c2.iniciar()
        esperar(c2, p, "pronto")
    finally:
        cen.soltar()
        if c2 is not None:
            c2.parar(esperar_s=2)
    # Nenhuma página que já tinha resultado foi mandada de novo à leitura.
    enviados = caixa_falsa.quadros_enviados(p)
    for n in cen.lidas_antes:
        assert leitura_falsa.quadros_recebidos.count(enviados[n - 1]) == quadros_antes.count(enviados[n - 1]) <= 1
    assert all(q in enviados for q in leitura_falsa.quadros_recebidos)
    eventos = c2.diario.eventos(p)
    assert [e.seq for e in eventos] == list(range(1, len(eventos) + 1))
    assert espiao.ja_existe == []
    assert not any(linha.get("evento") == "erro_interno" for linha in linhas)
    assert c2.estados_das_paginas(p) == {1: "pronta", 2: "pronta", 3: "pronta"}
    assert c2.png(p, 1) == pontos_para_png(ler_cabecalho(enviados[0]), enviados[0][TAMANHO_CABECALHO:])
    assert [e.tipo for e in eventos].count("aberto") == 1
    if ponto == "documento_sem_evento":
        assert len(leitura_falsa.conferencias) == conferencias_antes == 0  # o documento guardado valeu
    time.sleep(0.2)
    assert len(c2.diario.eventos(p)) == len(eventos)  # o primeiro comandante, solto, não grava mais nada


@pytest.mark.parametrize("ponto", [p for p in PONTOS if p != "documento_sem_evento"])
def test_estado_sobrevive_ao_reinicio(ponto, novo_comandante, caixa_falsa, leitura_falsa, laudos):
    cen = _parar_em(ponto, novo_comandante, caixa_falsa, leitura_falsa, laudos)
    try:
        antes = cen.c1.estado_publico(cen.p)
        cen.c1.parar(esperar_s=0)
        cen.depois_de_parar()
        c2 = novo_comandante()
        c2.retomar()
        assert c2.estado_publico(cen.p) == antes
    finally:
        cen.soltar()


def _quantos(c) -> tuple:
    return dict(c.cotas._uso), dict(c.cotas._falhas)


def test_retomada_refaz_cotas(iniciar_comandante, novo_comandante, caixa_falsa, laudos):
    campos = {"envios_por_dia": 5, "paginas_por_dia": 5}
    c1 = iniciar_comandante(**campos)
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    caixa_falsa.paginas_por_sha[sha(laudos[2])] = 2
    p1 = c1.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c1, p1, "pronto")
    p2 = c1.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    caixa_falsa.comportamentos.append("recusa:senha_de_abertura")
    p3 = c1.receber(io.BytesIO(laudos[1]), len(laudos[1]), "conta-a")
    esperar(c1, p3, "recusado")
    caixa_falsa.comportamentos.append("quadro:sobra")  # recusa depois do 200: não consome páginas
    p4 = c1.receber(io.BytesIO(laudos[2]), len(laudos[2]), "conta-a")
    esperar(c1, p4, "recusado")
    assert [c1.documento(p).recusa for p in (p2, p3, p4)] == ["tipo_nao_aceito", "senha_de_abertura", "nao_abriu"]
    p5 = c1.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-b")
    esperar(c1, p5, "pronto")
    c1.parar(esperar_s=2)
    vivo = _quantos(c1)
    c2 = novo_comandante(**campos)
    c2.retomar()
    assert _quantos(c2) == vivo
    dia = dia_de(agora_utc())
    assert c2.cotas.falhas_seguidas("conta-a") == 3 and c2.cotas.falhas_seguidas("conta-b") == 0
    assert c2.cotas.reservar_paginas("conta-a", dia, 3) is False  # 3 já usadas de 5
    assert c2.cotas.reservar_paginas("conta-a", dia, 2) is True
    assert c2.cotas.reservar_envio("conta-a", dia) is True  # o 5º
    assert c2.cotas.reservar_envio("conta-a", dia) is False


def test_retomada_apaga_recusa_pela_metade(novo_comandante, laudos):
    linhas: list[dict] = []
    c1 = novo_comandante()
    g = c1.guarda
    agora = agora_utc()
    # Recusa gravada e o original ainda em disco (queda entre o evento e o apagar).
    p1 = c1.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    original1 = c1.documento(p1).nome_original
    g.gravar(f"leituras/{p1}/quadros/1", b"quadro ficticio")
    c1.diario.acrescentar(p1, "recusado", {"motivo": "nao_abriu"}, agora)
    # R30: recebido sem recusado e sem original (queda entre os dois eventos da recusa da porta).
    p2 = str(uuid.uuid4())
    c1.diario.acrescentar(p2, "recebido", {"conta": "conta-a", "dia": dia_de(agora), "tamanho": 10, "sha256": None,
                                           "nome_original": None}, agora)
    # Recebido com nome de original que não está mais na guarda.
    p3 = c1.receber(io.BytesIO(laudos[1]), len(laudos[1]), "conta-a")
    g.apagar(c1.documento(p3).nome_original)
    # Original sem evento (queda entre gravar o original e o `recebido`).
    orfao = "originais/" + secrets.token_hex(16)
    g.gravar(orfao, b"%PDF-1.7 original sem evento")
    # Um documento vivo, que fica como estava.
    p4 = c1.receber(io.BytesIO(laudos[2]), len(laudos[2]), "conta-a")
    original4 = c1.documento(p4).nome_original

    c2 = novo_comandante(registrar=linhas.append)
    c2.retomar()
    assert not g.existe(original1) and g.listar(f"leituras/{p1}/") == []
    assert {"evento": "sobra_apagada", "protocolo": p1} in linhas
    assert c2.documento(p2).recusa == "nao_abriu" and tipos(c2, p2) == ["recebido", "recusado"]
    assert c2.documento(p3).recusa == "nao_abriu"
    assert not g.existe(orfao)
    assert g.ler(original4) == laudos[2] and c2.estado_publico(p4) == "recebido"
    assert g.listar("originais/") == [original4]


@pytest.mark.parametrize("como", ["retomada", "sem_cair"])
def test_queda_entre_apagar_e_gravar_a_recusa(iniciar_comandante, novo_comandante, caixa_falsa, laudos,
                                              monkeypatch, como):
    # O trabalho apaga o original e a sobra antes do evento `recusado` (quem vê recusado não vê mais nada);
    # se o evento não chega ao disco, o envio fica sem original e sem recusa, e vira nao_abriu: na
    # retomada (R30) ou, sem cair, na tentativa seguinte de abrir.
    linhas: list[dict] = []
    c1 = iniciar_comandante(registrar=linhas.append)
    acrescentar = c1.diario.acrescentar
    falhas = [0]

    def recusa_que_nao_grava(protocolo, tipo, dados, quando):
        if tipo == "recusado" and (como == "retomada" or falhas[0] == 0):
            falhas[0] += 1
            raise OSError(28, "disco cheio")
        return acrescentar(protocolo, tipo, dados, quando)

    monkeypatch.setattr(c1.diario, "acrescentar", recusa_que_nao_grava)
    caixa_falsa.comportamentos.append("recusa:senha_de_abertura")
    p = c1.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar_que(lambda: any(l.get("motivo") == "guarda_falhou" for l in linhas), o_que="a recusa falhar")
    nome = c1.documento(p).nome_original
    assert not c1.guarda.existe(nome) and c1.guarda.listar(f"leituras/{p}/") == []
    if como == "retomada":
        c1.parar(esperar_s=2)
        c2 = novo_comandante()
        c2.retomar()
        assert c2.documento(p).recusa == "nao_abriu"
    else:
        esperar(c1, p, "recusado")
        assert c1.documento(p).recusa == "nao_abriu"
        assert len(caixa_falsa.pedidos) == 1  # nunca abre de novo sem o original


def test_retomada_nao_apaga_original_em_recebimento(novo_comandante, laudos, monkeypatch):
    # O retomar roda antes da porta abrir; mesmo assim, um original cujo `recebido` ainda está sendo
    # gravado não é tomado por órfão.
    c = novo_comandante()
    entrou, solta = threading.Event(), threading.Event()
    acrescentar = c.diario.acrescentar

    def segura_o_recebido(protocolo, tipo, dados, quando):
        if tipo == "recebido":
            entrou.set()
            assert solta.wait(10)
        return acrescentar(protocolo, tipo, dados, quando)

    monkeypatch.setattr(c.diario, "acrescentar", segura_o_recebido)
    resultado: list[str] = []
    linha = threading.Thread(target=lambda: resultado.append(
        c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")))
    linha.start()
    try:
        assert entrou.wait(10)
        [nome] = c.guarda.listar("originais/")
        c.retomar()
        assert c.guarda.existe(nome)
    finally:
        solta.set()
        linha.join(10)
    assert c.documento(resultado[0]).nome_original == nome and c.guarda.ler(nome) == laudos[0]


def test_todo_dia_passado_as_cotas_e_anotado(novo_comandante, caixa_falsa, laudos, monkeypatch):
    sequencia: list[tuple[str, str]] = []
    depois_da_reserva: list = []  # o que fazer logo depois de reservar páginas (o relógio cruza outro dia)

    class CotasQueAnotam(Cotas):
        def reservar_envio(self, conta, dia):
            sequencia.append(("cota", dia))
            return super().reservar_envio(conta, dia)

        def registrar_envio(self, conta, dia):
            sequencia.append(("cota", dia))
            return super().registrar_envio(conta, dia)

        def reservar_paginas(self, conta, dia, n):
            sequencia.append(("cota", dia))
            reservou = super().reservar_paginas(conta, dia, n)
            while depois_da_reserva:
                depois_da_reserva.pop()()
            return reservou

        def devolver_envio(self, conta, dia):
            sequencia.append(("cota", dia))
            return super().devolver_envio(conta, dia)

    anotar = Comandante._anotar_dia

    def anotar_e_lembrar(self, dia):
        sequencia.append(("anotado", dia))
        return anotar(self, dia)

    monkeypatch.setattr(modulo_comandante, "Cotas", CotasQueAnotam)
    monkeypatch.setattr(Comandante, "_anotar_dia", anotar_e_lembrar)

    class Relogio:
        def __init__(self):
            self.instante = datetime(2026, 11, 23, 2, 59, tzinfo=timezone.utc)  # 22/11, 23h59 em UTC-3

        def __call__(self):
            return self.instante

    relogio = Relogio()

    def conferir():
        for i, (tipo, dia) in enumerate(sequencia):
            if tipo == "cota":
                assert ("anotado", dia) in sequencia[:i], dia

    caixa_falsa.desligar()
    c1 = novo_comandante(relogio=relogio)
    c1.retomar()
    c1.iniciar()
    try:
        p = c1.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
        relogio.instante = datetime(2026, 11, 23, 3, 1, tzinfo=timezone.utc)  # 23/11, 0h01 em UTC-3

        def virar_o_dia():
            # Entre a reserva e o evento `aberto`, o relógio passa para 24/11: o evento leva o instante da
            # reserva, e a retomada conta as páginas no dia em que foram reservadas.
            relogio.instante = datetime(2026, 11, 24, 3, 1, tzinfo=timezone.utc)

        depois_da_reserva.append(virar_o_dia)
        caixa_falsa.ligar()
        esperar(c1, p, "pronto")
    finally:
        c1.parar(esperar_s=2)
    conferir()
    assert {dia for tipo, dia in sequencia if tipo == "cota"} == {"2026-11-22", "2026-11-23"}
    vivo = _quantos(c1)
    sequencia.clear()
    c2 = novo_comandante(relogio=relogio)
    c2.retomar()
    conferir()
    assert ("cota", "2026-11-22") in sequencia and ("cota", "2026-11-23") in sequencia
    assert _quantos(c2) == vivo


def test_versoes_e_catalogo_guardados_e_relidos(comandante_iniciado, novo_comandante, caixa_falsa, leitura_falsa,
                                                laudos):
    c1 = comandante_iniciado
    p = c1.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c1, p, "pronto")
    assert c1.versao_caixa_conhecida == VERSAO_DA_CAIXA_FALSA
    assert c1.versao_leitura_conhecida == falsos._versao_da_leitura()
    catalogo = json.loads(EXEMPLO_DO_CATALOGO.read_bytes())
    assert c1.catalogo_conhecido == catalogo
    g = c1.guarda
    versoes = g.listar("versoes/")
    assert len(versoes) == 2 and all(re.fullmatch(r"versoes/[0-9]{8}T[0-9]{6}Z-(caixa|leitura)\.json", v)
                                     for v in versoes)
    [nome_do_catalogo] = g.listar("catalogo/")
    assert re.fullmatch(r"catalogo/[0-9]{8}T[0-9]{6}Z-[0-9a-f]{16}\.json", nome_do_catalogo)
    c1.parar(esperar_s=2)
    caixa_falsa.desligar()
    leitura_falsa.desligar()
    c2 = novo_comandante()
    c2.retomar()
    assert c2.versao_caixa_conhecida == VERSAO_DA_CAIXA_FALSA
    assert c2.versao_leitura_conhecida == falsos._versao_da_leitura()
    assert c2.catalogo_conhecido == catalogo
    assert c2.caixa_disponivel is False and c2.leitura_disponivel is False


def test_depois_de_parar_nada_e_gravado(iniciar_comandante, caixa_falsa, leitura_falsa, laudos):
    c = iniciar_comandante()
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    leitura_falsa.comportamentos += ["segura"] * 3
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar_que(lambda: leitura_falsa.em_curso == 3, o_que="as três páginas na leitura")
    c.parar(esperar_s=0)
    antes = c.guarda.listar("leituras/"), len(c.diario.eventos(p))
    leitura_falsa.liberar.set()
    esperar_que(lambda: leitura_falsa.em_curso == 0, o_que="a leitura responder")
    time.sleep(0.2)
    assert (c.guarda.listar("leituras/"), len(c.diario.eventos(p))) == antes
    assert c.passo() == 0
