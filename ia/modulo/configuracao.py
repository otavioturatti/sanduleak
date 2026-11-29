"""Configuração do módulo, lida do ambiente na partida.

Códigos de acesso e chave mestra só vêm de variável de ambiente ou de arquivo fora do
repositório apontado por variável (`<NOME>_ARQUIVO`), exatamente uma das duas. Nenhuma
mensagem repete um segredo: cada recusa é ConfiguracaoInvalida com um nome de vocabulário
fechado (o nome da variável em minúsculas, "codigos_repetidos" ou "chave_dentro_da_guarda").

A recusa é sempre levantada fora do bloco except, nunca dentro dele com "from None": o
"from None" só esconde a origem na impressão, e __context__ continuaria guardando, por
exemplo, o UnicodeDecodeError cujo .object são os bytes do arquivo do código. Assim a
recusa sai sem __cause__ e sem __context__. Só biblioteca padrão e ia.contrato.
"""
from __future__ import annotations

import base64
import ipaddress
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from ia.contrato.acesso import VARIAVEL as VARIAVEL_CODIGO_APP
from ia.contrato.acesso import CodigoInvalido, ler_codigo
from ia.contrato.esquema import codigo_valido
from ia.modulo import ConfiguracaoInvalida

SUFIXO_ARQUIVO = "_ARQUIVO"
VARIAVEL_CHAVE = "MODULO_CHAVE_MESTRA"
TAMANHO_DA_CHAVE = 32
PORTA_PADRAO = "8080"
PASTA_PADRAO = "/dados"

