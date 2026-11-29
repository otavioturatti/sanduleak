"""validar_consulta e a conferência contra o catálogo (seções 8.3 e 8.4 do desenho).

R13, decisão do coordenador: documento.data_coleta só aparece com o documento pronto,
porque a conferência das datas cruza todas as páginas. Por isso consulta_lendo.json é
o primeiro bloco da seção 8.3 sem data_coleta, e as recusas sobre data_coleta partem
de pronto. Cada recusa diz o erro inteiro esperado ("<caminho>: <mensagem>").
"""
import pytest
from ia.contrato.esquema import (ESTADOS_DOCUMENTO, RECUSAS, RECUSAS_ANTES_DA_CAIXA, ContratoInvalido,
                                 conferir_contra_catalogo, validar_consulta)
from ia.contrato.testes.ajuda import DATA_COLETA_DA_SECAO_8_3, consulta_em, exemplo, por, rejeita, tirar


def erros_de(consulta) -> list[str]:
    with pytest.raises(ContratoInvalido) as recusa:
        validar_consulta(consulta)
    return recusa.value.erros


@pytest.mark.parametrize("estado", ESTADOS_DOCUMENTO)
def test_aceita_cada_estado(estado):
    validar_consulta(consulta_em(estado))


def test_aceita_os_exemplos_da_secao_8_3():  # o de lendo, sem data_coleta (R13)
    validar_consulta(exemplo("consulta_lendo.json")); validar_consulta(exemplo("consulta_recusada.json"))


@pytest.mark.parametrize("base, campo", [
    ("lendo", "novo"), ("lendo", "versoes.novo"), ("lendo", "documento.novo"),
    ("pronto", "documento.data_coleta.ajustes"),  # R13: data_coleta só existe em pronto
    ("lendo", "paginas.0.novo"), ("lendo", "paginas.0.descartados"), ("lendo", "paginas.0.itens.0.novo"),
    ("lendo", "paginas.0.itens.0.impresso.novo"), ("lendo", "simulado")])
def test_tolera_campo_desconhecido(base, campo):
    c = consulta_em(base); por(campo, {"x": 1})(c); validar_consulta(c)


def test_lendo_sem_cabecalho_tambem_e_aceito():  # R13: em lendo, laboratorio, paciente e data_liberacao são opcionais
    c = consulta_em("lendo")
    for k in ("laboratorio", "paciente", "data_liberacao"):
        tirar(f"documento.{k}")(c)
    validar_consulta(c)


def test_pronto_com_todas_as_paginas_falhas():
    c = consulta_em("pronto")
    por("paginas.0.estado", "falhou")(c); por("paginas.0.itens", [])(c)
    por("documento.data_coleta", {"valor": None, "situacao": "confirmar", "motivos": ["sem_data_de_coleta"]})(c)
    validar_consulta(c)


