"""Testes do abridor (Tarefa 8): fila, vagas, mapa de recusas, registros e limpeza.

O executor é o `ExecutorFalso`, que grava discos de saída com as funções do
próprio programa de dentro. O abridor confere a saída com `validar_saida` de
verdade, então "pronto" só passa se os quadros estiverem certos.
"""

import dataclasses
import errno
import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time

import pytest

from ia.caixa.dentro.dentro import bloco_de_estado, cabecalho_do_quadro, ler_pedido
from ia.caixa.hospedeiro import abridor as modulo_abridor
from ia.caixa.hospedeiro.abridor import (
    CAMPOS_DO_REGISTRO,
    Abridor,
    Aberto,
    SemVaga,
    registrar_em_saida_padrao,
)
from ia.caixa.hospedeiro.envelope import montar_entrada
from ia.caixa.hospedeiro.executor import COMO, ExecutorFirecracker, MaquinaNaoMorreu
from ia.caixa.limites import LIMITES, Limites
from ia.caixa.recusas import MOTIVOS, Recusa
from ia.caixa.testes.executor_falso import ExecutorFalso
from ia.comum import pontos

PDF = b"%PDF-1.7\n% documento ficticio de teste\n%%EOF\n"
MARCA = b"MARCA-DO-CONTEUDO-7f3a9c"

TODOS = ["pronto:1", "pronto:3", "recusa:senha_de_abertura", "recusa:memoria_esgotada",
         "sem_estado", "prazo", "sem_memoria", "lixo", "excecao", "sem_saida", "nao_morreu"]

RESULTADOS = {"aberto", "recusa", "interrompido", "sem_vaga"}
CAMPOS_INTEIROS = ("bytes_entrada", "paginas", "bytes_saida", "ms_fila", "ms_maquina",
                   "ms_total", "vaga")


def _esperar(condicao, prazo_s=5.0):
    limite = time.monotonic() + prazo_s
    while not condicao():
        if time.monotonic() > limite:
            raise AssertionError("a condição não chegou no prazo")
        time.sleep(0.005)


def _tentar(ab, pdf, pedido):
    """Abre e sai do contexto; devolve o motivo da recusa ou None."""
    try:
        with ab.abrir(pdf, pedido):
            pass
    except Recusa as recusa:
        return recusa.motivo
    return None


# Os casos do plano


@pytest.mark.parametrize("comportamento,motivo", [
    ("prazo", "tempo_esgotado"), ("sem_memoria", "memoria_esgotada"), ("sem_estado", "nao_abriu"),
    ("recusa:senha_de_abertura", "senha_de_abertura"), ("lixo", "nao_abriu")])
def test_mapa_de_recusas(tmp_path, comportamento, motivo):
    ab = Abridor(ExecutorFalso([comportamento], tmp_path), LIMITES, registrar=[].append)
    with pytest.raises(Recusa) as e:
        with ab.abrir(PDF, "p1"):
            pass
    assert e.value.motivo == motivo and list(tmp_path.iterdir()) == []


def test_tipo_pelos_primeiros_bytes(tmp_path):
    ex = ExecutorFalso(["pronto:1", "pronto:1"], tmp_path)
    ab = Abridor(ex, LIMITES, registrar=[].append)
    for pdf, motivo in [(b"", "tipo_nao_aceito"), (bytes(1100) + b"%PDF-1.7", "tipo_nao_aceito")]:
        with pytest.raises(Recusa, match=motivo):
            with ab.abrir(pdf, "p"):
                pass
    with ab.abrir(bytes(100) + b"%PDF-1.7", "p") as a:
        assert a.total_paginas == 1
    assert ex.chamadas == 1


def test_grande_demais_sem_maquina(tmp_path):
    ex = ExecutorFalso(["pronto:1"], tmp_path)
    registros = []
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    pdf = b"%PDF-1.7\n" + bytes(LIMITES.entrada_max_bytes + 1 - 9)
    assert len(pdf) == LIMITES.entrada_max_bytes + 1
    with pytest.raises(Recusa, match="grande_demais"):
        with ab.abrir(pdf, "p"):
            pass
    assert ex.chamadas == 0 and ab.em_uso() == 0 and list(tmp_path.iterdir()) == []
    assert registros[0]["motivo"] == "grande_demais" and registros[0]["vaga"] is None


def test_exatamente_no_limite_aceito(tmp_path):
    ex = ExecutorFalso(["pronto:1"], tmp_path)
    ab = Abridor(ex, Limites(entrada_max_bytes=2048), registrar=[].append)
    pdf = b"%PDF-1.7\n" + bytes(2048 - 9)
    with ab.abrir(pdf, "p") as a:
        assert a.total_paginas == 1
    with pytest.raises(Recusa, match="grande_demais"):
        with ab.abrir(pdf + b"\n", "p"):
            pass
    assert ex.chamadas == 1 and ler_pedido(ex.entradas[0][:512]).tamanho_pdf == 2048


@pytest.mark.parametrize("comportamento", TODOS)
def test_limpeza_sempre(tmp_path, comportamento):
    ex = ExecutorFalso([comportamento], tmp_path)
    ab = Abridor(ex, LIMITES, registrar=[].append)
    _tentar(ab, PDF, "p")
    # Com `excecao` e `nao_morreu`, o abridor chama de novo o `limpar` da execução que
    # veio na exceção; a segunda chamada não faz nada, porque a primeira terminou.
    assert ex.limpezas == (2 if comportamento in ("excecao", "nao_morreu") else 1)
    assert ex.apagadas == 1 and list(tmp_path.iterdir()) == []
    assert ab.em_uso() == 0 and ab.na_fila() == 0 and ex.ativas == 0


