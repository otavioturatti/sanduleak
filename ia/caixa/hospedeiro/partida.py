"""Partida do serviço da caixa: confere a versão, varre as sobras e só então abre a porta.

Uso (o `entrada.sh` do contêiner):
    python3 -B -s -m ia.caixa.hospedeiro.partida --versao /versao [--porta 8090]
        [--endereco IP] [--trabalho /run/caixa] [--sem-cgroup-por-maquina]
        [--so-sonda [--alvo IP:PORTA]...]

Ordem, e nada abre a porta antes do último passo:
  1. código de acesso (`ler_codigo`): exatamente uma de CAIXA_CODIGO e
     CAIXA_CODIGO_ARQUIVO;
  2. manifesto da versão em `--versao` (o nome da pasta é a versão: monte a versão em
     `/versoes/<versao>` e passe esse caminho), os três SHA-256 fixados no plano (pacote
     do Firecracker 1.18.0, binário e núcleo) e o SHA-256 de cada artefato, inclusive os
     perfis seccomp e AppArmor e a imagem do hospedeiro;
  3. confinamento do próprio processo: AppArmor `caixa-jailer (enforce)` e
     `Seccomp: 2`, lidos em /proc/self (o Docker aplicou mesmo os perfis?);
  4. pasta de trabalho de root, sem escrita para grupo e outros, e a trava exclusiva
     `<trabalho>/partida.lock` (`flock` sem esperar): uma segunda partida na mesma pasta
     é recusada, em vez de varrer as máquinas virtuais da primeira. A trava fica com o
     processo enquanto ele serve;
  5. cópia de firecracker, jailer, vmlinux e raiz.ext4 para `<trabalho>/versao`, donos
     root e modos 0555 e 0444, com o hash de cada cópia conferido de novo;
  6. varredura das sobras de execuções anteriores: jaulas em `<trabalho>/jaulas`,
     cgroups em `/sys/fs/cgroup/caixa` e processos com o usuário de uma vaga. Depois
     dela, todas as vagas estão limpas: é o que libera as vagas em quarentena;
  7. cgroup (sem `--sem-cgroup-por-maquina`): o serviço vai para `servico`, e a raiz e
     `caixa` ligam memory, cpu e pids;
  8. abridor com o `ExecutorFirecracker` e o servidor em `--endereco`:`--porta`.
Qualquer falha imprime uma linha `PARTIDA RECUSADA: <motivo>` no fluxo de erros e
devolve 2, sem abrir a porta. O motivo nunca leva o código de acesso.

Endereço de escuta: um IP literal, nunca o "qualquer endereço" (0.0.0.0, ::, nem o
IPv4 mapeado ::ffff:0.0.0.0), e porta de 1 a 65535; o padrão é 127.0.0.1:8090. No
contêiner, em rede em ponte, é o IP da interface do contêiner (fixado no `docker run`
com `--ip` numa rede com faixa própria), com a porta publicada só para a rede interna.
A máquina virtual de cada documento continua num espaço de rede vazio (`unshare --net`,
no executor).

Com SIGTERM (o `docker stop`), o servidor para de atender e a partida devolve 0.

Registro: uma linha JSON na saída padrão, `{"evento": "partida", "versao", "sobras",
"ms_partida"}`. Só biblioteca padrão e as peças da caixa.

Teste de saída (`--so-sonda`, o que o `publicar.sh` roda): sem código de acesso e sem
servidor, faz os passos 2 a 7 e roda a sonda (`Abridor.sondar`) numa máquina virtual nova,
com os alvos de `publicar.ALVOS_PADRAO` mais os `--alvo IP:PORTA` (IPv6 como
`[IP]:PORTA`; repetível; no máximo `ALVOS_MAX` ao todo, sem repetição). Imprime na saída
padrão uma linha `SONDA <nome> conseguiu=<sim|não> detalhe=<...>` por tentativa do
relatório e, por último, `SONDA RESULTADO: aprovada` (devolve 0) ou `SONDA RESULTADO:
reprovada <motivo>` (devolve 1), pelo `publicar.avaliar`. O que vem da máquina virtual é
impresso numa linha só, com os caracteres de controle trocados por espaço e cortado.
Uma falha antes da sonda é `PARTIDA RECUSADA` e devolve 2, como na partida.
"""

import argparse
import errno
import ipaddress
import os
import re
import shutil
import signal
import sys
import threading
import time
from pathlib import Path
from typing import NamedTuple

