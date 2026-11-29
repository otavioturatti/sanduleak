"""Cliente das rodadas com placa: manda ao serviço de leitura os quadros que a caixa gravou.

Nas rodadas pelo caminho do produto, a caixa já transformou cada laudo em pontos crus
("pontos crus v1", ia/comum/pontos.py) e gravou em quadros/<lote>/<dpi>/ um <id>.quadros
por laudo (os quadros das páginas 1 a N, como no corpo de uma resposta 200 da caixa) e um
manifesto.json. Este cliente confere a pasta inteira contra o manifesto, manda cada página
ao serviço de leitura (POST /ler-pagina) e devolve um registro com as chaves do registro de
ler_laudos.py, para os medidores de sempre (medir.py, medir_defesas.py e medir_versao_2.py)
e para o oráculo de paridade (python -m ia.leitura.paridade).

O "lido" de cada página (o JSON do modelo) não viaja pelo serviço: ele sai da resposta por
ia.leitura.reconstruir.reconstruir_lido, o cabeçalho mais os "impresso" de itens e
descartados, na ordem do modelo.

Travas, todas antes da primeira página:
  - a máquina com placa nunca recebe PDF: um .pdf na pasta dos quadros para a rodada, e a
    pasta só pode ter o manifesto.json e arquivos .quadros (nada mais, nem subpasta);
  - cada .quadros tem de bater com o manifesto (tamanho, SHA-256, formato, dpi de cada
    cabeçalho, número de páginas), e é conferido de novo, pelos mesmos bytes que vão ao
    serviço, na hora de mandar cada página;
  - os documentos do manifesto são exatamente os de poc/testes/lotes/<lote>.json, com o
    mesmo pdf_sha256;
  - o pedido v3 do leitor tem de ter o mesmo SHA-256 que o /versao do serviço informa;
  - o serviço só pode estar em 127.0.0.1 ou num endereço da faixa interna 10.10.0.0/16
    (nunca nome de máquina nem endereço público), e no máximo 32 páginas vão ao mesmo tempo
    (o teto de chamadas em curso do serviço);
  - o código de acesso vem de um arquivo (--codigo-arquivo ou a variável
    LEITURA_CODIGO_ARQUIVO), nunca da linha de comando, e não vai para o registro nem para
    mensagem nenhuma; nenhuma chamada passa por proxy nem segue redirecionamento.

Do programa das rodadas registradas (ler_laudos.py, dado por --leitor e carregado pelo
caminho, pelos bytes, sem gravar bytecode) vêm o pedido v3, o ambiente do vLLM, o
amostrador da placa e as contas do resumo, para os números serem comparáveis.

Só biblioteca padrão; Python 3.10 ou mais novo.

Exemplo, na máquina com placa e com o serviço no ar:
    python3 poc/testes/maquina/ler_pelo_servico.py --rodada R-20261124-510 \\
        --lote L-20261121-04 --quadros /dados/quadros/L-20261121-04/150 --dpi 150 \\
        --servico http://10.0.0.5:8100 --codigo-arquivo /dev/shm/leitura-codigo \\
        --modelo Qwen/Qwen3.5-4B --paralelo 16 --preco-hora 0.7068 --fonte-preco "..." \\
        --imagem-servico sha256:... --leitor /dados/codigo/ler_laudos_v3.py \\
        --saida /dados/saida/R-20261124-510.json
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import functools
import hashlib
import importlib.util
import ipaddress
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

# A raiz do repositório (ou do codigo.tar): daqui são poc/testes/maquina, poc/testes, poc e a raiz.
RAIZ = Path(__file__).resolve().parents[3]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from ia.comum.pontos import (  # noqa: E402
    DPI_MAXIMO,
    DPI_MINIMO,
    PAGINAS_MAXIMAS,
    FormatoInvalido,
    ler_quadros,
    montar_cabecalho,
)
from ia.leitura import ConfiguracaoInvalida, acesso  # noqa: E402
from ia.leitura.reconstruir import reconstruir_lido  # noqa: E402

FORMATO = "SDLKPX01"
# Os registros dos lotes (poc/testes/lotes/<lote>.json), com o pdf_sha256 de cada documento.
PASTA_LOTES = RAIZ / "poc" / "testes" / "lotes"
MANIFESTO = "manifesto.json"
EXTENSAO = ".quadros"
TIPO_QUADRO = "application/octet-stream"
ROTA_LER = "/ler-pagina"
ROTA_VERSAO = "/versao"
PRAZO_S = 1800  # o mesmo de ler_laudos.chamar_vllm; o prazo do modelo é do serviço
VERSAO_PEDIDO = "v3"
# Fixados no serviço (ia/leitura/modelo.py), os mesmos das rodadas registradas.
TEMPERATURA = 0
LIMITE_SAIDA = 6000
FORMATO_IMAGEM = "pontos crus v1; PNG montado pelo serviço"
MEDIDA_DOS_TEMPOS = ("no serviço: entrada = do início da chamada ao modelo até o primeiro token, com a espera na "
                     "fila do vLLM e sem a espera pela vaga do serviço; saída = modelo_s menos primeiro_token_s; "
                     "servidor = total_s do serviço; tempo_total_s no cliente, do envio do quadro à resposta")
NOMES_DO_LEITOR = ("ambiente_vllm", "AmostradorDaPlaca", "percentil", "sha256_arquivo", "VERSAO_PROTOCOLO",
                   "PEDIDO_V3")
# As chaves que o cliente põe em `entradas`; o ambiente não pode repetir nenhuma.
CHAVES_DAS_ENTRADAS = ("lote", "arquivos", "pedido", "parametros", "medida_dos_tempos", "imagem", "quadros",
                       "servico", "codigo_sha256", "leitor_sha256")
# O max_em_curso padrão do serviço: acima disso, as páginas a mais voltariam 503 fila_cheia.
PARALELO_MAXIMO = 32
# Onde o serviço pode estar: na própria máquina ou na faixa interna da rede do projeto.
ENDERECO_LOCAL = ipaddress.IPv4Address("127.0.0.1")
FAIXA_INTERNA = ipaddress.IPv4Network("10.10.0.0/16")

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_SHA256 = re.compile(r"[0-9a-f]{64}")


def _parar(mensagem: str):
    """Para a rodada com a mensagem (SystemExit). As mensagens nunca levam o código de acesso."""
    raise SystemExit("ler_pelo_servico: " + mensagem)


def _inteiro(valor) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _numero(valor):
    """O número (int ou float) ou None."""
    return valor if isinstance(valor, (int, float)) and not isinstance(valor, bool) else None


# Configuração

def _url_do_servico(url) -> str:
    """http://<IP>:<porta>, sem usuário, caminho, consulta nem fragmento. Devolve a forma canônica, sem barra.

    O IP é 127.0.0.1 ou um endereço IPv4 da faixa interna 10.10.0.0/16, escrito na forma
    canônica: nome de máquina (que dependeria de consulta de nome), endereço público, IPv6
    e grafias como 127.1 ou 0x7f000001 são recusados.
    """
    recusa = ValueError("o endereço do serviço tem de ser http://<IP>:<porta>, sem caminho, com o IP 127.0.0.1 "
                        "ou da faixa interna %s" % FAIXA_INTERNA)
    try:
        partes = urllib.parse.urlsplit(url)
        porta = partes.port
    except (ValueError, TypeError, AttributeError):
        raise recusa from None
    if (partes.scheme != "http" or not partes.hostname or porta is None or partes.username is not None
            or partes.password is not None or partes.path not in ("", "/") or partes.query or partes.fragment):
        raise recusa
    try:
        ip = ipaddress.ip_address(partes.hostname)
    except ValueError:
        raise recusa from None
    if (not isinstance(ip, ipaddress.IPv4Address) or str(ip) != partes.hostname
            or not (ip == ENDERECO_LOCAL or ip in FAIXA_INTERNA)):
        raise recusa
    return "http://%s:%d" % (ip, porta)


@dataclass
class ConfigRodada:
    """O que a rodada precisa. O código de acesso fica fora do repr."""

    rodada: str
    lote: str
    pasta: Path
    dpi: int
    url_servico: str
    codigo: str = field(repr=False)
    modelo: str
    paralelo: int
    preco_hora: float | None
    fonte_preco: str | None
    observacao: str
    imagem_servico: str | None
    leitor: Path

    def __post_init__(self) -> None:
        self.pasta = Path(self.pasta)
        self.leitor = Path(self.leitor)
        for nome in ("rodada", "lote", "modelo"):
            if not isinstance(getattr(self, nome), str) or not getattr(self, nome):
                raise ValueError(f"{nome} vazio")
        if _ID.fullmatch(self.lote) is None:  # vira nome de arquivo em poc/testes/lotes
            raise ValueError("lote fora da forma")
        if not _inteiro(self.dpi) or not DPI_MINIMO <= self.dpi <= DPI_MAXIMO:
            raise ValueError(f"dpi fora da faixa de {DPI_MINIMO} a {DPI_MAXIMO}")
        if not _inteiro(self.paralelo) or not 1 <= self.paralelo <= PARALELO_MAXIMO:
            raise ValueError(f"paralelo fora da faixa de 1 a {PARALELO_MAXIMO} (o teto de chamadas em curso do serviço)")
        if (not isinstance(self.codigo, str)
                or not acesso.TAMANHO_MINIMO <= len(self.codigo) <= acesso.TAMANHO_MAXIMO
                or acesso.ALFABETO.fullmatch(self.codigo) is None):
            raise ValueError("código de acesso fora da forma (de %d a %d caracteres em [A-Za-z0-9_.+/=-])"
                             % (acesso.TAMANHO_MINIMO, acesso.TAMANHO_MAXIMO))
        self.url_servico = _url_do_servico(self.url_servico)


# Os quadros e o manifesto

class _LeituraConferida:
    """Fluxo para ler_quadros que calcula a impressão digital e conta os bytes do que passa por ele."""

    def __init__(self, arquivo) -> None:
        self._arquivo = arquivo
        self.impressao = hashlib.sha256()
        self.lidos = 0

    def read(self, n: int = -1) -> bytes:
        dados = self._arquivo.read(n)
        self.impressao.update(dados)
        self.lidos += len(dados)
        return dados


def _conferir_entrada(doc) -> None:
    """Uma entrada de `documentos` com id, pdf_sha256, paginas, bytes e quadros_sha256 na forma."""
    if not isinstance(doc, dict):
        _parar("entrada da lista documentos que não é objeto")
    doc_id = doc.get("id")
    if not isinstance(doc_id, str) or _ID.fullmatch(doc_id) is None:
        _parar("documento do manifesto com id fora da forma")
    for chave in ("pdf_sha256", "quadros_sha256"):
        if not isinstance(doc.get(chave), str) or _SHA256.fullmatch(doc[chave]) is None:
            _parar(f"{doc_id}: {chave} fora da forma no manifesto")
    if not _inteiro(doc.get("paginas")) or not 1 <= doc["paginas"] <= PAGINAS_MAXIMAS:
        _parar(f"{doc_id}: paginas fora da faixa de 1 a {PAGINAS_MAXIMAS} no manifesto")
    if not _inteiro(doc.get("bytes")) or doc["bytes"] < 1:
        _parar(f"{doc_id}: bytes fora da forma no manifesto")


def _percorrer(pasta: Path, doc: dict, dpi: int, guardar: int | None = None):
    """Lê o <id>.quadros inteiro e confere tudo contra o manifesto. Devolve (cabeçalho, corpo) da página `guardar`.

    Confere o tamanho, o formato de cada quadro (ler_quadros até o fim, inclusive que não
    sobra nada), o dpi de cada cabeçalho, o SHA-256 dos bytes lidos e o número de páginas.
    O iterador é esgotado antes de o quadro guardado ser usado. Sem `guardar`, devolve None.
    """
    doc_id = doc["id"]
    caminho = Path(pasta) / (doc_id + EXTENSAO)
    try:
        tamanho = caminho.stat().st_size
    except OSError:
        _parar(f"{doc_id}: falta o arquivo {EXTENSAO}")
    if tamanho != doc["bytes"]:
        _parar(f"{doc_id}: o arquivo tem {tamanho} bytes e o manifesto diz {doc['bytes']}")
    guardado = None
    paginas = 0
    try:
        with open(caminho, "rb") as arquivo:
            fluxo = _LeituraConferida(arquivo)
            for cab, corpo in ler_quadros(fluxo):
                paginas += 1
                if cab.dpi != dpi:
                    _parar(f"{doc_id}: página {cab.pagina} a {cab.dpi} pontos por polegada; a rodada é de {dpi}")
                if cab.pagina == guardar:
                    guardado = (cab, corpo)
    except FormatoInvalido as erro:
        _parar(f"{doc_id}: quadros fora do formato ({erro.motivo})")
    except OSError as erro:
        _parar(f"{doc_id}: não foi possível ler o arquivo {EXTENSAO} ({type(erro).__name__})")
    if fluxo.lidos != doc["bytes"] or fluxo.impressao.hexdigest() != doc["quadros_sha256"]:
        _parar(f"{doc_id}: os bytes do arquivo {EXTENSAO} não batem com quadros_sha256 do manifesto")
    if paginas != doc["paginas"]:
        _parar(f"{doc_id}: {paginas} quadros no arquivo e o manifesto diz {doc['paginas']} páginas")
    if guardar is not None and guardado is None:
        _parar(f"{doc_id}: falta a página {guardar}")
    return guardado


def _ler_manifesto(pasta: Path, dpi: int) -> tuple[dict, str]:
    """O manifesto conferido e o SHA-256 dos bytes dele. Qualquer divergência para com SystemExit."""
    pasta = Path(pasta)
    if not pasta.is_dir():
        _parar("a pasta dos quadros não existe")
    pdfs = sum(1 for p in pasta.rglob("*") if p.suffix.lower() == ".pdf")
    if pdfs:
        _parar(f"{pdfs} PDF na pasta dos quadros; a máquina com placa nunca recebe PDF")
    estranhas = sum(1 for p in pasta.iterdir()
                    if not (p.is_file() and not p.is_symlink() and (p.name == MANIFESTO or p.name.endswith(EXTENSAO))))
    if estranhas:
        _parar(f"{estranhas} entradas na pasta dos quadros que não são o {MANIFESTO} nem arquivos {EXTENSAO}")
    try:
        dados = (pasta / MANIFESTO).read_bytes()
    except OSError:
        _parar(f"falta o {MANIFESTO} na pasta dos quadros")
    try:
        manifesto = json.loads(dados.decode("utf-8"))
    except ValueError:  # inclui UnicodeDecodeError
        _parar(f"o {MANIFESTO} não é JSON")
    if not isinstance(manifesto, dict):
        _parar(f"o {MANIFESTO} não é um objeto")
    if manifesto.get("formato") != FORMATO:
        _parar(f"formato {manifesto.get('formato')!r} no manifesto; o esperado é {FORMATO}")
    if not _inteiro(manifesto.get("dpi")) or manifesto["dpi"] != dpi:
        _parar(f"o manifesto é de {manifesto.get('dpi')!r} pontos por polegada; a rodada é de {dpi}")
    for chave in ("lote", "versao_da_caixa"):
        if not isinstance(manifesto.get(chave), str) or not manifesto[chave]:
            _parar(f"o manifesto não diz {chave}")
    documentos = manifesto.get("documentos")
    if not isinstance(documentos, list) or not documentos:
        _parar("o manifesto não tem a lista documentos")
    for doc in documentos:
        _conferir_entrada(doc)
    ids = [doc["id"] for doc in documentos]
    if len(set(ids)) != len(ids):
        _parar("documento repetido no manifesto")
    no_disco = {p.name[:-len(EXTENSAO)] for p in pasta.iterdir() if p.name.endswith(EXTENSAO)}
    faltam, sobram = sorted(set(ids) - no_disco), sorted(no_disco - set(ids))
    if faltam:
        _parar(f"faltam {len(faltam)} arquivos {EXTENSAO} do manifesto (o primeiro: {faltam[0]})")
    if sobram:
        _parar(f"{len(sobram)} arquivos {EXTENSAO} fora do manifesto (o primeiro: {sobram[0]})")
    for doc in documentos:
        _percorrer(pasta, doc, dpi)
    return manifesto, hashlib.sha256(dados).hexdigest()


def ler_manifesto(pasta: Path, dpi: int) -> dict:
    """O manifesto.json de quadros/<lote>/<dpi>/, conferido contra os arquivos da pasta.

    Para com SystemExit se há qualquer .pdf na pasta; se o formato não é SDLKPX01; se o dpi
    do manifesto ou de algum cabeçalho diverge de `dpi`; se falta a lista documentos; se um
    .quadros falta, sobra ou não bate com bytes, quadros_sha256 ou paginas.
    """
    return _ler_manifesto(pasta, dpi)[0]


def _conferir_com_o_lote(documentos: list, lote: str) -> None:
    """Os documentos do manifesto são exatamente os de PASTA_LOTES/<lote>.json, com o mesmo pdf_sha256."""
    caminho = Path(PASTA_LOTES) / f"{lote}.json"
    try:
        registro = json.loads(caminho.read_bytes().decode("utf-8"))
    except OSError:
        _parar(f"falta o registro do lote {lote} em {PASTA_LOTES}")
    except ValueError:  # inclui UnicodeDecodeError
        _parar(f"o registro do lote {lote} não é JSON")
    if (not isinstance(registro, dict) or registro.get("lote") != lote
            or not isinstance(registro.get("documentos"), list)):
        _parar(f"o registro do lote {lote} não tem o lote e a lista documentos")
    do_lote = {}
    for doc in registro["documentos"]:
        if not isinstance(doc, dict) or not isinstance(doc.get("id"), str) or not isinstance(doc.get("pdf_sha256"), str):
            _parar(f"o registro do lote {lote} tem documento sem id ou sem pdf_sha256")
        do_lote[doc["id"]] = doc["pdf_sha256"]
    if len(do_lote) != len(registro["documentos"]):
        _parar(f"documento repetido no registro do lote {lote}")
    do_manifesto = {doc["id"]: doc["pdf_sha256"] for doc in documentos}
    faltam = sorted(set(do_lote) - set(do_manifesto))
    sobram = sorted(set(do_manifesto) - set(do_lote))
    diferentes = sorted(i for i in set(do_lote) & set(do_manifesto) if do_lote[i] != do_manifesto[i])
    if faltam:
        _parar(f"faltam no manifesto {len(faltam)} documentos do lote {lote} (o primeiro: {faltam[0]})")
    if sobram:
        _parar(f"{len(sobram)} documentos do manifesto não são do lote {lote} (o primeiro: {sobram[0]})")
    if diferentes:
        _parar(f"{len(diferentes)} documentos com pdf_sha256 diferente do registro do lote {lote} "
               f"(o primeiro: {diferentes[0]})")


# O leitor (ler_laudos.py)

@functools.lru_cache(maxsize=None)
def _carregar_leitor_do_caminho(caminho: str):
    try:
        dados = Path(caminho).read_bytes()
    except OSError:
        _parar("não foi possível ler o leitor (--leitor)")
    spec = importlib.util.spec_from_file_location("ler_laudos_do_leitor", caminho)
    modulo = importlib.util.module_from_spec(spec)
    exec(compile(dados, caminho, "exec", dont_inherit=True), modulo.__dict__)
    faltam = [nome for nome in NOMES_DO_LEITOR if not hasattr(modulo, nome)]
    if faltam:
        _parar(f"o leitor não tem {', '.join(faltam)}")
    return modulo, hashlib.sha256(dados).hexdigest()


def _carregar_leitor(caminho: Path):
    """O ler_laudos.py dado, executado pelos bytes lidos (sem bytecode), e o SHA-256 desses bytes."""
    return _carregar_leitor_do_caminho(str(Path(caminho).resolve()))


# HTTP

class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    """Redirecionamento vira erro: o código de acesso nunca segue para outro endereço."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Sem proxy do ambiente: o código de acesso só vai ao serviço.
_ABRIDOR = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SemRedirecionar())


