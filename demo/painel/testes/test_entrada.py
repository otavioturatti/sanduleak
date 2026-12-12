"""A entrada direta da demonstração: GET /demo/entrar/<papel> reserva um acesso e abre a sessão do papel."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from painel import entrada, servidor
from painel.estoque import Acesso, Estoque
from painel.testes import api_falsa


def _acesso(n, escola=True):
    return Acesso(mae_email=f"mae-{n}@exemplo.invalid", mae_celular=f"+553490000000{n}",
                  prof_email=f"prof-{n}@exemplo.invalid", prof_celular=f"+553490000010{n}",
                  crianca_id=f"c{n}", criado_em=1.0,
                  escola_email=f"escola-{n}@exemplo.invalid" if escola else "",
                  escola_celular=f"+553490000020{n}" if escola else "")


CONTATOS = {"mae": ("mae-{n}@exemplo.invalid", "+553490000000{n}"),
            "profissional": ("prof-{n}@exemplo.invalid", "+553490000010{n}"),
            "escola": ("escola-{n}@exemplo.invalid", "+553490000020{n}")}
ENTRADA_COMPLETA = [("POST", "/auth/link"), ("POST", "/auth/link/confirm"), ("POST", "/auth/device/confirm")]


@pytest.fixture
def demo(tmp_path):
    caixa = tmp_path / "caixa"
    caixa.mkdir()
    acervo = tmp_path / "acervo"
    (acervo / "para-enviar" / "L").mkdir(parents=True)
    (acervo / "para-enviar" / "L" / "c.pdf").write_bytes(b"%PDF-1.7 c")
    (acervo / "roteiro.json").write_text(json.dumps({"crianca": "Aurora", "nascimento": "2015-03-25",
                                                     "historico": [], "para_o_jurado": ["L/c.pdf"]}),
                                         encoding="utf-8")
    api, estado = api_falsa.criar(caixa)
    estoque = Estoque(tmp_path / "estoque.json")
    srv = servidor.criar(("127.0.0.1", 0), estoque=estoque, caixa=caixa, acervo=acervo,
                         endereco_do_app="https://demo.exemplo/", reservas_por_hora=3,
                         api=f"http://127.0.0.1:{api.server_address[1]}/api/v1", origem="https://demo.exemplo")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", estoque, caixa, estado, api
    srv.shutdown()
    api.shutdown()


class SemSeguir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _pedir(url, metodo="GET", cabecalhos=None):
    req = urllib.request.Request(url, method=metodo, headers=cabecalhos or {}, data=b"" if metodo == "POST" else None)
    try:
        with urllib.request.build_opener(SemSeguir).open(req, timeout=30) as r:
            return r.status, r.headers, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode("utf-8")


def _destinatarios(caixa):
    """Para quem o back mandou aviso: é assim que se vê em que conta o painel pediu para entrar."""
    return {linha.split(": ", 1)[1] for arquivo in caixa.glob("*.txt")
            for linha in arquivo.read_text(encoding="utf-8").splitlines()[:2] if linha.startswith("para: ")}


@pytest.mark.parametrize("pedido", ["revisor", "", "mae/", "mae/outra", "MAE", "..%2Fa"])
def test_papel_invalido_404(demo, pedido):
    base, estoque, caixa, estado, _ = demo
    estoque.guardar(_acesso(1))
    assert _pedir(base + "/demo/entrar/" + pedido)[0] == 404
    assert estoque.livres() == 1 and estado.chamadas == [] and _destinatarios(caixa) == set()


@pytest.mark.parametrize("papel", ["mae", "profissional", "escola"])
def test_papel_valido_cria_o_acesso_e_termina_dentro_do_app(demo, papel):
    base, estoque, caixa, estado, _ = demo
    estoque.guardar(_acesso(1))
    status, cab, _ = _pedir(base + f"/demo/entrar/{papel}")
    assert status == 303 and cab["Location"] == "/"
    assert estoque.livres() == 0
    assert estado.chamadas == ENTRADA_COMPLETA
    # a sessão que o back abriu chega ao navegador com os mesmos atributos
    cookies = cab.get_all("Set-Cookie")
    assert len(cookies) == 1 and cookies[0].startswith("sessao=")
    assert cookies[0].endswith("; Path=/; HttpOnly; Secure")
    assert _destinatarios(caixa) == {c.format(n=1) for c in CONTATOS[papel]}
    assert cab["Cache-Control"] == "no-store"


def test_so_entra_em_conta_do_acesso_que_acabou_de_criar(demo):
    base, estoque, caixa, _, _ = demo
    estoque.guardar(_acesso(1))
    estoque.guardar(_acesso(2))
    _, cab, _ = _pedir(base + "/demo/acessos", "POST")
    token_de_outro = cab["Location"].rsplit("/", 1)[1]
    # nada que vem no pedido escolhe a conta: nem token de outro acesso, nem e-mail, nem celular
    status, cab, _ = _pedir(base + f"/demo/entrar/mae?token={token_de_outro}&a={token_de_outro}"
                                   "&email=mae-1@exemplo.invalid&celular=%2B5534900000001",
                            cabecalhos={"Cookie": f"acesso={token_de_outro}"})
    assert status == 303 and cab.get_all("Set-Cookie")
    assert _destinatarios(caixa) == {"mae-2@exemplo.invalid", "+5534900000002"}
    assert estoque.livres() == 0


def test_limite_estourado_mostra_a_pagina_de_erro(demo):
    base, estoque, caixa, estado, _ = demo
    for n in range(5):
        estoque.guardar(_acesso(n))
    cab = {"X-Forwarded-For": "203.0.113.7"}
    # o limite é o mesmo do "Começar": as duas portas contam juntas
    assert _pedir(base + "/demo/acessos", "POST", cab)[0] == 303
    assert [_pedir(base + "/demo/entrar/mae", cabecalhos=cab)[0] for _ in range(2)] == [303, 303]
    chamadas = list(estado.chamadas)
    status, cabecalhos, corpo = _pedir(base + "/demo/entrar/mae", cabecalhos=cab)
    assert status == 429 and "Muitos acessos pedidos daqui" in corpo and 'href="/demo/"' in corpo
    assert cabecalhos.get_all("Set-Cookie") is None
    assert estoque.livres() == 2 and estado.chamadas == chamadas
    assert _pedir(base + "/demo/entrar/mae", cabecalhos={"X-Forwarded-For": "203.0.113.8"})[0] == 303


def test_pagina_de_outro_site_nao_gasta_acesso_por_baixo_do_pano(demo):
    base, estoque, _, estado, _ = demo
    estoque.guardar(_acesso(1))
    de_fora = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "image"}
    status, cab, _ = _pedir(base + "/demo/entrar/mae", cabecalhos=de_fora)
    assert status == 403 and cab.get_all("Set-Cookie") is None
    assert estoque.livres() == 1 and estado.chamadas == []
    # link clicado em outro site é navegação: entra
    navegacao = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
    assert _pedir(base + "/demo/entrar/mae", cabecalhos=navegacao)[0] == 303


def test_falha_inesperada_vira_pagina_de_erro(demo, monkeypatch):
    base, estoque, _, _, _ = demo
    estoque.guardar(_acesso(1))

    def quebrar(*args, **kwargs):
        raise RuntimeError("mae-1@exemplo.invalid")

    monkeypatch.setattr(entrada, "entrar", quebrar)
    status, cab, corpo = _pedir(base + "/demo/entrar/mae")
    assert status == 502 and cab.get_all("Set-Cookie") is None
    assert "O painel falhou ao abrir a sessão." in corpo and "mae-1@exemplo.invalid" not in corpo


def test_sem_acesso_pronto_mostra_a_pagina_de_erro(demo):
    base, _, _, estado, _ = demo
    status, cab, corpo = _pedir(base + "/demo/entrar/mae")
    assert status == 503 and "preparando" in corpo.lower() and 'href="/demo/"' in corpo
    assert cab.get_all("Set-Cookie") is None and estado.chamadas == []


def test_api_recusa_mostra_a_pagina_de_erro_com_o_caminho_normal(demo):
    base, estoque, _, estado, _ = demo
    estoque.guardar(_acesso(1))
    estado.recusar_proximo_login = 1
    status, cab, corpo = _pedir(base + "/demo/entrar/mae")
    assert status == 502 and cab.get_all("Set-Cookie") is None
    assert "muitos pedidos de entrada" in corpo and 'href="/demo/"' in corpo
    # o acesso foi reservado: a página leva a ele, para a pessoa entrar pelo caminho normal
    assert 'href="/demo/a/' in corpo
    token = corpo.split('href="/demo/a/', 1)[1].split('"', 1)[0]
    assert estoque.buscar(token).mae_email == "mae-1@exemplo.invalid"


def test_api_fora_do_ar_mostra_a_pagina_de_erro(demo):
    base, estoque, _, _, api = demo
    estoque.guardar(_acesso(1))
    api.shutdown()
    api.server_close()
    status, cab, corpo = _pedir(base + "/demo/entrar/profissional")
    assert status == 502 and cab.get_all("Set-Cookie") is None
    assert "não respondeu" in corpo and 'href="/demo/"' in corpo and "Traceback" not in corpo


def test_acesso_antigo_sem_escola(demo):
    base, estoque, _, estado, _ = demo
    estoque.guardar(_acesso(1, escola=False))
    status, _, corpo = _pedir(base + "/demo/entrar/escola")
    assert status == 502 and "sem a conta da escola" in corpo and estado.chamadas == []


def test_painel_sem_api_nao_tem_entrada_direta(tmp_path):
    (tmp_path / "caixa").mkdir()
    (tmp_path / "acervo").mkdir()
    (tmp_path / "acervo" / "roteiro.json").write_text('{"para_o_jurado": []}', encoding="utf-8")
    estoque = Estoque(tmp_path / "estoque.json")
    estoque.guardar(_acesso(1))
    srv = servidor.criar(("127.0.0.1", 0), estoque=estoque, caixa=tmp_path / "caixa", acervo=tmp_path / "acervo",
                         endereco_do_app="https://demo.exemplo/")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert _pedir(f"http://127.0.0.1:{srv.server_address[1]}/demo/entrar/mae")[0] == 404
        assert estoque.livres() == 1
    finally:
        srv.shutdown()


def test_pagina_inicial_tem_as_tres_entradas(demo):
    base, _, _, _, _ = demo
    corpo = _pedir(base + "/demo/")[2]
    assert corpo.index("Começar") < corpo.index("Entrar como mãe")
    for papel, rotulo in (("mae", "Entrar como mãe"), ("profissional", "Entrar como profissional"),
                          ("escola", "Entrar como escola")):
        assert f'href="/demo/entrar/{papel}"' in corpo and rotulo in corpo
    assert "sem cadastro" in corpo.lower() and "fictícios" in corpo
    # quem entra direto não vê a página do acesso: o laudo de exemplo para enviar está aqui também
    assert 'href="/demo/laudos/c.pdf"' in corpo and "$" not in corpo


@pytest.mark.parametrize("cabecalho", [
    "sdlk_sessao=abc; path=/; secure; samesite=strict",              # sem HttpOnly
    "sdlk_sessao=abc; path=/; secure; httponly; domain=exemplo",     # vale para mais de um endereço
    "sdlk_sessao=abc; path=/; samesite=strict; httponly",            # sem Secure num app em https
    "sdlk_sessao=abc; secure; samesite=strict; httponly",            # sem Path=/
])
def test_cookie_mais_fraco_nao_e_repassado(cabecalho):
    with pytest.raises(entrada.FalhaNaEntrada):
        entrada.cookies_para_repassar([cabecalho], "https://demo.exemplo")


def test_cookie_do_back_e_repassado_como_veio():
    do_back = "sdlk_sessao=abc; expires=Mon, 11 Jan 2027 12:00:00 GMT; path=/; secure; samesite=strict; httponly"
    assert entrada.cookies_para_repassar([do_back], "https://demo.exemplo") == [do_back]
    sem_https = "sdlk_sessao=abc; path=/; samesite=strict; httponly"
    assert entrada.cookies_para_repassar([sem_https], "http://localhost:8080") == [sem_https]
    with pytest.raises(entrada.FalhaNaEntrada):
        entrada.cookies_para_repassar([], "https://demo.exemplo")
