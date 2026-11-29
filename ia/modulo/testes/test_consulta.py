"""Tarefa 10 do módulo: a consulta, /versao e /saude no formato do contrato (seções 8.3 e 8.4; R22, R25, R37).

Parte pelo serviço de pé (caixa falsa e leitura falsa), parte por documentos montados direto no diário de
um comandante parado, para os casos que os falsos não produzem. Cada consulta vista passa por
validar_consulta, que é a régua. Só dado fictício.
"""
from __future__ import annotations

import pytest

pytest.importorskip("cryptography", reason="requer cryptography")

import json  # noqa: E402
import secrets  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import uuid  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

from ia.contrato.conformidade import mudancas_proibidas  # noqa: E402
from ia.contrato.esquema import validar_consulta, validar_saude, validar_versao  # noqa: E402
from ia.contrato.impresso import impresso_para_contrato  # noqa: E402
from ia.modulo import VERSAO, consulta  # noqa: E402
from ia.modulo.comandante import _em_json, _nome_do_documento, _nome_do_resultado  # noqa: E402
from ia.modulo.estado import _TRAVAS_POR_GUARDA  # noqa: E402
from ia.modulo.testes.conftest import esperar_que  # noqa: E402
from ia.modulo.testes.falsos import VERSAO_DA_CAIXA_FALSA, documento_conferido, pagina_falhou, pagina_pronta  # noqa: E402
from ia.modulo.testes.test_servico import (consultar, enviar, esperar_consulta, modulo_de_pe,  # noqa: E402,F401
                                           sha, subir_modulo)

CHAVES_DO_ITEM = {"ordem", "impresso", "exame_id", "valor", "unidade", "valor_padrao", "unidade_padrao", "situacao",
                  "motivos", "ajustes"}
CHAVES_DO_IMPRESSO = {"exame", "valor", "unidade", "referencia"}
AGORA = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)
VERSAO_DA_CAIXA = "0123456789abcdef"


class Observador:
    """Consulta pelo serviço a cada 0,01 s numa linha à parte e guarda cada consulta (já validada)."""

    def __init__(self, m, p: str):
        self.m, self.p = m, p
        self.vistas: list[dict] = []
        self.erros: list[str] = []
        self._fim = threading.Event()
        self._linha = threading.Thread(target=self._olhar, daemon=True)
        self._linha.start()

    def _olhar(self) -> None:
        while not self._fim.is_set():
            try:
                vista = consultar(self.m, self.p)
            except Exception as erro:  # noqa: BLE001 - vira falha no parar()
                self.erros.append(f"{type(erro).__name__}: {erro}")
                return
            self.vistas.append(vista)
            if vista["estado"] in ("pronto", "recusado"):
                return
            time.sleep(0.01)

    def parar(self, prazo_s: float = 15) -> list[dict]:
        self._linha.join(prazo_s)
        self._fim.set()
        self._linha.join(2)
        assert self.erros == []
        for anterior, atual in zip(self.vistas, self.vistas[1:]):
            assert mudancas_proibidas(anterior, atual) == []
        return self.vistas


def estados(vistas: list[dict]) -> list[str]:
    vistos: list[str] = []
    for vista in vistas:
        if not vistos or vistos[-1] != vista["estado"]:
            vistos.append(vista["estado"])
    return vistos


def documento_artificial(c, *, paginas=None, enviadas=(), lidas=(), conferido=None, pronto=False, recusa=None,
                         abrindo=False, com_original=True) -> str:
    """Um envio montado direto no diário e na guarda de um comandante parado. `lidas`: pares (n, resultado),
    com resultado None para página que falhou sem resultado guardado."""
    p = str(uuid.uuid4())
    nome = resumo = None
    if com_original:
        nome, resumo = "originais/" + secrets.token_hex(16), "0" * 64
        c.guarda.gravar(nome, b"%PDF-ficticio")
    c.diario.acrescentar(p, "recebido", {"conta": "conta-a", "dia": "2026-11-23", "tamanho": 13, "sha256": resumo,
                                         "nome_original": nome}, AGORA)
    if abrindo:
        c.diario.acrescentar(p, "abrindo", {}, AGORA)
    if recusa is not None:
        c.diario.acrescentar(p, "recusado", {"motivo": recusa}, AGORA)
        return p
    if paginas is not None:
        c.diario.acrescentar(p, "aberto", {"paginas": paginas, "versao_caixa": VERSAO_DA_CAIXA,
                                           "isolamento": "microvm", "quadros_sha256": "0" * 64}, AGORA)
    for n in enviadas:
        c.diario.acrescentar(p, "pagina_enviada", {"numero": n}, AGORA)
    for n, resultado in lidas:
        if resultado is not None:
            c.guarda.gravar(_nome_do_resultado(p, n), _em_json(resultado))
        c.diario.acrescentar(p, "pagina_lida", {"numero": n, "estado": "falhou" if resultado is None
                                                else resultado["estado"]}, AGORA)
    if conferido is not None:
        c.guarda.gravar(_nome_do_documento(p), _em_json(conferido))
        c.diario.acrescentar(p, "documento_conferido", {}, AGORA)
        if pronto:
            c.diario.acrescentar(p, "pronto", {}, AGORA)
    return p


