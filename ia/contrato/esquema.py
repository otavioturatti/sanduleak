"""Contrato entre a aplicação e o módulo de ingestão (desenho da camada de IA, seção 8).

Constantes, formatos e validadores das respostas. Quem usa: o simulador que roda
no computador do Kristen, o módulo de verdade e os testes. Só biblioteca padrão.

Cada erro é "<caminho>: <mensagem>". O caminho é "(raiz)" para o próprio objeto;
chaves se juntam por ponto e índice de lista vira "[i]", como em
"exames[1].id: repetido". O validador junta todos os erros e levanta
ContratoInvalido uma vez só. As mensagens nunca repetem o valor recebido, para
nada do laudo (nome, data) ir parar num registro de erro.

Campo desconhecido é tolerado (8.2: a aplicação ignora o que não conhece).
"""
from __future__ import annotations

import datetime
import math
import re

# Seção 8.4.
ESTADOS_DOCUMENTO = ("recebido", "abrindo", "aguardando_leitura", "lendo", "pronto", "recusado")
ESTADOS_PAGINA = ("aguardando", "lendo", "pronta", "falhou")
SITUACOES = ("aceitar", "confirmar")
RECUSAS = (
    "grande_demais", "tipo_nao_aceito", "fora_da_lista_de_ficticios", "limite_diario",
    "senha_de_abertura", "paginas_demais", "pagina_grande_demais", "nao_abriu",
    "tempo_esgotado", "memoria_esgotada",
)
RECUSAS_ANTES_DA_CAIXA = ("grande_demais", "tipo_nao_aceito", "fora_da_lista_de_ficticios", "limite_diario")
MOTIVOS_ITEM = (
    "nome_nao_reconhecido", "nome_ambiguo", "valor_nao_numerico", "unidade_incompativel",
    "fora_da_faixa_plausivel", "titulo_de_secao_com_valor", "valor_sem_nome",
    "exame_sem_valor", "pagina_suspeita", "sem_unidade_para_converter", "valor_com_sinal",
)
MOTIVOS_DATA = (
    "sem_data_de_coleta", "data_invalida", "data_diferente_entre_paginas",
    "coleta_depois_da_liberacao", "coleta_longe_da_liberacao",
)

# Seção 8.2 e escolhas do plano do simulador.
CHAVES_DA_VERSAO = ("modulo", "leitura", "imagem_da_caixa", "isolamento", "modelo", "pedido", "regras", "catalogo")
ISOLAMENTO = "microvm"
LIMITE_DE_BYTES = 50 * 1024 * 1024  # 50 MB lido como 52.428.800 bytes
LIMITE_DE_PAGINAS = 100
COTA_DE_ENVIOS_POR_DIA = 50
COTA_DE_PAGINAS_POR_DIA = 300

CHAVES_DA_SAUDE = ("modulo", "caixa", "leitura", "modelo_carregado")
CASAS_DECIMAIS_MAXIMAS = 6
# A faixa plausível é ferramenta interna e nunca é devolvida pelo catálogo (8.4).
PREFIXOS_PROIBIDOS_NO_CATALOGO = ("faixa", "referenc")

# Consulta (GET /leituras/{protocolo}): seções 8.3 e 8.4 e a tabela "Campos por estado" do plano.
_ESTADOS_SEM_DOCUMENTO = ("recebido", "abrindo", "recusado")
_ESTADOS_COM_DOCUMENTO = ("aguardando_leitura", "lendo", "pronto")
_PAGINAS_POR_TERMINAR = ("aguardando", "lendo")
_VERSOES_DA_CAIXA = ("imagem_da_caixa", "isolamento")
_VERSOES_DA_LEITURA = ("leitura", "modelo", "pedido", "regras", "catalogo")
_CABECALHO_DO_DOCUMENTO = ("laboratorio", "paciente", "data_coleta", "data_liberacao")
_CHAVES_DO_IMPRESSO = ("exame", "valor", "unidade", "referencia")
_PREENCHIDOS_EM_ITEM_ACEITAR = ("exame_id", "valor", "valor_padrao", "unidade_padrao")
_TEXTOS_NAO_VAZIOS_EM_ITEM_ACEITAR = ("exame_id", "unidade_padrao")
# Com estes motivos não há data: a conferência das datas devolve o valor nulo (poc/testes/conferir_datas.py).
_MOTIVOS_DE_DATA_SEM_VALOR = ("sem_data_de_coleta", "data_invalida")