REJEITADAS = [
    ("lendo", tirar("protocolo"), "protocolo: ausente"),
    ("lendo", por("protocolo", "123"), "protocolo: não é UUID 4 em minúsculas"),
    ("lendo", por("estado", "falhou"), "estado: fora da lista"),
    ("lendo", tirar("versoes.modulo"), "versoes.modulo: ausente"),
    ("lendo", por("versoes.isolamento", "conteiner"), "versoes.isolamento: diferente de microvm"),
    ("lendo", tirar("versoes.pedido"), "versoes.pedido: ausente"),
    ("aguardando_leitura", tirar("versoes.imagem_da_caixa"), "versoes.imagem_da_caixa: ausente"),
    ("lendo", por("recusa", "tempo_esgotado"), "recusa: proibida em documento lendo"),
    ("recusado", por("recusa", "virus"), "recusa: fora da lista"),
    ("recusado", tirar("recusa"), "recusa: ausente"),
    ("recusado", por("paginas", []), "paginas: proibido em documento recusado"),
    ("recebido", por("documento", {"paginas": 1}), "documento: proibido em documento recebido"),
    ("lendo", tirar("documento"), "documento: ausente"),
    ("lendo", por("documento.paginas", 3), "paginas: há 2 páginas e documento.paginas diz 3"),
    ("lendo", por("documento.paginas", 0), "documento.paginas: fora de 1 a 100"),
    ("lendo", por("documento.copia_limpa", "/copia.pdf"),
     "documento.copia_limpa: não é o caminho da cópia limpa deste protocolo"),
    # R13: as quatro seguintes partem de pronto, porque em lendo não há data_coleta.
    ("pronto", por("documento.data_coleta.situacao", "talvez"), "documento.data_coleta.situacao: fora da lista"),
    ("pronto", [por("documento.data_coleta.situacao", "confirmar"), por("documento.data_coleta.motivos", ["nome_ambiguo"])],
     "documento.data_coleta.motivos[0]: fora da lista"),
    ("pronto", por("documento.data_coleta.motivos", ["sem_data_de_coleta"]),
     "documento.data_coleta.motivos: não vazio em data aceitar"),
    ("pronto", por("documento.data_coleta.valor", "14/03/2026"),
     "documento.data_coleta.valor: não é data AAAA-MM-DD nem nulo"),
    # R13: data_coleta antes de pronto é recusada; a primeira é o bloco da seção 8.3 como está no desenho.
    ("lendo", por("documento.data_coleta", DATA_COLETA_DA_SECAO_8_3),
     "documento.data_coleta: proibido em lendo (a data da coleta só fecha com todas as páginas terminadas)"),
    ("aguardando_leitura", por("documento.data_coleta", DATA_COLETA_DA_SECAO_8_3),
     "documento.data_coleta: proibido em aguardando_leitura (nada foi lido)"),
    ("lendo", por("documento.data_liberacao", "2026-02-30"), "documento.data_liberacao: não é data AAAA-MM-DD nem nulo"),
    ("aguardando_leitura", por("documento.laboratorio", "Laboratório Aurora"),
     "documento.laboratorio: proibido em aguardando_leitura (nada foi lido)"),
    ("pronto", tirar("documento.data_coleta"), "documento.data_coleta: ausente"),
    ("lendo", por("paginas.0.numero", 2), "paginas[0].numero: fora de sequência (esperado 1)"),
    ("lendo", por("paginas.1.estado", "pronto"), "paginas[1].estado: fora da lista"),
    ("lendo", por("paginas.0.imagem", "/leituras/outro/paginas/1.png"),
     "paginas[0].imagem: não é o caminho da imagem desta página"),
    ("lendo", tirar("paginas.0.endireitada"), "paginas[0].endireitada: ausente"),
    ("lendo", por("paginas.1.itens", [{}]), "paginas[1].itens: não vazio em página lendo (itens só em página pronta)"),
    ("lendo", tirar("paginas.0.itens.0.valor_padrao"), "paginas[0].itens[0].valor_padrao: ausente"),
    ("lendo", por("paginas.0.itens.0.unidade_padrao", None),
     "paginas[0].itens[0]: valor_padrao e unidade_padrao vêm os dois preenchidos ou os dois nulos"),
    ("lendo", por("paginas.0.itens.0.exame_id", None), "paginas[0].itens[0].exame_id: nulo em item aceitar"),
    ("lendo", por("paginas.0.itens.0.motivos", ["pagina_suspeita"]), "paginas[0].itens[0].motivos: não vazio em item aceitar"),
    ("lendo", por("paginas.0.itens.1.motivos", []), "paginas[0].itens[1].motivos: vazio em item confirmar"),
    ("lendo", por("paginas.0.itens.1.motivos", ["sem_data_de_coleta"]), "paginas[0].itens[1].motivos[0]: fora da lista"),
    ("lendo", por("paginas.0.itens.0.situacao", "descartar"), "paginas[0].itens[0].situacao: fora da lista"),
    ("lendo", por("paginas.0.itens.0.valor", True), "paginas[0].itens[0].valor: não é número nem nulo"),
    ("lendo", por("paginas.0.itens.0.valor", "13,2"), "paginas[0].itens[0].valor: não é número nem nulo"),
    ("lendo", por("paginas.0.itens.1.valor_padrao", 31),
     "paginas[0].itens[1]: valor_padrao e unidade_padrao vêm os dois preenchidos ou os dois nulos"),
    ("lendo", tirar("paginas.0.itens.0.impresso.referencia"), "paginas[0].itens[0].impresso.referencia: ausente"),
    ("lendo", por("paginas.0.itens.1.ordem", 1), "paginas[0].itens[1].ordem: não é crescente"),
    ("lendo", por("paginas.0.itens.0.ordem", 0), "paginas[0].itens[0].ordem: menor que 1"),
    ("lendo", por("paginas.0.itens.0.ajustes", [1]), "paginas[0].itens[0].ajustes[0]: não é texto"),
    ("lendo", por("estado", "pronto"), "estado: pronto com página por terminar"),
    # R25: "lendo sem nenhuma página por terminar" deixou de ser recusa (ver os testes da R25 abaixo).
    ("aguardando_leitura", por("paginas.0.estado", "lendo"), "estado: aguardando_leitura com página fora de aguardando"),
]


@pytest.mark.parametrize("base, mudar, erro", REJEITADAS)
def test_rejeita(base, mudar, erro):
    rejeita(validar_consulta, consulta_em(base), mudar, erro)


