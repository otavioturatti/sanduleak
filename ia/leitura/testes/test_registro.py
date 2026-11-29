"""Testes da linha de registro sem conteúdo do serviço de leitura (tarefa 6).

Todo nome, exame e valor daqui é fictício. A marca "Zyxw" faz o papel de conteúdo de
documento: se aparecer numa linha de registro, o conteúdo vazou.
"""
from __future__ import annotations

import ast
import json
import re
import secrets
import sys
import threading
import time
from pathlib import Path

import pytest

from ia.comum import pontos
from ia.leitura import registro

RAIZ = Path(__file__).resolve().parents[3]
PEDIDO = secrets.token_hex(16)
CONTEUDO = "Paciente Ficticia Zyxw; GLICOSE QWJZ 987,654 mg/dL"
VAZOU = ("Zyxw", "QWJZ", "987")
# Inteiro com mais de 4300 dígitos: no Python 3.11 em diante, virar texto levanta ValueError.
ENORME = pytest.param(10 ** 5000, id="10_elevado_a_5000")

# A lista branca, copiada do plano: as chaves que a linha pode levar.
ROTAS = ["/ler-pagina", "/conferir-documento", "/catalogo", "/versao", "/saude"]
ERROS_DA_TAREFA_7 = ["nao_autorizado", "tipo_de_conteudo", "sem_tamanho", "corpo_grande_demais", "fila_cheia",
                     "formato_invalido", "modelo_fora_do_ar", "json_invalido", "cabecalho_invalido"]
# Os que a revisão da tarefa 7 fechou: pedido que nem é HTTP válido, prazo de leitura esgotado (408),
# o 500 de último recurso e a falta de memória (503).
ERROS_DA_REVISAO_7 = ["pedido_invalido", "prazo_esgotado", "erro_interno", "sem_memoria"]
FALHAS = ["resposta_nao_json", "sem_itens", "tempo_esgotado", "resposta_interrompida", "pos_modelo", "preparo",
          "profundidade_excedida"]
# "conexoes_recusadas": a contagem da linha agregada das conexões recusadas no teto (revisão da tarefa 7).
INTEIROS = ["bytes", "largura", "altura", "pagina", "total_paginas", "dpi", "itens", "aceitar", "confirmar",
            "descartados", "imagem_largura", "imagem_altura", "imagem_bytes", "tokens_entrada", "tokens_saida", "paginas",
            "conexoes_recusadas"]
NUMEROS = ["total_s", "preparo_s", "espera_s", "modelo_s", "primeiro_token_s", "conferencia_s"]
CHAVES = ["pedido", "rota", "status", "erro", "motivo_formato", "estado", "falha", "endireitar",
          *INTEIROS, *NUMEROS, "endireitada", "motivos"]

EVENTO_COMPLETO = {
    "pedido": PEDIDO, "rota": "/ler-pagina", "status": 200, "erro": "formato_invalido", "motivo_formato": "truncado",
    "estado": "pronta", "falha": "http_502", "endireitar": "endireitou",
    **{chave: 1000 + i for i, chave in enumerate(INTEIROS)},
    **{chave: 0.25 + i for i, chave in enumerate(NUMEROS)},
    "endireitada": True, "motivos": {"pagina_suspeita": 3, "nome_nao_reconhecido": 1, "entrada_nao_e_objeto": 2},
}


def ler(evento):
    return json.loads(registro.linha(evento))


def sem_conteudo(texto):
    return not any(marca in texto for marca in VAZOU)


def test_evento_valido_passa_inteiro():
    assert set(EVENTO_COMPLETO) == set(CHAVES)
    assert ler(EVENTO_COMPLETO) == EVENTO_COMPLETO


def test_registro_nao_deixa_passar_conteudo():
    texto = registro.linha({"pedido": "a" * 32, "paciente": "Zyxw", "erro": "Zyxw", "largura": "Zyxw",
                            "motivos": {"Zyxw": 1, "pagina_suspeita": 2}, "total_s": 1.5})
    assert "Zyxw" not in texto and json.loads(texto)["motivos"] == {"pagina_suspeita": 2, "outro": 1}
    assert json.loads(texto) == {"pedido": "a" * 32, "total_s": 1.5, "motivos": {"pagina_suspeita": 2, "outro": 1}}


