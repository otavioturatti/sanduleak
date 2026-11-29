"""O serviço HTTP do módulo: as sete chamadas do contrato que a aplicação faz (seção 8.2 do desenho; Tarefa 10).

Rotas, todas depois de conferir o código de acesso (`Authorization: Bearer <código>`):

    POST /leituras                       envio (Conta e Content-Length obrigatórios), 202 com o protocolo
    GET  /leituras/{p}                   consulta, conferida por validar_consulta antes de sair
    GET  /leituras/{p}/paginas/{n}.png   imagem da página (n sem zero à esquerda)
    GET  /leituras/{p}/copia-limpa.pdf   cópia limpa
    GET  /catalogo, /versao, /saude

Regras de guarda:
- O código vem antes de tudo, em todo caminho e em todo método. Sem ele, 401 sem ler nada do corpo; depois
  da resposta, o que o cliente ainda manda é descartado sem guardar nem interpretar, por até 2 s ou 1 MiB, e
  a conexão fecha (R28). O mesmo vale para toda resposta dada antes de o corpo ser lido inteiro.
- O "100 Continue" só sai quando o comandante começa a ler o corpo: 401, 400, 411 e 503 nunca convidam o corpo.
- Content-Length do envio: exatamente um, só dígitos (de 1 a 15), maior que zero; senão, ou com
  Transfer-Encoding, 411 sem chamar o comandante (R39). Acima de 50 MB vai ao comandante, que descarta o
  corpo em pedaços e recusa com grande_demais (202, como o contrato pede).
- O corpo do envio tem prazo total (PRAZO_DO_CORPO_S) além do prazo de cada leitura (PRAZO_DE_LEITURA_S):
  quem goteja não segura uma das vagas de recebimento além dele (R39). Estourado, o comandante dá o corpo como
  incompleto (sem protocolo, nada guardado, o envio volta à cota) e a resposta é 400 corpo_incompleto, se
  ainda der para responder.
- A linha de requisição e os cabeçalhos também têm prazo total (PRAZO_DO_CABECALHO_S, R41), contado desde a
  espera pelo pedido: quem goteja ali, ou deixa uma conexão parada, é cortado sem resposta. No máximo
  CONEXOES_MAXIMAS conexões abertas ao mesmo tempo (R41); acima disso, a conexão nova fecha na hora, sem
  nada ser lido.
- O caminho nunca vira caminho de arquivo e nada é decodificado: só o protocolo (UUID 4, conferido antes de
  qualquer leitura do diário) e o número da página passam ao comandante; `..`, `%2e%2e` e extensões não casam
  com rota nenhuma. Nenhuma rota devolve o original, e todo caminho sob /_simulador/ dá 404.
- Toda resposta leva `Cache-Control: no-store` e `X-Content-Type-Options: nosniff`; JSON sai em UTF-8.
- Um registro por chamada (rota do contrato ou "outra", situação, tempo, bytes da resposta e o protocolo),
  pela lista branca de ia.modulo.registro. Nunca o caminho cru, cabeçalho, código, conta ou nome de arquivo,
  e nunca a exceção (nada de traceback, que levaria as variáveis locais).

Só biblioteca padrão, ia.contrato e o próprio ia.modulo.
"""
from __future__ import annotations

import io
import json
import re
import socket
import socketserver
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ia.contrato.acesso import autorizado
from ia.contrato.esquema import (ContratoInvalido, codigo_valido, conta_valida, protocolo_valido, validar_catalogo,
                                 validar_consulta, validar_saude, validar_versao)
from ia.modulo import ConfiguracaoInvalida, registro
from ia.modulo.comandante import Comandante, CorpoIncompleto, Ocupado
from ia.modulo.configuracao import Configuracao
from ia.modulo.consulta import ResultadoIlegivel, montar_consulta, montar_saude, montar_versao, protocolo_conhecido
from ia.modulo.estado import DiarioInvalido
from ia.modulo.guarda import JaExiste, ObjetoCorrompido

# As sete chamadas do contrato, com os mesmos nomes do registro (e na mesma ordem de _TABELA).
ROTAS = registro.ROTAS

