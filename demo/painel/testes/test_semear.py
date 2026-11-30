import pytest

from painel import semear
from painel.testes import api_falsa

ROTEIRO = {"crianca": "Aurora Fontarel Ourivel", "nascimento": "2015-03-25",
           "historico": ["L/a.pdf", "L/b.pdf"], "para_o_jurado": ["L/c.pdf", "L/d.pdf"],
           "datas": {"L/a.pdf": "2024-02-24", "L/b.pdf": "2024-07-08", "L/c.pdf": "2024-11-16", "L/d.pdf": "2025-04-04"}}


@pytest.fixture
def back(tmp_path):
    caixa = tmp_path / "caixa"
    caixa.mkdir()
    para_enviar = tmp_path / "para-enviar" / "L"
    para_enviar.mkdir(parents=True)
    for nome in ("a.pdf", "b.pdf", "c.pdf", "d.pdf"):
        (para_enviar / nome).write_bytes(b"%PDF-1.7 ficticio " + nome.encode())
    servidor, estado = api_falsa.criar(caixa)
    base = f"http://127.0.0.1:{servidor.server_address[1]}/api/v1"
    yield base, caixa, para_enviar.parent, estado
    servidor.shutdown()


def _revisor(base, caixa):
    revisor = semear.Pessoa("revisor", base, "https://demo.exemplo", email="demo-revisor@exemplo.invalid",
                            celular="+5534900000000", esperar=lambda s: None)
    semear.entrar(revisor, caixa)
    return revisor


def test_preparar_cria_um_acesso_completo(back):
    base, caixa, para_enviar, estado = back
    acesso = semear.preparar(base, "https://demo.exemplo", caixa, _revisor(base, caixa), ROTEIRO, para_enviar,
                             prova=b"\x89PNG\r\n\x1a\n", esperar=lambda s: None)
    assert acesso.mae_email.endswith("@exemplo.invalid") and acesso.prof_email.endswith("@exemplo.invalid")
    assert acesso.crianca_id
    aprovados = [item for item, d in estado.decisoes if d.get("decisao") == "aprovado"]
    assert aprovados[0] == estado.vinculo_por_crianca[acesso.crianca_id]
    assert "antigo" not in aprovados
    assert [c for _, c in estado.confirmacoes] == [{"dataColeta": "2024-02-24"}, {"dataColeta": "2024-07-08"}]
    decisoes_de_item = [d for item, d in estado.decisoes if item in ("r2", "r3")]
    assert {"decisao": "corrigido", "valorCorrigido": 51.0} in decisoes_de_item
    assert {"decisao": "nao_e_exame"} in decisoes_de_item


def test_semear_429(back):
    base, caixa, para_enviar, estado = back
    revisor = _revisor(base, caixa)
    estado.recusar_proximo_login = 1
    antes = sum(1 for c in estado.chamadas if c == ("POST", "/auth/link"))
    semear.preparar(base, "https://demo.exemplo", caixa, revisor, ROTEIRO, para_enviar,
                    prova=b"\x89PNG\r\n\x1a\n", esperar=lambda s: None)
    depois = sum(1 for c in estado.chamadas if c == ("POST", "/auth/link"))
    assert depois - antes == 2  # a mãe pediu o link duas vezes: a primeira levou 429


def test_origem_enviada(back):
    base, caixa, _, estado = back
    errado = semear.Pessoa("mae", base, "https://outro.exemplo", esperar=lambda s: None)
    status, _ = errado.chamar("POST", "/auth/link", {"email": errado.email, "celular": errado.celular})
    assert status == 403


def test_celular_ficticio_fica_na_faixa_que_nao_existe():
    # celular no Brasil é 9 seguido de 6, 7, 8 ou 9; 9 0xxx-xxxx não é de ninguém
    for _ in range(300):
        celular = semear.celular_ficticio()
        assert celular.startswith("+553490") and len(celular) == 14 and celular[1:].isdigit()


def test_preparar_cria_a_escola_com_cartao_e_aviso(back):
    base, caixa, para_enviar, estado = back
    acesso = semear.preparar(base, "https://demo.exemplo", caixa, _revisor(base, caixa), ROTEIRO, para_enviar,
                             prova=b"\x89PNG\r\n\x1a\n", esperar=lambda s: None)
    assert acesso.escola_email.endswith("@exemplo.invalid")
    for celular in (acesso.mae_celular, acesso.prof_celular, acesso.escola_celular):
        assert celular.startswith("+553490")
    assert [c["tipoUsuario"] for c in estado.convites_pedidos] == ["profissional", "escola"]
    assert estado.convites_pedidos[1]["contato"] == acesso.escola_email
    assert [c for c, _ in estado.sobre] == [acesso.crianca_id] and estado.sobre[0][1]["conteudo"]
    assert [c for c, _ in estado.alertas] == [acesso.crianca_id]
    assert estado.alertas[0][1]["destinatarios"] == "todos" and estado.alertas[0][1]["texto"]
    # o aviso sai depois do convite da escola, para ela estar entre os destinatários
    ordem = [c for c in estado.chamadas if c[0] == "POST" and (c[1].endswith("/invites") or c[1].endswith("/alerts"))]
    assert [c[1].rsplit("/", 1)[1] for c in ordem] == ["invites", "invites", "alerts"]
