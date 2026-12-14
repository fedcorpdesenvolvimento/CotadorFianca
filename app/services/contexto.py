"""Contexto da execução atual: quem está agindo, de onde e por qual rota.

Serve para a auditoria saber quem disparou uma chamada às seguradoras mesmo quando ela acontece dentro
de uma thread (cotação em paralelo) ou de uma tarefa de fundo (consulta periódica).

- O middleware de `main.py` abre o contexto de cada requisição (IP, navegador, rota, início).
- `security.usuario_atual` completa com o usuário logado (o dicionário é compartilhado, por isso a
  alteração feita na thread da dependência aparece na rota).
- As threads das seguradoras rodam com `submeter`, que copia o contexto para a thread.
- Tarefas de fundo abrem o próprio contexto com `de_sistema("consulta periódica")`.
"""

from __future__ import annotations

import contextvars
from concurrent.futures import Executor, Future
from contextlib import contextmanager
from datetime import datetime, timezone

_atual: contextvars.ContextVar[dict | None] = contextvars.ContextVar("fianca_contexto", default=None)

LIMITE_NAVEGADOR = 300


def _cortar(valor: str | None, limite: int) -> str | None:
    valor = (valor or "").strip()
    return valor[:limite] or None


def ip_da_requisicao(request) -> str:
    """IP real de quem chamou (ver app/protecao/ip.py: o X-Forwarded-For é lido da direita para a esquerda).

    Não usa o `request.client.host` quando há proxy: com `--forwarded-allow-ips="*"` o uvicorn põe ali o
    PRIMEIRO IP do X-Forwarded-For, que o próprio navegador pode inventar.
    """
    from ..config import get_settings
    from ..protecao import ip_real
    cfg = get_settings()
    confiavel = request.headers.get(cfg.ip_cabecalho_confiavel) if cfg.ip_cabecalho_confiavel else None
    return ip_real(request.client.host if request.client else None, request.headers.get("x-forwarded-for"),
                   confiavel, cfg.ip_proxies_extras)


def de_requisicao(request) -> dict:
    """Dados técnicos da requisição: IP, IPs encaminhados pelo proxy, navegador e rota."""
    ip = ip_da_requisicao(request)
    return {
        "ip": ip if ip != "desconhecido" else None,
        "ip_encaminhado": _cortar(request.headers.get("x-forwarded-for"), 200),
        "navegador": _cortar(request.headers.get("user-agent"), LIMITE_NAVEGADOR),
        "rota": _cortar(f"{request.method} {request.url.path}", 200),
        "inicio": datetime.now(timezone.utc),
        "origem": "portal",
    }


def abrir(dados: dict) -> contextvars.Token:
    return _atual.set(dict(dados))


def fechar(token: contextvars.Token) -> None:
    _atual.reset(token)


def atual() -> dict:
    return _atual.get() or {}


def definir_usuario(usuario) -> None:
    """Acrescenta o usuário logado ao contexto aberto (mesmo dicionário, visível na rota e nas threads)."""
    dados = _atual.get()
    if dados is not None and usuario is not None:
        dados.update(usuario_id=usuario.id, usuario_email=usuario.email,
                     usuario_perfil=getattr(usuario.perfil, "value", str(usuario.perfil)))


@contextmanager
def de_sistema(origem: str):
    """Contexto de uma tarefa automática (sem usuário nem requisição)."""
    token = _atual.set({"origem": origem, "inicio": datetime.now(timezone.utc)})
    try:
        yield
    finally:
        _atual.reset(token)


def submeter(pool: Executor, funcao, *args, **kwargs) -> Future:
    """`pool.submit` levando o contexto atual para a thread."""
    return pool.submit(contextvars.copy_context().run, funcao, *args, **kwargs)