try:
    import fcntl
except ImportError:   # Windows, só nos testes locais
    fcntl = None
    import msvcrt

from ia.caixa.hospedeiro.abridor import ALVOS_MAX, Abridor, SemVaga, registrar_em_saida_padrao
from ia.caixa.hospedeiro.acesso import VARIAVEL, ler_codigo
from ia.caixa.hospedeiro.executor import ExecutorFirecracker
from ia.caixa.hospedeiro.manifesto import (
    Manifesto,
    carregar_manifesto,
    conferir_arquivos,
    conferir_fixadas,
    copiar_versao,
    preparar_pasta_de_trabalho,
    versao_publica,
)
from ia.caixa.hospedeiro.maquina import CGROUP_PAI, uid_da_vaga
from ia.caixa.hospedeiro.publicar import ALVOS_PADRAO, NOMES_DA_SONDA, avaliar
from ia.caixa.hospedeiro.servico import ENDERECO_PADRAO, criar_servidor
from ia.caixa.limites import LIMITES, Limites
from ia.caixa.recusas import Recusa

RAIZ_CGROUP = Path("/sys/fs/cgroup")
RAIZ_PROC = Path("/proc")
TRABALHO_PADRAO = "/run/caixa"
ARQUIVO_DA_TRAVA = "partida.lock"
PERFIL_APPARMOR = "caixa-jailer"
ROTULO_ESPERADO = f"{PERFIL_APPARMOR} (enforce)"
SECCOMP_FILTRO = "2"                      # /proc/self/status: 0 sem, 1 estrito, 2 por filtro
_TETO_DO_ROTULO = 4096
SERVICO = "servico"                       # cgroup do próprio serviço
CONTROLADORES = ("memory", "cpu", "pids")
LIGAR_CONTROLADORES = b"+memory +cpu +pids"

# Esperas da varredura (valores de operação, como os do executor).
_ESPERA_DO_CGROUP_S = 2.0
_ESPERA_DOS_PROCESSOS_S = 2.0
_PAUSA_S = 0.01

_ID = re.compile(r"[0-9a-f]{32}")
_PID = re.compile(r"[0-9]+")
_PORTA = re.compile(r"[0-9]{1,5}")
_TETO_DO_MOTIVO = 400
_TETO_DO_NOME = 64
_TETO_DO_DETALHE = 120
_O_BINARY = getattr(os, "O_BINARY", 0)
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


class PartidaRecusada(Exception):
    """A partida não pode seguir. A mensagem é o motivo, já com a etapa."""


class SobraPresa(RuntimeError):
    """Uma sobra de execução anterior não pôde ser varrida: a partida não segue."""


class SemConfinamento(RuntimeError):
    """O processo não roda com o perfil AppArmor `caixa-jailer` em modo enforce e com
    seccomp por filtro: a partida não segue."""


class PartidaEmCurso(RuntimeError):
    """Outra partida segura a trava da pasta de trabalho: varrer agora mataria as
    máquinas virtuais dela."""


# Confinamento


def _ler_pequeno(caminho: Path) -> str:
    with open(caminho, "rb") as arquivo:
        return arquivo.read(_TETO_DO_ROTULO).decode("utf-8", errors="replace")


def _rotulo_apparmor(eu: Path) -> str:
    """O rótulo AppArmor do processo. Com empilhamento de LSM, `attr/apparmor/current` é o
    do AppArmor (e prevalece); sem ele, `attr/current`."""
    for caminho in (eu / "attr" / "apparmor" / "current", eu / "attr" / "current"):
        try:
            return _ler_pequeno(caminho).rstrip("\n\0")
        except FileNotFoundError:
            continue
    raise SemConfinamento("AppArmor: o rótulo do processo não pode ser lido")


def _modo_seccomp(eu: Path) -> str | None:
    for linha in _ler_pequeno(eu / "status").splitlines():
        chave, _, valor = linha.partition(":")
        if chave == "Seccomp":
            return valor.strip()
    return None


