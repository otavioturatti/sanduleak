"""Tarefa 9 do módulo: o caminho de cada documento, da porta ao `pronto` (D29, D71, D72, D73).

O comandante manda o original à caixa (o único lugar onde ele é aberto), confere cada quadro, monta
o PNG de cada página e a cópia limpa a partir dos pontos crus, manda cada quadro à leitura, confere o
JSON que volta pelo esquema fechado e contra o catálogo (R27), pede a conferência do documento e
guarda tudo cifrado. Só bytes sintéticos e os PDFs fictícios do lote L-20261121-04, lidos como bytes.
"""
from __future__ import annotations

import pytest

pytest.importorskip("cryptography", reason="requer cryptography")

import collections  # noqa: E402
import hashlib  # noqa: E402
import inspect  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

from ia.comum.pontos import TAMANHO_CABECALHO, ler_cabecalho  # noqa: E402
from ia.contrato.esquema import ESTADOS_DOCUMENTO  # noqa: E402
from ia.modulo import registro  # noqa: E402
from ia.modulo.comandante import Comandante  # noqa: E402
from ia.modulo.copia_limpa import montar_pdf  # noqa: E402
from ia.modulo.imagens import pontos_para_png  # noqa: E402
from ia.modulo.testes import falsos  # noqa: E402
from ia.modulo.testes.conftest import esperar, esperar_que  # noqa: E402
from ia.modulo.testes.falsos import (CASOS_FORA_DO_ESQUEMA, PADRAO_DE_PONTOS, documento_conferido,  # noqa: E402
                                     pagina_pronta)

ORDEM = {estado: i for i, estado in enumerate(ESTADOS_DOCUMENTO)}
VAZIO = {"laboratorio": None, "paciente": None, "data_coleta": None, "data_liberacao": None}


def sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def quadros_da_caixa(caixa_falsa, p: str) -> list:
    """Os pares (cabeçalho, corpo) que a caixa falsa mandou para o pedido `p`, página a página."""
    return [(ler_cabecalho(q), q[TAMANHO_CABECALHO:]) for q in caixa_falsa.quadros_enviados(p)]


def tipos(c, p: str) -> list[str]:
    return [e.tipo for e in c.diario.eventos(p)]


def terminado(c, p: str) -> bool:
    return c.estado_publico(p) in ("pronto", "recusado")


class Observador:
    """Anota cada estado público diferente do anterior, consultando a cada 0,01 s numa linha à parte."""

    def __init__(self, c, p: str):
        self.c, self.p = c, p
        self.vistos: list[str] = []
        self._fim = threading.Event()
        self._linha = threading.Thread(target=self._olhar, daemon=True)
        self._linha.start()

    def _olhar(self) -> None:
        while not self._fim.is_set():
            atual = self.c.estado_publico(self.p)
            if not self.vistos or self.vistos[-1] != atual:
                self.vistos.append(atual)
            if atual in ("pronto", "recusado"):
                return
            time.sleep(0.01)

    def parar(self) -> list[str]:
        self._linha.join(15)
        self._fim.set()
        return self.vistos


# Os testes do plano.

def test_fluxo_inteiro_tres_paginas(comandante_iniciado, caixa_falsa, leitura_falsa, laudos, tmp_path):
    c = comandante_iniciado
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    quadros = quadros_da_caixa(caixa_falsa, p)
    assert len(quadros) == 3
    assert [c.png(p, n) for n in (1, 2, 3)] == [pontos_para_png(cab, corpo) for cab, corpo in quadros]
    assert c.copia_limpa(p) == montar_pdf(quadros)
    assert len(leitura_falsa.quadros_recebidos) == 3 and not leitura_falsa.recebeu_algo_que_nao_e_quadro
    # Exatamente os quadros que a caixa mandou, cada um uma vez, e nada além deles.
    assert sorted(leitura_falsa.quadros_recebidos) == sorted(caixa_falsa.quadros_enviados(p))
    assert c.resultado(p, 1)["descartados"][0]["motivos"] == ["titulo_de_secao"]
    assert len(leitura_falsa.conferencias) == 1 and len(leitura_falsa.conferencias[0]) == 3
    assert c.conferido(p) == documento_conferido(leitura_falsa.conferencias[0])
    assert c.estados_das_paginas(p) == {1: "pronta", 2: "pronta", 3: "pronta"}
    vistos = tipos(c, p)
    assert vistos[:3] == ["recebido", "abrindo", "aberto"] and vistos[-2:] == ["documento_conferido", "pronto"]
    assert collections.Counter(vistos[3:-2]) == {"pagina_enviada": 3, "pagina_lida": 3}
    disco = b"".join(f.read_bytes() for f in tmp_path.rglob("*") if f.is_file())
    for proibido in (laudos[0][:64], laudos[0][1000:1064], b"%PDF-", b"\x89PNG", PADRAO_DE_PONTOS, "Zyxw".encode(),
                     b"QWJZ"):
        assert proibido not in disco


