"""Manifesto de uma versão da caixa: carga, conferência de hashes e cópia.

Uma versão é a pasta `/opt/caixa/versoes/<versao>/` com os artefatos e o
`manifesto.json`. A versão é `sha256(manifesto.json)[:16]` e dá nome à pasta: o
manifesto fica fixado pelo nome da pasta, e cada artefato pelo SHA-256 no manifesto.

Artefatos (`ARTEFATOS`), cada um com o nome de arquivo fixo de `NOMES_DOS_ARQUIVOS`:
    firecracker  o Firecracker 1.18.0, do pacote fixado
    jailer       o jailer do mesmo pacote
    nucleo       vmlinux (6.1.188, o núcleo fixado)
    raiz         raiz.ext4, a raiz só de leitura da máquina virtual
    hospedeiro   hospedeiro.tar, a imagem do contêiner do serviço
    seccomp      seccomp-caixa.json, o perfil seccomp do contêiner
    apparmor     apparmor-caixa, o perfil AppArmor `caixa-jailer` do contêiner
Os perfis do contêiner são artefatos da versão como os outros: um hash que não bate
impede a partida.

Formato do manifesto (`serializar_manifesto`): JSON com `sort_keys=True`,
`ensure_ascii=False`, `indent=1` e quebra de linha no fim. Chaves: `versao_do_manifesto`
(1), `criado_utc` (AAAA-MM-DDTHH:MM:SSZ), `pacote_firecracker_sha256` e um objeto por
artefato com `arquivo` e `sha256`; `raiz` leva também `dentro_sha256`, `init_sha256`,
`poppler` e `python`; `hospedeiro` leva `imagem` (o id do Docker, `sha256:...`).
`carregar_manifesto` aceita só essa forma exata: nada de chave repetida, NaN, chave
fora da lista ou `arquivo` diferente do nome fixo (então nenhum caminho sai da pasta).

`FIXADAS` são os quatro SHA-256 fixados: os três do plano (pacote, binário do Firecracker
e núcleo) e o jailer medido; `conferir_fixadas` recusa um manifesto que não os tenha.

Os arquivos são lidos sem seguir ligação simbólica e só se forem arquivos comuns (um
FIFO não trava a leitura). Só biblioteca padrão e as peças da caixa.
"""

import hashlib
import json
import os
import re
import stat
from dataclasses import asdict, dataclass
from pathlib import Path

from ia.caixa.hospedeiro.envelope import VERSAO_ENVELOPE
from ia.caixa.hospedeiro.servico import ISOLAMENTO
from ia.caixa.limites import Limites
from ia.comum.pontos import MAGICA

ARTEFATOS = ("firecracker", "jailer", "nucleo", "raiz", "hospedeiro", "seccomp", "apparmor")

NOMES_DOS_ARQUIVOS = {
    "firecracker": "firecracker",
    "jailer": "jailer",
    "nucleo": "vmlinux",
    "raiz": "raiz.ext4",
    "hospedeiro": "hospedeiro.tar",
    "seccomp": "seccomp-caixa.json",
    "apparmor": "apparmor-caixa",
}

# O que vai para a pasta de trabalho, com o modo de cada arquivo (donos root). Os nomes
# na cópia são os de NOMES_DOS_ARQUIVOS, os mesmos que o executor usa.
MODOS_DA_COPIA = {"firecracker": 0o555, "jailer": 0o555, "nucleo": 0o444, "raiz": 0o444}
MODO_DA_PASTA = 0o755

# Os SHA-256 fixados: os três do plano (o pacote firecracker-v1.18.0-x86_64.tgz, o binário
# firecracker de dentro dele e o núcleo vmlinux-6.1.188) e o jailer do mesmo pacote,
# medido na Tarefa 1 (registro V-20261123-03, extraído do pacote conferido). Os mesmos
# de ia/caixa/montagem/versoes_fixadas.json (um teste prende os dois).
FIXADAS = {
    "pacote_firecracker": "1ac8eec866dd5eea14efecf6323e22b23eea24054545338a5b34bc5bca6623cd",
    "firecracker": "b33f46cd6d88834cf6a4f8d184f08f219809c636236bffd286d233a60602a2ba",
    "nucleo": "c7f899cbd24b856bca2a6db1736a48f90b4fe1f75cd3f53e775f36d8e8b00a40",
    "jailer": "ddadbaa15b5c942271a83b7040ca7259c8ccf92a9e08d44cce0b86fa407ba460",
}

