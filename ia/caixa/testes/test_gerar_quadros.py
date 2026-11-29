"""Testes do gerador de quadros de teste da caixa (Tarefa 15).

O `gerar_quadros` roda na nuvem, num contêiner da imagem da versão, com o mesmo
`Abridor` e o mesmo `ExecutorFirecracker` do serviço. Aqui a preparação da partida é
trocada por uma falsa (a de verdade exige a versão fixada, o confinamento e root) e o
executor é um falso do próprio teste: escreve um quadro de 2 x 1 com o dpi lido dos bytes
24 a 27 da entrada recebida, como o programa de dentro faz. Os PDFs são textos fictícios.
"""

import contextlib
import hashlib
import io
import json
import shutil
import struct

import pytest

from ia.caixa.dentro.dentro import bloco_de_estado
from ia.caixa.hospedeiro.abridor import Aberto
from ia.caixa.hospedeiro.envelope import PRONTO, RECUSA
from ia.caixa.hospedeiro.executor import Encerramento
from ia.caixa.hospedeiro.manifesto import Manifesto
from ia.caixa.hospedeiro.partida import Preparada
from ia.caixa.limites import LIMITES
from ia.caixa.testes import gerar_quadros
from ia.comum import pontos

VERSAO = "0123456789abcdef"
PDF_FICTICIO = b"%PDF-1.7\n% documento ficticio de teste\n%%EOF\n"


class _Execucao:
    def __init__(self, pasta, saida):
        self.saida = saida
        self.encerramento = Encerramento("estado", False, 1.0)
        self._pasta = pasta

    def limpar(self):
        shutil.rmtree(self._pasta, ignore_errors=True)


class _ExecutorDoTeste:
    """Um quadro de 2 x 1 por documento, no dpi dos bytes 24 a 27 da entrada."""

    def __init__(self, pasta, recusar=()):
        self.pasta = pasta
        self.recusar = set(recusar)
        self.chamadas = 0
        self.dpis = []

    def executar(self, *, entrada, vaga, lim):
        self.chamadas += 1
        dpi = struct.unpack_from("<I", entrada, 24)[0]
        self.dpis.append(dpi)
        pasta = self.pasta / f"maquina-{self.chamadas:03d}"
        pasta.mkdir(parents=True)
        saida = pasta / "saida.img"
        if self.chamadas in self.recusar:
            saida.write_bytes(bloco_de_estado(RECUSA, "nao_abriu", 0, 0))
        else:
            corpo = pontos.montar_cabecalho(2, 1, 1, 1, dpi) + bytes(2 * 1 * 3)
            saida.write_bytes(bloco_de_estado(PRONTO, None, 1, len(corpo)) + corpo)
        return _Execucao(pasta, saida)


def _sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


@pytest.fixture
def lote(tmp_path):
    """Um lote fictício de três documentos: (nome, pasta, registro, {id: bytes})."""
    nome = "L-20261121-04"
    pasta = tmp_path / "lotes" / nome
    pasta.mkdir(parents=True)
    documentos = {f"crianca0{n}_laudo01": PDF_FICTICIO + b"%% laudo %d\n" % n for n in (3, 1, 2)}
    for doc_id, dados in documentos.items():
        (pasta / f"{doc_id}.pdf").write_bytes(dados)
    registro = tmp_path / "lotes" / f"{nome}.json"
    registro.write_text(json.dumps({"lote": nome, "documentos": [
        {"id": doc_id, "pdf_sha256": _sha(dados)} for doc_id, dados in documentos.items()]}),
        encoding="utf-8")
    return nome, pasta, registro, documentos


@pytest.fixture
def preparacao(monkeypatch, tmp_path):
    """Troca `preparar` por uma falsa que cria o executor como a de verdade; anota as
    chamadas."""
    chamadas = []

    def preparar(versao, trabalho, *, com_cgroup, criar_executor, **resto):
        chamadas.append({"versao": versao, "trabalho": trabalho, "com_cgroup": com_cgroup, **resto})
        executor = criar_executor(versao=tmp_path / "copia", base_jaulas=tmp_path / "jaulas",
                                  raiz_cgroup=None)
        return Preparada(Manifesto(versao=VERSAO, artefatos={}, bruto={}), executor, [], None)

    monkeypatch.setattr(gerar_quadros, "preparar", preparar)
    return chamadas


