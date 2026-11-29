"""Testes do medidor ponta a ponta da caixa (Tarefa 15).

Tudo local, sem nuvem: as contas (percentil 95 e resumo), a conferência dos lotes pelo
registro, o cliente HTTP contra o serviço de verdade com o executor falso, os quadros
gravados para a leitura e o `principal` com um ambiente falso. Os PDFs são textos
fictícios de poucos bytes, e os quadros saem do executor falso.
"""

import hashlib
import io
import json
import os
import secrets
import shutil
import socket
import stat
import struct
import subprocess
import threading
from pathlib import Path

import pytest

from ia.caixa.dentro.dentro import bloco_de_estado
from ia.caixa.hospedeiro.abridor import Abridor
from ia.caixa.hospedeiro.envelope import PRONTO, RECUSA
from ia.caixa.hospedeiro.servico import criar_servidor
from ia.caixa.limites import LIMITES, Limites
from ia.caixa.testes import gerar_pdfs
from ia.caixa.testes import medir_ponta_a_ponta as medir
from ia.caixa.testes.executor_falso import ExecutorFalso
from ia.caixa.testes.medir_ponta_a_ponta import (
    Resposta,
    conferir_lote,
    enviar,
    percentil_95,
    resumir,
)
from ia.comum import pontos

PDF_FICTICIO = b"%PDF-1.7\n% documento ficticio de teste\n%%EOF\n"
VERSAO = {"versao": "0123456789abcdef", "isolamento": "microvm", "formato": "SDLKPX01",
          "envelope": 1, "limites": {"dpi": 200}}


# Apoio


def _sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def _lote(pasta, nome: str, documentos: dict, registro=None):
    """Grava os PDFs `documentos` ({id: bytes}) em `pasta` e o registro do lote; devolve o
    caminho do registro."""
    pasta.mkdir(parents=True, exist_ok=True)
    for doc_id, dados in documentos.items():
        (pasta / f"{doc_id}.pdf").write_bytes(dados)
    registro = registro or pasta.parent / f"{nome}.json"
    texto = {"lote": nome, "total_documentos": len(documentos),
             "documentos": [{"id": doc_id, "pdf_sha256": _sha(dados)}
                            for doc_id, dados in documentos.items()]}
    registro.write_text(json.dumps(texto, ensure_ascii=False), encoding="utf-8")
    return registro


def _porta_livre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def codigo():
    return secrets.token_urlsafe(32)


@pytest.fixture
def subir(codigo):
    """Sobe o serviço de verdade em 127.0.0.1 com o abridor dado; devolve a URL."""
    servidores = []

    def _subir(abridor):
        srv = None
        for _ in range(20):
            try:
                srv = criar_servidor(abridor, codigo.encode("ascii"), VERSAO,
                                     ("127.0.0.1", _porta_livre()), registrar=[].append)
                break
            except OSError:
                continue
        assert srv is not None, "nenhuma porta livre"
        linha = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05},
                                 daemon=True)
        linha.start()
        servidores.append((srv, linha))
        host, porta = srv.server_address[:2]
        return f"http://{host}:{porta}"

    yield _subir
    for srv, linha in servidores:
        srv.shutdown()
        srv.server_close()
        linha.join(5)


# Contas


def test_percentil_95():
    assert percentil_95([float(v) for v in range(1, 21)]) == 19
    assert percentil_95([5.0]) == 5
    # A ordem de entrada não importa.
    assert percentil_95([float(v) for v in range(20, 0, -1)]) == 19


