"""Leitura do código de acesso e conferência do cabeçalho Authorization."""
import pytest
from ia.contrato.acesso import CodigoInvalido, autorizado, ler_codigo


def test_pela_variavel_e_pelo_arquivo(tmp_path):
    codigo = "a" * 40
    (tmp_path / "c").write_text(codigo + "\n", encoding="utf-8", newline="\n")
    assert ler_codigo({"INGESTAO_CODIGO": codigo}) == codigo
    assert ler_codigo({"INGESTAO_CODIGO_ARQUIVO": str(tmp_path / "c")}) == codigo


def test_arquivo_com_bom_do_powershell(tmp_path):
    # Set-Content -Encoding utf8, no PowerShell 5.1, grava o BOM do UTF-8 e \r\n no fim.
    codigo = "a" * 40
    (tmp_path / "c").write_bytes(b"\xef\xbb\xbf" + codigo.encode("ascii") + b"\r\n")
    assert ler_codigo({"INGESTAO_CODIGO_ARQUIVO": str(tmp_path / "c")}) == codigo


def test_arquivo_em_utf16_pede_utf8_sem_repetir_o_conteudo(tmp_path):
    # O ">" do PowerShell 5.1 grava UTF-16 com BOM.
    codigo = "C0d1g0" + "b" * 34
    (tmp_path / "c").write_bytes((codigo + "\r\n").encode("utf-16"))
    with pytest.raises(CodigoInvalido) as erro:
        ler_codigo({"INGESTAO_CODIGO_ARQUIVO": str(tmp_path / "c")})
    assert "UTF-8" in str(erro.value)
    assert "C0d1g0" not in str(erro.value) and "C\\x000" not in str(erro.value)


@pytest.mark.parametrize("ambiente", [{}, {"INGESTAO_CODIGO": "a" * 31}, {"INGESTAO_CODIGO": "a" * 257},
                                      {"INGESTAO_CODIGO": "a" * 40, "INGESTAO_CODIGO_ARQUIVO": "x"},
                                      {"INGESTAO_CODIGO_ARQUIVO": "nao-existe"}])
def test_codigo_recusado(ambiente):
    with pytest.raises(CodigoInvalido):
        ler_codigo(ambiente)


@pytest.mark.parametrize("cabecalho, esperado", [
    ("Bearer " + "a" * 40, True), (None, False), ("", False), ("bearer " + "a" * 40, False),
    ("Bearer " + "b" * 40, False), ("Bearer " + "a" * 39, False), ("Bearer  " + "a" * 40, False)])
def test_autorizado(cabecalho, esperado):
    assert autorizado(cabecalho, "a" * 40) is esperado


def test_compara_em_tempo_constante(monkeypatch):
    chamadas = []
    import ia.contrato.acesso as acesso
    monkeypatch.setattr(acesso.hmac, "compare_digest", lambda a, b: chamadas.append((a, b)) or True)
    autorizado("Bearer " + "a" * 40, "a" * 40)
    assert len(chamadas) == 1
