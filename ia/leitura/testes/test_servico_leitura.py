"""Leitura de uma página pelo serviço: do quadro ao modelo falso e de volta, com as conferências v2.

As rodadas de poc/testes/rodadas/ são só lidas. Toda página que o modelo falso devolve
é fictícia (ou é o "lido" já gravado de uma rodada com laudos sintéticos).
"""
from __future__ import annotations

import base64
import json
import secrets
import threading
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from ia.leitura import imagem, modelo, paridade, pos_modelo, registro, servico
from ia.leitura.pos_modelo import CAMPOS_CABECALHO, montar_pagina
from ia.leitura.reconstruir import reconstruir_lido
from ia.leitura.servico import Configuracao
from ia.leitura.testes.apoio import (CAT, POC, compor_cena, esperar, iniciar, pedir, pedir_completo, porta_fechada,
                                     quadro)
from ia.leitura.testes.modelo_falso import ModeloFalso

R340 = POC / "testes/rodadas/R-20261121-340/rodada.json"
PREFIXO_PNG = "data:image/png;base64,"

CHAVES = {"estado", "cabecalho", "endireitada", "itens", "descartados", "tempos", "versoes"}
CHAVES_TEMPOS = {"total_s", "preparo_s", "espera_s", "modelo_s", "primeiro_token_s", "conferencia_s", "tokens_entrada",
                 "tokens_saida", "raciocinio_caracteres", "imagem_largura", "imagem_altura", "imagem_bytes"}
CHAVES_VERSOES = {"leitura", "modelo", "servidor_do_modelo", "pedido", "regras", "catalogo", "endireitar"}

PAGINA_FICTICIA = json.dumps({
    "laboratorio": "Laboratório Fictício", "paciente": "Criança Fictícia 07", "data_coleta": "2026-11-02",
    "data_liberacao": "2026-11-03",
    "itens": [{"exame": "Glicose", "valor": "85", "unidade": "mg/dL", "referencia": "70 a 99 mg/dL"},
              {"exame": "Hemoglobina", "valor": "12,9", "unidade": "g/dL", "referencia": "11,5 a 15,5"},
              {"exame": "EXAME INVENTADO", "valor": "3", "unidade": "x", "referencia": None},
              "linha solta"],
}, ensure_ascii=False)

# Conteúdo fictício que nunca pode aparecer num registro.
PAGINA_SENSIVEL = json.dumps({
    "laboratorio": "Laboratório Fictício", "paciente": "Paciente Ficticia Zyxw", "data_coleta": "2026-11-02",
    "data_liberacao": "2026-11-03",
    "itens": [{"exame": "EXAME QWJZ", "valor": "987,654", "unidade": "mg/dL", "referencia": None},
              {"exame": "Glicose", "valor": "85", "unidade": "mg/dL", "referencia": "70 a 99 mg/dL"}],
}, ensure_ascii=False)
SENSIVEIS = ("Zyxw", "QWJZ", "987")


def imagem_recebida(fake, i: int = -1):
    """A imagem que o modelo falso recebeu (decodificada do data URL) e o tamanho do PNG."""
    url = fake.pedidos[i]["messages"][0]["content"][0]["image_url"]["url"]
    assert url.startswith(PREFIXO_PNG)
    png = base64.b64decode(url[len(PREFIXO_PNG):])
    bgr = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
    return bgr, len(png)


@pytest.fixture
def fake_em_ordem():
    paginas = json.loads(R340.read_text(encoding="utf-8"))["paginas"]
    fila = [json.dumps(p["lido"], ensure_ascii=False) for p in paginas]
    trava = threading.Lock()

    def responder(corpo):
        with trava:
            return fila.pop(0)

    with ModeloFalso(responder) as falso:
        falso.paginas = paginas
        yield falso


