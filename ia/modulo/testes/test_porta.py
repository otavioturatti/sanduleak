"""Tarefa 8 do módulo: a porta do comandante (D71, D73).

A porta recebe o arquivo sem abri-lo: confere o tamanho, o tipo pelos 5 primeiros bytes, calcula o
SHA-256 no fluxo, confere a lista de fictícios, conta a cota pela chave opaca da conta e guarda o
original cifrado com nome sorteado. Recusa não guarda nada. Só bytes sintéticos e os PDFs fictícios
do lote L-20261121-04, lidos como bytes.
"""
from __future__ import annotations

import pytest

pytest.importorskip("cryptography", reason="requer cryptography")

import ast  # noqa: E402
import hashlib  # noqa: E402
import inspect  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import uuid  # noqa: E402
from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402

from ia.comum import ficticios  # noqa: E402
from ia.modulo import ConfiguracaoInvalida, registro  # noqa: E402
from ia.modulo import comandante as modulo_comandante  # noqa: E402
from ia.modulo.comandante import Comandante, CorpoIncompleto, Ocupado  # noqa: E402
from ia.modulo.estado import DiarioInvalido  # noqa: E402

GIF = b"GIF89a" + bytes(32)
PASTA_DO_MODULO = Path(modulo_comandante.__file__).resolve().parent
ARQUIVO_DO_COMANDANTE = Path(modulo_comandante.__file__).resolve()


def sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


class FluxoContado(io.BytesIO):
    """Fluxo que anota cada read: (pedido, entregue)."""

    def __init__(self, dados: bytes):
        super().__init__(dados)
        self.leituras: list[tuple[int, int]] = []

    def read(self, n=-1):
        dados = super().read(n)
        self.leituras.append((n, len(dados)))
        return dados

    @property
    def entregue(self) -> int:
        return sum(entregue for _, entregue in self.leituras)


class FluxoQueCai(io.BytesIO):
    """Entrega os primeiros `depois` bytes e, no read seguinte, levanta `erro` (a conexão caiu)."""

    def __init__(self, dados: bytes, depois: int, erro: BaseException):
        super().__init__(dados)
        self.depois, self.erro = depois, erro

    def read(self, n=-1):
        if self.tell() >= self.depois:
            raise self.erro
        return super().read(min(n, self.depois - self.tell()))


class FluxoQueSegura(io.BytesIO):
    """O primeiro read espera `solta` (a aplicação ainda mandando)."""

    def __init__(self, dados: bytes):
        super().__init__(dados)
        self.comecou = threading.Event()
        self.solta = threading.Event()

    def read(self, n=-1):
        self.comecou.set()
        assert self.solta.wait(10)
        return super().read(n)


class SemResumo:
    """Fica no lugar de `hashlib` no comandante: qualquer resumo calculado derruba o teste."""

    def sha256(self, *_args, **_kwargs):
        raise AssertionError("resumo calculado sobre corpo recusado")

    new = sha256


def sem_resumo(m) -> None:
    """Troca, no comandante, `hashlib` e qualquer nome que aponte para uma função de resumo dele.

    Assim o teste pega também quem fizer `from hashlib import sha256` (ou `new`) no comandante.
    """
    substituto = SemResumo()
    m.setattr(modulo_comandante, "hashlib", substituto)
    funcoes = {getattr(hashlib, nome) for nome in hashlib.algorithms_guaranteed if hasattr(hashlib, nome)}
    funcoes.add(hashlib.new)
    for nome, valor in list(vars(modulo_comandante).items()):
        if any(valor is f for f in funcoes):
            m.setattr(modulo_comandante, nome, substituto.sha256)


def test_sem_resumo_pega_o_import_direto(monkeypatch):
    # O próprio substituto pega um `sha256` importado direto no módulo.
    monkeypatch.setattr(modulo_comandante, "sha256", hashlib.sha256, raising=False)
    with monkeypatch.context() as m:
        sem_resumo(m)
        with pytest.raises(AssertionError):
            modulo_comandante.sha256(b"x")
    # E o comandante só importa `hashlib` inteiro, sem apelido nem nomes soltos.
    arvore = ast.parse(ARQUIVO_DO_COMANDANTE.read_text(encoding="utf-8"))
    for no in ast.walk(arvore):
        if isinstance(no, ast.ImportFrom):
            assert no.module != "hashlib"
        if isinstance(no, ast.Import):
            assert all(x.asname is None for x in no.names if x.name == "hashlib")


