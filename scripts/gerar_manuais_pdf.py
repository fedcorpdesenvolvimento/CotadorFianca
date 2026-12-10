"""Gera os manuais em PDF a partir dos arquivos Markdown de docs/.

    python -m scripts.gerar_manuais_pdf            # todos
    python -m scripts.gerar_manuais_pdf usuario    # só um (usuario | programador)

Saída em docs/pdf/. Ferramentas de documentação (fora do requirements.txt do servidor):
    pip install markdown playwright && python -m playwright install chromium

As imagens citadas nos manuais (img/NOME.png) ficam em docs/img/; foram capturadas de um servidor de
demonstração com dados fictícios (scripts.seed_demo). Nunca use capturas com dados reais.
"""

from __future__ import annotations

import base64
import re
import sys
from datetime import date
from pathlib import Path

import markdown

RAIZ = Path(__file__).resolve().parent.parent
DOCS = RAIZ / "docs"
SAIDA = DOCS / "pdf"
LOGO = RAIZ / "app" / "static" / "img" / "logo-fedcorp.png"

MANUAIS = {
    "usuario": ("MANUAL_DO_USUARIO_FEDCORP.md", "Manual_do_Usuario_Fedcorp.pdf",
                "Manual do Usuário", "Perfil Usuário Fedcorp — operação do portal"),
    "programador": ("MANUAL_DO_PROGRAMADOR.md", "Manual_do_Sistema_Programador.pdf",
                    "Manual do Sistema", "Guia do programador — linguagens, fluxo de dados, modelo de dados e APIs"),
}

CSS = """
@page { size: A4; margin: 18mm 16mm 20mm 16mm; }
* { box-sizing: border-box; }
body { font-family: "Segoe UI", Arial, sans-serif; font-size: 10.5pt; line-height: 1.45; color: #1d2733; }
h1, h2, h3, h4 { color: #0f4c81; line-height: 1.25; page-break-after: avoid; }
h1 { font-size: 20pt; border-bottom: 3px solid #0f4c81; padding-bottom: 4px; margin-top: 0; }
h2 { font-size: 15pt; border-bottom: 1px solid #c9d6e3; padding-bottom: 3px; margin-top: 30px; }
h3 { font-size: 12pt; margin-top: 18px; }
h4 { font-size: 10.5pt; }
p, li { orphans: 3; widows: 3; }
table { width: 100%; border-collapse: collapse; margin: 8px 0 14px; font-size: 9pt; page-break-inside: auto; }
tr { page-break-inside: avoid; }
th { background: #0f4c81; color: #fff; text-align: left; padding: 5px 6px; }
td { border-bottom: 1px solid #dde5ee; padding: 4px 6px; vertical-align: top; }
tr:nth-child(even) td { background: #f5f8fb; }
code { font-family: Consolas, "Courier New", monospace; font-size: 8.8pt; background: #eef2f6;
       padding: 0 3px; border-radius: 3px; }
pre { background: #f3f6f9; border: 1px solid #d5dee8; border-radius: 4px; padding: 8px 10px;
      font-size: 8.3pt; line-height: 1.3; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: none; padding: 0; font-size: inherit; }
blockquote { margin: 10px 0; padding: 6px 12px; border-left: 4px solid #e0a100; background: #fff8e6; }
img { max-width: 100%; border: 1px solid #cfd8e3; border-radius: 4px; display: block; margin: 8px auto 2px;
      page-break-inside: avoid; }
p.legenda { text-align: center; font-size: 8.5pt; color: #5b6b7c; margin-top: 2px; }
.toc { page-break-after: always; }
.toc > ul { padding-left: 0; }
.toc ul { list-style: none; padding-left: 16px; }
.toc li { margin: 2px 0; }
.toc a { color: #1d2733; text-decoration: none; }
.capa { height: 250mm; display: flex; flex-direction: column; justify-content: center; align-items: center;
        text-align: center; page-break-after: always; }
.capa img { border: none; width: 70mm; margin-bottom: 18mm; }
.capa h1 { border: none; font-size: 28pt; margin: 0 0 6mm; }
.capa .sub { font-size: 13pt; color: #3b4b5c; }
.capa .data { margin-top: 20mm; font-size: 10pt; color: #5b6b7c; }
.toc-titulo { font-size: 16pt; color: #0f4c81; font-weight: 600; margin-bottom: 8px; }
"""


def _imagem_embutida(md_texto: str) -> str:
    """Troca img/NOME.png pela imagem em base64 (o PDF fica autossuficiente) e põe a legenda abaixo."""
    def troca(m: re.Match) -> str:
        legenda, caminho = m.group(1), m.group(2)
        arquivo = DOCS / caminho
        if not arquivo.exists():
            return f"> Imagem não encontrada: {caminho}"
        dados = base64.b64encode(arquivo.read_bytes()).decode()
        return f'![{legenda}](data:image/png;base64,{dados})\n\n<p class="legenda">{legenda}</p>'
    return re.sub(r"!\[([^\]]*)\]\((img/[^)]+\.png)\)", troca, md_texto)


def montar_html(chave: str) -> str:
    origem, _, titulo, subtitulo = MANUAIS[chave]
    texto = (DOCS / origem).read_text(encoding="utf-8")
    texto = re.sub(r"^# .*\n", "", texto, count=1)  # o título vai para a capa
    texto = _imagem_embutida(texto)
    if "[TOC]" in texto:
        texto = texto.replace("[TOC]", '<div class="toc-titulo">Sumário</div>\n\n[TOC]', 1)
    corpo = markdown.markdown(texto, extensions=["tables", "toc", "fenced_code", "attr_list", "sane_lists"],
                              extension_configs={"toc": {"toc_depth": "2-3", "title": ""}})
    logo = base64.b64encode(LOGO.read_bytes()).decode() if LOGO.exists() else ""
    capa = (f'<div class="capa">{f"<img src=data:image/png;base64,{logo}>" if logo else ""}'
            f"<h1>{titulo}</h1><div class=sub>Fedcorp Fiança — {subtitulo}</div>"
            f'<div class="data">Gerado em {date.today():%d/%m/%Y}</div></div>')
    return (f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>{titulo}</title>'
            f"<style>{CSS}</style></head><body>{capa}{corpo}</body></html>")


def gerar(chaves: list[str]) -> list[Path]:
    from playwright.sync_api import sync_playwright

    SAIDA.mkdir(exist_ok=True)
    gerados = []
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        pagina = navegador.new_page()
        for chave in chaves:
            _, destino, titulo, _ = MANUAIS[chave]
            pagina.set_content(montar_html(chave), wait_until="load")
            arquivo = SAIDA / destino
            pagina.pdf(
                path=str(arquivo), format="A4", print_background=True, prefer_css_page_size=True,
                display_header_footer=True,
                header_template="<span></span>",
                footer_template=(
                    '<div style="font-size:7.5pt;color:#6b7a8a;width:100%;padding:0 16mm;'
                    'display:flex;justify-content:space-between">'
                    f"<span>Fedcorp Fiança — {titulo}</span>"
                    '<span>Página <span class="pageNumber"></span> de <span class="totalPages"></span></span></div>'),
            )
            gerados.append(arquivo)
        navegador.close()
    return gerados


if __name__ == "__main__":
    escolhidos = sys.argv[1:] or list(MANUAIS)
    for caminho in gerar(escolhidos):
        print(caminho)