def test_raiz_que_nao_e_objeto():
    rejeita(validar_consulta, [], [], "(raiz): não é objeto")


def test_contra_catalogo_aceita_o_exemplo():
    assert conferir_contra_catalogo(exemplo("consulta_lendo.json"), exemplo("catalogo.json")) == []


@pytest.mark.parametrize("mudar, erro", [
    (por("paginas.0.itens.0.exame_id", "inexistente"), "paginas[0].itens[0].exame_id: não está no catálogo"),
    (por("paginas.0.itens.0.unidade_padrao", "g/L"),
     "paginas[0].itens[0].unidade_padrao: diferente da unidade padrão do exame no catálogo"),
    (por("versoes.catalogo", "9.9.9"), "versoes.catalogo: diferente da versão do catálogo")])
def test_contra_catalogo_acusa(mudar, erro):
    c = exemplo("consulta_lendo.json"); mudar(c)
    assert conferir_contra_catalogo(c, exemplo("catalogo.json")) == [erro]


# Ajustes pedidos na revisão da Tarefa 2.

AJUSTES_DA_REVISAO = [
    # (1) item aceitar: exame_id e unidade_padrao em texto não vazio.
    ("pronto", por("paginas.0.itens.0.exame_id", ""), "paginas[0].itens[0].exame_id: vazio em item aceitar"),
    ("pronto", por("paginas.0.itens.0.unidade_padrao", ""), "paginas[0].itens[0].unidade_padrao: vazio em item aceitar"),
    # (2) recusa depois da abertura traz as versões da caixa, como o exemplo da seção 8.3.
    ("recusado", tirar("versoes.imagem_da_caixa"), "versoes.imagem_da_caixa: ausente"),
    ("recusado", tirar("versoes.isolamento"), "versoes.isolamento: ausente"),
    # (3) sem data de coleta ou data inválida: o valor é nulo (é o que poc/testes/conferir_datas.py produz).
    ("pronto", por("documento.data_coleta", {"valor": "2026-03-14", "situacao": "confirmar", "motivos": ["sem_data_de_coleta"]}),
     "documento.data_coleta.valor: preenchido com o motivo sem_data_de_coleta"),
    ("pronto", por("documento.data_coleta", {"valor": "2026-03-14", "situacao": "confirmar", "motivos": ["data_invalida"]}),
     "documento.data_coleta.valor: preenchido com o motivo data_invalida"),
    ("pronto", por("documento.data_coleta", {"valor": "2026-03-14", "situacao": "confirmar",
                                             "motivos": ["data_diferente_entre_paginas", "data_invalida"]}),
     "documento.data_coleta.valor: preenchido com o motivo data_invalida"),
]


@pytest.mark.parametrize("base, mudar, erro", AJUSTES_DA_REVISAO)
def test_rejeita_ajustes_da_revisao(base, mudar, erro):
    rejeita(validar_consulta, consulta_em(base), mudar, erro)


# (4) testes diretos: a lista inteira de erros.
def test_item_aceitar_com_valor_nulo():
    c = consulta_em("pronto"); por("paginas.0.itens.0.valor", None)(c)
    assert erros_de(c) == ["paginas[0].itens[0].valor: nulo em item aceitar"]


def test_item_aceitar_com_os_dois_padroes_nulos():
    c = consulta_em("pronto"); por("paginas.0.itens.0.valor_padrao", None)(c); por("paginas.0.itens.0.unidade_padrao", None)(c)
    assert sorted(erros_de(c)) == ["paginas[0].itens[0].unidade_padrao: nulo em item aceitar",
                                   "paginas[0].itens[0].valor_padrao: nulo em item aceitar"]


@pytest.mark.parametrize("recusa", RECUSAS)
def test_versoes_da_caixa_na_recusa(recusa):
    c = consulta_em("recusado"); por("recusa", recusa)(c)
    validar_consulta(c)  # com as versões da caixa, toda recusa passa
    tirar("versoes.imagem_da_caixa")(c); tirar("versoes.isolamento")(c)
    if recusa in RECUSAS_ANTES_DA_CAIXA:
        validar_consulta(c)  # antes da caixa, basta versoes.modulo
    else:
        assert sorted(erros_de(c)) == ["versoes.imagem_da_caixa: ausente", "versoes.isolamento: ausente"]


@pytest.mark.parametrize("valor, motivo", [
    (None, "sem_data_de_coleta"), (None, "data_invalida"),  # os dois jeitos sem data de conferir_datas
    ("2026-03-14", "data_diferente_entre_paginas"), ("2026-03-14", "coleta_depois_da_liberacao"),
    ("2026-03-14", "coleta_longe_da_liberacao")])
