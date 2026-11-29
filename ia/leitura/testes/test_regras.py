"""Testes do adaptador das regras congeladas (ia/leitura/regras.py).

Os arquivos de poc/ são só lidos. Toda cópia alterada é feita numa pasta
temporária. Os itens de laudo daqui são fictícios.
"""
from __future__ import annotations

import __future__
import hashlib
import importlib.machinery
import importlib.util
import json
import marshal
import os
import shutil
import struct
import subprocess
import sys
import types
from pathlib import Path

import pytest

from ia.leitura.regras import (
    HASHES_CONGELADOS,
    POC,
    RAIZ,
    VERSAO_REGRAS,
    Catalogo,
    CongelamentoViolado,
    carregar,
    conferir_congelamento,
    conferir_pagina_v2,
    hashes,
)
from ia.leitura import ConfiguracaoInvalida, VERSAO, regras

# Importados depois do adaptador, que os registra em sys.modules: vêm de lá, já conferidos.
import conferir_datas as modulo_datas  # noqa: E402
import conferir_leitura  # noqa: E402
import juntar_nomes  # noqa: E402
import medir  # noqa: E402

# A lista dos quatro arquivos congelados, escrita aqui de novo para não depender do módulo testado.
CONGELADOS = (
    "testes/conferir_leitura.py",
    "testes/juntar_nomes.py",
    "laudos-sinteticos/catalogo_exames.json",
    "testes/medir.py",
)
CATALOGO = "laudos-sinteticos/catalogo_exames.json"


def sha256(caminho: Path) -> str:
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


def copiar_congelados(destino_poc: Path, arquivos=CONGELADOS) -> None:
    """Copia os arquivos congelados para destino_poc, com a mesma árvore de poc/."""
    for relativo in arquivos:
        alvo = destino_poc / relativo
        alvo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(POC / relativo, alvo)


def estragar(caminho: Path, estrago: str) -> None:
    dados = caminho.read_bytes()
    if estrago == "linha a mais":
        novo = dados + b"\n"
    elif estrago == "fim de linha CRLF":
        novo = dados.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    else:
        raise AssertionError(estrago)
    assert novo != dados
    caminho.write_bytes(novo)


def test_impressoes_batem_com_o_congelamento():
    with open(POC / "testes/laudos_nunca_vistos/congelamento-v2.json", encoding="utf-8") as f:
        congelado = json.load(f)
    esperado = {**congelado["regras_e_catalogo"], "testes/medir.py": congelado["medidores"]["testes/medir.py"]}
    assert HASHES_CONGELADOS == esperado
    assert {p: sha256(POC / p) for p in esperado} == esperado
    assert HASHES_CONGELADOS["testes/conferir_leitura.py"] == "a648145067f68ecac72fa72185f9d6346f825a44a38a6d272ac790ad2dcebe26"
    assert HASHES_CONGELADOS["testes/juntar_nomes.py"] == "e1f5055b6ce87fb881ffbe86cd26db696f2f04aa32c3e8368b797cb8b0ea5942"
    assert HASHES_CONGELADOS[CATALOGO] == "5ed5a2f6aab3c5111bfa285f07b95ca3561c2b2ddccba2a88d55093bd732e36d"
    assert HASHES_CONGELADOS["testes/medir.py"] == "6e88ee4922ede90495ed64bdf81c1bd4962401053df59fc87f321ddfc44108b2"
    assert set(HASHES_CONGELADOS) == set(CONGELADOS)


def test_raiz_e_poc():
    assert RAIZ == Path(__file__).resolve().parents[3]
    assert POC == RAIZ / "poc"


def test_conferir_congelamento_no_poc_de_verdade():
    assert conferir_congelamento() == HASHES_CONGELADOS
    assert conferir_congelamento(POC) == HASHES_CONGELADOS


def test_copia_intacta_passa(tmp_path):
    copiar_congelados(tmp_path)
    assert conferir_congelamento(tmp_path) == HASHES_CONGELADOS


@pytest.mark.parametrize("arquivo,estrago", [
    ("testes/juntar_nomes.py", "linha a mais"),
    ("testes/conferir_leitura.py", "fim de linha CRLF"),
    (CATALOGO, "linha a mais"),
    ("testes/medir.py", "fim de linha CRLF"),
])
def test_copia_alterada_e_recusada(tmp_path, arquivo, estrago):
    copiar_congelados(tmp_path)
    estragar(tmp_path / arquivo, estrago)
    with pytest.raises(CongelamentoViolado) as e:
        conferir_congelamento(tmp_path)
    assert e.value.arquivo == arquivo
    assert isinstance(e.value, RuntimeError)
    assert arquivo in str(e.value)