@pytest.mark.parametrize("valor", [CONTEUDO, {"paciente": CONTEUDO}, [CONTEUDO], (CONTEUDO,), CONTEUDO.encode("utf-8"),
                                   {CONTEUDO: 1}, {"pagina_suspeita": CONTEUDO}, None])
@pytest.mark.parametrize("chave", CHAVES)
def test_conteudo_em_qualquer_campo_some(chave, valor):
    texto = registro.linha({chave: valor})
    assert sem_conteudo(texto), texto
    lido = json.loads(texto)
    if chave == "rota" and isinstance(valor, str):
        assert lido == {"rota": "outra"}       # caminho desconhecido vira "outra", sem o texto
    elif chave == "motivos" and isinstance(valor, dict):
        assert set(lido) <= {"motivos"} and set(lido.get("motivos", {})) <= {"outro"}
    else:
        assert lido == {}


def test_lido_inteiro_do_modelo_no_evento_some():
    lido = {"laboratorio": "Laboratorio Ficticio QWJZ", "paciente": "Paciente Ficticia Zyxw", "data_coleta": "2026-11-21",
            "itens": [{"exame": "Glicose de jejum", "valor": "987,654", "unidade": "mg/dL"}]}
    evento = {"pedido": PEDIDO, "lido": lido, "cabecalho": lido, "itens": lido["itens"], "descartados": lido["itens"],
              "resposta": json.dumps(lido), "texto": CONTEUDO, "erro": CONTEUDO, "falha": json.dumps(lido),
              "estado": lido, "motivos": {item["exame"]: 1 for item in lido["itens"]}}
    texto = registro.linha(evento)
    assert sem_conteudo(texto) and "Glicose" not in texto
    assert json.loads(texto) == {"pedido": PEDIDO, "motivos": {"outro": 1}}


@pytest.mark.parametrize("chave", ["Largura", " largura", "largura\n", "LARGURA", "paciente", "exame", "valor",
                                   "lido", "cabecalho", "texto", "detalhe", "mensagem", "x" * 500])
def test_chave_fora_da_lista_some(chave):
    assert ler({chave: 7, "pedido": PEDIDO}) == {"pedido": PEDIDO}


@pytest.mark.parametrize("pedido", ["a" * 31, "a" * 33, "g" * 32, "a" * 31 + "Z", "a" * 32 + "\n", " " + "a" * 31,
                                    chr(0x0661) * 32, "Zyxw" * 8, 12345678901234567890123456789012, None, b"a" * 32])
def test_pedido_fora_do_formato_some(pedido):
    assert ler({"pedido": pedido}) == {}


@pytest.mark.parametrize("pedido", ["0123456789abcdef" * 2, "0123456789ABCDEF" * 2])
def test_pedido_hexadecimal_passa(pedido):
    assert ler({"pedido": pedido}) == {"pedido": pedido}


@pytest.mark.parametrize("rota", ROTAS)
def test_as_cinco_rotas(rota):
    assert ler({"rota": rota}) == {"rota": rota}


@pytest.mark.parametrize("rota", ["/", "/ler-pagina/", "/ler-pagina?paciente=Zyxw", "/LER-PAGINA", "/admin", "outra",
                                  "/" + "Zyxw" * 100])
def test_outra_rota(rota):
    texto = registro.linha({"rota": rota})
    assert sem_conteudo(texto) and json.loads(texto) == {"rota": "outra"}


@pytest.mark.parametrize("erro", ERROS_DA_TAREFA_7 + ERROS_DA_REVISAO_7)
def test_erros_da_tarefa_7_passam(erro):
    assert ler({"erro": erro}) == {"erro": erro}


