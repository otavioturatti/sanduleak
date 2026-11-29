"""O simulador em HTTP: as mesmas chamadas do módulo de ingestão (seção 8.2 do desenho).

Rotas, todas depois de conferir o código de acesso (`Authorization: Bearer <código>`):

    POST /leituras                         envio (cabeçalho Conta obrigatório), 202 com protocolo
    GET  /leituras/{p}                     consulta
    GET  /leituras/{p}/paginas/{n}.png     imagem da página
    GET  /leituras/{p}/copia-limpa.pdf     cópia limpa
    GET  /catalogo, /versao, /saude
    GET  /_simulador/situacao              situações provocadas (só existe no simulador)
    PUT  /_simulador/situacao

Regras de guarda:
- Com 401, nada do corpo é lido para responder, e a conexão fecha. O "100 Continue" só
  sai depois de conferir o código (e a Conta, no envio), para o corpo nem ser convidado
  antes disso. Depois da resposta, o que o cliente ainda manda é jogado fora, sem guardar,
  por até ESPERA_AO_FECHAR_S e LIMITE_AO_FECHAR (2 s ou 1 MiB, R28), só para o fechamento
  não virar RST (ver _fechar_sem_cortar).
- O caminho nunca vira caminho de arquivo: só o protocolo (UUID 4 em minúsculas) e o
  número da página (1 a 999, sem zero à esquerda) passam para a Simulacao. Nada é
  decodificado, então `..`, `%2e%2e` e `%2F` não casam com rota nenhuma.
- O original enviado nunca volta: nenhuma rota devolve o corpo recebido.
- Toda resposta leva `Cache-Control: no-store`; JSON sai em UTF-8 de verdade
  (`ensure_ascii=False`), qualquer que seja a codificação do terminal.
- O registro de cada pedido vai para o erro padrão com método, caminho (sem a parte
  depois de `?`) e situação, nada mais.

Só biblioteca padrão: roda no computador do Kristen.
"""
from __future__ import annotations

import json
import re
import socket
import socketserver
import sys
import time
import traceback
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ia.contrato.acesso import autorizado
from ia.contrato.esquema import LIMITE_DE_BYTES, codigo_valido, conta_valida, protocolo_valido
from ia.simulador.simulacao import VERSAO_DO_SIMULADOR, SemMaterial, Simulacao, SituacaoInvalida

TIPO_JSON = "application/json; charset=utf-8"
PEDACO = 64 * 1024  # o corpo acima do limite é descartado nestes pedaços, sem guardar
LIMITE_DA_SITUACAO = 4096  # bytes do corpo de PUT /_simulador/situacao
TEMPO_LIMITE_S = 30  # cliente parado não prende a linha de execução
# R28: depois de uma resposta dada sem ler o corpo (401, 411, 500), o servidor ainda descarta
# o que o cliente manda por no máximo este tempo e estes bytes, e fecha (ver _fechar_sem_cortar).
ESPERA_AO_FECHAR_S = 2.0
LIMITE_AO_FECHAR = 1024 * 1024  # 1 MiB

# Content-Length só com dígitos ("+5", "-1", "5 5" e vazio são recusados); 15 dígitos bastam.
_TAMANHO = re.compile(r"[0-9]{1,15}")
_REGISTRO_MAXIMO = 300  # caracteres do caminho no registro

# (padrão do caminho, {método: nome do método do manipulador}). Casados com fullmatch.
_ROTAS = (
    (re.compile(r"/leituras"), {"POST": "_enviar"}),
    (re.compile(r"/leituras/([^/]+)"), {"GET": "_consultar"}),
    (re.compile(r"/leituras/([^/]+)/paginas/([1-9][0-9]{0,2})\.png"), {"GET": "_imagem"}),
    (re.compile(r"/leituras/([^/]+)/copia-limpa\.pdf"), {"GET": "_copia_limpa"}),
    (re.compile(r"/catalogo"), {"GET": "_catalogo"}),
    (re.compile(r"/versao"), {"GET": "_versao"}),
    (re.compile(r"/saude"), {"GET": "_saude"}),
    (re.compile(r"/_simulador/situacao"), {"GET": "_ver_situacao", "PUT": "_mudar_situacao"}),
)


def _registrar(texto: str) -> None:
    """Escreve no erro padrão. Registro nunca derruba uma resposta."""
    fluxo = sys.stderr
    if fluxo is None:  # pythonw, sem terminal
        return
    try:
        fluxo.write(texto if texto.endswith("\n") else texto + "\n")
        fluxo.flush()
    except (OSError, ValueError):
        pass