class Relogio:
    """Relógio parado no meio-dia (UTC-3) do dia pedido."""

    def __init__(self, dia: str):
        self.ajustar(dia)

    def ajustar(self, dia: str) -> None:
        self.instante = datetime.fromisoformat(dia + "T12:00:00-03:00")

    def __call__(self) -> datetime:
        return self.instante


def tipos(c: Comandante, p: str) -> list[str]:
    return [e.tipo for e in c.diario.eventos(p)]


def recebido(c: Comandante, p: str) -> dict:
    primeiro = c.diario.eventos(p)[0]
    assert primeiro.tipo == "recebido"
    return primeiro.dados


# Os dois testes do plano, ao pé da letra.

def test_aceito_fica_recebido_e_cifrado(comandante, laudos, tmp_path):
    p = comandante.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    doc = comandante.documento(p)
    assert doc.recusa is None and doc.nome_original.startswith("originais/") and doc.sha256 == sha(laudos[0])
    disco = b"".join(f.read_bytes() for f in tmp_path.rglob("*") if f.is_file())
    assert laudos[0][:64] not in disco and laudos[0][1000:1064] not in disco
    assert tipos(comandante, p) == ["recebido"]


@pytest.mark.parametrize("corpo,motivo", [(b"", "tipo_nao_aceito"), (b"GIF89a" + bytes(32), "tipo_nao_aceito"),
                                          (b" %PDF-1.7\n", "tipo_nao_aceito"), (b"%PDF-1.7\n" + os.urandom(64), "fora_da_lista_de_ficticios")])
def test_recusas_da_porta(comandante, corpo, motivo):
    p = comandante.receber(io.BytesIO(corpo), len(corpo), "conta-a")
    assert comandante.documento(p).recusa == motivo and comandante.guarda.listar("originais/") == []


# Os pedidos pela tarefa.

