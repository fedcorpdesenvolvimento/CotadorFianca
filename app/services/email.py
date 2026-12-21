"""E-mails do portal: fila no banco (outbox), worker com novas tentativas e dois provedores.

Mesmo desenho do Sistema de Sinistros FedCorp (docs/EMAIL-COMO-FUNCIONA.md daquele projeto):

- Nenhuma rota envia e-mail na hora. A rota GRAVA a mensagem em `email_fila`, na mesma transação do
  dado, e responde. Um worker (iniciado em main.py) lê a fila a cada poucos segundos e envia.
- Até 8 tentativas, com espera dobrando a cada falha (1, 2, 4 ... 128 min). Depois disso a mensagem
  fica parada, com o erro, e o administrador pode reenviar pela tela "Fila de e-mails".
- Provedor escolhido só pelas variáveis de ambiente: `BREVO_API_KEY` (API HTTPS, tem prioridade e
  funciona onde as portas de SMTP são bloqueadas, como no Render gratuito); senão `SMTP_HOST`;
  senão SIMULAÇÃO (não envia nada, só marca como enviado — desenvolvimento e testes).

LGPD: o log nunca traz destinatário, assunto ou corpo, só o número da mensagem. Mensagens com link de
acesso (`sensivel=True`) têm o corpo apagado da fila assim que são enviadas.
"""

from __future__ import annotations

import html as _html
import logging
import re
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formataddr

import requests
from sqlalchemy.orm import Session

from .. import tema
from ..config import get_settings
from ..models import EmailFila, agora

logger = logging.getLogger("fianca.email")

MAX_TENTATIVAS = 8
LOTE = 20
TIMEOUT = 20
BREVO_URL = "https://api.brevo.com/v3/smtp/email"
CORPO_REMOVIDO = "<p>[conteúdo removido após o envio: continha um link de acesso ou dados pessoais]</p>"

BREVO, SMTP, SIMULACAO = "Brevo", "SMTP", "Simulação"


def esc(valor) -> str:
    return _html.escape(str(valor if valor is not None else ""), quote=True)


def provedor() -> str:
    cfg = get_settings()
    return BREVO if cfg.brevo_api_key else SMTP if cfg.smtp_host else SIMULACAO


def remetente() -> tuple[str, str]:
    """`"Nome <email>"` -> (nome, email)."""
    cfg = get_settings()
    m = re.match(r'^\s*"?([^"<]*)"?\s*<([^>]+)>\s*$', cfg.mail_from or "")
    return (m.group(1).strip() or cfg.app_name, m.group(2).strip()) if m else (cfg.app_name, (cfg.mail_from or "").strip())


# ---------------- layout e modelos ----------------

def _cor(chave: str) -> str:
    """Cor do tema ativo para e-mail (bloco "email" de app/temas/<TEMA>.json; docs/PADRAO_VISUAL.md)."""
    return tema.ativo().cor_email(chave)


def _botao(link: str, texto: str) -> str:
    return (f'<p><a href="{esc(link)}" style="background:{_cor("primaria")};color:{_cor("sobre-primaria")};text-decoration:none;padding:10px 18px;'
            f'border-radius:6px;display:inline-block">{esc(texto)}</a></p>')


def layout(titulo: str, corpo: str, base_url: str) -> str:
    """HTML compatível com clientes de e-mail: tabelas, CSS inline, 600 px, logo por URL absoluta."""
    return f"""<!doctype html><html><body style="margin:0;background:{_cor('fundo')};font-family:Arial,Helvetica,sans-serif;color:{_cor('texto')}">
<table width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px">
<table width="600" cellpadding="0" cellspacing="0" style="max-width:600px;background:{_cor('superficie')};border-radius:8px;overflow:hidden">
  <tr><td style="background:{_cor('superficie')};padding:18px 28px;border-bottom:3px solid {_cor('destaque')}">
    <img src="{esc(base_url)}{tema.ativo().logo('login')}" alt="Grupo FedCorp" height="44" style="height:44px;display:block"></td></tr>
  <tr><td style="padding:28px"><h2 style="margin:0 0 16px;font-size:18px;color:{_cor('primaria')}">{esc(titulo)}</h2>{corpo}</td></tr>
  <tr><td style="padding:16px 28px;background:{_cor('fundo')};font-size:12px;color:{_cor('texto-suave')}">
    Mensagem automática. Não responda este e-mail.</td></tr>
</table></td></tr></table></body></html>"""


