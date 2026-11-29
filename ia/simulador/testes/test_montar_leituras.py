"""Montagem das leituras (Tarefa 8): rodadas gravadas viram acervo, sem fabricar leitura.

Tudo fictício, criado no tmp_path pelo apoio.montagem; nenhum teste lê poc/.
"""
import hashlib
import json
import sys
import types

import pytest

from ia.simulador.montar_dados import (RODADAS, MontagemInvalida, conferir_leituras, principal,
                                       resposta_do_catalogo)
from ia.simulador.testes.apoio import (BRUTO_DO_CATALOGO, CatalogoFalso, editar, gravar_json, ler, montagem,
                                       preparar_montagem)


# Os testes da tarefa, ao pé da letra.

def test_monta_o_acervo(tmp_path):
    m = montagem(tmp_path)  # monta o cenário acima e chama montar_leituras
    indice = ler(m.acervo / "indice.json")
    assert indice["laudos"][m.sha["L-T-04"]] == {"lote": "L-T-04", "documento": "d1", "paginas": 1}
    assert indice["laudos"][m.sha["L-T-01"]]["paginas"] == 2
    assert indice["versao"] == {"leitura": "0.1.0", "regras": "2", "catalogo": "0.1.0", "modelo": "Qwen/Qwen3.5-4B",
                                "servidor_do_modelo": "vLLM 0.34.0", "pedido": "3"}
    l1 = ler(m.acervo / "laudos" / m.sha["L-T-01"] / "leituras.json")[0]
    assert l1["versoes"]["pedido"] == "1" and [p["estado"] for p in l1["paginas"]] == ["pronta", "falhou"]
    assert l1["paginas"][1]["itens"] == [] and l1["paginas"][0]["tempo_total_s"] == 41.09
    assert (m.acervo / "para-enviar/L-T-04/d1.pdf").read_bytes() == m.pdf["L-T-04"]
    cat = ler(m.acervo / "catalogo.json")
    assert cat == {"versao": "0.1.0", "grupos": {"hematologia": "Hematologia", "bioquimica": "Bioquímica"},
                   "exames": [{"id": "hemoglobina", "nome": "Hemoglobina", "grupo": "hematologia", "unidade_padrao": "g/dL", "casas_decimais": 1},
                              {"id": "glicose_jejum", "nome": "Glicose de jejum", "grupo": "bioquimica", "unidade_padrao": "mg/dL", "casas_decimais": 0}]}
    assert all("itens" not in c for chamada in m.chamadas_conferir for c in chamada)
    assert conferir_leituras(m.acervo) == []


def test_mesmo_lote_em_duas_rodadas_vira_duas_leituras(tmp_path):
    m = montagem(tmp_path, rodadas_extra={"R-T-1B": "L-T-01"}, nomes=("R-T-3", "R-T-1", "R-T-1B"))
    assert [l["rodada"] for l in ler(m.acervo / "laudos" / m.sha["L-T-01"] / "leituras.json")] == ["R-T-1", "R-T-1B"]


@pytest.mark.parametrize("estrago, trecho", [("fora_da_lista", "lista"), ("pdf_diferente", "SHA-256"),
                                             ("pagina_faltando", "páginas"), ("modelos_diferentes", "modelo")])
def test_montagem_recusada_sem_gravar(tmp_path, estrago, trecho):
    with pytest.raises(MontagemInvalida) as e:
        montagem(tmp_path, estrago=estrago)
    assert any(trecho in p for p in e.value.problemas) and not (tmp_path / "acervo" / "indice.json").exists()


def test_conferir_acusa_item_invalido(tmp_path):
    m = montagem(tmp_path, item={"situacao": "aceitar", "valor_padrao": None})
    problemas = conferir_leituras(m.acervo)
    assert problemas and any(m.sha["L-T-04"] in p and "R-T-3" in p for p in problemas)


# Além da tarefa.

def nada_gravado(m) -> bool:
    return not m.acervo.exists() or not any(m.acervo.rglob("*"))


