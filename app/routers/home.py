"""Tela inicial: painel das cotações por situação, com pendências e prazos."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..enums import PERFIS_OPERACAO, Perfil, StatusResultado
from ..models import Apolice, ApoliceNaoRenovacao, Cotacao, Usuario
from ..security import usuario_atual
from ..templating import render
from .. import tema as temas

router = APIRouter()


@router.get("/tema.css", include_in_schema=False)
def tema_css():
    """Variáveis do tema ativo (TEMA), para todas as telas, inclusive as públicas. O endereço leva a versão
    (?v=...), então pode ficar em cache; mudou o tema, muda o endereço."""
    return Response(temas.ativo().css, media_type="text/css; charset=utf-8",
                    headers={"Cache-Control": "public, max-age=31536000, immutable"})

LIMITE = 500  # cotações mais recentes mostradas no painel

# (código, rótulo, cor) — na ordem dos cartões; as cores vêm do tema (extras "--painel-*" em app/temas/)
SITUACOES = [
    ("SOLICITADO", "Orçamento solicitado", "var(--painel-SOLICITADO)"),
    ("EM_ANALISE", "Em análise na seguradora", "var(--painel-EM_ANALISE)"),
    ("APROVADO", "Aprovado", "var(--painel-APROVADO)"),
    ("RECUSADO", "Recusado", "var(--painel-RECUSADO)"),
    ("VIGENTE", "Vigente", "var(--painel-VIGENTE)"),
    ("VENCIDO", "Vencido", "var(--painel-VENCIDO)"),
]


def situacao_da_cotacao(c: Cotacao, hoje: date) -> str:
    """Uma situação por cotação, do estágio mais avançado para o inicial."""
    if c.apolices:
        fim = c.apolices[-1].fim_vigencia
        return "VIGENTE" if fim is None or fim >= hoje else "VENCIDO"
    respostas = {r.status for r in c.resultados}
    if StatusResultado.ACEITA in respostas:
        return "APROVADO"
    if StatusResultado.EM_ANALISE in respostas:
        return "EM_ANALISE"
    if StatusResultado.RECUSADA in respostas:
        return "RECUSADO"
    return "SOLICITADO"  # ainda sem resposta útil (processando ou só erros)


@router.get("/")
def painel(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    if usuario.perfil not in PERFIS_OPERACAO:
        return RedirectResponse("/financeiro/contas-a-pagar", status_code=303)
    hoje = date.today()
    q = (db.query(Cotacao).filter(Cotacao.anonimizada_em.is_(None))
         .options(selectinload(Cotacao.resultados), selectinload(Cotacao.apolices), selectinload(Cotacao.contratacao),
                  selectinload(Cotacao.administradora)))
    if usuario.perfil == Perfil.CLIENTE:
        q = q.filter(Cotacao.administradora_id == usuario.administradora_id)
    total = q.count()
    cotacoes = q.order_by(Cotacao.id.desc()).limit(LIMITE).all()

    ids = [a.id for c in cotacoes for a in c.apolices]  # só o que diz respeito às cotações exibidas
    renovadas = {i for (i,) in db.query(Apolice.renovacao_de_id).filter(Apolice.renovacao_de_id.in_(ids))}
    declaradas = {i for (i,) in db.query(ApoliceNaoRenovacao.apolice_id)
                  .filter(ApoliceNaoRenovacao.apolice_id.in_(ids))}
    rotulos = {codigo: (rotulo, cor) for codigo, rotulo, cor in SITUACOES}
    contagem = {codigo: 0 for codigo, _, _ in SITUACOES}
    linhas, aguardando = [], 0
    for c in cotacoes:
        situacao = situacao_da_cotacao(c, hoje)
        contagem[situacao] += 1
        apolice = c.apolices[-1] if c.apolices else None

        pendencias = []
        for r in c.resultados:
            if r.proxima_consulta_em:
                pendencias.append(f"{r.seguradora.rotulo}: aguardando resposta")
                aguardando += 1
            elif r.status == StatusResultado.ERRO:
                pendencias.append(f"{r.seguradora.rotulo}: erro na consulta")
        if situacao == "APROVADO" and c.contratacao:
            pendencias.append("Contratação solicitada: falta registrar a apólice")
        elif situacao == "APROVADO":
            pendencias.append("Apólice ainda não registrada")
        if (apolice and apolice.fim_vigencia and apolice.fim_vigencia <= hoje
                and apolice.id not in renovadas and apolice.id not in declaradas):
            pendencias.append("Apólice vencida sem renovação")

        dias = None  # dias até o fim da vigência (apólice) ou até a cotação perder a validade
        if apolice and apolice.fim_vigencia:
            dias = (apolice.fim_vigencia - hoje).days
        elif situacao == "APROVADO":
            validades = [r.validade_dias for r in c.resultados_aceitos if r.validade_dias]
            if validades:
                dias = (c.criado_em.date() + timedelta(days=min(validades)) - hoje).days

        atualizada = max([c.criado_em] + [r.criado_em for r in c.resultados] + [a.criado_em for a in c.apolices])
        linhas.append({"c": c, "situacao": situacao, "rotulo": rotulos[situacao][0], "cor": rotulos[situacao][1],
                       "pendencias": pendencias, "dias": dias, "atualizada": atualizada, "apolice": apolice})
    return render(request, "dashboard.html", linhas=linhas, total=total, limite=LIMITE, aguardando=aguardando,
                  cartoes=[(codigo, rotulo, cor, contagem[codigo]) for codigo, rotulo, cor in SITUACOES])