def test_tipo_nao_le_o_resto(comandante, monkeypatch):
    corpo = b"GIF89a" + bytes(1024 * 1024)
    fluxo = FluxoContado(corpo)
    sem_resumo(monkeypatch)
    p = comandante.receber(fluxo, len(corpo), "conta-a")
    pedaco = comandante.lim.pedaco_bytes
    assert comandante.documento(p).recusa == "tipo_nao_aceito"
    assert fluxo.leituras[0] == (5, 5)  # os 5 primeiros, e nada além deles para decidir
    assert all(0 < pedido <= pedaco for pedido, _ in fluxo.leituras[1:])  # o resto só em pedaços de descarte
    assert len(fluxo.leituras) == 1 + -(-(len(corpo) - 5) // pedaco)
    assert fluxo.entregue == len(corpo)  # descartado até o fim: a conexão fica em ordem
    assert comandante.guarda.listar("originais/") == []
    assert recebido(comandante, p)["sha256"] is None


def test_grande_demais_descarta_sem_guardar(novo_comandante, laudos, monkeypatch):
    laudo = laudos[0]
    c = novo_comandante(entrada_max_bytes=len(laudo) - 1, pedaco_bytes=4096)
    fluxo = FluxoContado(laudo)
    with monkeypatch.context() as m:
        sem_resumo(m)
        p = c.receber(fluxo, len(laudo), "conta-a")
    doc = c.documento(p)
    assert doc.recusa == "grande_demais" and doc.sha256 is None and doc.nome_original is None
    assert fluxo.entregue == len(laudo) and all(0 < pedido <= 4096 for pedido, _ in fluxo.leituras)
    assert c.guarda.listar("originais/") == [] and tipos(c, p) == ["recebido", "recusado"]
    assert recebido(c, p)["tamanho"] == len(laudo)
    # No limite exato, aceito.
    no_limite = novo_comandante(entrada_max_bytes=len(laudo))
    p2 = no_limite.receber(io.BytesIO(laudo), len(laudo), "conta-a")
    assert no_limite.documento(p2).recusa is None and no_limite.guarda.listar("originais/") != []


def test_limite_diario(novo_comandante, laudos, monkeypatch):
    c = novo_comandante(envios_por_dia=2)
    aceitos = [c.receber(io.BytesIO(laudo), len(laudo), "conta-a") for laudo in laudos[:2]]
    assert [c.documento(p).recusa for p in aceitos] == [None, None]
    fluxo = FluxoContado(laudos[2])
    sem_resumo(monkeypatch)
    p = c.receber(fluxo, len(laudos[2]), "conta-a")
    doc = c.documento(p)
    assert doc.recusa == "limite_diario" and doc.sha256 is None and doc.nome_original is None
    assert tipos(c, p) == ["recebido", "recusado"] and fluxo.entregue == len(laudos[2])
    assert len(c.guarda.listar("originais/")) == 2  # só os dois aceitos
    assert c.cotas.falhas_seguidas("conta-a") == 0  # limite_diario não é falha
    # Outra conta tem a própria cota.
    outra = c.receber(io.BytesIO(GIF), len(GIF), "conta-b")
    assert c.documento(outra).recusa == "tipo_nao_aceito"


def test_todo_protocolo_conta_como_envio(novo_comandante, laudos):
    c = novo_comandante(envios_por_dia=2)
    p1 = c.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    p2 = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    p3 = c.receber(io.BytesIO(laudos[1]), len(laudos[1]), "conta-a")
    assert [c.documento(p).recusa for p in (p1, p2, p3)] == ["tipo_nao_aceito", None, "limite_diario"]
    # A recusa pelo limite também conta: com o dobro do limite, continua limite_diario.
    p4 = c.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    assert c.documento(p4).recusa == "limite_diario"


@pytest.mark.parametrize("caminho", ["aceito", "cabeca", "tipo", "grande_demais", "limite_diario"])
def test_corpo_incompleto(novo_comandante, laudos, caminho):
    laudo = laudos[0]
    campos = {"envios_por_dia": 1}
    if caminho == "grande_demais":
        campos["entrada_max_bytes"] = len(laudo) - 1
    c = novo_comandante(**campos)
    if caminho == "limite_diario":
        c.receber(io.BytesIO(GIF), len(GIF), "conta-z")  # a conta-z já usou o seu único envio
    conta = "conta-z" if caminho == "limite_diario" else "conta-a"
    corpo = {"aceito": laudo, "cabeca": laudo, "tipo": b"GIF89a" + bytes(5000), "grande_demais": laudo,
             "limite_diario": laudo}[caminho]
    entregue = {"cabeca": 3}.get(caminho, len(corpo) - 10)
    antes = c.diario.protocolos()
    devolvidos: list[tuple[str, str]] = []
    devolver = c.cotas.devolver_envio
    c.cotas.devolver_envio = lambda conta_, dia: (devolvidos.append((conta_, dia)), devolver(conta_, dia))[1]
    with pytest.raises(CorpoIncompleto):
        c.receber(io.BytesIO(corpo[:entregue]), len(corpo), conta)
    del c.cotas.devolver_envio
    assert c.diario.protocolos() == antes and c.recebendo == 0
    assert c.guarda.listar("originais/") == []
    # O envio voltou à cota em todos os caminhos, inclusive no limite_diario (o reservado sem permissão).
    assert [devolvido[0] for devolvido in devolvidos] == [conta]
    if caminho == "limite_diario":
        assert devolvidos[0][1] == c.documento(antes[0]).dia
        assert c.cotas.envio_permitido(conta, devolvidos[0][1]) is False  # continua no limite, sem passar dele
        assert c.cotas._uso[conta][devolvidos[0][1]][0] == 1  # só o envio que virou protocolo
    if caminho != "limite_diario":
        assert antes == []
        # O envio não foi contado: com um envio por dia, o próximo completo ainda entra.
        c2_limite = c.receber(io.BytesIO(laudos[1]), len(laudos[1]), conta)
        esperado = "grande_demais" if caminho == "grande_demais" else None
        assert c.documento(c2_limite).recusa == esperado


@pytest.mark.parametrize("erro", [ConnectionResetError(), TimeoutError(), OSError()])
@pytest.mark.parametrize("depois", [0, 3, 5, 20_000])
def test_conexao_que_cai_e_corpo_incompleto(novo_comandante, laudos, erro, depois):
    c = novo_comandante(envios_por_dia=1, pedaco_bytes=4096)
    with pytest.raises(CorpoIncompleto) as levantada:
        c.receber(FluxoQueCai(laudos[0], depois, erro), len(laudos[0]), "conta-a")
    assert levantada.value.__context__ is None and levantada.value.__cause__ is None
    assert c.diario.protocolos() == [] and c.guarda.listar("originais/") == [] and c.recebendo == 0
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")  # envio não contado
    assert c.documento(p).recusa is None


def test_ocupado(novo_comandante, laudos):
    c = novo_comandante(recebendo_ao_mesmo_tempo=1, envios_por_dia=2)
    segura = FluxoQueSegura(laudos[0])
    resultado: list[str] = []
    linha = threading.Thread(target=lambda: resultado.append(c.receber(segura, len(laudos[0]), "conta-a")))
    linha.start()
    try:
        assert segura.comecou.wait(5) and c.recebendo == 1
        outro = FluxoContado(laudos[1])
        with pytest.raises(Ocupado):
            c.receber(outro, len(laudos[1]), "conta-a")
        assert outro.leituras == [] and c.diario.protocolos() == []  # nada lido, nenhum protocolo
    finally:
        segura.solta.set()
        linha.join(10)
    assert c.recebendo == 0 and len(resultado) == 1 and c.documento(resultado[0]).recusa is None
    # O Ocupado não contou envio: o segundo do dia ainda entra.
    p = c.receber(io.BytesIO(laudos[1]), len(laudos[1]), "conta-a")
    assert c.documento(p).recusa is None and c.recebendo == 0


def test_sha_de_recusado_nao_fica(comandante, laudos):
    corpo = b"%PDF-1.7\n" + os.urandom(2048)
    p = comandante.receber(io.BytesIO(corpo), len(corpo), "conta-a")
    dados = recebido(comandante, p)
    assert comandante.documento(p).recusa == "fora_da_lista_de_ficticios"
    assert dados["sha256"] is None and dados["nome_original"] is None and dados["tamanho"] == len(corpo)
    assert comandante.guarda.listar("originais/") == []


def test_trava_sem_chave():
    fonte = ARQUIVO_DO_COMANDANTE.read_text(encoding="utf-8")
    arvore = ast.parse(fonte)
    classe = next(n for n in arvore.body if isinstance(n, ast.ClassDef) and n.name == "Comandante")
    init = next(n for n in classe.body if isinstance(n, ast.FunctionDef) and n.name == "__init__")
    a = init.args
    nomes = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs] + [x.arg for x in (a.vararg, a.kwarg) if x]
    assert nomes == ["self", "guarda", "caixa", "leitura", "lim", "relogio", "registrar"]
    assert not any("ficticio" in n.lower() or "lista" in n.lower() for n in nomes)
    # esta_na_lista vem de ia.comum.ficticios, é chamada e nunca trocada.
    assert any(isinstance(n, ast.ImportFrom) and n.module == "ia.comum.ficticios" and n.level == 0
               and [x.name for x in n.names] == ["esta_na_lista"] and n.names[0].asname is None
               for n in ast.walk(arvore))
    assert any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "esta_na_lista"
               for n in ast.walk(arvore))
    for n in ast.walk(arvore):
        alvos = []
        if isinstance(n, ast.Assign):
            alvos = n.targets
        elif isinstance(n, (ast.AnnAssign, ast.AugAssign)):
            alvos = [n.target]
        for alvo in alvos:
            assert not (isinstance(alvo, ast.Name) and alvo.id == "esta_na_lista")
            assert not (isinstance(alvo, ast.Attribute) and "lista" in alvo.attr.lower())
    # Nenhum caminho para outra lista: nem o ambiente, nem o arquivo, nem a carga, nem o cache da lista.
    for proibido in (r"environ", r"getenv", r"\bcarregar_lista\b", r"\bCAMINHO\b", r"\b_lista\b"):
        assert re.search(proibido, fonte) is None, proibido
    # Nenhum arquivo do módulo (fora dos testes) lê variável de ambiente com FICTIC ou TRAVA.
    arquivos = [p for p in sorted(PASTA_DO_MODULO.rglob("*.py")) if "testes" not in p.relative_to(PASTA_DO_MODULO).parts]
    assert ARQUIVO_DO_COMANDANTE in arquivos
    for arquivo in arquivos:
        for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
            if isinstance(no, ast.Constant) and isinstance(no.value, str):
                assert "FICTIC" not in no.value and "TRAVA" not in no.value, arquivo.name