def test_caixa_desligada_fica_recebido(comandante_iniciado, caixa_falsa, laudos):
    c = comandante_iniciado
    caixa_falsa.desligar()
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    time.sleep(1)  # a caixa desligada por várias rodadas do despachante (o plano dizia 3 s; encurtado)
    assert c.estado_publico(p) == "recebido" and caixa_falsa.pedidos == []
    assert c.guarda.ler(c.documento(p).nome_original) == laudos[0]
    assert c.caixa_disponivel is False and c.png(p, 1) is None and c.copia_limpa(p) is None
    assert c.estados_das_paginas(p) == {}
    caixa_falsa.ligar()
    esperar(c, p, "pronto")
    assert c.caixa_disponivel is True and len(caixa_falsa.pedidos) == 1


def test_caixa_cheia_fica_abrindo(comandante_iniciado, caixa_falsa, laudos):
    c = comandante_iniciado
    caixa_falsa.comportamentos += ["cheia", "cheia"]
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    observador = Observador(c, p)
    esperar(c, p, "pronto")
    vistos = observador.parar()
    assert vistos[-1] == "pronto" and "abrindo" in vistos
    assert set(vistos) <= {"recebido", "abrindo", "aguardando_leitura", "lendo", "pronto"}
    assert [ORDEM[e] for e in vistos] == sorted(ORDEM[e] for e in vistos)  # só para a frente
    assert len(caixa_falsa.pedidos) == 3 and tipos(c, p).count("abrindo") == 1
    assert c.documento(p).quedas == 0


def test_quedas(comandante_iniciado, caixa_falsa, laudos):
    c = comandante_iniciado
    caixa_falsa.comportamentos += ["cai_antes", "cai_antes"]
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    assert c.documento(p).quedas == 2 and tipos(c, p).count("queda_da_caixa") == 2
    caixa_falsa.comportamentos += ["cai_antes"] * 3
    p2 = c.receber(io.BytesIO(laudos[1]), len(laudos[1]), "conta-a")
    esperar(c, p2, "recusado")
    doc = c.documento(p2)
    assert doc.recusa == "nao_abriu" and doc.quedas == 3
    assert not c.guarda.existe(doc.nome_original) and c.guarda.listar(f"leituras/{p2}/") == []


def test_leitura_desligada_aguardando_leitura(comandante_iniciado, caixa_falsa, leitura_falsa, laudos):
    c = comandante_iniciado
    leitura_falsa.desligar()
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "aguardando_leitura")
    time.sleep(0.3)  # várias rodadas do despachante e da saúde
    assert c.estado_publico(p) == "aguardando_leitura"
    assert c.estados_das_paginas(p) == {1: "aguardando", 2: "aguardando", 3: "aguardando"}
    quadros = quadros_da_caixa(caixa_falsa, p)
    assert c.png(p, 2) == pontos_para_png(*quadros[1]) and c.copia_limpa(p) == montar_pdf(quadros)
    assert c.png(p, 0) is None and c.png(p, 4) is None
    assert c.leitura_disponivel is False and c.modelo_carregado is False
    leitura_falsa.ligar()
    esperar(c, p, "pronto")
    assert c.leitura_disponivel is True and c.modelo_carregado is True


