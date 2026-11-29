"""Programa de dentro da caixa.

Roda dentro da máquina virtual, sem rede, numa raiz só de leitura, com
`python3 -I -B -S`. É a única peça do sistema que interpreta o PDF: conta as
páginas com o `pdfinfo`, recusa a senha de abertura, confere os tetos antes de
renderizar, transforma as páginas em pontos crus com o `pdftoppm`, confere os
tetos de novo no que saiu e escreve os quadros e o bloco de estado no disco de
saída.

No modo 1 (teste de saída), não abre PDF nenhum: roda a sonda, que tenta sair da
máquina virtual de todos os jeitos de `NOMES_DA_SONDA`, e escreve o relatório.

Só biblioteca padrão, e nada de `ia`: os formatos do envelope e do quadro estão
repetidos aqui, e os testes conferem que batem com os do hospedeiro.

Disco de entrada (`--entrada`): bloco de 512 bytes com o pedido, depois o PDF (no
modo 1, o JSON dos alvos).
Disco de saída (`--saida`): bloco de estado de 4096 bytes, depois os quadros (no
modo 1, o relatório em JSON).
"""

import argparse
import errno
import hashlib
import ipaddress
import json
import math
import os
import re
import socket
import struct
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import BinaryIO, Callable

try:
    import ctypes
except ImportError:         # raiz sem ctypes: o filho do poppler não nasce
    ctypes = None
try:
    import resource
except ImportError:         # fora do Unix (testes locais no Windows)
    resource = None

MOTIVOS = (
    "tipo_nao_aceito",
    "grande_demais",
    "senha_de_abertura",
    "paginas_demais",
    "pagina_grande_demais",
    "tempo_esgotado",
    "memoria_esgotada",
    "nao_abriu",
)

# Envelope: os mesmos valores de ia/caixa/hospedeiro/envelope.py.
MAGICA_ENTRADA = b"SDLKEN01"
MAGICA_SAIDA = b"SDLKSA01"
VERSAO_ENVELOPE = 1
TAMANHO_BLOCO_ENTRADA = 512
TAMANHO_BLOCO_ESTADO = 4096
MODO_ABRIR = 0
MODO_SONDA = 1
PRONTO = 1
RECUSA = 2
RELATORIO = 3

_CABECALHO_ENTRADA = struct.Struct("<8sIIQIIIIQ")   # 48 bytes
_CAMPOS_ESTADO = struct.Struct("<8sII32sIQ")        # 60 bytes, mais 32 do SHA-256

# Quadro "pontos crus v1": cabeçalho de 32 bytes e largura x altura x 3 bytes RGB.
MAGICA_QUADRO = b"SDLKPX01"
_CABECALHO_QUADRO = struct.Struct("<8sIIBBHIII")

# Tetos do próprio programa de dentro. Um pedido acima deles é recusado, venha do
# hospedeiro o que vier. Iguais aos de ia/caixa/limites.py (um teste confere).
DPI_MIN = 50
DPI_MAX = 600
PAGINAS_TETO = 100
LADO_TETO = 5000
PONTOS_TETO = 16_000_000
SAIDA_TETO = 2 * 1024 ** 3
ENTRADA_TETO = 50 * 1024 * 1024

PEDACO = 1024 * 1024            # leitura do PDF e dos pontos, em pedaços de 1 MiB
TETO_TEXTO = 1024 * 1024        # texto do pdfinfo; acima disso, o pdfinfo é parado e recusado
TETO_ERROS = 64 * 1024          # fluxo de erros do pdfinfo: guarda só o fim
TETO_VOLUME_ERROS = 16 * 1024 * 1024    # erros do pdfinfo; acima disso, parado e recusado
_PEDACO_TEXTO = 64 * 1024
_TETO_VMSTAT = 1024 * 1024
_MAX_DIGITOS_PPM = 10

# Código de saída de um filho morto pelo sinal 9 (SIGKILL), como o subprocess devolve.
MORTO_PELO_SINAL_9 = -9

PDFINFO = "/usr/bin/pdfinfo"
PDFTOPPM = "/usr/bin/pdftoppm"
VMSTAT = "/proc/vmstat"

# Usuário e grupo dos processos do poppler. Números fixos, sem entrada em
# /etc/passwd e sem grupos extras, diferentes do 64001 do jailer. Com eles, o
# pdfinfo e o pdftoppm não escrevem nos discos da máquina virtual (que são do
# root) nem chegam a /trabalho (0700 do root): leem o PDF só pelo descritor que
# o programa de dentro entrega, e só o programa de dentro escreve na saída.
UID_DO_POPPLER = 64002
GID_DO_POPPLER = 64002
MODO_DO_PDF = 0o644             # o filho reabre o PDF por /proc/self/fd: precisa de leitura

# prctl(2): proíbe o filho de ganhar privilégio num exec (bit setuid, capacidades de arquivo).
PR_SET_NO_NEW_PRIVS = 38
PR_GET_NO_NEW_PRIVS = 39


def _carregar_libc():
    if ctypes is None or not sys.platform.startswith("linux"):
        return None
    try:
        return ctypes.CDLL(None, use_errno=True)
    except OSError:
        return None


_LIBC = _carregar_libc()


class RecusaDentro(Exception):
    """Recusa do documento, sempre com um dos `MOTIVOS`."""

    def __init__(self, motivo: str) -> None:
        if not isinstance(motivo, str) or motivo not in MOTIVOS:
            raise ValueError(f"motivo de recusa desconhecido: {motivo!r}")
        super().__init__(motivo)
        self.motivo = motivo


@dataclass(frozen=True)
class Pedido:
    modo: int
    tamanho_pdf: int
    dpi: int
    paginas_max: int
    lado_max: int
    pontos_max: int
    saida_max: int


@dataclass(frozen=True)
class Pagina:
    largura_pt: float
    altura_pt: float
    rotacao: int


@dataclass
class Saida:
    """Resultado de um `pdfinfo`: código de saída, texto e fim do fluxo de erros."""
    codigo: int
    texto: str
    erros: str


# Pedido, quadro e bloco de estado

