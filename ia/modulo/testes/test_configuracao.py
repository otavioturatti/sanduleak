"""Limites, fuso, códigos de acesso, chave mestra e endereços internos do módulo.

Todos os códigos e chaves são sorteados com secrets a cada teste. Nada aqui é segredo de verdade.
"""
from __future__ import annotations

import base64
import dataclasses
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from ia.contrato.acesso import autorizado
from ia.contrato.esquema import COTA_DE_ENVIOS_POR_DIA, COTA_DE_PAGINAS_POR_DIA, LIMITE_DE_BYTES
from ia.modulo import VERSAO, ConfiguracaoInvalida, limites
from ia.modulo.configuracao import Configuracao, carregar_chave_mestra, carregar_codigo, validar_url_interna
from ia.modulo.limites import FUSO, LIMITES, Limites, agora_utc, dia_de

CAIXA = "MODULO_CODIGO_CAIXA"
CHAVE = "MODULO_CHAVE_MESTRA"


def novo_codigo() -> str:
    """64 caracteres em [A-Za-z0-9_-], dentro do formato de código."""
    return secrets.token_urlsafe(48)


def nova_chave() -> tuple[bytes, str]:
    chave = secrets.token_bytes(32)
    return chave, base64.b64encode(chave).decode("ascii")


def ambiente(tmp_path: Path, **mais: str | None) -> dict[str, str]:
    """Um ambiente completo e válido; `mais` troca variáveis, e None tira a variável."""
    _, texto = nova_chave()
    env = {"MODULO_ENDERECO": "0.0.0.0", "MODULO_PASTA": str(tmp_path / "dados"),
           "MODULO_URL_CAIXA": "http://10.10.1.5:8090", "MODULO_URL_LEITURA": "http://10.10.1.6:8100",
           "INGESTAO_CODIGO": novo_codigo(), CAIXA: novo_codigo(), "MODULO_CODIGO_LEITURA": novo_codigo(),
           CHAVE: texto}
    for nome, valor in mais.items():
        if valor is None:
            env.pop(nome, None)
        else:
            env[nome] = valor
    return env


# Pacote

def test_versao_e_excecao():
    assert VERSAO == "0.1.0"
    assert issubclass(ConfiguracaoInvalida, Exception)


# Limites

CAMPOS = [
    ("entrada_max_bytes", 52_428_800), ("envios_por_dia", 50), ("paginas_por_dia", 300),
    ("falhas_seguidas_para_reduzir", 5), ("envios_por_dia_reduzido", 10), ("paginas_por_dia_reduzido", 60),
    ("recebendo_ao_mesmo_tempo", 4), ("caixa_simultaneos", 2), ("caixa_prazo_s", 420.0),
    ("caixa_quedas_maximas", 3), ("caixa_resposta_max_bytes", 2_147_483_648), ("leitura_simultaneos", 16),
    ("leitura_prazo_s", 660.0), ("leitura_tentativas_por_pagina", 3), ("leitura_resposta_max_bytes", 2_097_152),
    ("impresso_max_bytes", 4096), ("itens_max", 500), ("espera_inicial_s", 5.0), ("espera_maxima_s", 60.0),
    ("espera_fila_cheia_s", 2.0), ("saude_intervalo_s", 10.0), ("pedaco_bytes", 65_536),
]


def test_limites_na_ordem_e_com_os_padroes():
    assert [(c.name, c.default) for c in dataclasses.fields(Limites)] == CAMPOS
    for nome, padrao in CAMPOS:
        assert type(getattr(LIMITES, nome)) is type(padrao), nome
    assert LIMITES == Limites()


def test_limites_batem_com_o_contrato():
    assert LIMITES.entrada_max_bytes == LIMITE_DE_BYTES
    assert LIMITES.envios_por_dia == COTA_DE_ENVIOS_POR_DIA
    assert LIMITES.paginas_por_dia == COTA_DE_PAGINAS_POR_DIA