def test_replay_exato_da_rodada_340(fake_em_ordem):
    # Teste 2 de "Testes" no desenho: as mesmas situações e motivos que a rodada registrada.
    paginas = fake_em_ordem.paginas
    branca = quadro(1242, 1757)
    itens = descartados = aceitar = 0
    with iniciar(fake_em_ordem) as srv:
        for p in paginas:
            status, r = pedir(srv, "POST", "/ler-pagina", branca)
            assert status == 200 and r["estado"] == "pronta", p["pagina"]
            assert paridade.comparar(p["lido"], r, CAT) == [], p["pagina"]
            assert r["cabecalho"] == {k: p["lido"].get(k) for k in CAMPOS_CABECALHO}
            assert reconstruir_lido(r) == p["lido"]  # o lido sai inteiro da resposta, pelo HTTP
            direto = montar_pagina(p["lido"], CAT)
            assert (r["itens"], r["descartados"]) == (direto["itens"], direto["descartados"])
            assert r["endireitada"] is False
            itens += len(r["itens"])
            descartados += len(r["descartados"])
            aceitar += sum(i["situacao"] == "aceitar" for i in r["itens"])
    assert (itens, descartados, aceitar) == (356, 1, 331)
    assert len(fake_em_ordem.pedidos) == 24


def test_corpo_mandado_ao_modelo(monkeypatch):
    # O corpo é o de modelo.montar_corpo com o PNG da página: pedido v3, parâmetros da rodada.
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA) as fake, iniciar(fake) as srv:
        assert pedir(srv, "POST", "/ler-pagina", quadro(40, 30))[0] == 200
    corpo = fake.pedidos[0]
    b64 = corpo["messages"][0]["content"][0]["image_url"]["url"][len(PREFIXO_PNG):]
    assert corpo == modelo.montar_corpo("Qwen/Qwen3.5-4B", b64)


def test_resposta_tem_so_as_chaves_do_contrato(monkeypatch):
    # Não existe modo de teste: nenhuma variável de ambiente acrescenta "lido" ou outra chave.
    extras = {"LEITURA_MODO_TESTE": "1", "LEITURA_DEPURAR": "1", "LEITURA_LIDO": "1", "LEITURA_DEVOLVER_LIDO": "1",
              "LEITURA_BRUTO": "1", "LEITURA_TEXTO_DO_MODELO": "1"}
    for nome, valor in extras.items():
        monkeypatch.setenv(nome, valor)
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA) as fake:
        config = Configuracao.do_ambiente({**extras, "LEITURA_ENDERECO": "127.0.0.1",
                                           "LEITURA_PORTA": str(porta_fechada()), "LEITURA_URL_MODELO": fake.url,
                                           "LEITURA_CODIGO": secrets.token_hex(32)})
        with iniciar(config=config) as srv:
            for corpo in (PAGINA_FICTICIA, "isto não é json"):
                fake.responder = lambda c, corpo=corpo: corpo
                status, r = pedir(srv, "POST", "/ler-pagina", quadro(40, 30))
                assert status == 200
                assert set(r) == CHAVES
                assert set(r["tempos"]) == CHAVES_TEMPOS
                assert set(r["versoes"]) == CHAVES_VERSOES
                assert set(r["cabecalho"]) == set(CAMPOS_CABECALHO)


def test_tempos_e_versoes():
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA) as fake, iniciar(fake) as srv:
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(40, 30))
    assert status == 200 and r["estado"] == "pronta"
    assert r["versoes"] == {"leitura": "0.1.0", "modelo": "Qwen/Qwen3.5-4B", "servidor_do_modelo": "vLLM 0.34.0-falso",
                            "pedido": "3", "regras": "2", "catalogo": "0.1.0", "endireitar": "1"}
    t = r["tempos"]
    for chave in ("total_s", "preparo_s", "espera_s", "modelo_s", "primeiro_token_s", "conferencia_s"):
        assert isinstance(t[chave], (int, float)) and t[chave] >= 0, chave
    assert t["total_s"] >= t["modelo_s"]
    assert (t["tokens_entrada"], t["tokens_saida"], t["raciocinio_caracteres"]) == (2429, len(PAGINA_FICTICIA), 0)
    bgr, tamanho = imagem_recebida(fake)
    assert (t["imagem_largura"], t["imagem_altura"], t["imagem_bytes"]) == (40, 30, tamanho)
    for chave in ("tokens_entrada", "tokens_saida", "raciocinio_caracteres", "imagem_largura", "imagem_altura",
                  "imagem_bytes"):
        assert type(t[chave]) is int, chave