def conferir_confinamento(raiz_proc: Path | None = None) -> None:
    """Exige que o próprio processo rode com o AppArmor `caixa-jailer (enforce)` e com
    seccomp por filtro (`Seccomp: 2`), lidos de `<raiz_proc>/self` (padrão: /proc).

    A partida confere os hashes dos perfis, mas só aqui sabe se o Docker os aplicou.
    Levanta `SemConfinamento`.
    """
    eu = (RAIZ_PROC if raiz_proc is None else Path(raiz_proc)) / "self"
    try:
        rotulo = _rotulo_apparmor(eu)
    except OSError as erro:
        raise SemConfinamento(f"AppArmor: o rótulo do processo não pode ser lido "
                              f"({erro.strerror or type(erro).__name__})") from None
    if rotulo != ROTULO_ESPERADO:
        raise SemConfinamento(f"AppArmor: o processo roda como {rotulo[:80]!r}, e não como "
                              f"{ROTULO_ESPERADO!r}")
    try:
        modo = _modo_seccomp(eu)
    except OSError as erro:
        raise SemConfinamento(f"seccomp: o estado do processo não pode ser lido "
                              f"({erro.strerror or type(erro).__name__})") from None
    if modo != SECCOMP_FILTRO:
        raise SemConfinamento(f"seccomp: modo {modo!r}, e não {SECCOMP_FILTRO!r} (por filtro)")


# Trava da partida


def travar_partida(trabalho: Path) -> int:
    """Pega, sem esperar, a trava exclusiva `<trabalho>/partida.lock` e devolve o descritor.

    Com a trava em outra partida, levanta `PartidaEmCurso`: uma segunda partida na mesma
    pasta de trabalho não varre (nem mata) as máquinas virtuais da primeira. A trava vale
    enquanto o descritor estiver aberto (`soltar_trava`, ou o fim do processo).
    """
    caminho = Path(trabalho) / ARQUIVO_DA_TRAVA
    fd = os.open(caminho, os.O_RDWR | os.O_CREAT | _O_NOFOLLOW | _O_BINARY, 0o600)
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except OSError:
        os.close(fd)
        raise PartidaEmCurso(f"outra partida segura a trava {caminho}") from None
    return fd


def soltar_trava(fd: int | None) -> None:
    """Solta a trava de `travar_partida` (nada, com None)."""
    if fd is None:
        return
    try:
        if fcntl is None:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    except OSError:
        pass
    finally:
        os.close(fd)


# Varredura de sobras


def _jaulas(base: Path) -> dict:
    """{id: pasta} das jaulas em `base` (`<base_jaulas>/firecracker`)."""
    if not os.path.lexists(base):
        return {}
    if os.path.islink(base) or not base.is_dir():
        raise SobraPresa(f"{base} não é uma pasta")
    achadas = {}
    for nome in sorted(os.listdir(base)):
        if _ID.fullmatch(nome) is None:
            raise SobraPresa(f"sobra com nome inesperado em {base}: {nome[:80]!r}")
        achadas[nome] = base / nome
    return achadas


def _cgroups(pai: Path | None) -> dict:
    """{id: pasta} dos cgroups de máquina virtual debaixo de `caixa`."""
    if pai is None or not pai.is_dir():
        return {}
    achados = {}
    with os.scandir(pai) as entradas:
        entradas = sorted(entradas, key=lambda e: e.name)
    for entrada in entradas:
        if not entrada.is_dir(follow_symlinks=False):
            continue   # arquivos de controle do próprio cgroup `caixa`
        if _ID.fullmatch(entrada.name) is None:
            raise SobraPresa(f"sobra com nome inesperado em {pai}: {entrada.name[:80]!r}")
        achados[entrada.name] = pai / entrada.name
    return achados


def _matar_cgroup(pasta: Path) -> None:
    """Escreve `1` em `cgroup.kill` (sem criar o arquivo; se não existe, segue)."""
    try:
        fd = os.open(pasta / "cgroup.kill", os.O_WRONLY | _O_BINARY)
    except FileNotFoundError:
        return
    try:
        os.write(fd, b"1")
    finally:
        os.close(fd)


def _remover_cgroup(pasta: Path, remover) -> None:
    """Remove o cgroup, esperando o `EBUSY` passar por até `_ESPERA_DO_CGROUP_S`."""
    limite = time.monotonic() + _ESPERA_DO_CGROUP_S
    while True:
        try:
            remover(pasta)
            return
        except FileNotFoundError:
            return
        except OSError as erro:
            if erro.errno != errno.EBUSY or time.monotonic() >= limite:
                raise SobraPresa(f"o cgroup {pasta.name} não saiu ({erro.strerror or erro})") from erro
        time.sleep(_PAUSA_S)


