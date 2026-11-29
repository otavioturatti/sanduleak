"""Guarda do módulo: cada objeto cifrado em envelope, gravado uma vez só e nunca sobrescrito (D29, D71, D73).

Cada objeto tem chave própria de 32 bytes, embrulhada pela chave mestra, que vem de fora do repositório e
fora da pasta da guarda (configuracao.carregar_chave_mestra). Formato de cada arquivo em `pasta/objetos/<nome>`:

    bytes 0 a 7    MARCA_DO_FORMATO
    bytes 8 a 19   nonce da chave do objeto
    bytes 20 a 67  chave do objeto cifrada pela chave mestra (AES-256-GCM, dado associado b"chave:" + nome)
    bytes 68 a 79  nonce dos dados
    depois         dados cifrados pela chave do objeto (AES-256-GCM, dado associado b"dados:" + nome)

O nome entra no dado associado das duas cifras: um arquivo trocado de lugar no disco (por exemplo, o original
copiado para o caminho de uma imagem) não decifra com o nome novo. A chave do objeto só existe dentro do
próprio arquivo. Ao apagar, o objeto sai do nome de uma vez (renomeado para `.tmp/`), o começo do arquivo
(marca, nonces e chave embrulhada) é zerado e sincronizado, e só então o arquivo é removido; o que sobrar em
`.tmp/` de uma queda é zerado e removido na partida seguinte. Arquivo com outro nome (hard link) nunca é
zerado, só perde o nome: o outro pode ser um objeto vivo. O zeramento é melhor esforço contra resíduo de
blocos no disco (sistema de arquivos com cópia na escrita ou SSD que remapeia não garantem a sobrescrita) e
não alcança cópias feitas antes, como snapshot ou backup: nelas, com a chave mestra, o objeto ainda abre.
O controle da chave mestra (`controle/`) não se apaga. Nenhuma mensagem de erro leva nome, conteúdo ou chave:
só um motivo de vocabulário fechado.

A guarda só entrega conteúdo pelo `ler`, ao código do próprio módulo. Não há método que devolva caminho,
arquivo aberto ou chave. Só biblioteca padrão e `cryptography`; nada de criptografia própria.
"""
from __future__ import annotations

import errno
import os
import re
import secrets
import threading
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MARCA_DO_FORMATO = b"SDLKCF01"
TAMANHO_DO_ENVELOPE = 80

_TAMANHO_DA_CHAVE = 32
_TAMANHO_DO_NONCE = 12
_ETIQUETA = 16  # etiqueta de autenticação do AES-GCM
_CHAVE = slice(8, 20), slice(20, 68)  # nonce e chave embrulhada
_DADOS = slice(68, 80)  # nonce dos dados; os dados cifrados vêm depois do envelope

_NOME = re.compile(r"[a-z]+(/[A-Za-z0-9_.-]+){0,3}")
_PASTA_DE_CONTROLE = "controle/"
_NOME_DE_CONTROLE = _PASTA_DE_CONTROLE + "chave"
_TEXTO_DE_CONTROLE = b"sanduleak: guarda em envelope, texto de controle da chave mestra, versao 1"

# Bandeiras que só existem em parte dos sistemas: binário no Windows; sem seguir ligação simbólica no POSIX.
_O_BINARIO = getattr(os, "O_BINARY", 0)
_O_SEM_LIGACAO = getattr(os, "O_NOFOLLOW", 0)
_O_FECHAR_AO_EXECUTAR = getattr(os, "O_CLOEXEC", 0)
_O_COMUM = _O_BINARIO | _O_SEM_LIGACAO | _O_FECHAR_AO_EXECUTAR
_POSIX = os.name != "nt"


class JaExiste(Exception):
    """O nome já está gravado. O que estava lá fica intacto: a guarda nunca sobrescreve."""


class NomeInvalido(ValueError):
    """Nome lógico fora do formato `[a-z]+(/[A-Za-z0-9_.-]+){0,3}`, ou com segmento `.` ou `..`."""


class ObjetoCorrompido(Exception):
    """O arquivo não decifra: byte trocado, corte, arquivo de outro nome, ou chave mestra errada."""


class ChaveNaoConfere(Exception):
    """A chave mestra não abre o controle gravado com a chave da primeira partida."""


def _nome_valido(nome: object) -> bool:
    return (isinstance(nome, str) and _NOME.fullmatch(nome) is not None
            and all(segmento not in (".", "..") for segmento in nome.split("/")))