def test_teto_de_simultaneos(tmp_path):
    solta = threading.Event()
    ex = ExecutorFalso(["pronto:1"], tmp_path, bloquear=solta)
    ab = Abridor(ex, LIMITES, registrar=[].append)
    paginas = []

    def um_pedido(i):
        with ab.abrir(PDF, f"p{i}") as a:
            paginas.append(a.total_paginas)

    # `daemon`: se uma vaga se perder, o teste falha em vez de travar a suíte.
    linhas = [threading.Thread(target=um_pedido, args=(i,), daemon=True) for i in range(5)]
    for linha in linhas:
        linha.start()
    try:
        _esperar(lambda: ex.chamadas == 2 and ab.na_fila() == 3)
        time.sleep(0.05)   # ninguém mais entra enquanto as duas máquinas estão vivas
        assert ex.chamadas == 2 and ab.em_uso() == 2 and ab.na_fila() == 3
    finally:
        solta.set()
        for linha in linhas:
            linha.join(timeout=10)
    assert not any(linha.is_alive() for linha in linhas)
    assert paginas == [1] * 5 and ex.chamadas == 5
    assert ex.simultaneas_max == 2 and ex.vagas_repetidas == 0 and set(ex.vagas) == {0, 1}
    assert ab.em_uso() == 0 and ab.na_fila() == 0 and list(tmp_path.iterdir()) == []


def test_admissao(tmp_path):
    ab = Abridor(ExecutorFalso(["pronto:1"], tmp_path), Limites(simultaneos=2, espera_max=1),
                 registrar=[].append)
    assert [ab.admitir() for _ in range(4)] == [True, True, True, False]
    ab.liberar()
    assert ab.admitir() is True and ab.admitir() is False


def test_vaga_volta_depois_de_erro(tmp_path):
    ex = ExecutorFalso(["excecao", "lixo", "sem_saida", "prazo", "sem_memoria", "pronto:1"],
                       tmp_path)
    ab = Abridor(ex, Limites(simultaneos=1), registrar=[].append)
    for motivo in ["nao_abriu", "nao_abriu", "nao_abriu", "tempo_esgotado", "memoria_esgotada"]:
        # Com uma vaga só, uma vaga perdida travaria o pedido seguinte: confere antes.
        assert ab.em_uso() == 0
        assert _tentar(ab, PDF, "p") == motivo
    assert ab.em_uso() == 0
    with ab.abrir(PDF, "p") as a:
        assert a.total_paginas == 1
    assert ex.vagas == [0] * 6 and ab.em_uso() == 0 and list(tmp_path.iterdir()) == []


def test_entrada_leva_os_limites(tmp_path):
    ex = ExecutorFalso(["pronto:1"], tmp_path)
    with Abridor(ex, LIMITES, registrar=[].append).abrir(PDF, "p"):
        pass
    entrada = ex.entradas[0]
    pedido = ler_pedido(entrada[:512])
    assert (pedido.modo, pedido.dpi, pedido.tamanho_pdf) == (0, 200, len(PDF))
    assert (pedido.paginas_max, pedido.lado_max, pedido.pontos_max, pedido.saida_max) == (
        LIMITES.paginas_max, LIMITES.lado_max, LIMITES.pontos_max_por_pagina,
        LIMITES.saida_max_bytes)
    assert entrada == montar_entrada(PDF, LIMITES) and entrada[512:512 + len(PDF)] == PDF


def test_registro_sem_conteudo(tmp_path):
    pdf = b"%PDF-1.7\n% " + MARCA + b"\n%%EOF\n"
    registros = []
    ex = ExecutorFalso(TODOS, tmp_path)
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    pedidos = []
    for i in range(len(TODOS)):
        pedidos.append(f"p{i}")
        _tentar(ab, pdf, f"p{i}")
    pedidos.append("tipo")
    assert _tentar(ab, MARCA * 50, "tipo") == "tipo_nao_aceito"
    pequeno = Abridor(ex, Limites(entrada_max_bytes=16), registrar=registros.append)
    pedidos.append("grande")
    assert _tentar(pequeno, pdf, "grande") == "grande_demais"

    por_pedido = [r for r in registros if r["evento"] == "abrir"]
    assert [r["pedido"] for r in por_pedido] == pedidos   # um registro por pedido
    for registro in por_pedido:
        assert set(registro) == CAMPOS_DO_REGISTRO   # todos os campos, e só eles
    # O único a mais é a quarentena do `nao_morreu`.
    assert [r for r in registros if r["evento"] != "abrir"] == [
        {"evento": "vaga_em_quarentena", "pedido": f"p{TODOS.index('nao_morreu')}", "vaga": 0}]
    for registro in registros:
        assert set(registro) <= CAMPOS_DO_REGISTRO
        texto = json.dumps(registro, ensure_ascii=False, sort_keys=True)
        assert MARCA.decode("ascii") not in texto
        assert "ficticio" not in texto and "PDF" not in texto


# A mais: recusas e o que é lido