def recusa(m, trecho: str, **troca) -> list[str]:
    """Monta, espera MontagemInvalida com `trecho` num problema e confere que nada foi gravado."""
    with pytest.raises(MontagemInvalida) as e:
        m.montar(**troca)
    assert any(trecho in p for p in e.value.problemas), e.value.problemas
    assert nada_gravado(m)
    return e.value.problemas


def test_rodadas_do_pedido_3_e_do_pedido_1():
    assert RODADAS == ("R-20261121-340", "R-20261121-341", "R-20261121-342",
                       "R-20261121-10", "R-20261121-110", "R-20261121-210")


def test_devolve_os_sha256_montados_na_ordem_das_rodadas(tmp_path):
    m = preparar_montagem(tmp_path)
    assert m.montar() == [m.sha["L-T-04"], m.sha["L-T-01"]]
    assert list(ler(m.acervo / "indice.json")["laudos"]) == [m.sha["L-T-04"], m.sha["L-T-01"]]


def test_pedido_do_indice_e_o_maior_em_qualquer_ordem(tmp_path):
    m = preparar_montagem(tmp_path, nomes=("R-T-1", "R-T-3"))
    m.montar()
    assert ler(m.acervo / "indice.json")["versao"]["pedido"] == "3"


def test_maior_pedido_e_pelo_numero(tmp_path):
    m = preparar_montagem(tmp_path)
    editar(m.rodadas / "R-T-1" / "rodada.json", "entradas.pedido.versao", "v10")
    m.montar()
    assert ler(m.acervo / "indice.json")["versao"]["pedido"] == "10"  # e não "3", que vem depois em ordem alfabética


def test_arquivo_que_nao_comeca_com_pdf(tmp_path):
    m = preparar_montagem(tmp_path)
    corpo = b"nao comeca com o marcador de PDF"
    sha = hashlib.sha256(corpo).hexdigest()
    m.caminho_do_pdf["L-T-04"].write_bytes(corpo)
    editar(m.lotes / "L-T-04.json", "documentos.0.pdf_sha256", sha)
    editar(m.rodadas / "R-T-3" / "rodada.json", "entradas.arquivos.0.sha256", sha)
    recusa(m, "%PDF-", na_lista=frozenset({sha, m.sha["L-T-01"]}).__contains__)


def test_paginas_em_ordem_e_chamadas_certas(tmp_path):
    """A rodada grava a página 2 de d2 antes da 1: a montagem ordena pelo número do nome."""
    m = montagem(tmp_path)
    l1 = ler(m.acervo / "laudos" / m.sha["L-T-01"] / "leituras.json")[0]
    assert [p["numero"] for p in l1["paginas"]] == [1, 2]
    assert [p["tempo_total_s"] for p in l1["paginas"]] == [41.09, 12.0]
    assert all(p["endireitada"] is False for p in l1["paginas"])
    # montar_pagina recebe o lido de cada página (nulo na página 2 de d2) e o catálogo.
    lidos = [(lido if lido is None else lido["laboratorio"], catalogo) for lido, catalogo in m.chamadas_montar]
    assert lidos == [("Laboratório Aurora", m.catalogo), ("Laboratório Boreal", m.catalogo), (None, m.catalogo)]
    # conferir_documento recebe os cabeçalhos, em ordem, um por página.
    assert [len(c) for c in m.chamadas_conferir] == [1, 2]
    assert m.chamadas_conferir[1][1] == dict.fromkeys(("laboratorio", "paciente", "data_coleta", "data_liberacao"))