def test_vocabulario_de_erros():
    # Os nove da tarefa 7, os nomes do 404 e do 405 e os quatro da revisão da tarefa 7.
    assert isinstance(registro.ERROS, frozenset)
    assert registro.ERROS == {*ERROS_DA_TAREFA_7, "rota_desconhecida", "metodo_nao_permitido", *ERROS_DA_REVISAO_7}


def test_vocabulario_de_falhas():
    assert isinstance(registro.FALHAS, frozenset)
    assert registro.FALHAS == set(FALHAS)


@pytest.mark.parametrize("motivo", sorted(pontos.MOTIVOS))
def test_motivos_de_formato_da_tarefa_1_passam(motivo):
    assert ler({"motivo_formato": motivo}) == {"motivo_formato": motivo}


@pytest.mark.parametrize("evento", [
    {"erro": "formato_invalido Zyxw"}, {"erro": "Formato_Invalido"}, {"erro": "truncado"}, {"erro": 400},
    {"motivo_formato": "formato_invalido"}, {"motivo_formato": "truncado "}, {"motivo_formato": ["truncado"]},
    {"estado": "pronto"}, {"estado": "PRONTA"}, {"estado": True},
    {"endireitar": "sim"}, {"endireitar": True}, {"endireitar": "endireitou Zyxw"},
    {"endireitada": 1}, {"endireitada": "true"}, {"endireitada": None},
])
def test_valor_fora_do_vocabulario_some(evento):
    assert ler(evento) == {}


class Impostor(str):
    """Texto que se diz igual a qualquer palavra do vocabulário, mas leva outro conteúdo."""

    def __eq__(self, outro):
        return True

    def __hash__(self):
        return hash("pronta")


@pytest.mark.parametrize("chave", ["estado", "erro", "falha", "endireitar", "motivo_formato", "pedido"])
def test_subclasse_de_texto_nao_passa_pelo_vocabulario(chave):
    texto = registro.linha({chave: Impostor(CONTEUDO)})
    assert sem_conteudo(texto) and json.loads(texto) == {}


def test_subclasse_de_texto_na_rota_e_nos_motivos():
    texto = registro.linha({"rota": Impostor(CONTEUDO), "motivos": {Impostor(CONTEUDO): 2}})
    assert sem_conteudo(texto) and json.loads(texto) == {"rota": "outra", "motivos": {"outro": 2}}


@pytest.mark.parametrize("estado", ["pronta", "falhou"])
def test_estados(estado):
    assert ler({"estado": estado}) == {"estado": estado}


@pytest.mark.parametrize("endireitar", ["endireitou", "sem_confianca", "erro"])
def test_endireitar(endireitar):
    assert ler({"endireitar": endireitar, "endireitada": endireitar == "endireitou"}) == {
        "endireitar": endireitar, "endireitada": endireitar == "endireitou"}


# As falhas do modelo.py no formato http_NNN: família fechada, de http_100 a http_599, mais http_3xx.
@pytest.mark.parametrize("falha", [*FALHAS, "http_100", "http_200", "http_301", "http_404", "http_500", "http_503",
                                   "http_599", "http_3xx"])
def test_falhas_aceitas(falha):
    assert ler({"falha": falha}) == {"falha": falha}


@pytest.mark.parametrize("falha", ["http_50", "http_5000", "http_", "HTTP_500", "http-500", "http_500 Zyxw",
                                   "http_500\n", "http_" + chr(0x0665) * 3, "http_5O0", "Zyxw", "pos_modelo ", 500,
                                   "http_000", "http_099", "http_600", "http_999", "http_3XX", "http_3x", "http_4xx",
                                   "http_3xx\n", "http_xxx"])
def test_falhas_recusadas(falha):
    assert ler({"falha": falha}) == {}


@pytest.mark.parametrize("status", [100, 200, 401, 503, 599])
def test_status_aceito(status):
    assert ler({"status": status}) == {"status": status}


@pytest.mark.parametrize("status", [99, 600, -200, 200.0, "200", True, None])
def test_status_recusado(status):
    assert ler({"status": status}) == {}


@pytest.mark.parametrize("chave", INTEIROS)
@pytest.mark.parametrize("valor", [True, False, 1.0, 2.5, "12", -1, 2 ** 63, ENORME, None, float("nan")])
def test_inteiro_fora_do_tipo_some(chave, valor):
    assert ler({chave: valor}) == {}