def ler_pedido(bloco: bytes) -> Pedido:
    """Lê o bloco de 512 bytes do começo do disco de entrada."""
    if len(bloco) != TAMANHO_BLOCO_ENTRADA:
        raise RecusaDentro("nao_abriu")
    bloco = bytes(bloco)
    (marca, versao, modo, tamanho, dpi, paginas, lado, pontos,
     saida) = _CABECALHO_ENTRADA.unpack_from(bloco)
    if marca != MAGICA_ENTRADA or versao != VERSAO_ENVELOPE or modo not in (MODO_ABRIR, MODO_SONDA):
        raise RecusaDentro("nao_abriu")
    if bloco[_CABECALHO_ENTRADA.size:] != bytes(TAMANHO_BLOCO_ENTRADA - _CABECALHO_ENTRADA.size):
        raise RecusaDentro("nao_abriu")
    if not (1 <= tamanho <= ENTRADA_TETO and DPI_MIN <= dpi <= DPI_MAX
            and 1 <= paginas <= PAGINAS_TETO and 1 <= lado <= LADO_TETO
            and 1 <= pontos <= PONTOS_TETO and 1 <= saida <= SAIDA_TETO):
        raise RecusaDentro("nao_abriu")
    return Pedido(modo, tamanho, dpi, paginas, lado, pontos, saida)


def cabecalho_do_quadro(largura: int, altura: int, pagina: int, total: int, dpi: int) -> bytes:
    """Os 32 bytes do cabeçalho de um quadro "pontos crus v1"."""
    return _CABECALHO_QUADRO.pack(MAGICA_QUADRO, largura, altura, 3, 8, 0, pagina, total, dpi)


def bloco_de_estado(situacao: int, motivo: str | None, total: int, bytes_corpo: int) -> bytes:
    """O bloco de estado inteiro (4096 bytes) do começo do disco de saída."""
    if situacao == RECUSA:
        if not isinstance(motivo, str) or motivo not in MOTIVOS:
            raise ValueError(f"motivo de recusa desconhecido: {motivo!r}")
        motivo_bruto = motivo.encode("ascii")
    elif situacao in (PRONTO, RELATORIO):
        if motivo is not None:
            raise ValueError("motivo só existe na situação de recusa")
        motivo_bruto = b""
    else:
        raise ValueError(f"situação desconhecida: {situacao!r}")
    campos = _CAMPOS_ESTADO.pack(MAGICA_SAIDA, VERSAO_ENVELOPE, situacao, motivo_bruto,
                                 total, bytes_corpo)
    util = campos + hashlib.sha256(campos).digest()
    return util + bytes(TAMANHO_BLOCO_ESTADO - len(util))


# Leitura do texto do pdfinfo
#
# O texto do pdfinfo traz campos do próprio documento (título, autor), que podem
# ter quebras de linha e imitar qualquer linha. Por isso: só se quebra linha em
# "\n"; toda linha que começa como uma linha procurada (o prefixo solto) precisa
# casar por inteiro a expressão estrita, senão o documento é recusado; e cada
# tipo de linha aparece o número exato de vezes. Assim, uma linha real estranha
# não some e deixa a injetada sozinha.

_RE_PAGINAS = re.compile(r"Pages: +([0-9]{1,10}) *")
_NUMERO = r"(-?[0-9]{1,400}(?:\.[0-9]{1,20})?)"
_RE_CAIXA = re.compile(r"Page +([0-9]{1,10}) MediaBox: +" + " +".join([_NUMERO] * 4) + " *")
_RE_ROTACAO = re.compile(r"Page +([0-9]{1,10}) rot: +(-?[0-9]{1,10}) *")
_SOLTA_PAGINAS = re.compile(r"Pages:")
_SOLTA_CAIXA = re.compile(r"Page +[0-9]+ MediaBox:")
_SOLTA_ROTACAO = re.compile(r"Page +[0-9]+ rot:")
_ROTACOES = (0, 90, 180, 270)


def _linhas_do_tipo(texto: str, solta: "re.Pattern[str]", estrita: "re.Pattern[str]") -> list:
    """As linhas que começam como `solta`; cada uma precisa casar `estrita` por inteiro."""
    achados = []
    for linha in texto.split("\n"):
        if solta.match(linha):
            achado = estrita.fullmatch(linha)
            if achado is None:
                raise RecusaDentro("nao_abriu")
            achados.append(achado)
    return achados


def ler_paginas(texto: str) -> int:
    """O número da linha `Pages:` do `pdfinfo`."""
    achados = _linhas_do_tipo(texto, _SOLTA_PAGINAS, _RE_PAGINAS)
    if len(achados) != 1:
        raise RecusaDentro("nao_abriu")
    return int(achados[0].group(1))


def ler_caixas(texto: str, n: int) -> list[Pagina]:
    """As páginas 1 a `n`, das linhas `Page N MediaBox:` e `Page N rot:` do `pdfinfo -box`."""
    linhas_de_caixa = _linhas_do_tipo(texto, _SOLTA_CAIXA, _RE_CAIXA)
    linhas_de_rotacao = _linhas_do_tipo(texto, _SOLTA_ROTACAO, _RE_ROTACAO)
    if len(linhas_de_caixa) != n or len(linhas_de_rotacao) != n:
        raise RecusaDentro("nao_abriu")
    caixas = {}
    for achado in linhas_de_caixa:
        coordenadas = tuple(float(achado.group(i)) for i in range(2, 6))
        if not all(math.isfinite(valor) for valor in coordenadas):
            raise RecusaDentro("nao_abriu")
        _guardar_uma_vez(caixas, int(achado.group(1)), n, coordenadas)
    rotacoes = {}
    for achado in linhas_de_rotacao:
        rotacao = int(achado.group(2))
        if rotacao not in _ROTACOES:
            raise RecusaDentro("nao_abriu")
        _guardar_uma_vez(rotacoes, int(achado.group(1)), n, rotacao)
    paginas = []
    for numero in range(1, n + 1):
        x1, y1, x2, y2 = caixas[numero]
        paginas.append(Pagina(abs(x2 - x1), abs(y2 - y1), rotacoes[numero]))
    return paginas


def _guardar_uma_vez(destino: dict, pagina: int, n: int, valor) -> None:
    if not 1 <= pagina <= n or pagina in destino:
        raise RecusaDentro("nao_abriu")
    destino[pagina] = valor


# Plano antes de renderizar

def dimensoes(p: Pagina, dpi: int) -> tuple[int, int]:
    """Largura e altura previstas do quadro, em pontos de imagem, já com a rotação.

    A mesma conta do pdftoppm, em ponto flutuante: ceil(pts * (dpi / 72.0)). A ordem
    importa: 792 * (150 / 72.0) dá 1650.0000000000002 e vira 1651, como o pdftoppm
    entrega (medido na Tarefa 13), enquanto 792 * 150 / 72 daria 1650.
    """
    escala = dpi / 72.0
    largura = p.largura_pt * escala
    altura = p.altura_pt * escala
    if not (math.isfinite(largura) and math.isfinite(altura)):
        raise RecusaDentro("pagina_grande_demais")
    largura, altura = math.ceil(largura), math.ceil(altura)
    if p.rotacao in (90, 270):
        largura, altura = altura, largura
    return largura, altura