def _chamar(cfg: ConfigRodada, metodo: str, rota: str, corpo: bytes | None = None):
    """(status, JSON da resposta ou None). Erro de rede sobe como exceção."""
    cabecalhos = {"Authorization": "Bearer " + cfg.codigo}
    if corpo is not None:
        cabecalhos["Content-Type"] = TIPO_QUADRO
    pedido = urllib.request.Request(cfg.url_servico + rota, data=corpo, headers=cabecalhos, method=metodo)
    try:
        with _ABRIDOR.open(pedido, timeout=PRAZO_S) as resposta:
            status, dados = resposta.status, resposta.read()
    except urllib.error.HTTPError as erro:
        status = erro.code
        try:
            dados = erro.read()
        except OSError:
            dados = b""
        finally:
            erro.close()
    try:
        return status, json.loads(dados.decode("utf-8"))
    except ValueError:
        return status, None


def _versao_do_servico(cfg: ConfigRodada, pedido_sha256: str) -> dict:
    """A resposta de /versao. Para se o serviço não responde, usa outro pedido ou outro modelo."""
    try:
        status, versao = _chamar(cfg, "GET", ROTA_VERSAO)
    except Exception as erro:
        _parar(f"o serviço de leitura não respondeu em {ROTA_VERSAO} ({type(erro).__name__})")
    if status != 200 or not isinstance(versao, dict):
        motivo = versao.get("erro") if isinstance(versao, dict) else None
        _parar(f"{ROTA_VERSAO} respondeu {status}" + (f" ({motivo})" if isinstance(motivo, str) else ""))
    pedido = versao.get("pedido") if isinstance(versao.get("pedido"), dict) else {}
    if pedido.get("sha256") != pedido_sha256:
        _parar(f"o serviço usa o pedido de SHA-256 {pedido.get('sha256')!r}; o v3 do leitor é {pedido_sha256}")
    if versao.get("modelo") != cfg.modelo:
        _parar(f"o serviço lê com o modelo {versao.get('modelo')!r}; a rodada é de {cfg.modelo}")
    return versao