# Formatos. Sempre com re.fullmatch: com "$", uma quebra de linha no fim passaria.
_CODIGO = re.compile(r"[A-Za-z0-9_.+/=-]{32,256}")
_CONTA = re.compile(r"[A-Za-z0-9_-]{1,128}")
# UUID 4 em minúsculas, como sai de str(uuid.uuid4()).
_PROTOCOLO = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
# Data AAAA-MM-DD. O formato vem antes de date.fromisoformat porque, do Python 3.11
# em diante, ela aceita também "2026-W11-6" e "20260314".
_DATA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

RAIZ = "(raiz)"


def _casa(formato: re.Pattern, texto: object) -> bool:
    return isinstance(texto, str) and formato.fullmatch(texto) is not None


def codigo_valido(texto: str) -> bool:
    """Código de acesso: de 32 a 256 caracteres em [A-Za-z0-9_.+/=-]."""
    return _casa(_CODIGO, texto)


def conta_valida(texto: str) -> bool:
    """Chave opaca da conta, do cabeçalho Conta: de 1 a 128 caracteres em [A-Za-z0-9_-]."""
    return _casa(_CONTA, texto)


def protocolo_valido(texto: str) -> bool:
    """Protocolo: UUID 4 em minúsculas (8-4-4-4-12)."""
    return _casa(_PROTOCOLO, texto)


class ContratoInvalido(ValueError):
    """Resposta fora do contrato. `erros` traz todos os problemas achados, cada um "<caminho>: <mensagem>"."""

    def __init__(self, erros: list[str]):
        self.erros = list(erros)
        super().__init__("; ".join(self.erros))


# Tipos. Em Python, True é int: booleano nunca passa por número nem por inteiro.
def _e_inteiro(valor: object) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _caminho(base: str, chave: object) -> str:
    if isinstance(chave, int) and not isinstance(chave, bool):
        return f"{base}[{chave}]"
    return str(chave) if base == RAIZ else f"{base}.{chave}"


def _objeto_na_raiz(obj: object) -> None:
    if not isinstance(obj, dict):
        raise ContratoInvalido([f"{RAIZ}: não é objeto"])


def _levantar_se_houver(erros: list[str]) -> None:
    if erros:
        raise ContratoInvalido(erros)


def _texto(obj: dict, chave: str, base: str, erros: list[str], *, nao_vazio: bool = False) -> bool:
    """Confere que obj[chave] existe e é texto. Devolve se passou, para quem confere mais coisa depois."""
    onde = _caminho(base, chave)
    if chave not in obj:
        erros.append(f"{onde}: ausente")
    elif not isinstance(obj[chave], str):
        erros.append(f"{onde}: não é texto")
    elif nao_vazio and not obj[chave]:
        erros.append(f"{onde}: vazio")
    else:
        return True
    return False


def validar_versao(obj: object) -> None:
    """Resposta de GET /versao."""
    _objeto_na_raiz(obj)
    erros: list[str] = []
    for chave in CHAVES_DA_VERSAO:
        if _texto(obj, chave, RAIZ, erros, nao_vazio=True) and chave == "isolamento" and obj[chave] != ISOLAMENTO:
            erros.append(f"isolamento: diferente de {ISOLAMENTO}")
    if "servidor_do_modelo" in obj and not isinstance(obj["servidor_do_modelo"], str):
        erros.append("servidor_do_modelo: não é texto")
    _levantar_se_houver(erros)


def _sem_faixa(valor: object, base: str, erros: list[str]) -> None:
    """Nenhuma chave, em qualquer profundidade, começando com faixa ou referenc."""
    if isinstance(valor, dict):
        for chave, dentro in valor.items():
            onde = _caminho(base, chave)
            if isinstance(chave, str) and chave.lower().startswith(PREFIXOS_PROIBIDOS_NO_CATALOGO):
                erros.append(f"{onde}: proibido no catálogo (a faixa nunca é devolvida)")
            elif not (base == RAIZ and chave == "grupos"):  # as chaves de grupos são identificadores, não campos
                _sem_faixa(dentro, onde, erros)
    elif isinstance(valor, list):
        for indice, dentro in enumerate(valor):
            _sem_faixa(dentro, _caminho(base, indice), erros)


