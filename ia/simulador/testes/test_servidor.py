# test_servidor.py
import ast, json, socket, sys, threading
from pathlib import Path
import pytest
from ia.contrato.esquema import LIMITE_DE_BYTES, validar_consulta
from ia.simulador.testes.apoio import pedir, servidor_de_teste

P0 = "0f3c9a52-7b1e-4c1d-9a55-2f6d1c0e8b11"
ROTAS = [("GET", "/saude"), ("GET", "/versao"), ("GET", "/catalogo"), ("GET", f"/leituras/{P0}"),
         ("POST", "/leituras"), ("GET", "/_simulador/situacao"), ("PUT", "/_simulador/situacao")]

def auth(sv, **mais): return {"Authorization": f"Bearer {sv.codigo}", **mais}

def enviar(sv, corpo, conta="conta-1"):
    st, _, b = pedir(sv.url, "POST", "/leituras", corpo, auth(sv, Conta=conta)); return st, json.loads(b)

@pytest.mark.parametrize("metodo, caminho", ROTAS)
def test_sem_codigo_ou_errado_401(tmp_path, metodo, caminho):
    with servidor_de_teste(tmp_path) as sv:
        for cab in ({}, {"Authorization": "Bearer " + "0" * 64}):
            st, h, b = pedir(sv.url, metodo, caminho, b"{}" if metodo != "GET" else None, cab)
            assert (st, json.loads(b)["erro"], h["WWW-Authenticate"]) == (401, "codigo_de_acesso", "Bearer")