def test_leitura_gravada_tem_o_formato_do_acervo(tmp_path):
    m = montagem(tmp_path)
    leitura = ler(m.acervo / "laudos" / m.sha["L-T-04"] / "leituras.json")
    assert len(leitura) == 1 and set(leitura[0]) == {"rodada", "versoes", "documento", "paginas"}
    assert leitura[0]["versoes"] == {"leitura": "0.1.0", "modelo": "Qwen/Qwen3.5-4B", "servidor_do_modelo": "vLLM 0.34.0",
                                     "pedido": "3", "regras": "2", "catalogo": "0.1.0"}
    assert leitura[0]["documento"] == {"laboratorio": "Laboratório Aurora", "paciente": "Criança Fictícia Ação",
                                       "data_coleta": {"valor": "2026-03-14", "situacao": "aceitar", "motivos": [], "ajustes": []},
                                       "data_liberacao": "2026-03-15"}
    pagina = leitura[0]["paginas"][0]
    assert set(pagina) == {"numero", "estado", "endireitada", "itens", "tempo_total_s"}  # descartados não entra
    assert pagina["itens"][0]["impresso"] == {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL",
                                              "referencia": "11,5 a 15,5"}
    # Pedido 1: sem data de liberação.
    assert ler(m.acervo / "laudos" / m.sha["L-T-01"] / "leituras.json")[0]["documento"]["data_liberacao"] is None


def test_json_gravado_em_utf8_sem_escapar_acento_e_com_quebra_no_fim(tmp_path):
    m = montagem(tmp_path)
    for arquivo in (m.acervo / "indice.json", m.acervo / "catalogo.json",
                    m.acervo / "laudos" / m.sha["L-T-04"] / "leituras.json"):
        bruto = arquivo.read_bytes()
        assert bruto.endswith(b"}\n") or bruto.endswith(b"]\n")
        assert b"\r" not in bruto and b"\\u00" not in bruto
    assert "Bioquímica".encode() in (m.acervo / "catalogo.json").read_bytes()


def test_impresso_cru_vira_o_objeto_do_contrato(tmp_path):
    """R22: o impresso do item é a entrada crua do modelo; no acervo, vira os quatro campos."""
    m = montagem(tmp_path, item={"impresso": ["Hemoglobina", "13,2", "g/dL", ["Até 11 anos: 11,5 - 15,5", "12 a 17 anos: 12,0 - 16,0"]]})
    item = ler(m.acervo / "laudos" / m.sha["L-T-04"] / "leituras.json")[0]["paginas"][0]["itens"][0]
    assert item["impresso"] == {"exame": "Hemoglobina", "valor": "13,2", "unidade": "g/dL",
                                "referencia": "Até 11 anos: 11,5 - 15,5\n12 a 17 anos: 12,0 - 16,0"}
    assert conferir_leituras(m.acervo) == []


def test_mantem_as_versoes_das_imagens_do_indice_antigo(tmp_path):
    m = preparar_montagem(tmp_path)
    gravar_json(m.acervo / "indice.json", {"formato": 1, "versao": {
        "modulo": "0.0.9", "imagem_da_caixa": "caixa-velha", "isolamento": "microvm", "pedido": "1", "leitura": "0.0.1"},
        "laudos": {"f" * 64: {"lote": "L-VELHO", "documento": "x", "paginas": 1}}})
    m.montar()
    indice = ler(m.acervo / "indice.json")
    assert indice["versao"] == {"modulo": "0.0.9", "imagem_da_caixa": "caixa-velha", "isolamento": "microvm",
                                "leitura": "0.1.0", "regras": "2", "catalogo": "0.1.0", "modelo": "Qwen/Qwen3.5-4B",
                                "servidor_do_modelo": "vLLM 0.34.0", "pedido": "3"}
    assert list(indice["laudos"]) == [m.sha["L-T-04"], m.sha["L-T-01"]]


def test_indice_antigo_ilegivel_e_recusado(tmp_path):
    m = preparar_montagem(tmp_path)
    (m.acervo).mkdir(parents=True)
    (m.acervo / "indice.json").write_text("{ não é json", encoding="utf-8")
    with pytest.raises(MontagemInvalida) as e:
        m.montar()
    assert any("indice.json" in p for p in e.value.problemas)
    assert (m.acervo / "indice.json").read_text(encoding="utf-8") == "{ não é json"
    assert not (m.acervo / "catalogo.json").exists()


def test_rodar_de_novo_regrava_igual(tmp_path):
    m = montagem(tmp_path)
    antes = {p.relative_to(m.acervo): p.read_bytes() for p in m.acervo.rglob("*") if p.is_file()}
    m.montar()
    depois = {p.relative_to(m.acervo): p.read_bytes() for p in m.acervo.rglob("*") if p.is_file()}
    assert antes == depois