def _conferir_nome(nome: object) -> None:
    if not _nome_valido(nome):
        raise NomeInvalido("nome_invalido")


def _conferir_prefixo(prefixo: object) -> None:
    """Prefixo é um nome válido, ou um nome válido seguido de uma barra. Vazio não vale: nada de varrer tudo."""
    if not isinstance(prefixo, str):
        raise NomeInvalido("prefixo_invalido")
    if not _nome_valido(prefixo[:-1] if prefixo.endswith("/") else prefixo):
        raise NomeInvalido("prefixo_invalido")


def _alcanca_o_controle(prefixo: str) -> bool:
    """Se algum nome de `controle/` começa com `prefixo` (ou se o próprio nome é de lá)."""
    return _PASTA_DE_CONTROLE.startswith(prefixo) or prefixo.startswith(_PASTA_DE_CONTROLE)


def _destruir(caminho: Path | str) -> None:
    """Zera o começo do arquivo (marca, nonces e chave embrulhada, sem crescer o arquivo), sincroniza e remove.

    Só zera arquivo com exatamente um nome. Com outro nome (hard link), o outro pode ser um objeto vivo: é o
    caso da gravação que caiu entre ligar o nome final e tirar o temporário, em que o temporário e o objeto
    são o mesmo arquivo. Aí só este nome sai, e o conteúdo fica intocado. O número de nomes é lido no próprio
    arquivo aberto, sem intervalo entre conferir e escrever.

    Melhor esforço: não alcança blocos que o sistema de arquivos ou o disco já tenham copiado para outro lugar.
    """
    if not os.path.islink(caminho):
        fd = os.open(caminho, os.O_WRONLY | _O_COMUM)
        try:
            info = os.fstat(fd)
            if info.st_nlink == 1 and info.st_size:
                os.write(fd, bytes(min(info.st_size, TAMANHO_DO_ENVELOPE)))
                os.fsync(fd)
        finally:
            os.close(fd)
    os.unlink(caminho)


def _criar_pasta(pasta: Path) -> None:
    """Cria uma pasta só (0700 fora do Windows; a máscara do processo só tira permissão)."""
    try:
        os.mkdir(pasta, 0o700)
    except FileExistsError:
        pass


def _sincronizar_pasta(pasta: Path) -> None:
    """Grava no disco a entrada nova da pasta, para o nome sobreviver a uma queda. Só no POSIX."""
    if not _POSIX:
        return
    try:
        fd = os.open(pasta, os.O_RDONLY | _O_FECHAR_AO_EXECUTAR)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass  # sistema de arquivos que não sincroniza pasta: o arquivo em si já foi sincronizado
    finally:
        os.close(fd)


