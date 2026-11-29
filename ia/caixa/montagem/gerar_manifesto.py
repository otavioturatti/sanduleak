"""Gera o `manifesto.json` de uma versão da caixa (Tarefa 12 do plano da caixa).

Uma versão em montagem é uma pasta com os sete artefatos de
`manifesto.NOMES_DOS_ARQUIVOS` (firecracker, jailer, vmlinux, raiz.ext4, hospedeiro.tar,
seccomp-caixa.json e apparmor-caixa) e o `raiz.conteudo.txt` que o `montar_raiz.sh`
escreve. `gerar`:
  1. confere a forma das fixadas e dos extras;
  2. lê o SHA-256 de cada artefato (sem seguir ligação simbólica, só arquivo comum);
  3. recusa (`ValueError`) se o firecracker, o jailer ou o núcleo não forem os fixados;
  4. confere, pelo `raiz.conteudo.txt`, que o `dentro.py` e o `init` declarados são os
     que estão na raiz (`./caixa/dentro.py` e `./sbin/init`);
  5. monta o manifesto na forma única de `manifesto.serializar_manifesto` e o passa pela
     mesma carga que a partida faz (`carregar_manifesto`, numa pasta temporária com o nome
     da versão): o que sai daqui a partida aceita;
  6. grava `manifesto.json` (num nome novo e depois `os.replace`) e devolve a versão,
     `sha256(manifesto.json)[:16]` (`manifesto.versao_de`).
Nada é gravado antes de todas as conferências passarem.

Os valores fixados vêm de `versoes_fixadas.json`, ao lado deste arquivo: os três do plano
(o pacote `firecracker-v1.18.0-x86_64.tgz`, o binário `firecracker` e o núcleo
`vmlinux-6.1.188`) e o SHA-256 do `jailer`, medido pela primeira vez na Tarefa 1
(registro V-20261123-03, extraído do pacote com o SHA-256 conferido). O pacote não fica
na pasta da versão: o valor dele só é registrado no manifesto, e quem extrai o pacote
confere o hash antes (Tarefa 14). A partida e o `publicar conferir` leem os mesmos quatro
de `manifesto.FIXADAS` (a imagem do hospedeiro não leva `montagem/`): o programa recusa um
`--fixadas` que não seja exatamente igual a eles, e um teste prende o JSON do repositório.

Uso, a partir da raiz do repositório:
    python3 -m ia.caixa.montagem.gerar_manifesto --pasta DIR --fixadas ARQ --imagem ID
        --poppler V --python V --dentro-sha S --init-sha S
Imprime `MANIFESTO versao=<versao>` e devolve 0. Uma recusa imprime uma linha
`MANIFESTO RECUSADO: <motivo>` no fluxo de erros e devolve 1; uso errado devolve 2.

Só biblioteca padrão e `ia.caixa.hospedeiro.manifesto`; roda em Python 3.10 e 3.14.
"""

import argparse
import json
import os
import re
import stat
import sys
import tempfile
import time
from pathlib import Path

import ia.caixa.hospedeiro.manifesto as manifesto_da_partida
from ia.caixa.hospedeiro.manifesto import (
    ARQUIVO_DO_MANIFESTO,
    ARTEFATOS,
    NOMES_DOS_ARQUIVOS,
    VERSAO_DO_FORMATO,
    ManifestoInvalido,
    carregar_manifesto,
    serializar_manifesto,
    sha256_do_arquivo,
    versao_de,
)

PASTA = Path(__file__).resolve().parent
VERSOES_FIXADAS = PASTA / "versoes_fixadas.json"

# Chaves de versoes_fixadas.json. O pacote só é registrado; os outros três são conferidos
# contra os arquivos da pasta.
CHAVES_FIXADAS = ("pacote_firecracker", "firecracker", "jailer", "nucleo")
CONFERIDOS = ("firecracker", "jailer", "nucleo")

EXTRAS_OBRIGATORIOS = ("imagem", "poppler", "python", "dentro_sha256", "init_sha256")
EXTRAS_OPCIONAIS = ("criado_utc",)

CONTEUDO_DA_RAIZ = "raiz.conteudo.txt"
CAMINHO_DO_DENTRO = "./caixa/dentro.py"
CAMINHO_DO_INIT = "./sbin/init"
TETO_DO_CONTEUDO = 64 * 1024 * 1024
TETO_DAS_FIXADAS = 64 * 1024
MODO_DO_MANIFESTO = 0o644