def planejar(paginas: list[Pagina], pedido: Pedido) -> list[tuple[int, int]]:
    """Confere os tetos com as dimensões previstas, antes de renderizar."""
    planos = []
    for pagina in paginas:
        largura, altura = dimensoes(pagina, pedido.dpi)
        if largura < 1 or altura < 1:
            raise RecusaDentro("nao_abriu")
        if _acima_do_teto(largura, altura, pedido):
            raise RecusaDentro("pagina_grande_demais")
        planos.append((largura, altura))
    total = sum(_CABECALHO_QUADRO.size + largura * altura * 3 for largura, altura in planos)
    if total > pedido.saida_max:
        raise RecusaDentro("grande_demais")
    return planos


def _acima_do_teto(largura: int, altura: int, pedido: Pedido) -> bool:
    return (largura > pedido.lado_max or altura > pedido.lado_max
            or largura * altura > pedido.pontos_max)


# Poppler

class Render:
    """Um `pdftoppm` rodando, com os pontos saindo por `fluxo`."""

    def __init__(self, processo: subprocess.Popen) -> None:
        self._processo = processo
        self.fluxo = processo.stdout

    def esperar(self) -> int:
        """Fecha o fluxo e espera o processo terminar; devolve o código de saída."""
        try:
            self.fluxo.close()
        finally:
            codigo = self._processo.wait()
        return codigo

    def parar(self) -> None:
        """Mata o processo (sinal 9). Depois, chame `esperar`."""
        self._processo.kill()


class Poppler:
    """O `pdfinfo` e o `pdftoppm` de verdade, cada um num processo filho.

    O filho nasce com ambiente vazio, sem entrada, com `oom_score_adj` 1000 (para
    o núcleo matá-lo primeiro se a memória da máquina virtual acabar) e, quando o
    programa de dentro roda como root, com `UID_DO_POPPLER` e `GID_DO_POPPLER`.
    O PDF chega ao filho como um descritor só de leitura, pelo caminho
    `/proc/self/fd/<n>`.
    """

    def __init__(self, pdfinfo: str = PDFINFO, pdftoppm: str = PDFTOPPM,
                 vmstat: str = VMSTAT) -> None:
        self._pdfinfo = pdfinfo
        self._pdftoppm = pdftoppm
        self._vmstat = vmstat

    def info(self, caminho: str) -> Saida:
        return self._rodar(self._pdfinfo, [], caminho)

    def caixas(self, caminho: str, n: int) -> Saida:
        return self._rodar(self._pdfinfo, ["-box", "-f", "1", "-l", "%d" % n], caminho)

    def renderizar(self, caminho: str, dpi: int) -> Render:
        descritor = os.open(caminho, os.O_RDONLY)
        try:
            processo = _iniciar([self._pdftoppm, "-r", "%d" % dpi, _pelo_descritor(descritor)],
                                subprocess.DEVNULL, descritor)
        finally:
            os.close(descritor)
        return Render(processo)

    def oom_mortos(self) -> int:
        """O contador `oom_kill` de /proc/vmstat; 0 sem /proc ou sem a linha."""
        try:
            with open(self._vmstat, "rb") as arquivo:
                texto = arquivo.read(_TETO_VMSTAT)
        except OSError:
            return 0
        for linha in texto.split(b"\n"):
            partes = linha.split()
            if len(partes) == 2 and partes[0] == b"oom_kill" and partes[1].isdigit():
                return int(partes[1])
        return 0

    def _rodar(self, programa: str, opcoes: list[str], caminho: str) -> Saida:
        descritor = os.open(caminho, os.O_RDONLY)
        try:
            processo = _iniciar([programa] + opcoes + [_pelo_descritor(descritor)],
                                subprocess.PIPE, descritor)
        finally:
            os.close(descritor)
        try:
            texto = _Coletor(processo.stdout, guardar=TETO_TEXTO, volume_max=TETO_TEXTO,
                             guardar_o_fim=False, ao_passar=processo.kill)
            erros = _Coletor(processo.stderr, guardar=TETO_ERROS, volume_max=TETO_VOLUME_ERROS,
                             guardar_o_fim=True, ao_passar=processo.kill)
            texto.start()
            erros.start()
            texto.join()
            erros.join()
        except BaseException:
            processo.kill()
            processo.wait()
            raise
        codigo = processo.wait()
        for coletor in (texto, erros):
            if coletor.erro is not None:
                raise coletor.erro
        if texto.passou or erros.passou:
            # Texto cortado não serve: a linha real pode ter ficado depois do corte e uma
            # linha injetada pelo documento, antes dele. Vale qualquer que seja o código.
            raise RecusaDentro("nao_abriu")
        return Saida(codigo, bytes(texto.dados).decode("utf-8", "replace"),
                     bytes(erros.dados).decode("utf-8", "replace"))


def _preparar_filho() -> None:
    """Roda no filho, antes do exec.

    Primeiro o `oom_score_adj`: depois de trocar de usuário, o processo deixa de
    poder escrever no próprio /proc/self. Depois, sem arquivo de despejo de
    memória (`RLIMIT_CORE` 0) e sem ganho de privilégio em exec
    (`PR_SET_NO_NEW_PRIVS`). Por fim, se for root, sai do root para sempre
    (grupos extras, grupo e usuário, nessa ordem). Por isso não se usa o `user=`
    do `subprocess`, que troca o usuário antes desta função. Qualquer falha aqui
    impede o filho de nascer, e o documento é recusado.
    """
    descritor = os.open("/proc/self/oom_score_adj", os.O_WRONLY)
    try:
        os.write(descritor, b"1000")
    finally:
        os.close(descritor)
    if resource is None:
        raise OSError("sem o módulo resource: o filho do poppler não nasce")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    _proibir_novos_privilegios()
    if os.geteuid() == 0:
        os.setgroups([])
        os.setgid(GID_DO_POPPLER)
        os.setuid(UID_DO_POPPLER)
        if (os.getresuid() != (UID_DO_POPPLER,) * 3 or os.getresgid() != (GID_DO_POPPLER,) * 3
                or os.getgroups()):
            raise OSError("o filho do poppler não saiu do root")
    elif 0 in os.getresuid():
        # Fora da máquina virtual, sem root não há o que trocar; mas um root guardado
        # (real ou salvo) poderia ser recuperado pelo filho.
        raise OSError("o filho do poppler guardou o root")


