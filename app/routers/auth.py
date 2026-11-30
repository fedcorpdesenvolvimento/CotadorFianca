from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import Auditoria, Usuario, agora
from ..security import hash_senha, validar_csrf, verificar_senha
from ..services import auditoria, email
from ..templating import flash, render

router = APIRouter()
logger = logging.getLogger("fianca.auth")

MAX_TENTATIVAS = 3      # senhas erradas seguidas
MINUTOS_BLOQUEIO = 10

MINUTOS_LINK_SENHA = 30  # validade do link de redefinição
MAX_PEDIDOS_SENHA_HORA = 3
SENHA_MINIMA = 8
AVISO_PEDIDO = ("Se o e-mail estiver cadastrado, enviaremos em instantes um link para redefinir a senha. "
                f"O link vale por {MINUTOS_LINK_SENHA} minutos.")


def _com_fuso(valor: datetime) -> datetime:
    # O SQLite devolve datas sem fuso; o banco guarda sempre UTC.
    return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)


def _destino_seguro(next_url: str | None) -> str:
    # Evita open redirect: só caminhos internos.
    return next_url if next_url and next_url.startswith("/") and not next_url.startswith("//") else "/"


@router.get("/login")
def login_form(request: Request, next: str | None = None):
    return render(request, "login.html", usuario=None, next=next or "/")


@router.post("/login", dependencies=[Depends(validar_csrf)])
async def login(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    email_informado = str(form.get("email", "")).strip().lower()
    senha = str(form.get("senha", ""))
    usuario = db.query(Usuario).filter_by(email=email_informado).first()

    def recusar(mensagem: str, status: int = 401):
        return render(request, "login.html", status_code=status, usuario=None, email=email_informado,
                      next=form.get("next", "/"), erro=mensagem)

    if usuario and usuario.bloqueado_ate and _com_fuso(usuario.bloqueado_ate) > agora():
        return recusar(f"Acesso bloqueado por {MINUTOS_BLOQUEIO} minutos após {MAX_TENTATIVAS} tentativas "
                       "inválidas. Aguarde ou redefina a senha.", 429)
    if not usuario or not usuario.ativo or not verificar_senha(senha, usuario.senha_hash):
        if usuario:
            usuario.tentativas_login = (usuario.tentativas_login or 0) + 1
            if usuario.tentativas_login >= MAX_TENTATIVAS:
                usuario.bloqueado_ate = agora() + timedelta(minutes=MINUTOS_BLOQUEIO)
                usuario.tentativas_login = 0
                auditoria.registrar(db, request, usuario, auditoria.LOGIN_BLOQUEADO, "Usuario", usuario.id,
                                    f"{MAX_TENTATIVAS} tentativas inválidas", commit=False)
            else:
                auditoria.registrar(db, request, usuario, auditoria.LOGIN_RECUSADO, "Usuario", usuario.id,
                                    f"tentativa {usuario.tentativas_login} de {MAX_TENTATIVAS}", commit=False)
            db.commit()
        # Mesma mensagem para e-mail inexistente e senha errada: não revela quem tem cadastro.
        return recusar("E-mail ou senha inválidos.")
    request.session.clear()
    request.session["uid"] = usuario.id
    usuario.ultimo_login = agora()
    usuario.tentativas_login, usuario.bloqueado_ate = 0, None
    auditoria.registrar(db, request, usuario, auditoria.LOGIN, "Usuario", usuario.id, commit=False)
    db.commit()
    return RedirectResponse(_destino_seguro(str(form.get("next", "/"))), status_code=303)


@router.post("/logout", dependencies=[Depends(validar_csrf)])
def logout(request: Request, db: Session = Depends(get_db)):
    uid = request.session.get("uid")
    usuario = db.get(Usuario, uid) if uid else None
    if usuario:
        auditoria.registrar(db, request, usuario, auditoria.LOGOUT, "Usuario", usuario.id)
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@router.post("/encerrar", dependencies=[Depends(validar_csrf)])
def encerrar(request: Request):
    """Botão "Sair" da tela de login (só na fase de homologação): limpa a sessão e encerra."""
    if not get_settings().homologacao:
        return RedirectResponse("/login", status_code=303)
    request.session.clear()
    return render(request, "encerrado.html", usuario=None)


# ---------------- redefinição de senha por e-mail ----------------

def _assinador() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt="redefinir-senha")


