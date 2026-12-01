"""Limitador de requisições guardado no banco (janela fixa por chave).

Usado contra abuso da recuperação de senha: por IP e por destinatário. Fica no banco, e não na
memória, para valer entre reinícios e entre instâncias do serviço.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import Request
from sqlalchemy.orm import Session

from ..models import Limite, agora


def _com_fuso(valor: datetime) -> datetime:
    return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)  # o SQLite devolve sem fuso


def limitar(db: Session, chave: str, maximo: int, janela_segundos: int) -> tuple[bool, int]:
    """Conta mais uma ocorrência da chave. Devolve (permitido, segundos até a janela acabar)."""
    momento = agora()
    registro = db.get(Limite, chave[:200])
    if registro is None:
        registro = Limite(chave=chave[:200], contagem=1, janela_fim=momento + timedelta(seconds=janela_segundos))
        db.add(registro)
    elif _com_fuso(registro.janela_fim) < momento:
        registro.contagem, registro.janela_fim = 1, momento + timedelta(seconds=janela_segundos)
    else:
        registro.contagem += 1
    db.commit()
    restante = max(0, int((_com_fuso(registro.janela_fim) - momento).total_seconds()))
    return registro.contagem <= maximo, restante


def ip_de(request: Request) -> str:
    """IP de quem chamou. No Render o uvicorn roda com --proxy-headers, então já é o IP real."""
    return (request.client.host if request.client else "desconhecido").replace("::ffff:", "")


def limpar(db: Session) -> int:
    apagados = db.query(Limite).filter(Limite.janela_fim < agora() - timedelta(days=1)).delete(synchronize_session=False)
    db.commit()
    return apagados