@pytest.mark.parametrize("faltando", CONGELADOS)
def test_arquivo_ausente_e_recusado(tmp_path, faltando):
    copiar_congelados(tmp_path, [p for p in CONGELADOS if p != faltando])
    with pytest.raises(CongelamentoViolado) as e:
        conferir_congelamento(tmp_path)
    assert e.value.arquivo == faltando


def test_adaptador_igual_ao_modulo_direto():
    itens = [{"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL"}, {"exame": "Exame Inventado Xyz", "valor": "5"}]
    assert conferir_pagina_v2(itens, carregar().cat) == conferir_leitura.conferir_pagina(
        itens, conferir_leitura.carregar_catalogo(), conferir_leitura.REGRAS_V2)


def test_adaptador_usa_as_regras_da_versao_2():
    # "f1" por "fl" só é aceito pela regra unidade_parecida, que existe só na versão 2.
    itens = [{"exame": "VCM", "valor": "85", "unidade": "f1"}]
    cat = carregar().cat
    v2 = conferir_pagina_v2(itens, cat)
    v1 = conferir_leitura.conferir_pagina(itens, cat)
    assert v2[0]["conferencia"]["situacao"] == "aceitar"
    assert "unidade_corrigida_por_caractere_parecido" in v2[0]["conferencia"]["ajustes"]
    assert v1[0]["conferencia"]["situacao"] == "confirmar"


def test_versao_do_catalogo():
    catalogo = carregar()
    assert isinstance(catalogo, Catalogo)
    assert catalogo.versao == "0.1.0"
    assert catalogo.sha256 == HASHES_CONGELADOS[CATALOGO]
    with open(POC / CATALOGO, encoding="utf-8") as f:
        assert catalogo.bruto == json.load(f)
    assert catalogo.cat == conferir_leitura.carregar_catalogo()
    with pytest.raises(AttributeError):
        catalogo.versao = "9"  # congelado


def test_catalogo_sem_conteudo_no_repr():
    texto = repr(carregar())
    assert "0.1.0" in texto
    assert "faixa_plausivel_crianca" not in texto and "indice" not in texto


def test_funcoes_sem_embrulho():
    assert regras.norm_unidade is conferir_leitura.norm_unidade
    assert regras.unidade_parecida is conferir_leitura.unidade_parecida
    assert regras.numero is medir.numero
    assert regras.conferir_datas is modulo_datas.conferir_datas
    assert regras.numero("1.234,5") == 1234.5
    assert regras.norm_unidade("x10³/µL") == "x103/ul"
    assert regras.conferir_datas([{"data_coleta": "03/11/2026", "data_liberacao": "2026-11-05"}])["situacao"] == "aceitar"


def test_modulos_congelados_vieram_de_poc_testes():
    for modulo in (conferir_leitura, modulo_datas, juntar_nomes, medir):
        assert os.path.samefile(modulo.__file__, POC / "testes" / (modulo.__name__ + ".py"))


def test_hashes_e_versao_das_regras():
    assert VERSAO_REGRAS == "2" == conferir_leitura.VERSAO_V2
    assert hashes() == {
        "regras": "a648145067f68ecac72fa72185f9d6346f825a44a38a6d272ac790ad2dcebe26",
        "catalogo": "5ed5a2f6aab3c5111bfa285f07b95ca3561c2b2ddccba2a88d55093bd732e36d",
        "conferencia_de_datas": sha256(POC / "testes/conferir_datas.py"),
    }
    copia = hashes()
    copia["regras"] = "outro"
    assert hashes()["regras"] != "outro"


def test_pacote_leitura():
    assert VERSAO == "0.1.0"
    assert issubclass(ConfiguracaoInvalida, Exception)


def test_congelados_compilados_como_o_import_compilaria():
    # O adaptador usa "from __future__ import annotations"; o código congelado não pode herdar isso.
    bandeira = __future__.annotations.compiler_flag
    for modulo in (conferir_leitura, modulo_datas, juntar_nomes, medir):
        funcoes = [f for f in vars(modulo).values() if isinstance(f, types.FunctionType) and f.__module__ == modulo.__name__]
        assert funcoes, modulo.__name__
        assert all(not f.__code__.co_flags & bandeira for f in funcoes), modulo.__name__


