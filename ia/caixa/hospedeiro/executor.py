"""Executor Firecracker: jaula, processo, supervisão e limpeza.

Para cada documento, uma máquina virtual nova, nunca reusada:
  1. monta a jaula em `<base_jaulas>/firecracker/<id>/root`: núcleo e raiz por
     ligação física (de root, só leitura, sem `chown`), disco de entrada, disco de
     saída esparso e a configuração, conferida por `conferir_sem_rede` exatamente
     como vai ser gravada;
  2. lança o jailer por `/usr/bin/unshare --net`, num espaço de rede vazio, com
     ambiente vazio e sem herdar entrada, saídas nem descritores do serviço;
  3. supervisiona: lê o bloco de estado do disco de saída até ele ficar completo,
     o processo sair ou o prazo acabar, e mata a máquina virtual em todos os casos;
  4. escreve `1` em `cgroup.kill` e espera o cgroup esvaziar, antes de devolver, para
     nada da máquina escrever no disco de saída enquanto o chamador lê;
  5. lê no cgroup se o núcleo do hospedeiro matou a máquina por falta de memória.

Toda espera tem prazo: se o processo ou o cgroup não morre, o erro é explícito
(`MaquinaNaoMorreu`, que leva a execução para o chamador tentar `limpar` de novo) e a
limpeza segue.

`limpar` mata o que restar, esvazia e remove o cgroup e apaga a jaula. É chamado
sempre: pelo próprio `executar`, em qualquer erro ou exceção, e pelo chamador
depois de conferir a saída. Chamado de novo, não faz nada; se um passo falhou, a
chamada seguinte tenta de novo o que sobrou. Todo erro que sobe do `executar` leva
a execução no atributo `execucao`, para o chamador chamar `limpar` de novo.
"""

import errno
import json
import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ia.caixa.hospedeiro.envelope import EnvelopeInvalido, ler_estado
from ia.caixa.hospedeiro.maquina import (
    CGROUP_PAI,
    comando_do_jailer,
    conferir_sem_rede,
    configuracao_da_maquina,
    novo_id_de_maquina,
    uid_da_vaga,
)
from ia.caixa.limites import Limites, tamanho_do_disco_de_saida

# Caminho absoluto: o processo nasce com ambiente vazio, sem PATH para procurar.
UNSHARE = "/usr/bin/unshare"

COMO = ("estado", "saiu", "prazo")

# Bytes úteis do bloco de estado: 60 de campos e 32 do SHA-256 (ver `envelope`).
_BYTES_DO_ESTADO = 92

# Abre o disco de saída sem seguir ligação simbólica (onde o sistema oferece).
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_BINARY = getattr(os, "O_BINARY", 0)

# Com a máquina já morta, o cgroup pode demorar um instante para esvaziar (EBUSY).
_ESPERA_DO_CGROUP_S = 2.0
_PAUSA_DO_CGROUP_S = 0.01

# Espera máxima pela morte do processo depois do SIGKILL. Passou disso, o erro é
# explícito e a limpeza segue com `cgroup.kill`, em vez de o serviço ficar preso.
_ESPERA_DA_MORTE_S = 10.0


class MaquinaNaoMorreu(RuntimeError):
    """O processo da máquina virtual, ou o cgroup dela, não morreu no tempo esperado.

    `execucao` é a execução que ficou para trás (posta pelo `executar` ou pelo
    `limpar`), para o chamador pôr a vaga em quarentena e tentar `limpar` de novo.
    """

    def __init__(self, mensagem: str, execucao=None) -> None:
        super().__init__(mensagem)
        self.execucao = execucao


@dataclass(frozen=True)
class Encerramento:
    """Como a máquina virtual terminou.

    `como`: `"estado"` (bloco de estado completo no disco de saída), `"saiu"` (o
    processo saiu sem ele) ou `"prazo"` (o tempo acabou). `sem_memoria`: o núcleo do
    hospedeiro matou o processo por memória (`oom_kill` do cgroup). `ms_maquina`:
    do lançamento até o processo morto.
    """

    como: str
    sem_memoria: bool
    ms_maquina: float

    def __post_init__(self):
        if self.como not in COMO:
            raise ValueError(f"encerramento desconhecido: {self.como!r}")


class Execucao(Protocol):
    saida: Path
    encerramento: Encerramento

    def limpar(self) -> None:
        """Mata o que restar e apaga tudo. Idempotente."""


