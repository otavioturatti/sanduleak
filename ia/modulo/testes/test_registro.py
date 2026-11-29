"""Registros do módulo: uma linha JSON por evento, só com o que está na lista branca.

Nome de paciente, valor de exame, texto lido, nome de arquivo, chave de conta e código nunca passam.
"""
from __future__ import annotations

import json
import sys
import threading

import pytest

from ia.contrato.esquema import ESTADOS_DOCUMENTO, ESTADOS_PAGINA, RECUSAS
from ia.modulo import registro

P = "0f3c9a52-7b1e-4c1d-9a55-2f6d1c0e8b11"

# Tipos do diário de eventos (Tarefa 4 do plano do módulo).
TIPOS_DO_DIARIO = ("recebido", "abrindo", "queda_da_caixa", "aberto", "pagina_enviada", "pagina_lida",
                   "documento_conferido", "pronto", "recusado")


def test_registro_nao_deixa_passar_conteudo():
    t = registro.linha({"evento": "pagina_lida", "protocolo": P, "paciente": "Zyxw", "motivo": "Zyxw",
                        "valor": "987,654", "paginas": "3", "conta": "c-123"})
    assert "Zyxw" not in t and "987" not in t and "c-123" not in t and json.loads(t) == {"evento": "pagina_lida", "protocolo": P}


def test_vocabularios():
    assert set(TIPOS_DO_DIARIO) <= registro.EVENTOS
    assert isinstance(registro.EVENTOS, frozenset) and isinstance(registro.MOTIVOS_INTERNOS, frozenset)
    assert registro.MOTIVOS_INTERNOS == frozenset({
        "caixa_desligada", "caixa_cheia", "codigo_recusado_pela_caixa", "queda_da_caixa", "isolamento_inesperado",
        "cabecalho_da_caixa_invalido", "quadros_nao_conferem", "leitura_desligada", "modelo_fora_do_ar",
        "leitura_ocupada", "codigo_recusado_pela_leitura", "quadro_recusado_pela_leitura",
        "resposta_fora_do_esquema", "falha_de_transporte", "consulta_fora_do_contrato", "catalogo_fora_do_contrato",
        # Tarefa 9: erros do próprio módulo (clientes.ErroDoModulo), a lista de fictícios ilegível, e os
        # motivos internos do comandante.
        "conexao_local", "pedido_invalido", "lista_de_ficticios", "quadro_invalido", "imagens_grandes_demais",
        "guarda_falhou", "diario_invalido", "erro_inesperado"})
    assert registro.ROTAS == ("POST /leituras", "GET /leituras/{protocolo}", "GET /leituras/{protocolo}/paginas/{n}.png",
                              "GET /leituras/{protocolo}/copia-limpa.pdf", "GET /catalogo", "GET /versao", "GET /saude")
    assert registro.ROTA_OUTRA == "outra"
    for nome in registro.EVENTOS | registro.MOTIVOS_INTERNOS:
        assert nome.isascii() and nome == nome.lower() and " " not in nome


def test_cada_chave_da_lista_branca_passa():
    completo = {"evento": "pagina_lida", "protocolo": P, "rota": "GET /leituras/{protocolo}", "status": 200,
                "estado": "pronta", "recusa": "nao_abriu", "motivo": "resposta_fora_do_esquema",
                "campo": "itens[3].valor_padrao", "pagina": 1, "paginas": 3, "bytes": 1024, "tentativa": 2,
                "itens": 5, "aceitar": 3, "confirmar": 1, "descartados": 1, "quedas": 0, "ms": 12.5,
                "disponivel": False}
    assert json.loads(registro.linha(completo)) == completo
    assert json.loads(registro.linha({"rota": "outra", "ms": 7})) == {"rota": "outra", "ms": 7}


@pytest.mark.parametrize("estado", ESTADOS_DOCUMENTO + ESTADOS_PAGINA)
def test_estados_do_contrato(estado):
    assert json.loads(registro.linha({"estado": estado})) == {"estado": estado}


@pytest.mark.parametrize("recusa", RECUSAS)
def test_recusas_do_contrato(recusa):
    assert json.loads(registro.linha({"recusa": recusa})) == {"recusa": recusa}


@pytest.mark.parametrize("rota", ["POST /leituras", "GET /leituras/{protocolo}", "GET /leituras/{protocolo}/paginas/{n}.png",
                                  "GET /leituras/{protocolo}/copia-limpa.pdf", "GET /catalogo", "GET /versao",
                                  "GET /saude", "outra"])
def test_rotas_aceitas(rota):
    assert json.loads(registro.linha({"rota": rota})) == {"rota": rota}