def montar_e_validar(c, p: str) -> dict:
    resposta = consulta.montar_consulta(c, p)
    assert resposta is not None
    validar_consulta(resposta)
    json.dumps(resposta, ensure_ascii=False, allow_nan=False).encode("utf-8")  # sai em JSON UTF-8 de verdade
    return resposta


# O `impresso` (R22: a regra é ia.contrato.impresso; aqui, os casos do plano).

@pytest.mark.parametrize("cru, esperado", [
    ({"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL", "referencia": "11,5 a 15,5"},
     {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL", "referencia": "11,5 a 15,5"}),
    ({"exame": "Glicose", "valor": 79, "unidade": "mg/dL", "referencia": None},
     {"exame": "Glicose", "valor": "79", "unidade": "mg/dL", "referencia": None}),
    ({"exame": "Glicose", "valor": "79", "unidade": "mg/dL", "referencia": None, "lido": "Zyxw"},
     {"exame": "Glicose", "valor": "79", "unidade": "mg/dL", "referencia": None}),
    (["Glicose", "79", "mg/dL", "70 a 99"], {"exame": "Glicose", "valor": "79", "unidade": "mg/dL",
                                             "referencia": "70 a 99"}),
    ("Glicose 79 mg/dL", dict.fromkeys(CHAVES_DO_IMPRESSO)),
    (True, dict.fromkeys(CHAVES_DO_IMPRESSO)),
    ({"exame": "Glicose", "valor": {"numero": 79}, "unidade": "mg/dL", "referencia": None},
     {"exame": "Glicose", "valor": None, "unidade": "mg/dL", "referencia": None}),
])
def test_projetar_impresso(cru, esperado):
    assert impresso_para_contrato(cru) == esperado


# Pelo serviço de pé.

def test_consulta_so_mostra_itens(modulo_de_pe, leitura_falsa, laudos):
    m = modulo_de_pe
    p = enviar(m, laudos[0])
    c = esperar_consulta(m, p, "pronto")
    assert set(c) == {"protocolo", "estado", "versoes", "documento", "paginas"}
    pagina = c["paginas"][0]
    assert set(pagina) == {"numero", "estado", "imagem", "endireitada", "itens"}
    assert all(set(i["impresso"]) == CHAVES_DO_IMPRESSO for i in pagina["itens"])
    assert all(set(i) == CHAVES_DO_ITEM for i in pagina["itens"])
    # O impresso guardado continua cru; a consulta mostra o do contrato, pela regra única (R22).
    cru = m.comandante.resultado(p, 1)
    assert [i["impresso"] for i in pagina["itens"]] == [impresso_para_contrato(i["impresso"]) for i in cru["itens"]]
    assert [{k: v for k, v in i.items() if k != "impresso"} for i in pagina["itens"]] == [
        {k: v for k, v in i.items() if k != "impresso"} for i in cru["itens"]]
    texto = json.dumps(c, ensure_ascii=False)
    for fora in ("descartados", "BIOQUIMICA", "titulo_de_secao", "tempos", "endireitar", "cabecalho",
                 "data_normalizada"):
        assert fora not in texto, fora
    # Documento em pronto: cabeçalho da conferência, data da coleta sem os ajustes.
    conferido = documento_conferido(leitura_falsa.conferencias[0])
    assert c["documento"] == {"paginas": 1, "copia_limpa": f"/leituras/{p}/copia-limpa.pdf",
                              "laboratorio": conferido["laboratorio"], "paciente": conferido["paciente"],
                              "data_coleta": {k: conferido["data_coleta"][k] for k in ("valor", "situacao", "motivos")},
                              "data_liberacao": conferido["data_liberacao"]}
    assert c["versoes"] == {"modulo": VERSAO, "imagem_da_caixa": VERSAO_DA_CAIXA_FALSA, "isolamento": "microvm",
                            "leitura": "0.1.0", "modelo": "Qwen/Qwen3.5-4B", "servidor_do_modelo": "vLLM 0.11.0",
                            "pedido": "3", "regras": "2", "catalogo": "0.1.0"}


def test_estados_com_caixa_e_leitura_seguras(modulo_de_pe, caixa_falsa, leitura_falsa, laudos):
    m = modulo_de_pe
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 2
    caixa_falsa.comportamentos.append("segura")
    leitura_falsa.comportamentos += ["segura", "segura"]
    p = enviar(m, laudos[0])
    observador = Observador(m, p)
    abrindo = esperar_consulta(m, p, "abrindo")
    assert set(abrindo) == {"protocolo", "estado", "versoes"} and abrindo["versoes"] == {"modulo": VERSAO}
    caixa_falsa.liberar.set()
    esperar_que(lambda: [pg["estado"] for pg in consultar(m, p).get("paginas", [])] == ["lendo", "lendo"],
                prazo_s=10, o_que="as duas páginas na leitura")
    lendo = consultar(m, p)
    assert lendo["estado"] == "lendo" and set(lendo["documento"]) == {"paginas", "copia_limpa"}
    assert all(pg["itens"] == [] and pg["endireitada"] is False for pg in lendo["paginas"])
    # Nenhuma página lida ainda: as versões da leitura vêm da versão conhecida dela.
    assert lendo["versoes"]["leitura"] == "0.1.0" and lendo["versoes"]["servidor_do_modelo"] == "vLLM 0.11.0"
    leitura_falsa.liberar.set()
    vistas = observador.parar()
    assert estados(vistas)[0] in ("recebido", "abrindo") and estados(vistas)[-1] == "pronto"
    assert "abrindo" in estados(vistas) and "lendo" in estados(vistas)


def test_estados_com_caixa_e_leitura_desligadas(subir_modulo, caixa_falsa, leitura_falsa, laudos):
    caixa_falsa.desligar()
    leitura_falsa.desligar()
    m = subir_modulo()
    p = enviar(m, laudos[0])
    observador = Observador(m, p)
    time.sleep(0.3)
    recebido = consultar(m, p)
    assert recebido == {"protocolo": p, "estado": "recebido", "versoes": {"modulo": VERSAO}}
    caixa_falsa.ligar()
    aguardando = esperar_consulta(m, p, "aguardando_leitura")
    assert aguardando["versoes"] == {"modulo": VERSAO, "imagem_da_caixa": VERSAO_DA_CAIXA_FALSA,
                                     "isolamento": "microvm"}
    assert aguardando["documento"] == {"paginas": 1, "copia_limpa": f"/leituras/{p}/copia-limpa.pdf"}
    assert aguardando["paginas"] == [{"numero": 1, "estado": "aguardando", "imagem": f"/leituras/{p}/paginas/1.png",
                                      "endireitada": False, "itens": []}]
    leitura_falsa.ligar()
    vistas = observador.parar()
    assert estados(vistas)[:2] == ["recebido", "abrindo"] or estados(vistas)[:2] == ["recebido", "aguardando_leitura"]
    assert estados(vistas)[-1] == "pronto" and "aguardando_leitura" in estados(vistas)


def test_estados_das_recusas(modulo_de_pe, caixa_falsa, laudos):
    m = modulo_de_pe
    esperar_que(lambda: m.comandante.versao_caixa_conhecida is not None, prazo_s=10, o_que="a versão da caixa")
    # Recusas da porta: sem nada da caixa nas versões.
    for corpo, recusa in ((b"GIF89a" + secrets.token_bytes(64), "tipo_nao_aceito"),
                          (b"%PDF-1.7\n" + secrets.token_bytes(64), "fora_da_lista_de_ficticios")):
        p = enviar(m, corpo)
        final = consultar(m, p)
        assert final == {"protocolo": p, "estado": "recusado", "recusa": recusa, "versoes": {"modulo": VERSAO}}
    # Recusas da caixa: com a versão conhecida da caixa e o isolamento.
    for comportamento, recusa in (("recusa:senha_de_abertura", "senha_de_abertura"),
                                  ("recusa:tipo_nao_aceito", "tipo_nao_aceito"),
                                  ("quadro:lado_6000", "pagina_grande_demais")):
        caixa_falsa.comportamentos.append(comportamento)
        p = enviar(m, laudos[0])
        observador = Observador(m, p)
        vistas = observador.parar()
        final = vistas[-1]
        assert final["estado"] == "recusado" and final["recusa"] == recusa
        assert final["versoes"] == {"modulo": VERSAO, "imagem_da_caixa": VERSAO_DA_CAIXA_FALSA,
                                    "isolamento": "microvm"}
        assert "documento" not in final and "paginas" not in final
        assert set(estados(vistas)) <= {"recebido", "abrindo", "recusado"}


# Por documentos montados no diário (comandante parado).

def test_protocolo_desconhecido_sem_trava(comandante):
    c = comandante
    for p in (str(uuid.uuid4()), "qualquer", "", None, str(uuid.uuid4()).upper()):
        assert consulta.montar_consulta(c, p) is None
        assert consulta.protocolo_conhecido(c, p) is False
    assert _TRAVAS_POR_GUARDA.get(c.guarda, {}) == {}
    assert c.guarda.listar("eventos/") == []


def test_recebido_abrindo_e_recusas(comandante):
    c = comandante
    p = documento_artificial(c)
    assert montar_e_validar(c, p) == {"protocolo": p, "estado": "recebido", "versoes": {"modulo": VERSAO}}
    p = documento_artificial(c, abrindo=True)
    assert montar_e_validar(c, p)["estado"] == "abrindo"
    # R30: a retomada recusa com nao_abriu sem que a caixa tenha atendido; a versão dela nunca foi vista.
    p = documento_artificial(c, recusa="nao_abriu", com_original=False)
    assert montar_e_validar(c, p)["versoes"] == {"modulo": VERSAO, "imagem_da_caixa": "desconhecida",
                                                 "isolamento": "microvm"}
    c.versao_caixa_conhecida = VERSAO_DA_CAIXA
    assert montar_e_validar(c, p)["versoes"]["imagem_da_caixa"] == VERSAO_DA_CAIXA
    # Recusa da lista de antes da caixa, mas vinda depois de a caixa atender (abrindo): leva a caixa também.
    p = documento_artificial(c, abrindo=True, recusa="tipo_nao_aceito")
    assert montar_e_validar(c, p)["versoes"] == {"modulo": VERSAO, "imagem_da_caixa": VERSAO_DA_CAIXA,
                                                 "isolamento": "microvm"}
    p = documento_artificial(c, recusa="limite_diario")
    assert montar_e_validar(c, p) == {"protocolo": p, "estado": "recusado", "recusa": "limite_diario",
                                      "versoes": {"modulo": VERSAO}}


def test_lendo_sem_nada_conhecido_vira_desconhecida(comandante):
    c = comandante
    p = documento_artificial(c, paginas=2, enviadas=[1])
    resposta = montar_e_validar(c, p)
    assert resposta["estado"] == "lendo"
    assert [pg["estado"] for pg in resposta["paginas"]] == ["lendo", "aguardando"]
    assert resposta["versoes"] == {"modulo": VERSAO, "imagem_da_caixa": VERSAO_DA_CAIXA, "isolamento": "microvm",
                                   "leitura": "desconhecida", "modelo": "desconhecida",
                                   "servidor_do_modelo": "desconhecida", "pedido": "desconhecida",
                                   "regras": "desconhecida", "catalogo": "desconhecida"}


def test_versoes_da_ultima_pagina_lida_e_servidor_nulo(comandante):
    c = comandante
    c.versao_leitura_conhecida = {"leitura": "0.0.9", "modelo": "outro",
                                  "servidor_do_modelo": {"programa": "vLLM", "versao": "0.10.0"},
                                  "pedido": {"versao": "1", "sha256": "0" * 64}, "regras": {"versao": "1"},
                                  "catalogo": {"versao": "0.0.1"}}
    segunda, primeira = pagina_pronta(), pagina_pronta()
    segunda["versoes"].update({"leitura": "0.2.0", "servidor_do_modelo": "vLLM 0.12.0"})
    primeira["versoes"].update({"leitura": "0.3.0", "servidor_do_modelo": None, "pedido": "4"})
    # A página 2 foi lida antes da 1: a última lida é a 1, com o servidor do modelo nulo.
    p = documento_artificial(c, paginas=2, enviadas=[1, 2], lidas=[(2, segunda), (1, primeira)])
    versoes = montar_e_validar(c, p)["versoes"]
    assert versoes["leitura"] == "0.3.0" and versoes["pedido"] == "4"
    assert "servidor_do_modelo" not in versoes
    # Sem página lida, a versão conhecida da leitura, com o servidor no formato "programa versão".
    p = documento_artificial(c, paginas=1, enviadas=[1])
    versoes = montar_e_validar(c, p)["versoes"]
    assert (versoes["leitura"], versoes["servidor_do_modelo"], versoes["pedido"], versoes["regras"],
            versoes["catalogo"]) == ("0.0.9", "vLLM 0.10.0", "1", "1", "0.0.1")
    c.versao_leitura_conhecida = {"leitura": "0.0.9", "modelo": "outro", "servidor_do_modelo": {"programa": "vLLM",
                                                                                               "versao": None}}
    versoes = montar_e_validar(c, p)["versoes"]
    assert "servidor_do_modelo" not in versoes and versoes["pedido"] == "desconhecida"


def test_paginas_falhou_lendo_e_pronto(comandante):
    c = comandante
    endireitada = pagina_falhou()
    endireitada["endireitada"] = True
    pronta = pagina_pronta()
    pronta["endireitada"] = True
    conferido = documento_conferido([pronta["cabecalho"]])
    lidas = [(1, pronta), (2, None), (3, endireitada)]
    # R25: todas as páginas terminadas e o documento conferido, mas sem o pronto: ainda lendo, sem data_coleta.
    p = documento_artificial(c, paginas=3, enviadas=[1, 2, 3], lidas=lidas, conferido=conferido)
    lendo = montar_e_validar(c, p)
    assert lendo["estado"] == "lendo" and set(lendo["documento"]) == {"paginas", "copia_limpa"}
    assert [(pg["estado"], pg["endireitada"], len(pg["itens"])) for pg in lendo["paginas"]] == [
        ("pronta", True, 2), ("falhou", False, 0), ("falhou", True, 0)]
    p = documento_artificial(c, paginas=3, enviadas=[1, 2, 3], lidas=lidas, conferido=conferido, pronto=True)
    final = montar_e_validar(c, p)
    assert final["estado"] == "pronto"
    assert final["documento"]["data_coleta"] == {"valor": "2026-03-14", "situacao": "aceitar", "motivos": []}
    assert final["documento"]["paciente"] == "Paciente Ficticia Zyxw"
    # O documento sem conferência do comandante (nulos e data a confirmar) também passa.
    sem = {"laboratorio": None, "paciente": None, "data_coleta": {"valor": None, "situacao": "confirmar",
                                                                  "motivos": ["data_invalida"], "ajustes": []},
           "data_liberacao": None}
    p = documento_artificial(c, paginas=1, enviadas=[1], lidas=[(1, None)], conferido=sem, pronto=True)
    assert montar_e_validar(c, p)["documento"]["data_coleta"] == {"valor": None, "situacao": "confirmar",
                                                                  "motivos": ["data_invalida"]}


def test_impresso_cru_vira_o_do_contrato_na_consulta(comandante):
    # Na leitura falsa o impresso cru já tem as quatro chaves em texto; aqui ele vem em lista, com número,
    # com faixa em várias linhas e com chave a mais, como o modelo às vezes devolve.
    c = comandante
    pagina = pagina_pronta()
    pagina["itens"][0]["impresso"] = ["Hemoglobina", 13.2, "g/dL", ["11,5 a 15,5", "12 a 16"]]
    pagina["itens"][1]["impresso"] = {"exame": "Glicose", "valor": 79, "lido": "Zyxw"}
    p = documento_artificial(c, paginas=1, enviadas=[1], lidas=[(1, pagina)])
    itens = montar_e_validar(c, p)["paginas"][0]["itens"]
    assert [i["impresso"] for i in itens] == [
        {"exame": "Hemoglobina", "valor": "13.2", "unidade": "g/dL", "referencia": "11,5 a 15,5\n12 a 16"},
        {"exame": "Glicose", "valor": "79", "unidade": None, "referencia": None}]
    assert "Zyxw" not in json.dumps(itens)
    # O resultado guardado continua cru.
    assert c.resultado(p, 1)["itens"][0]["impresso"] == pagina["itens"][0]["impresso"]


def test_resultado_corrompido_de_pagina_falhou_conta_como_ausente(comandante, tmp_path):
    from ia.modulo.guarda import ObjetoCorrompido

    c = comandante
    falhou = pagina_falhou()
    falhou["endireitada"] = True
    p = documento_artificial(c, paginas=2, enviadas=[1, 2], lidas=[(1, pagina_pronta()), (2, falhou)])
    pasta = tmp_path / "guarda" / "objetos" / "leituras" / p / "resultado"

    def estragar(nome: str) -> None:
        arquivo = pasta / nome
        dados = bytearray(arquivo.read_bytes())
        dados[-1] ^= 1
        arquivo.write_bytes(bytes(dados))

    # O resultado da página que falhou não decifra: a página segue como falhou, sem resultado, e a consulta vale.
    estragar("2.json")
    vista = montar_e_validar(c, p)
    assert vista["paginas"][1] == {"numero": 2, "estado": "falhou", "imagem": f"/leituras/{p}/paginas/2.png",
                                   "endireitada": False, "itens": []}
    # Na página pronta, continua erro (o serviço dá 500): nunca uma página pronta vazia.
    estragar("1.json")
    with pytest.raises(ObjetoCorrompido):
        consulta.montar_consulta(c, p)


def test_resultado_sumido_nao_vira_pagina_vazia(comandante):
    # Página pronta sem o resultado guardado: a consulta não inventa itens vazios (o serviço dá 500).
    c = comandante
    p = documento_artificial(c, paginas=1, enviadas=[1], lidas=[(1, pagina_pronta())])
    c.guarda.apagar(_nome_do_resultado(p, 1))
    with pytest.raises(FileNotFoundError):
        consulta.montar_consulta(c, p)


def test_montar_versao(comandante):
    c = comandante
    versao = consulta.montar_versao(c)
    validar_versao(versao)
    assert versao == {"modulo": VERSAO, "leitura": "desconhecida", "imagem_da_caixa": "desconhecida",
                      "isolamento": "microvm", "modelo": "desconhecida", "servidor_do_modelo": "desconhecida",
                      "pedido": "desconhecida", "regras": "desconhecida", "catalogo": "desconhecida"}
    c.versao_caixa_conhecida = VERSAO_DA_CAIXA
    c.versao_leitura_conhecida = {"leitura": "0.1.0", "modelo": "m", "servidor_do_modelo": {"programa": "vLLM",
                                                                                           "versao": None},
                                  "pedido": {"versao": "3"}, "regras": {"versao": "2"}, "catalogo": {"versao": ""}}
    versao = consulta.montar_versao(c)
    validar_versao(versao)
    assert versao["imagem_da_caixa"] == VERSAO_DA_CAIXA and "servidor_do_modelo" not in versao
    assert (versao["leitura"], versao["pedido"], versao["regras"], versao["catalogo"]) == ("0.1.0", "3", "2",
                                                                                         "desconhecida")


@pytest.mark.parametrize("caixa, leitura, modelo, erro", [
    (False, False, False, None), (True, False, True, None), (True, True, False, None), (True, True, True, None),
    (False, True, True, "guarda_falhou"), (True, True, True, "conexao_local"),
])
def test_montar_saude(comandante, caixa, leitura, modelo, erro):
    c = comandante
    c.caixa_disponivel, c.leitura_disponivel, c.modelo_carregado, c.erro_do_modulo = caixa, leitura, modelo, erro
    saude = consulta.montar_saude(c)
    validar_saude(saude)
    # R37: erro do próprio módulo aparece como módulo falso. Leitura falsa força o modelo falso.
    assert saude == {"modulo": erro is None, "caixa": caixa, "leitura": leitura,
                     "modelo_carregado": leitura and modelo}
