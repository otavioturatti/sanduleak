"""Serviço HTTP da caixa: a porta da máquina, chamada só pelo módulo de ingestão.

Rotas:
    POST /abrir    corpo = bytes do PDF, `Content-Length` obrigatório. 200 com os quadros
                   "pontos crus v1" concatenados; 422 {"recusa": motivo}; 503 sem lugar;
                   401 sem código ou com código errado;
    GET  /versao   com código: o dicionário da versão;
    GET  /saude    sem código: {"estado": "ok", "em_uso", "na_fila", "em_quarentena"}.
Outros caminhos, 404; outro método, 405.

Antes do código de acesso, só a linha do pedido e os cabeçalhos são lidos, com três
tetos: prazo TOTAL próprio e curto, `prazo_cabecalho_s` (gotejar não estica o prazo), no
máximo TETO_CABECALHOS bytes, e no máximo `max_conexoes` conexões ao mesmo tempo (acima
disso, 503 na hora, sem linha de execução e sem ler nada; o registro dessas recusas sai
agregado, uma linha por INTERVALO_RECUSAS_S, por outra linha de execução). O código vai
em `Authorization: Bearer <código>` e é comparado em tempo constante
(`acesso.autorizado`). Os limites (o teto de entrada) são os do abridor.

Ordem em POST /abrir:
  1. sem autorização: 401 com `WWW-Authenticate: Bearer`, sem ler o corpo;
  2. `Content-Length` ausente, repetido, fora de dígitos ASCII, ou `Transfer-Encoding`
     presente: 411 {"erro": "content_length"};
  3. `Content-Length` acima de `entrada_max_bytes`: 422 {"recusa": "grande_demais"}, sem ler;
  4. `admitir()` falso: 503 {"erro": "fila_cheia"}, sem ler;
  5. lê exatamente o corpo, com prazo total (curto: 400; prazo: 408);
  6. `abrir`: 200 com os cabeçalhos combinados e o corpo enviado do arquivo em pedaços
     de 1 MiB; `Recusa`: 422; `SemVaga`: 503 {"erro": "sem_vaga"}; outra exceção:
     500 {"erro": "interno"};
  7. `liberar()`, sempre que `admitir()` deu verdadeiro, e só nesse caso.

Quando a resposta sai sem o corpo ter sido lido (401, 411, 422 sem ler, 503 sem ler,
404, 405 com código), a escrita fecha logo depois da resposta e o que ainda chegar é
descartado, sem guardar nem interpretar, por no máximo DRENO_S ou DRENO_BYTES; então a
conexão fecha. Fechar na hora faria o cliente perder a resposta quando o corpo chega
depois do cabeçalho. O descarte acontece já sem admissão nem vaga.

Envio dos quadros: prazo total max(`prazo_leitura_s`, tamanho / VELOCIDADE_MINIMA_ENVIO),
conferido a cada pedaço, porque a vaga da máquina virtual fica presa enquanto o arquivo
é enviado. O SHA-256 é recalculado durante o envio, com um pedaço lido à frente;
se o arquivo divergir do que o abridor conferiu, o último pedaço não sai e a conexão
fecha, e o cliente nunca recebe um corpo inteiro diferente do `X-Quadros-Sha256`.

Nenhuma resposta de erro ecoa o pedido: os corpos são JSON com palavras fixas. O
`X-Pedido` do chamador só é usado depois do código de acesso e se casar com
`^[A-Za-z0-9-]{1,64}$`; fora disso, e em toda resposta antes do código, a caixa sorteia
um. Registros: uma linha JSON por evento (`nao_autorizado`, `recusa_http`, `envio`), só
com os campos de CAMPOS_DO_REGISTRO_HTTP: identificador, status, palavra do erro,
tamanhos e tempos. Nunca bytes do documento, cabeçalhos, caminho ou código de acesso.

O endereço de escuta é um IP literal que não seja o "qualquer endereço" (0.0.0.0, ::,
::ffff:0.0.0.0 e outras grafias), com porta de 1 a 65535; a porta 0 é recusada. Só
biblioteca padrão e as peças da caixa.
"""

