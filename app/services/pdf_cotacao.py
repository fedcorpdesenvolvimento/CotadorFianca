"""Geração do PDF da cotação (ReportLab, sem dependências de sistema — roda no Render).

Modelo comum dos relatórios de cotação do Grupo Fedcorp (o mesmo do produto Condomínio):
  1. capa com os dados do risco;
  2. "Cotação de seguro": uma coluna por seguradora, com valor e limite (LMI) de cada cobertura;
  3. "Franquias": a mesma grade, com a franquia de cada cobertura (o que a seguradora informar);
  4. dados da cotação, demais seguradoras consultadas e condições importantes.
"""

from __future__ import annotations

from datetime import date, datetime
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from PIL import Image as ImagemPIL
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, KeepTogether, NextPageTemplate, PageBreak,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)

from .. import tema
from ..config import get_settings
from ..enums import COMPONENTES_LOCACAO, StatusResultado
from ..models import Cotacao, CotacaoResultado
from ..seguradoras import franquias_cg
from ..validators import fmt_cnpj, fmt_cpf_cnpj, fmt_moeda, fmt_telefone, rotulo_documento

TZ = ZoneInfo("America/Sao_Paulo")
PASTA_STATIC = Path(__file__).resolve().parent.parent / "static"
# Cores do tema ativo (bloco "pdf" de app/temas/<TEMA>.json; docs/PADRAO_VISUAL.md). Nunca cor fixa aqui.
_TEMA = tema.ativo()


def _cor(chave: str):
    return colors.HexColor(_TEMA.cor_pdf(chave))


AZUL = _cor("primaria")
AZUL_CLARO = _cor("primaria-clara")
DESTAQUE = _cor("destaque")
CINZA = _cor("superficie-alt")
BORDA = _cor("borda")
TEXTO_SUAVE = _cor("texto-suave")
CABECALHO_TEXTO = _cor("sobre-primaria")
FUNDO = _cor("superficie")

_ss = getSampleStyleSheet()
_N = _ss["Normal"]
ST = {
    "titulo": ParagraphStyle("titulo", parent=_N, fontSize=17, leading=21, textColor=AZUL,
                             fontName="Helvetica-Bold", spaceAfter=2),
    "sub": ParagraphStyle("sub", parent=_N, fontSize=9, leading=12, textColor=TEXTO_SUAVE, spaceAfter=8),
    "h2": ParagraphStyle("h2", parent=_ss["Heading2"], fontSize=11.5, textColor=AZUL, spaceBefore=10, spaceAfter=4),
    "txt": ParagraphStyle("txt", parent=_N, fontSize=9, leading=12),
    "peq": ParagraphStyle("peq", parent=_N, fontSize=7.5, leading=10, textColor=TEXTO_SUAVE),
    "cel": ParagraphStyle("cel", parent=_N, fontSize=8.5, leading=10.5),
    "celb": ParagraphStyle("celb", parent=_N, fontSize=8.5, leading=10.5, fontName="Helvetica-Bold"),
    "dir": ParagraphStyle("dir", parent=_N, fontSize=8.5, leading=10.5, alignment=TA_RIGHT),
    "alerta": ParagraphStyle("alerta", parent=_N, fontSize=9, leading=12,
                             textColor=_cor("erro"), backColor=_cor("erro-fundo"),
                             borderPadding=6, spaceBefore=6, spaceAfter=10),
    # grade comparativa
    "g-rot": ParagraphStyle("g-rot", parent=_N, fontSize=8, leading=10, fontName="Helvetica-Bold", textColor=AZUL),
    "g-val": ParagraphStyle("g-val", parent=_N, fontSize=8.5, leading=10.5, alignment=TA_CENTER),
    "g-suave": ParagraphStyle("g-suave", parent=_N, fontSize=8, leading=10, alignment=TA_CENTER,
                              textColor=TEXTO_SUAVE),
    "g-seg": ParagraphStyle("g-seg", parent=_N, fontSize=9, leading=11, alignment=TA_CENTER,
                            fontName="Helvetica-Bold", textColor=CABECALHO_TEXTO),
    "g-seg-rot": ParagraphStyle("g-seg-rot", parent=_N, fontSize=8, leading=10, fontName="Helvetica-Bold",
                                textColor=CABECALHO_TEXTO),
    # capa
    "c-nome": ParagraphStyle("c-nome", parent=_N, fontSize=19, leading=23, fontName="Helvetica-Bold",
                             textColor=AZUL),
    "c-txt": ParagraphStyle("c-txt", parent=_N, fontSize=10.5, leading=14, textColor=TEXTO_SUAVE),
    "c-item": ParagraphStyle("c-item", parent=_N, fontSize=9.5, leading=13),
}

MARGEM = 15 * mm
LARGURA = A4[0] - 2 * MARGEM
COLUNAS_POR_GRADE = 4  # seguradoras lado a lado numa grade; acima disso, divide em duas grades parecidas


