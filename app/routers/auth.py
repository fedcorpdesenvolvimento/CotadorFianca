from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import Usuario, agora
from ..security import SENHA_MINIMA, hash_senha, marca_da_sessao, problema_na_senha, validar_csrf, verificar_senha
from ..services import acesso, auditoria, bloqueios
from ..services.limites import ip_de, limitar
from ..templating import flash, render

router = APIRouter()
logger = logging.getLogger("fianca.auth")

MAX_TENTATIVAS = bloqueios.ERROS_CONTA_IP          # senhas erradas na mesma conta, do mesmo IP
MINUTOS_BLOQUEIO = bloqueios.BLOQUEIO_CONTA_IP // 60

# Recuperação de senha — limites contra abuso (mesmos do Sistema de Sinistros)
PEDIDOS_POR_IP, JANELA_IP = 5, 15 * 60                 # acima disso: 429
PEDIDOS_POR_EMAIL_HORA = 3                             # acima disso: aceita, mas não envia
INTERVALO_POR_EMAIL = 2 * 60                           # um e-mail a cada 2 minutos por destinatário
TROCAS_POR_IP, JANELA_TROCA = 10, 15 * 60
REVERSOES_POR_IP, JANELA_REVERSAO = 10, 15 * 60
AVISO_PEDIDO = ("Se o e-mail estiver cadastrado, enviaremos em instantes um link para redefinir a senha. "
                f"O link vale por {acesso.HORAS_RESET} hora.")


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
    """Login. Bloqueios por senha errada (conta neste IP, IP e conta geral): ver services/bloqueios.py."""
    form = await request.form()
    email_informado = str(form.get("email", "")).strip().lower()[:200]
    senha = str(form.get("senha", ""))
    ip = ip_de(request)

    def recusar(mensagem: str, status: int = 401, espera: int = 0):
        resposta = render(request, "login.html", status_code=status, usuario=None, email=email_informado,
                          next=form.get("next", "/"), erro=mensagem)
        if espera:
            resposta.headers["Retry-After"] = str(espera)
        return resposta

    # IP bloqueado: nem confere a senha (e não conta mais tentativas)
    espera = bloqueios.ip_bloqueado(db, ip)
    if espera:
        return recusar(bloqueios.mensagem_ip(espera), 429, espera)
    usuario = db.query(Usuario).filter_by(email=email_informado).first()
    if usuario:
        espera = bloqueios.conta_bloqueada_no_ip(db, usuario, ip)
        if espera:
            return recusar(bloqueios.mensagem_conta_ip(espera), 429, espera)
        if usuario.bloqueado_ate and _com_fuso(usuario.bloqueado_ate) > agora():
            espera = int((_com_fuso(usuario.bloqueado_ate) - agora()).total_seconds())
            return recusar(f"Conta bloqueada por segurança por mais {bloqueios.minutos(espera)} minuto(s). "
                           "Aguarde ou redefina a senha.", 429, espera)
    if not usuario or not usuario.ativo or not verificar_senha(senha, usuario.senha_hash):
        bloqueio = bloqueios.registrar_erro(db, request, usuario, ip)
        # Mesma mensagem para e-mail inexistente e senha errada: não revela quem tem cadastro.
        return recusar(bloqueio, 429) if bloqueio else recusar("E-mail ou senha inválidos.")
    request.session.clear()
    request.session["uid"] = usuario.id
    request.session["sv"] = marca_da_sessao(usuario)  # a sessão cai se a senha for trocada depois
    usuario.ultimo_login = agora()
    bloqueios.acerto(db, usuario, ip)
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
# Proteções: token aleatório de 256 bits com só o hash no banco, validade curta, uso único, só o link mais
# recente vale, resposta neutra (não revela se o e-mail existe), limite por IP e por destinatário, regra de
# senha forte, as sessões antigas do usuário caem quando a senha muda (ver `marca_da_sessao`), e o dono da
# conta recebe o aviso "Foi você?" com o link "Não fui eu" (reverte a troca e avisa a TI).


def _sem_referer(resposta):
    """Páginas com token na URL: o navegador não repassa o endereço (e o token) a nenhum outro site."""
    resposta.headers["Referrer-Policy"] = "no-referrer"
    return resposta

@router.get("/senha/esqueci")
def senha_esqueci_form(request: Request):
    return render(request, "senha_esqueci.html", usuario=None, enviado=False)


