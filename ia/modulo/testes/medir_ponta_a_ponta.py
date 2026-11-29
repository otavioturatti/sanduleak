"""Medidor de ponta a ponta do módulo de ingestão (Tarefa 12 do plano do módulo).

Roda na máquina pequena, no Python 3.10 do hospedeiro (fora do contêiner), contra o módulo de pé em
http://127.0.0.1:8080, chamado pelo roteiro do teste na nuvem (Tarefa 13). Manda os laudos fictícios
de um lote um por vez, cada um só depois de o anterior terminar, acompanha cada envio até pronto ou
recusado, confere toda consulta contra o contrato (ia/contrato/esquema.py, que é a régua) e resume os
tempos pelo protocolo de testes (D86): média separada para página cheia (9 exames ou mais) e curta,
mais o pior caso, sem mediana.

    python3 -m ia.modulo.testes.medir_ponta_a_ponta --url http://127.0.0.1:8080 \\
        --codigo-arquivo /dev/shm/modulo/codigo --lote PASTA_DOS_PDFS \\
        --registro poc/testes/lotes/L-20261121-04.json --rodada R-20261124-610 \\
        --quadros PASTA/quadros/L-20261121-04/200 --saida PASTA/R-20261124-610.json --aquecimento

Sem --codigo-arquivo, o código vem de INGESTAO_CODIGO ou do arquivo apontado por
INGESTAO_CODIGO_ARQUIVO (exatamente uma das duas), como na conformidade. O arquivo do código nunca
pode estar dentro do repositório.

Imprime uma linha por laudo, uma linha por falha e, por último,
    RESULTADO MÓDULO PONTA A PONTA: rodada=<R> documentos=<n> prontos=<n> falhas=<n>
Devolve 0 só sem falha; 1 com falha; 2 se a configuração está errada (nada é mandado).

Falha é: laudo que não terminou pronto, laudo pronto com página que falhou na leitura (que também sai
das médias), consulta fora do contrato, estado que voltou, itens de página pronta que mudaram, imagem
que não baixou ou não é PNG, /versao do fim fora do contrato, versão da caixa conhecida no início e
diferente no fim, e toda diferença entre as imagens servidas e os quadros gravados pela caixa
(comparar_com_quadros, com a versão da caixa lida no fim). Um por vez quer dizer um por vez: o primeiro
laudo que não termina (pronto ou recusado) para a rodada, e o registro diz qual, por quê e o que não foi
mandado.

--intervalo (padrão 0,5 s) é o tempo entre consultas; vai para o registro e para o resumo, ao lado dos
tempos, porque o erro de ms_primeira_imagem e de ms_pronto chega a um intervalo.

Medida dos tempos: ver MEDIDA_DOS_TEMPOS.

Regras de guarda:
- Só fala com endereço de loopback, por http: o código vai em texto claro no cabeçalho.
- Só manda PDF da lista de fictícios (ia.comum.ficticios), e o lote inteiro é conferido contra o
  registro antes do primeiro envio.
- Nunca imprime nem grava o código, a conta, nome de paciente nem valor de exame. Os textos vistos
  (paciente, laboratório e impresso.valor) ficam só na memória; no registro da rodada saem como
  contagem e impressões (tamanho e SHA-256), e o modo `procurar` os acha pelas impressões.
- Imagem é comparada pelos pontos decodificados, nunca pelos bytes do arquivo (R23): o zlib muda de
  ambiente para ambiente.
- Uma rodada não sobrescreve outra: --saida que já existe para antes de qualquer envio.
- O corpo de uma resposta 401 nunca é lido (R28).

A busca dos textos vistos no registro do serviço (docker logs), depois das rodadas:

    python3 -m ia.modulo.testes.medir_ponta_a_ponta procurar --log servico.log --rodadas R-610.json R-620.json

imprime uma linha `ACHADO tipo=<paciente|laboratorio|valor> sha256=<começo>` por achado e, no fim,
`TEXTOS VISTOS NO REGISTRO DO SERVIÇO: impressoes=<n> achados=<k>`; devolve 0 só com algum texto para
procurar e nenhum achado. Procura cada texto de 4 caracteres ou mais, em UTF-8 e na forma escapada do
JSON; texto só numérico precisa de fronteira (nenhum dígito nem ponto encostado) e não conta dentro de
um protocolo (UUID) nem de um hash hexadecimal de 32 caracteres ou mais. Texto mais curto não é
procurado: fica só contado em `curtos_nao_procurados`.

Só biblioteca padrão, mais ia.contrato.esquema, ia.comum.ficticios, ia.comum.pontos e ia.modulo.imagens.
"""
from __future__ import annotations

import argparse
import bisect
import datetime
import hashlib
import http.client
import ipaddress
import json
import math
import os
import re
import secrets
import struct
import sys
import time
import zlib
from pathlib import Path
from urllib.parse import urlsplit

from ia.comum.ficticios import esta_na_lista
from ia.comum.pontos import LADO_MAXIMO, PONTOS_MAXIMOS, FormatoInvalido, ler_quadros
from ia.contrato.esquema import (ContratoInvalido, codigo_valido, conta_valida, protocolo_valido, validar_consulta,
                                 validar_versao)
from ia.modulo.imagens import pontos_para_png

QUEM_RODOU = "laço de tarefas, fila modulo"
CENARIO = "C2: quente, um documento por vez"
LIMIAR_DE_PAGINA_CHEIA = 9
CRITERIO = ("página cheia: 9 exames ou mais no registro do lote; curta: menos de 9. Entram nas médias e no pior "
            "caso só os documentos que terminaram prontos com todas as páginas lidas; ficam fora, contados em "
            "fora_das_contas, o que não terminou pronto e o pronto com alguma página que falhou na leitura (o tempo "
            "de uma falha não é o de uma leitura). resolucao_ms é o intervalo entre consultas: o erro de "
            "ms_primeira_imagem e de ms_pronto chega a ele. Sem mediana (protocolo de testes).")
MEDIDA_DOS_TEMPOS = ("Milissegundos pelo relógio monotônico, desde o começo do envio (antes de abrir a conexão). "
                     "ms_aceite: até a resposta 202. ms_primeira_imagem: até a primeira consulta que traz documento "
                     "(dali em diante as imagens das páginas existem). ms_pronto: até a consulta que mostra pronto. "
                     "Os dois últimos têm a resolução do intervalo entre consultas.")
INTERVALO_PADRAO_S = 0.5
PRAZO_PADRAO_S = 900.0
PRAZO_DE_CADA_CHAMADA_S = 60.0
TETO_DO_JSON = 16 * 1024 * 1024
TETO_DO_PNG = 64 * 1024 * 1024
MAXIMO_DE_ERROS_GUARDADOS = 20
TAMANHO_MINIMO_DO_TEXTO = 4
TETO_DO_TAMANHO_PROCURADO = 64 * 1024
FORMATO_DOS_QUADROS = "SDLKPX01"
ENDERECO_DOS_METADADOS = ("169.254.169.254", 80)
DESCONHECIDA = "desconhecida"  # versão que o módulo informa antes de a caixa ou a leitura responderem
TIPOS_DE_TEXTO = ("paciente", "laboratorio", "valor")
VARIAVEL = "INGESTAO_CODIGO"
VARIAVEL_ARQUIVO = "INGESTAO_CODIGO_ARQUIVO"
RAIZ_DO_REPOSITORIO = Path(__file__).resolve().parents[3]

# Ordem dos estados, como em ia/contrato/conformidade.py: sem voltar; recusado só a partir de recebido ou abrindo.
ORDEM_DO_DOCUMENTO = {"recebido": 0, "abrindo": 1, "aguardando_leitura": 2, "lendo": 3, "pronto": 4}
RECUSADO_A_PARTIR_DE = ("recebido", "abrindo", "recusado")
ORDEM_DA_PAGINA = {"aguardando": 0, "lendo": 1, "pronta": 2, "falhou": 2}
PAGINA_TERMINADA = ("pronta", "falhou")
ESTADOS_FINAIS = ("pronto", "recusado")

