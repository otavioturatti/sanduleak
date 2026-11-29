# test_regras_do_projeto.py: valem para os arquivos deste plano que já existirem
import ast, sys
from pathlib import Path
RAIZ = Path(__file__).resolve().parents[3]
PADROES = ["ia/contrato/**/*", "ia/comum/ficticios*", "ia/comum/gerar_ficticios.py", "ia/comum/testes/test_ficticios.py",
           "ia/comum/testes/test_regras_do_projeto.py", "ia/simulador/**/*", "docs/simulador.html"]
PROIBIDOS = {"tomllib", "ExceptionGroup", "Self", "UTC", "file_digest", "StrEnum", "zoneinfo"}

def arquivos(sufixos=(".py", ".json", ".html")):
    vistos = {p for padrao in PADROES for p in RAIZ.glob(padrao)}
    return sorted(p for p in vistos if p.is_file() and p.suffix in sufixos and "acervo" not in p.relative_to(RAIZ).parts)

def test_sem_travessao():
    for p in arquivos():
        texto = p.read_text(encoding="utf-8")
        assert not any(chr(c) in texto for c in range(0x2012, 0x2016)), p

def test_python_3_10():
    for p in arquivos((".py",)):
        arvore = ast.parse(p.read_text(encoding="utf-8"), feature_version=(3, 10))
        nomes = {n.id for n in ast.walk(arvore) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(arvore) if isinstance(n, ast.Attribute)}
        modulos = {a.name.split(".")[0] for n in ast.walk(arvore) if isinstance(n, ast.Import) for a in n.names}
        modulos |= {(n.module or "").split(".")[0] for n in ast.walk(arvore) if isinstance(n, ast.ImportFrom)}
        assert not (nomes | modulos) & PROIBIDOS, p

def test_contrato_e_comum_so_com_biblioteca_padrao():
    for p in arquivos((".py",)):
        rel = p.relative_to(RAIZ).as_posix()
        if "/testes/" in rel or not (rel.startswith("ia/contrato/") or rel.startswith("ia/comum/")):
            continue
        arvore = ast.parse(p.read_text(encoding="utf-8"))
        for n in ast.walk(arvore):
            nomes = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
            for m in nomes:
                assert m.split(".")[0] in sys.stdlib_module_names or m.startswith(("ia.contrato", "ia.comum.ficticios")), (p, m)