import hashlib
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from ia.caixa.hospedeiro import acesso
from ia.caixa.hospedeiro.abridor import Abridor, Aberto, SemVaga, registrar_em_saida_padrao
from ia.caixa.limites import Limites
from ia.caixa.recusas import Recusa

PORTA = 8090
ENDERECO_PADRAO = ("127.0.0.1", PORTA)
ROTA_ABRIR = "/abrir"
ROTA_VERSAO = "/versao"
ROTA_SAUDE = "/saude"
ISOLAMENTO = "microvm"

PRAZO_CABECALHO_S = 5.0       # total da linha do pedido com os cabeçalhos, antes do código
PRAZO_LEITURA_S = 30.0        # cada leitura e cada escrita da conexão
PRAZO_CORPO_S = 120.0         # total do corpo (50 MiB a pelo menos 0,4 MiB/s); estimativa
# Envio dos quadros: prazo total max(PRAZO_LEITURA_S, tamanho / VELOCIDADE_MINIMA_ENVIO).
# O cliente é o módulo, na mesma rede; 2 GiB de saída dão 256 s. Estimativa.
VELOCIDADE_MINIMA_ENVIO = 8 * 1024 * 1024   # bytes por segundo
TETO_CABECALHOS = 16 * 1024   # linha do pedido e cabeçalhos juntos: o único cliente é o módulo
MAX_CONEXOES = 32             # conexões com linha de execução ao mesmo tempo
INTERVALO_RECUSAS_S = 1.0     # no máximo uma linha por intervalo para as conexões acima do teto
PEDACO = 1024 * 1024          # leitura do corpo e envio dos quadros
DRENO_S = 2.0                 # descarte depois de uma resposta sem ler o corpo
DRENO_BYTES = 1024 * 1024

CAMPOS_DO_REGISTRO_HTTP = frozenset({
    "evento", "pedido", "status", "erro", "bytes_entrada", "bytes_saida", "ms_envio",
    "conexoes_recusadas"})

_PEDIDO = re.compile(r"[A-Za-z0-9-]{1,64}")
_DIGITOS = re.compile(r"[0-9]+")
_VERSAO = re.compile(r"[0-9a-f]{16}")
_FIM_DA_CABECA = re.compile(rb"\n\r?\n")
_MAX_DIGITOS = 18
_TIPO_JSON = "application/json"
_TIPO_QUADROS = "application/octet-stream"
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_BINARY = getattr(os, "O_BINARY", 0)


# Configuração


def _qualquer_endereco(ip) -> bool:
    """0.0.0.0 ou :: em qualquer grafia, inclusive o IPv4 mapeado em IPv6 (::ffff:0.0.0.0)."""
    if ip.is_unspecified:
        return True
    mapeado = getattr(ip, "ipv4_mapped", None)
    return mapeado is not None and mapeado.is_unspecified


def _ip_de_escuta(host):
    """O IP literal de `host`, se ele servir para escutar; senão None."""
    if not isinstance(host, str) or not host or host != host.strip():
        return None
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return None
    return None if _qualquer_endereco(ip) else ip


def _porta_valida(porta) -> bool:
    return isinstance(porta, int) and not isinstance(porta, bool) and 1 <= porta <= 65535


def _conferir_endereco(endereco) -> tuple:
    """(host, porta, família) de um endereço de escuta aceito; senão `ValueError`."""
    if not isinstance(endereco, tuple) or len(endereco) != 2:
        raise ValueError("o endereço de escuta é uma tupla (ip, porta)")
    host, porta = endereco
    ip = _ip_de_escuta(host)
    if ip is None:
        raise ValueError("a caixa escuta num IP literal, nunca no 'qualquer endereço'")
    if not _porta_valida(porta):
        raise ValueError("a porta de escuta vai de 1 a 65535 (a porta 0 é recusada)")
    familia = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
    return host, porta, familia


def _json(dado) -> bytes:
    return json.dumps(dado, ensure_ascii=True, sort_keys=True, allow_nan=False).encode("ascii")