@pytest.mark.parametrize("chave", INTEIROS)
def test_inteiros_aceitos(chave):
    assert ler({chave: 0}) == {chave: 0}
    assert ler({chave: 2 ** 63 - 1}) == {chave: 2 ** 63 - 1}


@pytest.mark.parametrize("chave", NUMEROS)
@pytest.mark.parametrize("valor", [True, "1.5", float("nan"), float("inf"), float("-inf"), -0.5, -1, ENORME, None])
def test_numero_fora_do_tipo_some(chave, valor):
    texto = registro.linha({chave: valor})
    assert json.loads(texto) == {} and "NaN" not in texto and "Infinity" not in texto


@pytest.mark.parametrize("chave", NUMEROS)
def test_numeros_aceitos(chave):
    assert ler({chave: 1.5}) == {chave: 1.5}
    assert ler({chave: 3}) == {chave: 3}
    assert ler({chave: 0.0}) == {chave: 0.0}


def test_motivos_somam_o_desconhecido_em_outro():
    motivos = {"pagina_suspeita": 2, "Zyxw": 1, CONTEUDO: 4, "outro": 5, "valor_com_sinal": 1,
               "fora_da_faixa_plausivel": True, "nome_ambiguo": "3", "vazio": -1, "titulo_de_secao": 1.0}
    texto = registro.linha({"motivos": motivos})
    assert sem_conteudo(texto)
    assert json.loads(texto) == {"motivos": {"pagina_suspeita": 2, "outro": 10, "valor_com_sinal": 1}}


@pytest.mark.parametrize("motivos", [["pagina_suspeita"], "pagina_suspeita", 3, None, ("pagina_suspeita", 1)])
def test_motivos_que_nao_sao_dicionario_somem(motivos):
    assert ler({"motivos": motivos}) == {}


def test_motivos_vazio():
    assert ler({"motivos": {}}) == {"motivos": {}}


def test_motivos_com_chave_que_nao_e_texto():
    assert ler({"motivos": {7: 1, None: 2, ("a",): 3, "vazio": 1}}) == {"motivos": {"outro": 6, "vazio": 1}}


def _motivos_das_regras():
    leitura = (RAIZ / "poc/testes/conferir_leitura.py").read_text(encoding="utf-8")
    datas = (RAIZ / "poc/testes/conferir_datas.py").read_text(encoding="utf-8")
    achados = set()
    for fonte in (leitura, datas):
        achados |= set(re.findall(r'motivos(?:"\])?\.append\("(\w+)"\)', fonte))
        achados |= set(re.findall(r'"motivos": \["(\w+)"\]', fonte))
        achados |= set(re.findall(r'"confirmar", \["(\w+)"\]', fonte))
    return achados


def test_motivos_conhecidos_sao_os_das_regras():
    das_regras = _motivos_das_regras()
    assert len(das_regras) >= 17, sorted(das_regras)   # 12 das conferências da página e 5 das datas
    novos = {"valor_com_sinal", "sem_unidade_para_converter", "entrada_nao_e_objeto"}
    assert isinstance(registro.MOTIVOS_CONHECIDOS, frozenset)
    assert registro.MOTIVOS_CONHECIDOS == das_regras | novos
    assert "outro" not in registro.MOTIVOS_CONHECIDOS


@pytest.mark.parametrize("motivo", sorted(_motivos_das_regras() | {"valor_com_sinal", "sem_unidade_para_converter",
                                                                    "entrada_nao_e_objeto"}))
def test_cada_motivo_conhecido_passa(motivo):
    assert ler({"motivos": {motivo: 1}}) == {"motivos": {motivo: 1}}


def test_motivos_novos_do_pos_modelo():
    pos_modelo = pytest.importorskip("ia.leitura.pos_modelo")  # escrito por outra tarefa; confere quando existir
    assert set(pos_modelo.MOTIVOS_NOVOS) <= registro.MOTIVOS_CONHECIDOS
    assert pos_modelo.MOTIVO_ENTRADA_NAO_E_OBJETO in registro.MOTIVOS_CONHECIDOS