def _validar_exame(exame: object, base: str, grupos: dict | None, vistos: set[str], erros: list[str]) -> None:
    if not isinstance(exame, dict):
        erros.append(f"{base}: não é objeto")
        return
    if _texto(exame, "id", base, erros, nao_vazio=True):
        if exame["id"] in vistos:
            erros.append(f"{_caminho(base, 'id')}: repetido")
        vistos.add(exame["id"])
    _texto(exame, "nome", base, erros)
    _texto(exame, "unidade_padrao", base, erros)
    if _texto(exame, "grupo", base, erros) and grupos is not None and exame["grupo"] not in grupos:
        erros.append(f"{_caminho(base, 'grupo')}: não está em grupos")
    onde = _caminho(base, "casas_decimais")
    if "casas_decimais" not in exame:
        erros.append(f"{onde}: ausente")
    elif not _e_inteiro(exame["casas_decimais"]):
        erros.append(f"{onde}: não é inteiro")
    elif not 0 <= exame["casas_decimais"] <= CASAS_DECIMAIS_MAXIMAS:
        erros.append(f"{onde}: fora de 0 a {CASAS_DECIMAIS_MAXIMAS}")


def validar_catalogo(obj: object) -> None:
    """Resposta de GET /catalogo. Mesmo formato do /catalogo do serviço de leitura."""
    _objeto_na_raiz(obj)
    erros: list[str] = []
    _texto(obj, "versao", RAIZ, erros)

    grupos = None
    if "grupos" not in obj:
        erros.append("grupos: ausente")
    elif not isinstance(obj["grupos"], dict):
        erros.append("grupos: não é objeto")
    else:
        grupos = obj["grupos"]
        for chave, rotulo in grupos.items():
            if not isinstance(chave, str):
                erros.append("grupos: identificador que não é texto")
            elif not isinstance(rotulo, str):
                erros.append(f"{_caminho('grupos', chave)}: não é texto")

    if "exames" not in obj:
        erros.append("exames: ausente")
    elif not isinstance(obj["exames"], list):
        erros.append("exames: não é lista")
    elif not obj["exames"]:
        erros.append("exames: lista vazia")
    else:
        vistos: set[str] = set()
        for indice, exame in enumerate(obj["exames"]):
            _validar_exame(exame, _caminho("exames", indice), grupos, vistos, erros)

    _sem_faixa(obj, RAIZ, erros)
    _levantar_se_houver(erros)


def validar_saude(obj: object) -> None:
    """Resposta de GET /saude: quatro booleanos; leitura falsa obriga modelo_carregado falso."""
    _objeto_na_raiz(obj)
    erros: list[str] = []
    for chave in CHAVES_DA_SAUDE:
        if chave not in obj:
            erros.append(f"{chave}: ausente")
        elif not isinstance(obj[chave], bool):
            erros.append(f"{chave}: não é booleano")
    if obj.get("leitura") is False and obj.get("modelo_carregado") is True:
        erros.append("modelo_carregado: verdadeiro com a leitura fora do ar")
    _levantar_se_houver(erros)


# Consulta: GET /leituras/{protocolo}.

def _e_numero(valor: object) -> bool:
    """Número de verdade: nem booleano, nem NaN, nem infinito (o JSON não os representa)."""
    if isinstance(valor, bool):
        return False
    if isinstance(valor, int):
        return True
    return isinstance(valor, float) and math.isfinite(valor)


def _e_data(valor: object) -> bool:
    """Texto AAAA-MM-DD de 10 caracteres que é uma data que existe."""
    if not _casa(_DATA, valor):
        return False
    try:
        datetime.date.fromisoformat(valor)
    except ValueError:
        return False
    return True


def _texto_ou_nulo(obj: dict, chave: str, base: str, erros: list[str]) -> None:
    onde = _caminho(base, chave)
    if chave not in obj:
        erros.append(f"{onde}: ausente")
    elif obj[chave] is not None and not isinstance(obj[chave], str):
        erros.append(f"{onde}: não é texto nem nulo")


def _numero_ou_nulo(obj: dict, chave: str, base: str, erros: list[str]) -> None:
    onde = _caminho(base, chave)
    if chave not in obj:
        erros.append(f"{onde}: ausente")
    elif obj[chave] is not None and not _e_numero(obj[chave]):
        erros.append(f"{onde}: não é número nem nulo")