# Estragos além da tarefa: cada um recusa, diz o problema e não grava nada.

def estragar_rodada(m, nome: str, caminho: str, valor) -> None:
    editar(m.rodadas / nome / "rodada.json", caminho, valor)


def test_varios_problemas_de_uma_vez(tmp_path):
    m = preparar_montagem(tmp_path)
    estragar_rodada(m, "R-T-3", "conversao.d1.paginas", 2)
    estragar_rodada(m, "R-T-1", "entradas.servidor.versao", "0.35.0")
    problemas = recusa(m, "páginas")
    assert any("servidor" in p for p in problemas) and len(problemas) >= 2


@pytest.mark.parametrize("caminho, valor, trecho", [
    ("paginas.0.tempo_total_s", 0.05, "tempo_total_s"),
    ("paginas.0.tempo_total_s", 3600.5, "tempo_total_s"),
    ("paginas.0.tempo_total_s", True, "tempo_total_s"),
    ("paginas.0.tempo_total_s", "2.5", "tempo_total_s"),
    ("paginas.0.pagina", "d1-01.png", "nome da página"),
    ("paginas.0.pagina", "d1.png", "nome da página"),
    ("paginas.0.pagina", "d2-1.png", "nome da página"),
    ("paginas.0.documento", "d9", "d9"),
    ("conversao.d1.paginas", True, "conversão"),
    ("conversao.d1", None, "conversão"),
    ("entradas.pedido.versao", "3", "pedido"),
    ("entradas.pedido.versao", "vx", "pedido"),
    ("entradas.lote", "L-T-99", "L-T-99"),
    ("entradas.lote", "../fora", "entradas.lote ausente ou fora"),
    ("entradas.lote", "CON", "entradas.lote ausente ou fora"),
    ("entradas.arquivos.0.nome", "d1.txt", ".pdf"),
    ("entradas.arquivos.0.nome", "CON.pdf", "nome"),
    ("entradas.arquivos.0.nome", "../d1.pdf", "nome"),
    ("entradas.arquivos.0.sha256", "0" * 64, "registro"),
    ("entradas.modelo", None, "modelo"),
    ("entradas.servidor.programa", "ollama", "servidor"),
    ("entradas", [], "entradas"),
])
def test_rodada_estragada(tmp_path, caminho, valor, trecho):
    m = preparar_montagem(tmp_path)
    estragar_rodada(m, "R-T-3", caminho, valor)
    recusa(m, trecho)


def test_pagina_repetida(tmp_path):
    m = preparar_montagem(tmp_path)
    rodada = ler(m.rodadas / "R-T-1" / "rodada.json")
    rodada["paginas"].append(dict(rodada["paginas"][0]))
    gravar_json(m.rodadas / "R-T-1" / "rodada.json", rodada)
    recusa(m, "páginas")


def test_documento_repetido_na_rodada(tmp_path):
    m = preparar_montagem(tmp_path)
    rodada = ler(m.rodadas / "R-T-3" / "rodada.json")
    rodada["entradas"]["arquivos"].append(dict(rodada["entradas"]["arquivos"][0]))
    gravar_json(m.rodadas / "R-T-3" / "rodada.json", rodada)
    recusa(m, "repetido")


def test_rodada_repetida_nos_nomes(tmp_path):
    m = preparar_montagem(tmp_path, nomes=("R-T-3", "R-T-1", "R-T-3"))
    recusa(m, "repetida")


def test_rodada_ausente_ou_ilegivel(tmp_path):
    m = preparar_montagem(tmp_path, nomes=("R-T-3", "R-T-1", "R-T-NAO-EXISTE"))
    recusa(m, "R-T-NAO-EXISTE: rodada.json ausente")
    m = preparar_montagem(tmp_path / "b")
    (m.rodadas / "R-T-1" / "rodada.json").write_bytes(b"\xff\xfe nao e utf-8")
    recusa(m, "R-T-1: rodada.json ilegível")


