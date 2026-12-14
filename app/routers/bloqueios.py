"""Bloqueios de acesso (somente ADMIN): IPs e contas bloqueados por senhas erradas, com o desbloqueio na hora."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import Usuario
from ..security import exigir_admin, validar_csrf
from ..services import auditoria, bloqueios, contexto
from ..templating import flash, render

router = APIRouter(prefix="/administrativo/bloqueios")


@router.get("")
def listar(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_admin)):
    cfg = get_settings()
    # Para conferir depois de publicar: o IP que o sistema enxerga deve ser o do seu computador, não o do proxy.
    meu_ip = dict(ip=contexto.ip_da_requisicao(request), cadeia=request.headers.get("x-forwarded-for") or "—",
                  cabecalho=cfg.ip_cabecalho_confiavel or None)
    return render(request, "bloqueios.html", itens=bloqueios.ativos(db), meu_ip=meu_ip,
                  regras=dict(conta_ip=(bloqueios.ERROS_CONTA_IP, bloqueios.JANELA_CONTA_IP // 60,
                                        bloqueios.BLOQUEIO_CONTA_IP // 60),
                              ip=(bloqueios.ERROS_IP, bloqueios.JANELA_IP // 60, bloqueios.BLOQUEIO_IP // 60),
                              conta=(bloqueios.ERROS_CONTA, bloqueios.BLOQUEIO_CONTA // 60),
                              geral=cfg.limite_requisicoes_minuto))


@router.post("/desbloquear", dependencies=[Depends(validar_csrf)])
async def desbloquear(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_admin)):
    chave = str((await request.form()).get("chave", ""))[:200]
    item = bloqueios.desbloquear(db, chave)
    if item is None:
        db.rollback()
        flash(request, "Bloqueio não encontrado (talvez já tenha vencido).", "erro")
        return RedirectResponse("/administrativo/bloqueios", status_code=303)
    alvo = item["usuario"]
    detalhe = f"{item['tipo']}; IP {item['ip'] or '—'}"
    auditoria.registrar(db, request, usuario, auditoria.DESBLOQUEAR, "Usuario" if alvo else "IP",
                        alvo.id if alvo else None, detalhe, commit=False, resultado=auditoria.OK)
    db.commit()
    flash(request, f"Bloqueio liberado: {detalhe}.")
    return RedirectResponse("/administrativo/bloqueios", status_code=303)
