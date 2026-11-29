"""Diário de eventos de cada envio e o estado que sai dele (D29; R13 do coordenador).

Cada envio tem um diário só de acréscimos dentro da guarda: um objeto cifrado por evento, em
`eventos/<protocolo>/<seq:06d>`, em JSON, com `seq` a partir de 1 e sem buraco. Nada é sobrescrito:
a guarda recusa nome repetido, e essa recusa vira `DiarioInvalido("concorrencia")`. O estado de cada
envio (`Documento`) é sempre recalculado dos eventos, por isso sobrevive a reinício do módulo.

Os dados de cada tipo são fechados (`DADOS_POR_TIPO`, mais o formato de cada chave): chave a mais,
chave a menos, tipo ou formato errado dão `ValueError`, e nada é gravado. No diário só entram conta,
dia, tamanho, resumos SHA-256, o nome do original na guarda, a versão e o isolamento da caixa,
números de página, estados e motivos de vocabulário fechado. Nunca dado de saúde, texto lido ou
nome de arquivo do aparelho.

A ordem (os estados só andam para a frente) é conferida no `Documento.de_eventos` e também antes de
gravar: um evento que não cabe depois do anterior é recusado com `DiarioInvalido` e não é gravado,
então um acréscimo nunca deixa o diário inválido. Mensagens de erro só de vocabulário fechado, nunca
o valor recusado.
"""
from __future__ import annotations

import json
import re
import threading
import weakref
from dataclasses import dataclass
from datetime import date, datetime, timezone
from types import MappingProxyType

from ia.contrato.esquema import ISOLAMENTO, LIMITE_DE_PAGINAS, RECUSAS, conta_valida, protocolo_valido
from ia.modulo.guarda import Guarda, JaExiste, ObjetoCorrompido

TIPOS = ("recebido", "abrindo", "queda_da_caixa", "aberto", "pagina_enviada", "pagina_lida",
         "documento_conferido", "pronto", "recusado")

_TEXTO = (str,)
_INTEIRO = (int,)
_TEXTO_OU_NULO = (str, type(None))

# Para cada tipo, as chaves dos dados e os tipos Python aceitos em cada uma (tipo exato: bool não vale
# como int). O formato de cada chave fica em _FORMATOS. Só leitura.
DADOS_POR_TIPO = MappingProxyType({
    "recebido": MappingProxyType({"conta": _TEXTO, "dia": _TEXTO, "tamanho": _INTEIRO,
                                  "sha256": _TEXTO_OU_NULO, "nome_original": _TEXTO_OU_NULO}),
    "abrindo": MappingProxyType({}),
    "queda_da_caixa": MappingProxyType({}),
    "aberto": MappingProxyType({"paginas": _INTEIRO, "versao_caixa": _TEXTO, "isolamento": _TEXTO,
                                "quadros_sha256": _TEXTO}),
    "pagina_enviada": MappingProxyType({"numero": _INTEIRO}),
    "pagina_lida": MappingProxyType({"numero": _INTEIRO, "estado": _TEXTO}),
    "documento_conferido": MappingProxyType({}),
    "pronto": MappingProxyType({}),
    "recusado": MappingProxyType({"motivo": _TEXTO}),
})

ESTADOS_DA_PAGINA_LIDA = ("pronta", "falhou")

# Formatos. Sempre com fullmatch e classes ASCII explícitas (\d aceitaria outros algarismos).
_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX16 = re.compile(r"[0-9a-f]{16}")  # X-Versao-Caixa, como o cliente da caixa confere
_DIA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ORIGINAL = re.compile(r"originais/[0-9a-f]{32}")  # "originais/" + secrets.token_hex(16), da porta
_QUANDO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}\+00:00")
_SEQ = re.compile(r"[0-9]{6}")
_SEQ_MAXIMO = 999_999  # seis algarismos no nome
_MAIOR_INTEIRO = 2**63 - 1


def _dia_valido(texto: str) -> bool:
    if _DIA.fullmatch(texto) is None:
        return False
    try:
        date.fromisoformat(texto)
    except ValueError:
        return False
    return True


_FORMATOS = {
    "conta": conta_valida,
    "dia": _dia_valido,
    "tamanho": lambda v: 0 <= v <= _MAIOR_INTEIRO,
    "sha256": lambda v: _HEX64.fullmatch(v) is not None,
    "nome_original": lambda v: _ORIGINAL.fullmatch(v) is not None,
    "paginas": lambda v: 1 <= v <= LIMITE_DE_PAGINAS,
    "versao_caixa": lambda v: _HEX16.fullmatch(v) is not None,
    "isolamento": lambda v: v == ISOLAMENTO,  # o cliente da caixa recusa qualquer outro antes do `aberto`
    "quadros_sha256": lambda v: _HEX64.fullmatch(v) is not None,
    "numero": lambda v: 1 <= v <= LIMITE_DE_PAGINAS,
    "estado": lambda v: v in ESTADOS_DA_PAGINA_LIDA,
    "motivo": lambda v: v in RECUSAS,
}