USO = ("python3 -m ia.caixa.montagem.gerar_manifesto --pasta DIR --fixadas ARQ --imagem ID "
       "--poppler V --python V --dentro-sha S --init-sha S")

_HEX64 = re.compile(r"[0-9a-f]{64}")
# Linha do sha256sum: hash, dois espaços e o caminho (com `\` antes quando o nome tem
# barra invertida ou quebra de linha, que o sha256sum escapa).
_LINHA = re.compile(r"\\?([0-9a-f]{64})  (\./.+)")

_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_O_BINARY = getattr(os, "O_BINARY", 0)


# Conferência das entradas


def _conferir_fixadas(fixadas) -> dict:
    if not isinstance(fixadas, dict):
        raise ValueError("fixadas: precisa ser um objeto com "
                         f"{', '.join(CHAVES_FIXADAS)}")
    if set(fixadas) != set(CHAVES_FIXADAS):
        sobra = sorted(str(c) for c in set(fixadas) - set(CHAVES_FIXADAS))
        falta = sorted(set(CHAVES_FIXADAS) - set(fixadas))
        raise ValueError(f"fixadas: chaves fora do combinado: sobra {sobra}, falta {falta}")
    for nome in CHAVES_FIXADAS:
        valor = fixadas[nome]
        if not isinstance(valor, str) or _HEX64.fullmatch(valor) is None:
            raise ValueError(f"fixadas: {nome} precisa ser um SHA-256 em 64 hexadecimais minúsculos")
    return dict(fixadas)


