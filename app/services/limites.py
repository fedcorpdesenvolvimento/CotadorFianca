"""Limitador de requisições guardado no banco (janela fixa por chave).

Usado contra abuso da recuperação de senha (por IP e por destinatário) e no bloqueio do login
(services/bloqueios.py). Fica no banco, e não na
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
    contagem, restante = contar(db, chave, janela_segundos)
    return contagem <= maximo, restante


def contar(db: Session, chave: str, janela_segundos: int) -> tuple[int, int]:
    """Conta mais uma ocorrência da chave. Devolve (ocorrências na janela, segundos até a janela acabar)."""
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
    return registro.contagem, restante


def bloquear(db: Session, chave: str, segundos: int) -> None:
    """Cria (ou renova) um bloqueio com prazo. Com commit."""
    fim = agora() + timedelta(seconds=segundos)
    registro = db.get(Limite, chave[:200])
    if registro is None:
        db.add(Limite(chave=chave[:200], contagem=1, janela_fim=fim))
    else:
        registro.contagem, registro.janela_fim = 1, fim
    db.commit()


def bloqueio_restante(db: Session, chave: str) -> int:
    """Segundos que faltam para o bloqueio acabar (0 = não está bloqueado)."""
    registro = db.get(Limite, chave[:200])
    if registro is None:
        return 0
    return max(0, int((_com_fuso(registro.janela_fim) - agora()).total_seconds()))


def bloqueio_restante_data(fim: datetime | None) -> int:
    """Segundos até uma data de fim de bloqueio (0 = já passou ou não há)."""
    return max(0, int((_com_fuso(fim) - agora()).total_seconds())) if fim else 0


def apagar(db: Session, *chaves: str, prefixo: str | None = None) -> int:
    """Apaga chaves (desbloqueio). Sem commit."""
    q = db.query(Limite)
    if prefixo:
        q = q.filter(Limite.chave.startswith(prefixo))
    else:
        q = q.filter(Limite.chave.in_([c[:200] for c in chaves]))
    return q.delete(synchronize_session=False)


def ip_de(request: Request) -> str:
    """IP real de quem chamou (o X-Forwarded-For é lido da direita; ver app/protecao/ip.py)."""
    from .contexto import ip_da_requisicao
    return ip_da_requisicao(request)


def limpar(db: Session) -> int:
    apagados = db.query(Limite).filter(Limite.janela_fim < agora() - timedelta(days=1)).delete(synchronize_session=False)
    db.commit()
    return apagados
