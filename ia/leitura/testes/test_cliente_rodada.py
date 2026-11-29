"""Cliente das rodadas com placa (poc/testes/maquina/ler_pelo_servico.py), sem placa.

O serviço de leitura roda em processo, sem modo nenhum de teste, e chama o modelo falso.
Os quadros são gerados aqui: uma página de 8 por 12 pontos, de uma cor só por laudo.
O falso decodifica o PNG que o serviço montou, acha a cor e devolve o "lido" gravado
da rodada R-20261121-340 para aquele laudo. Assim o registro do cliente passa pelos
mesmos medidores (medir.py, medir_defesas.py e medir_versao_2.py) e tem de dar os
mesmos números da 340.

poc/ é só lido: o cliente, o leitor e os medidores são carregados pelos bytes, sem
gravar bytecode. As regras são importadas antes dos medidores (os medidores acham os
módulos congelados já conferidos em sys.modules); medir.py roda em outro processo.
Nenhum PDF é criado: o "x.pdf" do teste é só um nome. Todo conteúdo é fictício.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import importlib.util
import json
import secrets
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np
import pytest

# Primeiro as regras (carregam e conferem os congelados); só depois os medidores.
from ia.leitura import paridade, regras  # noqa: I001
from ia.leitura.testes.apoio import POC, iniciar, porta_fechada, quadro
from ia.leitura.testes.modelo_falso import ModeloFalso

LOTE = "L-20261121-04"
LARGURA, ALTURA = 8, 12
PREFIXO_PNG = "data:image/png;base64,"
MODELO = "Qwen/Qwen3.5-4B"
SHA256_PEDIDO_V3 = "03957624c87f14ecdcef8ccabfa366ede75fae75ca7eadad38e29346ffdecdf7"
RODADA_340 = POC / "testes/rodadas/R-20261121-340"
LEITOR = POC / "testes/maquina/ler_laudos.py"
AMBIENTE = {"maquina": {"tipo": "ficticia"}, "servidor": {"programa": "vllm", "versao": "0.34.0"},
            "modelo": {"nome": MODELO}}


def _carregar(nome: str, caminho: Path):
    """Carrega um arquivo de poc/ pelos bytes, registrado em sys.modules, sem ler nem gravar bytecode."""
    if nome in sys.modules:
        return sys.modules[nome]
    spec = importlib.util.spec_from_file_location(nome, str(caminho))
    modulo = importlib.util.module_from_spec(spec)
    codigo = compile(Path(caminho).read_bytes(), str(caminho), "exec", dont_inherit=True)
    sys.modules[nome] = modulo
    try:
        exec(codigo, modulo.__dict__)
    except BaseException:
        del sys.modules[nome]
        raise
    return modulo


cliente = _carregar("ler_pelo_servico", POC / "testes/maquina/ler_pelo_servico.py")
medir_defesas = _carregar("medir_defesas", POC / "testes/medir_defesas.py")
medir_versao_2 = _carregar("medir_versao_2", POC / "testes/medir_versao_2.py")

DOCUMENTOS = json.loads((POC / "testes/lotes" / f"{LOTE}.json").read_text(encoding="utf-8"))["documentos"]
LIDOS_340 = {p["documento"]: p["lido"]
             for p in json.loads((RODADA_340 / "rodada.json").read_text(encoding="utf-8"))["paginas"]}


def cor(k: int) -> tuple[int, int, int]:
    """A cor (RGB) do laudo k, única para k de 1 a 24."""
    return (10 * k, 250 - 10 * k, 3 * k)


def sha256(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def pagina_de_cor(k: int, pagina: int = 1, total: int = 1, dpi: int = 150) -> bytes:
    return quadro(LARGURA, ALTURA, bytes(cor(k)) * (LARGURA * ALTURA), pagina=pagina, total=total, dpi=dpi)


def gravar_manifesto(pasta: Path, manifesto: dict) -> None:
    (pasta / "manifesto.json").write_text(json.dumps(manifesto, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                                          encoding="utf-8")


def ler_manifesto_gravado(pasta: Path) -> dict:
    return json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))


def entrada(doc_id: str, pdf_sha256: str, dados: bytes, paginas: int = 1) -> dict:
    return {"id": doc_id, "pdf_sha256": pdf_sha256, "paginas": paginas, "bytes": len(dados),
            "quadros_sha256": sha256(dados)}


def gravar_lote(raiz: Path, documentos, lote: str = LOTE) -> None:
    """Um registro de lote em <raiz>/lotes/, com só os documentos dados (para a fixture lotes_do_teste)."""
    pasta = raiz / "lotes"
    pasta.mkdir(exist_ok=True)
    (pasta / f"{lote}.json").write_text(json.dumps({"lote": lote, "documentos": [
        {"id": d["id"], "pdf_sha256": d["pdf_sha256"]} for d in documentos]}), encoding="utf-8")


def montar_pasta(raiz: Path, documentos=DOCUMENTOS, dpi: int = 150, lote: str = LOTE) -> Path:
    """quadros/<lote>/<dpi>/ como a caixa grava (um <id>.quadros por laudo e o manifesto.json) e o lote em <raiz>/lotes."""
    pasta = raiz / "quadros" / lote / str(dpi)
    pasta.mkdir(parents=True)
    entradas = []
    for k, d in enumerate(documentos, start=1):
        dados = pagina_de_cor(k, dpi=dpi)
        (pasta / f"{d['id']}.quadros").write_bytes(dados)
        entradas.append(entrada(d["id"], d["pdf_sha256"], dados))
    gravar_manifesto(pasta, {"lote": lote, "dpi": dpi, "formato": "SDLKPX01",
                             "versao_da_caixa": "caixa-ficticia-0.0.0", "origem": "abridor_de_teste",
                             "documentos": entradas})
    gravar_lote(raiz, documentos, lote)
    return pasta


@pytest.fixture
def lotes_do_teste(tmp_path, monkeypatch):
    """Os registros de lote vêm de tmp_path/lotes (lote só com os documentos do teste), não de poc/testes/lotes."""
    monkeypatch.setattr(cliente, "PASTA_LOTES", tmp_path / "lotes")
    return tmp_path / "lotes"


@contextlib.contextmanager
def servidor_que_grava(status: int, cabecalhos=()):
    """Servidor HTTP local que anota cada pedido (linha e Authorization) e responde `status` com JSON fictício."""
    pedidos = []

    class Manipulador(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, formato, *args) -> None:
            pass

        def _responder(self) -> None:
            tamanho = int(self.headers.get("Content-Length") or 0)
            if tamanho:
                self.rfile.read(tamanho)
            pedidos.append({"linha": self.requestline, "autorizacao": self.headers.get("Authorization")})
            corpo = b'{"erro": "ficticio"}'
            self.send_response(status)
            for nome, valor in cabecalhos:
                self.send_header(nome, valor)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        do_GET = do_POST = _responder

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manipulador)
    servidor.daemon_threads = True
    servidor.pedidos = pedidos
    servidor.url = "http://127.0.0.1:%d" % servidor.server_address[1]
    linha = threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    linha.start()
    try:
        yield servidor
    finally:
        servidor.shutdown()
        servidor.server_close()
        linha.join(timeout=5)


def cor_recebida(corpo: dict):
    """A cor única da imagem que o modelo falso recebeu, ou None se não é uma imagem 8x12 de cor única."""
    url = corpo["messages"][0]["content"][0]["image_url"]["url"]
    if not url.startswith(PREFIXO_PNG):
        return None
    bgr = cv2.imdecode(np.frombuffer(base64.b64decode(url[len(PREFIXO_PNG):]), np.uint8), cv2.IMREAD_UNCHANGED)
    if bgr is None or bgr.shape != (ALTURA, LARGURA, 3):
        return None
    cores = {tuple(int(c) for c in ponto[::-1]) for ponto in bgr.reshape(-1, 3)}
    return cores.pop() if len(cores) == 1 else None


def falso_por_cor(respostas_por_cor: dict) -> ModeloFalso:
    """Modelo falso que responde pela cor da página; cor desconhecida vira erro 500 e fica anotada."""
    problemas = []

    def responder(corpo):
        resposta = respostas_por_cor.get(cor_recebida(corpo))
        if resposta is None:
            problemas.append("cor desconhecida")
            return 500
        return resposta

    falso = ModeloFalso(responder)
    falso.problemas = problemas
    return falso


def falso_da_340() -> ModeloFalso:
    return falso_por_cor({cor(k): json.dumps(LIDOS_340[d["id"]], ensure_ascii=False)
                          for k, d in enumerate(DOCUMENTOS, start=1)})


def config(srv, pasta: Path, leitor: Path = LEITOR, paralelo: int = 4, dpi: int = 150, lote: str = LOTE):
    return cliente.ConfigRodada(
        rodada="R-TESTE", lote=lote, pasta=pasta, dpi=dpi,
        url_servico="http://127.0.0.1:%d" % srv.server_address[1], codigo=srv.config.codigo.decode("ascii"),
        modelo=MODELO, paralelo=paralelo, preco_hora=0.7068, fonte_preco="preço fictício do teste",
        observacao="teste sem placa", imagem_servico="sha256:imagem-ficticia", leitor=leitor)


def medir_por_processo(rodada_json: Path) -> dict:
    feito = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "medir.py", str(rodada_json), f"lotes/{LOTE}.json",
         "../laudos-sinteticos/lote_nunca_visto_2/verdade"],
        cwd=str(POC / "testes"), stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
        timeout=300)
    assert feito.returncode == 0, feito.stdout + feito.stderr
    return json.loads(rodada_json.with_name("rodada.medicao.json").read_text(encoding="utf-8"))


def test_rodada_pelo_servico_mede_igual_a_340(tmp_path):
    pasta = montar_pasta(tmp_path)
    with falso_da_340() as falso, iniciar(falso) as srv:
        codigo = srv.config.codigo.decode("ascii")
        registro = cliente.rodar(config(srv, pasta), ambiente=AMBIENTE, amostrar_placa=False)
    assert falso.problemas == []
    assert len(falso.pedidos) == 24 and falso.maximo_simultaneo <= 4

    destino = tmp_path / "R-TESTE" / "rodada.json"
    destino.parent.mkdir()
    destino.write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")
    assert codigo not in destino.read_text(encoding="utf-8")

    medicao = medir_por_processo(destino)
    m340 = json.loads((RODADA_340 / "rodada.medicao.json").read_text(encoding="utf-8"))
    assert medicao["total"] == m340["total"] and medicao["campos_do_documento"] == m340["campos_do_documento"]
    assert medicao["paginas"] == 24 and medicao["paginas_sem_resposta_aproveitavel"] == 0

    conferir_leitura = regras.conferir_leitura
    v2 = medir_defesas.medir_rodada(str(tmp_path / "R-TESTE"), conferir_leitura.REGRAS_V2,
                                    conferir_leitura.carregar_catalogo())
    d340_v2 = json.loads((RODADA_340 / "rodada.defesas.v2.json").read_text(encoding="utf-8"))
    assert all(v2[k] == d340_v2[k] for k in medir_versao_2.COMPARA)

    paginas = registro["paginas"]
    assert [p["documento"] for p in paginas] == sorted(d["id"] for d in DOCUMENTOS)
    assert [p["lido"] for p in paginas] == [LIDOS_340[p["documento"]] for p in paginas]
    assert paridade.main([str(destino)]) == 0


def test_registro_tem_as_chaves_de_ler_laudos(tmp_path, lotes_do_teste):
    documentos = DOCUMENTOS[:3]
    pasta = montar_pasta(tmp_path, documentos)
    manifesto_sha = sha256((pasta / "manifesto.json").read_bytes())
    with falso_da_340() as falso, iniciar(falso) as srv:
        registro = cliente.rodar(config(srv, pasta, paralelo=2), ambiente=AMBIENTE, amostrar_placa=False)
    versao = registro["entradas"]["servico"]["versao"]
    r340 = json.loads((RODADA_340 / "rodada.json").read_text(encoding="utf-8"))
    assert set(r340) <= set(registro)
    assert set(r340["entradas"]) <= set(registro["entradas"])
    assert set(r340["resumo"]) <= set(registro["resumo"])
    assert set(r340["paginas"][0]) <= set(registro["paginas"][0])

    entradas = registro["entradas"]
    assert registro["rodada"] == "R-TESTE" and entradas["lote"] == LOTE
    assert entradas["arquivos"] == [{"nome": d["id"] + ".pdf", "sha256": d["pdf_sha256"]} for d in documentos]
    assert entradas["pedido"]["versao"] == "v3" and entradas["pedido"]["sha256"] == SHA256_PEDIDO_V3
    assert sha256(entradas["pedido"]["texto"].encode("utf-8")) == SHA256_PEDIDO_V3
    manifesto = ler_manifesto_gravado(pasta)
    assert entradas["quadros"]["dpi"] == 150 and entradas["quadros"]["manifesto_sha256"] == manifesto_sha
    assert entradas["quadros"]["versao_da_caixa"] == "caixa-ficticia-0.0.0"
    assert entradas["quadros"]["quadros"] == {d["id"]: d["quadros_sha256"] for d in manifesto["documentos"]}
    assert entradas["imagem"] == {"dpi": 150, "formato": "pontos crus v1; PNG montado pelo serviço"}
    assert entradas["servico"]["imagem_do_conteiner"] == "sha256:imagem-ficticia"
    assert versao["pedido"]["sha256"] == SHA256_PEDIDO_V3 and versao["modelo"] == MODELO
    cliente_sha = sha256((POC / "testes/maquina/ler_pelo_servico.py").read_bytes())
    assert entradas["codigo_sha256"] == cliente_sha
    for chave, valor in AMBIENTE.items():
        assert entradas[chave] == valor
    # As chaves próprias das entradas são as que o cliente recusa no ambiente antes de começar.
    assert set(entradas) - set(AMBIENTE) == set(cliente.CHAVES_DAS_ENTRADAS)

    resumo = registro["resumo"]
    assert resumo["paginas"] == 3 and resumo["respostas_aproveitaveis"] == 3 and resumo["erros"] == 0
    assert resumo["conversao_pdf_em_imagem_s"] is None and resumo["servico"]["endireitadas"] == 0
    assert resumo["partida_a_frio"] is None and resumo["placa"]["amostras"] == 0
    assert resumo["quente"]["cenario"] == "C3 quente, 2 páginas ao mesmo tempo"
    assert resumo["custo"]["preco_hora_usd"] == 0.7068

    for p, d in zip(registro["paginas"], documentos):
        resposta = p["servico"]["resposta"]
        tempos = resposta["tempos"]
        assert p["pagina"] == d["id"] + "-1" and p["documento"] == d["id"]
        assert p["servico"]["status"] == 200 and resposta["estado"] == "pronta" and p["resposta_aproveitavel"]
        assert (p["largura"], p["altura"], p["bytes"]) == (LARGURA, ALTURA, tempos["imagem_bytes"])
        assert p["tempo_entrada_s"] == tempos["primeiro_token_s"]
        assert p["tempo_saida_s"] == round(tempos["modelo_s"] - tempos["primeiro_token_s"], 3)
        assert p["tempo_servidor_s"] == tempos["total_s"] and p["tempo_carga_s"] is None
        assert (p["tokens_entrada"], p["tokens_saida"]) == (tempos["tokens_entrada"], tempos["tokens_saida"])
        assert p["itens"] == len(LIDOS_340[d["id"]]["itens"]) and p["erro"] is None


def test_documento_de_varias_paginas_em_ordem(tmp_path, lotes_do_teste):
    # Dois laudos fictícios, um de três páginas: o registro sai em ordem de (documento, página).
    pasta = tmp_path / "quadros" / LOTE / "200"
    pasta.mkdir(parents=True)
    longo = b"".join(pagina_de_cor(k, pagina=k, total=3, dpi=200) for k in (1, 2, 3))
    curto = pagina_de_cor(4, dpi=200)
    (pasta / "laudo_ficticio_b.quadros").write_bytes(longo)
    (pasta / "laudo_ficticio_a.quadros").write_bytes(curto)
    documentos = [entrada("laudo_ficticio_b", "b" * 64, longo, paginas=3), entrada("laudo_ficticio_a", "a" * 64, curto)]
    gravar_manifesto(pasta, {"lote": LOTE, "dpi": 200, "formato": "SDLKPX01", "versao_da_caixa": "caixa-ficticia",
                             "documentos": documentos})
    gravar_lote(tmp_path, documentos)
    lidos = {k: {"laboratorio": "Laboratório Fictício", "paciente": None, "data_coleta": None,
                 "data_liberacao": None, "itens": [{"exame": "Glicose", "valor": str(80 + k), "unidade": "mg/dL",
                                                    "referencia": None}]} for k in (1, 2, 3, 4)}
    respostas = {cor(k): json.dumps(lido, ensure_ascii=False) for k, lido in lidos.items()}
    with falso_por_cor(respostas) as falso, iniciar(falso) as srv:
        registro = cliente.rodar(config(srv, pasta, paralelo=3, dpi=200), ambiente=AMBIENTE, amostrar_placa=False)
    assert falso.problemas == []
    assert [p["pagina"] for p in registro["paginas"]] == ["laudo_ficticio_a-1", "laudo_ficticio_b-1",
                                                          "laudo_ficticio_b-2", "laudo_ficticio_b-3"]
    assert [p["lido"] for p in registro["paginas"]] == [lidos[4], lidos[1], lidos[2], lidos[3]]
    assert registro["entradas"]["arquivos"] == [{"nome": "laudo_ficticio_a.pdf", "sha256": "a" * 64},
                                                {"nome": "laudo_ficticio_b.pdf", "sha256": "b" * 64}]


def test_pagina_que_falhou_fica_sem_lido(tmp_path, lotes_do_teste):
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:2])
    respostas = {cor(1): json.dumps(LIDOS_340[DOCUMENTOS[0]["id"]], ensure_ascii=False), cor(2): "isto não é JSON"}
    with falso_por_cor(respostas) as falso, iniciar(falso) as srv:
        registro = cliente.rodar(config(srv, pasta), ambiente=AMBIENTE, amostrar_placa=False)
    boa, ruim = registro["paginas"]
    assert boa["resposta_aproveitavel"] and boa["lido"] == LIDOS_340[DOCUMENTOS[0]["id"]]
    assert ruim["servico"]["status"] == 200 and ruim["servico"]["resposta"]["estado"] == "falhou"
    assert ruim["resposta_aproveitavel"] is False and ruim["lido"] is None and ruim["itens"] is None
    assert registro["resumo"]["respostas_aproveitaveis"] == 1


def test_servico_fora_do_ar_vira_erro_da_pagina(tmp_path, lotes_do_teste):
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:1])
    with iniciar(url_modelo="http://127.0.0.1:%d" % porta_fechada()) as srv:
        registro = cliente.rodar(config(srv, pasta), ambiente=AMBIENTE, amostrar_placa=False)
    (p,) = registro["paginas"]
    assert p["servico"]["status"] == 503 and p["servico"]["resposta"] == {"erro": "modelo_fora_do_ar"}
    assert p["erro"] and "modelo_fora_do_ar" in p["erro"] and p["lido"] is None
    assert registro["resumo"]["erros"] == 1 and registro["resumo"]["respostas_aproveitaveis"] == 0


def _estragar(pasta: Path, estrago: str) -> None:
    manifesto = ler_manifesto_gravado(pasta)
    primeiro = manifesto["documentos"][0]
    if estrago == "quadros_sha256 trocado":
        primeiro["quadros_sha256"] = sha256(b"outro conteudo")
    elif estrago == "bytes trocado":
        primeiro["bytes"] += 1
    elif estrago == "paginas trocado":
        primeiro["paginas"] = 2
    elif estrago == "formato SDLKPX02":
        manifesto["formato"] = "SDLKPX02"
    elif estrago == "dpi 200 no manifesto":
        manifesto["dpi"] = 200
    elif estrago == "dpi 200 num cabeçalho":
        dados = pagina_de_cor(1, dpi=200)  # o manifesto bate com o arquivo; só o cabeçalho diverge
        (pasta / f"{primeiro['id']}.quadros").write_bytes(dados)
        primeiro.update(bytes=len(dados), quadros_sha256=sha256(dados))
    elif estrago == "sem a lista documentos":
        del manifesto["documentos"]
    elif estrago == ".quadros a mais":
        (pasta / "crianca99_laudo99.quadros").write_bytes(pagina_de_cor(9))
    else:
        raise AssertionError(estrago)
    gravar_manifesto(pasta, manifesto)


@pytest.mark.parametrize("estrago", ["quadros_sha256 trocado", "bytes trocado", "paginas trocado", "formato SDLKPX02",
                                     "dpi 200 no manifesto", "dpi 200 num cabeçalho", "sem a lista documentos",
                                     ".quadros a mais"])
def test_manifesto_que_nao_bate_para_antes_de_chamar(tmp_path, lotes_do_teste, estrago):
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:3])
    cliente.ler_manifesto(pasta, 150)  # a pasta boa passa
    _estragar(pasta, estrago)
    with pytest.raises(SystemExit):
        cliente.ler_manifesto(pasta, 150)
    with falso_da_340() as falso, iniciar(falso) as srv:
        with pytest.raises(SystemExit):
            cliente.rodar(config(srv, pasta), ambiente=AMBIENTE, amostrar_placa=False)
    assert falso.pedidos == []


def test_quadros_faltando_para(tmp_path):
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:3])
    (pasta / f"{DOCUMENTOS[1]['id']}.quadros").unlink()
    with pytest.raises(SystemExit):
        cliente.ler_manifesto(pasta, 150)


def test_pdf_na_pasta_para(tmp_path, lotes_do_teste):
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:3])
    (pasta / "x.pdf").write_bytes(b"so um nome, sem conteudo de PDF")
    with falso_da_340() as falso, iniciar(falso) as srv:
        with pytest.raises(SystemExit):
            cliente.rodar(config(srv, pasta), ambiente=AMBIENTE, amostrar_placa=False)
    assert falso.pedidos == []


def _sobra_na_pasta(pasta: Path, sobra: str) -> None:
    if sobra == "subpasta":
        (pasta / "subpasta").mkdir()
    elif sobra == "subpasta com .quadros":
        (pasta / "outra.quadros").mkdir()
    else:
        (pasta / sobra).write_bytes(b"conteudo ficticio")


@pytest.mark.parametrize("sobra", ["notas.txt", "X.PDF", "manifesto.json.bak", "LAUDO.QUADROS", "sem_extensao",
                                   "subpasta", "subpasta com .quadros"])
def test_pasta_so_com_manifesto_e_quadros(tmp_path, lotes_do_teste, sobra):
    # Ajuste (3): na pasta da rodada só entram manifesto.json e arquivos .quadros.
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:2])
    _sobra_na_pasta(pasta, sobra)
    with pytest.raises(SystemExit):
        cliente.ler_manifesto(pasta, 150)
    with falso_da_340() as falso, iniciar(falso) as srv:
        with pytest.raises(SystemExit):
            cliente.rodar(config(srv, pasta), ambiente=AMBIENTE, amostrar_placa=False)
    assert falso.pedidos == []


def test_chave_repetida_no_ambiente_para_antes_de_ler(tmp_path, lotes_do_teste):
    # Ajuste (1): ambiente que repete uma chave das entradas para antes de qualquer página.
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:2])
    with falso_da_340() as falso, iniciar(falso) as srv:
        for chave in ("servico", "lote", "leitor_sha256"):
            with pytest.raises(SystemExit):
                cliente.rodar(config(srv, pasta), ambiente={**AMBIENTE, chave: {}}, amostrar_placa=False)
    assert falso.pedidos == []


def test_pdf_sha256_diferente_do_lote_registrado_para(tmp_path):
    # Ajuste (5): o manifesto bate com os arquivos, mas um pdf_sha256 não é o de poc/testes/lotes/<lote>.json.
    documentos = [dict(d) for d in DOCUMENTOS]
    documentos[5]["pdf_sha256"] = sha256(b"outro pdf ficticio")
    pasta = montar_pasta(tmp_path, documentos)
    cliente.ler_manifesto(pasta, 150)
    with falso_da_340() as falso, iniciar(falso) as srv:
        with pytest.raises(SystemExit):
            cliente.rodar(config(srv, pasta), ambiente=AMBIENTE, amostrar_placa=False)
    assert falso.pedidos == []


def test_documento_do_lote_registrado_faltando_para(tmp_path):
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:23])
    with falso_da_340() as falso, iniciar(falso) as srv:
        with pytest.raises(SystemExit):
            cliente.rodar(config(srv, pasta), ambiente=AMBIENTE, amostrar_placa=False)
    assert falso.pedidos == []


def test_lote_sem_registro_para(tmp_path):
    lote = "L-20991231-99"  # não existe em poc/testes/lotes
    assert not (POC / "testes/lotes" / f"{lote}.json").exists()
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:2], lote=lote)
    with falso_da_340() as falso, iniciar(falso) as srv:
        with pytest.raises(SystemExit):
            cliente.rodar(config(srv, pasta, lote=lote), ambiente=AMBIENTE, amostrar_placa=False)
    assert falso.pedidos == []


def test_pasta_dos_lotes_e_a_de_poc():
    assert Path(cliente.PASTA_LOTES).resolve() == (POC / "testes/lotes").resolve()


def test_proxy_do_ambiente_e_ignorado(tmp_path, monkeypatch, lotes_do_teste):
    # Ajuste (6): com proxy no ambiente, nada do cliente passa por ele.
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:2])
    with servidor_que_grava(502) as proxy:
        for nome in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
            monkeypatch.setenv(nome, proxy.url)
        for nome in ("NO_PROXY", "no_proxy"):
            monkeypatch.delenv(nome, raising=False)
        with falso_da_340() as falso, iniciar(falso) as srv:
            cfg = config(srv, pasta)
            # Controle: com este ambiente, o abridor comum do urllib iria pelo proxy.
            try:
                urllib.request.build_opener().open(cfg.url_servico + "/saude", timeout=10).close()
            except urllib.error.HTTPError:
                pass
            assert len(proxy.pedidos) == 1
            registro = cliente.rodar(cfg, ambiente=AMBIENTE, amostrar_placa=False)
        assert len(proxy.pedidos) == 1  # só o do controle
    assert registro["resumo"]["respostas_aproveitaveis"] == 2 and len(falso.pedidos) == 2


def test_redirecionamento_e_recusado(tmp_path, lotes_do_teste):
    # Ajuste (6): um 302 do "serviço" não é seguido; o código nunca chega ao outro endereço.
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:1])
    with servidor_que_grava(200) as destino, \
            servidor_que_grava(302, [("Location", destino.url + "/versao")]) as desvio:
        cfg = cliente.ConfigRodada(
            rodada="R-TESTE", lote=LOTE, pasta=pasta, dpi=150, url_servico=desvio.url, codigo=secrets.token_hex(32),
            modelo=MODELO, paralelo=1, preco_hora=None, fonte_preco=None, observacao="", imagem_servico=None,
            leitor=LEITOR)
        # Controle: o abridor comum do urllib segue o redirecionamento.
        comum = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        comum.open(urllib.request.Request(desvio.url + "/versao"), timeout=10).close()
        assert len(destino.pedidos) == 1
        destino.pedidos.clear()
        desvio.pedidos.clear()
        assert cliente._chamar(cfg, "GET", "/versao")[0] == 302
        assert cliente._chamar(cfg, "POST", "/ler-pagina", b"quadro ficticio")[0] == 302
        with pytest.raises(SystemExit):
            cliente.rodar(cfg, ambiente=AMBIENTE, amostrar_placa=False)
        assert len(desvio.pedidos) == 3
        assert all(p["autorizacao"] == "Bearer " + cfg.codigo for p in desvio.pedidos)
    assert destino.pedidos == []


def test_lote_diferente_do_manifesto_para(tmp_path, lotes_do_teste):
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:2])
    with falso_da_340() as falso, iniciar(falso) as srv:
        with pytest.raises(SystemExit):
            cliente.rodar(config(srv, pasta, lote="L-20261121-05"), ambiente=AMBIENTE, amostrar_placa=False)
    assert falso.pedidos == []


def test_pedido_diferente_do_servico_para_antes_de_ler(tmp_path, lotes_do_teste):
    # Um leitor cujo PEDIDO_V3 não é o do serviço: /versao diz outro SHA-256 e nenhuma página sai.
    leitor = tmp_path / "ler_laudos_alterado.py"
    leitor.write_bytes(LEITOR.read_bytes() + b'\nPEDIDO_V3 = PEDIDO_V3 + " "\n')
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:2])
    with falso_da_340() as falso, iniciar(falso) as srv:
        with pytest.raises(SystemExit):
            cliente.rodar(config(srv, pasta, leitor=leitor), ambiente=AMBIENTE, amostrar_placa=False)
    assert falso.pedidos == []


def test_codigo_errado_para_antes_de_ler(tmp_path, lotes_do_teste):
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:2])
    with falso_da_340() as falso, iniciar(falso) as srv:
        cfg = config(srv, pasta)
        cfg.codigo = secrets.token_hex(32)
        with pytest.raises(SystemExit) as erro:
            cliente.rodar(cfg, ambiente=AMBIENTE, amostrar_placa=False)
    assert cfg.codigo not in str(erro.value) and falso.pedidos == []


def test_config_recusa_codigo_e_endereco_fora_da_forma(tmp_path):
    base = dict(rodada="R-TESTE", lote=LOTE, pasta=tmp_path, dpi=150, url_servico="http://127.0.0.1:8100",
                codigo=secrets.token_hex(32), modelo=MODELO, paralelo=1, preco_hora=None, fonte_preco=None,
                observacao="", imagem_servico=None, leitor=LEITOR)
    cfg = cliente.ConfigRodada(**base)
    assert base["codigo"] not in repr(cfg)
    # Ajustes (2) e (4): paralelo até 32; serviço só em 127.0.0.1 ou na faixa interna 10.10.0.0/16.
    for campo, valor in (("paralelo", 32), ("url_servico", "http://10.10.0.5:8100"),
                         ("url_servico", "http://10.10.255.254:8100/"), ("url_servico", "http://127.0.0.1:8100")):
        cliente.ConfigRodada(**{**base, campo: valor})
    recusas = [("codigo", "curto"), ("codigo", "a" * 31 + " "), ("url_servico", "https://127.0.0.1:8100"),
               ("url_servico", "http://127.0.0.1:8100/ler-pagina"), ("url_servico", "http://u:s@127.0.0.1:8100"),
               ("url_servico", "http://127.0.0.1"), ("paralelo", 0), ("paralelo", 33), ("dpi", 49),
               ("lote", "../L-20261121-04"), ("lote", "")]
    recusas += [("url_servico", url) for url in (
        "http://localhost:8100", "http://leitura.interna:8100", "http://10.10.0.5.nip.io:8100",
        "http://8.8.8.8:8100", "http://10.11.0.5:8100", "http://10.9.255.255:8100", "http://192.168.0.10:8100",
        "http://172.16.0.1:8100", "http://127.0.0.2:8100", "http://0.0.0.0:8100", "http://[::1]:8100",
        "http://[::ffff:10.10.0.5]:8100", "http://0x7f000001:8100", "http://2130706433:8100", "http://127.1:8100",
        "http://010.010.000.005:8100")]
    for campo, valor in recusas:
        with pytest.raises(ValueError) as erro:
            cliente.ConfigRodada(**{**base, campo: valor})
        assert base["codigo"] not in str(erro.value), (campo, valor)


LEITOR_SEM_PLACA = '''

# Acrescentado pelo teste: o ambiente e o amostrador sem placa, sem docker e sem rede.
def ambiente_vllm(modelo):
    return {"maquina": {"tipo": "ficticia"}, "servidor": {"programa": "vllm", "versao": "0.34.0"},
            "modelo": {"nome": modelo, "contexto_maximo": 16384}}


class AmostradorDaPlaca(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.parar = threading.Event()
        self.memoria, self.uso = [1234.0], [56.0]

    def run(self):
        self.parar.wait(60)
'''


def test_main_le_o_codigo_do_arquivo_e_grava_o_registro(tmp_path, capsys, lotes_do_teste):
    leitor = tmp_path / "ler_laudos_sem_placa.py"
    leitor.write_bytes(LEITOR.read_bytes() + LEITOR_SEM_PLACA.encode("utf-8"))
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:2])
    arquivo_codigo = tmp_path / "codigo"
    saida = tmp_path / "saida" / "R-TESTE.json"
    with falso_da_340() as falso, iniciar(falso) as srv:
        codigo = srv.config.codigo.decode("ascii")
        arquivo_codigo.write_text(codigo + "\n", encoding="ascii")
        argv = ["--rodada", "R-TESTE", "--lote", LOTE, "--quadros", str(pasta), "--dpi", "150",
                "--servico", "http://127.0.0.1:%d" % srv.server_address[1], "--codigo-arquivo", str(arquivo_codigo),
                "--modelo", MODELO, "--paralelo", "2", "--preco-hora", "0.7068", "--fonte-preco", "fictícia",
                "--observacao", "teste", "--imagem-servico", "sha256:imagem-ficticia", "--leitor", str(leitor),
                "--saida", str(saida)]
        # Ajuste (2): mais de 32 ao mesmo tempo é recusado antes de qualquer chamada.
        assert cliente.main([("33" if a == "2" else a) for a in argv]) == 2
        assert falso.pedidos == [] and not saida.exists()
        assert cliente.main(argv) == 0
        assert codigo not in " ".join(argv)
        # Não sobrescreve um registro que já existe.
        assert cliente.main(argv) == 2
    texto = saida.read_text(encoding="utf-8")
    registro = json.loads(texto)
    assert codigo not in texto
    assert registro["resumo"]["respostas_aproveitaveis"] == 2
    assert registro["entradas"]["parametros"]["num_ctx"] == 16384
    assert registro["resumo"]["placa"] == {"memoria_pico_mib": 1234.0, "uso_medio_pct": 56.0, "amostras": 1}
    assert registro["entradas"]["leitor_sha256"] == sha256(leitor.read_bytes())
    saidas = capsys.readouterr()
    assert codigo not in saidas.out + saidas.err
    assert len(falso.pedidos) == 2


def test_main_sem_codigo_valido_nao_chama(tmp_path, monkeypatch):
    pasta = montar_pasta(tmp_path, DOCUMENTOS[:1])
    arquivo_codigo = tmp_path / "codigo"
    arquivo_codigo.write_text("curto\n", encoding="ascii")
    monkeypatch.delenv("LEITURA_CODIGO_ARQUIVO", raising=False)
    with falso_da_340() as falso, iniciar(falso) as srv:
        base = ["--rodada", "R-TESTE", "--lote", LOTE, "--quadros", str(pasta), "--dpi", "150",
                "--servico", "http://127.0.0.1:%d" % srv.server_address[1], "--modelo", MODELO,
                "--leitor", str(LEITOR), "--saida", str(tmp_path / "R.json")]
        assert cliente.main(base + ["--codigo-arquivo", str(arquivo_codigo)]) == 2
        assert cliente.main(base + ["--codigo-arquivo", str(tmp_path / "nao_existe")]) == 2
        assert cliente.main(base) == 2  # nem argumento nem variável
    assert falso.pedidos == [] and not (tmp_path / "R.json").exists()