_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_SHA256 = re.compile(r"[0-9a-fA-F]{64}")
_RODADA = re.compile(r"R-[0-9]{8}-[0-9]{2,4}")
_NOME_NOS_METADADOS = re.compile(r"[a-z0-9-]{1,64}")
# Texto só numérico (valor de exame como 4500, 13,2 ou 4.500,3): na busca, exige fronteira.
_SO_NUMERO = re.compile(r"[-+]?[0-9]+(?:[.,][0-9]+)*")
_COLADOS = frozenset(b"0123456789.")  # o que não pode encostar num texto só numérico achado
# Onde um número casa por acaso: protocolo (UUID 8-4-4-4-12) e hash hexadecimal de 32 caracteres ou mais.
_UUID = re.compile(rb"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_HEXADECIMAL_LONGO = re.compile(rb"[0-9a-fA-F]{32,}")

_ASSINATURA_DO_PNG = b"\x89PNG\r\n\x1a\n"
_BLOCOS_CRITICOS_CONHECIDOS = (b"IHDR", b"PLTE", b"IDAT", b"IEND")


def _inteiro(valor: object) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _numero_positivo(nome: str, valor: object) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor) or valor <= 0:
        raise ValueError(f"{nome} precisa ser número finito maior que zero")
    return float(valor)


def _canonico(valor: object) -> str:
    return json.dumps(valor, sort_keys=True, ensure_ascii=False)


def _constante_proibida(nome: str) -> None:
    raise ValueError(f"{nome} não é JSON")


def _agora_utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ms(inicio: float) -> float:
    return round((time.monotonic() - inicio) * 1000, 1)


# Endereço e HTTP.

def _endereco(url: str) -> tuple[str, int]:
    """(host, porta) de uma URL http em loopback, sem caminho. ValueError, sem repetir a URL, se não for."""
    partes = urlsplit(url) if isinstance(url, str) else None
    exemplo = "use, por exemplo, http://127.0.0.1:8080"
    if partes is None or partes.scheme != "http":
        raise ValueError(f"a URL precisa começar com http:// ({exemplo})")
    if (partes.username is not None or partes.password is not None or partes.query or partes.fragment
            or partes.path not in ("", "/")):
        raise ValueError(f"a URL não pode ter usuário, senha, caminho, consulta nem fragmento ({exemplo})")
    try:
        loopback = partes.hostname is not None and ipaddress.ip_address(partes.hostname).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        raise ValueError(f"o medidor só fala com endereço de loopback, escrito como número ({exemplo})")
    try:
        porta = partes.port
    except ValueError:
        raise ValueError(f"a porta da URL precisa ser número de 0 a 65535 ({exemplo})") from None
    return partes.hostname, 80 if porta is None else porta


class _SemResposta(Exception):
    """A chamada não teve resposta HTTP inteira. A mensagem é só o nome do erro."""


def _chamar(host: str, porta: int, codigo: str, metodo: str, caminho: str, corpo: bytes | None = None,
            cabecalhos=(), teto: int = TETO_DO_JSON) -> tuple[int, str, bytes | None]:
    """Uma chamada numa conexão nova. Devolve (status, tipo sem parâmetros, corpo); corpo None se passou do teto.

    O corpo de um 401 nunca é lido (R28): volta vazio. Levanta _SemResposta.
    """
    conexao = http.client.HTTPConnection(host, porta, timeout=PRAZO_DE_CADA_CHAMADA_S)
    try:
        try:
            conexao.putrequest(metodo, caminho, skip_accept_encoding=True)
            conexao.putheader("Authorization", "Bearer " + codigo)
            for nome, valor in cabecalhos:
                conexao.putheader(nome, valor)
            if corpo is not None:
                conexao.putheader("Content-Length", str(len(corpo)))
            conexao.endheaders(corpo)
            resposta = conexao.getresponse()
            tipo = (resposta.getheader("Content-Type") or "").split(";", 1)[0].strip().lower()
            if resposta.status == 401:
                return 401, tipo, b""
            dados = resposta.read(teto + 1)
        except (OSError, http.client.HTTPException) as erro:
            raise _SemResposta(type(erro).__name__) from None
        return resposta.status, tipo, (dados if len(dados) <= teto else None)
    finally:
        conexao.close()


# PNG pelos pontos (R23).

class PngInvalido(ValueError):
    """Imagem que não é exatamente um PNG RGB de 8 bits sem entrelaçar. A mensagem é um motivo curto."""


def _desfiltrar(filtro: int, linha: bytes, anterior: bytes) -> bytes:
    """Desfaz o filtro 1 a 4 de uma linha, com 3 bytes por ponto. Caminho lento: o módulo só grava o filtro 0."""
    atual = bytearray(linha)
    for i in range(len(atual)):
        a = atual[i - 3] if i >= 3 else 0
        b = anterior[i]
        if filtro == 1:
            previsto = a
        elif filtro == 2:
            previsto = b
        elif filtro == 3:
            previsto = (a + b) >> 1
        else:
            c = anterior[i - 3] if i >= 3 else 0
            p = a + b - c
            pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            previsto = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
        atual[i] = (atual[i] + previsto) & 0xFF
    return bytes(atual)


def pontos_do_png(dados: bytes) -> tuple[int, int, bytes]:
    """(largura, altura, pontos RGB) de um PNG RGB de 8 bits sem entrelaçar. Levanta PngInvalido.

    Confere assinatura, CRC de cada bloco, IHDR primeiro, IEND no fim sem nada depois, os tetos de
    ia.comum.pontos, e que o fluxo zlib tem exatamente as linhas esperadas (nem uma a mais).
    """
    if not isinstance(dados, (bytes, bytearray)) or not dados.startswith(_ASSINATURA_DO_PNG):
        raise PngInvalido("assinatura")
    posicao = len(_ASSINATURA_DO_PNG)
    ihdr = None
    idat = []
    while True:
        if posicao + 8 > len(dados):
            raise PngInvalido("truncado")
        tamanho, tipo = struct.unpack_from(">I4s", dados, posicao)
        inicio, fim = posicao + 8, posicao + 8 + tamanho
        if fim + 4 > len(dados):
            raise PngInvalido("truncado")
        conteudo = bytes(dados[inicio:fim])
        (crc,) = struct.unpack_from(">I", dados, fim)
        if zlib.crc32(conteudo, zlib.crc32(tipo)) & 0xFFFFFFFF != crc:
            raise PngInvalido("crc")
        posicao = fim + 4
        if ihdr is None:
            if tipo != b"IHDR" or tamanho != 13:
                raise PngInvalido("ihdr")
            ihdr = struct.unpack(">IIBBBBB", conteudo)
        elif tipo == b"IHDR":
            raise PngInvalido("ihdr")
        elif tipo == b"IDAT":
            idat.append(conteudo)
        elif tipo == b"IEND":
            if tamanho:
                raise PngInvalido("iend")  # o IEND não tem conteúdo
            break
        elif tipo == b"PLTE" and idat:
            raise PngInvalido("plte")  # a paleta só vale antes dos dados
        elif not tipo[0] & 0x20 and tipo not in _BLOCOS_CRITICOS_CONHECIDOS:
            raise PngInvalido("bloco_critico")  # bloco crítico que este leitor não sabe ler
    if posicao != len(dados):
        raise PngInvalido("sobra")
    largura, altura, profundidade, cor, compressao, filtragem, entrelacamento = ihdr
    if (profundidade, cor, compressao, filtragem, entrelacamento) != (8, 2, 0, 0, 0):
        raise PngInvalido("formato")
    if not (1 <= largura <= LADO_MAXIMO and 1 <= altura <= LADO_MAXIMO and largura * altura <= PONTOS_MAXIMOS):
        raise PngInvalido("lado")
    passo = largura * 3
    esperado = (passo + 1) * altura
    descompressor = zlib.decompressobj()
    try:
        bruto = descompressor.decompress(b"".join(idat), esperado + 1)
    except zlib.error:
        raise PngInvalido("dados") from None
    if len(bruto) != esperado or not descompressor.eof or descompressor.unused_data:
        raise PngInvalido("dados")
    pontos = bytearray(passo * altura)
    anterior = bytes(passo)
    for y in range(altura):
        base = y * (passo + 1)
        filtro = bruto[base]
        linha = bruto[base + 1:base + 1 + passo]
        if filtro > 4:
            raise PngInvalido("filtro")
        if filtro:
            linha = _desfiltrar(filtro, linha, anterior)
        pontos[y * passo:(y + 1) * passo] = linha
        anterior = linha
    return largura, altura, bytes(pontos)