def test_nome_de_rodada_que_e_caminho(tmp_path):
    """O caminho torto cai numa rodada que existe e é válida: só a regra do nome recusa."""
    m = preparar_montagem(tmp_path, nomes=("R-T-3", "../rodadas/R-T-1"))
    assert (m.rodadas / "../rodadas/R-T-1" / "rodada.json").is_file()
    recusa(m, "não serve como pasta")


def test_registro_do_lote_ausente_ou_sem_o_documento(tmp_path):
    m = preparar_montagem(tmp_path)
    (m.lotes / "L-T-04.json").unlink()
    recusa(m, "registro do lote L-T-04 ausente")
    m = preparar_montagem(tmp_path / "b")
    editar(m.lotes / "L-T-01.json", "documentos.0.id", "outro")
    recusa(m, "fora do registro")


@pytest.mark.parametrize("pasta", [
    "../laudos/lote_t_04",  # cai no PDF de verdade: só a regra do nome recusa
    "lote_t_04/../lote_t_04", "../fora", "/lote_t_04", "C:/lote_t_04", "lote_t_04\\x", "lote_t_04/", "lotes_t//lote_t_01",
    ".", "lotes_t/CON", "nul.txt", "",
])
def test_pasta_do_registro_passa_pela_regra_de_nome_parte_por_parte(tmp_path, pasta):
    m = preparar_montagem(tmp_path)
    editar(m.lotes / "L-T-04.json", "pasta", pasta)
    recusa(m, "pasta do registro do lote L-T-04" if pasta else "registro do lote L-T-04 ilegível ou fora do formato")


def test_pasta_vinda_da_variacao_tambem_passa_pela_regra(tmp_path):
    """Sem "pasta", o registro diz a pasta por variacao.condicao (lotes_dificeis/<condicao>)."""
    m = preparar_montagem(tmp_path)
    registro = ler(m.lotes / "L-T-04.json")
    del registro["pasta"]
    registro["variacao"] = {"condicao": "../../fora"}
    gravar_json(m.lotes / "L-T-04.json", registro)
    recusa(m, "pasta do registro do lote L-T-04")


def test_pasta_em_partes_seguras_e_aceita(tmp_path):
    m = montagem(tmp_path)  # L-T-01 usa "lotes_t/lote_t_01", em duas partes
    assert m.sha["L-T-01"] in ler(m.acervo / "indice.json")["laudos"]


def test_pdf_ausente(tmp_path):
    m = preparar_montagem(tmp_path)
    m.caminho_do_pdf["L-T-01"].unlink()
    recusa(m, "PDF ausente")


@pytest.mark.parametrize("trava, trecho", [
    (lambda sha: 1, "lista"),  # quase verdadeiro não passa
    (lambda sha: "sim", "lista"),
    (lambda sha: (_ for _ in ()).throw(OSError("lista sumiu")), "lista"),
])
def test_trava_de_ficticios_so_passa_com_verdadeiro(tmp_path, trava, trecho):
    m = preparar_montagem(tmp_path)
    recusa(m, trecho, na_lista=trava)


def test_mesmo_laudo_com_paginas_diferentes_entre_rodadas(tmp_path):
    m = preparar_montagem(tmp_path, rodadas_extra={"R-T-1B": "L-T-01"}, nomes=("R-T-1", "R-T-1B"))
    rodada = ler(m.rodadas / "R-T-1B" / "rodada.json")
    rodada["conversao"]["d2"]["paginas"] = 1
    rodada["paginas"] = [p for p in rodada["paginas"] if p["pagina"] == "d2-1.png"]
    gravar_json(m.rodadas / "R-T-1B" / "rodada.json", rodada)
    recusa(m, "páginas")


def test_montar_pagina_que_quebra_ou_devolve_fora_do_formato(tmp_path):
    def quebra(lido, catalogo):
        raise RecursionError("fundo demais")

    m = preparar_montagem(tmp_path)
    recusa(m, "montar_pagina", montar_pagina=quebra)
    for estranho in ({"estado": "lendo", "cabecalho": {}, "itens": []},
                     {"estado": "falhou", "cabecalho": {}, "itens": [{"impresso": {}}]},
                     {"estado": "pronta", "cabecalho": {}, "itens": [{"ordem": 1}]},
                     {"estado": "pronta", "cabecalho": None, "itens": []},
                     None):
        recusa(m, "montar_pagina", montar_pagina=lambda lido, catalogo, e=estranho: e)


