"""Testes do código de acesso do serviço de leitura (tarefa 6).

O código dos testes é gerado na hora com `secrets.token_hex(32)`: nenhum segredo em arquivo.
"""
from __future__ import annotations

import ast
import hmac
import secrets
import sys
import traceback
from pathlib import Path

import pytest

from ia.leitura import ConfiguracaoInvalida, acesso

C = secrets.token_hex(32)
CB = C.encode("ascii")
MARCA = "Zyxw"  # se aparecer numa mensagem de erro, o código vazou


def test_constantes():
    assert acesso.TAMANHO_MINIMO == 32 and acesso.TAMANHO_MAXIMO == 256
    assert acesso.ALFABETO.pattern == r"[A-Za-z0-9_.+/=-]+"


def test_codigo_por_variavel_e_por_arquivo(tmp_path):
    arquivo = tmp_path / "codigo"
    arquivo.write_bytes(CB + b"\n")
    por_variavel = acesso.carregar_codigo({"LEITURA_CODIGO": C})
    por_arquivo = acesso.carregar_codigo({"LEITURA_CODIGO_ARQUIVO": str(arquivo)})
    assert por_variavel == por_arquivo == CB
    assert type(por_variavel) is bytes and type(por_arquivo) is bytes


@pytest.mark.parametrize("final", [b"", b"\n", b"\r\n"])
def test_arquivo_sem_quebra_ou_com_quebra_final(tmp_path, final):
    arquivo = tmp_path / "codigo"
    arquivo.write_bytes(CB + final)
    assert acesso.carregar_codigo({"LEITURA_CODIGO_ARQUIVO": str(arquivo)}) == CB


@pytest.mark.parametrize("env", [{}, {"LEITURA_CODIGO": "x" * 32, "LEITURA_CODIGO_ARQUIVO": "/nao"},
                                 {"LEITURA_CODIGO": "x" * 31}, {"LEITURA_CODIGO": "x" * 257},
                                 {"LEITURA_CODIGO": "a" * 20 + " " + "b" * 20}, {"LEITURA_CODIGO": "ç" * 40},
                                 {"LEITURA_CODIGO_ARQUIVO": "/arquivo/que/nao/existe"}])
def test_codigo_recusado(env):
    with pytest.raises(ConfiguracaoInvalida) as e:
        acesso.carregar_codigo(env)
    assert e.value.args == ("codigo_de_acesso",)


@pytest.mark.parametrize("env", [
    {"LEITURA_CODIGO": ""},
    {"LEITURA_CODIGO": "x" * 40 + "\n"},             # a variável não tem quebra de linha tirada
    {"LEITURA_CODIGO": " " + "x" * 40},
    {"LEITURA_CODIGO": "x" * 40 + "\t"},
    {"LEITURA_CODIGO": chr(0x0663) * 40},             # dígito arábico-índico: fora do alfabeto
    {"LEITURA_CODIGO": chr(0xFF21) * 40},             # letra de largura cheia: fora do alfabeto
    {"LEITURA_CODIGO": "x" * 39 + "!"},
    {"LEITURA_CODIGO": "", "LEITURA_CODIGO_ARQUIVO": ""},
    {"LEITURA_CODIGO_ARQUIVO": ""},
    {"LEITURA_CODIGO_ARQUIVO": "nome\x00com_nulo"},
])
def test_outros_codigos_recusados(env):
    with pytest.raises(ConfiguracaoInvalida) as e:
        acesso.carregar_codigo(env)
    assert e.value.args == ("codigo_de_acesso",)


@pytest.mark.parametrize("conteudo", [
    pytest.param(CB + b"\n\n", id="duas_quebras"),            # só a última quebra sai
    pytest.param(CB + b" \n", id="espaco_no_fim"),
    pytest.param(b" " + CB, id="espaco_no_inicio"),
    pytest.param(CB + b"\r", id="so_cr_no_fim"),
    pytest.param(CB + b"\x00", id="nulo_no_fim"),
    pytest.param("ç".encode("utf-8") * 40, id="fora_de_ascii"),
    pytest.param(b"", id="vazio"),
    pytest.param(b"\n", id="so_quebra"),
    pytest.param(b"x" * 31 + b"\n", id="31_caracteres"),
    pytest.param(b"x" * 257 + b"\n", id="257_caracteres"),
    pytest.param(b"x" * 256 + b"\r\nx", id="256_e_sobra_depois_da_quebra"),
    pytest.param(b"x" * 1_000_000, id="um_milhao_de_bytes"),  # recusado sem ser lido inteiro
])
def test_arquivo_recusado(tmp_path, conteudo):
    arquivo = tmp_path / "codigo"
    arquivo.write_bytes(conteudo)
    with pytest.raises(ConfiguracaoInvalida) as e:
        acesso.carregar_codigo({"LEITURA_CODIGO_ARQUIVO": str(arquivo)})
    assert e.value.args == ("codigo_de_acesso",)


def test_arquivo_que_e_pasta(tmp_path):
    with pytest.raises(ConfiguracaoInvalida):
        acesso.carregar_codigo({"LEITURA_CODIGO_ARQUIVO": str(tmp_path)})


