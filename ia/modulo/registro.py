"""Registros do módulo: uma linha JSON por evento na saída de erros.

Só passa o que está na lista branca: protocolo, tempos, contagens, estados e motivos de
vocabulário fechado. Chave fora da lista, ou valor fora do tipo ou do vocabulário, some sem
aviso. Nunca nome de paciente, valor de exame, texto lido, nome de arquivo, chave de conta,
código ou chave. Só biblioteca padrão e ia.contrato.esquema.
"""
from __future__ import annotations

import json
import math
import re
import sys
import threading
from collections.abc import Callable, Mapping

from ia.contrato.esquema import ESTADOS_DOCUMENTO, ESTADOS_PAGINA, RECUSAS, protocolo_valido

# Os tipos do diário de cada envio (estado.TIPOS), registrados quando são gravados.
_DO_DIARIO = ("recebido", "abrindo", "queda_da_caixa", "aberto", "pagina_enviada", "pagina_lida",
              "documento_conferido", "pronto", "recusado")

# O que o comandante e o serviço registram fora do diário. Entre parênteses, as chaves esperadas.
_DA_OPERACAO = (
    "partida",               # o módulo subiu
    "parada",                # o despachante parou
    "retomada",              # fim do retomar ao subir (contagens)
    "sobra_apagada",         # o retomar apagou de novo o que uma recusa deixou pela metade (protocolo)
    "caixa_indisponivel",    # a caixa não atendeu (motivo, tentativa)
    "leitura_indisponivel",  # a leitura não atendeu, está ocupada ou sem modelo (motivo)
    "leitura_falhou",        # uma tentativa de ler uma página não deu certo (motivo, campo, pagina, tentativa)
    "conferencia_falhou",    # uma tentativa de conferir o documento não deu certo (motivo, campo, tentativa)
    "saude_da_caixa",        # mudou o que se sabe da caixa (disponivel)
    "saude_da_leitura",      # mudou o que se sabe da leitura (disponivel)
    "versao_da_caixa",       # versão nova da caixa guardada
    "versao_da_leitura",     # versão nova da leitura guardada
    "catalogo_novo",         # catálogo novo guardado
    "catalogo_recusado",     # catálogo da leitura fora do contrato (motivo, campo)
    "chamada",               # uma chamada HTTP atendida (rota, status, ms, bytes)
    "erro_interno",          # o que não devia acontecer, como a consulta fora do contrato (motivo, campo)
)

EVENTOS: frozenset[str] = frozenset(_DO_DIARIO + _DA_OPERACAO)

MOTIVOS_INTERNOS: frozenset[str] = frozenset({
    "caixa_desligada", "caixa_cheia", "codigo_recusado_pela_caixa", "queda_da_caixa", "isolamento_inesperado",
    "cabecalho_da_caixa_invalido", "quadros_nao_conferem", "leitura_desligada", "modelo_fora_do_ar",
    "leitura_ocupada", "codigo_recusado_pela_leitura", "quadro_recusado_pela_leitura", "resposta_fora_do_esquema",
    "falha_de_transporte", "consulta_fora_do_contrato", "catalogo_fora_do_contrato",
    # Tarefa 9. Erros do próprio módulo, não do serviço (clientes.ErroDoModulo.motivo).
    "conexao_local", "pedido_invalido",
    # A lista de fictícios não pôde ser lida (a porta recusa com fora_da_lista_de_ficticios).
    "lista_de_ficticios",
    # Motivos internos do comandante: quadro fora do formato vindo da caixa; soma dos PNG acima do
    # teto antes da cópia limpa; falha da guarda (disco); diário ilegível; qualquer outra exceção.
    "quadro_invalido", "imagens_grandes_demais", "guarda_falhou", "diario_invalido", "erro_inesperado",
})

# As sete chamadas do contrato (seção 8.2), escritas como na tabela; qualquer outra é ROTA_OUTRA.
ROTAS = ("POST /leituras", "GET /leituras/{protocolo}", "GET /leituras/{protocolo}/paginas/{n}.png",
         "GET /leituras/{protocolo}/copia-limpa.pdf", "GET /catalogo", "GET /versao", "GET /saude")
ROTA_OUTRA = "outra"

