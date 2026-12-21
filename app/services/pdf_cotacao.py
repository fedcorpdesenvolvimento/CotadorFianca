"""Geração do PDF da cotação (ReportLab, sem dependências de sistema — roda no Render)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .. import tema
from ..enums import COBERTURAS_OPCIONAIS, COMPONENTES_LOCACAO, StatusResultado
from ..models import Cotacao, CotacaoResultado
from ..validators import fmt_cnpj, fmt_cpf_cnpj, fmt_moeda, fmt_telefone, rotulo_documento

TZ = ZoneInfo("America/Sao_Paulo")
# Cores do tema ativo (bloco "pdf" de app/temas/<TEMA>.json; docs/PADRAO_VISUAL.md). Nunca cor fixa aqui.
_TEMA = tema.ativo()


def _cor(chave: str):
    return colors.HexColor(_TEMA.cor_pdf(chave))


AZUL = _cor("primaria")
CINZA = _cor("superficie-alt")
BORDA = _cor("borda")
TEXTO_SUAVE = _cor("texto-suave")
CABECALHO_TEXTO = _cor("sobre-primaria")
FUNDO = _cor("superficie")

_ss = getSampleStyleSheet()
ST = {
    "titulo": ParagraphStyle("titulo", parent=_ss["Title"], fontSize=16, textColor=AZUL, spaceAfter=2, alignment=0),
    "sub": ParagraphStyle("sub", parent=_ss["Normal"], fontSize=9, textColor=TEXTO_SUAVE),
    "h2": ParagraphStyle("h2", parent=_ss["Heading2"], fontSize=11.5, textColor=AZUL, spaceBefore=10, spaceAfter=4),
    "txt": ParagraphStyle("txt", parent=_ss["Normal"], fontSize=9, leading=12),
    "peq": ParagraphStyle("peq", parent=_ss["Normal"], fontSize=7.5, leading=10, textColor=TEXTO_SUAVE),
    "cel": ParagraphStyle("cel", parent=_ss["Normal"], fontSize=8.5, leading=10.5),
    "celb": ParagraphStyle("celb", parent=_ss["Normal"], fontSize=8.5, leading=10.5, fontName="Helvetica-Bold"),
    "dir": ParagraphStyle("dir", parent=_ss["Normal"], fontSize=8.5, leading=10.5, alignment=TA_RIGHT),
    "alerta": ParagraphStyle("alerta", parent=_ss["Normal"], fontSize=9, leading=12,
                             textColor=_cor("erro"), backColor=_cor("erro-fundo"),
                             borderPadding=6, spaceBefore=6, spaceAfter=6),
}

LARGURA = A4[0] - 30 * mm


def _p(texto, estilo="cel"):
    return Paragraph(str(texto) if texto is not None else "-", ST[estilo])


def _tabela_chave_valor(linhas: list[tuple[str, str]], colunas: int = 2) -> Table:
    """Grade rótulo/valor em N pares por linha."""
    dados, linha = [], []
    for rotulo, valor in linhas:
        linha += [_p(rotulo, "celb"), _p(valor)]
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
                   ("BACKGROUND", (0, n_linhas - 1), (-1, n_linhas - 1), _cor("primaria-clara"))]
    t.setStyle(TableStyle(estilo))


def _rodape(canvas, doc, numero: str, emitido: str):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(_cor("neutro-forte"))
    canvas.drawString(15 * mm, 10 * mm, f"Cotação {numero} · emitida em {emitido}")
    canvas.drawRightString(A4[0] - 15 * mm, 10 * mm, f"Página {doc.page}")
    canvas.restoreState()


def gerar_pdf_cotacao(cotacao: Cotacao, resultados: list[CotacaoResultado],
                      incluir_demais: bool = True, emitido_por: str | None = None) -> bytes:
    """`resultados` = seguradoras escolhidas para a proposta (normalmente as ACEITAS)."""
    buf = BytesIO()
    agora = datetime.now(TZ)
    emitido = agora.strftime("%d/%m/%Y %H:%M")
    numero = cotacao.codigo
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=14 * mm, bottomMargin=16 * mm,
                            title=f"Cotação {numero}", author="Grupo Fedcorp")
    el: list = []

    validade = min((r.validade_dias for r in resultados if r.validade_dias), default=30)
    el.append(Paragraph("Cotação de Seguro Fiança Locatícia", ST["titulo"]))
    el.append(Paragraph(
        f"<b>Nº {numero}</b> · Emitida em {emitido} · Válida por {validade} dias "
        f"(até {(agora.date() + relativedelta(days=validade)):%d/%m/%Y})"
        + (f" · Emitida por {emitido_por}" if emitido_por else ""), ST["sub"]))

    if any(r.simulado for r in resultados):
        el.append(Paragraph("<b>AMBIENTE DE TESTE:</b> esta cotação contém valores SIMULADOS e não "
                            "representa oferta real de nenhuma seguradora.", ST["alerta"]))

    # Partes
    a, c = cotacao.administradora, cotacao.corretora
    el.append(Paragraph("Administradora e corretora", ST["h2"]))
    el.append(_tabela_chave_valor([
        ("Administradora", a.nome), ("Corretora", c.nome),
        ("CNPJ", fmt_cnpj(a.cnpj)), ("CNPJ", fmt_cnpj(c.cnpj)),
        ("CRECI", a.creci or "-"), ("SUSEP", c.codigo_susep or "-"),
        ("Contato", " · ".join(x for x in [fmt_telefone(a.telefone or ""), a.email or ""] if x) or "-"),
        ("Contato", " · ".join(x for x in [fmt_telefone(c.telefone or ""), c.email or ""] if x) or "-"),
    ]))

    # Pretendente e imóvel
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

    # Contrato
    fim = cotacao.inicio_vigencia + relativedelta(months=cotacao.vigencia_meses) - relativedelta(days=1)
    el.append(Paragraph("Contrato de locação", ST["h2"]))
    el.append(_tabela_chave_valor([
        ("Vigência", f"{cotacao.vigencia_meses} meses"),
        ("Índice de reajuste", cotacao.indice_reajuste.value),
        ("Início", f"{cotacao.inicio_vigencia:%d/%m/%Y}"), ("Término", f"{fim:%d/%m/%Y}"),
    ]))

    # Composição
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

    # Coberturas solicitadas
    el.append(Paragraph("Coberturas solicitadas", ST["h2"]))
    cob = [["Cobertura", "Contratada"], ["Básica: aluguel e encargos", "Sim"]]
    cob += [[rot, "Sim" if getattr(cotacao, campo) else "Não"] for campo, rot in COBERTURAS_OPCIONAIS]
    t = Table(cob, colWidths=[LARGURA * 0.75, LARGURA * 0.25])
    _estilo_grade(t, len(cob))
    t.setStyle(TableStyle([("ALIGN", (1, 0), (1, -1), "CENTER")]))
    el.append(t)

    # Comparativo
    el.append(Paragraph(
        "Propostas das seguradoras" if len(resultados) > 1 else "Proposta da seguradora", ST["h2"]))
    resultados = sorted(resultados, key=lambda r: r.premio_mensal or Decimal("1e12"))
    if resultados:
        comp = [["Seguradora", "Prêmio mensal", f"Prêmio total ({cotacao.vigencia_meses}m)",
                 "Parcelas", "LMI total", "Protocolo"]]
        for r in resultados:
            comp.append([r.seguradora.rotulo, fmt_moeda(r.premio_mensal), fmt_moeda(r.premio_total),
                         f"até {r.parcelas_max}x" if r.parcelas_max else "-", fmt_moeda(r.lmi_total),
                         _p(r.protocolo or "-")])
        t = Table(comp, colWidths=[w * LARGURA for w in (0.19, 0.15, 0.18, 0.11, 0.17, 0.20)], repeatRows=1)
        _estilo_grade(t, len(comp))
        t.setStyle(TableStyle([("ALIGN", (1, 1), (4, -1), "RIGHT")]))
        el.append(t)
        if len(resultados) > 1:
            el.append(Spacer(1, 3))
            el.append(Paragraph("Ordenado do menor para o maior prêmio mensal.", ST["peq"]))

        # Detalhe por seguradora
        for r in resultados:
            bloco = [Paragraph(f"{r.seguradora.rotulo} — coberturas e limites", ST["h2"])]
            det = [["Cobertura", "LMI (limite máximo de indenização)"]]
            for cb in r.coberturas or []:
                det.append([cb.get("nome"), fmt_moeda(Decimal(cb["lmi"])) if cb.get("lmi") else "-"])
            if len(det) == 1:
                det.append(["Não informado pela seguradora", "-"])
            t = Table(det, colWidths=[LARGURA * 0.6, LARGURA * 0.4])
            _estilo_grade(t, len(det))
            t.setStyle(TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT")]))
            bloco.append(t)
            if r.mensagem:
                bloco += [Spacer(1, 3), Paragraph(r.mensagem, ST["peq"])]
            el.append(KeepTogether(bloco))
    else:
        el.append(Paragraph("Nenhuma seguradora selecionada.", ST["txt"]))

    # Demais seguradoras consultadas
    escolhidos = {r.id for r in resultados}
    demais = [r for r in cotacao.resultados if r.id not in escolhidos]
    if incluir_demais and demais:
        el.append(Paragraph("Demais seguradoras consultadas", ST["h2"]))
        rot = {StatusResultado.ACEITA: "Aceita (não incluída)", StatusResultado.RECUSADA: "Recusada",
               StatusResultado.EM_ANALISE: "Em análise", StatusResultado.ERRO: "Sem resposta"}
        dem = [["Seguradora", "Situação"]] + [[r.seguradora.rotulo, rot[r.status]] for r in demais]
        t = Table(dem, colWidths=[LARGURA * 0.5, LARGURA * 0.5])
        _estilo_grade(t, len(dem))
        el.append(t)

    # Condições
    el.append(Paragraph("Condições importantes", ST["h2"]))
    for texto in [
        "Esta cotação não garante a contratação. A emissão da apólice depende da aceitação final da "
        "seguradora, da confirmação dos dados e do pagamento do prêmio.",
        "Os valores podem ser alterados se houver divergência entre as informações declaradas e as apuradas.",
        "LMI = Limite Máximo de Indenização por cobertura, conforme as condições gerais de cada seguradora.",
        f"Valores de prêmio calculados para {cotacao.vigencia_meses} meses de vigência e reajuste pelo "
        f"{cotacao.indice_reajuste.value}. Consulte as condições gerais de cada produto na SUSEP.",
    ]:
        el.append(Paragraph("• " + texto, ST["txt"]))

    doc.build(el, onFirstPage=lambda cv, d: _rodape(cv, d, numero, emitido),
              onLaterPages=lambda cv, d: _rodape(cv, d, numero, emitido))
    return buf.getvalue()


def nome_arquivo_pdf(cotacao: Cotacao) -> str:
    return f"{cotacao.codigo}_{date.today():%Y%m%d}.pdf"
