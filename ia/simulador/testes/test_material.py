"""O acervo e quem o carrega (Tarefa 4 do plano do simulador).

Os três primeiros testes são os da tarefa, sem mudar asserção. Os outros cobrem o
que material.py faz a mais para endurecer: booleano passando por inteiro, chave do
índice que não é SHA-256 (vira caminho de pasta), arquivo que falta, primeiros bytes
de PNG e de PDF, e o próprio apoio dos testes.
"""
import datetime as dt
import hashlib
import json
import shutil

import pytest
from ia.simulador.material import AcervoInvalido, carregar_acervo, ler_leituras
from ia.simulador.testes.apoio import RelogioFalso, criar_acervo_de_teste, editar


def test_carrega_o_acervo_de_teste(tmp_path):
    t = criar_acervo_de_teste(tmp_path)
    a = carregar_acervo(t.pasta)
    assert set(a.laudos) == {t.sha["um"], t.sha["dois"]} and a.incompletos == (t.sha["tres"],)
    dois = a.laudos[t.sha["dois"]]
    assert (dois.lote, dois.documento, dois.paginas) == ("L-TESTE-01", "crianca01_laudo02", 2)
    assert [l.rodada for l in dois.leituras] == ["R-TESTE-1A", "R-TESTE-1B"]
    assert dois.imagem(2) == b"\x89PNG\r\n\x1a\ndois pagina 2"
    assert dois.imagem(0) is None and dois.imagem(3) is None and dois.imagem(True) is None
    assert dois.copia_limpa().startswith(b"%PDF-")
    assert a.laudos[t.sha["um"]].leituras[0].documento["paciente"] == "Criança Fictícia Ação"
    assert a.versao["isolamento"] == "microvm" and a.catalogo["grupos"]["bioquimica"] == "Bioquímica"

ESTRAGOS = [
    (lambda p, t: (p / "indice.json").unlink(), "indice.json"),
    (lambda p, t: editar(p / "indice.json", "formato", 2), "formato"),
    (lambda p, t: editar(p / "indice.json", "versao.isolamento", "conteiner"), "versao"),
    (lambda p, t: editar(p / "catalogo.json", "exames", []), "catalogo"),
    (lambda p, t: editar(p / "laudos" / t.sha["dois"] / "leituras.json", "0.paginas", []), "leituras"),
    (lambda p, t: editar(p / "laudos" / t.sha["dois"] / "leituras.json", "0.paginas.0.tempo_total_s", 0), "tempo_total_s"),
    (lambda p, t: editar(p / "laudos" / t.sha["dois"] / "imagens.json", "versoes.isolamento", "conteiner"), "imagens"),
]

@pytest.mark.parametrize("estragar, trecho", ESTRAGOS)
def test_acervo_estragado_e_recusado(tmp_path, estragar, trecho):
    t = criar_acervo_de_teste(tmp_path); estragar(t.pasta, t)
    with pytest.raises(AcervoInvalido, match=trecho):
        carregar_acervo(t.pasta)


# Daqui para baixo, o que material.py faz a mais.

def _leituras(t, nome="dois"):
    return t.pasta / "laudos" / t.sha[nome] / "leituras.json"


def _imagens(t, nome="dois"):
    return t.pasta / "laudos" / t.sha[nome] / "imagens.json"