def _apagar_jaula(pasta: Path) -> None:
    """Apaga a jaula sem seguir ligação simbólica (uma ligação é só desfeita)."""
    if os.path.islink(pasta) or not pasta.is_dir():
        try:
            os.unlink(pasta)
        except FileNotFoundError:
            pass
        return
    shutil.rmtree(pasta)


def _uids_do_status(texto: str) -> tuple:
    """(estado, conjunto de uids) da linha `State:` e da linha `Uid:` de /proc/<pid>/status."""
    estado = None
    uids = None
    for linha in texto.splitlines():
        if linha.startswith("State:"):
            partes = linha.split()
            estado = partes[1] if len(partes) > 1 else ""
        elif linha.startswith("Uid:"):
            partes = linha.split()[1:]
            if len(partes) != 4 or not all(_PID.fullmatch(p) for p in partes):
                raise SobraPresa(f"linha Uid estranha: {linha[:80]!r}")
            uids = {int(p) for p in partes}
    if uids is None:
        raise SobraPresa("status de processo sem a linha Uid")
    return estado, uids


def _processos_das_vagas(raiz_proc: Path, uids: frozenset) -> list:
    """Pids vivos (zumbis não contam) com algum uid (real, efetivo, guardado ou de
    arquivos) de uma vaga."""
    achados = []
    for nome in os.listdir(raiz_proc):
        if _PID.fullmatch(nome) is None:
            continue
        try:
            texto = (raiz_proc / nome / "status").read_text(encoding="utf-8", errors="replace")
        except (FileNotFoundError, ProcessLookupError, NotADirectoryError):
            continue   # o processo saiu entre a lista e a leitura
        estado, dele = _uids_do_status(texto)
        if estado == "Z":
            continue   # zumbi: já morreu, só espera o pai
        if dele & uids:
            achados.append(int(nome))
    return sorted(achados)


def _matar_processo(pid: int) -> None:
    os.kill(pid, getattr(signal, "SIGKILL", 9))


def _matar_processos_das_vagas(raiz_proc: Path, uids: frozenset, matar) -> None:
    """Mata todo processo com o usuário de uma vaga e espera que sumam, com prazo."""
    if not raiz_proc.is_dir():
        raise SobraPresa(f"{raiz_proc} não existe: os processos das vagas não podem ser conferidos")
    if not uids:
        return
    limite = time.monotonic() + _ESPERA_DOS_PROCESSOS_S
    while True:
        vivos = _processos_das_vagas(raiz_proc, uids)
        if not vivos:
            return
        if time.monotonic() >= limite:
            raise SobraPresa(f"{len(vivos)} processo(s) com o usuário de uma vaga não morreram "
                             f"em {_ESPERA_DOS_PROCESSOS_S:g} s")
        for pid in vivos:
            try:
                matar(pid)
            except ProcessLookupError:
                pass
        time.sleep(_PAUSA_S)


def varrer_sobras(base_jaulas: Path, raiz_cgroup: Path | None, remover_cgroup=os.rmdir, *,
                  raiz_proc: Path | None = None, uids=(), matar=None) -> list[str]:
    """Varre as sobras de execuções anteriores e devolve os ids varridos, em ordem.

    Os ids são os das jaulas em `base_jaulas/firecracker/<id>` e os dos cgroups em
    `raiz_cgroup/caixa/<id>` (um cgroup pode ficar sem jaula, quando a vaga foi para a
    quarentena). Passos, todos tentados mesmo se um falha:
      1. `1` em `cgroup.kill` de cada cgroup;
      2. com `raiz_proc`, mata (`matar`, SIGKILL por padrão) todo processo com um uid
         de `uids` e espera que sumam;
      3. remove cada cgroup (`remover_cgroup`, esperando o EBUSY passar);
      4. apaga cada jaula, sem seguir ligação simbólica.
    Nome que não é um id de máquina, processo que não morre ou cgroup que não sai
    levantam `SobraPresa` no fim: depois de uma varredura sem erro, nenhuma vaga tem
    processo, jaula ou cgroup.
    """
    base = Path(base_jaulas) / "firecracker"
    pai = None if raiz_cgroup is None else Path(raiz_cgroup) / CGROUP_PAI
    jaulas = _jaulas(base)
    cgroups = _cgroups(pai)
    matar = _matar_processo if matar is None else matar
    erros = []

    def tentar(passo, *args):
        try:
            passo(*args)
        except Exception as erro:
            erros.append(erro)

    for pasta in cgroups.values():
        tentar(_matar_cgroup, pasta)
    if raiz_proc is not None:
        tentar(_matar_processos_das_vagas, Path(raiz_proc), frozenset(uids), matar)
    for pasta in cgroups.values():
        tentar(_remover_cgroup, pasta, remover_cgroup)
    for pasta in jaulas.values():
        tentar(_apagar_jaula, pasta)
    if erros:
        raise erros[0]
    return sorted(set(jaulas) | set(cgroups))