def test_itens_e_descartados_sao_os_de_montar_pagina():
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA) as fake, iniciar(fake) as srv:
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(40, 30))
    direto = montar_pagina(json.loads(PAGINA_FICTICIA), CAT)
    assert status == 200
    assert {k: r[k] for k in ("estado", "cabecalho", "itens", "descartados")} == direto
    assert r["descartados"][-1] == {"ordem": 4, "impresso": "linha solta", "motivos": ["entrada_nao_e_objeto"]}


FALHAS = [
    pytest.param("isto não é json", "resposta_nao_json", id="nao_json"),
    pytest.param("[]", "sem_itens", id="lista"),
    pytest.param('{"itens": "x"}', "sem_itens", id="itens_texto"),
    pytest.param(500, "http_500", id="http_500"),
    pytest.param("null", "sem_itens", id="null"),
    pytest.param('{"itens": [], "laboratorio": NaN}', "resposta_nao_json", id="nan"),
    pytest.param('{"itens": [{"exame": "Glicose", "valor": 1e400}]}', "resposta_nao_json", id="numero_infinito"),
    pytest.param('{"itens": []} sobra', "resposta_nao_json", id="sobra_depois_do_json"),
    pytest.param('{"itens": [], "paciente": "\\ud800"}', "pos_modelo", id="substituto_solto"),
    # Aninhamento acima do teto de profundidade de pos_modelo: nome próprio no registro.
    pytest.param('{"itens": [' + "[" * 700 + "]" * 700 + "]}", "profundidade_excedida", id="aninhamento_fundo"),
    pytest.param('{"itens": [' + "[" * 70 + "]" * 70 + "]}", "profundidade_excedida", id="aninhamento_70"),
    pytest.param('{"itens": [' + "[" * 100_000 + "]" * 100_000 + "]}", "resposta_nao_json", id="aninhamento_enorme"),
]


@pytest.mark.parametrize("resposta,falha", FALHAS)
def test_pagina_falhou(resposta, falha, capfd):
    capfd.readouterr()
    with ModeloFalso(lambda corpo: resposta) as fake, iniciar(fake) as srv:
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(4, 3))
    assert status == 200
    assert r["estado"] == "falhou" and r["itens"] == [] and r["descartados"] == []
    assert r["cabecalho"] == dict.fromkeys(CAMPOS_CABECALHO)
    assert set(r) == CHAVES
    erro = capfd.readouterr().err
    texto = json.dumps(r, ensure_ascii=False)
    assert "isto não é json" not in texto and "isto não é json" not in erro
    assert "não é json" not in erro and "isto n" not in erro
    linhas = [json.loads(l) for l in erro.splitlines()]
    assert len(linhas) == 1 and linhas[0]["estado"] == "falhou"
    assert linhas[0]["falha"] == falha  # a falha chegou ao registro: está no vocabulário dele


@pytest.mark.parametrize("excecao", [RuntimeError, RecursionError, ValueError, KeyError, TypeError])
def test_excecao_qualquer_de_montar_pagina_vira_falhou(monkeypatch, capfd, excecao):
    # Qualquer exceção de montar_pagina (não só ValueError) vira página falhou, sem derrubar o serviço.
    def explode(lido, catalogo):
        raise excecao("Paciente Ficticia Zyxw EXAME QWJZ 987,654")

    capfd.readouterr()
    with ModeloFalso(lambda corpo: PAGINA_SENSIVEL) as fake, iniciar(fake) as srv:
        monkeypatch.setattr(pos_modelo, "montar_pagina", explode)
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(4, 3))
        assert (status, r["estado"], r["itens"], r["descartados"]) == (200, "falhou", [], [])
        monkeypatch.undo()
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(4, 3))
        assert (status, r["estado"]) == (200, "pronta")
    erro = capfd.readouterr().err
    assert not any(s in erro for s in ("Zyxw", "QWJZ", "987,654", "Traceback"))
    linhas = [json.loads(l) for l in erro.splitlines()]
    assert [l.get("falha") for l in linhas] == ["pos_modelo", None]