def _p(texto, estilo="cel"):
    return Paragraph(str(texto) if texto is not None else "-", ST[estilo])


def _e(texto) -> str:
    """Texto vindo do cadastro ou da seguradora, pronto para entrar num Paragraph."""
    return escape(str(texto)) if texto not in (None, "") else "-"


def _moeda(valor) -> str:
    return fmt_moeda(valor) if valor is not None else "-"


@lru_cache(maxsize=32)
def _imagem(relativo: str, lado_max: int = 600):
    """Imagem de app/static pronta para o PDF (reduzida, para o arquivo não crescer). None se não existir."""
    caminho = PASTA_STATIC / relativo
    if not caminho.is_file():
        return None
    try:
        img = ImagemPIL.open(caminho)
        img.load()
        img.thumbnail((lado_max, lado_max))
        return ImageReader(img), img.size
    except (OSError, ValueError):
        return None


def _desenhar_imagem(cv, imagem, x: float, y: float, larg: float, alt: float, alinhar: str = "centro") -> float:
    """Desenha a imagem dentro da caixa (x, y, larg, alt) sem deformar e devolve a largura usada (0 = sem imagem).

    `imagem` = caminho relativo a app/static ou o par (leitor, tamanho) já preparado.
    """
    lida = _imagem(imagem) if isinstance(imagem, str) else imagem
    if not lida:
        return 0
    leitor, (w, h) = lida
    escala = min(larg / w, alt / h)
    lw, lh = w * escala, h * escala
    dx = 0 if alinhar == "esquerda" else (larg - lw) / 2
    cv.drawImage(leitor, x + dx, y + (alt - lh) / 2, lw, lh, mask="auto")
    return lw


@dataclass(frozen=True)
class _Logos:
    """Logos do topo do PDF, conforme o cadastro da administradora (os dois, um só ou nenhum)."""
    fedcorp: bool
    administradora: tuple | None  # (leitor, tamanho) do logo enviado no cadastro


def _logos_da_cotacao(cotacao: Cotacao) -> _Logos:
    adm = cotacao.administradora
    logo = None
    if adm.pdf_logo_administradora and adm.logo_mime and adm.logo:
        try:
            img = ImagemPIL.open(BytesIO(adm.logo))
            img.load()
            img.thumbnail((600, 600))
            logo = (ImageReader(img), img.size)
        except (OSError, ValueError):
            logo = None  # arquivo ilegível: o PDF sai sem ele
    return _Logos(fedcorp=bool(adm.pdf_logo_fedcorp), administradora=logo)


def _desenhar_logos(cv, logos: _Logos, x: float, y: float, larg: float, alt: float) -> None:
    """Logo da Fedcorp à esquerda e, ao lado, o da administradora, separados por um traço."""
    usado = 0.0
    if logos.fedcorp:
        usado = _desenhar_imagem(cv, _logo_tema("login"), x, y, larg * (.55 if logos.administradora else 1), alt,
                                 "esquerda")
    if logos.administradora:
        if usado:
            cv.setStrokeColor(BORDA)
            cv.setLineWidth(0.6)
            cv.line(x + usado + alt * .22, y + alt * .1, x + usado + alt * .22, y + alt * .9)
            usado += alt * .44
        _desenhar_imagem(cv, logos.administradora, x + usado, y + alt * .06, larg - usado, alt * .88, "esquerda")


def _logo_tema(chave: str) -> str:
    return _TEMA.logos[chave]


def _logo_seguradora(codigo: str) -> str | None:
    relativo = f"img/seguradoras/{codigo.lower()}.png"
    return relativo if (PASTA_STATIC / relativo).is_file() else None


# ----------------------------------------------------------------- grade comparativa (uma coluna por seguradora)