def test_modelo_carregando(comandante_iniciado, caixa_falsa, leitura_falsa, laudos):
    c = comandante_iniciado
    leitura_falsa.carregando = True
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "aguardando_leitura")
    time.sleep(0.3)
    assert c.estado_publico(p) == "aguardando_leitura" and leitura_falsa.quadros_recebidos == []
    assert c.leitura_disponivel is True and c.modelo_carregado is False
    leitura_falsa.carregando = False
    esperar(c, p, "pronto")
    assert c.modelo_carregado is True and len(leitura_falsa.quadros_recebidos) == 1


def test_com_catalogo_conhecido_so_manda_com_o_modelo_pronto(comandante_iniciado, caixa_falsa, leitura_falsa, laudos):
    # O catálogo já é conhecido; o modelo sai do ar: nenhuma página vai à leitura até o /saude dizer pronto.
    c = comandante_iniciado
    p1 = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p1, "pronto")
    assert c.catalogo_conhecido is not None
    leitura_falsa.carregando = True
    esperar_que(lambda: c.modelo_carregado is False, o_que="o módulo saber do modelo fora do ar")
    antes = len(leitura_falsa.quadros_recebidos)
    p2 = c.receber(io.BytesIO(laudos[1]), len(laudos[1]), "conta-a")
    esperar(c, p2, "aguardando_leitura")
    time.sleep(0.3)
    assert len(leitura_falsa.quadros_recebidos) == antes and c.estado_publico(p2) == "aguardando_leitura"
    leitura_falsa.carregando = False
    esperar(c, p2, "pronto")


def test_modelo_cai_no_meio(iniciar_comandante, caixa_falsa, leitura_falsa, laudos):
    # A leitura responde 503 modelo_fora_do_ar: a página fica em lendo e só volta depois de um /saude pronto.
    c = iniciar_comandante(leitura_simultaneos=1)
    leitura_falsa.comportamentos += ["fora_do_ar"]
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 2
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    observador = Observador(c, p)
    esperar(c, p, "pronto")
    vistos = observador.parar()
    assert [ORDEM[e] for e in vistos] == sorted(ORDEM[e] for e in vistos)
    assert c.estados_das_paginas(p) == {1: "pronta", 2: "pronta"}
    assert len(leitura_falsa.quadros_recebidos) == 3  # a primeira página foi duas vezes


def test_leitura_ocupada(iniciar_comandante, caixa_falsa, leitura_falsa, laudos):
    c = iniciar_comandante(espera_fila_cheia_s=0.05, leitura_simultaneos=1)
    leitura_falsa.comportamentos += ["fila_cheia", "fila_cheia"]
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    assert c.estados_das_paginas(p) == {1: "pronta", 2: "pronta", 3: "pronta"}
    assert len(leitura_falsa.quadros_recebidos) == 3  # a fila cheia responde sem ler o quadro
    assert tipos(c, p).count("pagina_enviada") == 3  # uma vez por página, mesmo mandada de novo


CAMPO_FORA_DO_ESQUEMA = {"aceitar_sem_padrao": "itens[0].valor_padrao", "motivo_inventado": "itens[1].motivos",
                         "chave_a_mais": "(raiz)"}


@pytest.mark.parametrize("caso", CASOS_FORA_DO_ESQUEMA)
def test_fora_do_esquema_nao_e_guardado(iniciar_comandante, caixa_falsa, leitura_falsa, laudos, caso):
    linhas: list[dict] = []
    c = iniciar_comandante(leitura_simultaneos=1, registrar=linhas.append)
    leitura_falsa.comportamentos.append(f"fora_do_esquema:{caso}")
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    assert c.estados_das_paginas(p) == {1: "falhou", 2: "pronta", 3: "pronta"}
    assert c.resultado(p, 1) is None and c.resultado(p, 2) is not None
    assert c.guarda.listar(f"leituras/{p}/resultado/") == [f"leituras/{p}/resultado/2.json",
                                                            f"leituras/{p}/resultado/3.json"]
    assert {"evento": "leitura_falhou", "protocolo": p, "pagina": 1, "motivo": "resposta_fora_do_esquema",
            "campo": CAMPO_FORA_DO_ESQUEMA[caso]} in linhas
    assert leitura_falsa.conferencias[0][0] == VAZIO  # a página que falhou não tem cabeçalho guardado


