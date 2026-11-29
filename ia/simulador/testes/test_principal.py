# test_principal.py
import json, os, re, secrets, subprocess, sys
from pathlib import Path
import pytest
from ia.simulador.testes.apoio import criar_acervo_de_teste, pedir

RAIZ = Path(__file__).resolve().parents[3]

def ambiente(**mais):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("INGESTAO_", "PYTHONUTF8", "PYTHONIOENCODING"))}
    return {**env, **mais}

def rodar(args, env):  # stdin=DEVNULL: sem ele, no Windows, o pytest sem entrada padrão válida não cria o processo
    return subprocess.run([sys.executable, "-m", "ia.simulador", *args], cwd=RAIZ, env=env, capture_output=True, timeout=60,
                          stdin=subprocess.DEVNULL)

@pytest.mark.parametrize("env", [{}, {"INGESTAO_CODIGO": "x" * 31}, {"INGESTAO_CODIGO": "x" * 40, "INGESTAO_CODIGO_ARQUIVO": "f"}])
def test_codigo_errado_nao_sobe(tmp_path, env):
    t = criar_acervo_de_teste(tmp_path)
    r = rodar(["--porta", "0", "--acervo", str(t.pasta)], ambiente(**env))
    assert r.returncode == 2 and b"INGESTAO_CODIGO" in r.stderr

def test_velocidade_zero_nao_sobe(tmp_path):
    assert rodar(["--velocidade", "0"], ambiente(INGESTAO_CODIGO="x" * 40)).returncode == 2

def test_opcoes_sao_so_estas():  # 9.9: nenhuma opção desliga a trava de fictícios
    texto = rodar(["--help"], ambiente()).stdout.decode("utf-8", "replace")
    assert set(re.findall(r"--[a-z-]+", texto)) == {"--help", "--porta", "--endereco", "--acervo", "--velocidade", "--cota-envios", "--cota-paginas"}

def test_sobe_sem_modo_utf8_e_responde_com_acento(tmp_path):
    t = criar_acervo_de_teste(tmp_path); codigo = secrets.token_hex(32)
    p = subprocess.Popen([sys.executable, "-m", "ia.simulador", "--porta", "0", "--acervo", str(t.pasta)], cwd=RAIZ,
                         env=ambiente(INGESTAO_CODIGO=codigo, PYTHONUTF8="0"), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         stdin=subprocess.DEVNULL)
    try:
        porta = re.search(rb"http://127\.0\.0\.1:(\d+)", p.stdout.readline()).group(1).decode()
        st, _, b = pedir(f"http://127.0.0.1:{porta}", "GET", "/catalogo", None, {"Authorization": f"Bearer {codigo}"})
        assert st == 200 and json.loads(b.decode("utf-8"))["grupos"]["bioquimica"] == "Bioquímica"
    finally:
        p.terminate(); p.wait(timeout=10)


# Além da tarefa: avisos do coordenador (lista de fictícios ilegível, mensagens que dizem
# o que fazer sem repetir conteúdo de arquivo) e a subida em processo.

import socket  # noqa: E402

import ia.comum.ficticios as ficticios  # noqa: E402
import ia.simulador.__main__ as modulo_principal  # noqa: E402
from ia.simulador.__main__ import principal  # noqa: E402
from ia.simulador.servidor import criar_servidor  # noqa: E402
from ia.simulador.simulacao import Simulacao  # noqa: E402


@pytest.fixture
def codigo_no_ambiente(monkeypatch):
    codigo = secrets.token_hex(32)
    monkeypatch.setenv("INGESTAO_CODIGO", codigo)
    monkeypatch.delenv("INGESTAO_CODIGO_ARQUIVO", raising=False)
    return codigo


def nao_suba(monkeypatch):
    """Se a falha esperada não acontecer, o teste quebra em vez de ficar servindo para sempre."""
    def proibido(*args, **kw):
        raise AssertionError("o simulador não devia chegar a subir")
    monkeypatch.setattr(modulo_principal, "criar_servidor", proibido)


