"""Formatação como um laboratório brasileiro imprimiria: números, datas, idade e faixa de referência."""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .catalogo import para_unidade


def arredondar(valor: float, casas: int) -> float:
    quantum = Decimal(1).scaleb(-casas)
    return float(Decimal(repr(valor)).quantize(quantum, rounding=ROUND_HALF_UP))


def formatar_numero(valor: float, casas: int, separador_milhar: str = ".", separador_decimal: str = ",") -> str:
    """Formata no padrão brasileiro: 250.000 ou 5,2 (separadores definidos pelo laboratório)."""
    quantum = Decimal(1).scaleb(-casas)
    d = Decimal(repr(valor)).quantize(quantum, rounding=ROUND_HALF_UP)
    sinal = "-" if d < 0 else ""
    texto = f"{abs(d):.{casas}f}"
    inteiro, _, fracao = texto.partition(".")
    if separador_milhar:
        grupos = []
        while len(inteiro) > 3:
            grupos.insert(0, inteiro[-3:])
            inteiro = inteiro[:-3]
        grupos.insert(0, inteiro)
        inteiro = separador_milhar.join(grupos)
    return sinal + inteiro + (separador_decimal + fracao if fracao else "")


def ler_numero(texto: str, separador_milhar: str = ".", separador_decimal: str = ",") -> float:
    """Inverso de formatar_numero."""
    t = texto.strip()
    if separador_milhar:
        t = t.replace(separador_milhar, "")
    return float(t.replace(separador_decimal, "."))


def formatar_data(d: date | None, formato: str = "%d/%m/%Y") -> str | None:
    return None if d is None else d.strftime(formato)


def idade_em_anos(nascimento: date, referencia: date) -> int:
    anos = referencia.year - nascimento.year
    if (referencia.month, referencia.day) < (nascimento.month, nascimento.day):
        anos -= 1
    return anos


def idade_em_meses(nascimento: date, referencia: date) -> int:
    meses = (referencia.year - nascimento.year) * 12 + (referencia.month - nascimento.month)
    if referencia.day < nascimento.day:
        meses -= 1
    return meses


def texto_idade(nascimento: date, referencia: date, formato: str) -> str:
    meses_total = idade_em_meses(nascimento, referencia)
    anos, meses = divmod(meses_total, 12)
    if formato == "anos":
        return f"{anos} anos"
    if formato == "anos_meses":
        if meses == 0:
            return f"{anos} anos"
        return f"{anos} anos e {meses} {'mês' if meses == 1 else 'meses'}"
    if formato == "compacto":
        return f"{anos}a {meses}m"
    raise ValueError(f"Formato de idade desconhecido: {formato}")


def faixas_aplicaveis(exame: dict, idade: int, sexo: str) -> list[dict]:
    saida = []
    for faixa in exame["referencias"]:
        if not faixa.get("idade_min", 0) <= idade <= faixa.get("idade_max", 200):
            continue
        if faixa.get("sexo") and faixa["sexo"] != sexo:
            continue
        saida.append(faixa)
    return saida


def _texto_uma_faixa(faixa: dict, spec: dict, estilo: dict, separador_milhar: str, com_grupo: bool) -> str:
    unidade = spec["unidade"]
    casas = spec["casas_decimais"]

    def fmt(v: float) -> str:
        return formatar_numero(para_unidade(v, spec), casas, separador_milhar)

    sufixo = f" {unidade}" if estilo.get("unidade_na_referencia", True) else ""
    tipo = faixa["tipo"]
    if tipo == "intervalo":
        corpo = f"{fmt(faixa['min'])}{estilo['conector']}{fmt(faixa['max'])}{sufixo}"
    elif tipo == "menor_que":
        corpo = f"{estilo['menor_que']} {fmt(faixa['valor'])}{sufixo}"
    elif tipo == "maior_que":
        corpo = f"{estilo['maior_que']} {fmt(faixa['valor'])}{sufixo}"
    elif tipo == "ate":
        corpo = f"{estilo['ate']} {fmt(faixa['valor'])}{sufixo}"
    elif tipo == "linhas":
        # Texto fixo com números convertidos; a unidade sempre aparece para a frase fazer sentido.
        return "\n".join(
            linha["texto"].format(*[fmt(v) for v in linha.get("valores", [])], u=unidade)
            for linha in faixa["linhas"]
        )
    else:
        raise ValueError(f"Tipo de referência desconhecido: {tipo}")

    rotulo = faixa.get("rotulo")
    grupo = faixa.get("grupo") if com_grupo else None
    if rotulo and grupo:
        return f"{rotulo} ({grupo}): {corpo}"
    if grupo:
        return f"{grupo}: {corpo}"
    if rotulo:
        return f"{rotulo}: {corpo}"
    return corpo


def texto_referencia(exame: dict, spec: dict, estilo: dict, separador_milhar: str, idade: int, sexo: str) -> str:
    """Texto da faixa de referência como o laboratório imprime.

    estilo["modo"]:
      faixa_do_paciente: só a faixa da idade e do sexo do paciente, sem o rótulo do grupo.
      todas_as_faixas: todas as faixas cadastradas, uma por linha, com o rótulo do grupo.
    """
    if estilo["modo"] == "todas_as_faixas":
        faixas = exame["referencias"]
        com_grupo = len(faixas) > 1
    else:
        faixas = faixas_aplicaveis(exame, idade, sexo)[:1] or exame["referencias"][:1]
        com_grupo = False
    return "\n".join(_texto_uma_faixa(f, spec, estilo, separador_milhar, com_grupo) for f in faixas)