@pytest.mark.parametrize("evento", [None, [], "texto", 3, [("pedido", "a" * 32)]])
def test_evento_que_nao_e_dicionario(evento):
    assert registro.linha(evento) == "{}"


def test_registro_uma_linha_so(capsys):
    evento = {**EVENTO_COMPLETO, "paciente": "Zyxw\nlinha a mais", "erro": "x\ny", "rota": "/a\n/b"}
    texto = registro.linha(evento)
    assert "\n" not in texto and "\r" not in texto and texto.isascii()
    assert json.loads(texto)["rota"] == "outra"
    registro.emitir(evento)
    saida = capsys.readouterr()
    assert saida.out == ""
    assert saida.err == texto + "\n"


def test_emitir_usa_o_stderr_da_hora(monkeypatch):
    class Fluxo:
        def __init__(self):
            self.escrito, self.descargas = [], 0

        def write(self, texto):
            self.escrito.append(texto)

        def flush(self):
            self.descargas += 1

    fluxo = Fluxo()
    monkeypatch.setattr(sys, "stderr", fluxo)
    assert registro.emitir({"pedido": PEDIDO, "status": 200}) is None
    assert "".join(fluxo.escrito) == json.dumps({"pedido": PEDIDO, "status": 200}, separators=(",", ":")) + "\n"
    assert fluxo.descargas >= 1


def test_emitir_com_varias_threads_nao_mistura_linhas(monkeypatch):
    # Um fluxo que escreve um caractere por vez e cede a vez entre eles: sem a trava, as linhas se misturam.
    class FluxoLento:
        def __init__(self):
            self.partes = []

        def write(self, texto):
            for caractere in texto:
                self.partes.append(caractere)
                time.sleep(0)

        def flush(self):
            pass

    fluxo = FluxoLento()
    monkeypatch.setattr(sys, "stderr", fluxo)
    linhas_por_thread, threads = 25, 4

    def trabalho(t):
        for i in range(linhas_por_thread):
            registro.emitir({"pedido": PEDIDO, "paginas": t, "pagina": i, "total_s": 0.125})

    grupo = [threading.Thread(target=trabalho, args=(t,)) for t in range(threads)]
    for th in grupo:
        th.start()
    for th in grupo:
        th.join()
    linhas = "".join(fluxo.partes).split("\n")
    assert linhas[-1] == ""
    lidas = [json.loads(linha) for linha in linhas[:-1]]
    assert len(lidas) == threads * linhas_por_thread
    assert {(r["paginas"], r["pagina"]) for r in lidas} == {(t, i) for t in range(threads) for i in range(linhas_por_thread)}


@pytest.mark.parametrize("erro", [OSError("disco"), ValueError("I/O operation on closed file")])
def test_emitir_nao_derruba_o_servico_se_o_stderr_falhar(monkeypatch, erro):
    class FluxoQuebrado:
        def write(self, texto):
            raise erro

        def flush(self):
            raise erro

    monkeypatch.setattr(sys, "stderr", FluxoQuebrado())
    assert registro.emitir({"pedido": PEDIDO}) is None


def test_emitir_sem_stderr(monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)  # como no pythonw
    assert registro.emitir({"pedido": PEDIDO}) is None


PROIBIDOS = {"socket", "urllib", "http", "ssl", "asyncio", "requests", "numpy", "cv2", "torch", "logging"}


def test_so_biblioteca_padrao():
    arvore = ast.parse(Path(registro.__file__).read_text(encoding="utf-8"))
    nomes = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            nomes |= {a.name for a in no.names}
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0, "importação relativa"
            nomes.add(no.module)
    raizes = {n.split(".")[0] for n in nomes}
    assert raizes <= set(sys.stdlib_module_names) | {"ia"}, raizes
    assert not raizes & PROIBIDOS
    assert {n for n in nomes if n.startswith("ia")} <= {"ia.comum.pontos"}