@pytest.mark.parametrize("chave, valor", [
    ("evento", "inventado"), ("evento", "Zyxw"), ("evento", 1), ("evento", None),
    ("protocolo", P.upper()), ("protocolo", "x"), ("protocolo", P + "\n"), ("protocolo", P[:-1] + "Z"),
    ("protocolo", "0f3c9a52-7b1e-1c1d-9a55-2f6d1c0e8b11"),
    ("rota", "/leituras"), ("rota", "GET /leituras/" + P), ("rota", "GET /_simulador/situacao"), ("rota", "OUTRA"),
    ("status", "200"), ("status", True), ("status", 200.0), ("status", 99), ("status", 600), ("status", None),
    ("estado", "pensando"), ("estado", "Zyxw"), ("estado", ["pronto"]),
    ("recusa", "inventada"), ("recusa", "caixa_cheia"),
    ("motivo", "Zyxw"), ("motivo", "nao_abriu"), ("motivo", "resposta_fora_do_esquema "),
    ("campo", "Zyxw"), ("campo", "a" * 65), ("campo", ""), ("campo", "itens[0]\n"), ("campo", "valor 987"),
    ("campo", "itens[0].valor:987"), ("campo", ["itens"]), ("campo", "paciente" + chr(0x00e7)),
    ("pagina", True), ("pagina", "1"), ("pagina", 1.0), ("pagina", -1), ("pagina", None),
    ("paginas", "3"), ("bytes", 2.5), ("bytes", 2**63), ("ms", 2**63), ("tentativa", False),
    ("itens", {"n": 1}), ("aceitar", -3),
    ("confirmar", "1"), ("descartados", [1]), ("quedas", True),
    ("ms", "12"), ("ms", True), ("ms", float("nan")), ("ms", float("inf")), ("ms", -1.0), ("ms", None),
    ("disponivel", 1), ("disponivel", "sim"), ("disponivel", None),
    ("paciente", "Zyxw"), ("valor", "987,654"), ("conta", "c-123"), ("nome", "laudo-Zyxw.pdf"),
    ("nome_original", "originais/abc"), ("codigo", "x" * 40), ("sha256", "a" * 64), ("texto", "Zyxw"),
    ("Evento", "aberto"), ("detalhe", "Zyxw"),
])
def test_valor_fora_do_tipo_ou_do_vocabulario_some(chave, valor):
    evento = {"evento": "aberto", "protocolo": P}
    esperado = {k: v for k, v in evento.items() if k != chave}
    evento[chave] = valor
    assert json.loads(registro.linha(evento)) == esperado


def test_campo_da_raiz():
    # O esquema fechado da leitura (Tarefa 6) recusa na raiz com o campo "(raiz)", como o contrato.
    assert json.loads(registro.linha({"motivo": "resposta_fora_do_esquema", "campo": "(raiz)"})) == {
        "motivo": "resposta_fora_do_esquema", "campo": "(raiz)"}


@pytest.mark.parametrize("campo", ["(raiz)\n", "(raiz).itens", "itens(raiz)", "(Zyxw)", "(raiz", "raiz)", "()",
                                   " (raiz)", "(raiz) ", "(RAIZ)", "itens[0](x)"])
def test_parenteses_so_na_raiz_exata(campo):
    assert json.loads(registro.linha({"campo": campo})) == {}


# Caminhos que o esquema da leitura (ia/modulo/esquema_leitura.py) põe em ForaDoEsquema.campo.
CAMPOS_DO_ESQUEMA = [
    "(raiz)", "estado", "endireitada", "cabecalho", "cabecalho.laboratorio", "cabecalho.paciente",
    "cabecalho.data_coleta", "cabecalho.data_liberacao", "itens", "itens[0]", "itens[499].ordem",
    "itens[2].impresso", "itens[2].exame_id", "itens[2].valor", "itens[2].unidade", "itens[2].valor_padrao",
    "itens[2].unidade_padrao", "itens[2].situacao", "itens[2].motivos", "itens[2].ajustes", "descartados",
    "descartados[0]", "descartados[0].ordem", "descartados[0].impresso", "descartados[0].motivos", "tempos",
    "tempos.total_s", "tempos.primeiro_token_s", "tempos.raciocinio_caracteres", "tempos.imagem_bytes", "versoes",
    "versoes.leitura", "versoes.servidor_do_modelo", "versoes.endireitar", "laboratorio", "paciente",
    "data_coleta", "data_coleta.valor", "data_coleta.situacao", "data_coleta.motivos", "data_coleta.ajustes",
    "data_liberacao",
]


@pytest.mark.parametrize("campo", CAMPOS_DO_ESQUEMA)
def test_campo_do_esquema_passa(campo):
    assert json.loads(registro.linha({"evento": "leitura_falhou", "campo": campo})) == {
        "evento": "leitura_falhou", "campo": campo}