# O campo é o caminho de uma recusa do esquema fechado da leitura (ForaDoEsquema.campo,
# esquema_leitura.py): segmentos separados por ".", cada um um nome desta lista seguido de
# zero ou mais índices "[n]", com no máximo 64 caracteres no total. Conferir só a forma não
# basta: um nome em minúsculas fora daqui pode ser texto lido, e some da linha.
_NOMES_DO_CAMPO = frozenset({
    # Página lida (CHAVES_DA_PAGINA).
    "estado", "cabecalho", "endireitada", "itens", "descartados", "tempos", "versoes",
    # Cabeçalho da página e documento conferido.
    "laboratorio", "paciente", "data_coleta", "data_liberacao",
    # Item e descartado (CHAVES_DO_ITEM) e data de coleta conferida.
    "ordem", "impresso", "exame_id", "valor", "unidade", "valor_padrao", "unidade_padrao", "situacao",
    "motivos", "ajustes",
    # Tempos (CHAVES_DE_TEMPOS).
    "total_s", "preparo_s", "espera_s", "modelo_s", "primeiro_token_s", "conferencia_s", "tokens_entrada",
    "tokens_saida", "raciocinio_caracteres", "imagem_largura", "imagem_altura", "imagem_bytes",
    # Versões (CHAVES_DE_VERSOES).
    "leitura", "modelo", "servidor_do_modelo", "pedido", "regras", "catalogo", "endireitar",
    # Tarefa 10: os caminhos dos validadores do contrato (ia/contrato/esquema.py) na consulta, no catálogo,
    # na versão e na saúde, para a consulta fora do contrato registrar onde quebrou. As chaves de `grupos`
    # são identificadores do catálogo, não campos: ficam fora, e a linha sai sem o campo.
    "protocolo", "recusa", "documento", "paginas", "copia_limpa", "numero", "imagem", "modulo", "imagem_da_caixa",
    "isolamento", "exames", "grupos", "id", "nome", "grupo", "casas_decimais", "versao", "caixa", "modelo_carregado",
})
_SEGMENTO = re.compile(r"([a-z_]+)(?:\[(?:0|[1-9][0-9]{0,5})\])*")
_CAMPO_MAX = 64
# O campo da recusa na raiz do objeto, no esquema fechado da leitura e no contrato. Só ele, exato, tem parênteses.
_CAMPO_DA_RAIZ = "(raiz)"
_INTEIROS = ("pagina", "paginas", "bytes", "tentativa", "itens", "aceitar", "confirmar", "descartados", "quedas",
             "pendentes", "apagados")  # os dois últimos: contagens da retomada (Tarefa 9)

_FORA = object()  # marca de valor recusado


def _texto_em(vocabulario: frozenset[str]) -> Callable[[object], object]:
    # Só str de verdade: uma subclasse poderia fingir igualdade com uma palavra do vocabulário.
    return lambda v: v if type(v) is str and v in vocabulario else _FORA


def _campo(v: object) -> object:
    if type(v) is not str or not 1 <= len(v) <= _CAMPO_MAX:
        return _FORA
    if v == _CAMPO_DA_RAIZ:
        return v
    for segmento in v.split("."):
        casou = _SEGMENTO.fullmatch(segmento)
        if casou is None or casou.group(1) not in _NOMES_DO_CAMPO:
            return _FORA
    return v


def _protocolo(v: object) -> object:
    return v if type(v) is str and protocolo_valido(v) else _FORA


_MAIOR_INTEIRO = 2**63 - 1  # teto: inteiro enorme faria o json.dumps levantar exceção


def _e_inteiro(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)  # em Python, True é int


def _contagem(v: object) -> object:
    return int(v) if _e_inteiro(v) and 0 <= v <= _MAIOR_INTEIRO else _FORA


def _status(v: object) -> object:
    return int(v) if _e_inteiro(v) and 100 <= v <= 599 else _FORA


def _ms(v: object) -> object:
    if _e_inteiro(v):
        return int(v) if 0 <= v <= _MAIOR_INTEIRO else _FORA
    if isinstance(v, float) and math.isfinite(v) and v >= 0:
        return float(v)
    return _FORA


def _booleano(v: object) -> object:
    return v if isinstance(v, bool) else _FORA


# Na ordem em que as chaves saem na linha.
_LISTA_BRANCA: dict[str, Callable[[object], object]] = {
    "evento": _texto_em(EVENTOS),
    "protocolo": _protocolo,
    "rota": _texto_em(frozenset(ROTAS + (ROTA_OUTRA,))),
    "status": _status,
    "estado": _texto_em(frozenset(ESTADOS_DOCUMENTO + ESTADOS_PAGINA)),
    "recusa": _texto_em(frozenset(RECUSAS)),
    "motivo": _texto_em(MOTIVOS_INTERNOS),
    "campo": _campo,
    **{nome: _contagem for nome in _INTEIROS},
    "ms": _ms,
    "disponivel": _booleano,
}

_TRAVA = threading.Lock()


def linha(evento: Mapping[str, object]) -> str:
    """O evento em uma linha JSON, só com as chaves e os valores da lista branca. Nunca levanta exceção."""
    limpo: dict[str, object] = {}
    if isinstance(evento, Mapping):
        for chave, conferir in _LISTA_BRANCA.items():
            if chave in evento:
                valor = conferir(evento[chave])
                if valor is not _FORA:
                    limpo[chave] = valor
    return json.dumps(limpo, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def emitir(evento: Mapping[str, object]) -> None:
    """Escreve a linha do evento na saída de erros, de uma vez, sob trava, e descarrega."""
    texto = linha(evento) + "\n"
    with _TRAVA:
        try:
            saida = sys.stderr
            saida.write(texto)
            saida.flush()
        except (AttributeError, OSError, ValueError):
            pass  # saída de erros fechada ou ausente: um registro que não sai não derruba o módulo
