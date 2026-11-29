# test_ficticios.py
import hashlib, inspect, json, re
import pytest
from ia.comum import ficticios
from ia.comum.ficticios import CAMINHO, carregar_lista, esta_na_lista
from ia.comum.gerar_ficticios import ListaInvalida, gerar_lista, principal

def sha(b): return hashlib.sha256(b).hexdigest()

def registrar(lotes, nome, docs, **extra):  # docs: {id: bytes}
    lotes.mkdir(exist_ok=True)
    reg = {"lote": nome, "documentos": [{"id": i, "pdf_sha256": sha(b)} for i, b in docs.items()], **extra}
    (lotes / f"{nome}.json").write_text(json.dumps(reg), encoding="utf-8")

def gravar(pasta, docs):
    pasta.mkdir(parents=True, exist_ok=True)
    for i, b in docs.items(): (pasta / f"{i}.pdf").write_bytes(b)

def montar(tmp_path):
    lotes, laudos = tmp_path / "lotes", tmp_path / "laudos"
    a, b, c = b"%PDF-1.4 a", b"%PDF-1.4 b", b"%PDF-1.4 c"
    registrar(lotes, "L-T-01", {"d1": a}); gravar(laudos / "lote_amostra/laudos", {"d1": a})
    registrar(lotes, "L-T-02", {"d1": b}, variacao={"condicao": "foto_forte"}); gravar(laudos / "lotes_dificeis/foto_forte/laudos", {"d1": b})
    registrar(lotes, "L-T-03", {"d2": c}, pasta="lote_novo"); gravar(laudos / "lote_novo/laudos", {"d2": c})
    return lotes, laudos, (a, b, c)

def test_tres_jeitos_de_achar_a_pasta(tmp_path):
    lotes, laudos, (a, b, c) = montar(tmp_path)
    assert gerar_lista(lotes, laudos)["laudos"] == [
        {"sha256": sha(a), "lote": "L-T-01", "documento": "d1"},
        {"sha256": sha(b), "lote": "L-T-02", "documento": "d1"},
        {"sha256": sha(c), "lote": "L-T-03", "documento": "d2"}]

def test_sha_diferente_do_registro(tmp_path):
    lotes, laudos, _ = montar(tmp_path)
    (laudos / "lote_amostra/laudos/d1.pdf").write_bytes(b"%PDF-1.4 outro")
    with pytest.raises(ListaInvalida) as e: gerar_lista(lotes, laudos)
    assert any("L-T-01" in p and "d1" in p for p in e.value.problemas)

def test_pdf_ausente(tmp_path):
    lotes, laudos, _ = montar(tmp_path)
    (laudos / "lote_novo/laudos/d2.pdf").unlink()
    with pytest.raises(ListaInvalida): gerar_lista(lotes, laudos)

def test_saida_igual_a_cada_geracao(tmp_path):
    lotes, laudos, _ = montar(tmp_path)
    for n in (1, 2):
        assert principal(["--lotes", str(lotes), "--laudos", str(laudos), "--saida", str(tmp_path / f"s{n}.json")]) == 0
    s1, s2 = (tmp_path / "s1.json").read_bytes(), (tmp_path / "s2.json").read_bytes()
    assert s1 == s2 and s1.endswith(b"\n") and b"\r\n" not in s1

@pytest.mark.parametrize("criar", [False, True])
def test_sem_registros_nao_grava_lista_vazia(tmp_path, criar):
    _, laudos, _ = montar(tmp_path)
    vazia = tmp_path / "sem_lotes"
    if criar: vazia.mkdir()
    with pytest.raises(ListaInvalida) as e: gerar_lista(vazia, laudos)
    assert e.value.problemas
    saida = tmp_path / "boa.json"; saida.write_bytes(b"lista boa\n")
    assert principal(["--lotes", str(vazia), "--laudos", str(laudos), "--saida", str(saida)]) == 1
    assert saida.read_bytes() == b"lista boa\n"