def _situacao(obj: dict, base: str, erros: list[str]) -> str | None:
    """Devolve a situação, se for uma das da seção 8.4; senão anota o erro e devolve None."""
    onde = _caminho(base, "situacao")
    if "situacao" not in obj:
        erros.append(f"{onde}: ausente")
    elif obj["situacao"] not in SITUACOES:
        erros.append(f"{onde}: fora da lista")
    else:
        return obj["situacao"]
    return None


def _motivos(obj: dict, base: str, permitidos: tuple[str, ...], erros: list[str]) -> list | None:
    """Confere a lista de motivos (dentro de `permitidos`, sem repetir). Devolve a lista, se for lista."""
    onde = _caminho(base, "motivos")
    if "motivos" not in obj:
        erros.append(f"{onde}: ausente")
        return None
    motivos = obj["motivos"]
    if not isinstance(motivos, list):
        erros.append(f"{onde}: não é lista")
        return None
    vistos: list = []
    for indice, motivo in enumerate(motivos):
        if motivo not in permitidos:
            erros.append(f"{_caminho(onde, indice)}: fora da lista")
        elif motivo in vistos:
            erros.append(f"{_caminho(onde, indice)}: repetido")
        else:
            vistos.append(motivo)
    return motivos


def _validar_versoes_da_consulta(obj: dict, estado: str | None, erros: list[str]) -> None:
    """modulo sempre; da caixa a partir de aguardando_leitura e na recusa depois da abertura; da leitura em lendo e pronto.

    Recusa depois da abertura é a que não está em RECUSAS_ANTES_DA_CAIXA, como a do
    exemplo da seção 8.3. Chave conhecida que não é exigida no estado, se vier, é
    conferida do mesmo jeito.
    """
    if "versoes" not in obj:
        erros.append("versoes: ausente")
        return
    versoes = obj["versoes"]
    if not isinstance(versoes, dict):
        erros.append("versoes: não é objeto")
        return
    recusa = obj.get("recusa")
    recusa_depois_da_abertura = estado == "recusado" and recusa in RECUSAS and recusa not in RECUSAS_ANTES_DA_CAIXA
    exigidas = ["modulo"]
    if estado in _ESTADOS_COM_DOCUMENTO or recusa_depois_da_abertura:
        exigidas += _VERSOES_DA_CAIXA
    if estado in ("lendo", "pronto"):
        exigidas += _VERSOES_DA_LEITURA
    for chave in CHAVES_DA_VERSAO:
        if chave not in exigidas and chave not in versoes:
            continue
        if _texto(versoes, chave, "versoes", erros, nao_vazio=True) and chave == "isolamento" and versoes[chave] != ISOLAMENTO:
            erros.append(f"versoes.isolamento: diferente de {ISOLAMENTO}")
    if "servidor_do_modelo" in versoes and not isinstance(versoes["servidor_do_modelo"], str):
        erros.append("versoes.servidor_do_modelo: não é texto")


def _validar_data_coleta(data_coleta: object, base: str, erros: list[str]) -> None:
    """Objeto com valor (data ou nulo), situacao e motivos da data (8.4).

    aceitar exige valor e motivos vazio; confirmar exige motivos. Com
    sem_data_de_coleta ou data_invalida nos motivos, o valor é nulo.
    """
    if not isinstance(data_coleta, dict):
        erros.append(f"{base}: não é objeto")
        return
    onde = _caminho(base, "valor")
    if "valor" not in data_coleta:
        erros.append(f"{onde}: ausente")
    elif data_coleta["valor"] is not None and not _e_data(data_coleta["valor"]):
        erros.append(f"{onde}: não é data AAAA-MM-DD nem nulo")
    situacao = _situacao(data_coleta, base, erros)
    motivos = _motivos(data_coleta, base, MOTIVOS_DATA, erros)
    if motivos and data_coleta.get("valor") is not None:
        sem_valor = [motivo for motivo in motivos if motivo in _MOTIVOS_DE_DATA_SEM_VALOR]
        if sem_valor:
            erros.append(f"{onde}: preenchido com o motivo {sem_valor[0]}")
    if situacao == "aceitar":
        if "valor" in data_coleta and data_coleta["valor"] is None:
            erros.append(f"{onde}: nulo em data aceitar")
        if motivos:
            erros.append(f"{_caminho(base, 'motivos')}: não vazio em data aceitar")
    elif situacao == "confirmar" and motivos == []:
        erros.append(f"{_caminho(base, 'motivos')}: vazio em data confirmar")


