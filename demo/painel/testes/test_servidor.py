import json
import threading
import urllib.error
import urllib.request

import pytest

from painel import servidor
from painel.estoque import Acesso, Estoque


def _acesso(n):
    return Acesso(mae_email=f"mae-{n}@exemplo.invalid", mae_celular=f"+553490000000{n}",
                  prof_email=f"prof-{n}@exemplo.invalid", prof_celular=f"+553490000010{n}",
                  crianca_id=f"c{n}", criado_em=1.0)


@pytest.fixture
def painel(tmp_path):
    caixa = tmp_path / "caixa"
    caixa.mkdir()
    acervo = tmp_path / "acervo"
    (acervo / "para-enviar" / "L").mkdir(parents=True)
    (acervo / "para-enviar" / "L" / "c.pdf").write_bytes(b"%PDF-1.7 c")
    (acervo / "para-enviar" / "L" / "a.pdf").write_bytes(b"%PDF-1.7 a")
    (acervo / "roteiro.json").write_text(json.dumps({"crianca": "Aurora", "nascimento": "2015-03-25",
                                                     "historico": ["L/a.pdf"], "para_o_jurado": ["L/c.pdf"]}),
                                         encoding="utf-8")
    estoque = Estoque(tmp_path / "estoque.json")
    srv = servidor.criar(("127.0.0.1", 0), estoque=estoque, caixa=caixa, acervo=acervo,
                         endereco_do_app="https://demo.exemplo/", reservas_por_hora=10)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", estoque, caixa
    srv.shutdown()


class SemSeguir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _pedir(url, metodo="GET", cabecalhos=None):
    req = urllib.request.Request(url, method=metodo, headers=cabecalhos or {}, data=b"" if metodo == "POST" else None)
    try:
        with urllib.request.build_opener(SemSeguir).open(req, timeout=5) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def test_pagina_inicial(painel):
    base, _, _ = painel
    status, _, corpo = _pedir(base + "/demo/")
    assert status == 200 and "Começar" in corpo.decode("utf-8")


def test_reserva_redireciona_para_o_acesso(painel):
    base, estoque, _ = painel
    estoque.guardar(_acesso(1))
    status, cab, _ = _pedir(base + "/demo/acessos", "POST")
    assert status == 303 and cab["Location"].startswith("/demo/a/")
    status, _, corpo = _pedir(base + cab["Location"])
    assert status == 200 and "mae-1@exemplo.invalid" in corpo.decode("utf-8")


def test_reserva_sem_estoque_pagina_preparando(painel):
    base, _, _ = painel
    status, _, corpo = _pedir(base + "/demo/acessos", "POST")
    assert status == 503 and "preparando" in corpo.decode("utf-8").lower()


def test_token_desconhecido_404(painel):
    base, _, _ = painel
    assert _pedir(base + "/demo/a/nao-existe")[0] == 404
    assert _pedir(base + "/demo/a/nao-existe/codigos")[0] == 404


def test_codigos_de_outro_acesso(painel):
    base, estoque, caixa = painel
    estoque.guardar(_acesso(1))
    estoque.guardar(_acesso(2))
    t1, _ = estoque.reservar()
    (caixa / "1.txt").write_text("canal: sms\npara: +5534900000001\n\nCódigo: 111111\n", encoding="utf-8")
    (caixa / "2.txt").write_text("canal: sms\npara: +5534900000002\n\nCódigo: 222222\n", encoding="utf-8")
    status, _, corpo = _pedir(base + f"/demo/a/{t1}/codigos")
    msgs = json.loads(corpo)
    assert status == 200
    assert {m["contato"] for m in msgs["mensagens"]} <= {"mae-1@exemplo.invalid", "+5534900000001",
                                                        "prof-1@exemplo.invalid", "+5534900000101"}
    assert [m["codigo"] for m in msgs["mensagens"]] == ["111111"]


def test_limite_de_reservas(painel):
    base, estoque, _ = painel
    for n in range(12):
        estoque.guardar(_acesso(n))
    cab = {"X-Forwarded-For": "203.0.113.7"}
    resultados = [_pedir(base + "/demo/acessos", "POST", cab)[0] for _ in range(11)]
    assert resultados[:10] == [303] * 10 and resultados[10] == 429
    assert _pedir(base + "/demo/acessos", "POST", {"X-Forwarded-For": "203.0.113.8"})[0] == 303


def test_baixar_laudo_do_jurado(painel):
    base, _, _ = painel
    status, cab, corpo = _pedir(base + "/demo/laudos/c.pdf")
    assert status == 200 and corpo.startswith(b"%PDF") and cab["Content-Type"] == "application/pdf"


def test_nao_baixa_laudo_do_historico_nem_fora(painel):
    base, _, _ = painel
    assert _pedir(base + "/demo/laudos/a.pdf")[0] == 404
    assert _pedir(base + "/demo/laudos/..%2Froteiro.json")[0] == 404
    assert _pedir(base + "/demo/laudos/roteiro.json")[0] == 404


def test_pagina_e_codigos_da_escola(painel):
    base, estoque, caixa = painel
    a = _acesso(1)
    estoque.guardar(Acesso(**{**a.__dict__, "escola_email": "escola-1@exemplo.invalid",
                              "escola_celular": "+5534900000201"}))
    token, _ = estoque.reservar()
    status, _, corpo = _pedir(base + f"/demo/a/{token}")
    texto = corpo.decode("utf-8")
    assert status == 200 and "<h2>Escola</h2>" in texto
    assert "escola-1@exemplo.invalid" in texto and "+5534900000201" in texto
    (caixa / "1.txt").write_text("canal: sms\npara: +5534900000201\n\nCódigo: 333333\n", encoding="utf-8")
    msgs = json.loads(_pedir(base + f"/demo/a/{token}/codigos")[2])["mensagens"]
    assert [m["codigo"] for m in msgs] == ["333333"]


def test_pagina_de_acesso_antigo_sem_escola(painel):
    base, estoque, _ = painel
    estoque.guardar(_acesso(1))
    token, _ = estoque.reservar()
    texto = _pedir(base + f"/demo/a/{token}")[2].decode("utf-8")
    assert "mae-1@exemplo.invalid" in texto and "<h2>Escola</h2>" not in texto and "$escola" not in texto
