"""Tarefa 12 do módulo: o medidor de ponta a ponta (ia/modulo/testes/medir_ponta_a_ponta.py).

Parte sem serviço nenhum (resumo, conferência do lote, comparação com os quadros, PNG pelos pontos, busca
dos textos), parte contra um servidor de roteiro do próprio teste (consulta fora do contrato, estado que
volta, prazo, recusa) e parte contra o módulo de pé com a caixa falsa e a leitura falsa (Tarefa 10).
Só dado fictício: os PDFs do lote L-20261121-04, lidos como bytes, e quadros sintéticos.

Os testes que sobem o módulo precisam da cryptography (a guarda) e pulam com "requer cryptography" sem
ela; os outros rodam assim mesmo, porque o medidor roda no Python 3.10 da máquina pequena e precisa ser
importado e exercitado também onde a cryptography falta.
"""
from __future__ import annotations

import ast
import hashlib
import json
import secrets
import struct
import sys
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from ia.comum import pontos
from ia.contrato.conformidade import mudancas_proibidas
from ia.contrato.esquema import protocolo_valido, validar_consulta
from ia.modulo.imagens import pontos_para_png
from ia.modulo.testes import medir_ponta_a_ponta as medidor
from ia.modulo.testes.falsos import VERSAO_DA_CAIXA_FALSA, quadros_sinteticos

try:
    import cryptography  # noqa: F401
except ImportError:
    TEM_CRYPTOGRAPHY = False
else:
    TEM_CRYPTOGRAPHY = True
    from ia.modulo.testes.test_servico import modulo_de_pe, subir_modulo  # noqa: F401

requer_cryptography = pytest.mark.skipif(not TEM_CRYPTOGRAPHY, reason="requer cryptography")

PROTOCOLO = "0b6f3c5e-8d2a-4c1e-9f7a-2b3c4d5e6f70"
VERSOES_ANTES = {"modulo": "0.1.0"}
VERSOES_CAIXA = {"modulo": "0.1.0", "imagem_da_caixa": "0123456789abcdef", "isolamento": "microvm"}
VERSOES_TUDO = {**VERSOES_CAIXA, "leitura": "0.1.0", "modelo": "modelo-teste", "pedido": "3", "regras": "2",
                "catalogo": "0.1.0"}
VERSAO_DO_ROTEIRO = {**VERSOES_TUDO, "servidor_do_modelo": "servidor-teste"}
PACIENTE = "Paciente Roteiro Qwrt"
LABORATORIO = "Laboratorio Roteiro"
VALOR_IMPRESSO = "13,2"


def sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def pontos_de(quadro: bytes) -> str:
    """A impressão dos pontos de um quadro pela definição: SHA-256 de largura e altura (4 bytes cada, big-endian)
    seguidas dos pontos RGB. Calculada aqui sem o medidor, direto do quadro."""
    cab = pontos.ler_cabecalho(quadro)
    return sha(struct.pack(">II", cab.largura, cab.altura) + quadro[pontos.TAMANHO_CABECALHO:])


QUADRO_DO_ROTEIRO = quadros_sinteticos(1, semente="roteiro")[0]
PNG_DO_ROTEIRO = pontos_para_png(pontos.ler_cabecalho(QUADRO_DO_ROTEIRO), QUADRO_DO_ROTEIRO[pontos.TAMANHO_CABECALHO:])


# Consultas montadas à mão, todas conferidas por validar_consulta.

def item_aceitar(ordem: int = 1, valor_impresso: str = VALOR_IMPRESSO, valor: float = 13.2) -> dict:
    return {"ordem": ordem, "impresso": {"exame": "EXAME QWJZ", "valor": valor_impresso, "unidade": "g/dL",
                                         "referencia": None},
            "exame_id": "hemoglobina", "valor": valor, "unidade": "g/dL", "valor_padrao": valor,
            "unidade_padrao": "g/dL", "situacao": "aceitar", "motivos": [], "ajustes": []}


def item_confirmar(ordem: int = 2) -> dict:
    return {"ordem": ordem, "impresso": {"exame": "EXAME SEM CATALOGO", "valor": "45,0", "unidade": "mg/dL",
                                         "referencia": None},
            "exame_id": None, "valor": 45.0, "unidade": "mg/dL", "valor_padrao": None, "unidade_padrao": None,
            "situacao": "confirmar", "motivos": ["nome_nao_reconhecido"], "ajustes": []}


def consulta(estado: str, paginas=("pronta",), itens=None, recusa: str = "nao_abriu") -> dict:
    c = {"protocolo": PROTOCOLO, "estado": estado}
    if estado in ("recebido", "abrindo"):
        c["versoes"] = dict(VERSOES_ANTES)
    elif estado == "recusado":
        c["versoes"] = dict(VERSOES_CAIXA)
        c["recusa"] = recusa
    else:
        c["versoes"] = dict(VERSOES_CAIXA if estado == "aguardando_leitura" else VERSOES_TUDO)
        documento = {"paginas": len(paginas), "copia_limpa": f"/leituras/{PROTOCOLO}/copia-limpa.pdf"}
        if estado == "pronto":
            documento.update({"laboratorio": LABORATORIO, "paciente": PACIENTE,
                              "data_coleta": {"valor": "2026-03-14", "situacao": "aceitar", "motivos": [],
                                              "ajustes": []},
                              "data_liberacao": "2026-03-15"})
        c["documento"] = documento
        c["paginas"] = []
        for numero, estado_da_pagina in enumerate(paginas, start=1):
            pagina = {"numero": numero, "estado": estado_da_pagina, "imagem": f"/leituras/{PROTOCOLO}/paginas/{numero}.png",
                      "endireitada": False, "itens": []}
            if estado_da_pagina == "pronta":
                pagina["itens"] = itens if itens is not None else [item_aceitar(1), item_confirmar(2)]
            c["paginas"].append(pagina)
    validar_consulta(c)
    return c


# Servidor de roteiro: POST /leituras dá 202; cada GET da consulta devolve o próximo passo do roteiro (o último
# se repete); as imagens são sempre PNG_DO_ROTEIRO.

class _Roteiro(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, codigo: str, passos: list, png: bytes):
        self.codigo = codigo
        self.passos = list(passos)
        self.png = png
        self.tipo_do_png = "image/png"
        self.versoes = [VERSAO_DO_ROTEIRO]  # uma resposta de /versao por chamada; a última se repete
        self.envios = 0
        self.consultas = 0
        self.trava = threading.Lock()
        super().__init__(("127.0.0.1", 0), _ManipuladorDoRoteiro)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


