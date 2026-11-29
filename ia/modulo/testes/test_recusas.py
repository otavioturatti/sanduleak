"""Tarefa 9 do módulo: as recusas depois da porta apagam o original e tudo o que já foi gerado.

A caixa recusa, corta a resposta no meio, manda um quadro com lado 6000, um byte a mais, total de
páginas diferente do cabeçalho ou isolamento que não é `microvm`: o documento vira `recusado` com o
motivo certo, e o original, os quadros, os PNG já montados e a cópia limpa somem (foco 3 da revisão).
Só bytes sintéticos e os PDFs fictícios do lote L-20261121-04, lidos como bytes.
"""
from __future__ import annotations

import pytest

pytest.importorskip("cryptography", reason="requer cryptography")

import contextlib  # noqa: E402
import hashlib  # noqa: E402
import io  # noqa: E402
from collections.abc import Callable  # noqa: E402

from ia.modulo import comandante as modulo_comandante  # noqa: E402
from ia.modulo.clientes import ErroDoModulo, RespostaDaCaixa  # noqa: E402
from ia.modulo.testes.conftest import esperar  # noqa: E402
from ia.modulo.testes.falsos import VERSAO_DA_CAIXA_FALSA, quadros_sinteticos  # noqa: E402


def sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


@pytest.mark.parametrize("comportamento,motivo", [
    ("recusa:senha_de_abertura", "senha_de_abertura"), ("recusa:paginas_demais", "paginas_demais"),
    ("recusa:tempo_esgotado", "tempo_esgotado"), ("recusa:memoria_esgotada", "memoria_esgotada"),
    ("recusa:grande_demais", "grande_demais"), ("recusa:inventada", "nao_abriu"),
    ("quadro:lado_6000", "pagina_grande_demais"), ("quadro:total_101", "paginas_demais"),
    ("quadro:truncado", "nao_abriu"), ("quadro:sobra", "nao_abriu"), ("quadro:sequencia", "nao_abriu"),
    ("quadro:sha_errado", "nao_abriu"), ("quadro:isolamento_processo", "nao_abriu"), ("cai_no_meio", "nao_abriu"),
    # A mais: X-Total-Paginas diferente do total dos quadros, e a caixa que recusa com motivo do contrato
    # que não é dela.
    ("quadro:total_paginas_diferente", "nao_abriu"), ("recusa:limite_diario", "nao_abriu")])
def test_recusa_apaga_tudo(comandante_iniciado, caixa_falsa, laudos, comportamento, motivo):
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3; caixa_falsa.comportamentos.append(comportamento)
    p = comandante_iniciado.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(comandante_iniciado, p, "recusado")
    g = comandante_iniciado.guarda
    assert comandante_iniciado.documento(p).recusa == motivo
    assert g.listar("originais/") == [] and g.listar(f"leituras/{p}/") == []
    assert [e.tipo for e in comandante_iniciado.diario.eventos(p)][-1] == "recusado"
    assert comandante_iniciado.png(p, 1) is None and comandante_iniciado.copia_limpa(p) is None
    assert comandante_iniciado.estados_das_paginas(p) == {} and comandante_iniciado.resultado(p, 1) is None
    assert comandante_iniciado.cotas.falhas_seguidas("conta-a") == 1


def test_imagens_grandes_demais(comandante_iniciado, caixa_falsa, laudos, monkeypatch):
    # A soma dos PNG é limitada antes da cópia limpa (o pico dela é cerca de duas vezes o PDF).
    linhas: list[dict] = []
    monkeypatch.setattr(comandante_iniciado, "_registrar", linhas.append)
    um_png = len(modulo_comandante.pontos_para_png(*_par(quadros_sinteticos(1)[0])))
    monkeypatch.setattr(modulo_comandante, "IMAGENS_MAX_BYTES", 2 * um_png)
    caixa_falsa.paginas_por_sha[sha(laudos[0])] = 3
    p = comandante_iniciado.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(comandante_iniciado, p, "recusado")
    assert comandante_iniciado.documento(p).recusa == "memoria_esgotada"
    assert comandante_iniciado.guarda.listar(f"leituras/{p}/") == []
    assert comandante_iniciado.guarda.listar("originais/") == []
    assert {"evento": "recusado", "protocolo": p, "recusa": "memoria_esgotada",
            "motivo": "imagens_grandes_demais"} in linhas


def test_limite_das_imagens_e_meio_gibibyte():
    assert modulo_comandante.IMAGENS_MAX_BYTES == 512 * 1024 * 1024


def _par(quadro: bytes):
    from ia.comum.pontos import TAMANHO_CABECALHO, ler_cabecalho

    return ler_cabecalho(quadro), quadro[TAMANHO_CABECALHO:]