def _marca_da_senha(usuario: Usuario) -> str:
    # Entra no token: quando a senha muda, todos os links antigos deixam de valer (uso único).
    return hashlib.sha256(usuario.senha_hash.encode()).hexdigest()[:16]


def gerar_token_senha(usuario: Usuario) -> str:
    return _assinador().dumps({"u": usuario.id, "m": _marca_da_senha(usuario)})


def _usuario_do_token(db: Session, token: str) -> Usuario | None:
    try:
        dados = _assinador().loads(token, max_age=MINUTOS_LINK_SENHA * 60)
    except BadSignature:  # inclui link vencido
        return None
    usuario = db.get(Usuario, dados.get("u")) if isinstance(dados, dict) else None
    if not usuario or not usuario.ativo or dados.get("m") != _marca_da_senha(usuario):
        return None
    return usuario


@router.get("/senha/esqueci")
def senha_esqueci_form(request: Request):
    return render(request, "senha_esqueci.html", usuario=None, enviado=False)


@router.post("/senha/esqueci", dependencies=[Depends(validar_csrf)])
async def senha_esqueci(request: Request, tarefas: BackgroundTasks, db: Session = Depends(get_db)):
    informado = str((await request.form()).get("email", "")).strip().lower()
    usuario = db.query(Usuario).filter_by(email=informado).first()
    if usuario and usuario.ativo:
        recentes = (db.query(Auditoria)
                    .filter(Auditoria.usuario_id == usuario.id, Auditoria.acao == auditoria.SENHA_PEDIDO,
                            Auditoria.criado_em > agora() - timedelta(hours=1)).count())
        if recentes < MAX_PEDIDOS_SENHA_HORA:
            cfg = get_settings()
            # APP_BASE_URL evita que um cabeçalho Host forjado mude o endereço do link.
            base = (cfg.app_base_url or str(request.base_url)).rstrip("/")
            link = f"{base}/senha/redefinir?token={gerar_token_senha(usuario)}"
            texto = (f"Olá, {usuario.nome}.\n\nRecebemos um pedido para redefinir a sua senha no {cfg.app_name}.\n"
                     f"Abra o link abaixo em até {MINUTOS_LINK_SENHA} minutos:\n\n{link}\n\n"
                     "Se não foi você, ignore este e-mail: a senha atual continua valendo.\n")
            # Em segundo plano: a resposta leva o mesmo tempo exista ou não o e-mail.
            tarefas.add_task(email.enviar, usuario.email, f"Redefinição de senha — {cfg.app_name}", texto)
            auditoria.registrar(db, request, usuario, auditoria.SENHA_PEDIDO, "Usuario", usuario.id)
    # Resposta idêntica em qualquer caso: não revela quem tem cadastro.
    return render(request, "senha_esqueci.html", usuario=None, enviado=True, aviso=AVISO_PEDIDO)


@router.get("/senha/redefinir")
def senha_redefinir_form(request: Request, token: str = "", db: Session = Depends(get_db)):
    valido = _usuario_do_token(db, token) is not None
    return render(request, "senha_redefinir.html", status_code=200 if valido else 400, usuario=None,
                  token=token, valido=valido, erro=None)


@router.post("/senha/redefinir", dependencies=[Depends(validar_csrf)])
async def senha_redefinir(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    token, senha, repetir = str(form.get("token", "")), str(form.get("senha", "")), str(form.get("repetir", ""))
    usuario = _usuario_do_token(db, token)
    if not usuario:
        return render(request, "senha_redefinir.html", status_code=400, usuario=None, token="", valido=False, erro=None)
    erro = None
    if len(senha) < SENHA_MINIMA:
        erro = f"A senha precisa ter no mínimo {SENHA_MINIMA} caracteres."
    elif senha != repetir:
        erro = "As duas senhas não conferem."
    if erro:
        return render(request, "senha_redefinir.html", status_code=422, usuario=None, token=token, valido=True, erro=erro)
    usuario.senha_hash = hash_senha(senha)  # muda a marca: este e os outros links deixam de valer
    usuario.tentativas_login, usuario.bloqueado_ate = 0, None
    auditoria.registrar(db, request, usuario, auditoria.SENHA_REDEFINIDA, "Usuario", usuario.id, commit=False)
    db.commit()
    request.session.clear()
    flash(request, "Senha redefinida. Entre com a nova senha.")
    return RedirectResponse("/login", status_code=303)
