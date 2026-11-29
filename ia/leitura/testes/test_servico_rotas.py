"""Rotas do serviço de leitura além de /ler-pagina, respostas de erro e a subida por `python -m ia.leitura`.

Dados fictícios. O código de acesso vem de secrets.token_hex(32).
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from ia.comum import pontos
from ia.leitura import pos_modelo, registro, servico
from ia.leitura.modelo import SHA256_PEDIDO
from ia.leitura.testes.apoio import (
    OCTETO,
    POC,
    RAIZ,
    autorizacao,
    conectar,
    cru,
    esperar,
    iniciar,
    ler_resposta,
    pedido_http,
    pedir,
    pedir_completo,
    porta_fechada,
    quadro,
)
from ia.leitura.testes.modelo_falso import ModeloFalso

JSON = "application/json"
PAGINA_VAZIA = '{"itens": []}'


@pytest.fixture
def fake():
    with ModeloFalso(lambda corpo: PAGINA_VAZIA) as falso:
        yield falso


@pytest.fixture
def srv(fake):
    with iniciar(fake) as servidor:
        yield servidor


def sha256(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def test_catalogo_sem_faixa(srv):
    status, cabecalhos, r = pedir_completo(srv, "GET", "/catalogo")
    assert status == 200 and cabecalhos["content-type"].startswith("application/json")
    texto = json.dumps(r, ensure_ascii=False)
    assert "faixa" not in texto and "referenc" not in texto
    assert set(r) == {"versao", "grupos", "exames"}
    assert r["versao"] == "0.1.0"
    assert len(r["exames"]) == 36
    assert all(set(e) == {"id", "nome", "grupo", "unidade_padrao", "casas_decimais"} for e in r["exames"])
    bruto = json.loads((POC / "laudos-sinteticos/catalogo_exames.json").read_text(encoding="utf-8"))
    assert r["grupos"] == bruto["grupos"]
    glicose = next(e for e in r["exames"] if e["id"] == "glicose_jejum")
    assert glicose == {"id": "glicose_jejum", "nome": "Glicose de jejum", "grupo": "bioquimica",
                       "unidade_padrao": "mg/dL", "casas_decimais": 0}


def test_versao(srv):
    status, r = pedir(srv, "GET", "/versao")
    assert status == 200
    assert r["pedido"] == {"versao": "3", "sha256": SHA256_PEDIDO}
    assert r["regras"] == {"versao": "2", "sha256": "a648145067f68ecac72fa72185f9d6346f825a44a38a6d272ac790ad2dcebe26"}
    assert r["catalogo"] == {"versao": "0.1.0",
                             "sha256": "5ed5a2f6aab3c5111bfa285f07b95ca3561c2b2ddccba2a88d55093bd732e36d"}
    assert r["conferencia_de_datas"] == {"sha256": sha256(POC / "testes/conferir_datas.py")}
    assert r["endireitar"] == {"versao": "1", "sha256": sha256(POC / "preparo/endireitar.py")}
    assert r["teto_de_chamadas"] == 16
    assert r["leitura"] == "0.1.0" and r["modelo"] == "Qwen/Qwen3.5-4B"
    assert r["servidor_do_modelo"] == {"programa": "vLLM", "versao": "0.34.0-falso"}
    assert set(r) == {"leitura", "modelo", "servidor_do_modelo", "pedido", "regras", "catalogo",
                      "conferencia_de_datas", "endireitar", "teto_de_chamadas"}


CABECALHOS_FICTICIOS = [
    {"laboratorio": "Laboratório Fictício", "paciente": "Criança Fictícia 07", "data_coleta": "2026-11-02",
     "data_liberacao": "2026-11-03"},
    {"laboratorio": None, "paciente": "  ", "data_coleta": "2026-11-02", "data_liberacao": "2026-11-03"},
]


@pytest.mark.parametrize("tipo", [JSON, "application/json; charset=utf-8"])
def test_conferir_documento(srv, tipo):
    corpo = json.dumps({"cabecalhos": CABECALHOS_FICTICIOS}, ensure_ascii=False).encode("utf-8")
    status, r = pedir(srv, "POST", "/conferir-documento", corpo, tipo=tipo)
    assert status == 200
    assert r == json.loads(json.dumps(pos_modelo.conferir_documento(CABECALHOS_FICTICIOS)))


def test_conferir_documento_aceita_numero(srv):
    # O cabeçalho de /ler-pagina vem como o modelo devolveu: número, booleano e null também.
    cabecalhos = [{"laboratorio": 12, "paciente": True, "data_coleta": 20261102, "data_liberacao": None},
                  {"laboratorio": 1.5}]
    status, r = pedir(srv, "POST", "/conferir-documento", json.dumps({"cabecalhos": cabecalhos}).encode(), tipo=JSON)
    assert status == 200
    assert r == json.loads(json.dumps(pos_modelo.conferir_documento(cabecalhos)))


def test_conferir_documento_nos_limites(srv):
    # 100 cabeçalhos, texto de 500 caracteres e corpo de exatamente 262.144 bytes passam.
    cabecalhos = [{"paciente": "x" * 500}] * 100
    corpo = json.dumps({"cabecalhos": cabecalhos}).encode()
    corpo += b" " * (262_144 - len(corpo))
    assert len(corpo) == 262_144
    assert pedir(srv, "POST", "/conferir-documento", corpo, tipo=JSON)[0] == 200


def _json(dado) -> bytes:
    return json.dumps(dado).encode("utf-8")


@pytest.mark.parametrize("corpo,tipo,erro", [
    pytest.param(b"isto nao e json", JSON, "json_invalido", id="nao_json"),
    pytest.param(b"\xff\xfe{}", JSON, "json_invalido", id="nao_utf8"),
    pytest.param(b'{"cabecalhos": [{"laboratorio": NaN}]}', JSON, "json_invalido", id="nan"),
    pytest.param(b'{"cabecalhos": [{"laboratorio": 1e400}]}', JSON, "json_invalido", id="infinito"),
    pytest.param(_json([{"laboratorio": None}]), JSON, "json_invalido", id="lista_no_topo"),
    pytest.param(_json({}), JSON, "json_invalido", id="sem_cabecalhos"),
    pytest.param(_json({"cabecalhos": {}}), JSON, "json_invalido", id="cabecalhos_objeto"),
    pytest.param(_json({"cabecalhos": [{}], "outra": 1}), JSON, "json_invalido", id="chave_a_mais_no_topo"),
    pytest.param(_json({"cabecalhos": []}), JSON, "cabecalho_invalido", id="nenhum_cabecalho"),
    pytest.param(_json({"cabecalhos": [{}] * 101}), JSON, "cabecalho_invalido", id="101_cabecalhos"),
    pytest.param(_json({"cabecalhos": [1]}), JSON, "cabecalho_invalido", id="item_nao_objeto"),
    pytest.param(_json({"cabecalhos": [None]}), JSON, "cabecalho_invalido", id="item_null"),
    pytest.param(_json({"cabecalhos": [{"laboratorio": "x", "medico": "y"}]}), JSON, "cabecalho_invalido",
                 id="chave_a_mais"),
    pytest.param(_json({"cabecalhos": [{"laboratorio": ["x"]}]}), JSON, "cabecalho_invalido", id="valor_lista"),
    pytest.param(_json({"cabecalhos": [{"laboratorio": {"a": 1}}]}), JSON, "cabecalho_invalido", id="valor_objeto"),
    pytest.param(_json({"cabecalhos": [{"paciente": "x" * 501}]}), JSON, "cabecalho_invalido", id="texto_501"),
    pytest.param(_json({"cabecalhos": [{}]}), "text/plain", "tipo_de_conteudo", id="texto_plano"),
    pytest.param(_json({"cabecalhos": [{}]}), None, "tipo_de_conteudo", id="sem_tipo"),
    pytest.param(_json({"cabecalhos": [{}]}), OCTETO, "tipo_de_conteudo", id="octeto"),
    pytest.param(_json({"cabecalhos": [{}]}) + b" " * 262_144, JSON, "corpo_grande_demais", id="grande_demais"),
])
def test_conferir_documento_recusa(srv, corpo, tipo, erro):
    assert pedir(srv, "POST", "/conferir-documento", corpo, tipo=tipo) == (400, {"erro": erro})


def test_conferir_documento_sem_tamanho(srv):
    cabecalhos = [("Authorization", autorizacao(srv)), ("Content-Type", JSON), ("Transfer-Encoding", "chunked")]
    corpo = b'{"cabecalhos": [{}]}'
    status, _, r = cru(srv, pedido_http("POST", "/conferir-documento", cabecalhos,
                                        b"%x\r\n" % len(corpo) + corpo + b"\r\n0\r\n\r\n"))
    assert (status, r) == (400, {"erro": "sem_tamanho"})


def test_rota_desconhecida_404(srv):
    for caminho in ("/nada", "/ler-pagina/", "/ler-pagina?x=1", "/LER-PAGINA", "/"):
        assert pedir(srv, "GET", caminho) == (404, {"erro": "rota_desconhecida"}), caminho
    # Sem código, a rota desconhecida nem é revelada: 401.
    assert pedir(srv, "GET", "/nada", codigo=False) == (401, {"erro": "nao_autorizado"})


@pytest.mark.parametrize("metodo,caminho,codigo,permitido", [
    ("GET", "/ler-pagina", True, "POST"),
    ("PUT", "/ler-pagina", True, "POST"),
    ("DELETE", "/conferir-documento", True, "POST"),
    ("POST", "/catalogo", True, "GET"),
    ("PATCH", "/versao", True, "GET"),
    ("POST", "/saude", False, "GET"),
    ("OPTIONS", "/saude", False, "GET"),
])
def test_metodo_errado_405(fake, srv, metodo, caminho, codigo, permitido):
    status, cabecalhos, r = pedir_completo(srv, metodo, caminho, b"", codigo=codigo)
    assert (status, r) == (405, {"erro": "metodo_nao_permitido"})
    assert cabecalhos["allow"] == permitido
    assert fake.pedidos == []


def test_metodo_inventado_405(srv):
    cabecalhos = [("Authorization", autorizacao(srv))]
    status, cab, r = cru(srv, pedido_http("FOO", "/versao", cabecalhos))
    assert (status, r) == (405, {"erro": "metodo_nao_permitido"})
    assert cab["content-type"].startswith("application/json")


@pytest.mark.parametrize("bruto,status", [
    pytest.param(b"ISTO NAO E HTTP\r\n\r\n", 400, id="linha_estragada"),
    pytest.param(b"\r\n\r\n", 400, id="linha_vazia"),
    pytest.param(b"GET /saude HTTP/2.0\r\n\r\n", 505, id="versao_2"),
    pytest.param(b"GET /saude HTTP/1.1\r\n" + b"X-A: b\r\n" * 101 + b"\r\n", 431, id="cabecalhos_demais"),
    pytest.param(b"GET /" + b"a" * 70_000 + b" HTTP/1.1\r\n\r\n", 431, id="caminho_longo"),
])
def test_pedido_que_nao_e_http_valido(srv, bruto, status):
    # Sempre JSON, sem eco do pedido, e o erro dentro do vocabulário do registro.
    recebido, cab, r = cru(srv, bruto)
    assert (recebido, r) == (status, {"erro": "pedido_invalido"})
    assert cab["content-type"].startswith("application/json")
    assert re.fullmatch(r"[0-9a-f]{32}", cab["x-pedido"])


def test_x_pedido_em_toda_resposta(fake, srv):
    vistos = set()
    for metodo, caminho, corpo, codigo in [("GET", "/saude", b"", False), ("GET", "/versao", b"", True),
                                           ("GET", "/catalogo", b"", True), ("GET", "/nada", b"", True),
                                           ("GET", "/versao", b"", False), ("POST", "/ler-pagina", quadro(4, 3), True),
                                           ("POST", "/ler-pagina", b"%PDF", True)]:
        _, cabecalhos, _ = pedir_completo(srv, metodo, caminho, corpo, codigo=codigo)
        assert re.fullmatch(r"[0-9a-f]{32}", cabecalhos["x-pedido"])
        assert cabecalhos["content-type"] == "application/json; charset=utf-8"
        vistos.add(cabecalhos["x-pedido"])
    assert len(vistos) == 7


def test_erro_interno_sem_conteudo(srv, monkeypatch, capfd):
    def explode(cabecalhos):
        raise RuntimeError("Paciente Ficticia Zyxw")

    monkeypatch.setattr(pos_modelo, "conferir_documento", explode)
    capfd.readouterr()
    status, r = pedir(srv, "POST", "/conferir-documento", b'{"cabecalhos": [{}]}', tipo=JSON)
    assert (status, r) == (500, {"erro": "erro_interno"})
    erro = capfd.readouterr().err
    assert "Zyxw" not in erro and "Traceback" not in erro
    assert json.loads(erro.splitlines()[0]) | {"pedido": None} == {"pedido": None, "rota": "/conferir-documento",
                                                                    "status": 500, "erro": "erro_interno",
                                                                    "bytes": 20, "paginas": 1}


# Todo erro, falha e motivo emitido está no vocabulário do registro (senão some do registro).

def _arvore_do_servico():
    return ast.parse(Path(servico.__file__).read_text(encoding="utf-8"))


def _valores_literais_da_chave(chave_procurada: str, exigir_literal: bool = True) -> set:
    """Os valores de `chave_procurada` em todo dicionário literal de servico.py.

    Com `exigir_literal`, valor que não é texto literal (variável) derruba o teste.
    """
    achados = set()
    for no in ast.walk(_arvore_do_servico()):
        if isinstance(no, ast.Dict):
            for chave, valor in zip(no.keys, no.values):
                if isinstance(chave, ast.Constant) and chave.value == chave_procurada:
                    if isinstance(valor, ast.Constant) and isinstance(valor.value, str):
                        achados.add(valor.value)
                    else:
                        assert not exigir_literal, ast.dump(valor)
    return achados


def _falhas_literais() -> set:
    """Todo texto literal atribuído a `falha` (sozinho ou numa tupla) em servico.py."""
    achados = set()
    for no in ast.walk(_arvore_do_servico()):
        if not isinstance(no, ast.Assign):
            continue
        for alvo in no.targets:
            if isinstance(alvo, ast.Name) and alvo.id == "falha":
                valores = [no.value]
            elif isinstance(alvo, ast.Tuple) and isinstance(no.value, ast.Tuple):
                valores = [v for a, v in zip(alvo.elts, no.value.elts) if isinstance(a, ast.Name) and a.id == "falha"]
            else:
                continue
            for valor in valores:
                ramos = [valor.body, valor.orelse] if isinstance(valor, ast.IfExp) else [valor]
                for ramo in ramos:
                    if isinstance(ramo, ast.Constant) and isinstance(ramo.value, str):
                        achados.add(ramo.value)
    return achados


def _motivos_literais() -> set:
    """Os motivos de formato escritos em servico.py: chave "motivo" e o argumento de _recusar_formato.

    O único motivo que não é literal é o de FormatoInvalido, que pontos.py só cria com MOTIVOS.
    """
    achados = _valores_literais_da_chave("motivo", exigir_literal=False)
    for no in ast.walk(_arvore_do_servico()):
        if isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute) and no.func.attr == "_recusar_formato":
            for argumento in no.args[1:2]:
                if isinstance(argumento, ast.Constant):
                    achados.add(argumento.value)
                elif isinstance(argumento, ast.IfExp):
                    achados |= {argumento.body.value, argumento.orelse.value}
    return achados


def test_erros_do_servico_estao_no_vocabulario_do_registro():
    erros = _valores_literais_da_chave("erro")
    assert erros <= registro.ERROS, erros - registro.ERROS
    assert {"rota_desconhecida", "metodo_nao_permitido", "nao_autorizado", "fila_cheia", "pedido_invalido",
            "prazo_esgotado", "erro_interno", "sem_memoria"} <= erros


def test_falhas_e_motivos_do_servico_estao_no_vocabulario_do_registro():
    falhas = _falhas_literais()
    assert falhas <= registro.FALHAS, falhas - registro.FALHAS
    assert {"preparo", "profundidade_excedida", "pos_modelo", "resposta_nao_json", "sem_itens"} <= falhas
    motivos = _motivos_literais()
    assert motivos and motivos <= pontos.MOTIVOS, motivos - pontos.MOTIVOS
    # As categorias de FalhaDoModelo também passam (tempo_esgotado, resposta_interrompida, http_NNN).
    for categoria in ("tempo_esgotado", "resposta_interrompida", "http_500"):
        assert json.loads(registro.linha({"falha": categoria})) == {"falha": categoria}


def test_erros_respondidos_chegam_ao_registro(capfd):
    # Cada caminho de erro, de verdade: o erro respondido está no vocabulário e é o mesmo do registro.
    liberar = threading.Event()
    capfd.readouterr()
    with ModeloFalso(lambda corpo: PAGINA_VAZIA, liberar=liberar) as fake, \
            iniciar(fake, teto_modelo=1, max_em_curso=1, prazo_leitura_s=1) as srv:
        respostas = [
            pedir(srv, "GET", "/versao", codigo=False),
            pedir(srv, "GET", "/nada"),
            pedir(srv, "GET", "/ler-pagina"),
            pedir(srv, "POST", "/ler-pagina", quadro(4, 3), tipo="image/png"),
            pedir(srv, "POST", "/ler-pagina", b"%PDF-1.7 ficticio" + bytes(32)),
            pedir(srv, "POST", "/conferir-documento", b"x", tipo=JSON),
            pedir(srv, "POST", "/conferir-documento", b'{"cabecalhos": []}', tipo=JSON),
            pedir(srv, "POST", "/conferir-documento", b"{}" + b" " * 262_144, tipo=JSON),
        ]
        respostas.append(cru(srv, pedido_http("POST", "/ler-pagina", [("Authorization", autorizacao(srv)),
                                                                      ("Content-Type", OCTETO)]))[::2])
        respostas.append(cru(srv, b"ISTO NAO E HTTP\r\n\r\n")[::2])
        # O cliente que para no meio do corpo recebe 408 com o motivo truncado.
        q = quadro(10, 10)
        respostas.append(cru(srv, pedido_http("POST", "/ler-pagina", [("Authorization", autorizacao(srv)),
                                                                      ("Content-Type", OCTETO),
                                                                      ("Content-Length", str(len(q)))], q[:40]))[::2])
        linha = threading.Thread(target=lambda: respostas.append(pedir(srv, "POST", "/ler-pagina", quadro(4, 3))))
        linha.start()
        try:
            assert esperar(lambda: fake.em_curso == 1, 10)
            respostas.append(pedir(srv, "POST", "/ler-pagina", quadro(4, 3)))
        finally:
            liberar.set()
            linha.join(30)
    with iniciar(url_modelo="http://127.0.0.1:%d" % porta_fechada()) as srv:
        respostas.append(pedir(srv, "POST", "/ler-pagina", quadro(4, 3)))
    eventos = [json.loads(l) for l in capfd.readouterr().err.splitlines()]
    erros_respondidos = [r["erro"] for _, r in respostas if isinstance(r, dict) and "erro" in r]
    assert set(erros_respondidos) <= registro.ERROS
    assert sorted(erros_respondidos) == sorted(e["erro"] for e in eventos if "erro" in e)
    assert {"nao_autorizado", "rota_desconhecida", "metodo_nao_permitido", "tipo_de_conteudo", "formato_invalido",
            "json_invalido", "cabecalho_invalido", "corpo_grande_demais", "sem_tamanho", "fila_cheia",
            "modelo_fora_do_ar", "pedido_invalido", "prazo_esgotado"} == set(erros_respondidos)
    assert (408, {"erro": "prazo_esgotado"}) in respostas
    # O motivo de formato respondido também chega ao registro.
    motivos_respondidos = sorted(r["motivo"] for _, r in respostas if isinstance(r, dict) and "motivo" in r)
    assert motivos_respondidos == sorted(e["motivo_formato"] for e in eventos if "motivo_formato" in e)
    assert motivos_respondidos == ["assinatura"]


# Subida por python -m ia.leitura

def _ambiente(**extra) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("LEITURA_")}
    env.update(extra)
    return env


def test_main_sobe_e_responde(fake):
    porta = porta_fechada()
    codigo = secrets.token_hex(32)
    env = _ambiente(LEITURA_ENDERECO="127.0.0.1", LEITURA_PORTA=str(porta), LEITURA_URL_MODELO=fake.url,
                    LEITURA_CODIGO=codigo)
    processo = subprocess.Popen([sys.executable, "-B", "-X", "utf8", "-m", "ia.leitura"], cwd=str(RAIZ), env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    alvo = SimpleNamespace(server_address=("127.0.0.1", porta), config=SimpleNamespace(codigo=codigo.encode("ascii")))

    def no_ar():
        try:
            with conectar(alvo, 1):
                return True
        except OSError:
            return False

    try:
        assert esperar(no_ar, 60), "o serviço não subiu"
        assert pedir(alvo, "GET", "/saude", codigo=False) == (200, {"leitura": "pronta", "modelo": "pronto"})
        status, r = pedir(alvo, "GET", "/versao")
        assert status == 200 and r["teto_de_chamadas"] == 16
        assert pedir(alvo, "GET", "/versao", codigo=False)[0] == 401
    finally:
        processo.terminate()
        saida, erro = processo.communicate(timeout=30)
    linhas = erro.decode("utf-8").splitlines()
    assert saida == b""
    assert len(linhas) == 3 and all("status" in json.loads(l) for l in linhas)
    assert codigo not in erro.decode("utf-8")


def test_main_configuracao_invalida_sai_com_2():
    codigo = "curto-" + secrets.token_hex(4)
    env = _ambiente(LEITURA_ENDERECO="0.0.0.0", LEITURA_CODIGO=codigo)
    r = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "ia.leitura"], cwd=str(RAIZ), env=env,
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 2
    assert codigo not in r.stderr and "Traceback" not in r.stderr
    assert r.stderr.strip()


def _copiar_arvore(destino: Path) -> None:
    """O que o contêiner leva (a lista do Dockerfile da tarefa 8), copiado byte a byte."""
    arquivos = [RAIZ / "ia/__init__.py", *sorted((RAIZ / "ia/comum").glob("*.py")),
                *sorted((RAIZ / "ia/leitura").glob("*.py")),
                *(POC / "testes" / n for n in ("conferir_leitura.py", "juntar_nomes.py", "medir.py",
                                               "conferir_datas.py")),
                POC / "laudos-sinteticos/catalogo_exames.json", POC / "preparo/endireitar.py"]
    for origem in arquivos:
        alvo = destino / origem.relative_to(RAIZ)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes(origem.read_bytes())


def _subir_na_copia(raiz: Path, env: dict, prazo: float = 120.0):
    return subprocess.Popen([sys.executable, "-B", "-X", "utf8", "-m", "ia.leitura"], cwd=str(raiz), env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _crlf(dados: bytes) -> bytes:
    return dados.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


@pytest.mark.parametrize("arquivo,estrago", [
    pytest.param("poc/testes/conferir_leitura.py", lambda d: d + b"# uma linha a mais\n", id="regras_com_linha"),
    pytest.param("poc/testes/conferir_leitura.py", _crlf, id="regras_crlf"),
    pytest.param("poc/testes/medir.py", _crlf, id="medir_crlf"),
    pytest.param("poc/laudos-sinteticos/catalogo_exames.json", lambda d: d.replace(b"0.1.0", b"0.1.1", 1),
                 id="catalogo"),
])
def test_congelado_alterado_nao_sobe(tmp_path, fake, arquivo, estrago):
    # Foco da revisão 5: numa cópia com um congelado alterado, o serviço se recusa a subir,
    # antes de escutar e antes de qualquer chamada ao modelo.
    _copiar_arvore(tmp_path)
    caminho = tmp_path / arquivo
    caminho.write_bytes(estrago(caminho.read_bytes()))
    porta = porta_fechada()
    codigo = secrets.token_hex(32)
    env = _ambiente(LEITURA_ENDERECO="127.0.0.1", LEITURA_PORTA=str(porta), LEITURA_URL_MODELO=fake.url,
                    LEITURA_CODIGO=codigo)
    env.pop("PYTHONPATH", None)
    processo = _subir_na_copia(tmp_path, env)
    try:
        saida, erro = processo.communicate(timeout=120)
    finally:
        if processo.poll() is None:
            processo.kill()
    texto = erro.decode("utf-8")
    assert processo.returncode == 2, texto
    assert "arquivo congelado violado" in texto and "Traceback" not in texto and codigo not in texto
    assert saida == b""
    assert fake.pedidos == []
    alvo = SimpleNamespace(server_address=("127.0.0.1", porta))
    with pytest.raises(OSError):
        conectar(alvo, 1).close()


def test_copia_intacta_sobe(tmp_path, fake):
    # Controle do teste acima: a mesma cópia, sem estrago, sobe e responde.
    _copiar_arvore(tmp_path)
    porta = porta_fechada()
    codigo = secrets.token_hex(32)
    env = _ambiente(LEITURA_ENDERECO="127.0.0.1", LEITURA_PORTA=str(porta), LEITURA_URL_MODELO=fake.url,
                    LEITURA_CODIGO=codigo)
    env.pop("PYTHONPATH", None)
    alvo = SimpleNamespace(server_address=("127.0.0.1", porta), config=SimpleNamespace(codigo=codigo.encode("ascii")))
    processo = _subir_na_copia(tmp_path, env)
    try:
        def no_ar():
            try:
                with conectar(alvo, 1):
                    return True
            except OSError:
                return False

        assert esperar(no_ar, 60), processo.stderr.read1(4096) if processo.poll() is not None else "não subiu"
        status, r = pedir(alvo, "GET", "/versao")
        assert status == 200
        assert r["regras"]["sha256"] == "a648145067f68ecac72fa72185f9d6346f825a44a38a6d272ac790ad2dcebe26"
    finally:
        processo.terminate()
        processo.communicate(timeout=30)


def test_servico_confere_os_congelados_ao_ser_importado():
    # A conferência não depende de imagem.py: servico.py importa regras (e pos_modelo) direto.
    # E importa regras antes de imagem (que roda o endireitar.py) e de qualquer outro módulo do pacote.
    arvore = ast.parse(Path(servico.__file__).read_text(encoding="utf-8"))
    ordem = []
    for no in arvore.body:
        if isinstance(no, ast.ImportFrom) and no.module == "ia.leitura":
            ordem += [a.name for a in no.names]
        elif isinstance(no, ast.ImportFrom) and (no.module or "").startswith("ia.leitura."):
            ordem.append(no.module.split(".")[2])
    assert {"regras", "pos_modelo", "imagem"} <= set(ordem)
    modulos = [n for n in ordem if n not in ("VERSAO", "ConfiguracaoInvalida")]
    assert modulos[0] == "regras", modulos


def test_main_argumento_desconhecido(capsys):
    assert servico.main(["--nada"]) == 2
    assert "uso" in capsys.readouterr().err


def test_main_sem_porta_livre_sai_com_2(fake, monkeypatch, capsys):
    with iniciar(fake) as srv:
        ocupada = srv.server_address[1]
        for nome in [k for k in os.environ if k.startswith("LEITURA_")]:
            monkeypatch.delenv(nome)
        monkeypatch.setenv("LEITURA_ENDERECO", "127.0.0.1")
        monkeypatch.setenv("LEITURA_PORTA", str(ocupada))
        monkeypatch.setenv("LEITURA_CODIGO", secrets.token_hex(32))
        assert servico.main([]) == 2
    assert "Errno" not in capsys.readouterr().err
