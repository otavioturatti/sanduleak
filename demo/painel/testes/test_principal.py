from painel import __main__ as principal
from painel.estoque import Acesso, Estoque


def _acesso(n):
    return Acesso(mae_email=f"mae-{n}@exemplo.invalid", mae_celular="+5534900000001",
                  prof_email=f"prof-{n}@exemplo.invalid", prof_celular="+5534900000002",
                  crianca_id=f"c{n}", criado_em=1.0)


def test_encher_ate_o_alvo(tmp_path):
    estoque = Estoque(tmp_path / "e.json")
    feitos = []

    def preparar_um():
        feitos.append(1)
        return _acesso(len(feitos))

    principal.encher(estoque, alvo=3, preparar_um=preparar_um, esperar=lambda s: None, rodadas=10)
    assert estoque.livres() == 3 and len(feitos) == 3


def test_encher_segue_depois_de_falha(tmp_path):
    estoque = Estoque(tmp_path / "e.json")
    tentativas = []
    esperas = []

    def preparar_um():
        tentativas.append(1)
        if len(tentativas) == 1:
            raise RuntimeError("back fora do ar")
        return _acesso(len(tentativas))

    principal.encher(estoque, alvo=2, preparar_um=preparar_um, esperar=esperas.append, rodadas=10)
    assert estoque.livres() == 2 and len(tentativas) == 3
    assert 30 in esperas


def test_opcoes_padrao():
    opcoes = principal.ler_opcoes(["--caixa", "/c", "--estoque", "/e.json", "--acervo", "/a"],
                                  {"ORIGEM": "https://demo.exemplo", "REVISOR_EMAIL": "r@exemplo.invalid",
                                   "REVISOR_CELULAR": "+5534900000000"})
    assert opcoes.porta == 8200 and opcoes.alvo == 40
    assert opcoes.api == "http://api:8080/api/v1" and opcoes.origem == "https://demo.exemplo"
    assert opcoes.app == "https://demo.exemplo/"