def test_falha_no_preparo_vira_falhou_sem_chamar_o_modelo(monkeypatch, capfd):
    def explode(bgr):
        raise ValueError("o opencv não conseguiu montar o PNG")

    monkeypatch.setattr(imagem, "png_base64", explode)
    capfd.readouterr()
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA) as fake, iniciar(fake) as srv:
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(4, 3))
        assert (status, r["estado"], r["itens"]) == (200, "falhou", [])
        assert set(r) == CHAVES
        assert fake.pedidos == []
        assert srv.em_curso == 0
    linhas = [json.loads(l) for l in capfd.readouterr().err.splitlines()]
    assert linhas[0]["falha"] == "preparo"


SEM_MEMORIA = [
    pytest.param(imagem, "quadro_para_bgr", "/ler-pagina", id="quadro_para_bgr"),
    pytest.param(imagem, "reduzir", "/ler-pagina", id="reduzir"),
    pytest.param(imagem, "png_base64", "/ler-pagina", id="png_base64"),
    pytest.param(modelo, "montar_corpo", "/ler-pagina", id="montar_corpo"),
    pytest.param(pos_modelo, "montar_pagina", "/ler-pagina", id="montar_pagina"),
    pytest.param(pos_modelo, "conferir_documento", "/conferir-documento", id="conferir_documento"),
]


@pytest.mark.parametrize("modulo,nome,rota", SEM_MEMORIA)
def test_sem_memoria_vira_503(monkeypatch, capfd, modulo, nome, rota):
    # Falta de memória não é defeito da página: 503 sem_memoria, nunca página falhou.
    def sem_memoria(*args, **kwargs):
        raise MemoryError()

    capfd.readouterr()
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA) as fake, iniciar(fake) as srv:
        monkeypatch.setattr(modulo, nome, sem_memoria)
        if rota == "/ler-pagina":
            resposta = pedir(srv, "POST", rota, quadro(4, 3))
        else:
            resposta = pedir(srv, "POST", rota, b'{"cabecalhos": [{}]}', tipo="application/json")
        assert resposta == (503, {"erro": "sem_memoria"})
        assert esperar(lambda: srv.em_curso == 0)
        if nome != "montar_pagina":
            assert fake.pedidos == []
        monkeypatch.undo()
        assert pedir(srv, "POST", "/ler-pagina", quadro(4, 3))[0] == 200
    linhas = [json.loads(l) for l in capfd.readouterr().err.splitlines()]
    assert linhas[0]["status"] == 503 and linhas[0]["erro"] == "sem_memoria"


def test_resposta_volta_o_prazo_do_soquete():
    # A leitura do corpo deixa no soquete só o que sobrava do prazo; antes de escrever a
    # resposta, o prazo volta a ser prazo_leitura_s.
    eventos = []

    class Conexao:
        def settimeout(self, prazo):
            eventos.append(("prazo", prazo))

    class Saida:
        def write(self, dados):
            eventos.append(("escrita", len(dados)))
            return len(dados)

        def flush(self):
            pass

    m = servico._Manipulador.__new__(servico._Manipulador)
    m.server = SimpleNamespace(config=SimpleNamespace(prazo_leitura_s=7.5))
    m.connection = Conexao()
    m.wfile = Saida()
    m.request_version, m.requestline, m.command = "HTTP/1.0", "", "GET"
    m.client_address = ("127.0.0.1", 1)
    m._pedido_consumido = True
    eventos.append(("prazo", 0.01))  # o que sobrou depois de ler o corpo
    m._responder(200, {"estado": "pronta"}, {"pedido": "0" * 32})
    primeira_escrita = next(i for i, e in enumerate(eventos) if e[0] == "escrita")
    prazos = [e[1] for e in eventos[:primeira_escrita] if e[0] == "prazo"]
    assert prazos[-1] == 7.5


