"""Comissões: repasse a administradoras e corretores, apólices, parcelas, contas a pagar e relatórios.

Regras (definidas com a Fedcorp em 30/11/2026):
- Cada seguradora tem o % de comissão que a corretora (Peaga) recebe e um % de desconto.
- A administradora tem o seu % de comissão, um gerente comercial e 0..N corretores, cada um com o
  seu %. A cotação nasce com uma cópia desses corretores e pode ser ajustada.
- Repasse total = % da administradora + soma dos % dos corretores. Se passar da comissão que a
  Peaga recebe de uma seguradora, o sistema ALERTA (não bloqueia).
- A comissão é SEMPRE sobre o PRÊMIO LÍQUIDO: líquido × %, dividido pelo número de parcelas do
  seguro. À vista (1 parcela) a comissão sai de uma vez; parcelado, acompanha o parcelamento.
- Cada parcela gera um "contas a pagar" por beneficiário. A comissão nasce PREVISTA, vira LIBERADA
  quando a parcela é baixada (cliente pagou) e PAGA quando o repasse é feito.
- Antecipação: se a seguradora quita de uma vez toda a comissão dela com a Peaga, TODAS as
  comissões da apólice são liberadas para os corretores.
- Gerente comercial: sobre as administradoras dele, num período, (tudo o que a Peaga recebeu das
  seguradoras − tudo o que pagou de comissão) × % do gerente.
- A baixa das parcelas hoje é manual. Importação de arquivo e consulta por API às seguradoras
  entram depois, usando `marcar_parcela_paga(..., origem=...)`.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from dateutil.relativedelta import relativedelta
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..enums import Perfil, Seguradora
from ..models import (
    Administradora, Apolice, ApoliceNaoRenovacao, ComissaoPagar, Cotacao, GerenteComercial, Parcela,
    SeguradoraComercial, Usuario,
)
from ..validators import fmt_pct

CENTAVO = Decimal("0.01")
ZERO = Decimal("0.00")
PREVISTA, LIBERADA, PAGA = "PREVISTA", "LIBERADA", "PAGA"
MANUAL, IMPORTACAO, API = "MANUAL", "IMPORTACAO", "API"


def comerciais(db: Session) -> dict[Seguradora, SeguradoraComercial]:
    return {s.seguradora: s for s in db.query(SeguradoraComercial).all()}


def repasse_administradora(adm: Administradora) -> Decimal:
    """% total repassado nas cotações desta administradora: o dela mais o dos corretores vinculados."""
    return (adm.comissao_pct or Decimal(0)) + sum((v.comissao_pct or Decimal(0)) for v in adm.corretores)


def repasse_cotacao(c: Cotacao) -> Decimal:
    return (c.administradora.comissao_pct or Decimal(0)) + sum((v.comissao_pct or Decimal(0)) for v in c.corretores)


def alertas_repasse(db: Session, repasse: Decimal, seguradoras: list[Seguradora] | None = None) -> list[str]:
    """Uma frase por seguradora em que o repasse passa da comissão que a Peaga recebe."""
    config = comerciais(db)
    alertas = []
    for s in (seguradoras or list(Seguradora)):
        c = config.get(s)
        if c is not None and repasse > c.comissao_pct:
            alertas.append(f"{s.rotulo}: repasse de {fmt_pct(repasse)} é maior que a comissão recebida "
                           f"({fmt_pct(c.comissao_pct)}).")
    return alertas


def _fatiar(total: Decimal, partes: int) -> list[Decimal]:
    """Divide em parcelas iguais; a diferença de centavos fica na última."""
    base = (total / partes).quantize(CENTAVO, rounding=ROUND_HALF_UP)
    return [base] * (partes - 1) + [total - base * (partes - 1)]


def _percentual(valor: Decimal, pct: Decimal | None) -> Decimal:
    return (valor * (pct or Decimal(0)) / 100).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def registrar_apolice(db: Session, cotacao: Cotacao, seguradora: Seguradora, numero: str, premio_total: Decimal,
                      premio_liquido: Decimal, parcelas: int, primeiro_vencimento: date, inicio_vigencia: date,
                      fim_vigencia: date, usuario: Usuario, renovacao_de: Apolice | None = None) -> Apolice:
    """Cria a apólice, as parcelas (mensais) e o contas a pagar de cada beneficiário.

    Comissão de cada um = prêmio líquido × %, dividida igualmente pelas parcelas.
    """
    comercial = comerciais(db).get(seguradora)
    apolice = Apolice(
        cotacao_id=cotacao.id, seguradora=seguradora, numero=numero, premio_total=premio_total,
        premio_liquido=premio_liquido, parcelas_qtd=parcelas, inicio_vigencia=inicio_vigencia,
        fim_vigencia=fim_vigencia, usuario_id=usuario.id, renovacao_de_id=renovacao_de.id if renovacao_de else None,
        comissao_seguradora_pct=comercial.comissao_pct if comercial else None)
    beneficiarios = []  # (tipo, administradora_id, corretor_id, nome, %)
    adm = cotacao.administradora
    if adm.comissao_pct:
        beneficiarios.append(("ADMINISTRADORA", adm.id, None, adm.nome, adm.comissao_pct))
    for v in cotacao.corretores:
        if v.comissao_pct:
            beneficiarios.append(("CORRETOR", None, v.corretor_id, v.corretor.nome, v.comissao_pct))

    valores = _fatiar(premio_total, parcelas)
    receber = _fatiar(_percentual(premio_liquido, apolice.comissao_seguradora_pct), parcelas)
    fatias = [_fatiar(_percentual(premio_liquido, pct), parcelas) for *_, pct in beneficiarios]
    for i in range(parcelas):
        parcela = Parcela(numero=i + 1, vencimento=primeiro_vencimento + relativedelta(months=i),
                          valor=valores[i], comissao_seguradora=receber[i])
        for (tipo, adm_id, corretor_id, nome, pct), fatia in zip(beneficiarios, fatias):
            parcela.comissoes.append(ComissaoPagar(
                tipo_beneficiario=tipo, administradora_id=adm_id, corretor_id=corretor_id, beneficiario_nome=nome,
                percentual=pct, valor=fatia[i], status=PREVISTA))
        apolice.itens.append(parcela)
    db.add(apolice)
    db.flush()
    return apolice


def marcar_parcela_paga(parcela: Parcela, data: date, origem: str = MANUAL) -> int:
    """Baixa a parcela paga pelo cliente: a Peaga recebe a comissão dela e as comissões são liberadas."""
    if parcela.paga_em:
        return 0
    parcela.paga_em, parcela.origem_pagamento = data, origem
    parcela.comissao_recebida_em = parcela.comissao_recebida_em or data
    liberadas = [c for c in parcela.comissoes if c.status == PREVISTA]
    for c in liberadas:
        c.status = LIBERADA
    return len(liberadas)


def quitar_comissao_seguradora(apolice: Apolice, data: date) -> int:
    """Antecipação: a seguradora quitou toda a comissão dela; libera todas as comissões da apólice."""
    apolice.comissao_quitada_em = data
    liberadas = 0
    for parcela in apolice.itens:
        parcela.comissao_recebida_em = parcela.comissao_recebida_em or data
        for c in parcela.comissoes:
            if c.status == PREVISTA:
                c.status, liberadas = LIBERADA, liberadas + 1
    return liberadas


def pagar_comissao(comissao: ComissaoPagar, data: date) -> None:
    if comissao.status != LIBERADA:
        raise ValueError("Só é possível pagar comissão liberada (parcela paga ou comissão quitada pela seguradora).")
    comissao.status, comissao.pago_em = PAGA, data


# ---------------- vencimento e renovação ----------------

def renovada(db: Session, apolice: Apolice) -> Apolice | None:
    return db.query(Apolice).filter_by(renovacao_de_id=apolice.id).first()


def apolices_vencidas_pendentes(db: Session, usuario: Usuario, hoje: date | None = None) -> list[Apolice]:
    """Apólices vencidas (até hoje) que não foram renovadas nem tiveram a não renovação declarada.

    Usadas no alerta que trava a tela. CLIENTE só vê as da própria administradora.
    """
    hoje = hoje or date.today()
    renovadas = db.query(Apolice.renovacao_de_id).filter(Apolice.renovacao_de_id.is_not(None))
    declaradas = db.query(ApoliceNaoRenovacao.apolice_id)
    q = (db.query(Apolice).join(Cotacao)
         .filter(Apolice.fim_vigencia.is_not(None), Apolice.fim_vigencia <= hoje,
                 Apolice.id.not_in(renovadas), Apolice.id.not_in(declaradas)))
    if usuario.perfil == Perfil.CLIENTE:
        q = q.filter(Cotacao.administradora_id == usuario.administradora_id)
    return q.order_by(Apolice.fim_vigencia).limit(50).all()


# ---------------- comissão do gerente comercial ----------------

def _dinheiro(valor) -> Decimal:
    return Decimal(str(valor or 0)).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def resultado_gerentes(db: Session, de: date, ate: date) -> list[dict]:
    """Por gerente, no período: recebido das seguradoras, pago em comissões, resultado e a comissão dele.

    Regime de caixa: "recebido" conta a parcela pela data em que a comissão entrou
    (`comissao_recebida_em`); "pago" conta a comissão pela data do repasse (`pago_em`).
    São quatro consultas no total, qualquer que seja o número de gerentes e administradoras.
    """
    recebido = {adm_id: _dinheiro(total) for adm_id, total in (
        db.query(Cotacao.administradora_id, func.sum(Parcela.comissao_seguradora))
        .join(Apolice, Apolice.cotacao_id == Cotacao.id).join(Parcela, Parcela.apolice_id == Apolice.id)
        .filter(Parcela.comissao_recebida_em >= de, Parcela.comissao_recebida_em <= ate)
        .group_by(Cotacao.administradora_id))}
    pago = {adm_id: _dinheiro(total) for adm_id, total in (
        db.query(Cotacao.administradora_id, func.sum(ComissaoPagar.valor))
        .join(Apolice, Apolice.cotacao_id == Cotacao.id).join(Parcela, Parcela.apolice_id == Apolice.id)
        .join(ComissaoPagar, ComissaoPagar.parcela_id == Parcela.id)
        .filter(ComissaoPagar.status == PAGA, ComissaoPagar.pago_em >= de, ComissaoPagar.pago_em <= ate)
        .group_by(Cotacao.administradora_id))}
    carteira: dict[int, list[Administradora]] = {}
    for adm in (db.query(Administradora).filter(Administradora.gerente_id.is_not(None))
                .order_by(Administradora.razao_social)):
        carteira.setdefault(adm.gerente_id, []).append(adm)

    linhas = []
    for g in db.query(GerenteComercial).order_by(GerenteComercial.nome).all():
        adms = carteira.get(g.id, [])
        detalhe = [{"administradora": adm.nome, "recebido": recebido.get(adm.id, ZERO), "pago": pago.get(adm.id, ZERO),
                    "resultado": recebido.get(adm.id, ZERO) - pago.get(adm.id, ZERO)}
                   for adm in adms if adm.id in recebido or adm.id in pago]
        total_recebido = sum((d["recebido"] for d in detalhe), ZERO)
        total_pago = sum((d["pago"] for d in detalhe), ZERO)
        resultado = total_recebido - total_pago
        linhas.append({"gerente": g, "administradoras": len(adms), "detalhe": detalhe, "recebido": total_recebido,
                       "pago": total_pago, "resultado": resultado,
                       "comissao": _percentual(resultado, g.comissao_pct) if resultado > 0 else ZERO})
    return linhas