TIPO_JSON = "application/json; charset=utf-8"
PRAZO_DE_LEITURA_S = 30.0  # cada espera no soquete, por conexão (cliente parado não prende a linha de execução)
PRAZO_DO_CORPO_S = 120.0  # o corpo inteiro de um envio; 50 MB pela rede interna chegam muito antes
# R41: a linha de requisição e os cabeçalhos inteiros, desde a espera pelo pedido (vale também para a conexão
# reaproveitada parada); e as conexões abertas ao mesmo tempo (a aplicação usa poucas).
PRAZO_DO_CABECALHO_S = 10.0
CONEXOES_MAXIMAS = 32
SERVIDOR = "modulo-ingestao"  # o cabeçalho Server, sem versão
# R28: depois de uma resposta dada sem ler o corpo inteiro, o que o cliente ainda manda é descartado por no
# máximo este tempo e estes bytes, e a conexão fecha (ver _fechar_sem_cortar).
ESPERA_AO_FECHAR_S = 2.0
LIMITE_AO_FECHAR = 1024 * 1024
PEDACO = 64 * 1024
_MAIOR_TAMANHO = 2**63 - 1  # o maior que o diário guarda; 15 dígitos já ficam abaixo
_TAMANHO = re.compile(r"[0-9]{1,15}")  # só dígitos ASCII: "+5", "-1", "5 5", "1e3" e vazio ficam de fora
_NUMERO_DA_PAGINA = re.compile(r"[1-9][0-9]{0,2}")  # sem zero à esquerda
_SEGMENTO = r"([^/.]+)"  # um segmento sem ponto: "{p}.pdf" e ".." não chegam a ser protocolo
# (método, caminho, manipulador), casados com fullmatch, na ordem de ROTAS.
_TABELA = (
    ("POST", re.compile(r"/leituras"), "_enviar"),
    ("GET", re.compile(rf"/leituras/{_SEGMENTO}"), "_consultar"),
    ("GET", re.compile(rf"/leituras/{_SEGMENTO}/paginas/([0-9]{{1,9}})\.png"), "_imagem"),
    ("GET", re.compile(rf"/leituras/{_SEGMENTO}/copia-limpa\.pdf"), "_copia_limpa"),
    ("GET", re.compile(r"/catalogo"), "_catalogo"),
    ("GET", re.compile(r"/versao"), "_versao"),
    ("GET", re.compile(r"/saude"), "_saude"),
)


def _motivo_do_erro(erro: BaseException) -> str:
    """Só um motivo de vocabulário fechado, pelo tipo: nunca a mensagem nem a exceção."""
    if isinstance(erro, DiarioInvalido):
        return "diario_invalido"
    if isinstance(erro, (OSError, ObjetoCorrompido, JaExiste, ResultadoIlegivel)):
        return "guarda_falhou"
    return "erro_inesperado"


def _rota_do_pedido(metodo: str, caminho: str) -> str:
    """O nome da rota do contrato (como em ROTAS) para o registro; "outra" se o método ou o caminho não casam."""
    for rota, (metodo_da_rota, padrao, _nome) in zip(ROTAS, _TABELA):
        if metodo == metodo_da_rota and padrao.fullmatch(caminho) is not None:
            return rota
    return registro.ROTA_OUTRA


def _campo(erro: ContratoInvalido) -> str | None:
    """O caminho do primeiro erro do validador ("paginas[0].itens[1].valor"); a mensagem fica de fora."""
    return erro.erros[0].split(":", 1)[0].strip() if erro.erros else None


class _LeitorComPrazo(io.RawIOBase):
    """A leitura crua do soquete do pedido, com um prazo total que pode ser armado (R41).

    Armado (`fim` no relógio monotônico), cada leitura espera no máximo o menor entre o prazo de leitura e o
    que resta; sem prazo, TimeoutError sem nem tentar. Desarmado, lê com o prazo que estiver no soquete (o do
    corpo, posto por _Corpo). Nunca fecha o soquete: isso é do servidor.
    """

    def __init__(self, conexao: socket.socket, prazo_de_leitura_s: float):
        super().__init__()
        self._conexao = conexao
        self._prazo_de_leitura_s = prazo_de_leitura_s
        self.fim: float | None = None

    def readable(self) -> bool:
        return True

    def readinto(self, destino) -> int:
        if self.fim is not None:
            resta = self.fim - time.monotonic()
            if resta <= 0:
                raise TimeoutError("prazo_do_cabecalho")
            self._conexao.settimeout(min(self._prazo_de_leitura_s, resta))
        return self._conexao.recv_into(destino)