ARQUIVO_DO_MANIFESTO = "manifesto.json"
VERSAO_DO_FORMATO = 1
TETO_DO_MANIFESTO = 64 * 1024
FORMATO = MAGICA.decode("ascii")
PEDACO = 1024 * 1024

_HEX64 = re.compile(r"[0-9a-f]{64}")
_IMAGEM = re.compile(r"sha256:[0-9a-f]{64}")
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_ROTULO = re.compile(r"[A-Za-z0-9._+~:-]{1,64}")

# Campos a mais de alguns artefatos, com o formato de cada um.
_EXTRAS = {
    "raiz": {"dentro_sha256": _HEX64, "init_sha256": _HEX64, "poppler": _ROTULO,
             "python": _ROTULO},
    "hospedeiro": {"imagem": _IMAGEM},
}
_CHAVES = frozenset({"versao_do_manifesto", "criado_utc", "pacote_firecracker_sha256",
                     *ARTEFATOS})

_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_O_BINARY = getattr(os, "O_BINARY", 0)


class ManifestoInvalido(Exception):
    """O manifesto, ou um artefato da versão, não confere. A mensagem diz qual."""


@dataclass(frozen=True)
class Artefato:
    arquivo: str
    sha256: str


@dataclass(frozen=True)
class Manifesto:
    versao: str
    artefatos: dict[str, Artefato]
    bruto: dict


def serializar_manifesto(dados: dict) -> bytes:
    """Os bytes do `manifesto.json`, na única forma que `carregar_manifesto` aceita."""
    texto = json.dumps(dados, sort_keys=True, ensure_ascii=False, indent=1, allow_nan=False)
    return (texto + "\n").encode("utf-8")


def versao_de(bruto: bytes) -> str:
    """A versão de um manifesto: os 16 primeiros hexadecimais do SHA-256 dos bytes."""
    return hashlib.sha256(bruto).hexdigest()[:16]


# Leitura de arquivos


def _porque(erro: OSError) -> str:
    return erro.strerror or type(erro).__name__


def _abrir_comum(caminho) -> int:
    """Descritor de leitura de um arquivo comum, sem seguir ligação simbólica."""
    fd = os.open(caminho, os.O_RDONLY | _O_NOFOLLOW | _O_NONBLOCK | _O_BINARY)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ManifestoInvalido(f"{Path(caminho).name} não é um arquivo comum")
    except BaseException:
        os.close(fd)
        raise
    return fd


def sha256_do_arquivo(caminho) -> str:
    """SHA-256 de um arquivo comum, lido em pedaços, sem seguir ligação simbólica."""
    fd = _abrir_comum(caminho)
    try:
        resumo = hashlib.sha256()
        while True:
            pedaco = os.read(fd, PEDACO)
            if not pedaco:
                return resumo.hexdigest()
            resumo.update(pedaco)
    finally:
        os.close(fd)


def _ler_manifesto(caminho: Path) -> bytes:
    try:
        fd = _abrir_comum(caminho)
        try:
            partes = []
            total = 0
            while total <= TETO_DO_MANIFESTO:
                pedaco = os.read(fd, TETO_DO_MANIFESTO + 1 - total)
                if not pedaco:
                    break
                partes.append(pedaco)
                total += len(pedaco)
        finally:
            os.close(fd)
    except OSError as erro:
        raise ManifestoInvalido(f"{ARQUIVO_DO_MANIFESTO} não pode ser lido ({_porque(erro)})") from None
    if total > TETO_DO_MANIFESTO:
        raise ManifestoInvalido(f"{ARQUIVO_DO_MANIFESTO} grande demais (mais de {TETO_DO_MANIFESTO} bytes)")
    return b"".join(partes)


