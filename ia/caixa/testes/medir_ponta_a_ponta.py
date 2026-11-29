"""Medidor ponta a ponta da caixa (Tarefa 15 do plano da caixa).

Roda na máquina da caixa, como root, com o serviço no ar (o contêiner `caixa`, subido pelo
`rodar_servico.sh`), pelo roteiro V-20261124-03. Manda os laudos fictícios dos lotes
registrados pelo serviço, de ponta a ponta (HTTP, máquina virtual nova por documento,
quadros conferidos), mede os tempos e grava os quadros a 200 pontos por polegada que a
leitura e o simulador usam.

Uso:
    python3 -B -m ia.caixa.testes.medir_ponta_a_ponta --url http://127.0.0.1:8090 \\
        --codigo-arquivo /run/caixa-segredo/codigo \\
        --lote L-20261121-04=/opt/caixa/lotes/L-20261121-04:/opt/caixa/lotes/registros/L-20261121-04.json \\
        (e L-20261121-01, -05 e -06) --adversos /opt/caixa/adversos --raiz /mnt/raiz-caixa \\
        --quadros /opt/caixa/quadros --registro /opt/caixa/ponta-a-ponta/saida/registro.json \\
        --verificacao V-20261124-03 --maquina-tipo n2-standard-4 --zona us-central1-a \\
        --conteiner caixa

Em ordem, e nada é medido antes das conferências do passo 1:
  1. os quatro lotes (L-20261121-04, -01, -05 e -06), cada um conferido pelo registro
     (`conferir_lote`: todo documento tem `<id>.pdf` com o `pdf_sha256` registrado); o
     `esperado.json` dos adversos igual ao de `gerar_pdfs.ADVERSOS`; as pastas de quadros a
     200 vazias; o código de acesso (do arquivo, nunca da linha de comando); `GET /versao`;
  2. aquecimento: o primeiro laudo de cada lote, medido e fora das contas;
  3. três passadas, um documento por vez, sobre os 48 laudos de L-20261121-04 e
     L-20261121-01: todas as respostas 200, 24 e 49 páginas por passada, o mesmo SHA-256
     de quadros nas três passadas. Os quadros da primeira passada ficam em
     `<quadros>/<lote>/200/<id>.quadros`;
  4. `quadros_fora` de cada um dos 48: o mesmo `dentro.py`, pela mesma raiz, fora da
     máquina virtual, tem de dar o mesmo SHA-256 de quadros;
  5. os laudos de L-20261121-05 e -06, uma vez cada, guardados como no passo 3; o
     `manifesto.json` da seção de formatos (`origem: "servico"`) de cada lote a 200; o
     L-20261121-01 soma 49 páginas, de 1 a 3 por laudo;
  6. cada caso de `ADVERSOS` com o esperado (200 e as páginas, ou 422 e o motivo); depois
     de cada recusa, a pasta das jaulas do contêiner vazia (listada pelo
     `/proc/<pid>/root` do hospedeiro; o `docker exec` só se aquele falhar, e o registro diz
     qual dos dois foi usado);
  7. rajada de 8 pedidos ao mesmo tempo com `uma_pagina`: só 200 e 503, e ao menos um 503.
Grava o registro (`--registro`) e imprime, por último, `RESULTADO PONTA A PONTA:
falhas=<n>`; devolve 0 só sem falha. Argumento recusado: 2, sem medir nada.

O código de acesso só existe em memória e no arquivo de `--codigo-arquivo`: nunca vai ao
registro, à saída nem a uma mensagem. Só biblioteca padrão e as peças da caixa (o
`gerar_quadros`, que roda na imagem da versão, importa daqui).
"""

import argparse
import hashlib
import http.client
import io
import ipaddress
import json
import os
import platform
import re
import select
import stat
import statistics
import subprocess
import sys
import threading
import time
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from ia.caixa.hospedeiro.envelope import (
    PRONTO,
    TAMANHO_BLOCO_ESTADO,
    EnvelopeInvalido,
    ler_estado,
    montar_entrada,
)
from ia.caixa.limites import LIMITES, Limites, tamanho_do_disco_de_saida
from ia.caixa.testes.gerar_pdfs import ADVERSOS
from ia.comum.pontos import DPI_MAXIMO, DPI_MINIMO, MAGICA, FormatoInvalido, ler_quadros

FORMATO = MAGICA.decode("ascii")
ORIGENS = ("servico", "abridor_de_teste")
ARQUIVO_DO_MANIFESTO = "manifesto.json"
EXTENSAO_DOS_QUADROS = ".quadros"
QUEM_RODOU = "laço de tarefas, fila caixa"

# Os lotes e o que se espera deles.
LOTES = ("L-20261121-04", "L-20261121-01", "L-20261121-05", "L-20261121-06")
PAGINAS_POR_PASSADA = {"L-20261121-04": 24, "L-20261121-01": 49}
LOTES_SO_DOS_QUADROS = ("L-20261121-05", "L-20261121-06")
DOCUMENTOS_POR_LOTE = 24
LOTE_DE_VARIAS_PAGINAS = "L-20261121-01"
PAGINAS_POR_LAUDO = (1, 3)
PASSADAS = 3
RAJADA = 8
CASO_DA_RAJADA = "uma_pagina"
STATUS_DA_RAJADA = frozenset({200, 503})

# Contrato HTTP da caixa.
ROTA_ABRIR = "/abrir"
ROTA_VERSAO = "/versao"
PRAZO_DA_RESPOSTA_S = 300.0     # os 120 s de parede da máquina virtual, com folga
PRAZO_DO_ENVIO_S = 120.0
PRAZO_DA_VERSAO_S = 30.0
PEDACO_DO_ENVIO = 64 * 1024
TETO_DO_CORPO_DE_ERRO = 64 * 1024
TETO_DA_VERSAO = 1024 * 1024

# A pasta das jaulas no contêiner do serviço e a espera por ela (uma jaula de uma resposta
# 200 anterior sai logo depois do envio; uma que fica é sobra).
PASTA_DAS_JAULAS = "/run/caixa/jaulas/firecracker"
RAIZ_PROC = Path("/proc")
ESPERA_DAS_JAULAS_S = 10.0
PAUSA_DAS_JAULAS_S = 0.5
LISTAR_JAULAS = "import os, sys\nfor nome in sorted(os.listdir(sys.argv[1])):\n    print(nome)\n"

# quadros_fora: programas do hospedeiro e a pasta de trabalho em memória.
MOUNT = "/usr/bin/mount"
UMOUNT = "/usr/bin/umount"
CHROOT = "/usr/sbin/chroot"
UNSHARE = "/usr/bin/unshare"
TAMANHO_DO_TMPFS = "1g"
PYTHON_DA_RAIZ = "/usr/bin/python3"
DENTRO_DA_RAIZ = "/caixa/dentro.py"

_NOME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_VERSAO = re.compile(r"[0-9a-f]{16}")
_PEDIDO = re.compile(r"[A-Za-z0-9-]{1,64}")
_PID = re.compile(r"[1-9][0-9]{0,9}")
_CODIGO = re.compile(r"[A-Za-z0-9_.+/=-]{32,256}")
_PALAVRA = re.compile(r"[a-z_]{1,40}")
_VERIFICACAO = re.compile(r"V-[0-9]{8}-[0-9]{2}")
_ROTULO = re.compile(r"[A-Za-z0-9._-]{1,64}")
_DRIVE = re.compile(r"[A-Za-z]:[\\/]")
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_BINARY = getattr(os, "O_BINARY", 0)