def test_resposta_que_nao_e_json_falha(iniciar_comandante, caixa_falsa, leitura_falsa, laudos):
    c = iniciar_comandante(leitura_simultaneos=1)
    leitura_falsa.comportamentos.append("nao_json")
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    assert c.estados_das_paginas(p) == {1: "falhou"} and c.resultado(p, 1) is None
    assert c.guarda.listar(f"leituras/{p}/resultado/") == []


@pytest.mark.parametrize("estrago,campo", [("exame_fora", "itens[0].exame_id"),
                                           ("unidade_diferente", "itens[0].unidade_padrao"),
                                           ("versao_do_catalogo", "versoes.catalogo")])
def test_fora_do_catalogo_nao_e_guardado(iniciar_comandante, caixa_falsa, leitura_falsa, laudos, monkeypatch,
                                         estrago, campo):
    # R27: a página que passa no esquema mas não no catálogo vira falhou, antes de guardar.
    original = falsos.pagina_pronta

    def estragada():
        pagina = original()
        if estrago == "exame_fora":
            pagina["itens"][0]["exame_id"] = "exame_que_nao_existe"
        elif estrago == "unidade_diferente":
            pagina["itens"][0]["unidade_padrao"] = "mmol/L"
        else:
            pagina["versoes"]["catalogo"] = "9.9.9"
        return pagina

    monkeypatch.setattr(falsos, "pagina_pronta", estragada)
    linhas: list[dict] = []
    c = iniciar_comandante(registrar=linhas.append)
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    assert c.estados_das_paginas(p) == {1: "falhou"} and c.resultado(p, 1) is None
    assert c.guarda.listar(f"leituras/{p}/resultado/") == []
    assert {"evento": "leitura_falhou", "protocolo": p, "pagina": 1, "motivo": "resposta_fora_do_esquema",
            "campo": campo} in linhas


def test_resultado_guardado_inteiro_e_em_ascii(comandante_iniciado, caixa_falsa, leitura_falsa, laudos, monkeypatch):
    original = falsos.pagina_pronta

    def com_acento():
        pagina = original()
        pagina["cabecalho"]["laboratorio"] = "Laborat" + chr(0xF3) + "rio Fict" + chr(0xED) + "cio"
        pagina["descartados"][0]["impresso"]["exame"] = "BIOQU" + chr(0xCD) + "MICA"
        return pagina

    monkeypatch.setattr(falsos, "pagina_pronta", com_acento)
    c = comandante_iniciado
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    guardado = c.guarda.ler(f"leituras/{p}/resultado/1.json")
    assert guardado.isascii()
    assert c.resultado(p, 1) == json.loads(guardado) == com_acento()  # a resposta inteira, com os impressos crus
    assert c.conferido(p)["laboratorio"] == com_acento()["cabecalho"]["laboratorio"]
    assert c.guarda.ler(f"leituras/{p}/documento.json").isascii()


def test_quadro_recusado_pela_leitura(iniciar_comandante, caixa_falsa, leitura_falsa, laudos):
    linhas: list[dict] = []
    c = iniciar_comandante(registrar=linhas.append)
    leitura_falsa.comportamentos.append("quadro_recusado")
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    assert c.estados_das_paginas(p) == {1: "falhou"} and c.resultado(p, 1) is None
    assert any(l.get("evento") == "leitura_falhou" and l.get("motivo") == "quadro_recusado_pela_leitura"
               for l in linhas)


