"""Transforma um arquivo de verdade em HTML (Jinja2) e o HTML em PDF (Chrome via Playwright).

O arquivo de verdade traz tudo o que é impresso nas linhas de resultado. A configuração do
laboratório traz só o que é fixo do laboratório (cabeçalho, cores, assinatura). Assim uma
etapa futura de variação pode alterar a verdade e chamar renderizar_pdf de novo.

Cada modelo mora em modelos/<nome>/ com dois arquivos:
    laudo.html.j2   corpo do laudo
    rodape.html.j2  rodapé repetido em toda página (leva a frase de documento fictício)
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup, escape

from . import FRASE_RODAPE, RAIZ
from .catalogo import carregar_catalogo, carregar_laboratorios

PASTA_MODELOS = RAIZ / "modelos"
CHROME_PADRAO = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def _quebras(texto: str | None) -> Markup:
    if not texto:
        return Markup("")
    return Markup("<br>").join(escape(linha) for linha in str(texto).split("\n"))


def _ambiente() -> Environment:
    amb = Environment(
        loader=FileSystemLoader(str(PASTA_MODELOS)),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    amb.filters["quebras"] = _quebras
    return amb


def _comuns(grupo: dict) -> None:
    """Material e método impressos uma vez só quando todos os itens do grupo coincidem."""
    itens = grupo["itens"]
    materiais = {i["material_impresso"] for i in itens}
    metodos = {i["metodo_impresso"] for i in itens}
    unico = len(itens) > 1 and len(materiais) == 1 and len(metodos) == 1
    grupo["meta_comum"] = unico
    grupo["material_comum"] = itens[0]["material_impresso"] if len(materiais) == 1 else None
    grupo["metodo_comum"] = itens[0]["metodo_impresso"] if len(metodos) == 1 else None


def montar_contexto(verdade: dict, lab: dict, catalogo: dict) -> dict:
    doc = verdade["documento"]
    itens = verdade["itens"]

    # Seções por grupo, na ordem em que os itens já estão (modelo em tabela).
    secoes: list[dict] = []
    for it in itens:
        if not secoes or secoes[-1]["grupo"] != it["grupo"]:
            titulo = lab.get("titulos_grupos", {}).get(it["grupo"]) or catalogo["grupos"][it["grupo"]]
            secoes.append({"grupo": it["grupo"], "titulo": titulo, "itens": []})
        secoes[-1]["itens"].append(it)

    # Blocos por exame; painéis que o laboratório agrupa viram um bloco só (modelo em blocos).
    agrupar = set(lab.get("agrupar_paineis", []))
    blocos: list[dict] = []
    for it in itens:
        painel = it.get("painel")
        if painel in agrupar:
            if blocos and blocos[-1]["painel"] == painel:
                blocos[-1]["itens"].append(it)
                continue
            titulo = lab.get("titulos_paineis", {}).get(painel) or catalogo["paineis"][painel]
            blocos.append({"painel": painel, "titulo": titulo, "itens": [it]})
        else:
            blocos.append({"painel": None, "titulo": None, "itens": [it]})

    fmt = lab["formato_data"]
    for grupo in secoes + blocos:
        _comuns(grupo)
        ultima = max(datetime.fromisoformat(f"{i['data_liberacao']}T{i['hora_liberacao']}") for i in grupo["itens"])
        grupo["liberacao_impressa"] = f"{ultima.strftime(fmt)} {ultima.strftime('%H:%M')}"

    return {
        "doc": doc,
        "itens": itens,
        "secoes": secoes,
        "blocos": blocos,
        "lab": lab,
        "frase_rodape": FRASE_RODAPE,
    }


class RenderizadorPDF:
    """Abre o Chrome uma vez e gera vários PDFs. Use com 'with'."""

    def __init__(self, catalogo: dict | None = None, laboratorios: dict | None = None):
        self.catalogo = catalogo or carregar_catalogo()
        self.labs = laboratorios or carregar_laboratorios()
        self.amb = _ambiente()
        self._pw = None
        self._navegador = None

    def __enter__(self) -> "RenderizadorPDF":
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        try:
            self._navegador = self._pw.chromium.launch(channel="chrome", headless=True)
        except Exception:
            caminho = os.environ.get("CHROME_PATH") or str(CHROME_PADRAO)
            self._navegador = self._pw.chromium.launch(executable_path=caminho, headless=True)
        return self

    def __exit__(self, *exc) -> None:
        if self._navegador:
            self._navegador.close()
        if self._pw:
            self._pw.stop()

    def html(self, verdade: dict) -> tuple[str, str]:
        lab = self.labs[verdade["documento"]["laboratorio_id"]]
        ctx = montar_contexto(verdade, lab, self.catalogo)
        modelo = lab["modelo"]
        corpo = self.amb.get_template(f"{modelo}/laudo.html.j2").render(**ctx)
        rodape = self.amb.get_template(f"{modelo}/rodape.html.j2").render(**ctx)
        return corpo, rodape

    def renderizar_pdf(self, verdade: dict, destino: Path, html_destino: Path | None = None) -> Path:
        corpo, rodape = self.html(verdade)
        if html_destino:
            html_destino.parent.mkdir(parents=True, exist_ok=True)
            html_destino.write_text(corpo, encoding="utf-8")
        lab = self.labs[verdade["documento"]["laboratorio_id"]]
        margens = {k: f"{v}mm" for k, v in lab["pagina"]["margens_mm"].items()}
        contexto = self._navegador.new_context()
        # Nada sai da máquina: qualquer pedido de rede é bloqueado.
        contexto.route("**/*", lambda rota: rota.abort() if rota.request.url.startswith("http") else rota.continue_())
        pagina = contexto.new_page()
        pagina.set_content(corpo, wait_until="load")
        destino.parent.mkdir(parents=True, exist_ok=True)
        pagina.pdf(
            path=str(destino),
            format="A4",
            print_background=True,
            display_header_footer=True,
            header_template="<span></span>",
            footer_template=rodape,
            margin=margens,
        )
        contexto.close()
        return destino
