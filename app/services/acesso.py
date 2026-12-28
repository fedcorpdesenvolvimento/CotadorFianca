"""Links de acesso por e-mail: redefinição de senha, boas-vindas e "Não fui eu" (reversão de troca).

O token é aleatório (256 bits) e só o seu SHA-256 fica no banco (`reset_senha`); o token em claro
vai apenas no e-mail. Tem validade curta e uso único.

Amarrações do "Esqueci minha senha":
- um link novo invalida os links de redefinição anteriores ainda não usados;
- redefinir a senha invalida todos os outros links de redefinição e de boas-vindas da conta;
- toda troca de senha (redefinição ou cadastro) manda ao dono da conta o aviso "Foi você?" com o link
  "Não fui eu", que desfaz a troca, derruba os acessos, trava o "Esqueci minha senha" da conta e avisa
  a equipe de TI (EMAIL_TI_SEGURANCA).
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import timedelta, timezone

from fastapi import Request
from sqlalchemy import update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import ResetSenha, Usuario, agora
from ..security import hash_senha, marca_da_sessao
from . import contexto, email

HORAS_RESET = 1          # "esqueci minha senha"
HORAS_BOAS_VINDAS = 48   # primeiro acesso de um usuário recém-criado
DIAS_REVERTER = 7        # prazo do link "Não fui eu"
RESET, BOAS_VINDAS, REVERTER = "RESET", "BOAS_VINDAS", "REVERTER"
MEIO_ESQUECI, MEIO_CADASTRO = "Esqueci minha senha", "cadastro de usuários"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


HOSTS_LOCAIS = {"localhost", "127.0.0.1", "::1", "testserver"}


def url_do_portal(request: Request | None) -> str:
    """Endereço público do portal, sempre de APP_BASE_URL: um cabeçalho Host forjado não muda o link.

    Sem APP_BASE_URL, só vale o endereço da requisição quando ela é da própria máquina (desenvolvimento e
    testes). Fora disso devolve "" e quem chama recusa a operação ou manda o e-mail sem link absoluto.
    """
    cfg = get_settings()
    if cfg.app_base_url:
        return cfg.app_base_url.rstrip("/")
    if request is not None and (request.url.hostname or "").lower() in HOSTS_LOCAIS:
        return str(request.base_url).rstrip("/")
    if request is not None:
        logging.getLogger("fianca").error("APP_BASE_URL não configurada: link do portal não pôde ser montado.")
    return ""


def criar_token(db: Session, usuario: Usuario, tipo: str = RESET) -> str:
    """Cria o token (sem commit) e devolve o valor em claro, que só deve ir para o e-mail."""
    token = secrets.token_hex(32)
    horas = HORAS_BOAS_VINDAS if tipo == BOAS_VINDAS else HORAS_RESET
    db.add(ResetSenha(token_hash=_hash(token), usuario_id=usuario.id, tipo=tipo,
                      expira_em=agora() + timedelta(hours=horas)))
    return token


def invalidar_tokens(db: Session, usuario: Usuario, tipos: tuple[str, ...] = (RESET, BOAS_VINDAS, REVERTER)) -> int:
    """Marca como usados os links ainda abertos da conta (dos tipos pedidos) e apaga os dados da reversão."""
    return db.execute(
        update(ResetSenha)
        .where(ResetSenha.usuario_id == usuario.id, ResetSenha.usado.is_(False), ResetSenha.tipo.in_(tipos))
        .values(usado=True, senha_anterior_hash=None)).rowcount


def _com_fuso(valor):
    return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)


def token_valido(db: Session, token: str, tipos: tuple[str, ...] = (RESET, BOAS_VINDAS)) -> bool:
    registro = db.get(ResetSenha, _hash(token)) if token else None
    if registro is None or registro.usado or registro.tipo not in tipos:
        return False
    expira = registro.expira_em if registro.expira_em.tzinfo else registro.expira_em.replace(tzinfo=agora().tzinfo)
    return expira > agora()


def consumir_token(db: Session, token: str) -> Usuario | None:
    """Marca o token como usado e devolve o usuário, numa única instrução (sem corrida entre dois cliques)."""
    if not token:
        return None
    marcado = db.execute(
        update(ResetSenha)
        .where(ResetSenha.token_hash == _hash(token), ResetSenha.usado.is_(False), ResetSenha.expira_em > agora(),
               ResetSenha.tipo.in_((RESET, BOAS_VINDAS)))
        .values(usado=True))
    if marcado.rowcount != 1:
        return None
    usuario = db.get(Usuario, db.get(ResetSenha, _hash(token)).usuario_id)
    return usuario if usuario is not None and usuario.ativo else None


def usuario_do_link(db: Session, token: str) -> int | None:
    registro = db.get(ResetSenha, _hash(token)) if token else None
    return registro.usuario_id if registro else None


def tipo_do_link(db: Session, token: str) -> str | None:
    registro = db.get(ResetSenha, _hash(token)) if token else None
    return registro.tipo if registro else None


def enfileirar_reset(db: Session, request: Request | None, usuario: Usuario) -> None:
    invalidar_tokens(db, usuario, (RESET,))  # só o link mais recente vale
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


# ---------------- "Foi você?" / "Não fui eu" ----------------

def _navegador_resumido(ua: str | None) -> str:
    """Nome do navegador e do sistema, para o e-mail (o User-Agent completo fica na auditoria)."""
    ua = ua or ""
    navegador = next((n for chave, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
                                         ("Chrome/", "Chrome"), ("Safari/", "Safari")) if chave in ua), "")
    sistema = next((n for chave, n in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"),
                                       ("iPad", "iPad"), ("Mac OS", "macOS"), ("Linux", "Linux")) if chave in ua), "")
    return " em ".join(p for p in (navegador, sistema) if p) or "não identificado"


def notificar_troca_de_senha(db: Session, request: Request | None, usuario: Usuario, senha_anterior_hash: str,
                             meio: str) -> None:
    """Depois de trocar a senha: cria o link "Não fui eu" e põe na fila o aviso ao dono da conta (sem commit)."""
    ctx = contexto.de_requisicao(request) if request is not None else contexto.atual()
    token = secrets.token_hex(32)
    db.add(ResetSenha(token_hash=_hash(token), usuario_id=usuario.id, tipo=REVERTER,
                      expira_em=agora() + timedelta(days=DIAS_REVERTER), senha_anterior_hash=senha_anterior_hash,
                      senha_nova_marca=marca_da_sessao(usuario), troca_ip=(ctx.get("ip") or "")[:45] or None,
                      troca_navegador=ctx.get("navegador"), troca_meio=meio))
    base = url_do_portal(request)
    from ..templating import fmt_data_hora  # import tardio: templating importa muita coisa
    detalhes = [("Quando", fmt_data_hora(agora())), ("Como", meio),
                ("IP de origem", ctx.get("ip") or "não identificado"),
                ("Navegador", _navegador_resumido(ctx.get("navegador")))]
    email.enfileirar(db, usuario.email, f"A sua senha foi alterada — {get_settings().app_name}",
                     email.email_senha_alterada(usuario.nome, detalhes, f"{base}/senha/reverter?token={token}", base,
                                                DIAS_REVERTER), usuario.id, sensivel=True)


def link_de_reversao(db: Session, token: str) -> ResetSenha | None:
    registro = db.get(ResetSenha, _hash(token)) if token else None
    if registro is None or registro.usado or registro.tipo != REVERTER or _com_fuso(registro.expira_em) <= agora():
        return None
    return registro


def reverter_troca(db: Session, request: Request | None, token: str) -> tuple[Usuario, ResetSenha, bool] | None:
    """Desfaz a troca de senha do link "Não fui eu" (sem commit). Devolve (usuário, link, senha_restaurada).

    - Se a senha atual ainda é a que foi definida naquela troca, a senha ANTERIOR volta a valer.
    - Senão (a senha mudou de novo depois), a conta fica com uma senha aleatória que ninguém conhece.
    Nos dois casos a senha muda, então todos os logins abertos caem; os demais links da conta deixam de
    valer e o "Esqueci minha senha" fica travado até a TI desbloquear.
    """
    if not token:
        return None
    marcado = db.execute(
        update(ResetSenha)
        .where(ResetSenha.token_hash == _hash(token), ResetSenha.usado.is_(False), ResetSenha.expira_em > agora(),
               ResetSenha.tipo == REVERTER)
        .values(usado=True))
    if marcado.rowcount != 1:
        return None
    registro = db.get(ResetSenha, _hash(token))
    usuario = db.get(Usuario, registro.usuario_id)
    if usuario is None:
        return None
    restaurada = bool(registro.senha_anterior_hash) and registro.senha_nova_marca == marca_da_sessao(usuario)
    usuario.senha_hash = registro.senha_anterior_hash if restaurada else hash_senha(secrets.token_urlsafe(32))
    usuario.senha_revertida_em = agora()
    usuario.tentativas_login, usuario.bloqueado_ate = 0, None
    registro.senha_anterior_hash = None
    invalidar_tokens(db, usuario)
    return usuario, registro, restaurada


def avisar_ti_reversao(db: Session, request: Request | None, usuario: Usuario, registro: ResetSenha,
                       restaurada: bool) -> int:
    """Põe na fila o alerta para a equipe de TI (sem commit). Devolve quantos destinatários."""
    destinos = [e.strip() for e in (get_settings().email_ti_seguranca or "").split(",") if e.strip()]
    if not destinos:
        return 0
    ctx = contexto.de_requisicao(request) if request is not None else contexto.atual()
    from ..templating import fmt_data_hora
    adm = usuario.administradora.nome if usuario.administradora else "—"
    linhas = [
        ("Usuário", f"{usuario.nome} <{usuario.email}> (nº {usuario.id})"),
        ("Perfil", usuario.perfil.value), ("Administradora", adm),
        ("Troca de senha em", fmt_data_hora(registro.criado_em)), ("Troca feita por", registro.troca_meio or "—"),
        ("IP da troca", registro.troca_ip or "—"), ("Navegador da troca", registro.troca_navegador or "—"),
        ("Reversão em", fmt_data_hora(agora())), ("IP da reversão", ctx.get("ip") or "—"),
        ("Navegador da reversão", ctx.get("navegador") or "—"),
        ("Resultado", "senha anterior restaurada" if restaurada else
         "senha trocada por uma aleatória (conta travada até a TI agir)"),
    ]
    base = url_do_portal(request)
    html = email.email_ti_reversao(linhas, base, f"{base}/auditoria?usuario_email={usuario.email}")
    for destino in destinos:
        email.enfileirar(db, destino, f"[Segurança] Troca de senha revertida — {get_settings().app_name}", html,
                         sensivel=True)
    return len(destinos)


def limpar_links_vencidos(db: Session) -> int:
    """Apaga os links usados ou vencidos há mais de 1 dia (inclui o hash da senha anterior). Sem commit."""
    from sqlalchemy import delete, or_
    limite = agora() - timedelta(days=1)
    return db.execute(delete(ResetSenha).where(
        or_(ResetSenha.expira_em < limite, ResetSenha.usado.is_(True) & (ResetSenha.criado_em < limite)))).rowcount
