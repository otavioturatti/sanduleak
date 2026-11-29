"""Testes do código de acesso da caixa (Tarefa 9).

Todo código usado aqui é sorteado na hora com `secrets`: nenhum segredo em arquivo.
"""

import hmac
import secrets

import pytest

from ia.caixa.hospedeiro import acesso
from ia.caixa.hospedeiro.acesso import CodigoInvalido, autorizado, codigo_valido, ler_codigo


def _codigo(tamanho: int = 43) -> str:
    """Um código no formato, com todos os caracteres especiais do alfabeto."""
    base = "Az09_.+/=-" + secrets.token_hex(tamanho)
    return base[:tamanho]


# ler_codigo


def test_ler_codigo_da_variavel():
    c = _codigo()
    assert ler_codigo({"CAIXA_CODIGO": c}) == c.encode("ascii")


def test_ler_codigo_do_arquivo(tmp_path):
    c = _codigo()
    for final in ("\n", "\r\n", ""):
        arquivo = tmp_path / "codigo"
        arquivo.write_bytes((c + final).encode("ascii"))
        assert ler_codigo({"CAIXA_CODIGO_ARQUIVO": str(arquivo)}) == c.encode("ascii")


def test_ler_codigo_nenhum_ou_os_dois(tmp_path):
    c = _codigo()
    arquivo = tmp_path / "codigo"
    arquivo.write_text(c + "\n", encoding="ascii")
    with pytest.raises(CodigoInvalido):
        ler_codigo({})
    with pytest.raises(CodigoInvalido):
        ler_codigo({"CAIXA_CODIGO": c, "CAIXA_CODIGO_ARQUIVO": str(arquivo)})
    # A presença conta, mesmo vazia: as duas definidas é erro.
    with pytest.raises(CodigoInvalido):
        ler_codigo({"CAIXA_CODIGO": "", "CAIXA_CODIGO_ARQUIVO": str(arquivo)})
    with pytest.raises(CodigoInvalido):
        ler_codigo({"CAIXA_CODIGO": c, "CAIXA_CODIGO_ARQUIVO": ""})
    # Outras variáveis não contam.
    with pytest.raises(CodigoInvalido):
        ler_codigo({"LEITURA_CODIGO": c, "CAIXA_CODIGO_X": c})


def test_ler_codigo_curto():
    with pytest.raises(CodigoInvalido):
        ler_codigo({"CAIXA_CODIGO": _codigo(31)})
    with pytest.raises(CodigoInvalido):
        ler_codigo({"CAIXA_CODIGO": ""})


def test_ler_codigo_nos_limites_de_tamanho():
    assert len(ler_codigo({"CAIXA_CODIGO": _codigo(32)})) == 32
    assert len(ler_codigo({"CAIXA_CODIGO": _codigo(256)})) == 256
    with pytest.raises(CodigoInvalido):
        ler_codigo({"CAIXA_CODIGO": _codigo(257)})


@pytest.mark.parametrize("estranho", [" ", "!", "é", "\n", "\t", "%", ":", "\x00", "٠"])
def test_ler_codigo_fora_do_alfabeto(estranho):
    c = _codigo(40)
    with pytest.raises(CodigoInvalido):
        ler_codigo({"CAIXA_CODIGO": c[:20] + estranho + c[20:]})


def test_arquivo_tira_so_a_quebra_final(tmp_path):
    c = _codigo()
    arquivo = tmp_path / "codigo"
    for conteudo in (c + "\n\n", c + " \n", "\n" + c, c + "\r", c + "\r\n\n", " " + c,
                     c + "\n\r\n", c + "\r\n\r\n", c + "\r\r\n"):
        arquivo.write_bytes(conteudo.encode("ascii"))
        with pytest.raises(CodigoInvalido):
            ler_codigo({"CAIXA_CODIGO_ARQUIVO": str(arquivo)})


def test_arquivo_com_byte_fora_de_ascii(tmp_path):
    c = _codigo()
    arquivo = tmp_path / "codigo"
    arquivo.write_bytes(c.encode("ascii")[:20] + b"\xff" + c.encode("ascii")[20:])
    with pytest.raises(CodigoInvalido):
        ler_codigo({"CAIXA_CODIGO_ARQUIVO": str(arquivo)})