def sha256_dos_pontos(largura: int, altura: int, pontos: bytes) -> str:
    """Impressão de uma imagem pelos pontos: SHA-256 de largura e altura (4 bytes cada, big-endian) seguidas
    dos pontos RGB, linhas de cima para baixo. Para um quadro, é largura, altura e o corpo."""
    resumo = hashlib.sha256(struct.pack(">II", largura, altura))
    resumo.update(pontos)
    return resumo.hexdigest()


def resumo_do_png(dados: bytes) -> str:
    """A impressão dos pontos de um PNG (sha256_dos_pontos). Levanta PngInvalido."""
    return sha256_dos_pontos(*pontos_do_png(dados))


# Os textos vistos: só na memória; no registro, impressões.

def _formas(texto: str) -> list[bytes]:
    """O texto em UTF-8 e na forma escapada do JSON (json.dumps com ensure_ascii), sem repetir."""
    formas = [texto.encode("utf-8")]
    escapada = json.dumps(texto)[1:-1].encode("ascii")
    if escapada not in formas:
        formas.append(escapada)
    return formas


def impressoes_dos_textos(textos) -> list[dict]:
    """Impressões dos textos vistos, pares (tipo, texto) com o tipo em TIPOS_DE_TEXTO. Nunca o texto.

    Cada texto de 4 caracteres ou mais vira, em UTF-8 e na forma escapada do JSON, {tipo, tamanho em bytes,
    sha256, fronteira}; `fronteira` é verdadeira para texto só numérico, que na busca não pode ter dígito
    nem ponto encostado. Texto mais curto não vira impressão (casaria com qualquer número do registro) e
    fica só na contagem. Tipo fora da lista levanta ValueError.
    """
    vistas = {}
    for par in textos:
        if not isinstance(par, (tuple, list)) or len(par) != 2 or par[0] not in TIPOS_DE_TEXTO:
            raise ValueError("texto visto precisa ser (tipo, texto), com o tipo em paciente, laboratorio ou valor")
        tipo, texto = par
        if isinstance(texto, str) and len(texto) >= TAMANHO_MINIMO_DO_TEXTO:
            fronteira = _SO_NUMERO.fullmatch(texto) is not None
            for forma in _formas(texto):
                vistas[(tipo, len(forma), hashlib.sha256(forma).hexdigest(), fronteira)] = None
    return [{"tipo": tipo, "tamanho": tamanho, "sha256": resumo, "fronteira": fronteira}
            for tipo, tamanho, resumo, fronteira in sorted(vistas)]


def procurar_textos(conteudo: bytes, impressoes) -> list[dict]:
    """Os achados, {tipo, sha256}, das impressões cujo texto aparece em `conteudo` (qualquer trecho).

    Impressão com `fronteira` só conta se o trecho não tem dígito nem ponto encostado antes ou depois
    (o "ms" do registro do módulo, 4500.0, não casa com o valor 4500) e não cai inteiro dentro de um
    protocolo (UUID) nem de um hash hexadecimal de 32 caracteres ou mais, onde um número de 4 dígitos
    aparece por acaso. Texto com letras é procurado em qualquer lugar. Impressão fora da forma (tipo
    fora da lista, tamanho que não é inteiro de 4 a 65.536, SHA-256 que não é hexadecimal, fronteira que
    não é booleano) levanta ValueError.
    """
    alvos: dict[int, dict[bytes, set]] = {}
    for impressao in impressoes:
        if not isinstance(impressao, dict):
            raise ValueError("impressão que não é objeto")
        tipo, tamanho = impressao.get("tipo"), impressao.get("tamanho")
        resumo, fronteira = impressao.get("sha256"), impressao.get("fronteira")
        if tipo not in TIPOS_DE_TEXTO or not isinstance(fronteira, bool):
            raise ValueError("impressão sem tipo ou sem fronteira")
        if not _inteiro(tamanho) or not TAMANHO_MINIMO_DO_TEXTO <= tamanho <= TETO_DO_TAMANHO_PROCURADO:
            raise ValueError("impressão com tamanho fora da forma")
        if not isinstance(resumo, str) or _SHA256.fullmatch(resumo) is None:
            raise ValueError("impressão com SHA-256 fora da forma")
        alvos.setdefault(tamanho, {}).setdefault(bytes.fromhex(resumo), set()).add((tipo, fronteira))
    dados = bytes(conteudo)
    vista = memoryview(dados)
    hexadecimais = [[casado.span() for casado in padrao.finditer(dados)] for padrao in (_UUID, _HEXADECIMAL_LONGO)]
    achados = set()
    for tamanho, por_resumo in alvos.items():
        for inicio in range(len(dados) - tamanho + 1):
            digest = hashlib.sha256(vista[inicio:inicio + tamanho]).digest()
            marcas = por_resumo.get(digest)
            if marcas is None:
                continue
            fim = inicio + tamanho
            colado = (inicio > 0 and dados[inicio - 1] in _COLADOS) or (fim < len(dados) and dados[fim] in _COLADOS)
            for tipo, fronteira in marcas:
                if not (fronteira and (colado or _dentro_de_hexadecimal(hexadecimais, inicio, fim))):
                    achados.add((tipo, digest.hex()))
    return [{"tipo": tipo, "sha256": resumo} for tipo, resumo in sorted(achados)]


def _dentro_de_hexadecimal(trechos: list[list[tuple[int, int]]], inicio: int, fim: int) -> bool:
    """Se [inicio, fim) cai inteiro dentro de um dos trechos (cada lista em ordem e sem sobreposição)."""
    for lista in trechos:
        indice = bisect.bisect_right(lista, (inicio, sys.maxsize)) - 1  # o último trecho que começa até `inicio`
        if indice >= 0 and lista[indice][1] >= fim:
            return True
    return False


# acompanhar

def _medida_vazia() -> dict:
    return {"protocolo": None, "envio_status": None, "envio_erro": None, "ms_aceite": None, "ms_primeira_imagem": None,
            "ms_pronto": None, "paginas": None, "estado_final": None, "recusa": None, "itens": 0, "aceitar": 0,
            "confirmar": 0, "paginas_falhou": 0, "consultas": 0, "consultas_invalidas": 0, "erros_de_contrato": [],
            "estados_voltaram": False, "itens_mudaram": False, "estados_vistos": [], "prazo_esgotado": False,
            "png": [], "png_erros": [], "textos_vistos": []}


def _ler_json(tipo: str, corpo: bytes | None) -> object:
    """O JSON do corpo. ValueError com o motivo, sem repetir o corpo."""
    if tipo != "application/json":
        raise ValueError("Content-Type não é application/json")
    if corpo is None:
        raise ValueError("corpo acima do teto")
    try:
        return json.loads(corpo.decode("utf-8"), parse_constant=_constante_proibida)
    except (ValueError, RecursionError):  # UnicodeDecodeError e JSONDecodeError são ValueError
        raise ValueError("corpo não é JSON válido em UTF-8") from None