class _Grade(Flowable):
    """Grade do modelo: cabeçalho com o logotipo de cada seguradora e linhas em faixas arredondadas.

    `colunas` = [(nome, logo relativo ou None)]; `linhas` = [(rótulo, [texto de cada coluna], destaque)].
    """

    ROTULO = 42 * mm
    ALT_LOGO = 17 * mm
    ALT_NOME = 8 * mm
    VAO = 1.4 * mm
    RAIO = 2.4 * mm
    RECUO = 2.2 * mm

    def __init__(self, colunas: list[tuple[str, str | None]], linhas: list[tuple[str, list[str], bool]],
                 largura: float = LARGURA):
        super().__init__()
        self.colunas, self.largura = colunas, largura
        # Com uma seguradora só, a coluna não ocupa a folha inteira
        self.larg_col = (largura - self.ROTULO) / max(len(colunas), 2)
        self.usado = self.ROTULO + self.larg_col * len(colunas)
        self.linhas = []
        for rotulo, valores, destaque in linhas:
            celulas = [Paragraph(rotulo, ST["g-rot"])] + [
                v if isinstance(v, Paragraph) else Paragraph(v, ST["g-val"]) for v in valores]
            alturas = [c.wrap((self.ROTULO if i == 0 else self.larg_col) - 2 * self.RECUO, 1000)[1]
                       for i, c in enumerate(celulas)]
            self.linhas.append((celulas, alturas, max(alturas) + 2 * self.RECUO, destaque))

    def wrap(self, larg_disp, alt_disp):
        self.altura = (self.ALT_LOGO + self.VAO + self.ALT_NOME
                       + sum(alt + self.VAO for *_x, alt, _d in self.linhas))
        return self.largura, self.altura

    def draw(self):
        cv = self.canv
        y = self.altura - self.ALT_LOGO
        for i, (nome, logo) in enumerate(self.colunas):  # logotipos
            x = self.ROTULO + i * self.larg_col
            cv.setStrokeColor(BORDA)
            cv.setFillColor(FUNDO)
            cv.setLineWidth(0.5)
            cv.roundRect(x + 1.5, y, self.larg_col - 3, self.ALT_LOGO, self.RAIO, stroke=1, fill=1)
            if not (logo and _desenhar_imagem(cv, logo, x + 5 * mm, y + 2.5 * mm, self.larg_col - 10 * mm,
                                              self.ALT_LOGO - 5 * mm)):
                cv.setFillColor(AZUL)
                cv.setFont("Helvetica-Bold", 11)
                cv.drawCentredString(x + self.larg_col / 2, y + self.ALT_LOGO / 2 - 4, nome)
        y -= self.VAO + self.ALT_NOME  # faixa com o nome das seguradoras
        cv.setFillColor(AZUL)
        cv.roundRect(0, y, self.usado, self.ALT_NOME, self.RAIO, stroke=0, fill=1)
        self._texto(Paragraph("SEGURADORA", ST["g-seg-rot"]), 0, y, self.ROTULO, self.ALT_NOME)
        for i, (nome, _logo) in enumerate(self.colunas):
            self._texto(Paragraph(_e(nome), ST["g-seg"]), self.ROTULO + i * self.larg_col, y, self.larg_col,
                        self.ALT_NOME)
        for n, (celulas, alturas, alt, destaque) in enumerate(self.linhas):
            y -= self.VAO + alt
            if destaque or n % 2 == 0:
                cv.setFillColor(AZUL_CLARO if destaque else CINZA)
                cv.roundRect(0, y, self.usado, alt, self.RAIO, stroke=0, fill=1)
            for i, cel in enumerate(celulas):
                x = 0 if i == 0 else self.ROTULO + (i - 1) * self.larg_col
                self._texto(cel, x, y, self.ROTULO if i == 0 else self.larg_col, alt, alturas[i])

    def _texto(self, par: Paragraph, x, y, larg, alt, alt_texto=None):
        if alt_texto is None:
            alt_texto = par.wrap(larg - 2 * self.RECUO, 1000)[1]
        par.drawOn(self.canv, x + self.RECUO, y + (alt - alt_texto) / 2)


def _coberturas_em_ordem(resultados: list[CotacaoResultado]) -> list[tuple[str, str]]:
    """Coberturas de todas as seguradoras escolhidas, sem repetir, na ordem em que aparecem: (chave, nome)."""
    vistas: dict[str, str] = {}
    for r in resultados:
        for cb in r.coberturas or []:
            nome = (cb.get("nome") or "").strip()
            if nome:
                vistas.setdefault(nome.casefold(), nome)
    return list(vistas.items())


def _cobertura(r: CotacaoResultado, chave: str) -> dict | None:
    return next((cb for cb in r.coberturas or [] if (cb.get("nome") or "").strip().casefold() == chave), None)


def _lmi(cb: dict | None):
    if cb is None:
        return "-"
    if cb.get("lmi"):
        return _moeda(Decimal(str(cb["lmi"])))
    return "Incluída" if cb.get("incluida", True) else "-"


def _franquia(r: CotacaoResultado, cb: dict | None):
    """Franquia da cobertura: a que veio na cotação (em negrito) ou, sem ela, a regra das condições gerais."""
    if cb is None:
        return "-"
    if cb.get("franquia"):
        return f"<b>{_e(cb['franquia'])}</b>"
    regra = franquias_cg.franquia_cg(r.seguradora, cb.get("nome") or "")
    return _e(regra) if regra else Paragraph("Não informada", ST["g-suave"])