@pytest.mark.parametrize("cortes,estado", [(2, "pronta"), (3, "falhou")])
def test_falha_de_transporte_tenta_de_novo(iniciar_comandante, caixa_falsa, leitura_falsa, laudos, cortes, estado):
    c = iniciar_comandante()
    leitura_falsa.comportamentos += ["corta"] * cortes
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    assert c.estados_das_paginas(p) == {1: estado}
    assert len(leitura_falsa.quadros_recebidos) == min(cortes + 1, c.lim.leitura_tentativas_por_pagina)


def test_teto_de_leitura(iniciar_comandante, caixa_falsa, leitura_falsa, laudos):
    c = iniciar_comandante(leitura_simultaneos=4)
    for laudo in laudos[:2]:
        caixa_falsa.paginas_por_sha[sha(laudo)] = 6
    leitura_falsa.comportamentos += ["segura"] * 12
    try:
        ps = [c.receber(io.BytesIO(laudo), len(laudo), "conta-a") for laudo in laudos[:2]]
        esperar_que(lambda: leitura_falsa.em_curso == 4, o_que="quatro páginas na leitura")
        time.sleep(0.3)  # várias rodadas do despachante com o teto cheio
        assert leitura_falsa.maximo_simultaneo == 4 and leitura_falsa.em_curso == 4
    finally:
        leitura_falsa.liberar.set()
    for p in ps:
        esperar(c, p, "pronto")
    assert leitura_falsa.maximo_simultaneo == 4 and len(leitura_falsa.quadros_recebidos) == 12


def test_conferencia_com_paginas_que_falharam(iniciar_comandante, caixa_falsa, leitura_falsa, laudos):
    c = iniciar_comandante(leitura_simultaneos=1)
    leitura_falsa.comportamentos += ["pronta", "quadro_recusado", "falhou"]
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    assert c.estados_das_paginas(p) == {1: "pronta", 2: "falhou", 3: "falhou"}
    assert c.resultado(p, 2) is None and c.resultado(p, 3)["estado"] == "falhou"
    assert leitura_falsa.conferencias == [[pagina_pronta()["cabecalho"], VAZIO, VAZIO]]
    assert c.conferido(p) == documento_conferido(leitura_falsa.conferencias[0])


@pytest.mark.parametrize("comportamentos", [["fora_do_esquema"] * 3, ["corta", "fora_do_esquema", "corta"]])
def test_conferencia_invalida_tres_vezes(iniciar_comandante, leitura_falsa, laudos, comportamentos):
    linhas: list[dict] = []
    c = iniciar_comandante(registrar=linhas.append)
    leitura_falsa.comportamentos_conferencia += comportamentos
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    assert len(leitura_falsa.conferencias) == 3
    assert c.conferido(p) == {"laboratorio": None, "paciente": None, "data_liberacao": None,
                              "data_coleta": {"valor": None, "situacao": "confirmar", "motivos": ["data_invalida"],
                                              "ajustes": []}}
    assert sum(1 for l in linhas if l.get("evento") == "conferencia_falhou") == 3


def test_conferencia_ocupada_nao_conta_como_invalida(iniciar_comandante, leitura_falsa, laudos):
    c = iniciar_comandante(espera_fila_cheia_s=0.05)
    leitura_falsa.comportamentos_conferencia += ["fora_do_esquema", "fila_cheia", "fora_do_esquema", "fora_do_ar",
                                                 "valida"]
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    assert c.conferido(p) == documento_conferido(leitura_falsa.conferencias[-1])
    assert c.conferido(p)["paciente"] == pagina_pronta()["cabecalho"]["paciente"]


def test_cota_de_paginas_concorrente(iniciar_comandante, caixa_falsa, laudos):
    c = iniciar_comandante(paginas_por_dia=4)
    for laudo in laudos[:2]:
        caixa_falsa.paginas_por_sha[sha(laudo)] = 3
    barreira = threading.Barrier(2)
    protocolos: list[str] = []

    def enviar(laudo: bytes) -> None:
        barreira.wait(5)
        protocolos.append(c.receber(io.BytesIO(laudo), len(laudo), "conta-a"))

    linhas = [threading.Thread(target=enviar, args=(laudo,)) for laudo in laudos[:2]]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join(10)
    assert len(protocolos) == 2
    esperar_que(lambda: all(terminado(c, p) for p in protocolos), o_que="os dois terminarem")
    finais = sorted((c.estado_publico(p), c.documento(p).recusa) for p in protocolos)
    assert finais == [("pronto", None), ("recusado", "limite_diario")]
    recusado = next(p for p in protocolos if c.documento(p).recusa)
    assert c.guarda.listar(f"leituras/{recusado}/") == [] and not c.guarda.existe(c.documento(recusado).nome_original)