def test_limites_congelados():
    with pytest.raises(dataclasses.FrozenInstanceError):
        LIMITES.envios_por_dia = 1  # type: ignore[misc]
    assert Limites(envios_por_dia=2).envios_por_dia == 2


def test_limites_a_confirmar_marcados():
    texto = Path(limites.__file__).read_text(encoding="utf-8")
    for campo in ("falhas_seguidas_para_reduzir", "envios_por_dia_reduzido", "paginas_por_dia_reduzido"):
        assert any(campo in l and "a confirmar pelo João" in l for l in texto.splitlines())


def test_dia_em_sao_paulo():
    assert dia_de(datetime(2026, 11, 24, 2, 59, tzinfo=timezone.utc)) == "2026-11-23"
    assert dia_de(datetime(2026, 11, 24, 3, 0, tzinfo=timezone.utc)) == "2026-11-24"


def test_fuso_fixo_e_instante_com_fuso():
    assert FUSO.utcoffset(None) == timedelta(hours=-3)
    # Janeiro, que teria horário de verão no passado: o fuso continua fixo em UTC-3.
    assert dia_de(datetime(2027, 1, 15, 2, 30, tzinfo=timezone.utc)) == "2027-01-14"
    # Outro fuso de entrada: vale o instante, não o relógio de parede.
    assert dia_de(datetime(2026, 11, 23, 23, 30, tzinfo=timezone(timedelta(hours=-5)))) == "2026-11-24"
    with pytest.raises(ValueError):
        dia_de(datetime(2026, 11, 24, 12, 0))


def test_agora_utc():
    antes = datetime.now(timezone.utc)
    agora = agora_utc()
    assert agora.utcoffset() == timedelta(0)
    assert antes <= agora <= datetime.now(timezone.utc)


# Códigos

def test_codigo_por_variavel_e_por_arquivo(tmp_path):
    codigo = novo_codigo()
    com_quebra, sem_quebra = tmp_path / "com-quebra", tmp_path / "sem-quebra"
    com_quebra.write_text(codigo + "\n", encoding="utf-8", newline="\n")
    sem_quebra.write_text(codigo, encoding="utf-8", newline="\n")
    assert carregar_codigo({CAIXA: codigo}, CAIXA) == codigo
    assert carregar_codigo({CAIXA + "_ARQUIVO": str(com_quebra)}, CAIXA) == codigo
    assert carregar_codigo({CAIXA + "_ARQUIVO": str(sem_quebra)}, CAIXA) == codigo


def _arquivo(pasta: Path, conteudo: bytes) -> str:
    caminho = pasta / ("c-" + secrets.token_hex(4))
    caminho.write_bytes(conteudo)
    return str(caminho)


CASOS_RECUSADOS = {
    "nenhuma_das_duas": lambda c, t: {},
    "as_duas": lambda c, t: {CAIXA: c, CAIXA + "_ARQUIVO": _arquivo(t, c.encode())},
    "31_caracteres": lambda c, t: {CAIXA: c[:31]},
    "257_caracteres": lambda c, t: {CAIXA: (c * 5)[:257]},
    "espaco_no_meio": lambda c, t: {CAIXA: c[:20] + " " + c[20:40]},
    "cedilha": lambda c, t: {CAIXA: c[:39] + "ç"},
    "arquivo_inexistente": lambda c, t: {CAIXA + "_ARQUIVO": str(t / "nao-existe")},
    "duas_quebras_no_fim": lambda c, t: {CAIXA + "_ARQUIVO": _arquivo(t, (c + "\n\n").encode())},
    "arquivo_que_nao_e_utf8": lambda c, t: {CAIXA + "_ARQUIVO": _arquivo(t, c.encode() + b"\xff")},
}


