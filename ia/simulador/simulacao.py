"""A simulação: decide o estado de cada envio num instante (tempo, situações provocadas e cotas).

Imita o andamento de um envio no módulo de ingestão com os tempos medidos nas
rodadas: `recebido` dura TEMPO_RECEBIDO_S, `abrindo` dura TEMPO_ABRINDO_S e cada
página termina no `tempo_total_s` gravado, todas começando juntas. Tudo dividido
pela velocidade. Nada roda em segundo plano: antes de responder a qualquer chamada,
`_avancar` leva cada envio até o instante atual, na ordem de chegada.

As situações das tabelas 8.4 e 8.5 do desenho (caixa ou leitura desligada, modelo
carregando, recusa, página que falha) são provocadas por `mudar_situacao`.

Regras de guarda: o corpo enviado nunca é guardado, só o SHA-256; os dicionários do
acervo são compartilhados entre envios e toda resposta é cópia; a trava de fictícios
é conferida ao subir, e exceção dela depois disso é recusa, nunca passagem.

Só biblioteca padrão: roda no computador do Kristen.
"""
from __future__ import annotations

import copy
import hashlib
import math
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from ia.comum.ficticios import esta_na_lista
from ia.contrato.esquema import (
    COTA_DE_ENVIOS_POR_DIA, COTA_DE_PAGINAS_POR_DIA, LIMITE_DE_PAGINAS, RECUSAS, RECUSAS_ANTES_DA_CAIXA,
)
from ia.simulador.material import Acervo, Laudo, Leitura

VERSAO_DO_SIMULADOR = "0.1.0"
TEMPO_RECEBIDO_S = 0.1  # escolha, não medido
TEMPO_ABRINDO_S = 0.85  # a mediana mais alta do rascunho da caixa (23/11/2026, seção 6 do desenho)
# O Brasil não tem horário de verão desde 2019: UTC-3 fixo, sem zoneinfo.
FUSO_DA_COTA = timezone(timedelta(hours=-3))

ESTADOS_DA_CAIXA = ("ligada", "desligada")
ESTADOS_DA_LEITURA = ("ligada", "desligada", "carregando")
CHAVES_DA_SITUACAO = ("caixa", "leitura", "recusa", "paginas_que_falham")

_INICIO_DO_PDF = b"%PDF-"
_COM_DOCUMENTO = ("aguardando_leitura", "lendo", "pronto")
_CABECALHO_DO_DOCUMENTO = ("laboratorio", "paciente", "data_coleta", "data_liberacao")
# Um SHA-256 qualquer, só para obrigar a trava a carregar a lista quando a simulação nasce.
_SONDA_DA_LISTA = "0" * 64


class SemMaterial(Exception):
    """O laudo está na lista de fictícios, mas o acervo não tem o material completo dele."""


class SituacaoInvalida(ValueError):
    """Mudança de situação com chave ou valor fora do aceito. Nada muda."""


class ListaDeFicticiosIlegivel(Exception):
    """A trava de fictícios não conseguiu ler a lista quando a simulação nasceu: o simulador não sobe."""


def dia_da_cota(instante: float) -> date:
    """O dia civil em UTC-3 do instante (segundos desde 1970), que é o dia em que as cotas contam."""
    return datetime.fromtimestamp(instante, FUSO_DA_COTA).date()


def cabecalho_visivel(estado: str) -> bool:
    """Se a consulta traz o cabeçalho do documento (laboratorio, paciente, data_coleta, data_liberacao).

    Hoje, só em `pronto`. C1 do plano e R13: a data da coleta só fecha com todas as
    páginas terminadas, porque a conferência das datas cruza as páginas; os outros três
    poderiam aparecer em `lendo`, mas o simulador mostra o que o módulo sempre cumpre.
    Se João e Kristen decidirem outra coisa, muda esta função e o teste dela.
    """
    return estado == "pronto"


def _e_inteiro(valor: object) -> bool:
    """Em Python, True é int: booleano nunca passa por inteiro."""
    return isinstance(valor, int) and not isinstance(valor, bool)