def test_recusa_da_caixa_nao_consome_paginas(iniciar_comandante, caixa_falsa, laudos):
    # Decisão do coordenador (opção B): só documento aberto conta páginas.
    c = iniciar_comandante(paginas_por_dia=3)
    for laudo in laudos[:3]:
        caixa_falsa.paginas_por_sha[sha(laudo)] = 3
    caixa_falsa.comportamentos += ["recusa:senha_de_abertura", "quadro:sobra"]
    p1 = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p1, "recusado")
    p2 = c.receber(io.BytesIO(laudos[1]), len(laudos[1]), "conta-a")
    esperar(c, p2, "recusado")
    assert [c.documento(p).recusa for p in (p1, p2)] == ["senha_de_abertura", "nao_abriu"]
    p3 = c.receber(io.BytesIO(laudos[2]), len(laudos[2]), "conta-a")
    esperar(c, p3, "pronto")  # as 3 páginas do dia ainda estavam livres
    p4 = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p4, "recusado")
    assert c.documento(p4).recusa == "limite_diario"


def test_limite_diario_de_paginas_apaga_o_que_montou(iniciar_comandante, caixa_falsa, laudos):
    c = iniciar_comandante(paginas_por_dia=2)
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "recusado")
    doc = c.documento(p)
    assert doc.recusa == "limite_diario" and doc.paginas is None
    assert c.guarda.listar(f"leituras/{p}/") == [] and not c.guarda.existe(doc.nome_original)
    assert c.cotas.falhas_seguidas("conta-a") == 0  # limite_diario não é falha


def test_registros_sem_conteudo(novo_comandante, caixa_falsa, leitura_falsa, laudos, codigo, capfd):
    # O comandante, com o registro de verdade na saída de erros, sobe e para dentro da própria chamada do teste:
    # se ele subisse no preparo, a primeira linha de saúde podia sair na troca de captura entre o preparo e a
    # chamada, solta na saída do pytest.
    c = novo_comandante()
    c.retomar()
    c.iniciar()
    try:
        caixa_falsa.paginas_por_sha[sha(laudos[0])] = 2
        leitura_falsa.comportamentos += ["pronta", "fora_do_esquema:chave_a_mais"]
        p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
        esperar(c, p, "pronto")
    finally:
        c.parar(esperar_s=5)
    saida = capfd.readouterr().err
    for proibido in ("Zyxw", "QWJZ", "987,654", "987.654", "conta-a", codigo, "originais/", "Laboratorio"):
        assert proibido not in saida, proibido
    linhas = [json.loads(linha) for linha in saida.splitlines()]
    assert linhas and all(isinstance(linha, dict) and linha.get("evento") in registro.EVENTOS for linha in linhas)
    for linha in linhas:
        assert json.dumps(linha, separators=(",", ":"), ensure_ascii=True) == registro.linha(linha)
        for chave, valor in linha.items():
            if isinstance(valor, str) and chave != "protocolo":
                assert "987" not in valor
    # Uma linha por evento do diário.
    do_diario = collections.Counter(tipos(c, p))
    registrados = collections.Counter(linha["evento"] for linha in linhas if linha.get("protocolo") == p
                                      and linha["evento"] in do_diario)
    assert registrados == do_diario


# A mais.