def test_campo_cobre_as_chaves_publicas_do_esquema_da_leitura():
    from ia.modulo import esquema_leitura  # só as quatro tuplas públicas da Tarefa 6

    for nome in ("CHAVES_DA_PAGINA", "CHAVES_DO_ITEM", "CHAVES_DE_TEMPOS", "CHAVES_DE_VERSOES"):
        for chave in getattr(esquema_leitura, nome):
            assert json.loads(registro.linha({"campo": f"itens[0].{chave}"})) == {"campo": f"itens[0].{chave}"}, chave


@pytest.mark.parametrize("campo", [
    "zyxw", "paciente.zyxw", "itens[0].zyxw", "zyxw[0]", "zyxw.valor", "itens[0]zyxw", "hemoglobina",
    "itens[a]", "itens[01]", "itens[-1]", "itens[]", "itens[0]]", "itens[[0]", "itens[1234567]",
    "(raiz).itens", "(RAIZ)", "(raiz)x", "raiz", "itens..valor", ".itens", "itens.", "Itens", "itens [0]",
    "itens[0].valor\n", "tempos.total_s" + ".valor" * 10,
])
def test_campo_fora_do_vocabulario_some(campo):
    t = registro.linha({"evento": "leitura_falhou", "protocolo": P, "campo": campo})
    assert json.loads(t) == {"evento": "leitura_falhou", "protocolo": P}
    assert "zyxw" not in t and "hemoglobina" not in t


def test_inteiro_enorme_some_sem_derrubar():
    # Acima de 4300 dígitos, json.dumps levantaria exceção; o registro nunca levanta.
    assert json.loads(registro.linha({"evento": "aberto", "bytes": 10**5000, "ms": 10**5000})) == {"evento": "aberto"}


def test_chave_que_nao_e_texto_some():
    assert json.loads(registro.linha({1: "Zyxw", ("evento",): "aberto", "evento": "pronto"})) == {"evento": "pronto"}


@pytest.mark.parametrize("entrada", [None, "Zyxw", ["evento", "aberto"], 987, b"Zyxw"])
def test_entrada_que_nao_e_dicionario(entrada):
    assert registro.linha(entrada) == "{}"  # type: ignore[arg-type]


def test_linha_sem_quebra_e_em_ascii():
    t = registro.linha({"evento": "recebido", "protocolo": P, "campo": "a\nb", "motivo": "x\ny",
                        "rota": "GET /saude\n{}", "paginas": 2})
    assert "\n" not in t and "\r" not in t and t.isascii()
    assert json.loads(t) == {"evento": "recebido", "protocolo": P, "paginas": 2}


class Saida:
    """Erro padrão falso: guarda cada escrita e conta as descargas."""

    def __init__(self, falha: Exception | None = None):
        self.partes: list[str] = []
        self.descargas = 0
        self.falha = falha

    def write(self, texto: str) -> int:
        if self.falha is not None:
            raise self.falha
        self.partes.append(texto)
        return len(texto)

    def flush(self) -> None:
        self.descargas += 1


def test_registro_uma_linha_so(capsys):
    registro.emitir({"evento": "pagina_lida", "protocolo": P, "campo": "a\nb", "paciente": "Zyxw\nQWJZ"})
    registro.emitir({"evento": "pronto", "protocolo": P})
    saida = capsys.readouterr()
    assert saida.out == ""
    linhas = saida.err.split("\n")
    assert len(linhas) == 3 and linhas[-1] == ""
    assert [json.loads(l) for l in linhas[:-1]] == [{"evento": "pagina_lida", "protocolo": P},
                                                    {"evento": "pronto", "protocolo": P}]
    assert "Zyxw" not in saida.err and "QWJZ" not in saida.err


def test_emitir_escreve_de_uma_vez_e_descarrega(monkeypatch):
    falsa = Saida()
    monkeypatch.setattr(sys, "stderr", falsa)
    registro.emitir({"evento": "aberto", "protocolo": P, "paginas": 3})
    assert falsa.partes == [registro.linha({"evento": "aberto", "protocolo": P, "paginas": 3}) + "\n"]
    assert falsa.descargas >= 1


def test_emitir_com_saida_quebrada_nao_derruba(monkeypatch):
    for falha in (OSError("quebrou"), ValueError("I/O operation on closed file")):
        monkeypatch.setattr(sys, "stderr", Saida(falha))
        registro.emitir({"evento": "aberto", "protocolo": P})


def test_emitir_de_varias_linhas_de_execucao(capsys):
    def emitir_varias(n: int) -> None:
        for i in range(200):
            registro.emitir({"evento": "pagina_lida", "protocolo": P, "pagina": n, "tentativa": i})

    linhas_de_execucao = [threading.Thread(target=emitir_varias, args=(n,)) for n in range(8)]
    for t in linhas_de_execucao:
        t.start()
    for t in linhas_de_execucao:
        t.join()
    linhas = capsys.readouterr().err.splitlines()
    assert len(linhas) == 1600
    vistos = {(d["pagina"], d["tentativa"]) for d in map(json.loads, linhas)}
    assert len(vistos) == 1600