@pytest.mark.parametrize("caso", sorted(CASOS_RECUSADOS))
def test_codigo_recusado(tmp_path, caso):
    codigo = novo_codigo()
    with pytest.raises(ConfiguracaoInvalida) as erro:
        carregar_codigo(CASOS_RECUSADOS[caso](codigo, tmp_path), CAIXA)
    assert str(erro.value) == "modulo_codigo_caixa"
    assert codigo[:16] not in str(erro.value) and codigo[:16] not in repr(erro.value)
    assert erro.value.__cause__ is None and erro.value.__context__ is None


def test_codigo_em_arquivo_com_bom(tmp_path):
    """Como ia.contrato.acesso.ler_codigo: utf-8-sig tira o BOM que o PowerShell 5.1 grava."""
    codigo = novo_codigo()
    arquivo = tmp_path / "codigo"
    arquivo.write_text(codigo + "\n", encoding="utf-8-sig", newline="\n")
    assert arquivo.read_bytes().startswith(b"\xef\xbb\xbf")
    assert carregar_codigo({CAIXA + "_ARQUIVO": str(arquivo)}, CAIXA) == codigo
    # O BOM só sai no começo do arquivo; no meio ou no fim, o código é recusado.
    no_fim = tmp_path / "bom-no-fim"
    no_fim.write_bytes(codigo.encode() + b"\xef\xbb\xbf")
    with pytest.raises(ConfiguracaoInvalida):
        carregar_codigo({CAIXA + "_ARQUIVO": str(no_fim)}, CAIXA)


def _cadeia(erro: BaseException) -> list[BaseException]:
    """A exceção e tudo o que ela carrega por __cause__ e __context__."""
    vistas, pendentes = [], [erro]
    while pendentes:
        e = pendentes.pop()
        if e is not None and all(e is not v for v in vistas):
            vistas.append(e)
            pendentes += [e.__cause__, e.__context__]
    return vistas


def _utf16(pasta: Path, texto: str) -> str:
    """Arquivo em UTF-16, como o ">" do PowerShell 5.1 grava: não decodifica em UTF-8, e o erro guardaria os bytes."""
    return _arquivo(pasta, texto.encode("utf-16"))


CASOS_SEM_RASTRO = {
    "codigo_da_caixa_em_utf16": lambda t, c, k: lambda: carregar_codigo({CAIXA + "_ARQUIVO": _utf16(t, c)}, CAIXA),
    "codigo_do_app_em_utf16": lambda t, c, k: lambda: Configuracao.do_ambiente(
        ambiente(t, INGESTAO_CODIGO=None, INGESTAO_CODIGO_ARQUIVO=_utf16(t, c))),
    "codigo_do_app_curto": lambda t, c, k: lambda: Configuracao.do_ambiente(ambiente(t, INGESTAO_CODIGO=c[:31])),
    "chave_em_utf16": lambda t, c, k: lambda: carregar_chave_mestra({CHAVE + "_ARQUIVO": _utf16(t, k)}, t / "dados"),
    "chave_base64_invalido": lambda t, c, k: lambda: carregar_chave_mestra({CHAVE: k[:20] + "!" + k[21:]}, t / "dados"),
    "chave_sem_enchimento": lambda t, c, k: lambda: carregar_chave_mestra({CHAVE: k.rstrip("=")}, t / "dados"),
    "url_da_caixa": lambda t, c, k: lambda: Configuracao.do_ambiente(ambiente(t, MODULO_URL_CAIXA="http://caixa:8090")),
}


@pytest.mark.parametrize("caso", sorted(CASOS_SEM_RASTRO))
def test_recusa_sem_rastro_do_conteudo(tmp_path, caso):
    """A recusa é levantada fora do bloco except: nem __cause__ nem __context__ guardam a exceção de origem,
    cujo UnicodeDecodeError.object seriam os bytes do arquivo do código ou da chave."""
    codigo, (_, chave) = novo_codigo(), nova_chave()
    with pytest.raises(ConfiguracaoInvalida) as erro:
        CASOS_SEM_RASTRO[caso](tmp_path, codigo, chave)()
    assert erro.value.__cause__ is None and erro.value.__context__ is None
    assert _cadeia(erro.value) == [erro.value]
    for marca in (codigo[:16], chave[:16]):
        assert marca not in repr(erro.value.args)
        for e in _cadeia(erro.value):
            assert marca.encode("utf-16-le") not in bytes(getattr(e, "object", b"") or b"")