def _conferir_extras(extras) -> dict:
    if not isinstance(extras, dict):
        raise ValueError("extras: precisa ser um objeto")
    permitidas = set(EXTRAS_OBRIGATORIOS) | set(EXTRAS_OPCIONAIS)
    sobra = sorted(str(c) for c in set(extras) - permitidas)
    falta = sorted(set(EXTRAS_OBRIGATORIOS) - set(extras))
    if sobra or falta:
        raise ValueError(f"extras: chaves fora do combinado: sobra {sobra}, falta {falta}")
    for chave, valor in extras.items():
        if not isinstance(valor, str):
            raise ValueError(f"extras: {chave} precisa ser texto")
    valores = dict(extras)
    valores.setdefault("criado_utc", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    return valores


# Leitura da pasta


def _sha256(pasta: Path, nome: str) -> str:
    arquivo = NOMES_DOS_ARQUIVOS[nome]
    try:
        return sha256_do_arquivo(pasta / arquivo)
    except ManifestoInvalido as erro:
        raise ValueError(f"{arquivo} ({nome}): {erro}") from None
    except OSError as erro:
        raise ValueError(f"{arquivo} ({nome}) não pode ser lido "
                         f"({erro.strerror or type(erro).__name__})") from None


def _ler_comum(caminho: Path, teto: int) -> bytes:
    """Os bytes de um arquivo comum (sem seguir ligação simbólica), até `teto`."""
    fd = os.open(caminho, os.O_RDONLY | _O_NOFOLLOW | _O_NONBLOCK | _O_BINARY)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError(f"{caminho.name} não é um arquivo comum")
        partes = []
        total = 0
        while total <= teto:
            pedaco = os.read(fd, teto + 1 - total)
            if not pedaco:
                break
            partes.append(pedaco)
            total += len(pedaco)
    finally:
        os.close(fd)
    if total > teto:
        raise ValueError(f"{caminho.name} grande demais (mais de {teto} bytes)")
    return b"".join(partes)


def ler_conteudo_da_raiz(pasta: Path) -> dict:
    """{caminho: sha256} do `raiz.conteudo.txt` da pasta. Toda linha precisa ter a forma
    do sha256sum, e nenhum caminho pode aparecer duas vezes."""
    caminho = Path(pasta) / CONTEUDO_DA_RAIZ
    try:
        texto = _ler_comum(caminho, TETO_DO_CONTEUDO).decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{CONTEUDO_DA_RAIZ} não está em UTF-8") from None
    except ValueError as erro:
        raise ValueError(f"{CONTEUDO_DA_RAIZ}: {erro}") from None
    except OSError as erro:
        raise ValueError(f"{CONTEUDO_DA_RAIZ} não pode ser lido "
                         f"({erro.strerror or type(erro).__name__})") from None
    linhas = texto.split("\n")
    if linhas[-1] == "":
        linhas.pop()   # o que vem depois da última quebra de linha
    conteudo = {}
    for numero, linha in enumerate(linhas, start=1):
        achado = _LINHA.fullmatch(linha)
        if achado is None:
            raise ValueError(f"{CONTEUDO_DA_RAIZ}: a linha {numero} não tem a forma do sha256sum")
        hash_, nome = achado.groups()
        if nome in conteudo:
            raise ValueError(f"{CONTEUDO_DA_RAIZ}: {nome} aparece mais de uma vez")
        conteudo[nome] = hash_
    return conteudo


def _conferir_programas_da_raiz(pasta: Path, extras: dict) -> None:
    """O `dentro.py` e o `init` declarados são os que estão na raiz?"""
    conteudo = ler_conteudo_da_raiz(pasta)
    for caminho, chave in ((CAMINHO_DO_DENTRO, "dentro_sha256"), (CAMINHO_DO_INIT, "init_sha256")):
        if caminho not in conteudo:
            raise ValueError(f"{CONTEUDO_DA_RAIZ} não lista {caminho}: a raiz não tem o programa")
        if conteudo[caminho] != extras[chave]:
            raise ValueError(f"{chave} ({extras[chave][:64]}) não é o SHA-256 de {caminho} na raiz "
                             f"({conteudo[caminho]}, pelo {CONTEUDO_DA_RAIZ})")


# Manifesto


def _dados(fixadas: dict, extras: dict, hashes: dict) -> dict:
    dados = {
        "versao_do_manifesto": VERSAO_DO_FORMATO,
        "criado_utc": extras["criado_utc"],
        "pacote_firecracker_sha256": fixadas["pacote_firecracker"],
    }
    for nome in ARTEFATOS:
        dados[nome] = {"arquivo": NOMES_DOS_ARQUIVOS[nome], "sha256": hashes[nome]}
    dados["raiz"].update({"dentro_sha256": extras["dentro_sha256"],
                          "init_sha256": extras["init_sha256"],
                          "poppler": extras["poppler"], "python": extras["python"]})
    dados["hospedeiro"]["imagem"] = extras["imagem"]
    return dados


def _validar_como_a_partida(bruto: bytes, versao: str) -> None:
    """Carrega o manifesto como a partida carrega, numa pasta temporária com o nome da versão."""
    with tempfile.TemporaryDirectory(prefix="caixa-manifesto-") as temporaria:
        pasta = Path(temporaria) / versao
        pasta.mkdir()
        (pasta / ARQUIVO_DO_MANIFESTO).write_bytes(bruto)
        try:
            carregar_manifesto(pasta)
        except ManifestoInvalido as erro:
            raise ValueError(f"o manifesto não passaria na partida: {erro}") from None


def _gravar(destino: Path, bruto: bytes) -> None:
    """Grava num nome novo e troca de uma vez (`os.replace`); uma falha não deixa sobra."""
    novo = destino.with_name(destino.name + ".novo")
    try:
        os.unlink(novo)
    except FileNotFoundError:
        pass
    fd = os.open(novo, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW | _O_BINARY,
                 MODO_DO_MANIFESTO)
    try:
        try:
            vista = memoryview(bruto)
            while vista:
                vista = vista[os.write(fd, vista):]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(novo, destino)
    except BaseException:
        try:
            os.unlink(novo)
        except OSError:
            pass
        raise


def gerar(pasta: Path, fixadas: dict, extras: dict) -> str:
    """Grava `pasta/manifesto.json` e devolve a versão (ver o começo do módulo).

    `fixadas`: as quatro chaves de `versoes_fixadas.json`. `extras`: `imagem` (o id do
    Docker, `sha256:...`), `poppler`, `python`, `dentro_sha256`, `init_sha256` e,
    opcional, `criado_utc` (AAAA-MM-DDTHH:MM:SSZ; sem ele, a hora atual em UTC).
    Levanta `ValueError` com o motivo; nesse caso nada é gravado.
    """
    pasta = Path(pasta)
    fixadas = _conferir_fixadas(fixadas)
    extras = _conferir_extras(extras)
    hashes = {nome: _sha256(pasta, nome) for nome in ARTEFATOS}
    for nome in CONFERIDOS:
        if hashes[nome] != fixadas[nome]:
            raise ValueError(f"{nome} não é a versão fixada ({NOMES_DOS_ARQUIVOS[nome]} tem "
                             f"sha256 {hashes[nome]}, e a fixada é {fixadas[nome]})")
    _conferir_programas_da_raiz(pasta, extras)
    bruto = serializar_manifesto(_dados(fixadas, extras, hashes))
    versao = versao_de(bruto)
    _validar_como_a_partida(bruto, versao)
    _gravar(pasta / ARQUIVO_DO_MANIFESTO, bruto)
    return versao


# Programa


class _ChaveRepetida(ValueError):
    pass


def _sem_repeticao(pares) -> dict:
    dados = {}
    for chave, valor in pares:
        if chave in dados:
            raise _ChaveRepetida(f"fixadas: chave repetida: {chave}")
        dados[chave] = valor
    return dados


def ler_fixadas(arquivo: Path) -> dict:
    """O JSON de `versoes_fixadas.json` (ou outro arquivo igual), sem chave repetida."""
    arquivo = Path(arquivo)
    try:
        bruto = _ler_comum(arquivo, TETO_DAS_FIXADAS)
    except ValueError as erro:
        raise ValueError(f"fixadas: {erro}") from None
    except OSError as erro:
        raise ValueError(f"fixadas: {arquivo} não pode ser lido "
                         f"({erro.strerror or type(erro).__name__})") from None
    try:
        return json.loads(bruto.decode("utf-8"), object_pairs_hook=_sem_repeticao)
    except _ChaveRepetida:
        raise
    except (ValueError, RecursionError):   # inclui UnicodeDecodeError e JSONDecodeError
        raise ValueError(f"fixadas: {arquivo.name} não é JSON válido em UTF-8") from None


def conferir_contra_a_partida(fixadas, arquivo) -> None:
    """As fixadas do arquivo são exatamente `manifesto.FIXADAS` (lido na hora), o que a
    partida e o `publicar conferir` exigem? Senão, `ValueError` com as chaves que divergem."""
    da_partida = manifesto_da_partida.FIXADAS
    if not isinstance(fixadas, dict):
        raise ValueError(f"fixadas: {Path(arquivo).name} precisa ser um objeto")
    if fixadas == da_partida:
        return
    divergem = sorted(str(chave) for chave in set(fixadas) | set(da_partida)
                      if fixadas.get(chave) != da_partida.get(chave))
    raise ValueError(f"fixadas: {Path(arquivo).name} diverge de manifesto.FIXADAS (o que a partida "
                     f"confere) em {divergem}")


class _Uso(Exception):
    pass


class _Analisador(argparse.ArgumentParser):
    def error(self, message):
        raise _Uso(message)


def _ler_argumentos(argv):
    analisador = _Analisador(prog="ia.caixa.montagem.gerar_manifesto", allow_abbrev=False,
                             description="Gera o manifesto.json de uma versão da caixa.")
    analisador.add_argument("--pasta", required=True, help="pasta da versão em montagem")
    analisador.add_argument("--fixadas", required=True,
                            help="versoes_fixadas.json (pacote, firecracker, jailer e núcleo)")
    analisador.add_argument("--imagem", required=True, help="id da imagem do hospedeiro (sha256:...)")
    analisador.add_argument("--poppler", required=True, help="versão do poppler da raiz")
    analisador.add_argument("--python", required=True, help="versão do Python da raiz")
    analisador.add_argument("--dentro-sha", required=True, help="SHA-256 de /caixa/dentro.py na raiz")
    analisador.add_argument("--init-sha", required=True, help="SHA-256 de /sbin/init na raiz")
    return analisador.parse_args(list(argv))


def _uma_linha(texto: str) -> str:
    return " ".join(texto.split())


def principal(argv) -> int:
    try:
        args = _ler_argumentos(argv)
    except _Uso as erro:
        print(f"uso: {USO} ({_uma_linha(str(erro))})", file=sys.stderr)
        return 2
    try:
        fixadas = ler_fixadas(args.fixadas)
        conferir_contra_a_partida(fixadas, args.fixadas)
        versao = gerar(args.pasta, fixadas, {
            "imagem": args.imagem, "poppler": args.poppler, "python": args.python,
            "dentro_sha256": args.dentro_sha, "init_sha256": args.init_sha})
    except (ValueError, OSError) as erro:
        print(f"MANIFESTO RECUSADO: {_uma_linha(str(erro))}", file=sys.stderr)
        return 1
    print(f"MANIFESTO versao={versao}")
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
