"""Comandante do módulo de ingestão (D29, D71, D72, D73; Tarefas 8 e 9 do plano do módulo).

Parte 1, a porta (Tarefa 8). A porta é onde o arquivo da aplicação entra no módulo, e ele nunca é
aberto aqui: a porta só lê os bytes, confere os 5 primeiros, calcula o SHA-256 enquanto lê, confere a
lista de fictícios e guarda o original cifrado na guarda, com nome sorteado. Nenhuma biblioteca de PDF
ou de imagem. O nome que veio do aparelho nunca chega: a camada HTTP não lê nome nenhum.

Ordem de `receber` (a camada HTTP já conferiu o código, a `Conta` e o `Content-Length`):
1. `recebendo` no teto: `Ocupado`, antes de criar protocolo.
2. Protocolo (UUID 4) e o dia civil (limites.dia_de) do relógio.
3. A cota de envios é conferida e contada de uma vez (`Cotas.reservar_envio`). Esgotada: o corpo
   é descartado em pedaços e o envio sai recusado com `limite_diario`.
4. Tamanho acima de `entrada_max_bytes`: descarta, `grande_demais`.
5. Os 5 primeiros bytes não são `%PDF-` (corpo vazio inclusive): descarta o resto, `tipo_nao_aceito`.
6. O resto em memória, em pedaços, com o SHA-256. O fluxo acaba (ou a conexão cai) antes do tamanho:
   `CorpoIncompleto`, sem protocolo, sem evento, sem nada em disco, e o envio volta à cota.
7. Fora da lista de fictícios (ou a lista não pôde ser lida): `fora_da_lista_de_ficticios`. O
   conteúdo nunca tocou o disco, e o resumo dele não fica no diário.
8. Original gravado em `originais/<32 hexadecimais sorteados>` e, logo depois, o evento `recebido`.
   Um original sem evento (queda entre as duas gravações) é varrido pela retomada.

Recusa da porta: evento `recebido` sem resumo e sem nome, e logo `recusar`, que grava `recusado` e
apaga na hora o que houver do envio. A regra da cota: o envio fica contado se, e só se, o evento
`recebido` foi gravado, que é o que a retomada refaz a partir do diário.

Parte 2, os passos (Tarefa 9). Um despachante leva cada documento pendente até o resultado:

- Abrir (até `caixa_simultaneos` ao mesmo tempo): apaga a sobra de tentativa anterior em
  `leituras/<p>/` e manda o original à caixa, que é o único lugar onde ele é aberto. Cada quadro que
  volta é conferido (total igual ao X-Total-Paginas, formato pelos pontos), guardado como veio e
  transformado no PNG da página. O documento só é dado como aberto com o iterador de quadros
  esgotado sem erro, o fluxo `verificado` e a soma do SHA-256 dos quadros igual ao X-Quadros-Sha256.
  A cópia limpa sai dos quadros relidos da guarda, um por vez. Só então as páginas são reservadas na
  cota, logo antes do evento `aberto` (decisão do coordenador na Tarefa 9, diferente da ordem do
  plano: só documento aberto conta páginas, e assim a cota refeita na retomada bate com a viva; o
  custo é montar as imagens de quem já passou da cota de páginas).
- Ler (até `leitura_simultaneos` páginas, somando todos os documentos, só com o modelo pronto e o
  catálogo conhecido): manda o quadro guardado à leitura, confere o JSON que volta pelo esquema
  fechado e contra o catálogo (R27) e guarda a resposta inteira em JSON ASCII. Fora do esquema, a
  página falha e nada é guardado.
- Conferir: pede a conferência do documento com o cabeçalho de cada página, na ordem. Três respostas
  inválidas seguidas dão o documento sem conferência, com a data a confirmar. Depois, `pronto`.

Recusa apaga o original e tudo o que já foi gerado. O estado vem sempre do diário: `retomar` refaz as
cotas, termina o que ficou pela metade e põe o pendente de volta nas filas; tem de rodar antes de a
porta abrir. Depois de `parar`, nenhum trabalho grava mais nada.

Registros: só protocolo, contagens, estados e motivos de vocabulário fechado; nunca a conta, o resumo,
o nome do original, o texto lido nem o conteúdo.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import re
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime, timezone
from typing import BinaryIO

from ia.comum.ficticios import esta_na_lista
from ia.comum.pontos import TAMANHO_CABECALHO, Cabecalho, FormatoInvalido, ler_cabecalho, ler_quadros, montar_cabecalho
from ia.contrato.esquema import (ISOLAMENTO, RECUSAS, ContratoInvalido, conferir_contra_catalogo, conta_valida,
                                 protocolo_valido, validar_catalogo)
from ia.modulo import ConfiguracaoInvalida, registro
from ia.modulo.clientes import (CaixaIndisponivel, ClienteCaixa, ClienteLeitura, ErroDoModulo, FalhaDeTransporte,
                                LeituraIndisponivel, LeituraOcupada, QuadroRecusado, QuedaDaCaixa, RecusaDaCaixa,
                                RespostaDaCaixa, RespostaInvalida)
from ia.modulo.copia_limpa import montar_pdf
from ia.modulo.cotas import Cotas
from ia.modulo.esquema_leitura import ForaDoEsquema, validar_documento_conferido, validar_pagina_lida
from ia.modulo.estado import Diario, DiarioInvalido, Documento, Evento
from ia.modulo.guarda import Guarda, JaExiste, NomeInvalido, ObjetoCorrompido
from ia.modulo.imagens import pontos_para_png
from ia.modulo.limites import LIMITES, Limites, agora_utc, dia_de

ASSINATURA_DO_PDF = b"%PDF-"
_PASTA_DOS_ORIGINAIS = "originais/"
_MAIOR_TAMANHO = 2**63 - 1  # o maior que o diário guarda; a camada HTTP já barra acima de 50 MB

# Teto da soma dos PNG de um documento, conferido página a página antes da cópia limpa: a cópia limpa
# guarda as imagens comprimidas de todas as páginas e depois junta tudo, então o pico dela é cerca
# de duas vezes esta soma (as imagens do PNG e as do PDF são o mesmo zlib de nível 6 sobre os mesmos
# pontos). Acima, o documento é recusado com `memoria_esgotada`. Escolha da Tarefa 9, a confirmar.
IMAGENS_MAX_BYTES = 512 * 1024 * 1024
PERIODO_DO_DESPACHANTE_S = 0.2
CONFERENCIAS_INVALIDAS_MAXIMAS = 3
# R33: um erro vindo da caixa, da leitura ou do próprio documento que o tratador do trabalho não reconhece,
# e que se repete no mesmo trabalho, não prende o documento. Na 5ª tentativa seguida com erro: a abertura
# vira `recusado` com `nao_abriu`, a página vira `falhou` e a conferência vira o documento sem conferência.
# Tentativa sem erro zera a conta. R36: erro do próprio módulo (ver _erro_do_proprio_modulo) fica fora do
# teto: o documento espera e tenta de novo, e `erro_do_modulo` mostra o erro enquanto ele dura.
TENTATIVAS_COM_ERRO_MAXIMAS = 5
# `parar` espera as gravações já começadas (cada uma é curta); este é só o teto contra um disco travado.
ESPERA_DAS_GRAVACOES_S = 30.0

_CAMPOS_DO_CABECALHO = ("laboratorio", "paciente", "data_coleta", "data_liberacao")
# Documento sem conferência válida: nunca uma data aceita sem conferência (escolha do plano).
_DOCUMENTO_SEM_CONFERENCIA = {"laboratorio": None, "paciente": None,
                              "data_coleta": {"valor": None, "situacao": "confirmar", "motivos": ["data_invalida"],
                                              "ajustes": []},
                              "data_liberacao": None}
# Quadro fora do formato: lado ou pontos acima do teto é página grande demais; total acima de 100, páginas
# demais; qualquer outro defeito, nao_abriu.
_RECUSA_DO_FORMATO = {"lado": "pagina_grande_demais", "pontos": "pagina_grande_demais", "total": "paginas_demais"}
_VERSAO_DA_CAIXA = re.compile(r"[0-9a-f]{16}")
_PREFIXO_DA_PAGINA = "paginas[0]."


class Ocupado(Exception):
    """O módulo não recebe agora (503). Nada foi lido nem contado, e nenhum protocolo existe.

    Mensagem de vocabulário fechado: `recebendo_no_teto` (recebimentos simultâneos no teto) ou
    `dia_fora_da_cota` (o relógio voltou para trás de um dia já contado e a cota não sabe dizer se contou).
    """


class CorpoIncompleto(Exception):
    """O corpo acabou, ou a conexão caiu, antes do tamanho declarado: sem protocolo, nada em disco, envio não contado."""


class _Parado(Exception):
    """O comandante parou: o trabalho acaba aqui, sem gravar mais nada."""


class _Recusa(Exception):
    """Recusa achada pelo próprio comandante nos quadros: `recusa` do contrato e `interno` só para o registro."""

    def __init__(self, recusa: str, interno: str | None = None):
        super().__init__(recusa)
        self.recusa = recusa
        self.interno = interno


def _conferir_lista_de_ficticios() -> None:
    """Carrega a lista de fictícios na partida: lista ausente ou estragada recusa a partida."""
    try:
        esta_na_lista("0" * 64)
        carregou = True
    except Exception:  # noqa: BLE001 - qualquer defeito da lista recusa a partida
        carregou = False
    if not carregou:
        raise ConfiguracaoInvalida("lista_de_ficticios")  # fora do except: sem __context__ com o caminho


def _ler_pedaco(fluxo: BinaryIO, n: int) -> bytes:
    """Um read de até n bytes. Fim do fluxo ou conexão caída: `CorpoIncompleto`, sem a exceção de origem."""
    pedaco = None
    caiu = False
    try:
        pedaco = fluxo.read(n)
    except OSError:  # conexão desfeita, prazo do soquete
        caiu = True
    if caiu or not pedaco:
        raise CorpoIncompleto("corpo_incompleto")
    if len(pedaco) > n:
        raise ValueError("fluxo")  # um BinaryIO nunca entrega mais que o pedido
    return pedaco


def _ler_exato(fluxo: BinaryIO, n: int) -> bytes:
    lido = b""
    while len(lido) < n:
        lido += _ler_pedaco(fluxo, n - len(lido))
    return lido


# Nomes na guarda. Tudo de um envio fica sob leituras/<protocolo>/, que a recusa apaga de uma vez.

def _prefixo(p: str) -> str:
    return f"leituras/{p}/"


def _nome_do_quadro(p: str, n: int) -> str:
    return f"leituras/{p}/quadros/{n}"


def _nome_da_imagem(p: str, n: int) -> str:
    return f"leituras/{p}/paginas/{n}.png"


def _nome_do_resultado(p: str, n: int) -> str:
    return f"leituras/{p}/resultado/{n}.json"


def _nome_da_copia(p: str) -> str:
    return f"leituras/{p}/copia-limpa.pdf"


def _nome_do_documento(p: str) -> str:
    return f"leituras/{p}/documento.json"


def _em_json(objeto: object, *, ordenado: bool = False) -> bytes:
    """JSON compacto em ASCII (ensure_ascii): o que é guardado nunca depende da codificação do texto lido."""
    return json.dumps(objeto, ensure_ascii=True, allow_nan=False, separators=(",", ":"),
                      sort_keys=ordenado).encode("ascii")


def _marca_de_tempo(instante: datetime) -> str:
    return instante.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _linha(**campos: object) -> dict:
    """Uma linha de registro sem as chaves vazias."""
    return {chave: valor for chave, valor in campos.items() if valor is not None}


def _estado_publico(doc: Documento) -> str:
    """O estado do contrato, na ordem dele e sem voltar (Tarefa 9 do plano e R25)."""
    if doc.recusa is not None:
        return "recusado"
    if doc.pronto:
        return "pronto"
    if doc.enviadas or doc.lidas:
        return "lendo"
    if doc.paginas is not None:
        return "aguardando_leitura"
    if doc.abrindo:
        return "abrindo"
    return "recebido"


def _erro_do_proprio_modulo(erro: BaseException) -> bool:
    """R36: erro do próprio módulo, que não conta no teto de tentativas: `ErroDoModulo` (descritores, endereço
    local, pedido que o http.client recusou), erro do disco local ou da guarda (`OSError`) e os erros da
    guarda e do diário (`JaExiste`, `NomeInvalido`, `DiarioInvalido`).

    Contam no teto, como erro do próprio documento: `ObjetoCorrompido` (o dado do documento não decifra) e
    `FileNotFoundError` (um objeto do documento sumiu da guarda); e todo o resto, vindo da caixa, da leitura
    ou do processamento do documento.
    """
    if isinstance(erro, (ErroDoModulo, JaExiste, NomeInvalido, DiarioInvalido)):
        return True
    if isinstance(erro, FileNotFoundError):
        return False
    return isinstance(erro, OSError)


def _campo_do_erro(erro: str) -> str:
    """O caminho de um erro de `conferir_contra_catalogo`, relativo à página ("itens[0].exame_id")."""
    caminho = erro.split(":", 1)[0].strip()
    return caminho[len(_PREFIXO_DA_PAGINA):] if caminho.startswith(_PREFIXO_DA_PAGINA) else caminho


class Comandante:
    """A porta do módulo, os passos da caixa, das imagens e da leitura, as recusas e a retomada.

    Não existe parâmetro, variável nem opção para a lista de fictícios: `receber` chama
    `esta_na_lista` direto, e a partida confere que a lista carrega. Não existe caminho sem caixa.
    """

    def __init__(self, guarda: Guarda, caixa: ClienteCaixa, leitura: ClienteLeitura, lim: Limites = LIMITES,
                 relogio: Callable[[], datetime] = agora_utc,
                 registrar: Callable[[dict], None] = registro.emitir) -> None:
        _conferir_lista_de_ficticios()
        self.guarda = guarda
        self.caixa = caixa
        self.leitura = leitura
        self.lim = lim
        self.diario = Diario(guarda)
        self.cotas = Cotas(lim)
        self._relogio = relogio
        self._registrar = registrar
        self._trava = threading.Lock()
        self._recebendo = 0
        self._recebimentos = 0  # quantos `receber` já começaram (a varredura dos originais confere)
        self._dia_mais_recente: str | None = None
        # O que se sabe dos serviços (a consulta da Tarefa 10 lê).
        self.caixa_disponivel = False
        self.leitura_disponivel = False
        self.modelo_carregado = False
        self.versao_caixa_conhecida: str | None = None
        self.versao_leitura_conhecida: dict | None = None
        # R36: o motivo (vocabulário do registro) do último erro do próprio módulo num trabalho, até um trabalho
        # terminar sem erro; None quando não há. O contrato não tem campo para isso (ver o relatório).
        self.erro_do_modulo: str | None = None
        self._catalogo: dict | None = None
        self._catalogo_resumo: str | None = None
        self._trava_das_versoes = threading.Lock()
        # O despachante.
        self._trava_do_despacho = threading.Lock()
        self._pendentes: dict[str, None] = {}  # em ordem de chegada
        self._estados: dict[str, Documento] = {}  # o último estado lido do diário, por pendente
        self._mudaram: set[str] = set()  # pendentes com evento novo desde a última rodada
        self._abrindo: set[str] = set()
        self._lendo: set[tuple[str, int]] = set()
        self._conferindo: set[str] = set()
        self._proxima: dict[object, float] = {}  # chave: p (abrir), (p, n) (ler) ou (p, 0) (conferir)
        self._espera: dict[object, float] = {}
        self._falhas_de_transporte: dict[tuple[str, int], int] = {}
        self._conferencias_invalidas: dict[str, int] = {}
        self._erros_seguidos: dict[object, int] = {}  # R33, pela chave do trabalho
        # Páginas já reservadas cujo `aberto` não chegou ao diário: a tentativa seguinte usa a mesma reserva
        # (o instante e o total), sem reservar de novo.
        self._reservas: dict[str, tuple[datetime, int]] = {}
        self._verificando = False
        self._proxima_verificacao = 0.0
        self._trabalhadores: set[threading.Thread] = set()
        self._linha: threading.Thread | None = None
        self._acordar = threading.Event()
        self._parando = threading.Event()
        self._gravacoes = threading.Condition()
        self._gravando = 0
        self._por_linha = threading.local()

    # A porta.

    @property
    def recebendo(self) -> int:
        """Quantos `receber` estão em curso agora."""
        with self._trava:
            return self._recebendo

    def receber(self, fluxo: BinaryIO, tamanho: int, conta: str) -> str:
        """Recebe o corpo de `tamanho` bytes da `conta` e devolve o protocolo (aceito ou recusado).

        `Ocupado` (nada lido nem contado) ou `CorpoIncompleto` (nada guardado, envio não contado)
        quando não há protocolo. Tamanho ou conta fora do formato: `ValueError`, antes de tudo.
        """
        if type(tamanho) is not int or not 0 <= tamanho <= _MAIOR_TAMANHO:
            raise ValueError("tamanho")
        if not conta_valida(conta):
            raise ValueError("conta")
        with self._trava:
            if self._recebendo >= self.lim.recebendo_ao_mesmo_tempo:
                raise Ocupado("recebendo_no_teto")
            self._recebendo += 1
            self._recebimentos += 1
        try:
            return self._receber(fluxo, tamanho, conta)
        finally:
            with self._trava:
                self._recebendo -= 1

    def documento(self, protocolo: str) -> Documento | None:
        """O estado do envio, refeito do diário; None para protocolo fora do formato ou sem diário."""
        if not protocolo_valido(protocolo):
            return None
        eventos = self.diario.eventos(protocolo)
        return Documento.de_eventos(protocolo, eventos) if eventos else None

    def recusar(self, protocolo: str, motivo: str) -> None:
        """Grava `recusado`; depois apaga o original e `leituras/<protocolo>/`, conta o desfecho e registra.

        Motivo fora das recusas do contrato ou protocolo sem diário: `ValueError`, nada muda. Recusa que
        não cabe no diário (depois do fim, depois de `aberto`): `DiarioInvalido`, nada é apagado nem contado.
        Os dois apagamentos são independentes (o prefixo sai mesmo se o original falhar), e o desfecho é
        contado antes do registro. Se apagar falhar, o evento já está gravado e a retomada apaga de novo.
        """
        self._recusar(protocolo, motivo)

    # Apoio da porta.

    def _receber(self, fluxo: BinaryIO, tamanho: int, conta: str) -> str:
        protocolo = str(uuid.uuid4())
        dia = dia_de(self._relogio())
        atrasado = self._anotar_dia(dia)
        permitido = self.cotas.reservar_envio(conta, dia)
        if not permitido and atrasado:
            # O falso da cota não diz se contou: com o relógio atrás de um dia já passado às cotas, pode ser
            # o dia velho demais (nada contado). Sem protocolo, desfaz o que possa ter contado e pede para
            # tentar depois. No dia mais recente o falso é sempre o limite do dia.
            self.cotas.devolver_envio(conta, dia)
            raise Ocupado("dia_fora_da_cota")
        nome = None
        no_diario = False  # o acréscimo do recebido começou: só daí em diante ele pode estar gravado
        try:
            recusa, corpo, resumo = self._ler_corpo(fluxo, tamanho, permitido)
            if recusa is None and not self._na_lista_de_ficticios(protocolo, resumo):
                recusa, corpo, resumo = "fora_da_lista_de_ficticios", None, None
            if recusa is None:
                nome = _PASTA_DOS_ORIGINAIS + secrets.token_hex(16)
                self.guarda.gravar(nome, corpo)
            corpo = None
            no_diario = True
            self.diario.acrescentar(protocolo, "recebido", {"conta": conta, "dia": dia, "tamanho": tamanho,
                                                            "sha256": resumo, "nome_original": nome},
                                    self._relogio())
        except BaseException:
            self._desfazer_sem_protocolo(protocolo, conta, dia, nome, no_diario)
            raise
        self._registrar({"evento": "recebido", "protocolo": protocolo, "bytes": tamanho})
        if recusa is not None:
            self.recusar(protocolo, recusa)
        else:
            self._novo_pendente(protocolo)
        return protocolo

    def _ler_corpo(self, fluxo: BinaryIO, tamanho: int,
                   permitido: bool) -> tuple[str | None, bytearray | None, str | None]:
        """(recusa, corpo, resumo). Na recusa, o corpo é descartado sem resumo e sem guardar nada."""
        if not permitido:
            self._descartar(fluxo, tamanho)
            return "limite_diario", None, None
        if tamanho > self.lim.entrada_max_bytes:
            self._descartar(fluxo, tamanho)
            return "grande_demais", None, None
        cabeca = _ler_exato(fluxo, min(len(ASSINATURA_DO_PDF), tamanho))
        if cabeca != ASSINATURA_DO_PDF:
            self._descartar(fluxo, tamanho - len(cabeca))
            return "tipo_nao_aceito", None, None
        resumo = hashlib.sha256(cabeca)
        corpo = bytearray(cabeca)
        while len(corpo) < tamanho:
            pedaco = _ler_pedaco(fluxo, min(self.lim.pedaco_bytes, tamanho - len(corpo)))
            resumo.update(pedaco)
            corpo += pedaco
        return None, corpo, resumo.hexdigest()

    def _descartar(self, fluxo: BinaryIO, restante: int) -> None:
        """Lê e joga fora `restante` bytes em pedaços, sem resumo nem cópia: a conexão fica em ordem."""
        while restante > 0:
            restante -= len(_ler_pedaco(fluxo, min(self.lim.pedaco_bytes, restante)))

    def _na_lista_de_ficticios(self, protocolo: str, resumo: str) -> bool:
        """Se o resumo está na lista. Lista que não pode ser lida conta como fora dela (falha fechado)."""
        falhou = False
        try:
            na_lista = esta_na_lista(resumo) is True
        except Exception:  # noqa: BLE001 - lista ausente ou estragada: recusa, nunca aceita
            na_lista, falhou = False, True
        if falhou:
            self._registrar({"evento": "erro_interno", "protocolo": protocolo, "motivo": "lista_de_ficticios"})
        return na_lista

    def _anotar_dia(self, dia: str) -> bool:
        """Anota um dia passado às cotas e diz se ele está atrás do mais recente já passado.

        A `Cotas` só devolve falso, sem dizer se contou: o falso é o limite do dia (contado) ou o dia
        velho demais (não contado). Dia velho demais só existe atrás de dois dias já passados às cotas,
        então no dia mais recente o falso é sempre o limite. Todo dia passado às cotas passa por aqui:
        na porta, ao reservar as páginas e na retomada.
        """
        with self._trava:
            if self._dia_mais_recente is None or dia > self._dia_mais_recente:
                self._dia_mais_recente = dia
            return dia < self._dia_mais_recente

    def _desfazer_sem_protocolo(self, protocolo: str, conta: str, dia: str, nome: str | None,
                                no_diario: bool) -> None:
        """Depois de uma falha antes de o `recebido` estar no diário: o envio volta à cota e o original some.

        Se a falha veio durante o acréscimo do `recebido`, o diário diz se ele ficou gravado; se não der
        para saber, nada é desfeito e a retomada decide pelo diário.
        """
        gravado = False
        if no_diario:
            try:
                gravado = bool(self.diario.eventos(protocolo))
            except Exception:  # noqa: BLE001 - sem saber, fica do lado de não apagar
                gravado = True
        if gravado:
            return
        self.cotas.devolver_envio(conta, dia)
        if nome is not None:
            try:
                self.guarda.apagar(nome)
            except Exception:  # noqa: BLE001 - o original sem evento é varrido pela retomada
                pass

    def _recusar(self, protocolo: str, motivo: str, interno: str | None = None, *, apagar_antes: bool = False) -> None:
        """A recusa. Com `apagar_antes` (os trabalhos do despachante e a retomada), o original e o que já foi
        gerado saem também antes do evento, em melhor esforço: quem vê `recusado` não vê mais nada do envio.
        Se o módulo cair entre esse apagar e o evento, a retomada acha `recebido` sem original e recusa com
        `nao_abriu` (R30). Depois do evento, apaga de novo, como na porta, e aí uma falha sobe.
        """
        if type(motivo) is not str or motivo not in RECUSAS:
            raise ValueError("motivo")
        doc = self.documento(protocolo)
        if doc is None:
            raise ValueError("protocolo")
        if apagar_antes and doc.recusa is None and not doc.pronto and doc.paginas is None:
            with contextlib.suppress(Exception):  # melhor esforço: o apagar depois do evento é o que vale
                try:
                    if doc.nome_original is not None:
                        self.guarda.apagar(doc.nome_original)
                finally:
                    self.guarda.apagar_prefixo(_prefixo(protocolo))
        try:
            self.diario.acrescentar(protocolo, "recusado", {"motivo": motivo}, self._relogio())
        finally:
            self._mudou(protocolo)
        try:
            try:
                if doc.nome_original is not None:
                    self.guarda.apagar(doc.nome_original)
            finally:
                self.guarda.apagar_prefixo(_prefixo(protocolo))
        finally:
            try:
                self.cotas.registrar_desfecho(doc.conta, motivo)
            finally:
                self._registrar(_linha(evento="recusado", protocolo=protocolo, recusa=motivo, motivo=interno))

    # Consultas (a Tarefa 10 monta o contrato a partir delas). O estado vem sempre do diário.

    def estado_publico(self, protocolo: str) -> str:
        """O estado do contrato. Protocolo desconhecido: `KeyError`."""
        doc = self.documento(protocolo)
        if doc is None:
            raise KeyError("protocolo")
        return _estado_publico(doc)

    def estados_das_paginas(self, protocolo: str) -> dict[int, str]:
        """O estado de cada página (vazio antes de `aberto` e em recusado). Protocolo desconhecido: `KeyError`."""
        doc = self.documento(protocolo)
        if doc is None:
            raise KeyError("protocolo")
        if doc.recusa is not None or doc.paginas is None:
            return {}
        return {n: doc.lidas.get(n) or ("lendo" if n in doc.enviadas else "aguardando")
                for n in range(1, doc.paginas + 1)}

    def png(self, protocolo: str, numero: int) -> bytes | None:
        """O PNG da página; None antes de `aberto`, em recusado e fora do intervalo."""
        doc = self._aberto(protocolo)
        if doc is None or type(numero) is not int or not 1 <= numero <= doc.paginas:
            return None
        return self._ler_se_houver(_nome_da_imagem(protocolo, numero))

    def copia_limpa(self, protocolo: str) -> bytes | None:
        """A cópia limpa em PDF; None antes de `aberto` e em recusado."""
        doc = self._aberto(protocolo)
        return None if doc is None else self._ler_se_houver(_nome_da_copia(protocolo))

    def resultado(self, protocolo: str, numero: int) -> dict | None:
        """A resposta da leitura guardada para a página lida (com `descartados` e os `impresso` crus), ou None."""
        doc = self._aberto(protocolo)
        if doc is None or type(numero) is not int or numero not in doc.lidas:
            return None
        _existe, objeto = self._json_guardado(_nome_do_resultado(protocolo, numero))
        return objeto if isinstance(objeto, dict) else None

    def conferido(self, protocolo: str) -> dict | None:
        """O documento conferido (cabeçalho e data da coleta), depois de `documento_conferido`; senão None."""
        doc = self._aberto(protocolo)
        if doc is None or not doc.conferido:
            return None
        _existe, objeto = self._json_guardado(_nome_do_documento(protocolo))
        return objeto if isinstance(objeto, dict) else None

    @property
    def catalogo_conhecido(self) -> dict | None:
        """O último catálogo da leitura que passou por `validar_catalogo` (uma cópia), ou None."""
        catalogo = self._catalogo
        return None if catalogo is None else copy.deepcopy(catalogo)

    def _aberto(self, protocolo: str) -> Documento | None:
        doc = self.documento(protocolo)
        if doc is None or doc.recusa is not None or doc.paginas is None:
            return None
        return doc

    def _ler_se_houver(self, nome: str) -> bytes | None:
        try:
            return self.guarda.ler(nome)
        except FileNotFoundError:
            return None

    def _json_guardado(self, nome: str) -> tuple[bool, object]:
        """(existe, objeto): o JSON que o próprio comandante guardou; objeto None se não abrir ou não for JSON."""
        try:
            dados = self.guarda.ler(nome)
        except FileNotFoundError:
            return False, None
        except ObjetoCorrompido:
            return True, None
        try:
            return True, json.loads(dados.decode("ascii"))
        except ValueError:  # UnicodeDecodeError e JSONDecodeError
            return True, None

    # O despachante.

    def iniciar(self) -> None:
        """Sobe a linha do despachante, que chama `passo()` a cada 0,2 s (ou logo que algo muda)."""
        with self._trava_do_despacho:
            if self._linha is not None or self._parando.is_set():
                return
            linha = self._linha = threading.Thread(target=self._laco, name="despachante", daemon=True)
        linha.start()

    def parar(self, esperar_s: float = 5.0) -> None:
        """Pede o fim: nenhum trabalho começa nem grava mais nada depois daqui.

        Espera as gravações já começadas (curtas; teto ESPERA_DAS_GRAVACOES_S) e, por até `esperar_s`,
        o despachante e os trabalhos em curso. Um trabalho preso numa chamada à caixa ou à leitura
        continua até ela voltar, mas o que voltar não é gravado. Não chamar de dentro de um trabalho.
        """
        fim = time.monotonic() + max(0.0, esperar_s)
        with self._gravacoes:
            ja_parado = self._parando.is_set()
            self._parando.set()
            teto = time.monotonic() + ESPERA_DAS_GRAVACOES_S
            while self._gravando > 0 and time.monotonic() < teto:
                self._gravacoes.wait(teto - time.monotonic())
        self._acordar.set()
        with self._trava_do_despacho:
            linhas = list(self._trabalhadores) + ([self._linha] if self._linha is not None else [])
        for linha in linhas:
            falta = fim - time.monotonic()
            if falta <= 0:
                break
            if linha is not threading.current_thread() and linha.ident is not None:  # só as que já começaram
                linha.join(falta)
        if not ja_parado:
            self._registrar({"evento": "parada"})

    def passo(self) -> int:
        """Uma rodada do despachante. Devolve quantos trabalhos começou (abrir, ler uma página, conferir).

        A pergunta de saúde aos dois serviços, a cada `saude_intervalo_s`, também sai daqui, numa linha
        à parte, e não conta.
        """
        if self._parando.is_set():
            return 0
        agora = time.monotonic()
        self._talvez_verificar(agora)
        with self._trava_do_despacho:
            mudaram, self._mudaram = self._mudaram, set()
            pendentes = list(self._pendentes)
        comecados = 0
        for p in pendentes:
            if self._parando.is_set():
                break
            doc = self._estado_do_pendente(p, p in mudaram)
            if doc is not None:
                comecados += self._despachar(p, doc, agora)
        return comecados

    def _laco(self) -> None:
        while not self._parando.is_set():
            self._acordar.clear()
            try:
                self.passo()
            except Exception as erro:  # noqa: BLE001 - o despachante não morre por uma rodada
                self._anotar_erro(None, erro)
            self._acordar.wait(PERIODO_DO_DESPACHANTE_S)

    def _estado_do_pendente(self, p: str, mudou: bool) -> Documento | None:
        """O estado do pendente (relido do diário se mudou); None se não há o que fazer com ele agora."""
        with self._trava_do_despacho:
            doc = None if mudou else self._estados.get(p)
        if doc is None:
            ilegivel = False
            try:
                doc = self.documento(p)
            except DiarioInvalido as erro:
                ilegivel = True
                self._anotar_erro(p, erro)
            except Exception as erro:  # noqa: BLE001 - disco: tenta de novo na próxima rodada
                self._anotar_erro(p, erro)
                with self._trava_do_despacho:
                    self._mudaram.add(p)
                return None
            if ilegivel or doc is None:
                self._terminar(p)
                return None
            with self._trava_do_despacho:
                self._estados[p] = doc
        if doc.recusa is not None or doc.pronto:
            self._terminar(p)
            return None
        return doc

    def _despachar(self, p: str, doc: Documento, agora: float) -> int:
        if doc.paginas is None:
            return int(self._comecar(p, self._abrindo, p, self.lim.caixa_simultaneos, agora, self._trabalho_abrir))
        if len(doc.lidas) < doc.paginas:
            if not self.modelo_carregado or self._catalogo is None:
                return 0
            return sum(self._comecar((p, n), self._lendo, (p, n), None, agora, self._trabalho_ler)
                       for n in range(1, doc.paginas + 1) if n not in doc.lidas)
        if doc.conferido or self.leitura_disponivel:
            return int(self._comecar((p, 0), self._conferindo, p, None, agora, self._trabalho_conferir))
        return 0

    def _comecar(self, chave: object, em_curso: set, item: object, teto: int | None, agora: float,
                 trabalho: Callable[..., None]) -> bool:
        """Começa `trabalho(*item)` numa linha à parte, se couber no teto e a próxima tentativa já venceu.

        Sem `teto`, o da leitura: páginas e conferências em curso somadas, até `leitura_simultaneos`.
        """
        with self._trava_do_despacho:
            if item in em_curso or self._proxima.get(chave, 0.0) > agora:
                return False
            ocupados = len(em_curso) if teto is not None else len(self._lendo) + len(self._conferindo)
            if ocupados >= (teto if teto is not None else self.lim.leitura_simultaneos):
                return False
            em_curso.add(item)
        argumentos = item if isinstance(item, tuple) else (item,)
        linha = threading.Thread(target=self._rodar, args=(trabalho, argumentos, em_curso, item), daemon=True)
        with self._trava_do_despacho:
            self._trabalhadores.add(linha)
        try:
            linha.start()
        except BaseException:
            with self._trava_do_despacho:
                self._trabalhadores.discard(linha)
                em_curso.discard(item)
            raise
        return True

    def _rodar(self, trabalho: Callable[..., None], argumentos: tuple, em_curso: set, item: object) -> None:
        try:
            trabalho(*argumentos)
        finally:
            with self._trava_do_despacho:
                em_curso.discard(item)
                self._trabalhadores.discard(threading.current_thread())

    def _novo_pendente(self, p: str) -> None:
        with self._trava_do_despacho:
            self._pendentes[p] = None
            self._mudaram.add(p)
        self._acordar.set()

    def _mudou(self, p: str) -> None:
        """Um evento novo do protocolo: o despachante relê o diário dele na próxima rodada, que vem logo."""
        with self._trava_do_despacho:
            self._mudaram.add(p)
        self._acordar.set()

    def _terminar(self, p: str) -> None:
        """Tira o protocolo das filas (pronto, recusado ou diário ilegível)."""
        with self._trava_do_despacho:
            self._pendentes.pop(p, None)
            self._estados.pop(p, None)
            self._mudaram.discard(p)
            self._conferencias_invalidas.pop(p, None)
            self._reservas.pop(p, None)
            for chave in [k for k in self._proxima if k == p or (isinstance(k, tuple) and k[0] == p)]:
                self._proxima.pop(chave, None)
                self._espera.pop(chave, None)
            for chave in [k for k in self._erros_seguidos if k == p or (isinstance(k, tuple) and k[0] == p)]:
                del self._erros_seguidos[chave]
            for chave in [k for k in self._falhas_de_transporte if k[0] == p]:
                del self._falhas_de_transporte[chave]

    def _adiar(self, chave: object, espera_s: float | None = None) -> None:
        """A próxima tentativa só depois de `espera_s`; sem ela, a espera da chave dobra até `espera_maxima_s`."""
        with self._trava_do_despacho:
            if espera_s is None:
                anterior = self._espera.get(chave, 0.0)
                espera_s = (self.lim.espera_inicial_s if anterior <= 0
                            else min(anterior * 2, self.lim.espera_maxima_s))
                self._espera[chave] = espera_s
            self._proxima[chave] = time.monotonic() + espera_s

    def _sem_espera(self, chave: object) -> None:
        with self._trava_do_despacho:
            self._proxima.pop(chave, None)
            self._espera.pop(chave, None)

    @contextlib.contextmanager
    def _gravacao(self) -> Iterator[None]:
        """Um bloco de gravação de um trabalho. Depois de `parar`, nenhum começa (`_Parado`), e `parar`
        espera os já começados. Reentrante na mesma linha de execução."""
        profundidade = getattr(self._por_linha, "profundidade", 0)
        if profundidade == 0:
            with self._gravacoes:
                if self._parando.is_set():
                    raise _Parado()
                self._gravando += 1
        self._por_linha.profundidade = profundidade + 1
        try:
            yield
        finally:
            self._por_linha.profundidade = profundidade
            if profundidade == 0:
                with self._gravacoes:
                    self._gravando -= 1
                    self._gravacoes.notify_all()

    def _evento(self, p: str, tipo: str, dados: dict, quando: datetime | None = None, **registro_a_mais) -> None:
        """Acrescenta o evento ao diário, avisa o despachante e registra uma linha (sem conteúdo)."""
        try:
            self.diario.acrescentar(p, tipo, dados, self._relogio() if quando is None else quando)
        finally:
            self._mudou(p)
        self._anotar(_linha(evento=tipo, protocolo=p, **registro_a_mais))

    def _anotar(self, linha: dict) -> None:
        """Registro do despachante e dos trabalhos: depois de `parar`, o comandante fica calado."""
        if not self._parando.is_set():
            self._registrar(linha)

    def _anotar_erro(self, protocolo: str | None, erro: BaseException) -> str:
        """Só um motivo de vocabulário fechado: nunca a mensagem nem a exceção (podem levar caminho ou conteúdo).

        Devolve o motivo registrado.
        """
        if isinstance(erro, ErroDoModulo):
            motivo = erro.motivo
        elif isinstance(erro, DiarioInvalido):
            motivo = "diario_invalido"
        elif isinstance(erro, (OSError, ObjetoCorrompido, JaExiste, NomeInvalido)):
            motivo = "guarda_falhou"
        else:
            motivo = "erro_inesperado"
        self._anotar(_linha(evento="erro_interno", protocolo=protocolo, motivo=motivo))
        return motivo

    def _depois_do_erro(self, protocolo: str, chave: object, erro: Exception,
                        desistir: Callable[[str], None]) -> None:
        """O tratador dos trabalhos (R33): registra, e tenta de novo com espera até a 5ª vez seguida; aí desiste.

        Se nem a desistência puder ser gravada, tenta de novo depois, e a próxima falha desiste outra vez.
        Erro do próprio módulo (R36) não conta nem zera a conta: o documento só espera e tenta de novo.
        """
        motivo = self._anotar_erro(protocolo, erro)
        if _erro_do_proprio_modulo(erro):
            self.erro_do_modulo = motivo
            self._adiar(chave)
            return
        with self._trava_do_despacho:
            seguidos = self._erros_seguidos[chave] = self._erros_seguidos.get(chave, 0) + 1
        if seguidos < TENTATIVAS_COM_ERRO_MAXIMAS:
            self._adiar(chave)
            return
        try:
            desistir(motivo)
        except _Parado:
            return
        except Exception as outro:  # noqa: BLE001 - nem a desistência foi gravada
            self._anotar_erro(protocolo, outro)
            self._adiar(chave)
            return
        self._sem_erros(chave)

    def _sem_erros(self, chave: object) -> None:
        """Um trabalho terminou sem erro: a conta dele zera, e o erro do próprio módulo deixa de aparecer."""
        with self._trava_do_despacho:
            self._erros_seguidos.pop(chave, None)
        self.erro_do_modulo = None

    # Saúde, versões e catálogo.

    def _talvez_verificar(self, agora: float) -> None:
        with self._trava_do_despacho:
            if self._verificando or agora < self._proxima_verificacao:
                return
            self._verificando = True
            self._proxima_verificacao = agora + self.lim.saude_intervalo_s
        linha = threading.Thread(target=self._verificar, name="saude", daemon=True)
        with self._trava_do_despacho:
            self._trabalhadores.add(linha)
        try:
            linha.start()
        except BaseException:
            with self._trava_do_despacho:
                self._verificando = False
                self._trabalhadores.discard(linha)
            raise

    def _verificar(self) -> None:
        """Pergunta a saúde da caixa e da leitura; com o serviço de volta, a versão e o catálogo."""
        try:
            for verificar in (self._verificar_caixa, self._verificar_leitura):
                try:
                    verificar()
                except _Parado:
                    return
                except Exception as erro:  # noqa: BLE001 - ErroDoModulo inclusive
                    self._anotar_erro(None, erro)
        finally:
            with self._trava_do_despacho:
                self._verificando = False
                self._trabalhadores.discard(threading.current_thread())
            self._acordar.set()

    def _verificar_caixa(self) -> None:
        disponivel = self.caixa.saude()
        antes = self.caixa_disponivel
        self._saber_da_caixa(disponivel)
        if disponivel and (not antes or self.versao_caixa_conhecida is None):
            versao = self.caixa.versao()
            if isinstance(versao, dict):
                self._conhecer_versao_da_caixa(versao.get("versao"))

    def _verificar_leitura(self) -> None:
        responde, pronto = self.leitura.saude()
        antes = self.modelo_carregado
        self._saber_da_leitura(responde, pronto)
        if not pronto:
            return
        if not antes or self.versao_leitura_conhecida is None:
            versao = None
            try:
                versao = self.leitura.versao()
            except (LeituraIndisponivel, LeituraOcupada, FalhaDeTransporte, RespostaInvalida, QuadroRecusado):
                versao = None
            if isinstance(versao, dict):
                self._conhecer_versao_da_leitura(versao)
        if not antes or self._catalogo is None:
            self._atualizar_catalogo()

    def _saber_da_caixa(self, disponivel: bool) -> None:
        if disponivel != self.caixa_disponivel:
            self.caixa_disponivel = disponivel
            self._anotar({"evento": "saude_da_caixa", "disponivel": disponivel})

    def _saber_da_leitura(self, responde: bool, pronto: bool) -> None:
        mudou = responde != self.leitura_disponivel
        self.leitura_disponivel = responde
        self.modelo_carregado = responde and pronto
        if mudou:
            self._anotar({"evento": "saude_da_leitura", "disponivel": responde})

    def _leitura_caiu(self, motivo: str) -> None:
        """A leitura não atendeu: nenhuma página sai até um /saude com o modelo pronto."""
        self._saber_da_leitura(False, False)
        self._anotar({"evento": "leitura_indisponivel", "motivo": motivo})

    def _conhecer_versao_da_caixa(self, versao: object) -> None:
        if not (isinstance(versao, str) and _VERSAO_DA_CAIXA.fullmatch(versao)):
            return
        with self._trava_das_versoes:
            if versao == self.versao_caixa_conhecida:
                return
            self._guardar_versao("caixa", {"versao": versao})
            self.versao_caixa_conhecida = versao
        self._anotar({"evento": "versao_da_caixa"})

    def _conhecer_versao_da_leitura(self, versao: dict) -> None:
        with self._trava_das_versoes:
            conhecida = self.versao_leitura_conhecida
            if conhecida is not None and _em_json(conhecida, ordenado=True) == _em_json(versao, ordenado=True):
                return
            self._guardar_versao("leitura", versao)
            self.versao_leitura_conhecida = versao
        self._anotar({"evento": "versao_da_leitura"})

    def _guardar_versao(self, tipo: str, objeto: dict) -> None:
        """`versoes/<AAAAMMDDTHHMMSSZ>-<tipo>.json`. Duas mudanças no mesmo segundo: fica a primeira em disco."""
        with self._gravacao():
            try:
                self.guarda.gravar(f"versoes/{_marca_de_tempo(self._relogio())}-{tipo}.json", _em_json(objeto))
            except JaExiste:
                pass

    def _atualizar_catalogo(self) -> None:
        """Pede o catálogo à leitura; o que passa por `validar_catalogo` e mudou é guardado e passa a valer."""
        catalogo: object = None
        try:
            catalogo = self.leitura.catalogo()
        except (LeituraIndisponivel, LeituraOcupada, FalhaDeTransporte, RespostaInvalida, QuadroRecusado):
            return
        valido = True
        try:
            validar_catalogo(catalogo)
        except ContratoInvalido:
            valido = False
        if not valido:
            self._anotar({"evento": "catalogo_recusado", "motivo": "catalogo_fora_do_contrato"})
            return
        texto = _em_json(catalogo, ordenado=True)
        resumo = hashlib.sha256(texto).hexdigest()
        if resumo == self._catalogo_resumo:
            return
        with self._gravacao():
            try:
                self.guarda.gravar(f"catalogo/{_marca_de_tempo(self._relogio())}-{resumo[:16]}.json", texto)
            except JaExiste:
                pass
        self._catalogo, self._catalogo_resumo = catalogo, resumo  # type: ignore[assignment]
        self._anotar({"evento": "catalogo_novo"})

    def _carregar_conhecidos(self) -> None:
        """As últimas versões e o último catálogo guardados (os nomes começam pelo instante, em UTC)."""
        for nome in reversed(self.guarda.listar("versoes/")):
            if self.versao_caixa_conhecida is None and nome.endswith("-caixa.json"):
                _existe, objeto = self._json_guardado(nome)
                versao = objeto.get("versao") if isinstance(objeto, dict) else None
                if isinstance(versao, str) and _VERSAO_DA_CAIXA.fullmatch(versao):
                    self.versao_caixa_conhecida = versao
            elif self.versao_leitura_conhecida is None and nome.endswith("-leitura.json"):
                _existe, objeto = self._json_guardado(nome)
                if isinstance(objeto, dict):
                    self.versao_leitura_conhecida = objeto
        if self._catalogo is not None:
            return
        for nome in reversed(self.guarda.listar("catalogo/")):
            _existe, objeto = self._json_guardado(nome)
            valido = objeto is not None
            try:
                validar_catalogo(objeto)
            except ContratoInvalido:
                valido = False
            if valido:
                self._catalogo = objeto  # type: ignore[assignment]
                self._catalogo_resumo = hashlib.sha256(_em_json(objeto, ordenado=True)).hexdigest()
                return

    # Abrir.

    def _trabalho_abrir(self, p: str) -> None:
        try:
            self._abrir(p)
        except _Parado:
            return
        except Exception as erro:  # noqa: BLE001 - tenta de novo, com espera, até o teto (R33)
            self._depois_do_erro(p, p, erro, lambda motivo: self._desistir_de_abrir(p, motivo))
            return
        self._sem_erros(p)

    def _desistir_de_abrir(self, p: str, motivo: str) -> None:
        """R33: o mesmo erro na 5ª abertura seguida: `recusado` com `nao_abriu`, apagando tudo."""
        doc = self.documento(p)
        if doc is None or doc.recusa is not None or doc.pronto or doc.paginas is not None:
            return
        with self._gravacao():
            self._recusar(p, "nao_abriu", motivo, apagar_antes=True)

    def _abrir(self, p: str) -> None:
        doc = self.documento(p)
        if (doc is None or doc.recusa is not None or doc.pronto or doc.paginas is not None
                or doc.nome_original is None):
            return
        with self._gravacao():
            self.guarda.apagar_prefixo(_prefixo(p))  # sobra de tentativa anterior, sem evento que aponte para ela
        original: bytes | None = None
        corrompido = False
        try:
            original = self.guarda.ler(doc.nome_original)
        except FileNotFoundError:
            original = None
        except ObjetoCorrompido:
            original, corrompido = None, True
        if original is None:
            # O original sumiu sem a recusa gravada (o apagar antes da recusa deu certo e o evento não), como na
            # retomada (R30), ou não decifra mais (R33): nao_abriu na hora, sem ir à caixa.
            with self._gravacao():
                self._recusar(p, "nao_abriu", "guarda_falhou" if corrompido else None, apagar_antes=True)
            return
        conectou = [doc.abrindo]
        inicio = time.monotonic()

        def ao_conectar() -> None:
            self._saber_da_caixa(True)
            if not conectou[0]:
                with self._gravacao():
                    self._evento(p, "abrindo", {})
                conectou[0] = True

        recusa: str | None = None
        interno: str | None = None
        indisponivel: str | None = None
        queda = False
        aberto: tuple[int, str, str] | None = None
        try:
            with self.caixa.abrir(original, p, ao_conectar=ao_conectar) as resposta:
                aberto = self._guardar_quadros(p, resposta, ler_quadros(resposta.fluxo))
        except RecusaDaCaixa as erro:  # também de dentro do fluxo: corte, prazo, SHA-256
            recusa, interno = erro.recusa, erro.motivo_interno
        except _Recusa as erro:
            recusa, interno = erro.recusa, erro.interno
        except RespostaInvalida:  # 422 sem um dos oito motivos da caixa
            recusa = "nao_abriu"
        except CaixaIndisponivel as erro:
            indisponivel = erro.motivo
        except QuedaDaCaixa:
            queda = True
        original = None
        if recusa is not None:
            with self._gravacao():
                self._recusar(p, recusa, interno, apagar_antes=True)
        elif indisponivel is not None:
            self._saber_da_caixa(False)
            self._anotar({"evento": "caixa_indisponivel", "protocolo": p, "motivo": indisponivel})
            self._adiar(p)
        elif queda:
            with self._gravacao():
                self._evento(p, "queda_da_caixa", {})
                quedas = self.documento(p).quedas
                self._anotar({"evento": "caixa_indisponivel", "protocolo": p, "motivo": "queda_da_caixa",
                              "quedas": quedas})
                if quedas >= self.lim.caixa_quedas_maximas:
                    self._recusar(p, "nao_abriu", "queda_da_caixa", apagar_antes=True)
                    return
            self._saber_da_caixa(False)
            self._adiar(p)
        elif aberto is not None:
            self._fechar_abertura(p, doc, *aberto, inicio)

    def _guardar_quadros(self, p: str, resposta: RespostaDaCaixa,
                         quadros: Iterable[tuple[Cabecalho, bytes]]) -> tuple[int, str, str]:
        """Guarda cada quadro e o PNG da página; devolve (páginas, versão da caixa, SHA-256 dos quadros).

        Recusa (`_Recusa`) com o total diferente do X-Total-Paginas, com quadro fora do formato, com a
        soma dos PNG acima do teto, ou sem o fluxo `verificado` e a soma do SHA-256 certa no fim.
        `RecusaDaCaixa` do fluxo (corte, prazo, SHA-256) passa direto.
        """
        total = resposta.total_paginas
        self._conhecer_versao_da_caixa(resposta.versao_caixa)
        resumo = hashlib.sha256()
        soma_das_imagens = 0
        n = 0
        formato: str | None = None
        try:
            for cab, corpo in quadros:
                n += 1
                if cab.total_paginas != total:
                    raise _Recusa("nao_abriu", "cabecalho_da_caixa_invalido")
                quadro = montar_cabecalho(*cab) + corpo  # os 32 bytes do cabeçalho são canônicos
                resumo.update(quadro)
                imagem = pontos_para_png(cab, corpo)
                del corpo
                soma_das_imagens += len(imagem)
                if soma_das_imagens > IMAGENS_MAX_BYTES:
                    raise _Recusa("memoria_esgotada", "imagens_grandes_demais")
                with self._gravacao():
                    self.guarda.gravar(_nome_do_quadro(p, n), quadro)
                    self.guarda.gravar(_nome_da_imagem(p, n), imagem)
                del quadro, imagem
        except FormatoInvalido as erro:
            formato = erro.motivo
        if formato is not None:
            raise _Recusa(_RECUSA_DO_FORMATO.get(formato, "nao_abriu"), "quadro_invalido")
        if n != total:
            raise _Recusa("nao_abriu", "cabecalho_da_caixa_invalido")
        if not resposta.verificado or resumo.hexdigest() != resposta.quadros_sha256:
            raise _Recusa("nao_abriu", "quadros_nao_conferem")
        return total, resposta.versao_caixa, resposta.quadros_sha256

    def _quadro_guardado(self, p: str, n: int) -> tuple[Cabecalho, bytes]:
        """Relê da guarda um quadro que veio da caixa: (cabeçalho, corpo)."""
        quadro = self.guarda.ler(_nome_do_quadro(p, n))
        return ler_cabecalho(quadro), quadro[TAMANHO_CABECALHO:]

    def _quadros_guardados(self, p: str, total: int) -> Iterator[tuple[Cabecalho, bytes]]:
        """Os quadros relidos da guarda, um por vez (só uma página crua na memória de cada vez)."""
        for n in range(1, total + 1):
            yield self._quadro_guardado(p, n)

    def _fechar_abertura(self, p: str, doc: Documento, total: int, versao: str, quadros_sha256: str,
                         inicio: float) -> None:
        """Cópia limpa e, logo antes do `aberto`, a reserva das páginas (atômica, na cota do dia).

        A reserva acontece uma vez por documento: se o `aberto` já entrou no diário, nada é reservado; se a
        gravação dele falhou antes de entrar, a tentativa seguinte usa a reserva já feita. Reserva falsa com
        o relógio atrás de um dia já passado às cotas é ambígua (o dia pode ser velho demais para a cota):
        como na porta, o documento tenta depois, em vez de virar `limite_diario`.
        """
        pdf = montar_pdf(self._quadros_guardados(p, total))
        with self._gravacao():
            self.guarda.gravar(_nome_da_copia(p), pdf)
        del pdf
        with self._gravacao():
            atual = self.documento(p)
            if atual is None or atual.recusa is not None or atual.paginas is not None:
                return  # o `aberto` já entrou (ou o documento acabou): não reserva outra vez
            with self._trava_do_despacho:
                reservada = self._reservas.get(p)
            if reservada is not None and reservada[1] == total:
                instante = reservada[0]
            else:
                instante = self._relogio()
                dia = dia_de(instante)
                atrasado = self._anotar_dia(dia)
                if not self.cotas.reservar_paginas(doc.conta, dia, total):
                    if atrasado:
                        self.guarda.apagar_prefixo(_prefixo(p))
                        self._adiar(p)
                    else:
                        self._recusar(p, "limite_diario", apagar_antes=True)
                    return
                with self._trava_do_despacho:
                    self._reservas[p] = (instante, total)
            # O instante da reserva é o do evento: a retomada recalcula o dia das páginas por ele.
            self._gravar_aberto(p, {"paginas": total, "versao_caixa": versao, "isolamento": ISOLAMENTO,
                                    "quadros_sha256": quadros_sha256}, instante,
                                round((time.monotonic() - inicio) * 1000, 1))
        with self._trava_do_despacho:
            self._reservas.pop(p, None)
        self.cotas.registrar_desfecho(doc.conta, None)
        self._sem_espera(p)

    def _gravar_aberto(self, p: str, dados: dict, instante: datetime, ms: float) -> None:
        """Grava o `aberto`. A guarda pode levantar depois de o evento entrar (a sincronização da pasta depois
        do link): aí o diário diz que entrou, e o documento segue aberto; senão a exceção sobe."""
        try:
            self._evento(p, "aberto", dados, instante, paginas=dados["paginas"], ms=ms)
        except _Parado:
            raise
        except Exception as erro:  # noqa: BLE001 - confere no diário se entrou
            atual = None
            try:
                atual = self.documento(p)
            except Exception:  # noqa: BLE001 - sem saber, conta como não entrou
                atual = None
            if atual is None or atual.paginas is None:
                raise
            self._anotar_erro(p, erro)  # entrou: fica só o registro do erro

    # Ler.

    def _trabalho_ler(self, p: str, n: int) -> None:
        try:
            self._ler(p, n)
        except _Parado:
            return
        except Exception as erro:  # noqa: BLE001 - tenta de novo, com espera, até o teto (R33)
            self._depois_do_erro(p, (p, n), erro, lambda motivo: self._desistir_da_pagina(p, n, motivo))
            return
        self._sem_erros((p, n))

    def _desistir_da_pagina(self, p: str, n: int, motivo: str) -> None:
        """R33: o mesmo erro na 5ª tentativa seguida da página: `falhou`, o estado terminal de falha da leitura.

        Um resultado que tenha ficado guardado sai antes: página que falhou não tem resultado.
        """
        doc = self.documento(p)
        if (doc is None or doc.recusa is not None or doc.pronto or doc.paginas is None
                or not 1 <= n <= doc.paginas or n in doc.lidas):
            return
        with self._gravacao():
            self.guarda.apagar(_nome_do_resultado(p, n))
            self._evento(p, "pagina_lida", {"numero": n, "estado": "falhou"}, pagina=n, estado="falhou")
        self._anotar({"evento": "leitura_falhou", "protocolo": p, "pagina": n, "motivo": motivo})

    def _ler(self, p: str, n: int) -> None:
        doc = self.documento(p)
        if (doc is None or doc.recusa is not None or doc.pronto or doc.paginas is None
                or not 1 <= n <= doc.paginas or n in doc.lidas):
            return
        if self._fechar_resultado_guardado(p, n):
            return  # o resultado já estava guardado: a página não vai de novo à leitura
        chave = (p, n)
        if n not in doc.enviadas:
            with self._gravacao():
                self._evento(p, "pagina_enviada", {"numero": n}, pagina=n)
        quadro = self.guarda.ler(_nome_do_quadro(p, n))
        inicio = time.monotonic()
        resposta: object = None
        falha: str | None = None
        try:
            resposta = self.leitura.ler_pagina(quadro)
        except LeituraIndisponivel as erro:
            self._leitura_caiu(erro.motivo)
            self._adiar(chave)
            return
        except LeituraOcupada:
            self._anotar({"evento": "leitura_indisponivel", "protocolo": p, "pagina": n, "motivo": "leitura_ocupada"})
            self._adiar(chave, self.lim.espera_fila_cheia_s)
            return
        except QuadroRecusado:
            falha = "quadro_recusado_pela_leitura"
        except FalhaDeTransporte:
            with self._trava_do_despacho:
                tentativa = self._falhas_de_transporte[chave] = self._falhas_de_transporte.get(chave, 0) + 1
            if tentativa < self.lim.leitura_tentativas_por_pagina:
                self._anotar({"evento": "leitura_falhou", "protocolo": p, "pagina": n,
                              "motivo": "falha_de_transporte", "tentativa": tentativa})
                self._adiar(chave)
                return
            falha = "falha_de_transporte"
        except RespostaInvalida:
            falha = "resposta_fora_do_esquema"
        del quadro
        ms = round((time.monotonic() - inicio) * 1000, 1)
        campo: str | None = None
        if falha is None:
            campo = self._fora_do_esquema(resposta)
            if campo is not None:
                falha = "resposta_fora_do_esquema"
        if falha is not None:
            with self._gravacao():
                self._evento(p, "pagina_lida", {"numero": n, "estado": "falhou"}, pagina=n, estado="falhou", ms=ms)
            self._anotar(_linha(evento="leitura_falhou", protocolo=p, pagina=n, motivo=falha, campo=campo))
        else:
            assert isinstance(resposta, dict)
            itens = resposta["itens"]
            with self._gravacao():
                self.guarda.gravar(_nome_do_resultado(p, n), _em_json(resposta))
                self._evento(p, "pagina_lida", {"numero": n, "estado": resposta["estado"]}, pagina=n,
                             estado=resposta["estado"], itens=len(itens),
                             aceitar=sum(1 for i in itens if i["situacao"] == "aceitar"),
                             confirmar=sum(1 for i in itens if i["situacao"] == "confirmar"),
                             descartados=len(resposta["descartados"]), ms=ms)
        self._sem_espera(chave)
        with self._trava_do_despacho:
            self._falhas_de_transporte.pop(chave, None)

    def _fora_do_esquema(self, resposta: object) -> str | None:
        """O campo da primeira regra que a resposta quebra, no esquema fechado ou no catálogo; None se passa."""
        try:
            validar_pagina_lida(resposta, self.lim)
        except ForaDoEsquema as erro:
            return erro.campo
        return self._fora_do_catalogo(resposta)  # type: ignore[arg-type]

    def _fora_do_catalogo(self, resposta: dict) -> str | None:
        """R27: todo exame_id está no catálogo, toda unidade_padrao é a do exame e a versão é a do catálogo.

        Com erro e a versão da página diferente da conhecida, o catálogo é pedido de novo uma vez.
        """
        catalogo = self._catalogo
        if catalogo is None:
            return "versoes.catalogo"  # sem catálogo conhecido, nada é guardado
        erros = self._erros_de_catalogo(resposta, catalogo)
        if erros and resposta["versoes"]["catalogo"] != catalogo.get("versao"):
            self._atualizar_catalogo()
            novo = self._catalogo
            if novo is not None and novo is not catalogo:
                erros = self._erros_de_catalogo(resposta, novo)
        return _campo_do_erro(erros[0]) if erros else None

    @staticmethod
    def _erros_de_catalogo(resposta: dict, catalogo: dict) -> list[str]:
        consulta = {"versoes": {"catalogo": resposta["versoes"]["catalogo"]}, "paginas": [{"itens": resposta["itens"]}]}
        return conferir_contra_catalogo(consulta, catalogo)

    def _fechar_resultado_guardado(self, p: str, n: int) -> bool:
        """Resultado guardado sem `pagina_lida` (queda entre os dois): confere de novo e grava o evento.

        Devolve se havia resultado (aí a página não vai de novo à leitura). Sem catálogo conhecido, não
        decide ainda. O que não passa vira `falhou`, e o resultado guardado é apagado.
        """
        nome = _nome_do_resultado(p, n)
        existe, resposta = self._json_guardado(nome)
        if not existe:
            return False
        if self._catalogo is None:
            return True
        campo = "(raiz)" if resposta is None else self._fora_do_esquema(resposta)
        with self._gravacao():
            if campo is None:
                assert isinstance(resposta, dict)
                self._evento(p, "pagina_lida", {"numero": n, "estado": resposta["estado"]}, pagina=n,
                             estado=resposta["estado"])
            else:
                self.guarda.apagar(nome)
                self._evento(p, "pagina_lida", {"numero": n, "estado": "falhou"}, pagina=n, estado="falhou")
        if campo is not None:
            self._anotar({"evento": "leitura_falhou", "protocolo": p, "pagina": n,
                          "motivo": "resposta_fora_do_esquema", "campo": campo})
        return True

    # Conferir.

    def _trabalho_conferir(self, p: str) -> None:
        try:
            self._conferir(p)
        except _Parado:
            return
        except Exception as erro:  # noqa: BLE001 - tenta de novo, com espera, até o teto (R33)
            self._depois_do_erro(p, (p, 0), erro, lambda motivo: self._desistir_da_conferencia(p, motivo))
            return
        self._sem_erros((p, 0))

    def _desistir_da_conferencia(self, p: str, motivo: str) -> None:
        """R33 na conferência (ainda `lendo`): o documento sem conferência do plano, e depois `pronto`."""
        doc = self.documento(p)
        if (doc is None or doc.recusa is not None or doc.pronto or doc.paginas is None
                or len(doc.lidas) != doc.paginas):
            return
        with self._gravacao():
            if not doc.conferido:
                self.guarda.apagar(_nome_do_documento(p))  # um documento guardado que não fechou
                self.guarda.gravar(_nome_do_documento(p), _em_json(_DOCUMENTO_SEM_CONFERENCIA))
                self._evento(p, "documento_conferido", {})
            self._evento(p, "pronto", {}, paginas=doc.paginas)
        self._anotar({"evento": "conferencia_falhou", "protocolo": p, "motivo": motivo})

    def _conferir(self, p: str) -> None:
        doc = self.documento(p)
        if (doc is None or doc.recusa is not None or doc.pronto or doc.paginas is None
                or len(doc.lidas) != doc.paginas):
            return
        if not doc.conferido and not self._documento_guardado(p):
            documento = self._pedir_conferencia(p, doc)
            if documento is None:
                return
            with self._gravacao():
                self.guarda.gravar(_nome_do_documento(p), _em_json(documento))
                self._evento(p, "documento_conferido", {})
        with self._gravacao():
            self._evento(p, "pronto", {}, paginas=doc.paginas)

    def _cabecalho_da_pagina(self, p: str, n: int) -> dict:
        """O cabeçalho que a leitura leu na página; os quatro nulos para página que falhou sem resultado."""
        _existe, resultado = self._json_guardado(_nome_do_resultado(p, n))
        cabecalho = resultado.get("cabecalho") if isinstance(resultado, dict) else None
        if not isinstance(cabecalho, dict):
            return dict.fromkeys(_CAMPOS_DO_CABECALHO)
        return {campo: cabecalho.get(campo) for campo in _CAMPOS_DO_CABECALHO}

    def _pedir_conferencia(self, p: str, doc: Documento) -> dict | None:
        """A conferência válida; o documento sem conferência depois de três inválidas seguidas; None: tentar depois."""
        assert doc.paginas is not None
        cabecalhos = [self._cabecalho_da_pagina(p, n) for n in range(1, doc.paginas + 1)]
        chave = (p, 0)
        resposta: object = None
        motivo: str | None = None
        campo: str | None = None
        try:
            resposta = self.leitura.conferir_documento(cabecalhos)
        except LeituraIndisponivel as erro:
            self._leitura_caiu(erro.motivo)
            self._adiar(chave)
            return None
        except LeituraOcupada:
            self._anotar({"evento": "leitura_indisponivel", "protocolo": p, "motivo": "leitura_ocupada"})
            self._adiar(chave, self.lim.espera_fila_cheia_s)
            return None
        except FalhaDeTransporte:
            motivo = "falha_de_transporte"
        except (RespostaInvalida, QuadroRecusado):
            motivo = "resposta_fora_do_esquema"
        if motivo is None:
            try:
                validar_documento_conferido(resposta)
            except ForaDoEsquema as erro:
                motivo, campo = "resposta_fora_do_esquema", erro.campo
        if motivo is None:
            with self._trava_do_despacho:
                self._conferencias_invalidas.pop(p, None)
            self._sem_espera(chave)
            return resposta  # type: ignore[return-value]
        with self._trava_do_despacho:
            tentativa = self._conferencias_invalidas[p] = self._conferencias_invalidas.get(p, 0) + 1
        self._anotar(_linha(evento="conferencia_falhou", protocolo=p, motivo=motivo, campo=campo, tentativa=tentativa))
        if tentativa >= CONFERENCIAS_INVALIDAS_MAXIMAS:
            return copy.deepcopy(_DOCUMENTO_SEM_CONFERENCIA)
        self._adiar(chave)
        return None

    def _documento_guardado(self, p: str) -> bool:
        """`documento.json` guardado sem `documento_conferido` (queda entre os dois): confere e grava o evento.

        O que não passa no esquema é apagado, e a conferência é pedida de novo.
        """
        nome = _nome_do_documento(p)
        existe, documento = self._json_guardado(nome)
        if not existe:
            return False
        valido = documento is not None
        if valido:
            try:
                validar_documento_conferido(documento)
            except ForaDoEsquema:
                valido = False
        with self._gravacao():
            if not valido:
                self.guarda.apagar(nome)
                return False
            self._evento(p, "documento_conferido", {})
        return True

    # Retomar.

    def retomar(self) -> None:
        """Ao subir, antes de a porta abrir e do `iniciar`: refaz o estado a partir da guarda.

        1. As últimas versões e o último catálogo guardados.
        2. Os diários de todos os protocolos. Originais sem evento `recebido` que aponte para eles são
           apagados, se todos os diários puderam ser lidos e nenhum recebimento aconteceu no meio.
        3. As cotas de novo, repassando os eventos de todos em ordem: `recebido` conta o envio no dia
           dele; `aberto` conta as páginas no dia do instante dele e zera as falhas; `recusado` conta a
           falha. Todo dia passa por `_anotar_dia`.
        4. Cada protocolo: recusado com original ou sobra ainda em disco, apaga de novo; `recebido` sem
           recusa e sem original guardado vira `recusado` com `nao_abriu` (R30); resultado de página sem
           `pagina_lida`, confere de novo e grava o evento; `documento.json` sem evento, grava o evento;
           conferido sem `pronto`, grava o `pronto`. As sobras de `.tmp` já sumiram na `Guarda`.
        5. O que ficou pendente volta para as filas.
        """
        self._carregar_conhecidos()
        with self._trava:
            recebimentos, recebendo = self._recebimentos, self._recebendo
        originais = self.guarda.listar(_PASTA_DOS_ORIGINAIS)
        docs: dict[str, Documento] = {}
        todos: list[tuple[str, str, int, Evento]] = []
        ilegiveis = 0
        for p in self.diario.protocolos():
            try:
                eventos = self.diario.eventos(p)
                docs[p] = Documento.de_eventos(p, eventos)
            except Exception as erro:  # noqa: BLE001 - um diário ilegível não para os outros
                ilegiveis += 1
                self._anotar_erro(p, erro)
                continue
            todos += [(e.quando, p, e.seq, e) for e in eventos]
        apagados = 0
        with self._trava:
            quieto = recebendo == 0 and self._recebendo == 0 and self._recebimentos == recebimentos
        if quieto and ilegiveis == 0:
            usados = {doc.nome_original for doc in docs.values() if doc.nome_original is not None}
            for nome in originais:
                if nome not in usados and self.guarda.apagar(nome):
                    apagados += 1
        self._refazer_cotas(docs, todos)
        pendentes: list[str] = []
        for p in sorted(docs, key=lambda q: (docs[q].recebido_em, q)):
            try:
                if self._retomar_um(p, docs[p]):
                    pendentes.append(p)
            except Exception as erro:  # noqa: BLE001 - o despachante tenta de novo
                self._anotar_erro(p, erro)
                pendentes.append(p)
        with self._trava_do_despacho:
            for p in pendentes:
                self._pendentes[p] = None
                self._mudaram.add(p)
        self._anotar({"evento": "retomada", "pendentes": len(pendentes), "apagados": apagados})
        self._acordar.set()

    def _refazer_cotas(self, docs: dict[str, Documento], todos: list[tuple[str, str, int, Evento]]) -> None:
        cotas = Cotas(self.lim)
        for _quando, p, _seq, evento in sorted(todos, key=lambda item: item[:3]):
            conta = docs[p].conta
            if evento.tipo == "recebido":
                dia = evento.dados["dia"]
                self._anotar_dia(dia)
                cotas.registrar_envio(conta, dia)
            elif evento.tipo == "aberto":
                dia = dia_de(datetime.fromisoformat(evento.quando))
                self._anotar_dia(dia)
                cotas.reservar_paginas(conta, dia, evento.dados["paginas"])
                cotas.registrar_desfecho(conta, None)
            elif evento.tipo == "recusado":
                cotas.registrar_desfecho(conta, evento.dados["motivo"])
        self.cotas = cotas

    def _retomar_um(self, p: str, doc: Documento) -> bool:
        """Termina o que ficou pela metade no protocolo; devolve se ele continua pendente."""
        if doc.recusa is not None:
            original = doc.nome_original is not None and self.guarda.existe(doc.nome_original)
            if original or self.guarda.listar(_prefixo(p)):
                try:
                    if original:
                        self.guarda.apagar(doc.nome_original)  # type: ignore[arg-type]
                finally:
                    self.guarda.apagar_prefixo(_prefixo(p))
                self._anotar({"evento": "sobra_apagada", "protocolo": p})
            return False
        if doc.pronto:
            return False
        if doc.paginas is None:
            if doc.nome_original is None or not self.guarda.existe(doc.nome_original):
                self._recusar(p, "nao_abriu")  # R30: a recusa da porta caiu entre os dois eventos
                return False
            return True
        if self._catalogo is not None:
            for n in range(1, doc.paginas + 1):
                if n not in doc.lidas:
                    self._fechar_resultado_guardado(p, n)
            doc = self.documento(p)  # type: ignore[assignment]
        if len(doc.lidas) == doc.paginas:
            if not doc.conferido and self._documento_guardado(p):
                doc = self.documento(p)  # type: ignore[assignment]
            if doc.conferido:
                self._evento(p, "pronto", {}, paginas=doc.paginas)
                return False
        return True