def test_carregar_reconfere_o_catalogo_depois_de_ler(tmp_path, monkeypatch):
    # O catálogo muda entre a conferência dos bytes e a leitura de carregar_catalogo:
    # cat e bruto viriam de conteúdos diferentes. carregar() tem de recusar.
    copiar_congelados(tmp_path)
    original = conferir_leitura.carregar_catalogo

    def le_depois_de_mudar(caminho):
        estragar(tmp_path / CATALOGO, "linha a mais")
        return original(caminho)

    monkeypatch.setattr(regras, "POC", tmp_path)
    monkeypatch.setattr(conferir_leitura, "carregar_catalogo", le_depois_de_mudar)
    with pytest.raises(CongelamentoViolado) as e:
        carregar()
    assert e.value.arquivo == CATALOGO


def test_carregar_recusa_catalogo_alterado(tmp_path, monkeypatch):
    copiar_congelados(tmp_path)
    estragar(tmp_path / CATALOGO, "fim de linha CRLF")
    monkeypatch.setattr(regras, "POC", tmp_path)
    with pytest.raises(CongelamentoViolado) as e:
        carregar()
    assert e.value.arquivo == CATALOGO


# Importação numa árvore mínima, como a do contêiner, num processo separado.

CODIGO_IMPORTA = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
#ANTES
try:
    from ia.leitura import regras
except Exception as e:
    print(json.dumps({"erro": type(e).__name__, "arquivo": getattr(e, "arquivo", None)}))
    sys.exit(3)
import conferir_datas, conferir_leitura, juntar_nomes, medir
print(json.dumps({"hashes": regras.hashes(), "versao": regras.carregar().versao,
                  "modulos": [m.__file__ for m in (conferir_leitura, conferir_datas, juntar_nomes, medir)]}))