@pytest.mark.parametrize("conteudo", [b'{"laudos": [{"sha256": "conteudo-da-lista"}]}', b"conteudo-da-lista {", b"\xff\xfe", None])
def test_lista_de_ficticios_ilegivel_nao_sobe(tmp_path, monkeypatch, capsys, codigo_no_ambiente, conteudo):
    t = criar_acervo_de_teste(tmp_path); nao_suba(monkeypatch)
    lista = tmp_path / "ficticios.json"
    if conteudo is not None:
        lista.write_bytes(conteudo)
    monkeypatch.setattr(ficticios, "CAMINHO", lista)
    ficticios._lista.cache_clear()  # falha não fica no cache; depois do teste a lista de verdade volta a carregar
    assert principal(["--porta", "0", "--acervo", str(t.pasta)]) == 2
    err = capsys.readouterr().err
    assert "lista de fictícios" in err and "ficticios.json" in err
    assert "conteudo-da-lista" not in err and "xff" not in err and codigo_no_ambiente not in err


def test_mensagens_do_codigo_dizem_o_que_fazer_sem_repetir_o_conteudo(tmp_path, monkeypatch, capsys):
    t = criar_acervo_de_teste(tmp_path); nao_suba(monkeypatch)
    arquivo = tmp_path / "codigo.txt"
    arquivo.write_text("segredo-curto-do-arquivo\n", encoding="utf-8")
    utf16 = tmp_path / "codigo-utf16.txt"
    utf16.write_bytes(("segredo-em-utf16-" * 4).encode("utf-16"))
    for env in ({"INGESTAO_CODIGO_ARQUIVO": str(arquivo)}, {"INGESTAO_CODIGO_ARQUIVO": str(utf16)},
                {"INGESTAO_CODIGO": "segredo-curto-na-variavel"}, {"INGESTAO_CODIGO_ARQUIVO": str(tmp_path / "nao-existe")}, {}):
        monkeypatch.delenv("INGESTAO_CODIGO", raising=False)
        monkeypatch.delenv("INGESTAO_CODIGO_ARQUIVO", raising=False)
        for nome, valor in env.items():
            monkeypatch.setenv(nome, valor)
        assert principal(["--acervo", str(t.pasta)]) == 2
        err = capsys.readouterr().err
        assert "INGESTAO_CODIGO" in err and "token_hex" in err and "Authorization: Bearer" in err, env
        assert "segredo" not in err, env


@pytest.mark.parametrize("estrago", ["pasta_que_nao_existe", "indice_quebrado", "indice_com_texto_estranho"])
def test_acervo_que_nao_carrega_nao_sobe(tmp_path, monkeypatch, capsys, codigo_no_ambiente, estrago):
    t = criar_acervo_de_teste(tmp_path); nao_suba(monkeypatch)
    pasta = tmp_path / "nao-existe" if estrago == "pasta_que_nao_existe" else t.pasta
    if estrago == "indice_quebrado":
        (t.pasta / "indice.json").write_text('{"conteudo-do-indice": ', encoding="utf-8")
    if estrago == "indice_com_texto_estranho":
        (t.pasta / "indice.json").write_text('{"formato": "conteudo-do-indice"}', encoding="utf-8")
    assert principal(["--acervo", str(pasta)]) == 2
    err = capsys.readouterr().err
    assert "--acervo" in err and "montar_dados" in err and "conteudo-do-indice" not in err


@pytest.mark.parametrize("args, trecho", [(["--porta", "70000"], "--porta"), (["--porta", "x"], "--porta"),
                                          (["--velocidade", "nan"], "--velocidade"), (["--velocidade", "inf"], "--velocidade"),
                                          (["--velocidade", "-1"], "--velocidade"), (["--cota-envios", "-1"], "--cota-envios"),
                                          (["--cota-paginas", "1.5"], "--cota-paginas"), (["--port", "1"], "--port 1"),
                                          (["--desligar-trava"], "--desligar-trava")])
def test_opcoes_invalidas_nao_sobem(monkeypatch, capsys, codigo_no_ambiente, args, trecho):
    nao_suba(monkeypatch)
    assert principal(args) == 2 and trecho in capsys.readouterr().err