# cgroup


def _escrever(arquivo: Path, dados: bytes) -> None:
    fd = os.open(arquivo, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | _O_BINARY, 0o644)
    try:
        os.write(fd, dados)
    finally:
        os.close(fd)


def _ligar_controladores(pasta: Path) -> None:
    """Liga memory, cpu e pids em `cgroup.subtree_control` e confere lendo de volta."""
    arquivo = pasta / "cgroup.subtree_control"
    _escrever(arquivo, LIGAR_CONTROLADORES)
    ligados = {nome.lstrip("+") for nome in arquivo.read_text(encoding="ascii").split()}
    faltam = [nome for nome in CONTROLADORES if nome not in ligados]
    if faltam:
        raise ValueError(f"controladores que não ligaram em {pasta.name or pasta}: {faltam}")


def preparar_cgroup(raiz: Path, pids: list[int]) -> None:
    """Prepara o cgroup v2 da caixa em `raiz`.

    Confere que `raiz` oferece memory, cpu e pids; cria `servico` e move para ele os
    `pids` (um por escrita, como o cgroup pede); liga `+memory +cpu +pids` na raiz;
    cria `caixa` e liga os mesmos nele, onde o jailer põe cada máquina virtual.
    """
    raiz = Path(raiz)
    for pid in pids:
        if isinstance(pid, bool) or not isinstance(pid, int):
            raise TypeError("cada pid precisa ser um inteiro")
        if pid < 1:
            raise ValueError(f"pid inválido: {pid}")
    disponiveis = (raiz / "cgroup.controllers").read_text(encoding="ascii").split()
    faltam = [nome for nome in CONTROLADORES if nome not in disponiveis]
    if faltam:
        raise ValueError(f"controlador indisponível no cgroup: {faltam}")
    servico = raiz / SERVICO
    servico.mkdir(exist_ok=True)
    fd = os.open(servico / "cgroup.procs", os.O_WRONLY | os.O_CREAT | os.O_TRUNC | _O_BINARY, 0o644)
    try:
        for pid in pids:
            try:
                os.write(fd, b"%d\n" % pid)
            except ProcessLookupError:
                pass   # o processo saiu: não há o que mover
    finally:
        os.close(fd)
    _ligar_controladores(raiz)
    caixa = raiz / CGROUP_PAI
    caixa.mkdir(exist_ok=True)
    _ligar_controladores(caixa)


def _pids_da_raiz(raiz: Path) -> list:
    texto = (raiz / "cgroup.procs").read_text(encoding="ascii")
    return [int(p) for p in texto.split()]


def _preparar_cgroup_do_servico(raiz: Path) -> None:
    preparar_cgroup(raiz, _pids_da_raiz(raiz))


# Preparação


def _descrever(erro: BaseException) -> str:
    texto = str(erro)
    return texto if texto else type(erro).__name__


def _etapa(nome: str, funcao, *args, **kwargs):
    """Roda uma etapa; qualquer erro vira `PartidaRecusada` com o nome da etapa."""
    try:
        return funcao(*args, **kwargs)
    except PartidaRecusada:
        raise
    except Exception as erro:
        raise PartidaRecusada(f"{nome}: {_descrever(erro)}") from erro


def _absoluto(caminho, opcao: str) -> Path:
    caminho = Path(caminho)
    if not (caminho.is_absolute() or caminho.as_posix().startswith("/")):
        raise PartidaRecusada(f"argumentos: {opcao} precisa ser um caminho absoluto")
    return caminho


def _conferir_versao(origem: Path) -> Manifesto:
    m = carregar_manifesto(origem)
    conferir_fixadas(m)
    conferir_arquivos(m, origem)
    return m


class Preparada(NamedTuple):
    """O que `preparar` devolve. `trava` é o descritor da trava da partida: fica aberto
    enquanto o serviço roda e é solto com `soltar_trava`."""
    manifesto: Manifesto
    executor: object
    varridas: list
    trava: int