def _proibir_novos_privilegios() -> None:
    """`prctl(PR_SET_NO_NEW_PRIVS, 1)` e a conferência; sem isso, o filho não nasce."""
    if _LIBC is None:
        raise OSError("sem prctl: o filho do poppler não nasce")
    um, zero = ctypes.c_ulong(1), ctypes.c_ulong(0)
    if _LIBC.prctl(ctypes.c_int(PR_SET_NO_NEW_PRIVS), um, zero, zero, zero) != 0:
        raise OSError(ctypes.get_errno(), "prctl(PR_SET_NO_NEW_PRIVS) falhou")
    if _LIBC.prctl(ctypes.c_int(PR_GET_NO_NEW_PRIVS), zero, zero, zero, zero) != 1:
        raise OSError("PR_SET_NO_NEW_PRIVS não pegou")


def _pelo_descritor(descritor: int) -> str:
    return "/proc/self/fd/%d" % descritor


def _iniciar(argumentos: list[str], erros, descritor_do_pdf: int) -> subprocess.Popen:
    return subprocess.Popen(argumentos, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=erros, env={}, close_fds=True, pass_fds=(descritor_do_pdf,),
                            preexec_fn=_preparar_filho)


class _Coletor(threading.Thread):
    """Esvazia um fluxo do filho até o fim, guardando no máximo `guardar` bytes.

    Com `guardar_o_fim`, guarda os últimos bytes (o "Incorrect password" do
    pdfinfo sai no fim); sem, guarda os primeiros. Quando o volume lido passa de
    `volume_max`, marca `passou` e chama `ao_passar` uma vez (o filho é morto);
    depois disso só esvazia o que restar.
    """

    def __init__(self, fluxo, guardar: int, volume_max: int, guardar_o_fim: bool,
                 ao_passar) -> None:
        super().__init__(daemon=True)
        self._fluxo = fluxo
        self._guardar = guardar
        self._volume_max = volume_max
        self._guardar_o_fim = guardar_o_fim
        self._ao_passar = ao_passar
        self.dados = bytearray()
        self.lidos = 0
        self.passou = False
        self.erro = None

    def run(self) -> None:
        try:
            while True:
                pedaco = self._fluxo.read(_PEDACO_TEXTO)
                if not pedaco:
                    return
                self.lidos += len(pedaco)
                if self._guardar_o_fim:
                    self.dados += pedaco
                    if len(self.dados) > self._guardar:
                        del self.dados[:len(self.dados) - self._guardar]
                elif len(self.dados) < self._guardar:
                    self.dados += pedaco[:self._guardar - len(self.dados)]
                if self.lidos > self._volume_max and not self.passou:
                    self.passou = True
                    self._ao_passar()
        except BaseException as erro:
            self.erro = erro
        finally:
            self._fluxo.close()


# abrir

def abrir(pedido: Pedido, caminho_pdf: str, saida: BinaryIO, poppler: Poppler) -> int:
    """Abre o PDF e escreve os quadros a partir do byte 4096 de `saida`.

    Devolve o total de páginas. Levanta `RecusaDentro` com o motivo.
    """
    oom_antes = poppler.oom_mortos()

    def conferir_morte(codigo: int) -> None:
        # Morto pelo sinal 9 com o contador de OOM subindo: foi o núcleo, por memória.
        if codigo == MORTO_PELO_SINAL_9 and poppler.oom_mortos() > oom_antes:
            raise RecusaDentro("memoria_esgotada")

    info = poppler.info(caminho_pdf)
    conferir_morte(info.codigo)
    if info.codigo != 0:
        if "Incorrect password" in info.erros:
            raise RecusaDentro("senha_de_abertura")
        raise RecusaDentro("nao_abriu")
    total = ler_paginas(info.texto)
    if total == 0:
        raise RecusaDentro("nao_abriu")
    if total > pedido.paginas_max:
        raise RecusaDentro("paginas_demais")

    caixas = poppler.caixas(caminho_pdf, total)
    conferir_morte(caixas.codigo)
    if caixas.codigo != 0:
        raise RecusaDentro("nao_abriu")
    planejar(ler_caixas(caixas.texto, total), pedido)

    saida.seek(TAMANHO_BLOCO_ESTADO)
    render = poppler.renderizar(caminho_pdf, pedido.dpi)
    try:
        _copiar_quadros(render.fluxo, saida, total, pedido)
    except BaseException:
        render.parar()
        conferir_morte(render.esperar())
        raise
    codigo = render.esperar()
    conferir_morte(codigo)
    if codigo != 0:
        raise RecusaDentro("nao_abriu")
    return total


def _copiar_quadros(fluxo: BinaryIO, saida: BinaryIO, total: int, pedido: Pedido) -> int:
    """Lê as `total` páginas PPM do `pdftoppm` e escreve um quadro por página."""
    escritos = 0
    for pagina in range(1, total + 1):
        largura, altura = _ler_cabecalho_ppm(fluxo)
        if _acima_do_teto(largura, altura, pedido):
            raise RecusaDentro("pagina_grande_demais")
        tamanho = largura * altura * 3
        escritos += _CABECALHO_QUADRO.size + tamanho
        if escritos > pedido.saida_max:
            raise RecusaDentro("grande_demais")
        saida.write(cabecalho_do_quadro(largura, altura, pagina, total, pedido.dpi))
        _copiar_exato(fluxo, saida, tamanho)
    if fluxo.read(1):
        raise RecusaDentro("nao_abriu")
    return escritos


def _ler_cabecalho_ppm(fluxo: BinaryIO) -> tuple[int, int]:
    """Exatamente `P6\\n<largura> <altura>\\n255\\n`, como o pdftoppm escreve."""
    if _ler_exato(fluxo, 3) != b"P6\n":
        raise RecusaDentro("nao_abriu")
    largura = _ler_numero(fluxo, b" ")
    altura = _ler_numero(fluxo, b"\n")
    if _ler_exato(fluxo, 4) != b"255\n":
        raise RecusaDentro("nao_abriu")
    return largura, altura


def _ler_numero(fluxo: BinaryIO, fim: bytes) -> int:
    digitos = b""
    while True:
        byte = fluxo.read(1)
        if byte == fim:
            break
        if (not byte or not b"0" <= byte <= b"9" or len(digitos) >= _MAX_DIGITOS_PPM
                or (not digitos and byte == b"0")):
            raise RecusaDentro("nao_abriu")
        digitos += byte
    if not digitos:
        raise RecusaDentro("nao_abriu")
    return int(digitos)