def _conferir_versao(versao, codigo: bytes) -> tuple:
    """(JSON da versão, versão de 16 hexadecimais); senão `ValueError`."""
    if not isinstance(versao, dict):
        raise ValueError("a versão é um dicionário")
    numero = versao.get("versao")
    if not isinstance(numero, str) or _VERSAO.fullmatch(numero) is None:
        raise ValueError("a versão precisa de 'versao' com 16 hexadecimais minúsculos")
    if versao.get("isolamento") != ISOLAMENTO:
        raise ValueError("a versão precisa de 'isolamento' igual a 'microvm'")
    try:
        corpo = _json(versao)
    except (TypeError, ValueError):
        corpo = None
    if corpo is None:
        raise ValueError("a versão precisa ser JSON sem NaN nem infinito")
    if codigo in corpo:
        raise ValueError("a versão não pode levar o código de acesso")
    return corpo, numero


# Servidor


class ServidorCaixa(ThreadingHTTPServer):
    """O servidor HTTP da caixa.

    `conexoes` conta as conexões com linha de execução, no máximo `max_conexoes`;
    acima disso a conexão recebe 503 na hora e fecha, sem linha de execução, e a recusa
    só é contada: o registro sai agregado, por outra linha de execução. Os prazos, a
    velocidade mínima de envio e o teto de conexões são atributos da classe (os testes
    os trocam). Os limites são os do abridor (`abridor.limites`).
    """

    daemon_threads = True
    request_queue_size = 64
    # No Windows, SO_REUSEADDR deixa outro processo escutar na mesma porta; SO_REUSEPORT nunca.
    allow_reuse_address = sys.platform != "win32"
    allow_reuse_port = False
    prazo_cabecalho_s = PRAZO_CABECALHO_S
    prazo_leitura_s = PRAZO_LEITURA_S
    prazo_corpo_s = PRAZO_CORPO_S
    velocidade_minima_envio = VELOCIDADE_MINIMA_ENVIO
    max_conexoes = MAX_CONEXOES

    def __init__(self, abridor: Abridor, codigo: bytes, versao: dict,
                 endereco: tuple = ENDERECO_PADRAO, *,
                 registrar: Callable[[dict], None] | None = None) -> None:
        if not acesso.codigo_valido(codigo):
            raise acesso.CodigoInvalido("código de acesso fora do formato")
        host, porta, familia = _conferir_endereco(endereco)
        self.versao_json, self.versao_caixa = _conferir_versao(versao, codigo)
        lim = getattr(abridor, "limites", None)
        if not isinstance(lim, Limites):
            raise TypeError("o abridor precisa expor os seus Limites em `limites`")
        if self.max_conexoes < 1:
            raise ValueError("o teto de conexões precisa ser ao menos 1")
        if not self.velocidade_minima_envio > 0:
            raise ValueError("a velocidade mínima de envio precisa ser positiva")
        self.abridor = abridor
        self.lim = lim
        self.registrar = registrar_em_saida_padrao if registrar is None else registrar
        self._codigo = codigo
        self._trava = threading.Lock()
        self._vagas_de_conexao = threading.BoundedSemaphore(self.max_conexoes)
        self.conexoes = 0
        self._recusadas = 0
        # Um identificador por intervalo: vai no X-Pedido de cada 503 do intervalo e no
        # `pedido` da linha que os conta.
        self._pedido_das_recusas = secrets.token_hex(16)
        self._relator = None
        self._parar_relator = threading.Event()
        self.address_family = familia
        super().__init__((host, porta), _Manipulador)

    def server_bind(self) -> None:
        # Sem o socket.getfqdn do HTTPServer: nenhuma consulta de nome ao subir.
        socketserver.TCPServer.server_bind(self)
        host, porta = self.server_address[:2]
        self.server_name, self.server_port = host, porta
        # Segunda conferência, no endereço de fato ligado.
        if _ip_de_escuta(str(host).split("%")[0]) is None or not _porta_valida(porta):
            raise ValueError("a caixa não escuta no 'qualquer endereço' nem na porta 0")

    def handle_error(self, request, client_address) -> None:
        # Nenhum traceback no fluxo de erros: ele poderia levar conteúdo.
        pass

    def autorizado(self, cabecalho: str | None) -> bool:
        return acesso.autorizado(cabecalho, self._codigo)

    def registrar_sem_falhar(self, evento: dict) -> None:
        # Um registro que falha (saída padrão fechada) não muda a resposta.
        try:
            self.registrar(evento)
        except Exception:
            pass

    # Teto de conexões: cada conexão aceita vira uma linha de execução; acima do teto, nem isso.

    def process_request(self, request, client_address) -> None:
        if not self._vagas_de_conexao.acquire(blocking=False):
            self._recusar_conexao(request)
            return
        with self._trava:
            self.conexoes += 1
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._soltar_conexao()
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._soltar_conexao()

    def _soltar_conexao(self) -> None:
        with self._trava:
            self.conexoes -= 1
        self._vagas_de_conexao.release()

    def _recusar_conexao(self, request) -> None:
        """503 sem ler nada e sem linha de execução: um envio só, sem esperar, e fecha.

        A linha de execução que aceita só conta a recusa. O registro sai agregado, por
        outra linha de execução (`_relatar_recusas`): um registrador entupido nunca
        trava a aceitação, e uma enxurrada de conexões não vira uma enxurrada de linhas.
        O X-Pedido do 503 é o identificador do intervalo, o mesmo `pedido` da linha que
        conta esta recusa. Se o relator não subir, o 503 sai do mesmo jeito e a próxima
        recusa tenta de novo; a contagem não se perde.
        """
        relator = None
        with self._trava:
            self._recusadas += 1
            pedido = self._pedido_das_recusas
            if self._relator is None:
                self._relator = relator = self._criar_relator()
        if relator is not None:
            try:
                relator.start()
            except RuntimeError:   # sem linha de execução nova (falta de recurso)
                with self._trava:
                    if self._relator is relator:
                        self._relator = None
        corpo = _json({"erro": "conexoes_demais"})
        cabeca = ("HTTP/1.0 503 Service Unavailable\r\n"
                  f"Content-Type: {_TIPO_JSON}\r\nContent-Length: {len(corpo)}\r\n"
                  f"X-Pedido: {pedido}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n")
        try:
            request.setblocking(False)
            request.send(cabeca.encode("ascii") + corpo)
        except OSError:
            pass
        self.shutdown_request(request)

    def _criar_relator(self) -> threading.Thread:
        return threading.Thread(target=self._relatar_recusas, name="caixa-relator-de-recusas",
                                daemon=True)

    def _relatar_recusas(self) -> None:
        """No máximo uma linha por INTERVALO_RECUSAS_S, com a contagem do período."""
        while not self._parar_relator.wait(INTERVALO_RECUSAS_S):
            self._emitir_recusas()
        self._emitir_recusas()

    def _emitir_recusas(self) -> None:
        with self._trava:
            contagem, self._recusadas = self._recusadas, 0
            pedido = self._pedido_das_recusas
            if contagem:
                self._pedido_das_recusas = secrets.token_hex(16)
        if contagem:
            self.registrar_sem_falhar({"evento": "recusa_http", "pedido": pedido, "status": 503,
                                       "erro": "conexoes_demais", "conexoes_recusadas": contagem})

    def server_close(self) -> None:
        """Para o relator (que escreve a contagem que faltar) e fecha a escuta. Um relator
        que nunca chegou a rodar não é esperado."""
        self._parar_relator.set()
        with self._trava:
            relator = self._relator
        if relator is not None and relator.ident is not None:
            try:
                relator.join(timeout=INTERVALO_RECUSAS_S * 2)
            except RuntimeError:
                pass
        super().server_close()


