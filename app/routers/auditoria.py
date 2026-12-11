"""Trilha de auditoria e política de retenção (somente ADMIN). Só leitura: não há edição nem exclusão."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import Auditoria, Usuario
from ..security import exigir_admin, validar_csrf
from ..services import retencao
from ..templating import flash, render

router = APIRouter(prefix="/auditoria")


@router.get("")
def listar(request: Request, acao: str = "", entidade: str = "", usuario_email: str = "", de: str = "",
           ate: str = "", resultado: str = "", db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_admin)):
    q = db.query(Auditoria)
    if acao:
        q = q.filter(Auditoria.acao == acao)
    if entidade:
        q = q.filter(Auditoria.entidade == entidade)
    if resultado:
        q = q.filter(Auditoria.resultado == resultado)
    if usuario_email.strip():
        q = q.filter(Auditoria.usuario_email.contains(usuario_email.strip().lower()))
    try:
        if de:
            q = q.filter(Auditoria.criado_em >= datetime.fromisoformat(de))
        if ate:
            q = q.filter(Auditoria.criado_em < datetime.fromisoformat(ate).replace(hour=23, minute=59, second=59))
    except ValueError:
        pass
    cfg = get_settings()
    return render(
        request, "auditoria.html", itens=q.order_by(Auditoria.id.desc()).limit(500).all(),
        acoes=[a for (a,) in db.query(Auditoria.acao).distinct().order_by(Auditoria.acao)],
        entidades=[e for (e,) in db.query(Auditoria.entidade).distinct().order_by(Auditoria.entidade)],
        filtros=dict(acao=acao, entidade=entidade, usuario_email=usuario_email, de=de, ate=ate, resultado=resultado),
        retencao_cotacoes=cfg.retencao_cotacoes_dias, retencao_logs=cfg.retencao_logs_dias)


@router.post("/retencao", dependencies=[Depends(validar_csrf)])
def aplicar_retencao(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_admin)):
    r = retencao.aplicar_retencao(db, usuario, request)
    flash(request, f"Política de retenção aplicada: {r['cotacoes_anonimizadas']} cotação(ões) anonimizada(s), "
                   f"{r['logs_apagados']} registro(s) de auditoria e {r['consultas_apagadas']} de consultas apagados.")
    return RedirectResponse("/auditoria", status_code=303)
