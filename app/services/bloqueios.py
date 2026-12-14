"""Bloqueio do login por tentativas erradas, por IP e por conta (pedido de 14/12/2026).

Regras (os números ficam aqui e em docs/REGRAS_SEGURANCA_ACESSO.md):

- **Conta neste IP:** 3 senhas erradas para a mesma conta, a partir do mesmo IP, em 10 minutos, bloqueiam
  aquela conta SÓ naquele IP por 10 minutos. Assim ninguém consegue travar a conta de outra pessoa de longe.
  O dono recebe um aviso por e-mail.
- **IP:** 10 senhas erradas em 15 minutos, em qualquer conta (cadastrada ou não), bloqueiam o IP por 30 minutos
  no login e na recuperação de senha. Avisa por e-mail a TI (EMAIL_TI_SEGURANCA), os usuários ADMIN e os
  donos das contas tentadas.
- **Conta (geral):** 10 senhas erradas seguidas, de qualquer IP, bloqueiam a conta por 10 minutos em todo
  lugar (`Usuario.bloqueado_ate`). Avisa o dono, a TI e os ADMIN.

Um alerta por bloqueio, nunca um por tentativa: o próprio ataque não pode virar uma enxurrada de e-mails.
Nenhum alerta leva a senha digitada. Os contadores e bloqueios ficam na tabela `limites` (valem entre
reinícios); um ADMIN desbloqueia em Administrativo > Bloqueios de acesso.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import Request
from sqlalchemy.orm import Session

from ..config import get_settings
from ..enums import Perfil
from ..models import Auditoria, Limite, Usuario, agora
from . import auditoria, contexto, email, limites

ERROS_CONTA_IP, JANELA_CONTA_IP, BLOQUEIO_CONTA_IP = 3, 10 * 60, 10 * 60
ERROS_IP, JANELA_IP, BLOQUEIO_IP = 10, 15 * 60, 30 * 60
ERROS_CONTA, BLOQUEIO_CONTA = 10, 10 * 60


def chave_ip(ip: str) -> str:
    return f"bloq:ip:{ip}"


def chave_conta_ip(usuario_id: int, ip: str) -> str:
    return f"bloq:conta:{usuario_id}:{ip}"


def minutos(segundos: int) -> int:
    return max(1, -(-segundos // 60))


# ---------------- consulta ----------------

def ip_bloqueado(db: Session, ip: str) -> int:
    return limites.bloqueio_restante(db, chave_ip(ip))


def conta_bloqueada_no_ip(db: Session, usuario: Usuario, ip: str) -> int:
    return limites.bloqueio_restante(db, chave_conta_ip(usuario.id, ip))


# ---------------- registro de uma senha errada ----------------

def registrar_erro(db: Session, request: Request, usuario: Usuario | None, ip: str) -> str | None:
    """Conta uma senha errada (ou e-mail sem cadastro). Devolve a mensagem do bloqueio criado agora, se houver."""
    mensagem = None
    if usuario is None:
        # sem dado pessoal: só a marca de que o e-mail não existe (o alerta do IP conta essas tentativas)
        auditoria.registrar(db, request, None, auditoria.LOGIN_RECUSADO, "Usuario", None, "e-mail não cadastrado",
                            resultado=auditoria.RECUSADO)
    else:
        usuario.tentativas_login = (usuario.tentativas_login or 0) + 1
        erros_aqui, _ = limites.contar(db, f"login:conta:{usuario.id}:{ip}", JANELA_CONTA_IP)
        if usuario.tentativas_login >= ERROS_CONTA:
            usuario.bloqueado_ate = agora() + timedelta(seconds=BLOQUEIO_CONTA)
            usuario.tentativas_login = 0
            auditoria.registrar(db, request, usuario, auditoria.LOGIN_BLOQUEADO, "Usuario", usuario.id,
                                f"conta bloqueada: {ERROS_CONTA} tentativas inválidas seguidas", commit=False,
                                resultado=auditoria.RECUSADO)
            _alertar_conta(db, request, usuario, ip)
            mensagem = (f"Conta bloqueada por {minutos(BLOQUEIO_CONTA)} minutos após {ERROS_CONTA} tentativas "
                        "inválidas. Aguarde ou redefina a senha.")
        elif erros_aqui >= ERROS_CONTA_IP:
            limites.bloquear(db, chave_conta_ip(usuario.id, ip), BLOQUEIO_CONTA_IP)
            auditoria.registrar(db, request, usuario, auditoria.LOGIN_BLOQUEADO, "Usuario", usuario.id,
                                f"{ERROS_CONTA_IP} tentativas inválidas neste IP", commit=False,
                                resultado=auditoria.RECUSADO)
            _alertar_dono(db, request, usuario, ip)
            mensagem = mensagem_conta_ip(BLOQUEIO_CONTA_IP)
        else:
            auditoria.registrar(db, request, usuario, auditoria.LOGIN_RECUSADO, "Usuario", usuario.id,
                                f"tentativa {erros_aqui} de {ERROS_CONTA_IP} neste IP", commit=False,
                                resultado=auditoria.RECUSADO)
        db.commit()
    erros_ip, _ = limites.contar(db, f"login:ip:{ip}", JANELA_IP)
    if erros_ip >= ERROS_IP:
        limites.bloquear(db, chave_ip(ip), BLOQUEIO_IP)
        limites.apagar(db, f"login:ip:{ip}")
        auditoria.registrar(db, request, usuario, auditoria.LOGIN_IP_BLOQUEADO, "IP", None,
                            f"{ERROS_IP} tentativas inválidas em {JANELA_IP // 60} minutos; bloqueado por "
                            f"{BLOQUEIO_IP // 60} minutos", commit=False, resultado=auditoria.RECUSADO)
        _alertar_ip(db, request, ip)
        db.commit()
        mensagem = mensagem_ip(BLOQUEIO_IP)
    return mensagem


def mensagem_ip(segundos: int) -> str:
    return (f"Muitas tentativas de acesso a partir da sua rede. O acesso está bloqueado por {minutos(segundos)} "
            "minutos. Se precisar de ajuda, fale com a equipe de TI da Fedcorp.")


def mensagem_conta_ip(segundos: int) -> str:
    return (f"Acesso bloqueado por {minutos(segundos)} minutos após {ERROS_CONTA_IP} tentativas inválidas. "
            "Aguarde ou redefina a senha.")


def acerto(db: Session, usuario: Usuario, ip: str) -> None:
    """Login certo: zera os contadores da conta (sem commit)."""
    usuario.tentativas_login, usuario.bloqueado_ate = 0, None
    limites.apagar(db, f"login:conta:{usuario.id}:{ip}")


# ---------------- alertas ----------------

def _destinos_seguranca(db: Session) -> list[str]:
    """EMAIL_TI_SEGURANCA + usuários ADMIN ativos, sem repetir."""
    destinos = [e.strip().lower() for e in (get_settings().email_ti_seguranca or "").split(",") if e.strip()]
    destinos += [u.email.lower() for u in db.query(Usuario).filter_by(perfil=Perfil.ADMIN, ativo=True)]
    return list(dict.fromkeys(destinos))


def _linhas_tecnicas(request: Request, ip: str) -> list[tuple[str, str]]:
    from ..templating import fmt_data_hora
    ctx = contexto.de_requisicao(request)
    return [("IP de origem", ip), ("Cadeia X-Forwarded-For", ctx.get("ip_encaminhado") or "—"),
            ("Navegador", ctx.get("navegador") or "—"), ("Data e hora", fmt_data_hora(agora()))]


def _base(request: Request) -> str:
    from .acesso import url_do_portal
    return url_do_portal(request)


def _alertar_dono(db: Session, request: Request, usuario: Usuario, ip: str) -> None:
    html = email.email_alerta_acesso(
        "Tentativas de acesso à sua conta",
        [f"Olá, {usuario.nome}.",
         f"Houve {ERROS_CONTA_IP} tentativas de entrar na sua conta com a senha errada. O acesso a partir deste "
         f"endereço ficou bloqueado por {minutos(BLOQUEIO_CONTA_IP)} minutos.",
         "Se foi você, aguarde e tente de novo, ou use \"Esqueci minha senha\". Se não foi você, troque a senha e "
         "avise a equipe de TI da Fedcorp."],
        _linhas_tecnicas(request, ip), _base(request))
    email.enfileirar(db, usuario.email, f"Tentativas de acesso à sua conta — {get_settings().app_name}", html,
                     usuario_id=usuario.id, sensivel=True)


def _alertar_conta(db: Session, request: Request, usuario: Usuario, ip: str) -> None:
    _alertar_dono_conta_geral(db, request, usuario, ip)
    linhas = [("Conta", f"{usuario.nome} <{usuario.email}> (nº {usuario.id})"), ("Perfil", usuario.perfil.value),
              ("Tentativas", f"{ERROS_CONTA} senhas erradas seguidas"),
              ("Bloqueio", f"conta inteira por {minutos(BLOQUEIO_CONTA)} minutos")] + _linhas_tecnicas(request, ip)
    base = _base(request)
    html = email.email_alerta_acesso(
        "Alerta de segurança: conta bloqueada por tentativas de acesso",
        ["Uma conta do portal foi bloqueada depois de várias senhas erradas seguidas, possivelmente de endereços "
         "diferentes. Confira na trilha de auditoria de onde vieram as tentativas."],
        linhas, base, f"{base}/auditoria?usuario_email={usuario.email}", "Abrir a trilha de auditoria", interno=True)
    for destino in _destinos_seguranca(db):
        email.enfileirar(db, destino, f"[Segurança] Conta bloqueada — {get_settings().app_name}", html, sensivel=True)


def _alertar_dono_conta_geral(db: Session, request: Request, usuario: Usuario, ip: str) -> None:
    html = email.email_alerta_acesso(
        "Sua conta foi bloqueada por segurança",
        [f"Olá, {usuario.nome}.",
         f"Houve {ERROS_CONTA} tentativas seguidas de entrar na sua conta com a senha errada. Por segurança, a conta "
         f"ficou bloqueada por {minutos(BLOQUEIO_CONTA)} minutos e a equipe de TI da Fedcorp foi avisada.",
         "Se não foi você, troque a senha assim que o bloqueio acabar (\"Esqueci minha senha\")."],
        _linhas_tecnicas(request, ip), _base(request))
    email.enfileirar(db, usuario.email, f"Sua conta foi bloqueada por segurança — {get_settings().app_name}", html,
                     usuario_id=usuario.id, sensivel=True)


def _alertar_ip(db: Session, request: Request, ip: str) -> None:
    """Alerta do bloqueio do IP: TI, ADMIN e os donos das contas cadastradas que foram tentadas."""
    desde = agora() - timedelta(seconds=JANELA_IP)
    recusas = (db.query(Auditoria)
               .filter(Auditoria.ip == ip, Auditoria.criado_em >= desde,
                       Auditoria.acao.in_([auditoria.LOGIN_RECUSADO, auditoria.LOGIN_BLOQUEADO]))
               .all())
    sem_cadastro = sum(1 for r in recusas if r.usuario_id is None)
    ids = list(dict.fromkeys(r.usuario_id for r in recusas if r.usuario_id))
    contas = db.query(Usuario).filter(Usuario.id.in_(ids)).all() if ids else []
    lista = "; ".join(f"{u.email} ({u.perfil.value})" for u in contas) or "nenhuma"
    linhas = [("Tentativas", f"{ERROS_IP} senhas erradas em {JANELA_IP // 60} minutos"),
              ("Contas cadastradas tentadas", lista),
              ("Tentativas com e-mail não cadastrado", str(sem_cadastro)),
              ("Bloqueio", f"login e recuperação de senha deste IP por {minutos(BLOQUEIO_IP)} minutos")]
    linhas += _linhas_tecnicas(request, ip)
    base = _base(request)
    html = email.email_alerta_acesso(
        "Alerta de segurança: IP bloqueado por tentativas de acesso",
        ["Um endereço IP fez várias tentativas de login com senha errada e foi bloqueado. Pode ser um ataque de "
         "adivinhação de senhas, ou alguém que errou várias vezes numa rede compartilhada (escritório).",
         "Para liberar antes do prazo: Administrativo > Bloqueios de acesso."],
        linhas, base, f"{base}/administrativo/bloqueios", "Ver os bloqueios de acesso", interno=True)
    for destino in _destinos_seguranca(db):
        email.enfileirar(db, destino, f"[Segurança] IP bloqueado por tentativas de login — {get_settings().app_name}",
                         html, sensivel=True)
    for u in contas:
        aviso = email.email_alerta_acesso(
            "Tentativas de acesso à sua conta",
            [f"Olá, {u.nome}.",
             "Um endereço fez várias tentativas de entrar no portal com senhas erradas, inclusive na sua conta, e foi "
             f"bloqueado por {minutos(BLOQUEIO_IP)} minutos. A equipe de TI da Fedcorp foi avisada.",
             "Se não foi você, troque a sua senha (\"Esqueci minha senha\")."],
            _linhas_tecnicas(request, ip), base)
        email.enfileirar(db, u.email, f"Tentativas de acesso à sua conta — {get_settings().app_name}", aviso,
                         usuario_id=u.id, sensivel=True)


# ---------------- tela de bloqueios (ADMIN) ----------------

def ativos(db: Session) -> list[dict]:
    """Bloqueios em vigor: tipo, IP, conta (se houver), minutos restantes e a chave para desbloquear."""
    itens = []
    for registro in db.query(Limite).filter(Limite.chave.startswith("bloq:")).all():
        restante = limites.bloqueio_restante(db, registro.chave)
        if not restante:
            continue
        partes = registro.chave.split(":", 3)
        if partes[1] == "ip":
            itens.append(dict(chave=registro.chave, tipo="IP", ip=partes[2], usuario=None, restante=restante))
        elif partes[1] == "conta" and len(partes) == 4:
            itens.append(dict(chave=registro.chave, tipo="Conta neste IP", ip=partes[3],
                              usuario=db.get(Usuario, int(partes[2])) if partes[2].isdigit() else None,
                              restante=restante))
    contas = db.query(Usuario).filter(Usuario.bloqueado_ate.isnot(None)).all()
    for u in contas:
        restante = limites.bloqueio_restante_data(u.bloqueado_ate)
        if restante:
            itens.append(dict(chave=f"usuario:{u.id}", tipo="Conta (geral)", ip=None, usuario=u, restante=restante))
    return sorted(itens, key=lambda i: -i["restante"])


def desbloquear(db: Session, chave: str) -> dict | None:
    """Libera um bloqueio da lista (sem commit). Devolve o item liberado ou None."""
    item = next((i for i in ativos(db) if i["chave"] == chave), None)
    if item is None:
        return None
    if chave.startswith("usuario:"):
        item["usuario"].bloqueado_ate, item["usuario"].tentativas_login = None, 0
    else:
        limites.apagar(db, chave)
        if item["tipo"] == "IP":
            limites.apagar(db, f"login:ip:{item['ip']}")
        else:
            limites.apagar(db, f"login:conta:{item['usuario'].id}:{item['ip']}" if item["usuario"] else chave)
    return item


def desbloquear_usuario(db: Session, usuario: Usuario) -> int:
    """Cadastro de usuários > Desbloquear: libera também os bloqueios da conta por IP (sem commit)."""
    return (limites.apagar(db, prefixo=f"bloq:conta:{usuario.id}:")
            + limites.apagar(db, prefixo=f"login:conta:{usuario.id}:"))
