"""Apoio dos testes do serviço de leitura: sobe o servidor numa thread e fala HTTP com ele.

Tudo local, em 127.0.0.1. O código de acesso de cada servidor é gerado na hora com
secrets.token_hex(32): nenhum segredo em arquivo. Todo quadro é gerado por código e
toda página que o modelo falso devolve é fictícia.

    iniciar(fake, **config)   sobe criar_servidor em 127.0.0.1:0 numa thread (gerenciador de contexto);
    pedir(srv, metodo, caminho, corpo=b"", tipo=..., codigo=True, cabecalhos=None) -> (status, json);
    quadro(largura, altura, rgb=None, pagina=1, total=1, dpi=150) -> bytes;
    cru(srv, dados) manda bytes por soquete e lê a resposta inteira.
"""
from __future__ import annotations

import contextlib
import json
import secrets
import socket
import struct
import sys
import threading
import time

from ia.comum.pontos import MAGICA, montar_cabecalho
from ia.leitura import regras
from ia.leitura.regras import POC, RAIZ
from ia.leitura.servico import Configuracao, criar_servidor

__all__ = ["CAT", "OCTETO", "POC", "RAIZ", "autorizacao", "cabecalho_cru", "compor_cena", "conectar", "cru",
           "esperar", "iniciar", "ler_resposta", "pedido_http", "pedir", "pedir_completo", "porta_fechada", "quadro"]

CAT = regras.carregar()
OCTETO = "application/octet-stream"


def quadro(largura: int, altura: int, rgb: bytes | None = None, pagina: int = 1, total: int = 1,
           dpi: int = 150) -> bytes:
    """Um quadro "pontos crus v1" válido. Sem `rgb`, a página é branca."""
    corpo = b"\xff" * (largura * altura * 3) if rgb is None else bytes(rgb)
    return montar_cabecalho(largura, altura, pagina, total, dpi) + corpo


def cabecalho_cru(largura: int = 4, altura: int = 3, canais: int = 3, bits: int = 8, reservado: int = 0,
                  pagina: int = 1, total: int = 1, dpi: int = 150, magica: bytes = MAGICA) -> bytes:
    """Os 32 bytes do cabeçalho sem nenhuma conferência, para montar cabeçalhos errados de propósito."""
    return struct.pack("<8sIIBBHIII", magica, largura, altura, canais, bits, reservado, pagina, total, dpi)


@contextlib.contextmanager
def iniciar(fake=None, config: Configuracao | None = None, **opcoes):
    """Sobe o serviço em 127.0.0.1, numa porta livre, numa thread, e o derruba na saída.

    Com `fake`, o serviço chama o modelo falso. `opcoes` são campos de Configuracao;
    sem `codigo`, um código novo de secrets.token_hex(32). A porta 0 é recusada pela
    Configuracao, então a porta livre é pedida ao sistema antes (e tentada de novo se
    outro processo a pegar no meio).
    """
    srv = None
    for _ in range(10):
        campos = {"endereco": "127.0.0.1", "porta": porta_fechada()}
        if fake is not None:
            campos["url_modelo"] = fake.url
        campos.update(opcoes)
        campos.setdefault("codigo", secrets.token_hex(32).encode("ascii"))
        alvo = config if config is not None else Configuracao(**campos)
        try:
            srv = criar_servidor(alvo, CAT)
            break
        except OSError:
            if config is not None:
                raise
    assert srv is not None, "nenhuma porta livre"
    linha = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    linha.start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()
        linha.join(timeout=5)


def autorizacao(srv) -> str:
    return "Bearer " + srv.config.codigo.decode("ascii")


