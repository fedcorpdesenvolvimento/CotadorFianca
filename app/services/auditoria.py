"""Trilha de auditoria (LGPD): quem fez o quê, quando, de onde e com que resultado.

O registro NUNCA guarda o dado em si (nome, CPF, senha, token, segredo): só a ação, a entidade, o
identificador, um detalhe curto sem dados pessoais e os NOMES dos campos alterados. Não há tela para
alterar ou apagar registros; eles só saem pela política de retenção (services/retencao.py).

Cada registro leva também o contexto técnico: perfil do usuário, IP (e a cadeia X-Forwarded-For do
proxy), navegador, rota, origem (portal ou tarefa automática), início, duração e resultado.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import Request
from sqlalchemy.orm import Session

from ..models import Auditoria, Usuario
from . import contexto

# Ações
CRIAR, ALTERAR, EXCLUIR, ANONIMIZAR = "CRIAR", "ALTERAR", "EXCLUIR", "ANONIMIZAR"
VISUALIZAR, BAIXAR, GERAR_PDF, REPROCESSAR = "VISUALIZAR", "BAIXAR", "GERAR_PDF", "REPROCESSAR"
LOGIN, LOGIN_RECUSADO, LOGIN_BLOQUEADO, LOGOUT, DESBLOQUEAR = (
    "LOGIN", "LOGIN_RECUSADO", "LOGIN_BLOQUEADO", "LOGOUT", "DESBLOQUEAR")
LOGIN_IP_BLOQUEADO = "LOGIN_IP_BLOQUEADO"            # IP bloqueado por tentativas (services/bloqueios.py)
SENHA_PEDIDO, SENHA_REDEFINIDA = "SENHA_PEDIDO", "SENHA_REDEFINIDA"
SENHA_PEDIDO_BLOQUEADO = "SENHA_PEDIDO_BLOQUEADO"  # pedido de link para conta com reversão pendente
SENHA_ALTERADA = "SENHA_ALTERADA"                  # troca pelo cadastro de usuários
SENHA_REVERTIDA = "SENHA_REVERTIDA"                # "Não fui eu"
RETENCAO = "RETENCAO"
# Conexões com as seguradoras
TESTAR_CONEXAO = "TESTAR_CONEXAO"
CONECTAR, DESCONECTAR = "CONECTAR", "DESCONECTAR"
SEGURADORA_AUTENTICACAO = "SEG_AUTENTICACAO"  # token pedido/renovado pelo sistema numa seguradora

# Resultados
OK, FALHA, RECUSADO = "OK", "FALHA", "RECUSADO"


def _corte(valor, limite: int) -> str | None:
    return (str(valor)[:limite] or None) if valor not in (None, "") else None


def registrar(db: Session, request: Request | None, usuario: Usuario | None, acao: str, entidade: str,
              entidade_id: int | None = None, detalhe: str | None = None, commit: bool = True, *,
              resultado: str | None = None, campos: list[str] | str | None = None,
              inicio: datetime | None = None, duracao_ms: int | None = None) -> Auditoria:
    """Grava um registro. Com `request`, o contexto técnico vem dela; sem, do contexto da execução."""
    ctx = contexto.de_requisicao(request) if request is not None else contexto.atual()
    if isinstance(campos, (list, tuple, set)):
        campos = ", ".join(campos)
    perfil = getattr(getattr(usuario, "perfil", None), "value", None) if usuario else ctx.get("usuario_perfil")
    registro = Auditoria(
        usuario_id=usuario.id if usuario else ctx.get("usuario_id"),
        # cópia: o registro sobrevive à exclusão do usuário
        usuario_email=usuario.email if usuario else ctx.get("usuario_email"),
        usuario_perfil=perfil,
        acao=acao, entidade=entidade, entidade_id=entidade_id,
        detalhe=_corte(detalhe, 300), ip=_corte(ctx.get("ip"), 45),
        ip_encaminhado=_corte(ctx.get("ip_encaminhado"), 200), navegador=_corte(ctx.get("navegador"), 300),
        rota=_corte(ctx.get("rota"), 200), origem=_corte(ctx.get("origem"), 60),
        # início: o informado; senão o da requisição em curso (aberto pelo middleware)
        inicio_em=inicio or contexto.atual().get("inicio") or ctx.get("inicio"), duracao_ms=duracao_ms,
        resultado=resultado,
        campos=_corte(campos, 500))
    db.add(registro)
    if commit:
        db.commit()
    return registro


def registrar_evento_seguradora(evento) -> None:
    """Ouvinte dos eventos de autenticação das seguradoras (`seguradoras/eventos.py`).

    Grava numa sessão própria: o evento acontece dentro de threads e de tarefas de fundo. Quem disparou
    vem do contexto da execução (usuário, IP, navegador, rota) ou fica como a tarefa automática.
    """
    from ..database import SessionLocal  # import tardio: evita ciclo na carga do app

    partes = [f"{evento.tipo}", f"servidor {evento.endereco}", f"client_id {evento.client_id}"]
    if evento.status_http:
        partes.append(f"HTTP {evento.status_http}")
    if evento.motivo:
        partes.append(evento.motivo)
    if evento.detalhe:
        partes.append(evento.detalhe)
    with SessionLocal() as db:
        registrar(db, None, None, SEGURADORA_AUTENTICACAO, f"Seguradora {evento.seguradora}", None,
                  "; ".join(partes), resultado=evento.resultado, inicio=evento.inicio, duracao_ms=evento.duracao_ms)