@pytest.mark.parametrize("motivo", MOTIVOS)
def test_recusa_de_dentro_repassa_o_motivo(tmp_path, motivo):
    ab = Abridor(ExecutorFalso([f"recusa:{motivo}"], tmp_path), LIMITES, registrar=[].append)
    assert _tentar(ab, PDF, "p") == motivo
    assert list(tmp_path.iterdir()) == []


def test_marca_no_limite_dos_primeiros_1024_bytes(tmp_path):
    ex = ExecutorFalso(["pronto:1"], tmp_path)
    ab = Abridor(ex, LIMITES, registrar=[].append)
    # A marca inteira precisa caber nos primeiros 1024 bytes.
    assert _tentar(ab, bytes(1019) + b"%PDF-1.7", "p") is None
    assert _tentar(ab, bytes(1020) + b"%PDF-1.7", "p") == "tipo_nao_aceito"
    assert _tentar(ab, b"%PDF", "p") == "tipo_nao_aceito"
    assert _tentar(ab, b"%pdf-1.7", "p") == "tipo_nao_aceito"
    assert ex.chamadas == 1


def test_grande_demais_vem_antes_do_tipo(tmp_path):
    ex = ExecutorFalso(["pronto:1"], tmp_path)
    ab = Abridor(ex, Limites(entrada_max_bytes=16), registrar=[].append)
    assert _tentar(ab, bytes(17), "p") == "grande_demais"
    assert ex.chamadas == 0


def test_aberto_entrega_os_quadros_e_so_limpa_ao_sair(tmp_path):
    ex = ExecutorFalso(["pronto:2"], tmp_path)
    ab = Abridor(ex, LIMITES, registrar=[].append)
    with ab.abrir(PDF, "p") as a:
        assert isinstance(a, Aberto) and a.total_paginas == 2 and a.inicio == 4096
        assert ex.limpezas == 0 and ab.em_uso() == 1 and a.caminho.exists()
        with open(a.caminho, "rb") as arquivo:
            arquivo.seek(a.inicio)
            corpo = arquivo.read(a.tamanho)
        assert len(corpo) == a.tamanho and a.sha256 == hashlib.sha256(corpo).hexdigest()
        assert [c.pagina for c, _ in pontos.ler_quadros(io.BytesIO(corpo))] == [1, 2]
    assert not a.caminho.exists() and ex.limpezas == 1 and ab.em_uso() == 0
    assert list(tmp_path.iterdir()) == []


def test_saida_conferida_depois_de_o_executor_terminar(tmp_path, monkeypatch):
    ex = ExecutorFalso(["pronto:1"], tmp_path)
    validar_de_verdade = modulo_abridor.validar_saida

    def espiao(caminho, lim):
        ex.eventos.append(("validar", None))
        return validar_de_verdade(caminho, lim)

    monkeypatch.setattr(modulo_abridor, "validar_saida", espiao)
    with Abridor(ex, LIMITES, registrar=[].append).abrir(PDF, "p") as a:
        assert ex.eventos == [("inicio", 0), ("fim", 0), ("validar", None)]
        assert a.total_paginas == 1


@pytest.mark.parametrize("comportamento,motivo", [("prazo", "tempo_esgotado"),
                                                  ("sem_memoria", "memoria_esgotada")])
def test_prazo_e_memoria_nao_leem_a_saida(tmp_path, monkeypatch, comportamento, motivo):
    # A saída gravada pelo falso é válida: quem decide é o encerramento.
    chamadas = []
    monkeypatch.setattr(modulo_abridor, "validar_saida", lambda *a: chamadas.append(a))
    ab = Abridor(ExecutorFalso([comportamento], tmp_path), LIMITES, registrar=[].append)
    assert _tentar(ab, PDF, "p") == motivo and chamadas == []


def test_sem_encerramento_e_nao_abriu(tmp_path):
    base = ExecutorFalso(["pronto:1"], tmp_path)

    class SemEncerramento:
        def executar(self, **argumentos):
            execucao = base.executar(**argumentos)
            execucao.encerramento = None
            return execucao

    ab = Abridor(SemEncerramento(), LIMITES, registrar=[].append)
    assert _tentar(ab, PDF, "p") == "nao_abriu"
    assert base.limpezas == 1 and list(tmp_path.iterdir()) == [] and ab.em_uso() == 0


# A mais: exceções


def test_saida_ausente_vira_nao_abriu(tmp_path):
    ex = ExecutorFalso(["sem_saida"], tmp_path)
    ab = Abridor(ex, LIMITES, registrar=[].append)
    assert _tentar(ab, PDF, "p") == "nao_abriu"
    assert ex.limpezas == 1 and list(tmp_path.iterdir()) == [] and ab.em_uso() == 0


@pytest.mark.parametrize("erro", [OSError(errno.EIO, "erro de leitura de teste"),
                                  MemoryError(), ValueError("de teste")])
def test_qualquer_excecao_da_conferencia_vira_nao_abriu(tmp_path, monkeypatch, erro):
    def quebra(*argumentos):
        raise erro

    monkeypatch.setattr(modulo_abridor, "validar_saida", quebra)
    ex = ExecutorFalso(["pronto:1"], tmp_path)
    registros = []
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    with pytest.raises(Recusa) as e:
        with ab.abrir(PDF, "p"):
            pass
    assert e.value.motivo == "nao_abriu" and e.value.__cause__ is erro
    assert ex.limpezas == 1 and list(tmp_path.iterdir()) == [] and ab.em_uso() == 0
    assert registros[-1]["resultado"] == "recusa" and registros[-1]["motivo"] == "nao_abriu"