def test_conferir_documento_fora_do_formato(tmp_path):
    m = preparar_montagem(tmp_path)
    recusa(m, "conferir_documento", conferir_documento=lambda cabecalhos: {"laboratorio": None})
    recusa(m, "conferir_documento", conferir_documento=lambda cabecalhos: (_ for _ in ()).throw(ValueError("x")))


def test_conferir_documento_com_chave_a_mais_grava_so_as_quatro(tmp_path):
    m = preparar_montagem(tmp_path)

    def com_extra(cabecalhos):
        return {**m.conferir_documento(cabecalhos), "extra": "x"}

    m.montar(conferir_documento=com_extra)
    documento = ler(m.acervo / "laudos" / m.sha["L-T-04"] / "leituras.json")[0]["documento"]
    assert list(documento) == ["laboratorio", "paciente", "data_coleta", "data_liberacao"]


def test_texto_que_nao_vira_utf8_e_recusado_sem_gravar(tmp_path):
    """Substituto solto (um escape \\ud800 no JSON do modelo) não grava em UTF-8."""
    m = preparar_montagem(tmp_path)
    arquivo = m.rodadas / "R-T-3" / "rodada.json"
    rodada = ler(arquivo)
    rodada["paginas"][0]["lido"]["laboratorio"] = "Lab " + chr(0xD800)
    arquivo.write_text(json.dumps(rodada) + "\n", encoding="utf-8", newline="\n")  # com escapes: o arquivo é UTF-8 válido
    assert "\\ud800" in arquivo.read_text(encoding="utf-8")
    recusa(m, "UTF-8")


def test_catalogo_com_versao_diferente_ou_fora_do_contrato(tmp_path):
    m = preparar_montagem(tmp_path)
    recusa(m, "catálogo", catalogo=CatalogoFalso(versao="9.9.9", bruto=BRUTO_DO_CATALOGO))
    sem_unidade = json.loads(json.dumps(BRUTO_DO_CATALOGO))
    del sem_unidade["exames"][0]["unidade_canonica"]
    recusa(m, "catálogo", catalogo=CatalogoFalso(versao="0.1.0", bruto=sem_unidade))
    grupo_sem_rotulo = json.loads(json.dumps(BRUTO_DO_CATALOGO))
    grupo_sem_rotulo["grupos"]["hematologia"] = 7
    recusa(m, "catálogo", catalogo=CatalogoFalso(versao="0.1.0", bruto=grupo_sem_rotulo))


def test_resposta_do_catalogo_por_lista_branca():
    bruto = json.loads(json.dumps(BRUTO_DO_CATALOGO))
    bruto["exames"][0].update(nome="Outro nome", faixa_qualquer={"min": 1}, referencia_x="y", unidade_padrao="mmol/L")
    resposta = resposta_do_catalogo(bruto)
    assert set(resposta) == {"versao", "grupos", "exames"}
    assert resposta["exames"][0] == {"id": "hemoglobina", "nome": "Hemoglobina", "grupo": "hematologia",
                                     "unidade_padrao": "g/dL", "casas_decimais": 1}
    assert resposta["grupos"] is not bruto["grupos"]
    texto = json.dumps(resposta, ensure_ascii=False)
    assert "faixa" not in texto and "referenc" not in texto and "paineis" not in texto


# conferir_leituras além da tarefa.

def test_conferir_acusa_pdf_trocado_ou_ausente(tmp_path):
    m = montagem(tmp_path)
    # O PDF de d2 no lugar do de d1: o SHA-256 não bate com o do laudo.
    (m.acervo / "para-enviar/L-T-04/d1.pdf").write_bytes(m.pdf["L-T-01"])
    problemas = conferir_leituras(m.acervo)
    assert any(m.sha["L-T-04"] in p and "SHA-256" in p for p in problemas)
    (m.acervo / "para-enviar/L-T-04/d1.pdf").unlink()
    assert any(m.sha["L-T-04"] in p and "para-enviar" in p for p in conferir_leituras(m.acervo))