@pytest.mark.parametrize("conteudo", [
    '{"lote": "L-T-09"}',
    '{"lote": "L-T-09", "documentos": "d1"}',
    '{"lote": "L-T-09", "documentos": [{"id": "d1"}]}',
    '{"lote": "L-T-09", "documentos": [{"pdf_sha256": "00"}]}',
    '{"lote": "L-T-09", "documentos": [], "variacao": {"outra": 1}}',
    '{"documentos": []}',
    '[]',
    '{"lote": "L-T-09", ',
])
def test_registro_malformado(tmp_path, conteudo):
    lotes, laudos, _ = montar(tmp_path)
    (lotes / "L-T-09.json").write_text(conteudo, encoding="utf-8")
    with pytest.raises(ListaInvalida) as e: gerar_lista(lotes, laudos)
    assert any("L-T-09" in p for p in e.value.problemas)
    saida = tmp_path / "boa.json"; saida.write_bytes(b"lista boa\n")
    assert principal(["--lotes", str(lotes), "--laudos", str(laudos), "--saida", str(saida)]) == 1
    assert saida.read_bytes() == b"lista boa\n"

# Os 15 recusados e os 10 aceitos são os mesmos de ia/simulador/testes/test_material.py (Tarefa 4, adendo 2),
# para as duas travas dizerem a mesma coisa.
RECUSADOS_DO_SIMULADOR = ["x" * 101, "laudo.", "a..", "CON", "con", "Con.pdf", "nul", "NUL.tar.gz", "aux", "prn",
                          "PRN.v2", "COM1", "com9", "LPT1", "lpt9.v2"]
ACEITOS_DO_SIMULADOR = ["x" * 100, "CONSOLE", "nulo", "auxiliar", "COM10", "COM0", "LPT", "a.b", "CON_1", "prn-2"]
# Letras de fora do ASCII que viram ASCII ao mudar de caixa: sinal de Kelvin, s longo, i sem ponto.
FORA_DO_ASCII = [chr(0x212A), "a" + chr(0x017F), chr(0x0131)]
NOMES_RECUSADOS = RECUSADOS_DO_SIMULADOR + FORA_DO_ASCII + [
    "../laudos/d1", "a/b", "a\\b", "a b", "a:b", "ç", "a\n", "CON\n", ".oculto", "fim.",
    "Prn", "AUX", "Nul.pdf", "aux.tar.gz", "lpt9.txt"]
NOMES_ACEITOS = ACEITOS_DO_SIMULADOR + ["-x", "LPT0", "a.b-c_1"]
PASTAS_RECUSADAS = ["../fora", "lote_amostra/../lote_amostra", "a/../b", "/raiz", "a/", "a//b", "a\\b", "C:/x",
                    ".oculto/x", "x/CON", "NUL.tar.gz/x", "x/fim.", "x/" + "y" * 101, "x/" + chr(0x212A)]
PASTAS_ACEITAS = ["lote_novo", "lotes_nunca_vistos_dificeis/foto_forte", "a/b/c", "COM0/x", "x/" + "y" * 100]

def problemas_com(tmp_path, campo, nome):
    """Registro L-T-09 com `nome` no campo dado; devolve os problemas ([] se a lista sair)."""
    lotes, laudos, (a, _, _) = montar(tmp_path)
    reg = {"lote": "L-T-09", "documentos": [{"id": "d1", "pdf_sha256": sha(a)}]}
    if campo == "lote": reg["lote"] = nome
    elif campo == "id": reg["documentos"][0]["id"] = nome
    elif campo == "condicao": reg["variacao"] = {"condicao": nome}
    else: reg["pasta"] = nome
    (lotes / "L-T-09.json").write_text(json.dumps(reg), encoding="utf-8")
    try: gerar_lista(lotes, laudos)
    except ListaInvalida as e: return e.problemas
    return []

# Problema do registro começa por "L-T-09.json:" e não traz caminho; problema de documento começa por
# "<lote> <id>:" e traz o caminho entre parênteses (que contém o nome do teste, por isso nada de buscar
# palavra solta na mensagem inteira).
def recusado_antes_do_caminho(problemas):
    # um problema só, do registro, de nome recusado; nenhum caminho montado
    return len(problemas) == 1 and problemas[0].startswith("L-T-09.json: ") and " recusad" in problemas[0]