def preparar(versao: Path, trabalho: Path, *, com_cgroup: bool,
             criar_executor=ExecutorFirecracker, lim: Limites = LIMITES,
             confinamento=None) -> Preparada:
    """Do manifesto ao executor: confere a versão, exige o confinamento, pega a trava da
    pasta de trabalho, copia a versão, varre as sobras, prepara o cgroup e cria o
    executor.

    `confinamento` é a função que exige o confinamento do processo (padrão:
    `conferir_confinamento`). Levanta `PartidaRecusada` com a etapa e o motivo; numa
    recusa depois da trava, ela é solta. Serve também a quem precisa da mesma preparação
    sem o servidor (a sonda e o gerador de quadros de teste).
    """
    origem = _absoluto(versao, "--versao")
    trabalho = _absoluto(trabalho, "--trabalho")
    raiz_cgroup = RAIZ_CGROUP if com_cgroup else None
    copia = trabalho / "versao"
    jaulas = trabalho / "jaulas"
    m = _etapa("manifesto", _conferir_versao, origem)
    # Antes de tocar em qualquer coisa: o Docker aplicou mesmo os perfis da versão?
    _etapa("confinamento", conferir_confinamento if confinamento is None else confinamento)
    _etapa("pasta de trabalho", preparar_pasta_de_trabalho, trabalho)
    trava = _etapa("trava da partida", travar_partida, trabalho)
    try:
        _etapa("cópia da versão", copiar_versao, m, origem, copia)
        uids = tuple(uid_da_vaga(vaga, lim) for vaga in range(lim.simultaneos))
        varridas = _etapa("varredura de sobras", varrer_sobras, jaulas, raiz_cgroup,
                          raiz_proc=RAIZ_PROC, uids=uids)
        if raiz_cgroup is not None:
            _etapa("cgroup", _preparar_cgroup_do_servico, raiz_cgroup)
        executor = _etapa("executor", criar_executor, versao=copia, base_jaulas=jaulas,
                          raiz_cgroup=raiz_cgroup)
    except BaseException:
        soltar_trava(trava)
        raise
    return Preparada(m, executor, varridas, trava)


# Argumentos


class _Analisador(argparse.ArgumentParser):
    def error(self, message):
        raise PartidaRecusada(f"argumentos: {message}")


def _porta(texto: str) -> int:
    if _PORTA.fullmatch(texto) is None or not 1 <= int(texto) <= 65535:
        raise argparse.ArgumentTypeError("a porta vai de 1 a 65535 (a porta 0 é recusada)")
    return int(texto)


def _endereco(texto: str) -> str:
    """Um IP literal que não seja o "qualquer endereço" (em nenhuma grafia)."""
    erro = argparse.ArgumentTypeError(
        "o endereço de escuta é um IP literal, nunca o 'qualquer endereço' (0.0.0.0, ::)")
    if not texto or texto != texto.strip():
        raise erro
    try:
        ip = ipaddress.ip_address(texto)
    except ValueError:
        raise erro from None
    mapeado = getattr(ip, "ipv4_mapped", None)
    if ip.is_unspecified or (mapeado is not None and mapeado.is_unspecified):
        raise erro
    return texto


def _alvo(texto: str) -> tuple:
    """`IP:PORTA` (IPv6 entre colchetes, `[IP]:PORTA`), com IP literal e porta de 1 a 65535."""
    erro = argparse.ArgumentTypeError(
        "o alvo é IP:PORTA (IPv6 entre colchetes, [IP]:PORTA), com porta de 1 a 65535")
    if not texto or texto != texto.strip():
        raise erro
    entre_colchetes = texto.startswith("[")
    if entre_colchetes:
        ip, fechou, resto = texto[1:].partition("]")
        if not fechou or not resto.startswith(":"):
            raise erro
        porta = resto[1:]
    else:
        ip, _, porta = texto.rpartition(":")
    if _PORTA.fullmatch(porta) is None or not 1 <= int(porta) <= 65535:
        raise erro
    try:
        endereco = ipaddress.ip_address(ip)
    except ValueError:
        raise erro from None
    if entre_colchetes != (endereco.version == 6):
        raise erro
    return (str(endereco), int(porta))