class DiarioInvalido(Exception):
    """O diário, ou o evento que se quer acrescentar, quebra a ordem ou o formato. Mensagem de vocabulário fechado."""


@dataclass(frozen=True)
class Evento:
    seq: int
    tipo: str
    quando: str  # instante em UTC, "AAAA-MM-DDTHH:MM:SS.ffffff+00:00"
    dados: dict


@dataclass
class Documento:
    protocolo: str
    conta: str
    dia: str
    recebido_em: str
    nome_original: str | None
    sha256: str | None
    abrindo: bool
    quedas: int
    paginas: int | None
    versao_caixa: str | None
    isolamento: str | None
    enviadas: set[int]
    lidas: dict[int, str]
    conferido: bool
    pronto: bool
    recusa: str | None

    @classmethod
    def de_eventos(cls, protocolo: str, eventos: list[Evento]) -> Documento:
        """O estado do envio a partir dos seus eventos, em ordem. Puro: não lê disco nem muda a lista.

        Confere cada evento (seq de 1 em diante sem buraco, tipo, instante e dados fechados) e a ordem;
        qualquer coisa fora dá `DiarioInvalido`.
        """
        _conferir_protocolo(protocolo)
        doc: Documento | None = None
        for posicao, evento in enumerate(eventos, start=1):
            _conferir_evento(evento, posicao)
            _conferir_ordem(doc, evento.tipo, evento.dados)
            doc = _aplicar(doc, protocolo, evento)
        if doc is None:
            raise DiarioInvalido("vazio")
        return doc


# Travas por guarda e por protocolo, no nível do módulo: toda instância de Diario sobre a mesma guarda usa a
# mesma trava para o mesmo protocolo. A guarda é chave fraca: a que deixa de ser usada sai do registro.
_TRAVA_DO_REGISTRO = threading.Lock()
_TRAVAS_POR_GUARDA: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