# Uma caixa de mentira no lugar do cliente: entrega quadros certos, mas com o fluxo sem `verificado`, ou
# com o SHA-256 anunciado diferente, ou levanta um erro do próprio módulo. O cliente de verdade já
# confere isso; aqui se prova que o comandante confere também.

class FluxoDeMentira(io.BytesIO):
    def __init__(self, dados: bytes, verificado: bool):
        super().__init__(dados)
        self._verificado = verificado

    @property
    def verificado(self) -> bool:
        return self._verificado and self.tell() == len(self.getbuffer())


class CaixaDeMentira:
    def __init__(self, quadros: list[bytes], *, verificado: bool = True, sha_anunciado: str | None = None,
                 erros: list[BaseException] | None = None):
        self.quadros, self.verificado, self.sha_anunciado = quadros, verificado, sha_anunciado
        self.erros = list(erros or [])
        self.pedidos = 0

    @contextlib.contextmanager
    def abrir(self, pdf, pedido, *, ao_conectar=None):
        self.pedidos += 1
        if self.erros:
            raise self.erros.pop(0)
        if ao_conectar is not None:
            ao_conectar()
        corpo = b"".join(self.quadros)
        yield RespostaDaCaixa(len(self.quadros), VERSAO_DA_CAIXA_FALSA, self.sha_anunciado or sha(corpo),
                              FluxoDeMentira(corpo, self.verificado))

    def saude(self) -> bool:
        return True

    def versao(self) -> dict:
        return {"versao": VERSAO_DA_CAIXA_FALSA}


def test_sem_verificado_nao_abre(comandante_iniciado, laudos):
    # O iterador de quadros acaba sem erro, mas o fluxo não diz `verificado`: nao_abriu.
    comandante_iniciado.caixa = CaixaDeMentira(quadros_sinteticos(2), verificado=False)
    p = comandante_iniciado.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(comandante_iniciado, p, "recusado")
    assert comandante_iniciado.documento(p).recusa == "nao_abriu"
    assert comandante_iniciado.guarda.listar(f"leituras/{p}/") == []


def test_comandante_soma_o_sha_dos_quadros(comandante_iniciado, laudos):
    comandante_iniciado.caixa = CaixaDeMentira(quadros_sinteticos(2), sha_anunciado="0" * 64)
    p = comandante_iniciado.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(comandante_iniciado, p, "recusado")
    assert comandante_iniciado.documento(p).recusa == "nao_abriu"


def test_caixa_de_mentira_certa_abre(comandante_iniciado, laudos):
    # Controle dos dois testes acima: com `verificado` e o SHA-256 certo, o documento abre.
    comandante_iniciado.caixa = CaixaDeMentira(quadros_sinteticos(2))
    p = comandante_iniciado.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(comandante_iniciado, p, "pronto")


def test_erro_do_modulo_na_caixa_nao_recusa(iniciar_comandante, laudos):
    linhas: list[dict] = []
    c = iniciar_comandante(registrar=linhas.append)
    c.caixa = CaixaDeMentira(quadros_sinteticos(1), erros=[ErroDoModulo("conexao_local", 24),
                                                           ErroDoModulo("pedido_invalido")])
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto")
    assert c.caixa.pedidos == 3 and c.documento(p).quedas == 0
    assert {"evento": "erro_interno", "protocolo": p, "motivo": "conexao_local"} in linhas
    assert {"evento": "erro_interno", "protocolo": p, "motivo": "pedido_invalido"} in linhas


# R33: um erro que se repete no mesmo documento não o prende em `abrindo` nem em `lendo`.

def test_original_corrompido_recusa_na_hora(iniciar_comandante, caixa_falsa, laudos, tmp_path):
    linhas: list[dict] = []
    c = iniciar_comandante(registrar=linhas.append)
    caixa_falsa.desligar()
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    nome = c.documento(p).nome_original
    arquivo = tmp_path / "guarda" / "objetos" / nome
    bruto = bytearray(arquivo.read_bytes())
    bruto[-1] ^= 0x01  # um bit trocado nos dados cifrados: a guarda não decifra mais
    arquivo.write_bytes(bytes(bruto))
    caixa_falsa.ligar()
    esperar(c, p, "recusado")
    assert c.documento(p).recusa == "nao_abriu" and caixa_falsa.pedidos == []  # nada foi à caixa
    assert c.guarda.listar("originais/") == [] and c.guarda.listar(f"leituras/{p}/") == []
    # Na hora: na primeira tentativa, sem passar pelo teto de erros seguidos.
    assert not any(l.get("evento") == "erro_interno" and l.get("protocolo") == p for l in linhas)
    assert {"evento": "recusado", "protocolo": p, "recusa": "nao_abriu", "motivo": "guarda_falhou"} in linhas


