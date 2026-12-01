"""Consultas de apoio ao formulário de cotação (BigData). Respostas em JSON.

Cuidados de LGPD e de custo:
- só funcionam se a administradora da cotação tiver "consulta automática" liberada no cadastro;
- são POST com CSRF e o documento vai no corpo, não na URL, para não aparecer no log de acesso;
- cada consulta fica registrada (quem, quando, para qual administradora, documento mascarado);
- há um limite de consultas por usuário por hora.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..enums import Perfil
from ..models import Administradora, ConsultaExterna, Usuario, agora
from ..security import exigir_operacao, validar_csrf
from ..services import bigdata
from ..validators import cnpj_valido, cpf_valido, so_digitos

router = APIRouter(prefix="/api/consultas", dependencies=[Depends(validar_csrf)])

LIMITE_POR_HORA = 60


def mascarar_documento(doc: str) -> str:
    """Guarda só o miolo do documento (ex.: ***982247**), suficiente para auditoria sem expor o CPF."""
    return f"***{doc[3:-2]}**" if len(doc) >= 11 else doc


def _administradora_liberada(db: Session, usuario: Usuario, form) -> Administradora:
    """Administradora da cotação em andamento; 403 se ela não tiver a consulta automática liberada."""
    if usuario.perfil == Perfil.CLIENTE:
        adm = usuario.administradora  # nunca confia no formulário
    else:
        adm_id = str(form.get("administradora_id", ""))
        adm = db.get(Administradora, int(adm_id)) if adm_id.isdigit() else None
    if not adm or not adm.ativa or not adm.consulta_automatica:
        raise HTTPException(403, "Consulta automática não liberada para esta administradora.")
    return adm


def _executar(db: Session, usuario: Usuario, adm: Administradora, tipo: str, funcao, valor: str,
              registro: str, nao_encontrado: str) -> dict:
    if not bigdata.configurada():
        raise HTTPException(503, "Consulta à BigData não configurada.")
    recentes = (db.query(ConsultaExterna)
                .filter(ConsultaExterna.usuario_id == usuario.id,
                        ConsultaExterna.criado_em > agora() - timedelta(hours=1)).count())
    if recentes >= LIMITE_POR_HORA:
        raise HTTPException(429, "Limite de consultas automáticas por hora atingido. Preencha manualmente.")
    erro, dados = None, None
    try:
        dados = funcao(valor)
    except bigdata.BigDataError as exc:
        erro = str(exc)
    db.add(ConsultaExterna(usuario_id=usuario.id, administradora_id=adm.id, tipo=tipo, referencia=registro,
                           resultado="ERRO" if erro else "OK" if dados else "NAO_ENCONTRADO"))
    db.commit()
    if erro:
        raise HTTPException(502, erro)
    if not dados:
        raise HTTPException(404, nao_encontrado)
    return dados


@router.post("/documento")
async def documento(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_operacao)):
    """Nome (CPF) ou razão social (CNPJ) do pretendente e a situação na Receita."""
    form = await request.form()
    doc = so_digitos(str(form.get("documento", "")))
    if cpf_valido(doc):
        tipo, funcao = "PESSOA", bigdata.consultar_pessoa
    elif cnpj_valido(doc):
        tipo, funcao = "EMPRESA", bigdata.consultar_empresa
    else:
        raise HTTPException(422, "CPF ou CNPJ inválido.")
    adm = _administradora_liberada(db, usuario, form)
    return _executar(db, usuario, adm, tipo, funcao, doc, mascarar_documento(doc), "Documento não encontrado na BigData.")


@router.post("/cep")
async def cep(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_operacao)):
    form = await request.form()
    valor = so_digitos(str(form.get("cep", "")))
    if len(valor) != 8:
        raise HTTPException(422, "CEP inválido.")
    adm = _administradora_liberada(db, usuario, form)
    return _executar(db, usuario, adm, "CEP", bigdata.consultar_cep, valor, valor, "CEP não encontrado na BigData.")