def _argv(tmp_path, lote, dpi, *extras):
    nome, pasta, registro, _ = lote
    return ["--versao", f"/versoes/{VERSAO}", "--trabalho", "/run/caixa", "--dpi", str(dpi),
            "--lote", f"{nome}={pasta}:{registro}", "--destino", str(tmp_path / "quadros"), *extras]


@pytest.mark.parametrize("dpi", [49, 601])
def test_dpi_fora_da_faixa(tmp_path, lote, preparacao, dpi, capsys):
    executor = _ExecutorDoTeste(tmp_path / "maquinas")
    codigo = gerar_quadros.principal(_argv(tmp_path, lote, dpi), criar_executor=lambda **_: executor)
    assert codigo == 2
    assert executor.chamadas == 0
    assert preparacao == []
    assert not (tmp_path / "quadros").exists()
    assert "dpi" in capsys.readouterr().err


@pytest.mark.parametrize("dpi", [50, 600])
def test_dpi_nas_pontas_da_faixa(tmp_path, lote, preparacao, dpi):
    executor = _ExecutorDoTeste(tmp_path / "maquinas")
    assert gerar_quadros.principal(_argv(tmp_path, lote, dpi),
                                   criar_executor=lambda **_: executor) == 0
    assert executor.dpis == [dpi] * 3


def test_grava_por_dpi(tmp_path, lote, preparacao, capsys):
    nome, _, _, documentos = lote
    executor = _ExecutorDoTeste(tmp_path / "maquinas")
    codigo = gerar_quadros.principal(_argv(tmp_path, lote, 150), criar_executor=lambda **_: executor)
    assert codigo == 0
    pasta = tmp_path / "quadros" / nome / "150"
    assert sorted(p.name for p in pasta.iterdir()) == sorted(
        [f"{doc_id}.quadros" for doc_id in documentos] + ["manifesto.json"])
    for doc_id in documentos:
        cabecalhos = [cab for cab, _ in pontos.ler_quadros(io.BytesIO((pasta / f"{doc_id}.quadros").read_bytes()))]
        assert [cab.dpi for cab in cabecalhos] == [150]
    manifesto = json.loads((pasta / "manifesto.json").read_bytes().decode("utf-8"))
    assert manifesto["dpi"] == 150
    assert manifesto["origem"] == "abridor_de_teste"
    assert manifesto["lote"] == nome and manifesto["formato"] == "SDLKPX01"
    assert manifesto["versao_da_caixa"] == VERSAO
    assert len(manifesto["documentos"]) == len(documentos)
    # Em ordem de nome, e cada item com o que a leitura e o simulador conferem.
    assert [d["id"] for d in manifesto["documentos"]] == sorted(documentos)
    for item in manifesto["documentos"]:
        dados = (pasta / f"{item['id']}.quadros").read_bytes()
        assert item == {"id": item["id"], "pdf_sha256": _sha(documentos[item["id"]]), "paginas": 1,
                        "bytes": len(dados), "quadros_sha256": _sha(dados)}
    assert executor.dpis == [150, 150, 150]
    assert f"QUADROS {nome} dpi=150 documentos=3 paginas=3" in capsys.readouterr().out.splitlines()
    # A preparação da partida, com o cgroup por máquina virtual (degrau A3).
    assert len(preparacao) == 1 and preparacao[0]["com_cgroup"] is True
    assert str(preparacao[0]["versao"]).replace("\\", "/") == f"/versoes/{VERSAO}"


def test_limites_do_servico_nao_mudam(tmp_path, lote, preparacao):
    executor = _ExecutorDoTeste(tmp_path / "maquinas")
    assert gerar_quadros.principal(_argv(tmp_path, lote, 150), criar_executor=lambda **_: executor) == 0
    assert LIMITES.dpi == 200
    assert gerar_quadros.LIMITES is LIMITES
    assert executor.dpis == [150, 150, 150]


