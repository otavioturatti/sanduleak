"""Tarefa 10 do módulo: a partida (`python -m ia.modulo`) e o `--verificar`.

A partida lê a configuração do ambiente, confere a chave mestra na guarda, retoma o pendente antes de a
porta abrir e sobe o despachante. Qualquer recusa sai numa linha `PARTIDA RECUSADA: <motivo>`, sem segredo,
com código 2. Caixa falsa e leitura falsa com códigos próprios; só dado fictício.
"""
from __future__ import annotations

import pytest

pytest.importorskip("cryptography", reason="requer cryptography")

import base64  # noqa: E402
import dataclasses  # noqa: E402
import http.client  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import platform  # noqa: E402
import secrets  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

from ia.contrato.esquema import validar_consulta, validar_saude  # noqa: E402
from ia.modulo import VERSAO, consulta  # noqa: E402
from ia.modulo import __main__ as partida  # noqa: E402
from ia.modulo.comandante import Comandante, _em_json, _nome_do_resultado  # noqa: E402
from ia.modulo.testes.conftest import esperar_que  # noqa: E402
from ia.modulo.testes.falsos import CaixaFalsa, LeituraFalsa, pagina_pronta  # noqa: E402

RAIZ = Path(__file__).resolve().parents[3]
VARIAVEIS = ("MODULO_ENDERECO", "MODULO_PORTA", "MODULO_PASTA", "MODULO_URL_CAIXA", "MODULO_URL_LEITURA",
             "INGESTAO_CODIGO", "MODULO_CODIGO_CAIXA", "MODULO_CODIGO_LEITURA", "MODULO_CHAVE_MESTRA")
SEGREDOS = ("INGESTAO_CODIGO", "MODULO_CODIGO_CAIXA", "MODULO_CODIGO_LEITURA", "MODULO_CHAVE_MESTRA")


@dataclasses.dataclass
class Ambiente:
    env: dict
    caixa: CaixaFalsa
    leitura: LeituraFalsa

    def segredos(self) -> list[str]:
        return [self.env[nome] for nome in SEGREDOS if nome in self.env]


@pytest.fixture
def ambiente(tmp_path):
    codigo_caixa, codigo_leitura = secrets.token_urlsafe(48), secrets.token_urlsafe(48)
    with CaixaFalsa(codigo_caixa) as caixa, LeituraFalsa(codigo_leitura) as leitura:
        env = {"MODULO_ENDERECO": "127.0.0.1", "MODULO_PORTA": "0", "MODULO_PASTA": str(tmp_path / "dados"),
               "MODULO_URL_CAIXA": caixa.url, "MODULO_URL_LEITURA": leitura.url,
               "INGESTAO_CODIGO": secrets.token_urlsafe(48), "MODULO_CODIGO_CAIXA": codigo_caixa,
               "MODULO_CODIGO_LEITURA": codigo_leitura,
               "MODULO_CHAVE_MESTRA": base64.b64encode(secrets.token_bytes(32)).decode("ascii")}
        yield Ambiente(env, caixa, leitura)


def trocar_ambiente(monkeypatch, env: dict) -> None:
    for nome in VARIAVEIS:
        monkeypatch.delenv(nome, raising=False)
        monkeypatch.delenv(nome + "_ARQUIVO", raising=False)
    for nome, valor in env.items():
        monkeypatch.setenv(nome, valor)


def recusou(capsys, segredos: list[str]) -> str:
    """A saída da partida recusada: uma linha PARTIDA RECUSADA e nenhum segredo. Devolve o motivo."""
    saida = capsys.readouterr()
    texto = saida.out + saida.err
    for segredo in segredos:
        assert segredo not in texto
    linhas = [linha for linha in texto.splitlines() if linha.startswith("PARTIDA RECUSADA: ")]
    assert len(linhas) == 1, texto
    assert "Traceback" not in texto
    return linhas[0][len("PARTIDA RECUSADA: "):]


def desligar(servidor, comandante) -> None:
    # shutdown() só volta se serve_forever estiver rodando: sem ele, esperaria para sempre.
    if getattr(servidor, "servindo", False):
        servidor.shutdown()
    servidor.server_close()
    comandante.parar(esperar_s=2)


def servir(servidor) -> threading.Thread:
    linha = threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    linha.start()
    servidor.servindo = True
    return linha


def pedir_saude(servidor, codigo: str) -> dict:
    conexao = http.client.HTTPConnection("127.0.0.1", servidor.server_address[1], timeout=10)
    try:
        conexao.request("GET", "/saude", headers={"Authorization": f"Bearer {codigo}"})
        r = conexao.getresponse()
        assert r.status == 200
        saude = json.loads(r.read())
    finally:
        conexao.close()
    validar_saude(saude)
    return saude


def test_partida_recusada_sem_codigo(ambiente, monkeypatch, capsys):
    env = dict(ambiente.env)
    del env["INGESTAO_CODIGO"]
    trocar_ambiente(monkeypatch, env)
    assert partida.main([]) == 2
    assert recusou(capsys, ambiente.segredos()) == "ingestao_codigo"


@pytest.mark.parametrize("nome, valor, motivo", [
    ("MODULO_CHAVE_MESTRA", "curta", "modulo_chave_mestra"),
    ("MODULO_URL_CAIXA", "http://8.8.8.8:8090", "modulo_url_caixa"),
    ("MODULO_CODIGO_LEITURA", "INGESTAO_CODIGO", "codigos_repetidos"),
])
def test_partida_recusada_configuracao(ambiente, monkeypatch, capsys, nome, valor, motivo):
    env = dict(ambiente.env)
    env[nome] = env["INGESTAO_CODIGO"] if valor == "INGESTAO_CODIGO" else valor
    trocar_ambiente(monkeypatch, env)
    assert partida.main([]) == 2
    assert recusou(capsys, ambiente.segredos()) == motivo