def test_excecao_do_executor_vira_nao_abriu(tmp_path):
    ex = ExecutorFalso(["excecao"], tmp_path)
    ab = Abridor(ex, LIMITES, registrar=[].append)
    with pytest.raises(Recusa) as e:
        with ab.abrir(PDF, "p"):
            pass
    assert e.value.motivo == "nao_abriu" and isinstance(e.value.__cause__, RuntimeError)
    # A limpeza de dentro do `executar` e a do abridor pela execução do erro (sem efeito).
    assert ex.limpezas == 2 and ex.apagadas == 1
    assert list(tmp_path.iterdir()) == [] and ab.em_uso() == 0 and ab.em_quarentena() == 0


def test_excecao_do_chamador_sobe_como_esta_e_limpa(tmp_path):
    ex = ExecutorFalso(["pronto:1"], tmp_path)
    registros = []
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    with pytest.raises(ZeroDivisionError):
        with ab.abrir(PDF, "p"):
            1 / 0
    assert ex.limpezas == 1 and list(tmp_path.iterdir()) == [] and ab.em_uso() == 0
    assert registros[-1]["resultado"] == "interrompido" and registros[-1]["paginas"] == 1


def test_interrupcao_sobe_e_limpa(tmp_path, monkeypatch):
    def interrompe(*argumentos):
        raise KeyboardInterrupt

    monkeypatch.setattr(modulo_abridor, "validar_saida", interrompe)
    ex = ExecutorFalso(["pronto:1"], tmp_path)
    registros = []
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    with pytest.raises(KeyboardInterrupt):
        with ab.abrir(PDF, "p"):
            pass
    assert ex.limpezas == 1 and list(tmp_path.iterdir()) == [] and ab.em_uso() == 0
    assert registros[-1]["resultado"] == "interrompido"


# A mais: limpeza que falha


def test_limpeza_que_falha_uma_vez_e_tentada_de_novo(tmp_path):
    ex = ExecutorFalso(["pronto:1"], tmp_path, falhas_na_limpeza=1)
    registros = []
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    with ab.abrir(PDF, "p"):
        pass
    assert ex.limpezas == 2 and list(tmp_path.iterdir()) == [] and ab.em_uso() == 0
    assert [r["evento"] for r in registros] == ["abrir"]


def test_vaga_volta_quando_a_limpeza_falha(tmp_path):
    registros = []
    ex = ExecutorFalso(["pronto:1"], tmp_path, falhas_na_limpeza=2)
    ab = Abridor(ex, Limites(simultaneos=1), registrar=registros.append)
    with ab.abrir(PDF, "p1"):
        pass                                   # a falha da limpeza não escapa
    assert ex.limpezas == 2 and ab.em_uso() == 0
    assert [r["evento"] for r in registros] == ["limpeza_falhou", "abrir"]
    assert registros[0] == {"evento": "limpeza_falhou", "pedido": "p1", "vaga": 0}
    assert set(registros[0]) <= CAMPOS_DO_REGISTRO
    assert registros[1]["resultado"] == "aberto"
    # A sobra fica para a varredura da partida; a vaga única voltou.
    assert [p.name for p in tmp_path.iterdir()] == ["maquina-0000"]
    with ab.abrir(PDF, "p2") as a:
        assert a.total_paginas == 1
    assert ex.vagas == [0, 0] and ab.em_uso() == 0


# A mais: falha da limpeza de dentro do `executar` (qualquer erro leva a execução)


def test_falha_da_limpeza_dentro_do_executar_e_tentada_de_novo(tmp_path):
    ex = ExecutorFalso(["excecao", "pronto:1"], tmp_path, falhas_na_limpeza=1)
    registros = []
    ab = Abridor(ex, Limites(simultaneos=1), registrar=registros.append)
    with pytest.raises(Recusa) as e:
        with ab.abrir(PDF, "p1"):
            pass
    assert e.value.motivo == "nao_abriu" and isinstance(e.value.__cause__, PermissionError)
    assert ex.limpezas == 2 and ex.apagadas == 1 and list(tmp_path.iterdir()) == []
    assert ab.em_quarentena() == 0 and ab.em_uso() == 0      # a limpeza fechou
    assert [r["evento"] for r in registros] == ["abrir"]
    with ab.abrir(PDF, "p2") as a:
        assert a.total_paginas == 1
    assert ex.vagas == [0, 0]


def test_falha_da_limpeza_dentro_do_executar_que_nao_fecha_poe_em_quarentena(tmp_path):
    # O caso do revisor: `excecao` com a limpeza falhando. Antes, sobrava `maquina-0000`
    # em silêncio e a vaga voltava, talvez com um processo vivo no uid dela.
    ex = ExecutorFalso(["excecao"], tmp_path, falhas_na_limpeza=2)
    registros = []
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    assert _tentar(ab, PDF, "p1") == "nao_abriu"
    assert ex.limpezas == 2 and [p.name for p in tmp_path.iterdir()] == ["maquina-0000"]
    assert ab.em_quarentena() == 1 and ab.em_uso() == 0
    assert [r["evento"] for r in registros] == ["limpeza_falhou", "vaga_em_quarentena", "abrir"]
    assert registros[0] == {"evento": "limpeza_falhou", "pedido": "p1", "vaga": 0}