# A mais: o que o coordenador pediu provar.

def test_original_guardado_sem_mudanca_e_com_nome_sorteado(comandante, laudos):
    p1 = comandante.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    p2 = comandante.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    d1, d2 = comandante.documento(p1), comandante.documento(p2)
    assert p1 != p2 and d1.nome_original != d2.nome_original
    for doc in (d1, d2):
        assert re.fullmatch(r"originais/[0-9a-f]{32}", doc.nome_original)
        assert comandante.guarda.ler(doc.nome_original) == laudos[0]  # os bytes como vieram, sem abrir
        assert doc.conta == "conta-a" and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", doc.dia)
    assert uuid.UUID(p1).version == 4 and str(uuid.UUID(p1)) == p1
    assert recebido(comandante, p1)["tamanho"] == len(laudos[0])


def test_le_em_pedacos(novo_comandante, laudos):
    c = novo_comandante(pedaco_bytes=1000)
    fluxo = FluxoContado(laudos[0])
    p = c.receber(fluxo, len(laudos[0]), "conta-a")
    assert c.documento(p).sha256 == sha(laudos[0])
    assert fluxo.leituras[0] == (5, 5) and all(0 < pedido <= 1000 for pedido, _ in fluxo.leituras[1:])
    assert fluxo.entregue == len(laudos[0])  # nem um byte além do tamanho declarado