@pytest.mark.parametrize("n", range(1, 201))
def test_percentil_95_e_o_teto_inteiro(n):
    # ordenados[max(0, ceil(0.95 * n) - 1)], com o teto em inteiros (sem erro de float).
    valores = [float(v) for v in range(1, n + 1)]
    assert percentil_95(valores) == valores[max(0, -(-95 * n // 100) - 1)]


def test_percentil_95_vazio():
    with pytest.raises(ValueError):
        percentil_95([])


def test_resumir():
    medidas = [{"lote": "L-A", "passada": 1, "ms": v} for v in (12.0, 3.0, 7.0, 30.0, 18.0, 9.0)]
    assert resumir(medidas) == [{"lote": "L-A", "passada": 1, "n": 6, "mediana_ms": 10.5,
                                 "percentil_95_ms": 30.0, "pior_ms": 30.0}]


def test_resumir_por_lote_e_passada_na_ordem_em_que_aparecem():
    medidas = ([{"lote": "L-B", "passada": 1, "ms": v} for v in (5.0, 7.0)]
               + [{"lote": "L-A", "passada": 1, "ms": v} for v in (30.0, 10.0, 20.0)]
               + [{"lote": "L-B", "passada": 2, "ms": 11.0}])
    assert resumir(medidas) == [
        {"lote": "L-B", "passada": 1, "n": 2, "mediana_ms": 6.0, "percentil_95_ms": 7.0,
         "pior_ms": 7.0},
        {"lote": "L-A", "passada": 1, "n": 3, "mediana_ms": 20.0, "percentil_95_ms": 30.0,
         "pior_ms": 30.0},
        {"lote": "L-B", "passada": 2, "n": 1, "mediana_ms": 11.0, "percentil_95_ms": 11.0,
         "pior_ms": 11.0},
    ]


# Conferência do lote


def test_conferir_lote_aceita(tmp_path):
    documentos = {"laudo_b": PDF_FICTICIO + b"b", "laudo_a": PDF_FICTICIO + b"a"}
    registro = _lote(tmp_path / "L-TESTE", "L-TESTE", documentos)
    assert conferir_lote(tmp_path / "L-TESTE", registro) == [
        tmp_path / "L-TESTE" / "laudo_a.pdf", tmp_path / "L-TESTE" / "laudo_b.pdf"]


def test_conferir_lote_recusa_sha_diferente(tmp_path):
    documentos = {"laudo_a": PDF_FICTICIO + b"a", "laudo_b": PDF_FICTICIO + b"b"}
    registro = _lote(tmp_path / "L-TESTE", "L-TESTE", documentos)
    (tmp_path / "L-TESTE" / "laudo_b.pdf").write_bytes(PDF_FICTICIO + b"outro")
    with pytest.raises(SystemExit) as erro:
        conferir_lote(tmp_path / "L-TESTE", registro)
    assert str(erro.value) == "LOTE NÃO CONFERE: L-TESTE laudo_b"


def test_conferir_lote_recusa_pdf_que_falta(tmp_path):
    registro = _lote(tmp_path / "L-TESTE", "L-TESTE", {"laudo_a": PDF_FICTICIO})
    (tmp_path / "L-TESTE" / "laudo_a.pdf").unlink()
    with pytest.raises(SystemExit) as erro:
        conferir_lote(tmp_path / "L-TESTE", registro)
    assert str(erro.value) == "LOTE NÃO CONFERE: L-TESTE laudo_a"


def test_conferir_lote_recusa_id_que_sai_da_pasta(tmp_path):
    # O PDF de fora existe e tem o SHA-256 registrado: só a forma do id o barra.
    fora = PDF_FICTICIO + b"fora da pasta"
    (tmp_path / "fora.pdf").write_bytes(fora)
    (tmp_path / "L-TESTE").mkdir()
    registro = tmp_path / "L-TESTE.json"
    registro.write_text(json.dumps({"lote": "L-TESTE", "documentos": [
        {"id": "../fora", "pdf_sha256": _sha(fora)}]}), encoding="utf-8")
    with pytest.raises(SystemExit) as erro:
        conferir_lote(tmp_path / "L-TESTE", registro)
    assert str(erro.value).startswith("LOTE NÃO CONFERE: L-TESTE ")


@pytest.mark.parametrize("estragar", ["sem_documentos", "id_com_caminho", "repetido",
                                      "total_diferente", "nao_e_json"])
def test_conferir_lote_recusa_registro_fora_da_forma(tmp_path, estragar):
    registro = _lote(tmp_path / "L-TESTE", "L-TESTE", {"laudo_a": PDF_FICTICIO})
    dados = json.loads(registro.read_text(encoding="utf-8"))
    if estragar == "sem_documentos":
        dados["documentos"] = []
    elif estragar == "id_com_caminho":
        dados["documentos"][0]["id"] = "../laudo_a"
    elif estragar == "repetido":
        dados["documentos"].append(dict(dados["documentos"][0]))
        dados["total_documentos"] = 2
    elif estragar == "total_diferente":
        dados["total_documentos"] = 5
    texto = "{ isto não é json" if estragar == "nao_e_json" else json.dumps(dados)
    registro.write_text(texto, encoding="utf-8")
    with pytest.raises(SystemExit) as erro:
        conferir_lote(tmp_path / "L-TESTE", registro)
    assert str(erro.value).startswith("LOTE NÃO CONFERE: ")


# Cliente HTTP, contra o serviço de verdade com o executor falso


def test_enviar_200_confere_os_quadros_e_guarda(tmp_path, subir, codigo):
    url = subir(Abridor(ExecutorFalso(["pronto:3"], tmp_path / "maquinas"), LIMITES,
                        registrar=[].append))
    destino = tmp_path / "quadros" / "laudo.quadros"
    destino.parent.mkdir()
    r = enviar(url, codigo, PDF_FICTICIO, "t15-teste-1", guardar_em=destino)
    assert isinstance(r, Resposta)
    assert (r.status, r.motivo, r.paginas) == (200, None, 3)
    dados = destino.read_bytes()
    assert r.bytes == len(dados) and r.sha256 == _sha(dados)
    assert [cab.pagina for cab, _ in pontos.ler_quadros(io.BytesIO(dados))] == [1, 2, 3]
    assert r.ms > 0
    # Nada de arquivo pela metade na pasta (a leitura só aceita manifesto e .quadros).
    assert sorted(p.name for p in destino.parent.iterdir()) == ["laudo.quadros"]


def test_enviar_422_traz_o_motivo_e_nao_guarda(tmp_path, subir, codigo):
    url = subir(Abridor(ExecutorFalso(["recusa:senha_de_abertura"], tmp_path / "maquinas"),
                        LIMITES, registrar=[].append))
    destino = tmp_path / "laudo.quadros"
    r = enviar(url, codigo, PDF_FICTICIO, "t15-teste-2", guardar_em=destino)
    assert (r.status, r.motivo, r.paginas, r.sha256) == (422, "senha_de_abertura", None, None)
    assert not destino.exists()


def test_enviar_codigo_errado_401(tmp_path, subir):
    url = subir(Abridor(ExecutorFalso(["pronto:1"], tmp_path / "maquinas"), LIMITES,
                        registrar=[].append))
    r = enviar(url, secrets.token_urlsafe(32), PDF_FICTICIO, "t15-teste-3")
    assert (r.status, r.motivo) == (401, "nao_autorizado")


def test_enviar_corpo_grande_recebe_a_recusa_sem_mandar_tudo(tmp_path, subir, codigo):
    # O serviço responde 422 grande_demais pelo Content-Length, sem ler o corpo: o cliente
    # para de mandar e lê a resposta, em vez de cair com o soquete fechado.
    lim = Limites(entrada_max_bytes=4096)
    url = subir(Abridor(ExecutorFalso(["pronto:1"], tmp_path / "maquinas"), lim,
                        registrar=[].append))
    grande = PDF_FICTICIO + bytes(8 * 1024 * 1024)
    r = enviar(url, codigo, grande, "t15-teste-4")
    assert (r.status, r.motivo) == (422, "grande_demais")


def test_enviar_200_com_quadros_estragados_vira_motivo_do_cliente(tmp_path, subir, codigo):
    url = subir(Abridor(ExecutorFalso(["lixo"], tmp_path / "maquinas"), LIMITES,
                        registrar=[].append))
    # O abridor recusa o lixo (nao_abriu): o cliente nunca vê quadro estragado com 200.
    r = enviar(url, codigo, PDF_FICTICIO, "t15-teste-5")
    assert (r.status, r.motivo) == (422, "nao_abriu")


class _RespostaFalsa:
    """Uma resposta 200 com o corpo e os cabeçalhos dados."""
    status = 200

    def __init__(self, corpo, cabecalhos):
        self._corpo = corpo
        self._cabecalhos = cabecalhos

    def getheader(self, nome, padrao=None):
        return self._cabecalhos.get(nome, padrao)

    def read(self, n=-1):
        if n is None or n < 0:
            n = len(self._corpo)
        pedaco, self._corpo = self._corpo[:n], self._corpo[n:]
        return pedaco


def test_ler_resposta_200_estragada(tmp_path):
    # Um 200 cujo corpo não é "pontos crus v1" não passa: motivo do cliente, sem arquivo.
    _Falsa = _RespostaFalsa
    bom = pontos.montar_cabecalho(2, 1, 1, 1, 200) + bytes(6)
    destino = tmp_path / "x.quadros"
    casos = [
        (bom[:-1], {"Content-Length": str(len(bom) - 1), "X-Total-Paginas": "1",
                    "X-Quadros-Sha256": _sha(bom[:-1])}, "cliente: quadros fora do formato (truncado)"),
        (bom, {"Content-Length": str(len(bom)), "X-Total-Paginas": "2",
               "X-Quadros-Sha256": _sha(bom)}, "cliente: X-Total-Paginas diferente dos quadros"),
        (bom, {"Content-Length": str(len(bom)), "X-Total-Paginas": "1",
               "X-Quadros-Sha256": "0" * 64}, "cliente: X-Quadros-Sha256 diferente dos quadros"),
        (bom, {"Content-Length": str(len(bom) + 5), "X-Total-Paginas": "1",
               "X-Quadros-Sha256": _sha(bom)}, "cliente: Content-Length diferente do corpo"),
    ]
    for corpo, cabecalhos, motivo in casos:
        r = medir._ler_resposta(_Falsa(corpo, cabecalhos), destino, 0.0)
        assert r.status == 200 and r.motivo == motivo, (r, motivo)
        assert not destino.exists()
        assert not any(tmp_path.iterdir())
    r = medir._ler_resposta(_Falsa(bom, {"Content-Length": str(len(bom)), "X-Total-Paginas": "1",
                                         "X-Quadros-Sha256": _sha(bom)}), destino, 0.0)
    assert (r.status, r.motivo, r.paginas, r.sha256, r.bytes) == (200, None, 1, _sha(bom), len(bom))
    assert destino.read_bytes() == bom


@pytest.mark.parametrize("url", ["http://10.0.0.5:8090", "https://127.0.0.1:8090",
                                 "http://localhost:8090", "http://127.0.0.1",
                                 "http://127.0.0.1:8090/abrir?x=1", "http://usuario@127.0.0.1:8090"])
def test_enviar_so_para_o_servico_local(url, codigo):
    with pytest.raises(ValueError):
        enviar(url, codigo, PDF_FICTICIO, "t15-teste-6")


def test_enviar_recusa_codigo_fora_da_forma():
    with pytest.raises(ValueError) as erro:
        enviar("http://127.0.0.1:8090", "curto", PDF_FICTICIO, "t15-teste-7")
    assert "curto" not in str(erro.value)


# Jaulas: primeiro pelo /proc/<pid>/root do contêiner, o docker exec só se aquele falhar


def _proc_com_jaulas(tmp_path, pid, nomes):
    pasta = tmp_path / "proc" / str(pid) / "root" / "run" / "caixa" / "jaulas" / "firecracker"
    pasta.mkdir(parents=True)
    for nome in nomes:
        (pasta / nome).mkdir()
    return tmp_path / "proc"


class _Comandos:
    """Executor de comandos falso: `docker inspect` devolve `pid`, `docker exec` devolve `exec_`."""

    def __init__(self, pid=b"4242\n", exec_=b"", codigo_do_inspect=0, codigo_do_exec=0):
        self.pid = pid
        self.exec_ = exec_
        self.codigo_do_inspect = codigo_do_inspect
        self.codigo_do_exec = codigo_do_exec
        self.chamadas = []

    def __call__(self, comando, **opcoes):
        self.chamadas.append(list(comando))
        assert opcoes.get("stdin") == subprocess.DEVNULL
        if comando[:2] == ["docker", "inspect"]:
            return subprocess.CompletedProcess(comando, self.codigo_do_inspect, self.pid, b"erro do inspect")
        if comando[:2] == ["docker", "exec"]:
            return subprocess.CompletedProcess(comando, self.codigo_do_exec, self.exec_, b"erro do exec")
        raise AssertionError(comando)


def test_listar_jaulas_pelo_proc_primeiro(tmp_path):
    raiz_proc = _proc_com_jaulas(tmp_path, 4242, ["0123456789abcdef0123456789abcdef"])
    comandos = _Comandos()
    jaulas, como = medir.listar_jaulas("caixa", executar=comandos, raiz_proc=raiz_proc)
    assert (jaulas, como) == (["0123456789abcdef0123456789abcdef"], "proc")
    assert comandos.chamadas == [["docker", "inspect", "-f", "{{.State.Pid}}", "caixa"]]


def test_listar_jaulas_vazia_pelo_proc(tmp_path):
    raiz_proc = _proc_com_jaulas(tmp_path, 4242, [])
    comandos = _Comandos()
    assert medir.listar_jaulas("caixa", executar=comandos, raiz_proc=raiz_proc) == ([], "proc")
    assert not any(c[:2] == ["docker", "exec"] for c in comandos.chamadas)


@pytest.mark.parametrize("problema", ["inspect_falha", "pid_zero", "pid_texto", "sem_pasta"])
def test_listar_jaulas_cai_para_o_docker_exec(tmp_path, problema):
    raiz_proc = _proc_com_jaulas(tmp_path, 4242, ["a" * 32])
    # Uma pasta para o pid 0 também: só a recusa do pid 0 leva ao docker exec.
    _proc_com_jaulas(tmp_path / "zero", 0, ["c" * 32])
    shutil.copytree(tmp_path / "zero" / "proc" / "0", raiz_proc / "0")
    comandos = _Comandos(exec_=b"b" * 32 + b"\n")
    if problema == "inspect_falha":
        comandos.codigo_do_inspect = 1
    elif problema == "pid_zero":
        comandos.pid = b"0\n"
    elif problema == "pid_texto":
        comandos.pid = b"<no value>\n"
    else:
        comandos.pid = b"5151\n"
    jaulas, como = medir.listar_jaulas("caixa", executar=comandos, raiz_proc=raiz_proc)
    assert jaulas == ["b" * 32]
    assert como.startswith("docker exec (o /proc falhou: ")
    assert comandos.chamadas[-1] == ["docker", "exec", "caixa", "/usr/bin/python3", "-I", "-B", "-S", "-c",
                                     medir.LISTAR_JAULAS, medir.PASTA_DAS_JAULAS]


CAMINHO_DAS_JAULAS = ["run", "run/caixa", "run/caixa/jaulas", "run/caixa/jaulas/firecracker"]


@pytest.mark.parametrize("meio", CAMINHO_DAS_JAULAS)
def test_listar_jaulas_ligacao_em_qualquer_prefixo_vai_para_o_exec(tmp_path, monkeypatch, meio):
    # Uma ligação simbólica absoluta em qualquer trecho depois de /proc/<pid>/root seria
    # resolvida pela raiz do hospedeiro: a listagem sairia do contêiner. Recusa e usa o exec.
    raiz_proc = _proc_com_jaulas(tmp_path, 4242, ["a" * 32])
    ligacao = raiz_proc / "4242" / "root" / meio
    original = os.lstat
    vistos = []

    def estado(caminho, *args, **kwargs):
        vistos.append(Path(caminho))
        resultado = original(caminho, *args, **kwargs)
        if Path(caminho) == ligacao:
            return os.stat_result((stat.S_IFLNK | 0o777,) + tuple(resultado)[1:])
        return resultado

    monkeypatch.setattr(medir, "_estado_sem_seguir", estado)
    comandos = _Comandos(exec_=b"b" * 32 + b"\n")
    jaulas, como = medir.listar_jaulas("caixa", executar=comandos, raiz_proc=raiz_proc)
    assert jaulas == ["b" * 32]
    assert como.startswith("docker exec (o /proc falhou: ")
    assert f"ligação simbólica em /{meio}" in como
    assert comandos.chamadas[-1][:2] == ["docker", "exec"]
    # Cada prefixo a partir de /proc/<pid>/root, em ordem, até a ligação (sem seguir nenhum).
    raiz = raiz_proc / "4242" / "root"
    ate = CAMINHO_DAS_JAULAS[:CAMINHO_DAS_JAULAS.index(meio) + 1]
    assert vistos == [raiz / prefixo for prefixo in ate]


def _ligacoes_funcionam(pasta) -> bool:
    try:
        (pasta / "teste-alvo").mkdir()
        os.symlink(pasta / "teste-alvo", pasta / "teste-ligacao", target_is_directory=True)
        return True
    except (OSError, NotImplementedError):
        return False


def test_listar_jaulas_com_ligacao_de_verdade_no_meio(tmp_path):
    if not _ligacoes_funcionam(tmp_path):
        pytest.skip("o sistema não deixa criar ligação simbólica aqui")
    # /run/caixa do "contêiner" aponta, por caminho absoluto, para uma pasta de fora com uma
    # "jaula": sem a conferência de cada prefixo, a listagem traria a de fora.
    fora = tmp_path / "fora" / "jaulas" / "firecracker"
    fora.mkdir(parents=True)
    (fora / ("f" * 32)).mkdir()
    run = tmp_path / "proc" / "4242" / "root" / "run"
    run.mkdir(parents=True)
    os.symlink(tmp_path / "fora", run / "caixa", target_is_directory=True)
    comandos = _Comandos(exec_=b"")
    jaulas, como = medir.listar_jaulas("caixa", executar=comandos, raiz_proc=tmp_path / "proc")
    assert jaulas == []
    assert "ligação simbólica em /run/caixa" in como and como.startswith("docker exec")


def test_listar_jaulas_sem_nenhum_caminho(tmp_path):
    comandos = _Comandos(codigo_do_inspect=1, codigo_do_exec=1)
    with pytest.raises(RuntimeError) as erro:
        medir.listar_jaulas("caixa", executar=comandos, raiz_proc=tmp_path / "proc")
    assert "/proc" in str(erro.value) and "docker exec" in str(erro.value)


def test_jaulas_vazias_registra_como_listou(cenario):
    argumentos, falso, pasta, _ = cenario
    falso.listar_jaulas = lambda conteiner: ([], "docker exec (o /proc falhou: teste)")
    assert medir.principal(argumentos, ambiente=_ambiente(falso)) == 0
    registro = json.loads((pasta / "saida" / "registro.json").read_bytes().decode("utf-8"))
    assert {j["como"] for j in registro["jaulas"]} == {"docker exec (o /proc falhou: teste)"}
    detalhes = [c["detalhe"] for c in registro["conferencias"] if c["nome"].startswith("jaulas depois de ")]
    assert detalhes and all("docker exec" in d for d in detalhes)


# O tempo para no fim da resposta; a gravação vem depois


def test_ms_para_antes_de_gravar(tmp_path, monkeypatch):
    eventos = []
    original_ms = medir._ms
    original_guardar = medir._guardar_os_quadros

    def ms(inicio):
        eventos.append("ms")
        return original_ms(inicio)

    def guardar(corpo, destino):
        eventos.append("guardar")
        return original_guardar(corpo, destino)

    monkeypatch.setattr(medir, "_ms", ms)
    monkeypatch.setattr(medir, "_guardar_os_quadros", guardar)
    bom = pontos.montar_cabecalho(2, 1, 1, 1, 200) + bytes(6)
    cabecalhos = {"Content-Length": str(len(bom)), "X-Total-Paginas": "1", "X-Quadros-Sha256": _sha(bom)}
    r = medir._ler_resposta(_RespostaFalsa(bom, cabecalhos), tmp_path / "x.quadros", 0.0)
    assert r.motivo is None and (tmp_path / "x.quadros").read_bytes() == bom
    assert eventos == ["ms", "guardar"]
    # Sem guardar: o mesmo tempo (até o fim da resposta) e nenhuma gravação.
    eventos.clear()
    medir._ler_resposta(_RespostaFalsa(bom, cabecalhos), None, 0.0)
    assert eventos == ["ms"]


def test_ler_resposta_confere_o_dpi(tmp_path):
    a_150 = pontos.montar_cabecalho(2, 1, 1, 1, 150) + bytes(6)
    cabecalhos = {"Content-Length": str(len(a_150)), "X-Total-Paginas": "1", "X-Quadros-Sha256": _sha(a_150)}
    r = medir._ler_resposta(_RespostaFalsa(a_150, cabecalhos), tmp_path / "x.quadros", 0.0)
    assert r.status == 200 and r.motivo == "cliente: quadro a 150 pontos por polegada, e o serviço é de 200"
    assert not any(tmp_path.iterdir())


# Manifesto dos quadros


def test_gravar_manifesto_de_quadros(tmp_path):
    documentos = [{"id": "b", "pdf_sha256": "1" * 64, "paginas": 2, "bytes": 40,
                   "quadros_sha256": "2" * 64},
                  {"id": "a", "pdf_sha256": "3" * 64, "paginas": 1, "bytes": 20,
                   "quadros_sha256": "4" * 64}]
    caminho = medir.gravar_manifesto_de_quadros(tmp_path, "L-TESTE", 200, "0123456789abcdef",
                                                "servico", documentos)
    assert caminho == tmp_path / "manifesto.json"
    dados = json.loads(caminho.read_bytes().decode("utf-8"))
    assert dados == {"lote": "L-TESTE", "dpi": 200, "formato": "SDLKPX01",
                     "versao_da_caixa": "0123456789abcdef", "origem": "servico",
                     "documentos": [documentos[1], documentos[0]]}
    assert caminho.read_bytes().endswith(b"\n")


@pytest.mark.parametrize("origem", ["outra", ""])
def test_gravar_manifesto_so_com_as_duas_origens(tmp_path, origem):
    with pytest.raises(ValueError):
        medir.gravar_manifesto_de_quadros(tmp_path, "L-TESTE", 200, "0123456789abcdef", origem, [])


# quadros_fora, com o executor de comandos trocado

# Saída pequena: o disco de saída esparso não precisa dos 2 GiB aqui.
LIM_PEQUENO = Limites(saida_max_bytes=1024 * 1024)


def test_quadros_fora_roda_por_chroot_e_desmonta_sempre(tmp_path):
    raiz = tmp_path / "raiz"
    for pasta in ("proc", "dev", "trabalho", "caixa"):
        (raiz / pasta).mkdir(parents=True)
    corpo = pontos.montar_cabecalho(2, 1, 1, 1, 200) + bytes(6)
    comandos = []

    def executar(comando, **opcoes):
        comandos.append(list(comando))
        if medir.CHROOT in comando:
            # O "dentro.py": lê o disco de entrada e escreve o bloco de estado e os quadros.
            argumentos = comando[comando.index("--entrada"):]
            entrada = raiz / argumentos[1].lstrip("/")
            saida = raiz / argumentos[3].lstrip("/")
            pedido = entrada.read_bytes()[:48]
            assert pedido[:8] == b"SDLKEN01"
            assert struct.unpack_from("<I", pedido, 24)[0] == 200
            with open(saida, "r+b") as arquivo:
                arquivo.write(bloco_de_estado(PRONTO, None, 1, len(corpo)) + corpo)
        return subprocess.CompletedProcess(comando, 0, b"", b"")

    sha = medir.quadros_fora(raiz, PDF_FICTICIO, LIM_PEQUENO, executar=executar)
    assert sha == _sha(corpo)
    nomes = [c[0] for c in comandos]
    assert nomes == [medir.MOUNT, medir.MOUNT, medir.MOUNT, medir.UNSHARE,
                     medir.UMOUNT, medir.UMOUNT, medir.UMOUNT]
    assert comandos[0] == [medir.MOUNT, "-t", "proc", "-o", "nosuid,nodev,noexec", "proc", str(raiz / "proc")]
    assert comandos[1] == [medir.MOUNT, "--bind", "/dev", str(raiz / "dev")]
    assert comandos[2][:3] == [medir.MOUNT, "-t", "tmpfs"] and comandos[2][-1] == str(raiz / "trabalho")
    assert "noexec" in comandos[2][4] and "mode=0700" in comandos[2][4]
    # Num espaço de rede vazio, pelo chroot, com o python3 da raiz em modo isolado.
    assert comandos[3][:6] == [medir.UNSHARE, "--net", medir.CHROOT, str(raiz), "/usr/bin/python3", "-I"]
    assert comandos[3][6:9] == ["-B", "-S", "/caixa/dentro.py"]
    assert [c[-1] for c in comandos[4:]] == [str(raiz / "trabalho"), str(raiz / "dev"),
                                             str(raiz / "proc")]


def test_quadros_fora_desmonta_mesmo_com_recusa(tmp_path):
    raiz = tmp_path / "raiz"
    for pasta in ("proc", "dev", "trabalho"):
        (raiz / pasta).mkdir(parents=True)
    comandos = []

    def executar(comando, **opcoes):
        comandos.append(list(comando))
        if medir.CHROOT in comando:
            argumentos = comando[comando.index("--entrada"):]
            saida = raiz / argumentos[3].lstrip("/")
            with open(saida, "r+b") as arquivo:
                arquivo.write(bloco_de_estado(RECUSA, "nao_abriu", 0, 0))
        return subprocess.CompletedProcess(comando, 0, b"", b"")

    with pytest.raises(RuntimeError) as erro:
        medir.quadros_fora(raiz, PDF_FICTICIO, LIM_PEQUENO, executar=executar)
    assert "nao_abriu" in str(erro.value)
    assert [c[0] for c in comandos[-3:]] == [medir.UMOUNT] * 3


def test_quadros_fora_nao_escreve_sem_o_tmpfs(tmp_path):
    raiz = tmp_path / "raiz"
    for pasta in ("proc", "dev", "trabalho"):
        (raiz / pasta).mkdir(parents=True)
    comandos = []

    def executar(comando, **opcoes):
        comandos.append(list(comando))
        if comando[0] == medir.MOUNT and comando[-1].endswith("trabalho"):
            return subprocess.CompletedProcess(comando, 32, b"", b"mount falhou")
        return subprocess.CompletedProcess(comando, 0, b"", b"")

    with pytest.raises(RuntimeError):
        medir.quadros_fora(raiz, PDF_FICTICIO, LIM_PEQUENO, executar=executar)
    assert not any((raiz / "trabalho").iterdir())
    assert not any(medir.CHROOT in c for c in comandos)
    # Desmonta o que montou (proc e dev), na ordem inversa.
    assert [c for c in comandos if c[0] == medir.UMOUNT] == [
        [medir.UMOUNT, str(raiz / "dev")], [medir.UMOUNT, str(raiz / "proc")]]


# principal, com um ambiente falso


# L-20261121-01: 49 páginas em 24 laudos de 1 a 3 páginas (como no lote registrado).
_PAGINAS_DO_01 = [1, 2, 3] * 8
_PAGINAS_DO_01[0] = 2
LOTES_DO_TESTE = {
    "L-20261121-04": {f"crianca{n:02d}_laudo01": 1 for n in range(1, 25)},
    "L-20261121-01": {f"crianca{n:02d}_laudo01": _PAGINAS_DO_01[n - 1] for n in range(1, 25)},
    "L-20261121-05": {f"crianca{n:02d}_laudo01": 1 for n in range(1, 25)},
    "L-20261121-06": {f"crianca{n:02d}_laudo01": 1 for n in range(1, 25)},
}
assert sum(LOTES_DO_TESTE["L-20261121-01"].values()) == 49


class _AmbienteFalso:
    """Faz o papel do serviço, do docker exec, do chroot e da máquina."""

    def __init__(self, paginas_por_pdf: dict, esperado_adverso: dict):
        self.paginas_por_pdf = paginas_por_pdf      # sha do pdf: páginas
        self.esperado_adverso = esperado_adverso    # sha do pdf: páginas ou motivo
        self.pedidos = []
        self.jaulas = []
        self.rajada_503 = 2
        self.estragar = None           # pedido que volta com uma página a mais
        self.estragar_bytes = None     # pedido que volta com as mesmas páginas e outros pontos
        self.recusar = None            # pedido que volta 422 nao_abriu
        self.fora_diferente = None     # sha do pdf cujo quadros_fora dá outro resultado
        self._trava = threading.Lock()
        self._em_curso = 0

    def _quadros(self, paginas: int, dpi: int = 200) -> bytes:
        return b"".join(pontos.montar_cabecalho(2, 1, p, paginas, dpi) + bytes(6)
                        for p in range(1, paginas + 1))

    def enviar(self, url, codigo, pdf, pedido, guardar_em=None):
        with self._trava:
            self.pedidos.append(pedido)
            self._em_curso += 1
        try:
            sha = _sha(pdf)
            if pedido.startswith("t15-raj"):
                with self._trava:
                    if self.rajada_503 > 0:
                        self.rajada_503 -= 1
                        return Resposta(503, "fila_cheia", None, None, 20, 1.0)
            if sha in self.esperado_adverso and isinstance(self.esperado_adverso[sha], str):
                return Resposta(422, self.esperado_adverso[sha], None, None, 30, 2.0)
            if self.recusar == pedido:
                return Resposta(422, "nao_abriu", None, None, 30, 2.0)
            paginas = self.paginas_por_pdf.get(sha) or self.esperado_adverso.get(sha)
            corpo = self._quadros(paginas)
            if self.estragar == pedido:
                corpo = self._quadros(paginas + 1)
            if self.estragar_bytes == pedido:
                corpo = corpo[:-1] + bytes([1])
            if guardar_em is not None:
                guardar_em.write_bytes(corpo)
            return Resposta(200, None, corpo.count(b"SDLKPX01"), _sha(corpo), len(corpo), 3.0)
        finally:
            with self._trava:
                self._em_curso -= 1

    def pedir_versao(self, url, codigo):
        return dict(VERSAO)

    def quadros_fora(self, raiz, pdf, lim):
        if _sha(pdf) == self.fora_diferente:
            return "0" * 64
        return _sha(self._quadros(self.paginas_por_pdf[_sha(pdf)]))

    def listar_jaulas(self, conteiner):
        return list(self.jaulas), "proc"

    def maquina(self):
        return {"processador": "falso", "processadores": 4, "nucleo": "6.8.0-teste"}


@pytest.fixture
def cenario(tmp_path):
    lotes = tmp_path / "lotes"
    (lotes / "registros").mkdir(parents=True)
    argumentos = []
    paginas_por_pdf = {}
    for nome, documentos in LOTES_DO_TESTE.items():
        pdfs = {doc_id: PDF_FICTICIO + f"{nome} {doc_id}".encode("ascii")
                for doc_id in documentos}
        registro = _lote(lotes / nome, nome, pdfs, registro=lotes / "registros" / f"{nome}.json")
        for doc_id, dados in pdfs.items():
            paginas_por_pdf[_sha(dados)] = documentos[doc_id]
        argumentos += ["--lote", f"{nome}={lotes / nome}:{registro}"]
    adversos = tmp_path / "adversos"
    adversos.mkdir()
    esperado = {}
    esperado_por_sha = {}
    for nome, caso in gerar_pdfs.ADVERSOS.items():
        dados = PDF_FICTICIO + f"adverso {nome}".encode("ascii")
        (adversos / f"{nome}.pdf").write_bytes(dados)
        esperado[nome] = caso.esperado
        esperado_por_sha[_sha(dados)] = caso.esperado
    (adversos / "esperado.json").write_text(json.dumps(esperado, indent=1) + "\n", encoding="utf-8")
    codigo_arquivo = tmp_path / "codigo"
    codigo_arquivo.write_text(secrets.token_urlsafe(48) + "\n", encoding="ascii")
    argumentos += ["--url", "http://127.0.0.1:8090", "--codigo-arquivo", str(codigo_arquivo),
                   "--adversos", str(adversos), "--raiz", str(tmp_path / "raiz"),
                   "--quadros", str(tmp_path / "quadros"),
                   "--registro", str(tmp_path / "saida" / "registro.json"),
                   "--verificacao", "V-20261124-03", "--maquina-tipo", "n2-standard-4",
                   "--zona", "us-central1-a", "--conteiner", "caixa"]
    (tmp_path / "saida").mkdir()
    ambiente = _AmbienteFalso(paginas_por_pdf, esperado_por_sha)
    return argumentos, ambiente, tmp_path, codigo_arquivo


def _ambiente(falso):
    return medir.Ambiente(enviar=falso.enviar, pedir_versao=falso.pedir_versao,
                          quadros_fora=falso.quadros_fora, listar_jaulas=falso.listar_jaulas,
                          maquina=falso.maquina, espera_das_jaulas_s=0.0)


def test_principal_sem_falha(cenario, capsys):
    argumentos, falso, pasta, codigo_arquivo = cenario
    assert medir.principal(argumentos, ambiente=_ambiente(falso)) == 0
    saida = capsys.readouterr().out
    assert saida.rstrip().splitlines()[-1] == "RESULTADO PONTA A PONTA: falhas=0"
    registro = json.loads((pasta / "saida" / "registro.json").read_bytes().decode("utf-8"))
    assert registro["falhas"] == []
    assert registro["verificacao"] == "V-20261124-03"
    assert registro["quem_rodou"] == "laço de tarefas, fila caixa"
    assert registro["maquina"]["tipo"] == "n2-standard-4" and registro["maquina"]["zona"] == "us-central1-a"
    assert registro["versao"] == VERSAO
    assert registro["medidor_sha256"] == _sha(open(medir.__file__, "rb").read())
    assert set(registro["lotes"]) == set(LOTES_DO_TESTE)
    assert len(registro["lotes"]["L-20261121-01"]["documentos"]) == 24
    # Uma conferência de jaulas por recusa esperada, cada uma dizendo como listou.
    recusas = [n for n, caso in gerar_pdfs.ADVERSOS.items() if isinstance(caso.esperado, str)]
    assert [j["depois_de"] for j in registro["jaulas"]] == recusas
    assert all(j["como"] == "proc" and j["vazia"] for j in registro["jaulas"])
    fases = [m["fase"] for m in registro["medidas"]]
    assert fases.count("aquecimento") == 4
    assert fases.count("passada") == 3 * 48
    assert fases.count("quadros") == 48
    assert fases.count("adverso") == len(gerar_pdfs.ADVERSOS)
    assert fases.count("rajada") == 8
    # O resumo é só das passadas, por lote e passada, sem o aquecimento.
    assert [(r["lote"], r["passada"], r["n"]) for r in registro["resumo"]] == [
        ("L-20261121-04", 1, 24), ("L-20261121-01", 1, 24), ("L-20261121-04", 2, 24),
        ("L-20261121-01", 2, 24), ("L-20261121-04", 3, 24), ("L-20261121-01", 3, 24)]
    # Quadros a 200 dos quatro lotes, com o manifesto da seção de formatos.
    for lote, documentos in LOTES_DO_TESTE.items():
        pasta_dos_quadros = pasta / "quadros" / lote / "200"
        manifesto = json.loads((pasta_dos_quadros / "manifesto.json").read_text(encoding="utf-8"))
        assert manifesto["origem"] == "servico" and manifesto["dpi"] == 200
        assert manifesto["versao_da_caixa"] == VERSAO["versao"] and manifesto["formato"] == "SDLKPX01"
        assert [d["id"] for d in manifesto["documentos"]] == sorted(documentos)
        assert sum(d["paginas"] for d in manifesto["documentos"]) == sum(documentos.values())
        assert sorted(p.name for p in pasta_dos_quadros.iterdir()) == sorted(
            [f"{d}.quadros" for d in documentos] + ["manifesto.json"])
    # O código de acesso não aparece em lugar nenhum.
    codigo = codigo_arquivo.read_text(encoding="ascii").strip()
    assert codigo not in saida
    assert codigo not in (pasta / "saida" / "registro.json").read_text(encoding="utf-8")


def test_principal_conta_cada_criterio(cenario, capsys):
    argumentos, falso, pasta, _ = cenario
    falso.rajada_503 = 0                       # rajada sem 503
    falso.jaulas = ["0123456789abcdef0123456789abcdef"]   # sobra de jaula depois das recusas
    falso.estragar = "t15-p2-0003"             # passada 2 com uma página a mais num laudo
    assert medir.principal(argumentos, ambiente=_ambiente(falso)) == 1
    saida = capsys.readouterr().out
    registro = json.loads((pasta / "saida" / "registro.json").read_bytes().decode("utf-8"))
    texto = "\n".join(registro["falhas"])
    assert "rajada" in texto and "503" in texto
    assert "jaula" in texto
    assert "passada 2" in texto
    numero = len(registro["falhas"])
    assert saida.rstrip().splitlines()[-1] == f"RESULTADO PONTA A PONTA: falhas={numero}"


def test_principal_lote_que_nao_confere_para_antes_de_medir(cenario, capsys):
    argumentos, falso, pasta, _ = cenario
    alvo = next((pasta / "lotes" / "L-20261121-05").glob("*.pdf"))
    alvo.write_bytes(alvo.read_bytes() + b"x")
    assert medir.principal(argumentos, ambiente=_ambiente(falso)) == 1
    assert falso.pedidos == []
    registro = json.loads((pasta / "saida" / "registro.json").read_bytes().decode("utf-8"))
    assert registro["falhas"] == [f"LOTE NÃO CONFERE: L-20261121-05 {alvo.stem}"]
    assert capsys.readouterr().out.rstrip().splitlines()[-1] == "RESULTADO PONTA A PONTA: falhas=1"


def test_principal_exige_os_quatro_lotes(cenario):
    argumentos, falso, pasta, _ = cenario
    i = argumentos.index("--lote")
    menos_um = argumentos[:i] + argumentos[i + 2:]
    assert medir.principal(menos_um, ambiente=_ambiente(falso)) == 1
    assert falso.pedidos == []
    registro = json.loads((pasta / "saida" / "registro.json").read_bytes().decode("utf-8"))
    assert len(registro["falhas"]) == 1
    assert registro["falhas"][0].startswith("os lotes têm de ser exatamente L-20261121-04, ")


def _falhas_do_registro(pasta) -> str:
    registro = json.loads((pasta / "saida" / "registro.json").read_bytes().decode("utf-8"))
    return registro["falhas"]


def test_principal_passada_com_outros_pontos_e_as_mesmas_paginas(cenario):
    argumentos, falso, pasta, _ = cenario
    falso.estragar_bytes = "t15-p3-0030"      # L-20261121-01, passada 3, mesmas páginas
    assert medir.principal(argumentos, ambiente=_ambiente(falso)) == 1
    falhas = _falhas_do_registro(pasta)
    assert len(falhas) == 1
    assert falhas[0].startswith("passadas com o mesmo SHA-256 de quadros: 47 de 48 iguais; diferentes: "
                                "L-20261121-01 ")


def test_principal_quadros_fora_diferente(cenario):
    argumentos, falso, pasta, _ = cenario
    primeiro = sorted((pasta / "lotes" / "L-20261121-01").glob("*.pdf"))[0]
    falso.fora_diferente = _sha(primeiro.read_bytes())
    assert medir.principal(argumentos, ambiente=_ambiente(falso)) == 1
    falhas = _falhas_do_registro(pasta)
    assert falhas == [f"quadros_fora com o mesmo SHA-256 do serviço: 47 de 48 iguais; diferentes: "
                      f"L-20261121-01 {primeiro.stem}"]
    registro = json.loads((pasta / "saida" / "registro.json").read_bytes().decode("utf-8"))
    assert sum(1 for item in registro["quadros_fora"] if not item["igual"]) == 1


def test_principal_aquecimento_recusado_conta(cenario):
    argumentos, falso, pasta, _ = cenario
    falso.recusar = "t15-aq-0002"             # o primeiro laudo de L-20261121-01
    assert medir.principal(argumentos, ambiente=_ambiente(falso)) == 1
    falhas = _falhas_do_registro(pasta)
    assert len(falhas) == 1 and falhas[0].startswith("aquecimento L-20261121-01 ")
    assert "422 (nao_abriu)" in falhas[0]


def test_principal_laudo_do_01_fora_de_1_a_3_paginas(cenario):
    argumentos, falso, pasta, _ = cenario
    # Soma 49 do mesmo jeito: um laudo de 3 vira 4 e um de 2 vira 1.
    pdfs = {p.stem: _sha(p.read_bytes()) for p in (pasta / "lotes" / "L-20261121-01").glob("*.pdf")}
    de_tres = next(d for d, n in LOTES_DO_TESTE["L-20261121-01"].items() if n == 3)
    de_dois = next(d for d, n in LOTES_DO_TESTE["L-20261121-01"].items() if n == 2)
    falso.paginas_por_pdf[pdfs[de_tres]] = 4
    falso.paginas_por_pdf[pdfs[de_dois]] = 1
    assert medir.principal(argumentos, ambiente=_ambiente(falso)) == 1
    falhas = _falhas_do_registro(pasta)
    assert falhas == ["L-20261121-01 a 200: 49 páginas, de 1 a 3 por laudo: 49 páginas, de 1 a 4 por laudo"]


def test_principal_nao_grava_por_cima_de_quadros(cenario):
    argumentos, falso, pasta, _ = cenario
    velha = pasta / "quadros" / "L-20261121-04" / "200"
    velha.mkdir(parents=True)
    (velha / "velho.quadros").write_bytes(b"x")
    assert medir.principal(argumentos, ambiente=_ambiente(falso)) == 1
    assert falso.pedidos == []


def test_principal_adverso_fora_do_esperado(cenario):
    argumentos, falso, pasta, _ = cenario
    esperado = json.loads((pasta / "adversos" / "esperado.json").read_text(encoding="utf-8"))
    esperado["demora"] = "nao_abriu"
    (pasta / "adversos" / "esperado.json").write_text(json.dumps(esperado), encoding="utf-8")
    # O esperado.json tem de ser o do gerar_pdfs: diferente, para antes de medir.
    assert medir.principal(argumentos, ambiente=_ambiente(falso)) == 1
    assert falso.pedidos == []