def _validar_documento(obj: dict, estado: str, protocolo: str | None, erros: list[str]) -> int | None:
    """Confere o documento e devolve documento.paginas, se estiver certo, para conferir com a lista de páginas.

    Cabeçalho (R13): nada em aguardando_leitura; em lendo, data_coleta proibida e os
    outros três opcionais, porque a conferência das datas cruza todas as páginas;
    em pronto, os quatro obrigatórios (valores podem ser nulos; data_coleta é sempre objeto).
    """
    if "documento" not in obj:
        erros.append("documento: ausente")
        return None
    documento = obj["documento"]
    if not isinstance(documento, dict):
        erros.append("documento: não é objeto")
        return None

    paginas = None
    if "paginas" not in documento:
        erros.append("documento.paginas: ausente")
    elif not _e_inteiro(documento["paginas"]):
        erros.append("documento.paginas: não é inteiro")
    elif not 1 <= documento["paginas"] <= LIMITE_DE_PAGINAS:
        erros.append(f"documento.paginas: fora de 1 a {LIMITE_DE_PAGINAS}")
    else:
        paginas = documento["paginas"]

    if (_texto(documento, "copia_limpa", "documento", erros) and protocolo is not None
            and documento["copia_limpa"] != f"/leituras/{protocolo}/copia-limpa.pdf"):
        erros.append("documento.copia_limpa: não é o caminho da cópia limpa deste protocolo")

    for chave in _CABECALHO_DO_DOCUMENTO:
        onde = _caminho("documento", chave)
        if estado == "aguardando_leitura":
            if chave in documento:
                erros.append(f"{onde}: proibido em aguardando_leitura (nada foi lido)")
            continue
        if estado == "lendo" and chave == "data_coleta":
            if chave in documento:
                erros.append(f"{onde}: proibido em lendo (a data da coleta só fecha com todas as páginas terminadas)")
            continue
        if chave not in documento:
            if estado == "pronto":
                erros.append(f"{onde}: ausente")
            continue
        valor = documento[chave]
        if chave == "data_coleta":
            _validar_data_coleta(valor, onde, erros)
        elif chave == "data_liberacao":
            if valor is not None and not _e_data(valor):
                erros.append(f"{onde}: não é data AAAA-MM-DD nem nulo")
        elif valor is not None and not isinstance(valor, str):
            erros.append(f"{onde}: não é texto nem nulo")
    return paginas


def _validar_item(item: object, base: str, erros: list[str]) -> int | None:
    """Confere um item de página pronta. Devolve a ordem, se for válida, para conferir a sequência."""
    if not isinstance(item, dict):
        erros.append(f"{base}: não é objeto")
        return None

    ordem = None
    onde = _caminho(base, "ordem")
    if "ordem" not in item:
        erros.append(f"{onde}: ausente")
    elif not _e_inteiro(item["ordem"]):
        erros.append(f"{onde}: não é inteiro")
    elif item["ordem"] < 1:
        erros.append(f"{onde}: menor que 1")
    else:
        ordem = item["ordem"]

    onde = _caminho(base, "impresso")
    if "impresso" not in item:
        erros.append(f"{onde}: ausente")
    elif not isinstance(item["impresso"], dict):
        erros.append(f"{onde}: não é objeto")
    else:
        for chave in _CHAVES_DO_IMPRESSO:
            _texto_ou_nulo(item["impresso"], chave, onde, erros)

    for chave in ("exame_id", "unidade", "unidade_padrao"):
        _texto_ou_nulo(item, chave, base, erros)
    for chave in ("valor", "valor_padrao"):
        _numero_ou_nulo(item, chave, base, erros)
    if "valor_padrao" in item and "unidade_padrao" in item:
        valor_padrao, unidade_padrao = item["valor_padrao"], item["unidade_padrao"]
        tipos_certos = (valor_padrao is None or _e_numero(valor_padrao)) and (unidade_padrao is None or isinstance(unidade_padrao, str))
        if tipos_certos and (valor_padrao is None) != (unidade_padrao is None):
            erros.append(f"{base}: valor_padrao e unidade_padrao vêm os dois preenchidos ou os dois nulos")

    situacao = _situacao(item, base, erros)
    motivos = _motivos(item, base, MOTIVOS_ITEM, erros)

    onde = _caminho(base, "ajustes")
    if "ajustes" not in item:
        erros.append(f"{onde}: ausente")
    elif not isinstance(item["ajustes"], list):
        erros.append(f"{onde}: não é lista")
    else:
        for indice, ajuste in enumerate(item["ajustes"]):
            if not isinstance(ajuste, str):
                erros.append(f"{_caminho(onde, indice)}: não é texto")

    if situacao == "aceitar":
        for chave in _PREENCHIDOS_EM_ITEM_ACEITAR:
            if chave in item and item[chave] is None:
                erros.append(f"{_caminho(base, chave)}: nulo em item aceitar")
            elif chave in _TEXTOS_NAO_VAZIOS_EM_ITEM_ACEITAR and item.get(chave) == "":
                erros.append(f"{_caminho(base, chave)}: vazio em item aceitar")
        if motivos:
            erros.append(f"{_caminho(base, 'motivos')}: não vazio em item aceitar")
    elif situacao == "confirmar" and motivos == []:
        erros.append(f"{_caminho(base, 'motivos')}: vazio em item confirmar")
    return ordem