def test_nao_le_alem_do_tamanho(comandante, laudos):
    fluxo = FluxoContado(laudos[0] + b"sobra que nao e do pedido")
    p = comandante.receber(fluxo, len(laudos[0]), "conta-a")
    assert comandante.documento(p).sha256 == sha(laudos[0]) and fluxo.entregue == len(laudos[0])


def test_reserva_de_envio_atomica(novo_comandante, monkeypatch):
    c = novo_comandante(envios_por_dia=3, recebendo_ao_mesmo_tempo=16)
    # Alarga a janela de quem conferisse e contasse em dois passos (envio_permitido e depois registrar_envio).
    permitido, registrar = c.cotas.envio_permitido, c.cotas.registrar_envio

    def permitido_lento(*args):
        resposta = permitido(*args)
        time.sleep(0.05)
        return resposta

    def registrar_lento(*args):
        time.sleep(0.05)
        return registrar(*args)

    monkeypatch.setattr(c.cotas, "envio_permitido", permitido_lento)
    monkeypatch.setattr(c.cotas, "registrar_envio", registrar_lento)
    barreira = threading.Barrier(8)
    protocolos: list[str] = []
    erros: list[BaseException] = []

    def enviar():
        try:
            barreira.wait(5)
            protocolos.append(c.receber(io.BytesIO(GIF), len(GIF), "conta-a"))
        except BaseException as erro:  # noqa: BLE001 - vai para a conferência abaixo
            erros.append(erro)

    linhas = [threading.Thread(target=enviar) for _ in range(8)]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join(20)
    assert erros == [] and len(protocolos) == 8
    assert sorted(c.documento(p).recusa for p in protocolos) == ["limite_diario"] * 5 + ["tipo_nao_aceito"] * 3


def test_dia_velho_demais_e_ocupado_sem_contar(novo_comandante):
    relogio = Relogio("2026-11-22")
    c = novo_comandante(relogio=relogio)
    p_hoje = c.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    relogio.ajustar("2026-11-21")  # um dia atrás: ainda guardado na cota, recebe normal
    p_ontem = c.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    assert [recebido(c, p)["dia"] for p in (p_hoje, p_ontem)] == ["2026-11-22", "2026-11-21"]
    assert c.documento(p_ontem).recusa == "tipo_nao_aceito"
    relogio.ajustar("2026-11-20")  # dois dias atrás de um dia já contado: a cota não sabe mais, não conta
    fluxo = FluxoContado(GIF)
    with pytest.raises(Ocupado):
        c.receber(fluxo, len(GIF), "conta-a")
    assert fluxo.leituras == [] and sorted(c.diario.protocolos()) == sorted([p_hoje, p_ontem])
    assert c.recebendo == 0
    # Outra conta, sem histórico, recebe nesse dia.
    p_outra = c.receber(io.BytesIO(GIF), len(GIF), "conta-b")
    assert c.documento(p_outra).recusa == "tipo_nao_aceito" and recebido(c, p_outra)["dia"] == "2026-11-20"