# Carga


def _sem_repeticao(pares) -> dict:
    dados = {}
    for chave, valor in pares:
        if chave in dados:
            raise ManifestoInvalido(f"chave repetida no manifesto: {chave}")
        dados[chave] = valor
    return dados


def _sem_constante(nome):
    raise ManifestoInvalido(f"valor não permitido no manifesto: {nome}")


def _interpretar(bruto: bytes) -> dict:
    try:
        dados = json.loads(bruto.decode("utf-8"), object_pairs_hook=_sem_repeticao,
                           parse_constant=_sem_constante)
    except ManifestoInvalido:
        raise
    except (ValueError, RecursionError):   # inclui UnicodeDecodeError e JSONDecodeError
        raise ManifestoInvalido(f"{ARQUIVO_DO_MANIFESTO} não é JSON válido em UTF-8") from None
    if not isinstance(dados, dict):
        raise ManifestoInvalido("o manifesto precisa ser um objeto JSON")
    try:
        canonico = serializar_manifesto(dados)
    except (TypeError, ValueError):
        canonico = None
    if canonico != bruto:
        raise ManifestoInvalido(f"{ARQUIVO_DO_MANIFESTO} fora da forma combinada (sort_keys, "
                                "indent=1, ensure_ascii=False e quebra de linha no fim)")
    return dados


def _conferir_formato(valor, formato: re.Pattern, nome: str) -> None:
    if not isinstance(valor, str) or formato.fullmatch(valor) is None:
        raise ManifestoInvalido(f"{nome} fora do formato")


def _validar(dados: dict) -> dict:
    """Lista do que pode, e não do que não pode. Devolve os artefatos."""
    chaves = set(dados)
    if chaves != _CHAVES:
        sobra = sorted(chaves - _CHAVES)
        falta = sorted(_CHAVES - chaves)
        raise ManifestoInvalido(f"chaves do manifesto fora do combinado: sobra {sobra}, falta {falta}")
    numero = dados["versao_do_manifesto"]
    if type(numero) is not int or numero != VERSAO_DO_FORMATO:
        raise ManifestoInvalido(f"versao_do_manifesto precisa ser {VERSAO_DO_FORMATO}")
    _conferir_formato(dados["criado_utc"], _UTC, "criado_utc")
    _conferir_formato(dados["pacote_firecracker_sha256"], _HEX64, "pacote_firecracker_sha256")
    artefatos = {}
    for nome in ARTEFATOS:
        objeto = dados[nome]
        if not isinstance(objeto, dict):
            raise ManifestoInvalido(f"{nome} precisa ser um objeto")
        extras = _EXTRAS.get(nome, {})
        esperadas = {"arquivo", "sha256", *extras}
        if set(objeto) != esperadas:
            raise ManifestoInvalido(f"campos de {nome} fora do combinado: {sorted(objeto)}")
        if objeto["arquivo"] != NOMES_DOS_ARQUIVOS[nome]:
            raise ManifestoInvalido(f"{nome}.arquivo precisa ser {NOMES_DOS_ARQUIVOS[nome]}")
        _conferir_formato(objeto["sha256"], _HEX64, f"{nome}.sha256")
        for campo, formato in extras.items():
            _conferir_formato(objeto[campo], formato, f"{nome}.{campo}")
        artefatos[nome] = Artefato(objeto["arquivo"], objeto["sha256"])
    return artefatos


def carregar_manifesto(pasta: Path) -> Manifesto:
    """Lê e confere `pasta/manifesto.json`. O nome da pasta tem de ser a versão."""
    pasta = Path(pasta)
    bruto = _ler_manifesto(pasta / ARQUIVO_DO_MANIFESTO)
    versao = versao_de(bruto)
    if pasta.name != versao:
        raise ManifestoInvalido(
            f"o nome da pasta ({pasta.name!r}) não é a versão do manifesto ({versao}); monte a "
            f"versão com o nome dela, em /versoes/{versao}, e passe esse caminho em --versao")
    dados = _interpretar(bruto)
    return Manifesto(versao=versao, artefatos=_validar(dados), bruto=dados)