def test_partida_recusada_chave_que_nao_confere(ambiente, monkeypatch, capsys):
    servidor, c = partida.montar(ambiente.env)
    desligar(servidor, c)
    outra = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    env = dict(ambiente.env, MODULO_CHAVE_MESTRA=outra)
    trocar_ambiente(monkeypatch, env)
    assert partida.main([]) == 2
    assert recusou(capsys, ambiente.segredos() + [outra]) == "chave_nao_confere"


def test_partida_recusada_porta_em_uso(ambiente, monkeypatch, capsys):
    servidor, c = partida.montar(ambiente.env)
    try:
        env = dict(ambiente.env, MODULO_PORTA=str(servidor.server_address[1]),
                   MODULO_PASTA=str(Path(ambiente.env["MODULO_PASTA"]).parent / "outra"))
        trocar_ambiente(monkeypatch, env)
        assert partida.main([]) == 2
        assert recusou(capsys, ambiente.segredos()).startswith("porta")
    finally:
        desligar(servidor, c)


def test_montar_retoma_antes_de_abrir_a_porta(ambiente, monkeypatch, laudos):
    ordem: list[str] = []
    retomar, iniciar, criar = Comandante.retomar, Comandante.iniciar, partida.criar_servidor

    def anotar(nome, funcao):
        def chamar(*args, **kwargs):
            ordem.append(nome)
            return funcao(*args, **kwargs)
        return chamar

    monkeypatch.setattr(Comandante, "retomar", anotar("retomar", retomar))
    monkeypatch.setattr(Comandante, "iniciar", anotar("iniciar", iniciar))
    monkeypatch.setattr(partida, "criar_servidor", anotar("porta", criar))
    servidor, c = partida.montar(ambiente.env)
    try:
        assert ordem == ["retomar", "porta", "iniciar"]
        # "No máximo a cada 5 s": o despachante pergunta a saúde da caixa e da leitura a cada 5 s.
        assert partida.SAUDE_INTERVALO_S == 5.0 and c.lim.saude_intervalo_s == 5.0
        servir(servidor)
        esperar_que(lambda: pedir_saude(servidor, ambiente.env["INGESTAO_CODIGO"]) == {
            "modulo": True, "caixa": True, "leitura": True, "modelo_carregado": True}, prazo_s=15,
            o_que="caixa e leitura de pé")
        p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
        esperar_que(lambda: c.estado_publico(p) == "pronto", prazo_s=15, o_que="o documento ficar pronto")
        validar_consulta(consulta.montar_consulta(c, p))
    finally:
        desligar(servidor, c)


def test_partida_com_a_leitura_desligada(ambiente, laudos):
    # A retomada pode pedir o catálogo à leitura (R27) antes de a porta abrir: com a leitura desligada, a
    # partida segue, sem travar nem cair.
    ambiente.leitura.comportamentos.append("segura")
    servidor, c = partida.montar(ambiente.env)
    servidor.server_close()
    p = c.receber(io.BytesIO(laudos[0]), len(laudos[0]), "conta-a")
    esperar_que(lambda: c.documento(p).enviadas == {1}, prazo_s=15, o_que="a página ir para a leitura")
    c.parar(esperar_s=0.5)
    ambiente.leitura.liberar.set()
    time.sleep(0.2)
    ambiente.leitura.desligar()
    # Um resultado guardado sem o evento (queda entre os dois), fora do catálogo conhecido e de outra versão dele.
    resultado = pagina_pronta()
    resultado["versoes"]["catalogo"] = "9.9.9"
    resultado["itens"][0]["exame_id"] = "exame_fora_do_catalogo"
    c.guarda.gravar(_nome_do_resultado(p, 1), _em_json(resultado))
    inicio = time.monotonic()
    servidor, c = partida.montar(ambiente.env)
    try:
        assert time.monotonic() - inicio < 15
        assert c.documento(p).lidas == {1: "falhou"}
        assert not c.guarda.existe(_nome_do_resultado(p, 1))
        servir(servidor)
        saude = pedir_saude(servidor, ambiente.env["INGESTAO_CODIGO"])
        assert saude["leitura"] is False and saude["modelo_carregado"] is False
        vista = consulta.montar_consulta(c, p)
        validar_consulta(vista)
        assert vista["estado"] == "lendo" and vista["paginas"][0]["estado"] == "falhou"
    finally:
        desligar(servidor, c)


def test_verificar(capsys):
    import cryptography

    assert partida.main(["--verificar"]) == 0
    saida = capsys.readouterr()
    resultado = json.loads(saida.out)
    assert resultado == {"modulo": VERSAO, "python": platform.python_version(),
                         "cryptography": cryptography.__version__}


def test_verificar_sem_variaveis_em_outro_processo():
    env = {nome: os.environ[nome] for nome in ("SYSTEMROOT", "SystemRoot", "PATH") if nome in os.environ}
    # stdin=DEVNULL: rodando sem console (em segundo plano, no Windows), herdar o stdin do pytest falha com
    # "identificador inválido" antes de o processo nascer.
    feito = subprocess.run([sys.executable, "-X", "utf8", "-m", "ia.modulo", "--verificar"], cwd=RAIZ, env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    assert feito.returncode == 0, feito.stderr.decode("utf-8", "replace")
    assert set(json.loads(feito.stdout)) == {"modulo", "python", "cryptography"}


def test_opcao_desconhecida(capsys):
    assert partida.main(["--nada"]) == 2
