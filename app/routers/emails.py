"""Fila de e-mails (somente ADMIN): o que saiu, o que está pendente e o erro da última tentativa."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import EmailFila, Usuario
from ..security import exigir_admin, validar_csrf
from ..services import auditoria, email
from ..templating import flash, render

router = APIRouter(prefix="/administrativo/emails")


@router.get("")
def listar(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_admin)):
    itens = db.query(EmailFila).order_by(EmailFila.id.desc()).limit(100).all()
    nome, endereco = email.remetente()
    return render(request, "emails.html", itens=itens, provedor=email.provedor(), remetente=endereco,
                  simulacao=email.provedor() == email.SIMULACAO, maximo=email.MAX_TENTATIVAS)


@router.post("/{mensagem_id}/reenviar", dependencies=[Depends(validar_csrf)])
def reenviar(mensagem_id: int, request: Request, db: Session = Depends(get_db),
             usuario: Usuario = Depends(exigir_admin)):
    mensagem = db.get(EmailFila, mensagem_id)
    if not mensagem:
        raise HTTPException(404)
    if email.reenviar(db, mensagem):
        auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "EmailFila", mensagem.id, "reenvio pedido")
        flash(request, f"Mensagem nº {mensagem.id} volta para a fila e sai no próximo ciclo.")
    else:
        flash(request, "Esta mensagem já foi enviada.", "erro")
    return RedirectResponse("/administrativo/emails", status_code=303)