class ExecutorDeMaquina(Protocol):
    def executar(self, *, entrada: bytes, vaga: int, lim: Limites) -> Execucao:
        """Roda uma máquina virtual nova com `entrada` e devolve a execução."""


# Supervisão


def supervisionar(processo: subprocess.Popen, saida: Path, lim: Limites, prazo_s: float,
                  intervalo_s: float = 0.002) -> str:
    """Espera o bloco de estado, a saída do processo ou o prazo, o que vier antes.

    A cada intervalo, anota se o processo já saiu e lê os 92 primeiros bytes da saída.
    Com o bloco completo, devolve `"estado"`; se o processo já tinha saído antes dessa
    leitura (então ela é a última), devolve `"saiu"`; no prazo, `"prazo"`. Em todos os
    casos, inclusive com exceção, mata o processo se vivo e espera ele morrer, por no
    máximo `_ESPERA_DA_MORTE_S`; passou disso, levanta `MaquinaNaoMorreu`.
    """
    limite = time.monotonic() + prazo_s
    try:
        with open(saida, "rb", buffering=0, opener=_abrir_sem_seguir) as arquivo:
            while True:
                saiu = processo.poll() is not None
                if _estado_completo(_ler_inicio(arquivo), lim):
                    return "estado"
                if saiu:
                    return "saiu"
                agora = time.monotonic()
                if agora >= limite:
                    return "prazo"
                time.sleep(min(intervalo_s, limite - agora))
    finally:
        _matar_e_esperar(processo)


def _abrir_sem_seguir(caminho, flags):
    return os.open(caminho, flags | _O_NOFOLLOW)


def _ler_inicio(arquivo) -> bytes:
    if hasattr(os, "pread"):
        return os.pread(arquivo.fileno(), _BYTES_DO_ESTADO, 0)
    arquivo.seek(0)
    return arquivo.read(_BYTES_DO_ESTADO)


def _estado_completo(bloco: bytes, lim: Limites) -> bool:
    """Bloco com marca e SHA-256 certos: a máquina deu a última palavra.

    Um bloco completo com campo impossível também encerra a espera: esperar mais não
    muda nada, e a conferência da saída recusa como `nao_abriu`.
    """
    try:
        return ler_estado(bloco, lim) is not None
    except EnvelopeInvalido:
        return True


def _matar_e_esperar(processo) -> None:
    if processo.poll() is None:
        processo.kill()
    try:
        processo.wait(timeout=_ESPERA_DA_MORTE_S)
    except subprocess.TimeoutExpired:
        raise MaquinaNaoMorreu(
            f"o processo da máquina virtual (pid {getattr(processo, 'pid', '?')}) não morreu "
            f"{_ESPERA_DA_MORTE_S:g} s depois do SIGKILL") from None


# Jaula


def preparar_jaula(raiz: Path, versao: Path, entrada: bytes, conf: dict, uid: int,
                   lim: Limites) -> None:
    """Monta a jaula de uma máquina virtual em `raiz` (que não pode existir).

    `raiz` de root, 0700 (o jailer passa o dono a `uid` ao entrar); `vmlinux` e
    `raiz.ext4` por ligação física com `versao`, sem `chown` nem `chmod`, que mudariam
    o original (lá são de root, 0444); `entrada.img` de `uid`, 0400; `saida.img`
    esparso de `tamanho_do_disco_de_saida(lim)`, de `uid`, 0600; `maquina.json` de
    root, 0444, com o texto exato que passou por `conferir_sem_rede`.
    """
    raiz = Path(raiz)
    versao = Path(versao)
    # Antes de criar qualquer coisa: uma configuração recusada não deixa sobra.
    texto = _configuracao_conferida(conf)

    raiz.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    raiz.mkdir(mode=0o700)
    os.chown(raiz, 0, 0)
    os.chmod(raiz, 0o700)
    for nome in ("vmlinux", "raiz.ext4"):
        os.link(versao / nome, raiz / nome)
    _criar(raiz / "entrada.img", entrada, dono=uid, modo=0o400)
    _criar_esparso(raiz / "saida.img", tamanho_do_disco_de_saida(lim), dono=uid, modo=0o600)
    _criar(raiz / "maquina.json", texto, dono=0, modo=0o444)