def _alvos_da_sonda(extras) -> list:
    """`ALVOS_PADRAO` e depois os `--alvo`, sem repetir, no máximo `ALVOS_MAX`."""
    alvos = []
    for alvo in list(ALVOS_PADRAO) + list(extras or []):
        if alvo not in alvos:
            alvos.append(alvo)
    if len(alvos) > ALVOS_MAX:
        raise PartidaRecusada(f"argumentos: a sonda leva no máximo {ALVOS_MAX} alvos, contando "
                              f"os {len(ALVOS_PADRAO)} padrão")
    return alvos


def _ler_argumentos(argv):
    analisador = _Analisador(prog="ia.caixa.hospedeiro.partida", allow_abbrev=False,
                             description="Partida do serviço da caixa.")
    analisador.add_argument("--versao", required=True,
                            help="pasta da versão (/opt/caixa/versoes/<versao>, montada só de leitura)")
    analisador.add_argument("--porta", type=_porta, default=ENDERECO_PADRAO[1])
    analisador.add_argument("--endereco", type=_endereco, default=ENDERECO_PADRAO[0],
                            help="IP de escuta (no contêiner, o IP da interface dele)")
    analisador.add_argument("--trabalho", default=TRABALHO_PADRAO)
    analisador.add_argument("--sem-cgroup-por-maquina", action="store_true")
    analisador.add_argument("--so-sonda", action="store_true",
                            help="só o teste de saída, sem código de acesso e sem servidor")
    analisador.add_argument("--alvo", type=_alvo, action="append", default=None,
                            help="alvo a mais da sonda, IP:PORTA ([IP]:PORTA no IPv6); repetível")
    args = analisador.parse_args(list(argv))
    if args.alvo and not args.so_sonda:
        raise PartidaRecusada("argumentos: --alvo só vale com --so-sonda")
    args.alvos = _alvos_da_sonda(args.alvo) if args.so_sonda else []
    return args


# Principal


def _ms(inicio: float) -> int:
    return int(round((time.monotonic() - inicio) * 1000.0))


def _imprimir_recusa(motivo: str, segredos) -> None:
    """Uma linha no fluxo de erros, sem o código de acesso nem quebra de linha."""
    for segredo in segredos:
        if segredo:
            motivo = motivo.replace(segredo, "<código de acesso>")
    motivo = " ".join(motivo.split())[:_TETO_DO_MOTIVO]
    print(f"PARTIDA RECUSADA: {motivo}", file=sys.stderr, flush=True)


def _segredos(ambiente, codigo) -> list:
    """Textos que nunca saem numa mensagem: o código lido e o valor cru da variável."""
    segredos = []
    if codigo:
        segredos.append(codigo.decode("ascii"))
    try:
        cru = ambiente.get(VARIAVEL)
    except Exception:
        cru = None
    if isinstance(cru, str) and len(cru) >= 8:
        segredos.append(cru)
    return segredos


def _criar_servidor(abridor: Abridor, codigo: bytes, m: Manifesto, endereco: tuple):
    return criar_servidor(abridor, codigo, versao_publica(m, abridor.limites), endereco)


def _servir(servidor) -> None:
    """Atende até `shutdown`; com SIGTERM (na linha principal), para e volta."""
    na_principal = threading.current_thread() is threading.main_thread()
    anterior = None
    if na_principal:
        def parar(numero, quadro):
            # `shutdown` espera o laço parar: chamado daqui, travaria o próprio laço.
            threading.Thread(target=servidor.shutdown, daemon=True).start()

        anterior = signal.signal(signal.SIGTERM, parar)
        if anterior is None:
            anterior = signal.SIG_DFL
    try:
        servidor.serve_forever()
    finally:
        if na_principal:
            signal.signal(signal.SIGTERM, anterior)
        servidor.server_close()


# Teste de saída (--so-sonda)


def _uma_linha(valor, teto: int) -> str:
    """Texto vindo da máquina virtual, numa linha só: controles viram espaço, e corta. O que
    não é texto aparece só pelo tipo (nada de `repr` de uma estrutura que veio de fora)."""
    texto = valor if isinstance(valor, str) else f"<{type(valor).__name__}>"
    limpo = "".join(c if c.isprintable() else " " for c in texto)
    return " ".join(limpo.split())[:teto]