class Diario:
    """Os diários de todos os envios, dentro da `guarda`. Uma instância por guarda no módulo.

    Cada instância lembra, por protocolo, o estado e o último `seq` que conhece. Se outra instância
    acrescentar ao mesmo protocolo por fora, o próximo acréscimo desta bate num nome já gravado e dá
    `DiarioInvalido("concorrencia")`, sem sobrescrever nada; o seguinte relê o disco. A trava de cada
    protocolo é da guarda, não da instância: leitura numa instância e gravação noutra não se cruzam.
    """

    def __init__(self, guarda: Guarda) -> None:
        self.guarda = guarda
        self._conhecido: dict[str, tuple[Documento | None, int]] = {}

    def acrescentar(self, protocolo: str, tipo: str, dados: dict, quando: datetime) -> Evento:
        """Confere e grava o próximo evento do protocolo. Dados fora do fechado: `ValueError`; ordem: `DiarioInvalido`."""
        _conferir_protocolo(protocolo)
        limpos = _conferir_dados(tipo, dados)
        instante = _texto_do_instante(quando)
        with self._trava(protocolo):
            doc, ultimo = self._carregar(protocolo)
            _conferir_ordem(doc, tipo, limpos)
            if ultimo >= _SEQ_MAXIMO:
                raise DiarioInvalido("diario_cheio")
            evento = Evento(ultimo + 1, tipo, instante, limpos)
            try:
                self.guarda.gravar(_nome_do_evento(protocolo, evento.seq), _serializar(evento))
            except JaExiste:
                self._conhecido.pop(protocolo, None)  # outra instância escreveu: o próximo relê o disco
                raise DiarioInvalido("concorrencia") from None
            except BaseException:
                self._conhecido.pop(protocolo, None)  # sem saber se gravou, o próximo relê o disco
                raise
            self._conhecido[protocolo] = (_aplicar(doc, protocolo, evento), evento.seq)
        return evento

    def eventos(self, protocolo: str) -> list[Evento]:
        """Os eventos do protocolo, lidos da guarda em ordem de `seq`. Sem eventos, lista vazia.

        Lê com a trava do protocolo: a listagem de uma pasta não é um instantâneo, e sem a trava uma leitura
        durante um acréscimo poderia ver o evento n+1 sem o n.
        """
        _conferir_protocolo(protocolo)
        with self._trava(protocolo):
            return self._ler_eventos(protocolo)

    def _ler_eventos(self, protocolo: str) -> list[Evento]:
        """Os eventos do protocolo, do disco. Chamado com a trava do protocolo."""
        prefixo = f"eventos/{protocolo}/"
        numerados = []
        for nome in self.guarda.listar(prefixo):
            final = nome[len(prefixo):]
            if _SEQ.fullmatch(final) is None:
                raise DiarioInvalido("nome_de_evento")
            numerados.append((int(final), nome))
        eventos = []
        for seq, nome in sorted(numerados):
            try:
                bruto = self.guarda.ler(nome)
            except ObjetoCorrompido as exc:
                raise DiarioInvalido("evento_corrompido") from exc
            except FileNotFoundError as exc:
                raise DiarioInvalido("evento_sumiu") from exc
            eventos.append(_evento_do_texto(bruto, seq))
        return eventos

    def protocolos(self) -> list[str]:
        """Os protocolos que têm diário, em ordem de nome (o UUID não diz a ordem de chegada)."""
        achados = set()
        for nome in self.guarda.listar("eventos/"):
            partes = nome.split("/")
            if len(partes) == 3 and protocolo_valido(partes[1]):
                achados.add(partes[1])
        return sorted(achados)

    # Apoio.

    def _trava(self, protocolo: str) -> threading.Lock:
        """A trava do protocolo nesta guarda: a mesma para toda instância de `Diario` sobre ela."""
        with _TRAVA_DO_REGISTRO:
            travas = _TRAVAS_POR_GUARDA.get(self.guarda)
            if travas is None:
                travas = _TRAVAS_POR_GUARDA[self.guarda] = {}
            trava = travas.get(protocolo)
            if trava is None:
                trava = travas[protocolo] = threading.Lock()
            return trava

    def _carregar(self, protocolo: str) -> tuple[Documento | None, int]:
        """O estado e o último seq do protocolo; na primeira vez, do disco. Chamado com a trava do protocolo."""
        conhecido = self._conhecido.get(protocolo)
        if conhecido is None:
            eventos = self._ler_eventos(protocolo)
            conhecido = (Documento.de_eventos(protocolo, eventos) if eventos else None, len(eventos))
            self._conhecido[protocolo] = conhecido
        return conhecido


# Conferências.

def _conferir_protocolo(protocolo: object) -> None:
    if not protocolo_valido(protocolo):
        raise ValueError("protocolo")


def _conferir_dados(tipo: object, dados: object) -> dict:
    """Os dados fechados do tipo, copiados num dicionário novo, ou `ValueError` sem o valor recusado."""
    if type(tipo) is not str or tipo not in DADOS_POR_TIPO:
        raise ValueError("tipo")
    if type(dados) is not dict:
        raise ValueError("dados")
    esperado = DADOS_POR_TIPO[tipo]
    if set(dados) != set(esperado):
        raise ValueError("chaves")
    for chave, tipos in esperado.items():
        valor = dados[chave]
        if type(valor) not in tipos or (valor is not None and not _FORMATOS[chave](valor)):
            raise ValueError("valor_" + chave)
    if tipo == "recebido" and (dados["sha256"] is None) != (dados["nome_original"] is None):
        raise ValueError("valor_sha256")  # o original guardado vem sempre com o seu resumo, e só ele
    return {chave: dados[chave] for chave in esperado}


def _texto_do_instante(quando: object) -> str:
    if not isinstance(quando, datetime) or quando.tzinfo is None or quando.utcoffset() is None:
        raise ValueError("quando")
    try:
        return quando.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except OverflowError:
        raise ValueError("quando") from None


def _quando_valido(texto: object) -> bool:
    """Só o formato que o `acrescentar` grava: assim o 3.10 e o 3.14 aceitam exatamente o mesmo."""
    if type(texto) is not str or _QUANDO.fullmatch(texto) is None:
        return False
    try:
        datetime.fromisoformat(texto)
    except ValueError:
        return False
    return True


def _conferir_evento(evento: object, posicao: int) -> None:
    if not isinstance(evento, Evento):
        raise DiarioInvalido("evento_invalido")
    if type(evento.seq) is not int or evento.seq != posicao:
        raise DiarioInvalido("sequencia")
    if not _quando_valido(evento.quando):
        raise DiarioInvalido("quando")
    try:
        _conferir_dados(evento.tipo, evento.dados)
    except ValueError:
        raise DiarioInvalido("dados") from None