def email_reset_senha(nome: str, link: str, base_url: str, horas: int) -> str:
    return layout("Redefinição de senha", f"""
<p>Olá, {esc(nome)}.</p>
<p>Recebemos uma solicitação para redefinir a sua senha. O link abaixo vale por {horas} hora(s) e só pode ser usado uma vez.</p>
{_botao(link, "Definir nova senha")}
<p style="font-size:13px;color:{_cor('texto-suave')}">Se você não solicitou, ignore este e-mail: a senha atual continua valendo.</p>""", base_url)


def email_boas_vindas(nome: str, login: str, link_senha: str, base_url: str, horas: int, app_name: str) -> str:
    return layout(f"Seu acesso ao {app_name}", f"""
<p>Olá, {esc(nome)}.</p>
<p>Seu acesso ao portal foi criado.</p>
<p><b>Endereço do portal:</b> <a href="{esc(base_url)}">{esc(base_url)}</a><br><b>Usuário (login):</b> {esc(login)}</p>
<p>Para começar, defina a sua senha pelo botão abaixo. O link vale por {horas} hora(s) e só pode ser usado uma vez.</p>
{_botao(link_senha, "Definir minha senha")}
<p style="font-size:13px;color:{_cor('texto-suave')}">Se o link vencer, abra o portal e use "Esqueci minha senha".</p>""", base_url)


def _tabela(linhas: list[tuple[str, str]]) -> str:
    celulas = "".join(
        f'<tr><td style="padding:4px 12px 4px 0;color:{_cor("texto-suave")};font-size:13px;vertical-align:top;white-space:nowrap">'
        f'{esc(rotulo)}</td><td style="padding:4px 0;font-size:14px">{esc(valor) or "—"}</td></tr>'
        for rotulo, valor in linhas)
    return f'<table cellpadding="0" cellspacing="0">{celulas}</table>'


def email_senha_alterada(nome: str, detalhes: list[tuple[str, str]], link_reverter: str, base_url: str,
                         dias: int) -> str:
    """"Foi você?": aviso enviado ao dono da conta depois de cada troca de senha."""
    return layout("A senha da sua conta foi alterada", f"""
<p>Olá, {esc(nome)}.</p>
<p>A senha do seu acesso ao portal acabou de ser alterada:</p>
{_tabela(detalhes)}
<p><b>Foi você?</b> Então não precisa fazer nada.</p>
<p><b>Não foi você?</b> Clique no botão abaixo. A troca será desfeita, todos os acessos abertos com a senha nova
serão encerrados e a equipe de tecnologia da Fedcorp será avisada na hora. O link vale por {dias} dias e só pode
ser usado uma vez.</p>
{_botao(link_reverter, "Não fui eu: reverter a troca")}
<p style="font-size:13px;color:{_cor('texto-suave')}">Se não reconhece esta troca, troque também a senha do seu e-mail: quem
pediu o link de redefinição pode ter acesso à sua caixa de entrada.</p>""", base_url)


def email_alerta_acesso(titulo: str, paragrafos: list[str], linhas: list[tuple[str, str]], base_url: str,
                        link: str | None = None, texto_link: str = "", interno: bool = False) -> str:
    """Alerta de tentativas de acesso (bloqueio de login). `paragrafos` é texto simples (escapado aqui)."""
    corpo = "".join(f"<p>{esc(p)}</p>" for p in paragrafos) + _tabela(linhas)
    if link:
        corpo += _botao(link, texto_link)
    if interno:
        corpo += (f'<p style="font-size:12px;color:{_cor("texto-suave")}">Contém dados de segurança: não encaminhe fora da equipe de '
                  'tecnologia.</p>')
    return layout(titulo, corpo, base_url)


def email_ti_reversao(linhas: list[tuple[str, str]], base_url: str, link_auditoria: str) -> str:
    """Aviso à equipe de TI: um usuário disse "Não fui eu" para uma troca de senha."""
    return layout("Alerta de segurança: troca de senha revertida pelo usuário", f"""
<p>Um usuário informou que <b>não reconhece</b> uma troca de senha da própria conta e usou o link de reversão.</p>
{_tabela(linhas)}
<p>Verifique a trilha de auditoria (ações SENHA_PEDIDO, SENHA_REDEFINIDA e SENHA_REVERTIDA) e os acessos da
conta. O "Esqueci minha senha" fica bloqueado para ela até alguém da TI usar <b>Desbloquear</b> no cadastro de
usuários.</p>
{_botao(link_auditoria, "Abrir a trilha de auditoria")}
<p style="font-size:12px;color:{_cor('texto-suave')}">Contém dados de segurança: não encaminhe fora da equipe de tecnologia.</p>""",
                  base_url)


# ---------------- fila ----------------