def test_data_coleta_confirmar_como_conferir_datas_produz(valor, motivo):
    c = consulta_em("pronto")
    por("documento.data_coleta", {"valor": valor, "situacao": "confirmar", "motivos": [motivo]})(c)
    validar_consulta(c)


# R25, decisão do coordenador: entre a última página lida e o pronto, a conferência das datas
# do documento ainda roda. Nessa janela o estado é lendo com todas as páginas terminadas, e
# ainda sem data_coleta (R13).

def lendo_com_paginas(estado_1: str, estado_2: str) -> dict:
    c = consulta_em("lendo")
    por("paginas.0.estado", estado_1)(c); por("paginas.1.estado", estado_2)(c)
    if estado_1 != "pronta":
        por("paginas.0.itens", [])(c)
    return c


@pytest.mark.parametrize("estado_1, estado_2", [
    ("pronta", "aguardando"), ("pronta", "lendo"),  # página em andamento: continua valendo
    ("pronta", "pronta"), ("pronta", "falhou"), ("falhou", "falhou")])  # todas terminadas: a janela da R25
def test_lendo_aceita_paginas_em_andamento_ou_todas_terminadas(estado_1, estado_2):
    validar_consulta(lendo_com_paginas(estado_1, estado_2))


def test_lendo_com_todas_terminadas_continua_sem_data_coleta():
    c = lendo_com_paginas("pronta", "pronta"); por("documento.data_coleta", DATA_COLETA_DA_SECAO_8_3)(c)
    assert erros_de(c) == [
        "documento.data_coleta: proibido em lendo (a data da coleta só fecha com todas as páginas terminadas)"]


def test_pronto_continua_exigindo_data_coleta():
    c = lendo_com_paginas("pronta", "falhou"); por("estado", "pronto")(c)
    assert erros_de(c) == ["documento.data_coleta: ausente"]
    por("documento.data_coleta", DATA_COLETA_DA_SECAO_8_3)(c)
    validar_consulta(c)


# Além da tarefa: fixam escolhas que os testes acima não deixam óbvias.

ALEM_DA_TAREFA = [
    # Data: só AAAA-MM-DD. No Python 3.11 ou mais novo, date.fromisoformat aceita também a semana ISO e a forma compacta.
    ("lendo", por("documento.data_liberacao", "2026-W11-6"), "documento.data_liberacao: não é data AAAA-MM-DD nem nulo"),
    ("lendo", por("documento.data_liberacao", "20260314"), "documento.data_liberacao: não é data AAAA-MM-DD nem nulo"),
    ("pronto", por("documento.data_coleta.valor", None), "documento.data_coleta.valor: nulo em data aceitar"),
    ("pronto", tirar("documento.laboratorio"), "documento.laboratorio: ausente"),  # cabeçalho obrigatório em pronto
    ("pronto", por("documento.paciente", 7), "documento.paciente: não é texto nem nulo"),
    # Número: nunca NaN nem infinito (o JSON da aplicação não os representa).
    ("lendo", por("paginas.0.itens.0.valor", float("nan")), "paginas[0].itens[0].valor: não é número nem nulo"),
    ("lendo", por("paginas.0.itens.0.valor_padrao", float("inf")), "paginas[0].itens[0].valor_padrao: não é número nem nulo"),
    ("lendo", por("paginas.0.itens.1.motivos", ["nome_nao_reconhecido", "nome_nao_reconhecido"]),
     "paginas[0].itens[1].motivos[1]: repetido"),
    ("pronto", por("paginas.1.itens", [{}]), "paginas[1].itens: não vazio em página falhou (itens só em página pronta)"),
]


@pytest.mark.parametrize("base, mudar, erro", ALEM_DA_TAREFA)
def test_rejeita_alem_da_tarefa(base, mudar, erro):
    rejeita(validar_consulta, consulta_em(base), mudar, erro)


def test_contra_catalogo_unidade_padrao_sem_exame():
    c = exemplo("consulta_lendo.json")
    por("paginas.0.itens.1.valor_padrao", 31)(c); por("paginas.0.itens.1.unidade_padrao", "U/L")(c)
    assert conferir_contra_catalogo(c, exemplo("catalogo.json")) == ["paginas[0].itens[1].unidade_padrao: preenchida sem exame_id"]


def test_contra_catalogo_nao_quebra_com_consulta_torta():
    torta = {"versoes": [], "paginas": [None, {"itens": "x"}, {"itens": [None, {"exame_id": {}}, {"unidade_padrao": 3}]}]}
    assert conferir_contra_catalogo(torta, exemplo("catalogo.json")) == [
        "paginas[2].itens[1].exame_id: não está no catálogo", "paginas[2].itens[2].unidade_padrao: preenchida sem exame_id"]