def _configuracao_conferida(conf) -> bytes:
    """Texto JSON da configuração, conferido exatamente como vai ser gravado.

    A conferência roda sobre o JSON lido de volta, que é o que o Firecracker vai ler.
    Se esse JSON não volta igual (por exemplo, com chave repetida), recusa.
    """
    texto = json.dumps(conf, ensure_ascii=True, allow_nan=False).encode("ascii")
    conferida = json.loads(texto)
    conferir_sem_rede(conferida)
    if json.dumps(conferida, ensure_ascii=True, allow_nan=False).encode("ascii") != texto:
        raise ValueError("a configuração da máquina virtual não volta igual do JSON")
    return texto


def _criar(caminho: Path, conteudo: bytes, *, dono: int, modo: int) -> None:
    with open(caminho, "xb") as arquivo:
        arquivo.write(conteudo)
    os.chown(caminho, dono, dono)
    os.chmod(caminho, modo)


def _criar_esparso(caminho: Path, tamanho: int, *, dono: int, modo: int) -> None:
    with open(caminho, "xb") as arquivo:
        arquivo.truncate(tamanho)
    os.chown(caminho, dono, dono)
    os.chmod(caminho, modo)


# cgroup


def ler_oom_kill(memory_events: Path) -> int:
    """Valor de `oom_kill` em `memory.events` (0 se a linha não existe)."""
    for linha in Path(memory_events).read_text(encoding="ascii").splitlines():
        partes = linha.split()
        if partes and partes[0] == "oom_kill":
            if len(partes) != 2:
                raise ValueError(f"linha de oom_kill estranha: {linha!r}")
            return int(partes[1])
    return 0


def _sem_memoria(cgroup) -> bool:
    if cgroup is None:
        return False
    try:
        return ler_oom_kill(cgroup / "memory.events") > 0
    except FileNotFoundError:
        # O jailer não chegou a criar o cgroup: o processo saiu e nada foi medido.
        return False


# Execução


class ExecucaoFirecracker:
    """O que `ExecutorFirecracker.executar` devolve: a saída e o encerramento."""

    def __init__(self, *, pasta: Path, cgroup, remover_cgroup) -> None:
        self.saida = pasta / "root" / "saida.img"
        self.encerramento = None
        self._pasta = pasta
        self._cgroup = cgroup
        self._remover_cgroup = remover_cgroup
        self._processo = None
        self._trava = threading.Lock()
        self._limpa = False

    def limpar(self) -> None:
        """Mata o processo, esvazia e remove o cgroup e apaga a jaula.

        O `cgroup.kill` vem antes da espera pelo processo: o SIGKILL chega a tudo o que
        está no cgroup, e a espera não começa com a máquina ainda de pé.

        Cada passo roda mesmo se um anterior falhou; no fim, sobe a falha (de
        preferência `MaquinaNaoMorreu`, com esta execução) e a próxima chamada tenta de
        novo. Depois de uma chamada sem falha, não faz nada.
        """
        with self._trava:
            if self._limpa:
                return
            erros = []
            for passo in (self._matar_cgroup, self._matar_processo,
                          self._remover_o_cgroup, self._apagar_jaula):
                try:
                    passo()
                except Exception as erro:
                    erros.append(erro)
            if erros:
                presa = [e for e in erros if isinstance(e, MaquinaNaoMorreu)]
                if presa:
                    presa[0].execucao = self
                    raise presa[0]
                raise erros[0]
            self._limpa = True

    def _matar_processo(self) -> None:
        if self._processo is not None:
            _matar_e_esperar(self._processo)

    def _matar_cgroup(self) -> None:
        if self._cgroup is None:
            return
        try:
            fd = os.open(self._cgroup / "cgroup.kill", os.O_WRONLY | _O_BINARY)
        except FileNotFoundError:
            return
        try:
            os.write(fd, b"1")
        finally:
            os.close(fd)

    def _esperar_cgroup_vazio(self) -> None:
        """Espera `populated 0` em `cgroup.events` depois do `cgroup.kill`, com prazo."""
        if self._cgroup is None:
            return
        eventos = self._cgroup / "cgroup.events"
        limite = time.monotonic() + _ESPERA_DO_CGROUP_S
        while True:
            try:
                linhas = eventos.read_text(encoding="ascii").splitlines()
            except FileNotFoundError:
                return   # o cgroup não existe (o jailer não chegou a criar)
            if "populated 0" in linhas:
                return
            if time.monotonic() >= limite:
                raise MaquinaNaoMorreu(
                    f"o cgroup da máquina virtual não esvaziou {_ESPERA_DO_CGROUP_S:g} s "
                    "depois do cgroup.kill", execucao=self)
            time.sleep(_PAUSA_DO_CGROUP_S)

    def _remover_o_cgroup(self) -> None:
        if self._cgroup is None:
            return
        limite = time.monotonic() + _ESPERA_DO_CGROUP_S
        while True:
            try:
                self._remover_cgroup(self._cgroup)
                return
            except FileNotFoundError:
                return
            except OSError as erro:
                if erro.errno != errno.EBUSY or time.monotonic() >= limite:
                    raise
            time.sleep(_PAUSA_DO_CGROUP_S)

    def _apagar_jaula(self) -> None:
        try:
            shutil.rmtree(self._pasta)
        except FileNotFoundError:
            pass