def test_execucao_achada_na_cadeia_de_excecoes(tmp_path):
    base = ExecutorFalso(["excecao"], tmp_path, falhas_na_limpeza=1)

    class Embrulha:
        def executar(self, **argumentos):
            try:
                return base.executar(**argumentos)
            except Exception as erro:
                raise ValueError("embrulho de teste") from erro

    ab = Abridor(Embrulha(), LIMITES, registrar=[].append)
    assert _tentar(ab, PDF, "p") == "nao_abriu"
    assert base.limpezas == 2 and list(tmp_path.iterdir()) == [] and ab.em_quarentena() == 0


def test_erro_sem_execucao_nao_tenta_de_novo_nem_poe_em_quarentena(tmp_path):
    class SemExecucao:
        def executar(self, **argumentos):
            raise RuntimeError("de teste, sem execução")

    registros = []
    ab = Abridor(SemExecucao(), Limites(simultaneos=1), registrar=registros.append)
    assert _tentar(ab, PDF, "p") == "nao_abriu"
    assert ab.em_quarentena() == 0 and ab.em_uso() == 0
    assert [r["evento"] for r in registros] == ["abrir"]


# A mais: tipo do `pdf` e a vaga entre pegar e o `try`


@pytest.mark.parametrize("pdf", [None, "%PDF-1.7 texto", memoryview(PDF), 123, [37, 80]])
def test_pdf_que_nao_e_bytes_e_tipo_nao_aceito(tmp_path, pdf):
    ex = ExecutorFalso(["pronto:1"], tmp_path)
    registros = []
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    with pytest.raises(Recusa, match="tipo_nao_aceito"):
        with ab.abrir(pdf, "p"):
            pass
    assert ex.chamadas == 0 and ab.em_uso() == 0
    (registro,) = registros
    assert set(registro) == CAMPOS_DO_REGISTRO and registro["motivo"] == "tipo_nao_aceito"
    assert registro["bytes_entrada"] is None and registro["vaga"] is None


def test_bytearray_e_aceito(tmp_path):
    ab = Abridor(ExecutorFalso(["pronto:1"], tmp_path), LIMITES, registrar=[].append)
    with ab.abrir(bytearray(PDF), "p") as a:
        assert a.total_paginas == 1


@pytest.mark.parametrize("erro,esperado", [(KeyboardInterrupt, KeyboardInterrupt),
                                           (RuntimeError, Recusa)])
def test_nada_entre_pegar_a_vaga_e_o_try_vaza_a_vaga(tmp_path, monkeypatch, erro, esperado):
    # A primeira medida de tempo depois de pegar a vaga (a do tempo na fila) quebra.
    medir_de_verdade = modulo_abridor._ms
    chamadas = []

    def medir_que_quebra(inicio):
        chamadas.append(inicio)
        if len(chamadas) == 1:
            raise erro("de teste")
        return medir_de_verdade(inicio)

    monkeypatch.setattr(modulo_abridor, "_ms", medir_que_quebra)
    ab = Abridor(ExecutorFalso(["pronto:1"], tmp_path), Limites(simultaneos=1),
                 registrar=[].append)
    with pytest.raises(esperado):
        with ab.abrir(PDF, "p"):
            pass
    assert ab.em_uso() == 0 and ab.na_fila() == 0 and list(tmp_path.iterdir()) == []


# A mais: máquina virtual que não morreu (quarentena da vaga)


def test_maquina_que_nao_morreu_vira_nao_abriu_e_a_vaga_fica_em_quarentena(tmp_path):
    # O executor levanta `MaquinaNaoMorreu` depois de tentar a própria limpeza. O
    # processo pode continuar vivo com o uid da vaga: ela não volta mais.
    ex = ExecutorFalso(["nao_morreu", "pronto:1"], tmp_path)
    registros = []
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    with pytest.raises(Recusa) as e:
        with ab.abrir(PDF, "p1"):
            pass
    assert e.value.motivo == "nao_abriu" and isinstance(e.value.__cause__, MaquinaNaoMorreu)
    assert ab.em_quarentena() == 1 and ab.em_uso() == 0 and ab.na_fila() == 0
    eventos = [r["evento"] for r in registros]
    assert eventos == ["vaga_em_quarentena", "abrir"]
    assert registros[0] == {"evento": "vaga_em_quarentena", "pedido": "p1", "vaga": 0}
    assert registros[1]["resultado"] == "recusa" and registros[1]["motivo"] == "nao_abriu"
    for i in range(3):                                 # a vaga 0 nunca mais é usada
        with ab.abrir(PDF, f"p{i + 2}") as a:
            assert a.total_paginas == 1
    assert ex.vagas == [0, 1, 1, 1] and ab.em_quarentena() == 1


def test_abridor_tenta_limpar_de_novo_pela_execucao_da_excecao(tmp_path):
    # O `limpar` de dentro do `executar` falha; a exceção carrega a execução, e o
    # abridor tenta de novo por ela. A vaga fica em quarentena mesmo assim.
    ex = ExecutorFalso(["nao_morreu"], tmp_path, falhas_na_limpeza=1,
                       erro_na_limpeza=MaquinaNaoMorreu)
    ab = Abridor(ex, LIMITES, registrar=[].append)
    assert _tentar(ab, PDF, "p1") == "nao_abriu"
    assert ex.limpezas == 2 and list(tmp_path.iterdir()) == []
    assert ab.em_quarentena() == 1 and ab.em_uso() == 0


