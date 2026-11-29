"""Conjunto de conformidade: a prova executável de que um servidor de pé cumpre a Parte 1 do contrato.

Seção 8 do desenho da camada de IA (docs/desenho-camada-de-ia.html), com as escolhas do
plano do simulador. Roda contra qualquer servidor que fale o contrato: o simulador agora e
o módulo de ingestão depois. Por isso usa só as chamadas do contrato: nunca a rota de
provocar situações do simulador (/_simulador/, que no módulo dá 404) nem o campo
`simulado` da consulta.

    python -m ia.contrato.conformidade --url http://127.0.0.1:8120 --laudos PASTA

O código de acesso vem de INGESTAO_CODIGO ou do arquivo apontado por
INGESTAO_CODIGO_ARQUIVO (exatamente uma das duas), o mesmo com que o servidor subiu.

O que confere, nesta ordem; cada falha é uma linha que começa com o prefixo da etapa:

    acesso:     /saude, /versao, /catalogo e o envio, sem código e com código errado do
                mesmo tamanho: todos 401. No envio, o corpo vai depois do 401, em duas
                metades, e o 401 precisa chegar assim mesmo (R28). Com o protocolo do
                primeiro laudo, também a consulta, a imagem da página 1 e a cópia limpa.
    saude:, versao:, catalogo:
                200, Content-Type application/json e o validador do esquema.
    conta:      envio sem Conta e com Conta fora do formato: 400.
    protocolo:  consulta de um UUID 4 que nunca foi enviado: 404.
    tipo:, lista:, tamanho:
                envio que não é PDF, PDF fora da lista de fictícios e envio acima do limite:
                202 com protocolo, e a consulta chega a recusado com o motivo certo.
    laudos:     a pasta tem ao menos um .pdf (sem descer em subpastas).
    laudo <arquivo>:
                cada PDF, em ordem de nome, com uma Conta nova: 202, consultas válidas com o
                mesmo protocolo, estados que só andam para a frente, itens de página pronta
                que não mudam, fim em pronto e de acordo com o /catalogo.
    imagem:     na primeira consulta em que a página aparece: PNG, diferente do original e
                sem os bytes dele dentro.
    copia:      na primeira consulta com documento: PDF, com SHA-256 diferente do original e
                sem os bytes dele dentro.
    original:   nenhuma das ROTAS_DO_ORIGINAL devolve o original (só 404 ou 405), e nenhum
                texto da consulta final parece link para outro lugar que não a cópia limpa
                ou uma página (textos_que_parecem_link).

Regras de guarda:
- Só fala com endereço de loopback (127.0.0.0/8 ou ::1), por http: o código de acesso vai
  em texto claro no cabeçalho, e o contrato é de um endereço local.
- Nunca interpreta o PDF que envia: só lê os bytes do arquivo, envia e compara.
- Nenhuma exceção escapa da conferência: erro de conexão vira falha com o prefixo da etapa.
  Só argumento errado (endereço fora do loopback, código fora do formato, intervalo sem
  sentido) levanta ValueError, antes de qualquer conexão.
- Se o servidor recusa uma conexão, o resto não é tentado: cada etapa que falta dá uma linha.
- As mensagens nunca repetem conteúdo do laudo nem o código: dizem a chamada, a situação
  HTTP e o caminho do campo, como os validadores.

Só biblioteca padrão.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import ipaddress
import json
import math
import os
import re
import secrets
import selectors
import string
import sys
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from ia.contrato.acesso import CodigoInvalido, ler_codigo
from ia.contrato.esquema import (
    LIMITE_DE_BYTES, ContratoInvalido, codigo_valido, conferir_contra_catalogo, protocolo_valido,
    validar_catalogo, validar_consulta, validar_saude, validar_versao,
)

# Rotas que um servidor poderia ter para devolver o original. Nenhuma pode existir (8.2).
ROTAS_DO_ORIGINAL = ("/leituras/{p}/original", "/leituras/{p}/original.pdf", "/leituras/{p}/arquivo",
                     "/leituras/{p}/arquivo.pdf", "/leituras/{p}.pdf", "/leituras/{p}/download",
                     "/leituras/{p}/laudo.pdf", "/originais/{p}")

INTERVALO_PADRAO_S = 1.0  # a aplicação consulta a cada 1 ou 2 segundos (8.2)
TEMPO_LIMITE_PADRAO_S = 900.0
PRAZO_DE_CADA_CHAMADA_S = 60.0
# Rotas de um laudo que também exigem o código: conferidas sem código e com código errado, com o
# protocolo do primeiro laudo que recebeu um.
ROTAS_DO_LAUDO = ("/leituras/{p}", "/leituras/{p}/paginas/1.png", "/leituras/{p}/copia-limpa.pdf")

# R28: no envio sem código, o corpo só vai depois que o 401 chegou (ou depois desta espera), em duas
# metades separadas por uma pausa, e a resposta só é lida depois de outra pausa. Servidor que fecha
# sem descartar o corpo manda RST ao receber a primeira metade. No Windows, o RST apaga a resposta já
# recebida (sem a pausa antes de ler, a leitura às vezes ganha a corrida: sondagem sim7-rst). Em
# outros sistemas, a pilha pode entregar a resposta já recebida, mas o segundo envio, depois do
# RST, dá erro: é isso que a pausa entre as metades dá tempo de acontecer.
ESPERA_PELO_401_S = 0.5
PAUSA_ENTRE_AS_METADES_S = 0.1
PAUSA_ANTES_DE_LER_S = 0.1
TAMANHO_DO_CORPO_SEM_CODIGO = 64 * 1024
PEDACO_DO_ENVIO_GRANDE = 1024 * 1024

INICIO_DO_PNG = b"\x89PNG\r\n\x1a\n"
INICIO_DO_PDF = b"%PDF-"
TIPO_JSON = "application/json"

# Ordem dos estados (tabela de escolhas do plano): sem voltar; recusado só a partir de recebido ou abrindo.
ORDEM_DO_DOCUMENTO = {"recebido": 0, "abrindo": 1, "aguardando_leitura": 2, "lendo": 3, "pronto": 4}
RECUSADO_A_PARTIR_DE = ("recebido", "abrindo", "recusado")
ORDEM_DA_PAGINA = {"aguardando": 0, "lendo": 1, "pronta": 2, "falhou": 2}
_PAGINA_TERMINADA = ("pronta", "falhou")
_ESTADOS_FINAIS = ("pronto", "recusado")

_ALFABETO_DO_CODIGO_ERRADO = string.ascii_letters + string.digits
_PAGINA_NA_CONSULTA = re.compile(r"paginas\[[0-9]+\]")


class _SemResposta(Exception):
    """A chamada não teve resposta HTTP inteira (conexão cortada, parada ou recusada)."""


class _SemConexao(_SemResposta):
    """O servidor recusou a conexão: a partir daqui, nada mais é tentado."""


class _ForaDoAr(Exception):
    """O servidor já recusou uma conexão nesta conferência; a etapa que pede outra é interrompida."""


@dataclass(frozen=True)
class _Resposta:
    status: int
    cabecalhos: dict  # nomes em minúsculas
    corpo: bytes

    def tipo(self) -> str:
        """O tipo do Content-Type, sem parâmetros e em minúsculas ("" se não veio)."""
        return self.cabecalhos.get("content-type", "").split(";", 1)[0].strip().lower()


@dataclass(frozen=True)
class _Acompanhamento:
    """`fim`: a consulta que chegou a pronto ou recusado, ou None se o acompanhamento parou antes
    (a falha já foi anotada). `ultima`: a última consulta válida, para conferir os links."""

    fim: dict | None
    ultima: dict | None


_INVALIDO = object()  # corpo que não é JSON (a falha já foi anotada)


def _constante_proibida(nome: str) -> None:
    raise ValueError(f"{nome} não é JSON")


def _segundos(valor: float) -> str:
    return f"{valor:g}".replace(".", ",") + " s"


def _conta_nova() -> str:
    return "conformidade-" + secrets.token_hex(8)


def _pdf_fora_da_lista(tamanho: int = 64) -> bytes:
    """Começa como PDF, mas com bytes sorteados: nunca está na lista de fictícios."""
    return b"%PDF-1.7\n" + secrets.token_bytes(tamanho)


def _codigo_errado(codigo: str) -> str:
    """Um código do mesmo tamanho, sorteado, diferente do certo."""
    while True:
        errado = "".join(secrets.choice(_ALFABETO_DO_CODIGO_ERRADO) for _ in codigo)
        if errado != codigo:
            return errado


def _envio_grande_demais() -> tuple[int, Iterator[bytes]]:
    """LIMITE_DE_BYTES + 1 bytes começando com %PDF-, em pedaços, sem montar tudo na memória."""
    tamanho = LIMITE_DE_BYTES + 1

    def pedacos() -> Iterator[bytes]:
        zeros = bytes(PEDACO_DO_ENVIO_GRANDE)
        yield INICIO_DO_PDF + zeros[len(INICIO_DO_PDF):]
        restante = tamanho - PEDACO_DO_ENVIO_GRANDE
        while restante > 0:
            n = min(PEDACO_DO_ENVIO_GRANDE, restante)
            yield zeros if n == PEDACO_DO_ENVIO_GRANDE else zeros[:n]
            restante -= n

    return tamanho, pedacos()


def _juntar(base: str, chave: object) -> str:
    """Caminho no formato dos validadores: chaves por ponto, índice de lista entre colchetes."""
    if isinstance(chave, int):
        return f"{base}[{chave}]"
    return str(chave) if not base else f"{base}.{chave}"


def _canonico(valor: object) -> str:
    """Texto que só é igual para JSON igual (31 e 31.0 diferem; ordem de chaves não importa)."""
    return json.dumps(valor, sort_keys=True, ensure_ascii=False)


def mudancas_proibidas(anterior: dict, atual: dict) -> list[str]:
    """O que mudou de uma consulta para a seguinte e não podia mudar. As duas já passaram em validar_consulta.

    Documento: recebido, abrindo, aguardando_leitura, lendo, pronto, sem voltar (pode pular);
    recusado só a partir de recebido ou abrindo. Página: aguardando, lendo, pronta ou falhou,
    sem voltar, e pronta e falhou não mudam mais. O número de páginas não muda, e os itens de
    uma página pronta também não.
    """
    erros: list[str] = []
    de, para = anterior["estado"], atual["estado"]
    if para == "recusado":
        if de not in RECUSADO_A_PARTIR_DE:
            erros.append(f"estado do documento foi de {de} para recusado (recusa só a partir de recebido ou abrindo)")
    elif de == "recusado" or ORDEM_DO_DOCUMENTO[para] < ORDEM_DO_DOCUMENTO[de]:
        erros.append(f"estado do documento voltou de {de} para {para}")

    paginas_antes, paginas_agora = anterior.get("paginas"), atual.get("paginas")
    if not (isinstance(paginas_antes, list) and isinstance(paginas_agora, list)):
        return erros
    if len(paginas_antes) != len(paginas_agora):
        erros.append(f"o número de páginas mudou de {len(paginas_antes)} para {len(paginas_agora)}")
        return erros
    for antes, agora in zip(paginas_antes, paginas_agora):
        numero, e_antes, e_agora = agora["numero"], antes["estado"], agora["estado"]
        if (e_antes in _PAGINA_TERMINADA and e_agora != e_antes) or ORDEM_DA_PAGINA[e_agora] < ORDEM_DA_PAGINA[e_antes]:
            erros.append(f"página {numero} foi de {e_antes} para {e_agora}")
        elif e_antes == "pronta" and _canonico(agora["itens"]) != _canonico(antes["itens"]):
            erros.append(f"os itens da página {numero} mudaram depois de pronta")
    return erros


def _aponta_para_o_servidor(texto: str) -> bool:
    return texto.startswith(("/leituras", "/originais"))


def textos_que_parecem_link(consulta: dict, protocolo: str) -> list[str]:
    """Os caminhos (no formato dos validadores) dos textos da consulta que parecem link e não são
    o link da cópia limpa nem o de uma página deste protocolo.

    Em toda a consulta, parece link o texto que traz o protocolo sem ser só ele (link relativo,
    absoluto, ou até um dos links permitidos escrito com o endereço na frente). Fora dos itens,
    também todo texto que começa com /. Dentro dos itens (paginas[i].itens) está o que foi lido
    do laudo, e unidade de laboratório pode começar com barra ("/mm³", "/µL"): lá, texto com
    barra no começo só é acusado se começa com /leituras ou /originais.
    """
    permitidos = {f"/leituras/{protocolo}/copia-limpa.pdf"}
    paginas = consulta.get("paginas")
    if isinstance(paginas, list):
        permitidos.update(f"/leituras/{protocolo}/paginas/{n}.png" for n in range(1, len(paginas) + 1))
    achados: list[str] = []

    def andar(valor: object, caminho: str, no_item: bool) -> None:
        if isinstance(valor, dict):
            for chave, dentro in valor.items():
                entra_no_item = no_item or (chave == "itens" and _PAGINA_NA_CONSULTA.fullmatch(caminho) is not None)
                andar(dentro, _juntar(caminho, chave), entra_no_item)
        elif isinstance(valor, list):
            for indice, dentro in enumerate(valor):
                andar(dentro, _juntar(caminho, indice), no_item)
        elif isinstance(valor, str) and valor not in permitidos and valor != protocolo:
            if protocolo in valor or (valor.startswith("/") and (not no_item or _aponta_para_o_servidor(valor))):
                achados.append(caminho)

    andar(consulta, "", False)
    return achados


def _endereco(url_base: str) -> tuple[str, int]:
    """(host, porta) de uma URL http em loopback, sem caminho. ValueError, sem repetir a URL, se não for."""
    partes = urlsplit(url_base)
    exemplo = "use, por exemplo, http://127.0.0.1:8120"
    if partes.scheme != "http":
        raise ValueError(f"a URL precisa começar com http:// ({exemplo})")
    if partes.username is not None or partes.password is not None or partes.query or partes.fragment:
        raise ValueError(f"a URL não pode ter usuário, senha, consulta nem fragmento ({exemplo})")
    if partes.path not in ("", "/"):
        raise ValueError(f"a URL não pode ter caminho: os links do contrato partem da raiz ({exemplo})")
    try:
        loopback = partes.hostname is not None and ipaddress.ip_address(partes.hostname).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        raise ValueError(f"a conformidade só fala com endereço de loopback, escrito como número ({exemplo})")
    try:
        porta = partes.port
    except ValueError:
        raise ValueError(f"a porta da URL precisa ser número de 0 a 65535 ({exemplo})") from None
    return partes.hostname, 80 if porta is None else porta


def _numero_positivo(nome: str, valor: object) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor) or valor <= 0:
        raise ValueError(f"{nome} precisa ser número finito maior que zero")
    return float(valor)


class _Conferencia:
    """Uma rodada da conformidade contra um servidor. As falhas ficam em `falhas`, na ordem."""

    def __init__(self, host: str, porta: int, codigo: str, intervalo_s: float, tempo_limite_s: float):
        self._host = host
        self._porta = porta
        self._codigo = codigo
        self._intervalo_s = intervalo_s
        self._tempo_limite_s = tempo_limite_s
        self._fora_do_ar = False
        self._acesso_do_laudo_conferido = False
        self._catalogo: dict | None = None
        self.falhas: list[str] = []

    # Falhas e etapas.

    def _falhar(self, prefixo: str, texto: str) -> None:
        self.falhas.append(f"{prefixo} {texto}")

    def _etapa(self, prefixo: str, funcao: Callable, *argumentos: object) -> None:
        """Roda uma etapa. Nenhuma exceção escapa: servidor fora do ar ou erro inesperado vira falha da etapa."""
        antes = len(self.falhas)
        try:
            funcao(*argumentos)
        except _ForaDoAr:
            if len(self.falhas) == antes:
                self._falhar(prefixo, "não conferido: o servidor não aceitou conexão")
        except Exception as erro:  # um defeito daqui não pode passar por servidor conforme
            self._falhar(prefixo, f"erro inesperado na conferência ({type(erro).__name__})")

    # HTTP.

    def _autorizacao(self) -> list[tuple[str, str]]:
        return [("Authorization", f"Bearer {self._codigo}")]

    def _chamar(self, metodo: str, caminho: str, cabecalhos: Iterable[tuple[str, str]] = (),
                corpo: bytes | tuple[int, Iterable[bytes]] | None = None, *, sondar_r28: bool = False) -> _Resposta:
        """Uma chamada numa conexão nova, com prazo de PRAZO_DE_CADA_CHAMADA_S por operação.

        `corpo` são bytes ou (tamanho, pedaços); o Content-Length vai sempre que há corpo. Com
        `sondar_r28` (corpo em bytes), o corpo só vai depois que a resposta começa a chegar (ou
        depois de ESPERA_PELO_401_S), em duas metades separadas por PAUSA_ENTRE_AS_METADES_S, e a
        resposta só é lida PAUSA_ANTES_DE_LER_S depois. Levanta _ForaDoAr, _SemConexao ou _SemResposta.
        """
        if self._fora_do_ar:
            raise _ForaDoAr
        em_metades = False
        if isinstance(corpo, (bytes, bytearray)):
            tamanho, pedacos = len(corpo), [bytes(corpo)]
            if sondar_r28:
                metade = tamanho // 2
                pedacos, em_metades = [bytes(corpo[:metade]), bytes(corpo[metade:])], True
        elif corpo is not None:
            tamanho, pedacos = corpo
        else:
            tamanho, pedacos = None, None
        conexao = http.client.HTTPConnection(self._host, self._porta, timeout=PRAZO_DE_CADA_CHAMADA_S)
        try:
            try:
                conexao.connect()
            except OSError as erro:
                self._fora_do_ar = True
                raise _SemConexao(f"o servidor não aceitou a conexão ({type(erro).__name__})") from None
            try:
                conexao.putrequest(metodo, caminho)
                for nome, valor in cabecalhos:
                    conexao.putheader(nome, valor)
                if tamanho is not None:
                    conexao.putheader("Content-Length", str(tamanho))
                conexao.endheaders()
                if pedacos is not None:
                    if em_metades:
                        with selectors.DefaultSelector() as seletor:
                            seletor.register(conexao.sock, selectors.EVENT_READ)
                            seletor.select(ESPERA_PELO_401_S)
                    for indice, pedaco in enumerate(pedacos):
                        if em_metades and indice > 0:
                            time.sleep(PAUSA_ENTRE_AS_METADES_S)  # o RST chega antes da segunda metade
                        conexao.send(pedaco)
                    if em_metades:
                        time.sleep(PAUSA_ANTES_DE_LER_S)
                resposta = conexao.getresponse()
                dados = resposta.read()
            except (OSError, http.client.HTTPException) as erro:
                raise _SemResposta(f"sem resposta ({type(erro).__name__})") from None
            return _Resposta(resposta.status, {n.lower(): v for n, v in resposta.getheaders()}, dados)
        finally:
            conexao.close()

    def _ler_json(self, prefixo: str, descricao: str, resposta: _Resposta) -> object:
        """O JSON do corpo, ou _INVALIDO. Content-Type fora de application/json também é falha."""
        if not resposta.cabecalhos.get("content-type", "").lower().startswith(TIPO_JSON):
            self._falhar(prefixo, f"{descricao}: Content-Type não começa com {TIPO_JSON}")
        try:
            return json.loads(resposta.corpo.decode("utf-8"), parse_constant=_constante_proibida)
        except (ValueError, RecursionError):  # UnicodeDecodeError e JSONDecodeError são ValueError
            self._falhar(prefixo, f"{descricao}: o corpo não é JSON válido em UTF-8")
            return _INVALIDO

    # As etapas.

    def _acesso(self) -> None:
        errado = _codigo_errado(self._codigo)
        for metodo, rota in (("GET", "/saude"), ("GET", "/versao"), ("GET", "/catalogo"), ("POST", "/leituras")):
            for descricao, cabecalhos in (("sem código", []), ("com código errado", [("Authorization", f"Bearer {errado}")])):
                corpo = None
                if metodo == "POST":
                    cabecalhos = cabecalhos + [("Conta", _conta_nova())]
                    corpo = _pdf_fora_da_lista(TAMANHO_DO_CORPO_SEM_CODIGO)
                try:
                    resposta = self._chamar(metodo, rota, cabecalhos, corpo, sondar_r28=True)
                except _SemResposta as erro:
                    texto = f"{metodo} {rota} {descricao}: {erro}"
                    if corpo is not None and not isinstance(erro, _SemConexao):
                        texto += ("; o 401 precisa chegar mesmo com o corpo mandado depois do cabeçalho: "
                                  "descarte o corpo antes de fechar (R28)")
                    self._falhar("acesso:", texto)
                    continue
                if resposta.status != 401:
                    self._falhar("acesso:", f"{metodo} {rota} {descricao}: esperado 401, veio {resposta.status}")

    def _acesso_do_laudo(self, protocolo: str) -> None:
        """Consulta, imagem e cópia de um laudo de verdade, sem código e com código errado: todas 401."""
        self._acesso_do_laudo_conferido = True
        errado = _codigo_errado(self._codigo)
        for rota in ROTAS_DO_LAUDO:
            for descricao, cabecalhos in (("sem código", []), ("com código errado", [("Authorization", f"Bearer {errado}")])):
                try:
                    resposta = self._chamar("GET", rota.format(p=protocolo), cabecalhos)
                except _SemResposta as erro:
                    self._falhar("acesso:", f"GET {rota} {descricao}: {erro}")
                    continue
                if resposta.status != 401:
                    self._falhar("acesso:", f"GET {rota} {descricao}: esperado 401, veio {resposta.status}")

    def _pequena(self, prefixo: str, rota: str, validar: Callable[[object], None]) -> object:
        """GET de /saude, /versao ou /catalogo: 200, JSON e o validador. Devolve o objeto, ou None."""
        try:
            resposta = self._chamar("GET", rota, self._autorizacao())
        except _SemResposta as erro:
            self._falhar(prefixo, f"GET {rota}: {erro}")
            return None
        if resposta.status != 200:
            self._falhar(prefixo, f"GET {rota}: esperado 200, veio {resposta.status}")
            return None
        obj = self._ler_json(prefixo, f"GET {rota}", resposta)
        if obj is _INVALIDO:
            return None
        try:
            validar(obj)
        except ContratoInvalido as erro:
            self._falhar(prefixo, f"GET {rota}: fora do contrato: {'; '.join(erro.erros)}")
            return None
        return obj

    def _guardar_catalogo(self) -> None:
        self._catalogo = self._pequena("catalogo:", "/catalogo", validar_catalogo)

    def _conta(self) -> None:
        for descricao, contas in (("sem Conta", []), ("com Conta fora do formato", [("Conta", "com espaco")])):
            try:
                resposta = self._chamar("POST", "/leituras", self._autorizacao() + contas, _pdf_fora_da_lista())
            except _SemResposta as erro:
                self._falhar("conta:", f"POST /leituras {descricao}: {erro}")
                continue
            if resposta.status != 400:
                self._falhar("conta:", f"POST /leituras {descricao}: esperado 400, veio {resposta.status}")

    def _protocolo(self) -> None:
        try:
            resposta = self._chamar("GET", f"/leituras/{uuid.uuid4()}", self._autorizacao())
        except _SemResposta as erro:
            self._falhar("protocolo:", f"consulta de protocolo que não existe: {erro}")
            return
        if resposta.status != 404:
            self._falhar("protocolo:", f"consulta de protocolo que não existe: esperado 404, veio {resposta.status}")

    def _enviar(self, prefixo: str, corpo: bytes | tuple[int, Iterable[bytes]]) -> str | None:
        """POST /leituras com uma Conta nova: 202 com protocolo válido. Devolve o protocolo, ou None."""
        try:
            resposta = self._chamar("POST", "/leituras", self._autorizacao() + [("Conta", _conta_nova())], corpo)
        except _SemResposta as erro:
            self._falhar(prefixo, f"envio: {erro}")
            return None
        if resposta.status != 202:
            self._falhar(prefixo, f"envio: esperado 202, veio {resposta.status}")
            return None
        obj = self._ler_json(prefixo, "envio", resposta)
        if obj is _INVALIDO:
            return None
        protocolo = obj.get("protocolo") if isinstance(obj, dict) else None
        if not protocolo_valido(protocolo):
            self._falhar(prefixo, "envio: a resposta não traz protocolo em UUID 4 minúsculo")
            return None
        return protocolo

    def _acompanhar(self, prefixo: str, protocolo: str, original: bytes | None, rotulo: str) -> _Acompanhamento:
        """Consulta a cada intervalo até pronto ou recusado, ou até o tempo limite.

        Toda consulta precisa ser 200, JSON válido no contrato, do mesmo protocolo, e só andar
        para a frente (mudancas_proibidas). Ao primeiro problema, anota e para. Na primeira
        consulta em que cada página aparece, confere a imagem; na primeira com documento, a cópia limpa.
        """
        inicio = time.monotonic()
        anterior: dict | None = None
        paginas_vistas: set[int] = set()
        copia_vista = False
        while True:
            try:
                resposta = self._chamar("GET", f"/leituras/{protocolo}", self._autorizacao())
            except _SemResposta as erro:
                self._falhar(prefixo, f"consulta: {erro}")
                return _Acompanhamento(None, anterior)
            if resposta.status != 200:
                self._falhar(prefixo, f"consulta: esperado 200, veio {resposta.status}")
                return _Acompanhamento(None, anterior)
            consulta = self._ler_json(prefixo, "consulta", resposta)
            if consulta is _INVALIDO:
                return _Acompanhamento(None, anterior)
            try:
                validar_consulta(consulta)
            except ContratoInvalido as erro:
                self._falhar(prefixo, f"consulta fora do contrato: {'; '.join(erro.erros)}")
                return _Acompanhamento(None, anterior)
            if consulta["protocolo"] != protocolo:
                self._falhar(prefixo, "consulta: veio com outro protocolo")
                return _Acompanhamento(None, anterior)
            proibidas = [] if anterior is None else mudancas_proibidas(anterior, consulta)
            if proibidas:
                self._falhar(prefixo, f"consulta: {'; '.join(proibidas)}")
                return _Acompanhamento(None, anterior)
            anterior = consulta

            for pagina in consulta.get("paginas", []):
                if pagina["numero"] not in paginas_vistas:
                    paginas_vistas.add(pagina["numero"])
                    self._conferir_imagem(pagina["imagem"], pagina["numero"], original, rotulo)
            if "documento" in consulta and not copia_vista:
                copia_vista = True
                self._conferir_copia(consulta["documento"]["copia_limpa"], original, rotulo)

            if consulta["estado"] in _ESTADOS_FINAIS:
                return _Acompanhamento(consulta, consulta)
            if time.monotonic() - inicio >= self._tempo_limite_s:
                self._falhar(prefixo, f"não chegou a pronto nem a recusado em {_segundos(self._tempo_limite_s)} "
                                      f"(último estado: {consulta['estado']})")
                return _Acompanhamento(None, consulta)
            time.sleep(self._intervalo_s)

    def _conferir_imagem(self, link: str, numero: int, original: bytes | None, rotulo: str) -> None:
        descricao = f"{rotulo}, página {numero}"
        try:
            resposta = self._chamar("GET", link, self._autorizacao())
        except _SemResposta as erro:
            self._falhar("imagem:", f"{descricao}: {erro}")
            return
        if resposta.status != 200:
            self._falhar("imagem:", f"{descricao}: esperado 200, veio {resposta.status}")
            return
        if resposta.tipo() != "image/png":
            self._falhar("imagem:", f"{descricao}: Content-Type não é image/png")
        if not resposta.corpo.startswith(INICIO_DO_PNG):
            self._falhar("imagem:", f"{descricao}: não começa como PNG")
        if original is not None and resposta.corpo == original:
            self._falhar("imagem:", f"{descricao}: é o próprio original")
        elif original and original in resposta.corpo:
            self._falhar("imagem:", f"{descricao}: contém os bytes do original")

    def _conferir_copia(self, link: str, original: bytes | None, rotulo: str) -> None:
        try:
            resposta = self._chamar("GET", link, self._autorizacao())
        except _SemResposta as erro:
            self._falhar("copia:", f"{rotulo}: {erro}")
            return
        if resposta.status != 200:
            self._falhar("copia:", f"{rotulo}: esperado 200, veio {resposta.status}")
            return
        if resposta.tipo() != "application/pdf":
            self._falhar("copia:", f"{rotulo}: Content-Type não é application/pdf")
        if not resposta.corpo.startswith(INICIO_DO_PDF):
            self._falhar("copia:", f"{rotulo}: não começa com %PDF-")
        if original is not None and hashlib.sha256(resposta.corpo).digest() == hashlib.sha256(original).digest():
            self._falhar("copia:", f"{rotulo}: tem o mesmo SHA-256 do original")
        elif original and original in resposta.corpo:
            self._falhar("copia:", f"{rotulo}: contém os bytes do original")

    def _recusa(self, prefixo: str, corpo: bytes | tuple[int, Iterable[bytes]], esperada: str) -> None:
        """Envio que precisa terminar recusado com o motivo `esperado`."""
        protocolo = self._enviar(prefixo, corpo)
        if protocolo is None:
            return
        original = corpo if isinstance(corpo, bytes) else None
        fim = self._acompanhar(prefixo, protocolo, original, f"envio da etapa {prefixo[:-1]}").fim
        if fim is None:
            return
        if fim["estado"] != "recusado":
            self._falhar(prefixo, f"terminou em {fim['estado']}, esperado recusado com {esperada}")
        elif fim["recusa"] != esperada:
            self._falhar(prefixo, f"recusado com {fim['recusa']}, esperado {esperada}")

    def _laudos(self, pasta: Path) -> list[Path]:
        """Os .pdf da própria pasta (sem subpastas), em ordem de nome. Pasta sem nenhum é falha."""
        try:
            arquivos = sorted((p for p in pasta.iterdir() if p.suffix.lower() == ".pdf" and p.is_file()),
                              key=lambda p: p.name)
        except OSError as erro:
            self._falhar("laudos:", f"não deu para ler a pasta {pasta} ({type(erro).__name__})")
            return []
        if not arquivos:
            self._falhar("laudos:", f"nenhum arquivo .pdf em {pasta}")
        return arquivos

    def _laudo(self, arquivo: Path) -> None:
        prefixo = f"laudo {arquivo.name}:"
        try:
            original = arquivo.read_bytes()
        except OSError as erro:
            self._falhar(prefixo, f"não deu para ler o arquivo ({type(erro).__name__})")
            return
        protocolo = self._enviar(prefixo, original)
        if protocolo is None:
            return
        acompanhamento = self._acompanhar(prefixo, protocolo, original, arquivo.name)
        fim = acompanhamento.fim
        if fim is not None:
            if fim["estado"] != "pronto":
                self._falhar(prefixo, f"terminou em recusado ({fim['recusa']}), esperado pronto")
            elif self._catalogo is None:
                self._falhar(prefixo, "não conferido contra o catálogo: o /catalogo não passou")
            else:
                erros = conferir_contra_catalogo(fim, self._catalogo)
                if erros:
                    self._falhar(prefixo, f"fora do catálogo: {'; '.join(erros)}")
        if not self._acesso_do_laudo_conferido:  # com o primeiro laudo que recebeu protocolo
            self._acesso_do_laudo(protocolo)
        self._original(protocolo, original, arquivo.name, acompanhamento.ultima)

    def _original(self, protocolo: str, original: bytes, rotulo: str, consulta: dict | None) -> None:
        """Nenhuma rota devolve o original, e a consulta não aponta para outro lugar."""
        for rota in ROTAS_DO_ORIGINAL:
            try:
                resposta = self._chamar("GET", rota.format(p=protocolo), self._autorizacao())
            except _SemResposta as erro:
                self._falhar("original:", f"{rotulo}: GET {rota}: {erro}")
                continue
            if resposta.status not in (404, 405):
                self._falhar("original:", f"{rotulo}: GET {rota}: esperado 404 ou 405, veio {resposta.status}")
            if original and original in resposta.corpo:
                self._falhar("original:", f"{rotulo}: GET {rota} devolveu os bytes do original")
        if consulta is not None:
            for caminho in textos_que_parecem_link(consulta, protocolo):
                self._falhar("original:", f"{rotulo}: {caminho} na consulta parece link e não é o da cópia "
                                          "limpa nem o de uma página")

    def rodar(self, pasta: Path) -> list[str]:
        self._etapa("acesso:", self._acesso)
        self._etapa("saude:", self._pequena, "saude:", "/saude", validar_saude)
        self._etapa("versao:", self._pequena, "versao:", "/versao", validar_versao)
        self._etapa("catalogo:", self._guardar_catalogo)
        self._etapa("conta:", self._conta)
        self._etapa("protocolo:", self._protocolo)
        self._etapa("tipo:", self._recusa, "tipo:", b"GIF89a" + secrets.token_bytes(32), "tipo_nao_aceito")
        self._etapa("lista:", self._recusa, "lista:", _pdf_fora_da_lista(), "fora_da_lista_de_ficticios")
        self._etapa("tamanho:", self._recusa, "tamanho:", _envio_grande_demais(), "grande_demais")
        for arquivo in self._laudos(pasta):
            self._etapa(f"laudo {arquivo.name}:", self._laudo, arquivo)
        if not self._acesso_do_laudo_conferido and not self._fora_do_ar:
            self._falhar("acesso:", "consulta, imagem e cópia sem código não conferidas: nenhum laudo recebeu protocolo")
        return list(dict.fromkeys(self.falhas))  # a mesma falha repetida entre consultas sai uma vez


def rodar_conformidade(url_base: str, codigo_de_acesso: str, pasta_de_laudos: Path, *,
                       intervalo_s: float = INTERVALO_PADRAO_S,
                       tempo_limite_s: float = TEMPO_LIMITE_PADRAO_S) -> list[str]:
    """Confere o servidor em `url_base` contra a Parte 1 do contrato. Lista vazia quer dizer conforme.

    Cada falha é um texto que começa com o prefixo da etapa (ver o começo do módulo). Erro de
    conexão vira falha; argumento errado (URL que não é http em loopback, código fora do
    formato, intervalo ou tempo limite que não são números finitos maiores que zero) levanta
    ValueError, antes de qualquer conexão, sem repetir a URL nem o código.
    """
    host, porta = _endereco(url_base)
    if not isinstance(codigo_de_acesso, str) or not codigo_valido(codigo_de_acesso):
        raise ValueError("o código de acesso precisa ter de 32 a 256 caracteres em [A-Za-z0-9_.+/=-]")
    intervalo_s = _numero_positivo("intervalo_s", intervalo_s)
    tempo_limite_s = _numero_positivo("tempo_limite_s", tempo_limite_s)
    return _Conferencia(host, porta, codigo_de_acesso, intervalo_s, tempo_limite_s).rodar(Path(pasta_de_laudos))


# Linha de comando.

def _opcao_positiva(texto: str) -> float:
    try:
        valor = float(texto)
    except ValueError:
        valor = math.nan
    if not math.isfinite(valor) or valor <= 0:
        raise argparse.ArgumentTypeError("precisa ser número maior que zero")
    return valor


def _analisador() -> argparse.ArgumentParser:
    analisador = argparse.ArgumentParser(
        prog="python -m ia.contrato.conformidade", add_help=False, allow_abbrev=False,
        description="Confere se um servidor de pé cumpre a Parte 1 do contrato do módulo de ingestão. O código "
                    "de acesso vem da variável INGESTAO_CODIGO ou do arquivo apontado por "
                    "INGESTAO_CODIGO_ARQUIVO (exatamente uma das duas). Só fala com endereço de loopback.")
    analisador.add_argument("-h", "--help", action="help", help="mostra esta ajuda e sai")
    analisador.add_argument("--url", required=True, help="endereço do servidor, por exemplo http://127.0.0.1:8120")
    analisador.add_argument("--laudos", type=Path, required=True,
                            help="pasta com os PDFs fictícios a enviar (só os .pdf da própria pasta, sem subpastas)")
    analisador.add_argument("--intervalo", type=_opcao_positiva, default=INTERVALO_PADRAO_S,
                            help="segundos entre consultas (padrão: %(default)s)")
    analisador.add_argument("--tempo-limite", type=_opcao_positiva, default=TEMPO_LIMITE_PADRAO_S,
                            help="segundos de espera por envio até pronto ou recusado (padrão: %(default)s)")
    return analisador


def _erro(texto: str) -> None:
    print(f"Erro: {texto}", file=sys.stderr, flush=True)


def principal(argv: list[str] | None = None) -> int:
    """Roda a conformidade e imprime cada falha numa linha e, no fim, CONFORME ou NÃO CONFORME.

    Saída 0 só se conforme; 1 se não conforme; 2 se a configuração está errada (opção,
    código de acesso ou URL), sem tentar conexão nenhuma.
    """
    # Terminal do Windows sem modo UTF-8 (cp1252, cp850): caractere que não cabe vira "?", sem derrubar nada.
    for fluxo in (sys.stdout, sys.stderr):
        reconfigurar = getattr(fluxo, "reconfigure", None)
        if reconfigurar is not None:
            try:
                reconfigurar(errors="replace")
            except (OSError, ValueError):
                pass

    try:
        opcoes = _analisador().parse_args(argv)
    except SystemExit as saida:  # ajuda (0) ou opção errada (2, com a mensagem do argparse)
        return saida.code if isinstance(saida.code, int) else 0 if saida.code is None else 2

    try:
        codigo = ler_codigo(os.environ)
    except CodigoInvalido as erro:  # a mensagem nunca repete o código nem o conteúdo do arquivo
        _erro(f"{erro}. Use o mesmo código com que o servidor subiu.")
        return 2

    try:
        falhas = rodar_conformidade(opcoes.url, codigo, opcoes.laudos, intervalo_s=opcoes.intervalo,
                                    tempo_limite_s=opcoes.tempo_limite)
    except ValueError as erro:  # URL fora do loopback ou mal escrita; a mensagem não repete a URL
        _erro(str(erro))
        return 2

    for falha in falhas:
        print(falha, flush=True)
    if falhas:
        print(f"NÃO CONFORME: {len(falhas)} falhas", flush=True)  # o texto da tarefa, mesmo com 1
        return 1
    print("CONFORME", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(principal())