def test_codigo_do_app_pelo_contrato(tmp_path):
    """INGESTAO_CODIGO(_ARQUIVO) passa pelo ia.contrato.acesso.ler_codigo e vira ConfiguracaoInvalida."""
    codigo = novo_codigo()
    arquivo = tmp_path / "codigo"
    arquivo.write_text(codigo + "\n", encoding="utf-8", newline="\n")
    cfg = Configuracao.do_ambiente(ambiente(tmp_path, INGESTAO_CODIGO=None, INGESTAO_CODIGO_ARQUIVO=str(arquivo)))
    assert cfg.codigo_app == codigo
    assert autorizado(f"Bearer {codigo}", cfg.codigo_app)
    for mudanca in ({"INGESTAO_CODIGO": None}, {"INGESTAO_CODIGO": codigo[:31]},
                    {"INGESTAO_CODIGO_ARQUIVO": str(arquivo)}):
        with pytest.raises(ConfiguracaoInvalida) as erro:
            Configuracao.do_ambiente(ambiente(tmp_path, **mudanca))
        assert str(erro.value) == "ingestao_codigo"
        assert erro.value.__cause__ is None and erro.value.__context__ is None


def test_tres_codigos_diferentes(tmp_path):
    c = novo_codigo()
    arquivo = tmp_path / "codigo-caixa"
    arquivo.write_text(c + "\n", encoding="utf-8", newline="\n")
    for repetidos in ({"INGESTAO_CODIGO": c, CAIXA: c}, {CAIXA: c, "MODULO_CODIGO_LEITURA": c},
                      {"INGESTAO_CODIGO": c, "MODULO_CODIGO_LEITURA": c},
                      {"INGESTAO_CODIGO": c, CAIXA: None, CAIXA + "_ARQUIVO": str(arquivo)}):
        with pytest.raises(ConfiguracaoInvalida) as erro:
            Configuracao.do_ambiente(ambiente(tmp_path, **repetidos))
        assert str(erro.value) == "codigos_repetidos"


# Chave mestra

def test_chave_mestra(tmp_path):
    pasta = tmp_path / "dados"
    pasta.mkdir()
    chave, texto = nova_chave()
    assert carregar_chave_mestra({CHAVE: texto}, pasta) == chave
    fora = tmp_path / "segredos" / "chave"
    fora.parent.mkdir()
    fora.write_text(texto + "\n", encoding="utf-8", newline="\n")
    assert carregar_chave_mestra({CHAVE + "_ARQUIVO": str(fora)}, pasta) == chave
    com_bom = tmp_path / "segredos" / "chave-com-bom"
    com_bom.write_text(texto + "\n", encoding="utf-8-sig", newline="\n")
    assert carregar_chave_mestra({CHAVE + "_ARQUIVO": str(com_bom)}, pasta) == chave


def _sem_ser_canonica(texto: str) -> str:
    """Troca um dos dois bits de enchimento do último caractere: decodifica igual, mas não é a forma padrão."""
    alfabeto = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    ultimo = texto[-2]
    return texto[:-2] + alfabeto[alfabeto.index(ultimo) ^ 1] + texto[-1]


CHAVES_RECUSADAS = {
    "nenhuma_das_duas": lambda t, p: {},
    "as_duas": lambda t, p: {CHAVE: t, CHAVE + "_ARQUIVO": _arquivo(p.parent, t.encode())},
    "31_bytes": lambda t, p: {CHAVE: base64.b64encode(secrets.token_bytes(31)).decode()},
    "33_bytes": lambda t, p: {CHAVE: base64.b64encode(secrets.token_bytes(33)).decode()},
    "base64_invalido": lambda t, p: {CHAVE: t[:20] + "!" + t[21:]},
    "sem_enchimento": lambda t, p: {CHAVE: t.rstrip("=")},
    "alfabeto_de_url": lambda t, p: {CHAVE: "-" + t[1:]},
    "espaco_no_fim": lambda t, p: {CHAVE: t + " "},
    "nao_canonica": lambda t, p: {CHAVE: _sem_ser_canonica(t)},
    "vazia": lambda t, p: {CHAVE: ""},
    "arquivo_inexistente": lambda t, p: {CHAVE + "_ARQUIVO": str(p.parent / "nao-existe")},
}