class _ManipuladorDoRoteiro(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *_args) -> None:
        pass

    def _responder(self, status: int, corpo: bytes, tipo: str = "application/json; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _autorizado(self) -> bool:
        return self.headers.get("Authorization") == "Bearer " + self.server.codigo

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if not self._autorizado():
            self._responder(401, b'{"erro": "codigo_de_acesso"}')
            return
        with self.server.trava:
            self.server.envios += 1
        self._responder(202, json.dumps({"protocolo": PROTOCOLO}).encode())

    def do_GET(self) -> None:
        if not self._autorizado():
            self._responder(401, b'{"erro": "codigo_de_acesso"}')
        elif self.path == "/versao":
            with self.server.trava:
                versoes = self.server.versoes
                versao = versoes.pop(0) if len(versoes) > 1 else versoes[0]
            self._responder(200, json.dumps(versao).encode())
        elif self.path == f"/leituras/{PROTOCOLO}":
            with self.server.trava:
                self.server.consultas += 1
                passos = self.server.passos
                status, obj = passos.pop(0) if len(passos) > 1 else passos[0]
            self._responder(status, obj if isinstance(obj, bytes) else json.dumps(obj).encode())
        elif self.path.startswith(f"/leituras/{PROTOCOLO}/paginas/"):
            self._responder(200, self.server.png, self.server.tipo_do_png)
        else:
            self._responder(404, b'{"erro": "nao_encontrado"}')


@pytest.fixture
def roteiro():
    subidos = []

    def subir(passos: list, png: bytes = PNG_DO_ROTEIRO) -> _Roteiro:
        servidor = _Roteiro(secrets.token_urlsafe(48), [p if isinstance(p, tuple) else (200, p) for p in passos], png)
        linha = threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        linha.start()
        subidos.append((servidor, linha))
        return servidor

    yield subir
    for servidor, linha in subidos:
        servidor.shutdown()
        servidor.server_close()
        linha.join(5)


def acompanhar_roteiro(servidor: _Roteiro, laudo: bytes, **opcoes) -> dict:
    opcoes.setdefault("intervalo_s", 0.02)
    opcoes.setdefault("prazo_s", 20)
    return medidor.acompanhar(servidor.url, servidor.codigo, laudo, "conta-roteiro", **opcoes)


# resumir

def test_resumir():
    medidas = [
        {"id": "a", "estado_final": "pronto", "ms_pronto": 40000.0, "ms_primeira_imagem": 1000.0},
        {"id": "b", "estado_final": "pronto", "ms_pronto": 50000.0, "ms_primeira_imagem": 1200.0},
        {"id": "c", "estado_final": "pronto", "ms_pronto": 45500.0, "ms_primeira_imagem": 1100.0},
        {"id": "d", "estado_final": "pronto", "ms_pronto": 9000.0, "ms_primeira_imagem": 900.0},
        {"id": "e", "estado_final": "pronto", "ms_pronto": 11000.0, "ms_primeira_imagem": 950.0},
        {"id": "f", "estado_final": "pronto", "ms_pronto": 7000.0, "ms_primeira_imagem": 1000.0},
        # Fora das médias: só documento pronto entra (um recusado e um que parou em lendo pelo prazo).
        {"id": "g", "estado_final": "recusado", "ms_pronto": None, "ms_primeira_imagem": None},
        {"id": "h", "estado_final": "lendo", "ms_pronto": None, "ms_primeira_imagem": 99999.0},
        # Pronto com página que a leitura não leu: tempo curto de falha, fora das médias e do pior.
        {"id": "i", "estado_final": "pronto", "paginas_falhou": 1, "ms_pronto": 100.0, "ms_primeira_imagem": 50.0},
        {"id": "j", "estado_final": "pronto", "paginas_falhou": 0, "ms_pronto": 8000.0, "ms_primeira_imagem": 950.0},
    ]
    # 9 exames já é página cheia; 8 é curta.
    itens = {"a": 24, "b": 18, "c": 9, "d": 8, "e": 4, "f": 1, "g": 24, "h": 4, "i": 24, "j": 2}
    resumo = medidor.resumir(medidas, itens)
    assert resumo["cheia"] == {
        "documentos": 5, "nas_contas": 3, "fora_das_contas": {"nao_terminou_pronto": 1, "pronto_com_pagina_que_falhou": 1},
        "ms_pronto": {"media": 45166.7, "pior": 50000.0, "resolucao_ms": 500.0},
        "ms_primeira_imagem": {"media": 1100.0, "pior": 1200.0, "resolucao_ms": 500.0}}
    assert resumo["curta"] == {
        "documentos": 5, "nas_contas": 4, "fora_das_contas": {"nao_terminou_pronto": 1, "pronto_com_pagina_que_falhou": 0},
        "ms_pronto": {"media": 8750.0, "pior": 11000.0, "resolucao_ms": 500.0},
        "ms_primeira_imagem": {"media": 950.0, "pior": 1000.0, "resolucao_ms": 500.0}}
    assert resumo["pior"] == {"ms_pronto": 50000.0, "ms_primeira_imagem": 1200.0}
    assert resumo["intervalo_de_consulta_s"] == 0.5
    assert "9" in resumo["criterio"] and "falhou" in resumo["criterio"]

    def chaves(valor) -> set[str]:
        if not isinstance(valor, dict):
            return set()
        return set(valor).union(*(chaves(dentro) for dentro in valor.values()))

    assert chaves(resumo) == {"criterio", "intervalo_de_consulta_s", "cheia", "curta", "pior", "documentos",
                              "nas_contas", "fora_das_contas", "nao_terminou_pronto", "pronto_com_pagina_que_falhou",
                              "ms_pronto", "ms_primeira_imagem", "media", "resolucao_ms"}  # sem mediana
    # O intervalo usado vai ao lado dos tempos: o erro deles chega a um intervalo.
    rapido = medidor.resumir(medidas, itens, intervalo_s=0.05)
    assert rapido["intervalo_de_consulta_s"] == 0.05 and rapido["cheia"]["ms_primeira_imagem"]["resolucao_ms"] == 50.0
    # Grupo vazio: sem média nem pior, sem quebrar.
    so_cheias = medidor.resumir(medidas[:3], itens)
    assert so_cheias["curta"] == {
        "documentos": 0, "nas_contas": 0, "fora_das_contas": {"nao_terminou_pronto": 0, "pronto_com_pagina_que_falhou": 0},
        "ms_pronto": {"media": None, "pior": None, "resolucao_ms": 500.0},
        "ms_primeira_imagem": {"media": None, "pior": None, "resolucao_ms": 500.0}}
    with pytest.raises(ValueError):
        medidor.resumir([{"id": "x", "estado_final": "pronto", "ms_pronto": 1.0, "ms_primeira_imagem": 1.0}], itens)


# conferir_lote

def _gravar_registro(caminho: Path, documentos: list[dict]) -> None:
    caminho.write_text(json.dumps({"lote": "L-TESTE", "documentos": documentos}), encoding="utf-8")


def test_conferir_lote_aceita_e_recusa(tmp_path, laudos):
    pasta = tmp_path / "lote"
    pasta.mkdir()
    registro = tmp_path / "registro.json"
    documentos = []
    for ident, dados, itens in zip(("doc_c", "doc_a", "doc_b"), laudos, (24, 4, 9)):
        (pasta / f"{ident}.pdf").write_bytes(dados)
        documentos.append({"id": ident, "laboratorio": "ficticio", "itens": itens, "pdf_sha256": sha(dados)})
    _gravar_registro(registro, documentos)
    assert medidor.conferir_lote(pasta, registro) == [
        ("doc_a", pasta / "doc_a.pdf", 4), ("doc_b", pasta / "doc_b.pdf", 9), ("doc_c", pasta / "doc_c.pdf", 24)]

    # Um PDF com o SHA-256 certo no registro, mas fora da lista de fictícios.
    fora = b"%PDF-1.7\n" + secrets.token_bytes(64)
    (pasta / "doc_d.pdf").write_bytes(fora)
    _gravar_registro(registro, documentos + [{"id": "doc_d", "itens": 3, "pdf_sha256": sha(fora)}])
    with pytest.raises(SystemExit) as erro:
        medidor.conferir_lote(pasta, registro)
    assert erro.value.code == "FORA DA LISTA: doc_d"
    (pasta / "doc_d.pdf").unlink()
    _gravar_registro(registro, documentos)

    # Arquivo que não bate com o registro.
    (pasta / "doc_b.pdf").write_bytes(laudos[2] + b"\n")
    with pytest.raises(SystemExit) as erro:
        medidor.conferir_lote(pasta, registro)
    assert erro.value.code == "LOTE NÃO CONFERE: doc_b"
    (pasta / "doc_b.pdf").write_bytes(laudos[2])

    # Arquivo que falta.
    (pasta / "doc_a.pdf").rename(tmp_path / "doc_a.pdf")
    with pytest.raises(SystemExit) as erro:
        medidor.conferir_lote(pasta, registro)
    assert erro.value.code == "LOTE NÃO CONFERE: doc_a"
    (tmp_path / "doc_a.pdf").rename(pasta / "doc_a.pdf")

    # PDF a mais na pasta, fora do registro.
    (pasta / "extra.PDF").write_bytes(laudos[0])
    with pytest.raises(SystemExit) as erro:
        medidor.conferir_lote(pasta, registro)
    assert erro.value.code == "LOTE NÃO CONFERE: extra"
    (pasta / "extra.PDF").unlink()
    assert len(medidor.conferir_lote(pasta, registro)) == 3

    # Registro torto: id que não serve de nome, SHA-256 fora do formato, itens que não é inteiro.
    for torto in ({"id": "../doc_a", "itens": 4, "pdf_sha256": sha(laudos[1])},
                  {"id": "doc_a", "itens": 4, "pdf_sha256": "abc"},
                  {"id": "doc_a", "itens": True, "pdf_sha256": sha(laudos[1])}):
        _gravar_registro(registro, [torto])
        with pytest.raises(SystemExit) as erro:
            medidor.conferir_lote(pasta, registro)
        assert str(erro.value.code).startswith("REGISTRO DO LOTE INVÁLIDO")


# PNG pelos pontos (R23)

def _bloco(tipo: bytes, conteudo: bytes) -> bytes:
    return struct.pack(">I", len(conteudo)) + tipo + conteudo + struct.pack(">I", zlib.crc32(tipo + conteudo) & 0xFFFFFFFF)


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _filtrar(corpo: bytes, largura: int, altura: int, filtro) -> bytes:
    """As linhas com o filtro pedido (0 a 4, ou "misto": um por linha), escritas aqui sem o medidor."""
    passo = largura * 3
    saida = bytearray()
    anterior = bytes(passo)
    for y in range(altura):
        linha = corpo[y * passo:(y + 1) * passo]
        f = y % 5 if filtro == "misto" else filtro
        saida.append(f)
        for i in range(passo):
            a = linha[i - 3] if i >= 3 else 0
            b = anterior[i]
            c = anterior[i - 3] if i >= 3 else 0
            previsto = (0, a, b, (a + b) // 2, _paeth(a, b, c))[f]
            saida.append((linha[i] - previsto) & 0xFF)
        anterior = linha
    return bytes(saida)


def _png(largura: int, altura: int, linhas: bytes, *, pedacos: int = 1, extra: bytes = b"", tipo_de_cor: int = 2,
         nivel: int = 9, depois: bytes = b"") -> bytes:
    comprimido = zlib.compress(linhas, nivel)
    tamanho = -(-len(comprimido) // pedacos)
    idats = b"".join(_bloco(b"IDAT", comprimido[i:i + tamanho]) for i in range(0, len(comprimido), tamanho))
    ihdr = struct.pack(">IIBBBBB", largura, altura, 8, tipo_de_cor, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _bloco(b"IHDR", ihdr) + extra + idats + _bloco(b"IEND", b"") + depois


def test_png_comparado_pelos_pontos():
    cab = pontos.ler_cabecalho(QUADRO_DO_ROTEIRO)
    corpo = QUADRO_DO_ROTEIRO[pontos.TAMANHO_CABECALHO:]
    esperado = pontos_de(QUADRO_DO_ROTEIRO)
    assert medidor.resumo_do_png(PNG_DO_ROTEIRO) == esperado
    assert medidor.sha256_dos_pontos(cab.largura, cab.altura, corpo) == esperado
    # Outro zlib, outros filtros, IDAT em pedaços e bloco auxiliar: outros bytes, os mesmos pontos.
    for filtro in (0, 1, 2, 3, 4, "misto"):
        outro = _png(cab.largura, cab.altura, _filtrar(corpo, cab.largura, cab.altura, filtro), pedacos=3,
                     extra=_bloco(b"tEXt", b"Comment\x00teste"))
        assert outro != PNG_DO_ROTEIRO
        assert medidor.resumo_do_png(outro) == esperado, filtro
    # Pontos espalhados (cada byte de um SHA-256), para o filtro Paeth cair em empates de verdade.
    espalhado = b"".join(hashlib.sha256(i.to_bytes(4, "big")).digest() for i in range(len(corpo) // 32 + 1))[:len(corpo)]
    for filtro in (4, "misto"):
        png = _png(cab.largura, cab.altura, _filtrar(espalhado, cab.largura, cab.altura, filtro))
        assert medidor.resumo_do_png(png) == sha(struct.pack(">II", cab.largura, cab.altura) + espalhado), filtro
    # Pontos diferentes, impressão diferente.
    trocado = bytearray(corpo)
    trocado[0] ^= 1
    assert medidor.sha256_dos_pontos(cab.largura, cab.altura, bytes(trocado)) != esperado
    assert medidor.sha256_dos_pontos(cab.altura, cab.largura, corpo) != esperado


def test_png_fora_do_formato_e_recusado():
    cab = pontos.ler_cabecalho(QUADRO_DO_ROTEIRO)
    corpo = QUADRO_DO_ROTEIRO[pontos.TAMANHO_CABECALHO:]
    linhas = _filtrar(corpo, cab.largura, cab.altura, 0)
    crc_errado = bytearray(PNG_DO_ROTEIRO)
    crc_errado[8 + 8 + 13] ^= 0xFF  # um byte do CRC do IHDR
    filtro_5 = bytearray(linhas)
    filtro_5[0] = 5
    tortos = {
        "assinatura": b"\x89PNX" + PNG_DO_ROTEIRO[4:],
        "crc": bytes(crc_errado),
        "rgba": _png(cab.largura, cab.altura, linhas, tipo_de_cor=6),
        "sobra_depois_do_fim": _png(cab.largura, cab.altura, linhas, depois=b"\x00"),
        "linha_a_mais": _png(cab.largura, cab.altura, linhas + linhas[: cab.largura * 3 + 1]),
        "linha_a_menos": _png(cab.largura, cab.altura, linhas[: -(cab.largura * 3 + 1)]),
        "filtro_5": _png(cab.largura, cab.altura, bytes(filtro_5)),
        "cortado": PNG_DO_ROTEIRO[:-10],
        "sem_iend": PNG_DO_ROTEIRO[:-12],
        "bloco_critico_desconhecido": _png(cab.largura, cab.altura, linhas, extra=_bloco(b"ABCD", b"x")),
        "vazio": b"",
        "iend_com_conteudo": _png(cab.largura, cab.altura, linhas)[:-12] + _bloco(b"IEND", b"x"),
        "plte_depois_do_idat": _png(cab.largura, cab.altura, linhas)[:-12] + _bloco(b"PLTE", bytes(3))
        + _bloco(b"IEND", b""),
    }
    # A paleta sugerida antes dos dados é permitida em RGB, e não muda os pontos.
    com_paleta = _png(cab.largura, cab.altura, linhas, extra=_bloco(b"PLTE", bytes(3)))
    assert medidor.resumo_do_png(com_paleta) == pontos_de(QUADRO_DO_ROTEIRO)
    for nome, dados in tortos.items():
        with pytest.raises(medidor.PngInvalido):
            medidor.resumo_do_png(dados)
            pytest.fail(nome)


# comparar_com_quadros

def _gravar_quadros(pasta: Path, documentos: dict[str, list[bytes]], versao: str) -> list[dict]:
    entradas = []
    for ident, quadros in documentos.items():
        arquivo = b"".join(quadros)
        (pasta / f"{ident}.quadros").write_bytes(arquivo)
        entradas.append({"id": ident, "pdf_sha256": sha(ident.encode()), "paginas": len(quadros), "bytes": len(arquivo),
                         "quadros_sha256": sha(arquivo)})
    manifesto = {"lote": "L-TESTE", "formato": "SDLKPX01", "dpi": 50, "versao_da_caixa": versao,
                 "documentos": entradas}
    (pasta / "manifesto.json").write_text(json.dumps(manifesto), encoding="utf-8")
    return entradas


def test_comparar_com_quadros(tmp_path):
    versao = "0123456789abcdef"
    quadros = {"doc_a": quadros_sinteticos(2, semente="a"), "doc_b": quadros_sinteticos(1, semente="b")}
    _gravar_quadros(tmp_path, quadros, versao)

    def medida(ident: str, **trocas) -> dict:
        m = {"id": ident, "estado_final": "pronto", "pdf_sha256": sha(ident.encode()),
             "png": [pontos_de(q) for q in quadros[ident]]}
        m.update(trocas)
        return m

    medidas = [medida("doc_a"), medida("doc_b")]
    assert medidor.comparar_com_quadros(medidas, tmp_path, versao) == []
    # Um PNG trocado: a falha diz o id e a página.
    trocada = medida("doc_b", png=[pontos_de(quadros["doc_a"][0])])
    assert medidor.comparar_com_quadros([medidas[0], trocada], tmp_path, versao) == ["png_diferente: doc_b pagina 1"]
    # Imagem que não baixou (None) também é diferente.
    assert medidor.comparar_com_quadros([medida("doc_a", png=[None, pontos_de(quadros["doc_a"][1])])], tmp_path,
                                        versao) == ["png_diferente: doc_a pagina 1"]
    # Outra versão da caixa: não compara.
    assert medidor.comparar_com_quadros([trocada], tmp_path, "fedcba9876543210") == ["versao_da_caixa_diferente"]
    assert medidor.comparar_com_quadros(medidas, tmp_path, None) == ["versao_da_caixa_diferente"]
    # Documento que não está no manifesto, número de páginas diferente, PDF diferente do manifesto.
    assert medidor.comparar_com_quadros([medida("doc_a", id="doc_x")], tmp_path, versao) == ["sem_quadros: doc_x"]
    assert medidor.comparar_com_quadros([medida("doc_a", png=[pontos_de(quadros["doc_a"][0])])], tmp_path,
                                        versao) == ["paginas_diferentes: doc_a"]
    assert medidor.comparar_com_quadros([medida("doc_a", pdf_sha256="0" * 64)], tmp_path,
                                        versao) == ["pdf_diferente: doc_a"]
    # Documento que não ficou pronto não tem imagem: fica de fora (a falha dele é outra).
    assert medidor.comparar_com_quadros([medida("doc_a", estado_final="recusado", png=[])], tmp_path, versao) == []
    # Arquivo de quadros que não bate com o manifesto.
    arquivo = tmp_path / "doc_a.quadros"
    alterado = bytearray(arquivo.read_bytes())
    alterado[-1] ^= 1
    arquivo.write_bytes(bytes(alterado))
    assert medidor.comparar_com_quadros(medidas, tmp_path, versao) == ["quadros_nao_conferem: doc_a"]
    # Manifesto ilegível.
    (tmp_path / "manifesto.json").write_text("{", encoding="utf-8")
    assert medidor.comparar_com_quadros(medidas, tmp_path, versao) == ["manifesto_ilegivel"]


# acompanhar, contra o servidor de roteiro

def test_acompanhar_caminho_normal_no_roteiro(roteiro, laudos):
    servidor = roteiro([consulta("recebido"), consulta("abrindo"), consulta("aguardando_leitura", ("aguardando",)),
                        consulta("lendo", ("lendo",)), consulta("lendo", ("pronta",)), consulta("pronto")])
    medida = acompanhar_roteiro(servidor, laudos[0])
    assert medida["protocolo"] == PROTOCOLO and medida["estado_final"] == "pronto" and medida["recusa"] is None
    assert medida["consultas"] == 6 and medida["consultas_invalidas"] == 0 and medida["erros_de_contrato"] == []
    assert medida["estados_voltaram"] is False and medida["itens_mudaram"] is False and medida["prazo_esgotado"] is False
    assert medida["estados_vistos"] == ["recebido", "abrindo", "aguardando_leitura", "lendo", "pronto"]
    # A primeira imagem é a da primeira consulta com documento (aguardando_leitura), três consultas antes do pronto.
    assert 0 <= medida["ms_aceite"] <= medida["ms_primeira_imagem"] < medida["ms_pronto"]
    assert (medida["paginas"], medida["itens"], medida["aceitar"], medida["confirmar"], medida["paginas_falhou"]) == (
        1, 2, 1, 1, 0)
    assert medida["png"] == [pontos_de(QUADRO_DO_ROTEIRO)] and medida["png_erros"] == []
    assert medida["envio_status"] == 202 and medida["envio_erro"] is None
    assert set(medida["textos_vistos"]) == {("paciente", PACIENTE), ("laboratorio", LABORATORIO),
                                            ("valor", VALOR_IMPRESSO), ("valor", "45,0")}
    assert servidor.envios == 1


def test_acompanhar_conta_consulta_invalida(roteiro, laudos):
    lendo_sem_documento = {"protocolo": PROTOCOLO, "estado": "lendo", "versoes": VERSOES_TUDO}
    outro_protocolo = dict(consulta("abrindo"), protocolo="1b6f3c5e-8d2a-4c1e-9f7a-2b3c4d5e6f70")
    servidor = roteiro([consulta("recebido"), lendo_sem_documento, (500, {"erro": "interno"}), (200, b"nao e json"),
                        outro_protocolo, consulta("pronto")])
    medida = acompanhar_roteiro(servidor, laudos[0])
    assert medida["consultas"] == 6 and medida["consultas_invalidas"] == 4
    assert medida["estado_final"] == "pronto" and medida["estados_voltaram"] is False
    erros = " ".join(medida["erros_de_contrato"])
    assert "documento: ausente" in erros and "500" in erros
    # As mensagens nunca repetem o que veio no corpo.
    assert "interno" not in erros and "nao e json" not in erros


def test_acompanhar_ve_estado_que_volta(roteiro, laudos):
    servidor = roteiro([consulta("recebido"), consulta("aguardando_leitura", ("aguardando",)), consulta("abrindo"),
                        consulta("pronto")])
    medida = acompanhar_roteiro(servidor, laudos[0])
    assert medida["estados_voltaram"] is True and medida["consultas_invalidas"] == 0
    assert medida["estado_final"] == "pronto"
    # Página que volta de pronta para lendo, com o documento em lendo.
    servidor = roteiro([consulta("lendo", ("pronta", "aguardando")), consulta("lendo", ("lendo", "lendo")),
                        consulta("pronto", ("pronta", "pronta"))])
    assert acompanhar_roteiro(servidor, laudos[0])["estados_voltaram"] is True
    # Página que volta de lendo para aguardando, sem nunca ter terminado.
    servidor = roteiro([consulta("lendo", ("lendo",)), consulta("lendo", ("aguardando",)), consulta("pronto")])
    assert acompanhar_roteiro(servidor, laudos[0])["estados_voltaram"] is True
    # Página pronta que vira falhou (mesma altura na ordem, mas página terminada não muda mais).
    servidor = roteiro([consulta("lendo", ("pronta", "lendo")), consulta("lendo", ("falhou", "lendo")),
                        consulta("pronto", ("falhou", "pronta"))])
    assert acompanhar_roteiro(servidor, laudos[0])["estados_voltaram"] is True
    # Recusa depois de aberto: recusado só a partir de recebido ou abrindo.
    servidor = roteiro([consulta("aguardando_leitura", ("aguardando",)), consulta("recusado")])
    medida = acompanhar_roteiro(servidor, laudos[0])
    assert medida["estados_voltaram"] is True and medida["estado_final"] == "recusado"
    servidor = roteiro([consulta("abrindo"), consulta("recusado")])
    assert acompanhar_roteiro(servidor, laudos[0])["estados_voltaram"] is False
    # Número de páginas que muda.
    servidor = roteiro([consulta("lendo", ("lendo", "lendo")), consulta("pronto", ("pronta",))])
    assert acompanhar_roteiro(servidor, laudos[0])["estados_voltaram"] is True
    # Itens de página pronta que mudam: não é estado voltando, mas é anotado.
    servidor = roteiro([consulta("lendo", ("pronta",)), consulta("pronto", itens=[item_aceitar(1, "13,3", 13.3)])])
    medida = acompanhar_roteiro(servidor, laudos[0])
    assert medida["itens_mudaram"] is True and medida["estados_voltaram"] is False


def test_mudancas_igual_a_conformidade():
    # O medidor não importa ia.contrato.conformidade (só as peças nomeadas), então copia a régua de
    # mudancas_proibidas. Os mesmos pares, as mesmas respostas: a cópia não pode divergir da original.
    outros_itens = [item_aceitar(1, "13,3", 13.3)]
    vistas = [
        consulta("recebido"), consulta("abrindo"), consulta("aguardando_leitura", ("aguardando",)),
        consulta("lendo", ("aguardando",)), consulta("lendo", ("lendo",)), consulta("lendo", ("pronta",)),
        consulta("lendo", ("pronta",), itens=outros_itens), consulta("lendo", ("falhou",)), consulta("pronto"),
        consulta("pronto", itens=outros_itens), consulta("pronto", ("falhou",)),
        consulta("recusado", recusa="nao_abriu"), consulta("recusado", recusa="tipo_nao_aceito"),
        consulta("aguardando_leitura", ("aguardando", "aguardando")), consulta("lendo", ("pronta", "lendo")),
        consulta("lendo", ("lendo", "pronta")), consulta("pronto", ("pronta", "falhou")),
    ]
    pares = 0
    for anterior in vistas:
        for atual in vistas:
            erros = mudancas_proibidas(anterior, atual)
            voltou, mudaram = medidor._mudancas(anterior, atual)
            assert voltou == any("itens" not in erro for erro in erros), (anterior, atual, erros)
            assert mudaram == any("itens" in erro for erro in erros), (anterior, atual, erros)
            pares += 1
    assert pares == len(vistas) ** 2


def test_acompanhar_recusa_e_prazo(roteiro, laudos):
    servidor = roteiro([consulta("recebido"), consulta("recusado", recusa="nao_abriu")])
    medida = acompanhar_roteiro(servidor, laudos[0])
    assert (medida["estado_final"], medida["recusa"], medida["paginas"], medida["png"]) == ("recusado", "nao_abriu", None,
                                                                                            [])
    assert medida["ms_pronto"] is None and medida["ms_primeira_imagem"] is None and medida["itens"] == 0
    # Preso em abrindo: o prazo corta e o estado final é o último visto.
    servidor = roteiro([consulta("abrindo")])
    inicio = time.monotonic()
    medida = acompanhar_roteiro(servidor, laudos[0], intervalo_s=0.05, prazo_s=0.4)
    assert time.monotonic() - inicio < 5
    assert medida["prazo_esgotado"] is True and medida["estado_final"] == "abrindo" and medida["ms_pronto"] is None


def test_acompanhar_imagem_invalida(roteiro, laudos):
    servidor = roteiro([consulta("pronto")], png=b"\x89PNG\r\n\x1a\nquebrado")
    medida = acompanhar_roteiro(servidor, laudos[0])
    assert medida["estado_final"] == "pronto" and medida["png"] == [None] and len(medida["png_erros"]) == 1
    # PNG bom com outro Content-Type também não vale.
    servidor = roteiro([consulta("pronto")])
    servidor.tipo_do_png = "image/jpeg"
    medida = acompanhar_roteiro(servidor, laudos[0])
    assert medida["png"] == [None] and len(medida["png_erros"]) == 1


def test_acompanhar_so_manda_ficticio_da_lista(roteiro):
    servidor = roteiro([consulta("pronto")])
    with pytest.raises(ValueError):
        acompanhar_roteiro(servidor, b"%PDF-1.7\n" + secrets.token_bytes(64))
    with pytest.raises(ValueError):
        medidor.acompanhar("http://10.0.0.5:8080", servidor.codigo, b"%PDF-", "conta-roteiro")
    assert servidor.envios == 0


def test_acompanhar_codigo_errado(roteiro, laudos):
    servidor = roteiro([consulta("pronto")])
    medida = medidor.acompanhar(servidor.url, secrets.token_urlsafe(48), laudos[0], "conta-roteiro", intervalo_s=0.02,
                                prazo_s=5)
    assert medida["envio_status"] == 401 and medida["protocolo"] is None and medida["estado_final"] is None
    assert servidor.envios == 0 and servidor.consultas == 0


# acompanhar e principal, contra o módulo de pé (Tarefa 10)

@requer_cryptography
def test_acompanhar_contra_modulo_com_falsos(modulo_de_pe, caixa_falsa, leitura_falsa, laudos):
    m = modulo_de_pe
    resumo = sha(laudos[0])
    caixa_falsa.paginas_por_sha[resumo] = 2
    medida = medidor.acompanhar(m.url, m.codigo, laudos[0], "conta-medidor", intervalo_s=0.05, prazo_s=60)
    assert medida["estado_final"] == "pronto" and medida["recusa"] is None
    assert medida["consultas_invalidas"] == 0 and medida["estados_voltaram"] is False
    assert medida["itens_mudaram"] is False and medida["prazo_esgotado"] is False
    assert protocolo_valido(medida["protocolo"])
    assert 0 <= medida["ms_aceite"] <= medida["ms_primeira_imagem"] <= medida["ms_pronto"]
    assert (medida["paginas"], medida["itens"], medida["aceitar"], medida["confirmar"], medida["paginas_falhou"]) == (
        2, 4, 2, 2, 0)
    # As imagens servidas pelo módulo têm os pontos que a caixa (falsa) mandou.
    assert medida["png"] == [pontos_de(q) for q in quadros_sinteticos(2, semente=resumo)]
    assert {("paciente", "Paciente Ficticia Zyxw"), ("laboratorio", "Laboratorio Ficticio"), ("valor", "987,654"),
            ("valor", "12")} <= set(medida["textos_vistos"])


@requer_cryptography
def test_principal_reprova_pagina_que_falhou_no_modulo(modulo_de_pe, leitura_falsa, laudos, tmp_path, monkeypatch,
                                                       capsys):
    # A leitura não leu a página: o documento fica pronto, mas a rodada reprova e o tempo dele sai das médias.
    m = modulo_de_pe
    monkeypatch.setattr(medidor, "ler_maquina", lambda: {"tipo": None, "zona": None, "origem": "teste"})
    arquivo_do_codigo = tmp_path / "codigo"
    arquivo_do_codigo.write_text(m.codigo, encoding="utf-8")
    leitura_falsa.comportamentos.append("falhou")
    r = _preparar_rodada(tmp_path, laudos[:1], {"crianca09_laudo01": 24}, VERSAO_DA_CAIXA_FALSA)
    saida = tmp_path / "R-20261123-650.json"
    assert medidor.principal(["--url", m.url, "--codigo-arquivo", str(arquivo_do_codigo), "--lote", str(r["lote"]),
                              "--registro", str(r["registro"]), "--rodada", "R-20261123-650", "--quadros",
                              str(r["quadros"]), "--saida", str(saida), "--intervalo", "0.05"]) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261123-650 documentos=1 prontos=1 falhas=1")
    registro = json.loads(saida.read_text(encoding="utf-8"))
    [medida] = registro["medidas"]
    assert (medida["estado_final"], medida["paginas_falhou"], medida["itens"]) == ("pronto", 1, 0)
    assert medida["consultas_invalidas"] == 0 and medida["estados_voltaram"] is False
    assert registro["falhas"] == ["crianca09_laudo01: páginas que falharam na leitura: 1 de 1 (fora das médias)"]
    cheia = registro["resumo"]["cheia"]
    assert cheia["nas_contas"] == 0 and cheia["fora_das_contas"]["pronto_com_pagina_que_falhou"] == 1
    assert cheia["ms_pronto"]["media"] is None and registro["resumo"]["pior"]["ms_pronto"] is None


def _preparar_rodada(tmp_path: Path, laudos: list[bytes], itens: dict[str, int], versao_da_caixa: str,
                     nome: str = "rodada", quadro: bytes | None = None) -> dict:
    """Lote, registro e quadros de uma rodada pequena, uma página por laudo: os quadros da caixa falsa, ou
    `quadro` para todos (o do servidor de roteiro)."""
    base = tmp_path / nome
    lote, quadros = base / "lote", base / "quadros"
    lote.mkdir(parents=True)
    quadros.mkdir()
    documentos, por_id = [], {}
    for (ident, n_itens), dados in zip(itens.items(), laudos):
        (lote / f"{ident}.pdf").write_bytes(dados)
        documentos.append({"id": ident, "itens": n_itens, "pdf_sha256": sha(dados)})
        por_id[ident] = [quadro] if quadro is not None else quadros_sinteticos(1, semente=sha(dados))
    entradas = _gravar_quadros(quadros, por_id, versao_da_caixa)
    for entrada, documento in zip(entradas, documentos):
        entrada["pdf_sha256"] = documento["pdf_sha256"]
    manifesto = json.loads((quadros / "manifesto.json").read_text(encoding="utf-8"))
    manifesto["documentos"] = entradas
    (quadros / "manifesto.json").write_text(json.dumps(manifesto), encoding="utf-8")
    registro = base / "L-TESTE.json"
    _gravar_registro(registro, documentos)
    return {"lote": lote, "quadros": quadros, "registro": registro}


@requer_cryptography
def test_principal_contra_modulo_com_falsos(modulo_de_pe, laudos, tmp_path, monkeypatch, capsys):
    m = modulo_de_pe
    conta = "conta-medidor-" + secrets.token_hex(6)
    monkeypatch.setattr(medidor, "_conta_nova", lambda: conta)
    monkeypatch.setattr(medidor, "ler_maquina", lambda: {"tipo": "maquina-teste", "zona": "zona-teste",
                                                         "origem": "teste"})
    arquivo_do_codigo = tmp_path / "segredos" / "codigo"
    arquivo_do_codigo.parent.mkdir()
    arquivo_do_codigo.write_text(m.codigo + "\n", encoding="utf-8")
    itens = {"crianca09_laudo01": 24, "crianca09_laudo02": 4}
    r = _preparar_rodada(tmp_path, laudos, itens, VERSAO_DA_CAIXA_FALSA)
    saida = tmp_path / "saidas" / "R-20261123-610.json"
    argumentos = ["--url", m.url, "--codigo-arquivo", str(arquivo_do_codigo), "--lote", str(r["lote"]),
                  "--registro", str(r["registro"]), "--rodada", "R-20261123-610", "--quadros", str(r["quadros"]),
                  "--saida", str(saida), "--aquecimento", "--intervalo", "0.1"]
    assert medidor.principal(argumentos) == 0
    impresso = capsys.readouterr()
    assert impresso.out.strip().splitlines()[-1] == (
        "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261123-610 documentos=2 prontos=2 falhas=0")
    texto = saida.read_text(encoding="utf-8")
    registro = json.loads(texto)
    assert registro["rodada"] == "R-20261123-610"
    assert registro["quem_rodou"] == "laço de tarefas, fila modulo"
    assert registro["cenario"] == "C2: quente, um documento por vez"
    assert registro["maquina"] == {"tipo": "maquina-teste", "zona": "zona-teste", "origem": "teste"}
    assert registro["medidor_sha256"] == sha(Path(medidor.__file__).read_bytes())
    assert registro["inicio_utc"] <= registro["fim_utc"] and registro["inicio_utc"].endswith("Z")
    assert registro["versao"]["imagem_da_caixa"] == VERSAO_DA_CAIXA_FALSA
    assert registro["lote"]["documentos"] == [{"id": i, "pdf_sha256": sha(d), "itens": itens[i]}
                                              for i, d in zip(itens, laudos)]
    assert [x["id"] for x in registro["medidas"]] == list(itens)
    assert registro["aquecimento"]["id"] == "crianca09_laudo01"
    assert registro["aquecimento"]["estado_final"] == "pronto"
    assert registro["resumo"]["cheia"]["nas_contas"] == 1 and registro["resumo"]["curta"]["nas_contas"] == 1
    assert registro["intervalo_s"] == 0.1 and registro["resumo"]["intervalo_de_consulta_s"] == 0.1
    assert registro["resumo"]["cheia"]["ms_primeira_imagem"]["resolucao_ms"] == 100.0
    assert registro["versao_no_inicio"]["modulo"] == registro["versao"]["modulo"]
    assert registro["comparacao_com_quadros"] == [] and registro["falhas"] == [] and registro["parada"] is None
    for x in registro["medidas"]:
        assert x["estado_final"] == "pronto" and x["consultas_invalidas"] == 0 and x["estados_voltaram"] is False
        # A leitura falsa mostra paciente, laboratório e os valores "987,654" e "12"; o "12" é curto demais
        # para procurar e fica só na contagem.
        assert x["textos_vistos"]["quantos"] == 4 and x["textos_vistos"]["curtos_nao_procurados"] == 1
        assert {i["tipo"] for i in x["textos_vistos"]["impressoes"]} == {"paciente", "laboratorio", "valor"}
    # Nada de código, conta, paciente, laboratório nem valor de exame no registro ou na saída.
    for proibido in (m.codigo, conta, "Zyxw", "Paciente Ficticia", "Laboratorio Ficticio", "987,654"):
        assert proibido not in texto and proibido not in impresso.out and proibido not in impresso.err, proibido
    # Aquecimento mais dois laudos: três envios, um por vez.
    assert len(m.comandante.diario.protocolos()) == 3

    # Uma rodada não sobrescreve outra: a saída que já existe para antes de mandar qualquer coisa.
    assert medidor.principal(argumentos) == 2
    assert len(m.comandante.diario.protocolos()) == 3

    # Quadros de outra versão da caixa: falha, e a saída diz.
    r = _preparar_rodada(tmp_path, laudos[:1], {"crianca09_laudo01": 24}, "fedcba9876543210", nome="outra")
    saida = tmp_path / "saidas" / "R-20261123-620.json"
    argumentos = ["--url", m.url, "--codigo-arquivo", str(arquivo_do_codigo), "--lote", str(r["lote"]),
                  "--registro", str(r["registro"]), "--rodada", "R-20261123-620", "--quadros", str(r["quadros"]),
                  "--saida", str(saida)]
    assert medidor.principal(argumentos) == 1
    impresso = capsys.readouterr()
    assert impresso.out.strip().splitlines()[-1] == (
        "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261123-620 documentos=1 prontos=1 falhas=1")
    assert json.loads(saida.read_text(encoding="utf-8"))["falhas"] == ["versao_da_caixa_diferente"]


def test_principal_conta_as_falhas_no_roteiro(roteiro, laudos, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(medidor, "ler_maquina", lambda: {"tipo": None, "zona": None, "origem": "teste"})
    # Uma consulta fora do contrato e um estado que volta, num laudo que termina pronto com a imagem certa.
    servidor = roteiro([consulta("recebido"), (500, {"erro": "interno"}), consulta("aguardando_leitura", ("aguardando",)),
                        consulta("abrindo"), consulta("pronto")])
    arquivo_do_codigo = tmp_path / "codigo"
    arquivo_do_codigo.write_text(servidor.codigo, encoding="utf-8")
    r = _preparar_rodada(tmp_path, laudos[:1], {"doc_roteiro": 24}, VERSOES_CAIXA["imagem_da_caixa"],
                         quadro=QUADRO_DO_ROTEIRO)
    saida = tmp_path / "R-20261123-630.json"
    argumentos = ["--url", servidor.url, "--codigo-arquivo", str(arquivo_do_codigo), "--lote", str(r["lote"]),
                  "--registro", str(r["registro"]), "--rodada", "R-20261123-630", "--quadros", str(r["quadros"]),
                  "--saida", str(saida)]
    assert medidor.principal(argumentos) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261123-630 documentos=1 prontos=1 falhas=2")
    registro = json.loads(saida.read_text(encoding="utf-8"))
    assert registro["falhas"] == ["doc_roteiro: 1 consultas fora do contrato", "doc_roteiro: estado voltou"]
    assert registro["comparacao_com_quadros"] == [] and registro["versao"] == VERSAO_DO_ROTEIRO
    # Laudo recusado: uma falha, e nada a comparar.
    servidor.passos[:] = [(200, consulta("recebido")), (200, consulta("recusado", recusa="nao_abriu"))]
    saida = tmp_path / "R-20261123-640.json"
    argumentos[argumentos.index("--saida") + 1] = str(saida)
    argumentos[argumentos.index("--rodada") + 1] = "R-20261123-640"
    assert medidor.principal(argumentos) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261123-640 documentos=1 prontos=0 falhas=1")
    assert json.loads(saida.read_text(encoding="utf-8"))["falhas"] == ["doc_roteiro: terminou recusado (nao_abriu)"]
    # Pronto com a página que a leitura não leu: reprova e sai das médias.
    servidor.passos[:] = [(200, consulta("pronto", ("falhou",)))]
    saida = tmp_path / "R-20261123-645.json"
    argumentos[argumentos.index("--saida") + 1] = str(saida)
    argumentos[argumentos.index("--rodada") + 1] = "R-20261123-645"
    assert medidor.principal(argumentos) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261123-645 documentos=1 prontos=1 falhas=1")
    registro = json.loads(saida.read_text(encoding="utf-8"))
    assert registro["falhas"] == ["doc_roteiro: páginas que falharam na leitura: 1 de 1 (fora das médias)"]
    assert registro["resumo"]["cheia"]["fora_das_contas"] == {"nao_terminou_pronto": 0,
                                                              "pronto_com_pagina_que_falhou": 1}


def _rodada_no_roteiro(tmp_path: Path, servidor: _Roteiro, laudos: list[bytes], itens: dict[str, int], rodada: str,
                       *extras: str) -> tuple[int, dict]:
    """Roda o principal contra o servidor de roteiro (intervalo de 0,02 s). Devolve (o retorno, o registro gravado)."""
    r = _preparar_rodada(tmp_path, laudos, itens, VERSOES_CAIXA["imagem_da_caixa"], nome=rodada,
                         quadro=QUADRO_DO_ROTEIRO)
    arquivo_do_codigo = tmp_path / rodada / "codigo"
    arquivo_do_codigo.write_text(servidor.codigo, encoding="utf-8")
    saida = tmp_path / rodada / f"{rodada}.json"
    retorno = medidor.principal(["--url", servidor.url, "--codigo-arquivo", str(arquivo_do_codigo), "--lote",
                                 str(r["lote"]), "--registro", str(r["registro"]), "--rodada", rodada, "--quadros",
                                 str(r["quadros"]), "--saida", str(saida), "--intervalo", "0.02", *extras])
    return retorno, json.loads(saida.read_text(encoding="utf-8"))


def test_principal_para_no_laudo_que_nao_terminou(roteiro, laudos, tmp_path, monkeypatch, capsys):
    # Um laudo preso em abrindo até o prazo: o seguinte não é mandado (um por vez), e a parada diz por quê.
    monkeypatch.setattr(medidor, "ler_maquina", lambda: {"tipo": None, "zona": None, "origem": "teste"})
    monkeypatch.setattr(medidor, "PRAZO_PADRAO_S", 0.3)
    servidor = roteiro([consulta("abrindo")])
    itens = {"doc_a": 24, "doc_b": 4}
    retorno, registro =_rodada_no_roteiro(tmp_path, servidor, laudos[:2], itens, "R-20261123-660")
    linhas = capsys.readouterr().out.strip().splitlines()
    assert retorno == 1 and servidor.envios == 1
    assert linhas[-1] == "RESULTADO MÓDULO PONTA A PONTA: rodada=R-20261123-660 documentos=1 prontos=0 falhas=2"
    assert [x["id"] for x in registro["medidas"]] == ["doc_a"]
    # O intervalo da linha de comando (0,02 s) é o que acompanhar usa: várias consultas cabem no prazo de 0,3 s.
    assert registro["medidas"][0]["consultas"] >= 5 and registro["intervalo_s"] == 0.02
    assert registro["parada"] == {"id": "doc_a", "motivo": "não terminou no prazo (último estado: abrindo)",
                                  "nao_mandados": ["doc_b"]}
    assert registro["falhas"] == ["doc_a: não chegou a pronto no prazo (último estado: abrindo)",
                                  "rodada parada em doc_a: não terminou no prazo (último estado: abrindo); "
                                  "1 laudos não mandados"]
    # Com aquecimento preso, nenhum laudo medido sai.
    retorno, registro =_rodada_no_roteiro(tmp_path, servidor, laudos[:2], itens, "R-20261123-661", "--aquecimento")
    assert retorno == 1 and servidor.envios == 2 and registro["medidas"] == []
    assert registro["parada"]["id"] == "doc_a" and registro["parada"]["nao_mandados"] == ["doc_a", "doc_b"]
    assert capsys.readouterr().out.strip().splitlines()[-1].endswith("documentos=0 prontos=0 falhas=2")


def test_principal_versao_no_inicio_e_no_fim(roteiro, laudos, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(medidor, "ler_maquina", lambda: {"tipo": None, "zona": None, "origem": "teste"})
    desconhecida = {**VERSAO_DO_ROTEIRO, "imagem_da_caixa": "desconhecida"}
    # Módulo recém-subido: no início a versão da caixa ainda é desconhecida; vale a do fim.
    servidor = roteiro([consulta("pronto")])
    servidor.versoes = [desconhecida, VERSAO_DO_ROTEIRO]
    retorno, registro =_rodada_no_roteiro(tmp_path, servidor, laudos[:1], {"doc_a": 24}, "R-20261123-670")
    assert retorno == 0, registro["falhas"]
    assert registro["versao_no_inicio"] == desconhecida and registro["versao"] == VERSAO_DO_ROTEIRO
    # Conhecida no início e diferente da do fim: a caixa mudou no meio da rodada.
    servidor.versoes = [{**VERSAO_DO_ROTEIRO, "imagem_da_caixa": "aaaaaaaaaaaaaaaa"}, VERSAO_DO_ROTEIRO]
    retorno, registro =_rodada_no_roteiro(tmp_path, servidor, laudos[:1], {"doc_a": 24}, "R-20261123-671")
    assert retorno == 1 and registro["falhas"] == ["versao_da_caixa_mudou_durante_a_rodada"]
    # Desconhecida também no fim: não há o que comparar com os quadros.
    servidor.versoes = [desconhecida]
    retorno, registro =_rodada_no_roteiro(tmp_path, servidor, laudos[:1], {"doc_a": 24}, "R-20261123-672")
    assert retorno == 1 and registro["falhas"] == ["versao_da_caixa_diferente"]
    # Resposta fora do contrato no fim: só o motivo vai para o registro, nunca a resposta crua.
    marca = "Wqkxjhvbmarca"
    servidor.versoes = [VERSAO_DO_ROTEIRO, {"modulo": "0.1.0", "anotacao": marca}]
    retorno, registro =_rodada_no_roteiro(tmp_path, servidor, laudos[:1], {"doc_a": 24}, "R-20261123-673")
    texto = (tmp_path / "R-20261123-673" / "R-20261123-673.json").read_text(encoding="utf-8")
    assert retorno == 1 and registro["versao"] is None and marca not in texto
    assert registro["falhas"][0].startswith("versao no fim: fora do contrato: ")
    assert "versao_da_caixa_diferente" in registro["falhas"]
    # Fora do contrato no início: também só o motivo, e não reprova sozinha.
    servidor.versoes = [{"modulo": "0.1.0", "anotacao": marca}, VERSAO_DO_ROTEIRO]
    retorno, registro =_rodada_no_roteiro(tmp_path, servidor, laudos[:1], {"doc_a": 24}, "R-20261123-674")
    texto = (tmp_path / "R-20261123-674" / "R-20261123-674.json").read_text(encoding="utf-8")
    assert retorno == 0 and marca not in texto
    assert registro["versao_no_inicio"] == {"falha": registro["versao_no_inicio"]["falha"]}
    assert registro["versao_no_inicio"]["falha"].startswith("versao no início: fora do contrato: ")
    capsys.readouterr()


def test_principal_recusa_configuracao(tmp_path, capsys):
    arquivo_do_codigo = tmp_path / "codigo"
    codigo = secrets.token_urlsafe(48)
    arquivo_do_codigo.write_text(codigo, encoding="utf-8")
    (tmp_path / "quadros").mkdir()
    (tmp_path / "lote").mkdir()

    def argumentos(**trocas) -> list[str]:
        valores = {"url": "http://127.0.0.1:9", "codigo-arquivo": str(arquivo_do_codigo), "lote": str(tmp_path / "lote"),
                   "registro": str(tmp_path / "registro.json"), "rodada": "R-20261123-610",
                   "quadros": str(tmp_path / "quadros"), "saida": str(tmp_path / "R-20261123-610.json")}
        valores.update(trocas)
        return [x for chave, valor in valores.items() if valor is not None for x in (f"--{chave}", valor)]

    def recusa(args: list[str], trecho: str) -> None:
        """Devolve 2, diz o motivo na saída de erros e nunca repete o código."""
        assert medidor.principal(args) == 2
        impresso = capsys.readouterr()
        assert trecho in impresso.err, (trecho, impresso.err)
        assert codigo not in impresso.out + impresso.err

    # Tudo com o manifesto e o registro no lugar, para cada recusa ser a do seu motivo.
    (tmp_path / "quadros" / "manifesto.json").write_text("{}", encoding="utf-8")
    falso = b"%PDF-1.7\n" + secrets.token_bytes(32)
    (tmp_path / "lote" / "doc_a.pdf").write_bytes(falso)
    _gravar_registro(tmp_path / "registro.json", [{"id": "doc_a", "itens": 3, "pdf_sha256": "0" * 64}])
    recusa(argumentos(url="http://10.0.0.5:8080"), "loopback")
    recusa(argumentos(url="https://127.0.0.1:8080"), "http://")
    recusa(argumentos(rodada="rodada; rm"), "R-AAAAMMDD-NNN")
    for intervalo in ("0", "-1", "nan", "inf", "meio"):
        recusa(argumentos(intervalo=intervalo), "maior que zero")
    recusa(argumentos(**{"codigo-arquivo": str(tmp_path / "nao-existe")}), "não foi possível ler o arquivo do código")
    curto = tmp_path / "curto"
    curto.write_text("curto", encoding="utf-8")
    recusa(argumentos(**{"codigo-arquivo": str(curto)}), "32 a 256")
    # Arquivo do código dentro do repositório: recusado antes de ler.
    dentro = Path(medidor.__file__).resolve().parents[3] / "nao-existe-codigo-de-teste"
    recusa(argumentos(**{"codigo-arquivo": str(dentro)}), "dentro do repositório")
    (tmp_path / "R-20261123-610.json").write_text("{}", encoding="utf-8")
    recusa(argumentos(), "não sobrescreve")
    (tmp_path / "R-20261123-610.json").unlink()
    (tmp_path / "quadros" / "manifesto.json").unlink()
    recusa(argumentos(), "manifesto.json")
    # Lote que não confere: para antes de mandar qualquer coisa.
    (tmp_path / "quadros" / "manifesto.json").write_text("{}", encoding="utf-8")
    recusa(argumentos(), "LOTE NÃO CONFERE: doc_a")
    assert not (tmp_path / "R-20261123-610.json").exists()


# Os textos vistos: só impressões no registro, e a busca no registro do serviço

def test_procurar_textos_no_registro_do_servico(tmp_path, capsys):
    paciente = "Paciente Ficticia " + chr(0xC3) + "bcd"
    textos = [("paciente", paciente), ("valor", "987,654"), ("valor", "12"), ("laboratorio", "Laboratorio Roteiro"),
              ("valor", "987,654"), ("valor", "4500")]
    impressoes = medidor.impressoes_dos_textos(textos)
    assert all(i["tamanho"] >= 4 for i in impressoes)
    assert {i["tipo"] for i in impressoes} == {"paciente", "laboratorio", "valor"}
    # Fronteira só para os textos só numéricos.
    assert {(i["tipo"], i["fronteira"]) for i in impressoes} == {("paciente", False), ("laboratorio", False),
                                                                 ("valor", True)}
    for _, t in textos:
        assert t not in json.dumps(impressoes, ensure_ascii=False)
    with pytest.raises(ValueError):
        medidor.impressoes_dos_textos([("exame", "Hemoglobina")])

    def achados(conteudo: bytes) -> list[str]:
        return [a["tipo"] for a in medidor.procurar_textos(conteudo, impressoes)]

    # A forma escapada do JSON (ensure_ascii) também é procurada, e o achado diz o tipo.
    escapado = json.dumps({"campo": paciente}).encode("ascii")
    assert "\\u00c3".encode() in escapado
    assert achados(b"antes " + escapado + b" depois") == ["paciente"]
    assert achados(paciente.encode("utf-8")) == ["paciente"]
    assert achados(b'{"campo": "Laboratorio Roteiro"}') == ["laboratorio"]
    assert achados(b'{"valor": "987,654"}') == ["valor"]
    # Texto só numérico precisa de fronteira: dígito ou ponto colado não vale (o "ms" do registro do módulo
    # é número com uma casa decimal, como 4500.0).
    assert achados(b'{"ms": 4500.0, "bytes": 14500, "x": 45001, "y": 1987,6541}') == []
    assert achados(b'{"evento": "erro", "campo": "4500"}') == ["valor"]
    assert achados(b'{"campo": "987,654"}' + b"\n" + b"4500") == ["valor", "valor"]
    # Número isolado igual ao valor ainda casa: o achado diz que é um valor, e quem lê julga.
    assert achados(b'{"bytes": 4500, "status": 200}') == ["valor"]
    # "12" tem menos de 4 caracteres: não é procurado (fica só na contagem).
    assert achados(b"12 12 12 sem nada") == []
    # Número que cai dentro de um protocolo (UUID 8-4-4-4-12) ou de um hash hexadecimal de 32 ou mais
    # caracteres é acaso, não vazamento: no começo, no meio, entre hífens e no fim do trecho.
    for limpo in (b'{"protocolo": "4500ac5e-8d2a-4c1e-9f7a-2b3c4d5e6f70"}',
                  b'{"protocolo": "0b6f3c5e-4500-4c1e-9f7a-2b3c4d5e6f70"}',
                  b'{"protocolo": "0b6f3c5e-8d2a-4c1e-9f7a-2b3c4d5e4500"}',
                  b'{"sha256": "' + b"ab" * 10 + b"4500" + b"cd" * 20 + b'"}',
                  b'{"x": "' + b"e" * 28 + b'4500"}'):
        assert achados(limpo) == [], limpo
    # O mesmo número solto, ao lado do protocolo, acusa; e num trecho hexadecimal curto (31) também.
    assert achados(b'{"protocolo": "0b6f3c5e-4500-4c1e-9f7a-2b3c4d5e6f70", "campo": "4500"}') == ["valor"]
    assert achados(b'{"x": "' + b"e" * 27 + b'4500"}') == ["valor"]
    # Texto com letras continua procurado em qualquer lugar, inclusive dentro de um hash.
    com_letras = medidor.impressoes_dos_textos([("laboratorio", "cafe4500")])
    assert [a["tipo"] for a in medidor.procurar_textos(b'"' + b"0" * 30 + b"cafe4500" + b"0" * 30 + b'"', com_letras)] == [
        "laboratorio"]

    rodada = tmp_path / "R-20261123-610.json"
    rodada.write_text(json.dumps({"aquecimento": None, "medidas": [
        {"textos_vistos": {"quantos": 5, "curtos_nao_procurados": 1, "impressoes": impressoes}}]}), encoding="utf-8")
    log = tmp_path / "servico.log"
    log.write_bytes(b'{"evento": "chamada", "rota": "GET /saude", "status": 200, "ms": 4500.3}\n')
    assert medidor.principal(["procurar", "--log", str(log), "--rodadas", str(rodada)]) == 0
    log.write_bytes(b'{"evento": "erro_interno", "campo": "987,654"}\n')
    assert medidor.principal(["procurar", "--log", str(log), "--rodadas", str(rodada)]) == 1
    impresso = capsys.readouterr()
    assert "987,654" not in impresso.out + impresso.err
    assert "achados=1" in impresso.out and "ACHADO tipo=valor" in impresso.out
    # Rodada sem nenhum texto para procurar: a busca seria vazia, e isso é falha.
    rodada.write_text(json.dumps({"aquecimento": None, "medidas": []}), encoding="utf-8")
    assert medidor.principal(["procurar", "--log", str(log), "--rodadas", str(rodada)]) == 1


# A máquina, pelo servidor de metadados

class _Metadados(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    RESPOSTAS = {"/computeMetadata/v1/instance/machine-type": b"projects/123456/machineTypes/e2-standard-4",
                 "/computeMetadata/v1/instance/zone": b"projects/123456/zones/us-central1-a"}

    def log_message(self, *_args) -> None:
        pass

    def do_GET(self) -> None:
        corpo = self.RESPOSTAS.get(self.path)
        status = 200 if corpo is not None and self.headers.get("Metadata-Flavor") == "Google" else 403
        corpo = corpo if status == 200 else b"proibido"
        self.send_response(status)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)


def test_ler_maquina_pelo_servidor_de_metadados():
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Metadados)
    linha = threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    linha.start()
    try:
        maquina = medidor.ler_maquina(endereco=("127.0.0.1", servidor.server_address[1]))
    finally:
        servidor.shutdown()
        servidor.server_close()
        linha.join(5)
    assert maquina["tipo"] == "e2-standard-4" and maquina["zona"] == "us-central1-a"
    assert "123456" not in json.dumps(maquina)
    # Sem servidor de metadados: sem tipo nem zona, sem quebrar.
    vazio = medidor.ler_maquina(endereco=("127.0.0.1", servidor.server_address[1]), prazo_s=0.5)
    assert vazio["tipo"] is None and vazio["zona"] is None


# O medidor roda no Python 3.10 da máquina pequena, só com a biblioteca padrão e as peças nomeadas.

def test_medidor_so_com_biblioteca_padrao_e_pecas_nomeadas():
    arquivo = Path(medidor.__file__)
    texto = arquivo.read_text(encoding="utf-8")
    arvore = ast.parse(texto, feature_version=(3, 10))
    permitidos = {"ia.contrato.esquema", "ia.comum.ficticios", "ia.comum.pontos", "ia.modulo.imagens"}
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            nomes = [x.name for x in no.names]
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0
            nomes = [no.module]
        else:
            continue
        for nome in nomes:
            assert nome in permitidos or (not nome.startswith("ia.") and nome.split(".")[0] in sys.stdlib_module_names), nome
    for proibido in ("tomllib", "ExceptionGroup", "except*", "datetime.UTC", "typing.Self", "file_digest", "StrEnum",
                     "zoneinfo", "subprocess"):
        assert proibido not in texto, proibido
