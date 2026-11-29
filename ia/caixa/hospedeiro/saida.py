"""Conferência, no hospedeiro, do que a máquina virtual escreveu no disco de saída.

O disco de saída veio de um ambiente que pode ter sido tomado por um arquivo
malicioso, então nada nele é confiável. O bloco de estado passa por
`envelope.ler_estado`; o corpo é lido por um leitor limitado à região declarada
`[4096, 4096 + bytes_corpo)`, um quadro por vez, por `ia.comum.pontos.ler_quadros`;
e cada quadro passa ainda pelas conferências daqui. Tudo ou nada: o documento só é
aceito depois de o iterador de quadros ter sido esgotado sem erro, e qualquer
divergência recusa o documento inteiro.

Mapa das recusas:
    bloco de estado ausente, incompleto ou impossível: `nao_abriu`;
    situação 2 (recusa de dentro): o motivo que veio de dentro;
    situação 3 (relatório do teste de saída) no modo abrir: `nao_abriu`;
    quadro só com lado ou área acima do teto de `Limites`: `pagina_grande_demais`;
    qualquer outra divergência do formato ou do estado: `nao_abriu`.

Só biblioteca padrão e `ia.comum.pontos`. Nenhuma mensagem leva bytes do documento.
"""

import errno
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from ia.caixa.hospedeiro.envelope import (
    PRONTO,
    RECUSA,
    TAMANHO_BLOCO_ESTADO,
    EnvelopeInvalido,
    Estado,
    ler_estado,
)
from ia.caixa.limites import Limites
from ia.caixa.recusas import Recusa
from ia.comum import pontos

# Bytes úteis do bloco de estado: 60 de campos e 32 do SHA-256. O resto é zero.
_ESTADO_UTIL = 92


@dataclass(frozen=True)
class Valido:
    """Saída conferida: o corpo está em `[inicio, inicio + tamanho)` do disco de saída."""
    total_paginas: int
    inicio: int
    tamanho: int
    sha256: str


class _LeitorLimitado:
    """Lê de `arquivo`, a partir da posição atual, no máximo `limite` bytes.

    Conta os bytes entregues e calcula o SHA-256 de tudo o que entrega. Quando
    `guardar_proximos(n)` é chamado, guarda os próximos `n` bytes entregues: é assim
    que o hospedeiro vê os 32 bytes exatos de cada cabeçalho que `ler_quadros` leu.
    """

    def __init__(self, arquivo: BinaryIO, limite: int) -> None:
        self._arquivo = arquivo
        self._restante = limite
        self._sha = hashlib.sha256()
        self.lidos = 0
        self._guardado = bytearray()
        self._falta_guardar = 0

    def guardar_proximos(self, n: int) -> None:
        self._guardado = bytearray()
        self._falta_guardar = n

    @property
    def guardado(self) -> bytes:
        return bytes(self._guardado)

    def read(self, n: int = -1) -> bytes:
        # Ler "até o fim" carregaria a região inteira na memória: não existe aqui.
        if n is None or n < 0:
            raise ValueError("o leitor limitado só lê com tamanho")
        n = min(n, self._restante)
        if n == 0:
            return b""
        dados = self._arquivo.read(n)[:n]
        self._restante -= len(dados)
        self.lidos += len(dados)
        self._sha.update(dados)
        if self._falta_guardar:
            parte = dados[:self._falta_guardar]
            self._guardado += parte
            self._falta_guardar -= len(parte)
        return dados

    def sha256(self) -> str:
        return self._sha.hexdigest()


def validar_saida(caminho: Path, lim: Limites) -> Valido:
    """Confere o disco de saída de um pedido no modo abrir. Levanta `Recusa`.

    Devolve onde está o corpo e o SHA-256 dele só depois de conferir todos os quadros.
    """
    with _abrir_sem_seguir_link(caminho) as arquivo:
        estado = _ler_estado(arquivo, lim)
        if estado.situacao == RECUSA:
            raise Recusa(estado.motivo)
        if estado.situacao != PRONTO:
            # relatório do teste de saída não é resposta do modo abrir
            raise Recusa("nao_abriu")
        arquivo.seek(TAMANHO_BLOCO_ESTADO)
        leitor = _LeitorLimitado(arquivo, estado.bytes_corpo)
        _conferir_quadros(leitor, estado.total_paginas, lim)
    if leitor.lidos != estado.bytes_corpo:
        # a região declarada passa do fim do arquivo
        raise Recusa("nao_abriu")
    return Valido(estado.total_paginas, TAMANHO_BLOCO_ESTADO, estado.bytes_corpo, leitor.sha256())