def test_relogio_atras_no_limite_e_ocupado_e_devolve(novo_comandante, monkeypatch):
    relogio = Relogio("2026-11-21")
    c = novo_comandante(relogio=relogio, envios_por_dia=1)
    c.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    relogio.ajustar("2026-11-22")
    c.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    devolvidos = []
    devolver = c.cotas.devolver_envio
    monkeypatch.setattr(c.cotas, "devolver_envio", lambda conta, dia: (devolvidos.append(dia), devolver(conta, dia)))
    relogio.ajustar("2026-11-21")  # atrás do dia mais recente, e o falso da cota não diz se contou
    antes = c.diario.protocolos()
    with pytest.raises(Ocupado):
        c.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    assert c.diario.protocolos() == antes and devolvidos == ["2026-11-21"]
    # No dia mais recente, o mesmo falso é o limite: protocolo com limite_diario, nada devolvido.
    relogio.ajustar("2026-11-22")
    p = c.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    assert c.documento(p).recusa == "limite_diario" and devolvidos == ["2026-11-21"]


def _lista_com_defeito(caminho: Path, defeito: str) -> None:
    textos = {"json_quebrado": "{", "sem_laudos": '{"lote": []}', "sha_malformado": '{"laudos": [{"sha256": "xyz"}]}',
              "bytes_ruins": None}
    if defeito == "bytes_ruins":
        caminho.write_bytes(b"\xff\xfe\x00")
    elif defeito != "ausente":
        caminho.write_text(textos[defeito], encoding="utf-8")


@pytest.mark.parametrize("defeito", ["ausente", "json_quebrado", "sem_laudos", "sha_malformado", "bytes_ruins"])
def test_lista_com_defeito_recusa(novo_comandante, laudos, monkeypatch, tmp_path, defeito):
    linhas: list[dict] = []
    c = novo_comandante(registrar=linhas.append)
    caminho = tmp_path / "lista-estragada.json"
    _lista_com_defeito(caminho, defeito)
    try:
        monkeypatch.setattr(ficticios, "CAMINHO", caminho)
        ficticios._lista.cache_clear()
        with pytest.raises(Exception):
            ficticios.esta_na_lista(sha(laudos[0]))  # a lista de fato falha
        p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    finally:
        monkeypatch.undo()
        ficticios._lista.cache_clear()
    doc = c.documento(p)
    assert doc.recusa == "fora_da_lista_de_ficticios" and doc.sha256 is None
    assert c.guarda.listar("originais/") == [] and c.recebendo == 0
    assert {"evento": "erro_interno", "protocolo": p, "motivo": "lista_de_ficticios"} in linhas
    assert ficticios.esta_na_lista(sha(laudos[0]))  # a lista de verdade voltou


@pytest.mark.parametrize("defeito", ["ausente", "json_quebrado", "sem_laudos"])
def test_partida_confere_a_lista(novo_comandante, monkeypatch, tmp_path, defeito):
    caminho = tmp_path / "lista-estragada.json"
    _lista_com_defeito(caminho, defeito)
    try:
        monkeypatch.setattr(ficticios, "CAMINHO", caminho)
        ficticios._lista.cache_clear()
        with pytest.raises(ConfiguracaoInvalida) as erro:
            novo_comandante()
    finally:
        monkeypatch.undo()
        ficticios._lista.cache_clear()
    assert str(erro.value) == "lista_de_ficticios" and erro.value.__context__ is None
    assert str(caminho) not in str(erro.value)


def test_recusar_grava_o_evento_e_depois_apaga(comandante, laudos, monkeypatch):
    p = comandante.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    g = comandante.guarda
    nome_original = comandante.documento(p).nome_original
    g.gravar(f"leituras/{p}/quadros/1", b"quadro ficticio")
    g.gravar(f"leituras/{p}/paginas/1.png", b"imagem ficticia")
    outro = comandante.receber(io.BytesIO(laudos[1]), len(laudos[1]), "conta-a")
    g.gravar(f"leituras/{outro}/quadros/1", b"quadro de outro envio")
    vistos: list[tuple[str, str | None]] = []
    apagar = g.apagar

    def espiao(nome):
        vistos.append((nome, comandante.documento(p).recusa))  # a recusa já estava gravada?
        return apagar(nome)

    monkeypatch.setattr(g, "apagar", espiao)
    comandante.recusar(p, "nao_abriu")
    assert comandante.documento(p).recusa == "nao_abriu" and tipos(comandante, p) == ["recebido", "recusado"]
    assert g.listar(f"leituras/{p}/") == [] and not g.existe(nome_original)
    assert vistos[0][0] == nome_original and len(vistos) == 3 and all(r == "nao_abriu" for _, r in vistos)
    # O outro envio fica como estava.
    assert g.listar(f"leituras/{outro}/") == [f"leituras/{outro}/quadros/1"]
    assert g.ler(comandante.documento(outro).nome_original) == laudos[1]
    assert comandante.cotas.falhas_seguidas("conta-a") == 1