def _consultar(host: str, porta: int, codigo: str, protocolo: str) -> tuple[dict | None, str | None]:
    """(consulta válida, None) ou (None, o motivo). Toda consulta passa por validar_consulta."""
    try:
        status, tipo, corpo = _chamar(host, porta, codigo, "GET", f"/leituras/{protocolo}")
    except _SemResposta as erro:
        return None, f"consulta sem resposta ({erro})"
    if status != 200:
        return None, f"consulta: esperado 200, veio {status}"
    try:
        obj = _ler_json(tipo, corpo)
    except ValueError as erro:
        return None, f"consulta: {erro}"
    try:
        validar_consulta(obj)
    except ContratoInvalido as erro:  # as mensagens do validador nunca repetem o valor recebido
        return None, f"consulta fora do contrato: {'; '.join(erro.erros)}"[:2000]
    if obj["protocolo"] != protocolo:
        return None, "consulta: veio com outro protocolo"
    return obj, None


def _mudancas(anterior: dict, atual: dict) -> tuple[bool, bool]:
    """(algum estado voltou, itens de página pronta mudaram) entre duas consultas válidas seguidas.

    Documento: recebido, abrindo, aguardando_leitura, lendo, pronto, sem voltar; recusado só a partir de
    recebido ou abrindo. Página: aguardando, lendo, pronta ou falhou, sem voltar, e pronta e falhou não
    mudam mais. O número de páginas não muda (mudar conta como estado voltando).
    """
    de, para = anterior["estado"], atual["estado"]
    if para == "recusado":
        voltou = de not in RECUSADO_A_PARTIR_DE
    else:
        voltou = de == "recusado" or ORDEM_DO_DOCUMENTO[para] < ORDEM_DO_DOCUMENTO[de]
    mudaram = False
    antes, agora = anterior.get("paginas"), atual.get("paginas")
    if isinstance(antes, list) and isinstance(agora, list):
        if len(antes) != len(agora):
            return True, mudaram
        for pagina_antes, pagina_agora in zip(antes, agora):
            e_antes, e_agora = pagina_antes["estado"], pagina_agora["estado"]
            if (e_antes in PAGINA_TERMINADA and e_agora != e_antes) or ORDEM_DA_PAGINA[e_agora] < ORDEM_DA_PAGINA[e_antes]:
                voltou = True
            elif e_antes == "pronta" and _canonico(pagina_agora["itens"]) != _canonico(pagina_antes["itens"]):
                mudaram = True
    return voltou, mudaram


def _juntar_textos(consulta: dict, textos: dict) -> None:
    """(tipo, texto) do paciente, do laboratório e do impresso.valor de cada item, na ordem em que aparecem."""
    documento = consulta.get("documento")
    if isinstance(documento, dict):
        for chave in ("paciente", "laboratorio"):
            if isinstance(documento.get(chave), str) and documento[chave]:
                textos[(chave, documento[chave])] = None
    for pagina in consulta.get("paginas") or []:
        for item in pagina["itens"]:
            valor = item["impresso"]["valor"]
            if isinstance(valor, str) and valor:
                textos[("valor", valor)] = None


def _contar(medida: dict, final: dict) -> None:
    medida["estado_final"] = final["estado"]
    medida["recusa"] = final.get("recusa") if final["estado"] == "recusado" else None
    documento = final.get("documento")
    medida["paginas"] = documento["paginas"] if isinstance(documento, dict) else None
    for pagina in final.get("paginas") or []:
        if pagina["estado"] == "falhou":
            medida["paginas_falhou"] += 1
        for item in pagina["itens"]:
            medida["itens"] += 1
            medida["aceitar" if item["situacao"] == "aceitar" else "confirmar"] += 1


def _baixar_imagens(host: str, porta: int, codigo: str, final: dict, medida: dict) -> None:
    """Baixa a imagem de cada página da consulta final e guarda a impressão dos pontos (None se falhou)."""
    for pagina in final["paginas"]:
        numero = pagina["numero"]
        try:
            status, tipo, corpo = _chamar(host, porta, codigo, "GET", pagina["imagem"], teto=TETO_DO_PNG)
        except _SemResposta as erro:
            motivo = f"sem resposta ({erro})"
        else:
            if status != 200:
                motivo = f"esperado 200, veio {status}"
            elif tipo != "image/png":
                motivo = "Content-Type não é image/png"
            elif corpo is None:
                motivo = "acima do teto"
            else:
                try:
                    medida["png"].append(resumo_do_png(corpo))
                    continue
                except PngInvalido as erro:
                    motivo = f"PNG inválido ({erro})"
        medida["png"].append(None)
        medida["png_erros"].append(f"página {numero}: {motivo}")


def acompanhar(url: str, codigo: str, pdf: bytes, conta: str, intervalo_s: float = INTERVALO_PADRAO_S,
               prazo_s: float = PRAZO_PADRAO_S) -> dict:
    """Manda um PDF da lista de fictícios, consulta a cada `intervalo_s` até pronto ou recusado (ou até o
    prazo, contado desde o começo do envio) e, se ficou pronto, baixa a imagem de cada página.

    Devolve as chaves de _medida_vazia: protocolo, ms_aceite, ms_primeira_imagem, ms_pronto, paginas,
    estado_final (o da última consulta válida), recusa, itens, aceitar, confirmar, paginas_falhou,
    consultas, consultas_invalidas (toda consulta passa por validar_consulta; sem resposta, status que
    não é 200 e outro protocolo também contam), erros_de_contrato (os primeiros 20, sem valores),
    estados_voltaram, itens_mudaram, estados_vistos, prazo_esgotado, png (impressão dos pontos de cada
    imagem, sha256_dos_pontos, None se não baixou), png_erros, envio_status, envio_erro e textos_vistos
    (pares (tipo, texto) do paciente, do laboratório e de cada impresso.valor: só na memória, nunca impressos).

    Argumento errado (URL fora do loopback, código ou conta fora do formato, PDF fora da lista, intervalo
    ou prazo sem sentido) levanta ValueError antes de qualquer conexão, sem repetir o código nem a conta.
    """
    host, porta = _endereco(url)
    if not isinstance(codigo, str) or not codigo_valido(codigo):
        raise ValueError("o código de acesso precisa ter de 32 a 256 caracteres em [A-Za-z0-9_.+/=-]")
    if not isinstance(conta, str) or not conta_valida(conta):
        raise ValueError("a conta precisa ter de 1 a 128 caracteres em [A-Za-z0-9_-]")
    intervalo_s = _numero_positivo("intervalo_s", intervalo_s)
    prazo_s = _numero_positivo("prazo_s", prazo_s)
    if not isinstance(pdf, (bytes, bytearray)) or not esta_na_lista(hashlib.sha256(pdf).hexdigest()):
        raise ValueError("só PDF da lista de fictícios (ia/comum/ficticios.json) é mandado")

    medida = _medida_vazia()
    inicio = time.monotonic()
    try:
        status, tipo, corpo = _chamar(host, porta, codigo, "POST", "/leituras", bytes(pdf), [("Conta", conta)])
    except _SemResposta as erro:
        medida["envio_erro"] = f"sem resposta ({erro})"
        return medida
    medida["envio_status"] = status
    if status != 202:
        medida["envio_erro"] = f"esperado 202, veio {status}"
        return medida
    try:
        obj = _ler_json(tipo, corpo)
    except ValueError:
        obj = None
    protocolo = obj.get("protocolo") if isinstance(obj, dict) else None
    if not isinstance(protocolo, str) or not protocolo_valido(protocolo):
        medida["envio_erro"] = "202 sem protocolo em UUID 4 minúsculo"
        return medida
    medida["protocolo"] = protocolo
    medida["ms_aceite"] = _ms(inicio)

    anterior = None
    textos: dict = {}
    while True:
        consulta, erro = _consultar(host, porta, codigo, protocolo)
        agora = _ms(inicio)
        medida["consultas"] += 1
        if erro is not None:
            medida["consultas_invalidas"] += 1
            if erro not in medida["erros_de_contrato"] and len(medida["erros_de_contrato"]) < MAXIMO_DE_ERROS_GUARDADOS:
                medida["erros_de_contrato"].append(erro)
        else:
            if anterior is not None:
                voltou, mudaram = _mudancas(anterior, consulta)
                medida["estados_voltaram"] = medida["estados_voltaram"] or voltou
                medida["itens_mudaram"] = medida["itens_mudaram"] or mudaram
            anterior = consulta
            estado = consulta["estado"]
            if not medida["estados_vistos"] or medida["estados_vistos"][-1] != estado:
                medida["estados_vistos"].append(estado)
            _juntar_textos(consulta, textos)
            if "documento" in consulta and medida["ms_primeira_imagem"] is None:
                medida["ms_primeira_imagem"] = agora
            if estado == "pronto":
                medida["ms_pronto"] = agora
            if estado in ESTADOS_FINAIS:
                break
        if time.monotonic() - inicio >= prazo_s:
            medida["prazo_esgotado"] = True
            break
        time.sleep(intervalo_s)

    medida["textos_vistos"] = list(textos)
    if anterior is not None:
        _contar(medida, anterior)
        if anterior["estado"] == "pronto":
            _baixar_imagens(host, porta, codigo, anterior, medida)
    return medida