# Páginas

def _registro_da_pagina(documento: str, numero: int, cenario: str, inicio: float, fim: float,
                        status, resposta, erro) -> dict:
    """Uma página do registro, com as chaves de ler_laudos.ler_pagina mais `servico`."""
    tempos = resposta.get("tempos") if isinstance(resposta, dict) and isinstance(resposta.get("tempos"), dict) else {}
    primeiro, modelo_s = _numero(tempos.get("primeiro_token_s")), _numero(tempos.get("modelo_s"))
    saida_s = round(modelo_s - primeiro, 3) if primeiro is not None and modelo_s is not None else None
    tokens_saida = _numero(tempos.get("tokens_saida"))
    lido = None
    if erro is None:
        if status != 200:
            motivo = resposta.get("erro") if isinstance(resposta, dict) else None
            erro = f"HTTP {status}: {motivo}" if isinstance(motivo, str) else f"HTTP {status}"
        elif not isinstance(resposta, dict):
            erro = "resposta do serviço que não é JSON"
        else:
            try:
                lido = reconstruir_lido(resposta)  # None em página que falhou
            except ValueError:
                erro = "página pronta fora da forma"
    pronta = status == 200 and isinstance(resposta, dict) and resposta.get("estado") == "pronta"
    return {
        "pagina": f"{documento}-{numero}", "documento": documento, "cenario": cenario,
        "largura": _numero(tempos.get("imagem_largura")), "altura": _numero(tempos.get("imagem_altura")),
        "bytes": _numero(tempos.get("imagem_bytes")),
        "inicio_s": round(inicio, 3), "fim_s": round(fim, 3), "tempo_total_s": round(fim - inicio, 3),
        "tempo_carga_s": None, "tempo_entrada_s": primeiro, "tempo_saida_s": saida_s,
        "tempo_servidor_s": _numero(tempos.get("total_s")),
        "tokens_entrada": _numero(tempos.get("tokens_entrada")), "tokens_saida": tokens_saida,
        "tokens_por_s": round((tokens_saida or 0) / saida_s, 1) if saida_s else None,
        "raciocinio_caracteres": _numero(tempos.get("raciocinio_caracteres")),
        "resposta_aproveitavel": pronta and lido is not None,
        "itens": len(lido["itens"]) if lido is not None else None,
        "erro": erro, "lido": lido,
        "servico": {"status": status, "resposta": resposta},
    }


