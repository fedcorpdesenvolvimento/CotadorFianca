"""Sino de novidades: avisos de que alguma cotação do usuário mudou (ex.: seguradora respondeu depois)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Notificacao, Usuario, agora
from ..security import usuario_atual
from ..templating import render

router = APIRouter()


def nao_lidas(db: Session, usuario_id: int) -> int:
    return db.query(Notificacao).filter_by(usuario_id=usuario_id, lida_em=None).count()


@router.get("/api/notificacoes/contagem")
def contagem(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    """Usada pelo sino para se atualizar sem recarregar a página."""
    return {"nao_lidas": nao_lidas(db, usuario.id)}


@router.get("/notificacoes")
def listar(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    itens = (db.query(Notificacao).filter_by(usuario_id=usuario.id)
             .order_by(Notificacao.id.desc()).limit(100).all())
    novas = {n.id for n in itens if n.lida_em is None}
    for n in itens:  # abrir a lista marca tudo como lido
        if n.lida_em is None:
            n.lida_em = agora()
    db.commit()
    return render(request, "notificacoes.html", itens=itens, novas=novas, notificacoes_nao_lidas=0)
