"""Senhas, criptografia de credenciais, sessão, CSRF e permissões."""

from __future__ import annotations

import hashlib
import json
import secrets

import bcrypt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .enums import (
    PERFIS_CADASTROS, PERFIS_FINANCEIRO, PERFIS_GESTAO_USUARIOS, PERFIS_OPERACAO, PERFIS_RELATORIOS, Perfil,
)
from .models import Administradora, Usuario
from .services import contexto


# ---------------- senhas ----------------

def hash_senha(senha: str) -> str:
    return bcrypt.hashpw(senha.encode(), bcrypt.gensalt()).decode()


SENHA_MINIMA = 8
SENHA_MAXIMA_BYTES = 72  # limite do bcrypt: o que passar disso seria ignorado
SENHAS_COMUNS = {
    "12345678", "123456789", "1234567890", "password", "password1", "senha123", "senha1234", "mudar123",
    "qwerty123", "abc12345", "abcd1234", "admin123", "fedcorp1", "fedcorp123", "fianca123", "11111111",
    "00000000", "iloveyou", "brasil123", "a1b2c3d4", "trocar123", "teste123", "teste1234",
}


def problema_na_senha(senha: str, email: str = "", senha_atual_hash: str | None = None) -> str | None:
    """Regra única de senha (redefinição e cadastro). Devolve a mensagem do problema ou None se está boa."""
    if len(senha) < SENHA_MINIMA:
        return f"A senha precisa ter no mínimo {SENHA_MINIMA} caracteres."
    if len(senha.encode()) > SENHA_MAXIMA_BYTES:
        return f"A senha pode ter no máximo {SENHA_MAXIMA_BYTES} caracteres."
    if not any(c.isalpha() for c in senha) or not any(c.isdigit() for c in senha):
        return "A senha precisa ter letras e números."
    minuscula = senha.lower()
    if minuscula in SENHAS_COMUNS or len(set(minuscula)) < 4:
        return "Senha fácil demais de adivinhar. Escolha outra."
    usuario_email = (email or "").split("@")[0].lower()
    if len(usuario_email) >= 4 and usuario_email in minuscula:
        return "A senha não pode conter o seu e-mail."
    if senha_atual_hash and verificar_senha(senha, senha_atual_hash):
        return "A nova senha precisa ser diferente da atual."
    return None


def verificar_senha(senha: str, senha_hash: str) -> bool:
    try:
        return bcrypt.checkpw(senha.encode(), senha_hash.encode())
    except ValueError:
        return False


# ---------------- criptografia de credenciais ----------------

def _fernet() -> Fernet:
    key = get_settings().fernet_key
    if not key:
        raise RuntimeError("FERNET_KEY não configurada (gere com: python scripts/gerar_chave.py)")
    return Fernet(key.encode())


def criptografar(texto: str | None) -> str | None:
    if not texto:
        return None
    return _fernet().encrypt(texto.encode()).decode()


def descriptografar(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("Não foi possível descriptografar a credencial (FERNET_KEY mudou?)") from exc


def criptografar_json(dados: dict | None) -> str | None:
    return criptografar(json.dumps(dados)) if dados else None


def descriptografar_json(token: str | None) -> dict:
    texto = descriptografar(token)
    return json.loads(texto) if texto else {}


# ---------------- CSRF ----------------

def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


async def validar_csrf(request: Request) -> None:
    if request.method in ("POST", "PUT", "DELETE"):
        form = await request.form()
        enviado = form.get("csrf_token")
        if not enviado or not secrets.compare_digest(str(enviado), request.session.get("csrf", "")):
            raise HTTPException(status_code=400, detail="Formulário expirado. Recarregue a página.")
        recusar_links(form)


def recusar_links(form) -> None:
    """Nenhum campo de texto aceita link ou endereço de site (app/protecao/links.py).

    Vale para todo POST de formulário, porque todos passam por `validar_csrf`. Ficam de fora só os campos que
    precisam de endereço (URL das APIs, Extras da conexão, e-mail, senha): `campo_aceita_link`.
    """
    from .protecao import campo_aceita_link, procurar_link
    for nome, valor in form.multi_items():
        if isinstance(valor, str) and not campo_aceita_link(nome):
            achado = procurar_link(valor)
            if achado:
                rotulo = nome.replace("_", " ")
                raise HTTPException(status_code=400, detail=(
                    f"Não é permitido incluir links ou endereços de sites nos campos do portal (campo \"{rotulo}\": "
                    f"\"{achado[:60]}\"). Volte, retire o endereço e envie de novo."))


# ---------------- sessão / usuário atual ----------------

class NaoAutenticado(Exception):
    """Capturada em main.py para redirecionar ao login."""


def marca_da_sessao(usuario: Usuario) -> str:
    """Impressão digital da senha atual, guardada na sessão no login.

    A sessão é um cookie assinado, sem registro no servidor; comparar esta marca a cada requisição é o
    que derruba os logins antigos quando a senha é trocada ou redefinida.
    """
    return hashlib.sha256(usuario.senha_hash.encode()).hexdigest()[:16]


def usuario_atual(request: Request, db: Session = Depends(get_db)) -> Usuario:
    uid = request.session.get("uid")
    if not uid:
        raise NaoAutenticado()
    usuario = db.get(Usuario, uid)
    if not usuario or not usuario.ativo or request.session.get("sv") != marca_da_sessao(usuario):
        request.session.clear()
        raise NaoAutenticado()
    _ = usuario.administradora  # carrega já: páginas de erro renderizam após a sessão fechar
    request.state.usuario = usuario  # disponível para os templates
    contexto.definir_usuario(usuario)  # a auditoria das chamadas às seguradoras sabe quem disparou
    return usuario


def exigir_perfil(*perfis: Perfil):
    def dep(usuario: Usuario = Depends(usuario_atual)) -> Usuario:
        if usuario.perfil not in perfis:
            raise HTTPException(status_code=403, detail="Acesso não permitido para o seu perfil.")
        return usuario
    return dep


exigir_admin = exigir_perfil(Perfil.ADMIN)
exigir_interno = exigir_perfil(*PERFIS_CADASTROS)            # equipe de operação da Fedcorp
exigir_operacao = exigir_perfil(*PERFIS_OPERACAO)            # fiança locatícia e sinistros
exigir_financeiro = exigir_perfil(*PERFIS_FINANCEIRO)        # área Financeiro
exigir_relatorios = exigir_perfil(*PERFIS_RELATORIOS)
exigir_gestao_usuarios = exigir_perfil(*PERFIS_GESTAO_USUARIOS)


# ---------------- escopo de dados ----------------

def administradoras_permitidas(db: Session, usuario: Usuario) -> list[Administradora]:
    """CLIENTE vê só a sua; FEDCORP/ADMIN veem todas as ativas."""
    if usuario.perfil == Perfil.CLIENTE:
        return [usuario.administradora] if usuario.administradora else []
    return db.query(Administradora).filter_by(ativa=True).order_by(Administradora.razao_social).all()


def pode_ver_cotacao(usuario: Usuario, administradora_id: int) -> bool:
    return usuario.perfil != Perfil.CLIENTE or usuario.administradora_id == administradora_id