@pytest.mark.parametrize("caso", sorted(CHAVES_RECUSADAS))
def test_chave_mestra_recusada(tmp_path, caso):
    pasta = tmp_path / "dados"
    pasta.mkdir()
    _, texto = nova_chave()
    with pytest.raises(ConfiguracaoInvalida) as erro:
        carregar_chave_mestra(CHAVES_RECUSADAS[caso](texto, pasta), pasta)
    assert str(erro.value) == "modulo_chave_mestra"
    assert texto[:16] not in repr(erro.value)
    assert erro.value.__cause__ is None and erro.value.__context__ is None


@pytest.mark.parametrize("dentro", ["chave", "sub/chave", "../dados/chave", "sub/../chave"])
def test_chave_mestra_dentro_da_guarda(tmp_path, dentro):
    pasta = tmp_path / "dados"
    (pasta / "sub").mkdir(parents=True)
    _, texto = nova_chave()
    caminho = pasta / dentro
    caminho.write_text(texto, encoding="utf-8", newline="\n")
    with pytest.raises(ConfiguracaoInvalida) as erro:
        carregar_chave_mestra({CHAVE + "_ARQUIVO": str(caminho)}, pasta)
    assert str(erro.value) == "chave_dentro_da_guarda"
    with pytest.raises(ConfiguracaoInvalida) as erro:
        Configuracao.do_ambiente(ambiente(tmp_path, MODULO_PASTA=str(pasta), MODULO_CHAVE_MESTRA=None,
                                          MODULO_CHAVE_MESTRA_ARQUIVO=str(caminho)))
    assert str(erro.value) == "chave_dentro_da_guarda"


# Endereços internos

@pytest.mark.parametrize("url", [
    "http://caixa:8090", "https://10.0.0.2:8090", "http://8.8.8.8:8090", "http://10.0.0.2",
    "http://10.0.0.2:8090/abrir", "http://169.254.169.254:80",
    "http://10.0.0.2:8090/", "http://10.0.0.2:8090?x=1", "http://10.0.0.2:8090#x", "http://u@10.0.0.2:8090",
    "http://10.0.0.2:0", "http://10.0.0.2:65536", "http://10.0.0.2:08090", "http://010.0.0.2:8090",
    "http://127.0.0.2:8090", "http://0.0.0.0:8090", "http://172.32.0.1:8090", "http://172.15.255.255:8090",
    "http://192.169.0.1:8090", "http://[::1]:8090", "HTTP://10.0.0.2:8090", " http://10.0.0.2:8090",
    "http://10.0.0.2:8090\n", "http://10.0.0." + chr(0x0662) + ":8090", "http://10.0.0.2:" + chr(0x0668) + "090",
    "http://10.0.0:8090", "http://10.0.0.256:8090", "",
])
def test_url_recusada(url):
    with pytest.raises(ConfiguracaoInvalida):
        validar_url_interna(url)


def test_url_que_nao_e_texto():
    with pytest.raises(ConfiguracaoInvalida):
        validar_url_interna(None)  # type: ignore[arg-type]


@pytest.mark.parametrize("url, esperado", [
    ("http://10.10.1.5:8090", ("10.10.1.5", 8090)), ("http://127.0.0.1:5000", ("127.0.0.1", 5000)),
    ("http://172.16.0.1:1", ("172.16.0.1", 1)), ("http://172.31.255.254:65535", ("172.31.255.254", 65535)),
    ("http://192.168.0.10:8100", ("192.168.0.10", 8100)), ("http://10.0.0.2:8090", ("10.0.0.2", 8090)),
])
def test_url_aceita(url, esperado):
    assert validar_url_interna(url) == esperado