class _Corpo:
    """O corpo do envio como o comandante lê: no máximo o tamanho declarado, com prazo total e prazo por leitura.

    Cada `read` faz no máximo uma leitura no soquete (read1) e espera no máximo o menor entre o prazo de
    leitura e o que resta do prazo total. Sem prazo, TimeoutError (um OSError, que o comandante trata como
    corpo incompleto) sem nem tentar. O "100 Continue" pendente sai na primeira leitura.
    """

    def __init__(self, manipulador: _Manipulador, tamanho: int, prazo_total_s: float, prazo_de_leitura_s: float):
        self._manipulador = manipulador
        self._falta = tamanho
        self._fim = time.monotonic() + prazo_total_s
        self._prazo_de_leitura_s = prazo_de_leitura_s

    def read(self, n: int | None = -1) -> bytes:
        if self._falta <= 0:
            return b""
        n = self._falta if n is None or n < 0 else min(n, self._falta)
        if n == 0:
            return b""
        resta = self._fim - time.monotonic()
        if resta <= 0:
            raise TimeoutError("prazo_do_corpo")
        manipulador = self._manipulador
        manipulador._continuar()
        manipulador.connection.settimeout(min(self._prazo_de_leitura_s, resta))
        pedaco = manipulador.rfile.read1(n)
        self._falta -= len(pedaco)
        return pedaco


