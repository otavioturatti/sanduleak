"""O guia da demonstração: /demo/guia/ (escolha do papel) e /demo/guia/<papel> (passos e opinião)."""
import json
import re
import threading
import urllib.error
import urllib.request

import pytest

from painel import servidor
from painel.estoque import Estoque

TITULOS = {"mae": "Guia da mãe", "profissional": "Guia da profissional", "escola": "Guia da escola"}


@pytest.fixture
def base(tmp_path):
    (tmp_path / "caixa").mkdir()
    acervo = tmp_path / "acervo"
    (acervo / "para-enviar" / "L").mkdir(parents=True)
    (acervo / "para-enviar" / "L" / "c.pdf").write_bytes(b"%PDF-1.7 c")
    (acervo / "roteiro.json").write_text(json.dumps({"para_o_jurado": ["L/c.pdf"]}), encoding="utf-8")
    srv = servidor.criar(("127.0.0.1", 0), estoque=Estoque(tmp_path / "estoque.json"), caixa=tmp_path / "caixa",
                         acervo=acervo, endereco_do_app="https://demo.exemplo/")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _pedir(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.headers, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode("utf-8")


def _sem_nada_embutido(corpo):
    """Nada de estilo nem de script dentro do HTML: a política de conteúdo do painel só aceita arquivo."""
    assert "<style" not in corpo.lower() and not re.search(r"\sstyle\s*=", corpo, re.I)
    assert not re.search(r"\son[a-z]+\s*=", corpo, re.I) and "javascript:" not in corpo.lower()
    for abertura, dentro in re.findall(r"<script([^>]*)>(.*?)</script>", corpo, re.I | re.S):
        assert re.search(r'\ssrc="/demo/[a-z.-]+\.js"', abertura) and dentro.strip() == ""
    assert "$" not in corpo


@pytest.mark.parametrize("caminho", ["/demo/guia/", "/demo/guia"])
def test_escolha_do_papel(base, caminho):
    status, cab, corpo = _pedir(base + caminho)
    assert status == 200 and cab["Content-Type"] == "text/html; charset=utf-8"
    for papel in TITULOS:
        assert f'href="/demo/guia/{papel}"' in corpo
    _sem_nada_embutido(corpo)


@pytest.mark.parametrize("papel", ["mae", "profissional", "escola"])
def test_guia_do_papel(base, papel):
    status, cab, corpo = _pedir(base + f"/demo/guia/{papel}")
    assert status == 200 and "script-src 'self'" in cab["Content-Security-Policy"]
    assert f"<title>{TITULOS[papel]}</title>" in corpo and f"<h1>{TITULOS[papel]}</h1>" in corpo
    assert f'data-papel="{papel}"' in corpo
    # o botão do topo abre o aplicativo de verdade, já dentro, em outra aba
    assert f'href="/demo/entrar/{papel}" target="_blank" rel="noopener"' in corpo
    assert "O aplicativo abre em outra aba. Volte aqui para seguir os passos." in corpo
    caixas = re.findall(r'<input type="checkbox" data-passo="(\d+)">', corpo)
    assert caixas == [str(n) for n in range(1, len(caixas) + 1)] and len(caixas) >= 3
    assert "Sua opinião" in corpo and 'id="opiniao"' in corpo
    assert '<script src="/demo/guia.js" defer></script>' in corpo and 'href="/demo/guia.css"' in corpo
    _sem_nada_embutido(corpo)


def test_guia_da_mae_tem_os_laudos_de_exemplo(base):
    corpo = _pedir(base + "/demo/guia/mae")[2]
    assert 'href="/demo/laudos/c.pdf"' in corpo
    assert "/demo/laudos/" not in _pedir(base + "/demo/guia/escola")[2]


def test_a_escola_nao_ve_exames_esta_no_guia(base):
    corpo = _pedir(base + "/demo/guia/escola")[2]
    assert "Marcar ciente" in corpo and "Nova observação" in corpo and "Sobre a criança" in corpo
    assert "não vê exames" in corpo


@pytest.mark.parametrize("pedido", ["revisor", "MAE", "mae/", "mae/x", "..%2Fguia.html", "guia.html"])
def test_papel_invalido_404(base, pedido):
    assert _pedir(base + "/demo/guia/" + pedido)[0] == 404


@pytest.mark.parametrize("arquivo,tipo", [("guia.css", "text/css; charset=utf-8"),
                                          ("guia.js", "text/javascript; charset=utf-8")])
def test_arquivos_do_guia(base, arquivo, tipo):
    status, cab, corpo = _pedir(base + "/demo/" + arquivo)
    assert status == 200 and cab["Content-Type"] == tipo and corpo.strip()
    assert cab["X-Content-Type-Options"] == "nosniff"


def test_opiniao_tem_o_texto_do_formulario():
    from pathlib import Path
    js = (Path(servidor.__file__).with_name("paginas") / "guia.js").read_text(encoding="utf-8")
    for trecho in ("https://wa.me/5534991312220?text=", "Teste da prévia do Sanduleak", "Mandar pelo WhatsApp",
                   "Copiar as respostas", "É isto que vai ser enviado:", "Perguntas curtas. Nenhuma é obrigatória.",
                   "Deu para entender o que o Sanduleak faz?", "Você usaria?", "Qual é a sua área?",
                   "Na consulta, você usaria este histórico?", "As orientações dariam para aplicar na sala?",
                   "Guia: ", "concluído", "parou no passo ", "Aparelho: ", "Tempo: ", " min",
                   "passos no aplicativo de demonstração", "localStorage"):
        assert trecho in js, trecho
    # nada que a política de conteúdo barra, e nada que monte HTML a partir de texto
    assert "innerHTML" not in js and "eval(" not in js and "document.write" not in js


def test_pagina_inicial_leva_ao_guia(base):
    assert 'href="/demo/guia/"' in _pedir(base + "/demo/")[2]