def _ler_corpo(corpo: bytes | None) -> tuple[str | None, str | None]:
    """(recusa, sha256) do corpo, sem guardar nada dele: tamanho, tipo pelos primeiros bytes e o SHA-256.

    Não depende do estado da simulação; quem chama faz isso fora da trava.
    """
    if corpo is None:
        return "grande_demais", None
    if not corpo.startswith(_INICIO_DO_PDF):
        return "tipo_nao_aceito", None
    return None, hashlib.sha256(corpo).hexdigest()


@dataclass
class _Envio:
    """Um envio. Guarda o SHA-256 do corpo, nunca o corpo."""

    protocolo: str
    conta: str
    enviado_em: float
    sha256: str | None
    laudo: Laudo | None = None
    leitura: Leitura | None = None
    paginas_que_falham: frozenset = frozenset()
    recusa: str | None = None  # gravada: o envio está recusado
    recusa_pendente: str | None = None  # provocada, para quando a caixa abrir
    caixa_desde: float | None = None
    aberto_em: float | None = None
    abertura_tratada: bool = False
    leitura_desde: float | None = None


class Simulacao:
    """O estado de todos os envios desde que o simulador subiu.

    `relogio` devolve segundos desde 1970 (os testes passam um relógio falso);
    `velocidade` divide toda duração; `na_lista` é a trava de fictícios. Todo método
    público segura a mesma trava de linha de execução.
    """

    def __init__(self, acervo: Acervo, *, relogio: Callable[[], float] = time.time, velocidade: float = 1.0,
                 cota_envios: int = COTA_DE_ENVIOS_POR_DIA, cota_paginas: int = COTA_DE_PAGINAS_POR_DIA,
                 na_lista: Callable[[str], bool] = esta_na_lista):
        if (isinstance(velocidade, bool) or not isinstance(velocidade, (int, float))
                or not math.isfinite(velocidade) or velocidade <= 0):
            raise ValueError("velocidade precisa ser número finito maior que zero")
        for nome, cota in (("cota_envios", cota_envios), ("cota_paginas", cota_paginas)):
            if not _e_inteiro(cota) or cota < 0:
                raise ValueError(f"{nome} precisa ser inteiro maior ou igual a zero")
        # Confere a lista ao subir: lista ausente ou estragada impede o simulador de nascer.
        try:
            na_lista(_SONDA_DA_LISTA)
        except Exception as erro:
            raise ListaDeFicticiosIlegivel(
                f"a lista de fictícios não pôde ser lida ({type(erro).__name__}: {erro})") from erro

        self._acervo = acervo
        self._relogio = relogio
        self._velocidade = velocidade
        self._cota_envios = cota_envios
        self._cota_paginas = cota_paginas
        self._na_lista = na_lista
        self._trava = threading.Lock()

        self._ultimo_instante = relogio()
        self._situacao = {"caixa": "ligada", "leitura": "ligada", "recusa": None, "paginas_que_falham": []}
        self._caixa_ligou_em = self._ultimo_instante
        self._leitura_ligou_em = self._ultimo_instante

        self._envios: dict[str, _Envio] = {}
        self._pendentes: list[_Envio] = []  # na ordem de chegada, os que ainda podem andar
        self._envios_por_dia: dict[tuple[str, date], int] = {}
        self._paginas_por_dia: dict[tuple[str, date], int] = {}
        self._envios_por_laudo: dict[str, int] = {}

    # O tempo.

    def _agora(self) -> float:
        """O instante da chamada. Nunca volta, mesmo se o relógio do sistema for atrasado."""
        self._ultimo_instante = max(self._relogio(), self._ultimo_instante)
        return self._ultimo_instante

    def _avancar(self, agora: float) -> None:
        """Leva cada envio pendente até `agora`, na ordem de chegada."""
        v = self._velocidade
        ainda: list[_Envio] = []
        for envio in self._pendentes:
            # Caixa: começa a abrir quando acaba o recebido e a caixa está ligada.
            if envio.caixa_desde is None and self._situacao["caixa"] == "ligada":
                desde = max(envio.enviado_em + TEMPO_RECEBIDO_S / v, self._caixa_ligou_em)
                if desde <= agora:
                    envio.caixa_desde = desde
                    envio.aberto_em = desde + TEMPO_ABRINDO_S / v
            # Abertura, uma vez só: a recusa provocada vale; senão, a cota de páginas do dia em que abriu.
            if envio.aberto_em is not None and not envio.abertura_tratada and agora >= envio.aberto_em:
                envio.abertura_tratada = True
                if envio.recusa_pendente is not None:
                    envio.recusa = envio.recusa_pendente
                else:
                    chave = (envio.conta, dia_da_cota(envio.aberto_em))
                    usadas = self._paginas_por_dia.get(chave, 0)
                    if usadas + envio.laudo.paginas > self._cota_paginas:
                        envio.recusa = "limite_diario"
                    else:
                        self._paginas_por_dia[chave] = usadas + envio.laudo.paginas
            # Leitura: começa quando o documento abriu e a leitura está ligada (carregando conta como desligada).
            if (envio.recusa is None and envio.abertura_tratada and envio.leitura_desde is None
                    and self._situacao["leitura"] == "ligada"):
                desde = max(envio.aberto_em, self._leitura_ligou_em)
                if desde <= agora:
                    envio.leitura_desde = desde
            # Recusado ou já lendo, o resto depende só do relógio.
            if envio.recusa is None and envio.leitura_desde is None:
                ainda.append(envio)
        self._pendentes = ainda

    def _fim_da_pagina(self, envio: _Envio, indice: int) -> float:
        return envio.leitura_desde + envio.leitura.paginas[indice]["tempo_total_s"] / self._velocidade

    def _estado(self, envio: _Envio, agora: float) -> str:
        if envio.recusa is not None:
            return "recusado"
        if envio.caixa_desde is None:
            return "recebido"
        if agora < envio.aberto_em:
            return "abrindo"
        if envio.leitura_desde is None:
            return "aguardando_leitura"
        if any(agora < self._fim_da_pagina(envio, i) for i in range(envio.laudo.paginas)):
            return "lendo"
        return "pronto"

    def _estado_da_pagina(self, envio: _Envio, indice: int, agora: float) -> str:
        if envio.leitura_desde is None:
            return "aguardando"
        if agora < self._fim_da_pagina(envio, indice):
            return "lendo"
        if indice + 1 in envio.paginas_que_falham or envio.leitura.paginas[indice]["estado"] == "falhou":
            return "falhou"
        return "pronta"

    # O envio.

    def _recusa_na_entrada(self, conta: str, recusa_do_corpo: str | None, sha: str | None,
                           agora: float) -> tuple[str | None, Laudo | None]:
        """As recusas naturais antes da caixa, na ordem da tarefa: (recusa, laudo). Levanta SemMaterial.

        As duas primeiras (tamanho e tipo) já vêm de _ler_corpo, feita fora da trava.
        """
        if recusa_do_corpo is not None:
            return recusa_do_corpo, None
        try:
            na_lista = self._na_lista(sha) is True
        except Exception:  # lista que some ou estraga depois de subir: recusa, nunca passagem
            na_lista = False
        if not na_lista:
            return "fora_da_lista_de_ficticios", None
        laudo = self._acervo.laudos.get(sha)
        if laudo is None:
            raise SemMaterial(f"laudo da lista sem material completo no acervo: {sha}")
        if self._envios_por_dia.get((conta, dia_da_cota(agora)), 0) >= self._cota_envios:
            return "limite_diario", laudo
        return None, laudo

    def enviar(self, conta: str, corpo: bytes | None) -> str:
        """Recebe um envio e devolve o protocolo. `corpo=None`: passou do limite de tamanho e foi descartado.

        Recusa natural ou provocada também dá protocolo; a recusa aparece na consulta.
        Laudo da lista sem material no acervo levanta SemMaterial, sem protocolo e sem contar envio.
        """
        # Fora da trava: o SHA-256 de um envio de 50 MiB não pode segurar as consultas.
        recusa_do_corpo, sha = _ler_corpo(corpo)
        with self._trava:
            agora = self._agora()
            self._avancar(agora)
            recusa, laudo = self._recusa_na_entrada(conta, recusa_do_corpo, sha, agora)
            protocolo = str(uuid.uuid4())
            while protocolo in self._envios:
                protocolo = str(uuid.uuid4())
            envio = _Envio(protocolo=protocolo, conta=conta, enviado_em=agora, sha256=sha)
            if laudo is not None:
                k = self._envios_por_laudo.get(sha, 0)
                self._envios_por_laudo[sha] = k + 1
                envio.laudo = laudo
                envio.leitura = laudo.leituras[k % len(laudo.leituras)]
                envio.paginas_que_falham = frozenset(self._situacao["paginas_que_falham"])
            provocada = self._situacao["recusa"]
            if recusa is None and provocada is not None:
                if provocada in RECUSAS_ANTES_DA_CAIXA:
                    recusa = provocada
                else:
                    envio.recusa_pendente = provocada
            envio.recusa = recusa
            chave = (conta, dia_da_cota(agora))
            self._envios_por_dia[chave] = self._envios_por_dia.get(chave, 0) + 1
            self._envios[protocolo] = envio
            if recusa is None:
                self._pendentes.append(envio)
            return protocolo

    # As consultas.

    def _envio(self, protocolo: object) -> _Envio | None:
        return self._envios.get(protocolo) if isinstance(protocolo, str) else None

    def _versoes(self, envio: _Envio, estado: str) -> dict:
        versoes = {"modulo": self._acervo.versao["modulo"]}
        if estado in _COM_DOCUMENTO or (estado == "recusado" and envio.aberto_em is not None):
            versoes["imagem_da_caixa"] = envio.laudo.versoes_imagens["imagem_da_caixa"]
            versoes["isolamento"] = envio.laudo.versoes_imagens["isolamento"]
        if estado in ("lendo", "pronto"):
            versoes.update(copy.deepcopy(envio.leitura.versoes))
        return versoes

    def _pagina(self, envio: _Envio, indice: int, agora: float) -> dict:
        numero = indice + 1
        estado = self._estado_da_pagina(envio, indice, agora)
        gravada = envio.leitura.paginas[indice]
        pronta = estado == "pronta"
        return {
            "numero": numero,
            "estado": estado,
            "imagem": f"/leituras/{envio.protocolo}/paginas/{numero}.png",
            "endireitada": gravada["endireitada"] if pronta else False,
            "itens": copy.deepcopy(gravada["itens"]) if pronta else [],
        }

    def _consulta(self, envio: _Envio, agora: float) -> dict:
        estado = self._estado(envio, agora)
        consulta: dict = {"protocolo": envio.protocolo, "estado": estado}
        if estado == "recusado":
            consulta["recusa"] = envio.recusa
        consulta["versoes"] = self._versoes(envio, estado)
        if estado in _COM_DOCUMENTO:
            documento = {"paginas": envio.laudo.paginas, "copia_limpa": f"/leituras/{envio.protocolo}/copia-limpa.pdf"}
            if cabecalho_visivel(estado):
                for chave in _CABECALHO_DO_DOCUMENTO:
                    documento[chave] = copy.deepcopy(envio.leitura.documento[chave])
            consulta["documento"] = documento
            consulta["paginas"] = [self._pagina(envio, indice, agora) for indice in range(envio.laudo.paginas)]
        if envio.laudo is not None:
            consulta["simulado"] = {"rodada": envio.leitura.rodada, "lote": envio.laudo.lote,
                                    "documento": envio.laudo.documento}
        return consulta

    def consultar(self, protocolo: str) -> dict | None:
        """A consulta do protocolo (GET /leituras/{protocolo}), ou None se ele não existe."""
        with self._trava:
            agora = self._agora()
            self._avancar(agora)
            envio = self._envio(protocolo)
            return None if envio is None else self._consulta(envio, agora)

    def _laudo_disponivel(self, protocolo: object) -> Laudo | None:
        """O laudo do envio, se as imagens e a cópia limpa já estão disponíveis (a partir de aguardando_leitura)."""
        with self._trava:
            agora = self._agora()
            self._avancar(agora)
            envio = self._envio(protocolo)
            if envio is None or self._estado(envio, agora) not in _COM_DOCUMENTO:
                return None
            return envio.laudo

    def imagem(self, protocolo: str, numero: int) -> bytes | None:
        """O PNG da página, ou None se o protocolo não existe, a imagem ainda não está disponível ou a página não existe."""
        laudo = self._laudo_disponivel(protocolo)
        # O laudo não muda: o arquivo é lido fora da trava, para uma imagem grande não segurar as consultas.
        return None if laudo is None else laudo.imagem(numero)

    def copia_limpa(self, protocolo: str) -> bytes | None:
        """O PDF da cópia limpa, ou None se o protocolo não existe ou a cópia ainda não está disponível."""
        laudo = self._laudo_disponivel(protocolo)
        return None if laudo is None else laudo.copia_limpa()

    # As respostas pequenas.

    def saude(self) -> dict:
        with self._trava:
            self._avancar(self._agora())
            caixa, leitura = self._situacao["caixa"], self._situacao["leitura"]
            return {"modulo": True, "caixa": caixa == "ligada", "leitura": leitura != "desligada",
                    "modelo_carregado": leitura == "ligada"}

    def versao(self) -> dict:
        with self._trava:
            self._avancar(self._agora())
            return {**copy.deepcopy(self._acervo.versao), "simulador": VERSAO_DO_SIMULADOR}

    def catalogo(self) -> dict:
        with self._trava:
            self._avancar(self._agora())
            return copy.deepcopy(self._acervo.catalogo)

    # As situações provocadas.

    def _copia_da_situacao(self) -> dict:
        return {**self._situacao, "paginas_que_falham": list(self._situacao["paginas_que_falham"])}

    def situacao(self) -> dict:
        with self._trava:
            self._avancar(self._agora())
            return self._copia_da_situacao()

    def mudar_situacao(self, mudancas: dict) -> dict:
        """Muda só as chaves enviadas e devolve a situação inteira. Chave ou valor fora do aceito: SituacaoInvalida, e nada muda."""
        with self._trava:
            agora = self._agora()
            self._avancar(agora)
            _conferir_mudancas(mudancas)
            caixa_estava, leitura_estava = self._situacao["caixa"], self._situacao["leitura"]
            for chave, valor in mudancas.items():
                self._situacao[chave] = list(valor) if chave == "paginas_que_falham" else valor
            if self._situacao["caixa"] == "ligada" and caixa_estava != "ligada":
                self._caixa_ligou_em = agora
            if self._situacao["leitura"] == "ligada" and leitura_estava != "ligada":
                self._leitura_ligou_em = agora
            return self._copia_da_situacao()


