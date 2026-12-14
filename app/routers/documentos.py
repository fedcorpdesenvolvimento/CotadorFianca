from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile  # é o tipo que request.form() devolve

from ..database import get_db
from ..enums import Perfil, TipoDocumento
from ..models import Cotacao, Documento, Usuario
from ..protecao import ArquivoRecusado, conferir
from ..protecao.arquivos import JPEG, MIMES, PDF, PNG
from ..security import exigir_interno, exigir_operacao, pode_ver_cotacao, validar_csrf
from ..services import auditoria
from ..templating import flash, render

router = APIRouter()

MAX_UPLOAD = 10 * 1024 * 1024  # 10 MB
TIPOS_PERMITIDOS = {PDF, PNG, JPEG}


@router.get("/documentos")
def listar(request: Request, tipo: str = "", cpf: str = "", db: Session = Depends(get_db),
           usuario: Usuario = Depends(exigir_operacao)):
    q = db.query(Documento).join(Cotacao)
    if usuario.perfil == Perfil.CLIENTE:
        q = q.filter(Cotacao.administradora_id == usuario.administradora_id)
    if tipo in TipoDocumento.__members__:
        q = q.filter(Documento.tipo == TipoDocumento(tipo))
    doc = "".join(ch for ch in cpf if ch.isdigit())
    if len(doc) in (11, 14):  # documento completo: igualdade, que usa o índice
        q = q.filter(Cotacao.cpf == doc)
    elif doc:
        q = q.filter(Cotacao.cpf.contains(doc))
    docs = q.order_by(Documento.id.desc()).limit(200).all()
    return render(request, "documentos/lista.html", docs=docs, tipos=list(TipoDocumento),
                  filtros=dict(tipo=tipo, cpf=cpf))


@router.get("/documentos/{doc_id}/download")
def download(doc_id: int, request: Request, db: Session = Depends(get_db),
             usuario: Usuario = Depends(exigir_operacao)):
    doc = db.get(Documento, doc_id)
    if not doc or not pode_ver_cotacao(usuario, doc.cotacao.administradora_id):
        raise HTTPException(404, "Documento não encontrado.")
    auditoria.registrar(db, request, usuario, auditoria.BAIXAR, "Documento", doc.id,
                        f"cotação {doc.cotacao_id}; {doc.tipo.value}")
    return Response(doc.conteudo, media_type=doc.mime, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc.nome_arquivo)}"})


@router.post("/cotacoes/{cotacao_id}/documentos", dependencies=[Depends(validar_csrf)])
async def upload(cotacao_id: int, request: Request, db: Session = Depends(get_db),
                 usuario: Usuario = Depends(exigir_interno)):
    """Anexa proposta/apólice/outro documento recebido da seguradora."""
    c = db.get(Cotacao, cotacao_id)
    if not c:
        raise HTTPException(404, "Cotação não encontrada.")
    form = await request.form()
    arquivo = form.get("arquivo")
    tipo = str(form.get("tipo", "OUTRO"))
    if not isinstance(arquivo, UploadFile) or not arquivo.filename:
        flash(request, "Selecione um arquivo.", "erro")
        return RedirectResponse(f"/cotacoes/{c.id}", status_code=303)
    conteudo = await arquivo.read(MAX_UPLOAD + 1)
    try:  # tipo pelo conteúdo real, nunca pelo que o navegador informa (app/protecao/arquivos.py)
        real = conferir(arquivo.filename, conteudo, TIPOS_PERMITIDOS, MAX_UPLOAD)
    except ArquivoRecusado as exc:
        auditoria.registrar(db, request, usuario, auditoria.CRIAR, "Documento", None,
                            f"cotação {c.id}; arquivo recusado: {str(exc)[:200]}", resultado=auditoria.RECUSADO)
        flash(request, f"Arquivo não anexado. {exc}", "erro")
        return RedirectResponse(f"/cotacoes/{c.id}", status_code=303)
    doc = Documento(cotacao_id=c.id, tipo=TipoDocumento(tipo) if tipo in TipoDocumento.__members__ else TipoDocumento.OUTRO,
                    nome_arquivo=arquivo.filename[:200], mime=MIMES[real], conteudo=conteudo,
                    descricao=str(form.get("descricao", ""))[:300] or None, usuario_id=usuario.id)
    db.add(doc)
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.CRIAR, "Documento", doc.id,
                        f"cotação {c.id}; {doc.tipo.value}")
    flash(request, "Documento anexado.")
    return RedirectResponse(f"/cotacoes/{c.id}", status_code=303)