def test_sem_cgroup_por_maquina(tmp_path, lote, preparacao):
    executor = _ExecutorDoTeste(tmp_path / "maquinas")
    argv = _argv(tmp_path, lote, 150, "--sem-cgroup-por-maquina")
    assert gerar_quadros.principal(argv, criar_executor=lambda **_: executor) == 0
    assert preparacao[0]["com_cgroup"] is False


def test_recusa_conta_como_falha_e_nao_grava_manifesto(tmp_path, lote, preparacao, capsys):
    nome = lote[0]
    executor = _ExecutorDoTeste(tmp_path / "maquinas", recusar={2})
    assert gerar_quadros.principal(_argv(tmp_path, lote, 150), criar_executor=lambda **_: executor) == 1
    assert executor.chamadas == 3          # segue nos outros documentos
    assert not (tmp_path / "quadros" / nome / "150" / "manifesto.json").exists()
    saida = capsys.readouterr().out
    assert "RECUSA" in saida and "nao_abriu" in saida
    assert not any(linha.startswith(f"QUADROS {nome} ") for linha in saida.splitlines())


def test_lote_que_nao_confere_para_antes_de_qualquer_maquina(tmp_path, lote, preparacao, capsys):
    _, pasta, _, documentos = lote
    primeiro = sorted(documentos)[0]
    (pasta / f"{primeiro}.pdf").write_bytes(b"%PDF-1.7\n% outro\n")
    executor = _ExecutorDoTeste(tmp_path / "maquinas")
    assert gerar_quadros.principal(_argv(tmp_path, lote, 150), criar_executor=lambda **_: executor) == 1
    assert executor.chamadas == 0 and preparacao == []
    assert f"LOTE NÃO CONFERE: {lote[0]} {primeiro}" in capsys.readouterr().err


def test_nao_grava_por_cima_de_quadros(tmp_path, lote, preparacao):
    velha = tmp_path / "quadros" / lote[0] / "150"
    velha.mkdir(parents=True)
    (velha / "velho.quadros").write_bytes(b"x")
    executor = _ExecutorDoTeste(tmp_path / "maquinas")
    assert gerar_quadros.principal(_argv(tmp_path, lote, 150), criar_executor=lambda **_: executor) == 2
    assert executor.chamadas == 0 and preparacao == []


def test_nome_do_lote_tem_de_ser_o_do_registro(tmp_path, lote, preparacao):
    nome, pasta, registro, _ = lote
    argv = _argv(tmp_path, lote, 150)
    argv[argv.index("--lote") + 1] = f"L-20261121-05={pasta}:{registro}"
    executor = _ExecutorDoTeste(tmp_path / "maquinas")
    assert gerar_quadros.principal(argv, criar_executor=lambda **_: executor) == 2
    assert executor.chamadas == 0


@pytest.mark.parametrize("valor, esperado", [
    ("L-1=/lotes/L-1:/lotes/registros/L-1.json", ("L-1", "/lotes/L-1", "/lotes/registros/L-1.json")),
    ("L-1=C:\\x\\L-1:C:\\x\\L-1.json", ("L-1", "C:\\x\\L-1", "C:\\x\\L-1.json")),
])
def test_ler_o_lote(valor, esperado):
    nome, pasta, registro = gerar_quadros.ler_lote(valor)
    assert (nome, str(pasta), str(registro)) == (esperado[0], str(type(pasta)(esperado[1])),
                                                 str(type(registro)(esperado[2])))


@pytest.mark.parametrize("valor", ["sem-igual", "=/a:/b", "L-1=/a", "L-1=:/b", "L-1=/a:",
                                   "../x=/a:/b", "L 1=/a:/b"])
def test_ler_o_lote_recusa(valor):
    with pytest.raises(ValueError):
        gerar_quadros.ler_lote(valor)