def _avisos_franquia(resultados: list[CotacaoResultado]) -> list:
    """Informações importantes sobre franquia, com o que vale para as seguradoras escolhidas e a nota da SUSEP."""
    gerais = [
        "<b>Franquia ou participação obrigatória do segurado (POS)</b> é a parte do prejuízo que fica por conta "
        "do segurado (locador) em cada sinistro. A seguradora indeniza apenas o que excede esse valor, até o "
        "limite (LMI) da cobertura.",
        "<b>O percentual e o valor definitivos constam, em destaque, na proposta e na apólice</b> de cada "
        "seguradora (Circular SUSEP nº 621/2021, art. 28). \"Conforme apólice\" não significa ausência de "
        "franquia: confira o documento antes de contratar.",
        "<b>Efeito do valor mínimo.</b> Exemplo com participação de 20% e mínimo de R$ 300,00: num dano de "
        "R$ 5.000,00 o segurado arca com R$ 1.000,00 e recebe R$ 4.000,00; num dano de R$ 1.200,00 arca com o "
        "mínimo de R$ 300,00 e recebe R$ 900,00; num dano de R$ 250,00 nada é indenizado.",
        "<b>Aluguel, encargos e contas de consumo</b> não têm participação fixada nas condições gerais "
        "consultadas. Nessas coberturas a indenização é reduzida por outros limites, que não são franquia: a "
        "multa por atraso é indenizada até 10% do aluguel e até 2% do condomínio, e há sublimites dentro de danos "
        "ao imóvel (por exemplo, limpeza).",
        "<b>Danos ao imóvel e pintura</b> são as coberturas em que a participação do segurado costuma existir e "
        "em que as seguradoras mais se diferenciam.",
        "É vedada a aplicação de duas franquias do mesmo tipo na mesma cobertura (Circular SUSEP nº 621/2021).",
        "Custas e honorários não são cobertura à parte: entram no limite da cobertura afetada.",
    ]
    por_seguradora, processos = [], []
    for r in resultados:
        ref = franquias_cg.REFERENCIAS.get(r.seguradora)
        nome = _e(r.seguradora.rotulo)
        if not ref:
            por_seguradora.append(f"<b>{nome}:</b> condições gerais ainda não consultadas; franquia e prazo de "
                                  "aviso conforme a proposta e a apólice.")
            continue
        por_seguradora.append(f"<b>{nome} — prazo de aviso:</b> {_e(ref.aviso)}")
        por_seguradora += [f"<b>{nome}:</b> {_e(obs)}" for obs in ref.observacoes]
        processos.append(f"{nome}: " + (f"processo SUSEP nº {ref.processo}" if ref.processo
                                        else "processo SUSEP conforme a proposta")
                         + f" (condições gerais {_e(ref.versao)})")
    el = [Paragraph("Informações importantes sobre as franquias", ST["h2"])]
    el += [Paragraph("• " + texto, ST["txt"]) for texto in gerais]
    el.append(Paragraph("Prazo de aviso do sinistro", ST["h2"]))
    el.append(Paragraph("O atraso no aviso pode reduzir a indenização tanto quanto a franquia.", ST["txt"]))
    el += [Paragraph("• " + texto, ST["txt"]) for texto in por_seguradora]
    el.append(Paragraph("Nota SUSEP", ST["h2"]))
    el.append(Paragraph(
        "Seguro fiança locatícia regido pela Circular SUSEP nº 671/2022 e, quanto a franquias e participações, "
        "pela Circular SUSEP nº 621/2021. O registro do produto é automático e não representa aprovação ou "
        "recomendação por parte da Susep. As condições contratuais de cada produto, protocolizadas pela seguradora "
        "junto à Susep, podem ser consultadas em www.susep.gov.br, pelo número do processo que consta na proposta "
        "e na apólice." + (" " + "; ".join(processos) + "." if processos else ""), ST["txt"]))
    el.append(Paragraph(
        f"Regras das condições gerais conferidas em {franquias_cg.DATA_REFERENCIA}. Em caso de divergência, "
        "prevalecem a proposta e a apólice emitidas pela seguradora.", ST["peq"]))
    return el


def _valor(r: CotacaoResultado, meses: int) -> str:
    linhas = [f'<font size="11"><b>{_moeda(r.premio_total)}</b></font>',
              f'<font size="7.5">prêmio total ({meses} meses)</font>']
    if r.premio_mensal is not None:
        linhas.append(f"{_moeda(r.premio_mensal)} por mês")
    if r.parcelas_max:
        linhas.append(f"em até {r.parcelas_max}x")
    return "<br/>".join(linhas)