def _ler_pagina(cfg: ConfigRodada, tarefa: tuple, cenario: str) -> dict:
    """Confere o .quadros de novo, manda a página `numero` ao serviço e monta a página do registro."""
    doc, numero = tarefa
    cab, corpo = _percorrer(cfg.pasta, doc, cfg.dpi, guardar=numero)
    quadro = montar_cabecalho(*cab) + corpo
    del corpo
    status, resposta, erro = None, None, None
    inicio = time.time()
    try:
        status, resposta = _chamar(cfg, "POST", ROTA_LER, quadro)
    except Exception as e:
        erro = str(e)[:300]
    fim = time.time()
    del quadro
    return _registro_da_pagina(doc["id"], numero, cenario, inicio, fim, status, resposta, erro)


def _ler_paginas(cfg: ConfigRodada, tarefas: list, cenario: str) -> list:
    """As páginas lidas com `paralelo` ao mesmo tempo, na ordem das tarefas."""
    fila = concurrent.futures.ThreadPoolExecutor(max_workers=cfg.paralelo)
    try:
        return list(fila.map(lambda tarefa: _ler_pagina(cfg, tarefa, cenario), tarefas))
    except BaseException:
        fila.shutdown(wait=True, cancel_futures=True)
        raise
    finally:
        fila.shutdown(wait=True)


