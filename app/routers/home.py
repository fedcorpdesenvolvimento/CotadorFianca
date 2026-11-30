from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..enums import Perfil, StatusResultado
from ..models import Cotacao, CotacaoResultado, Usuario
from ..security import usuario_atual
from ..templating import render

router = APIRouter()


@router.get("/")
def dashboard(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    q =db.query(Cotacao)
    if usuario.perfil == Perfil.CLIENTE:
        q = q.filter(Cotacao.administradora_id == usuario.administradora_id)
    total = q.count()
    recentes = q.order_by(Cotacao.id.desc()).limit(8).all()
    ids = [c.id for c in q.with_entities(Cotacao.id)]
    aceitas = (db.query(func.count(func.distinct(CotacaoResultado.cotacao_id)))
               .filter(CotacaoResultado.cotacao_id.in_(ids), CotacaoResultado.status == StatusResultado.ACEITA)
               .scalar()) if ids else 0
    return render(request, "dashboard.html", total=total, aceitas=aceitas, recentes=recentes)