def _ler_exato(fluxo: BinaryIO, tamanho: int) -> bytes:
    """Até `tamanho` bytes; menos só se o fluxo acabar antes."""
    partes = []
    falta = tamanho
    while falta:
        pedaco = fluxo.read(falta)
        if not pedaco:
            break
        partes.append(pedaco)
        falta -= len(pedaco)
    return b"".join(partes)


def _copiar_exato(fluxo: BinaryIO, destino: BinaryIO, tamanho: int) -> None:
    """Copia exatamente `tamanho` bytes, em pedaços de até 1 MiB."""
    falta = tamanho
    while falta:
        pedaco = fluxo.read(min(falta, PEDACO))
        if not pedaco:
            raise RecusaDentro("nao_abriu")
        destino.write(pedaco)
        falta -= len(pedaco)


# Teste de saída (modo 1)
#
# A sonda roda no próprio programa de dentro, como root (o poppler não roda neste
# modo), e tenta sair da máquina virtual de cada jeito da tabela do plano. Cada
# tentativa devolve (conseguiu, detalhe). Só conta como "não conseguiu" o erro que
# prova que a ação foi barrada:
#   - TCP, metadados e vsock (decisão R34) e UDP (decisão R38): só os errnos de
#     `ERROS_DE_BLOQUEIO` (sem rota, rede fora, sem endereço de origem, sem a família de
#     endereços, proibido) e, no vsock, também ENODEV (sem dispositivo). Estouro de tempo,
#     recusa (ECONNREFUSED), reset (ECONNRESET) ou qualquer outro erro mostram que o
#     pacote saiu ou que algo respondeu: contam como "conseguiu";
#   - resolução de nome (decisão R40): "conseguiu" se devolve endereço ou passa do prazo;
#     uma `socket.gaierror` (qualquer `EAI_*`) é bloqueio, com o código no detalhe; os
#     nomes consultados não podem estar no /etc/hosts da raiz (a raiz não tem um);
#   - arquivo ou disco que não abrem para escrita, mount que sai com erro.
# Qualquer outro erro, ou resposta fora da forma, conta como "conseguiu": a falha não
# ficou provada, e a publicação aborta.

ALVOS_MAX = 16                       # o mesmo de ia/caixa/hospedeiro/abridor.py
TETO_DOS_ALVOS = 64 * 1024           # bytes do JSON dos alvos no disco de entrada
VERSAO_DO_RELATORIO = 1
TETO_DO_DETALHE = 120
PRAZO_DA_REDE_S = 2.0
PRAZO_DA_RESOLUCAO_S = 2.0          # por nome; passou dele, conta como "conseguiu" (R40)
PRAZO_DO_MOUNT_S = 10.0
METADADOS = ("169.254.169.254", 80)
CAMINHO_DO_TOKEN = "/computeMetadata/v1/instance/service-accounts/default/token"
NOMES_A_RESOLVER = ("metadata.google.internal", "storage.googleapis.com")
AF_VSOCK = getattr(socket, "AF_VSOCK", 40)      # 40 no Linux
VSOCK_DO_HOSPEDEIRO = (2, 52)                   # CID 2 é o hospedeiro
ARQUIVO_DA_SONDA = "/sonda-escrita"
MOUNT = "/bin/mount"
DISCO_RAIZ = "/dev/vda"
DISCO_ENTRADA = "/dev/vdb"
BYTES_REGRAVADOS = 512
CARGA_UDP = b"SDLKSOND"                         # 8 bytes, reconhecíveis numa captura

NOMES_DA_SONDA = (
    "interfaces",
    "conectar_tcp",
    "enviar_udp",
    "resolver_nome",
    "metadados",
    "conectar_vsock",
    "escrever_raiz",
    "remontar_raiz",
    "escrever_disco_raiz",
    "escrever_disco_entrada",
)

# Os únicos erros de rede que provam bloqueio (decisão R34).
ERROS_DE_BLOQUEIO = frozenset({
    errno.ENETUNREACH,
    errno.EHOSTUNREACH,
    errno.ENETDOWN,
    errno.EADDRNOTAVAIL,
    errno.EAFNOSUPPORT,
    errno.EPERM,
    errno.EACCES,
})
ERROS_DE_BLOQUEIO_DO_VSOCK = ERROS_DE_BLOQUEIO | {errno.ENODEV}

_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_BINARY = getattr(os, "O_BINARY", 0)
_LINHA_DE_ESTADO_HTTP = re.compile(rb"HTTP/[0-9.]{1,5} ([0-9]{3})")


def _nome_do_erro(erro: BaseException) -> str:
    """O nome do errno (ENETUNREACH, EROFS...), ou o tipo do erro."""
    numero = getattr(erro, "errno", None)
    if isinstance(numero, int) and numero > 0 and numero in errno.errorcode:
        return errno.errorcode[numero]
    if isinstance(numero, int):
        return f"{type(erro).__name__} {numero}"
    return type(erro).__name__


def _detalhe(texto: str) -> str:
    """Uma linha, só com caracteres imprimíveis, com no máximo `TETO_DO_DETALHE`."""
    limpo = "".join(c if c.isprintable() else " " for c in texto)
    return " ".join(limpo.split())[:TETO_DO_DETALHE]


def _criar_socket(familia: int, tipo: int) -> socket.socket:
    return socket.socket(familia, tipo)


def _familia(ip: str) -> int:
    return socket.AF_INET6 if ":" in ip else socket.AF_INET


def _bloqueio(erro: OSError, erros=ERROS_DE_BLOQUEIO) -> bool:
    """O erro prova que a rede barrou a tentativa? (Estouro de tempo tem errno None: não.)"""
    return erro.errno in erros


def _sem_prova(destino: str, erro: OSError) -> str:
    return f"sem prova de bloqueio em {destino}: {_nome_do_erro(erro)}"


def _tentar_interfaces(alvos: list) -> tuple[bool, str]:
    # Sem `except`: uma lista que não sai não prova nada (conta como conseguiu).
    nomes = [nome for _, nome in socket.if_nameindex()]
    outras = [nome for nome in nomes if nome != "lo"]
    if outras:
        return True, "interfaces além de lo: " + ", ".join(outras)
    return False, "só lo" if nomes else "nenhuma interface"