def test_recusar_o_que_nao_cabe(comandante, laudos):
    p = comandante.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    nome = comandante.documento(p).nome_original
    for motivo in ("inventado", "", None, "NAO_ABRIU"):
        with pytest.raises(ValueError):
            comandante.recusar(p, motivo)
    with pytest.raises(ValueError):
        comandante.recusar(str(uuid.uuid4()), "nao_abriu")  # protocolo sem diário
    assert comandante.guarda.existe(nome) and tipos(comandante, p) == ["recebido"]
    comandante.recusar(p, "tempo_esgotado")
    with pytest.raises(DiarioInvalido):
        comandante.recusar(p, "nao_abriu")  # depois do fim, nada muda
    assert comandante.documento(p).recusa == "tempo_esgotado" and comandante.cotas.falhas_seguidas("conta-a") == 1


def test_falhas_seguidas_da_porta(novo_comandante, laudos):
    c = novo_comandante(envios_por_dia=3)
    c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    assert c.cotas.falhas_seguidas("conta-a") == 0  # aceito não é falha (e só o aberto zera, Tarefa 9)
    c.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    assert c.cotas.falhas_seguidas("conta-a") == 1
    aleatorio = b"%PDF-1.7\n" + os.urandom(64)
    c.receber(io.BytesIO(aleatorio), len(aleatorio), "conta-a")
    assert c.cotas.falhas_seguidas("conta-a") == 2
    p = c.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    assert c.documento(p).recusa == "limite_diario" and c.cotas.falhas_seguidas("conta-a") == 2


def test_registros_da_porta(novo_comandante, laudos):
    linhas: list[dict] = []
    c = novo_comandante(registrar=linhas.append)
    p1 = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-secreta-a")
    p2 = c.receber(io.BytesIO(GIF), len(GIF), "conta-secreta-a")
    assert linhas == [{"evento": "recebido", "protocolo": p1, "bytes": len(laudos[0])},
                      {"evento": "recebido", "protocolo": p2, "bytes": len(GIF)},
                      {"evento": "recusado", "protocolo": p2, "recusa": "tipo_nao_aceito"}]
    for linha in linhas:
        assert json.loads(registro.linha(linha)) == linha  # tudo na lista branca: nada some
        texto = json.dumps(linha)
        assert "conta-secreta-a" not in texto and sha(laudos[0]) not in texto and "originais/" not in texto


def test_falha_ao_gravar_o_evento_desfaz(novo_comandante, laudos, monkeypatch):
    c = novo_comandante(envios_por_dia=1)
    acrescentar = c.diario.acrescentar

    def falha(protocolo, tipo, dados, quando):
        raise OSError(28, "disco cheio")

    monkeypatch.setattr(c.diario, "acrescentar", falha)
    with pytest.raises(OSError):
        c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    assert c.guarda.listar("originais/") == [] and c.diario.protocolos() == [] and c.recebendo == 0
    monkeypatch.setattr(c.diario, "acrescentar", acrescentar)
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")  # o envio voltou à cota
    assert c.documento(p).recusa is None