def criar_servidor(abridor: Abridor, codigo: bytes, versao: dict,
                   endereco: tuple = ENDERECO_PADRAO, *,
                   registrar: Callable[[dict], None] | None = None) -> ThreadingHTTPServer:
    """Cria o servidor já escutando em `endereco` (sem atender ainda).

    Os limites são os do próprio abridor (`abridor.limites`): dele sai o teto de entrada
    do passo 3. `registrar` recebe cada evento do serviço; sem ele, a saída padrão, como
    no abridor. Levanta `acesso.CodigoInvalido` com código fora do formato e
    `ValueError` com endereço ou versão recusados, antes de abrir qualquer soquete.
    """
    return ServidorCaixa(abridor, codigo, versao, endereco, registrar=registrar)


# Manipulador


class _CorpoIncompleto(Exception):
    """O corpo não chegou inteiro: o cliente fechou (fim) ou passou do prazo (tempo)."""

    def __init__(self, tempo: bool) -> None:
        super().__init__("tempo" if tempo else "fim")
        self.tempo = tempo


class _QuadrosDivergentes(Exception):
    """O arquivo dos quadros mudou, encolheu ou falhou na leitura depois da conferência."""


class _EnvioInterrompido(Exception):
    """A resposta 200 começou e não terminou; o evento `envio` já foi registrado."""