def test_arquivo_grande_nao_e_lido_inteiro(tmp_path):
    arquivo = tmp_path / "codigo"
    arquivo.write_bytes(b"a" * (10 * 1024 * 1024))
    with pytest.raises(CodigoInvalido):
        ler_codigo({"CAIXA_CODIGO_ARQUIVO": str(arquivo)})


def test_arquivo_que_nao_da_para_ler(tmp_path):
    with pytest.raises(CodigoInvalido):
        ler_codigo({"CAIXA_CODIGO_ARQUIVO": str(tmp_path / "nao-existe")})
    with pytest.raises(CodigoInvalido):
        ler_codigo({"CAIXA_CODIGO_ARQUIVO": str(tmp_path)})


def test_mensagem_nunca_leva_o_codigo(tmp_path):
    c = _codigo(40)
    ruins = [c[:31], c + "!", c + " " + c]
    for ruim in ruins:
        with pytest.raises(CodigoInvalido) as e:
            ler_codigo({"CAIXA_CODIGO": ruim})
        assert c[:31] not in str(e.value) and c[:31] not in repr(e.value)
        assert e.value.__cause__ is None and e.value.__context__ is None
    arquivo = tmp_path / "codigo"
    arquivo.write_text(c + "!\n", encoding="ascii")
    with pytest.raises(CodigoInvalido) as e:
        ler_codigo({"CAIXA_CODIGO_ARQUIVO": str(arquivo)})
    assert c not in str(e.value)
    assert e.value.__cause__ is None and e.value.__context__ is None
    with pytest.raises(CodigoInvalido) as e:
        ler_codigo({"CAIXA_CODIGO_ARQUIVO": str(tmp_path / "nao-existe")})
    assert e.value.__cause__ is None and e.value.__context__ is None


def test_codigo_valido():
    c = _codigo().encode("ascii")
    assert codigo_valido(c)
    assert not codigo_valido(c.decode("ascii"))
    assert not codigo_valido(b"")
    assert not codigo_valido(c[:31])
    assert not codigo_valido(c + b"\n")
    assert not codigo_valido(None)


# autorizado


def test_autorizado_usa_compare_digest(monkeypatch):
    chamadas = []
    original = hmac.compare_digest

    def espiao(a, b):
        chamadas.append((a, b))
        return original(a, b)

    monkeypatch.setattr(hmac, "compare_digest", espiao)
    c = _codigo().encode("ascii")
    assert autorizado("Bearer " + c.decode("ascii"), c) is True
    assert chamadas == [(c, c)]
    chamadas.clear()
    outro = ("x" * 43).encode("ascii")
    assert autorizado("Bearer " + outro.decode("ascii"), c) is False
    assert chamadas == [(outro, c)]
    chamadas.clear()
    # Um prefixo do código, ou o código com um caractere trocado, também passam pela comparação.
    assert autorizado("Bearer " + c.decode("ascii")[:-1], c) is False
    assert autorizado("Bearer " + c.decode("ascii")[:-1] + "#", c) is False
    assert len(chamadas) == 2


def test_autorizado_casos():
    c = _codigo().encode("ascii")
    texto = c.decode("ascii")
    assert autorizado("Bearer " + texto, c)
    assert not autorizado(None, c)
    assert not autorizado("", c)
    assert not autorizado(texto, c)
    assert not autorizado("bearer " + texto, c)
    assert not autorizado("BEARER " + texto, c)
    assert not autorizado("Bearer  " + texto, c)
    assert not autorizado("Bearer " + texto + " ", c)
    assert not autorizado(" Bearer " + texto, c)
    assert not autorizado("Basic " + texto, c)
    assert not autorizado("Bearer " + texto + "é", c)
    assert not autorizado("Bearer\t" + texto, c)
    assert not autorizado(b"Bearer " + c, c)


def test_codigo_fora_do_formato_nunca_autoriza():
    # Um código vazio ou curto no servidor não pode deixar passar "Bearer " nem nada.
    assert not autorizado("Bearer ", b"")
    assert not autorizado("Bearer abc", b"abc")
    assert not autorizado("Bearer " + "a" * 31, b"a" * 31)
    assert not autorizado("Bearer " + "a" * 40, "a" * 40)


def test_nomes_das_variaveis():
    assert acesso.VARIAVEL == "CAIXA_CODIGO"
    assert acesso.VARIAVEL_ARQUIVO == "CAIXA_CODIGO_ARQUIVO"