def test_limpeza_pela_execucao_da_excecao_que_falha_de_novo(tmp_path):
    registros = []
    ex = ExecutorFalso(["nao_morreu"], tmp_path, falhas_na_limpeza=5,
                       erro_na_limpeza=MaquinaNaoMorreu)
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    assert _tentar(ab, PDF, "p1") == "nao_abriu"
    assert ex.limpezas == 2                            # a do executor e uma do abridor
    assert [p.name for p in tmp_path.iterdir()] == ["maquina-0000"]
    assert ab.em_quarentena() == 1 and ab.em_uso() == 0
    assert sorted(r["evento"] for r in registros) == ["abrir", "limpeza_falhou",
                                                      "vaga_em_quarentena"]


def test_maquina_que_nao_morreu_sem_execucao_na_excecao(tmp_path):
    class SemExecucao:
        def executar(self, **argumentos):
            raise MaquinaNaoMorreu("de teste, sem execução")

    ab = Abridor(SemExecucao(), LIMITES, registrar=[].append)
    assert _tentar(ab, PDF, "p") == "nao_abriu"
    assert ab.em_quarentena() == 1 and ab.em_uso() == 0


def test_maquina_que_nao_morreu_escondida_na_cadeia_de_excecoes(tmp_path):
    # Outra falha por cima de `MaquinaNaoMorreu` (no `__context__`) também põe em quarentena.
    class Encadeado:
        def executar(self, **argumentos):
            try:
                raise MaquinaNaoMorreu("de teste")
            except MaquinaNaoMorreu:
                raise OSError(errno.EBUSY, "cgroup ocupado de teste")

    ab = Abridor(Encadeado(), LIMITES, registrar=[].append)
    assert _tentar(ab, PDF, "p") == "nao_abriu"
    assert ab.em_quarentena() == 1


def test_outras_falhas_nao_poem_em_quarentena(tmp_path):
    ex = ExecutorFalso(["excecao", "lixo", "sem_saida", "prazo", "sem_memoria"], tmp_path,
                       falhas_na_limpeza=1)
    ab = Abridor(ex, Limites(simultaneos=1), registrar=[].append)
    for _ in range(5):
        _tentar(ab, PDF, "p")
    assert ab.em_quarentena() == 0 and ex.vagas == [0] * 5


def test_maquina_que_nao_morreu_na_limpeza_do_abridor(tmp_path):
    registros = []
    ex = ExecutorFalso(["pronto:1"], tmp_path, falhas_na_limpeza=2,
                       erro_na_limpeza=MaquinaNaoMorreu)
    ab = Abridor(ex, LIMITES, registrar=registros.append)
    with ab.abrir(PDF, "p1") as a:
        assert a.total_paginas == 1                    # nada escapa ao sair
    assert ex.limpezas == 2 and ab.em_uso() == 0 and ab.em_quarentena() == 1
    assert [r["evento"] for r in registros] == ["limpeza_falhou", "vaga_em_quarentena",
                                                "abrir"]
    assert registros[2]["resultado"] == "aberto"


def test_todas_as_vagas_em_quarentena_dao_sem_vaga(tmp_path):
    ex = ExecutorFalso(["nao_morreu", "pronto:1"], tmp_path)
    registros = []
    ab = Abridor(ex, Limites(simultaneos=1), registrar=registros.append)
    assert _tentar(ab, PDF, "p1") == "nao_abriu"
    assert ab.em_quarentena() == 1 and ab.admitir() is False   # o serviço responde 503
    erros = []

    def outro_pedido():
        try:
            with ab.abrir(PDF, "p2"):
                pass
        except BaseException as erro:
            erros.append(erro)

    # Numa linha à parte: se `SemVaga` faltar, o teste falha em vez de esperar para sempre.
    linha = threading.Thread(target=outro_pedido, daemon=True)
    linha.start()
    linha.join(timeout=5)
    assert not linha.is_alive() and len(erros) == 1 and isinstance(erros[0], SemVaga)
    assert ex.chamadas == 1 and ab.na_fila() == 0 and ab.em_uso() == 0
    assert registros[-1]["resultado"] == "sem_vaga" and registros[-1]["motivo"] is None
    assert not isinstance(SemVaga("x"), Recusa)


def test_quem_espera_recebe_sem_vaga_quando_a_ultima_entra_em_quarentena(tmp_path):
    solta = threading.Event()
    ex = ExecutorFalso(["nao_morreu"], tmp_path, bloquear=solta)
    ab = Abridor(ex, Limites(simultaneos=1), registrar=[].append)
    resultados = {}

    def um_pedido(nome):
        try:
            with ab.abrir(PDF, nome):
                resultados[nome] = "aberto"
        except Recusa as recusa:
            resultados[nome] = recusa.motivo
        except SemVaga:
            resultados[nome] = "sem_vaga"

    primeiro = threading.Thread(target=um_pedido, args=("p1",), daemon=True)
    primeiro.start()
    _esperar(lambda: ex.chamadas == 1)
    # Dois esperando: todos precisam acordar, não só um.
    esperando = [threading.Thread(target=um_pedido, args=(nome,), daemon=True)
                 for nome in ("p2", "p3")]
    for linha in esperando:
        linha.start()
    try:
        _esperar(lambda: ab.na_fila() == 2)
    finally:
        solta.set()
    for linha in [primeiro] + esperando:
        linha.join(timeout=10)
    assert not any(linha.is_alive() for linha in [primeiro] + esperando)
    assert resultados == {"p1": "nao_abriu", "p2": "sem_vaga", "p3": "sem_vaga"}
    assert ex.chamadas == 1
    assert ab.na_fila() == 0 and ab.em_uso() == 0 and ab.em_quarentena() == 1


