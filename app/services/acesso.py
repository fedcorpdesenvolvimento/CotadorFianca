"""Links de acesso por e-mail: redefinição de senha e boas-vindas a um usuário novo.

O token é aleatório (256 bits) e só o seu SHA-256 fica no banco (`reset_senha`); o token em claro
vai apenas no e-mail. Tem validade curta e uso único.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from fastapi import Request
from sqlalchemy import update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import ResetSenha, Usuario, agora
from . import email

HORAS_RESET = 1          # "esqueci minha senha"
HORAS_BOAS_VINDAS = 48   # primeiro acesso de um usuário recém-criado
RESET, BOAS_VINDAS = "RESET", "BOAS_VINDAS"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def url_do_portal(request: Request | None) -> str:
    """Endereço público do portal. APP_BASE_URL evita que um cabeçalho Host forjado mude o link."""
    cfg = get_settings()
    return (cfg.app_base_url or (str(request.base_url) if request is not None else "")).rstrip("/")


def criar_token(db: Session, usuario: Usuario, tipo: str = RESET) -> str:
    """Cria o token (sem commit) e devolve o valor em claro, que só deve ir para o e-mail."""
    token = secrets.token_hex(32)
    horas = HORAS_BOAS_VINDAS if tipo == BOAS_VINDAS else HORAS_RESET
    db.add(ResetSenha(token_hash=_hash(token), usuario_id=usuario.id, tipo=tipo,
                      expira_em=agora() + timedelta(hours=horas)))
    return token


def token_valido(db: Session, token: str) -> bool:
    registro = db.get(ResetSenha, _hash(token)) if token else None
    if registro is None or registro.usado:
        return False
    expira = registro.expira_em if registro.expira_em.tzinfo else registro.expira_em.replace(tzinfo=agora().tzinfo)
    return expira > agora()


def consumir_token(db: Session, token: str) -> Usuario | None:
    """Marca o token como usado e devolve o usuário, numa única instrução (sem corrida entre dois cliques)."""
    if not token:
        return None
    marcado = db.execute(
        update(ResetSenha)
        .where(ResetSenha.token_hash == _hash(token), ResetSenha.usado.is_(False), ResetSenha.expira_em > agora())
        .values(usado=True))
    if marcado.rowcount != 1:
        return None
    usuario = db.get(Usuario, db.get(ResetSenha, _hash(token)).usuario_id)
    return usuario if usuario is not None and usuario.ativo else None


def enfileirar_reset(db: Session, request: Request | None, usuario: Usuario) -> None:
    base = url_do_portal(request)
    link = f"{base}/senha/redefinir?token={criar_token(db, usuario, RESET)}"
    email.enfileirar(db, usuario.email, f"Redefinição de senha — {get_settings().app_name}",
                     email.email_reset_senha(usuario.nome, link, base, HORAS_RESET), usuario.id, sensivel=True)


def enfileirar_boas_vindas(db: Session, request: Request | None, usuario: Usuario) -> None:
    """E-mail de acesso: endereço do portal, login e um link para o usuário definir a própria senha.

    A senha nunca vai por e-mail.
    """
    base, nome_portal = url_do_portal(request), get_settings().app_name
    link = f"{base}/senha/redefinir?token={criar_token(db, usuario, BOAS_VINDAS)}"
    email.enfileirar(db, usuario.email, f"Seu acesso ao {nome_portal}",
                     email.email_boas_vindas(usuario.nome, usuario.email, link, base, HORAS_BOAS_VINDAS, nome_portal),
                     usuario.id, sensivel=True)