@router.post("/senha/esqueci", dependencies=[Depends(validar_csrf)])
async def senha_esqueci(request: Request, db: Session = Depends(get_db)):
    informado = str((await request.form()).get("email", "")).strip().lower()[:200]
    bloqueado = bloqueios.ip_bloqueado(db, ip_de(request))  # IP bloqueado por senhas erradas no login
    if bloqueado:
        resposta = render(request, "senha_esqueci.html", status_code=429, usuario=None, enviado=False,
                          erro=bloqueios.mensagem_ip(bloqueado))
        resposta.headers["Retry-After"] = str(bloqueado)
        return resposta
    permitido, espera = limitar(db, f"reset:ip:{ip_de(request)}", PEDIDOS_POR_IP, JANELA_IP)
    if not permitido:
        auditoria.registrar(db, request, None, auditoria.SENHA_PEDIDO, "Usuario", None,
                            "limite de pedidos por IP atingido", resultado=auditoria.RECUSADO)
        resposta = render(request, "senha_esqueci.html", status_code=429, usuario=None, enviado=False,
                          erro="Muitos pedidos. Aguarde 15 minutos e tente de novo.")
        resposta.headers["Retry-After"] = str(espera)
        return resposta
    # Por destinatário: passou do limite, a tela responde igual, mas nada é enviado
    # (impede usar o portal para encher a caixa de alguém).
    pode_enviar = False
    if informado:
        por_hora, _ = limitar(db, f"reset:email:h:{informado}", PEDIDOS_POR_EMAIL_HORA, 60 * 60)
        por_intervalo, _ = limitar(db, f"reset:email:m:{informado}", 1, INTERVALO_POR_EMAIL)
        pode_enviar = por_hora and por_intervalo
    usuario = db.query(Usuario).filter_by(email=informado).first() if informado else None
    if usuario and usuario.ativo and usuario.senha_revertida_em:
        # Conta com troca de senha revertida ("Não fui eu"): nada de link até a TI desbloquear.
        auditoria.registrar(db, request, usuario, auditoria.SENHA_PEDIDO_BLOQUEADO, "Usuario", usuario.id,
                            "conta com reversão de senha pendente de análise da TI", resultado=auditoria.RECUSADO)
    elif usuario and usuario.ativo and pode_enviar:
        acesso.enfileirar_reset(db, request, usuario)
        auditoria.registrar(db, request, usuario, auditoria.SENHA_PEDIDO, "Usuario", usuario.id, commit=False,
                            resultado=auditoria.OK)
        db.commit()  # token, e-mail na fila e auditoria entram juntos
    elif usuario:
        auditoria.registrar(db, request, usuario, auditoria.SENHA_PEDIDO, "Usuario", usuario.id,
                            "usuário inativo" if not usuario.ativo else "limite por destinatário: nada enviado",
                            resultado=auditoria.RECUSADO)
    else:
        # Sem guardar o que foi digitado: só que houve um pedido para um e-mail sem cadastro, e de onde.
        auditoria.registrar(db, request, None, auditoria.SENHA_PEDIDO, "Usuario", None,
                            "e-mail sem cadastro" if informado else "e-mail em branco", resultado=auditoria.RECUSADO)
    # Resposta idêntica em qualquer caso: não revela quem tem cadastro.
    return render(request, "senha_esqueci.html", usuario=None, enviado=True, aviso=AVISO_PEDIDO)


@router.get("/senha/redefinir")
def senha_redefinir_form(request: Request, token: str = "", db: Session = Depends(get_db)):
    valido = acesso.token_valido(db, token)
    return _sem_referer(render(request, "senha_redefinir.html", status_code=200 if valido else 400, usuario=None,
                               token=token, valido=valido, erro=None, minimo=SENHA_MINIMA))