def test_admissao_desconta_a_quarentena(tmp_path):
    ab = Abridor(ExecutorFalso(["nao_morreu"], tmp_path), Limites(simultaneos=2, espera_max=1),
                 registrar=[].append)
    assert _tentar(ab, PDF, "p") == "nao_abriu" and ab.em_quarentena() == 1
    assert [ab.admitir() for _ in range(3)] == [True, True, False]


def test_recusa_continua_recusa_quando_a_limpeza_falha(tmp_path):
    ex = ExecutorFalso(["lixo"], tmp_path, falhas_na_limpeza=2)
    ab = Abridor(ex, Limites(simultaneos=1), registrar=[].append)
    assert _tentar(ab, PDF, "p") == "nao_abriu"
    assert ab.em_uso() == 0


# A mais: com o executor de verdade (jaula montada no disco, processo falso, sem cgroup)

LIMITES_DA_JAULA = Limites(saida_max_bytes=64 * 1024, tempo_s=0.2)


class _ProcessoQueJaSaiu:
    pid = 4241

    def poll(self):
        return 0

    def kill(self):
        pass

    def wait(self, timeout=None):
        return 0


class _ProcessoPreso:
    """Nunca sai; `wait` com prazo estoura (sem prazo, o teste falha)."""

    pid = 4242

    def __init__(self):
        self.esperas = []

    def poll(self):
        return None

    def kill(self):
        pass

    def wait(self, timeout=None):
        self.esperas.append(timeout)
        if timeout is None:
            raise AssertionError("espera sem prazo: o serviço ficaria preso aqui")
        raise subprocess.TimeoutExpired("firecracker", timeout)


