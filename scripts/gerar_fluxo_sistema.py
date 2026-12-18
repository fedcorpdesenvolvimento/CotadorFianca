"""Gera docs/FLUXO_DO_SISTEMA.pdf: como o portal funciona, em diagramas e linguagem simples.

    python -m scripts.gerar_fluxo_sistema

Usa só o ReportLab (já está no requirements.txt). Os diagramas são desenhados com reportlab.graphics
(caixas, losangos e setas). O conteúdo foi conferido no código; ao mudar um fluxo, atualize este script e
gere o PDF de novo. Nunca coloque aqui segredos, credenciais, CPFs reais ou valores do .env: só NOMES de
variáveis de ambiente.

O script avisa (e termina com código 1) se algum texto não couber na sua caixa de diagrama.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from reportlab.graphics.shapes import Circle, Drawing, Polygon, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (
    BaseDocTemplate, CondPageBreak, Frame, Image, KeepTogether, NextPageTemplate, PageBreak, PageTemplate,
    Paragraph, Spacer, Table, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "docs" / "FLUXO_DO_SISTEMA.pdf"
LOGO = RAIZ / "app" / "static" / "img" / "logo-fedcorp.png"
TITULO = "Fedcorp Fiança — Como o sistema funciona"

FONTE, NEGRITO, ITALICO = "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"

# ---------------------------------------------------------------- cores (sóbrias, boas na impressão)
AZUL = colors.HexColor("#0f4c81")
AZUL_CLARO = colors.HexColor("#e8f0f8")
VERDE = colors.HexColor("#2e6f5e")
VERDE_CLARO = colors.HexColor("#e5f1ed")
CINZA = colors.HexColor("#5b6b7c")
CINZA_CLARO = colors.HexColor("#eef1f4")
AMBAR = colors.HexColor("#9a6512")
AMBAR_CLARO = colors.HexColor("#fbf2e0")
VINHO = colors.HexColor("#9b2c2c")
VINHO_CLARO = colors.HexColor("#f8e8e8")
TEXTO = colors.HexColor("#1d2733")
LINHA = colors.HexColor("#c9d6e3")

ESTILOS_CAIXA = {
    "app": (AZUL, AZUL_CLARO, AZUL),
    "ext": (VERDE, VERDE_CLARO, VERDE),
    "infra": (CINZA, CINZA_CLARO, CINZA),
    "seg": (AMBAR, AMBAR_CLARO, AMBAR),
    "erro": (VINHO, VINHO_CLARO, VINHO),
    "branco": (CINZA, colors.white, TEXTO),
}

AVISOS: list[str] = []


# ================================================================ desenho

def quebrar(texto: str, fonte: str, tam: float, largura: float, onde: str = "") -> list[str]:
    """Quebra o texto em linhas que caibam na largura (respeita \\n)."""
    linhas: list[str] = []
    for paragrafo in texto.split("\n"):
        atual = ""
        for palavra in paragrafo.split(" "):
            teste = f"{atual} {palavra}" if atual else palavra
            if stringWidth(teste, fonte, tam) <= largura:
                atual = teste
                continue
            if atual:
                linhas.append(atual)
            atual = palavra
            if stringWidth(palavra, fonte, tam) > largura:
                AVISOS.append(f"palavra larga demais ({palavra!r}) em {onde!r}")
        linhas.append(atual)
    return linhas


def _texto_centrado(d: Drawing, cx: float, cy: float, largura: float, altura: float, titulo: str, corpo: str,
                    tam: float, cor_titulo, onde: str) -> None:
    tam_t = tam + 0.9
    lt = quebrar(titulo, NEGRITO, tam_t, largura, onde) if titulo else []
    lc = quebrar(corpo, FONTE, tam, largura, onde) if corpo else []
    alt_t, alt_c = tam_t * 1.2, tam * 1.22
    total = len(lt) * alt_t + len(lc) * alt_c + (2.5 if lt and lc else 0)
    if total > altura:
        AVISOS.append(f"texto não cabe ({total:.0f} > {altura:.0f} pt): {onde!r}")
    y = cy + total / 2 - tam_t * 0.95 if lt else cy + total / 2 - tam * 0.95
    for linha in lt:
        d.add(String(cx, y, linha, fontName=NEGRITO, fontSize=tam_t, fillColor=cor_titulo, textAnchor="middle"))
        y -= alt_t
    if lt and lc:
        y -= 2.5
    for linha in lc:
        d.add(String(cx, y, linha, fontName=FONTE, fontSize=tam, fillColor=TEXTO, textAnchor="middle"))
        y -= alt_c


def caixa(d: Drawing, x: float, y: float, w: float, h: float, titulo: str, corpo: str = "", estilo: str = "app",
          tam: float = 7.4, num: str | None = None, tracejada: bool = False) -> tuple[float, float, float, float]:
    """Caixa de cantos arredondados com título em negrito e texto. Devolve (x, y, w, h)."""
    borda, fundo, cor_titulo = ESTILOS_CAIXA[estilo]
    d.add(Rect(x, y, w, h, rx=5, ry=5, fillColor=fundo, strokeColor=borda, strokeWidth=1.1,
               strokeDashArray=[3, 2] if tracejada else None))
    margem = 6
    _texto_centrado(d, x + w / 2, y + h / 2, w - 2 * margem - (10 if num else 0), h - 6, titulo, corpo, tam,
                    cor_titulo, titulo or corpo[:40])
    if num:
        d.add(Circle(x + 1, y + h - 1, 7.5, fillColor=borda, strokeColor=colors.white, strokeWidth=1))
        d.add(String(x + 1, y + h - 3.8, num, fontName=NEGRITO, fontSize=7.5, fillColor=colors.white,
                     textAnchor="middle"))
    return x, y, w, h


def losango(d: Drawing, cx: float, cy: float, w: float, h: float, texto: str, tam: float = 7.2) -> None:
    d.add(Polygon([cx - w / 2, cy, cx, cy + h / 2, cx + w / 2, cy, cx, cy - h / 2],
                  fillColor=AMBAR_CLARO, strokeColor=AMBAR, strokeWidth=1.1))
    _texto_centrado(d, cx, cy, w * 0.62, h * 0.7, "", texto, tam, AMBAR, texto)


def rotulo(d: Drawing, x: float, y: float, texto: str, tam: float = 6.6, cor=TEXTO, fundo=colors.white) -> None:
    linhas = texto.split("\n")
    largura = max(stringWidth(l, FONTE, tam) for l in linhas) + 5
    altura = len(linhas) * tam * 1.18 + 2
    d.add(Rect(x - largura / 2, y - altura / 2, largura, altura, fillColor=fundo, strokeColor=None))
    yy = y + altura / 2 - tam * 1.0
    for linha in linhas:
        d.add(String(x, yy, linha, fontName=FONTE, fontSize=tam, fillColor=cor, textAnchor="middle"))
        yy -= tam * 1.18


def seta(d: Drawing, pontos: list[tuple[float, float]], cor=CINZA, texto: str | None = None,
         pos: tuple[float, float] | None = None, tracejada: bool = False, dupla: bool = False,
         tam: float = 6.6) -> None:
    """Linha (reta ou em cotovelo) com ponta de seta no fim (e no começo, se `dupla`)."""
    comp, meia = 6.5, 3.3

    def ponta(a, b):
        (x1, y1), (x2, y2) = a, b
        dx, dy = x2 - x1, y2 - y1
        n = max((dx * dx + dy * dy) ** 0.5, 0.001)
        ux, uy = dx / n, dy / n
        bx, by = x2 - ux * comp, y2 - uy * comp
        d.add(Polygon([x2, y2, bx - uy * meia, by + ux * meia, bx + uy * meia, by - ux * meia],
                      fillColor=cor, strokeColor=cor, strokeWidth=0.5))
        return bx, by

    pts = list(pontos)
    fim = ponta(pts[-2], pts[-1])
    pts[-1] = fim
    if dupla:
        pts[0] = ponta(pts[1], pts[0])
    plano = [c for p in pts for c in p]
    d.add(PolyLine(plano, strokeColor=cor, strokeWidth=1.15, strokeDashArray=[3.5, 2.5] if tracejada else None))
    if texto:
        if pos is None:
            maior = max(range(len(pontos) - 1),
                        key=lambda i: abs(pontos[i + 1][0] - pontos[i][0]) + abs(pontos[i + 1][1] - pontos[i][1]))
            (x1, y1), (x2, y2) = pontos[maior], pontos[maior + 1]
            pos = ((x1 + x2) / 2, (y1 + y2) / 2)
        rotulo(d, pos[0], pos[1], texto, tam)


def titulo_area(d: Drawing, x: float, y: float, texto: str, cor=CINZA, tam: float = 8.2) -> None:
    d.add(String(x, y, texto, fontName=NEGRITO, fontSize=tam, fillColor=cor))


# ================================================================ estilos de texto

def _estilo(nome, **kw):
    base = dict(fontName=FONTE, fontSize=9.6, leading=13.2, textColor=TEXTO, spaceAfter=5)
    base.update(kw)
    return ParagraphStyle(nome, **base)


E = {
    "capa_t": _estilo("capa_t", fontName=NEGRITO, fontSize=26, leading=31, textColor=AZUL, spaceAfter=10),
    "capa_s": _estilo("capa_s", fontSize=13, leading=18, textColor=CINZA, spaceAfter=6),
    "H1": _estilo("H1", fontName=NEGRITO, fontSize=16, leading=20, textColor=AZUL, spaceBefore=2, spaceAfter=8),
    "H1s": _estilo("H1s", fontName=NEGRITO, fontSize=16, leading=20, textColor=AZUL, spaceAfter=8),
    "H2": _estilo("H2", fontName=NEGRITO, fontSize=12, leading=15, textColor=AZUL, spaceBefore=8, spaceAfter=5),
    "H3": _estilo("H3", fontName=NEGRITO, fontSize=10, leading=13, textColor=TEXTO, spaceBefore=5, spaceAfter=3),
    "p": _estilo("p"),
    "pequeno": _estilo("pequeno", fontSize=8.4, leading=11, textColor=CINZA),
    "item": _estilo("item", leftIndent=12, bulletIndent=2, spaceAfter=2.5),
    "cel": _estilo("cel", fontSize=8.1, leading=10.2, spaceAfter=0),
    "cel_b": _estilo("cel_b", fontName=NEGRITO, fontSize=8.1, leading=10.2, spaceAfter=0),
    "cab": _estilo("cab", fontName=NEGRITO, fontSize=8.3, leading=10.4, textColor=colors.white, spaceAfter=0),
    "legenda": _estilo("legenda", fontSize=8.2, leading=10.5, textColor=CINZA, alignment=TA_CENTER),
    "toc1": _estilo("toc1", fontName=NEGRITO, fontSize=10.5, leading=15, leftIndent=0),
    "toc2": _estilo("toc2", fontSize=9.4, leading=12.5, leftIndent=16),
}


def P(texto: str, estilo: str = "p") -> Paragraph:
    return Paragraph(texto, E[estilo])


def itens(*textos: str) -> list[Paragraph]:
    return [Paragraph(t, E["item"], bulletText="•") for t in textos]


def tabela(cabecalho: list[str], linhas: list[list[str]], larguras: list[float], negrito_1a: bool = True,
           cor=AZUL) -> Table:
    dados = [[Paragraph(c, E["cab"]) for c in cabecalho]]
    for linha in linhas:
        dados.append([Paragraph(v, E["cel_b"] if (i == 0 and negrito_1a) else E["cel"]) for i, v in enumerate(linha)])
    t = Table(dados, colWidths=larguras, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), cor),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f8fb")]),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINHA),
        ("BOX", (0, 0), (-1, -1), 0.6, LINHA),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def quadro(titulo: str, linhas: list[tuple[str, str]], cor=VERDE) -> KeepTogether:
    """Ficha de uma integração: rótulo à esquerda, explicação à direita."""
    dados = [[Paragraph(titulo, E["cab"]), ""]]
    dados += [[Paragraph(r, E["cel_b"]), Paragraph(v, E["cel"])] for r, v in linhas]
    t = Table(dados, colWidths=[110, 395])
    t.setStyle(TableStyle([
        ("SPAN", (0, 0), (-1, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), cor),
        ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#f2f6f9")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINHA),
        ("BOX", (0, 0), (-1, -1), 0.7, cor),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return KeepTogether([t, Spacer(1, 9)])


# ================================================================ diagramas

LARG, ALT = 770, 440  # área de desenho nas páginas em paisagem


def d_legenda() -> Drawing:
    d = Drawing(505, 118)
    caixa(d, 0, 66, 115, 44, "Portal", "código deste sistema", "app")
    caixa(d, 130, 66, 115, 44, "Serviço externo", "seguradora, BigData, e-mail...", "ext")
    caixa(d, 260, 66, 115, 44, "Infraestrutura", "hospedagem, banco de dados", "infra")
    caixa(d, 390, 66, 115, 44, "Proteção", "regra de segurança", "seg")
    caixa(d, 0, 8, 115, 44, "Recusa / bloqueio", "o pedido para aqui", "erro")
    losango(d, 187, 30, 110, 48, "Decisão (sim / não)")
    seta(d, [(262, 38), (372, 38)], texto="caminho normal", pos=(317, 47))
    seta(d, [(262, 18), (372, 18)], tracejada=True, texto="depois / em segundo plano", pos=(317, 27))
    caixa(d, 390, 8, 115, 44, "", "O número no canto da caixa indica a ordem dos passos.", "branco", num="1")
    return d


def d_arquitetura() -> Drawing:
    d = Drawing(LARG, ALT)
    # coluna da esquerda: quem acessa
    caixa(d, 0, 250, 125, 112, "Usuário no navegador",
          "ADMIN, FEDCORP, FINANCEIRO ou CLIENTE. Telas HTML; o app.js faz máscaras, busca de CEP e o sino.", "infra")
    caixa(d, 0, 112, 125, 76, "ViaCEP (externo)",
          "Endereço pelo CEP. Chamado direto do navegador, sem login e sem dado pessoal.", "ext")
    seta(d, [(62, 250), (62, 188)], texto="CEP", pos=(62, 219))
    # hospedagem
    caixa(d, 150, 250, 118, 112, "Render (hospedagem)",
          "Recebe em HTTPS e repassa ao portal. Proxy acrescenta o cabeçalho X-Forwarded-For.", "infra")
    seta(d, [(125, 306), (150, 306)])
    rotulo(d, 137, 318, "HTTPS")
    caixa(d, 150, 30, 118, 120, "Banco de dados",
          "SQLite no computador local; PostgreSQL no Render. Cadastros, cotações, documentos (PDF), fila de "
          "e-mail, auditoria.", "infra")
    # aplicação
    d.add(Rect(292, 8, 258, 428, rx=8, ry=8, fillColor=colors.HexColor("#f7f9fc"), strokeColor=AZUL,
               strokeWidth=1.3))
    titulo_area(d, 302, 422, "Portal: uvicorn + FastAPI (app/main.py)", AZUL, 8.6)
    x, w = 305, 232
    caixa(d, x, 352, w, 58, "Proteções de entrada",
          "IP real, limite de 300 pedidos/min por IP, cabeçalhos de segurança, sessão (cookie assinado).", "seg")
    caixa(d, x, 283, w, 58, "routers/ + templates/ (telas)",
          "Uma rota por tela ou ação. Confere login, perfil e CSRF; monta a página com Jinja2.", "app")
    caixa(d, x, 214, w, 58, "services/ (regras de negócio)",
          "Cotação em paralelo, e-mail, bloqueios, auditoria, retenção, comissões, BigData, SSO.", "app")
    caixa(d, x, 145, w, 58, "seguradoras/ (um adapter por seguradora)",
          "Traduz o pedido para a API de cada seguradora e a resposta para o formato único do portal.", "app")
    caixa(d, x, 22, w, 100, "Tarefas de fundo (sem usuário)",
          "Fila de e-mail: a cada 10 s (EMAIL_WORKER_SEGUNDOS).\nConsulta periódica das cotações pendentes: a "
          "cada 5 min.\nRetenção LGPD: na subida e uma vez por dia.", "app", tracejada=True)
    cx = x + w / 2
    for topo, base in ((352, 341), (283, 272), (214, 203)):
        seta(d, [(cx, topo), (cx, base)])
    seta(d, [(268, 335), (282, 335), (282, 381), (305, 381)])
    rotulo(d, 240, 372, "repassa")
    # serviços externos
    xe, we = 598, 172
    caixa(d, xe, 283, we, 58, "Sistema de Sinistros FedCorp",
          "Entrada sem nova senha (SSO): link de uso único, pedido a cada clique.", "ext")
    caixa(d, xe, 214, we, 58, "BigData (BigDataCorp)",
          "Nome pelo CPF/CNPJ e cidade/UF pelo CEP. Só com a opção ligada na administradora.", "ext")
    caixa(d, xe, 128, we, 76, "Seguradoras",
          "Pottencial: API REST (funciona na homologação). Too: Fiança V2. Junto: conector MCP. Porto, Tokio e "
          "Allianz: pendentes.", "ext")
    caixa(d, xe, 40, we, 70, "Envio de e-mail",
          "Brevo (API HTTPS) ou servidor SMTP. Sem nenhum dos dois: só simula.", "ext")
    seta(d, [(537, 312), (598, 312)], texto="SSO", pos=(567, 320))
    seta(d, [(537, 243), (598, 243)], texto="consulta", pos=(567, 251))
    seta(d, [(537, 174), (598, 174)], texto="OAuth + HTTPS", pos=(567, 182))
    seta(d, [(537, 75), (598, 75)], texto="envia", pos=(567, 83))
    # banco
    seta(d, [(305, 232), (209, 232), (209, 150)], dupla=True)
    rotulo(d, 248, 240, "SQLAlchemy")
    seta(d, [(305, 60), (268, 60)], dupla=True)
    return d


def d_requisicao() -> Drawing:
    d = Drawing(LARG, 330)
    w, h, gap = 138, 110, 20
    xs = [i * (w + gap) for i in range(5)]
    y1, y2 = 205, 25
    passos1 = [
        ("Navegador envia o pedido", "Leva o cookie de sessão e, nos formulários, o campo oculto csrf_token.",
         "infra"),
        ("Proxy do Render", "HTTPS. Acrescenta o IP de quem chamou no cabeçalho X-Forwarded-For.", "infra"),
        ("Contexto do pedido", "Descobre o IP real (protecao/ip.py), o navegador e a rota, para a auditoria.",
         "seg"),
        ("Limite geral", "Mais de 300 pedidos por minuto do mesmo IP: responde 429 (aguarde um minuto).", "seg"),
        ("Sessão", "Cookie assinado com SECRET_KEY; vale 10 horas. Sem sessão válida: volta ao login.", "seg"),
    ]
    passos2 = [
        ("Rota (router)", "O endereço chamado escolhe a função em app/routers/.", "app"),
        ("Conferência do formulário", "Todo POST: confere o csrf_token e recusa links nos campos de texto.", "seg"),
        ("Login e perfil", "usuario_atual e exigir_* conferem quem é e se o perfil pode usar a área (403).",
         "seg"),
        ("Regra de negócio", "services/ faz o trabalho, lê e grava no banco e registra na auditoria.", "app"),
        ("Resposta", "Página HTML (Jinja2) ou JSON em /api/. Volta com X-Frame-Options, nosniff e no-store.",
         "app"),
    ]
    for i, (t, c, e) in enumerate(passos1):
        caixa(d, xs[i], y1, w, h, t, c, e, tam=7.6, num=str(i + 1))
        if i < 4:
            seta(d, [(xs[i] + w, y1 + h / 2), (xs[i + 1], y1 + h / 2)])
    for i, (t, c, e) in enumerate(passos2):
        pos = 4 - i
        caixa(d, xs[pos], y2, w, h, t, c, e, tam=7.6, num=str(i + 6))
        if i < 4:
            seta(d, [(xs[pos], y2 + h / 2), (xs[pos - 1] + w, y2 + h / 2)])
    seta(d, [(xs[4] + w / 2, y1), (xs[4] + w / 2, y2 + h)])
    return d


def d_login() -> Drawing:
    d = Drawing(LARG, ALT)
    cx = 262
    # coluna esquerda
    caixa(d, 0, 372, 165, 50, "1. Abre a tela /login", "O formulário traz um csrf_token oculto.", "app")
    caixa(d, 0, 248, 165, 86, "Antes de qualquer tela",
          "Limite geral: mais de 300 pedidos por minuto do mesmo IP recebem 429. O IP real vem de "
          "protecao/ip.py.", "seg", tracejada=True)
    caixa(d, 0, 118, 165, 82, "Vai para a página pedida",
          "Só endereços internos do portal (evita redirecionar para site de terceiros).", "app")
    caixa(d, 0, 18, 165, 82, "Entrou",
          "Sessão nova com o número do usuário e a marca da senha. Zera os contadores. Auditoria: LOGIN.", "app")
    seta(d, [(82.5, 100), (82.5, 118)])
    # espinha central
    caixa(d, cx - 72, 372, 144, 50, "2. Envia e-mail e senha", "POST /login", "app")
    seta(d, [(165, 397), (cx - 72, 397)])
    losango(d, cx, 300, 150, 66, "csrf_token confere?")
    losango(d, cx, 220, 150, 66, "Este IP está bloqueado?")
    losango(d, cx, 140, 150, 66, "Conta bloqueada (neste IP ou geral)?")
    losango(d, cx, 58, 150, 66, "Conta existe, está ativa e a senha confere (bcrypt)?", tam=6.6)
    seta(d, [(cx, 372), (cx, 333)])
    seta(d, [(cx, 267), (cx, 253)], texto="sim", pos=(cx + 14, 260))
    seta(d, [(cx, 187), (cx, 173)], texto="não", pos=(cx + 14, 180))
    seta(d, [(cx, 107), (cx, 91)], texto="não", pos=(cx + 14, 99))
    seta(d, [(cx - 75, 58), (165, 58)], texto="sim", pos=(176, 66))
    # saídas à direita
    xr, wr = 385, 178
    caixa(d, xr, 276, wr, 48, "Erro 400", "\"Formulário expirado. Recarregue a página.\"", "erro")
    caixa(d, xr, 196, wr, 48, "429: rede bloqueada", "Mostra quantos minutos faltam (cabeçalho Retry-After).",
          "erro")
    caixa(d, xr, 116, wr, 48, "429: conta bloqueada", "\"Aguarde ou redefina a senha.\"", "erro")
    caixa(d, xr, 28, wr, 60, "Conta mais um erro",
          "bloqueios.registrar_erro. Auditoria: LOGIN_RECUSADO (sem a senha digitada).", "seg")
    seta(d, [(cx + 75, 300), (xr, 300)], texto="não", pos=(cx + 92, 308))
    seta(d, [(cx + 75, 220), (xr, 220)], texto="sim", pos=(cx + 92, 228))
    seta(d, [(cx + 75, 140), (xr, 140)], texto="sim", pos=(cx + 92, 148))
    seta(d, [(cx + 75, 58), (xr, 58)], texto="não", pos=(cx + 92, 66))
    # coluna da direita
    xf, wf = 598, 172
    caixa(d, xf, 300, wf, 122, "Limites que criam bloqueio",
          "Conta neste IP: 3 erros em 10 min = 10 min.\nIP: 10 erros em 15 min (qualquer conta, até e-mail sem "
          "cadastro) = 30 min.\nConta geral: 10 erros seguidos, de qualquer IP = 10 min.", "seg", tam=7.1)
    caixa(d, xf, 150, wf, 118, "Atingiu um limite?",
          "Grava o bloqueio (tabela limites ou usuarios.bloqueado_ate), registra LOGIN_BLOQUEADO ou "
          "LOGIN_IP_BLOQUEADO e põe UM alerta na fila de e-mail.", "erro", tam=7.1)
    caixa(d, xf, 18, wf, 100, "Resposta na tela",
          "Sem bloqueio novo: \"E-mail ou senha inválidos\", igual para e-mail inexistente e senha errada (não "
          "revela quem tem cadastro).", "app", tam=7.1)
    seta(d, [(xr + wr, 70), (590, 70), (590, 209), (xf, 209)])
    seta(d, [(xr + wr, 46), (xf, 46)])
    seta(d, [(xf + wf / 2, 300), (xf + wf / 2, 268)], tracejada=True)
    return d


def d_senha() -> Drawing:
    d = Drawing(LARG, 360)
    w, h, gap = 176, 128, 22
    xs = [i * (w + gap) for i in range(4)]
    y1, y2 = 212, 18
    linha1 = [
        ("Esqueci minha senha", "Tela /senha/esqueci. A pessoa digita o e-mail. A resposta na tela é sempre a "
         "mesma, exista ou não o cadastro.", "app"),
        ("Limites contra abuso", "IP bloqueado no login também fica sem o Esqueci. 5 pedidos a cada 15 min por IP "
         "(429). Por e-mail: 3 por hora e 1 a cada 2 min (aceita, mas não envia).", "seg"),
        ("Link de uso único", "Token aleatório de 256 bits; só o hash SHA-256 fica no banco (reset_senha). Vale "
         "1 hora; só o link mais recente vale. Conta com reversão pendente não recebe link.", "seg"),
        ("E-mail na fila", "O e-mail entra na tabela email_fila na mesma gravação; o worker envia pela Brevo ou "
         "SMTP. Corpo apagado da fila depois do envio (sensível).", "app"),
    ]
    linha2 = [
        ("Abre o link", "/senha/redefinir. A página não repassa o endereço (com o token) a outros sites "
         "(Referrer-Policy: no-referrer).", "app"),
        ("Define a nova senha", "Regra única de senha (security.problema_na_senha). Link consumido; os outros "
         "links da conta deixam de valer; as sessões antigas caem.", "seg"),
        ("\"Foi você?\"", "Toda troca de senha manda ao dono um e-mail com os detalhes (IP, navegador, hora) e o "
         "link \"Não fui eu\", que vale 7 dias.", "app"),
        ("\"Não fui eu\"", "/senha/reverter: abrir só mostra a confirmação; confirmar restaura a senha anterior "
         "(ou troca por uma aleatória), derruba as sessões, trava o Esqueci até um ADMIN liberar e avisa a TI "
         "(EMAIL_TI_SEGURANCA).", "erro"),
    ]
    for i, (t, c, e) in enumerate(linha1):
        caixa(d, xs[i], y1, w, h, t, c, e, tam=7.5, num=str(i + 1))
        if i < 3:
            seta(d, [(xs[i] + w, y1 + h / 2), (xs[i + 1], y1 + h / 2)])
    for i, (t, c, e) in enumerate(linha2):
        pos = 3 - i
        caixa(d, xs[pos], y2, w, h, t, c, e, tam=7.5, num=str(i + 5))
        if i < 3:
            seta(d, [(xs[pos], y2 + h / 2), (xs[pos - 1] + w, y2 + h / 2)], tracejada=(i == 2))
    seta(d, [(xs[3] + w / 2, y1), (xs[3] + w / 2, y2 + h)], texto="a pessoa recebe o e-mail",
         pos=(xs[3] + w / 2, (y1 + y2 + h) / 2))
    return d


def d_cotacao() -> Drawing:
    d = Drawing(LARG, ALT)
    w, h, gap = 140, 150, 17.5
    xs = [i * (w + gap) for i in range(5)]
    y1, y2 = 268, 30
    linha1 = [
        ("Formulário \"Nova cotação\"", "Pretendente, imóvel, contrato, valores mensais, coberturas e seguradoras a "
         "consultar. CEP preenche o endereço (ViaCEP; BigData como reserva). /cotacoes/nova", "app"),
        ("Validação no servidor", "CPF/CNPJ, telefone, e-mail, vigência de 1 a 60 meses, múltiplo, desconto OU "
         "agravo. CLIENTE: administradora e corretora vêm do cadastro, não do formulário.", "seg"),
        ("Grava a cotação", "Tabela cotacoes (dados do pretendente e do imóvel, só dígitos em CPF/CEP/telefone; "
         "dinheiro em Decimal). Copia os corretores da administradora.", "infra"),
        ("Dispara as seguradoras", "processar_cotacao: uma thread por seguradora, todas ao mesmo tempo, até 100 s "
         "cada. Usa a conexão da corretora (produção antes de homologação).", "app"),
        ("Escolhe o adapter", "registry.py: simulado (mock) ou real, conforme SEGURADORAS_MODO, "
         "SEGURADORAS_REAIS ou, na Too, as credenciais da conexão.", "app"),
    ]
    linha2 = [
        ("Adapter da seguradora", "Traduz o pedido para a API (índice, coberturas, valores) e a resposta para o "
         "formato único. Guarda o JSON original para auditoria. Falha vira ERRO, sem derrubar as outras.", "ext"),
        ("Resultado por seguradora", "Tabela cotacao_resultados: ACEITA, RECUSADA, EM_ANALISE ou ERRO, com "
         "prêmio, parcelas, LMI e coberturas. EM_ANALISE entra na consulta periódica.", "infra"),
        ("Cards na tela", "Um card por seguradora. \"Alterar e cotar\" refaz só aquela. \"Proposta da "
         "seguradora\" baixa o PDF dela (só respostas reais aceitas).", "app"),
        ("PDF comparativo", "O usuário marca as aceitas; o portal gera o PDF (ReportLab) com comparativo e "
         "coberturas e guarda em Documentos (no banco).", "app"),
        ("Contratação e apólice", "Pagamento + proprietário (/cotacoes/{id}/contratar); e-mail para "
         "EMAIL_CONTRATACAO. Depois: apólice registrada, parcelas e comissões.", "app"),
    ]
    for i, (t, c, e) in enumerate(linha1):
        caixa(d, xs[i], y1, w, h, t, c, e, tam=7.4, num=str(i + 1))
        if i < 4:
            seta(d, [(xs[i] + w, y1 + h / 2), (xs[i + 1], y1 + h / 2)])
    for i, (t, c, e) in enumerate(linha2):
        pos = 4 - i
        caixa(d, xs[pos], y2, w, h, t, c, e, tam=7.4, num=str(i + 6))
        if i < 4:
            seta(d, [(xs[pos], y2 + h / 2), (xs[pos - 1] + w, y2 + h / 2)])
    seta(d, [(xs[4] + w / 2, y1), (xs[4] + w / 2, y2 + h)])
    rotulo(d, xs[4] + w / 2, (y1 + y2 + h) / 2, "pedido no formato único\n(PedidoCotacao)")
    seta(d, [(xs[3] + w / 2, y2 + h), (xs[3] + w / 2, y1)], tracejada=True)
    rotulo(d, xs[3] + w / 2, (y1 + y2 + h) / 2, "Consulta periódica\n(EM_ANALISE)")
    return d


def d_pos_cotacao() -> Drawing:
    d = Drawing(LARG, 400)
    titulo_area(d, 0, 388, "A. Consulta periódica (quando a seguradora responde depois)", AZUL, 9)
    w, h = 140, 88
    y = 270
    xs = [0, 157, 314, 471, 630]
    caixa(d, xs[0], y, w, h, "Tarefa de fundo", "A cada 5 minutos o portal procura resultados com a próxima "
          "consulta vencida (main.py).", "app", num="1", tracejada=True)
    caixa(d, xs[1], y, w, h, "Consulta pelo protocolo", "adapter.consultar(protocolo): pergunta à seguradora sem "
          "criar outra cotação.", "ext", num="2")
    caixa(d, xs[2], y, w, h, "Atualiza o resultado", "Mesmo registro em cotacao_resultados. Próxima consulta em "
          "30 min (configurável).", "infra", num="3")
    losango(d, xs[3] + w / 2, y + h / 2, w, 76, "Mudou a situação ou terminou?")
    caixa(d, xs[4], y, w, h, "Sino de novidades", "Aviso em notificacoes para quem criou a cotação (sem dado "
          "pessoal). Contador em /api/notificacoes/contagem.", "app", num="4")
    for a, b in ((0, 1), (1, 2), (2, 3)):
        seta(d, [(xs[a] + w, y + h / 2), (xs[b], y + h / 2)])
    seta(d, [(xs[3] + w, y + h / 2), (xs[4], y + h / 2)], texto="sim", pos=(xs[3] + w + 9, y + h / 2 + 8))
    seta(d, [(xs[3] + w / 2, y + 6), (xs[3] + w / 2, y - 22), (xs[0] + w / 2, y - 22), (xs[0] + w / 2, y)],
         tracejada=True, texto="não: espera a próxima rodada", pos=(xs[1] + w / 2, y - 22))
    caixa(d, xs[4], y - 70, w, 52, "Prazo máximo", "Depois de 7 dias (CONSULTA_PERIODICA_DIAS) o portal desiste e "
          "avisa no sino.", "seg", tam=7)

    titulo_area(d, 0, 176, "B. Depois que uma seguradora aceita", AZUL, 9)
    y = 28
    w2, h2 = 140, 132
    caixa(d, xs[0], y, w2, h2, "Contratação", "Seguradora escolhida, forma de pagamento e parcelas, dados do "
          "proprietário (locador). Pode mudar até a apólice ser registrada. Tabela contratacoes.", "app", num="1")
    caixa(d, xs[1], y, w2, h2, "Aviso da contratação", "E-mail com os dados para EMAIL_CONTRATACAO, pela fila, "
          "marcado como sensível. A consulta completa fica em \"Visualizar proposta\".", "app", num="2")
    caixa(d, xs[2], y, w2, h2, "Registro da apólice", "A equipe registra a apólice emitida (número, prêmio, prêmio "
          "líquido, vigência). Tabela apolices; renovação aponta para a apólice anterior.", "infra", num="3")
    caixa(d, xs[3], y, w2, h2, "Parcelas", "O prêmio é dividido em parcelas (tabela parcelas). A baixa hoje é "
          "manual; antecipação da seguradora libera todas.", "infra", num="4")
    caixa(d, xs[4], y, w2, h2, "Comissões a pagar", "Sempre sobre o PRÊMIO LÍQUIDO, dividida pelas parcelas. "
          "Situação: PREVISTA, depois LIBERADA (parcela paga), depois PAGA. Tabela comissoes_pagar.", "app",
          num="5")
    for a in range(4):
        seta(d, [(xs[a] + w2, y + h2 / 2), (xs[a + 1], y + h2 / 2)])
    return d


def d_integracoes() -> Drawing:
    d = Drawing(LARG, ALT)
    # portal no centro
    pcx, pcy = 385, 222
    caixa(d, pcx - 95, pcy - 62, 190, 124, "Portal Fedcorp Fiança",
          "Servidor FastAPI. Todas as chamadas externas saem do servidor, exceto o ViaCEP (sai do navegador).",
          "app", tam=7.8)
    caixa(d, pcx - 95, 18, 190, 92, "Cofre das credenciais",
          "No banco, criptografadas com Fernet (FERNET_KEY): segredos das seguradoras, tokens da Junto, chave do "
          "Sinistros. Nas variáveis de ambiente: BigData, Brevo, SMTP.", "seg", tam=7.2)
    seta(d, [(pcx, 110), (pcx, pcy - 62)], dupla=True)
    W, H = 205, 72
    esquerda = [
        (360, "Too Seguros", "OAuth client_credentials (Basic client_id:secret). Fiança V2: ficha, análise de "
         "crédito, cotação. Aguarda credenciais."),
        (272, "Pottencial", "OAuth client credentials (Basic). Chamadas com cabeçalhos client_id e access_token. "
         "Cotação funcionando na homologação."),
        (184, "Junto Seguros (conector MCP)", "OAuth 2.1: registro dinâmico + login no navegador com PKCE. "
         "Cotação de fiança bloqueada na Junto."),
        (96, "Porto, Tokio Marine e Allianz", "Ainda sem integração real: respondem ERRO com mensagem clara (ou "
         "simulado no modo mock)."),
    ]
    direita = [
        (360, "ViaCEP", "Sem autenticação. O navegador pergunta o endereço de um CEP; nenhum dado pessoal vai "
         "junto."),
        (272, "BigData (BigDataCorp)", "Cabeçalhos AccessToken e TokenId (BIGDATA_*). Nome pelo CPF/CNPJ, cidade "
         "pelo CEP. 60 consultas/h por usuário."),
        (184, "Sistema de Sinistros FedCorp", "Cabeçalho X-API-Key (chave da administradora). Devolve link de "
         "entrada que vale 60 s e uma vez."),
        (96, "Brevo ou SMTP (e-mail)", "Brevo: chave BREVO_API_KEY (HTTPS). SMTP: SMTP_USER e SMTP_PASSWORD. "
         "Até 8 tentativas por mensagem."),
    ]
    for y, t, c in esquerda:
        caixa(d, 0, y, W, H, t, c, "ext" if "Porto" not in t else "branco", tam=7.1)
        seta(d, [(W, y + H / 2), (pcx - 95, pcy + (y + H / 2 - pcy) * 0.45)], dupla=True,
             tracejada="Porto" in t)
    for y, t, c in direita:
        caixa(d, LARG - W, y, W, H, t, c, "ext", tam=7.1)
        if t != "ViaCEP":
            seta(d, [(LARG - W, y + H / 2), (pcx + 95, pcy + (y + H / 2 - pcy) * 0.45)], dupla=True)
    caixa(d, pcx - 95, 372, 190, 56, "Navegador do usuário",
          "Usa as APIs internas /api/consultas/* e /api/notificacoes/contagem com a sessão.", "infra", tam=7.2)
    seta(d, [(pcx, 372), (pcx, pcy + 62)], dupla=True, texto="sessão + CSRF", pos=(pcx, 351))
    seta(d, [(pcx + 95, 396), (LARG - W, 396)], tracejada=True, texto="CEP (direto do navegador)",
         pos=((pcx + 95 + LARG - W) / 2, 404))
    return d


def d_fontes() -> Drawing:
    d = Drawing(LARG, ALT)
    W, H = 175, 58
    origem = [
        ("Usuário digitando", "Formulários: cotação, contratação, cadastros, sinistros, apólice, baixas."),
        ("ViaCEP e BigData", "Endereço pelo CEP; nome pelo CPF/CNPJ (preenchem campos, o usuário confere)."),
        ("Seguradoras", "Aceite ou recusa, prêmio, parcelas, LMI, coberturas, protocolo e PDFs."),
        ("Planilhas (.xlsx/.csv)", "Importação de administradoras e corretores (conferidas antes de ler)."),
        ("Arquivos enviados", "Proposta e apólice anexadas: PDF, PNG ou JPG até 10 MB (conferidos)."),
        ("Variáveis de ambiente", "Configuração do servidor: banco, chaves, e-mail, prazos (só nomes aqui)."),
    ]
    destino = [
        ("Telas e cards", "Painel, lista de cotações, cards por seguradora, relatórios, contas a pagar."),
        ("Documentos (PDF)", "PDF comparativo, proposta da seguradora e anexos, guardados no banco."),
        ("Seguradoras", "O pedido de cotação no formato de cada uma (dados do pretendente e do imóvel)."),
        ("E-mails", "Acesso, \"Foi você?\", alertas de segurança e aviso de contratação, pela fila."),
        ("Sistema de Sinistros", "Só o e-mail do usuário logado e o destino, para gerar o link de entrada."),
        ("Auditoria", "Quem fez o quê, quando e de onde; nunca o dado pessoal em si."),
    ]
    titulo_area(d, 0, 428, "DE ONDE VEM", VERDE, 9)
    titulo_area(d, LARG - W, 428, "PARA ONDE VAI", VERDE, 9)
    ys = [356 - i * 68 for i in range(6)]
    for y, (t, c) in zip(ys, origem):
        caixa(d, 0, y, W, H, t, c, "ext" if t in ("ViaCEP e BigData", "Seguradoras") else "infra", tam=7.1)
    for y, (t, c) in zip(ys, destino):
        caixa(d, LARG - W, y, W, H, t, c, "ext" if t in ("Seguradoras", "Sistema de Sinistros") else "app",
              tam=7.1)
    # centro
    caixa(d, 255, 262, 260, 112, "Portal: valida e aplica as regras",
          "Confere tudo no servidor (CPF/CNPJ, valores, perfil). CLIENTE só vê e grava dados da própria "
          "administradora. Formata só na exibição.", "app", tam=7.6)
    caixa(d, 255, 60, 260, 150, "Banco de dados (fonte da verdade)",
          "CPF, CNPJ, CEP e telefone só com dígitos; dinheiro em Decimal; datas em UTC (exibidas no horário de "
          "Brasília). Segredos criptografados. Documentos em bytes. Depois do prazo de retenção, a cotação é "
          "anonimizada.", "infra", tam=7.6)
    seta(d, [(385, 262), (385, 210)], dupla=True)
    for y in ys:
        seta(d, [(W, y + H / 2), (255, 318 + (y + H / 2 - 215) * 0.3)])
        seta(d, [(515, 318 + (y + H / 2 - 215) * 0.3), (LARG - W, y + H / 2)])
    return d


def d_seguranca() -> Drawing:
    d = Drawing(LARG, ALT)
    colunas = [
        ("1. Na entrada", "seg", [
            ("IP real", "X-Forwarded-For lido da direita para a esquerda, pulando proxies (protecao/ip.py)."),
            ("Limite geral", "300 pedidos por minuto por IP (configurável)."),
            ("Bloqueios do login", "Conta neste IP, IP e conta geral, com alerta por e-mail."),
            ("CSRF e links", "Todo POST confere o token; texto com link ou site é recusado."),
            ("Arquivos", "Tipo pelo conteúdo; sem executável, macro ou PDF com JavaScript."),
        ]),
        ("2. Durante o uso", "app", [
            ("Perfis", "exigir_* em cada rota; o menu usa as mesmas listas (app/enums.py)."),
            ("CLIENTE", "Só a própria administradora; o resto responde 404."),
            ("Sessão", "Cai se a senha mudar (marca da senha) ou após 10 h."),
            ("Telas de cotação", "Cópia e impressão desabilitadas; marca d'água opcional (MARCA_DAGUA)."),
        ]),
        ("3. Ao guardar", "infra", [
            ("Fernet", "Segredos das seguradoras, tokens da Junto e chave do Sinistros."),
            ("bcrypt", "Senhas dos usuários (não dá para ler de volta)."),
            ("Hash de tokens", "Links de e-mail: só o SHA-256 no banco."),
            ("Formato", "Documentos só com dígitos; dinheiro em Decimal."),
        ]),
        ("4. Ao registrar", "seg", [
            ("Auditoria", "Ação, quem, IP, rota, resultado e NOMES dos campos; nunca o dado."),
            ("Consultas externas", "BigData com documento mascarado."),
            ("Seguradoras", "Eventos de token com client_id mascarado (4 últimos)."),
            ("Logs", "Sem CPF, token, senha ou corpo de e-mail."),
        ]),
        ("5. Ao responder", "app", [
            ("Cabeçalhos", "X-Frame-Options DENY, nosniff, Referrer-Policy."),
            ("Sem cache", "Cache-Control: no-store nas páginas."),
            ("Links com token", "Referrer-Policy: no-referrer."),
            ("Mensagens neutras", "Login e Esqueci não revelam quem tem cadastro."),
        ]),
        ("6. Com o tempo", "erro", [
            ("Retenção diária", "Cotações anonimizadas após RETENCAO_COTACOES_DIAS (5 anos)."),
            ("Logs", "Auditoria e consultas saem após RETENCAO_LOGS_DIAS (5 anos)."),
            ("A pedido do titular", "ADMIN anonimiza uma cotação na hora."),
            ("E-mail sensível", "Corpo apagado da fila depois do envio."),
        ]),
    ]
    w, gap = 120, 10
    for i, (titulo, estilo, blocos) in enumerate(colunas):
        x = i * (w + gap)
        caixa(d, x, 396, w, 36, titulo, "", estilo, tam=8.6)
        altura = 372 / len(blocos) - 8
        for j, (t, c) in enumerate(blocos):
            y = 388 - (j + 1) * (altura + 8)
            caixa(d, x, y, w, altura, t, c, "branco", tam=7.1)
        if i < len(colunas) - 1:
            seta(d, [(x + w, 414), (x + w + gap, 414)])
    return d


# ================================================================ conteúdo

def capa(story: list) -> None:
    story.append(Spacer(1, 70))
    if LOGO.exists():
        largura, altura = ImageReader(str(LOGO)).getSize()
        story.append(Image(str(LOGO), width=170, height=170 * altura / largura, hAlign="LEFT"))
        story.append(Spacer(1, 30))
    story.append(P("Fedcorp Fiança", "capa_t"))
    story.append(P("Como o sistema funciona", "capa_t"))
    story.append(P("Fluxos, integrações, fontes de dados, segurança, arquivos e bibliotecas — explicados em "
                   "linguagem simples, com diagramas.", "capa_s"))
    story.append(Spacer(1, 20))
    story.append(P(f"Gerado em {date.today():%d/%m/%Y} por <b>scripts/gerar_fluxo_sistema.py</b>.", "pequeno"))
    story.append(P("Público: gestores, analistas e programadores que estão chegando ao projeto. Não é preciso "
                   "saber programar para ler as seções 1 a 6; a seção 7 é o mapa técnico.", "pequeno"))
    story.append(P("Este documento não contém senhas, chaves, tokens, CPFs reais nem conteúdo do arquivo .env: "
                   "só os NOMES das variáveis de ambiente.", "pequeno"))
    story.append(PageBreak())
    story.append(P("Sumário", "H1s"))
    toc = TableOfContents()
    toc.levelStyles = [E["toc1"], E["toc2"]]
    toc.dotsMinLevel = 0
    story.append(toc)
    story.append(PageBreak())
    story.append(P("Como ler os diagramas", "H1"))
    story.append(P("Cada diagrama é lido da esquerda para a direita e de cima para baixo, seguindo as setas. "
                   "As cores dizem de quem é cada peça:"))
    story.append(d_legenda())
    story.append(Spacer(1, 6))
    story.append(P("Termos que aparecem o tempo todo", "H3"))
    story += itens(
        "<b>Servidor</b>: o computador (no Render) onde o portal roda. O <b>navegador</b> é o programa do usuário "
        "(Chrome, Edge...).",
        "<b>Rota</b>: um endereço do portal, como /login ou /cotacoes/nova. Cada rota é uma função em Python.",
        "<b>API</b>: uma porta para um programa conversar com outro sem tela. As seguradoras têm APIs; o portal "
        "conversa com elas pela internet.",
        "<b>Banco de dados</b>: onde tudo fica guardado em tabelas (como planilhas ligadas entre si).",
        "<b>Adapter</b>: o \"tradutor\" de cada seguradora. O portal fala uma língua só; o adapter traduz para a "
        "API daquela seguradora e traduz a resposta de volta.",
        "O glossário completo está no fim (seção 8).",
    )


def secao_visao_geral(story: list) -> None:
    story.append(PageBreak())
    story.append(P("1. Visão geral", "H1"))
    story.append(P("1.1 O que o sistema faz", "H2"))
    story.append(P("O Fedcorp Fiança é um portal na internet para <b>cotar seguro fiança locatícia</b> (o seguro "
                   "que substitui o fiador no aluguel) em várias seguradoras ao mesmo tempo. O mesmo pedido vai, "
                   "em paralelo, a até 6 seguradoras: Porto Seguro, Too Seguros, Pottencial, Tokio Marine, Junto "
                   "Seguros e Allianz. O usuário compara as respostas, gera um PDF comparativo, pede a contratação "
                   "e, depois, a equipe registra a apólice, as parcelas e as comissões."))
    story += itens(
        "<b>Nova cotação</b> (prioridade): um formulário, várias seguradoras consultadas ao mesmo tempo.",
        "<b>Consultas</b>: lista e filtra cotações por CPF, administradora, situação e período.",
        "<b>Documentos</b>: PDFs gerados pelo portal, propostas das seguradoras e arquivos anexados.",
        "<b>Cadastros</b>: administradoras (imobiliárias), corretoras e suas conexões com as seguradoras, "
        "usuários, gerentes comerciais e corretores.",
        "<b>Financeiro e relatórios</b>: apólices, parcelas, contas a pagar (comissões), produção e apólices "
        "a vencer.",
        "<b>Sinistros</b>: registro ligado a uma apólice e entrada sem nova senha no Sistema de Sinistros FedCorp.",
    )
    story.append(P("Situação das integrações hoje: a <b>Pottencial</b> cota e consulta na homologação; a <b>Too</b> "
                   "está programada e aguarda as credenciais; a <b>Junto</b> conecta, mas a Junto ainda não oferece "
                   "a cotação de fiança no conector; <b>Porto, Tokio e Allianz</b> aguardam a documentação. Por "
                   "padrão (SEGURADORAS_MODO=mock) as respostas são <b>simuladas</b> e sempre iguais para o mesmo "
                   "CPF (CPF terminado em 00: todas recusam)."))
    story.append(P("1.2 Quem usa (perfis)", "H2"))
    story.append(tabela(
        ["Perfil", "Quem é", "O que pode fazer"],
        [["ADMIN", "TI e gestão Fedcorp", "Tudo: fiança, cadastros (inclusive conexões com seguradoras e usuários), "
          "financeiro, relatórios, administrativo (auditoria, bloqueios, fila de e-mails) e sinistros."],
         ["FEDCORP", "Operadores Fedcorp", "Fiança de qualquer administradora, cadastros só para consulta, relatórios "
          "e sinistros. Registra a apólice, mas não vê comissões. Sem Financeiro e sem Administrativo."],
         ["FINANCEIRO", "Equipe financeira", "Só Financeiro e Relatórios. Não vê cotações, cadastros nem sinistros. "
          "A tela inicial é o contas a pagar."],
         ["CLIENTE", "Usuário da administradora", "Fiança e sinistros só da própria administradora, e o cadastro "
          "dos usuários Cliente dela. Administradora e corretora vêm do cadastro, nunca do formulário."]],
        [70, 105, 330]))
    story.append(Spacer(1, 6))
    story.append(P("As listas de quem acessa cada área ficam em <b>app/enums.py</b> (PERFIS_OPERACAO, "
                   "PERFIS_CADASTROS, PERFIS_FINANCEIRO, PERFIS_RELATORIOS, PERFIS_GESTAO_USUARIOS). O menu e as "
                   "rotas usam as mesmas listas, e o teste tests/test_perfis.py confere a matriz inteira."))
    story.append(P("Como ler o diagrama de arquitetura (próxima página)", "H3"))
    story += itens(
        "<b>Navegador</b>: o usuário abre o portal. Telas são HTML simples montadas no servidor; o arquivo "
        "app/static/app.js só ajuda (máscaras, CEP, total mensal, sino).",
        "<b>Render</b>: a hospedagem. Recebe o acesso em HTTPS e repassa ao portal.",
        "<b>Portal</b>: o programa em Python. As camadas são: proteções de entrada, <b>routers</b> (rotas e "
        "telas), <b>services</b> (regras de negócio) e <b>seguradoras</b> (adapters). As regras ficam em services/ e "
        "seguradoras/, separadas das telas, porque o portal será incorporado a um projeto maior.",
        "<b>Tarefas de fundo</b>: rodam sozinhas dentro do portal, sem ninguém clicar: envio da fila de e-mail, "
        "consulta periódica das cotações pendentes e limpeza de dados antigos (retenção LGPD).",
        "<b>Banco de dados</b>: SQLite no computador do programador; PostgreSQL no Render. Os PDFs também ficam no "
        "banco, porque o disco do Render é apagado a cada publicação.",
        "<b>Serviços externos</b>: seguradoras, BigData, envio de e-mail, Sistema de Sinistros e ViaCEP.",
    )
    story.append(NextPageTemplate("paisagem"))
    story.append(PageBreak())
    story.append(P("1.3 Diagrama de arquitetura", "H2"))
    story.append(d_arquitetura())
    story.append(P("Setas cheias: chamadas feitas durante o uso. Caixa tracejada: tarefas que rodam sozinhas. "
                   "As setas duplas indicam leitura e gravação.", "legenda"))
    story.append(PageBreak())
    story.append(P("1.4 O caminho de um pedido dentro do portal", "H2"))
    story.append(P("Tudo o que o usuário faz (abrir uma tela, enviar um formulário) é um <b>pedido</b> (requisição) "
                   "que passa por estas etapas, nesta ordem. As etapas em amarelo são proteções: qualquer uma delas "
                   "pode parar o pedido antes de chegar à regra de negócio."))
    story.append(d_requisicao())
    story.append(P("Ordem conferida em app/main.py (middlewares) e app/security.py (validar_csrf, usuario_atual, "
                   "exigir_*). Os endereços /static (imagens, CSS, JS) e /healthz não contam no limite geral.",
                   "legenda"))


def secao_login(story: list) -> None:
    story.append(PageBreak())
    story.append(P("2. Login, senha e permissões", "H1"))
    story.append(P("2.1 Fluxo do login", "H2"))
    story.append(d_login())
    story.append(P("Código: app/routers/auth.py (rota /login), app/services/bloqueios.py (contagem e bloqueios), "
                   "app/services/limites.py (contadores no banco), app/security.py (bcrypt, CSRF, sessão).",
                   "legenda"))
    story.append(NextPageTemplate("retrato"))
    story.append(PageBreak())
    story.append(P("2.2 Regras de bloqueio e limites", "H2"))
    story.append(P("Os números abaixo estão no código (app/services/bloqueios.py, app/routers/auth.py e "
                   "app/main.py). Cada bloqueio gera <b>um</b> alerta, nunca um por tentativa, e nenhum alerta leva a "
                   "senha digitada. Os contadores ficam na tabela <b>limites</b> do banco (valem mesmo se o servidor "
                   "reiniciar); o limite geral fica na memória."))
    story.append(tabela(
        ["Regra", "Quando dispara", "Bloqueia o quê e por quanto tempo", "Quem é avisado por e-mail"],
        [["Limite geral", "Mais de 300 pedidos em 1 minuto do mesmo IP (LIMITE_REQUISICOES_MINUTO; 0 desliga).",
          "Qualquer tela do portal até o minuto acabar (resposta 429).", "Ninguém."],
         ["Conta neste IP", "3 senhas erradas para a mesma conta, do mesmo IP, em 10 minutos.",
          "Só aquela conta, só naquele IP, por 10 minutos. Ninguém consegue travar a conta de outra pessoa de "
          "longe.", "O dono da conta."],
         ["IP", "10 senhas erradas em 15 minutos, em qualquer conta, cadastrada ou não.",
          "O IP inteiro, no login e no \"Esqueci minha senha\", por 30 minutos.",
          "TI (EMAIL_TI_SEGURANCA), todos os ADMIN ativos e os donos das contas tentadas."],
         ["Conta (geral)", "10 senhas erradas seguidas, de qualquer IP.",
          "A conta em todo lugar, por 10 minutos (usuarios.bloqueado_ate).", "O dono, a TI e os ADMIN."],
         ["Esqueci minha senha", "5 pedidos em 15 min por IP; 3 por hora e 1 a cada 2 min por e-mail.",
          "Por IP: 429. Por e-mail: a tela responde igual, mas nada é enviado.", "Ninguém."],
         ["Redefinir / Não fui eu", "10 tentativas em 15 min por IP, em cada tela.", "Aquela tela, até a janela "
          "acabar (429).", "Ninguém."]],
        [72, 140, 158, 135]))
    story.append(Spacer(1, 6))
    story += itens(
        "<b>Desbloquear antes do prazo</b>: um ADMIN usa Administrativo &gt; Bloqueios de acesso "
        "(/administrativo/bloqueios) ou o botão Desbloquear no cadastro do usuário.",
        "<b>IP real</b>: atrás do proxy, o IP do usuário vem no cabeçalho X-Forwarded-For. O portal lê a lista da "
        "direita para a esquerda e pula os proxies conhecidos (redes internas e faixas do Cloudflare), porque o "
        "começo da lista pode ter sido inventado por quem ataca (app/protecao/ip.py). Variáveis opcionais: "
        "IP_CABECALHO_CONFIAVEL e IP_PROXIES_EXTRAS.",
        "<b>Mesma mensagem</b> para e-mail inexistente e senha errada: o login não revela quem tem cadastro.",
    )
    story.append(P("2.3 Sessão e CSRF em palavras simples", "H2"))
    story += itens(
        "<b>Sessão</b>: depois do login, o navegador guarda um cookie <b>assinado</b> com a chave SECRET_KEY "
        "(biblioteca itsdangerous). Ele diz quem é o usuário e vale 10 horas. Se alguém alterar o cookie, a "
        "assinatura não confere e o portal pede login de novo. SESSION_HTTPS_ONLY faz o cookie só trafegar em "
        "HTTPS.",
        "<b>Marca da senha</b>: a sessão guarda uma \"impressão digital\" da senha atual. Trocou a senha, todas as "
        "sessões antigas daquele usuário caem sozinhas.",
        "<b>CSRF</b> (falsificação de pedido entre sites): cada formulário leva um código secreto (csrf_token) "
        "guardado na sessão. Um site malicioso não conhece esse código, então não consegue enviar formulários "
        "em nome do usuário. Sem o código certo, o portal responde 400.",
        "<b>Links recusados</b>: na mesma conferência, nenhum campo de texto aceita link ou endereço de site "
        "(security.recusar_links e app/protecao/links.py), para ninguém usar o portal para espalhar link de golpe "
        "por e-mail. Ficam de fora os campos que precisam de endereço: URLs das APIs, Extras da conexão, e-mail e "
        "senha.",
    )
    story.append(P("2.4 Quem acessa cada área", "H2"))
    story.append(tabela(
        ["Área", "ADMIN", "FEDCORP", "FINANCEIRO", "CLIENTE"],
        [["Fiança locatícia (cotações, documentos)", "sim", "sim", "não", "só da própria administradora"],
         ["Sinistros", "sim", "sim", "não", "só da própria administradora"],
         ["Cadastros", "sim (altera)", "só consulta", "não", "só usuários Cliente da sua administradora"],
         ["Conexões com seguradoras (credenciais)", "sim", "não", "não", "não"],
         ["Financeiro (apólices, parcelas, contas a pagar)", "sim", "não (registra a apólice)", "sim", "não"],
         ["Relatórios", "sim", "sim", "sim", "não"],
         ["Administrativo (auditoria, bloqueios, fila de e-mails)", "sim", "não", "não", "não"]],
        [160, 60, 85, 65, 135]))
    story.append(P("Cotação ou documento de outra administradora responde 404 (não encontrado) para o CLIENTE: o "
                   "portal não confirma nem que existe. As credenciais das seguradoras nunca voltam para a tela.",
                   "pequeno"))
    story.append(NextPageTemplate("paisagem"))
    story.append(PageBreak())
    story.append(P("2.5 \"Esqueci minha senha\", \"Foi você?\" e \"Não fui eu\"", "H2"))
    story.append(P("Os mesmos links servem para o primeiro acesso: ao criar um usuário, ele recebe um e-mail de "
                   "boas-vindas com um link para definir a senha (vale 48 horas). Código: app/routers/auth.py e "
                   "app/services/acesso.py."))
    story.append(d_senha())


def secao_cotacao(story: list) -> None:
    story.append(PageBreak())
    story.append(P("3. Cotação: do formulário à apólice", "H1"))
    story.append(P("3.1 Fluxo da cotação", "H2"))
    story.append(d_cotacao())
    story.append(P("Código: app/routers/cotacoes.py (telas), app/services/cotacao_service.py (envio em paralelo), "
                   "app/seguradoras/registry.py (escolha do adapter), app/seguradoras/&lt;seguradora&gt;/adapter.py, "
                   "app/services/pdf_cotacao.py (PDF).", "legenda"))
    story.append(PageBreak())
    story.append(P("3.2 Consulta periódica, contratação, apólice e comissões", "H2"))
    story.append(d_pos_cotacao())
    story.append(NextPageTemplate("retrato"))
    story.append(PageBreak())
    story.append(P("3.3 Simulado ou real: quem decide", "H2"))
    story += itens(
        "<b>SEGURADORAS_MODO=mock</b> (padrão): todas respondem pelo simulador (app/seguradoras/mock.py). Os "
        "valores são fictícios e determinísticos: o mesmo CPF dá sempre o mesmo resultado; CPF terminado em 00 faz "
        "todas recusarem. O card mostra que a resposta é simulada.",
        "<b>SEGURADORAS_MODO=real</b>: todas usam a integração real. Seguradora sem integração pronta responde "
        "ERRO com mensagem clara, sem derrubar as outras.",
        "<b>SEGURADORAS_REAIS=POTTENCIAL</b> (exemplo): só as seguradoras listadas vão para a API real; as demais "
        "seguem simuladas. É assim que a Pottencial é testada na homologação.",
        "<b>Too</b>: basta o ADMIN cadastrar Client ID e Client secret na conexão da corretora para as cotações "
        "daquela corretora irem à Too (real_com_credencial), sem mexer no servidor.",
        "<b>Conexão usada</b>: a da corretora da cotação. Se houver conexão de PRODUÇÃO e de HOMOLOGAÇÃO, vale a de "
        "produção. Ambiente desativado no cadastro da seguradora não é usado.",
    )
    story.append(P("3.4 Regras que valem em toda cotação", "H2"))
    story += itens(
        "Cada seguradora tem até <b>100 segundos</b> para responder (a Pottencial leva de 40 a 52 s na "
        "homologação). Passou disso, o card mostra ERRO \"Tempo esgotado\".",
        "<b>Desconto ou agravo</b>, nunca os dois. Em branco, vale o desconto cadastrado para cada seguradora "
        "(Cadastros comerciais). A comissão da corretora também vem desse cadastro.",
        "<b>Alterar e cotar</b> muda as condições de uma seguradora só e guarda apenas o que difere da cotação "
        "(parametros_seguradoras[&lt;SEG&gt;][\"ajustes\"]). Fica bloqueado com contratação pedida para aquela "
        "seguradora, apólice registrada ou cotação anonimizada.",
        "<b>Dados exigidos pela Pottencial e pela Too</b>: blocos no fim do formulário, só com a seguradora "
        "marcada (pottencial/formulario.py e too/formulario.py).",
        "<b>Comissão</b> sempre sobre o prêmio líquido, dividida pelas parcelas. Repasse acima da comissão da "
        "seguradora gera só um ALERTA. Comissão do gerente = (recebido menos pago) vezes o % no período.",
        "<b>Apólice vencida sem renovação</b> trava a tela até alguém declarar que não será renovada "
        "(apolice_nao_renovacoes).",
    )


def secao_apis(story: list) -> None:
    story.append(NextPageTemplate("paisagem"))
    story.append(PageBreak())
    story.append(P("4. Acessos por API e integrações", "H1"))
    story.append(P("4.1 Mapa das integrações", "H2"))
    story.append(d_integracoes())
    story.append(P("Seta tracejada: integração ainda não real (Porto, Tokio, Allianz) ou chamada feita pelo "
                   "navegador (ViaCEP). Toda autenticação com as seguradoras vai para a auditoria.", "legenda"))
    story.append(NextPageTemplate("retrato"))
    story.append(PageBreak())
    story.append(P("4.2 Ficha de cada integração", "H2"))
    story.append(P("Em todas: segredos nunca aparecem na tela, no log nem na auditoria. Quando uma credencial muda, a "
                   "auditoria registra só os <b>nomes</b> dos campos alterados. Os eventos de autenticação das "
                   "seguradoras (TOKEN_OBTIDO, TOKEN_RENOVADO, TOKEN_RECUSADO, TOKEN_FALHA, CLIENTE_REGISTRADO) "
                   "saem de app/seguradoras/eventos.py e são gravados por services/auditoria.py, com o servidor, o "
                   "client_id mascarado (só os 4 últimos caracteres), o código HTTP, o tempo e quem disparou."))
    cred_seg = ("Banco, tabela credenciais_seguradora (uma por corretora, seguradora e ambiente): client_id em texto; "
                "<b>client_secret criptografado com Fernet</b>; Extras em JSON criptografado. Só ADMIN edita. "
                "O token de acesso fica só na memória do servidor.")
    story.append(quadro("Too Seguros — Fiança Locatícia V2", [
        ("Para que serve", "Ficha do pretendente, análise de crédito, situação e, depois de aprovada, a cotação com "
         "as formas de pagamento. A consulta periódica acompanha pelo número da proposta. PDF da cotação e da "
         "proposta."),
        ("Como autentica", "OAuth 2.0 client_credentials: POST /authentication com Basic base64(client_id:secret). "
         "Usa o MENOR dos dois prazos que a Too devolve e renova 5 minutos antes; renova também em 401."),
        ("Credenciais", cred_seg),
        ("Arquivos", "app/seguradoras/too/ (adapter.py, api.py, formulario.py, cliente/auth.py, cliente/client.py)."),
        ("Auditoria", "Eventos de token; mudança de credencial (nomes dos campos); resposta original em "
         "cotacao_resultados.resposta_bruta. POST nunca é repetido sozinho."),
        ("Situação", "Programada; aguarda as credenciais de homologação. Produção desativada até a homologação "
         "terminar. Homologação da Too: segunda a sexta, 8h30 às 20h."),
    ]))
    story.append(quadro("Pottencial — API REST de Fiança Locatícia", [
        ("Para que serve", "Cotação (sempre no plano Traditional), consulta periódica pelo quoteId e minuta ou "
         "proposta em PDF."),
        ("Como autentica", "POST /oauth/v3/access-token com Basic client_id:client_secret (resposta 201). As "
         "chamadas levam os cabeçalhos client_id e access_token. 401: renova e tenta uma vez. GET repete em "
         "429/5xx; POST e PUT nunca repetem sozinhos (criariam outra cotação)."),
        ("Credenciais", cred_seg + " Extras: estipulante_cnpj e comissao_por_multiplo."),
        ("Arquivos", "app/seguradoras/pottencial/ (cliente.py, adapter.py, formulario.py, referencia/)."),
        ("Auditoria", "Eventos de token; resposta original guardada; o log só tem método, caminho e status."),
        ("Situação", "Cotação e consulta funcionando na homologação (api-hml). Faltam as etapas de contratação "
         "(locador, biometria, proposta, emissão) e as credenciais de produção."),
    ]))
    story.append(quadro("Junto Seguros — conector MCP", [
        ("Para que serve", "Conector de seguro garantia (JSON-RPC sobre HTTP). O portal lista e chama as "
         "\"ferramentas\" do conector."),
        ("Como autentica", "Não aceita client_credentials. OAuth 2.1 com registro dinâmico do cliente (DCR) e "
         "authorization_code com PKCE: um ADMIN clica em \"Conectar\" (Cadastros &gt; Seguradoras &gt; Junto), faz "
         "login na Junto e volta por /cadastros/junto/callback. O access token é renovado sozinho pelo refresh "
         "token."),
        ("Credenciais", "Tokens e o registro do portal na Junto ficam em extras_enc da conexão (chaves mcp e "
         "mcp_pendente), <b>criptografados com Fernet</b>. Nunca vão para a tela nem para o log."),
        ("Arquivos", "app/seguradoras/junto/mcp.py (OAuth + client MCP), junto/adapter.py (cotação), "
         "app/services/junto_conector.py, rotas em app/routers/cadastros.py."),
        ("Auditoria", "CONECTAR e DESCONECTAR em cada etapa do login; eventos de token e CLIENTE_REGISTRADO."),
        ("Situação", "Conexão pronta. A cotação de fiança (modalidade 123, grupo Financeiro) responde \"Domínio "
         "não permitido\": falta a Junto indicar a API."),
    ]))
    story.append(quadro("Porto Seguro, Tokio Marine e Allianz", [
        ("Situação", "Sem integração real: aguardam a documentação das APIs. No modo real respondem ERRO "
         "(\"ainda não implementada\"); no modo mock, respostas simuladas."),
        ("Arquivos", "app/seguradoras/porto/, tokio/ e allianz/ (adapter.py pendente; porto/pagamento.py tem a "
         "tabela de pagamento da Porto)."),
    ], cor=CINZA))
    story.append(quadro("BigData (BigDataCorp)", [
        ("Para que serve", "Preenche o nome do pretendente pelo CPF ou a razão social pelo CNPJ, e a cidade/UF pelo "
         "CEP (reserva do ViaCEP). Cada consulta é cobrada."),
        ("Como autentica", "Cabeçalhos AccessToken e TokenId em cada chamada (POST /pessoas, /empresas, "
         "/enderecos)."),
        ("Credenciais", "Variáveis de ambiente BIGDATA_ACCESS_TOKEN e BIGDATA_TOKEN_ID (painel do Render; .env "
         "local fora do Git)."),
        ("Quem pode usar", "Só se a administradora da cotação tiver \"consulta automática\" ligada. Rotas "
         "POST /api/consultas/documento e /api/consultas/cep, com CSRF e o documento no corpo (não na URL). "
         "Limite de 60 consultas por hora por usuário."),
        ("Arquivos", "app/services/bigdata.py e app/routers/consultas.py."),
        ("Auditoria", "Tabela consultas_externas: quem, quando, administradora, tipo, documento MASCARADO e "
         "resultado. Nada loga CPF, nome ou tokens."),
    ]))
    story.append(quadro("ViaCEP", [
        ("Para que serve", "Endereço (logradouro, bairro, cidade, UF) pelo CEP, no formulário."),
        ("Como autentica", "Não autentica. Quem chama é o navegador (app/static/app.js), não o servidor. Se o "
         "ViaCEP falhar, o portal tenta a BigData."),
        ("Credenciais / auditoria", "Nenhuma. Só o CEP sai do navegador; nada é registrado."),
    ]))
    story.append(quadro("Envio de e-mail: Brevo ou SMTP", [
        ("Para que serve", "Boas-vindas, redefinição de senha, \"Foi você?\", alertas de segurança e aviso de "
         "contratação."),
        ("Como funciona", "Nenhuma rota envia na hora: grava a mensagem em email_fila na mesma gravação do dado "
         "(email.enfileirar). O worker lê a fila a cada EMAIL_WORKER_SEGUNDOS (padrão 10) e envia. Até 8 "
         "tentativas, com espera dobrando (1, 2, 4... 128 min)."),
        ("Como autentica", "Brevo: chave de API (BREVO_API_KEY), por HTTPS; tem prioridade. Senão SMTP_HOST com "
         "SMTP_USER e SMTP_PASSWORD. Sem nenhum: simulação (marca como enviado sem enviar)."),
        ("Credenciais", "Variáveis de ambiente. Remetente em MAIL_FROM."),
        ("Arquivos", "app/services/email.py; tela Administrativo &gt; Fila de e-mails (app/routers/emails.py)."),
        ("Registro", "A fila guarda tentativas e o último erro. O log só tem o número da mensagem. Mensagens "
         "sensíveis (com link de acesso) têm o corpo apagado depois do envio."),
    ]))
    story.append(quadro("Sistema de Sinistros FedCorp — entrada sem nova senha (SSO)", [
        ("Para que serve", "Abrir o Sistema de Sinistros já logado, a partir do menu do portal (/sinistros/entrar)."),
        ("Como autentica", "O SERVIDOR (nunca o navegador) pede um link em POST {SINISTROS_BASE_URL}/api/integracao/"
         "sso/token, com a chave no cabeçalho X-API-Key e o e-mail do usuário. Nenhuma senha trafega. O link vale "
         "60 segundos e uma única vez; é pedido de novo a cada clique e nunca guardado."),
        ("Credenciais", "Uma chave por administradora, no cadastro dela (administradoras.sinistros_chave_enc), "
         "<b>criptografada com Fernet</b>."),
        ("Arquivos", "app/services/sinistros_sso.py e app/routers/sinistros.py."),
        ("Auditoria", "SSO_SINISTROS com o destino, ou o tipo da falha. A chave e o link não vão para o log."),
    ]))
    story.append(quadro("APIs internas do portal (/api/...)", [
        ("O que existe", "POST /api/consultas/documento e POST /api/consultas/cep (BigData, acima) e GET "
         "/api/notificacoes/contagem (número de novidades do sino). Erros em /api/ voltam em JSON."),
        ("Como autentica", "A mesma sessão do usuário logado (cookie). Os POST exigem o csrf_token. Perfil exigido: "
         "operação (ADMIN, FEDCORP ou CLIENTE) nas consultas."),
        ("Ainda não existe", "Uma API JSON para o projeto maior (backlog). Também há GET /healthz (\"ok\"), usado "
         "pela hospedagem para saber se o portal está no ar."),
    ], cor=AZUL))
    story.append(P("4.3 Onde ficam as credenciais", "H2"))
    story.append(tabela(
        ["Credencial", "Onde fica", "Proteção"],
        [["Client ID / Client secret das seguradoras", "Banco: credenciais_seguradora", "Secret e Extras "
          "criptografados com Fernet; só ADMIN; nunca voltam à tela"],
         ["Tokens da Junto (access, refresh, registro)", "Banco: extras_enc da conexão", "Fernet"],
         ["Tokens de acesso da Too e da Pottencial", "Memória do servidor", "Renovados antes de vencer; nunca "
          "gravados nem logados"],
         ["Chave do Sistema de Sinistros", "Banco: administradoras.sinistros_chave_enc", "Fernet"],
         ["BigData, Brevo, SMTP", "Variáveis de ambiente", "Painel do Render; .env local fora do Git"],
         ["SECRET_KEY (sessão) e FERNET_KEY (criptografia)", "Variáveis de ambiente", "FERNET_KEY não pode mudar "
          "depois que houver credenciais salvas (ficariam ilegíveis)"],
         ["Senhas dos usuários", "Banco: usuarios.senha_hash", "bcrypt (hash: não dá para ler de volta)"],
         ["Links enviados por e-mail", "Banco: reset_senha", "Só o hash SHA-256 do token; uso único"]],
        [165, 160, 180]))


def secao_fontes(story: list) -> None:
    story.append(NextPageTemplate("paisagem"))
    story.append(PageBreak())
    story.append(P("5. Fontes de dados: de onde vem e para onde vai", "H1"))
    story.append(d_fontes())
    story.append(NextPageTemplate("retrato"))
    story.append(PageBreak())
    story.append(P("5.1 Principais dados, um a um", "H2"))
    story.append(tabela(
        ["Dado", "De onde vem", "Onde fica", "Para onde vai"],
        [["Pretendente (nome, CPF/CNPJ, telefone, e-mail)", "Usuário; nome pode vir da BigData", "cotacoes",
          "Seguradoras, PDF, telas; anonimizado após a retenção"],
         ["Endereço do imóvel", "Usuário; ViaCEP ou BigData pelo CEP", "cotacoes", "Seguradoras, PDF"],
         ["Contrato, valores e coberturas", "Usuário", "cotacoes (+ ajustes por seguradora)", "Seguradoras, PDF"],
         ["Preço, parcelas, LMI, coberturas, protocolo", "Seguradora (ou simulador)", "cotacao_resultados",
          "Cards, PDF comparativo, consulta periódica"],
         ["PDF da proposta / minuta", "Seguradora (API)", "documentos (tipo PROPOSTA)", "Download pelo usuário"],
         ["Proprietário e pagamento", "Usuário (contratação)", "contratacoes", "E-mail para EMAIL_CONTRATACAO; "
          "apagado junto com os dados pessoais"],
         ["Apólice, parcelas, comissões", "Equipe Fedcorp (registro e baixas manuais)",
          "apolices, parcelas, comissoes_pagar", "Financeiro e relatórios"],
         ["Administradoras e corretores", "Usuário ou planilha importada", "administradoras, corretores, "
          "administradora_corretores", "Cotações (corretora padrão, comissões)"],
         ["Credenciais das seguradoras", "ADMIN (tela de conexões) ou login OAuth (Junto)",
          "credenciais_seguradora (criptografado)", "Adapters, na hora de chamar a seguradora"],
         ["Quem fez o quê", "O próprio portal", "auditoria, consultas_externas", "Tela /auditoria (ADMIN); "
          "apagado após RETENCAO_LOGS_DIAS"],
         ["Configuração", "Variáveis de ambiente", "Memória do servidor (app/config.py)", "Todo o portal"]],
        [120, 120, 120, 145]))


def secao_seguranca(story: list) -> None:
    story.append(NextPageTemplate("paisagem"))
    story.append(PageBreak())
    story.append(P("6. Segurança e LGPD", "H1"))
    story.append(P("Seis momentos em que o portal protege o dado, do pedido que chega até a eliminação depois do "
                   "prazo. Detalhes em docs/DOCUMENTACAO_TECNICA.md (seções 6-A e 6-B)."))
    story.append(d_seguranca())
    story.append(NextPageTemplate("retrato"))
    story.append(PageBreak())
    story.append(P("6.1 Peças de segurança e onde estão", "H2"))
    story.append(tabela(
        ["Peça", "O que faz", "Arquivo"],
        [["Trilha de auditoria", "Registra ação, entidade, número, detalhe curto, nomes dos campos, perfil, IP, "
          "X-Forwarded-For, navegador, rota, origem, início, duração e resultado. Sem tela de alterar ou apagar. "
          "Toda rota nova que cria, altera, exclui, exibe ou baixa dado restrito deve chamar auditoria.registrar.",
          "services/auditoria.py, routers/auditoria.py"],
         ["Contexto da execução", "Leva quem/de onde para dentro das threads das seguradoras e das tarefas de "
          "fundo (contexto.submeter, contexto.de_sistema).", "services/contexto.py"],
         ["Retenção (LGPD)", "Na subida e uma vez por dia: anonimiza cotações e apaga logs vencidos. Prazos a "
          "validar com o DPO.", "services/retencao.py, main.py"],
         ["Upload seguro", "Lista de permitidos por tela; tipo pelo conteúdo (não pelo nome); recusa executáveis, "
          "nome duplo (nota.pdf.exe), planilha com macro e PDF com JavaScript, comando de abrir programa ou arquivo "
          "embutido. Vale também para PDFs vindos das seguradoras.", "protecao/arquivos.py"],
         ["Links recusados", "Nenhum campo de texto aceita link ou endereço de site.",
          "protecao/links.py, security.py"],
         ["IP real", "Não aceita IP inventado no X-Forwarded-For.", "protecao/ip.py, services/contexto.py"],
         ["Bloqueios de acesso", "Conta neste IP, IP e conta geral; tela de desbloqueio para ADMIN.",
          "services/bloqueios.py, routers/bloqueios.py"],
         ["Criptografia", "Fernet para segredos; bcrypt para senhas.", "security.py"],
         ["Cabeçalhos", "X-Frame-Options DENY, X-Content-Type-Options nosniff, Referrer-Policy same-origin, "
          "Cache-Control no-store.", "main.py"],
         ["Segredos fora do código", "Só em variáveis de ambiente; .env nunca vai ao Git.", "config.py, "
          ".env.example (só nomes)"]],
        [95, 290, 120]))
    story.append(Spacer(1, 6))
    story.append(P("A pasta <b>app/protecao/</b> é código puro (sem banco e sem FastAPI), feito para ser levado ao "
                   "Sistema de Sinistros FedCorp com os mesmos casos de teste.", "pequeno"))


ARQUIVOS = [
    ("Núcleo (app/)", [
        ("main.py", "Ponto de entrada (uvicorn app.main:app). Cria o FastAPI, a sessão, os middlewares (limite "
         "geral, contexto, cabeçalhos), registra os routers, cria as tabelas e o 1º ADMIN, ajusta colunas novas "
         "e inicia as tarefas de fundo (e-mail, consulta periódica, retenção)."),
        ("config.py", "Lê as variáveis de ambiente (.env em desenvolvimento) e devolve as configurações."),
        ("database.py", "Conexão com o banco (SQLAlchemy): SQLite local ou PostgreSQL; liga as chaves "
         "estrangeiras no SQLite."),
        ("models.py", "As tabelas do banco, uma classe por tabela (ver seção 7.4)."),
        ("enums.py", "Listas fixas: perfis e quem acessa cada área, seguradoras, índices de reajuste, situações, "
         "formas de pagamento."),
        ("security.py", "Senhas (bcrypt), criptografia (Fernet), CSRF, recusa de links, sessão, usuário atual e "
         "as permissões exigir_*."),
        ("validators.py", "Validações brasileiras: CPF, CNPJ, e-mail, telefone, valores em reais."),
        ("templating.py", "Configura o Jinja2 e os filtros de exibição (moeda, CPF, CNPJ, telefone, data no "
         "horário de Brasília)."),
    ]),
    ("Rotas e telas (app/routers/)", [
        ("auth.py", "Login, logout, Esqueci minha senha, redefinir senha e \"Não fui eu\"."),
        ("home.py", "Tela inicial: painel das cotações por situação, pendências e prazos."),
        ("cotacoes.py", "Nova cotação, lista, resultado em cards, Alterar e cotar, proposta da seguradora, PDF, "
         "contratação, observações, reprocessar e anonimizar."),
        ("documentos.py", "Lista, download e envio de documentos (PDF, PNG, JPG até 10 MB)."),
        ("consultas.py", "APIs JSON de apoio ao formulário: nome pelo CPF/CNPJ e cidade pelo CEP (BigData)."),
        ("cadastros.py", "Administradoras, corretoras e suas conexões com as seguradoras (Testar, Conectar Junto), "
         "parâmetros das seguradoras e usuários."),
        ("comercial.py", "Gerentes, corretores, vínculos com administradoras, condições comerciais por seguradora "
         "e importação por planilha."),
        ("financeiro.py", "Corretores da cotação, registro e renovação de apólice, parcelas, quitação e contas a "
         "pagar."),
        ("relatorios.py", "Apólices a vencer, produção e comissão dos gerentes comerciais."),
        ("sinistros.py", "Cadastro e acompanhamento de sinistros e a entrada no Sistema de Sinistros (SSO)."),
        ("notificacoes.py", "Sino de novidades e a contagem em /api/notificacoes/contagem."),
        ("auditoria.py", "Tela da trilha de auditoria e da política de retenção (só ADMIN, só leitura)."),
        ("bloqueios.py", "Bloqueios de acesso ativos e desbloqueio na hora (só ADMIN)."),
        ("emails.py", "Fila de e-mails: enviados, pendentes, erros e reenvio (só ADMIN)."),
    ]),
    ("Regras de negócio (app/services/)", [
        ("cotacao_service.py", "Monta o pedido, carrega a credencial, chama as seguradoras em paralelo, grava os "
         "resultados e faz a consulta periódica."),
        ("ajustes_seguradora.py", "Condições próprias de uma seguradora dentro da cotação (Alterar e cotar)."),
        ("conexoes.py", "Parâmetros por seguradora e ambiente e montagem da conexão usada pelos adapters."),
        ("pdf_cotacao.py", "PDF comparativo da cotação (ReportLab)."),
        ("comissoes.py", "Apólices, parcelas, comissões a pagar, repasses e relatórios de gerentes."),
        ("importacao.py", "Importação de administradoras e corretores por planilha (.xlsx ou .csv)."),
        ("email.py", "Fila de e-mail, modelos das mensagens, worker e envio por Brevo ou SMTP."),
        ("acesso.py", "Links por e-mail (redefinição, boas-vindas, \"Não fui eu\") e o aviso \"Foi você?\"."),
        ("bloqueios.py", "Contagem de senhas erradas, bloqueios por conta/IP e alertas."),
        ("limites.py", "Contadores com janela de tempo guardados no banco (tabela limites)."),
        ("auditoria.py", "Grava a trilha de auditoria e os eventos de autenticação das seguradoras."),
        ("contexto.py", "Quem está agindo, de onde e por qual rota, inclusive dentro de threads."),
        ("retencao.py", "Anonimização de cotações e exclusão de logs após os prazos."),
        ("bigdata.py", "Chamadas à BigData (pessoa, empresa, CEP)."),
        ("junto_conector.py", "Login OAuth e guarda dos tokens do conector da Junto por conexão."),
        ("sinistros_sso.py", "Pede ao Sistema de Sinistros o link de entrada sem senha."),
    ]),
    ("Proteções reutilizáveis (app/protecao/)", [
        ("__init__.py", "Explica a pasta e exporta as funções."),
        ("ip.py", "IP real de quem chamou, lendo o X-Forwarded-For com segurança."),
        ("links.py", "Encontra links e endereços de sites em texto livre."),
        ("arquivos.py", "Confere o tipo real dos arquivos e recusa conteúdo perigoso."),
    ]),
    ("Seguradoras (app/seguradoras/)", [
        ("base.py", "O contrato comum: PedidoCotacao, RespostaCotacao, Cobertura e a classe base dos adapters."),
        ("registry.py", "Escolhe o adapter: simulado ou real."),
        ("mock.py", "Simulador determinístico (valores fictícios)."),
        ("eventos.py", "Eventos de autenticação com as seguradoras, ouvidos pela auditoria."),
        ("documentos.py", "Lê os PDFs devolvidos pelas seguradoras (arquivo direto ou Base64 em JSON)."),
        ("pagamento.py", "Formas de pagamento e parcelas na contratação (regra provisória)."),
        ("too/", "adapter.py (Fiança V2), api.py (uma função por passo), formulario.py (dados exigidos), "
         "cliente/ (auth.py com o cache do token, client.py, config.py, exceptions.py)."),
        ("pottencial/", "cliente.py (token e chamadas), adapter.py (cotação, consulta, documento), formulario.py."),
        ("junto/", "mcp.py (OAuth 2.1 + client MCP) e adapter.py (cotação pelo conector)."),
        ("porto/, tokio/, allianz/", "adapter.py pendente (aguardando API); porto/pagamento.py com a tabela da "
         "Porto."),
        ("*/referencia/", "Material de consulta (especificações, protótipos, client de exemplo). Não roda no "
         "portal."),
    ]),
    ("Scripts (scripts/)", [
        ("gerar_chave.py", "Gera valores novos para SECRET_KEY e FERNET_KEY."),
        ("seed_demo.py", "Cria dados e usuários de demonstração (não usar em produção)."),
        ("reconstruir_banco_sqlite.py", "Alinha um banco SQLite antigo ao modelo (chaves e regras), mantendo os "
         "dados e fazendo cópia antes."),
        ("gerar_manuais_pdf.py", "Gera os manuais em PDF a partir dos Markdown de docs/."),
        ("gerar_fluxo_sistema.py", "Gera este documento."),
    ]),
]

OUTROS = [
    ("app/templates/", "Telas em HTML com Jinja2: login, painel, cotações (cards, contratação, proposta), "
     "cadastros, financeiro, relatórios, sinistros, auditoria, bloqueios, fila de e-mails. Menu em "
     "partials/menu.html."),
    ("app/static/", "style.css, app.js (máscaras, ViaCEP, BigData, total mensal, sino) e imagens (logo Fedcorp e "
     "logotipos das seguradoras)."),
    ("tests/", "Testes automáticos (pytest), um arquivo por assunto: perfis, bloqueios, proteções, LGPD, e-mail, "
     "cada seguradora, comissões, modelo de dados... Rodar pytest -q antes de cada commit."),
    ("requirements.txt", "Bibliotecas do projeto (seção 7.3)."),
    ("render.yaml", "Receita de publicação no Render: serviço web + PostgreSQL e os nomes das variáveis."),
    (".env.example", "Modelo com os NOMES das variáveis de ambiente. O .env de verdade nunca vai ao Git."),
    ("docs/", "Documentação técnica, manuais, pendências e guias de homologação das seguradoras."),
]

BIBLIOTECAS = [
    ("fastapi", "O \"esqueleto\" do servidor web: recebe os pedidos e chama a função de cada rota."),
    ("starlette", "Base do FastAPI: sessão, middlewares, arquivos estáticos."),
    ("uvicorn[standard]", "O programa que deixa o portal no ar, ouvindo a porta HTTP."),
    ("sqlalchemy", "Conversa com o banco de dados usando classes Python em vez de SQL escrito à mão."),
    ("psycopg[binary]", "Driver do PostgreSQL (banco no Render)."),
    ("jinja2", "Monta as páginas HTML a partir dos templates."),
    ("python-multipart", "Lê formulários e arquivos enviados."),
    ("itsdangerous", "Assina o cookie de sessão (ninguém consegue alterá-lo sem a SECRET_KEY)."),
    ("bcrypt", "Guarda as senhas dos usuários como hash."),
    ("cryptography", "Fernet: criptografa segredos das seguradoras, tokens da Junto e a chave do Sinistros."),
    ("reportlab", "Gera os PDFs (cotação e este documento)."),
    ("pillow", "Leitura de imagens; vem com o ReportLab (o requirements fixa a versão mínima sem falhas conhecidas)."),
    ("python-dateutil", "Contas com datas (meses de vigência, vencimentos das parcelas)."),
    ("python-dotenv", "Lê o arquivo .env no computador do programador."),
    ("requests", "Faz as chamadas HTTP às seguradoras, BigData, Brevo e Sistema de Sinistros."),
    ("urllib3", "Base do requests (conexões HTTPS); versão mínima sem falhas conhecidas."),
    ("openpyxl", "Lê planilhas .xlsx na importação de cadastros."),
    ("defusedxml", "Protege a leitura do .xlsx contra XML malicioso."),
    ("pytest", "Roda os testes automáticos (só desenvolvimento)."),
    ("httpx", "Cliente de teste do FastAPI (só testes)."),
    ("responses", "Simula as APIs externas nos testes, sem internet (só testes)."),
]

TABELAS = [
    ("seguradoras", "Lista das seguradoras; toda tabela que guarda uma seguradora aponta para cá."),
    ("seguradora_ambientes", "Parâmetros por seguradora e ambiente: endereço, autenticação, timeout, ativo."),
    ("corretoras", "Corretoras titulares das conexões com as seguradoras."),
    ("credenciais_seguradora", "Conexão de uma corretora com uma seguradora num ambiente (segredos criptografados)."),
    ("administradoras", "Imobiliárias clientes: dados, corretora padrão, consulta automática, logo, % e chave do "
     "Sinistros (criptografada)."),
    ("usuarios", "Usuários: e-mail, hash da senha, perfil, administradora, bloqueio."),
    ("cotacoes", "Pedido de cotação: pretendente, imóvel, contrato, valores, coberturas, ajustes."),
    ("cotacao_resultados", "Resposta de cada seguradora para a cotação, com a consulta periódica."),
    ("contratacoes", "Pedido de contratação: seguradora escolhida, pagamento e proprietário."),
    ("documentos", "Arquivos (PDF e imagens) guardados no banco."),
    ("notificacoes", "Avisos do sino, sem dado pessoal."),
    ("gerentes_comerciais", "Gerentes comerciais da Fedcorp e o % deles."),
    ("corretores", "Quem recebe comissão nas cotações (diferente de corretora)."),
    ("administradora_corretores", "Corretor vinculado a uma administradora, com o %."),
    ("seguradoras_comercial", "% de comissão e de desconto por seguradora."),
    ("cotacao_corretores", "Corretores copiados para cada cotação, com o %."),
    ("apolices", "Apólices emitidas (prêmio, prêmio líquido, vigência, renovação)."),
    ("apolice_nao_renovacoes", "Declaração de que a apólice vencida não será renovada."),
    ("parcelas", "Parcelas do prêmio e a comissão da seguradora em cada uma."),
    ("comissoes_pagar", "Contas a pagar: comissão por parcela (PREVISTA, LIBERADA, PAGA)."),
    ("sinistros", "Sinistros avisados numa apólice."),
    ("consultas_externas", "Registro de cada consulta à BigData (documento mascarado)."),
    ("auditoria", "Trilha de auditoria, sem dado pessoal."),
    ("email_fila", "Fila de e-mails (outbox) com tentativas e erro."),
    ("reset_senha", "Links enviados por e-mail: só o hash do token, validade, uso, dados da troca."),
    ("limites", "Contadores e bloqueios por chave (IP, conta). Única tabela sem chave estrangeira, de "
     "propósito (a chave é um texto livre)."),
]

VARIAVEIS = [
    ("DATABASE_URL", "Endereço do banco (SQLite local ou PostgreSQL)."),
    ("SECRET_KEY / FERNET_KEY", "Assinatura da sessão / criptografia dos segredos. FERNET_KEY não pode mudar."),
    ("ADMIN_EMAIL / ADMIN_PASSWORD", "Primeiro ADMIN, criado na 1ª subida com o banco vazio."),
    ("SESSION_HTTPS_ONLY", "Cookie de sessão só em HTTPS."),
    ("APP_BASE_URL", "Endereço público do portal (usado nos links dos e-mails)."),
    ("SEGURADORAS_MODO / SEGURADORAS_REAIS", "Simulado ou real; quais seguradoras são reais mesmo no modo mock."),
    ("HOMOLOGACAO", "Botão \"Sair\" na tela de login durante a fase de testes."),
    ("BIGDATA_ACCESS_TOKEN / BIGDATA_TOKEN_ID", "Acesso à BigData."),
    ("BREVO_API_KEY, SMTP_*, MAIL_FROM", "Envio de e-mail."),
    ("EMAIL_WORKER_SEGUNDOS", "Intervalo do worker da fila (0 desliga)."),
    ("EMAIL_CONTRATACAO / EMAIL_TI_SEGURANCA", "Quem recebe o aviso de contratação / os alertas de segurança."),
    ("RETENCAO_COTACOES_DIAS / RETENCAO_LOGS_DIAS", "Prazos da retenção LGPD (padrão 1825 dias = 5 anos)."),
    ("CONSULTA_PERIODICA_MINUTOS / _DIAS", "Intervalo e prazo máximo da consulta periódica (30 min / 7 dias)."),
    ("SINISTROS_BASE_URL", "Endereço do Sistema de Sinistros FedCorp."),
    ("MARCA_DAGUA", "Marca d'água nas telas de cotação (desligada por padrão)."),
    ("LIMITE_REQUISICOES_MINUTO", "Limite geral por IP (padrão 300; 0 desliga)."),
    ("IP_CABECALHO_CONFIAVEL / IP_PROXIES_EXTRAS", "Ajustes da leitura do IP real atrás de proxies."),
]

GLOSSARIO = [
    ("Adapter", "Tradutor de uma seguradora: converte o pedido do portal para a API dela e a resposta de volta."),
    ("Anonimizar", "Apagar o que identifica a pessoa (nome, CPF, contato) mantendo os números para estatística."),
    ("API", "Porta para um programa conversar com outro sem tela, trocando dados (em geral JSON)."),
    ("Auditoria", "Registro de quem fez o quê, quando e de onde."),
    ("bcrypt", "Forma de guardar senha como hash lento: dá para conferir, não dá para ler de volta."),
    ("Cookie de sessão", "Pequeno arquivo que o navegador guarda e devolve a cada pedido, dizendo quem está "
     "logado."),
    ("CSRF", "Ataque em que outro site tenta enviar um formulário em seu nome. Evitado com um código secreto em "
     "cada formulário."),
    ("Fernet", "Criptografia reversível (com a FERNET_KEY) usada para guardar segredos no banco."),
    ("Hash", "\"Impressão digital\" de um texto: serve para comparar sem guardar o original."),
    ("Homologação", "Ambiente de testes da seguradora, com dados fictícios."),
    ("IP", "Endereço de um computador na internet."),
    ("JSON", "Formato de texto para troca de dados entre programas."),
    ("LGPD", "Lei Geral de Proteção de Dados Pessoais (Lei 13.709/2018)."),
    ("LMI", "Limite Máximo de Indenização: o teto que a seguradora paga."),
    ("MCP", "Model Context Protocol: o protocolo do conector da Junto (ferramentas chamadas por JSON-RPC)."),
    ("Middleware", "Etapa pela qual todo pedido passa antes e depois da rota (ex.: limite, cabeçalhos)."),
    ("Mock", "Simulação: resposta fictícia no lugar da seguradora real."),
    ("OAuth", "Padrão de autorização: o portal troca credenciais por um token de acesso com prazo."),
    ("PKCE", "Proteção extra do OAuth para logins feitos no navegador."),
    ("Prêmio", "O preço do seguro. Prêmio líquido: o valor antes dos impostos; é a base da comissão."),
    ("Proxy", "Intermediário entre o usuário e o servidor (no Render, ele recebe o HTTPS e repassa)."),
    ("Retry-After", "Cabeçalho que diz quantos segundos esperar antes de tentar de novo."),
    ("SSO", "Single sign-on: entrar em outro sistema sem digitar senha de novo."),
    ("Thread", "Linha de execução paralela: permite consultar várias seguradoras ao mesmo tempo."),
    ("Token", "Código temporário que prova a autorização (de uma API ou de um link)."),
    ("Worker", "Rotina que roda sozinha em segundo plano (ex.: envio da fila de e-mail)."),
    ("X-Forwarded-For", "Cabeçalho em que os proxies anotam o IP de origem do pedido."),
    ("429 / 403 / 404", "Respostas HTTP: muitas tentativas / sem permissão / não encontrado."),
]


def secao_inventario(story: list) -> None:
    story.append(PageBreak())
    story.append(P("7. Inventário técnico", "H1"))
    story.append(P("7.1 Arquivos Python e o papel de cada um", "H2"))
    story.append(P("Caminhos a partir da pasta do projeto. Arquivos __init__.py vazios ou que só exportam nomes "
                   "não foram listados, salvo quando explicam a pasta.", "pequeno"))
    for grupo, linhas in ARQUIVOS:
        story.append(CondPageBreak(80))
        story.append(P(grupo, "H3"))
        story.append(tabela(["Arquivo", "Papel"], [[a, b] for a, b in linhas], [125, 380]))
        story.append(Spacer(1, 4))
    story.append(P("7.2 Outros arquivos importantes", "H2"))
    story.append(tabela(["Arquivo ou pasta", "Papel"], [[a, b] for a, b in OUTROS], [125, 380]))
    story.append(P("7.3 Bibliotecas (requirements.txt)", "H2"))
    story.append(tabela(["Biblioteca", "O que faz no sistema"], [[a, b] for a, b in BIBLIOTECAS], [125, 380]))
    story.append(P("Python 3.12 ou mais novo. Frontend sem bibliotecas: HTML, CSS e JavaScript próprios.", "pequeno"))
    story.append(P("7.4 Tabelas do banco (app/models.py)", "H2"))
    story.append(P("Regra do projeto: toda tabela tem chave primária e ao menos uma chave estrangeira (ligação com "
                   "outra tabela); a única exceção justificada é limites.", "pequeno"))
    story.append(tabela(["Tabela", "O que guarda"], [[a, b] for a, b in TABELAS], [140, 365]))
    story.append(P("7.5 Variáveis de ambiente (só os nomes)", "H2"))
    story.append(tabela(["Variável", "Para quê"], [[a, b] for a, b in VARIAVEIS], [190, 315]))


def secao_glossario(story: list) -> None:
    story.append(PageBreak())
    story.append(P("8. Glossário", "H1"))
    story.append(tabela(["Termo", "Significado"], [[a, b] for a, b in GLOSSARIO], [110, 395]))
    story.append(Spacer(1, 10))
    story.append(P("Para saber mais", "H3"))
    story += itens(
        "<b>CLAUDE.md</b> (raiz do projeto): resumo de todas as regras e da arquitetura.",
        "<b>docs/DOCUMENTACAO_TECNICA.md</b>: detalhes de cada integração, banco, LGPD, comissões e sinistros.",
        "<b>docs/MANUAL_DO_SISTEMA.md</b> e <b>docs/MANUAL_DO_USUARIO_FEDCORP.md</b>: uso das telas.",
        "<b>docs/PENDENCIAS.md</b>: o que falta e com quem.",
    )


# ================================================================ documento

class Documento(BaseDocTemplate):
    def __init__(self, caminho: str):
        super().__init__(caminho, pagesize=A4, title=TITULO, author="Grupo Fedcorp",
                         subject="Fluxo do sistema Fedcorp Fiança", leftMargin=45, rightMargin=45,
                         topMargin=42, bottomMargin=36)
        rw, rh = A4
        lw, lh = landscape(A4)
        self.addPageTemplates([
            PageTemplate("retrato", [Frame(45, 36, rw - 90, rh - 78, id="r")], onPage=self._moldura,
                         pagesize=A4),
            PageTemplate("paisagem", [Frame(36, 30, lw - 72, lh - 66, id="p")], onPage=self._moldura,
                         pagesize=landscape(A4)),
        ])
        self._marca = 0

    def beforeDocument(self) -> None:
        self._marca = 0  # as chaves do sumário precisam ser iguais em todas as passadas

    def _moldura(self, canv, doc) -> None:
        if doc.page == 1:
            return
        w, h = canv._pagesize
        canv.saveState()
        canv.setStrokeColor(LINHA)
        canv.setLineWidth(0.6)
        canv.line(36, h - 28, w - 36, h - 28)
        canv.setFont(FONTE, 7.5)
        canv.setFillColor(CINZA)
        canv.drawString(36, h - 24, TITULO)
        canv.drawRightString(w - 36, h - 24, f"Gerado em {date.today():%d/%m/%Y}")
        canv.drawRightString(w - 36, 16, f"Página {doc.page}")
        canv.drawString(36, 16, "Uso interno — não contém credenciais nem dados pessoais")
        canv.restoreState()

    def afterFlowable(self, flowable) -> None:
        if isinstance(flowable, Paragraph) and flowable.style.name in ("H1", "H2"):
            nivel = 0 if flowable.style.name == "H1" else 1
            texto = flowable.getPlainText()
            self._marca += 1
            chave = f"s{self._marca}"
            self.canv.bookmarkPage(chave)
            self.canv.addOutlineEntry(texto, chave, level=nivel, closed=nivel > 0)
            self.notify("TOCEntry", (nivel, texto, self.page, chave))


def montar() -> list:
    story: list = []
    capa(story)
    secao_visao_geral(story)
    secao_login(story)
    secao_cotacao(story)
    secao_apis(story)
    secao_fontes(story)
    secao_seguranca(story)
    secao_inventario(story)
    secao_glossario(story)
    return story


def main() -> int:
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    doc = Documento(str(SAIDA))
    doc.multiBuild(montar())
    avisos = list(dict.fromkeys(AVISOS))
    for aviso in avisos:
        print("AVISO:", aviso)
    print(f"PDF gerado: {SAIDA} ({doc.page} páginas)")
    return 1 if avisos else 0


if __name__ == "__main__":
    sys.exit(main())