def _trocar_chave_do_indice(p, t, chave_nova):
    """Troca a chave do laudo "um" no índice por outra (pode ter ponto, por isso não usa editar)."""
    arquivo = p / "indice.json"
    indice = json.loads(arquivo.read_text(encoding="utf-8"))
    indice["laudos"][chave_nova] = indice["laudos"].pop(t.sha["um"])
    arquivo.write_text(json.dumps(indice, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


MAIS_ESTRAGOS = [
    # Em Python, True é int e True == 1: o formato precisa ser inteiro de verdade.
    (lambda p, t: editar(p / "indice.json", "formato", True), "formato"),
    (lambda p, t: (p / "indice.json").write_text("{", encoding="utf-8"), "indice.json"),
    (lambda p, t: (p / "indice.json").write_bytes(b'{"formato": 1, "x": "\xff"}'), "indice.json"),
    (lambda p, t: editar(p / "indice.json", "versao.modulo", ""), "^versao.*etapa de imagens"),
    (lambda p, t: editar(p / "indice.json", "laudos", []), "indice.json: laudos"),
    # A chave do índice vira nome de pasta: só SHA-256 em minúsculas, nunca caminho.
    (lambda p, t: _trocar_chave_do_indice(p, t, "../../fora"), "SHA-256"),
    (lambda p, t: _trocar_chave_do_indice(p, t, t.sha["um"].upper()), "SHA-256"),
    (lambda p, t: editar(p / "indice.json", f"laudos.{t.sha['um']}.paginas", True), "paginas"),
    (lambda p, t: editar(p / "indice.json", f"laudos.{t.sha['um']}.paginas", 101), "paginas"),
    (lambda p, t: editar(p / "indice.json", f"laudos.{t.sha['um']}.lote", ""), "lote"),
    (lambda p, t: (p / "catalogo.json").unlink(), "^catalogo"),
    (lambda p, t: _leituras(t).write_text("[]\n", encoding="utf-8"), "leituras.json: lista vazia"),
    (lambda p, t: editar(_leituras(t), "1.rodada", ""), "rodada"),
    (lambda p, t: editar(_leituras(t), "0.versoes.pedido", 1), "versoes.pedido"),
    (lambda p, t: editar(_leituras(t), "0.documento", None), "documento"),
    (lambda p, t: editar(_leituras(t), "0.documento", {"paciente": None}), "documento.laboratorio"),
    (lambda p, t: editar(_leituras(t), "0.paginas.1.numero", 3), "numero"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.numero", True), "numero"),  # True == 1
    (lambda p, t: editar(_leituras(t), "0.paginas.0.estado", "lendo"), "estado"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.endireitada", 0), "endireitada"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.itens", None), "itens"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.tempo_total_s", True), "tempo_total_s"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.tempo_total_s", "3.0"), "tempo_total_s"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.tempo_total_s", float("inf")), "tempo_total_s"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.tempo_total_s", -1.5), "tempo_total_s"),
    (lambda p, t: editar(_imagens(t), "versoes.modulo", ""), "imagens.json: versoes.modulo"),
    (lambda p, t: editar(_imagens(t), "versoes.imagem_da_caixa", 1), "imagens.json: versoes.imagem_da_caixa"),
    (lambda p, t: _imagens(t).write_text("[]\n", encoding="utf-8"), "imagens.json"),
    # Arquivo que existe com conteúdo errado derruba o acervo, mesmo em laudo incompleto.
    (lambda p, t: (p / "laudos" / t.sha["dois"] / "paginas" / "1.png").write_bytes(b"GIF89a"), "1.png"),
    (lambda p, t: (p / "laudos" / t.sha["dois"] / "paginas" / "2.png").write_bytes(b""), "2.png"),
    (lambda p, t: (p / "laudos" / t.sha["dois"] / "copia-limpa.pdf").write_bytes(b"PDF"), "copia-limpa.pdf"),
    (lambda p, t: editar(_leituras(t, "tres"), "0.paginas.0.estado", "aguardando"), "estado"),
]

@pytest.mark.parametrize("estragar, trecho", MAIS_ESTRAGOS)
def test_mais_estragos_sao_recusados(tmp_path, estragar, trecho):
    t = criar_acervo_de_teste(tmp_path); estragar(t.pasta, t)
    with pytest.raises(AcervoInvalido, match=trecho):
        carregar_acervo(t.pasta)


def test_mensagem_nao_repete_o_valor_lido(tmp_path):
    t = criar_acervo_de_teste(tmp_path)
    editar(_leituras(t), "0.paginas.0.estado", "Criança Fictícia Ação")
    with pytest.raises(AcervoInvalido) as erro:
        carregar_acervo(t.pasta)
    assert "Criança" not in str(erro.value) and t.sha["dois"] in str(erro.value)


FALTAS = [
    lambda d: (d / "leituras.json").unlink(),
    lambda d: (d / "imagens.json").unlink(),
    lambda d: (d / "paginas" / "2.png").unlink(),
    lambda d: (d / "copia-limpa.pdf").unlink(),
    lambda d: shutil.rmtree(d),
]