def test_passo_conta_os_trabalhos(novo_comandante, caixa_falsa, leitura_falsa, laudos):
    c = novo_comandante()
    c.retomar()
    try:
        caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
        p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
        assert c.passo() == 1  # abrir
        esperar(c, p, "aguardando_leitura")
        esperar_que(lambda: c.modelo_carregado and c.catalogo_conhecido is not None, o_que="leitura pronta")
        assert c.passo() == 3  # as três páginas
        esperar_que(lambda: len(c.documento(p).lidas) == 3, o_que="páginas lidas")
        assert c.passo() == 1  # a conferência
        esperar(c, p, "pronto")
        assert c.passo() == 0
    finally:
        c.parar(esperar_s=2)
    assert c.passo() == 0  # parado não começa nada


def test_interface_da_parte_2(comandante):
    assert list(inspect.signature(Comandante.parar).parameters) == ["self", "esperar_s"]
    assert inspect.signature(Comandante.parar).parameters["esperar_s"].default == 5.0
    for nome, parametros in {"retomar": ["self"], "iniciar": ["self"], "passo": ["self"],
                             "estado_publico": ["self", "protocolo"], "estados_das_paginas": ["self", "protocolo"],
                             "png": ["self", "protocolo", "numero"], "copia_limpa": ["self", "protocolo"],
                             "resultado": ["self", "protocolo", "numero"], "conferido": ["self", "protocolo"]}.items():
        assert list(inspect.signature(getattr(Comandante, nome)).parameters) == parametros, nome
    assert comandante.caixa_disponivel is False and comandante.leitura_disponivel is False
    assert comandante.modelo_carregado is False
    assert comandante.versao_caixa_conhecida is None and comandante.versao_leitura_conhecida is None


def test_consultas_de_protocolo_desconhecido(comandante):
    import uuid

    desconhecido = str(uuid.uuid4())
    for consulta in (comandante.estado_publico, comandante.estados_das_paginas):
        with pytest.raises(KeyError):
            consulta(desconhecido)
    assert comandante.png(desconhecido, 1) is None and comandante.copia_limpa(desconhecido) is None
    assert comandante.resultado(desconhecido, 1) is None and comandante.conferido(desconhecido) is None
    assert comandante.png("../originais", 1) is None


# Adendo da revisão: a reserva das páginas e os erros que se repetem (R33).

class Relogio:
    """Relógio que o teste acerta à mão, sempre com fuso."""

    def __init__(self, instante: datetime):
        self.instante = instante

    def __call__(self) -> datetime:
        return self.instante


def _meio_dia(dia: int) -> datetime:
    return datetime(2026, 11, dia, 15, 0, tzinfo=timezone.utc)  # 12h em UTC-3


def test_dia_velho_demais_na_reserva_adia(iniciar_comandante, caixa_falsa, laudos):
    # O relógio volta mais de um dia: a cota não sabe mais o dia (falha fechado) e a reserva das páginas dá
    # falso. Como na porta (Ocupado("dia_fora_da_cota")), isso não é limite_diario: o documento espera.
    relogio = Relogio(_meio_dia(22))
    c = iniciar_comandante(relogio=relogio)
    caixa_falsa.desligar()
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    relogio.instante = _meio_dia(23)
    c.receber(io.BytesIO(b"GIF89a" + bytes(32)), 38, "conta-a")  # a conta passa a ter os dias 22 e 23
    relogio.instante = _meio_dia(21)
    caixa_falsa.ligar()
    esperar_que(lambda: len(caixa_falsa.pedidos) >= 2, prazo_s=30, o_que="duas tentativas de abrir")
    assert c.documento(p).recusa is None and c.documento(p).paginas is None
    relogio.instante = _meio_dia(23)
    esperar(c, p, "pronto", prazo_s=30)
    assert c.cotas._uso["conta-a"]["2026-11-23"][1] == 1  # as páginas contaram uma vez, no dia de agora