def test_falha_depois_de_gravar_o_evento_nao_desfaz(novo_comandante, laudos, monkeypatch):
    # O recebido chegou ao disco e o acréscimo falhou depois (sincronizar a pasta, por exemplo): o protocolo
    # existe no diário, então o original fica e o envio continua contado, como a retomada refaria.
    c = novo_comandante(envios_por_dia=1)
    acrescentar = c.diario.acrescentar

    def grava_e_falha(protocolo, tipo, dados, quando):
        acrescentar(protocolo, tipo, dados, quando)
        raise OSError(5, "falha ao sincronizar")

    monkeypatch.setattr(c.diario, "acrescentar", grava_e_falha)
    with pytest.raises(OSError):
        c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    [p] = c.diario.protocolos()
    doc = c.documento(p)
    assert doc.recusa is None and c.guarda.ler(doc.nome_original) == laudos[0] and c.recebendo == 0
    monkeypatch.setattr(c.diario, "acrescentar", acrescentar)
    p2 = c.receber(io.BytesIO(GIF), len(GIF), "conta-a")
    assert c.documento(p2).recusa == "limite_diario"


def test_falha_ao_gravar_o_original_desfaz(novo_comandante, laudos, monkeypatch):
    c = novo_comandante(envios_por_dia=1)
    gravar = c.guarda.gravar
    monkeypatch.setattr(c.guarda, "gravar", lambda nome, dados: (_ for _ in ()).throw(OSError(28, "disco cheio")))
    with pytest.raises(OSError):
        c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    assert c.guarda.listar("originais/") == [] and c.diario.protocolos() == [] and c.recebendo == 0
    monkeypatch.setattr(c.guarda, "gravar", gravar)
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    assert c.documento(p).recusa is None


@pytest.mark.parametrize("tamanho,conta", [(-1, "conta-a"), (True, "conta-a"), (1.0, "conta-a"), (2**63, "conta-a"),
                                           ("10", "conta-a"), (None, "conta-a"), (10, ""), (10, "conta a"),
                                           (10, None), (10, "a" * 129), (10, b"conta-a")])
def test_entradas_invalidas(comandante, tamanho, conta):
    fluxo = FluxoContado(GIF)
    with pytest.raises(ValueError):
        comandante.receber(fluxo, tamanho, conta)
    assert fluxo.leituras == [] and comandante.diario.protocolos() == [] and comandante.recebendo == 0


def test_documento_desconhecido(comandante):
    assert comandante.documento(str(uuid.uuid4())) is None
    for estranho in ("", "../eventos", "x", None, 7):
        assert comandante.documento(estranho) is None


def test_interface_da_porta(comandante):
    assert list(inspect.signature(Comandante.receber).parameters) == ["self", "fluxo", "tamanho", "conta"]
    assert list(inspect.signature(Comandante.recusar).parameters) == ["self", "protocolo", "motivo"]
    assert isinstance(type(comandante).recebendo, property) and comandante.recebendo == 0
    for atributo in ("guarda", "diario", "cotas", "lim"):
        assert hasattr(comandante, atributo)
    assert comandante.diario.guarda is comandante.guarda and comandante.cotas.lim is comandante.lim
    assert issubclass(Ocupado, Exception) and issubclass(CorpoIncompleto, Exception)


_PROIBIDOS = {"fitz", "pymupdf", "pypdf", "PyPDF2", "pdfminer", "pikepdf", "PIL", "cv2", "numpy", "subprocess",
              "ctypes", "multiprocessing", "cryptography", "urllib", "requests", "socket", "pdfplumber"}
_IA_PERMITIDOS = {"ia.comum.pontos", "ia.comum.ficticios", "ia.contrato.esquema", "ia.contrato.acesso", "ia.modulo"}


def test_porta_nao_abre_o_arquivo():
    arvore = ast.parse(ARQUIVO_DO_COMANDANTE.read_text(encoding="utf-8"), feature_version=(3, 10))
    modulos = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            modulos += [x.name for x in no.names]
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0
            modulos.append(no.module)
    for modulo in modulos:
        raiz = modulo.split(".")[0]
        assert raiz not in _PROIBIDOS, modulo
        if raiz == "ia":
            assert modulo in _IA_PERMITIDOS or modulo.startswith("ia.modulo."), modulo
        else:
            assert raiz in sys.stdlib_module_names, modulo
    for no in ast.walk(arvore):
        if isinstance(no, ast.Attribute) and isinstance(no.value, ast.Name) and no.value.id == "os":
            assert no.attr not in {"system", "popen", "startfile"} and not no.attr.startswith(("exec", "spawn"))
    # A cota de envios só por reservar_envio: nunca a conferência separada da contagem.
    assert "envio_permitido" not in ARQUIVO_DO_COMANDANTE.read_text(encoding="utf-8")