def test_conferir_acusa_consulta_que_nao_chega_a_pronto(tmp_path):
    """Laudo cujo arquivo para enviar não começa com %PDF-: a consulta sai recusada, que é válida no contrato,
    e só a exigência de pronto acusa."""
    m = montagem(tmp_path)
    corpo = b"nao comeca com o marcador de PDF"
    novo = hashlib.sha256(corpo).hexdigest()
    indice = ler(m.acervo / "indice.json")
    indice["laudos"][novo] = indice["laudos"].pop(m.sha["L-T-04"])
    gravar_json(m.acervo / "indice.json", indice)
    (m.acervo / "laudos" / m.sha["L-T-04"]).rename(m.acervo / "laudos" / novo)
    (m.acervo / "para-enviar/L-T-04/d1.pdf").write_bytes(corpo)
    problemas = conferir_leituras(m.acervo)
    assert problemas == [f"{novo} R-T-3: a consulta não chegou a pronto"]


def test_conferir_acusa_leituras_estragadas_sem_levantar(tmp_path):
    m = montagem(tmp_path)
    editar(m.acervo / "laudos" / m.sha["L-T-01"] / "leituras.json", "0.paginas.1.tempo_total_s", 0)
    problemas = conferir_leituras(m.acervo)
    assert any(m.sha["L-T-01"] in p and "tempo_total_s" in p for p in problemas)


def test_conferir_acusa_versao_do_catalogo_e_documento(tmp_path):
    m = montagem(tmp_path)
    arquivo = m.acervo / "laudos" / m.sha["L-T-01"] / "leituras.json"
    editar(arquivo, "0.versoes.catalogo", "0.0.1")
    editar(arquivo, "0.documento.data_coleta", {"valor": None, "situacao": "aceitar", "motivos": [], "ajustes": []})
    problemas = [p for p in conferir_leituras(m.acervo) if m.sha["L-T-01"] in p and "R-T-1" in p]
    assert any("versoes.catalogo" in p for p in problemas) and any("data_coleta" in p for p in problemas)


def test_conferir_sem_indice_ou_catalogo(tmp_path):
    assert any("indice.json" in p for p in conferir_leituras(tmp_path / "nada"))
    m = montagem(tmp_path / "b")
    (m.acervo / "catalogo.json").write_text('{"versao": "0.1.0"}\n', encoding="utf-8")
    assert any("catalogo.json" in p for p in conferir_leituras(m.acervo))


def test_conferir_com_varias_leituras_confere_cada_uma(tmp_path):
    m = montagem(tmp_path, rodadas_extra={"R-T-1B": "L-T-01"}, nomes=("R-T-3", "R-T-1", "R-T-1B"))
    assert conferir_leituras(m.acervo) == []
    editar(m.acervo / "laudos" / m.sha["L-T-01"] / "leituras.json", "1.paginas.0.itens.0.exame_id", "inventado")
    problemas = conferir_leituras(m.acervo)
    assert problemas and all("R-T-1B" in p for p in problemas) and any("exame_id" in p for p in problemas)


# Linha de comando: ia.leitura entra por sys.modules falso; nenhum teste lê poc/.

def modulos_falsos_da_leitura(monkeypatch, m):
    leitura = types.ModuleType("ia.leitura")
    leitura.VERSAO = "0.1.0"
    regras = types.ModuleType("ia.leitura.regras")
    regras.VERSAO_REGRAS = "2"
    regras.carregar = lambda: m.catalogo
    pos_modelo = types.ModuleType("ia.leitura.pos_modelo")
    pos_modelo.montar_pagina = m.montar_pagina
    pos_modelo.conferir_documento = m.conferir_documento
    for nome, modulo in (("ia.leitura", leitura), ("ia.leitura.regras", regras), ("ia.leitura.pos_modelo", pos_modelo)):
        monkeypatch.setitem(sys.modules, nome, modulo)