def _tentativas_para_imprimir(relatorio) -> list:
    """(nome, sim|não|?, detalhe) de cada tentativa do relatório, sem confiar na forma."""
    if not isinstance(relatorio, dict) or not isinstance(relatorio.get("tentativas"), list):
        return []
    linhas = []
    for item in relatorio["tentativas"]:
        if not isinstance(item, dict):
            continue
        nome = item.get("nome")
        nome = nome if isinstance(nome, str) and nome in NOMES_DA_SONDA else "?"
        conseguiu = item.get("conseguiu")
        marca = "sim" if conseguiu is True else "não" if conseguiu is False else "?"
        linhas.append((nome, marca, _uma_linha(item.get("detalhe"), _TETO_DO_DETALHE)))
    return linhas


def _rodar_a_sonda(abridor: Abridor, alvos: list) -> tuple:
    """(relatório, None), ou (None, motivo) quando não veio relatório."""
    try:
        return abridor.sondar(alvos), None
    except Recusa as recusa:
        return None, f"sem relatório ({recusa.motivo})"
    except SemVaga:
        return None, "sem relatório (sem vaga)"
    except Exception as erro:
        return None, f"sem relatório (erro inesperado: {type(erro).__name__})"


def _relatar_a_sonda(relatorio, falha) -> int:
    for nome, marca, detalhe in _tentativas_para_imprimir(relatorio):
        print(f"SONDA {nome} conseguiu={marca} detalhe={detalhe}", flush=True)
    aprovada, motivo = (False, falha) if falha is not None else avaliar(relatorio)
    if aprovada:
        print("SONDA RESULTADO: aprovada", flush=True)
        return 0
    print(f"SONDA RESULTADO: reprovada {_uma_linha(motivo, _TETO_DO_MOTIVO)}", flush=True)
    return 1


def _principal_da_sonda(args, ambiente, criar_executor, confinamento) -> int:
    """`--so-sonda`: a preparação da partida, sem código de acesso e sem servidor, e o teste
    de saída numa máquina virtual nova. A trava da partida fica até o fim da sonda."""
    preparada = None
    try:
        try:
            preparada = preparar(args.versao, args.trabalho,
                                 com_cgroup=not args.sem_cgroup_por_maquina,
                                 criar_executor=criar_executor, confinamento=confinamento)
            abridor = _etapa("abridor", Abridor, preparada.executor, LIMITES)
        except PartidaRecusada as recusa:
            _imprimir_recusa(str(recusa), _segredos(ambiente, None))
            return 2
        relatorio, falha = _rodar_a_sonda(abridor, args.alvos)
    finally:
        if preparada is not None:
            soltar_trava(preparada.trava)
    return _relatar_a_sonda(relatorio, falha)


def principal(argv: list[str], ambiente=os.environ, criar_executor=ExecutorFirecracker,
              confinamento=None) -> int:
    """A partida (ver o começo do módulo). `confinamento`: a função que exige o
    confinamento do processo (padrão: `conferir_confinamento`). Com `--so-sonda`, só o
    teste de saída."""
    inicio = time.monotonic()
    codigo = None
    preparada = None
    servidor = None
    try:
        args = _ler_argumentos(argv)
        if args.so_sonda:
            return _principal_da_sonda(args, ambiente, criar_executor, confinamento)
        codigo = _etapa("código de acesso", ler_codigo, ambiente)
        preparada = preparar(args.versao, args.trabalho,
                             com_cgroup=not args.sem_cgroup_por_maquina,
                             criar_executor=criar_executor, confinamento=confinamento)
        abridor = _etapa("abridor", Abridor, preparada.executor, LIMITES)
        servidor = _etapa("servidor", _criar_servidor, abridor, codigo,
                          preparada.manifesto, (args.endereco, args.porta))
    except PartidaRecusada as recusa:
        _imprimir_recusa(str(recusa), _segredos(ambiente, codigo))
        return 2
    except Exception as erro:   # rede de segurança: nada de traceback, e a porta fechada
        _imprimir_recusa(f"erro inesperado: {_descrever(erro)}", _segredos(ambiente, codigo))
        return 2
    finally:
        # Sem servidor (recusa ou interrupção depois de `preparar`), a trava sai já.
        if servidor is None and preparada is not None:
            soltar_trava(preparada.trava)
    try:
        try:
            registrar_em_saida_padrao({"evento": "partida", "versao": preparada.manifesto.versao,
                                       "sobras": len(preparada.varridas),
                                       "ms_partida": _ms(inicio)})
        except Exception:
            pass   # um registro que falha não impede o serviço
        _servir(servidor)
    finally:
        soltar_trava(preparada.trava)
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
