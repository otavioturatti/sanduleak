from painel.estoque import Acesso, Estoque


def _acesso(n):
    return Acesso(mae_email=f"mae-{n}@exemplo.invalid", mae_celular=f"+553490000000{n}",
                  prof_email=f"prof-{n}@exemplo.invalid", prof_celular=f"+553490000010{n}",
                  crianca_id=f"c{n}", criado_em=1.0)


def test_reserva_unica(tmp_path):
    e = Estoque(tmp_path / "estoque.json")
    e.guardar(_acesso(1))
    e.guardar(_acesso(2))
    assert e.livres() == 2
    t1, a1 = e.reservar()
    t2, a2 = e.reservar()
    assert t1 != t2 and a1 != a2
    assert e.livres() == 0
    assert e.buscar(t1) == a1 and e.buscar(t2) == a2


def test_reserva_sem_estoque(tmp_path):
    assert Estoque(tmp_path / "estoque.json").reservar() is None


def test_estoque_sobrevive(tmp_path):
    arq = tmp_path / "estoque.json"
    e = Estoque(arq)
    e.guardar(_acesso(1))
    e.guardar(_acesso(2))
    token, acesso = e.reservar()
    de_novo = Estoque(arq)
    assert de_novo.livres() == 1
    assert de_novo.buscar(token) == acesso


def test_token_desconhecido(tmp_path):
    assert Estoque(tmp_path / "estoque.json").buscar("nao-existe") is None


def test_acesso_antigo_sem_escola_continua_abrindo(tmp_path):
    import json
    arquivo = tmp_path / "estoque.json"
    antigo = {"mae_email": "m@exemplo.invalid", "mae_celular": "+5534900000001", "prof_email": "p@exemplo.invalid",
              "prof_celular": "+5534900000002", "crianca_id": "c1", "criado_em": 1.0}
    arquivo.write_text(json.dumps({"livres": [], "reservados": {"t1": antigo}}), encoding="utf-8")
    acesso = Estoque(arquivo).buscar("t1")
    assert acesso.mae_email == "m@exemplo.invalid" and acesso.escola_email == "" and acesso.escola_celular == ""