def _conferir_ordem(doc: Documento | None, tipo: str, dados: dict) -> None:
    """Confere se `tipo` cabe depois do estado `doc` (ainda sem eventos, `None`). Não muda nada."""
    if doc is None:
        if tipo != "recebido":
            raise DiarioInvalido("primeiro_nao_e_recebido")
        return
    if doc.pronto or doc.recusa is not None:
        raise DiarioInvalido("depois_do_fim")
    aberto = doc.paginas is not None
    if tipo == "recebido":
        raise DiarioInvalido("recebido_repetido")
    if tipo == "recusado":
        # Contrato: recusado só a partir de recebido ou abrindo.
        if aberto:
            raise DiarioInvalido("recusa_depois_de_aberto")
    elif tipo in ("abrindo", "queda_da_caixa", "aberto"):
        if doc.nome_original is None:
            raise DiarioInvalido("sem_original")  # nada guardado para a caixa abrir: só cabe a recusa
        if aberto:
            raise DiarioInvalido("aberto_repetido" if tipo == "aberto" else "caixa_depois_de_aberto")
        if tipo == "abrindo" and doc.abrindo:
            raise DiarioInvalido("abrindo_repetido")
    elif tipo in ("pagina_enviada", "pagina_lida"):
        if not aberto:
            raise DiarioInvalido("pagina_antes_de_aberto")
        numero = dados["numero"]
        if not 1 <= numero <= doc.paginas:
            raise DiarioInvalido("pagina_fora_do_intervalo")
        if numero in doc.lidas:
            raise DiarioInvalido("pagina_lida_repetida" if tipo == "pagina_lida" else "pagina_enviada_depois_de_lida")
        if tipo == "pagina_enviada" and numero in doc.enviadas:
            raise DiarioInvalido("pagina_enviada_repetida")
    elif tipo == "documento_conferido":
        if not aberto or len(doc.lidas) != doc.paginas:
            raise DiarioInvalido("conferido_sem_todas_lidas")
        if doc.conferido:
            raise DiarioInvalido("conferido_repetido")
    elif tipo == "pronto":
        if not doc.conferido:
            raise DiarioInvalido("pronto_sem_conferido")  # o pronto sempre tem o cabeçalho conferido
    else:  # pragma: no cover - _conferir_dados já recusou
        raise DiarioInvalido("tipo")


def _aplicar(doc: Documento | None, protocolo: str, evento: Evento) -> Documento:
    """O estado depois do evento, que já passou por `_conferir_ordem`."""
    dados = evento.dados
    if evento.tipo == "recebido":
        return Documento(protocolo=protocolo, conta=dados["conta"], dia=dados["dia"], recebido_em=evento.quando,
                         nome_original=dados["nome_original"], sha256=dados["sha256"], abrindo=False, quedas=0,
                         paginas=None, versao_caixa=None, isolamento=None, enviadas=set(), lidas={},
                         conferido=False, pronto=False, recusa=None)
    assert doc is not None
    if evento.tipo == "abrindo":
        doc.abrindo = True
    elif evento.tipo == "queda_da_caixa":
        doc.quedas += 1
    elif evento.tipo == "aberto":
        doc.paginas, doc.versao_caixa, doc.isolamento = dados["paginas"], dados["versao_caixa"], dados["isolamento"]
    elif evento.tipo == "pagina_enviada":
        doc.enviadas.add(dados["numero"])
    elif evento.tipo == "pagina_lida":
        doc.lidas[dados["numero"]] = dados["estado"]
    elif evento.tipo == "documento_conferido":
        doc.conferido = True
    elif evento.tipo == "pronto":
        doc.pronto = True
    elif evento.tipo == "recusado":
        doc.recusa = dados["motivo"]
    return doc


# Formato em disco.

def _nome_do_evento(protocolo: str, seq: int) -> str:
    return f"eventos/{protocolo}/{seq:06d}"


def _serializar(evento: Evento) -> bytes:
    objeto = {"seq": evento.seq, "tipo": evento.tipo, "quando": evento.quando, "dados": evento.dados}
    return json.dumps(objeto, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("ascii")


def _evento_do_texto(bruto: bytes, seq: int) -> Evento:
    """O evento gravado em `seq`; tem de ter exatamente as quatro chaves e o mesmo seq do nome."""
    try:
        objeto = json.loads(bruto.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise DiarioInvalido("evento_invalido") from None
    if type(objeto) is not dict or set(objeto) != {"seq", "tipo", "quando", "dados"}:
        raise DiarioInvalido("evento_invalido")
    evento = Evento(objeto["seq"], objeto["tipo"], objeto["quando"], objeto["dados"])
    _conferir_evento(evento, seq)
    return evento