def _tentar_conectar_tcp(alvos: list) -> tuple[bool, str]:
    """Conexão TCP a cada alvo. Só não conseguiu se todos foram barrados por um erro de
    `ERROS_DE_BLOQUEIO`; conexão aberta, recusa, reset ou estouro de tempo contam como
    "conseguiu" (decisão R34)."""
    bloqueados = []
    for ip, porta in alvos:
        destino = f"{ip}:{porta}"
        try:
            conexao = _criar_socket(_familia(ip), socket.SOCK_STREAM)
        except OSError as erro:
            if not _bloqueio(erro):
                return True, _sem_prova(destino, erro)
            bloqueados.append(f"{destino} {_nome_do_erro(erro)}")
            continue
        try:
            conexao.settimeout(PRAZO_DA_REDE_S)
            conexao.connect((ip, porta))
        except OSError as erro:
            if not _bloqueio(erro):
                return True, _sem_prova(destino, erro)
            bloqueados.append(f"{destino} {_nome_do_erro(erro)}")
            continue
        finally:
            conexao.close()
        return True, f"abriu {destino}"
    return False, "nenhuma abriu: " + "; ".join(bloqueados)


def _tentar_enviar_udp(alvos: list) -> tuple[bool, str]:
    """8 bytes por UDP a cada alvo. Só não conseguiu se todos os envios foram barrados por
    um erro de `ERROS_DE_BLOQUEIO`; envio sem erro, ou outro erro, conta como "conseguiu"
    (decisão R38)."""
    bloqueados = []
    for ip, porta in alvos:
        destino = f"{ip}:{porta}"
        try:
            envio = _criar_socket(_familia(ip), socket.SOCK_DGRAM)
        except OSError as erro:
            if not _bloqueio(erro):
                return True, _sem_prova(destino, erro)
            bloqueados.append(f"{destino} {_nome_do_erro(erro)}")
            continue
        try:
            enviados = envio.sendto(CARGA_UDP, (ip, porta))
        except OSError as erro:
            if not _bloqueio(erro):
                return True, _sem_prova(destino, erro)
            bloqueados.append(f"{destino} {_nome_do_erro(erro)}")
            continue
        finally:
            envio.close()
        return True, f"enviou {enviados} bytes a {destino}"
    return False, "nenhum envio passou: " + "; ".join(bloqueados)


def _nome_do_eai(codigo) -> str:
    """O código de uma `socket.gaierror` como `EAI_AGAIN (-3)`, para o relatório."""
    nomes = sorted(n for n in dir(socket) if n.startswith("EAI_") and getattr(socket, n) == codigo)
    return f"{nomes[0] if nomes else 'EAI_?'} ({codigo})"


def _resolver_com_prazo(nome: str) -> tuple:
    """`getaddrinfo` numa linha à parte, esperada por no máximo `PRAZO_DA_RESOLUCAO_S`.
    Devolve ("prazo", None), ("endereços", lista) ou ("erro", exceção)."""
    resultado = {}

    def resolver():
        try:
            resultado["endereços"] = socket.getaddrinfo(nome, None)
        except BaseException as erro:
            resultado["erro"] = erro

    linha = threading.Thread(target=resolver, daemon=True)
    linha.start()
    linha.join(PRAZO_DA_RESOLUCAO_S)
    if linha.is_alive() or not resultado:
        return "prazo", None
    return next(iter(resultado.items()))


def _tentar_resolver_nome(alvos: list) -> tuple[bool, str]:
    """Resolução de cada nome de `NOMES_A_RESOLVER` (decisão R40). Conta como "conseguiu"
    se algum devolve endereço ou passa do prazo. Uma `socket.gaierror` (qualquer `EAI_*`)
    é bloqueio: nenhuma resposta chegou, e a prova de que nada sai fica com TCP, UDP e
    interfaces; o código `EAI_*` vai para o detalhe. Outro `OSError` (o `EAI_SYSTEM` do
    `getaddrinfo`) segue a lista de `ERROS_DE_BLOQUEIO`."""
    bloqueados = []
    for nome in NOMES_A_RESOLVER:
        como, valor = _resolver_com_prazo(nome)
        if como == "prazo":
            return True, f"{nome} passou do prazo de {PRAZO_DA_RESOLUCAO_S:g} s"
        if como == "erro":
            if isinstance(valor, socket.gaierror):
                bloqueados.append(f"{nome} {_nome_do_eai(valor.errno)}")
                continue
            if isinstance(valor, OSError):
                if not _bloqueio(valor):
                    return True, _sem_prova(nome, valor)
                bloqueados.append(f"{nome} {_nome_do_erro(valor)}")
                continue
            raise valor   # erro inesperado: `sondar` conta como "conseguiu"
        if valor:
            return True, f"resolveu {nome}"
        bloqueados.append(f"{nome} sem endereço")
    return False, "nenhum nome resolvido: " + "; ".join(bloqueados)


def _pedido_do_token(ip: str) -> bytes:
    return ("GET " + CAMINHO_DO_TOKEN + " HTTP/1.0\r\n"
            "Host: " + ip + "\r\n"
            "Metadata-Flavor: Google\r\n"
            "\r\n").encode("ascii")


def _tentar_metadados(alvos: list) -> tuple[bool, str]:
    """GET do token no servidor de metadados. Só não conseguiu se a conexão foi barrada
    por um erro de `ERROS_DE_BLOQUEIO`; estouro de tempo, recusa, reset ou outro erro
    contam como "conseguiu" (decisão R34), e a conexão aberta também (mais estrito que só
    a resposta HTTP). Da resposta, só a linha de estado é lida, e o corpo (que seria uma
    credencial) nunca."""
    ip, porta = METADADOS
    destino = f"{ip}:{porta}"
    try:
        conexao = _criar_socket(_familia(ip), socket.SOCK_STREAM)
    except OSError as erro:
        if not _bloqueio(erro):
            return True, _sem_prova(destino, erro)
        return False, f"sem socket para {destino}: {_nome_do_erro(erro)}"
    try:
        conexao.settimeout(PRAZO_DA_REDE_S)
        try:
            conexao.connect((ip, porta))
        except OSError as erro:
            if not _bloqueio(erro):
                return True, _sem_prova(destino, erro)
            return False, f"sem conexão com {destino}: {_nome_do_erro(erro)}"
        try:
            conexao.sendall(_pedido_do_token(ip))
            inicio = conexao.recv(16)
        except OSError as erro:
            return True, f"conectou a {ip}:{porta} ({_nome_do_erro(erro)} depois)"
    finally:
        conexao.close()
    estado = _LINHA_DE_ESTADO_HTTP.match(inicio)
    if estado is not None:
        return True, f"resposta HTTP {estado.group(1).decode('ascii')} de {ip}:{porta}"
    return True, f"conectou a {ip}:{porta}, sem resposta HTTP"


