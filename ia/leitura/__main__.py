"""python -m ia.leitura: sobe o serviço de leitura com a configuração das variáveis LEITURA_*.

python -m ia.leitura --verificar: confere, sem rede e sem ler variável nenhuma, se este
ambiente sobe o serviço, e imprime um JSON de uma linha com `leitura`, `python`,
`numpy`, `opencv`, `hashes`, `endireitar` e `pedido_sha256`. Importa o serviço inteiro
(regras congeladas, numpy, opencv, endireitar e pedido ao modelo) e passa uma matriz
branca de 64 por 90 pontos por endireitar_pagina, reduzir e png_base64. Roda no
computador do time antes de empacotar e dentro da imagem, com --network none, antes
de guardá-la.

Antes de importar qualquer coisa, os dois arquivos de poc/ que o serviço executa e que
não estão no congelamento v2 (preparo/endireitar.py, versão 1 revisada, e
testes/conferir_datas.py) são lidos e conferidos contra as impressões fixadas aqui:
um arquivo alterado, inclusive por fim de linha CRLF, não chega a ser executado.
Depois da importação, as impressões dos bytes que imagem.py e regras.py de fato
executaram são conferidas de novo. Os quatro congelados da versão 2 são conferidos
por regras.py, na importação do serviço. Vale para a subida do serviço e para o
--verificar.

Se algo não bater, ou se faltar uma dependência, nada sobe: saída 2, com uma mensagem
curta e sem conteúdo (o nome do arquivo violado, ou só o tipo do erro).
"""
from __future__ import annotations

import base64
import hashlib
import json
import platform
import sys
from pathlib import Path

POC = Path(__file__).resolve().parents[2] / "poc"

ARQUIVO_ENDIREITAR = "preparo/endireitar.py"
ARQUIVO_DATAS = "testes/conferir_datas.py"

# Impressões fixadas, chaves relativas a poc/: endireitar.py na versão 1 revisada e
# conferir_datas.py como está em 23/11/2026. Mudar um dos dois exige mudar aqui.
HASHES_FIXADOS = {
    ARQUIVO_ENDIREITAR: "b562f89494619136fe234f4e07cf3c4cc71bda6c566acc081dc6afbc6c32e890",
    ARQUIVO_DATAS: "1a9fab9196914e720de7d142d865b78cca94385c65f5a3ed8ffe72471c39a322",
}

LARGURA_DO_TESTE = 64
ALTURA_DO_TESTE = 90
_ASSINATURA_PNG = b"\x89PNG\r\n\x1a\n"

USO = "uso: python -m ia.leitura [--verificar] (a configuração do serviço vem das variáveis LEITURA_*)"


class FixadoViolado(RuntimeError):
    """endireitar.py ou conferir_datas.py não bate com a impressão fixada, ou não pôde ser lido."""

    def __init__(self, arquivo: str, detalhe: str):
        super().__init__(f"arquivo congelado violado: {arquivo} ({detalhe})")
        self.arquivo = arquivo
        self.detalhe = detalhe


class VerificacaoFalhou(RuntimeError):
    """A página de teste não passou pelo caminho da imagem como deveria."""


def conferir_fixados(poc: Path = POC) -> dict[str, str]:
    """Lê os dois arquivos fixados e confere as impressões, sem executar nada. Devolve as impressões."""
    impressoes = {}
    for arquivo, esperada in HASHES_FIXADOS.items():
        try:
            dados = (Path(poc) / arquivo).read_bytes()
        except OSError as erro:
            raise FixadoViolado(arquivo, f"não foi possível ler: {type(erro).__name__}") from None
        encontrada = hashlib.sha256(dados).hexdigest()
        if encontrada != esperada:
            raise FixadoViolado(arquivo, f"esperado {esperada}, encontrado {encontrada}")
        impressoes[arquivo] = encontrada
    return impressoes


def _conferir_executados() -> None:
    """As impressões dos bytes que imagem.py e regras.py executaram são as fixadas."""
    from ia.leitura import imagem, regras

    executadas = {
        ARQUIVO_ENDIREITAR: imagem.SHA256_ENDIREITAR,
        ARQUIVO_DATAS: regras.hashes()["conferencia_de_datas"],
    }
    for arquivo, esperada in HASHES_FIXADOS.items():
        if executadas[arquivo] != esperada:
            raise FixadoViolado(arquivo, f"executado {executadas[arquivo]}, esperado {esperada}")


def _verificar() -> dict:
    """A página branca de teste por endireitar, reduzir e PNG. Devolve o que o --verificar imprime."""
    import cv2
    import numpy as np

    from ia.leitura import VERSAO, imagem, modelo, regras

    branca = np.full((ALTURA_DO_TESTE, LARGURA_DO_TESTE, 3), 255, np.uint8)
    endireitada, estado = imagem.endireitar_pagina(branca)
    if estado not in ("sem_confianca", "endireitou"):
        raise VerificacaoFalhou(f"o endireitar falhou na página branca de teste (estado {estado})")
    reduzida = imagem.reduzir(endireitada)
    texto, tamanho = imagem.png_base64(reduzida)
    png = base64.b64decode(texto, validate=True)
    if len(png) != tamanho or not png.startswith(_ASSINATURA_PNG):
        raise VerificacaoFalhou("o PNG da página de teste não é um PNG")
    de_volta = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
    if de_volta is None or de_volta.shape != reduzida.shape or not np.array_equal(de_volta, reduzida):
        raise VerificacaoFalhou("o PNG da página de teste não volta igual à matriz")
    altura, largura = reduzida.shape[:2]
    return {
        "leitura": VERSAO,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "opencv": cv2.__version__,
        "hashes": regras.hashes(),
        "endireitar": {
            "versao": imagem.VERSAO_ENDIREITAR,
            "sha256": imagem.SHA256_ENDIREITAR,
            "estado": estado,
            "largura": int(largura),
            "altura": int(altura),
            "png_bytes": tamanho,
        },
        "pedido_sha256": modelo.SHA256_PEDIDO,
    }


def _motivo(erro: BaseException) -> str:
    """Mensagem curta e sem conteúdo: o arquivo violado, a falha da verificação ou só o tipo do erro."""
    arquivo = getattr(erro, "arquivo", None)
    if isinstance(arquivo, str):
        return f"arquivo congelado violado: {arquivo}"
    if isinstance(erro, VerificacaoFalhou):
        return str(erro)
    return type(erro).__name__


def _principal(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    verificar = args == ["--verificar"]
    if "--verificar" in args and not verificar:
        print(USO, file=sys.stderr)
        return 2
    prefixo = "a verificação da leitura falhou" if verificar else "o serviço de leitura não subiu"
    try:
        # Primeiro os bytes dos fixados; só então o serviço, cuja importação confere os
        # congelados (regras.py) e executa endireitar.py e conferir_datas.py.
        conferir_fixados()
        from ia.leitura.servico import main
        _conferir_executados()
        if verificar:
            saida = _verificar()
    except Exception as erro:
        print(f"{prefixo}: {_motivo(erro)}", file=sys.stderr)
        return 2
    if verificar:
        print(json.dumps(saida, ensure_ascii=False, sort_keys=True))
        return 0
    return main(args)


if __name__ == "__main__":
    sys.exit(_principal())