class ExecutorFirecracker:
    """Sobe cada documento numa máquina virtual Firecracker nova, pelo jailer.

    `versao`: pasta com `jailer`, `firecracker`, `vmlinux` e `raiz.ext4`, no mesmo
    sistema de arquivos de `base_jaulas` (por causa da ligação física). `raiz_cgroup`:
    a raiz do cgroup v2 (`/sys/fs/cgroup`), ou None para rodar sem cgroup por máquina.
    `lancar` e `remover_cgroup` existem para os testes.
    """

    def __init__(self, *, versao: Path, base_jaulas: Path, raiz_cgroup: Path | None,
                 lancar=subprocess.Popen, remover_cgroup=os.rmdir) -> None:
        self._versao = Path(versao)
        self._base_jaulas = Path(base_jaulas)
        self._raiz_cgroup = None if raiz_cgroup is None else Path(raiz_cgroup)
        self._lancar = lancar
        self._remover_cgroup = remover_cgroup

    def executar(self, *, entrada: bytes, vaga: int, lim: Limites) -> ExecucaoFirecracker:
        id_maquina = novo_id_de_maquina()
        pasta = self._base_jaulas / "firecracker" / id_maquina
        cgroup = None
        if self._raiz_cgroup is not None:
            cgroup = self._raiz_cgroup / CGROUP_PAI / id_maquina
        execucao = ExecucaoFirecracker(pasta=pasta, cgroup=cgroup,
                                       remover_cgroup=self._remover_cgroup)
        try:
            # O comando primeiro: argumento inválido não chega a criar a jaula.
            cmd = comando_do_jailer(id_maquina=id_maquina, vaga=vaga, lim=lim,
                                    versao=self._versao, base_jaulas=self._base_jaulas,
                                    com_cgroup=cgroup is not None)
            preparar_jaula(pasta / "root", self._versao, entrada, configuracao_da_maquina(lim),
                           uid_da_vaga(vaga, lim), lim)
            inicio = time.monotonic()
            execucao._processo = self._lancar(
                cmd, executable=UNSHARE, env={}, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
            como = supervisionar(execucao._processo, execucao.saida, lim, prazo_s=lim.tempo_s)
            ms_maquina = (time.monotonic() - inicio) * 1000.0
            # O processo lançado já morreu; o que mais houver no cgroup morre agora, antes
            # de o chamador ler a saída, para nada escrever em `saida.img` durante a leitura.
            execucao._matar_cgroup()
            execucao._esperar_cgroup_vazio()
            execucao.encerramento = Encerramento(como, _sem_memoria(cgroup), ms_maquina)
        except BaseException as erro:
            # Qualquer erro que sobe daqui leva a execução (`execucao`): se a limpeza de
            # dentro falhou, o chamador tenta de novo por ela e decide a quarentena.
            try:
                execucao.limpar()
            except Exception as erro_da_limpeza:
                if isinstance(erro, MaquinaNaoMorreu):
                    # A máquina presa é o sinal que o chamador precisa; a falha da
                    # limpeza, que ela mesma causou, vai junto como causa.
                    _levar_execucao(erro, execucao)
                    raise erro from erro_da_limpeza
                _levar_execucao(erro_da_limpeza, execucao)
                raise
            _levar_execucao(erro, execucao)
            raise
        return execucao


def _levar_execucao(erro: BaseException, execucao: ExecucaoFirecracker) -> None:
    try:
        erro.execucao = execucao
    except (AttributeError, TypeError):
        pass   # exceção que não aceita atributo: o chamador fica sem a nova tentativa