# Contas


def percentil_95(valores: list[float]) -> float:
    """`ordenados[max(0, ceil(0.95 * n) - 1)]`, com o teto calculado em inteiros."""
    if not valores:
        raise ValueError("percentil de uma lista vazia")
    ordenados = sorted(valores)
    n = len(ordenados)
    return ordenados[max(0, -(-95 * n // 100) - 1)]


def resumir(medidas: list[dict]) -> list[dict]:
    """Por lote e passada, na ordem em que aparecem: n, mediana, percentil 95 e pior de `ms`."""
    grupos: dict[tuple, list] = {}
    for medida in medidas:
        grupos.setdefault((medida["lote"], medida["passada"]), []).append(float(medida["ms"]))
    return [{"lote": lote, "passada": passada, "n": len(valores),
             "mediana_ms": statistics.median(valores), "percentil_95_ms": percentil_95(valores),
             "pior_ms": max(valores)}
            for (lote, passada), valores in grupos.items()]


# Lotes


def _sha_do_arquivo(caminho: Path) -> str:
    """SHA-256 de um arquivo comum, sem seguir ligação simbólica."""
    if os.path.islink(caminho):
        raise OSError(f"{Path(caminho).name} é uma ligação simbólica")
    fd = os.open(caminho, os.O_RDONLY | _O_NOFOLLOW | _O_BINARY)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(f"{Path(caminho).name} não é um arquivo comum")
        resumo = hashlib.sha256()
        while True:
            pedaco = os.read(fd, 1024 * 1024)
            if not pedaco:
                return resumo.hexdigest()
            resumo.update(pedaco)
    finally:
        os.close(fd)


def ler_registro(registro: Path) -> tuple[str, list[dict]]:
    """O lote e os documentos do registro (`poc/testes/lotes/<lote>.json`), conferidos na
    forma. Fora dela, `SystemExit("LOTE NÃO CONFERE: <lote> <o que>")`."""
    registro = Path(registro)
    nome = registro.stem
    try:
        dados = json.loads(registro.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        raise SystemExit(f"LOTE NÃO CONFERE: {nome} registro") from None
    lote = dados.get("lote") if isinstance(dados, dict) else None
    if not isinstance(lote, str) or _NOME.fullmatch(lote) is None:
        raise SystemExit(f"LOTE NÃO CONFERE: {nome} registro")
    documentos = dados.get("documentos")
    if not isinstance(documentos, list) or not documentos:
        raise SystemExit(f"LOTE NÃO CONFERE: {lote} registro")
    total = dados.get("total_documentos")
    if total is not None and total != len(documentos):
        raise SystemExit(f"LOTE NÃO CONFERE: {lote} total_documentos")
    vistos = set()
    for doc in documentos:
        doc_id = doc.get("id") if isinstance(doc, dict) else None
        if not isinstance(doc_id, str) or _NOME.fullmatch(doc_id) is None:
            raise SystemExit(f"LOTE NÃO CONFERE: {lote} {ascii(doc_id)[:40]}")
        sha = doc.get("pdf_sha256")
        if doc_id in vistos or not isinstance(sha, str) or _HEX64.fullmatch(sha) is None:
            raise SystemExit(f"LOTE NÃO CONFERE: {lote} {doc_id}")
        vistos.add(doc_id)
    return lote, documentos


def conferir_lote(pasta: Path, registro: Path) -> list[Path]:
    """Os PDFs do lote, em ordem de nome, se todo documento do registro tem `<id>.pdf` em
    `pasta` com o `pdf_sha256` registrado; senão `SystemExit("LOTE NÃO CONFERE: <lote> <id>")`.
    Só os documentos do registro entram: outro arquivo da pasta nunca é mandado."""
    lote, documentos = ler_registro(registro)
    caminhos = []
    for doc in documentos:
        caminho = Path(pasta) / f"{doc['id']}.pdf"
        try:
            obtido = _sha_do_arquivo(caminho)
        except OSError:
            obtido = None
        if obtido != doc["pdf_sha256"]:
            raise SystemExit(f"LOTE NÃO CONFERE: {lote} {doc['id']}")
        caminhos.append(caminho)
    return sorted(caminhos, key=lambda c: c.name)


def ler_lote(valor: str) -> tuple[str, Path, Path]:
    """`NOME=PASTA:REGISTRO` em (nome, pasta, registro). Uma letra de unidade no começo da
    pasta (`C:\\`, nos testes do Windows) não conta como separador. Levanta `ValueError`."""
    nome, igual, resto = valor.partition("=")
    if not igual or _NOME.fullmatch(nome) is None:
        raise ValueError("o lote é NOME=PASTA:REGISTRO, com NOME em [A-Za-z0-9_.-]")
    inicio = 2 if _DRIVE.match(resto) else 0
    i = resto.find(":", inicio)
    if i <= 0 or i == len(resto) - 1:
        raise ValueError("o lote é NOME=PASTA:REGISTRO, com a pasta e o registro")
    return nome, Path(resto[:i]), Path(resto[i + 1:])


# Quadros guardados


class FluxoConferido:
    """Fluxo para `ler_quadros`: lê de `origem` no máximo `limite` bytes (None: até o fim),
    calcula o SHA-256, conta os bytes e copia para `copia`, se houver."""

    def __init__(self, origem, limite: int | None = None, copia=None) -> None:
        self._origem = origem
        self._restante = limite
        self._copia = copia
        self._resumo = hashlib.sha256()
        self.lidos = 0

    def read(self, n: int = -1) -> bytes:
        if self._restante is not None:
            if self._restante <= 0:
                return b""
            n = self._restante if n is None or n < 0 else min(n, self._restante)
        dados = self._origem.read(n)
        if dados:
            self._resumo.update(dados)
            self.lidos += len(dados)
            if self._restante is not None:
                self._restante -= len(dados)
            if self._copia is not None:
                self._copia.write(dados)
        return dados

    def esgotar(self) -> None:
        while self.read(1024 * 1024):
            pass

    @property
    def sha256(self) -> str:
        return self._resumo.hexdigest()


_CHAVES_DO_DOCUMENTO = {"id": str, "pdf_sha256": str, "paginas": int, "bytes": int,
                        "quadros_sha256": str}


def gravar_manifesto_de_quadros(pasta: Path, lote: str, dpi: int, versao: str, origem: str,
                                documentos: list[dict]) -> Path:
    """Grava `<pasta>/manifesto.json` na forma da seção de formatos do plano: `lote`, `dpi`,
    `formato`, `versao_da_caixa`, `origem` e `documentos` (id, pdf_sha256, paginas, bytes,
    quadros_sha256), em ordem de id. Levanta `ValueError` fora da forma."""
    if origem not in ORIGENS:
        raise ValueError(f"origem dos quadros fora de {ORIGENS}")
    if not isinstance(lote, str) or _NOME.fullmatch(lote) is None:
        raise ValueError("lote fora da forma")
    if isinstance(dpi, bool) or not isinstance(dpi, int) or not DPI_MINIMO <= dpi <= DPI_MAXIMO:
        raise ValueError("dpi fora da faixa")
    if not isinstance(versao, str) or _VERSAO.fullmatch(versao) is None:
        raise ValueError("versao_da_caixa fora da forma")
    if not documentos:
        raise ValueError("manifesto sem documentos")
    itens = []
    for doc in documentos:
        if set(doc) != set(_CHAVES_DO_DOCUMENTO):
            raise ValueError("documento do manifesto com chaves fora da forma")
        for chave, tipo in _CHAVES_DO_DOCUMENTO.items():
            if isinstance(doc[chave], bool) or not isinstance(doc[chave], tipo):
                raise ValueError(f"{chave} fora da forma no manifesto")
        if (_NOME.fullmatch(doc["id"]) is None or _HEX64.fullmatch(doc["pdf_sha256"]) is None
                or _HEX64.fullmatch(doc["quadros_sha256"]) is None or doc["paginas"] < 1
                or doc["bytes"] < 1):
            raise ValueError("documento do manifesto fora da forma")
        itens.append(dict(doc))
    ids = [doc["id"] for doc in itens]
    if len(set(ids)) != len(ids):
        raise ValueError("documento repetido no manifesto")
    manifesto = {"lote": lote, "dpi": dpi, "formato": FORMATO, "versao_da_caixa": versao,
                 "origem": origem, "documentos": sorted(itens, key=lambda d: d["id"])}
    texto = json.dumps(manifesto, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    caminho = Path(pasta) / ARQUIVO_DO_MANIFESTO
    temporario = caminho.with_name(caminho.name + ".parcial")
    temporario.write_bytes(texto.encode("utf-8"))
    os.replace(temporario, caminho)
    return caminho


# Cliente HTTP


@dataclass(frozen=True)
class Resposta:
    """Uma resposta do serviço. Num 200, `motivo` None quer dizer quadros conferidos (formato,
    páginas, `X-Total-Paginas`, `X-Quadros-Sha256` e `Content-Length`); senão, o motivo
    começa com "cliente:". Fora do 200, `motivo` é a palavra do corpo (`recusa` no 422,
    `erro` nos outros). `ms`: do começo da conexão ao fim da leitura."""
    status: int
    motivo: str | None
    paginas: int | None
    sha256: str | None
    bytes: int
    ms: float


def _endereco(url: str) -> tuple[str, int]:
    """(IP, porta) de `http://<IP de 127.0.0.0/8>:<porta>`, sem caminho; senão ValueError."""
    recusa = ValueError("o serviço é http://<IP de 127.0.0.0/8>:<porta>, sem caminho: o código "
                        "de acesso vai em texto claro e não sai da máquina")
    try:
        partes = urllib.parse.urlsplit(url)
        porta = partes.port
    except (ValueError, TypeError, AttributeError):
        raise recusa from None
    if (partes.scheme != "http" or not partes.hostname or porta is None
            or partes.username is not None or partes.password is not None
            or partes.path not in ("", "/") or partes.query or partes.fragment):
        raise recusa
    try:
        ip = ipaddress.ip_address(partes.hostname)
    except ValueError:
        raise recusa from None
    if ip.version != 4 or not ip.is_loopback or str(ip) != partes.hostname:
        raise recusa
    return str(ip), porta


def _conferir_codigo(codigo) -> None:
    if not isinstance(codigo, str) or _CODIGO.fullmatch(codigo) is None:
        raise ValueError("código de acesso fora da forma (de 32 a 256 caracteres em "
                         "[A-Za-z0-9_.+/=-])")


def _ms(inicio: float) -> float:
    return (time.monotonic() - inicio) * 1000.0


def _mandar_corpo(soquete, dados: bytes) -> None:
    """Manda o corpo em pedaços, parando se a resposta chegar antes do fim: o serviço
    recusa pelo `Content-Length` sem ler o corpo (422 grande_demais, 503), e continuar
    mandando faria o cliente cair com o soquete fechado em vez de ler a resposta."""
    vista = memoryview(dados)
    enviados = 0
    fim = time.monotonic() + PRAZO_DO_ENVIO_S
    while enviados < len(vista):
        restante = fim - time.monotonic()
        if restante <= 0:
            raise TimeoutError("o corpo não foi enviado no prazo")
        legiveis, gravaveis, _ = select.select([soquete], [soquete], [], restante)
        if legiveis:
            return
        if not gravaveis:
            continue
        try:
            enviados += soquete.send(vista[enviados:enviados + PEDACO_DO_ENVIO])
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return


def _palavra(valor) -> str | None:
    return valor if isinstance(valor, str) and _PALAVRA.fullmatch(valor) else None


def _motivo_do_corpo(status: int, corpo: bytes) -> str | None:
    try:
        dados = json.loads(corpo.decode("utf-8"))
    except ValueError:
        return None
    if not isinstance(dados, dict):
        return None
    return _palavra(dados.get("recusa" if status == 422 else "erro"))


def _guardar_os_quadros(corpo: bytes, destino: Path) -> None:
    """Grava os quadros num `.parcial` ao lado de `destino` e só então troca pelo nome final."""
    destino = Path(destino)
    temporario = destino.with_name(destino.name + ".parcial")
    try:
        with open(temporario, "xb") as arquivo:
            arquivo.write(corpo)
        os.replace(temporario, destino)
    finally:
        if os.path.lexists(temporario):
            os.unlink(temporario)


def _ler_resposta(resposta, guardar_em: Path | None, inicio: float) -> Resposta:
    """Lê a resposta. O tempo (`ms`) para no fim da resposta, antes de qualquer conferência ou
    gravação, para todas as passadas medirem a mesma coisa. Num 200, confere depois os quadros
    com `ler_quadros` (formato, páginas e o dpi de cada cabeçalho, que tem de ser o do serviço)
    e os cabeçalhos HTTP; com `guardar_em` e tudo conferido, grava os quadros."""
    status = resposta.status
    if status != 200:
        corpo = resposta.read(TETO_DO_CORPO_DE_ERRO)
        return Resposta(status, _motivo_do_corpo(status, corpo), None, None, len(corpo), _ms(inicio))
    declarado = resposta.getheader("Content-Length")
    total = resposta.getheader("X-Total-Paginas")
    sha_dito = resposta.getheader("X-Quadros-Sha256")
    interrompido = None
    try:
        corpo = resposta.read()
    except (OSError, http.client.HTTPException) as erro:
        corpo = b""
        interrompido = type(erro).__name__
    ms = _ms(inicio)
    fluxo = FluxoConferido(io.BytesIO(corpo))
    motivo = None
    paginas = 0
    if interrompido is not None:
        motivo = f"cliente: corpo interrompido ({interrompido})"
        paginas = None
    else:
        try:
            for cabecalho, _ in ler_quadros(fluxo):
                paginas += 1
                if cabecalho.dpi != LIMITES.dpi and motivo is None:
                    motivo = (f"cliente: quadro a {cabecalho.dpi} pontos por polegada, e o serviço "
                              f"é de {LIMITES.dpi}")
        except FormatoInvalido as erro:
            motivo = f"cliente: quadros fora do formato ({erro.motivo})"
            paginas = None
            fluxo.esgotar()
    if motivo is None:
        if declarado is None or not declarado.isdigit() or int(declarado) != fluxo.lidos:
            motivo = "cliente: Content-Length diferente do corpo"
        elif total is None or not total.isdigit() or int(total) != paginas:
            motivo = "cliente: X-Total-Paginas diferente dos quadros"
        elif sha_dito != fluxo.sha256:
            motivo = "cliente: X-Quadros-Sha256 diferente dos quadros"
    if guardar_em is not None and motivo is None:
        _guardar_os_quadros(corpo, guardar_em)
    return Resposta(200, motivo, paginas, fluxo.sha256, fluxo.lidos, ms)


def enviar(url: str, codigo: str, pdf: bytes, pedido: str, guardar_em: Path | None = None) -> Resposta:
    """`POST /abrir` com o PDF, o código em `Authorization: Bearer` e `X-Pedido`; devolve a
    `Resposta`. `url` é a base do serviço (`http://127.0.0.1:8090`). Com `guardar_em` e um
    200 conferido, os quadros ficam nesse arquivo. Erro de transporte sobe (OSError ou
    `http.client.HTTPException`)."""
    host, porta = _endereco(url)
    _conferir_codigo(codigo)
    if not isinstance(pedido, str) or _PEDIDO.fullmatch(pedido) is None:
        raise ValueError("X-Pedido fora da forma ([A-Za-z0-9-], de 1 a 64)")
    if not isinstance(pdf, (bytes, bytearray)):
        raise TypeError("o PDF vai em bytes")
    inicio = time.monotonic()
    conexao = http.client.HTTPConnection(host, porta, timeout=PRAZO_DA_RESPOSTA_S)
    try:
        conexao.putrequest("POST", ROTA_ABRIR, skip_accept_encoding=True)
        conexao.putheader("Authorization", "Bearer " + codigo)
        conexao.putheader("X-Pedido", pedido)
        conexao.putheader("Content-Type", "application/pdf")
        conexao.putheader("Content-Length", str(len(pdf)))
        conexao.endheaders()
        _mandar_corpo(conexao.sock, bytes(pdf))
        return _ler_resposta(conexao.getresponse(), guardar_em, inicio)
    finally:
        conexao.close()


def pedir_versao(url: str, codigo: str) -> dict:
    """`GET /versao` com o código; o dicionário da versão. Levanta `RuntimeError` fora do 200."""
    host, porta = _endereco(url)
    _conferir_codigo(codigo)
    conexao = http.client.HTTPConnection(host, porta, timeout=PRAZO_DA_VERSAO_S)
    try:
        conexao.request("GET", ROTA_VERSAO, headers={"Authorization": "Bearer " + codigo})
        resposta = conexao.getresponse()
        corpo = resposta.read(TETO_DA_VERSAO)
    finally:
        conexao.close()
    if resposta.status != 200:
        raise RuntimeError(f"GET /versao respondeu {resposta.status}")
    dados = json.loads(corpo.decode("utf-8"))
    if not isinstance(dados, dict):
        raise RuntimeError("GET /versao não devolveu um objeto")
    return dados


# O contêiner, a raiz e a máquina


def _ultima_linha(dados: bytes) -> str:
    linhas = (dados or b"").decode("utf-8", "replace").strip().splitlines()
    return (linhas or [""])[-1][:160]


def _resumo_do_erro(erro: BaseException) -> str:
    return f"{type(erro).__name__}: {str(erro)[:160]}"


def _pid_do_conteiner(conteiner: str, executar) -> int:
    """O pid, no hospedeiro, do processo 1 do contêiner (`docker inspect`)."""
    feito = executar(["docker", "inspect", "-f", "{{.State.Pid}}", conteiner],
                     stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    if feito.returncode != 0:
        raise RuntimeError(f"docker inspect saiu com {feito.returncode}: {_ultima_linha(feito.stderr)}")
    texto = (feito.stdout or b"").decode("ascii", "replace").strip()
    if _PID.fullmatch(texto) is None:
        raise RuntimeError(f"pid do contêiner fora da forma: {texto[:40]!r}")
    return int(texto)


# Estado de um caminho sem seguir ligação simbólica (os testes trocam: aqui no Windows não
# há como criar uma).
_estado_sem_seguir = os.lstat


def _descer_sem_ligacao(raiz: Path, relativo: str) -> Path:
    """Desce de `raiz` (a ligação mágica `/proc/<pid>/root`) por cada trecho de `relativo`,
    conferindo cada prefixo sem seguir nenhum. Uma ligação simbólica absoluta em qualquer
    trecho seria resolvida pela raiz do hospedeiro e levaria a listagem para fora do
    contêiner: levanta `RuntimeError` dizendo qual."""
    caminho = Path(raiz)
    andado = ""
    for parte in relativo.strip("/").split("/"):
        caminho = caminho / parte
        andado += "/" + parte
        if stat.S_ISLNK(_estado_sem_seguir(caminho).st_mode):
            raise RuntimeError(f"ligação simbólica em {andado}, no caminho das jaulas")
    return caminho


def _jaulas_pelo_proc(conteiner: str, executar, raiz_proc: Path) -> list[str]:
    """Lista `/proc/<pid>/root/run/caixa/jaulas/firecracker` do hospedeiro: a pasta das jaulas
    vista pela raiz do processo 1 do contêiner, sem entrar nele, e sem ligação simbólica em
    nenhum trecho depois de `/proc/<pid>/root`. (Limite: entre a conferência e a listagem, o
    contêiner poderia trocar um trecho; a listagem só traz nomes.)"""
    pid = _pid_do_conteiner(conteiner, executar)
    pasta = _descer_sem_ligacao(Path(raiz_proc) / str(pid) / "root", PASTA_DAS_JAULAS)
    return sorted(os.listdir(pasta))


def _jaulas_pelo_exec(conteiner: str, executar) -> list[str]:
    """Lista a pasta das jaulas com `docker exec` e o python3 da imagem (ela não tem `ls`)."""
    feito = executar(["docker", "exec", conteiner, "/usr/bin/python3", "-I", "-B", "-S", "-c",
                      LISTAR_JAULAS, PASTA_DAS_JAULAS],
                     stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    if feito.returncode != 0:
        raise RuntimeError(f"docker exec saiu com {feito.returncode}: {_ultima_linha(feito.stderr)}")
    return [linha for linha in (feito.stdout or b"").decode("utf-8", "replace").splitlines() if linha]


def listar_jaulas(conteiner: str, *, executar=subprocess.run,
                  raiz_proc: Path = RAIZ_PROC) -> tuple[list[str], str]:
    """(o que há em `PASTA_DAS_JAULAS` no contêiner do serviço, como foi listado).

    Primeiro pelo `/proc/<pid>/root` do hospedeiro (`"proc"`), que não depende de o runc aceitar
    um `exec` com o processo 1 num cgroup filho; só se esse caminho falhar, pelo `docker exec`
    (`"docker exec (o /proc falhou: ...)"`). Pasta inexistente é falha, nunca "vazia".
    Levanta `RuntimeError` se nenhum dos dois listar."""
    if _NOME.fullmatch(conteiner) is None:
        raise ValueError("nome de contêiner fora da forma")
    try:
        return _jaulas_pelo_proc(conteiner, executar, raiz_proc), "proc"
    except Exception as erro:
        pelo_proc = _resumo_do_erro(erro)
    try:
        return _jaulas_pelo_exec(conteiner, executar), f"docker exec (o /proc falhou: {pelo_proc})"
    except Exception as erro:
        raise RuntimeError(f"nem pelo /proc ({pelo_proc}) nem pelo docker exec "
                           f"({_resumo_do_erro(erro)})") from None


def _rodar(executar, comando: list, **opcoes):
    feito = executar(comando, stdin=subprocess.DEVNULL, capture_output=True, **opcoes)
    if feito.returncode != 0:
        erro = (feito.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(f"{Path(comando[0]).name} saiu com {feito.returncode}: "
                           f"{(erro or [''])[-1][:160]}")
    return feito


def _desmontar(executar, montados: list, engolir: bool) -> None:
    erros = []
    for alvo in reversed(montados):
        try:
            _rodar(executar, [UMOUNT, str(alvo)], timeout=60)
        except Exception as erro:
            erros.append(erro)
    if erros and not engolir:
        raise erros[0]


def _sha_da_saida(saida: Path, lim: Limites) -> str:
    """O SHA-256 dos quadros no disco de saída, conferidos com `ler_quadros`; senão
    `RuntimeError` com o motivo."""
    with open(saida, "rb") as arquivo:
        try:
            estado = ler_estado(arquivo.read(TAMANHO_BLOCO_ESTADO), lim)
        except EnvelopeInvalido as erro:
            raise RuntimeError(f"bloco de estado impossível ({erro})") from None
        if estado is None:
            raise RuntimeError("o dentro.py não deixou o bloco de estado")
        if estado.situacao != PRONTO:
            raise RuntimeError(f"o dentro.py recusou ({estado.motivo})")
        fluxo = FluxoConferido(arquivo, estado.bytes_corpo)
        try:
            paginas = sum(1 for _ in ler_quadros(fluxo))
        except FormatoInvalido as erro:
            raise RuntimeError(f"quadros fora do formato ({erro.motivo})") from None
    if paginas != estado.total_paginas or fluxo.lidos != estado.bytes_corpo:
        raise RuntimeError("quadros diferentes do bloco de estado")
    return fluxo.sha256


def quadros_fora(raiz_montada: Path, pdf: bytes, lim: Limites, *, executar=subprocess.run) -> str:
    """Roda o `dentro.py` da raiz montada (só de leitura) por `chroot`, fora da máquina
    virtual, com `proc`, `/dev` ligado e um tmpfs em `/trabalho`, num espaço de rede vazio
    (`unshare --net`), e devolve o SHA-256 da região dos quadros. O disco de entrada é o
    mesmo que o hospedeiro monta (`montar_entrada` com `lim`), e o de saída, esparso, do
    mesmo tamanho. Desmonta tudo em qualquer saída. Levanta `RuntimeError` se algo falhar ou
    se o `dentro.py` recusar.

    Aqui o PDF é interpretado no hospedeiro, fora da caixa: o medidor só chama esta função
    com os laudos fictícios dos lotes registrados, conferidos pelo SHA-256, nunca com os
    adversos."""
    raiz = Path(raiz_montada)
    proc, dev, trabalho = raiz / "proc", raiz / "dev", raiz / "trabalho"
    montados = []
    try:
        _rodar(executar, [MOUNT, "-t", "proc", "-o", "nosuid,nodev,noexec", "proc", str(proc)],
               timeout=60)
        montados.append(proc)
        _rodar(executar, [MOUNT, "--bind", "/dev", str(dev)], timeout=60)
        montados.append(dev)
        _rodar(executar, [MOUNT, "-t", "tmpfs", "-o",
                          f"size={TAMANHO_DO_TMPFS},mode=0700,nosuid,nodev,noexec", "tmpfs",
                          str(trabalho)], timeout=60)
        montados.append(trabalho)
        # Só depois do tmpfs: nada é escrito na raiz.
        with open(trabalho / "entrada.img", "xb") as arquivo:
            arquivo.write(montar_entrada(pdf, lim))
        with open(trabalho / "saida.img", "xb") as arquivo:
            arquivo.truncate(tamanho_do_disco_de_saida(lim))
        os.mkdir(trabalho / "t", 0o700)
        # Num espaço de rede vazio: o hospedeiro alcança os metadados (a credencial), e o
        # poppler, aqui fora da máquina virtual, não precisa de rede nenhuma.
        _rodar(executar, [UNSHARE, "--net", CHROOT, str(raiz), PYTHON_DA_RAIZ, "-I", "-B", "-S",
                          DENTRO_DA_RAIZ, "--entrada", "/trabalho/entrada.img",
                          "--saida", "/trabalho/saida.img", "--trabalho", "/trabalho/t"],
               timeout=lim.tempo_s + 60, env={"PATH": "/usr/bin:/bin"})
        sha = _sha_da_saida(trabalho / "saida.img", lim)
    except BaseException:
        _desmontar(executar, montados, engolir=True)
        raise
    _desmontar(executar, montados, engolir=False)
    return sha


def descrever_maquina() -> dict:
    """Processador (o `model name` de /proc/cpuinfo), quantos processadores e o núcleo."""
    processador = None
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as arquivo:
            for linha in arquivo:
                if linha.startswith("model name"):
                    processador = linha.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    return {"processador": processador or platform.processor() or "desconhecido",
            "processadores": os.cpu_count(), "nucleo": platform.release(),
            "arquitetura": platform.machine(), "python": platform.python_version()}


@dataclass
class Ambiente:
    """O que fala com o mundo; os testes trocam."""
    enviar: Callable = enviar
    pedir_versao: Callable = pedir_versao
    quadros_fora: Callable = quadros_fora
    listar_jaulas: Callable = listar_jaulas
    maquina: Callable = descrever_maquina
    espera_das_jaulas_s: float = ESPERA_DAS_JAULAS_S


# Principal


class _Parada(Exception):
    """Uma conferência antes das medidas falhou: nada é medido."""


class _Recusado(Exception):
    """Argumento recusado."""


class _Analisador(argparse.ArgumentParser):
    def error(self, message):
        raise _Recusado(message)


def _lote_do_argumento(valor: str):
    try:
        return ler_lote(valor)
    except ValueError as erro:
        raise argparse.ArgumentTypeError(str(erro)) from None


def _ler_argumentos(argv: list[str]) -> argparse.Namespace:
    analisador = _Analisador(prog="ia.caixa.testes.medir_ponta_a_ponta", allow_abbrev=False,
                             description="Medidor ponta a ponta da caixa (Tarefa 15).")
    analisador.add_argument("--url", required=True)
    analisador.add_argument("--codigo-arquivo", required=True, type=Path)
    analisador.add_argument("--lote", required=True, action="append", type=_lote_do_argumento)
    analisador.add_argument("--adversos", required=True, type=Path)
    analisador.add_argument("--raiz", required=True, type=Path)
    analisador.add_argument("--quadros", required=True, type=Path)
    analisador.add_argument("--registro", required=True, type=Path)
    analisador.add_argument("--verificacao", required=True)
    analisador.add_argument("--maquina-tipo", required=True)
    analisador.add_argument("--zona", required=True)
    analisador.add_argument("--conteiner", default="caixa")
    args = analisador.parse_args(list(argv))
    _endereco(args.url)
    if _VERIFICACAO.fullmatch(args.verificacao) is None:
        raise _Recusado("--verificacao é V-AAAAMMDD-NN")
    for nome in ("maquina_tipo", "zona"):
        if _ROTULO.fullmatch(getattr(args, nome)) is None:
            raise _Recusado(f"--{nome.replace('_', '-')} fora da forma")
    if _NOME.fullmatch(args.conteiner) is None:
        raise _Recusado("--conteiner fora da forma")
    return args


def _ler_codigo(caminho: Path) -> str:
    """O código do arquivo, sem a quebra de linha final. A mensagem de erro nunca o leva."""
    try:
        with open(caminho, "rb") as arquivo:
            dados = arquivo.read(260)
    except OSError as erro:
        raise _Parada(f"código de acesso: o arquivo não pode ser lido ({erro.strerror or type(erro).__name__})") from None
    if dados.endswith(b"\r\n"):
        dados = dados[:-2]
    elif dados.endswith(b"\n"):
        dados = dados[:-1]
    try:
        codigo = dados.decode("ascii")
        _conferir_codigo(codigo)
    except (UnicodeDecodeError, ValueError):
        raise _Parada("código de acesso fora da forma (de 32 a 256 caracteres em [A-Za-z0-9_.+/=-])") from None
    return codigo


def _agora_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_CODIGOS_DAS_FASES = {"aquecimento": "aq", "quadros": "q", "adverso": "adv", "rajada": "raj"}


class _Medicao:
    """Medidas, conferências e falhas de uma execução."""

    def __init__(self, ambiente: Ambiente, url: str) -> None:
        self.ambiente = ambiente
        self.url = url
        self.codigo = None
        self.medidas = []
        self.conferencias = []
        self.falhas = []
        self.jaulas = []
        self._numeros = {}
        self._trava = threading.Lock()

    def sem_codigo(self, texto: str) -> str:
        if self.codigo:
            texto = texto.replace(self.codigo, "<código de acesso>")
        return " ".join(texto.split())[:300]

    def falhar(self, texto: str) -> None:
        with self._trava:
            self.falhas.append(self.sem_codigo(texto))

    def conferir(self, nome: str, ok: bool, detalhe: str) -> bool:
        with self._trava:
            self.conferencias.append({"nome": nome, "ok": bool(ok), "detalhe": self.sem_codigo(detalhe)})
        if not ok:
            self.falhar(f"{nome}: {detalhe}")
        return bool(ok)

    def pedido(self, fase: str, passada) -> str:
        codigo = f"p{passada}" if fase == "passada" else _CODIGOS_DAS_FASES[fase]
        with self._trava:
            numero = self._numeros.get(codigo, 0) + 1
            self._numeros[codigo] = numero
        return f"t15-{codigo}-{numero:04d}"

    def mandar(self, fase: str, lote, passada, doc_id: str, pdf: bytes, guardar_em=None,
               pedido: str | None = None) -> Resposta | None:
        pedido = pedido or self.pedido(fase, passada)
        inicio_utc = _agora_utc()
        erro = None
        try:
            resposta = self.ambiente.enviar(self.url, self.codigo, pdf, pedido, guardar_em)
        except Exception as excecao:
            resposta = None
            erro = type(excecao).__name__
        medida = {"fase": fase, "lote": lote, "passada": passada, "id": doc_id, "pedido": pedido,
                  "inicio_utc": inicio_utc, "bytes_entrada": len(pdf), "erro": erro,
                  "status": None, "motivo": None, "paginas": None, "bytes": None, "sha256": None,
                  "ms": None}
        if resposta is not None:
            medida.update(status=resposta.status, motivo=resposta.motivo, paginas=resposta.paginas,
                          bytes=resposta.bytes, sha256=resposta.sha256, ms=round(resposta.ms, 3))
        with self._trava:
            self.medidas.append(medida)
        return resposta


def _ok(resposta: Resposta | None) -> bool:
    return resposta is not None and resposta.status == 200 and resposta.motivo is None


def _descrever(resposta: Resposta | None) -> str:
    if resposta is None:
        return "sem resposta"
    if resposta.status == 200:
        return f"200 com {resposta.paginas} páginas" + (f" ({resposta.motivo})" if resposta.motivo else "")
    return f"{resposta.status} ({resposta.motivo})"


def _pasta_vazia(pasta: Path) -> bool:
    return not os.path.lexists(pasta) or (pasta.is_dir() and not any(pasta.iterdir()))


def _preparar(args, medicao: _Medicao, registro: dict) -> dict:
    """As conferências do passo 1. Devolve {lote: [caminhos]}; levanta `_Parada`."""
    nomes = [nome for nome, _, _ in args.lote]
    if sorted(nomes) != sorted(LOTES):
        raise _Parada(f"os lotes têm de ser exatamente {', '.join(LOTES)} (vieram: {', '.join(nomes)})")
    caminhos = {}
    lotes = {}
    for nome, pasta, arquivo in args.lote:
        try:
            lote, _ = ler_registro(arquivo)
            if lote != nome:
                raise SystemExit(f"LOTE NÃO CONFERE: {nome} registro de {lote}")
            pdfs = conferir_lote(pasta, arquivo)
        except SystemExit as erro:
            raise _Parada(str(erro)) from None
        if len(pdfs) != DOCUMENTOS_POR_LOTE:
            raise _Parada(f"LOTE NÃO CONFERE: {nome} {len(pdfs)} documentos, e não {DOCUMENTOS_POR_LOTE}")
        caminhos[nome] = pdfs
        lotes[nome] = {"pasta": str(pasta), "registro_sha256": _sha_do_arquivo(arquivo),
                       "documentos": [{"id": p.stem, "pdf_sha256": _sha_do_arquivo(p),
                                       "bytes": p.stat().st_size} for p in pdfs]}
        print(f"LOTE {nome} documentos={len(pdfs)} conferido pelo registro", flush=True)
    registro["lotes"] = lotes
    esperado = {nome: caso.esperado for nome, caso in ADVERSOS.items()}
    try:
        lido = json.loads((args.adversos / "esperado.json").read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        raise _Parada("adversos: esperado.json ilegível") from None
    if lido != esperado:
        raise _Parada("adversos: esperado.json diferente de gerar_pdfs.ADVERSOS")
    for nome in ADVERSOS:
        if not (args.adversos / f"{nome}.pdf").is_file():
            raise _Parada(f"adversos: falta {nome}.pdf")
    registro["adversos"] = {"esperado": esperado,
                            "pdf_sha256": {nome: _sha_do_arquivo(args.adversos / f"{nome}.pdf")
                                           for nome in ADVERSOS}}
    for nome in LOTES:
        pasta = args.quadros / nome / str(LIMITES.dpi)
        if not _pasta_vazia(pasta):
            raise _Parada(f"a pasta de quadros {nome}/{LIMITES.dpi} já tem arquivos: nada é gravado por cima")
    medicao.codigo = _ler_codigo(args.codigo_arquivo)
    try:
        versao = medicao.ambiente.pedir_versao(args.url, medicao.codigo)
    except Exception as erro:
        raise _Parada(f"GET /versao: {type(erro).__name__}: {medicao.sem_codigo(str(erro))}") from None
    registro["versao"] = versao
    limites = versao.get("limites") if isinstance(versao, dict) else None
    if (not isinstance(versao.get("versao"), str) or _VERSAO.fullmatch(versao["versao"]) is None
            or versao.get("formato") != FORMATO or not isinstance(limites, dict)
            or limites.get("dpi") != LIMITES.dpi):
        raise _Parada(f"GET /versao fora do esperado (versão de 16 hexadecimais, formato {FORMATO}, "
                      f"dpi {LIMITES.dpi})")
    print(f"VERSAO {versao['versao']} formato={versao['formato']} dpi={limites['dpi']}", flush=True)
    return caminhos


def _guardar(item: dict, doc_id: str, pdf_sha: str, resposta: Resposta) -> None:
    item[doc_id] = {"id": doc_id, "pdf_sha256": pdf_sha, "paginas": resposta.paginas,
                    "bytes": resposta.bytes, "quadros_sha256": resposta.sha256}


def _aquecer(medicao: _Medicao, caminhos: dict) -> None:
    for lote in LOTES:
        pdf = caminhos[lote][0]
        resposta = medicao.mandar("aquecimento", lote, None, pdf.stem, pdf.read_bytes())
        if not _ok(resposta):
            medicao.falhar(f"aquecimento {lote} {pdf.stem}: {_descrever(resposta)}")
        print(f"AQUECIMENTO {lote} {pdf.stem} {_descrever(resposta)}", flush=True)


def _passadas(args, medicao: _Medicao, caminhos: dict, guardados: dict) -> dict:
    """As três passadas. Devolve {(lote, id): [sha de cada passada]}."""
    shas = {}
    for passada in range(1, PASSADAS + 1):
        for lote, esperadas in PAGINAS_POR_PASSADA.items():
            pasta = args.quadros / lote / str(LIMITES.dpi)
            if passada == 1:
                pasta.mkdir(parents=True, exist_ok=True)
            soma = 0
            for pdf in caminhos[lote]:
                guardar = pasta / f"{pdf.stem}{EXTENSAO_DOS_QUADROS}" if passada == 1 else None
                resposta = medicao.mandar("passada", lote, passada, pdf.stem, pdf.read_bytes(), guardar)
                shas.setdefault((lote, pdf.stem), []).append(resposta.sha256 if _ok(resposta) else None)
                if _ok(resposta):
                    soma += resposta.paginas
                    if passada == 1:
                        _guardar(guardados.setdefault(lote, {}), pdf.stem, _sha_do_arquivo(pdf), resposta)
                else:
                    medicao.falhar(f"passada {passada} {lote} {pdf.stem}: {_descrever(resposta)}")
            medicao.conferir(f"passada {passada} {lote} páginas", soma == esperadas,
                             f"{soma} páginas, esperado {esperadas}")
            tempos = [m["ms"] for m in medicao.medidas
                      if m["fase"] == "passada" and m["passada"] == passada and m["lote"] == lote
                      and m["ms"] is not None]
            if tempos:
                print(f"PASSADA {passada} {lote} paginas={soma} mediana_ms={statistics.median(tempos):.1f} "
                      f"p95_ms={percentil_95(tempos):.1f} pior_ms={max(tempos):.1f}", flush=True)
    return shas


def _determinismo(args, medicao: _Medicao, caminhos: dict, shas: dict, registro: dict) -> None:
    """O mesmo SHA-256 nas três passadas e o mesmo de `quadros_fora`, documento por documento."""
    diferentes = [f"{lote} {doc_id}" for (lote, doc_id), lista in shas.items()
                  if len(lista) != PASSADAS or None in lista or len(set(lista)) != 1]
    medicao.conferir("passadas com o mesmo SHA-256 de quadros", not diferentes,
                     f"{len(shas) - len(diferentes)} de {len(shas)} iguais"
                     + (f"; diferentes: {', '.join(diferentes[:5])}" if diferentes else ""))
    fora = []
    divergentes = []
    for lote in PAGINAS_POR_PASSADA:
        for pdf in caminhos[lote]:
            servico = shas.get((lote, pdf.stem), [None])[0]
            try:
                obtido = medicao.ambiente.quadros_fora(args.raiz, pdf.read_bytes(), LIMITES)
                erro = None
            except Exception as excecao:
                obtido = None
                erro = f"{type(excecao).__name__}: {medicao.sem_codigo(str(excecao))[:160]}"
            igual = obtido is not None and obtido == servico
            fora.append({"lote": lote, "id": pdf.stem, "sha256": obtido, "servico_sha256": servico,
                         "igual": igual, "erro": erro})
            if not igual:
                divergentes.append(f"{lote} {pdf.stem}" + (f" ({erro})" if erro else ""))
    registro["quadros_fora"] = fora
    medicao.conferir("quadros_fora com o mesmo SHA-256 do serviço", not divergentes,
                     f"{len(fora) - len(divergentes)} de {len(fora)} iguais"
                     + (f"; diferentes: {', '.join(divergentes[:5])}" if divergentes else ""))
    print(f"DETERMINISMO passadas_iguais={len(shas) - len(diferentes)}/{len(shas)} "
          f"quadros_fora_iguais={len(fora) - len(divergentes)}/{len(fora)}", flush=True)


def _quadros_dos_outros_lotes(args, medicao: _Medicao, caminhos: dict, guardados: dict) -> None:
    for lote in LOTES_SO_DOS_QUADROS:
        pasta = args.quadros / lote / str(LIMITES.dpi)
        pasta.mkdir(parents=True, exist_ok=True)
        for pdf in caminhos[lote]:
            guardar = pasta / f"{pdf.stem}{EXTENSAO_DOS_QUADROS}"
            resposta = medicao.mandar("quadros", lote, None, pdf.stem, pdf.read_bytes(), guardar)
            if _ok(resposta):
                _guardar(guardados.setdefault(lote, {}), pdf.stem, _sha_do_arquivo(pdf), resposta)
            else:
                medicao.falhar(f"quadros {lote} {pdf.stem}: {_descrever(resposta)}")


def _manifestos(args, medicao: _Medicao, caminhos: dict, guardados: dict, versao: str) -> None:
    for lote in LOTES:
        documentos = guardados.get(lote, {})
        faltam = [p.stem for p in caminhos[lote] if p.stem not in documentos]
        nome = f"quadros a {LIMITES.dpi} {lote}"
        if faltam:
            medicao.conferir(nome, False, f"faltam {len(faltam)} documentos (o primeiro: {faltam[0]}); "
                                          "sem manifesto")
            continue
        paginas = [doc["paginas"] for doc in documentos.values()]
        gravar_manifesto_de_quadros(args.quadros / lote / str(LIMITES.dpi), lote, LIMITES.dpi, versao,
                                    "servico", list(documentos.values()))
        medicao.conferir(nome, True, f"{len(documentos)} documentos, {sum(paginas)} páginas, manifesto gravado")
        if lote == LOTE_DE_VARIAS_PAGINAS:
            minimo, maximo = PAGINAS_POR_LAUDO
            medicao.conferir(f"{lote} a {LIMITES.dpi}: 49 páginas, de {minimo} a {maximo} por laudo",
                             sum(paginas) == PAGINAS_POR_PASSADA[lote]
                             and all(minimo <= p <= maximo for p in paginas),
                             f"{sum(paginas)} páginas, de {min(paginas)} a {max(paginas)} por laudo")
        print(f"QUADROS {lote} dpi={LIMITES.dpi} documentos={len(documentos)} paginas={sum(paginas)}",
              flush=True)


def _jaulas_vazias(medicao: _Medicao, conteiner: str, depois_de: str) -> tuple[bool, str]:
    """A pasta das jaulas fica vazia em até `espera_das_jaulas_s` (a de uma resposta 200
    anterior sai logo depois do envio; a de uma recusa sai antes da resposta). Anota em
    `medicao.jaulas` como a pasta foi listada (pelo /proc ou pelo docker exec)."""
    ambiente = medicao.ambiente
    fim = time.monotonic() + ambiente.espera_das_jaulas_s
    tentativas = 0
    como = None
    while True:
        tentativas += 1
        try:
            jaulas, como = ambiente.listar_jaulas(conteiner)
        except Exception as erro:
            vazia = False
            detalhe = f"não deu para listar ({type(erro).__name__}: {medicao.sem_codigo(str(erro))[:240]})"
            break
        if not jaulas:
            vazia, detalhe = True, f"vazia, pelo {como} (tentativas: {tentativas})"
            break
        if time.monotonic() >= fim:
            vazia = False
            detalhe = f"{len(jaulas)} jaula(s), pelo {como}, depois de {tentativas} tentativa(s)"
            break
        time.sleep(PAUSA_DAS_JAULAS_S)
    medicao.jaulas.append({"depois_de": depois_de, "vazia": vazia, "como": como,
                           "tentativas": tentativas, "detalhe": medicao.sem_codigo(detalhe)})
    return vazia, detalhe


def _adversos(args, medicao: _Medicao) -> None:
    for nome, caso in ADVERSOS.items():
        pdf = (args.adversos / f"{nome}.pdf").read_bytes()
        resposta = medicao.mandar("adverso", None, None, nome, pdf)
        if isinstance(caso.esperado, int):
            ok = _ok(resposta) and resposta.paginas == caso.esperado
            esperado = f"200 com {caso.esperado} páginas"
        else:
            ok = resposta is not None and resposta.status == 422 and resposta.motivo == caso.esperado
            esperado = f"422 ({caso.esperado})"
        medicao.conferir(f"adverso {nome}", ok, f"esperado {esperado}, veio {_descrever(resposta)}")
        print(f"ADVERSO {nome} {_descrever(resposta)} {'ok' if ok else 'FALHOU'}", flush=True)
        if isinstance(caso.esperado, str) or (resposta is not None and resposta.status == 422):
            vazia, detalhe = _jaulas_vazias(medicao, args.conteiner, nome)
            medicao.conferir(f"jaulas depois de {nome}", vazia, detalhe)


def _rajada(args, medicao: _Medicao) -> None:
    pdf = (args.adversos / f"{CASO_DA_RAJADA}.pdf").read_bytes()
    pedidos = [medicao.pedido("rajada", None) for _ in range(RAJADA)]
    barreira = threading.Barrier(RAJADA)
    respostas = [None] * RAJADA

    def um(i):
        try:
            barreira.wait(30)
        except threading.BrokenBarrierError:
            pass
        respostas[i] = medicao.mandar("rajada", None, None, CASO_DA_RAJADA, pdf, pedido=pedidos[i])

    linhas = [threading.Thread(target=um, args=(i,), daemon=True) for i in range(RAJADA)]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join(PRAZO_DA_RESPOSTA_S + 60)
    status = [r.status if r is not None else None for r in respostas]
    estranhas = [_descrever(r) for r in respostas
                 if r is None or r.status not in STATUS_DA_RAJADA
                 or (r.status == 200 and (r.motivo is not None or r.paginas != 1))]
    contagem = {s: status.count(s) for s in sorted(set(status), key=str)}
    texto = ", ".join(f"{s}: {n}" for s, n in contagem.items())
    medicao.conferir("rajada: só 200 e 503", not estranhas,
                     texto + (f"; fora do esperado: {', '.join(estranhas[:4])}" if estranhas else ""))
    medicao.conferir("rajada: pelo menos um 503", status.count(503) >= 1, texto)
    print(f"RAJADA {RAJADA} pedidos: {texto}", flush=True)


def _gravar_registro(caminho: Path, registro: dict) -> None:
    texto = json.dumps(registro, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    temporario = caminho.with_name(caminho.name + ".parcial")
    temporario.write_bytes(texto.encode("utf-8"))
    os.replace(temporario, caminho)


def principal(argv: list[str], ambiente: Ambiente | None = None) -> int:
    """Mede de ponta a ponta (ver o começo do módulo). Devolve 0 só sem falha; 2 com
    argumento recusado."""
    try:
        args = _ler_argumentos(argv)
    except (_Recusado, ValueError) as erro:
        print(f"MEDIDOR RECUSADO: {erro}", file=sys.stderr, flush=True)
        return 2
    ambiente = ambiente or Ambiente()
    medicao = _Medicao(ambiente, args.url)
    try:
        maquina = dict(ambiente.maquina())
    except Exception:
        maquina = {}
    maquina.update(tipo=args.maquina_tipo, zona=args.zona)
    registro = {"verificacao": args.verificacao, "inicio_utc": _agora_utc(), "quem_rodou": QUEM_RODOU,
                "maquina": maquina, "medidor_sha256": _sha_do_arquivo(Path(__file__)),
                "lotes": {}, "versao": None}
    try:
        caminhos = _preparar(args, medicao, registro)
        guardados = {}
        _aquecer(medicao, caminhos)
        shas = _passadas(args, medicao, caminhos, guardados)
        _determinismo(args, medicao, caminhos, shas, registro)
        _quadros_dos_outros_lotes(args, medicao, caminhos, guardados)
        _manifestos(args, medicao, caminhos, guardados, registro["versao"]["versao"])
        _adversos(args, medicao)
        _rajada(args, medicao)
    except _Parada as parada:
        medicao.falhar(str(parada))
    except Exception as erro:   # rede de segurança: registra e segue para o registro
        medicao.falhar(f"erro inesperado: {type(erro).__name__}: {medicao.sem_codigo(str(erro))}")
    registro["fim_utc"] = _agora_utc()
    passadas = [m for m in medicao.medidas if m["fase"] == "passada" and m["status"] == 200
                and m["motivo"] is None]
    registro["resumo"] = resumir(passadas)
    registro["medidas"] = medicao.medidas
    registro["conferencias"] = medicao.conferencias
    registro["falhas"] = medicao.falhas
    registro["jaulas"] = medicao.jaulas
    try:
        _gravar_registro(args.registro, registro)
    except OSError as erro:
        medicao.falhas.append(f"registro: não foi gravado ({erro.strerror or type(erro).__name__})")
    for item in registro["resumo"]:
        print(f"RESUMO {item['lote']} passada={item['passada']} n={item['n']} "
              f"mediana_ms={item['mediana_ms']:.1f} p95_ms={item['percentil_95_ms']:.1f} "
              f"pior_ms={item['pior_ms']:.1f}", flush=True)
    for falha in medicao.falhas:
        print(f"FALHA {falha}", flush=True)
    print(f"RESULTADO PONTA A PONTA: falhas={len(medicao.falhas)}", flush=True)
    return 0 if not medicao.falhas else 1


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