# Conferências


def conferir_arquivos(m: Manifesto, pasta: Path, nomes: tuple[str, ...] = ARTEFATOS) -> None:
    """Confere o SHA-256 de cada artefato de `nomes` em `pasta`. A recusa diz qual."""
    pasta = Path(pasta)
    for nome in nomes:
        artefato = m.artefatos.get(nome)
        if artefato is None:
            raise ManifestoInvalido(f"{nome}: artefato fora do manifesto")
        try:
            obtido = sha256_do_arquivo(pasta / artefato.arquivo)
        except ManifestoInvalido as erro:
            raise ManifestoInvalido(f"{nome}: {erro}") from None
        except OSError as erro:
            raise ManifestoInvalido(
                f"{nome}: {artefato.arquivo} não pode ser lido ({_porque(erro)})") from None
        if obtido != artefato.sha256:
            raise ManifestoInvalido(f"hash de {nome} ({artefato.arquivo}) não confere com o manifesto")


def conferir_fixadas(m: Manifesto, fixadas: dict | None = None) -> None:
    """O manifesto traz o pacote, o Firecracker, o jailer e o núcleo fixados?

    `fixadas` (padrão: `FIXADAS`, lido na hora) precisa ter exatamente as quatro chaves;
    com uma a menos ou a mais, é recusado.
    """
    fixadas = FIXADAS if fixadas is None else fixadas
    pares = (("pacote_firecracker", m.bruto.get("pacote_firecracker_sha256")),
             ("firecracker", m.artefatos["firecracker"].sha256),
             ("jailer", m.artefatos["jailer"].sha256),
             ("nucleo", m.artefatos["nucleo"].sha256))
    if not isinstance(fixadas, dict) or set(fixadas) != {nome for nome, _ in pares}:
        chaves = sorted(fixadas) if isinstance(fixadas, dict) else type(fixadas).__name__
        raise ManifestoInvalido(f"fixadas fora do combinado: {chaves}, e não "
                                f"{sorted(nome for nome, _ in pares)}")
    for nome, valor in pares:
        if valor != fixadas[nome]:
            raise ManifestoInvalido(f"{nome} não é a versão fixada (sha256 {valor})")


# Pasta de trabalho

# Estado da pasta sem seguir ligação simbólica (os testes trocam: aqui não há root).
_estado_da_pasta = os.lstat

MODO_DA_PASTA_DE_TRABALHO = 0o700


def conferir_pasta_de_trabalho(pasta: Path) -> None:
    """A pasta de trabalho é uma pasta de verdade (não ligação), de root, e nem o grupo
    nem os outros escrevem nela; senão `PermissionError`.

    É onde ficam a cópia da versão, as jaulas e a trava da partida: quem escrevesse nela
    poderia trocar o que o jailer executa como root.
    """
    info = _estado_da_pasta(pasta)
    if not stat.S_ISDIR(info.st_mode):
        raise PermissionError(f"a pasta de trabalho {pasta} não é uma pasta (nem pode ser ligação)")
    if info.st_uid != 0:
        raise PermissionError(f"a pasta de trabalho {pasta} não é de root (uid {info.st_uid})")
    if info.st_mode & 0o022:
        raise PermissionError(f"a pasta de trabalho {pasta} aceita escrita do grupo ou de outros "
                              f"(modo {stat.S_IMODE(info.st_mode):04o})")


def preparar_pasta_de_trabalho(pasta: Path) -> None:
    """Cria a pasta de trabalho (0700) se faltar e confere com `conferir_pasta_de_trabalho`."""
    pasta = Path(pasta)
    os.makedirs(pasta, mode=MODO_DA_PASTA_DE_TRABALHO, exist_ok=True)
    conferir_pasta_de_trabalho(pasta)