@pytest.mark.parametrize("onde", ["depois_de_gravar", "antes_de_gravar"])
def test_aberto_que_falha_nao_reserva_de_novo(iniciar_comandante, caixa_falsa, laudos, monkeypatch, onde):
    # A gravação do `aberto` levanta: depois do link (o evento entrou) ou antes (não entrou). Nos dois casos
    # as páginas contam uma vez só, e o documento aberto zera as falhas seguidas.
    c = iniciar_comandante()
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    c.receber(io.BytesIO(b"GIF89a" + bytes(32)), 38, "conta-a")
    assert c.cotas.falhas_seguidas("conta-a") == 1
    acrescentar = c.diario.acrescentar
    falhou: list[str] = []

    def aberto_que_falha(protocolo, tipo, dados, quando):
        if tipo == "aberto" and not falhou:
            falhou.append(tipo)
            if onde == "depois_de_gravar":
                acrescentar(protocolo, tipo, dados, quando)
            raise OSError(5, "falha ao sincronizar")
        return acrescentar(protocolo, tipo, dados, quando)

    monkeypatch.setattr(c.diario, "acrescentar", aberto_que_falha)
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto", prazo_s=30)
    assert falhou == ["aberto"] and tipos(c, p).count("aberto") == 1
    dia = c.documento(p).dia
    assert c.cotas._uso["conta-a"][dia][1] == 3
    assert c.cotas.falhas_seguidas("conta-a") == 0


@pytest.mark.parametrize("origem", ["quadro_corrompido", "quadro_sumido", "leitura_quebrada"])
def test_erro_repetido_na_leitura_falha_a_pagina(iniciar_comandante, caixa_falsa, leitura_falsa, laudos, monkeypatch,
                                                 tmp_path, origem):
    # R33 e R36: a página que dá 5 vezes seguidas um erro do próprio documento (o quadro guardado não decifra)
    # ou vindo da leitura vira `falhou` (o estado terminal de falha da leitura).
    linhas: list[dict] = []
    c = iniciar_comandante(registrar=linhas.append)
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    leitura_falsa.desligar()
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "aguardando_leitura")
    chamadas: list[int] = []
    if origem == "quadro_corrompido":
        arquivo = tmp_path / "guarda" / "objetos" / "leituras" / p / "quadros" / "1"
        bruto = bytearray(arquivo.read_bytes())
        bruto[-1] ^= 0x01
        arquivo.write_bytes(bytes(bruto))
    elif origem == "quadro_sumido":
        assert c.guarda.apagar(f"leituras/{p}/quadros/1")  # um objeto do documento sumiu da guarda
    else:
        ler_pagina = c.leitura.ler_pagina

        def ler_que_quebra(quadro):
            if ler_cabecalho(quadro).pagina == 1:
                chamadas.append(1)
                raise RuntimeError("a leitura respondeu o que ninguém espera")
            return ler_pagina(quadro)

        monkeypatch.setattr(c.leitura, "ler_pagina", ler_que_quebra)
    leitura_falsa.ligar()
    esperar(c, p, "pronto", prazo_s=30)
    assert c.estados_das_paginas(p) == {1: "falhou", 2: "pronta", 3: "pronta"} and c.resultado(p, 1) is None
    assert sum(1 for l in linhas if l.get("evento") == "erro_interno" and l.get("protocolo") == p) == 5
    primeiro = caixa_falsa.quadros_enviados(p)[0]
    assert primeiro not in leitura_falsa.quadros_recebidos  # o quadro 1 nunca chegou à leitura
    assert len(chamadas) == (5 if origem == "leitura_quebrada" else 0)


def test_erro_repetido_na_conferencia_fecha_sem_conferencia(iniciar_comandante, laudos, monkeypatch):
    # R33 também na conferência, que é parte do `lendo`: depois de 5 erros seguidos vindos da leitura, o
    # documento sem conferência do plano (data a confirmar), nunca preso em `lendo`.
    c = iniciar_comandante()
    chamadas: list[int] = []

    def conferir_que_falha(cabecalhos):
        chamadas.append(1)
        raise RuntimeError("a leitura respondeu o que ninguém espera")

    monkeypatch.setattr(c.leitura, "conferir_documento", conferir_que_falha)
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto", prazo_s=30)
    assert len(chamadas) == 5
    assert c.conferido(p)["data_coleta"] == {"valor": None, "situacao": "confirmar", "motivos": ["data_invalida"],
                                             "ajustes": []}