def test_envio_e_consulta(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        st, r = enviar(sv, sv.acervo.laudos["um"]); assert st == 202
        sv.relogio.avancar(5)
        st, h, b = pedir(sv.url, "GET", f"/leituras/{r['protocolo']}", None, auth(sv))
        c = json.loads(b.decode("utf-8")); validar_consulta(c)
        assert st == 200 and h["Content-Type"] == "application/json; charset=utf-8" and c["estado"] == "pronto"
        assert "Criança Fictícia Ação".encode("utf-8") in b  # UTF-8 de verdade, sem \u escapado
        st, h, png = pedir(sv.url, "GET", f"/leituras/{r['protocolo']}/paginas/1.png", None, auth(sv))
        assert (st, h["Content-Type"], png) == (200, "image/png", sv.acervo.png("um", 1))
        st, h, pdf = pedir(sv.url, "GET", f"/leituras/{r['protocolo']}/copia-limpa.pdf", None, auth(sv))
        assert (st, h["Content-Type"]) == (200, "application/pdf") and pdf.startswith(b"%PDF-")

@pytest.mark.parametrize("cabecalhos, status, erro", [({}, 400, "conta_ausente"), ({"Conta": "com espaco "}, 400, "conta_invalida"),
                                                      ({"Conta": "x" * 129}, 400, "conta_invalida")])
def test_conta(tmp_path, cabecalhos, status, erro):
    with servidor_de_teste(tmp_path) as sv:
        st, _, b = pedir(sv.url, "POST", "/leituras", sv.acervo.laudos["um"], auth(sv, **cabecalhos))
        assert (st, json.loads(b)["erro"]) == (status, erro)

def test_sem_tamanho_411_e_corpo_incompleto_400(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        host, porta = sv.url.removeprefix("http://").split(":")
        for cabecalho_de_tamanho, corpo, esperado in ((b"", b"", b" 411 "), (b"Content-Length: 100\r\n", b"%PDF-1.4", b" 400 ")):
            s = socket.create_connection((host, int(porta)))
            s.sendall(b"POST /leituras HTTP/1.1\r\nHost: x\r\nConta: c\r\nAuthorization: Bearer " + sv.codigo.encode()
                      + b"\r\n" + cabecalho_de_tamanho + b"\r\n" + corpo)
            s.shutdown(socket.SHUT_WR)
            assert esperado in s.recv(200).split(b"\r\n")[0] + b" "; s.close()
        assert pedir(sv.url, "GET", "/saude", None, auth(sv))[0] == 200  # continua de pé

def test_corpo_vazio_e_tipo_nao_aceito(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        st, r = enviar(sv, b"")
        assert st == 202 and json.loads(pedir(sv.url, "GET", f"/leituras/{r['protocolo']}", None, auth(sv))[2])["recusa"] == "tipo_nao_aceito"

def test_grande_demais_pelo_http(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        st, r = enviar(sv, b"%PDF-" + bytes(LIMITE_DE_BYTES - 4))
        assert st == 202 and json.loads(pedir(sv.url, "GET", f"/leituras/{r['protocolo']}", None, auth(sv))[2])["recusa"] == "grande_demais"

def test_sem_material_422(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        st, r = enviar(sv, sv.acervo.laudos["tres"]); assert (st, r["erro"]) == (422, "sem_material_no_simulador")

@pytest.mark.parametrize("sufixo", ["paginas/0.png", "paginas/01.png", "paginas/2.png", "paginas/1.PNG", "paginas/..%2F..%2Findice.json",
                                    "../../indice.json", "paginas/%2e%2e/imagens.json", "original", "original.pdf"])
def test_caminhos_tortos_dao_404(tmp_path, sufixo):
    with servidor_de_teste(tmp_path) as sv:
        st, r = enviar(sv, sv.acervo.laudos["um"]); sv.relogio.avancar(5)
        st, _, b = pedir(sv.url, "GET", f"/leituras/{r['protocolo']}/{sufixo}", None, auth(sv))
        assert st == 404 and b"formato" not in b and b"versoes" not in b

def test_protocolo_desconhecido_ou_em_maiusculas(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        for p in (P0, P0.upper(), "abc"):
            assert pedir(sv.url, "GET", f"/leituras/{p}", None, auth(sv))[0] == 404

def test_metodo_errado_405(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        assert pedir(sv.url, "POST", "/saude", b"", auth(sv))[0] == 405 and pedir(sv.url, "GET", "/leituras", None, auth(sv))[0] == 405

def test_situacao_por_http(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        st, _, b = pedir(sv.url, "PUT", "/_simulador/situacao", b'{"caixa": "desligada"}', auth(sv))
        assert st == 200 and json.loads(b)["caixa"] == "desligada"
        assert json.loads(pedir(sv.url, "GET", "/saude", None, auth(sv))[2])["caixa"] is False
        st, _, b = pedir(sv.url, "PUT", "/_simulador/situacao", b'{"caixa": "quebrada"}', auth(sv))
        assert (st, json.loads(b)["erro"]) == (400, "situacao_invalida")
        assert pedir(sv.url, "PUT", "/_simulador/situacao", b"nao e json", auth(sv))[0] == 400

def test_pedidos_ao_mesmo_tempo(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        erros = []
        def trabalho():
            try:
                st, r = enviar(sv, sv.acervo.laudos["dois"]); assert st == 202
                for _ in range(10):
                    st, _, b = pedir(sv.url, "GET", f"/leituras/{r['protocolo']}", None, auth(sv))
                    assert st == 200; validar_consulta(json.loads(b))
            except Exception as e: erros.append(e)
        ts = [threading.Thread(target=trabalho) for _ in range(8)]
        [t.start() for t in ts]; [t.join() for t in ts]
        assert erros == []

def test_nao_importa_leitor_de_pdf_nem_de_imagem():
    pasta = Path(__file__).resolve().parents[1]
    permitidos = ("ia.contrato.esquema", "ia.contrato.acesso", "ia.comum.ficticios", "ia.simulador.material",
                  "ia.simulador.simulacao", "ia.simulador.servidor")
    for nome in ("__init__.py", "__main__.py", "material.py", "simulacao.py", "servidor.py"):
        for n in ast.walk(ast.parse((pasta / nome).read_text(encoding="utf-8"))):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
            for m in mods:
                assert m.startswith(permitidos) or (m.split(".")[0] in sys.stdlib_module_names
                                                    and m.split(".")[0] not in ("subprocess", "ctypes")), (nome, m)


# Além da tarefa: avisos do coordenador, foco da revisão e casos de borda do HTTP.

import http.client  # noqa: E402

from ia.simulador.servidor import criar_servidor  # noqa: E402


def conexao(sv):
    host, porta = sv.url.removeprefix("http://").split(":")
    return http.client.HTTPConnection(host, int(porta), timeout=30)


def cru(sv, pedido: bytes) -> bytes:
    """Manda bytes crus, fecha a escrita e lê a resposta até o servidor fechar."""
    host, porta = sv.url.removeprefix("http://").split(":")
    with socket.create_connection((host, int(porta)), timeout=30) as s:
        s.sendall(pedido)
        s.shutdown(socket.SHUT_WR)
        return ler_tudo(s)


def ler_tudo(s) -> bytes:
    partes = []
    while True:
        parte = s.recv(65536)
        if not parte:
            return b"".join(partes)
        partes.append(parte)


def ler_ate(s, marca: bytes) -> bytes:
    lido = b""
    while marca not in lido:
        parte = s.recv(1)
        if not parte:
            break
        lido += parte
    return lido


def separar(resposta: bytes) -> tuple[int, dict, bytes]:
    """(situação, cabeçalhos em minúsculas, corpo) da primeira resposta."""
    cabeca, _, corpo = resposta.partition(b"\r\n\r\n")
    linhas = cabeca.decode("latin-1").split("\r\n")
    cabecalhos = {}
    for linha in linhas[1:]:
        nome, _, valor = linha.partition(":")
        cabecalhos[nome.strip().lower()] = valor.strip()
    return int(linhas[0].split(" ")[1]), cabecalhos, corpo


def inicio_do_envio(codigo: str, conta: str, tamanho: int, *extra: str) -> bytes:
    linhas = ["POST /leituras HTTP/1.1", "Host: x", f"Conta: {conta}", f"Authorization: Bearer {codigo}",
              f"Content-Length: {tamanho}", *extra]
    return ("\r\n".join(linhas) + "\r\n\r\n").encode()


def test_imagem_ou_copia_apagada_com_o_simulador_de_pe_da_404(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        st, r = enviar(sv, sv.acervo.laudos["um"]); sv.relogio.avancar(5)
        pasta = sv.acervo.pasta / "laudos" / sv.acervo.sha["um"]
        (pasta / "paginas" / "1.png").unlink()
        (pasta / "copia-limpa.pdf").unlink()
        for sufixo in ("paginas/1.png", "copia-limpa.pdf"):
            st, h, b = pedir(sv.url, "GET", f"/leituras/{r['protocolo']}/{sufixo}", None, auth(sv))
            assert (st, json.loads(b)["erro"], h["Cache-Control"]) == (404, "nao_disponivel", "no-store")
        # Pasta no lugar do arquivo: também 404, nunca 500.
        (pasta / "paginas" / "1.png").mkdir()
        assert pedir(sv.url, "GET", f"/leituras/{r['protocolo']}/paginas/1.png", None, auth(sv))[0] == 404
        assert pedir(sv.url, "GET", "/saude", None, auth(sv))[0] == 200


def test_imagem_so_quando_disponivel(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        _, r = enviar(sv, sv.acervo.laudos["dois"])
        _, recusado = enviar(sv, b"nao e pdf")
        base = f"/leituras/{r['protocolo']}"
        for caminho in (f"{base}/paginas/1.png", f"{base}/copia-limpa.pdf"):  # ainda recebido
            st, _, b = pedir(sv.url, "GET", caminho, None, auth(sv))
            assert (st, json.loads(b)["erro"]) == (404, "nao_disponivel")
        sv.relogio.avancar(1)  # já em lendo: imagens e cópia limpa saem a partir de aguardando_leitura
        assert pedir(sv.url, "GET", f"{base}/paginas/2.png", None, auth(sv))[2] == sv.acervo.png("dois", 2)
        for caminho in (f"/leituras/{recusado['protocolo']}/paginas/1.png", f"/leituras/{recusado['protocolo']}/copia-limpa.pdf",
                        f"/leituras/{P0}/paginas/1.png", f"/leituras/{P0}/copia-limpa.pdf", "/leituras/abc/copia-limpa.pdf",
                        f"/leituras/{r['protocolo'].upper()}/paginas/1.png"):
            st, _, b = pedir(sv.url, "GET", caminho, None, auth(sv))
            assert (st, json.loads(b)["erro"]) == (404, "nao_disponivel"), caminho


def test_erros_e_formato_das_respostas(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        _, r = enviar(sv, sv.acervo.laudos["um"]); sv.relogio.avancar(5)
        casos = [("GET", "/saude", None, auth(sv), 200, None), ("GET", "/versao", None, auth(sv), 200, None),
                 ("GET", "/catalogo", None, auth(sv), 200, None), ("GET", "/_simulador/situacao", None, auth(sv), 200, None),
                 ("GET", f"/leituras/{r['protocolo']}", None, auth(sv), 200, None),
                 ("GET", "/saude", None, {}, 401, "codigo_de_acesso"),
                 ("GET", "/nada", None, auth(sv), 404, "nao_encontrado"), ("GET", "/nada", None, {}, 401, "codigo_de_acesso"),
                 ("GET", f"/leituras/{P0}", None, auth(sv), 404, "protocolo_desconhecido"),
                 ("DELETE", "/saude", None, auth(sv), 405, "metodo_nao_permitido"),
                 ("PATCH", "/_simulador/situacao", b"{}", auth(sv), 405, "metodo_nao_permitido"),
                 ("POST", "/leituras", b"%PDF-1.4", auth(sv), 400, "conta_ausente"),
                 ("POST", "/leituras", sv.acervo.laudos["tres"], auth(sv, Conta="c"), 422, "sem_material_no_simulador"),
                 ("POST", "/leituras", b"%PDF-1.4", auth(sv, Conta="c"), 202, None)]
        for metodo, caminho, corpo, cabecalhos, status, erro in casos:
            st, h, b = pedir(sv.url, metodo, caminho, corpo, cabecalhos)
            assert (st, h["Cache-Control"], h["Content-Type"]) == (status, "no-store", "application/json; charset=utf-8"), caminho
            obj = json.loads(b.decode("utf-8"))
            assert erro is None or set(obj) <= {"erro", "detalhe"} and obj["erro"] == erro, (caminho, obj)
        for sufixo, tipo in (("paginas/1.png", "image/png"), ("copia-limpa.pdf", "application/pdf")):
            st, h, _ = pedir(sv.url, "GET", f"/leituras/{r['protocolo']}/{sufixo}", None, auth(sv))
            assert (st, h["Content-Type"], h["Cache-Control"]) == (200, tipo, "no-store")
        assert pedir(sv.url, "DELETE", "/saude", None, auth(sv))[1]["Allow"] == "GET"
        assert pedir(sv.url, "DELETE", "/_simulador/situacao", None, auth(sv))[1]["Allow"] == "GET, PUT"


def test_metodo_desconhecido_e_head(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        assert separar(cru(sv, b"BREW /saude HTTP/1.1\r\nHost: x\r\n\r\n"))[0] == 401
        st, _, corpo = separar(cru(sv, f"BREW /saude HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {sv.codigo}\r\n\r\n".encode()))
        assert (st, json.loads(corpo)["erro"]) == (405, "metodo_nao_permitido")
        st, h, corpo = separar(cru(sv, f"HEAD /saude HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {sv.codigo}\r\n\r\n".encode()))
        assert (st, corpo) == (405, b"")  # HEAD nunca leva corpo


@pytest.mark.parametrize("pedido, status", [(b"LIXO\r\n\r\n", 400), (b"GET /saude HTTP/2.0\r\n\r\n", 505),
                                            (b"GET /saude HTTP/1.x\r\n\r\n", 400)])
def test_pedido_malformado_responde_json_e_fecha(tmp_path, pedido, status):
    with servidor_de_teste(tmp_path) as sv:
        st, h, corpo = separar(cru(sv, pedido))
        assert (st, json.loads(corpo), h["cache-control"], h["connection"]) == (status, {"erro": "pedido_invalido"}, "no-store", "close")
        assert pedir(sv.url, "GET", "/saude", None, auth(sv))[0] == 200


@pytest.mark.parametrize("cabecalho", ["Content-Length: abc", "Content-Length: -1", "Content-Length: +5", "Content-Length: 5 5",
                                       "Transfer-Encoding: chunked", "Transfer-Encoding: chunked\r\nContent-Length: 5"])
def test_tamanho_fora_do_formato_ou_em_pedacos_411(tmp_path, cabecalho):
    with servidor_de_teste(tmp_path) as sv:
        pedido = (f"POST /leituras HTTP/1.1\r\nHost: x\r\nConta: c\r\nAuthorization: Bearer {sv.codigo}\r\n{cabecalho}\r\n\r\n"
                  "5\r\n%PDF-\r\n0\r\n\r\n").encode()
        st, h, corpo = separar(cru(sv, pedido))
        assert (st, json.loads(corpo)["erro"], h["connection"]) == (411, "tamanho_ausente", "close")
        assert pedir(sv.url, "GET", "/saude", None, auth(sv))[0] == 200


def test_cabecalhos_repetidos(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        def com(cabecalhos, corpo=b"%PDF-1.4"):
            c = conexao(sv)
            try:
                c.putrequest("POST", "/leituras")
                for nome, valor in cabecalhos:
                    c.putheader(nome, valor)
                c.endheaders(corpo)
                r = c.getresponse()
                return r.status, json.loads(r.read())["erro"]
            finally:
                c.close()
        certo = ("Authorization", f"Bearer {sv.codigo}")
        tamanho = ("Content-Length", "8")
        assert com([certo, certo, ("Conta", "c"), tamanho]) == (401, "codigo_de_acesso")
        assert com([certo, ("Conta", "a"), ("Conta", "b"), tamanho]) == (400, "conta_invalida")
        assert com([certo, ("Conta", "c"), tamanho, tamanho]) == (411, "tamanho_ausente")


def test_100_continue_so_depois_do_codigo_e_da_conta(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        corpo = sv.acervo.laudos["um"]
        espera = "Expect: 100-continue"
        # Código errado ou Conta errada: a resposta final vem direto, sem convidar o corpo.
        for codigo, conta, status in (("0" * 64, "c", 401), (sv.codigo, "com.ponto", 400)):
            resposta = cru(sv, inicio_do_envio(codigo, conta, len(corpo), espera))
            assert separar(resposta)[0] == status and b" 100 " not in resposta
        host, porta = sv.url.removeprefix("http://").split(":")
        with socket.create_connection((host, int(porta)), timeout=30) as s:
            s.sendall(inicio_do_envio(sv.codigo, "c", len(corpo), espera))
            assert ler_ate(s, b"\r\n\r\n").startswith(b"HTTP/1.1 100 ")
            s.sendall(corpo)
            s.shutdown(socket.SHUT_WR)
            st, _, b = separar(ler_tudo(s))
            assert st == 202 and sv.simulacao.consultar(json.loads(b)["protocolo"])["simulado"]["documento"] == "crianca01_laudo01"


def test_conexao_segue_aberta_e_fecha_depois_do_401(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        c = conexao(sv)
        try:
            def pedido(metodo, caminho, corpo=None, cabecalhos=None):
                c.request(metodo, caminho, body=corpo, headers=cabecalhos or {})
                r = c.getresponse()
                r.read()
                return r.status, r.getheader("Connection")
            for _ in range(3):
                assert pedido("GET", "/saude", None, auth(sv)) == (200, None)
            # Conta ausente com corpo: o corpo é descartado e a conexão continua servindo.
            assert pedido("POST", "/leituras", sv.acervo.laudos["um"], auth(sv)) == (400, None)
            assert pedido("POST", "/leituras", sv.acervo.laudos["um"], auth(sv, Conta="c")) == (202, None)
            assert pedido("GET", "/saude") == (401, "close")
        finally:
            c.close()
        assert sv.caminhos == [("GET", "/saude")] * 3 + [("POST", "/leituras")] * 2 + [("GET", "/saude")]


def test_registro_so_com_metodo_caminho_e_situacao(tmp_path, capsys):
    with servidor_de_teste(tmp_path) as sv:
        pedir(sv.url, "GET", "/saude?x=segredo-da-consulta", None, auth(sv))
        pedir(sv.url, "GET", "/versao", None, {})
        enviar(sv, sv.acervo.laudos["um"], conta="conta-que-nao-aparece")
        cru(sv, f"GET /caminho\x1b[31m HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {sv.codigo}\r\n\r\n".encode())
    assert capsys.readouterr().err.splitlines() == ["GET /saude 200", "GET /versao 401", "POST /leituras 202",
                                                    "GET /caminho?[31m 404"]


def test_situacao_com_corpo_grande_ou_aninhado(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        for corpo in (b'{"caixa": "' + b"x" * 5000 + b'"}', b"[" * 2000 + b"]" * 2000, b"\xff\xfe", b"[]", b'{"recusa": true}'):
            st, _, b = pedir(sv.url, "PUT", "/_simulador/situacao", corpo, auth(sv))
            r = json.loads(b)
            assert (st, r["erro"]) == (400, "situacao_invalida") and r["detalhe"], corpo[:20]
        assert sv.simulacao.situacao() == {"caixa": "ligada", "leitura": "ligada", "recusa": None, "paginas_que_falham": []}
        com_bom = (chr(0xFEFF) + '{"paginas_que_falham": [2]}').encode("utf-8")  # o Set-Content do PowerShell 5.1 grava BOM
        st, _, b = pedir(sv.url, "PUT", "/_simulador/situacao", com_bom, auth(sv))
        assert (st, json.loads(b)["paginas_que_falham"]) == (200, [2])


def test_erro_interno_vira_500_e_o_servidor_segue(tmp_path, monkeypatch):
    with servidor_de_teste(tmp_path) as sv:
        monkeypatch.setattr(sv.simulacao, "saude", lambda: 1 / 0)
        st, h, b = pedir(sv.url, "GET", "/saude", None, auth(sv))
        assert (st, json.loads(b), h["Cache-Control"]) == (500, {"erro": "erro_interno"}, "no-store")
        assert pedir(sv.url, "GET", "/versao", None, auth(sv))[0] == 200


def test_cliente_parado_nao_prende_o_servidor(tmp_path, monkeypatch):
    import time
    from ia.simulador import servidor
    monkeypatch.setattr(servidor._Manipulador, "timeout", 0.5)  # 30 s no simulador de verdade
    with servidor_de_teste(tmp_path) as sv:
        host, porta = sv.url.removeprefix("http://").split(":")
        with socket.create_connection((host, int(porta)), timeout=30) as parado, \
                socket.create_connection((host, int(porta)), timeout=30) as calado:
            inicio = time.monotonic()
            parado.sendall(inicio_do_envio(sv.codigo, "c", 100) + b"%PDF-1.4")  # promete 100 bytes, manda 8 e para
            st, h, corpo = separar(ler_tudo(parado))
            assert (st, json.loads(corpo)["erro"], h["connection"]) == (400, "corpo_incompleto", "close")
            assert ler_tudo(calado) == b""  # conectou e não mandou nada: a conexão fecha
            assert time.monotonic() - inicio < 10
        assert pedir(sv.url, "GET", "/saude", None, auth(sv))[0] == 200


def test_401_com_o_corpo_chegando_depois_nao_corta_a_conexao(tmp_path):
    # O http.client manda o cabeçalho e o corpo em escritas separadas. Se o servidor fechasse
    # com o corpo ainda chegando, o sistema mandaria RST e, no Windows, o cliente perderia o 401.
    import time
    with servidor_de_teste(tmp_path) as sv:
        host, porta = sv.url.removeprefix("http://").split(":")
        with socket.create_connection((host, int(porta)), timeout=30) as s:
            s.sendall(inicio_do_envio("0" * 64, "c", 200_000))
            assert separar(ler_ate(s, b"}"))[0] == 401  # a resposta sai antes de qualquer byte do corpo
            for _ in range(4):  # o corpo chega depois: é descartado, sem RST
                s.sendall(b"x" * 50_000)
                time.sleep(0.05)
            assert s.recv(10) == b""  # e a conexão termina limpa
        for metodo, caminho in ROTAS * 3:  # o caso da tarefa, repetido para pegar a corrida
            st, _, b = pedir(sv.url, metodo, caminho, b"{}" if metodo != "GET" else None, {})
            assert (st, json.loads(b)["erro"]) == (401, "codigo_de_acesso")


def test_depois_da_resposta_descarta_no_maximo_1_mib(tmp_path):
    # R28: depois de uma resposta dada sem ler o corpo, o servidor descarta até 1 MiB ou 2 s, e fecha.
    from ia.simulador import servidor
    assert (servidor.LIMITE_AO_FECHAR, servidor.ESPERA_AO_FECHAR_S) == (1024 * 1024, 2.0)
    with servidor_de_teste(tmp_path) as sv:
        host, porta = sv.url.removeprefix("http://").split(":")
        with socket.create_connection((host, int(porta)), timeout=30) as s:
            s.sendall(inicio_do_envio("0" * 64, "c", 20 * 1024 * 1024))
            assert separar(ler_ate(s, b"}"))[0] == 401
            pedaco = b"x" * 65536
            with pytest.raises(ConnectionError):  # passou do teto: o servidor fecha e o envio é cortado
                for _ in range(16 * 1024 * 1024 // len(pedaco)):  # 16 MiB em poucos milissegundos, muito antes dos 2 s
                    s.sendall(pedaco)
        assert pedir(sv.url, "GET", "/saude", None, auth(sv))[0] == 200


class ConexaoFalsa:
    """Cliente que nunca para de mandar: conta os bytes entregues e o tamanho de cada recv pedido."""

    def __init__(self, por_vez=None, relogio=None, passo_s=0.0):
        self.por_vez, self.relogio, self.passo_s = por_vez, relogio, passo_s
        self.chamadas, self.entregues, self.prazos = [], 0, []
        self.fechou_escrita = False

    def shutdown(self, como):
        self.fechou_escrita = como == socket.SHUT_WR

    def settimeout(self, prazo):
        self.prazos.append(prazo)

    def recv(self, n):
        assert self.fechou_escrita  # o FIN sai antes de qualquer descarte
        self.chamadas.append((n, self.entregues))
        if self.relogio is not None:
            self.relogio[0] += self.passo_s
        quantos = n if self.por_vez is None else min(n, self.por_vez)
        self.entregues += quantos
        return b"x" * quantos


def fechar_sem_cortar(conexao, monkeypatch=None, relogio=None):
    from ia.simulador import servidor
    if relogio is not None:
        class Tempo:
            @staticmethod
            def monotonic():
                return relogio[0]
        monkeypatch.setattr(servidor, "time", Tempo)
    manipulador = object.__new__(servidor._Manipulador)  # sem __init__, que atenderia uma conexão de verdade
    manipulador.connection = conexao
    manipulador._fechar_sem_cortar()
    return servidor


# Quantos bytes o cliente falso entrega por recv. Os que não dividem 1 MiB (50.000, 65.535, 4.093)
# fariam um recv(PEDACO) fixo passar do teto; None entrega sempre o que foi pedido.
@pytest.mark.parametrize("por_vez", [None, 50_000, 65_535, 4_093, 1_000_000])
def test_fechar_sem_cortar_descarta_exatamente_ate_o_teto(por_vez):
    conexao = ConexaoFalsa(por_vez=por_vez)
    servidor = fechar_sem_cortar(conexao)
    teto = servidor.LIMITE_AO_FECHAR
    assert teto == 1024 * 1024 and conexao.entregues == teto  # o número exato, e não "abaixo de 16 MiB"
    for n, antes in conexao.chamadas:  # nenhum recv pede além do que resta do teto
        assert 0 < n <= min(servidor.PEDACO, teto - antes)


def test_fechar_sem_cortar_respeita_os_2_s(monkeypatch):
    relogio = [1000.0]
    conexao = ConexaoFalsa(por_vez=10, relogio=relogio, passo_s=0.5)  # cada recv leva 0,5 s e traz 10 bytes
    servidor = fechar_sem_cortar(conexao, monkeypatch, relogio)
    assert servidor.ESPERA_AO_FECHAR_S == 2.0
    assert len(conexao.chamadas) == 4 and conexao.entregues == 40  # parou pelo prazo, longe do teto de bytes
    assert conexao.prazos == [2.0, 1.5, 1.0, 0.5]  # cada espera é só o que falta do prazo


def test_fechar_sem_cortar_para_quando_o_cliente_fecha_ou_a_conexao_cai():
    class Fechada(ConexaoFalsa):
        def recv(self, n):
            super().recv(n)
            return b""
    fechada = Fechada()
    fechar_sem_cortar(fechada)
    assert fechada.chamadas == [(65536, 0)]

    class Caida(ConexaoFalsa):
        def shutdown(self, como):
            raise ConnectionResetError
    caida = Caida()
    fechar_sem_cortar(caida)  # nenhuma exceção escapa
    assert caida.chamadas == []


ROTAS_DO_ORIGINAL = ("/leituras/{p}/original", "/leituras/{p}/original.pdf", "/leituras/{p}/arquivo", "/leituras/{p}/arquivo.pdf",
                     "/leituras/{p}.pdf", "/leituras/{p}/download", "/leituras/{p}/laudo.pdf", "/originais/{p}")


def test_nenhuma_resposta_de_nenhuma_rota_devolve_o_original(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        fora_da_lista = b"%PDF-1.7\n% original de teste fora da lista\n"
        nao_pdf = b"GIF89a original de teste que nao e pdf"
        originais = [sv.acervo.laudos["um"], sv.acervo.laudos["dois"], sv.acervo.laudos["tres"], fora_da_lista, nao_pdf]
        marcas = (b"laudo de teste", b"original de teste")
        respostas = []

        def guardar(metodo, caminho, corpo=None, cabecalhos=None):
            st, h, b = pedir(sv.url, metodo, caminho, corpo, auth(sv) if cabecalhos is None else cabecalhos)
            respostas.append((metodo, caminho, st, h, b))
            return st, b

        guardar("PUT", "/_simulador/situacao", b'{"leitura": "desligada"}')  # para passar por aguardando_leitura
        protocolos = []
        for corpo in originais:
            guardar("POST", "/leituras", corpo, {})  # 401
            guardar("POST", "/leituras", corpo)  # 400 conta_ausente
            st, b = guardar("POST", "/leituras", corpo, auth(sv, Conta="c"))  # 202, ou 422 para o "tres"
            if st == 202:
                protocolos.append(json.loads(b)["protocolo"])
        assert len(protocolos) == 4
        # recebido, abrindo, aguardando_leitura, lendo, pronto (e recusado, para os dois de fora)
        for avanco, situacao in ((0, None), (0.5, None), (1, None), (0, b'{"leitura": "ligada"}'), (2.5, None), (10, None)):
            sv.relogio.avancar(avanco)
            if situacao is not None:
                guardar("PUT", "/_simulador/situacao", situacao)
            for p in protocolos:
                caminhos = [f"/leituras/{p}", f"/leituras/{p}/copia-limpa.pdf", *(f"/leituras/{p}/paginas/{n}.png" for n in (1, 2, 3)),
                            *(rota.format(p=p) for rota in ROTAS_DO_ORIGINAL)]
                for caminho in caminhos:
                    guardar("GET", caminho)
                    guardar("POST", caminho, b"")
            for caminho in ("/saude", "/versao", "/catalogo", "/_simulador/situacao"):
                guardar("GET", caminho)
        estados = {json.loads(b)["estado"] for m, c, st, h, b in respostas if m == "GET" and st == 200 and c.count("/") == 2
                   and c.startswith("/leituras/")}
        assert estados == {"recebido", "abrindo", "aguardando_leitura", "lendo", "pronto", "recusado"}
        assert len(respostas) > 600
        # O original também não pode voltar codificado: base64 (comum e de URL, com e sem "="), hex e o
        # texto escapado em JSON (as marcas são ASCII, então aparecem nesse caso também).
        import base64
        codificados = set()
        for original in originais:
            for b64 in (base64.b64encode(original), base64.urlsafe_b64encode(original)):
                codificados |= {b64, b64.rstrip(b"=")}
            codificados |= {original.hex().encode(), original.hex().upper().encode()}
        assert len(codificados) >= 4 * len(originais)
        for metodo, caminho, st, h, b in respostas:
            tudo = b + json.dumps(h, ensure_ascii=False).encode("utf-8")
            assert not any(original in tudo for original in originais), (metodo, caminho, st)
            assert not any(marca in tudo for marca in marcas), (metodo, caminho, st)
            assert not any(codificado in tudo for codificado in codificados), (metodo, caminho, st)


def test_criar_servidor_recusa_codigo_fora_do_formato(tmp_path):
    with servidor_de_teste(tmp_path) as sv:
        with pytest.raises(ValueError):
            criar_servidor("127.0.0.1", 0, "curto", sv.simulacao)