def _conferir_mudancas(mudancas: object) -> None:
    """Confere tudo antes de mudar qualquer coisa. As mensagens dizem a chave, nunca o valor recebido."""
    if not isinstance(mudancas, dict):
        raise SituacaoInvalida("a situação precisa ser um objeto")
    for chave, valor in mudancas.items():
        if chave not in CHAVES_DA_SITUACAO:
            raise SituacaoInvalida(f"chave desconhecida; as aceitas são {', '.join(CHAVES_DA_SITUACAO)}")
        if chave == "caixa" and not (isinstance(valor, str) and valor in ESTADOS_DA_CAIXA):
            raise SituacaoInvalida(f"caixa: precisa ser {' ou '.join(ESTADOS_DA_CAIXA)}")
        if chave == "leitura" and not (isinstance(valor, str) and valor in ESTADOS_DA_LEITURA):
            raise SituacaoInvalida(f"leitura: precisa ser {', '.join(ESTADOS_DA_LEITURA)}")
        if chave == "recusa" and not (valor is None or (isinstance(valor, str) and valor in RECUSAS)):
            raise SituacaoInvalida("recusa: precisa ser nulo ou um dos motivos de recusa da seção 8.4")
        if chave == "paginas_que_falham" and not (
                isinstance(valor, list) and all(_e_inteiro(n) and 1 <= n <= LIMITE_DE_PAGINAS for n in valor)):
            raise SituacaoInvalida(f"paginas_que_falham: precisa ser lista de inteiros de 1 a {LIMITE_DE_PAGINAS}")