def _para_registro(texto: object) -> str:
    """Só ASCII visível, para o registro não carregar sequência de controle do terminal."""
    texto = texto if isinstance(texto, str) and texto else "-"
    return "".join(c if " " < c <= "~" else "?" for c in texto[:_REGISTRO_MAXIMO])


class _Manipulador(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = TEMPO_LIMITE_S
    disable_nagle_algorithm = True  # cabeçalho e corpo saem em escritas separadas

    server: _Servidor

    # O ciclo de um pedido.

    def handle(self) -> None:
        self._esperar_ao_fechar = False
        super().handle()
        if self._esperar_ao_fechar:
            self._fechar_sem_cortar()

    def _fechar_sem_cortar(self) -> None:
        """Termina a conexão depois de uma resposta dada sem ler o corpo (401, 411, 500, pedido malformado).

        A resposta já saiu e nada do corpo foi usado para decidi-la. Mas fechar o socket com
        bytes do cliente ainda por ler faz o sistema mandar RST, e no Windows o cliente perde a
        resposta que já recebeu (vê "conexão reiniciada" em vez do 401). Por isso o servidor avisa
        o fim da resposta (FIN) e joga fora, sem guardar nem interpretar, o que ainda chegar, até
        o cliente fechar, por no máximo ESPERA_AO_FECHAR_S segundos e LIMITE_AO_FECHAR bytes (R28).
        Passou disso, fecha assim mesmo.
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
                # Nunca pede além do que resta do teto: o total descartado não passa de LIMITE_AO_FECHAR.
                pedaco = self.connection.recv(min(PEDACO, LIMITE_AO_FECHAR - descartados))
                if not pedaco:
                    return
                descartados += len(pedaco)
        except OSError:
            pass

    def handle_one_request(self) -> None:
        """Como o da biblioteca, mas sem escolher `do_<MÉTODO>`: todo método passa por `_atender`,
        para o código ser conferido antes de qualquer resposta, até a de método desconhecido."""
        self._caminho = "-"
        self._autorizado = False
        self._falta_ler: int | None = None  # bytes do corpo ainda não lidos; None: desconhecido
        self._espera_100 = False
        self._respondido = False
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
            self._atender()
            self.wfile.flush()
        except OSError:  # conexão caída ou cliente parado mais que o tempo limite: descarta a conexão
            self.close_connection = True

    def handle_expect_100(self) -> bool:
        # O "100 Continue" fica para depois de conferir o código (ver _continuar).
        self._espera_100 = True
        return True

    def _atender(self) -> None:
        self._caminho = self.path.split("?", 1)[0]
        try:
            if self.server.ao_receber is not None:
                self.server.ao_receber(self.command, self._caminho)
            if not self._codigo_confere():
                self._erro(401, "codigo_de_acesso", cabecalhos=(("WWW-Authenticate", "Bearer"),))
                return
            self._autorizado = True
            self._falta_ler = self._corpo_declarado()
            self._rotear()
        except OSError:
            raise
        except Exception:
            _registrar(f"erro interno ao atender {_para_registro(self.command)} {_para_registro(self._caminho)}:\n"
                       + traceback.format_exc())
            if self._respondido:
                self.close_connection = True
                return
            self._autorizado = False  # fecha a conexão: o estado do pedido é desconhecido
            self._erro(500, "erro_interno")

    def _rotear(self) -> None:
        for padrao, metodos in _ROTAS:
            casou = padrao.fullmatch(self._caminho)
            if casou is None:
                continue
            nome = metodos.get(self.command)
            if nome is None:
                self._erro(405, "metodo_nao_permitido", cabecalhos=(("Allow", ", ".join(metodos)),))
            else:
                getattr(self, nome)(*casou.groups())
            return
        self._erro(404, "nao_encontrado")

    # Cabeçalhos e corpo.

    def _valores(self, nome: str) -> list[str]:
        """Todos os valores do cabeçalho (nenhum em pedido HTTP/0.9, que não tem cabeçalho)."""
        obter = getattr(self.headers, "get_all", None)
        return list(obter(nome) or []) if obter is not None else []

    def _codigo_confere(self) -> bool:
        valores = self._valores("Authorization")
        return autorizado(valores[0] if len(valores) == 1 else None, self.server.codigo_de_acesso)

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

    def _tamanho_exigido(self) -> int | None:
        """O tamanho declarado para envio e situação: None se faltar Content-Length válido (411)."""
        if not self._valores("Content-Length") or self._falta_ler is None:
            self._falta_ler = None  # não dá para saber onde o corpo acaba: a conexão fecha
            return None
        return self._falta_ler

    def _continuar(self) -> None:
        """Manda o "100 Continue" se o cliente pediu e ainda não recebeu."""
        if self._espera_100:
            self._espera_100 = False
            self.send_response_only(100)
            self.end_headers()

    def _ler(self, tamanho: int, guardar: bool) -> tuple[bool, bytes]:
        """Lê `tamanho` bytes do corpo em pedaços. Devolve (completo, corpo); sem guardar, o corpo volta vazio."""
        partes = []
        falta = tamanho
        try:
            while falta > 0:
                parte = self.rfile.read(min(falta, PEDACO))
                if not parte:
                    break
                falta -= len(parte)
                if guardar:
                    partes.append(parte)
        except TimeoutError:
            pass
        if falta > 0:
            self._falta_ler = None
            return False, b""
        self._falta_ler = 0
        return True, b"".join(partes)

    def _precisa_fechar(self) -> bool:
        """Decide, antes de responder, se a conexão fecha depois da resposta.

        Sem código certo, nada do corpo é lido: fecha. Com código certo e corpo de
        tamanho conhecido que a rota não usou, o corpo é descartado e a conexão segue
        (assim a aplicação recebe o 400 de Conta errada, e não uma conexão cortada).
        Se o cliente ainda espera o "100 Continue", o corpo não foi mandado: fecha sem convidar.
        """
        if not self._autorizado or self._falta_ler is None:
            return True
        if self._falta_ler > 0 and (self._espera_100 or not self._ler(self._falta_ler, guardar=False)[0]):
            return True
        return self.close_connection

    # Respostas.

    def _responder(self, status: int, corpo: bytes, tipo: str, cabecalhos: tuple = ()) -> None:
        fechar = self._precisa_fechar()
        # Fecha com corpo possivelmente pendente: espera o cliente antes de fechar (ver _fechar_sem_cortar).
        self._esperar_ao_fechar = fechar and not (self._autorizado and self._falta_ler == 0)
        self._respondido = True
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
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

    def _erro(self, status: int, codigo: str, detalhe: str | None = None, cabecalhos: tuple = ()) -> None:
        obj = {"erro": codigo}
        if detalhe:
            obj["detalhe"] = detalhe
        self._json(status, obj, cabecalhos)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """Pedido que nem se entende como HTTP (linha ou cabeçalho malformado): JSON, e a conexão fecha."""
        if self.request_version == "HTTP/0.9":
            # O parse_request ainda não leu a versão quando a linha é malformada; sem isto a
            # resposta sairia só com o corpo, sem linha de situação nem cabeçalhos.
            self.request_version = self.protocol_version
        self._autorizado = False
        self._json(int(code), {"erro": "pedido_invalido"})

    # As rotas.

    def _enviar(self) -> None:
        contas = self._valores("Conta")
        if not contas:
            self._erro(400, "conta_ausente")
            return
        if len(contas) != 1 or not conta_valida(contas[0]):
            self._erro(400, "conta_invalida")
            return
        tamanho = self._tamanho_exigido()
        if tamanho is None:
            self._erro(411, "tamanho_ausente", "o envio precisa de Content-Length")
            return
        self._continuar()
        # Acima do limite, o corpo é descartado em pedaços e o envio vira recusa grande_demais.
        completo, corpo = self._ler(tamanho, guardar=tamanho <= LIMITE_DE_BYTES)
        if not completo:
            self._erro(400, "corpo_incompleto", "o corpo acabou antes do Content-Length")
            return
        try:
            protocolo = self.server.simulacao.enviar(contas[0], corpo if tamanho <= LIMITE_DE_BYTES else None)
        except SemMaterial:
            self._erro(422, "sem_material_no_simulador")
            return
        self._json(202, {"protocolo": protocolo})

    def _consultar(self, protocolo: str) -> None:
        consulta = self.server.simulacao.consultar(protocolo) if protocolo_valido(protocolo) else None
        if consulta is None:
            self._erro(404, "protocolo_desconhecido")
        else:
            self._json(200, consulta)

    def _arquivo(self, protocolo: str, ler: Callable[[], bytes | None], tipo: str) -> None:
        conteudo = None
        if protocolo_valido(protocolo):
            try:
                conteudo = ler()
            except OSError:  # arquivo apagado (ou virou pasta) com o simulador de pé: 404, nunca 500
                conteudo = None
        if conteudo is None:
            self._erro(404, "nao_disponivel")
        else:
            self._responder(200, conteudo, tipo)

    def _imagem(self, protocolo: str, numero: str) -> None:
        self._arquivo(protocolo, lambda: self.server.simulacao.imagem(protocolo, int(numero)), "image/png")

    def _copia_limpa(self, protocolo: str) -> None:
        self._arquivo(protocolo, lambda: self.server.simulacao.copia_limpa(protocolo), "application/pdf")

    def _catalogo(self) -> None:
        self._json(200, self.server.simulacao.catalogo())

    def _versao(self) -> None:
        self._json(200, self.server.simulacao.versao())

    def _saude(self) -> None:
        self._json(200, self.server.simulacao.saude())

    def _ver_situacao(self) -> None:
        self._json(200, self.server.simulacao.situacao())

    def _mudar_situacao(self) -> None:
        tamanho = self._tamanho_exigido()
        if tamanho is None:
            self._erro(411, "tamanho_ausente", "a situação precisa de Content-Length")
            return
        if tamanho > LIMITE_DA_SITUACAO:
            self._erro(400, "situacao_invalida", f"o corpo passa de {LIMITE_DA_SITUACAO} bytes")
            return
        self._continuar()
        completo, corpo = self._ler(tamanho, guardar=True)
        if not completo:
            self._erro(400, "corpo_incompleto", "o corpo acabou antes do Content-Length")
            return
        try:
            # utf-8-sig: o Set-Content do PowerShell 5.1 grava BOM.
            mudancas = json.loads(corpo.decode("utf-8-sig"))
        except (ValueError, RecursionError):  # UnicodeDecodeError e JSONDecodeError são ValueError
            self._erro(400, "situacao_invalida", "o corpo precisa ser um objeto JSON em UTF-8")
            return
        try:
            nova = self.server.simulacao.mudar_situacao(mudancas)
        except SituacaoInvalida as erro:  # a mensagem diz a chave, nunca o valor recebido
            self._erro(400, "situacao_invalida", str(erro))
            return
        self._json(200, nova)

    # Registro e identificação.

    def log_request(self, code: object = "-", size: object = "-") -> None:
        try:
            situacao = str(int(code))
        except (TypeError, ValueError):
            situacao = "-"
        _registrar(f"{_para_registro(self.command)} {_para_registro(self._caminho)} {situacao}")

    def log_message(self, format: str, *args: object) -> None:
        """Nada além do registro de cada pedido (log_request)."""

    def version_string(self) -> str:
        return f"simulador-ingestao/{VERSAO_DO_SIMULADOR}"


class _Servidor(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128  # a aplicação consulta enquanto envia: várias conexões chegam juntas
    # No Windows, SO_REUSEADDR deixa dois programas escutarem a mesma porta sem erro.
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, endereco: str, porta: int, codigo_de_acesso: str, simulacao: Simulacao,
                 ao_receber: Callable[[str, str], None] | None):
        self.codigo_de_acesso = codigo_de_acesso
        self.simulacao = simulacao
        self.ao_receber = ao_receber
        super().__init__((endereco, porta), _Manipulador)

    def server_bind(self) -> None:
        # Sem o socket.getfqdn do HTTPServer, que pode demorar segundos no Windows.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request: object, client_address: object) -> None:
        # Sem o endereço do cliente; só o que escapou do manipulador.
        _registrar("erro ao atender um pedido:\n" + traceback.format_exc())


def criar_servidor(endereco: str, porta: int, codigo_de_acesso: str, simulacao: Simulacao,
                   ao_receber: Callable[[str, str], None] | None = None) -> ThreadingHTTPServer:
    """Cria o servidor (já escutando) do simulador. Quem chama roda `serve_forever` e, no fim, `server_close`.

    `ao_receber(metodo, caminho)` é chamado a cada pedido, antes de tudo (serve aos testes).
    Porta 0 sorteia uma livre; a de verdade fica em `server_address[1]`.
    """
    if not codigo_valido(codigo_de_acesso):
        raise ValueError("código de acesso fora do formato (de 32 a 256 caracteres em [A-Za-z0-9_.+/=-])")
    return _Servidor(endereco, porta, codigo_de_acesso, simulacao, ao_receber)