def pedir_completo(srv, metodo: str, caminho: str, corpo: bytes | None = b"", tipo: str | None = OCTETO,
                   codigo=True, cabecalhos: dict | None = None, prazo: float = 120.0):
    """Um pedido HTTP/1.1 escrito à mão e mandado de uma vez. Devolve (status, cabeçalhos, json ou None).

    `codigo`: True manda o código certo, False não manda nada, texto manda o cabeçalho
    Authorization com esse texto. GET sem corpo não leva corpo nem Content-Type.
    Cabeçalhos e corpo vão num envio só: depois de um 401 o serviço fecha sem ler o
    corpo, e um corpo mandado em separado poderia chegar depois e virar RST.
    """
    enviar = []
    if codigo is True:
        enviar.append(("Authorization", autorizacao(srv)))
    elif isinstance(codigo, str):
        enviar.append(("Authorization", codigo))
    com_corpo = corpo is not None and (metodo != "GET" or corpo)
    if com_corpo:
        if tipo is not None:
            enviar.append(("Content-Type", tipo))
        enviar.append(("Content-Length", str(len(corpo))))
    enviar += list((cabecalhos or {}).items())
    with conectar(srv, prazo) as soquete:
        soquete.sendall(pedido_http(metodo, caminho, enviar, corpo if com_corpo else b""))
        return ler_resposta(soquete, prazo)


def pedir(srv, metodo: str, caminho: str, corpo: bytes | None = b"", tipo: str | None = OCTETO, codigo=True,
          cabecalhos: dict | None = None):
    """(status, json) de um pedido HTTP."""
    status, _, dado = pedir_completo(srv, metodo, caminho, corpo, tipo, codigo, cabecalhos)
    return status, dado


def pedido_http(metodo: str, caminho: str, cabecalhos=(), corpo: bytes = b"", versao: str = "HTTP/1.1") -> bytes:
    """Os bytes de um pedido HTTP escrito à mão (cabeçalhos numa lista de pares, repetição permitida)."""
    linhas = [f"{metodo} {caminho} {versao}", "Host: 127.0.0.1"] + [f"{k}: {v}" for k, v in cabecalhos]
    return ("\r\n".join(linhas) + "\r\n\r\n").encode("latin-1") + corpo


def conectar(srv, prazo: float = 30.0) -> socket.socket:
    return socket.create_connection(srv.server_address[:2], timeout=prazo)


def ler_resposta(soquete: socket.socket, prazo: float = 10.0):
    """Lê a resposta até o servidor fechar. Devolve (status, cabeçalhos, json ou None)."""
    soquete.settimeout(prazo)
    dados = b""
    while True:
        try:
            pedaco = soquete.recv(65536)
        except ConnectionResetError:
            break
        if not pedaco:
            break
        dados += pedaco
    cabeca, _, corpo = dados.partition(b"\r\n\r\n")
    linhas = cabeca.decode("latin-1").split("\r\n")
    status = int(linhas[0].split()[1])
    cabecalhos = {}
    for linha in linhas[1:]:
        nome, _, valor = linha.partition(":")
        cabecalhos[nome.strip().lower()] = valor.strip()
    return status, cabecalhos, (json.loads(corpo) if corpo else None)


def cru(srv, dados: bytes, prazo: float = 10.0):
    """Manda bytes por soquete, sem fechar a escrita, e lê a resposta inteira."""
    with conectar(srv) as soquete:
        soquete.sendall(dados)
        return ler_resposta(soquete, prazo)


def esperar(condicao, prazo: float = 5.0) -> bool:
    """Espera a condição ficar verdadeira, olhando a cada 10 ms."""
    fim = time.monotonic() + prazo
    while time.monotonic() < fim:
        if condicao():
            return True
        time.sleep(0.01)
    return bool(condicao())


def porta_fechada() -> int:
    """Uma porta de 127.0.0.1 em que ninguém escuta (pedida ao sistema e solta)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _importar_compor_cena():
    """compor_cena de poc/preparo/teste_endireitar.py, só para montar a foto fictícia.

    Sem gravar bytecode em poc/ e devolvendo o caminho de importação e o
    sys.dont_write_bytecode (que o teste do endireitador liga) como estavam.
    """
    caminho_antes, bytecode_antes = list(sys.path), sys.dont_write_bytecode
    sys.path.insert(0, str(POC / "preparo"))
    sys.dont_write_bytecode = True
    try:
        from teste_endireitar import compor_cena as funcao
    finally:
        sys.path[:] = caminho_antes
        sys.dont_write_bytecode = bytecode_antes
    return funcao


compor_cena = _importar_compor_cena()