class _Manipulador(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True  # cabeçalho e corpo saem em escritas separadas

    server: _Servidor

    # O ciclo de uma conexão e de um pedido.

    def setup(self) -> None:
        self.timeout = self.server.prazo_de_leitura_s
        super().setup()
        # O rfile da biblioteca troca pelo leitor com prazo; o dela é fechado (sem fechar o soquete).
        da_biblioteca = self.rfile
        self._leitor = _LeitorComPrazo(self.connection, self.timeout)
        self.rfile = io.BufferedReader(self._leitor)
        da_biblioteca.close()

    def handle(self) -> None:
        self._esperar_ao_fechar = False
        super().handle()
        if self._esperar_ao_fechar:
            self._fechar_sem_cortar()

    def _fechar_sem_cortar(self) -> None:
        """Termina a conexão depois de uma resposta dada sem ler o corpo inteiro (R28).

        Fechar o soquete com bytes do cliente por ler faz o sistema mandar RST, e o cliente perde a resposta
        que já recebeu. Então: avisa o fim da resposta (FIN) e joga fora, sem guardar nem interpretar, o que
        ainda chegar, até o cliente fechar, por no máximo ESPERA_AO_FECHAR_S e LIMITE_AO_FECHAR bytes.
        """
        try:
            self.connection.shutdown(socket.SHUT_WR)
            prazo = time.monotonic() + ESPERA_AO_FECHAR_S
            descartados = 0
            while descartados < LIMITE_AO_FECHAR:
                resta = prazo - time.monotonic()
                if resta <= 0:
                    return
                self.connection.settimeout(resta)
                pedaco = self.connection.recv(min(PEDACO, LIMITE_AO_FECHAR - descartados))
                if not pedaco:
                    return
                descartados += len(pedaco)
        except OSError:
            pass

    def handle_one_request(self) -> None:
        """Como o da biblioteca, mas sem `do_<MÉTODO>`: todo pedido passa por `_atender`, para o código ser
        conferido antes de qualquer resposta, até a de método errado."""
        self._inicio = time.monotonic()
        self._caminho = "-"
        self._rota = registro.ROTA_OUTRA
        self._protocolo: str | None = None
        self._status: int | None = None
        self._bytes = 0
        self._autorizado = False
        self._falta_ler: int | None = None  # bytes do corpo ainda não lidos; None: desconhecido
        self._espera_100 = False
        self._respondido = False
        try:
            # R41: prazo total para a linha de requisição e os cabeçalhos, desde a espera pelo pedido.
            # Estourado, TimeoutError: a conexão fecha sem resposta.
            self._leitor.fim = time.monotonic() + self.server.prazo_do_cabecalho_s
            try:
                self.raw_requestline = self.rfile.readline(65537)
                if len(self.raw_requestline) > 65536:
                    self.requestline = self.request_version = self.command = ""
                    self.send_error(414)
                    return
                if not self.raw_requestline:
                    self.close_connection = True
                    return
                if not self.parse_request():  # a resposta de erro já saiu por send_error
                    return
            finally:
                self._leitor.fim = None
            self.connection.settimeout(self.timeout)
            self._atender()
            self.wfile.flush()
        except OSError:  # conexão caída ou cliente parado além do prazo: descarta a conexão
            self.close_connection = True
        finally:
            if self._status is not None:
                self._anotar({"evento": "chamada", "rota": self._rota, "status": self._status,
                              "ms": round((time.monotonic() - self._inicio) * 1000, 1), "bytes": self._bytes,
                              "protocolo": self._protocolo})

    def handle_expect_100(self) -> bool:
        self._espera_100 = True  # o "100 Continue" fica para quando o corpo for lido (ver _Corpo)
        return True

    def _atender(self) -> None:
        self._caminho = self.path.split("?", 1)[0]
        try:
            self._rota = _rota_do_pedido(self.command, self._caminho)  # só para o registro; nada é despachado
            if not self._codigo_confere():
                self._erro(401, "codigo_de_acesso", (("WWW-Authenticate", "Bearer"),))
                return
            self._autorizado = True
            self._falta_ler = self._corpo_declarado()
            self._rotear()
        except Exception as erro:  # noqa: BLE001 - nenhuma exceção vira traceback nem sai na resposta
            motivo = _motivo_do_erro(erro)
            respondido = self._respondido
            del erro
            self._falta_ler = None  # o estado do pedido é desconhecido: a conexão fecha
            if respondido:  # caiu ao escrever a resposta: o cliente foi embora
                self.close_connection = True
                return
            self._anotar({"evento": "erro_interno", "motivo": motivo, "protocolo": self._protocolo})
            self._erro(500, "interno")

    def _rotear(self) -> None:
        for metodo, padrao, nome in _TABELA:
            casou = padrao.fullmatch(self._caminho)
            if casou is None:
                continue
            if self.command != metodo:
                self._erro(405, "metodo_nao_permitido", (("Allow", metodo),))
                return
            getattr(self, nome)(*casou.groups())
            return
        self._erro(404, "nao_encontrado")

    # Cabeçalhos e corpo.

    def _valores(self, nome: str) -> list[str]:
        """Todos os valores do cabeçalho (nenhum se o pedido não tem cabeçalhos)."""
        obter = getattr(getattr(self, "headers", None), "get_all", None)
        return list(obter(nome) or []) if obter is not None else []

    def _codigo_confere(self) -> bool:
        valores = self._valores("Authorization")
        return autorizado(valores[0] if len(valores) == 1 else None, self.server._codigo)

    def _corpo_declarado(self) -> int | None:
        """Bytes do corpo pelo Content-Length; 0 sem corpo; None se repetido, fora do formato ou com Transfer-Encoding."""
        if self._valores("Transfer-Encoding"):
            return None
        tamanhos = self._valores("Content-Length")
        if not tamanhos:
            return 0
        if len(tamanhos) != 1 or not _TAMANHO.fullmatch(tamanhos[0]):
            return None
        return int(tamanhos[0])

    def _continuar(self) -> None:
        """Manda o "100 Continue" se o cliente pediu e ainda não recebeu."""
        if self._espera_100:
            self._espera_100 = False
            self.send_response_only(100)
            self.end_headers()

    def _precisa_fechar(self) -> bool:
        """Sem código, ou com corpo que não foi lido inteiro (ou de tamanho desconhecido), a conexão fecha."""
        return not self._autorizado or self._falta_ler != 0 or self.close_connection

    # Respostas.

    def _responder(self, status: int, corpo: bytes, tipo: str, cabecalhos: tuple = ()) -> None:
        fechar = self._precisa_fechar()
        # Fecha com corpo possivelmente pendente: espera o cliente antes de fechar (ver _fechar_sem_cortar).
        self._esperar_ao_fechar = fechar and not (self._autorizado and self._falta_ler == 0)
        self._respondido = True
        self._status, self._bytes = status, len(corpo)
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for nome, valor in cabecalhos:
            self.send_header(nome, valor)
        if fechar:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":  # resposta a HEAD nunca leva corpo
            self.wfile.write(corpo)

    def _json(self, status: int, obj: object, cabecalhos: tuple = ()) -> None:
        corpo = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self._responder(status, corpo, TIPO_JSON, cabecalhos)

    def _erro(self, status: int, codigo: str, cabecalhos: tuple = ()) -> None:
        self._json(status, {"erro": codigo}, cabecalhos)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """Pedido que nem se entende como HTTP (linha ou cabeçalho malformado): JSON, e a conexão fecha."""
        if self.request_version == "HTTP/0.9":
            # Linha malformada: sem isto a resposta sairia sem linha de situação nem cabeçalhos.
            self.request_version = self.protocol_version
        self._autorizado = False
        self._json(int(code), {"erro": "pedido_invalido"})

    def _anotar(self, linha: dict) -> None:
        """Um registro nunca derruba uma resposta."""
        try:
            self.server.registrar(linha)
        except Exception:  # noqa: BLE001
            pass

    def _anotar_fora_do_contrato(self, motivo: str, erro: ContratoInvalido) -> None:
        self._anotar({"evento": "erro_interno", "motivo": motivo, "campo": _campo(erro), "protocolo": self._protocolo})

    # As rotas.

    def _enviar(self) -> None:
        contas = self._valores("Conta")
        if not contas:
            self._erro(400, "conta_ausente")
            return
        if len(contas) != 1 or not conta_valida(contas[0]):
            self._erro(400, "conta_invalida")
            return
        tamanho = self._falta_ler
        if not self._valores("Content-Length") or tamanho is None or not 0 < tamanho <= _MAIOR_TAMANHO:
            self._falta_ler = None  # não dá para saber onde o corpo acaba: a conexão fecha
            self._erro(411, "tamanho_ausente")
            return
        corpo = _Corpo(self, tamanho, self.server.prazo_do_corpo_s, self.timeout)
        recusa: str | None = None
        protocolo: str | None = None
        try:
            protocolo = self.server.comandante.receber(corpo, tamanho, contas[0])  # type: ignore[arg-type]
        except Ocupado:
            recusa = "ocupado"  # nada foi lido: o corpo inteiro ainda falta
        except CorpoIncompleto:
            recusa = "corpo_incompleto"
            self._falta_ler = None
        finally:
            self.connection.settimeout(self.timeout)
        if recusa == "ocupado":
            self._erro(503, "ocupado")
            return
        if recusa == "corpo_incompleto":
            self._erro(400, "corpo_incompleto")
            return
        self._falta_ler = 0
        self._protocolo = protocolo
        self._json(202, {"protocolo": protocolo})

    def _consultar(self, protocolo: str) -> None:
        c = self.server.comandante
        vista = None
        if protocolo_conhecido(c, protocolo):  # antes de tocar no diário: nada de trava por protocolo inventado
            self._protocolo = protocolo
            vista = montar_consulta(c, protocolo)
        if vista is None:
            self._erro(404, "protocolo_desconhecido")
            return
        valida = True
        try:
            validar_consulta(vista)
        except ContratoInvalido as erro:
            valida = False
            self._anotar_fora_do_contrato("consulta_fora_do_contrato", erro)
        if not valida:
            self._erro(500, "interno")  # nada da consulta sai na resposta
            return
        self._json(200, vista)

    def _arquivo(self, protocolo: str, ler: Callable[[Comandante], bytes | None], tipo: str) -> None:
        c = self.server.comandante
        conteudo = None
        if protocolo_conhecido(c, protocolo):
            self._protocolo = protocolo
            conteudo = ler(c)
        if conteudo is None:
            self._erro(404, "nao_disponivel")
        else:
            self._responder(200, conteudo, tipo)

    def _imagem(self, protocolo: str, numero: str) -> None:
        if _NUMERO_DA_PAGINA.fullmatch(numero) is None:  # 0, zero à esquerda ou acima de 999
            self._erro(404, "nao_disponivel")
            return
        self._arquivo(protocolo, lambda c: c.png(protocolo, int(numero)), "image/png")

    def _copia_limpa(self, protocolo: str) -> None:
        self._arquivo(protocolo, lambda c: c.copia_limpa(protocolo), "application/pdf")

    def _catalogo(self) -> None:
        catalogo = self.server.comandante.catalogo_conhecido
        if catalogo is None:
            self._erro(503, "catalogo_indisponivel")
            return
        self._pequena(catalogo, validar_catalogo, "catalogo_fora_do_contrato")

    def _versao(self) -> None:
        self._pequena(montar_versao(self.server.comandante), validar_versao, "consulta_fora_do_contrato")

    def _saude(self) -> None:
        self._pequena(montar_saude(self.server.comandante), validar_saude, "consulta_fora_do_contrato")

    def _pequena(self, obj: object, validar: Callable[[object], None], motivo: str) -> None:
        valida = True
        try:
            validar(obj)
        except ContratoInvalido as erro:
            valida = False
            self._anotar_fora_do_contrato(motivo, erro)
        if not valida:
            self._erro(500, "interno")
            return
        self._json(200, obj)

    # Registro e identificação.

    def log_message(self, format: str, *args: object) -> None:
        """Silenciado: o registro de cada chamada sai em handle_one_request, pela lista branca."""

    def version_string(self) -> str:
        return SERVIDOR  # sem versão do módulo nem do Python


class _Servidor(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128  # a aplicação consulta enquanto envia: várias conexões chegam juntas
    # No Windows, SO_REUSEADDR deixa dois programas escutarem a mesma porta sem erro.
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, endereco: str, porta: int, codigo: str, comandante: Comandante):
        self._codigo = codigo
        self.comandante = comandante
        self.prazo_de_leitura_s = PRAZO_DE_LEITURA_S
        self.prazo_do_corpo_s = PRAZO_DO_CORPO_S
        self.prazo_do_cabecalho_s = PRAZO_DO_CABECALHO_S
        self.conexoes_maximas = CONEXOES_MAXIMAS
        self.registrar: Callable[[dict], None] = registro.emitir
        self._trava_das_conexoes = threading.Lock()
        self._conexoes_abertas = 0
        super().__init__((endereco, porta), _Manipulador)

    @property
    def conexoes_abertas(self) -> int:
        with self._trava_das_conexoes:
            return self._conexoes_abertas

    def process_request(self, request, client_address) -> None:
        """R41: no teto de conexões abertas, a nova fecha na hora, sem nada lido; senão, uma linha de execução."""
        with self._trava_das_conexoes:
            no_teto = self._conexoes_abertas >= self.conexoes_maximas
            if not no_teto:
                self._conexoes_abertas += 1
        if no_teto:
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._fechou_uma()
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._fechou_uma()

    def _fechou_uma(self) -> None:
        with self._trava_das_conexoes:
            self._conexoes_abertas -= 1

    def server_bind(self) -> None:
        # Sem o socket.getfqdn do HTTPServer, que pode demorar segundos procurando nome.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request: object, client_address: object) -> None:
        # Só o que escapou do manipulador, e sem traceback nem endereço do cliente.
        try:
            self.registrar({"evento": "erro_interno", "motivo": "erro_inesperado"})
        except Exception:  # noqa: BLE001
            pass


def criar_servidor(config: Configuracao, comandante: Comandante) -> ThreadingHTTPServer:
    """O servidor do módulo, já escutando em config.endereco:config.porta (0 sorteia; a de verdade fica em
    `server_address[1]`). Quem chama roda `serve_forever` e, no fim, `shutdown` e `server_close`.

    Os prazos ficam em `prazo_de_leitura_s` e `prazo_do_corpo_s`, e os registros vão para `registrar`
    (registro.emitir); os três podem ser trocados antes de servir.
    """
    if not (isinstance(config.codigo_app, str) and codigo_valido(config.codigo_app)):
        raise ConfiguracaoInvalida("ingestao_codigo")
    return _Servidor(config.endereco, config.porta, config.codigo_app, comandante)