class Guarda:
    """Objetos cifrados em `pasta/objetos/<nome>`, gravados por `pasta/.tmp/` e ligados ao nome final.

    Uma instância por pasta e por processo: ao criar, o que sobrou em `.tmp/` de uma gravação ou de uma
    remoção interrompida é zerado e apagado. Os métodos podem ser chamados de várias linhas de execução ao
    mesmo tempo.
    """

    def __init__(self, pasta: Path, chave_mestra: bytes) -> None:
        if not isinstance(chave_mestra, (bytes, bytearray)):
            raise TypeError("chave_mestra")
        if len(chave_mestra) != _TAMANHO_DA_CHAVE:
            raise ValueError("chave_mestra")
        # Só o objeto de cifra fica guardado, nunca os bytes da chave num atributo.
        self._mestra = AESGCM(bytes(chave_mestra))
        self._pasta = Path(pasta)
        self._objetos = self._pasta / "objetos"
        self._tmp = self._pasta / ".tmp"
        # No Windows o renome segue o arquivo aberto, não o nome: duas remoções ao mesmo tempo poderiam
        # renomear as duas. A trava dá um vencedor só em qualquer sistema (no Linux o rename já daria).
        self._trava_de_apagar = threading.Lock()
        os.makedirs(self._pasta, 0o700, exist_ok=True)
        for pasta_interna in (self._objetos, self._tmp):
            _criar_pasta(pasta_interna)
            if _POSIX:
                os.chmod(pasta_interna, 0o700)
        self._limpar_tmp()

    # Operações públicas.

    def gravar(self, nome: str, dados: bytes) -> None:
        """Cifra e grava `dados` em `nome`. Se o nome já existe, `JaExiste`, e o que estava lá fica intacto."""
        _conferir_nome(nome)
        if not isinstance(dados, (bytes, bytearray, memoryview)):
            raise TypeError("dados")
        rotulo = nome.encode("ascii")
        chave = secrets.token_bytes(_TAMANHO_DA_CHAVE)
        nonce_da_chave = secrets.token_bytes(_TAMANHO_DO_NONCE)
        nonce_dos_dados = secrets.token_bytes(_TAMANHO_DO_NONCE)
        chave_embrulhada = self._mestra.encrypt(nonce_da_chave, chave, b"chave:" + rotulo)
        cifrado = AESGCM(chave).encrypt(nonce_dos_dados, dados, b"dados:" + rotulo)
        envelope = MARCA_DO_FORMATO + nonce_da_chave + chave_embrulhada + nonce_dos_dados

        destino = self._caminho(nome)
        self._criar_pastas_ate(destino.parent)
        temporario = self._tmp / secrets.token_hex(16)
        fd = os.open(temporario, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_COMUM, 0o600)
        ligado = False
        try:
            with os.fdopen(fd, "wb") as arquivo:
                arquivo.write(envelope)
                arquivo.write(cifrado)
                arquivo.flush()
                os.fsync(arquivo.fileno())
            try:
                os.link(temporario, destino)  # atômico e nunca substitui: o nome já existente falha
            except FileExistsError:
                raise JaExiste("ja_existe") from None
            ligado = True
            _sincronizar_pasta(destino.parent)
        finally:
            try:
                if ligado:
                    os.unlink(temporario)  # outro nome do objeto vivo: só o nome sai, nunca zerar
                else:
                    _destruir(temporario)  # envelope completo que não chegou ao nome: zera e remove
            except FileNotFoundError:
                pass

    def ler(self, nome: str) -> bytes:
        """Decifra e devolve o objeto. Qualquer adulteração dá `ObjetoCorrompido`; nome ausente, `FileNotFoundError`."""
        _conferir_nome(nome)
        try:
            fd = os.open(self._caminho(nome), os.O_RDONLY | _O_COMUM)
        except FileNotFoundError:
            raise FileNotFoundError(errno.ENOENT, "objeto_inexistente") from None
        with os.fdopen(fd, "rb") as arquivo:
            bruto = arquivo.read()
        return self._abrir(nome, bruto)

    def existe(self, nome: str) -> bool:
        _conferir_nome(nome)
        return os.path.isfile(self._caminho(nome))

    def apagar(self, nome: str) -> bool:
        """Tira o objeto do nome, destrói a chave dele e remove o arquivo. Devolve se havia o que apagar.

        Ordem: renomeia para `.tmp/<sorteado>` (o nome some de uma vez, e só uma de várias chamadas ao mesmo
        tempo consegue), zera e sincroniza o começo do arquivo, remove. Se algo falhar depois do renome, o
        objeto já não tem nome, e a partida seguinte termina o serviço em `.tmp/`. Arquivo que tenha outro
        nome (hard link) não é zerado, só perde o nome lógico. O zeramento é melhor esforço contra resíduo de
        blocos e não alcança cópias feitas antes (snapshot, backup).
        `controle/` não se apaga (`NomeInvalido`).
        """
        _conferir_nome(nome)
        if _alcanca_o_controle(nome):
            raise NomeInvalido("controle_protegido")
        destino = self._caminho(nome)
        if os.path.isdir(destino):
            return False  # pasta não é objeto
        descartado = self._tmp / secrets.token_hex(16)
        with self._trava_de_apagar:
            try:
                os.rename(destino, descartado)
            except FileNotFoundError:
                return False  # não existia, ou outra linha de execução apagou antes
            _sincronizar_pasta(destino.parent)
            _destruir(descartado)
        return True

    def apagar_prefixo(self, prefixo: str) -> int:
        """Apaga todo objeto cujo nome começa com `prefixo` (texto, não pasta). Devolve quantos apagou.

        Prefixo que alcança `controle/` (como `controle/`, `contr` ou `c`) é recusado com `NomeInvalido`.
        """
        _conferir_prefixo(prefixo)
        if _alcanca_o_controle(prefixo):
            raise NomeInvalido("controle_protegido")
        return sum(1 for nome in self.listar(prefixo) if self.apagar(nome))

    def listar(self, prefixo: str) -> list[str]:
        """Nomes lógicos que começam com `prefixo`, em ordem. O que não é nome válido no disco é ignorado."""
        _conferir_prefixo(prefixo)
        pasta_logica = prefixo.rsplit("/", 1)[0] if "/" in prefixo else ""
        inicio = self._objetos.joinpath(*pasta_logica.split("/")) if pasta_logica else self._objetos
        if not inicio.is_dir():
            return []
        achados = []
        for raiz, _pastas, arquivos in os.walk(inicio):
            relativo = Path(raiz).relative_to(self._objetos).as_posix()
            for arquivo in arquivos:
                nome = arquivo if relativo == "." else relativo + "/" + arquivo
                if nome.startswith(prefixo) and _nome_valido(nome):
                    achados.append(nome)
        return sorted(achados)

    def conferir_chave(self) -> None:
        """Na primeira vez grava `controle/chave`; nas outras, decifra e compara. Falha dá `ChaveNaoConfere`.

        O controle só nasce em guarda vazia: sem ele e com qualquer outro arquivo em `objetos/`, a chave
        pode não ser a dos objetos, e a partida é recusada com `ChaveNaoConfere("controle_ausente")`.
        """
        if not self.existe(_NOME_DE_CONTROLE):
            if self._tem_outro_objeto():
                raise ChaveNaoConfere("controle_ausente")
            try:
                self.gravar(_NOME_DE_CONTROLE, _TEXTO_DE_CONTROLE)
            except JaExiste:
                pass  # outra partida gravou ao mesmo tempo: confere o dela
        try:
            texto = self.ler(_NOME_DE_CONTROLE)
        except ObjetoCorrompido:
            raise ChaveNaoConfere("chave_nao_confere") from None
        if not secrets.compare_digest(texto, _TEXTO_DE_CONTROLE):
            raise ChaveNaoConfere("chave_nao_confere")

    # Apoio.

    def _caminho(self, nome: str) -> Path:
        return self._objetos.joinpath(*nome.split("/"))

    def _criar_pastas_ate(self, pasta: Path) -> None:
        """Cria cada nível abaixo de `objetos` com 0700 (os.makedirs só daria esse modo ao último nível)."""
        atual = self._objetos
        for parte in pasta.relative_to(self._objetos).parts:
            atual = atual / parte
            _criar_pasta(atual)

    def _abrir(self, nome: str, bruto: bytes) -> bytes:
        if len(bruto) < TAMANHO_DO_ENVELOPE + _ETIQUETA or bruto[:len(MARCA_DO_FORMATO)] != MARCA_DO_FORMATO:
            raise ObjetoCorrompido("formato")
        rotulo = nome.encode("ascii")
        nonce_da_chave, chave_embrulhada = (bruto[parte] for parte in _CHAVE)
        try:
            chave = self._mestra.decrypt(nonce_da_chave, chave_embrulhada, b"chave:" + rotulo)
        except InvalidTag:
            raise ObjetoCorrompido("chave") from None
        try:
            return AESGCM(chave).decrypt(bruto[_DADOS], memoryview(bruto)[TAMANHO_DO_ENVELOPE:], b"dados:" + rotulo)
        except InvalidTag:
            raise ObjetoCorrompido("dados") from None

    def _tem_outro_objeto(self) -> bool:
        """Se há em `objetos/` algum arquivo além do controle (pastas vazias não contam)."""
        controle = self._caminho(_NOME_DE_CONTROLE)
        for raiz, _pastas, arquivos in os.walk(self._objetos):
            for arquivo in arquivos:
                if Path(raiz, arquivo) != controle:
                    return True
        return False

    def _limpar_tmp(self) -> None:
        """Zera e remove o que sobrou de gravações e de remoções interrompidas: nada disso tem nome lógico."""
        with os.scandir(self._tmp) as entradas:
            for entrada in entradas:
                if entrada.is_dir(follow_symlinks=False):
                    for raiz, pastas, arquivos in os.walk(entrada.path, topdown=False):
                        for arquivo in arquivos:
                            _destruir(os.path.join(raiz, arquivo))
                        for pasta in pastas:
                            interna = os.path.join(raiz, pasta)
                            if os.path.islink(interna):
                                os.unlink(interna)
                            else:
                                os.rmdir(interna)
                    os.rmdir(entrada.path)
                else:
                    _destruir(entrada.path)