def argumentos(m) -> list[str]:
    return ["leituras", "--rodadas", str(m.rodadas), "--lotes", str(m.lotes), "--laudos", str(m.laudos),
            "--acervo", str(m.acervo)]


# A linha de comando usa RODADAS: as três do pedido 3 gravam d1 e as três do pedido 1 gravam d2.
RODADAS_COM_OS_NOMES_DE_VERDADE = {**dict.fromkeys(RODADAS[:3], "L-T-04"), **dict.fromkeys(RODADAS[3:], "L-T-01")}


def test_principal_leituras(tmp_path, monkeypatch, capsys):
    import ia.comum.ficticios as ficticios
    m = preparar_montagem(tmp_path, rodadas_extra=RODADAS_COM_OS_NOMES_DE_VERDADE)
    modulos_falsos_da_leitura(monkeypatch, m)
    monkeypatch.setattr(ficticios, "_lista", lambda: frozenset(m.sha.values()))
    assert principal(argumentos(m)) == 0
    saida = capsys.readouterr().out
    assert "LEITURAS: 2 laudos, 6 leituras, 3 páginas" in saida
    assert [l["rodada"] for l in ler(m.acervo / "laudos" / m.sha["L-T-01"] / "leituras.json")] == list(RODADAS[3:])
    assert ler(m.acervo / "indice.json")["versao"]["pedido"] == "3"
    assert conferir_leituras(m.acervo) == []


def test_principal_usa_a_trava_de_verdade(tmp_path, monkeypatch, capsys):
    """Sem os SHA-256 fictícios na lista, a linha de comando recusa e não grava: não há como desligar a trava."""
    import ia.comum.ficticios as ficticios
    m = preparar_montagem(tmp_path, rodadas_extra=RODADAS_COM_OS_NOMES_DE_VERDADE)
    modulos_falsos_da_leitura(monkeypatch, m)
    monkeypatch.setattr(ficticios, "_lista", lambda: frozenset({hashlib.sha256(b"outro").hexdigest()}))
    assert principal(argumentos(m)) == 1
    erro = capsys.readouterr().err
    assert "lista de fictícios" in erro and "nada foi gravado" in erro
    assert nada_gravado(m)


def test_principal_com_problema_na_conferencia(tmp_path, monkeypatch, capsys):
    import ia.comum.ficticios as ficticios
    m = preparar_montagem(tmp_path, rodadas_extra=RODADAS_COM_OS_NOMES_DE_VERDADE,
                          item={"situacao": "aceitar", "valor_padrao": None})
    modulos_falsos_da_leitura(monkeypatch, m)
    monkeypatch.setattr(ficticios, "_lista", lambda: frozenset(m.sha.values()))
    assert principal(argumentos(m)) == 1
    saida = capsys.readouterr()
    assert "LEITURAS: 2 laudos, 6 leituras, 3 páginas" in saida.out and m.sha["L-T-04"] in saida.err


def test_principal_sem_a_leitura(tmp_path, monkeypatch, capsys):
    """ia.leitura que não carrega (por exemplo, arquivo congelado violado): mensagem e saída 2, nada gravado."""
    m = preparar_montagem(tmp_path, rodadas_extra=RODADAS_COM_OS_NOMES_DE_VERDADE)
    regras = types.ModuleType("ia.leitura.regras")

    def carregar():
        raise RuntimeError("arquivo congelado violado")

    regras.carregar, regras.VERSAO_REGRAS = carregar, "2"
    monkeypatch.setitem(sys.modules, "ia.leitura", types.ModuleType("ia.leitura"))
    monkeypatch.setitem(sys.modules, "ia.leitura.regras", regras)
    monkeypatch.setitem(sys.modules, "ia.leitura.pos_modelo", types.ModuleType("ia.leitura.pos_modelo"))
    assert principal(argumentos(m)) == 2
    assert "ia.leitura" in capsys.readouterr().err and nada_gravado(m)


def test_principal_sem_subcomando_ou_com_pasta_faltando(capsys):
    with pytest.raises(SystemExit) as e:
        principal([])
    assert e.value.code == 2
    with pytest.raises(SystemExit):
        principal(["leituras", "--rodadas", "x"])
