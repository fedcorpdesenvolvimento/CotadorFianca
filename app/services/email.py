"""Envio de e-mail por SMTP (variáveis SMTP_*). Usado na redefinição de senha.

Nunca loga destinatário, assunto ou corpo.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from ..config import get_settings

logger = logging.getLogger("fianca.email")
TIMEOUT = 20


def configurado() -> bool:
    cfg = get_settings()
    return bool(cfg.smtp_host and cfg.smtp_from)


def enviar(para: str, assunto: str, texto: str) -> bool:
    """Envia e devolve True/False; não levanta exceção (roda em segundo plano, depois da resposta)."""
    cfg = get_settings()
    if not configurado():
        logger.warning("E-mail não enviado: SMTP não configurado (SMTP_HOST / SMTP_FROM).")
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg.smtp_from, para, assunto
    msg.set_content(texto)
    try:
        if cfg.smtp_port == 465:
            servidor = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=TIMEOUT, context=ssl.create_default_context())
        else:
            servidor = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=TIMEOUT)
        with servidor:
            if cfg.smtp_port != 465 and cfg.smtp_tls:
                servidor.starttls(context=ssl.create_default_context())
            if cfg.smtp_user:
                servidor.login(cfg.smtp_user, cfg.smtp_password)
            servidor.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as exc:
        logger.error("Falha ao enviar e-mail (%s).", type(exc).__name__)
        return False