def _validar_pagina(pagina: object, indice: int, protocolo: str | None, erros: list[str]) -> str | None:
    """Confere uma página. Devolve o estado dela, se for válido, para cruzar com o do documento."""
    base = _caminho("paginas", indice)
    if not isinstance(pagina, dict):
        erros.append(f"{base}: não é objeto")
        return None
    numero = indice + 1

    onde = _caminho(base, "numero")
    if "numero" not in pagina:
        erros.append(f"{onde}: ausente")
    elif not _e_inteiro(pagina["numero"]):
        erros.append(f"{onde}: não é inteiro")
    elif pagina["numero"] != numero:
        erros.append(f"{onde}: fora de sequência (esperado {numero})")

    estado = None
    onde = _caminho(base, "estado")
    if "estado" not in pagina:
        erros.append(f"{onde}: ausente")
    elif pagina["estado"] not in ESTADOS_PAGINA:
        erros.append(f"{onde}: fora da lista")
    else:
        estado = pagina["estado"]

    if (_texto(pagina, "imagem", base, erros) and protocolo is not None
            and pagina["imagem"] != f"/leituras/{protocolo}/paginas/{numero}.png"):
        erros.append(f"{_caminho(base, 'imagem')}: não é o caminho da imagem desta página")

    onde = _caminho(base, "endireitada")
    if "endireitada" not in pagina:
        erros.append(f"{onde}: ausente")
    elif not isinstance(pagina["endireitada"], bool):
        erros.append(f"{onde}: não é booleano")

    onde = _caminho(base, "itens")
    if "itens" not in pagina:
        erros.append(f"{onde}: ausente")
    elif not isinstance(pagina["itens"], list):
        erros.append(f"{onde}: não é lista")
    elif estado is not None and estado != "pronta":
        if pagina["itens"]:  # 8.3: a situação só fecha quando a página termina
            erros.append(f"{onde}: não vazio em página {estado} (itens só em página pronta)")
    else:
        anterior = None
        for posicao, item in enumerate(pagina["itens"]):
            ordem = _validar_item(item, _caminho(onde, posicao), erros)
            if ordem is None:
                continue
            if anterior is not None and ordem <= anterior:
                erros.append(f"{_caminho(_caminho(onde, posicao), 'ordem')}: não é crescente")
            anterior = ordem
    return estado


def _quantas_paginas(n: int) -> str:
    return "1 página" if n == 1 else f"{n} páginas"


def _validar_paginas(obj: dict, estado: str, n_documento: int | None, protocolo: str | None, erros: list[str]) -> None:
    """Confere a lista de páginas e cruza o estado de cada uma com o do documento.

    aguardando_leitura: todas aguardando. pronto: todas terminadas (pronta ou falhou).
    lendo: qualquer combinação. R25: depois da última página lida, a conferência das
    datas do documento ainda roda, e nessa janela o documento segue lendo com todas
    as páginas terminadas (e sem data_coleta, pela R13).
    """
    if "paginas" not in obj:
        erros.append("paginas: ausente")
        return
    paginas = obj["paginas"]
    if not isinstance(paginas, list):
        erros.append("paginas: não é lista")
        return
    if n_documento is not None and len(paginas) != n_documento:
        erros.append(f"paginas: há {_quantas_paginas(len(paginas))} e documento.paginas diz {n_documento}")
    elif not paginas:
        erros.append("paginas: lista vazia")

    estados = [_validar_pagina(pagina, indice, protocolo, erros) for indice, pagina in enumerate(paginas)]
    if not estados or None in estados:
        return  # sem o estado de todas as páginas, não dá para cruzar com o do documento
    if estado == "aguardando_leitura" and any(e != "aguardando" for e in estados):
        erros.append("estado: aguardando_leitura com página fora de aguardando")
    elif estado == "pronto" and any(e in _PAGINAS_POR_TERMINAR for e in estados):
        erros.append("estado: pronto com página por terminar")