# Configuração inteira

def test_do_ambiente(tmp_path):
    env = ambiente(tmp_path)
    cfg = Configuracao.do_ambiente(env)
    assert (cfg.endereco, cfg.porta, cfg.pasta) == ("0.0.0.0", 8080, Path(env["MODULO_PASTA"]))
    assert (cfg.caixa, cfg.leitura) == (("10.10.1.5", 8090), ("10.10.1.6", 8100))
    assert (cfg.codigo_app, cfg.codigo_caixa, cfg.codigo_leitura) == (
        env["INGESTAO_CODIGO"], env[CAIXA], env["MODULO_CODIGO_LEITURA"])
    assert cfg.chave_mestra == base64.b64decode(env[CHAVE])
    with pytest.raises(dataclasses.FrozenInstanceError):
        cfg.porta = 1  # type: ignore[misc]


def test_do_ambiente_padroes_e_porta(tmp_path):
    cfg = Configuracao.do_ambiente(ambiente(tmp_path, MODULO_PASTA=None, MODULO_PORTA="5000"))
    assert cfg.pasta == Path("/dados") and cfg.porta == 5000
    assert Configuracao.do_ambiente(ambiente(tmp_path, MODULO_PORTA="0")).porta == 0


@pytest.mark.parametrize("mudanca, esperado", [
    ({"MODULO_ENDERECO": None}, "modulo_endereco"), ({"MODULO_ENDERECO": ""}, "modulo_endereco"),
    ({"MODULO_ENDERECO": "modulo"}, "modulo_endereco"), ({"MODULO_ENDERECO": "::"}, "modulo_endereco"),
    ({"MODULO_ENDERECO": "010.0.0.1"}, "modulo_endereco"),
    ({"MODULO_PORTA": "abc"}, "modulo_porta"), ({"MODULO_PORTA": "65536"}, "modulo_porta"),
    ({"MODULO_PORTA": "-1"}, "modulo_porta"), ({"MODULO_PORTA": " 80"}, "modulo_porta"),
    ({"MODULO_PORTA": "080"}, "modulo_porta"), ({"MODULO_PORTA": ""}, "modulo_porta"),
    ({"MODULO_PASTA": ""}, "modulo_pasta"),
    ({"MODULO_URL_CAIXA": None}, "modulo_url_caixa"), ({"MODULO_URL_CAIXA": "http://caixa:8090"}, "modulo_url_caixa"),
    ({"MODULO_URL_LEITURA": None}, "modulo_url_leitura"),
    ({"MODULO_URL_LEITURA": "http://8.8.8.8:8100"}, "modulo_url_leitura"),
    ({CAIXA: None}, "modulo_codigo_caixa"), ({"MODULO_CODIGO_LEITURA": "curto"}, "modulo_codigo_leitura"),
    ({CHAVE: None}, "modulo_chave_mestra"),
])
def test_do_ambiente_recusado(tmp_path, mudanca, esperado):
    with pytest.raises(ConfiguracaoInvalida) as erro:
        Configuracao.do_ambiente(ambiente(tmp_path, **mudanca))
    assert str(erro.value) == esperado
    assert erro.value.__cause__ is None and erro.value.__context__ is None


def test_repr_sem_segredo(tmp_path):
    env = ambiente(tmp_path)
    cfg = Configuracao.do_ambiente(env)
    texto = repr(cfg) + str(cfg) + format(cfg)
    for segredo in (env["INGESTAO_CODIGO"], env[CAIXA], env["MODULO_CODIGO_LEITURA"], env[CHAVE],
                    repr(cfg.chave_mestra), cfg.chave_mestra.hex()):
        assert segredo not in texto
    assert "10.10.1.5" in texto and "0.0.0.0" in texto