@pytest.mark.parametrize("faltar", FALTAS)
def test_arquivo_que_falta_so_deixa_o_laudo_incompleto(tmp_path, faltar):
    t = criar_acervo_de_teste(tmp_path); faltar(t.pasta / "laudos" / t.sha["dois"])
    a = carregar_acervo(t.pasta)
    assert set(a.laudos) == {t.sha["um"]} and a.incompletos == (t.sha["dois"], t.sha["tres"])  # na ordem do índice


def test_ler_leituras(tmp_path):
    t = criar_acervo_de_teste(tmp_path)
    leituras = ler_leituras(t.pasta / "laudos" / t.sha["dois"], 2)
    assert [l.rodada for l in leituras] == ["R-TESTE-1A", "R-TESTE-1B"] and isinstance(leituras[0].paginas, tuple)
    assert [p["tempo_total_s"] for p in leituras[0].paginas] == [3.0, 5.0]
    assert leituras[1].paginas[0]["itens"][0]["valor"] == 13.3 and leituras[1].paginas[1]["itens"] == []
    assert leituras[0].versoes["pedido"] == "1" and leituras[0].documento["data_liberacao"] is None
    with pytest.raises(AcervoInvalido, match="há 2 páginas e o índice diz 3"):
        ler_leituras(t.pasta / "laudos" / t.sha["dois"], 3)
    with pytest.raises(AcervoInvalido, match="leituras.json: ausente"):
        ler_leituras(tmp_path / "nao-existe", 1)


def test_laudo_completo_e_imagem_so_por_numero_inteiro(tmp_path):
    t = criar_acervo_de_teste(tmp_path)
    a = carregar_acervo(t.pasta)
    um = a.laudos[t.sha["um"]]
    assert (um.sha256, um.lote, um.documento, um.paginas) == (t.sha["um"], "L-TESTE-04", "crianca01_laudo01", 1)
    assert um.versoes_imagens == {"modulo": "0.1.0", "imagem_da_caixa": "0.1.0", "isolamento": "microvm"}
    assert um.copia_limpa() == b"%PDF-1.4\n% copia limpa um"
    assert [len(p["itens"]) for p in um.leituras[0].paginas] == [2]
    assert um.imagem(1) == b"\x89PNG\r\n\x1a\num pagina 1"
    assert um.imagem("1") is None and um.imagem(1.0) is None and um.imagem(-1) is None and um.imagem(None) is None


def test_acervo_de_teste_coerente(tmp_path):
    t = criar_acervo_de_teste(tmp_path)
    assert set(t.laudos) == {"um", "dois", "tres"}
    assert all(t.sha[n] == hashlib.sha256(t.laudos[n]).hexdigest() for n in t.laudos)
    assert t.lista == frozenset(t.sha.values()) and len(t.lista) == 3
    assert all(corpo.startswith(b"%PDF-") for corpo in t.laudos.values())


def test_relogio_falso_comeca_em_24_11_2026_meia_noite_em_utc_menos_3():
    r = RelogioFalso()
    assert dt.datetime.fromtimestamp(r(), dt.timezone(dt.timedelta(hours=-3))) == dt.datetime(
        2026, 11, 24, tzinfo=dt.timezone(dt.timedelta(hours=-3)))
    r.avancar(1.5); r.avancar(0.25)
    assert r() == 1_795_489_200.0 + 1.75 and RelogioFalso(agora=10.0)() == 10.0


# Adendo da revisão da Tarefa 4: o simulador não sobe com o que o contrato recusaria.
# Cada leitura vira, em carregar_acervo, a consulta pronto que ela daria, e passa por
# validar_consulta e conferir_contra_catalogo. ler_leituras continua deixando passar
# item errado (a Tarefa 8 precisa disso).

def _falhou_com_itens(p, t):
    editar(_leituras(t), "0.paginas.1.estado", "falhou"); editar(_leituras(t), "0.paginas.1.itens", [{"lixo": 1}])


def _com_bom(p, t):
    arquivo = p / "indice.json"; arquivo.write_bytes(b"\xef\xbb\xbf" + arquivo.read_bytes())


def _virou_pasta(arquivo):
    arquivo.unlink(); arquivo.mkdir()


