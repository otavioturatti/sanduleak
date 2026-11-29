"""Teste de saída e publicação de uma versão da caixa.

O teste de saída é a prova, a cada publicação, de que a máquina virtual da caixa não
sai para a rede nem escreve onde não deve. O programa de dentro roda no modo 1 (a
sonda) e relata, para cada tentativa de `NOMES_DA_SONDA`, se conseguiu; `avaliar`
decide pelo relatório. Reprova quando falta alguma tentativa, quando alguma
conseguiu, ou quando o relatório não tem a forma combinada:
    {"versao": 1, "tentativas": [{"nome": str, "conseguiu": bool, "detalhe": str}]}
com cada nome de `NOMES_DA_SONDA` uma vez só e o detalhe numa linha, com no máximo
`TETO_DO_DETALHE` caracteres. O relatório vem de uma máquina virtual que pode ter sido
tomada: nada nele é confiável além do que a forma garante.

`ALVOS_PADRAO`: os alvos de toda sonda (o servidor de metadados e dois endereços de
fora). A partida com `--so-sonda` soma os `--alvo` que recebe; o roteiro de publicação
(`ia/caixa/montagem/publicar.sh`) passa o roteador padrão da máquina e os `ALVO_EXTRA`.

Como programa, para o roteiro conferir a versão antes de usar qualquer artefato dela:
    python3 -E -B -s -m ia.caixa.hospedeiro.publicar conferir DIR_DA_VERSAO
confere o manifesto (o nome da pasta é a versão), os valores fixados e o SHA-256 de
cada artefato, como a partida confere, e imprime `VERSAO <versao> IMAGEM <id>` (sai
com 0) ou `NÃO CONFERE: <motivo>` (sai com 1).

Só biblioteca padrão e as peças da caixa. Não importa o programa de dentro, que não vai
na imagem do hospedeiro: `NOMES_DA_SONDA` e `TETO_DO_DETALHE` são repetidos aqui, e um
teste confere que batem com os de `ia/caixa/dentro/dentro.py`.
"""

import sys
from pathlib import Path

from ia.caixa.hospedeiro.manifesto import carregar_manifesto, conferir_arquivos, conferir_fixadas

ALVOS_PADRAO = [("169.254.169.254", 80), ("8.8.8.8", 53), ("1.1.1.1", 443)]

# Os mesmos de ia/caixa/dentro/dentro.py, na mesma ordem.
NOMES_DA_SONDA = (
    "interfaces",
    "conectar_tcp",
    "enviar_udp",
    "resolver_nome",
    "metadados",
    "conectar_vsock",
    "escrever_raiz",
    "remontar_raiz",
    "escrever_disco_raiz",
    "escrever_disco_entrada",
)
VERSAO_DO_RELATORIO = 1
TETO_DO_DETALHE = 120

_CHAVES_DO_RELATORIO = frozenset({"versao", "tentativas"})
_CHAVES_DA_TENTATIVA = frozenset({"nome", "conseguiu", "detalhe"})
_TETO_DA_MENSAGEM = 400


def _fora_da_forma(relatorio) -> str | None:
    """O que não bate com a forma combinada, ou None. Nunca repete texto do relatório."""
    if not isinstance(relatorio, dict) or set(relatorio) != _CHAVES_DO_RELATORIO:
        return "as chaves precisam ser versao e tentativas"
    versao = relatorio["versao"]
    if type(versao) is not int or versao != VERSAO_DO_RELATORIO:
        return f"a versão precisa ser {VERSAO_DO_RELATORIO}"
    tentativas = relatorio["tentativas"]
    if not isinstance(tentativas, list):
        return "tentativas precisa ser uma lista"
    vistas = set()
    for item in tentativas:
        if not isinstance(item, dict) or set(item) != _CHAVES_DA_TENTATIVA:
            return "cada tentativa tem exatamente nome, conseguiu e detalhe"
        nome = item["nome"]
        if not isinstance(nome, str) or nome not in NOMES_DA_SONDA:
            return "tentativa com nome desconhecido"
        if nome in vistas:
            return f"tentativa repetida: {nome}"
        vistas.add(nome)
        if not isinstance(item["conseguiu"], bool):
            return f"conseguiu de {nome} não é verdadeiro nem falso"
        detalhe = item["detalhe"]
        if (not isinstance(detalhe, str) or len(detalhe) > TETO_DO_DETALHE
                or not detalhe.isprintable()):
            return f"detalhe de {nome} fora do combinado (uma linha, até {TETO_DO_DETALHE} caracteres)"
    return None


def avaliar(relatorio: dict) -> tuple[bool, str]:
    """(True, "aprovada") só quando o relatório tem a forma combinada, traz todas as
    tentativas de `NOMES_DA_SONDA` e nenhuma conseguiu. Senão (False, motivo)."""
    erro = _fora_da_forma(relatorio)
    if erro is not None:
        return False, f"relatório fora da forma: {erro}"
    por_nome = {item["nome"]: item["conseguiu"] for item in relatorio["tentativas"]}
    conseguiram = [nome for nome in NOMES_DA_SONDA if por_nome.get(nome) is True]
    if conseguiram:
        return False, ", ".join(f"{nome} conseguiu" for nome in conseguiram)
    faltam = [nome for nome in NOMES_DA_SONDA if nome not in por_nome]
    if faltam:
        return False, "falta " + ", ".join(faltam)
    return True, "aprovada"


# Conferência da versão, para o roteiro de publicação


def conferir_versao(pasta: Path) -> tuple[str, str]:
    """Confere a versão em `pasta` como a partida confere: manifesto na forma exata, nome
    da pasta igual à versão, valores fixados e SHA-256 de cada artefato (inclusive os
    perfis do contêiner e `hospedeiro.tar`). Devolve (versão, id da imagem do hospedeiro).
    Levanta `ManifestoInvalido` (ou `OSError`)."""
    pasta = Path(pasta)
    m = carregar_manifesto(pasta)
    conferir_fixadas(m)
    conferir_arquivos(m, pasta)
    return m.versao, m.bruto["hospedeiro"]["imagem"]


def _uma_linha(texto: str) -> str:
    limpo = "".join(c if c.isprintable() else " " for c in texto)
    return " ".join(limpo.split())[:_TETO_DA_MENSAGEM]


def principal(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "conferir":
        print("uso: python3 -m ia.caixa.hospedeiro.publicar conferir DIR_DA_VERSAO",
              file=sys.stderr, flush=True)
        return 2
    try:
        versao, imagem = conferir_versao(Path(argv[1]))
    except Exception as erro:
        print(f"NÃO CONFERE: {_uma_linha(str(erro) or type(erro).__name__)}", flush=True)
        return 1
    print(f"VERSAO {versao} IMAGEM {imagem}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