def _abrir_sem_seguir_link(caminho: Path) -> BinaryIO:
    """Abre o disco de saída só para leitura, sem nunca seguir um link simbólico.

    Usa `O_NOFOLLOW` quando o sistema tem (no Windows não tem, e abre sem ele). Um
    link no lugar do arquivo vira `Recusa("nao_abriu")`; outro erro de sistema
    (arquivo inexistente, por exemplo) sobe como está, para quem chama decidir.
    """
    bandeiras = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        descritor = os.open(caminho, bandeiras)
    except OSError as erro:
        # Linux devolve ELOOP para link com O_NOFOLLOW; alguns BSD, EMLINK.
        if erro.errno in (errno.ELOOP, errno.EMLINK):
            raise Recusa("nao_abriu") from erro
        raise
    try:
        return os.fdopen(descritor, "rb")
    except BaseException:
        os.close(descritor)
        raise


def _ler_estado(arquivo: BinaryIO, lim: Limites) -> Estado:
    """Lê e confere o bloco de estado inteiro (4096 bytes). Levanta `Recusa`."""
    bloco = arquivo.read(TAMANHO_BLOCO_ESTADO)
    if len(bloco) != TAMANHO_BLOCO_ESTADO:
        raise Recusa("nao_abriu")
    try:
        estado = ler_estado(bloco, lim)
    except EnvelopeInvalido as erro:
        raise Recusa("nao_abriu") from erro
    if estado is None:
        raise Recusa("nao_abriu")
    if bloco[_ESTADO_UTIL:] != bytes(TAMANHO_BLOCO_ESTADO - _ESTADO_UTIL):
        raise Recusa("nao_abriu")
    return estado


def _conferir_quadros(leitor: _LeitorLimitado, total_do_estado: int, lim: Limites) -> None:
    """Esgota `pontos.ler_quadros` sobre o leitor, conferindo cada quadro. Levanta `Recusa`.

    Só um quadro fica na memória de cada vez, e nenhum é guardado nem devolvido.
    """
    quadros = pontos.ler_quadros(leitor)
    posicao = 0
    try:
        while True:
            leitor.guardar_proximos(pontos.TAMANHO_CABECALHO)
            try:
                cab, corpo = next(quadros)
            except StopIteration:
                break
            posicao += 1
            _conferir_quadro(leitor.guardado, cab, len(corpo), posicao, total_do_estado, lim)
            del corpo
    except pontos.FormatoInvalido as erro:
        raise Recusa("nao_abriu") from erro
    finally:
        quadros.close()
    if posicao != total_do_estado:
        raise Recusa("nao_abriu")


def _conferir_quadro(bruto: bytes, cab: pontos.Cabecalho, tamanho_corpo: int, posicao: int,
                     total_do_estado: int, lim: Limites) -> None:
    """Confere um quadro já lido por `ler_quadros`. Levanta `Recusa` ou `FormatoInvalido`.

    O tamanho acima do teto fica por último: `pagina_grande_demais` só quando todo o
    resto do quadro está certo.
    """
    lido = pontos.ler_cabecalho(bruto)
    if lido != cab or pontos.montar_cabecalho(*lido) != bruto:
        raise Recusa("nao_abriu")
    if cab.pagina != posicao:
        raise Recusa("nao_abriu")
    if cab.total_paginas != total_do_estado or cab.total_paginas > lim.paginas_max:
        raise Recusa("nao_abriu")
    if cab.dpi != lim.dpi:
        raise Recusa("nao_abriu")
    if tamanho_corpo != pontos.tamanho_do_corpo(cab):
        raise Recusa("nao_abriu")
    if (cab.largura > lim.lado_max or cab.altura > lim.lado_max
            or cab.largura * cab.altura > lim.pontos_max_por_pagina):
        raise Recusa("pagina_grande_demais")
