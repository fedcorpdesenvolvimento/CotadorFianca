"""Sinistros: cadastro e acompanhamento, sempre ligados a uma apólice.

Qualquer usuário cadastra e consulta (CLIENTE só nas apólices da própria administradora);
a situação e o número do sinistro na seguradora são atualizados pela equipe interna.
"""

from __future__ import annotations

import logging
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..enums import Perfil
from ..models import Apolice, Cotacao, Sinistro, Usuario
from ..security import exigir_interno, exigir_operacao, pode_ver_cotacao, validar_csrf
from ..services import auditoria, sinistros_sso
from ..templating import flash, render
from ..validators import parse_moeda

router = APIRouter(prefix="/sinistros")
logger = logging.getLogger("fianca.sinistros")

TIPOS = [("ALUGUEL", "Falta de pagamento de aluguel e encargos"), ("DANOS", "Danos ao imóvel"),
         ("MULTA", "Multa por rescisão contratual"), ("PINTURA", "Pintura"), ("OUTRO", "Outro")]
SITUACOES = [("ABERTO", "Aberto"), ("EM_ANALISE", "Em análise na seguradora"), ("PAGO", "Indenizado"),
             ("NEGADO", "Negado"), ("ENCERRADO", "Encerrado sem indenização")]


def _apolices(db: Session, usuario: Usuario):
    q = db.query(Apolice).join(Cotacao)
    if usuario.perfil == Perfil.CLIENTE:
        q = q.filter(Cotacao.administradora_id == usuario.administradora_id)
    return q.order_by(Apolice.id.desc()).limit(500).all()


def _data(texto: str) -> date | None:
    try:
        return date.fromisoformat(texto)
    except (TypeError, ValueError):
        return None


@router.get("/entrar")
def entrar(request: Request, destino: str = sinistros_sso.DESTINO_PADRAO, db: Session = Depends(get_db),
           usuario: Usuario = Depends(exigir_operacao)):
    """Abre o Sistema de Sinistros FedCorp para o usuário logado, sem nova tela de login.

    O link é pedido de servidor a servidor a cada clique (vale 60 s e uma única vez) e nunca é guardado.
    """
    if not sinistros_sso.DESTINOS.match(destino):
        destino = sinistros_sso.DESTINO_PADRAO
    try:
        url = sinistros_sso.gerar_link(usuario.administradora, usuario, destino)
    except sinistros_sso.SsoErro as exc:
        if exc.tipo in (sinistros_sso.RECUSADO, sinistros_sso.INDISPONIVEL):
            logger.warning("SSO de sinistros falhou (%s, HTTP %s) para a administradora %s: %s", exc.tipo,
                           exc.status, usuario.administradora_id, exc.motivo or "sem motivo informado")
        auditoria.registrar(db, request, usuario, "SSO_SINISTROS", "Usuario", usuario.id,
                            f"falhou: {exc.tipo}" + (f" — {exc.motivo}" if exc.motivo else ""))
        status = 503 if exc.tipo == sinistros_sso.INDISPONIVEL else 403
        return render(request, "sinistros/entrada.html", status_code=status, tipo=exc.tipo, mensagem=str(exc),
                      motivo=exc.motivo,
                      login_url=sinistros_sso.url_login(), tentar=f"/sinistros/entrar?destino={quote(destino)}")
    auditoria.registrar(db, request, usuario, "SSO_SINISTROS", "Usuario", usuario.id, f"destino {destino}")
    return RedirectResponse(url, status_code=302)


@router.get("")
def listar(request: Request, situacao: str = "", db: Session = Depends(get_db),
           usuario: Usuario = Depends(exigir_operacao)):
    q = db.query(Sinistro).join(Apolice).join(Cotacao)
    if usuario.perfil == Perfil.CLIENTE:
        q = q.filter(Cotacao.administradora_id == usuario.administradora_id)
    if situacao in dict(SITUACOES):
        q = q.filter(Sinistro.situacao == situacao)
    return render(request, "sinistros/lista.html", itens=q.order_by(Sinistro.id.desc()).limit(300).all(),
                  situacoes=SITUACOES, tipos=dict(TIPOS), rotulos=dict(SITUACOES), filtros=dict(situacao=situacao))


@router.get("/novo")
def novo_form(request: Request, apolice_id: str = "", db: Session = Depends(get_db),
              usuario: Usuario = Depends(exigir_operacao)):
    return render(request, "sinistros/form.html", apolices=_apolices(db, usuario), tipos=TIPOS, erros={},
                  dados={"apolice_id": apolice_id, "data_ocorrencia": "", "tipo": "ALUGUEL"},
                  hoje=date.today().isoformat())


@router.post("/novo", dependencies=[Depends(validar_csrf)])
async def novo(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_operacao)):
    f = {k: str(v).strip() for k, v in (await request.form()).items() if k != "csrf_token"}
    erros: dict[str, str] = {}
    apolice = db.get(Apolice, int(f["apolice_id"])) if f.get("apolice_id", "").isdigit() else None
    if not apolice or not pode_ver_cotacao(usuario, apolice.cotacao.administradora_id):
        apolice, erros["apolice_id"] = None, "Selecione a apólice."
    ocorrencia = _data(f.get("data_ocorrencia", ""))
    if not ocorrencia or ocorrencia > date.today():
        erros["data_ocorrencia"] = "Informe a data da ocorrência (não pode ser futura)."
    if f.get("tipo") not in dict(TIPOS):
        erros["tipo"] = "Selecione o tipo."
    try:
        valor = parse_moeda(f.get("valor_reclamado"))
    except ValueError:
        valor, erros["valor_reclamado"] = None, "Valor inválido."
    if len(f.get("descricao", "")) < 10:
        erros["descricao"] = "Descreva o ocorrido (mínimo de 10 caracteres)."
    if erros:
        return render(request, "sinistros/form.html", status_code=422, apolices=_apolices(db, usuario), tipos=TIPOS,
                      erros=erros, dados=f, hoje=date.today().isoformat())
    item = Sinistro(apolice_id=apolice.id, usuario_id=usuario.id, tipo=f["tipo"], data_ocorrencia=ocorrencia,
                    valor_reclamado=valor, descricao=f["descricao"][:2000], situacao="ABERTO")
    db.add(item)
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.CRIAR, "Sinistro", item.id, f"apólice {apolice.id}; {item.tipo}")
    flash(request, f"Sinistro nº {item.id} cadastrado para a apólice {apolice.numero}.")
    return RedirectResponse("/sinistros", status_code=303)


@router.post("/{sinistro_id}/situacao", dependencies=[Depends(validar_csrf)])
async def situacao(sinistro_id: int, request: Request, db: Session = Depends(get_db),
                   usuario: Usuario = Depends(exigir_interno)):
    item = db.get(Sinistro, sinistro_id)
    if not item:
        raise HTTPException(404)
    f = {k: str(v).strip() for k, v in (await request.form()).items()}
    if f.get("situacao") not in dict(SITUACOES):
        flash(request, "Situação inválida.", "erro")
    else:
        item.situacao = f["situacao"]
        item.numero_seguradora = f.get("numero_seguradora", "")[:60] or item.numero_seguradora
        db.commit()
        auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "Sinistro", item.id, f"situação {item.situacao}")
        flash(request, f"Sinistro nº {item.id} atualizado.")
    return RedirectResponse("/sinistros", status_code=303)