def _falha_ao_gravar(guarda, monkeypatch, trecho: str, vezes: int | None,
                     erro: Callable[[], BaseException] = lambda: OSError(28, "disco cheio")) -> list[str]:
    """`guarda.gravar` levanta `erro()` (OSError, se não dado) para nomes com `trecho`: as primeiras `vezes`
    vezes, ou sempre (None)."""
    gravar = guarda.gravar
    falhas: list[str] = []

    def gravar_que_falha(nome, dados):
        if trecho in nome and (vezes is None or len(falhas) < vezes):
            falhas.append(nome)
            raise erro()
        return gravar(nome, dados)

    monkeypatch.setattr(guarda, "gravar", gravar_que_falha)
    return falhas


def _erros_da_caixa(n: int) -> list[BaseException]:
    """Erros vindos da caixa que nenhum tratador próprio reconhece: vão ao tratador genérico e contam no teto."""
    return [RuntimeError("a caixa respondeu o que ninguém espera") for _ in range(n)]


def test_erro_repetido_na_abertura_recusa(iniciar_comandante, laudos):
    # R36: erro vindo da caixa continua contando no teto de 5.
    linhas: list[dict] = []
    c = iniciar_comandante(registrar=linhas.append)
    c.caixa = CaixaDeMentira(quadros_sinteticos(3), erros=_erros_da_caixa(10))
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "recusado", prazo_s=30)
    assert c.documento(p).recusa == "nao_abriu" and c.caixa.pedidos == 5
    assert c.guarda.listar("originais/") == [] and c.guarda.listar(f"leituras/{p}/") == []
    assert sum(1 for l in linhas if l.get("evento") == "erro_interno" and l.get("protocolo") == p) == 5
    assert {"evento": "recusado", "protocolo": p, "recusa": "nao_abriu", "motivo": "erro_inesperado"} in linhas


def _quebrar_na_leitura(c, monkeypatch, vezes: int, onde: str) -> list[int]:
    """A leitura (página 1 ou a conferência) levanta um erro que nenhum tratador próprio reconhece."""
    from ia.comum.pontos import ler_cabecalho

    chamadas: list[int] = []
    if onde == "leitura":
        ler_pagina = c.leitura.ler_pagina

        def ler_que_quebra(quadro):
            if ler_cabecalho(quadro).pagina == 1 and len(chamadas) < vezes:
                chamadas.append(1)
                raise RuntimeError("a leitura respondeu o que ninguém espera")
            return ler_pagina(quadro)

        monkeypatch.setattr(c.leitura, "ler_pagina", ler_que_quebra)
    else:
        conferir = c.leitura.conferir_documento

        def conferir_que_quebra(cabecalhos):
            if len(chamadas) < vezes:
                chamadas.append(1)
                raise RuntimeError("a leitura respondeu o que ninguém espera")
            return conferir(cabecalhos)

        monkeypatch.setattr(c.leitura, "conferir_documento", conferir_que_quebra)
    return chamadas


@pytest.mark.parametrize("onde", ["abertura", "leitura", "conferencia"])
def test_erro_passageiro_nao_recusa(iniciar_comandante, laudos, monkeypatch, onde):
    # Quatro erros seguidos que contam no teto e depois tudo certo: nada é recusado e nenhuma página falha.
    c = iniciar_comandante()
    chamadas: list[int] = []
    if onde == "abertura":
        c.caixa = CaixaDeMentira(quadros_sinteticos(1), erros=_erros_da_caixa(4))
    else:
        chamadas = _quebrar_na_leitura(c, monkeypatch, 4, onde)
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto", prazo_s=30)
    assert c.estados_das_paginas(p) == {1: "pronta"}
    assert c.caixa.pedidos == 5 if onde == "abertura" else len(chamadas) == 4
    if onde == "conferencia":
        assert c.conferido(p)["data_coleta"]["situacao"] == "aceitar"  # a conferência de verdade, não a de desistência


def test_tentativa_sem_erro_zera_a_conta(iniciar_comandante, laudos):
    # Três erros, uma tentativa sem erro (a caixa cheia) e mais três erros: nunca cinco seguidos.
    from ia.modulo.clientes import CaixaIndisponivel

    c = iniciar_comandante()
    c.caixa = CaixaDeMentira(quadros_sinteticos(1), erros=_erros_da_caixa(3) + [CaixaIndisponivel("caixa_cheia")]
                             + _erros_da_caixa(3))
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto", prazo_s=30)
    assert c.caixa.pedidos == 8


# R36: erro do próprio módulo (disco, guarda, descritores) fica fora do teto: o documento espera e termina
# quando o erro some, e a saúde do comandante mostra o erro enquanto ele dura.