def aceito(problemas):
    # aceito: a lista sai, ou o único problema é o PDF que de fato não existe naquele caminho
    return all(not p.startswith("L-T-09.json:") and ": PDF ausente (" in p for p in problemas)

@pytest.mark.parametrize("campo", ["lote", "id", "condicao"])
@pytest.mark.parametrize("nome", NOMES_RECUSADOS)
def test_nome_recusado(tmp_path, campo, nome):
    assert recusado_antes_do_caminho(problemas_com(tmp_path, campo, nome))

@pytest.mark.parametrize("campo", ["lote", "id", "condicao"])
@pytest.mark.parametrize("nome", NOMES_ACEITOS)
def test_nome_parecido_com_reservado_e_aceito(tmp_path, campo, nome):
    assert aceito(problemas_com(tmp_path, campo, nome))

@pytest.mark.parametrize("pasta", PASTAS_RECUSADAS + RECUSADOS_DO_SIMULADOR + FORA_DO_ASCII)
def test_pasta_recusada(tmp_path, pasta):
    assert recusado_antes_do_caminho(problemas_com(tmp_path, "pasta", pasta))

@pytest.mark.parametrize("pasta", PASTAS_ACEITAS + ACEITOS_DO_SIMULADOR)
def test_pasta_aceita(tmp_path, pasta):
    assert aceito(problemas_com(tmp_path, "pasta", pasta))

def test_pasta_aninhada_de_verdade(tmp_path):
    lotes, laudos, _ = montar(tmp_path)
    docs = {"d9": b"%PDF-1.4 aninhada"}
    registrar(lotes, "L-T-05", docs, pasta="a/b/c", variacao={"condicao": "ignorada_com_pasta"})
    gravar(laudos / "a/b/c/laudos", docs)
    assert {"sha256": sha(docs["d9"]), "lote": "L-T-05", "documento": "d9"} in gerar_lista(lotes, laudos)["laudos"]

def test_nomes_no_limite_aceitos(tmp_path):
    lotes, laudos, _ = montar(tmp_path)
    docs = {n: b"%PDF-1.4 " + n.encode() for n in ["CONSOLE", "con_1", "a.b-c_1", "-x", "x" * 100]}
    registrar(lotes, "L-T-04", docs, pasta="lote_limite"); gravar(laudos / "lote_limite/laudos", docs)
    assert {l["documento"] for l in gerar_lista(lotes, laudos)["laudos"] if l["lote"] == "L-T-04"} == set(docs)

def test_carregar_lista(tmp_path):
    lotes, laudos, (a, _, _) = montar(tmp_path)
    (tmp_path / "l.json").write_text(json.dumps(gerar_lista(lotes, laudos)), encoding="utf-8")
    assert sha(a) in carregar_lista(tmp_path / "l.json")

def test_esta_na_lista_do_repositorio():
    primeiro = json.loads(CAMINHO.read_text(encoding="utf-8"))["laudos"][0]["sha256"]
    assert esta_na_lista(primeiro) and esta_na_lista(primeiro.upper())
    assert not any(map(esta_na_lista, ["0" * 64, "", "xyz", primeiro + "\n", primeiro[:-1]]))

def test_lista_do_repositorio_bem_formada():
    lista = json.loads(CAMINHO.read_text(encoding="utf-8"))
    chaves = [(l["lote"], l["documento"]) for l in lista["laudos"]]
    assert lista["laudos"] and chaves == sorted(set(chaves)) and "aviso" in lista
    assert all(re.fullmatch(r"[0-9a-f]{64}", l["sha256"]) for l in lista["laudos"])

def test_nao_ha_como_desligar_a_trava():
    assert list(inspect.signature(esta_na_lista).parameters) == ["sha256"]
    assert "environ" not in inspect.getsource(ficticios)