def _mesma_entrada_duas_vezes(p, t):  # o índice diz 2 páginas para o laudo "um", que tem 1
    arquivo = p / "indice.json"; indice = json.loads(arquivo.read_text(encoding="utf-8"))
    indice["laudos"][t.sha["um"]] = indice["laudos"][t.sha["dois"]]
    arquivo.write_text(json.dumps(indice, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _paginas_de(t, nome="dois"):
    return t.pasta / "laudos" / t.sha[nome] / "paginas"


SONDAS_DA_REVISAO = [
    (lambda p, t: editar(p / "indice.json", "laudos", {}), "nenhum laudo completo"),
    (lambda p, t: (p / "laudos" / t.sha["um"] / "copia-limpa.pdf").unlink()
     or (p / "laudos" / t.sha["dois"] / "copia-limpa.pdf").unlink(), "nenhum laudo completo"),
    # lote e documento viram para-enviar/<lote>/<documento>.pdf na Tarefa 8.
    (lambda p, t: editar(p / "indice.json", f"laudos.{t.sha['um']}.lote", "../../fora"), "lote"),
    (lambda p, t: editar(p / "indice.json", f"laudos.{t.sha['um']}.lote", "a\\b"), "lote"),
    (lambda p, t: editar(p / "indice.json", f"laudos.{t.sha['um']}.documento", "../../x"), "documento"),
    (lambda p, t: editar(p / "indice.json", f"laudos.{t.sha['um']}.documento", "a/b"), "documento"),
    (lambda p, t: editar(p / "indice.json", f"laudos.{t.sha['um']}.documento", ".oculto"), "documento"),
    (lambda p, t: editar(p / "indice.json", f"laudos.{t.sha['um']}.documento", "laudo 01"), "documento"),
    (lambda p, t: editar(p / "catalogo.json", "versao", "9.9.9"), "catalogo"),
    (lambda p, t: editar(_leituras(t), "0.versoes.catalogo", "9.9.9"), "versoes.catalogo"),
    (lambda p, t: editar(_leituras(t), "1.rodada", "R-TESTE-1A"), r"\[1\]\.rodada: repetida"),
    (lambda p, t: editar(_leituras(t), "0.documento.data_coleta", "x"), "documento.data_coleta"),
    (lambda p, t: editar(_leituras(t), "0.documento.data_coleta", {"situacao": "aceitar"}), "documento.data_coleta"),
    (lambda p, t: editar(_leituras(t), "0.documento.data_liberacao", "15/03/2026"), "documento.data_liberacao"),
    (_falhou_com_itens, r"paginas\[1\]\.itens"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.itens", [{}]), r"paginas\[0\]\.itens\[0\]"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.itens.0.exame_id", "nao_existe"), "exame_id: não está no catálogo"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.itens.0.unidade_padrao", "mg/dL"), "unidade_padrao"),
    (lambda p, t: editar(_leituras(t), "0.versoes.isolamento", "conteiner"), "versoes.isolamento"),
    (lambda p, t: editar(_leituras(t, "tres"), "0.paginas.0.itens", [{}]), "itens"),  # também em laudo incompleto
    (lambda p, t: editar(_leituras(t), "0.paginas.0.tempo_total_s", float("nan")), "tempo_total_s"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.tempo_total_s", 1e-300), "tempo_total_s"),
    (lambda p, t: editar(_leituras(t), "0.paginas.0.tempo_total_s", 1e300), "tempo_total_s"),
    (_com_bom, "indice.json"),
    (lambda p, t: _virou_pasta(_leituras(t)), "leituras.json: não é arquivo"),
    (lambda p, t: _virou_pasta(_imagens(t)), "imagens.json: não é arquivo"),
    (lambda p, t: _virou_pasta(_paginas_de(t) / "1.png"), "1.png: não é arquivo"),
    (lambda p, t: _virou_pasta(p / "laudos" / t.sha["dois"] / "copia-limpa.pdf"), "copia-limpa.pdf: não é arquivo"),
    (_mesma_entrada_duas_vezes, "há 1 página e o índice diz 2"),
    (lambda p, t: (_paginas_de(t) / "3.png").write_bytes(b"lixo"), "3.png"),
    (lambda p, t: (_paginas_de(t) / "01.png").write_bytes(b"\x89PNG\r\n\x1a\n"), "01.png"),
    (lambda p, t: editar(p / "indice.json", "versao.simulador", {"x": 1}), "simulador"),
]

@pytest.mark.parametrize("estragar, trecho", SONDAS_DA_REVISAO)
def test_sondas_da_revisao_sao_recusadas_ao_subir(tmp_path, estragar, trecho):
    t = criar_acervo_de_teste(tmp_path); estragar(t.pasta, t)
    with pytest.raises(AcervoInvalido, match=trecho):
        carregar_acervo(t.pasta)


def test_ler_leituras_continua_deixando_passar_item_errado(tmp_path):  # a Tarefa 8 confere item com validar_consulta
    t = criar_acervo_de_teste(tmp_path)
    editar(_leituras(t), "0.paginas.0.itens", [{"situacao": "aceitar", "valor_padrao": None}])
    assert ler_leituras(t.pasta / "laudos" / t.sha["dois"], 2)[0].paginas[0]["itens"] == [{"situacao": "aceitar", "valor_padrao": None}]


def test_o_que_continua_tolerado(tmp_path):
    t = criar_acervo_de_teste(tmp_path)
    editar(_imagens(t), "versoes.x", 1)  # campo desconhecido é tolerado (8.2) e não vai adiante
    editar(t.pasta / "indice.json", "versao.outra", "x")
    editar(_leituras(t), "0.paginas.0.novo", {"x": 1})
    for nome in ("._1.png", ".DS_Store", "Thumbs.db", "desktop.ini"):  # sujeira de macOS e de Windows
        (_paginas_de(t) / nome).write_bytes(b"x")
    for tempo in (0.1, 3600.0):  # os limites de tempo_total_s entram
        editar(_leituras(t), "1.paginas.1.tempo_total_s", tempo)
        a = carregar_acervo(t.pasta)
        assert set(a.laudos) == {t.sha["um"], t.sha["dois"]}
    assert a.laudos[t.sha["dois"]].versoes_imagens == {"modulo": "0.1.0", "imagem_da_caixa": "0.1.0", "isolamento": "microvm"}


# lote e documento viram para-enviar/<lote>/<documento>.pdf, que roda no Windows do Kristen.
NOMES_QUE_O_WINDOWS_RECUSA = [
    "x" * 101, "laudo.", "a..", "CON", "con", "Con.pdf", "nul", "NUL.tar.gz", "aux", "prn", "PRN.v2",
    "COM1", "com9", "LPT1", "lpt9.v2",
]

@pytest.mark.parametrize("chave", ["lote", "documento"])
@pytest.mark.parametrize("nome", NOMES_QUE_O_WINDOWS_RECUSA)
def test_nome_que_o_windows_recusa(tmp_path, chave, nome):
    t = criar_acervo_de_teste(tmp_path)
    editar(t.pasta / "indice.json", f"laudos.{t.sha['um']}.{chave}", nome)
    with pytest.raises(AcervoInvalido, match=f"laudos.{t.sha['um']}.{chave}"):
        carregar_acervo(t.pasta)


@pytest.mark.parametrize("chave", ["lote", "documento"])
@pytest.mark.parametrize("nome", ["x" * 100, "CONSOLE", "nulo", "auxiliar", "COM10", "COM0", "LPT", "a.b", "CON_1", "prn-2"])
def test_nome_parecido_com_reservado_e_aceito(tmp_path, chave, nome):
    t = criar_acervo_de_teste(tmp_path)
    editar(t.pasta / "indice.json", f"laudos.{t.sha['um']}.{chave}", nome)
    assert getattr(carregar_acervo(t.pasta).laudos[t.sha["um"]], chave) == nome


def test_lote_e_documento_aceitos(tmp_path):
    t = criar_acervo_de_teste(tmp_path)
    editar(t.pasta / "indice.json", f"laudos.{t.sha['um']}.lote", "L-20261121-01")
    editar(t.pasta / "indice.json", f"laudos.{t.sha['um']}.documento", "crianca04_laudo01.v2")
    um = carregar_acervo(t.pasta).laudos[t.sha["um"]]
    assert (um.lote, um.documento) == ("L-20261121-01", "crianca04_laudo01.v2")