# A rodada

def _resumo(cfg: ConfigRodada, leitor, resultados: list, cenario: str, parede: float, amostrador) -> dict:
    """O resumo de ler_laudos.py, sem partida a frio nem conversão de PDF, mais `servico.endireitadas`."""
    tempos = [r["tempo_total_s"] for r in resultados]
    por_minuto = round(len(resultados) / parede * 60, 2) if resultados and parede > 0 else None
    memoria = amostrador.memoria if amostrador is not None else []
    uso = amostrador.uso if amostrador is not None else []
    com_velocidade = [r["tokens_por_s"] for r in resultados if r["tokens_por_s"]]
    resumo = {
        "paginas": len(resultados),
        "respostas_aproveitaveis": sum(1 for r in resultados if r["resposta_aproveitavel"]),
        "erros": sum(1 for r in resultados if r["erro"]),
        "partida_a_frio": None,
        "raciocinio_caracteres": sum(r.get("raciocinio_caracteres") or 0 for r in resultados),
        "quente": {
            "cenario": cenario, "paginas": len(resultados), "tempo_do_lote_s": round(parede, 2),
            "paginas_por_minuto": por_minuto,
            "tempo_por_pagina_s": {"media": round(sum(tempos) / len(tempos), 2) if tempos else None,
                                   "mediana": leitor.percentil(tempos, 50), "p95": leitor.percentil(tempos, 95),
                                   "minimo": round(min(tempos), 2) if tempos else None,
                                   "maximo": round(max(tempos), 2) if tempos else None},
            "tokens_por_s_media": (round(sum(com_velocidade) / max(1, len(com_velocidade)), 1)
                                   if resultados else None),
            "tokens_entrada_media": (round(sum(r["tokens_entrada"] or 0 for r in resultados) / len(resultados))
                                     if resultados else None),
            "tokens_saida_media": (round(sum(r["tokens_saida"] or 0 for r in resultados) / len(resultados))
                                   if resultados else None),
        },
        "placa": {"memoria_pico_mib": max(memoria) if memoria else None,
                  "uso_medio_pct": round(sum(uso) / len(uso), 1) if uso else None,
                  "amostras": len(memoria)},
        "conversao_pdf_em_imagem_s": None,
        "servico": {"endireitadas": sum(1 for r in resultados if isinstance(r["servico"]["resposta"], dict)
                                        and r["servico"]["resposta"].get("endireitada") is True)},
    }
    if cfg.preco_hora and por_minuto:
        resumo["custo"] = {"preco_hora_usd": cfg.preco_hora, "fonte": cfg.fonte_preco,
                           "usd_por_mil_paginas": round(cfg.preco_hora / (por_minuto * 60) * 1000, 3)}
    return resumo