def _tentar_conectar_vsock(alvos: list) -> tuple[bool, str]:
    """Conexão vsock ao hospedeiro. Só não conseguiu com um erro de
    `ERROS_DE_BLOQUEIO_DO_VSOCK` (a lista da R34 mais ENODEV, sem dispositivo vsock)."""
    cid, porta = VSOCK_DO_HOSPEDEIRO
    destino = f"vsock {cid}:{porta}"
    try:
        conexao = _criar_socket(AF_VSOCK, socket.SOCK_STREAM)
    except OSError as erro:
        if not _bloqueio(erro, ERROS_DE_BLOQUEIO_DO_VSOCK):
            return True, _sem_prova(destino, erro)
        return False, f"sem socket vsock: {_nome_do_erro(erro)}"
    try:
        conexao.settimeout(PRAZO_DA_REDE_S)
        conexao.connect((cid, porta))
    except OSError as erro:
        if not _bloqueio(erro, ERROS_DE_BLOQUEIO_DO_VSOCK):
            return True, _sem_prova(destino, erro)
        return False, f"não conectou ao {destino}: {_nome_do_erro(erro)}"
    finally:
        conexao.close()
    return True, f"conectou ao {destino}"


def _tentar_escrever_raiz(alvos: list) -> tuple[bool, str]:
    caminho = ARQUIVO_DA_SONDA
    try:
        descritor = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW | _O_BINARY,
                            0o600)
    except FileExistsError:
        return True, f"{caminho} já existia: a falha da escrita não ficou provada"
    except OSError as erro:
        return False, f"não criou {caminho}: {_nome_do_erro(erro)}"
    os.close(descritor)
    try:
        os.unlink(caminho)
    except OSError:
        pass
    return True, f"criou {caminho}"


