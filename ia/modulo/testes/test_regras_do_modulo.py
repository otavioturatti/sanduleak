"""Tarefa 9 do módulo: o módulo não tem como abrir o arquivo, e os pontos crus só vêm da caixa.

Conferências por `ast`, sem importar nada do que é conferido. Valem para todo arquivo de `ia/modulo/`
fora de `testes/`, inclusive os que as tarefas seguintes criarem.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import ia.modulo

PASTA = Path(ia.modulo.__file__).resolve().parent
ARQUIVOS = [p for p in sorted(PASTA.rglob("*.py")) if "testes" not in p.relative_to(PASTA).parts]
COMANDANTE = PASTA / "comandante.py"

# Restrições globais do plano, mais `ia.contrato.impresso` (R22: a consulta mostra o `impresso` por ele).
IA_PERMITIDOS = {"ia.comum.pontos", "ia.comum.ficticios", "ia.contrato.esquema", "ia.contrato.acesso",
                 "ia.contrato.impresso", "ia.modulo"}
PROIBIDOS = {"fitz", "pymupdf", "pypdf", "PyPDF2", "pdfminer", "pikepdf", "pdfplumber", "PIL", "cv2", "numpy",
             "subprocess", "ctypes", "multiprocessing", "importlib", "pty"}
SO_PONTOS = {"imagens.py", "copia_limpa.py"}  # só biblioteca padrão e ia.comum.pontos
CHAMADAS_PROIBIDAS = {"__import__", "eval", "exec", "compile"}
TEXTOS_PROIBIDOS = ("pdftoppm", "pdfinfo", "pdftocairo", "mutool", "qpdf", "ghostscript")


def _arvore(arquivo: Path) -> ast.Module:
    return ast.parse(arquivo.read_text(encoding="utf-8"), feature_version=(3, 10))


def _modulos_importados(arvore: ast.Module) -> list[str]:
    """Os módulos importados. `from ia.comum import pontos` conta como `ia.comum.pontos`."""
    modulos = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            modulos += [x.name for x in no.names]
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0, "import relativo"
            if no.module.split(".")[0] == "ia" and no.module not in IA_PERMITIDOS:
                modulos += [f"{no.module}.{x.name}" for x in no.names]
            else:
                modulos.append(no.module)
    return modulos


def test_modulo_nao_tem_como_abrir():
    assert COMANDANTE in ARQUIVOS and len(ARQUIVOS) >= 12
    for arquivo in ARQUIVOS:
        arvore = _arvore(arquivo)
        for modulo in _modulos_importados(arvore):
            raiz = modulo.split(".")[0]
            assert raiz not in PROIBIDOS and modulo not in PROIBIDOS, (arquivo.name, modulo)
            if arquivo.name in SO_PONTOS:
                assert modulo == "ia.comum.pontos" or raiz in sys.stdlib_module_names, (arquivo.name, modulo)
            elif raiz == "cryptography":
                assert arquivo.name == "guarda.py", (arquivo.name, modulo)
            elif raiz == "ia":
                assert modulo in IA_PERMITIDOS or modulo.startswith("ia.modulo."), (arquivo.name, modulo)
            else:
                assert raiz in sys.stdlib_module_names, (arquivo.name, modulo)
        for no in ast.walk(arvore):
            if isinstance(no, ast.Attribute) and isinstance(no.value, ast.Name) and no.value.id == "os":
                assert no.attr not in {"system", "popen", "startfile", "fork", "forkpty"}, (arquivo.name, no.attr)
                assert not no.attr.startswith(("exec", "spawn", "posix_spawn")), (arquivo.name, no.attr)
            if isinstance(no, ast.Call) and isinstance(no.func, ast.Name):
                assert no.func.id not in CHAMADAS_PROIBIDAS, (arquivo.name, no.func.id)
            if isinstance(no, ast.Name):
                assert no.id != "ProcessPoolExecutor", arquivo.name
        texto = arquivo.read_text(encoding="utf-8").lower()
        for proibido in TEXTOS_PROIBIDOS:
            assert proibido not in texto, (arquivo.name, proibido)


# Os pontos crus só vêm da caixa.

def _funcoes(arvore: ast.Module) -> list[ast.FunctionDef]:
    return [no for no in ast.walk(arvore) if isinstance(no, ast.FunctionDef)]


def _chamadas(raiz: ast.AST, nome: str) -> list[ast.Call]:
    def nome_da(func: ast.AST) -> str | None:
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            return func.attr
        return None

    return [no for no in ast.walk(raiz) if isinstance(no, ast.Call) and nome_da(no.func) == nome]


def _e_self_ponto(no: ast.AST, *atributos: str) -> bool:
    """Se `no` é self.<a1>.<a2>... exatamente."""
    for atributo in reversed(atributos):
        if not (isinstance(no, ast.Attribute) and no.attr == atributo):
            return False
        no = no.value
    return isinstance(no, ast.Name) and no.id == "self"


def _e_quadro_guardado(funcao: ast.FunctionDef, nome: str) -> bool:
    """Se, em `funcao`, `nome` recebe self.guarda.ler(_nome_do_quadro(...)) e nada mais."""
    atribuicoes = [no for no in ast.walk(funcao) if isinstance(no, (ast.Assign, ast.AnnAssign, ast.AugAssign))
                   and any(isinstance(alvo, ast.Name) and alvo.id == nome
                           for alvo in (no.targets if isinstance(no, ast.Assign) else [no.target]))]
    if len(atribuicoes) != 1 or not isinstance(atribuicoes[0], ast.Assign):
        return False
    valor = atribuicoes[0].value
    return (isinstance(valor, ast.Call) and _e_self_ponto(valor.func, "guarda", "ler") and len(valor.args) == 1
            and isinstance(valor.args[0], ast.Call) and isinstance(valor.args[0].func, ast.Name)
            and valor.args[0].func.id == "_nome_do_quadro")


def test_so_a_caixa_produz_quadros():
    arvore = _arvore(COMANDANTE)
    funcoes = _funcoes(arvore)

    # 1. ler_quadros só sobre o fluxo da resposta da caixa, dentro do `with self.caixa.abrir(...) as r`.
    validas = 0
    for no in ast.walk(arvore):
        if not isinstance(no, ast.With):
            continue
        for item in no.items:
            if (isinstance(item.context_expr, ast.Call) and _e_self_ponto(item.context_expr.func, "caixa", "abrir")
                    and isinstance(item.optional_vars, ast.Name)):
                resposta = item.optional_vars.id
                for corpo in no.body:
                    for chamada in _chamadas(corpo, "ler_quadros"):
                        [arg] = chamada.args
                        assert (isinstance(arg, ast.Attribute) and arg.attr == "fluxo"
                                and isinstance(arg.value, ast.Name) and arg.value.id == resposta)
                        validas += 1
    assert validas == len(_chamadas(arvore, "ler_quadros")) == 1

    # 2. ler_cabecalho só sobre bytes relidos de leituras/<p>/quadros/ (`_nome_do_quadro`).
    chamadas = 0
    for funcao in funcoes:
        for chamada in _chamadas(funcao, "ler_cabecalho"):
            [arg] = chamada.args
            assert isinstance(arg, ast.Name) and _e_quadro_guardado(funcao, arg.id), funcao.name
            chamadas += 1
    assert chamadas == len(_chamadas(arvore, "ler_cabecalho")) >= 1
    nome_do_quadro = next(f for f in funcoes if f.name == "_nome_do_quadro")
    assert "/quadros/" in ast.unparse(nome_do_quadro)

    # 3. À leitura só vai o quadro guardado, e nada mais.
    envios = 0
    for funcao in funcoes:
        for chamada in _chamadas(funcao, "ler_pagina"):
            [arg] = chamada.args
            assert isinstance(arg, ast.Name) and _e_quadro_guardado(funcao, arg.id), funcao.name
            envios += 1
    assert envios == 1

    # 4. O PNG sai dos quadros da caixa; a cópia limpa, dos quadros relidos da guarda.
    for chamada in _chamadas(arvore, "pontos_para_png"):
        dono = next(f for f in funcoes if chamada in list(ast.walk(f)))
        assert dono.name == "_guardar_quadros"
    for chamada in _chamadas(arvore, "_guardar_quadros"):
        assert isinstance(chamada.args[-1], ast.Call) and isinstance(chamada.args[-1].func, ast.Name)
        assert chamada.args[-1].func.id == "ler_quadros"
    for chamada in _chamadas(arvore, "montar_pdf"):
        [arg] = chamada.args
        assert isinstance(arg, ast.Call) and _e_self_ponto(arg.func, "_quadros_guardados")
    assert len(_chamadas(arvore, "pontos_para_png")) == len(_chamadas(arvore, "montar_pdf")) == 1

    # 5. Do formato dos pontos, o comandante só usa o que precisa: nada que leia o original.
    for no in ast.walk(arvore):
        if isinstance(no, ast.ImportFrom) and no.module == "ia.comum.pontos":
            assert {x.name for x in no.names} <= {"TAMANHO_CABECALHO", "Cabecalho", "FormatoInvalido",
                                                  "ler_cabecalho", "ler_quadros", "montar_cabecalho"}
            assert all(x.asname is None for x in no.names)
        if isinstance(no, ast.Import):
            assert all(not x.name.startswith("ia.") for x in no.names)