def _grades(resultados: list[CotacaoResultado], cotacao: Cotacao, franquias: bool) -> list:
    """Uma grade para cada grupo de seguradoras (lado a lado)."""
    coberturas = _coberturas_em_ordem(resultados)
    saida: list = []
    n_grades = -(-len(resultados) // COLUNAS_POR_GRADE)
    por_grade = -(-len(resultados) // n_grades)  # 5 seguradoras = 3 + 2; 6 = 3 + 3
    for inicio in range(0, len(resultados), por_grade):
        grupo = resultados[inicio:inicio + por_grade]
        colunas = [(r.seguradora.rotulo, _logo_seguradora(r.seguradora.value)) for r in grupo]
        linhas: list[tuple[str, list, bool]] = [("COTAÇÃO Nº", [_e(r.protocolo) for r in grupo], False)]
        if franquias:
            linhas += [(_e(nome).upper(), [_franquia(r, _cobertura(r, chave)) for r in grupo], False)
                       for chave, nome in coberturas]
        else:
            linhas.append(("VALOR", [_valor(r, cotacao.vigencia_meses) for r in grupo], True))
            linhas.append(("VALIDADE DA COTAÇÃO",
                           [f"{r.validade_dias} dias" if r.validade_dias else "-" for r in grupo], False))
            linhas += [(_e(nome).upper(), [_lmi(_cobertura(r, chave)) for r in grupo], False)
                       for chave, nome in coberturas]
            linhas.append(("LIMITE TOTAL (LMI)", [f"<b>{_moeda(r.lmi_total)}</b>" for r in grupo], True))
        if not coberturas:
            linhas.append(("COBERTURAS", ["Não informadas pela seguradora"] * len(grupo), False))
        saida += [KeepTogether([_Grade(colunas, linhas)]), Spacer(1, 6 * mm)]
    return saida


# ----------------------------------------------------------------- tabelas simples (dados e demais seguradoras)

def _tabela_chave_valor(linhas: list[tuple[str, str]], colunas: int = 2) -> Table:
    """Grade rótulo/valor em N pares por linha."""
    dados, linha = [], []
    for rotulo, valor in linhas:
        linha += [_p(rotulo, "celb"), _p(_e(valor))]
        if len(linha) == colunas * 2:
            dados.append(linha)
            linha = []
    if linha:
        linha += [""] * (colunas * 2 - len(linha))
        dados.append(linha)
    larg_rot = 30 * mm
    larg_val = (LARGURA - larg_rot * colunas) / colunas
    t = Table(dados, colWidths=[larg_rot, larg_val] * colunas)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, BORDA),
    ]))
    return t


def _estilo_grade(t: Table, n_linhas: int, total: bool = False) -> None:
    estilo = [
        ("BACKGROUND", (0, 0), (-1, 0), AZUL),
        ("TEXTCOLOR", (0, 0), (-1, 0), CABECALHO_TEXTO),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.25, BORDA),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [FUNDO, CINZA]),
    ]
    if total:
        estilo += [("FONTNAME", (0, n_linhas - 1), (-1, n_linhas - 1), "Helvetica-Bold"),
                   ("BACKGROUND", (0, n_linhas - 1), (-1, n_linhas - 1), AZUL_CLARO)]
    t.setStyle(TableStyle(estilo))


# ----------------------------------------------------------------- capa, cabeçalho e rodapé (desenho direto)

def _contato() -> str:
    cfg, partes = get_settings(), []
    if cfg.contato_telefone:
        partes.append(f"TELEFONE: {cfg.contato_telefone}")
    email = cfg.contato_email or cfg.email_contratacao
    if email:
        partes.append(f"E-MAIL: {email}")
    return "   ·   ".join(partes)


def _rodape(cv, doc, numero: str, emitido: str, logos: _Logos):
    cv.saveState()
    y = 11 * mm
    cv.setStrokeColor(BORDA)
    cv.setLineWidth(0.5)
    cv.line(MARGEM, y + 8 * mm, A4[0] - MARGEM, y + 8 * mm)
    x = MARGEM
    if logos.fedcorp and _desenhar_imagem(cv, _logo_tema("simbolo"), x, y - 1.5 * mm, 8 * mm, 7 * mm, "esquerda"):
        x += 11 * mm
    cv.setFillColor(AZUL)
    cv.setFont("Helvetica-Bold", 7.5)
    cv.drawString(x, y + 2.2 * mm, _contato())
    cv.setFillColor(_cor("neutro-forte"))
    cv.setFont("Helvetica", 7.5)
    cv.drawString(x, y - 1.2 * mm, f"Cotação {numero} · emitida em {emitido}")
    cv.drawRightString(A4[0] - MARGEM, y - 1.2 * mm, f"Página {doc.page}")
    cv.restoreState()


def _cabecalho(cv, doc, numero: str, logos: _Logos):
    cv.saveState()
    topo = A4[1] - 12 * mm
    _desenhar_logos(cv, logos, MARGEM, topo - 9.5 * mm, 80 * mm, 10 * mm)
    cv.setFillColor(TEXTO_SUAVE)
    cv.setFont("Helvetica", 8)
    cv.drawRightString(A4[0] - MARGEM, topo - 3.5 * mm, "SEGURO FIANÇA LOCATÍCIA")
    cv.setFillColor(AZUL)
    cv.setFont("Helvetica-Bold", 9)
    cv.drawRightString(A4[0] - MARGEM, topo - 8 * mm, f"Cotação Nº {numero}")
    cv.setStrokeColor(AZUL)
    cv.setLineWidth(1)
    cv.line(MARGEM, topo - 12 * mm, A4[0] - MARGEM, topo - 12 * mm)
    cv.restoreState()


def _poligono(cv, pontos, cor):
    caminho = cv.beginPath()
    caminho.moveTo(*pontos[0])
    for ponto in pontos[1:]:
        caminho.lineTo(*ponto)
    caminho.close()
    cv.setFillColor(cor)
    cv.drawPath(caminho, stroke=0, fill=1)