# Sempre com fullmatch e só dígitos ASCII: com "$" uma quebra de linha no fim passaria, e \d aceita outros alfabetos.
_IPV4 = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,3}){3}")
_PORTA = re.compile(r"0|[1-9][0-9]{0,4}")  # 0 deixa o sistema sortear a porta de escuta (testes)
# Só http://<IPv4>:<porta>: sem nome de máquina, usuário, caminho, consulta nem fragmento.
_URL_INTERNA = re.compile(r"http://([0-9]{1,3}(?:\.[0-9]{1,3}){3}):([1-9][0-9]{0,4})")
_REDES_INTERNAS = tuple(ipaddress.IPv4Network(r) for r in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
_LOCAL = ipaddress.IPv4Address("127.0.0.1")


def _ipv4(texto: object) -> ipaddress.IPv4Address | None:
    """O endereço IPv4 escrito na forma canônica (sem zero à esquerda), ou None."""
    if not isinstance(texto, str) or _IPV4.fullmatch(texto) is None:
        return None
    try:
        ip = ipaddress.IPv4Address(texto)
    except ValueError:
        return None
    return ip if str(ip) == texto else None


def validar_url_interna(url: str) -> tuple[str, int]:
    """Aceita só http://<IPv4>:<porta> na rede interna (10/8, 172.16/12, 192.168/16) ou em 127.0.0.1."""
    casou = _URL_INTERNA.fullmatch(url) if isinstance(url, str) else None
    ip = _ipv4(casou.group(1)) if casou else None
    if casou is None or ip is None:
        raise ConfiguracaoInvalida("url_interna")
    porta = int(casou.group(2))
    if porta > 65535 or not (ip == _LOCAL or any(ip in rede for rede in _REDES_INTERNAS)):
        raise ConfiguracaoInvalida("url_interna")
    return str(ip), porta


def _escolher(env: Mapping[str, str], nome: str, erro: str) -> Path | None:
    """Exatamente uma de `nome` e `nome_ARQUIVO`. Devolve o caminho do arquivo, ou None se veio pela variável."""
    arquivo = nome + SUFIXO_ARQUIVO
    pela_variavel, pelo_arquivo = nome in env, arquivo in env
    if pela_variavel == pelo_arquivo:
        raise ConfiguracaoInvalida(erro)
    if pela_variavel:
        return None
    caminho = env[arquivo]
    if not isinstance(caminho, str) or not caminho:
        raise ConfiguracaoInvalida(erro)
    return Path(caminho)


def _ler(env: Mapping[str, str], nome: str, caminho: Path | None, erro: str) -> str:
    """O texto da variável, ou o do arquivo sem o BOM do começo e sem só a quebra de linha final."""
    if caminho is None:
        texto = env[nome]
        if not isinstance(texto, str):
            raise ConfiguracaoInvalida(erro)
        return texto
    lido: str | None
    try:
        # utf-8-sig, como ia.contrato.acesso.ler_codigo: tira o BOM que o Set-Content do PowerShell 5.1 grava.
        lido = caminho.read_text(encoding="utf-8-sig")
    except (OSError, ValueError):  # ValueError cobre UnicodeDecodeError e caminho com byte nulo
        lido = None
    if lido is None:
        raise ConfiguracaoInvalida(erro)  # fora do except: sem __context__ com os bytes do arquivo
    return lido[:-1] if lido.endswith("\n") else lido  # read_text já trocou \r\n por \n


def carregar_codigo(env: Mapping[str, str], nome: str) -> str:
    """Código de acesso de `nome` ou `nome_ARQUIVO`, conferido por codigo_valido."""
    erro = nome.lower()
    codigo = _ler(env, nome, _escolher(env, nome, erro), erro)
    if not codigo_valido(codigo):
        raise ConfiguracaoInvalida(erro)
    return codigo


def _dentro(caminho: Path, pasta: Path, erro: str) -> bool:
    """Se o caminho, com ligações e `..` resolvidos, fica na própria pasta ou abaixo dela."""
    resolvidos: tuple[Path, Path] | None
    try:
        resolvidos = caminho.resolve(), pasta.resolve()
    except (OSError, RuntimeError, ValueError):  # laço de ligações ou caminho impossível: não dá para saber
        resolvidos = None
    if resolvidos is None:
        raise ConfiguracaoInvalida(erro)
    resolvido, base = resolvidos
    return resolvido == base or base in resolvido.parents


def carregar_chave_mestra(env: Mapping[str, str], pasta: Path) -> bytes:
    """Chave mestra de MODULO_CHAVE_MESTRA ou MODULO_CHAVE_MESTRA_ARQUIVO: base64 padrão de exatamente 32 bytes.

    O arquivo da chave nunca pode estar dentro da pasta da guarda: quem levasse a pasta levaria a chave junto.
    """
    erro = VARIAVEL_CHAVE.lower()
    caminho = _escolher(env, VARIAVEL_CHAVE, erro)
    if caminho is not None and _dentro(caminho, pasta, erro):
        raise ConfiguracaoInvalida("chave_dentro_da_guarda")
    texto = _ler(env, VARIAVEL_CHAVE, caminho, erro)
    chave: bytes | None
    try:
        chave = base64.b64decode(texto, validate=True)
    except ValueError:  # binascii.Error é ValueError; texto fora de ASCII também
        chave = None
    # Só a forma padrão: mesmo tamanho e a mesma escrita de volta (com "=" e sem bits de enchimento trocados).
    if chave is None or len(chave) != TAMANHO_DA_CHAVE or base64.b64encode(chave).decode("ascii") != texto:
        raise ConfiguracaoInvalida(erro)
    return chave


def _url(env: Mapping[str, str], nome: str) -> tuple[str, int]:
    endereco: tuple[str, int] | None
    try:
        endereco = validar_url_interna(env.get(nome))  # type: ignore[arg-type]
    except ConfiguracaoInvalida:
        endereco = None
    if endereco is None:
        raise ConfiguracaoInvalida(nome.lower())
    return endereco


@dataclass(frozen=True)
class Configuracao:
    endereco: str
    porta: int
    pasta: Path
    caixa: tuple[str, int]
    leitura: tuple[str, int]
    # Os quatro segredos ficam fora do repr (e do str), para nenhum registro ou traço de erro mostrá-los.
    codigo_app: str = field(repr=False)
    codigo_caixa: str = field(repr=False)
    codigo_leitura: str = field(repr=False)
    chave_mestra: bytes = field(repr=False)

    @classmethod
    def do_ambiente(cls, env: Mapping[str, str]) -> Configuracao:
        endereco = env.get("MODULO_ENDERECO")
        if _ipv4(endereco) is None:
            raise ConfiguracaoInvalida("modulo_endereco")

        porta = env.get("MODULO_PORTA", PORTA_PADRAO)
        if not isinstance(porta, str) or _PORTA.fullmatch(porta) is None or int(porta) > 65535:
            raise ConfiguracaoInvalida("modulo_porta")

        pasta = env.get("MODULO_PASTA", PASTA_PADRAO)
        if not isinstance(pasta, str) or not pasta or "\0" in pasta:
            raise ConfiguracaoInvalida("modulo_pasta")

        caixa = _url(env, "MODULO_URL_CAIXA")
        leitura = _url(env, "MODULO_URL_LEITURA")

        codigo_app: str | None
        try:
            codigo_app = ler_codigo(env)  # INGESTAO_CODIGO ou INGESTAO_CODIGO_ARQUIVO, a mesma regra do simulador
        except CodigoInvalido:
            # O CodigoInvalido guarda em __context__ o UnicodeDecodeError com os bytes do arquivo: fica para trás.
            codigo_app = None
        if codigo_app is None:
            raise ConfiguracaoInvalida(VARIAVEL_CODIGO_APP.lower())
        codigo_caixa = carregar_codigo(env, "MODULO_CODIGO_CAIXA")
        codigo_leitura = carregar_codigo(env, "MODULO_CODIGO_LEITURA")
        if len({codigo_app, codigo_caixa, codigo_leitura}) != 3:
            raise ConfiguracaoInvalida("codigos_repetidos")

        chave_mestra = carregar_chave_mestra(env, Path(pasta))
        return cls(endereco=endereco, porta=int(porta), pasta=Path(pasta), caixa=caixa, leitura=leitura,
                   codigo_app=codigo_app, codigo_caixa=codigo_caixa, codigo_leitura=codigo_leitura,
                   chave_mestra=chave_mestra)