# Cópia


def _escrever_tudo(fd: int, dados) -> None:
    vista = memoryview(dados)
    while vista:
        escritos = os.write(fd, vista)
        vista = vista[escritos:]


def _copiar_arquivo(origem: Path, alvo: Path) -> None:
    fd_origem = _abrir_comum(origem)
    try:
        fd_alvo = os.open(alvo, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW | _O_BINARY,
                          0o600)
        try:
            while True:
                pedaco = os.read(fd_origem, PEDACO)
                if not pedaco:
                    break
                _escrever_tudo(fd_alvo, pedaco)
        finally:
            os.close(fd_alvo)
    finally:
        os.close(fd_origem)


def _nomes_copiados() -> list:
    return [NOMES_DOS_ARQUIVOS[nome] for nome in MODOS_DA_COPIA]


def _desfazer_copia_anterior(destino: Path) -> None:
    """Tira uma cópia anterior em `destino`, e só ela: os quatro arquivos e a pasta.

    Se `destino` não é pasta, é ligação simbólica ou tem qualquer outra coisa dentro,
    falha sem apagar nada que não seja da cópia.
    """
    if not os.path.lexists(destino):
        return
    if os.path.islink(destino) or not destino.is_dir():
        raise FileExistsError(f"{destino} existe e não é a pasta de uma cópia da versão")
    for nome in _nomes_copiados():
        arquivo = destino / nome
        if os.path.lexists(arquivo):
            os.unlink(arquivo)
    os.rmdir(destino)


def _apagar_copia(destino: Path) -> None:
    """Desfaz uma cópia pela metade, sem esconder o erro que a interrompeu."""
    for nome in _nomes_copiados():
        try:
            os.unlink(destino / nome)
        except OSError:
            pass
    try:
        os.rmdir(destino)
    except OSError:
        pass


def copiar_versao(m: Manifesto, origem: Path, destino: Path) -> None:
    """Copia firecracker e jailer (0555) e vmlinux e raiz.ext4 (0444) de `origem` para
    `destino`, donos root, e confere o SHA-256 de cada cópia no disco, de novo, depois
    de copiar. A pasta de trabalho (`destino.parent`) precisa ser de root e sem escrita
    para grupo e outros (é criada com 0700 se faltar). Uma cópia anterior em `destino` é
    trocada; qualquer falha apaga a nova.
    """
    origem = Path(origem)
    destino = Path(destino)
    preparar_pasta_de_trabalho(destino.parent)
    _desfazer_copia_anterior(destino)
    os.mkdir(destino, MODO_DA_PASTA)
    try:
        os.chown(destino, 0, 0)
        os.chmod(destino, MODO_DA_PASTA)
        for nome, modo in MODOS_DA_COPIA.items():
            artefato = m.artefatos[nome]
            alvo = destino / artefato.arquivo
            _copiar_arquivo(origem / artefato.arquivo, alvo)
            os.chown(alvo, 0, 0)
            os.chmod(alvo, modo)
            if sha256_do_arquivo(alvo) != artefato.sha256:
                raise ManifestoInvalido(
                    f"hash de {nome} ({artefato.arquivo}) não confere depois da cópia")
    except BaseException:
        _apagar_copia(destino)
        raise


# Versão pública


def versao_publica(m: Manifesto, lim: Limites) -> dict:
    """O que `GET /versao` devolve: versão, artefatos, raiz, limites e formatos."""
    return {
        "versao": m.versao,
        "artefatos": {nome: {"arquivo": a.arquivo, "sha256": a.sha256}
                      for nome, a in m.artefatos.items()},
        "raiz": {"poppler": m.bruto["raiz"]["poppler"], "python": m.bruto["raiz"]["python"]},
        "limites": asdict(lim),
        "formato": FORMATO,
        "envelope": VERSAO_ENVELOPE,
        "isolamento": ISOLAMENTO,
    }