def email_contratacao(titulo: str, blocos: list[tuple[str, list[tuple[str, str]]]], link: str, base_url: str) -> str:
    """Aviso de contratação: blocos de (título, [(rótulo, valor)]) e o botão para abrir a cotação."""
    partes = []
    for nome, linhas in blocos:
        celulas = "".join(
            f'<tr><td style="padding:4px 12px 4px 0;color:{_cor("texto-suave")};font-size:13px;vertical-align:top;white-space:nowrap">'
            f'{esc(rotulo)}</td><td style="padding:4px 0;font-size:14px">{esc(valor) or "—"}</td></tr>'
            for rotulo, valor in linhas)
        partes.append(f'<h3 style="margin:18px 0 6px;font-size:15px;color:{_cor("destaque")}">{esc(nome)}</h3>'
                      f'<table cellpadding="0" cellspacing="0">{celulas}</table>')
    return layout(titulo, "".join(partes) + _botao(link, "Abrir a cotação no portal")
                  + f'<p style="font-size:12px;color:{_cor("texto-suave")}">Contém dados pessoais: não encaminhe fora da equipe.</p>',
                  base_url)


def enfileirar(db: Session, para: str, assunto: str, corpo_html: str, usuario_id: int | None = None,
               sensivel: bool = False) -> EmailFila:
    """Grava a mensagem na fila SEM dar commit: ela entra (ou some) junto com a transação de quem chamou."""
    mensagem = EmailFila(para=para.strip().lower(), assunto=assunto[:200], html=corpo_html, usuario_id=usuario_id,
                         sensivel=sensivel)
    db.add(mensagem)
    return mensagem


def _enviar(m: EmailFila) -> None:
    """Entrega uma mensagem pelo provedor configurado. Levanta exceção em qualquer falha."""
    cfg = get_settings()
    nome, endereco = remetente()
    if cfg.brevo_api_key:
        r = requests.post(BREVO_URL, timeout=TIMEOUT, headers={"api-key": cfg.brevo_api_key, "Accept": "application/json"},
                          json={"sender": {"name": nome, "email": endereco}, "to": [{"email": m.para}],
                                "subject": m.assunto, "htmlContent": m.html})
        if not r.ok:
            raise RuntimeError(f"Brevo {r.status_code}: {r.text[:300]}")
        return
    if cfg.smtp_host:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = formataddr((nome, endereco)), m.para, m.assunto
        msg.set_content("Este e-mail precisa de um leitor que exiba HTML.")
        msg.add_alternative(m.html, subtype="html")
        if cfg.smtp_secure:  # porta 465
            servidor = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=TIMEOUT, context=ssl.create_default_context())
        else:
            servidor = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=TIMEOUT)
        with servidor:
            if not cfg.smtp_secure and cfg.smtp_tls:
                servidor.starttls(context=ssl.create_default_context())
            if cfg.smtp_user:
                servidor.login(cfg.smtp_user, cfg.smtp_password)
            servidor.send_message(msg)
        return
    # Simulação: nenhum provedor configurado. Não envia; a mensagem é dada como entregue.


def processar_fila(db: Session) -> dict:
    """Um ciclo do worker: envia até LOTE mensagens pendentes cuja hora já chegou."""
    pendentes = (db.query(EmailFila)
                 .filter(EmailFila.enviado_em.is_(None), EmailFila.tentativas < MAX_TENTATIVAS,
                         EmailFila.proxima_em <= agora())
                 .order_by(EmailFila.id).limit(LOTE).all())
    resultado = {"enviados": 0, "falhas": 0}
    via = provedor()
    for m in pendentes:
        try:
            _enviar(m)
        except Exception as exc:  # noqa: BLE001 — qualquer falha do provedor vira nova tentativa
            # espera dobrando: 1, 2, 4 ... 128 min; depois da 8ª tentativa fica parada na fila
            m.proxima_em = agora() + timedelta(minutes=2 ** m.tentativas)
            m.tentativas += 1
            m.erro = str(exc)[:500]
            resultado["falhas"] += 1
            logger.error("[e-mail] falha #%s (tentativa %s/%s, %s): %s", m.id, m.tentativas, MAX_TENTATIVAS, via,
                         type(exc).__name__)
        else:
            m.enviado_em, m.erro = agora(), None
            if m.sensivel:
                m.html = CORPO_REMOVIDO
            resultado["enviados"] += 1
            logger.info("[e-mail] #%s %s (%s)", m.id, "simulado" if via == SIMULACAO else "enviado", via)
        db.commit()  # uma por vez: uma falha adiante não desfaz o que já saiu
    return resultado


def reenviar(db: Session, mensagem: EmailFila) -> bool:
    """Zera as tentativas de uma mensagem ainda não enviada. False se ela já saiu."""
    if mensagem.enviado_em is not None:
        return False
    mensagem.tentativas, mensagem.erro, mensagem.proxima_em = 0, None, agora()
    db.commit()
    return True