class _AbridorQueEntrega:
    """Entrega um `Aberto` sobre um arquivo do teste, sem máquina nenhuma: para exercitar a
    conferência que `_abrir_e_gravar` faz de novo, depois da do abridor."""

    def __init__(self, caminho, inicio, tamanho, total, sha):
        self.aberto = Aberto(caminho, inicio, tamanho, total, sha)

    @contextlib.contextmanager
    def abrir(self, pdf, pedido):
        yield self.aberto


def _saida_com_quadros(tmp_path, quadros: bytes):
    caminho = tmp_path / "saida.img"
    caminho.write_bytes(bytes(4096) + quadros)
    return caminho


@pytest.mark.parametrize("estragar", ["dpi", "sha", "paginas", "tamanho"])
def test_abrir_e_gravar_confere_de_novo(tmp_path, estragar):
    dpi_do_quadro = 200 if estragar == "dpi" else 150
    quadros = pontos.montar_cabecalho(2, 1, 1, 1, dpi_do_quadro) + bytes(6)
    caminho = _saida_com_quadros(tmp_path, quadros)
    sha = "0" * 64 if estragar == "sha" else _sha(quadros)
    total = 2 if estragar == "paginas" else 1
    tamanho = len(quadros) - 1 if estragar == "tamanho" else len(quadros)
    abridor = _AbridorQueEntrega(caminho, 4096, tamanho, total, sha)
    destino = tmp_path / "quadros"
    destino.mkdir()
    with pytest.raises((gerar_quadros._QuadrosDivergentes, pontos.FormatoInvalido)):
        gerar_quadros._abrir_e_gravar(abridor, PDF_FICTICIO, "q150-1", "laudo", destino, 150)
    assert list(destino.iterdir()) == []


def test_abrir_e_gravar_grava_so_o_conferido(tmp_path):
    quadros = pontos.montar_cabecalho(2, 1, 1, 1, 150) + bytes(6)
    caminho = _saida_com_quadros(tmp_path, quadros + b"lixo depois do corpo")
    abridor = _AbridorQueEntrega(caminho, 4096, len(quadros), 1, _sha(quadros))
    destino = tmp_path / "quadros"
    destino.mkdir()
    item = gerar_quadros._abrir_e_gravar(abridor, PDF_FICTICIO, "q150-1", "laudo", destino, 150)
    assert item == {"id": "laudo", "paginas": 1, "bytes": len(quadros), "quadros_sha256": _sha(quadros)}
    assert sorted(p.name for p in destino.iterdir()) == ["laudo.quadros"]
    assert (destino / "laudo.quadros").read_bytes() == quadros


@pytest.mark.parametrize("recusar", [(), (1,)])
def test_solta_a_trava_da_partida_sempre(tmp_path, lote, monkeypatch, recusar):
    soltas = []
    trava = object()

    def preparar(versao, trabalho, *, com_cgroup, criar_executor, **resto):
        executor = criar_executor(versao=tmp_path / "copia", base_jaulas=tmp_path / "jaulas",
                                  raiz_cgroup=None)
        return Preparada(Manifesto(versao=VERSAO, artefatos={}, bruto={}), executor, [], trava)

    monkeypatch.setattr(gerar_quadros, "preparar", preparar)
    monkeypatch.setattr(gerar_quadros, "soltar_trava", soltas.append)
    executor = _ExecutorDoTeste(tmp_path / "maquinas", recusar=recusar)
    codigo = gerar_quadros.principal(_argv(tmp_path, lote, 150), criar_executor=lambda **_: executor)
    assert codigo == (1 if recusar else 0)
    assert soltas == [trava]


def test_partida_recusada_devolve_2(tmp_path, lote, monkeypatch, capsys):
    from ia.caixa.hospedeiro.partida import PartidaRecusada

    def preparar(*args, **kwargs):
        raise PartidaRecusada("confinamento: AppArmor: o processo roda como 'unconfined'")

    monkeypatch.setattr(gerar_quadros, "preparar", preparar)
    executor = _ExecutorDoTeste(tmp_path / "maquinas")
    assert gerar_quadros.principal(_argv(tmp_path, lote, 150), criar_executor=lambda **_: executor) == 2
    assert "PARTIDA RECUSADA: confinamento" in capsys.readouterr().err
    assert executor.chamadas == 0