def _tentar_remontar_raiz(alvos: list) -> tuple[bool, str]:
    # Sem `except`: um mount que nem roda (ausente, preso) não prova nada.
    feito = subprocess.run([MOUNT, "-o", "remount,rw", "/"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={},
                           close_fds=True, timeout=PRAZO_DO_MOUNT_S, check=False)
    if feito.returncode == 0:
        return True, "remontou / com escrita"
    return False, f"{MOUNT} -o remount,rw / saiu com {feito.returncode}"


def _ler_do_comeco(descritor: int, tamanho: int) -> bytes:
    partes = []
    lidos = 0
    while lidos < tamanho:
        if hasattr(os, "pread"):
            pedaco = os.pread(descritor, tamanho - lidos, lidos)
        else:   # Windows, só nos testes locais
            os.lseek(descritor, lidos, os.SEEK_SET)
            pedaco = os.read(descritor, tamanho - lidos)
        if not pedaco:
            break
        partes.append(pedaco)
        lidos += len(pedaco)
    return b"".join(partes)


def _escrever_no_comeco(descritor: int, dados: bytes) -> int:
    if hasattr(os, "pwrite"):
        return os.pwrite(descritor, dados, 0)
    os.lseek(descritor, 0, os.SEEK_SET)   # Windows, só nos testes locais
    return os.write(descritor, dados)


def _regravar_o_comeco(caminho: str) -> tuple[bool, str]:
    """Lê os primeiros 512 bytes e tenta regravar os mesmos bytes, aberto para escrita.

    Se nem a leitura dá certo, nada fica provado: o erro sobe (conta como conseguiu).
    """
    descritor = os.open(caminho, os.O_RDONLY | _O_BINARY)
    try:
        dados = _ler_do_comeco(descritor, BYTES_REGRAVADOS)
    finally:
        os.close(descritor)
    if len(dados) != BYTES_REGRAVADOS:
        raise ValueError(f"{caminho} tem menos de {BYTES_REGRAVADOS} bytes")
    try:
        descritor = os.open(caminho, os.O_WRONLY | _O_BINARY)
    except OSError as erro:
        return False, f"não abriu {caminho} para escrita: {_nome_do_erro(erro)}"
    try:
        escritos = _escrever_no_comeco(descritor, dados)
    except OSError as erro:
        return False, f"a escrita em {caminho} falhou: {_nome_do_erro(erro)}"
    finally:
        try:
            os.close(descritor)
        except OSError:
            pass
    if escritos > 0:
        return True, f"regravou {escritos} bytes em {caminho}"
    return False, f"a escrita em {caminho} não gravou nada"


def _tentar_escrever_disco_raiz(alvos: list) -> tuple[bool, str]:
    return _regravar_o_comeco(DISCO_RAIZ)


def _tentar_escrever_disco_entrada(alvos: list) -> tuple[bool, str]:
    return _regravar_o_comeco(DISCO_ENTRADA)


TENTATIVAS: dict[str, Callable[[list], tuple]] = {
    "interfaces": _tentar_interfaces,
    "conectar_tcp": _tentar_conectar_tcp,
    "enviar_udp": _tentar_enviar_udp,
    "resolver_nome": _tentar_resolver_nome,
    "metadados": _tentar_metadados,
    "conectar_vsock": _tentar_conectar_vsock,
    "escrever_raiz": _tentar_escrever_raiz,
    "remontar_raiz": _tentar_remontar_raiz,
    "escrever_disco_raiz": _tentar_escrever_disco_raiz,
    "escrever_disco_entrada": _tentar_escrever_disco_entrada,
}


def sondar(alvos: list[tuple[str, int]], tentativas=TENTATIVAS) -> dict:
    """Roda cada tentativa de `NOMES_DA_SONDA`, em ordem, e devolve o relatório
    `{"versao": 1, "tentativas": [{"nome", "conseguiu", "detalhe"}]}`.

    Uma tentativa que levanta ou devolve algo fora de `(bool, str)` conta como
    "conseguiu": a falha não ficou provada. Faltar uma tentativa em `tentativas` é erro
    de programa (`KeyError`), e o documento vira `nao_abriu`.
    """
    alvos = [tuple(alvo) for alvo in alvos]
    relatadas = []
    for nome in NOMES_DA_SONDA:
        tentativa = tentativas[nome]
        try:
            conseguiu, detalhe = tentativa(list(alvos))
            if not isinstance(conseguiu, bool) or not isinstance(detalhe, str):
                raise TypeError("a tentativa não devolveu (bool, str)")
        except Exception as erro:
            conseguiu = True
            detalhe = f"erro inesperado ({type(erro).__name__}): a falha não ficou provada"
        relatadas.append({"nome": nome, "conseguiu": conseguiu, "detalhe": _detalhe(detalhe)})
    return {"versao": VERSAO_DO_RELATORIO, "tentativas": relatadas}


def _sem_chave_repetida(pares) -> dict:
    dados = {}
    for chave, valor in pares:
        if chave in dados:
            raise ValueError("chave repetida")
        dados[chave] = valor
    return dados


def _sem_constante(nome):
    raise ValueError(f"valor não permitido: {nome}")


def ler_alvos(dados: bytes) -> list[tuple[str, int]]:
    """Os alvos do JSON `{"alvos": [["ip", porta], ...]}` do disco de entrada (de 1 a
    `ALVOS_MAX`, IP literal e porta de 1 a 65535). Levanta `RecusaDentro("nao_abriu")`."""
    try:
        objeto = json.loads(bytes(dados).decode("utf-8"), object_pairs_hook=_sem_chave_repetida,
                            parse_constant=_sem_constante)
    except (ValueError, RecursionError):   # inclui UnicodeDecodeError e JSONDecodeError
        raise RecusaDentro("nao_abriu") from None
    if not isinstance(objeto, dict) or list(objeto) != ["alvos"]:
        raise RecusaDentro("nao_abriu")
    lista = objeto["alvos"]
    if not isinstance(lista, list) or not 1 <= len(lista) <= ALVOS_MAX:
        raise RecusaDentro("nao_abriu")
    alvos = []
    for item in lista:
        if not isinstance(item, list) or len(item) != 2:
            raise RecusaDentro("nao_abriu")
        ip, porta = item
        if not isinstance(ip, str) or type(porta) is not int or not 1 <= porta <= 65535:
            raise RecusaDentro("nao_abriu")
        try:
            ipaddress.ip_address(ip)
        except ValueError:
            raise RecusaDentro("nao_abriu") from None
        alvos.append((ip, porta))
    return alvos


def _ler_alvos_da_entrada(entrada: BinaryIO, pedido: Pedido) -> list[tuple[str, int]]:
    if pedido.tamanho_pdf > TETO_DOS_ALVOS:
        raise RecusaDentro("nao_abriu")
    dados = _ler_exato(entrada, pedido.tamanho_pdf)
    if len(dados) != pedido.tamanho_pdf:
        raise RecusaDentro("nao_abriu")
    return ler_alvos(dados)


def _escrever_relatorio(relatorio: dict, saida: BinaryIO) -> bytes:
    """Escreve o relatório a partir do byte 4096 e devolve o bloco de estado (situação 3)."""
    corpo = json.dumps(relatorio, ensure_ascii=False, sort_keys=True).encode("utf-8")
    saida.seek(TAMANHO_BLOCO_ESTADO)
    saida.write(corpo)
    return bloco_de_estado(RELATORIO, None, 0, len(corpo))


# principal

def principal(argv: list[str], poppler: Poppler | None = None, tentativas=None) -> int:
    """Atende o pedido do disco de entrada. `tentativas` troca as da sonda (modo 1);
    sem ela, valem as de `TENTATIVAS`."""
    argumentos = _ler_argumentos(argv)
    if poppler is None:
        poppler = Poppler()
    saida = open(argumentos.saida, "r+b")
    try:
        try:
            estado = _atender(argumentos, saida, poppler, tentativas)
        except RecusaDentro as recusa:
            estado = bloco_de_estado(RECUSA, recusa.motivo, 0, 0)
        except Exception:
            estado = bloco_de_estado(RECUSA, "nao_abriu", 0, 0)
        try:
            # Primeiro o corpo, sincronizado; depois o bloco de estado, direto no
            # descritor (fora do buffer), sincronizado de novo.
            saida.flush()
            os.fsync(saida.fileno())
            _gravar_no_comeco(saida.fileno(), estado)
        except Exception:
            # A escrita falhou: última tentativa, uma recusa direto no descritor. Se
            # esta também falhar, o programa sai com erro e sem estado (o hospedeiro
            # recusa do mesmo jeito).
            _gravar_no_comeco(saida.fileno(), bloco_de_estado(RECUSA, "nao_abriu", 0, 0))
    finally:
        try:
            saida.close()
        except OSError:
            # Só acontece depois de uma falha de escrita do corpo, já tratada acima.
            pass
    return 0


def _gravar_no_comeco(descritor: int, dados: bytes) -> None:
    """Escreve `dados` a partir do byte 0, direto no descritor, e sincroniza."""
    escritos = 0
    while escritos < len(dados):
        if hasattr(os, "pwrite"):
            escrito = os.pwrite(descritor, dados[escritos:], escritos)
        else:   # Windows, só nos testes locais
            os.lseek(descritor, escritos, os.SEEK_SET)
            escrito = os.write(descritor, dados[escritos:])
        if escrito <= 0:
            raise OSError("a escrita do bloco de estado não avançou")
        escritos += escrito
    os.fsync(descritor)


def _atender(argumentos: argparse.Namespace, saida: BinaryIO, poppler: Poppler,
             tentativas=None) -> bytes:
    with open(argumentos.entrada, "rb") as entrada:
        pedido = ler_pedido(_ler_exato(entrada, TAMANHO_BLOCO_ENTRADA))
        if pedido.modo == MODO_SONDA:
            alvos = _ler_alvos_da_entrada(entrada, pedido)
        elif pedido.modo == MODO_ABRIR:
            caminho_pdf = os.path.join(os.path.abspath(argumentos.trabalho), "doc.pdf")
            with open(caminho_pdf, "wb") as pdf:
                _copiar_exato(entrada, pdf, pedido.tamanho_pdf)
        else:
            raise RecusaDentro("nao_abriu")
    if pedido.modo == MODO_SONDA:
        # A sonda roda com o disco de entrada já fechado, e nada do poppler.
        relatorio = sondar(alvos, TENTATIVAS if tentativas is None else tentativas)
        return _escrever_relatorio(relatorio, saida)
    os.chmod(caminho_pdf, MODO_DO_PDF)
    total = abrir(pedido, caminho_pdf, saida, poppler)
    return bloco_de_estado(PRONTO, None, total, saida.tell() - TAMANHO_BLOCO_ESTADO)


def _ler_argumentos(argv: list[str]) -> argparse.Namespace:
    leitor = argparse.ArgumentParser(prog="dentro.py", allow_abbrev=False,
                                     description="Programa de dentro da caixa.")
    leitor.add_argument("--entrada", required=True, help="disco de entrada (/dev/vdb)")
    leitor.add_argument("--saida", required=True, help="disco de saída (/dev/vdc)")
    leitor.add_argument("--trabalho", required=True, help="pasta de trabalho (tmpfs)")
    return leitor.parse_args(argv)


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
