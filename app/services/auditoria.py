"""Trilha de auditoria (LGPD): quem fez o quê, quando, com dados restritos.

O registro NUNCA guarda o dado em si (nome, CPF, senha, token): só a ação, a entidade, o
identificador e um detalhe curto sem dados pessoais. Não há tela para alterar ou apagar registros;
eles só saem pela política de retenção (services/retencao.py).
"""

from __future__ import annotations

from fastapi import Request
from sqlalchemy.orm import Session

from ..models import Auditoria, Usuario

# Ações
CRIAR, ALTERAR, EXCLUIR, ANONIMIZAR = "CRIAR", "ALTERAR", "EXCLUIR", "ANONIMIZAR"
VISUALIZAR, BAIXAR, GERAR_PDF, REPROCESSAR = "VISUALIZAR", "BAIXAR", "GERAR_PDF", "REPROCESSAR"
LOGIN, LOGIN_RECUSADO, LOGIN_BLOQUEADO, LOGOUT, DESBLOQUEAR = (
    "LOGIN", "LOGIN_RECUSADO", "LOGIN_BLOQUEADO", "LOGOUT", "DESBLOQUEAR")
SENHA_PEDIDO, SENHA_REDEFINIDA = "SENHA_PEDIDO", "SENHA_REDEFINIDA"
RETENCAO = "RETENCAO"


def registrar(db: Session, request: Request | None, usuario: Usuario | None, acao: str, entidade: str,
              entidade_id: int | None = None, detalhe: str | None = None, commit: bool = True) -> None:
    ip = request.client.host if request is not None and request.client else None
    db.add(Auditoria(
        usuario_id=usuario.id if usuario else None,
        usuario_email=usuario.email if usuario else None,  # cópia: o registro sobrevive à exclusão do usuário
        acao=acao, entidade=entidade, entidade_id=entidade_id,
        detalhe=(detalhe or None) and detalhe[:300], ip=ip))
    if commit:
        db.commit()