def test_ajuda_mostra_os_padroes(capsys):
    assert principal(["--help"]) == 0
    ajuda = capsys.readouterr().out
    assert all(padrao in ajuda for padrao in ("8120", "127.0.0.1", "1.0", "50", "300", "INGESTAO_CODIGO"))


def test_porta_ocupada_nao_sobe(tmp_path):
    t = criar_acervo_de_teste(tmp_path)
    with socket.socket() as ocupada:
        # Como todo http.server da biblioteca. No Windows, se os dois ligam SO_REUSEADDR,
        # o segundo escuta a mesma porta sem erro e os pedidos caem ora num, ora no outro.
        ocupada.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        ocupada.bind(("127.0.0.1", 0))
        ocupada.listen()
        porta = ocupada.getsockname()[1]
        r = rodar(["--porta", str(porta), "--acervo", str(t.pasta)], ambiente(INGESTAO_CODIGO=secrets.token_hex(32)))
    assert r.returncode == 2 and b"--porta" in r.stderr and b"Traceback" not in r.stderr


class ServidorFalso:
    """Sem abrir porta de verdade: no Windows, escutar em 0.0.0.0 faz o firewall perguntar."""

    def __init__(self, endereco):
        self.server_address = (endereco, 8120)

    def serve_forever(self, *args, **kw):
        raise KeyboardInterrupt

    def server_close(self):
        pass


@pytest.mark.parametrize("endereco, avisa", [("0.0.0.0", True), ("192.168.0.10", True), ("127.0.0.1", False), ("127.0.0.2", False)])
def test_avisa_quando_escuta_fora_deste_computador(tmp_path, monkeypatch, capsys, codigo_no_ambiente, endereco, avisa):
    t = criar_acervo_de_teste(tmp_path)
    monkeypatch.setattr(modulo_principal, "criar_servidor", lambda *args, **kw: ServidorFalso(endereco))
    assert principal(["--endereco", endereco, "--acervo", str(t.pasta)]) == 0
    linhas = capsys.readouterr().out.splitlines()
    assert linhas[0].startswith(f"Simulador do módulo de ingestão (dado fictício) em http://{endereco}:8120, ")
    fora = [linha for linha in linhas if "fora deste computador" in linha]
    assert len(fora) == (1 if avisa else 0)
    if avisa:
        assert linhas[1] == fora[0] and fora[0].startswith("Aviso:") and endereco in fora[0] and "127.0.0.1" in fora[0]


def test_sobe_com_as_opcoes_e_para_com_ctrl_c(tmp_path, monkeypatch, capsys, codigo_no_ambiente):
    t = criar_acervo_de_teste(tmp_path)
    recebido, criados = {}, []

    class Gravadora(Simulacao):
        def __init__(self, acervo, **kw):
            recebido.update(kw)
            super().__init__(acervo, **kw)

    def criar_e_parar(*args, **kw):
        servidor = criar_servidor(*args, **kw)
        def ctrl_c(*a, **k):
            raise KeyboardInterrupt
        servidor.serve_forever = ctrl_c
        criados.append((args, servidor))
        return servidor

    monkeypatch.setattr(modulo_principal, "Simulacao", Gravadora)
    monkeypatch.setattr(modulo_principal, "criar_servidor", criar_e_parar)
    assert principal(["--porta", "0", "--acervo", str(t.pasta), "--velocidade", "2.5", "--cota-envios", "0"]) == 0
    (args, servidor), = criados
    # 9.9: a trava de fictícios é sempre a de verdade; nenhuma opção chega a na_lista.
    assert recebido == {"velocidade": 2.5, "cota_envios": 0, "cota_paginas": 300}
    assert args[:3] == ("127.0.0.1", 0, codigo_no_ambiente) and isinstance(args[3], Gravadora)
    linhas = capsys.readouterr().out.splitlines()
    porta = servidor.server_address[1]
    assert linhas[0] == f"Simulador do módulo de ingestão (dado fictício) em http://127.0.0.1:{porta}, 2 laudos no acervo"
    assert "1 laudo" in linhas[1] and "incompleto" in linhas[1] and "montar_dados" in linhas[1]
    assert servidor.socket.fileno() == -1  # fechado ao parar