def _par(cv, texto: str, estilo: str, x: float, topo: float, larg: float) -> float:
    """Desenha um parágrafo com o topo em `topo` e devolve o y logo abaixo dele."""
    par = Paragraph(texto, ST[estilo])
    _w, alt = par.wrap(larg, 400)
    par.drawOn(cv, x, topo - alt)
    return topo - alt


def _coluna_capa(cv, titulo: str, itens: list[tuple[str, str]], x: float, topo: float, larg: float) -> float:
    cv.setFillColor(AZUL)
    cv.setFont("Helvetica-Bold", 10)
    cv.drawString(x, topo - 10, titulo)
    cv.setStrokeColor(DESTAQUE)
    cv.setLineWidth(1.5)
    cv.line(x, topo - 15, x + 16 * mm, topo - 15)
    y = topo - 26
    for rotulo, valor in itens:
        cv.setFillColor(DESTAQUE)
        cv.rect(x, y - 9.5, 4, 4, stroke=0, fill=1)
        y = _par(cv, f'<font size="7.5" color="{_TEMA.cor_pdf("texto-suave")}">{rotulo.upper()}</font><br/>'
                     f"<b>{_e(valor)}</b>", "c-item", x + 9, y, larg - 9) - 7
    return y


def _capa(cv, doc, cotacao: Cotacao, numero: str, emitido: str, validade: int, simulado: bool, logos: _Logos):
    larg, alt = A4
    cv.saveState()
    # Marca e número da cotação
    _desenhar_logos(cv, logos, MARGEM, alt - 34 * mm, 118 * mm, 20 * mm)
    cv.setFillColor(TEXTO_SUAVE)
    cv.setFont("Helvetica", 9)
    cv.drawRightString(larg - MARGEM, alt - 21 * mm, "COTAÇÃO")
    cv.setFillColor(AZUL)
    cv.setFont("Helvetica-Bold", 16)
    cv.drawRightString(larg - MARGEM, alt - 28 * mm, f"Nº {numero}")
    cv.setFillColor(TEXTO_SUAVE)
    cv.setFont("Helvetica", 8.5)
    cv.drawRightString(larg - MARGEM, alt - 33 * mm, f"Emitida em {emitido}")

    # Faixa com as formas diagonais do modelo (no lugar da foto), nas cores do tema
    base, topo = alt - 122 * mm, alt - 44 * mm
    cv.setFillColor(AZUL_CLARO)
    cv.rect(0, base, larg, topo - base, stroke=0, fill=1)
    _poligono(cv, [(0, topo), (larg * .66, topo), (larg * .46, base), (0, base)], AZUL)
    _poligono(cv, [(larg * .66, topo), (larg * .74, topo), (larg * .54, base), (larg * .46, base)], DESTAQUE)
    _poligono(cv, [(larg * .86, topo), (larg, topo), (larg, base + (topo - base) * .45)], DESTAQUE)
    _poligono(cv, [(larg * .80, base), (larg, base), (larg, base + (topo - base) * .30)], AZUL)
    cv.setFillColor(CABECALHO_TEXTO)
    cv.setFont("Helvetica", 13)
    cv.drawString(MARGEM, base + 43 * mm, "COTAÇÃO DE SEGURO")
    cv.setFont("Helvetica-Bold", 27)
    cv.drawString(MARGEM, base + 30 * mm, "FIANÇA")
    cv.drawString(MARGEM, base + 19 * mm, "LOCATÍCIA")
    cv.setFont("Helvetica", 9.5)
    cv.drawString(MARGEM, base + 10 * mm, "Comparativo entre seguradoras")

    # Pretendente e imóvel
    y = base - 12 * mm
    y = _par(cv, _e(cotacao.nome), "c-nome", MARGEM, y, LARGURA) - 5
    y = _par(cv, f"{rotulo_documento(cotacao.cpf)}: {fmt_cpf_cnpj(cotacao.cpf)}", "c-txt", MARGEM, y, LARGURA) - 1
    y = _par(cv, _e(cotacao.endereco_completo), "c-txt", MARGEM, y, LARGURA) - 9 * mm

    # Duas colunas de dados
    fim = cotacao.inicio_vigencia + relativedelta(months=cotacao.vigencia_meses) - relativedelta(days=1)
    meio = LARGURA / 2
    y1 = _coluna_capa(cv, "LOCAÇÃO", [
        ("Finalidade do imóvel", cotacao.finalidade.value.capitalize()),
        ("Aluguel mensal", fmt_moeda(cotacao.valor_aluguel)),
        ("Aluguel e encargos por mês", fmt_moeda(cotacao.total_mensal)),
        ("Garantia", f"{cotacao.multiplo_garantia} vezes o valor mensal"),
    ], MARGEM, y, meio - 6 * mm)
    y2 = _coluna_capa(cv, "CONTRATO", [
        ("Vigência", f"{cotacao.vigencia_meses} meses"),
        ("Período", f"{cotacao.inicio_vigencia:%d/%m/%Y} a {fim:%d/%m/%Y}"),
        ("Índice de reajuste", cotacao.indice_reajuste.value),
        ("Validade da cotação", f"{validade} dias"),
    ], MARGEM + meio + 6 * mm, y, meio - 6 * mm)
    y = min(y1, y2) - 4 * mm

    # Barra da administradora e da corretora
    a, c = cotacao.administradora, cotacao.corretora
    alt_barra = 21 * mm
    cv.setFillColor(AZUL)
    cv.roundRect(MARGEM, y - alt_barra, LARGURA, alt_barra, 3 * mm, stroke=0, fill=1)
    for i, (titulo, nome, extra) in enumerate([
        ("ADMINISTRADORA", a.nome, f"CNPJ {fmt_cnpj(a.cnpj)}"),
        ("CORRETORA", c.nome, f"CNPJ {fmt_cnpj(c.cnpj)}" + (f" · SUSEP {c.codigo_susep}" if c.codigo_susep else "")),
    ]):
        x = MARGEM + 6 * mm + i * meio
        cor = _TEMA.cor_pdf("sobre-primaria")
        _par(cv, f'<font size="7.5" color="{cor}">{titulo}</font><br/>'
                 f'<font size="10.5" color="{cor}"><b>{_e(nome)}</b></font><br/>'
                 f'<font size="8" color="{cor}">{_e(extra)}</font>', "c-item", x, y - 3.5 * mm, meio - 10 * mm)
    y -= alt_barra + 5 * mm

    if simulado:
        _par(cv, "<b>AMBIENTE DE TESTE:</b> esta cotação contém valores SIMULADOS e não representa oferta real "
                 "de nenhuma seguradora.", "alerta", MARGEM + 6, y - 6, LARGURA - 12)
    cv.restoreState()
    _rodape(cv, doc, numero, emitido, logos)


