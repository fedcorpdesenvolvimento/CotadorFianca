"""Cadastros comerciais: gerentes, corretores, vínculos com administradoras, condições das
seguradoras e importação por planilha. Ver: interno. Alterar: só ADMIN."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from ..database import get_db
from ..enums import Seguradora
from ..models import (
    Administradora, AdministradoraCorretor, Corretor, GerenteComercial, SeguradoraComercial, Usuario,
)
from ..security import criptografar, exigir_admin, exigir_interno, pode_ver_cotacao, usuario_atual, validar_csrf
from ..services import auditoria, importacao
from ..services.comissoes import alertas_repasse, repasse_administradora
from ..templating import flash, render
from ..validators import cpf_cnpj_valido, email_valido, parse_pct, so_digitos

router = APIRouter(prefix="/cadastros")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _form(form) -> dict:
    return {k: str(v).strip() for k, v in form.items() if k != "csrf_token"}


def _pct(f: dict, erros: dict, campo: str = "comissao_pct"):
    try:
        return parse_pct(f.get(campo))
    except ValueError:
        erros[campo] = "Informe um percentual de 0 a 100."
        return None


# =============== GERENTES COMERCIAIS ===============

@router.get("/gerentes")
def ger_lista(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_interno)):
    itens = db.query(GerenteComercial).order_by(GerenteComercial.nome).all()
    carteira = {g.id: db.query(Administradora).filter_by(gerente_id=g.id).count() for g in itens}
    return render(request, "cadastros/gerentes.html", itens=itens, carteira=carteira)


@router.get("/gerentes/{item_id}")
@router.get("/gerentes/novo")
def ger_form(request: Request, item_id: int | None = None, db: Session = Depends(get_db),
             usuario: Usuario = Depends(exigir_admin)):
    item = db.get(GerenteComercial, item_id) if item_id else None
    if item_id and not item:
        raise HTTPException(404)
    dados = ({"nome": item.nome, "email": item.email, "telefone": item.telefone, "ativo": item.ativo,
              "comissao_pct": item.comissao_pct} if item else {"ativo": True, "comissao_pct": "0,00"})
    return render(request, "cadastros/gerente_form.html", item=item, dados=dados, erros={})


@router.post("/gerentes/{item_id}", dependencies=[Depends(validar_csrf)])
@router.post("/gerentes/novo", dependencies=[Depends(validar_csrf)])
async def ger_salvar(request: Request, item_id: int | None = None, db: Session = Depends(get_db),
                     usuario: Usuario = Depends(exigir_admin)):
    form = await request.form()
    f = _form(form)
    f["ativo"] = "ativo" in form
    item = db.get(GerenteComercial, item_id) if item_id else GerenteComercial()
    if item_id and not item:
        raise HTTPException(404)
    erros = {}
    if len(f.get("nome", "")) < 3:
        erros["nome"] = "Informe o nome."
    if f.get("email") and not email_valido(f["email"]):
        erros["email"] = "E-mail inválido."
    comissao = _pct(f, erros)
    if erros:
        return render(request, "cadastros/gerente_form.html", status_code=422, item=item if item_id else None,
                      dados=f, erros=erros)
    item.comissao_pct = comissao
    item.nome, item.email = f["nome"], (f.get("email") or "").lower() or None
    item.telefone, item.ativo = so_digitos(f.get("telefone")) or None, f["ativo"]
    db.add(item)
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR if item_id else auditoria.CRIAR,
                        "GerenteComercial", item.id)
    flash(request, "Gerente comercial salvo.")
    return RedirectResponse("/cadastros/gerentes", status_code=303)


# =============== CORRETORES ===============

@router.get("/corretores")
def crt_lista(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_interno)):
    return render(request, "cadastros/corretores_lista.html", itens=db.query(Corretor).order_by(Corretor.nome).all())


@router.get("/corretores/importar")
def crt_importar_form(request: Request, usuario: Usuario = Depends(exigir_admin)):
    return render(request, "cadastros/importar.html", tipo="corretores", titulo="Importar corretores",
                  colunas=importacao.COLUNAS_CORRETOR, obrigatorias=["nome", "documento"], resultado=None)


@router.get("/corretores/modelo.xlsx")
def crt_modelo(usuario: Usuario = Depends(exigir_admin)):
    return Response(importacao.modelo_xlsx(importacao.COLUNAS_CORRETOR, importacao.EXEMPLO_CORRETOR), media_type=XLSX,
                    headers={"Content-Disposition": 'attachment; filename="modelo_corretores.xlsx"'})


@router.get("/corretores/{item_id}")
@router.get("/corretores/novo")
def crt_form(request: Request, item_id: int | None = None, db: Session = Depends(get_db),
             usuario: Usuario = Depends(exigir_admin)):
    item = db.get(Corretor, item_id) if item_id else None
    if item_id and not item:
        raise HTTPException(404)
    dados = ({c.name: getattr(item, c.name) for c in Corretor.__table__.columns} if item
             else {"ativo": True, "comissao_pct": "0,00"})
    return render(request, "cadastros/corretor_form.html", item=item, dados=dados, erros={})


@router.post("/corretores/importar", dependencies=[Depends(validar_csrf)])
async def crt_importar(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_admin)):
    return await _importar(request, db, usuario, "corretores", "Importar corretores", importacao.COLUNAS_CORRETOR,
                           ["nome", "documento"], importacao.importar_corretores, "Corretor")


@router.post("/corretores/{item_id}", dependencies=[Depends(validar_csrf)])
@router.post("/corretores/novo", dependencies=[Depends(validar_csrf)])
async def crt_salvar(request: Request, item_id: int | None = None, db: Session = Depends(get_db),
                     usuario: Usuario = Depends(exigir_admin)):
    form = await request.form()
    f = _form(form)
    f["ativo"] = "ativo" in form
    item = db.get(Corretor, item_id) if item_id else Corretor()
    if item_id and not item:
        raise HTTPException(404)
    erros = {}
    if len(f.get("nome", "")) < 3:
        erros["nome"] = "Informe o nome ou a razão social."
    if not cpf_cnpj_valido(f.get("documento", "")):
        erros["documento"] = "CPF ou CNPJ inválido."
    if f.get("email") and not email_valido(f["email"]):
        erros["email"] = "E-mail inválido."
    comissao = _pct(f, erros)
    if erros:
        return render(request, "cadastros/corretor_form.html", status_code=422, item=item if item_id else None,
                      dados=f, erros=erros)
    item.nome, item.documento = f["nome"], so_digitos(f["documento"])
    item.codigo_susep, item.email = f.get("codigo_susep") or None, (f.get("email") or "").lower() or None
    item.telefone, item.comissao_pct, item.ativo = so_digitos(f.get("telefone")) or None, comissao, f["ativo"]
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        flash(request, "Já existe corretor com este CPF/CNPJ.", "erro")
        return RedirectResponse(request.url.path, status_code=303)
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR if item_id else auditoria.CRIAR, "Corretor", item.id,
                        f"comissão {item.comissao_pct}%")
    flash(request, "Corretor salvo.")
    return RedirectResponse("/cadastros/corretores", status_code=303)


# =============== IMPORTAÇÃO POR PLANILHA ===============

async def _importar(request: Request, db: Session, usuario: Usuario, tipo: str, titulo: str, colunas: list[str],
                    obrigatorias: list[str], funcao, entidade: str):
    arquivo = (await request.form()).get("arquivo")
    resultado, erro = None, None
    if not isinstance(arquivo, UploadFile) or not arquivo.filename:
        erro = "Selecione a planilha (.xlsx ou .csv)."
    else:
        try:
            resultado = funcao(db, importacao.ler_planilha(arquivo.filename, await arquivo.read()))
        except importacao.PlanilhaInvalida as exc:
            db.rollback()
            erro = str(exc)
    if resultado:
        auditoria.registrar(db, request, usuario, auditoria.CRIAR, entidade, None,
                            f"importação por planilha: {resultado['criados']} criados, "
                            f"{resultado['atualizados']} atualizados, {len(resultado['erros'])} com erro")
    return render(request, "cadastros/importar.html", status_code=200 if resultado else 422, tipo=tipo, titulo=titulo,
                  colunas=colunas, obrigatorias=obrigatorias, resultado=resultado, erro=erro)


@router.get("/administradoras/importar")
def adm_importar_form(request: Request, usuario: Usuario = Depends(exigir_admin)):
    return render(request, "cadastros/importar.html", tipo="administradoras", titulo="Importar administradoras",
                  colunas=importacao.COLUNAS_ADMINISTRADORA, obrigatorias=["razao_social", "cnpj"], resultado=None)


@router.get("/administradoras/modelo.xlsx")
def adm_modelo(usuario: Usuario = Depends(exigir_admin)):
    return Response(importacao.modelo_xlsx(importacao.COLUNAS_ADMINISTRADORA, importacao.EXEMPLO_ADMINISTRADORA),
                    media_type=XLSX,
                    headers={"Content-Disposition": 'attachment; filename="modelo_administradoras.xlsx"'})


@router.post("/administradoras/importar", dependencies=[Depends(validar_csrf)])
async def adm_importar(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_admin)):
    return await _importar(request, db, usuario, "administradoras", "Importar administradoras",
                           importacao.COLUNAS_ADMINISTRADORA, ["razao_social", "cnpj"],
                           importacao.importar_administradoras, "Administradora")


# =============== LOGO DA ADMINISTRADORA ===============

LOGO_MAX = 500 * 1024
# Só imagens de mapa de bits, reconhecidas pelos primeiros bytes (SVG fica de fora: pode carregar script).
LOGO_ASSINATURAS = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}


@router.get("/administradoras/{adm_id}/logo")
def adm_logo(adm_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    adm = db.get(Administradora, adm_id)
    if not adm or not adm.logo_mime or not pode_ver_cotacao(usuario, adm.id):
        raise HTTPException(404)
    return Response(adm.logo, media_type=adm.logo_mime)


@router.post("/administradoras/{adm_id}/logo", dependencies=[Depends(validar_csrf)])
async def adm_logo_salvar(adm_id: int, request: Request, db: Session = Depends(get_db),
                          usuario: Usuario = Depends(exigir_admin)):
    adm = db.get(Administradora, adm_id)
    if not adm:
        raise HTTPException(404)
    destino = RedirectResponse(f"/cadastros/administradoras/{adm_id}", status_code=303)
    arquivo = (await request.form()).get("arquivo")
    conteudo = await arquivo.read() if isinstance(arquivo, UploadFile) and arquivo.filename else b""
    mime = next((m for assinatura, m in LOGO_ASSINATURAS.items() if conteudo.startswith(assinatura)), None)
    if not conteudo:
        flash(request, "Selecione a imagem do logo.", "erro")
    elif mime is None or len(conteudo) > LOGO_MAX:
        flash(request, "Logo inválido: envie uma imagem PNG ou JPEG de até 500 KB.", "erro")
    else:
        adm.logo, adm.logo_mime = conteudo, mime
        db.commit()
        auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "Administradora", adm_id, "logo enviado")
        flash(request, "Logo da administradora salvo. Ele aparece no menu dos usuários dela.")
    return destino


@router.post("/administradoras/{adm_id}/logo/remover", dependencies=[Depends(validar_csrf)])
def adm_logo_remover(adm_id: int, request: Request, db: Session = Depends(get_db),
                     usuario: Usuario = Depends(exigir_admin)):
    adm = db.get(Administradora, adm_id)
    if not adm:
        raise HTTPException(404)
    adm.logo, adm.logo_mime = None, None
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.EXCLUIR, "Administradora", adm_id, "logo removido")
    flash(request, "Logo removido.")
    return RedirectResponse(f"/cadastros/administradoras/{adm_id}", status_code=303)


# =============== CHAVE DE INTEGRAÇÃO COM O SISTEMA DE SINISTROS ===============

@router.post("/administradoras/{adm_id}/sinistros-chave", dependencies=[Depends(validar_csrf)])
async def adm_sinistros_chave(adm_id: int, request: Request, db: Session = Depends(get_db),
                              usuario: Usuario = Depends(exigir_admin)):
    adm = db.get(Administradora, adm_id)
    if not adm:
        raise HTTPException(404)
    destino = RedirectResponse(f"/cadastros/administradoras/{adm_id}", status_code=303)
    f = _form(await request.form())
    if "remover" in f:
        adm.sinistros_chave_enc = None
        db.commit()
        auditoria.registrar(db, request, usuario, auditoria.EXCLUIR, "Administradora", adm_id,
                            "chave do sistema de sinistros removida")
        flash(request, "Chave removida: a entrada automática no sistema de sinistros foi desligada.")
        return destino
    chave = f.get("chave", "")
    if not chave.startswith("fcs_") or len(chave) < 20:
        flash(request, "Chave inválida: cole a chave completa gerada no sistema de sinistros (começa com fcs_).", "erro")
        return destino
    adm.sinistros_chave_enc = criptografar(chave)
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "Administradora", adm_id,
                        "chave do sistema de sinistros gravada")
    flash(request, "Chave gravada. Os usuários desta administradora passam a entrar no sistema de sinistros sem novo login.")
    return destino


# =============== CORRETORES DA ADMINISTRADORA ===============

@router.post("/administradoras/{adm_id}/corretores", dependencies=[Depends(validar_csrf)])
async def adm_corretor_salvar(adm_id: int, request: Request, db: Session = Depends(get_db),
                              usuario: Usuario = Depends(exigir_admin)):
    adm = db.get(Administradora, adm_id)
    if not adm:
        raise HTTPException(404)
    f = _form(await request.form())
    destino = RedirectResponse(f"/cadastros/administradoras/{adm_id}", status_code=303)
    corretor = db.get(Corretor, int(f["corretor_id"])) if f.get("corretor_id", "").isdigit() else None
    erros: dict = {}
    comissao = _pct(f, erros)
    if not corretor or erros:
        flash(request, "Selecione o corretor e informe um percentual de 0 a 100.", "erro")
        return destino
    vinculo = (db.query(AdministradoraCorretor).filter_by(administradora_id=adm_id, corretor_id=corretor.id).first()
               or AdministradoraCorretor(administradora_id=adm_id, corretor_id=corretor.id))
    vinculo.comissao_pct = comissao
    db.add(vinculo)
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "Administradora", adm_id,
                        f"corretor {corretor.id} vinculado com {comissao}%")
    db.refresh(adm)
    alertas = alertas_repasse(db, repasse_administradora(adm))
    flash(request, f"Corretor {corretor.nome} vinculado com {str(comissao).replace('.', ',')}%."
          + (" ATENÇÃO: " + " ".join(alertas) if alertas else ""), "erro" if alertas else "ok")
    return destino


@router.post("/administradoras/{adm_id}/corretores/{vinculo_id}/remover", dependencies=[Depends(validar_csrf)])
def adm_corretor_remover(adm_id: int, vinculo_id: int, request: Request, db: Session = Depends(get_db),
                         usuario: Usuario = Depends(exigir_admin)):
    vinculo = db.get(AdministradoraCorretor, vinculo_id)
    if not vinculo or vinculo.administradora_id != adm_id:
        raise HTTPException(404)
    corretor_id = vinculo.corretor_id
    db.delete(vinculo)
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.EXCLUIR, "Administradora", adm_id,
                        f"corretor {corretor_id} desvinculado")
    flash(request, "Corretor desvinculado da administradora.")
    return RedirectResponse(f"/cadastros/administradoras/{adm_id}", status_code=303)


# =============== CONDIÇÕES COMERCIAIS DA SEGURADORA ===============

@router.post("/seguradoras/{codigo}/comercial", dependencies=[Depends(validar_csrf)])
async def seg_comercial(codigo: str, request: Request, db: Session = Depends(get_db),
                        usuario: Usuario = Depends(exigir_admin)):
    try:
        seguradora = Seguradora(codigo.upper())
    except ValueError:
        raise HTTPException(404) from None
    f = _form(await request.form())
    erros: dict = {}
    comissao, desconto = _pct(f, erros), _pct(f, erros, "desconto_pct")
    destino = RedirectResponse(f"/cadastros/seguradoras/{seguradora.value}", status_code=303)
    if erros:
        flash(request, "Comissão e desconto devem ser percentuais de 0 a 100.", "erro")
        return destino
    item = (db.query(SeguradoraComercial).filter_by(seguradora=seguradora).first()
            or SeguradoraComercial(seguradora=seguradora))
    item.comissao_pct, item.desconto_pct = comissao, desconto
    db.add(item)
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "SeguradoraComercial", item.id,
                        f"{seguradora.value}: comissão {comissao}%, desconto {desconto}%")
    flash(request, f"Condições comerciais da {seguradora.rotulo} salvas.")
    return destino