def test_prazo_do_modelo_esgotado(capfd):
    capfd.readouterr()
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA, atraso_s=2.0) as fake, iniciar(fake, prazo_modelo_s=0.5) as srv:
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(4, 3))
    assert (status, r["estado"]) == (200, "falhou")
    linhas = [json.loads(l) for l in capfd.readouterr().err.splitlines()]
    assert linhas[0]["falha"] == "tempo_esgotado"


def test_modelo_fora_do_ar():
    with iniciar(url_modelo="http://127.0.0.1:%d" % porta_fechada()) as srv:
        assert pedir(srv, "POST", "/ler-pagina", quadro(4, 3)) == (503, {"erro": "modelo_fora_do_ar"})
        assert pedir(srv, "GET", "/saude", codigo=False) == (503, {"leitura": "pronta", "modelo": "fora_do_ar"})
        status, r = pedir(srv, "GET", "/versao")
        assert status == 200 and r["servidor_do_modelo"] == {"programa": "vLLM", "versao": None}
        assert srv.em_curso == 0


def test_versao_do_servidor_do_modelo_guardada():
    # Lida de /version e guardada na primeira vez que vier: o modelo pode cair depois.
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA) as fake, iniciar(fake) as srv:
        assert pedir(srv, "POST", "/ler-pagina", quadro(4, 3))[1]["versoes"]["servidor_do_modelo"] == "vLLM 0.34.0-falso"
    assert srv.versao_do_modelo() == "0.34.0-falso"


def test_foto_ficticia_endireitada():
    cena = compor_cena(1200, 1600, [[262.3, 171.6], [1018.8, 246.2], [938.4, 1418.9], [151.7, 1331.2]])
    rgb = np.ascontiguousarray(cena[:, :, ::-1]).tobytes()
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA) as fake, iniciar(fake) as srv:
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(1200, 1600, rgb))
    assert status == 200 and r["endireitada"] is True
    bgr, tamanho = imagem_recebida(fake)
    altura, largura = bgr.shape[:2]
    assert largura <= 1242 and altura <= 1757
    assert abs(largura / altura - 210 / 297) < 0.002
    t = r["tempos"]
    assert (t["imagem_largura"], t["imagem_altura"], t["imagem_bytes"]) == (largura, altura, tamanho)


def test_reducao_e_imagem_identica():
    rng = np.random.default_rng(23)
    variada = rng.integers(0, 256, (1757, 1242, 3), dtype=np.uint8)
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA) as fake, iniciar(fake) as srv:
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(1656, 2343))
        assert status == 200 and r["endireitada"] is False
        bgr, _ = imagem_recebida(fake)
        assert bgr.shape == (1757, 1242, 3)
        assert (r["tempos"]["imagem_largura"], r["tempos"]["imagem_altura"]) == (1242, 1757)

        status, r = pedir(srv, "POST", "/ler-pagina", quadro(1242, 1757, variada.tobytes()))
        assert status == 200 and r["endireitada"] is False
        bgr, _ = imagem_recebida(fake)
        assert np.array_equal(bgr[:, :, ::-1], variada)  # exatamente os mesmos pontos


@pytest.mark.parametrize("largura,altura", [(1, 5000), (5000, 1), (1, 1)])
def test_quadros_degenerados(largura, altura):
    # Foco da revisão 1: 200 com endireitada falso, nunca 500.
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA) as fake, iniciar(fake) as srv:
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(largura, altura))
    assert status == 200 and r["endireitada"] is False and r["estado"] == "pronta"
    bgr, _ = imagem_recebida(fake)
    assert bgr.shape[1] <= 1242 and bgr.shape[0] <= 1757


def _sem_conteudo(linhas_texto):
    """Nada de conteúdo fictício nas linhas.

    O texto não pode ter "Zyxw" nem "QWJZ" em lugar nenhum, nem "987" fora dos seis tempos.
    Os tempos são números medidos (um 0,987 s pode acontecer); neles se confere só que não
    são o valor do laudo.
    """
    for texto in linhas_texto:
        assert "Zyxw" not in texto and "QWJZ" not in texto
        evento = json.loads(texto)
        tempos = {k: evento.pop(k) for k in registro.NUMEROS if k in evento}
        assert "987" not in json.dumps(evento)
        for valor in tempos.values():
            assert valor not in (987, 987.654, 987654, 0.987654)