"""


def montar_arvore_minima(destino: Path) -> None:
    for relativo in ("ia/__init__.py", "ia/leitura/__init__.py", "ia/leitura/regras.py"):
        (destino / relativo).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(RAIZ / relativo, destino / relativo)
    copiar_congelados(destino / "poc", CONGELADOS + ("testes/conferir_datas.py",))


def importar_em(raiz: Path, codigo: str = CODIGO_IMPORTA, antes: str = "",
                gravar_bytecode: bool = False) -> subprocess.CompletedProcess:
    """Roda o código num Python isolado, com raiz no início do caminho; antes entra logo depois disso."""
    codigo = codigo.replace("#ANTES\n", antes)
    opcoes = ["-I", "-X", "utf8"] + ([] if gravar_bytecode else ["-B"])
    return subprocess.run([sys.executable, *opcoes, "-c", codigo, str(raiz)],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=120)


def importar_direto(pasta: Path, nome: str) -> subprocess.CompletedProcess:
    """Controle: import comum do módulo, sem o adaptador, com a pasta no começo do caminho."""
    return importar_em(pasta, f"import sys\nsys.path.insert(0, sys.argv[1])\nimport {nome}\n")


def forjar_pyc(fonte: Path, malicioso: bytes, variante: str) -> None:
    """Grava em __pycache__ o bytecode de outro código, com o cabeçalho que o import aceita para o fonte intacto."""
    codigo = compile(malicioso, str(fonte), "exec", dont_inherit=True)
    pyc = Path(importlib.util.cache_from_source(str(fonte)))
    pyc.parent.mkdir(parents=True, exist_ok=True)
    if variante == "data_e_tamanho":
        estado = fonte.stat()
        cabeca = struct.pack("<III", 0, int(estado.st_mtime) & 0xFFFFFFFF, estado.st_size & 0xFFFFFFFF)
    elif variante == "hash_sem_conferencia":
        cabeca = struct.pack("<I", 0b01) + importlib.util.source_hash(fonte.read_bytes())
    else:
        raise AssertionError(variante)
    pyc.write_bytes(importlib.util.MAGIC_NUMBER + cabeca + marshal.dumps(codigo))


def test_importa_numa_arvore_minima(tmp_path):
    montar_arvore_minima(tmp_path)
    r = importar_em(tmp_path)
    assert r.returncode == 0, r.stderr
    saida = json.loads(r.stdout)
    assert saida["hashes"]["regras"] == HASHES_CONGELADOS["testes/conferir_leitura.py"]
    assert saida["versao"] == "0.1.0"
    for arquivo in saida["modulos"]:
        assert Path(arquivo).resolve().parent == (tmp_path / "poc" / "testes").resolve()


def test_arquivo_alterado_nem_chega_a_ser_executado(tmp_path):
    montar_arvore_minima(tmp_path)
    marcador = tmp_path / "executou.txt"
    alvo = tmp_path / "poc/testes/conferir_leitura.py"
    alvo.write_bytes(f"open({str(marcador)!r}, 'w').close()\n".encode("utf-8") + alvo.read_bytes())

    r = importar_em(tmp_path)
    assert r.returncode == 3, r.stderr
    assert json.loads(r.stdout) == {"erro": "CongelamentoViolado", "arquivo": "testes/conferir_leitura.py"}
    assert not marcador.exists()

    # Controle: importado direto, o arquivo alterado deixa o marcador. Então o marcador funciona.
    controle = importar_direto(tmp_path / "poc" / "testes", "conferir_leitura")
    assert controle.returncode == 0, controle.stderr
    assert marcador.exists()


def test_catalogo_em_crlf_recusa_a_importacao(tmp_path):
    montar_arvore_minima(tmp_path)
    estragar(tmp_path / "poc" / CATALOGO, "fim de linha CRLF")
    r = importar_em(tmp_path)
    assert r.returncode == 3, r.stderr
    assert json.loads(r.stdout) == {"erro": "CongelamentoViolado", "arquivo": CATALOGO}


def test_impostor_no_caminho_nunca_e_executado(tmp_path):
    # Um impostor de mesmo nome para cada módulo, numa pasta que já está no começo
    # do caminho de importação. Os congelados têm de carregar, e os impostores nunca rodam.
    montar_arvore_minima(tmp_path)
    marcadores = {}
    for nome in ("conferir_datas", "conferir_leitura", "juntar_nomes", "medir"):
        marcadores[nome] = tmp_path / f"impostor-{nome}-executou.txt"
        (tmp_path / f"{nome}.py").write_text(
            f"open({str(marcadores[nome])!r}, 'w').close()\ndef numero(texto):\n    return None\n", encoding="utf-8")

    r = importar_em(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    saida = json.loads(r.stdout)
    for arquivo in saida["modulos"]:
        assert Path(arquivo).resolve().parent == (tmp_path / "poc" / "testes").resolve()
    assert [nome for nome, m in marcadores.items() if m.exists()] == []

    # Controle: importado sem o adaptador, o impostor roda. Então o marcador funciona.
    controle = importar_direto(tmp_path, "medir")
    assert controle.returncode == 0, controle.stderr
    assert marcadores["medir"].exists()


def test_modulo_ja_importado_de_outro_lugar_e_recusado(tmp_path):
    # Um medir.py de fora já importado antes do adaptador faria conferir_leitura usar
    # outro "numero". O adaptador não consegue evitar que ele rode, mas recusa subir.
    montar_arvore_minima(tmp_path)
    (tmp_path / "medir.py").write_text("def numero(texto):\n    return None\n", encoding="utf-8")
    r = importar_em(tmp_path, antes="import medir\n")
    assert r.returncode == 3, r.stdout + r.stderr
    assert json.loads(r.stdout) == {"erro": "CongelamentoViolado", "arquivo": "testes/medir.py"}


@pytest.mark.parametrize("nome,arquivo", [
    ("medir", "testes/medir.py"), ("juntar_nomes", "testes/juntar_nomes.py"),
    ("conferir_leitura", "testes/conferir_leitura.py"), ("conferir_datas", "testes/conferir_datas.py")])
def test_nome_ja_carregado_e_recusado(tmp_path, nome, arquivo):
    # Qualquer módulo com um dos quatro nomes já em sys.modules antes do adaptador: recusa.
    montar_arvore_minima(tmp_path)
    r = importar_em(tmp_path, antes=f"import types\nsys.modules[{nome!r}] = types.ModuleType({nome!r})\n")
    assert r.returncode == 3, r.stdout + r.stderr
    assert json.loads(r.stdout) == {"erro": "CongelamentoViolado", "arquivo": arquivo}


def test_congelado_verdadeiro_ja_carregado_tambem_e_recusado(tmp_path):
    # Mesmo o medir.py certo, se já foi importado pelo import comum, pode ter vindo de
    # bytecode ou de outra versão do arquivo: o adaptador não o aproveita, recusa.
    montar_arvore_minima(tmp_path)
    pasta = tmp_path / "poc" / "testes"
    r = importar_em(tmp_path, antes=f"sys.path.insert(0, {str(pasta)!r})\nimport medir\n")
    assert r.returncode == 3, r.stdout + r.stderr
    assert json.loads(r.stdout) == {"erro": "CongelamentoViolado", "arquivo": "testes/medir.py"}


@pytest.mark.parametrize("variante", ["data_e_tamanho", "hash_sem_conferencia"])
def test_pyc_forjado_nunca_e_executado(tmp_path, variante):
    # Fonte intacto (a impressão bate) e um .pyc forjado em __pycache__, com outro código.
    montar_arvore_minima(tmp_path)
    marcador = tmp_path / "pyc-forjado-executou.txt"
    fonte = tmp_path / "poc/testes/medir.py"
    original = fonte.read_bytes()
    forjar_pyc(fonte, f"open({str(marcador)!r}, 'w').close()\n".encode("utf-8") + original, variante)
    assert fonte.read_bytes() == original

    r = importar_em(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout)["hashes"]["regras"] == HASHES_CONGELADOS["testes/conferir_leitura.py"]
    assert not marcador.exists()

    # Controle: pelo import comum, o .pyc forjado roda. Então o marcador funciona.
    controle = importar_direto(tmp_path / "poc" / "testes", "medir")
    assert controle.returncode == 0, controle.stderr
    assert marcador.exists()


def test_extensao_de_mesmo_nome_em_poc_testes_e_ignorada(tmp_path):
    # Uma biblioteca compilada (.pyd ou .so) ao lado do fonte ganha do .py no import comum.
    montar_arvore_minima(tmp_path)
    pasta = tmp_path / "poc" / "testes"
    (pasta / ("medir" + importlib.machinery.EXTENSION_SUFFIXES[0])).write_bytes(b"isto nao e uma biblioteca")

    r = importar_em(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    medir_carregado = json.loads(r.stdout)["modulos"][3]
    assert Path(medir_carregado).resolve() == (pasta / "medir.py").resolve()

    # Controle: pelo import comum, a extensão é a escolhida (e falha, por não ser biblioteca).
    controle = importar_direto(pasta, "medir")
    assert controle.returncode != 0
    assert "Traceback" in controle.stderr


def test_nao_grava_bytecode_em_poc(tmp_path):
    montar_arvore_minima(tmp_path)
    r = importar_em(tmp_path, gravar_bytecode=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (tmp_path / "poc" / "testes" / "__pycache__").exists()
    # Controle: a gravação de bytecode estava ligada; o de ia/ foi gravado.
    assert list((tmp_path / "ia" / "leitura" / "__pycache__").glob("regras.*.pyc"))


CODIGO_DUAS_VEZES = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
erros = []
for _ in range(2):
    try:
        from ia.leitura import regras
    except Exception as e:
        erros.append([type(e).__name__, getattr(e, "arquivo", None)])
nomes = ("medir", "juntar_nomes", "conferir_leitura", "conferir_datas")
print(json.dumps({"erros": erros, "sobrou": [n for n in nomes if n in sys.modules]}))
"""


def test_falha_no_meio_da_carga_nao_deixa_modulo_para_tras(tmp_path):
    # conferir_datas.py é o último a carregar: sem ele, os três primeiros já tinham sido
    # registrados. A falha tira todos de sys.modules, e a segunda tentativa falha igual.
    montar_arvore_minima(tmp_path)
    (tmp_path / "poc/testes/conferir_datas.py").unlink()
    r = importar_em(tmp_path, CODIGO_DUAS_VEZES)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout) == {"erros": [["CongelamentoViolado", "testes/conferir_datas.py"]] * 2, "sobrou": []}


def test_conferir_datas_nao_congelado_carrega_e_informa_o_sha(tmp_path):
    # conferir_datas.py não está no congelamento v2: alterado, ainda carrega, e hashes()
    # informa a impressão dos bytes que de fato rodaram.
    montar_arvore_minima(tmp_path)
    fonte = tmp_path / "poc/testes/conferir_datas.py"
    estragar(fonte, "linha a mais")
    r = importar_em(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout)["hashes"]["conferencia_de_datas"] == sha256(fonte)
    assert sha256(fonte) != sha256(POC / "testes/conferir_datas.py")
