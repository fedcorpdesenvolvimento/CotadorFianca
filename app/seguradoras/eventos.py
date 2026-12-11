"""Eventos de autenticação com as seguradoras (token obtido, recusado, renovado; conector conectado...).

Os clients das seguradoras só EMITEM o evento; quem grava na trilha de auditoria é o ouvinte registrado
pela aplicação (`services/auditoria.py`, ligado em `main.py`). Assim esta camada não depende do banco.

O evento nunca leva token, segredo nem corpo de resposta: só a seguradora, o endereço (host), o
client_id MASCARADO, o resultado, o HTTP, o tempo e o motivo.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlsplit

logger = logging.getLogger("fianca.seguradoras.eventos")

# Tipos de evento
TOKEN_OBTIDO = "TOKEN_OBTIDO"          # client_credentials / authorization_code concluído
TOKEN_RENOVADO = "TOKEN_RENOVADO"      # renovação (expiração, 401 ou refresh_token)
TOKEN_RECUSADO = "TOKEN_RECUSADO"      # a seguradora recusou as credenciais
TOKEN_FALHA = "TOKEN_FALHA"            # rede, tempo esgotado ou resposta inválida
CLIENTE_REGISTRADO = "CLIENTE_REGISTRADO"  # registro dinâmico de cliente OAuth (Junto)

OK, FALHA, RECUSADO = "OK", "FALHA", "RECUSADO"


def mascarar(valor: str | None) -> str:
    """client_id mascarado: só os 4 últimos caracteres (suficiente para saber QUAL credencial foi usada)."""
    valor = (valor or "").strip()
    if not valor:
        return "(vazio)"
    return ("…" + valor[-4:]) if len(valor) > 6 else "…"


def host(url: str | None) -> str:
    try:
        return urlsplit(url or "").netloc or (url or "")[:80]
    except ValueError:
        return (url or "")[:80]


@dataclass
class EventoAutenticacao:
    seguradora: str
    tipo: str
    resultado: str
    endereco: str                    # host do servidor de autenticação
    client_id: str                   # já mascarado
    inicio: datetime
    duracao_ms: int
    status_http: int | None = None
    motivo: str = ""                 # ex.: "primeiro token", "renovação após HTTP 401"
    detalhe: str = ""                # mensagem curta de erro, sem dados pessoais
    extras: dict = field(default_factory=dict)


_ouvintes: list[Callable[[EventoAutenticacao], None]] = []


def registrar_ouvinte(funcao: Callable[[EventoAutenticacao], None]) -> None:
    if funcao not in _ouvintes:
        _ouvintes.append(funcao)


def remover_ouvinte(funcao: Callable[[EventoAutenticacao], None]) -> None:
    if funcao in _ouvintes:
        _ouvintes.remove(funcao)


def emitir(evento: EventoAutenticacao) -> None:
    """Entrega o evento a cada ouvinte. Uma falha de gravação nunca interrompe a chamada à seguradora."""
    logger.info("[auth seguradora] %s %s %s em %s (client_id %s, HTTP %s, %s ms) %s",
                evento.seguradora, evento.tipo, evento.resultado, evento.endereco, evento.client_id,
                evento.status_http or "-", evento.duracao_ms, evento.motivo)
    for ouvinte in list(_ouvintes):
        try:
            ouvinte(evento)
        except Exception:  # noqa: BLE001
            logger.exception("Falha ao registrar o evento de autenticação da seguradora.")


class Cronometro:
    """Marca o início (UTC) e mede a duração de uma chamada de autenticação."""

    def __init__(self):
        self.inicio = datetime.now(timezone.utc)
        self._t0 = time.monotonic()

    @property
    def ms(self) -> int:
        return int((time.monotonic() - self._t0) * 1000)


def evento(seguradora: str, tipo: str, resultado: str, url: str | None, client_id: str | None,
           cronometro: Cronometro, status_http: int | None = None, motivo: str = "", detalhe: str = "") -> None:
    """Atalho: monta e emite o evento."""
    emitir(EventoAutenticacao(
        seguradora=seguradora, tipo=tipo, resultado=resultado, endereco=host(url), client_id=mascarar(client_id),
        inicio=cronometro.inicio, duracao_ms=cronometro.ms, status_http=status_http, motivo=motivo,
        detalhe=(detalhe or "")[:200]))
