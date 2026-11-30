import time

from painel import caixa


def _msg(pasta, nome, canal, para, texto, quando=None):
    arq = pasta / nome
    arq.write_text(f"canal: {canal}\npara: {para}\n\n{texto}\n", encoding="utf-8")
    if quando is not None:
        import os
        os.utime(arq, (quando, quando))


def test_mensagens_so_dos_contatos(tmp_path):
    _msg(tmp_path, "1.txt", "email", "mae@exemplo.invalid", "Entre: https://d/entrar#t=abc")
    _msg(tmp_path, "2.txt", "sms", "+5534900000001", "Código do aparelho: 123456")
    _msg(tmp_path, "3.txt", "email", "outra@exemplo.invalid", "Entre: https://d/entrar#t=zzz")
    msgs = caixa.mensagens(tmp_path, {"mae@exemplo.invalid", "+5534900000001"}, desde=0)
    assert {m["contato"] for m in msgs} == {"mae@exemplo.invalid", "+5534900000001"}


def test_extrai_link_e_codigo(tmp_path):
    _msg(tmp_path, "1.txt", "email", "mae@exemplo.invalid", "Entre: https://d/entrar#t=abc")
    _msg(tmp_path, "2.txt", "sms", "+5534900000001", "Código do aparelho: 123456")
    msgs = {m["canal"]: m for m in caixa.mensagens(tmp_path, {"mae@exemplo.invalid", "+5534900000001"}, desde=0)}
    assert msgs["email"]["link"] == "https://d/entrar#t=abc" and msgs["email"]["codigo"] is None
    assert msgs["sms"]["codigo"] == "123456" and msgs["sms"]["link"] is None


def test_ignora_antigas(tmp_path):
    agora = time.time()
    _msg(tmp_path, "1.txt", "sms", "+5534900000001", "Código: 111111", quando=agora - 3600)
    _msg(tmp_path, "2.txt", "sms", "+5534900000001", "Código: 222222", quando=agora)
    msgs = caixa.mensagens(tmp_path, {"+5534900000001"}, desde=agora - 60)
    assert [m["codigo"] for m in msgs] == ["222222"]


def test_mais_novas_primeiro(tmp_path):
    agora = time.time()
    _msg(tmp_path, "a.txt", "sms", "+5534900000001", "Código: 111111", quando=agora - 10)
    _msg(tmp_path, "b.txt", "sms", "+5534900000001", "Código: 222222", quando=agora)
    assert [m["codigo"] for m in caixa.mensagens(tmp_path, {"+5534900000001"}, desde=0)] == ["222222", "111111"]


def test_ultima_mensagem_espera_e_acha(tmp_path):
    _msg(tmp_path, "1.txt", "email", "mae@exemplo.invalid", "Entre: https://d/entrar#t=abc")
    texto = caixa.ultima_mensagem(tmp_path, "mae@exemplo.invalid", desde=0, prazo_s=2)
    assert "#t=abc" in texto


def test_ultima_mensagem_sem_mensagem(tmp_path):
    import pytest
    with pytest.raises(TimeoutError):
        caixa.ultima_mensagem(tmp_path, "ninguem@exemplo.invalid", desde=0, prazo_s=0.3)