def test_limites_aceitos(tmp_path):
    longo = "A9_.+/=-" * 32
    assert len(longo) == 256
    for codigo in ("x" * 32, longo):
        assert acesso.carregar_codigo({"LEITURA_CODIGO": codigo}) == codigo.encode("ascii")
        arquivo = tmp_path / "codigo"
        arquivo.write_bytes(codigo.encode("ascii") + b"\r\n")
        assert acesso.carregar_codigo({"LEITURA_CODIGO_ARQUIVO": str(arquivo)}) == codigo.encode("ascii")


def _texto_do_erro(env):
    with pytest.raises(ConfiguracaoInvalida) as e:
        acesso.carregar_codigo(env)
    erro = e.value
    return erro, str(erro) + repr(erro) + "".join(traceback.format_exception(type(erro), erro, erro.__traceback__))


@pytest.mark.parametrize("segredo", [MARCA * 10 + " ", MARCA * 10 + "ç", MARCA * 70, MARCA * 7])
def test_mensagem_sem_o_codigo(tmp_path, segredo):
    erro, texto = _texto_do_erro({"LEITURA_CODIGO": segredo})
    assert MARCA not in texto and str(erro) == "codigo_de_acesso"
    assert erro.__cause__ is None and (erro.__context__ is None or erro.__suppress_context__)

    arquivo = tmp_path / "codigo"
    arquivo.write_bytes(segredo.encode("utf-8") + b"\n")
    erro, texto = _texto_do_erro({"LEITURA_CODIGO_ARQUIVO": str(arquivo)})
    assert MARCA not in texto and str(erro) == "codigo_de_acesso"
    assert erro.__cause__ is None and (erro.__context__ is None or erro.__suppress_context__)


def test_mensagem_sem_o_codigo_quando_vem_dos_dois_lados():
    erro, texto = _texto_do_erro({"LEITURA_CODIGO": MARCA * 10, "LEITURA_CODIGO_ARQUIVO": "/nao"})
    assert MARCA not in texto


@pytest.mark.parametrize("cabecalho,esperado", [(f"Bearer {C}", True), (f"Bearer {C[:-1]}x", False), (f"Bearer {C}x", False),
                                                (None, False), (f"bearer {C}", False), (f"Bearer  {C}", False), ("Bearer ç" * 8, False)])
def test_autorizado(cabecalho, esperado):
    assert acesso.autorizado(cabecalho, CB) is esperado


@pytest.mark.parametrize("cabecalho", [
    "", "Bearer ", "Bearer", C, f" Bearer {C}", f"Bearer {C} ", f"Bearer {C}\r\n", f"Basic {C}",
    f"Bearer {C[:-1]}", f"Bearer {C[:-1]}" + chr(0xE9), f"Bearer {C}" + chr(0x00A0),
    f"Bearer {C},Bearer {C}", f"Bearer {C.upper()}",
])
def test_autorizado_recusa(cabecalho):
    assert acesso.autorizado(cabecalho, CB) is False


@pytest.mark.parametrize("cabecalho", [CB, b"Bearer " + CB, 123, ["Bearer", C]])
def test_cabecalho_que_nao_e_texto(cabecalho):
    assert acesso.autorizado(cabecalho, CB) is False


@pytest.mark.parametrize("cabecalho,codigo", [
    ("Bearer ", b""),                 # código vazio nunca autoriza
    ("Bearer abc", b"abc"),           # código curto demais nunca autoriza
    (f"Bearer {C}", C),               # código em texto, e não em bytes
    (f"Bearer {C}", None),
])
def test_codigo_fora_do_formato_nunca_autoriza(cabecalho, codigo):
    assert acesso.autorizado(cabecalho, codigo) is False


def test_compara_em_tempo_constante(monkeypatch):
    chamadas = []
    original = hmac.compare_digest

    def espiao(a, b):
        chamadas.append((a, b))
        return original(a, b)

    monkeypatch.setattr(acesso.hmac, "compare_digest", espiao)
    assert acesso.autorizado(f"Bearer {C}", CB) is True
    assert chamadas == [(CB, CB)]

    chamadas.clear()
    errado = C[:-1] + "x"
    assert acesso.autorizado(f"Bearer {errado}", CB) is False
    assert chamadas == [(errado.encode("ascii"), CB)]


def test_resposta_vem_so_do_compare_digest(monkeypatch):
    # Se o compare_digest diz que não, nem o código certo passa: não há atalho com ==.
    monkeypatch.setattr(acesso.hmac, "compare_digest", lambda a, b: False)
    assert acesso.autorizado(f"Bearer {C}", CB) is False


PROIBIDOS = {"socket", "urllib", "http", "ssl", "asyncio", "requests", "numpy", "cv2", "torch"}


def _modulos_importados(caminho: Path) -> set:
    arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    nomes = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            nomes |= {a.name for a in no.names}
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0, "importação relativa"
            nomes.add(no.module)
    return nomes


def test_so_biblioteca_padrao():
    nomes = _modulos_importados(Path(acesso.__file__))
    raizes = {n.split(".")[0] for n in nomes}
    assert raizes <= set(sys.stdlib_module_names) | {"ia"}, raizes
    assert not raizes & PROIBIDOS
    assert {n for n in nomes if n.startswith("ia")} <= {"ia.leitura"}