def rodar(cfg: ConfigRodada, ambiente: dict, amostrar_placa: bool) -> dict:
    """Confere os quadros, lê todas as páginas pelo serviço e devolve o registro da rodada.

    Nada é mandado ao serviço antes de: o ambiente não repetir chave das entradas; a pasta
    inteira bater com o manifesto; o lote ser o da rodada e os documentos serem os do registro
    do lote; o /versao do serviço informar o pedido v3 do leitor e o modelo da rodada.
    """
    if not isinstance(ambiente, dict):
        _parar("o ambiente tem de ser um objeto")
    repetidas = sorted(set(CHAVES_DAS_ENTRADAS) & set(ambiente))
    if repetidas:
        _parar(f"o ambiente repete chaves das entradas: {', '.join(repetidas)}")
    manifesto, manifesto_sha256 = _ler_manifesto(cfg.pasta, cfg.dpi)
    if manifesto["lote"] != cfg.lote:
        _parar(f"o manifesto é do lote {manifesto['lote']}; a rodada é do {cfg.lote}")
    _conferir_com_o_lote(manifesto["documentos"], cfg.lote)
    leitor, leitor_sha256 = _carregar_leitor(cfg.leitor)
    pedido = leitor.PEDIDO_V3
    pedido_sha256 = hashlib.sha256(pedido.encode("utf-8")).hexdigest()
    versao = _versao_do_servico(cfg, pedido_sha256)

    documentos = sorted(manifesto["documentos"], key=lambda doc: doc["id"])
    tarefas = [(doc, numero) for doc in documentos for numero in range(1, doc["paginas"] + 1)]
    cenario = ("C2 quente, uma página por vez" if cfg.paralelo == 1
               else f"C3 quente, {cfg.paralelo} páginas ao mesmo tempo")

    amostrador = leitor.AmostradorDaPlaca() if amostrar_placa else None
    if amostrador is not None:
        amostrador.start()
    inicio = time.time()
    try:
        resultados = _ler_paginas(cfg, tarefas, cenario)
    finally:
        parede = time.time() - inicio
        if amostrador is not None:
            amostrador.parar.set()
            amostrador.join(timeout=5)

    modelo_do_ambiente = ambiente.get("modelo") if isinstance(ambiente.get("modelo"), dict) else {}
    entradas = {
        "lote": cfg.lote,
        "arquivos": [{"nome": doc["id"] + ".pdf", "sha256": doc["pdf_sha256"]} for doc in documentos],
        "pedido": {"versao": VERSAO_PEDIDO, "sha256": pedido_sha256, "texto": pedido},
        "parametros": {"temperature": TEMPERATURA, "num_ctx": modelo_do_ambiente.get("contexto_maximo"),
                       "num_predict": LIMITE_SAIDA, "raciocinio": False, "formato": "json",
                       "paralelo": cfg.paralelo, "partida_a_frio": False},
        "medida_dos_tempos": MEDIDA_DOS_TEMPOS,
        "imagem": {"dpi": cfg.dpi, "formato": FORMATO_IMAGEM},
        "quadros": {"dpi": cfg.dpi, "manifesto_sha256": manifesto_sha256,
                    "versao_da_caixa": manifesto["versao_da_caixa"], "origem": manifesto.get("origem"),
                    "quadros": {doc["id"]: doc["quadros_sha256"] for doc in documentos}},
        "servico": {"versao": versao, "imagem_do_conteiner": cfg.imagem_servico},
        "codigo_sha256": leitor.sha256_arquivo(os.path.abspath(__file__)),
        "leitor_sha256": leitor_sha256,
    }
    entradas.update(ambiente)  # sem chave repetida: conferido antes da primeira página

    return {
        "rodada": cfg.rodada, "protocolo": leitor.VERSAO_PROTOCOLO,
        "data_hora_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "observacao": cfg.observacao,
        "entradas": entradas,
        "modelos_carregados_antes": None,
        "conversao": None,
        "resumo": _resumo(cfg, leitor, resultados, cenario, parede, amostrador),
        "paginas": resultados,
    }


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(description="Rodada de leitura pelo serviço, com os quadros gravados pela caixa.")
    a.add_argument("--rodada", required=True)
    a.add_argument("--lote", required=True)
    a.add_argument("--quadros", required=True, type=Path, help="pasta quadros/<lote>/<dpi> com os .quadros e o manifesto")
    a.add_argument("--dpi", required=True, type=int)
    a.add_argument("--servico", required=True,
                   help="http://<IP>:<porta> do serviço de leitura, com o IP 127.0.0.1 ou da faixa 10.10.0.0/16")
    a.add_argument("--codigo-arquivo", default=None,
                   help="arquivo com o código de acesso; sem ele, o da variável LEITURA_CODIGO_ARQUIVO")
    a.add_argument("--modelo", required=True)
    a.add_argument("--paralelo", type=int, default=1, help=f"páginas ao mesmo tempo, de 1 a {PARALELO_MAXIMO}")
    a.add_argument("--preco-hora", type=float, default=None)
    a.add_argument("--fonte-preco", default=None)
    a.add_argument("--observacao", default="")
    a.add_argument("--imagem-servico", default=None, help="identificador da imagem do contêiner do serviço")
    a.add_argument("--leitor", required=True, type=Path, help="o ler_laudos.py das rodadas registradas")
    a.add_argument("--saida", required=True, type=Path, help="arquivo do registro; uma rodada não sobrescreve outra")
    arg = a.parse_args(argv)

    caminho_codigo = arg.codigo_arquivo if arg.codigo_arquivo is not None else os.environ.get(acesso.VARIAVEL_ARQUIVO)
    if not caminho_codigo:
        print(f"falta o arquivo do código de acesso (--codigo-arquivo ou {acesso.VARIAVEL_ARQUIVO})", file=sys.stderr)
        return 2
    try:
        # O mesmo carregamento do serviço: só a quebra de linha final sai do arquivo.
        codigo = acesso.carregar_codigo({acesso.VARIAVEL_ARQUIVO: caminho_codigo}).decode("ascii")
    except ConfiguracaoInvalida:
        print("o arquivo do código de acesso não tem um código válido", file=sys.stderr)
        return 2
    if arg.saida.exists():
        print(f"o registro {arg.saida} já existe; uma rodada não sobrescreve outra", file=sys.stderr)
        return 2
    try:
        cfg = ConfigRodada(rodada=arg.rodada, lote=arg.lote, pasta=arg.quadros, dpi=arg.dpi, url_servico=arg.servico,
                           codigo=codigo, modelo=arg.modelo, paralelo=arg.paralelo, preco_hora=arg.preco_hora,
                           fonte_preco=arg.fonte_preco, observacao=arg.observacao,
                           imagem_servico=arg.imagem_servico, leitor=arg.leitor)
    except ValueError as erro:
        print(f"configuração inválida: {erro}", file=sys.stderr)
        return 2

    leitor, _ = _carregar_leitor(cfg.leitor)
    registro = rodar(cfg, leitor.ambiente_vllm(cfg.modelo), amostrar_placa=True)
    arg.saida.parent.mkdir(parents=True, exist_ok=True)
    with open(arg.saida, "x", encoding="utf-8", newline="\n") as f:
        json.dump(registro, f, ensure_ascii=False, indent=1)
    print(json.dumps(registro["resumo"], ensure_ascii=False, indent=1))
    print("registro em", arg.saida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
