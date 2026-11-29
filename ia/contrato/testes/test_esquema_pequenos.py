"""Constantes do contrato, formatos e os validadores pequenos (/versao, /catalogo e /saude)."""
import pytest
from ia.contrato import esquema
from ia.contrato.esquema import ContratoInvalido, validar_catalogo, validar_saude, validar_versao
from ia.contrato.testes.ajuda import exemplo, por, rejeita, tirar


def test_valores_da_secao_8_4():
    assert esquema.ESTADOS_DOCUMENTO == ("recebido", "abrindo", "aguardando_leitura", "lendo", "pronto", "recusado")
    assert esquema.ESTADOS_PAGINA == ("aguardando", "lendo", "pronta", "falhou")
    assert esquema.SITUACOES == ("aceitar", "confirmar")
    assert esquema.RECUSAS == ("grande_demais", "tipo_nao_aceito", "fora_da_lista_de_ficticios", "limite_diario",
                               "senha_de_abertura", "paginas_demais", "pagina_grande_demais", "nao_abriu",
                               "tempo_esgotado", "memoria_esgotada")
    assert esquema.RECUSAS_ANTES_DA_CAIXA == ("grande_demais", "tipo_nao_aceito", "fora_da_lista_de_ficticios", "limite_diario")
    assert esquema.MOTIVOS_ITEM == ("nome_nao_reconhecido", "nome_ambiguo", "valor_nao_numerico", "unidade_incompativel",
                                    "fora_da_faixa_plausivel", "titulo_de_secao_com_valor", "valor_sem_nome",
                                    "exame_sem_valor", "pagina_suspeita", "sem_unidade_para_converter", "valor_com_sinal")
    assert esquema.MOTIVOS_DATA == ("sem_data_de_coleta", "data_invalida", "data_diferente_entre_paginas",
                                    "coleta_depois_da_liberacao", "coleta_longe_da_liberacao")
    assert esquema.CHAVES_DA_VERSAO == ("modulo", "leitura", "imagem_da_caixa", "isolamento", "modelo", "pedido", "regras", "catalogo")
    assert (esquema.LIMITE_DE_BYTES, esquema.LIMITE_DE_PAGINAS) == (52_428_800, 100)
    assert (esquema.COTA_DE_ENVIOS_POR_DIA, esquema.COTA_DE_PAGINAS_POR_DIA) == (50, 300)
    assert esquema.ISOLAMENTO == "microvm"


def test_formatos():
    assert esquema.codigo_valido("x" * 32) and esquema.codigo_valido("A9_.+/=-" * 32)
    assert not any(map(esquema.codigo_valido, ["x" * 31, "x" * 257, "x" * 31 + " ", "x" * 32 + "\n"]))
    assert esquema.conta_valida("0f3c9a52-7b1e_x") and not any(map(esquema.conta_valida, ["", "a b", "x" * 129, "a\n"]))
    assert esquema.protocolo_valido("0f3c9a52-7b1e-4c1d-9a55-2f6d1c0e8b11")
    assert not esquema.protocolo_valido("0F3C9A52-7B1E-4C1D-9A55-2F6D1C0E8B11")
    assert not esquema.protocolo_valido("0f3c9a52-7b1e-4c1d-9a55-2f6d1c0e8b11\n")


def test_exemplos_aceitos():
    validar_versao(exemplo("versao.json")); validar_catalogo(exemplo("catalogo.json")); validar_saude(exemplo("saude.json"))


@pytest.mark.parametrize("nome, validar, campo", [
    ("versao.json", validar_versao, "novo"), ("catalogo.json", validar_catalogo, "exames.0.novo"),
    ("saude.json", validar_saude, "novo")])
def test_campo_desconhecido_e_tolerado(nome, validar, campo):
    obj = exemplo(nome); por(campo, {"qualquer": 1})(obj); validar(obj)


def test_servidor_do_modelo_e_opcional():
    obj = exemplo("versao.json"); tirar("servidor_do_modelo")(obj); validar_versao(obj)


def test_lista_completa_de_erros():
    with pytest.raises(ContratoInvalido) as e:
        validar_versao({"isolamento": "conteiner"})
    assert len(e.value.erros) == 8  # sete chaves ausentes e o isolamento errado


@pytest.mark.parametrize("validar", [validar_versao, validar_catalogo, validar_saude])
def test_raiz_que_nao_e_objeto(validar):
    rejeita(validar, [], [], "(raiz): não é objeto")


# O terceiro valor é o erro inteiro (rejeita compara o erro, não só o caminho).
@pytest.mark.parametrize("mudar, erro", [
    (tirar("modulo"), "modulo: ausente"), (por("pedido", 3), "pedido: não é texto"),
    (por("isolamento", "conteiner"), "isolamento: diferente de microvm"),
    (por("servidor_do_modelo", 0), "servidor_do_modelo: não é texto")])
def test_versao_rejeita(mudar, erro):
    rejeita(validar_versao, "versao.json", mudar, erro)


@pytest.mark.parametrize("mudar, erro", [
    (tirar("versao"), "versao: ausente"), (por("exames", []), "exames: lista vazia"),
    (por("exames.1.id", "hemoglobina"), "exames[1].id: repetido"),
    (por("exames.0.grupo", "inexistente"), "exames[0].grupo: não está em grupos"),
    (por("exames.0.casas_decimais", -1), "exames[0].casas_decimais: fora de 0 a 6"),
    (por("exames.0.casas_decimais", True), "exames[0].casas_decimais: não é inteiro"),
    (por("exames.0.faixa_plausivel_crianca", {"min": 9, "max": 16}),
     "exames[0].faixa_plausivel_crianca: proibido no catálogo (a faixa nunca é devolvida)"),
    (por("exames.0.referencias", []), "exames[0].referencias: proibido no catálogo (a faixa nunca é devolvida)"),
    (tirar("exames.0.unidade_padrao"), "exames[0].unidade_padrao: ausente"),
    (por("grupos.hematologia", 1), "grupos.hematologia: não é texto")])
def test_catalogo_rejeita(mudar, erro):
    rejeita(validar_catalogo, "catalogo.json", mudar, erro)


@pytest.mark.parametrize("mudar, erro", [
    (tirar("caixa"), "caixa: ausente"), (por("leitura", "sim"), "leitura: não é booleano"),
    (por("modelo_carregado", 1), "modelo_carregado: não é booleano"),
    ([por("leitura", False), por("modelo_carregado", True)], "modelo_carregado: verdadeiro com a leitura fora do ar")])
def test_saude_rejeita(mudar, erro):
    rejeita(validar_saude, "saude.json", mudar, erro)