@pytest.fixture
def executor_de_verdade(tmp_path, monkeypatch):
    # Sem root e no Windows: `chown` e `chmod` viram nada, como em test_executor.py.
    monkeypatch.setattr(os, "chown", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(os, "chmod", lambda *a, **k: None)
    versao = tmp_path / "versao"
    versao.mkdir()
    (versao / "vmlinux").write_bytes(b"nucleo ficticio")
    (versao / "raiz.ext4").write_bytes(b"raiz ficticia")

    def fabricar(ao_lancar):
        return ExecutorFirecracker(versao=versao, base_jaulas=tmp_path / "jaulas",
                                   raiz_cgroup=None, lancar=lambda cmd, **_: ao_lancar(list(cmd)))

    return fabricar


def _jaulas(tmp_path):
    return tmp_path / "jaulas" / "firecracker"


def test_com_o_executor_de_verdade_entrega_e_apaga_a_jaula(tmp_path, executor_de_verdade):
    def ao_lancar(cmd):
        saida = _jaulas(tmp_path) / cmd[cmd.index("--id") + 1] / "root" / "saida.img"
        corpo = cabecalho_do_quadro(2, 1, 1, 1, 200) + bytes(6)
        with open(saida, "r+b") as arquivo:
            arquivo.write(bloco_de_estado(1, None, 1, len(corpo)) + corpo)
        return _ProcessoQueJaSaiu()

    ab = Abridor(executor_de_verdade(ao_lancar), LIMITES_DA_JAULA, registrar=[].append)
    with ab.abrir(PDF, "p") as a:
        assert a.total_paginas == 1 and a.caminho.exists()
        with open(a.caminho, "rb") as arquivo:
            arquivo.seek(a.inicio)
            assert hashlib.sha256(arquivo.read(a.tamanho)).hexdigest() == a.sha256
    assert not a.caminho.exists() and list(_jaulas(tmp_path).iterdir()) == []
    assert ab.em_uso() == 0 and ab.em_quarentena() == 0


def test_com_o_executor_de_verdade_maquina_presa_vai_para_quarentena(tmp_path,
                                                                    executor_de_verdade):
    presos = []

    def ao_lancar(cmd):
        presos.append(_ProcessoPreso())
        return presos[-1]

    registros = []
    ab = Abridor(executor_de_verdade(ao_lancar), dataclasses.replace(LIMITES_DA_JAULA, simultaneos=1),
                 registrar=registros.append)
    with pytest.raises(Recusa) as e:
        with ab.abrir(PDF, "p"):
            pass
    assert e.value.motivo == "nao_abriu" and isinstance(e.value.__cause__, MaquinaNaoMorreu)
    assert e.value.__cause__.execucao is not None              # o contrato com a Tarefa 7
    # Supervisão, limpeza do executor e a nova tentativa do abridor, todas com prazo.
    assert len(presos) == 1 and len(presos[0].esperas) == 3
    assert all(prazo is not None for prazo in presos[0].esperas)
    assert ab.em_quarentena() == 1 and ab.em_uso() == 0 and ab.admitir() is False
    assert list(_jaulas(tmp_path).iterdir()) == []               # a jaula saiu mesmo assim
    assert [r["evento"] for r in registros] == ["limpeza_falhou", "vaga_em_quarentena", "abrir"]


# A mais: registros


def test_registro_de_um_pedido_aberto(tmp_path):
    registros = []
    ab = Abridor(ExecutorFalso(["pronto:2"], tmp_path), LIMITES, registrar=registros.append)
    with ab.abrir(PDF, "abc-1") as a:
        tamanho = a.tamanho
    (registro,) = registros
    assert registro["evento"] == "abrir" and registro["pedido"] == "abc-1"
    assert registro["resultado"] == "aberto" and registro["motivo"] is None
    assert registro["paginas"] == 2 and registro["bytes_saida"] == tamanho
    assert registro["bytes_entrada"] == len(PDF) and registro["vaga"] == 0
    assert registro["encerramento"] == "estado"
    for campo in ("ms_fila", "ms_maquina", "ms_total"):
        assert isinstance(registro[campo], int) and registro[campo] >= 0


def test_valores_dos_registros(tmp_path):
    registros = []
    ab = Abridor(ExecutorFalso(TODOS, tmp_path), LIMITES, registrar=registros.append)
    for i in range(len(TODOS)):
        _tentar(ab, PDF, f"p{i}")
    _tentar(ab, b"nada", "tipo")
    assert {r["evento"] for r in registros} == {"abrir", "vaga_em_quarentena"}
    registros = [r for r in registros if r["evento"] == "abrir"]
    assert len(registros) == len(TODOS) + 1
    for registro in registros:
        assert registro["resultado"] in RESULTADOS
        assert registro["motivo"] is None or registro["motivo"] in MOTIVOS
        assert registro["encerramento"] is None or registro["encerramento"] in COMO
        for campo in CAMPOS_INTEIROS:
            valor = registro[campo]
            assert valor is None or (isinstance(valor, int) and not isinstance(valor, bool))
    assert registros[-1]["motivo"] == "tipo_nao_aceito" and registros[-1]["vaga"] is None


def test_registrar_em_saida_padrao(monkeypatch):
    escritas = []

    class Saida:
        def write(self, texto):
            escritas.append(("write", texto))

        def flush(self):
            escritas.append(("flush", None))

    monkeypatch.setattr(sys, "stdout", Saida())
    evento = {"vaga": 1, "pedido": "ação-1", "evento": "abrir"}
    registrar_em_saida_padrao(evento)
    texto = "".join(t for tipo, t in escritas if tipo == "write")
    assert texto == json.dumps(evento, ensure_ascii=False, sort_keys=True) + "\n"
    assert texto.count("\n") == 1 and "ação-1" in texto
    assert escritas[-1] == ("flush", None)


def test_registro_que_falha_nao_derruba_o_pedido(tmp_path):
    def quebra(evento):
        raise OSError(errno.EPIPE, "saída padrão fechada")

    ex = ExecutorFalso(["pronto:1", "lixo"], tmp_path)
    ab = Abridor(ex, LIMITES, registrar=quebra)
    with ab.abrir(PDF, "p") as a:
        assert a.total_paginas == 1
    assert _tentar(ab, PDF, "p") == "nao_abriu"
    assert _tentar(ab, b"", "p") == "tipo_nao_aceito"
    assert ab.em_uso() == 0 and list(tmp_path.iterdir()) == []


# A mais: admissão e construção


def test_admissao_com_os_limites_iniciais(tmp_path):
    ab = Abridor(ExecutorFalso(["pronto:1"], tmp_path), LIMITES, registrar=[].append)
    assert [ab.admitir() for _ in range(7)] == [True] * 6 + [False]
    for _ in range(6):
        ab.liberar()
    assert ab.admitir() is True


def test_liberar_sem_admitir_falha(tmp_path):
    ab = Abridor(ExecutorFalso(["pronto:1"], tmp_path), LIMITES, registrar=[].append)
    with pytest.raises(RuntimeError):
        ab.liberar()
    assert ab.admitir() is True
    ab.liberar()
    with pytest.raises(RuntimeError):
        ab.liberar()


def test_abrir_nao_depende_da_admissao(tmp_path):
    # Admissão é do serviço; o abridor sozinho só limita as vagas.
    ab = Abridor(ExecutorFalso(["pronto:1"], tmp_path), Limites(simultaneos=1, espera_max=0),
                 registrar=[].append)
    assert ab.admitir() is True and ab.admitir() is False
    with ab.abrir(PDF, "p") as a:
        assert a.total_paginas == 1


def test_dpi_dos_limites_chega_a_entrada_e_a_conferencia(tmp_path):
    lim = dataclasses.replace(LIMITES, dpi=150)
    ex = ExecutorFalso(["pronto:1"], tmp_path)
    with Abridor(ex, lim, registrar=[].append).abrir(PDF, "p") as a:
        assert a.total_paginas == 1
    assert ler_pedido(ex.entradas[0][:512]).dpi == 150 and LIMITES.dpi == 200


def test_sem_vaga_nenhuma_falha_na_construcao(tmp_path):
    with pytest.raises(ValueError):
        Abridor(ExecutorFalso(["pronto:1"], tmp_path), Limites(simultaneos=0), registrar=[].append)
