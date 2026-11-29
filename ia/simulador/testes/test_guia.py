import re
from pathlib import Path

import pytest

from ia.contrato.esquema import RECUSAS
GUIA = Path(__file__).resolve().parents[3] / "docs" / "simulador.html"


# o guia mora em docs/, que fica fora da cópia pública do repositório (Hack Brasil, 28/11/2026)
@pytest.mark.skipif(not GUIA.is_file(), reason="guia do simulador fora desta cópia do repositório")
def test_guia():
    h = GUIA.read_text(encoding="utf-8")
    assert '<html lang="pt-BR">' in h and "<title>" in h and "<style>" in h
    assert not re.search(r"<script|<link|<img|@import|url\(", h, re.I)
    assert not [u for u in re.findall(r"https?://[^\s\"'<]+", h) if not u.startswith(("http://127.0.0.1", "http://localhost"))]
    assert not any(chr(c) in h for c in range(0x2012, 0x2016))
    for termo in (*RECUSAS, "caixa", "leitura", "recusa", "paginas_que_falham", "desligada", "carregando", "aguardando_leitura",
                  "INGESTAO_CODIGO", "python -m ia.simulador", "/_simulador/situacao", "curl.exe", "--velocidade",
                  "sem_material_no_simulador", "simulado", "--fundo: #FFFFFF", "--azul: #1F6BFF"):
        assert termo in h, termo