# ----------------------------------------------------------------- documento

def gerar_pdf_cotacao(cotacao: Cotacao, resultados: list[CotacaoResultado],
                      incluir_demais: bool = True, emitido_por: str | None = None) -> bytes:
    """`resultados` = seguradoras escolhidas para a proposta (normalmente as ACEITAS)."""
    buf = BytesIO()
    agora = datetime.now(TZ)
    emitido = agora.strftime("%d/%m/%Y %H:%M")
    numero = cotacao.codigo
    validade = min((r.validade_dias for r in resultados if r.validade_dias), default=30)
    simulado = any(r.simulado for r in resultados)
    resultados = sorted(resultados, key=lambda r: r.premio_mensal or Decimal("1e12"))

    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=MARGEM, rightMargin=MARGEM,
                          title=f"Cotação {numero}", author="Grupo Fedcorp")
    miolo = Frame(MARGEM, 22 * mm, LARGURA, A4[1] - 22 * mm - 28 * mm, leftPadding=0, rightPadding=0,
                  topPadding=0, bottomPadding=0)

    logos = _logos_da_cotacao(cotacao)

    def pagina(cv, d):
        _cabecalho(cv, d, numero, logos)
        _rodape(cv, d, numero, emitido, logos)

    doc.addPageTemplates([
        PageTemplate(id="capa", frames=[Frame(MARGEM, 22 * mm, LARGURA, 20 * mm)],
                     onPage=lambda cv, d: _capa(cv, d, cotacao, numero, emitido, validade, simulado, logos)),
        PageTemplate(id="miolo", frames=[miolo], onPage=pagina),
    ])
    alerta = Paragraph("<b>AMBIENTE DE TESTE:</b> esta cotação contém valores SIMULADOS e não "
                       "representa oferta real de nenhuma seguradora.", ST["alerta"])
    el: list = [NextPageTemplate("miolo"), PageBreak()]

    # 2. Cotação de seguro: uma coluna por seguradora
    el.append(Paragraph("Cotação de Seguro Fiança Locatícia", ST["titulo"]))
    el.append(Paragraph(
        f"<b>Nº {numero}</b> · Emitida em {emitido} · Válida por {validade} dias "
        f"(até {(agora.date() + relativedelta(days=validade)):%d/%m/%Y})"
        + (f" · Emitida por {_e(emitido_por)}" if emitido_por else ""), ST["sub"]))
    if simulado:
        el.append(alerta)
    if resultados:
        el += _grades(resultados, cotacao, franquias=False)
        el.append(Paragraph(
            ("Seguradoras ordenadas do menor para o maior prêmio mensal. " if len(resultados) > 1 else "")
            + "LMI = Limite Máximo de Indenização de cada cobertura. \"-\" = cobertura não oferecida ou não "
              "solicitada nesta cotação.", ST["peq"]))
        mensagens = [r for r in resultados if r.mensagem and not r.simulado]  # o simulado já tem o alerta
        if mensagens:
            el.append(Paragraph("Observações das seguradoras", ST["h2"]))
            el += [Paragraph(f"<b>{_e(r.seguradora.rotulo)}:</b> {_e(r.mensagem)}", ST["txt"]) for r in mensagens]

        # 3. Franquias
        el.append(PageBreak())
        el.append(Paragraph("Franquias", ST["titulo"]))
        el.append(Paragraph("Participação do segurado em cada cobertura: a informada na cotação ou, sem ela, a regra "
                            "das condições gerais de cada seguradora.", ST["sub"]))
        el += _grades(resultados, cotacao, franquias=True)
        el.append(Paragraph(
            "Em negrito: franquia informada pela seguradora nesta cotação. Sem negrito: regra das condições gerais "
            "do produto. \"Não informada\" = sem informação na cotação nem nas condições gerais consultadas. "
            "\"-\" = cobertura não oferecida ou não solicitada.", ST["peq"]))
        el += _avisos_franquia(resultados)
        el.append(Spacer(1, 8 * mm))  # os dados da cotação seguem na mesma página, se couberem
    else:
        el.append(Paragraph("Nenhuma seguradora selecionada.", ST["txt"]))

    # 4. Dados da cotação
    a, c = cotacao.administradora, cotacao.corretora
    el.append(Paragraph("Dados da cotação", ST["titulo"]))
    el.append(Paragraph("Administradora e corretora", ST["h2"]))
    el.append(_tabela_chave_valor([
        ("Administradora", a.nome), ("Corretora", c.nome),
        ("CNPJ", fmt_cnpj(a.cnpj)), ("CNPJ", fmt_cnpj(c.cnpj)),
        ("CRECI", a.creci or "-"), ("SUSEP", c.codigo_susep or "-"),
        ("Contato", " · ".join(x for x in [fmt_telefone(a.telefone or ""), a.email or ""] if x) or "-"),
        ("Contato", " · ".join(x for x in [fmt_telefone(c.telefone or ""), c.email or ""] if x) or "-"),
    ]))
    el.append(Paragraph("Pretendente (locatário)", ST["h2"]))
    el.append(_tabela_chave_valor([
        ("Nome", cotacao.nome), (rotulo_documento(cotacao.cpf), fmt_cpf_cnpj(cotacao.cpf)),
        ("Telefone", fmt_telefone(cotacao.telefone)), ("E-mail", cotacao.email),
    ]))
    el.append(Paragraph("Imóvel em análise", ST["h2"]))
    el.append(_tabela_chave_valor([
        ("Endereço", cotacao.endereco_completo),
        ("Finalidade", cotacao.finalidade.value.capitalize()),
    ], colunas=1))

    el.append(Paragraph("Composição mensal da locação", ST["h2"]))
    linhas = [["Item", "Valor mensal"]]
    for campo, rotulo in COMPONENTES_LOCACAO:
        valor = getattr(cotacao, campo) or Decimal(0)
        if valor > 0:
            linhas.append([rotulo, fmt_moeda(valor)])
    linhas.append(["Total mensal", fmt_moeda(cotacao.total_mensal)])
    t = Table(linhas, colWidths=[LARGURA * 0.6, LARGURA * 0.4])
    _estilo_grade(t, len(linhas), total=True)
    t.setStyle(TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT")]))
    el.append(t)

    # Demais seguradoras consultadas
    escolhidos = {r.id for r in resultados}
    demais = [r for r in cotacao.resultados if r.id not in escolhidos]
    if incluir_demais and demais:
        rot = {StatusResultado.ACEITA: "Aceita (não incluída)", StatusResultado.RECUSADA: "Recusada",
               StatusResultado.EM_ANALISE: "Em análise", StatusResultado.ERRO: "Sem resposta"}
        dem = [["Seguradora", "Situação"]] + [[r.seguradora.rotulo, rot[r.status]] for r in demais]
        t = Table(dem, colWidths=[LARGURA * 0.5, LARGURA * 0.5])
        _estilo_grade(t, len(dem))
        el.append(KeepTogether([Paragraph("Demais seguradoras consultadas", ST["h2"]), t]))

    # Condições
    condicoes = [Paragraph("Condições importantes", ST["h2"])]
    for texto in [
        "Esta cotação não garante a contratação. A emissão da apólice depende da aceitação final da "
        "seguradora, da confirmação dos dados e do pagamento do prêmio.",
        "Os valores podem ser alterados se houver divergência entre as informações declaradas e as apuradas.",
        "LMI = Limite Máximo de Indenização por cobertura, conforme as condições gerais de cada seguradora.",
        "Franquia = parte do prejuízo que fica por conta do segurado em cada sinistro, conforme a cobertura.",
        f"Valores de prêmio calculados para {cotacao.vigencia_meses} meses de vigência e reajuste pelo "
        f"{cotacao.indice_reajuste.value}. Consulte as condições gerais de cada produto na SUSEP.",
    ]:
        condicoes.append(Paragraph("• " + texto, ST["txt"]))
    el.append(KeepTogether(condicoes))

    doc.build(el)
    return buf.getvalue()


def nome_arquivo_pdf(cotacao: Cotacao) -> str:
    return f"{cotacao.codigo}_{date.today():%Y%m%d}.pdf"
