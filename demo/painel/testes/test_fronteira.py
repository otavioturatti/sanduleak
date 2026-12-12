"""A fronteira entre a demonstração e o resto, conferida no texto dos arquivos do repositório.

Estes testes não sobem nada: leem a configuração e falham se um atalho de desenvolvimento ou de
demonstração passar a ser publicado. O inventário desses atalhos está no SEGURANCA.md, na raiz.
"""
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]


def _ler(relativo):
    caminho = RAIZ / relativo
    if not caminho.is_file():
        pytest.skip(f"{relativo} não está nesta cópia do repositório")
    return caminho.read_text(encoding="utf-8")


def _blocos_handle(caddyfile):
    """Do bloco do aplicativo: cada `handle`, com o que ele casa e para onde encaminha (None se serve arquivo)."""
    blocos = []
    for casa, corpo in re.findall(r"^\thandle([^\n{]*)\{\n(.*?)^\t\}", caddyfile, re.S | re.M):
        destino = re.search(r"reverse_proxy\s+(\S+)", corpo)
        blocos.append((casa.strip(), destino.group(1) if destino else None))
    return blocos


def test_o_caddy_so_encaminha_a_api_e_o_painel():
    blocos = _blocos_handle(_ler("demo/Caddyfile"))
    assert blocos == [("/api/*", "api:8080"), ("/demo*", "painel:8200"), ("", None)]


def test_so_o_caddy_publica_porta_na_pilha_da_demonstracao():
    servico, com_porta, em_servicos = None, [], False
    for linha in _ler("demo/compose.yaml").splitlines():
        if not linha.strip() or linha.lstrip().startswith("#"):
            continue
        if not linha.startswith(" "):
            em_servicos = linha.startswith("services:")
            continue
        if not em_servicos:
            continue
        nome = re.match(r"^  ([a-z0-9_-]+):\s*$", linha)
        if nome:
            servico = nome.group(1)
        elif re.match(r"^\s+ports:", linha):
            com_porta.append(servico)
    assert com_porta == ["caddy"]


def test_o_compose_do_back_so_escuta_na_propria_maquina():
    portas = re.findall(r'^\s*-\s*"([^"\s]*\d+:\d+)"\s*$', _ler("backend/deploy/compose.yaml"), re.M)
    assert portas, "o compose de desenvolvimento do back deixou de publicar portas: atualize este teste"
    assert all(porta.startswith("127.0.0.1:") for porta in portas), portas


def test_com_dominio_o_ambiente_e_producao_e_o_cookie_e_seguro():
    fonte = _ler("demo/gerar_env.py")
    partes = re.search(r"if dominio is None:\n(.*?)\n\s*else:\n(.*?)\n\s*contatos", fonte, re.S)
    assert partes, "o gerar_env.py mudou de forma: atualize este teste e o SEGURANCA.md"
    local, com_dominio = partes.groups()
    assert '"AMBIENTE": "Development"' in local and '"COOKIE_SEGURO": "false"' in local
    assert '"AMBIENTE": "Production"' in com_dominio and '"COOKIE_SEGURO": "true"' in com_dominio


def test_o_proxy_do_servidor_falso_so_existe_sem_back_de_verdade():
    linhas = [linha for linha in _ler("web/vite.config.ts").splitlines()
              if "/__duplo" in linha and not linha.strip().startswith("//")]
    assert linhas, "o proxy do servidor falso saiu do vite.config.ts: atualize este teste e o SEGURANCA.md"
    assert all("backReal === undefined" in linha for linha in linhas), linhas


def test_o_front_nao_chama_o_servidor_falso():
    fontes = RAIZ / "web" / "src"
    if not fontes.is_dir():
        pytest.skip("web/src não está nesta cópia do repositório")
    achados = [str(arquivo.relative_to(RAIZ)) for arquivo in fontes.rglob("*")
               if arquivo.suffix in (".ts", ".tsx") and "__duplo" in arquivo.read_text(encoding="utf-8")]
    assert achados == []


def test_a_vitrine_de_pecas_so_entra_no_desenvolvimento():
    rotas = _ler("web/src/rotas.tsx")
    assert re.search(r"import\.meta\.env\.DEV\s*\?\s*\[\{\s*path:\s*'pecas'", rotas)