@router.post("/senha/redefinir", dependencies=[Depends(validar_csrf)])
async def senha_redefinir(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    token, senha, repetir = str(form.get("token", "")), str(form.get("senha", "")), str(form.get("repetir", ""))
    permitido, espera = limitar(db, f"redefinir:ip:{ip_de(request)}", TROCAS_POR_IP, JANELA_TROCA)
    if not permitido:
        resposta = render(request, "senha_redefinir.html", status_code=429, usuario=None, token=token, valido=True,
                          erro="Muitas tentativas. Aguarde 15 minutos.")
        resposta.headers["Retry-After"] = str(espera)
        return resposta
    if not acesso.token_valido(db, token):
        auditoria.registrar(db, request, None, auditoria.SENHA_REDEFINIDA, "Usuario", None,
                            "link inválido, vencido ou já usado", resultado=auditoria.RECUSADO)
        return render(request, "senha_redefinir.html", status_code=400, usuario=None, token="", valido=False, erro=None)
    dono = db.get(Usuario, acesso.usuario_do_link(db, token))
    erro = problema_na_senha(senha, dono.email if dono else "", dono.senha_hash if dono else None)
    if not erro and senha != repetir:
        erro = "As duas senhas não conferem."
    if erro:
        return _sem_referer(render(request, "senha_redefinir.html", status_code=422, usuario=None, token=token,
                                   valido=True, erro=erro, minimo=SENHA_MINIMA))
    tipo = acesso.tipo_do_link(db, token)
    usuario = acesso.consumir_token(db, token)  # uso único
    if usuario is None:
        db.rollback()
        return render(request, "senha_redefinir.html", status_code=400, usuario=None, token="", valido=False, erro=None)
    senha_anterior = usuario.senha_hash
    usuario.senha_hash = hash_senha(senha)  # muda a marca da sessão: os logins antigos deste usuário caem
    usuario.tentativas_login, usuario.bloqueado_ate = 0, None
    acesso.invalidar_tokens(db, usuario, (acesso.RESET, acesso.BOAS_VINDAS))  # nenhum outro link vale mais
    if tipo == acesso.RESET:  # no primeiro acesso não havia senha conhecida a proteger
        acesso.notificar_troca_de_senha(db, request, usuario, senha_anterior, acesso.MEIO_ESQUECI)
    auditoria.registrar(db, request, usuario, auditoria.SENHA_REDEFINIDA, "Usuario", usuario.id,
                        "primeiro acesso (boas-vindas)" if tipo == acesso.BOAS_VINDAS
                        else "pelo link do Esqueci minha senha; aviso \"Foi você?\" enviado",
                        commit=False, resultado=auditoria.OK)
    db.commit()
    request.session.clear()
    flash(request, "Senha definida. Entre com a nova senha.")
    return RedirectResponse("/login", status_code=303)


# ---------------- "Não fui eu": reversão de uma troca de senha ----------------
# O GET só mostra a confirmação (leitores de e-mail abrem links sozinhos); a reversão é o POST.

@router.get("/senha/reverter")
def senha_reverter_form(request: Request, token: str = "", db: Session = Depends(get_db)):
    valido = acesso.link_de_reversao(db, token) is not None
    return _sem_referer(render(request, "senha_reverter.html", status_code=200 if valido else 400, usuario=None,
                               token=token, valido=valido, feito=False))


@router.post("/senha/reverter", dependencies=[Depends(validar_csrf)])
async def senha_reverter(request: Request, db: Session = Depends(get_db)):
    token = str((await request.form()).get("token", ""))
    permitido, espera = limitar(db, f"reverter:ip:{ip_de(request)}", REVERSOES_POR_IP, JANELA_REVERSAO)
    if not permitido:
        resposta = render(request, "senha_reverter.html", status_code=429, usuario=None, token=token, valido=True,
                          feito=False, erro="Muitas tentativas. Aguarde 15 minutos.")
        resposta.headers["Retry-After"] = str(espera)
        return resposta
    revertido = acesso.reverter_troca(db, request, token)
    if revertido is None:
        db.rollback()
        auditoria.registrar(db, request, None, auditoria.SENHA_REVERTIDA, "Usuario", None,
                            "link de reversão inválido, vencido ou já usado", resultado=auditoria.RECUSADO)
        return render(request, "senha_reverter.html", status_code=400, usuario=None, token="", valido=False,
                      feito=False)
    usuario, registro, restaurada = revertido
    avisados = acesso.avisar_ti_reversao(db, request, usuario, registro, restaurada)
    auditoria.registrar(db, request, usuario, auditoria.SENHA_REVERTIDA, "Usuario", usuario.id,
                        ("senha anterior restaurada" if restaurada else "senha trocada por uma aleatória")
                        + f"; troca revertida feita por {registro.troca_meio or '?'} do IP {registro.troca_ip or '?'}"
                        + f"; TI avisada ({avisados} destinatário(s)); Esqueci minha senha travado",
                        commit=False, resultado=auditoria.OK, campos=["senha_hash", "senha_revertida_em"])
    db.commit()  # reversão, alerta à TI e auditoria entram juntos
    logger.warning("Troca de senha revertida pelo usuário nº %s; TI avisada.", usuario.id)
    request.session.clear()
    return render(request, "senha_reverter.html", usuario=None, token="", valido=True, feito=True,
                  restaurada=restaurada)