def test_registros_sem_conteudo(capfd):
    capfd.readouterr()
    respostas = iter([PAGINA_SENSIVEL, "isto não é json: Paciente Ficticia Zyxw, EXAME QWJZ 987,654"])
    with ModeloFalso(lambda corpo: next(respostas)) as fake, iniciar(fake) as srv:
        documento = json.dumps({"cabecalhos": [{"paciente": "Paciente Ficticia Zyxw", "laboratorio": "QWJZ 987,654",
                                                "data_coleta": "2026-11-02", "data_liberacao": "2026-11-03"}]})
        chamadas = [
            pedir_completo(srv, "POST", "/ler-pagina", quadro(4, 3)),
            pedir_completo(srv, "POST", "/ler-pagina", quadro(4, 3)),
            pedir_completo(srv, "POST", "/conferir-documento", documento.encode("utf-8"), tipo="application/json"),
            pedir_completo(srv, "POST", "/conferir-documento", b'{"cabecalhos": [{"paciente": ["Zyxw 987"]}]}',
                           tipo="application/json"),
            pedir_completo(srv, "GET", "/catalogo"),
            pedir_completo(srv, "GET", "/versao"),
            pedir_completo(srv, "GET", "/saude", codigo=False),
            pedir_completo(srv, "GET", "/Zyxw-987"),
            pedir_completo(srv, "GET", "/Zyxw-987", codigo=False),
            pedir_completo(srv, "POST", "/ler-pagina", b"%PDF-1.7 Paciente Ficticia Zyxw 987,654 " + bytes(32)),
        ]
    # O conteúdo vai na resposta da página (é para quem tem o código), nunca no registro.
    assert chamadas[0][2]["cabecalho"]["paciente"] == "Paciente Ficticia Zyxw"
    assert chamadas[1][2]["estado"] == "falhou"
    linhas = capfd.readouterr().err.splitlines()
    assert len(linhas) == len(chamadas)
    _sem_conteudo(linhas)
    eventos = [json.loads(l) for l in linhas]
    for (status, cabecalhos, _), evento in zip(chamadas, eventos):
        assert evento["status"] == status
        assert evento["pedido"] == cabecalhos["x-pedido"]
    assert eventos[7]["rota"] == "outra"
    # Os números da página entram no registro como números do Python (np.int64 sumiria do registro).
    assert {k: eventos[0][k] for k in ("largura", "altura", "pagina", "total_paginas", "dpi", "imagem_largura",
                                       "imagem_altura")} == {"largura": 4, "altura": 3, "pagina": 1, "total_paginas": 1,
                                                             "dpi": 150, "imagem_largura": 4, "imagem_altura": 3}
    assert eventos[0]["imagem_bytes"] > 0 and eventos[0]["itens"] >= 1
    assert eventos[0]["estado"] == "pronta" and eventos[0]["endireitar"] in imagem.ESTADOS


def test_numeros_do_numpy_viram_numeros_do_python(monkeypatch, capfd):
    # Mesmo que o preparo devolva números do numpy, resposta e registro saem com int.
    original = imagem.png_base64

    def png_com_tamanho_numpy(bgr):
        texto, tamanho = original(bgr)
        return texto, np.int64(tamanho)

    monkeypatch.setattr(imagem, "png_base64", png_com_tamanho_numpy)
    capfd.readouterr()
    with ModeloFalso(lambda corpo: PAGINA_FICTICIA) as fake, iniciar(fake) as srv:
        status, r = pedir(srv, "POST", "/ler-pagina", quadro(40, 30))
    assert status == 200
    evento = json.loads(capfd.readouterr().err.splitlines()[0])
    assert evento["imagem_bytes"] == r["tempos"]["imagem_bytes"] > 0