@pytest.mark.parametrize("onde", ["disco_na_abertura", "disco_na_leitura", "modulo_na_caixa", "modulo_na_conferencia",
                                  "ja_existe_na_guarda", "nome_invalido_na_guarda", "diario_invalido"])
def test_erro_do_proprio_modulo_nao_conta(iniciar_comandante, laudos, monkeypatch, onde):
    from ia.modulo.estado import DiarioInvalido
    from ia.modulo.guarda import JaExiste, NomeInvalido

    linhas: list[dict] = []
    c = iniciar_comandante(registrar=linhas.append)
    vistos: list[object] = []  # o que o comandante mostrava a cada nova tentativa
    if onde == "disco_na_abertura":
        falhas = _falha_ao_gravar(c.guarda, monkeypatch, "/quadros/", 6)
    elif onde == "disco_na_leitura":
        falhas = _falha_ao_gravar(c.guarda, monkeypatch, "/resultado/1.json", 6)
    elif onde == "ja_existe_na_guarda":
        falhas = _falha_ao_gravar(c.guarda, monkeypatch, "/quadros/", 6, lambda: JaExiste("ja_existe"))
    elif onde == "nome_invalido_na_guarda":
        falhas = _falha_ao_gravar(c.guarda, monkeypatch, "/resultado/1.json", 6, lambda: NomeInvalido("nome_invalido"))
    elif onde == "diario_invalido":
        falhas = []
        acrescentar = c.diario.acrescentar

        def diario_que_recusa(protocolo, tipo, dados, quando):
            if tipo == "pagina_enviada" and len(falhas) < 6:
                falhas.append(tipo)
                raise DiarioInvalido("concorrencia")
            return acrescentar(protocolo, tipo, dados, quando)

        monkeypatch.setattr(c.diario, "acrescentar", diario_que_recusa)
    elif onde == "modulo_na_caixa":
        c.caixa = CaixaDeMentira(quadros_sinteticos(1), erros=[ErroDoModulo("conexao_local", 24) for _ in range(6)])
        falhas = c.caixa.erros
    else:
        falhas = []
        conferir = c.leitura.conferir_documento

        def conferir_sem_descritor(cabecalhos):
            if len(falhas) < 6:
                vistos.append(c.erro_do_modulo)
                falhas.append(1)
                raise ErroDoModulo("conexao_local", 24)
            return conferir(cabecalhos)

        monkeypatch.setattr(c.leitura, "conferir_documento", conferir_sem_descritor)
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar(c, p, "pronto", prazo_s=30)
    assert c.estados_das_paginas(p) == {1: "pronta"} and c.documento(p).recusa is None
    erros = [l for l in linhas if l.get("evento") == "erro_interno" and l.get("protocolo") == p]
    assert len(erros) == 6
    assert c.erro_do_modulo is None  # o erro sumiu, a saúde volta
    if onde == "modulo_na_caixa":
        assert falhas == [] and c.caixa.pedidos == 7
    elif onde == "modulo_na_conferencia":
        assert vistos[1:] == ["conexao_local"] * 5  # enquanto durou, o comandante mostrava o erro
        assert c.conferido(p)["data_coleta"]["situacao"] == "aceitar"  # não desistiu da conferência
    else:
        assert len(falhas) == 6


# Os menores da revisão da Tarefa 8, em `recusar`.

def test_recusar_apaga_o_prefixo_mesmo_se_o_original_falhar(comandante, laudos, monkeypatch):
    p = comandante.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    g = comandante.guarda
    nome = comandante.documento(p).nome_original
    g.gravar(f"leituras/{p}/quadros/1", b"quadro ficticio")
    apagar = g.apagar

    def falha_no_original(alvo):
        if alvo == nome:
            raise OSError(5, "falha de disco")
        return apagar(alvo)

    monkeypatch.setattr(g, "apagar", falha_no_original)
    with pytest.raises(OSError):
        comandante.recusar(p, "nao_abriu")
    assert g.listar(f"leituras/{p}/") == []  # o prefixo saiu mesmo assim
    assert comandante.documento(p).recusa == "nao_abriu" and comandante.cotas.falhas_seguidas("conta-a") == 1


def test_recusar_conta_o_desfecho_antes_de_registrar(novo_comandante, laudos):
    vistos: list[int] = []
    c = None

    def registrar(linha):
        if linha.get("evento") == "recusado":
            vistos.append(c.cotas.falhas_seguidas("conta-a"))
            raise RuntimeError("registro quebrado")

    c = novo_comandante(registrar=registrar)
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    with pytest.raises(RuntimeError):
        c.recusar(p, "nao_abriu")
    assert vistos == [1]  # quando o registro saiu, o desfecho já estava contado
    assert c.cotas.falhas_seguidas("conta-a") == 1 and c.guarda.listar("originais/") == []
