"""Relatórios da equipe interna: apólices a vencer, produção e comissão dos gerentes comerciais."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..enums import Seguradora
from ..models import (
    Administradora, Apolice, ApoliceNaoRenovacao, Corretor, Cotacao, CotacaoCorretor, GerenteComercial, Parcela,
    Usuario,
)
from ..security import exigir_relatorios
from ..services import auditoria, comissoes
from ..templating import render

router = APIRouter(prefix="/relatorios")
ZERO = Decimal("0.00")


def _periodo(de: str, ate: str, padrao_de: date, padrao_ate: date) -> tuple[date, date]:
    def ler(texto: str, padrao: date) -> date:
        try:
            return date.fromisoformat(texto)
        except (TypeError, ValueError):
            return padrao
    inicio, fim = ler(de, padrao_de), ler(ate, padrao_ate)
    return (inicio, fim) if inicio <= fim else (fim, inicio)


def _id(texto: str) -> int | None:
    return int(texto) if texto.isdigit() else None


@router.get("/apolices-a-vencer")
def apolices_a_vencer(request: Request, de: str = "", ate: str = "", situacao: str = "",
                      db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_relatorios)):
    hoje = date.today()
    inicio, fim = _periodo(de, ate, hoje, hoje + timedelta(days=60))
    apolices = (db.query(Apolice).filter(Apolice.fim_vigencia >= inicio, Apolice.fim_vigencia <= fim)
                .options(selectinload(Apolice.cotacao).selectinload(Cotacao.administradora)
                         .selectinload(Administradora.gerente))
                .order_by(Apolice.fim_vigencia).limit(1000).all())
    ids = [a.id for a in apolices]  # só o que diz respeito às apólices exibidas
    renovadas = {a.renovacao_de_id: a for a in db.query(Apolice).filter(Apolice.renovacao_de_id.in_(ids))}
    declaradas = {n.apolice_id: n for n in db.query(ApoliceNaoRenovacao).filter(ApoliceNaoRenovacao.apolice_id.in_(ids))}
    linhas = []
    for a in apolices:
        estado = "RENOVADA" if a.id in renovadas else "NAO_RENOVADA" if a.id in declaradas else "PENDENTE"
        if situacao and situacao != estado:
            continue
        linhas.append({"a": a, "estado": estado, "renovacao": renovadas.get(a.id), "declaracao": declaradas.get(a.id),
                       "dias": (a.fim_vigencia - hoje).days})
    auditoria.registrar(db, request, usuario, auditoria.VISUALIZAR, "Relatorio", None, "apólices a vencer")
    return render(request, "relatorios/apolices_a_vencer.html", linhas=linhas,
                  filtros=dict(de=inicio.isoformat(), ate=fim.isoformat(), situacao=situacao))


@router.get("/producao")
def producao(request: Request, de: str = "", ate: str = "", seguradora: str = "", administradora_id: str = "",
             corretor_id: str = "", gerente_id: str = "", tipo: str = "", db: Session = Depends(get_db),
             usuario: Usuario = Depends(exigir_relatorios)):
    """Apólices registradas no período (data de início da vigência), com os filtros da tela."""
    hoje = date.today()
    inicio, fim = _periodo(de, ate, hoje.replace(day=1), hoje)
    q = (db.query(Apolice).join(Cotacao).join(Administradora, Cotacao.administradora_id == Administradora.id)
         .filter(Apolice.inicio_vigencia >= inicio, Apolice.inicio_vigencia <= fim)
         # carrega tudo o que a tela mostra em poucas consultas, em vez de uma por apólice
         .options(selectinload(Apolice.itens).selectinload(Parcela.comissoes),
                  selectinload(Apolice.cotacao).selectinload(Cotacao.administradora).selectinload(Administradora.gerente),
                  selectinload(Apolice.cotacao).selectinload(Cotacao.corretores).selectinload(CotacaoCorretor.corretor)))
    if seguradora in Seguradora.__members__:
        q = q.filter(Apolice.seguradora == Seguradora(seguradora))
    if _id(administradora_id):
        q = q.filter(Cotacao.administradora_id == _id(administradora_id))
    if _id(gerente_id):
        q = q.filter(Administradora.gerente_id == _id(gerente_id))
    if _id(corretor_id):
        q = q.filter(Cotacao.id.in_(db.query(CotacaoCorretor.cotacao_id).filter_by(corretor_id=_id(corretor_id))))
    if tipo == "NOVO":
        q = q.filter(Apolice.renovacao_de_id.is_(None))
    elif tipo == "RENOVACAO":
        q = q.filter(Apolice.renovacao_de_id.is_not(None))
    linhas = []
    for a in q.order_by(Apolice.inicio_vigencia, Apolice.id).limit(2000).all():
        receber = sum((p.comissao_seguradora or ZERO for p in a.itens), ZERO)
        repasse = sum((k.valor for p in a.itens for k in p.comissoes), ZERO)
        linhas.append({"a": a, "receber": receber, "repasse": repasse, "resultado": receber - repasse,
                       "corretores": ", ".join(v.corretor.nome for v in a.cotacao.corretores)})
    totais = {
        "apolices": len(linhas), "novas": sum(1 for x in linhas if not x["a"].renovacao_de_id),
        "renovacoes": sum(1 for x in linhas if x["a"].renovacao_de_id),
        "premio_total": sum((x["a"].premio_total for x in linhas), ZERO),
        "premio_liquido": sum((x["a"].premio_liquido or x["a"].premio_total for x in linhas), ZERO),
        "receber": sum((x["receber"] for x in linhas), ZERO), "repasse": sum((x["repasse"] for x in linhas), ZERO),
    }
    totais["resultado"] = totais["receber"] - totais["repasse"]
    auditoria.registrar(db, request, usuario, auditoria.VISUALIZAR, "Relatorio", None, "produção")
    return render(
        request, "relatorios/producao.html", linhas=linhas, totais=totais, seguradoras=list(Seguradora),
        administradoras=db.query(Administradora).order_by(Administradora.razao_social).all(),
        corretores=db.query(Corretor).order_by(Corretor.nome).all(),
        gerentes=db.query(GerenteComercial).order_by(GerenteComercial.nome).all(),
        filtros=dict(de=inicio.isoformat(), ate=fim.isoformat(), seguradora=seguradora,
                     administradora_id=administradora_id, corretor_id=corretor_id, gerente_id=gerente_id, tipo=tipo))


@router.get("/gerentes")
def comissao_gerentes(request: Request, de: str = "", ate: str = "", db: Session = Depends(get_db),
                      usuario: Usuario = Depends(exigir_relatorios)):
    hoje = date.today()
    inicio, fim = _periodo(de, ate, hoje.replace(day=1), hoje)
    linhas = comissoes.resultado_gerentes(db, inicio, fim)
    auditoria.registrar(db, request, usuario, auditoria.VISUALIZAR, "Relatorio", None, "comissão dos gerentes")
    return render(request, "relatorios/gerentes.html", linhas=linhas,
                  filtros=dict(de=inicio.isoformat(), ate=fim.isoformat()))