# O lote

def _ler_registro(registro: Path) -> tuple[object, list[tuple[str, str, int]]]:
    """(nome do lote, [(id, pdf_sha256 em minúsculas, itens)]) do registro. SystemExit se estiver torto."""
    def parar(motivo: str):
        raise SystemExit(f"REGISTRO DO LOTE INVÁLIDO: {motivo}")

    try:
        dados = json.loads(Path(registro).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        parar("ilegível")
    if not isinstance(dados, dict) or not isinstance(dados.get("documentos"), list) or not dados["documentos"]:
        parar("sem a lista documentos")
    documentos = []
    for documento in dados["documentos"]:
        if not isinstance(documento, dict):
            parar("documento que não é objeto")
        ident, pdf_sha256, itens = documento.get("id"), documento.get("pdf_sha256"), documento.get("itens")
        if not isinstance(ident, str) or _ID.fullmatch(ident) is None or ident in (".", ".."):
            parar("id que não serve de nome de arquivo ([A-Za-z0-9_.-])")
        if not isinstance(pdf_sha256, str) or _SHA256.fullmatch(pdf_sha256) is None:
            parar(f"{ident}: pdf_sha256 fora da forma")
        if not _inteiro(itens) or itens < 0:
            parar(f"{ident}: itens não é inteiro maior ou igual a zero")
        documentos.append((ident, pdf_sha256.lower(), itens))
    if len({ident for ident, _, _ in documentos}) != len(documentos):
        parar("id repetido")
    return dados.get("lote"), documentos


def conferir_lote(pasta: Path, registro: Path) -> list[tuple[str, Path, int]]:
    """Os documentos do registro, em ordem de id, como (id, caminho do PDF, itens), depois de conferir tudo.

    Cada <id>.pdf da pasta precisa ter o SHA-256 do registro (senão SystemExit("LOTE NÃO CONFERE: <id>")) e
    estar na lista de fictícios (senão SystemExit("FORA DA LISTA: <id>")). PDF na pasta fora do registro
    também para com LOTE NÃO CONFERE. Registro torto para com REGISTRO DO LOTE INVÁLIDO.
    """
    pasta = Path(pasta)
    _, documentos = _ler_registro(Path(registro))
    conferidos = []
    for ident, pdf_sha256, itens in sorted(documentos):
        caminho = pasta / f"{ident}.pdf"
        try:
            dados = caminho.read_bytes() if caminho.is_file() else None
        except OSError:
            dados = None
        if dados is None or hashlib.sha256(dados).hexdigest() != pdf_sha256:
            raise SystemExit(f"LOTE NÃO CONFERE: {ident}")
        if not esta_na_lista(pdf_sha256):
            raise SystemExit(f"FORA DA LISTA: {ident}")
        conferidos.append((ident, caminho, itens))
    ids = {ident for ident, _, _ in documentos}
    try:
        arquivos = sorted(p for p in pasta.iterdir() if p.suffix.lower() == ".pdf")
    except OSError:
        raise SystemExit("LOTE NÃO CONFERE: pasta ilegível") from None
    for arquivo in arquivos:
        if arquivo.stem not in ids or arquivo.name != f"{arquivo.stem}.pdf":
            raise SystemExit(f"LOTE NÃO CONFERE: {arquivo.stem}")
    return conferidos


# O resumo

def _media_e_pior(medidas: list[dict], chave: str) -> dict:
    valores = [m[chave] for m in medidas if isinstance(m.get(chave), (int, float)) and not isinstance(m.get(chave), bool)]
    if not valores:
        return {"media": None, "pior": None}
    return {"media": round(sum(valores) / len(valores), 1), "pior": max(valores)}


def _nas_contas(medida: dict) -> bool:
    """Terminou pronto e com todas as páginas lidas: só esse tempo é de uma leitura de verdade."""
    return medida.get("estado_final") == "pronto" and not medida.get("paginas_falhou")


def resumir(medidas: list[dict], itens_por_id: dict[str, int], intervalo_s: float = INTERVALO_PADRAO_S) -> dict:
    """Pelo protocolo de testes: média e pior caso de ms_pronto e de ms_primeira_imagem, separados para página
    cheia (9 exames ou mais, pelo registro do lote) e curta, mais o pior caso geral. Sem mediana.

    Entra nas contas só o documento que terminou pronto sem página que falhou na leitura. Cada grupo diz
    `documentos` (todos), `nas_contas` e, em `fora_das_contas`, quantos ficaram fora por não terminar pronto
    e por ter página que falhou. Ao lado de cada tempo vai `resolucao_ms`, o intervalo entre consultas, que
    é o erro máximo dele. Medida de documento fora de `itens_por_id` levanta ValueError.
    """
    intervalo_s = _numero_positivo("intervalo_s", intervalo_s)
    resolucao = round(intervalo_s * 1000, 1)
    grupos: dict[str, list[dict]] = {"cheia": [], "curta": []}
    for medida in medidas:
        ident = medida.get("id")
        if ident not in itens_por_id:
            raise ValueError("medida de documento fora do registro do lote")
        grupos["cheia" if itens_por_id[ident] >= LIMIAR_DE_PAGINA_CHEIA else "curta"].append(medida)
    resumo: dict = {"criterio": CRITERIO, "intervalo_de_consulta_s": intervalo_s}
    todos: list[dict] = []
    for nome, lista in grupos.items():
        nas_contas = [m for m in lista if _nas_contas(m)]
        todos += nas_contas
        resumo[nome] = {
            "documentos": len(lista), "nas_contas": len(nas_contas),
            "fora_das_contas": {
                "nao_terminou_pronto": sum(1 for m in lista if m.get("estado_final") != "pronto"),
                "pronto_com_pagina_que_falhou": sum(1 for m in lista
                                                    if m.get("estado_final") == "pronto" and m.get("paginas_falhou"))},
            "ms_pronto": {**_media_e_pior(nas_contas, "ms_pronto"), "resolucao_ms": resolucao},
            "ms_primeira_imagem": {**_media_e_pior(nas_contas, "ms_primeira_imagem"), "resolucao_ms": resolucao}}
    resumo["pior"] = {chave: _media_e_pior(todos, chave)["pior"] for chave in ("ms_pronto", "ms_primeira_imagem")}
    return resumo


# Comparação com os quadros gravados pela caixa

def _comparar_documento(medida: dict, documento: dict, pasta: Path) -> list[str]:
    ident = documento["id"]
    paginas, tamanho = documento.get("paginas"), documento.get("bytes")
    resumo_dos_quadros, pdf_sha256 = documento.get("quadros_sha256"), documento.get("pdf_sha256")
    if not (_inteiro(paginas) and paginas >= 1 and _inteiro(tamanho) and tamanho >= 1
            and isinstance(resumo_dos_quadros, str) and _SHA256.fullmatch(resumo_dos_quadros)
            and isinstance(pdf_sha256, str) and _SHA256.fullmatch(pdf_sha256)):
        return [f"manifesto_fora_do_formato: {ident}"]
    if isinstance(medida.get("pdf_sha256"), str) and medida["pdf_sha256"].lower() != pdf_sha256.lower():
        return [f"pdf_diferente: {ident}"]
    arquivo = pasta / f"{ident}.quadros"
    resumo = hashlib.sha256()
    try:
        if arquivo.stat().st_size != tamanho:
            return [f"quadros_nao_conferem: {ident}"]
        with open(arquivo, "rb") as fluxo:
            for pedaco in iter(lambda: fluxo.read(1 << 20), b""):
                resumo.update(pedaco)
    except OSError:
        return [f"quadros_nao_conferem: {ident}"]
    if resumo.hexdigest() != resumo_dos_quadros.lower():
        return [f"quadros_nao_conferem: {ident}"]
    servidos = medida.get("png")
    if not isinstance(servidos, list) or len(servidos) != paginas:
        return [f"paginas_diferentes: {ident}"]
    falhas = []
    numero = 0
    try:
        with open(arquivo, "rb") as fluxo:
            for cabecalho, corpo in ler_quadros(fluxo):
                numero += 1
                if numero > paginas:
                    return falhas + [f"paginas_diferentes: {ident}"]
                esperado = sha256_dos_pontos(cabecalho.largura, cabecalho.altura, corpo)
                # Autoconferência: o PNG que o módulo montaria destes pontos, lido por este leitor, dá os mesmos pontos.
                if resumo_do_png(pontos_para_png(cabecalho, corpo)) != esperado:
                    falhas.append(f"decodificador_divergente: {ident} pagina {numero}")
                if servidos[numero - 1] != esperado:
                    falhas.append(f"png_diferente: {ident} pagina {numero}")
    except (OSError, FormatoInvalido, PngInvalido, ValueError):
        return falhas + [f"quadros_fora_do_formato: {ident}"]
    if numero != paginas:
        falhas.append(f"paginas_diferentes: {ident}")
    return falhas


def comparar_com_quadros(medidas: list[dict], pasta_quadros: Path, versao_da_caixa: str) -> list[str]:
    """As imagens servidas pelo módulo contra os quadros que a caixa gravou (quadros/<lote>/200/).

    Com o manifesto.json da pasta e a mesma versão da caixa, a impressão dos pontos de cada imagem servida
    (medida["png"]) tem de ser a dos pontos do quadro gravado, e o PNG que pontos_para_png monta desse
    quadro tem de dar os mesmos pontos (R23: nunca pelos bytes do arquivo). Versão diferente devolve
    ["versao_da_caixa_diferente"] e não compara. Só medidas que terminaram prontas entram. Devolve a lista
    de falhas, cada uma "<motivo>: <id>" (lista vazia: tudo confere).
    """
    pasta = Path(pasta_quadros)
    try:
        manifesto = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["manifesto_ilegivel"]
    if not isinstance(manifesto, dict):
        return ["manifesto_ilegivel"]
    if not isinstance(versao_da_caixa, str) or manifesto.get("versao_da_caixa") != versao_da_caixa:
        return ["versao_da_caixa_diferente"]
    documentos = manifesto.get("documentos")
    if manifesto.get("formato") != FORMATO_DOS_QUADROS or not isinstance(documentos, list):
        return ["manifesto_fora_do_formato"]
    por_id = {d["id"]: d for d in documentos
              if isinstance(d, dict) and isinstance(d.get("id"), str) and _ID.fullmatch(d["id"])}
    falhas: list[str] = []
    for medida in medidas:
        if medida.get("estado_final") != "pronto":
            continue
        ident = medida.get("id")
        if not isinstance(ident, str) or ident not in por_id:
            falhas.append(f"sem_quadros: {ident if isinstance(ident, str) and _ID.fullmatch(ident) else '?'}")
            continue
        falhas += _comparar_documento(medida, por_id[ident], pasta)
    return falhas


# A máquina, pelo servidor de metadados do hospedeiro

def ler_maquina(endereco: tuple[str, int] = ENDERECO_DOS_METADADOS, prazo_s: float = 2.0) -> dict:
    """Tipo e zona da máquina pelo servidor de metadados (só o último pedaço, sem o número do projeto).

    Roda no hospedeiro: de dentro do contêiner do módulo o servidor de metadados é bloqueado. Sem
    resposta, os dois ficam None e nada quebra.
    """
    maquina = {"tipo": None, "zona": None, "origem": "servidor de metadados do hospedeiro"}
    for chave, caminho in (("tipo", "machine-type"), ("zona", "zone")):
        conexao = http.client.HTTPConnection(endereco[0], endereco[1], timeout=prazo_s)
        try:
            conexao.request("GET", f"/computeMetadata/v1/instance/{caminho}", headers={"Metadata-Flavor": "Google"})
            resposta = conexao.getresponse()
            texto = resposta.read(1024).decode("ascii", "replace") if resposta.status == 200 else ""
        except (OSError, http.client.HTTPException):
            texto = ""
        finally:
            conexao.close()
        nome = texto.strip().rsplit("/", 1)[-1]
        if _NOME_NOS_METADADOS.fullmatch(nome):
            maquina[chave] = nome
    return maquina


# Linha de comando

def _codigo_do_arquivo(caminho: object) -> str:
    """O código de um arquivo fora do repositório (UTF-8, com ou sem BOM; uma quebra de linha final sai)."""
    try:
        absoluto = Path(caminho).resolve()
    except (OSError, RuntimeError, ValueError, TypeError):
        raise ValueError("não foi possível ler o arquivo do código") from None
    if absoluto == RAIZ_DO_REPOSITORIO or RAIZ_DO_REPOSITORIO in absoluto.parents:
        raise ValueError("o arquivo do código não pode estar dentro do repositório")
    try:
        texto = absoluto.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("o arquivo do código não está em UTF-8") from None
    except (OSError, ValueError) as erro:
        raise ValueError(f"não foi possível ler o arquivo do código ({type(erro).__name__})") from None
    if texto.endswith("\n"):
        texto = texto[:-1]
    if not codigo_valido(texto):
        raise ValueError("o código do arquivo precisa ter de 32 a 256 caracteres em [A-Za-z0-9_.+/=-]")
    return texto


def _ler_codigo(opcao: object, ambiente) -> str:
    if opcao is not None:
        return _codigo_do_arquivo(opcao)
    pela_variavel, pelo_arquivo = VARIAVEL in ambiente, VARIAVEL_ARQUIVO in ambiente
    if pela_variavel == pelo_arquivo:
        raise ValueError(f"use --codigo-arquivo ou defina exatamente uma das variáveis {VARIAVEL} ou {VARIAVEL_ARQUIVO}")
    if pelo_arquivo:
        return _codigo_do_arquivo(ambiente[VARIAVEL_ARQUIVO])
    if not codigo_valido(ambiente[VARIAVEL]):
        raise ValueError(f"o código em {VARIAVEL} precisa ter de 32 a 256 caracteres em [A-Za-z0-9_.+/=-]")
    return ambiente[VARIAVEL]


def _conta_nova() -> str:
    """Uma conta nova por rodada: 25 envios cabem na cota de 50 por dia, sem tocar a conta de ninguém."""
    return "medidor-" + secrets.token_hex(8)


def _versao(host: str, porta: int, codigo: str, quando: str) -> tuple[dict | None, str | None]:
    """(a resposta de /versao, None) ou (None, o motivo). Resposta fora do contrato nunca volta crua: só o motivo."""
    try:
        status, tipo, corpo = _chamar(host, porta, codigo, "GET", "/versao")
    except _SemResposta as erro:
        return None, f"versao no {quando}: sem resposta ({erro})"
    if status != 200:
        return None, f"versao no {quando}: esperado 200, veio {status}"
    try:
        obj = _ler_json(tipo, corpo)
    except ValueError as erro:
        return None, f"versao no {quando}: {erro}"
    try:
        validar_versao(obj)
    except ContratoInvalido as erro:  # as mensagens do validador nunca repetem o valor recebido
        return None, f"versao no {quando}: fora do contrato: {'; '.join(erro.erros)}"[:2000]
    return obj, None


def _caixa(versao: dict | None) -> str | None:
    return versao.get("imagem_da_caixa") if isinstance(versao, dict) else None


def _medir(url: str, codigo: str, conta: str, ident: str, caminho: Path, pdf_sha256: str, intervalo_s: float) -> dict:
    """acompanhar de um laudo do lote, com o id e o SHA-256 na frente. O arquivo é conferido de novo."""
    try:
        dados = Path(caminho).read_bytes()
    except OSError:
        dados = b""
    medida = _medida_vazia()
    if hashlib.sha256(dados).hexdigest() != pdf_sha256:
        medida["envio_erro"] = "o arquivo mudou depois da conferência do lote"
    else:
        medida = acompanhar(url, codigo, dados, conta, intervalo_s=intervalo_s, prazo_s=PRAZO_PADRAO_S)
    return {"id": ident, "pdf_sha256": pdf_sha256, **medida}


def _motivo_da_parada(medida: dict) -> str | None:
    """Por que o laudo não terminou (None se terminou pronto ou recusado): a rodada para nele, um por vez."""
    if medida["estado_final"] in ESTADOS_FINAIS:
        return None
    if medida["envio_erro"] is not None:
        return f"envio: {medida['envio_erro']}"
    if medida["prazo_esgotado"]:
        return f"não terminou no prazo (último estado: {medida['estado_final'] or 'nenhum'})"
    return "nenhuma consulta válida"


def _falhas_da_medida(medida: dict, prefixo: str = "") -> list[str]:
    onde = f"{prefixo}{medida['id']}"
    falhas = []
    if medida["envio_erro"] is not None:
        falhas.append(f"{onde}: envio: {medida['envio_erro']}")
    elif medida["estado_final"] != "pronto":
        if medida["estado_final"] == "recusado":
            falhas.append(f"{onde}: terminou recusado ({medida['recusa']})")
        elif medida["prazo_esgotado"]:
            falhas.append(f"{onde}: não chegou a pronto no prazo (último estado: {medida['estado_final']})")
        else:
            falhas.append(f"{onde}: nenhuma consulta válida")
    elif medida["paginas_falhou"]:
        falhas.append(f"{onde}: páginas que falharam na leitura: {medida['paginas_falhou']} de {medida['paginas']} "
                      "(fora das médias)")
    if medida["consultas_invalidas"]:
        falhas.append(f"{onde}: {medida['consultas_invalidas']} consultas fora do contrato")
    if medida["estados_voltaram"]:
        falhas.append(f"{onde}: estado voltou")
    if medida["itens_mudaram"]:
        falhas.append(f"{onde}: itens de página pronta mudaram")
    if medida["png_erros"]:
        falhas.append(f"{onde}: {len(medida['png_erros'])} imagens não baixaram ou não são PNG")
    return falhas


def _para_o_registro(medida: dict | None) -> dict | None:
    """A medida como vai para o arquivo: os textos vistos viram contagem e impressões."""
    if medida is None:
        return None
    saida = dict(medida)
    textos = medida.get("textos_vistos") or []
    saida["textos_vistos"] = {
        "quantos": len(textos),
        "curtos_nao_procurados": sum(1 for _, texto in textos if len(texto) < TAMANHO_MINIMO_DO_TEXTO),
        "impressoes": impressoes_dos_textos(textos)}
    return saida


def _sha256_do_arquivo(caminho: Path) -> str | None:
    try:
        return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()
    except OSError:
        return None


def _erro(texto: str) -> None:
    print(f"Erro: {texto}", file=sys.stderr, flush=True)


def _saida_que_nao_quebra() -> None:
    """Terminal sem UTF-8 (cp1252, cp850): caractere que não cabe vira "?", sem derrubar nada."""
    for fluxo in (sys.stdout, sys.stderr):
        reconfigurar = getattr(fluxo, "reconfigure", None)
        if reconfigurar is not None:
            try:
                reconfigurar(errors="replace")
            except (OSError, ValueError):
                pass


def _analisador() -> argparse.ArgumentParser:
    analisador = argparse.ArgumentParser(
        prog="python3 -m ia.modulo.testes.medir_ponta_a_ponta", allow_abbrev=False,
        description="Mede o módulo de ingestão de ponta a ponta: um laudo fictício por vez, cada consulta "
                    "conferida contra o contrato, tempos pelo protocolo de testes. Só fala com loopback.")
    analisador.add_argument("--url", required=True, help="endereço do módulo, por exemplo http://127.0.0.1:8080")
    analisador.add_argument("--codigo-arquivo", default=None,
                            help="arquivo com o código de acesso, fora do repositório; sem ele, vale "
                                 f"{VARIAVEL} ou {VARIAVEL_ARQUIVO}")
    analisador.add_argument("--lote", required=True, type=Path, help="pasta com um <id>.pdf por documento do registro")
    analisador.add_argument("--registro", required=True, type=Path, help="registro do lote (poc/testes/lotes/<lote>.json)")
    analisador.add_argument("--rodada", required=True, help="identificador da rodada, R-AAAAMMDD-NNN")
    analisador.add_argument("--quadros", required=True, type=Path,
                            help="pasta quadros/<lote>/200 com o manifesto.json e os <id>.quadros da caixa")
    analisador.add_argument("--saida", required=True, type=Path,
                            help="arquivo do registro da rodada; uma rodada não sobrescreve outra")
    analisador.add_argument("--aquecimento", action="store_true",
                            help="manda antes o primeiro laudo do lote, fora das contas")
    analisador.add_argument("--intervalo", type=_intervalo, default=INTERVALO_PADRAO_S,
                            help="segundos entre consultas, que é o erro máximo dos tempos medidos na consulta "
                                 "(padrão: %(default)s)")
    return analisador


def _intervalo(texto: str) -> float:
    try:
        return _numero_positivo("o intervalo", float(texto))
    except ValueError:
        raise argparse.ArgumentTypeError("precisa ser número finito maior que zero") from None


def _principal_procurar(argv: list[str]) -> int:
    analisador = argparse.ArgumentParser(
        prog="python3 -m ia.modulo.testes.medir_ponta_a_ponta procurar", allow_abbrev=False,
        description="Procura no registro do serviço os textos vistos pelas rodadas, pelas impressões gravadas.")
    analisador.add_argument("--log", required=True, type=Path, help="registro do serviço (docker logs modulo)")
    analisador.add_argument("--rodadas", required=True, nargs="+", type=Path, help="registros das rodadas do medidor")
    try:
        opcoes = analisador.parse_args(argv)
    except SystemExit as saida:
        return saida.code if isinstance(saida.code, int) else 2
    impressoes: list = []
    try:
        for caminho in opcoes.rodadas:
            registro = json.loads(caminho.read_text(encoding="utf-8"))
            medidas = list(registro.get("medidas") or [])
            if registro.get("aquecimento"):
                medidas.append(registro["aquecimento"])
            for medida in medidas:
                impressoes += medida["textos_vistos"]["impressoes"]
        achados = procurar_textos(opcoes.log.read_bytes(), impressoes)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as erro:
        _erro(f"não foi possível procurar ({type(erro).__name__})")
        return 2
    distintas = len({impressao["sha256"] for impressao in impressoes})
    for achado in achados:  # o tipo e o começo da impressão, nunca o texto
        print(f"ACHADO tipo={achado['tipo']} sha256={achado['sha256'][:16]}", flush=True)
    print(f"TEXTOS VISTOS NO REGISTRO DO SERVIÇO: impressoes={distintas} achados={len(achados)}", flush=True)
    return 0 if distintas and not achados else 1


def principal(argv: list[str] | None = None) -> int:
    """Uma rodada do medidor (ver o começo do módulo), ou o modo `procurar`. Devolve 0, 1 ou 2."""
    _saida_que_nao_quebra()
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["procurar"]:
        return _principal_procurar(argv[1:])
    try:
        opcoes = _analisador().parse_args(argv)
    except SystemExit as saida:  # ajuda (0) ou opção errada (2, com a mensagem do argparse)
        return saida.code if isinstance(saida.code, int) else 2

    # Tudo o que pode estar errado na configuração, antes de qualquer envio.
    try:
        host, porta = _endereco(opcoes.url)
        if _RODADA.fullmatch(opcoes.rodada) is None:
            raise ValueError("a rodada precisa ter a forma R-AAAAMMDD-NNN")
        codigo = _ler_codigo(opcoes.codigo_arquivo, os.environ)
        if opcoes.saida.exists():
            raise ValueError("a saída já existe: uma rodada não sobrescreve outra")
        if not (opcoes.quadros / "manifesto.json").is_file():
            raise ValueError("falta o manifesto.json na pasta dos quadros")
    except ValueError as erro:
        _erro(str(erro))
        return 2
    try:
        lote = conferir_lote(opcoes.lote, opcoes.registro)
        nome_do_lote, documentos = _ler_registro(opcoes.registro)
    except SystemExit as parada:
        _erro(str(parada.code))
        return 2
    sha_por_id = {ident: pdf_sha256 for ident, pdf_sha256, _ in documentos}
    itens_por_id = {ident: itens for ident, _, itens in lote}

    inicio_utc = _agora_utc()
    maquina = ler_maquina()
    # A versão do início só serve para ver se a caixa mudou no meio; recém-subido, o módulo ainda diz
    # "desconhecida". Falha ao ler no início não reprova sozinha (vai para o registro só o motivo).
    versao_no_inicio, falha_no_inicio = _versao(host, porta, codigo, "início")
    falhas: list[str] = []
    conta = _conta_nova()
    intervalo_s = opcoes.intervalo

    # Um laudo por vez: o primeiro que não terminou (pronto ou recusado) para a rodada, e nada mais é mandado.
    parada = None
    aquecimento = None
    if opcoes.aquecimento:
        ident, caminho, _ = lote[0]
        aquecimento = _medir(opcoes.url, codigo, conta, ident, caminho, sha_por_id[ident], intervalo_s)
        falhas += _falhas_da_medida(aquecimento, "aquecimento ")
        print(f"AQUECIMENTO {ident} estado={aquecimento['estado_final']} ms_pronto={aquecimento['ms_pronto']}",
              flush=True)
        motivo = _motivo_da_parada(aquecimento)
        if motivo is not None:
            parada = {"id": ident, "motivo": motivo, "nao_mandados": [i for i, _, _ in lote]}
            falhas.append(f"rodada parada no aquecimento em {ident}: {motivo}; "
                          f"{len(parada['nao_mandados'])} laudos não mandados")
    medidas = []
    for indice, (ident, caminho, _) in enumerate(lote if parada is None else [], start=1):
        medida = _medir(opcoes.url, codigo, conta, ident, caminho, sha_por_id[ident], intervalo_s)
        medidas.append(medida)
        falhas += _falhas_da_medida(medida)
        print(f"LAUDO {indice} de {len(lote)}: {ident} estado={medida['estado_final']} ms_pronto={medida['ms_pronto']} "
              f"consultas_invalidas={medida['consultas_invalidas']}", flush=True)
        motivo = _motivo_da_parada(medida)
        if motivo is not None:
            parada = {"id": ident, "motivo": motivo, "nao_mandados": [i for i, _, _ in lote[indice:]]}
            falhas.append(f"rodada parada em {ident}: {motivo}; {len(parada['nao_mandados'])} laudos não mandados")
            break

    # A versão que vale para os quadros é a do fim, depois de a caixa ter aberto os laudos.
    versao, falha_no_fim = _versao(host, porta, codigo, "fim")
    if falha_no_fim:
        falhas.append(falha_no_fim)
    caixa_no_inicio, versao_da_caixa = _caixa(versao_no_inicio), _caixa(versao)
    if caixa_no_inicio not in (None, DESCONHECIDA) and versao_da_caixa is not None and caixa_no_inicio != versao_da_caixa:
        falhas.append("versao_da_caixa_mudou_durante_a_rodada")
    resumo = resumir(medidas, itens_por_id, intervalo_s)
    comparacao = comparar_com_quadros(medidas + ([aquecimento] if aquecimento else []), opcoes.quadros,
                                      versao_da_caixa)
    falhas += comparacao
    registro = {
        "rodada": opcoes.rodada,
        "inicio_utc": inicio_utc,
        "fim_utc": _agora_utc(),
        "quem_rodou": QUEM_RODOU,
        "maquina": maquina,
        "versao": versao,
        "versao_no_inicio": versao_no_inicio if versao_no_inicio is not None else {"falha": falha_no_inicio},
        "medidor_sha256": _sha256_do_arquivo(Path(__file__)),
        "lote": {"lote": nome_do_lote, "registro_sha256": _sha256_do_arquivo(opcoes.registro),
                 "documentos": [{"id": ident, "pdf_sha256": sha_por_id[ident], "itens": itens}
                                for ident, _, itens in lote]},
        "quadros": {"manifesto_sha256": _sha256_do_arquivo(opcoes.quadros / "manifesto.json"),
                    "versao_da_caixa_do_modulo": versao_da_caixa},
        "cenario": CENARIO,
        "intervalo_s": intervalo_s,
        "prazo_s": PRAZO_PADRAO_S,
        "medida_dos_tempos": MEDIDA_DOS_TEMPOS,
        "parada": parada,
        "aquecimento": _para_o_registro(aquecimento),
        "medidas": [_para_o_registro(medida) for medida in medidas],
        "resumo": resumo,
        "comparacao_com_quadros": comparacao,
        "falhas": falhas,
    }
    try:
        opcoes.saida.parent.mkdir(parents=True, exist_ok=True)
        with open(opcoes.saida, "x", encoding="utf-8") as arquivo:
            json.dump(registro, arquivo, ensure_ascii=False, indent=1)
            arquivo.write("\n")
    except OSError as erro:
        _erro(f"não foi possível gravar a saída ({type(erro).__name__})")
        falhas.append("saida_nao_gravada")

    for falha in falhas:
        print(f"FALHA {falha}", flush=True)
    prontos = sum(1 for medida in medidas if medida["estado_final"] == "pronto")
    print(f"RESULTADO MÓDULO PONTA A PONTA: rodada={opcoes.rodada} documentos={len(medidas)} prontos={prontos} "
          f"falhas={len(falhas)}", flush=True)
    return 0 if not falhas else 1


if __name__ == "__main__":
    sys.exit(principal())