def validar_consulta(obj: object) -> None:
    """Resposta de GET /leituras/{protocolo} (8.3 e 8.4, e a tabela "Campos por estado" do plano).

    recebido e abrindo: sem documento e sem páginas. recusado: com recusa, sem
    documento e sem páginas. aguardando_leitura, lendo e pronto: com os dois. Itens
    só em página pronta. documento.data_coleta só em pronto (R13).
    """
    _objeto_na_raiz(obj)
    erros: list[str] = []

    protocolo = None
    if "protocolo" not in obj:
        erros.append("protocolo: ausente")
    elif not protocolo_valido(obj["protocolo"]):
        erros.append("protocolo: não é UUID 4 em minúsculas")
    else:
        protocolo = obj["protocolo"]

    estado = None
    if "estado" not in obj:
        erros.append("estado: ausente")
    elif obj["estado"] not in ESTADOS_DOCUMENTO:
        erros.append("estado: fora da lista")
    else:
        estado = obj["estado"]

    _validar_versoes_da_consulta(obj, estado, erros)

    if estado == "recusado":
        if "recusa" not in obj:
            erros.append("recusa: ausente")
        elif obj["recusa"] not in RECUSAS:
            erros.append("recusa: fora da lista")
    elif estado is not None and "recusa" in obj:
        erros.append(f"recusa: proibida em documento {estado}")

    if estado in _ESTADOS_SEM_DOCUMENTO:
        for chave in ("documento", "paginas"):
            if chave in obj:
                erros.append(f"{chave}: proibido em documento {estado}")
    elif estado in _ESTADOS_COM_DOCUMENTO:
        n_documento = _validar_documento(obj, estado, protocolo, erros)
        _validar_paginas(obj, estado, n_documento, protocolo, erros)

    _levantar_se_houver(erros)


def conferir_contra_catalogo(consulta: dict, catalogo: dict) -> list[str]:
    """Confere a consulta contra um catálogo já validado por validar_catalogo.

    Devolve os erros no mesmo formato de ContratoInvalido; lista vazia quer dizer de
    acordo. versoes.catalogo, se vier, é a versão do catálogo; todo exame_id não nulo
    existe no catálogo; toda unidade_padrao não nula é a unidade padrão daquele exame
    (e por isso exige exame_id). Não quebra com consulta torta: só pula o que não entende.
    """
    if not isinstance(consulta, dict):
        return [f"{RAIZ}: não é objeto"]
    erros: list[str] = []
    exames = {e["id"]: e for e in catalogo["exames"] if isinstance(e, dict) and isinstance(e.get("id"), str)}

    versoes = consulta.get("versoes")
    if isinstance(versoes, dict) and "catalogo" in versoes and versoes["catalogo"] != catalogo["versao"]:
        erros.append("versoes.catalogo: diferente da versão do catálogo")

    paginas = consulta.get("paginas")
    for indice, pagina in enumerate(paginas if isinstance(paginas, list) else []):
        itens = pagina.get("itens") if isinstance(pagina, dict) else None
        for posicao, item in enumerate(itens if isinstance(itens, list) else []):
            if not isinstance(item, dict):
                continue
            base = _caminho(_caminho(_caminho("paginas", indice), "itens"), posicao)
            exame_id, unidade_padrao = item.get("exame_id"), item.get("unidade_padrao")
            exame = exames.get(exame_id) if isinstance(exame_id, str) else None
            if exame_id is not None and exame is None:
                erros.append(f"{base}.exame_id: não está no catálogo")
            if unidade_padrao is None:
                continue
            if exame_id is None:
                erros.append(f"{base}.unidade_padrao: preenchida sem exame_id")
            elif exame is not None and unidade_padrao != exame.get("unidade_padrao"):
                erros.append(f"{base}.unidade_padrao: diferente da unidade padrão do exame no catálogo")
    return erros