def _abrir_arquivo(caminho):
    descritor = os.open(caminho, os.O_RDONLY | _O_NOFOLLOW | _O_BINARY)
    try:
        return os.fdopen(descritor, "rb")
    except BaseException:
        os.close(descritor)
        raise


def _ler_exatamente(arquivo, n: int) -> bytes:
    try:
        dados = arquivo.read(n)
    except OSError:
        dados = None
    if dados is None or len(dados) != n:
        raise _QuadrosDivergentes()
    return dados


def _ms(inicio: float) -> int:
    return int(round((time.monotonic() - inicio) * 1000.0))


class _Manipulador(BaseHTTPRequestHandler):
    server: ServidorCaixa
    protocol_version = "HTTP/1.0"   # um pedido por conexão
    # Sem isto, a resposta a uma linha de pedido estragada sairia sem linha de status.
    default_request_version = "HTTP/1.0"
    server_version = "caixa"
    sys_version = ""

    def version_string(self) -> str:
        return self.server_version

    def log_message(self, formato, *args) -> None:
        pass

    def setup(self) -> None:
        self.timeout = self.server.prazo_leitura_s
        super().setup()

    # Recepção

    def handle_one_request(self) -> None:
        """Como o do http.server, mas com prazo total e teto de tamanho antes do código.

        A linha do pedido e os cabeçalhos chegam inteiros em até `prazo_cabecalho_s` e com
        até TETO_CABECALHOS bytes; só então o http.server os interpreta. Todo método vai
        para `_atender` (nada de 501 em HTML). O descarte depois de uma resposta sem ler
        o corpo fica para o fim, já sem admissão.
        """
        self.close_connection = True
        self._respondeu = False
        self._drenar = False
        self._enviando = False
        self.request_version = self.default_request_version
        self.requestline = ""
        self.command = ""
        self.path = ""
        try:
            cabeca, estado = self._ler_cabeca()
            if estado == "grande":
                self._recusar(431, "pedido_invalido")
            elif estado != "completa":
                # Conexão calada ou fechada sem mandar nada não é pedido: fecha em silêncio.
                if cabeca:
                    if estado == "tempo":
                        self._recusar(408, "prazo_esgotado")
                    else:
                        self._recusar(400, "pedido_invalido")
            elif not self._interpretar(cabeca):
                if not self._respondeu:   # linha vazia: o http.server desiste sem responder
                    self._recusar(400, "pedido_invalido")
            else:
                self._atender()
        except OSError:   # inclui TimeoutError: o cliente sumiu ou parou
            pass
        finally:
            self.close_connection = True
            if self._drenar:
                self._drenar_e_fechar()

    def _ler_cabeca(self) -> tuple:
        """Lê a linha do pedido e os cabeçalhos até a linha vazia. Devolve (bytes, estado).

        Estado "completa", "tempo" (passou do prazo total `prazo_cabecalho_s`), "fim" (o
        cliente fechou antes) ou "grande" (passou de TETO_CABECALHOS). Cada leitura espera
        no máximo o que falta do prazo e pega o que já chegou (peek); só consome até a
        linha vazia, e o começo do corpo fica no buffer para a leitura do corpo.
        """
        fim = time.monotonic() + self.server.prazo_cabecalho_s
        cabeca = b""
        try:
            while True:
                restante = fim - time.monotonic()
                if restante <= 0:
                    return cabeca, "tempo"
                self.connection.settimeout(restante)
                visto = self.rfile.peek(1)
                if not visto:
                    return cabeca, "fim"
                juntos = cabeca + visto
                achado = _FIM_DA_CABECA.search(juntos, max(0, len(cabeca) - 2))
                if achado is not None:
                    if achado.end() > TETO_CABECALHOS:
                        return cabeca, "grande"
                    cabeca += self.rfile.read(achado.end() - len(cabeca))
                    return cabeca, "completa"
                if len(juntos) > TETO_CABECALHOS:
                    return cabeca, "grande"
                cabeca += self.rfile.read(len(visto))
        except TimeoutError:
            return cabeca, "tempo"
        except OSError:
            return cabeca, "fim"

    def _interpretar(self, cabeca: bytes) -> bool:
        """`parse_request` do http.server sobre a cabeça já lida, sem tocar no soquete."""
        real = self.rfile
        self.rfile = io.BytesIO(cabeca)
        try:
            self.raw_requestline = self.rfile.readline(TETO_CABECALHOS + 1)
            return self.parse_request()
        finally:
            self.rfile = real

    def send_error(self, code, message=None, explain=None) -> None:
        """Pedido que nem chega a ser HTTP válido: JSON com palavra fixa, sem eco do pedido."""
        self._recusar(int(code), "pedido_invalido")

    def _um(self, nome: str) -> str | None:
        """O valor do cabeçalho, se veio exatamente uma vez."""
        valores = self.headers.get_all(nome) or []
        return valores[0] if len(valores) == 1 else None

    def _pedido(self) -> str:
        """O X-Pedido do chamador, se veio uma vez e casa com o formato; senão, um sorteado."""
        valor = self._um("X-Pedido")
        if valor is not None and _PEDIDO.fullmatch(valor):
            return valor
        return secrets.token_hex(16)

    def _tamanho_declarado(self) -> int | None:
        """Content-Length em dígitos ASCII, uma vez só, sem Transfer-Encoding. Senão None.

        Valores com mais de 18 dígitos significativos viram 10**18 (acima de qualquer teto).
        """
        if self.headers.get_all("Transfer-Encoding"):
            return None
        valor = self._um("Content-Length")
        if valor is None or _DIGITOS.fullmatch(valor) is None:
            return None
        valor = valor.lstrip("0") or "0"
        return int(valor) if len(valor) <= _MAX_DIGITOS else 10 ** _MAX_DIGITOS

    def _ler_corpo(self, n: int) -> bytearray:
        """Lê exatamente n bytes do corpo, com prazo total `prazo_corpo_s` e
        `prazo_leitura_s` por leitura. Levanta `_CorpoIncompleto`."""
        servidor = self.server
        fim = time.monotonic() + servidor.prazo_corpo_s
        corpo = bytearray(n)
        vista = memoryview(corpo)
        lidos = 0
        try:
            while lidos < n:
                restante = fim - time.monotonic()
                if restante <= 0:
                    raise _CorpoIncompleto(tempo=True)
                self.connection.settimeout(min(servidor.prazo_leitura_s, restante))
                k = self.rfile.readinto1(vista[lidos:lidos + min(n - lidos, PEDACO)])
                if not k:
                    raise _CorpoIncompleto(tempo=False)
                lidos += k
        except TimeoutError:
            raise _CorpoIncompleto(tempo=True) from None
        except OSError:
            raise _CorpoIncompleto(tempo=False) from None
        return corpo

    # Resposta

    def _registrar(self, evento: dict) -> None:
        self.server.registrar_sem_falhar(evento)

    def _responder_json(self, status: int, dado, pedido: str, extras=(), drenar: bool = False) -> None:
        """Responde em JSON; `dado` é dict ou bytes já em JSON. Com `drenar`, o que ainda
        chegar é descartado no fim (resposta que saiu sem ler o corpo)."""
        corpo = dado if isinstance(dado, bytes) else _json(dado)
        self._respondeu = True
        self.close_connection = True
        try:
            # A leitura deixa no soquete só o que sobrava do prazo; para escrever, volta inteiro.
            self.connection.settimeout(self.server.prazo_leitura_s)
            self.send_response(status)
            self.send_header("Content-Type", _TIPO_JSON)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("X-Pedido", pedido)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            for nome, valor in extras:
                self.send_header(nome, valor)
            self.end_headers()
            self.wfile.write(corpo)
        except OSError:
            return
        self._drenar = drenar

    def _recusar(self, status: int, erro: str, pedido: str | None = None,
                 bytes_entrada: int | None = None, drenar: bool = False, extras=(),
                 corpo: dict | None = None) -> None:
        """Registra `recusa_http` e responde {"erro": erro} (ou `corpo`)."""
        if pedido is None:
            pedido = secrets.token_hex(16)
        evento = {"evento": "recusa_http", "pedido": pedido, "status": status, "erro": erro}
        if bytes_entrada is not None:
            evento["bytes_entrada"] = bytes_entrada
        self._registrar(evento)
        self._responder_json(status, {"erro": erro} if corpo is None else corpo, pedido,
                             extras, drenar)

    def _drenar_e_fechar(self) -> None:
        """Depois de uma resposta sem ler o corpo: fecha a escrita e descarta o que ainda
        chegar, sem guardar nem interpretar, por no máximo DRENO_S ou DRENO_BYTES.

        Sem isso, fechar com bytes não lidos manda RST e o cliente pode perder a resposta.
        """
        conexao = self.connection
        try:
            conexao.shutdown(socket.SHUT_WR)
        except OSError:
            return
        fim = time.monotonic() + DRENO_S
        sobra = DRENO_BYTES
        try:
            while sobra > 0:
                restante = fim - time.monotonic()
                if restante <= 0:
                    break
                conexao.settimeout(restante)
                pedaco = conexao.recv(min(65536, sobra))
                if not pedaco:
                    break
                sobra -= len(pedaco)
        except OSError:
            pass

    # Rotas

    def _atender(self) -> None:
        try:
            rota, metodo = self.path, self.command
            if rota == ROTA_SAUDE:
                if metodo != "GET":
                    self._recusar(405, "metodo_nao_permitido", extras=[("Allow", "GET")])
                else:
                    self._saude()
                return
            if not self.server.autorizado(self._um("Authorization")):
                self._nao_autorizado()
                return
            pedido = self._pedido()
            if rota == ROTA_ABRIR:
                if metodo != "POST":
                    self._recusar(405, "metodo_nao_permitido", pedido, drenar=True,
                                  extras=[("Allow", "POST")])
                else:
                    self._abrir(pedido)
            elif rota == ROTA_VERSAO:
                if metodo != "GET":
                    self._recusar(405, "metodo_nao_permitido", pedido, drenar=True,
                                  extras=[("Allow", "GET")])
                else:
                    self._responder_json(200, self.server.versao_json, pedido)
            else:
                self._recusar(404, "nao_encontrado", pedido, drenar=True)
        except Exception:
            # Último recurso: nada de traceback nem de conteúdo. O corpo pode não ter sido
            # lido (falta de memória ao reservá-lo): descarte limitado, já sem admissão.
            if not self._respondeu:
                self._recusar(500, "interno", drenar=True)

    def _nao_autorizado(self) -> None:
        """401 sem ler o corpo; depois, o descarte limitado e o fim da conexão."""
        pedido = secrets.token_hex(16)
        self._registrar({"evento": "nao_autorizado", "pedido": pedido, "status": 401})
        self._responder_json(401, {"erro": "nao_autorizado"}, pedido,
                             extras=[("WWW-Authenticate", "Bearer")], drenar=True)

    def _saude(self) -> None:
        abridor = self.server.abridor
        self._responder_json(200, {"estado": "ok", "em_uso": abridor.em_uso(),
                                   "na_fila": abridor.na_fila(),
                                   "em_quarentena": abridor.em_quarentena()},
                             secrets.token_hex(16))

    def _abrir(self, pedido: str) -> None:
        servidor = self.server
        tamanho = self._tamanho_declarado()
        if tamanho is None:
            self._recusar(411, "content_length", pedido, drenar=True)
            return
        if tamanho > servidor.lim.entrada_max_bytes:
            self._recusar(422, "grande_demais", pedido, tamanho, drenar=True,
                          corpo={"recusa": "grande_demais"})
            return
        if not servidor.abridor.admitir():
            self._recusar(503, "fila_cheia", pedido, tamanho, drenar=True)
            return
        try:
            self._abrir_admitido(pedido, tamanho)
        finally:
            servidor.abridor.liberar()

    def _abrir_admitido(self, pedido: str, tamanho: int) -> None:
        try:
            corpo = self._ler_corpo(tamanho)
        except _CorpoIncompleto as incompleto:
            if incompleto.tempo:
                self._recusar(408, "prazo_esgotado", pedido, tamanho)
            else:
                self._recusar(400, "corpo_incompleto", pedido, tamanho)
            return
        try:
            with self.server.abridor.abrir(corpo, pedido) as aberto:
                corpo = None
                self._enviar_quadros(aberto, pedido)
        except Recusa as recusa:
            self._responder_json(422, {"recusa": recusa.motivo}, pedido)
        except SemVaga:
            self._responder_json(503, {"erro": "sem_vaga"}, pedido)
        except _EnvioInterrompido:
            pass   # a resposta 200 começou: a conexão só fecha
        except Exception:
            if not self._enviando:
                self._recusar(500, "interno", pedido, tamanho)

    def _enviar_quadros(self, aberto: Aberto, pedido: str) -> None:
        """200 com os quadros lidos do arquivo em pedaços de PEDACO, conferindo o SHA-256.

        O envio inteiro tem prazo total max(prazo_leitura_s, tamanho / velocidade mínima),
        conferido a cada pedaço, e cada escrita espera no máximo min(prazo_leitura_s, o que
        falta): a vaga da máquina virtual, presa enquanto o arquivo é enviado, volta no
        prazo mesmo com um cliente que lê devagar. Estourou, vira `cliente_caiu`.

        Um erro antes dos cabeçalhos sobe como está (500). Depois deles, registra o
        `envio` incompleto e levanta `_EnvioInterrompido`, que o abridor deixa passar
        (registro "interrompido") depois de limpar.
        """
        servidor = self.server
        inicio = time.monotonic()
        fim = inicio + max(servidor.prazo_leitura_s,
                           aberto.tamanho / servidor.velocidade_minima_envio)
        with _abrir_arquivo(aberto.caminho) as arquivo:
            arquivo.seek(aberto.inicio)
            self._enviando = True
            self._respondeu = True
            erro = None
            try:
                self._prazo_da_escrita(fim)
                self.send_response(200)
                self.send_header("Content-Type", _TIPO_QUADROS)
                self.send_header("Content-Length", str(aberto.tamanho))
                self.send_header("X-Total-Paginas", str(aberto.total_paginas))
                self.send_header("X-Pedido", pedido)
                self.send_header("X-Quadros-Sha256", aberto.sha256)
                self.send_header("X-Versao-Caixa", self.server.versao_caixa)
                self.send_header("X-Isolamento", ISOLAMENTO)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self._copiar(arquivo, aberto, fim)
            except _QuadrosDivergentes:
                erro = "quadros_divergentes"
            except OSError:
                erro = "cliente_caiu"
        evento = {"evento": "envio", "pedido": pedido, "status": 200,
                  "bytes_saida": aberto.tamanho, "ms_envio": _ms(inicio)}
        if erro is not None:
            evento["erro"] = erro
        self._registrar(evento)
        if erro is not None:
            raise _EnvioInterrompido()

    def _prazo_da_escrita(self, fim: float) -> None:
        """Cada escrita espera no máximo min(prazo_leitura_s, o que falta do prazo total);
        sem prazo sobrando, `TimeoutError` (que vira `cliente_caiu`)."""
        restante = fim - time.monotonic()
        if restante <= 0:
            raise TimeoutError("prazo total do envio esgotado")
        self.connection.settimeout(min(self.server.prazo_leitura_s, restante))

    def _copiar(self, arquivo, aberto: Aberto, fim: float) -> None:
        """Manda `aberto.tamanho` bytes com um pedaço lido à frente, cada escrita dentro do
        prazo total `fim`. O último pedaço só sai se o SHA-256 de tudo bater com o
        conferido pelo abridor."""
        resumo = hashlib.sha256()
        restante = aberto.tamanho
        atual = _ler_exatamente(arquivo, min(PEDACO, restante))
        restante -= len(atual)
        while True:
            resumo.update(atual)
            if restante == 0:
                if resumo.hexdigest() != aberto.sha256:
                    raise _QuadrosDivergentes()
                self._prazo_da_escrita(fim)
                self.wfile.write(atual)
                return
            proximo = _ler_exatamente(arquivo, min(PEDACO, restante))
            restante -= len(proximo)
            self._prazo_da_escrita(fim)
            self.wfile.write(atual)
            atual = proximo
