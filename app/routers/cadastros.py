"""Cadastros: administradoras, corretoras (+ credenciais das seguradoras) e usuários."""

from __future__ import annotations

import json
import hashlib
import secrets
from datetime import timezone

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..enums import UFS, Ambiente, Perfil, Seguradora
from ..models import (
    Administradora, Corretor, Corretora, CredencialSeguradora, GerenteComercial, SeguradoraAmbiente,
    SeguradoraComercial, Usuario, agora,
)
from ..security import (
    criptografar, criptografar_json, descriptografar, descriptografar_json, exigir_admin, exigir_gestao_usuarios, exigir_interno, marca_da_sessao, hash_senha, problema_na_senha, validar_csrf,
)
from ..seguradoras.dominios import problema_na_url_da_seguradora
from ..seguradoras.eventos import Cronometro, mascarar
from ..seguradoras.junto.mcp import JuntoMcpError
from ..seguradoras.pottencial.cliente import PottencialErro
from ..seguradoras.too.cliente.exceptions import TooSegurosError
from ..seguradoras.pottencial import PottencialAdapter
from ..seguradoras.too import TooAdapter
from ..seguradoras.too.adapter import TooErro
from ..seguradoras.too import formulario as form_too
from ..services import acesso, auditoria, bloqueios, junto_conector
from ..services.comissoes import alertas_repasse, comerciais, repasse_administradora
from ..services.junto_conector import CHAVES_INTERNAS
from ..services.conexoes import (
    TIMEOUT_PADRAO, TOKEN_SKEW_PADRAO, montar_conexao, obter_ambiente, situacao_integracao,
)
from ..templating import flash, render
from ..validators import cnpj_valido, email_valido, parse_pct, so_digitos

router = APIRouter(prefix="/cadastros")


def _form_dict(form) -> dict:
    return {k: str(v).strip() for k, v in form.items() if k != "csrf_token"}


# =============== ADMINISTRADORAS ===============

def _ctx_adm(db: Session, item: Administradora | None) -> dict:
    """Listas e alertas da tela de administradora (gerentes, corretores e repasse de comissão)."""
    repasse = repasse_administradora(item) if item is not None and item.id else None
    return dict(
        ufs=UFS,
        corretoras=db.query(Corretora).filter_by(ativa=True).order_by(Corretora.razao_social).all(),
        gerentes=db.query(GerenteComercial).filter_by(ativo=True).order_by(GerenteComercial.nome).all(),
        corretores_ativos=db.query(Corretor).filter_by(ativo=True).order_by(Corretor.nome).all(),
        repasse=repasse, alertas=alertas_repasse(db, repasse) if repasse else [],
    )


@router.get("/administradoras")
def adm_lista(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_interno)):
    itens = db.query(Administradora).order_by(Administradora.razao_social).all()
    return render(request, "cadastros/administradoras.html", itens=itens)


@router.get("/administradoras/{item_id}")
@router.get("/administradoras/nova")
def adm_form(request: Request, item_id: int | None = None, db: Session = Depends(get_db),
             usuario: Usuario = Depends(exigir_admin)):
    item = db.get(Administradora, item_id) if item_id else None
    if item_id and not item:
        raise HTTPException(404)
    dados = ({c.name: getattr(item, c.name) for c in Administradora.__table__.columns
              if c.name not in ("logo", "sinistros_chave_enc")}
             if item else {"ativa": True, "pdf_logo_fedcorp": True, "pdf_logo_administradora": True})
    return render(request, "cadastros/administradora_form.html", item=item, dados=dados, erros={},
                  **_ctx_adm(db, item))


@router.post("/administradoras/{item_id}", dependencies=[Depends(validar_csrf)])
@router.post("/administradoras/nova", dependencies=[Depends(validar_csrf)])
async def adm_salvar(request: Request, item_id: int | None = None, db: Session = Depends(get_db),
                     usuario: Usuario = Depends(exigir_admin)):
    form = await request.form()
    f = _form_dict(form)
    f["ativa"] = "ativa" in form
    f["consulta_automatica"] = "consulta_automatica" in form
    f["pdf_logo_fedcorp"] = "pdf_logo_fedcorp" in form
    f["pdf_logo_administradora"] = "pdf_logo_administradora" in form
    erros = {}
    if len(f.get("razao_social", "")) < 3:
        erros["razao_social"] = "Informe a razão social."
    if not cnpj_valido(f.get("cnpj", "")):
        erros["cnpj"] = "CNPJ inválido."
    if f.get("email") and not email_valido(f["email"]):
        erros["email"] = "E-mail inválido."
    try:
        comissao = parse_pct(f.get("comissao_pct"))
    except ValueError:
        comissao, erros["comissao_pct"] = None, "Informe um percentual de 0 a 100."
    gerente = db.get(GerenteComercial, int(f["gerente_id"])) if f.get("gerente_id", "").isdigit() else None
    # Toda administradora tem um gerente comercial (exigido assim que houver gerente cadastrado).
    if gerente is None and db.query(GerenteComercial).filter_by(ativo=True).count():
        erros["gerente_id"] = "Selecione o gerente comercial."
    item = db.get(Administradora, item_id) if item_id else Administradora()
    if erros:
        return render(request, "cadastros/administradora_form.html", status_code=422, item=item if item_id else None,
                      dados=f, erros=erros, **_ctx_adm(db, item if item_id else None))
    for campo in ("razao_social", "nome_fantasia", "creci", "email", "logradouro", "numero",
                  "complemento", "bairro", "cidade"):
        setattr(item, campo, f.get(campo) or None)
    item.cnpj = so_digitos(f["cnpj"])
    item.telefone = so_digitos(f.get("telefone")) or None
    item.cep = so_digitos(f.get("cep")) or None
    item.uf = f.get("uf") if f.get("uf") in UFS else None
    item.corretora_padrao_id = int(f["corretora_padrao_id"]) if f.get("corretora_padrao_id", "").isdigit() else None
    item.ativa = f["ativa"]
    item.consulta_automatica = f["consulta_automatica"]
    item.pdf_logo_fedcorp = f["pdf_logo_fedcorp"]
    item.pdf_logo_administradora = f["pdf_logo_administradora"]
    item.comissao_pct = comissao
    item.gerente_id = gerente.id if gerente else None
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        flash(request, "Já existe administradora com este CNPJ.", "erro")
        return RedirectResponse(request.url.path, status_code=303)
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR if item_id else auditoria.CRIAR,
                        "Administradora", item.id,
                        f"consulta automática {'liberada' if item.consulta_automatica else 'bloqueada'}; "
                        f"comissão {item.comissao_pct}%; gerente {item.gerente_id}; logos no PDF: "
                        f"Fedcorp {'sim' if item.pdf_logo_fedcorp else 'não'}, "
                        f"administradora {'sim' if item.pdf_logo_administradora else 'não'}")
    alertas = alertas_repasse(db, repasse_administradora(item))
    if alertas:  # alerta, não bloqueia
        flash(request, "Administradora salva. ATENÇÃO: " + " ".join(alertas), "erro")
        return RedirectResponse(f"/cadastros/administradoras/{item.id}", status_code=303)
    flash(request, "Administradora salva.")
    return RedirectResponse("/cadastros/administradoras", status_code=303)


# =============== CORRETORAS ===============

@router.get("/corretoras")
def cor_lista(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_interno)):
    itens = db.query(Corretora).order_by(Corretora.razao_social).all()
    return render(request, "cadastros/corretoras.html", itens=itens)


@router.get("/corretoras/{item_id}")
@router.get("/corretoras/nova")
def cor_form(request: Request, item_id: int | None = None, db: Session = Depends(get_db),
             usuario: Usuario = Depends(exigir_admin)):
    item = db.get(Corretora, item_id) if item_id else None
    if item_id and not item:
        raise HTTPException(404)
    dados = {c.name: getattr(item, c.name) for c in Corretora.__table__.columns} if item else {"ativa": True}
    return render(request, "cadastros/corretora_form.html", item=item, dados=dados, erros={},
                  seguradoras=list(Seguradora), ambientes=list(Ambiente), **_ctx_conexoes(item))


def _ctx_conexoes(item: Corretora | None) -> dict:
    """Campos e resumo das opções da Too nas conexões (sem segredo: só o que foi escolhido)."""
    resumo = {cr.id: form_too.resumo_conexao(descriptografar_json(cr.extras_enc))
              for cr in (item.credenciais if item else []) if cr.seguradora == Seguradora.TOO}
    return {"too_cx": form_too, "too_resumo": resumo}


@router.post("/corretoras/{item_id}", dependencies=[Depends(validar_csrf)])
@router.post("/corretoras/nova", dependencies=[Depends(validar_csrf)])
async def cor_salvar(request: Request, item_id: int | None = None, db: Session = Depends(get_db),
                     usuario: Usuario = Depends(exigir_admin)):
    form = await request.form()
    f = _form_dict(form)
    f["ativa"] = "ativa" in form
    erros = {}
    if len(f.get("razao_social", "")) < 3:
        erros["razao_social"] = "Informe a razão social."
    if not cnpj_valido(f.get("cnpj", "")):
        erros["cnpj"] = "CNPJ inválido."
    if f.get("email") and not email_valido(f["email"]):
        erros["email"] = "E-mail inválido."
    item = db.get(Corretora, item_id) if item_id else Corretora()
    if erros:
        return render(request, "cadastros/corretora_form.html", status_code=422, item=item if item_id else None,
                      dados=f, erros=erros, seguradoras=list(Seguradora), ambientes=list(Ambiente),
                      **_ctx_conexoes(item if item_id else None))
    item.razao_social = f["razao_social"]
    item.nome_fantasia = f.get("nome_fantasia") or None
    item.cnpj = so_digitos(f["cnpj"])
    item.codigo_susep = f.get("codigo_susep") or None
    item.email = f.get("email") or None
    item.telefone = so_digitos(f.get("telefone")) or None
    item.ativa = f["ativa"]
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        flash(request, "Já existe corretora com este CNPJ.", "erro")
        return RedirectResponse(request.url.path, status_code=303)
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR if item_id else auditoria.CRIAR, "Corretora", item.id)
    flash(request, "Corretora salva. Cadastre abaixo as conexões com as seguradoras.")
    return RedirectResponse(f"/cadastros/corretoras/{item.id}", status_code=303)


# ---- credenciais (somente ADMIN) ----

def _impressao(valor) -> str:
    """Impressão digital curta de um valor secreto: compara antes/depois sem guardar o valor."""
    return hashlib.sha256(json.dumps(valor, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _segredo(cifrado: str) -> str:
    try:
        return descriptografar(cifrado)
    except Exception:  # noqa: BLE001 — chave trocada: compara pelo texto cifrado
        return cifrado


def _retrato_conexao(cred: CredencialSeguradora) -> dict:
    """Estado da conexão para comparar antes/depois. Segredos e extras viram só impressões digitais."""
    extras = descriptografar_json(cred.extras_enc) if cred.extras_enc else {}
    return {
        "base_url": cred.base_url, "client_id": cred.client_id, "codigo_corretor": cred.codigo_corretor,
        "ativa": cred.ativa,
        "client_secret": _impressao(_segredo(cred.client_secret_enc)) if cred.client_secret_enc else None,
        **{f"extras.{k}": _impressao(v) for k, v in extras.items()},
    }


def _falha_para_tela(exc: Exception) -> str:
    """Texto da falha de integração para a tela, sem repetir o que a seguradora respondeu.

    Com status HTTP, mostra só o status (o corpo pode trazer dado pessoal ou detalhe interno). Sem status é
    erro nosso (configuração, rede, validação) e a mensagem, escrita pelo portal, ajuda a corrigir.
    """
    status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    if isinstance(status, int):
        return f"a seguradora respondeu HTTP {status}."
    if isinstance(exc, (JuntoMcpError, PottencialErro, TooSegurosError, TooErro)):
        return str(exc)[:300]
    return f"erro inesperado ({type(exc).__name__})."


def _campos_alterados(antes: dict, depois: dict) -> list[str]:
    """Nomes dos campos que mudaram (nunca os valores)."""
    return [k for k in sorted(set(antes) | set(depois)) if antes.get(k) != depois.get(k)]


@router.post("/corretoras/{corretora_id}/credenciais", dependencies=[Depends(validar_csrf)])
async def cred_salvar(corretora_id: int, request: Request, db: Session = Depends(get_db),
                      usuario: Usuario = Depends(exigir_admin)):
    corretora = db.get(Corretora, corretora_id)
    if not corretora:
        raise HTTPException(404)
    f = _form_dict(await request.form())
    try:
        seguradora, ambiente = Seguradora(f["seguradora"]), Ambiente(f["ambiente"])
    except (KeyError, ValueError):
        flash(request, "Seguradora/ambiente inválidos.", "erro")
        return RedirectResponse(f"/cadastros/corretoras/{corretora_id}", status_code=303)
    extras = None
    if f.get("extras"):
        try:
            extras = json.loads(f["extras"])
        except json.JSONDecodeError:
            flash(request, "Campo 'extras' precisa ser JSON válido.", "erro")
            return RedirectResponse(f"/cadastros/corretoras/{corretora_id}", status_code=303)

    cred = (db.query(CredencialSeguradora)
            .filter_by(corretora_id=corretora_id, seguradora=seguradora, ambiente=ambiente).first()
            or CredencialSeguradora(corretora_id=corretora_id, seguradora=seguradora, ambiente=ambiente))
    nova = cred.id is None
    antes = _retrato_conexao(cred)
    problema = problema_na_url_da_seguradora(seguradora, f["base_url"]) if f.get("base_url") else None
    if problema:
        flash(request, f"Base URL recusada. {problema}", "erro")
        return RedirectResponse(f"/cadastros/corretoras/{corretora_id}", status_code=303)
    cred.base_url = f.get("base_url") or None
    cred.client_id = f.get("client_id") or None
    cred.codigo_corretor = f.get("codigo_corretor") or None
    # Campos secretos: vazio = mantém o valor atual
    if f.get("client_secret"):
        cred.client_secret_enc = criptografar(f["client_secret"])
    if extras is not None:
        # Mantém os tokens do conector (gravados pelo sistema) ao editar os extras pela tela.
        atuais = descriptografar_json(cred.extras_enc)
        extras = {k: v for k, v in extras.items() if k not in CHAVES_INTERNAS}
        extras.update({k: atuais[k] for k in CHAVES_INTERNAS if k in atuais})
        cred.extras_enc = criptografar_json(extras)
    if seguradora == Seguradora.TOO:
        # Opções próprias da Too (X-Tenant e as divergências da documentação), por cima dos Extras.
        too_extras, erro = form_too.ler_conexao(f, descriptografar_json(cred.extras_enc))
        if erro:
            db.rollback()
            flash(request, erro, "erro")
            return RedirectResponse(f"/cadastros/corretoras/{corretora_id}", status_code=303)
        cred.extras_enc = criptografar_json(too_extras) if too_extras else None
    cred.ativa = f.get("ativa", "on") == "on"
    db.add(cred)
    db.commit()
    campos = _campos_alterados(antes, _retrato_conexao(cred))
    if f.get("client_secret") and "client_secret" not in campos:
        campos.append("client_secret (mesmo valor informado de novo)")
    detalhe = f"{seguradora.value} {ambiente.value}; corretora {corretora_id}"
    if antes["client_id"] != cred.client_id:
        detalhe += f"; client_id {mascarar(antes['client_id'])} -> {mascarar(cred.client_id)}"
    auditoria.registrar(db, request, usuario, auditoria.CRIAR if nova else auditoria.ALTERAR, "CredencialSeguradora",
                        cred.id, detalhe, resultado=auditoria.OK, campos=campos or ["nenhum campo mudou"])
    flash(request, f"Conexão {seguradora.rotulo} ({ambiente.value.lower()}) salva.")
    return RedirectResponse(f"/cadastros/corretoras/{corretora_id}", status_code=303)


# ---- editar UMA conexão (somente ADMIN) ----

MASCARA = "••••••"
# Extras com estes trechos no nome são tratados como segredo: aparecem mascarados e, sem mudança, são mantidos.
_PARTES_SECRETAS = ("secret", "senha", "password", "token", "key", "chave")
# Extras da Too com campo próprio na tela (não aparecem no JSON livre).
_CHAVES_TOO = {"x_tenant", "espera_analise_segundos", *(chave for chave, _, _ in form_too.OPCOES_CONEXAO)}


def _extra_secreto(chave: str) -> bool:
    return any(parte in chave.lower() for parte in _PARTES_SECRETAS)


def _extras_para_tela(cred: CredencialSeguradora) -> str:
    """Extras livres da conexão em JSON, com os valores secretos mascarados (o segredo nunca volta à tela)."""
    extras = descriptografar_json(cred.extras_enc) if cred.extras_enc else {}
    livres = {k: (MASCARA if _extra_secreto(k) and v not in (None, "") else v) for k, v in extras.items()
              if k not in CHAVES_INTERNAS and not (cred.seguradora == Seguradora.TOO and k in _CHAVES_TOO)}
    return json.dumps(livres, ensure_ascii=False, indent=2) if livres else ""


def _tela_conexao(request: Request, cred: CredencialSeguradora, dados: dict, erro: str | None = None,
                  status: int = 200):
    extras = descriptografar_json(cred.extras_enc) if cred.extras_enc else {}
    return render(request, "cadastros/conexao_form.html", status_code=status, cred=cred, dados=dados, erro=erro,
                  ambientes=list(Ambiente), too_cx=form_too,
                  too_atual={k: extras.get(k) for k in _CHAVES_TOO} if cred.seguradora == Seguradora.TOO else {})


@router.get("/credenciais/{cred_id}/editar")
def cred_editar_form(cred_id: int, request: Request, db: Session = Depends(get_db),
                     usuario: Usuario = Depends(exigir_admin)):
    cred = db.get(CredencialSeguradora, cred_id)
    if not cred:
        raise HTTPException(404)
    dados = {"ambiente": cred.ambiente.value, "base_url": cred.base_url or "", "client_id": cred.client_id or "",
             "codigo_corretor": cred.codigo_corretor or "", "extras": _extras_para_tela(cred), "ativa": cred.ativa}
    return _tela_conexao(request, cred, dados)


@router.post("/credenciais/{cred_id}/editar", dependencies=[Depends(validar_csrf)])
async def cred_editar(cred_id: int, request: Request, db: Session = Depends(get_db),
                      usuario: Usuario = Depends(exigir_admin)):
    cred = db.get(CredencialSeguradora, cred_id)
    if not cred:
        raise HTTPException(404)
    form = await request.form()
    f = _form_dict(form)
    dados = {**f, "ativa": "ativa" in form}

    try:
        ambiente = Ambiente(f.get("ambiente", ""))
    except ValueError:
        return _tela_conexao(request, cred, dados, "Ambiente inválido.", 422)
    if ambiente != cred.ambiente and (db.query(CredencialSeguradora)
                                      .filter_by(corretora_id=cred.corretora_id, seguradora=cred.seguradora,
                                                 ambiente=ambiente).first()):
        return _tela_conexao(request, cred, dados, f"Esta corretora já tem uma conexão {cred.seguradora.rotulo} "
                             f"em {ambiente.rotulo.lower()}. Edite aquela ou remova-a antes.", 422)
    base_url = f.get("base_url") or None
    if base_url and not base_url.startswith("https://"):
        return _tela_conexao(request, cred, dados, "A base URL deve começar com https://.", 422)
    problema = problema_na_url_da_seguradora(cred.seguradora, base_url) if base_url else None
    if problema:
        return _tela_conexao(request, cred, dados, f"Base URL recusada. {problema}", 422)

    atuais = descriptografar_json(cred.extras_enc) if cred.extras_enc else {}
    try:
        livres = json.loads(f["extras"]) if f.get("extras") else {}
    except json.JSONDecodeError:
        return _tela_conexao(request, cred, dados, "Extras: o texto precisa ser um JSON válido.", 422)
    if not isinstance(livres, dict):
        return _tela_conexao(request, cred, dados, "Extras: informe um objeto JSON, entre chaves { }.", 422)
    # Valor mascarado = segredo mantido; chaves internas (tokens do conector) e as da Too com campo próprio ficam.
    novos = {}
    for k, v in livres.items():
        if k in CHAVES_INTERNAS:
            continue
        if v == MASCARA:
            if k not in atuais:
                return _tela_conexao(request, cred, dados, f"Extras: informe o valor de \"{k}\".", 422)
            v = atuais[k]
        novos[k] = v
    novos.update({k: atuais[k] for k in CHAVES_INTERNAS if k in atuais})
    if cred.seguradora == Seguradora.TOO:
        novos.update({k: atuais[k] for k in _CHAVES_TOO if k in atuais})
        novos, erro = form_too.ler_conexao(f, novos)
        if erro:
            return _tela_conexao(request, cred, dados, erro, 422)

    antes, ambiente_antes = _retrato_conexao(cred), cred.ambiente
    cred.ambiente = ambiente
    cred.base_url = base_url
    cred.client_id = f.get("client_id") or None
    cred.codigo_corretor = f.get("codigo_corretor") or None
    if f.get("client_secret"):  # vazio = mantém o segredo atual
        cred.client_secret_enc = criptografar(f["client_secret"])
    cred.extras_enc = criptografar_json(novos) if novos else None
    cred.ativa = dados["ativa"]
    db.commit()

    campos = _campos_alterados(antes, _retrato_conexao(cred))
    if ambiente != ambiente_antes:
        campos.append("ambiente")
    detalhe = f"{cred.seguradora.value} {ambiente_antes.value}"
    detalhe += f" -> {ambiente.value}" if ambiente != ambiente_antes else ""
    detalhe += f"; corretora {cred.corretora_id}"
    if antes["client_id"] != cred.client_id:
        detalhe += f"; client_id {mascarar(antes['client_id'])} -> {mascarar(cred.client_id)}"
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "CredencialSeguradora", cred.id, detalhe,
                        resultado=auditoria.OK, campos=sorted(campos) or ["nenhum campo mudou"])
    flash(request, f"Conexão {cred.seguradora.rotulo} ({ambiente.value.lower()}) alterada"
                   + ("." if campos else ": nenhum campo mudou."))
    return RedirectResponse(f"/cadastros/corretoras/{cred.corretora_id}", status_code=303)


@router.post("/credenciais/{cred_id}/excluir", dependencies=[Depends(validar_csrf)])
async def cred_excluir(cred_id: int, request: Request, db: Session = Depends(get_db),
                       usuario: Usuario = Depends(exigir_admin)):
    cred = db.get(CredencialSeguradora, cred_id)
    if not cred:
        raise HTTPException(404)
    corretora_id, descricao = cred.corretora_id, f"{cred.seguradora.value} {cred.ambiente.value}"
    client_id = cred.client_id
    db.delete(cred)
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.EXCLUIR, "CredencialSeguradora", cred_id,
                        f"{descricao}; corretora {corretora_id}; client_id {mascarar(client_id)}",
                        resultado=auditoria.OK)
    flash(request, "Conexão removida.")
    return RedirectResponse(f"/cadastros/corretoras/{corretora_id}", status_code=303)


@router.post("/credenciais/{cred_id}/testar", dependencies=[Depends(validar_csrf)])
async def cred_testar(cred_id: int, request: Request, db: Session = Depends(get_db),
                      usuario: Usuario = Depends(exigir_admin)):
    cred = db.get(CredencialSeguradora, cred_id)
    if not cred:
        raise HTTPException(404)
    voltar = _form_dict(await request.form()).get("voltar", "")
    destino = voltar if voltar.startswith("/cadastros/seguradoras/") else f"/cadastros/corretoras/{cred.corretora_id}"
    conexao = montar_conexao(db, cred)
    relogio, resultado, motivo = Cronometro(), auditoria.OK, ""
    try:
        if cred.seguradora == Seguradora.TOO:
            msg = TooAdapter().testar_conexao(conexao)
            flash(request, f"Too Seguros: conexão OK. {msg}")
        elif cred.seguradora == Seguradora.POTTENCIAL:
            flash(request, f"Pottencial: conexão OK. {PottencialAdapter().testar_conexao(conexao)}")
        elif cred.seguradora == Seguradora.JUNTO:
            nomes = [f.get("name", "?") for f in junto_conector.listar_ferramentas(db, cred)]
            flash(request, f"Junto Seguros: conexão OK. {len(nomes)} ferramenta(s) no conector: "
                           f"{', '.join(nomes[:15]) or 'nenhuma'}.")
        else:
            resultado, motivo = auditoria.FALHA, "teste não implementado"
            flash(request, f"Teste de conexão de {cred.seguradora.rotulo} ainda não implementado.", "erro")
    except Exception as exc:  # noqa: BLE001
        resultado, motivo = auditoria.FALHA, type(exc).__name__
        flash(request, f"Falha na conexão com {cred.seguradora.rotulo}: {_falha_para_tela(exc)}", "erro")
    auditoria.registrar(db, request, usuario, auditoria.TESTAR_CONEXAO, "CredencialSeguradora", cred.id,
                        f"{cred.seguradora.value} {cred.ambiente.value}; corretora {cred.corretora_id}; "
                        f"client_id {mascarar(cred.client_id)}" + (f"; {motivo}" if motivo else ""),
                        resultado=resultado, inicio=relogio.inicio, duracao_ms=relogio.ms)
    return RedirectResponse(destino, status_code=303)


# =============== JUNTO: conector MCP (login OAuth no navegador; somente ADMIN) ===============

URL_JUNTO = "/cadastros/seguradoras/JUNTO"


def _cred_junto_ou_404(db: Session, cred_id: int) -> CredencialSeguradora:
    cred = db.get(CredencialSeguradora, cred_id)
    if not cred or cred.seguradora != Seguradora.JUNTO:
        raise HTTPException(404)
    return cred


@router.post("/credenciais/{cred_id}/junto/conectar", dependencies=[Depends(validar_csrf)])
def junto_conectar(cred_id: int, request: Request, db: Session = Depends(get_db),
                   usuario: Usuario = Depends(exigir_admin)):
    cred = _cred_junto_ou_404(db, cred_id)
    portal = acesso.url_do_portal(request)  # nunca do cabeçalho Host: o retorno OAuth iria para outro domínio
    if not portal:
        flash(request, "Configure APP_BASE_URL (endereço público do portal) antes de conectar a Junto.", "erro")
        return RedirectResponse(URL_JUNTO, status_code=303)
    redirect_uri = portal + "/cadastros/junto/callback"
    relogio = Cronometro()
    try:
        url, state = junto_conector.iniciar_conexao(db, cred, redirect_uri, get_settings().app_name)
    except Exception as exc:  # noqa: BLE001
        auditoria.registrar(db, request, usuario, auditoria.CONECTAR, "CredencialSeguradora", cred.id,
                            f"JUNTO: início do login OAuth falhou ({type(exc).__name__})",
                            resultado=auditoria.FALHA, inicio=relogio.inicio, duracao_ms=relogio.ms)
        flash(request, f"Não foi possível iniciar a conexão com a Junto: {_falha_para_tela(exc)}", "erro")
        return RedirectResponse(URL_JUNTO, status_code=303)
    auditoria.registrar(db, request, usuario, auditoria.CONECTAR, "CredencialSeguradora", cred.id,
                        "JUNTO: login OAuth iniciado (redirecionado à Junto)", resultado=auditoria.OK,
                        inicio=relogio.inicio, duracao_ms=relogio.ms)
    request.session["junto_oauth"] = {"cred_id": cred.id, "state": state}
    return RedirectResponse(url, status_code=303)  # login na Junto


@router.get("/junto/callback")
def junto_callback(request: Request, code: str = "", state: str = "", error: str = "",
                   error_description: str = "", db: Session = Depends(get_db),
                   usuario: Usuario = Depends(exigir_admin)):
    pendente = request.session.pop("junto_oauth", None) or {}
    destino = RedirectResponse(URL_JUNTO, status_code=303)
    cred_id = pendente.get("cred_id")
    if error:
        auditoria.registrar(db, request, usuario, auditoria.CONECTAR, "CredencialSeguradora", cred_id,
                            f"JUNTO: login recusado na Junto ({error[:60]})", resultado=auditoria.RECUSADO)
        flash(request, f"A Junto não autorizou a conexão: {(error_description or error)[:200]}", "erro")
        return destino
    if not code or not state or not secrets.compare_digest(str(pendente.get("state", "")), state):
        auditoria.registrar(db, request, usuario, auditoria.CONECTAR, "CredencialSeguradora", cred_id,
                            "JUNTO: retorno do login inválido ou expirado (state não confere)",
                            resultado=auditoria.RECUSADO)
        flash(request, "Retorno da Junto inválido ou expirado. Clique em Conectar de novo.", "erro")
        return destino
    cred = _cred_junto_ou_404(db, int(pendente["cred_id"]))
    relogio = Cronometro()
    try:
        junto_conector.concluir_conexao(db, cred, code, state)
        auditoria.registrar(db, request, usuario, auditoria.CONECTAR, "CredencialSeguradora", cred.id,
                            "JUNTO: conector conectado (tokens gravados criptografados)", resultado=auditoria.OK,
                            campos=["extras.mcp"], inicio=relogio.inicio, duracao_ms=relogio.ms)
        flash(request, f"Conector da Junto conectado para {cred.corretora.nome}. "
                       "Use \"Ferramentas\" para ver o que ele oferece.")
    except Exception as exc:  # noqa: BLE001
        auditoria.registrar(db, request, usuario, auditoria.CONECTAR, "CredencialSeguradora", cred.id,
                            f"JUNTO: falha ao concluir a conexão ({type(exc).__name__})", resultado=auditoria.FALHA,
                            inicio=relogio.inicio, duracao_ms=relogio.ms)
        flash(request, f"Falha ao concluir a conexão com a Junto: {_falha_para_tela(exc)}", "erro")
    return destino


@router.post("/credenciais/{cred_id}/junto/desconectar", dependencies=[Depends(validar_csrf)])
def junto_desconectar(cred_id: int, request: Request, db: Session = Depends(get_db),
                      usuario: Usuario = Depends(exigir_admin)):
    junto_conector.desconectar(db, _cred_junto_ou_404(db, cred_id))
    auditoria.registrar(db, request, usuario, auditoria.DESCONECTAR, "CredencialSeguradora", cred_id,
                        "JUNTO: tokens do conector apagados", resultado=auditoria.OK, campos=["extras.mcp"])
    flash(request, "Conector da Junto desconectado (tokens apagados do portal).")
    return RedirectResponse(URL_JUNTO, status_code=303)


@router.get("/credenciais/{cred_id}/junto/ferramentas")
def junto_ferramentas(cred_id: int, request: Request, db: Session = Depends(get_db),
                      usuario: Usuario = Depends(exigir_admin)):
    """Lista as ferramentas do conector e os campos que cada uma espera (base para mapear a cotação)."""
    cred = _cred_junto_ou_404(db, cred_id)
    try:
        ferramentas = junto_conector.listar_ferramentas(db, cred)
    except Exception as exc:  # noqa: BLE001
        flash(request, f"Não foi possível listar as ferramentas da Junto: {_falha_para_tela(exc)}", "erro")
        return RedirectResponse(URL_JUNTO, status_code=303)
    itens = [{"nome": f.get("name", ""), "descricao": f.get("description", ""),
              "entrada": json.dumps(f.get("inputSchema") or {}, ensure_ascii=False, indent=2)} for f in ferramentas]
    return render(request, "cadastros/junto_ferramentas.html", cred=cred, itens=itens, consulta=None)


@router.post("/credenciais/{cred_id}/junto/modalidades", dependencies=[Depends(validar_csrf)])
async def junto_modalidades(cred_id: int, request: Request, db: Session = Depends(get_db),
                            usuario: Usuario = Depends(exigir_admin)):
    """Consulta (somente leitura) as modalidades de um tomador, para descobrir o `modality_id`."""
    cred = _cred_junto_ou_404(db, cred_id)
    federal_id = so_digitos(_form_dict(await request.form()).get("federal_id", ""))
    if len(federal_id) not in (11, 14):
        consulta = {"erro": True, "texto": "Informe um CPF (11 dígitos) ou CNPJ (14 dígitos)."}
    else:
        try:
            consulta = {"erro": False, "texto": junto_conector.consultar_modalidades(db, cred, federal_id)}
        except Exception as exc:  # noqa: BLE001
            consulta = {"erro": True, "texto": _falha_para_tela(exc)}
    return render(request, "cadastros/junto_ferramentas.html", cred=cred, itens=[], consulta=consulta)


# =============== SEGURADORAS: parâmetros de conexão por ambiente (somente ADMIN) ===============

def _retrato_ambiente(amb: SeguradoraAmbiente) -> dict:
    return {"base_url": amb.base_url, "token_path": amb.token_path, "timeout_segundos": amb.timeout_segundos,
            "token_skew_segundos": amb.token_skew_segundos, "observacoes": amb.observacoes, "ativo": amb.ativo}


def _seguradora_ou_404(codigo: str) -> Seguradora:
    try:
        return Seguradora(codigo.upper())
    except ValueError:
        raise HTTPException(404) from None


def _ambiente_ou_404(codigo: str) -> Ambiente:
    try:
        return Ambiente(codigo.upper())
    except ValueError:
        raise HTTPException(404) from None


@router.get("/seguradoras")
def seg_lista(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_admin)):
    ambientes = {(a.seguradora, a.ambiente): a for a in db.query(SeguradoraAmbiente).all()}
    creds = db.query(CredencialSeguradora).filter_by(ativa=True).all()
    condicoes = comerciais(db)
    linhas = [{
        "seguradora": s,
        "situacao": situacao_integracao(s),
        "ambientes": {a: ambientes.get((s, a)) for a in Ambiente},
        "conexoes": len({c.corretora_id for c in creds if c.seguradora == s}),
        "comercial": condicoes.get(s),
    } for s in Seguradora]
    return render(request, "cadastros/seguradoras.html", linhas=linhas, ambientes=list(Ambiente))


@router.get("/seguradoras/{codigo}")
def seg_form(codigo: str, request: Request, db: Session = Depends(get_db),
             usuario: Usuario = Depends(exigir_admin)):
    seguradora = _seguradora_ou_404(codigo)
    blocos = []
    for ambiente in Ambiente:
        amb = obter_ambiente(db, seguradora, ambiente)
        dados = amb or {"timeout_segundos": TIMEOUT_PADRAO, "token_skew_segundos": TOKEN_SKEW_PADRAO, "ativo": True}
        blocos.append({"ambiente": ambiente, "dados": dados, "salvo": amb is not None})
    conexoes = (db.query(CredencialSeguradora).filter_by(seguradora=seguradora)
                .order_by(CredencialSeguradora.corretora_id, CredencialSeguradora.ambiente).all())
    junto_conectadas = ({c.id for c in conexoes if junto_conector.conectada(c)}
                        if seguradora == Seguradora.JUNTO else set())
    return render(request, "cadastros/seguradora_form.html", seguradora=seguradora, blocos=blocos,
                  conexoes=conexoes, situacao=situacao_integracao(seguradora), junto_conectadas=junto_conectadas,
                  comercial=db.query(SeguradoraComercial).filter_by(seguradora=seguradora).first())


@router.post("/seguradoras/{codigo}/ambientes/{ambiente}", dependencies=[Depends(validar_csrf)])
async def seg_ambiente_salvar(codigo: str, ambiente: str, request: Request, db: Session = Depends(get_db),
                              usuario: Usuario = Depends(exigir_admin)):
    seguradora, amb_enum = _seguradora_ou_404(codigo), _ambiente_ou_404(ambiente)
    destino = RedirectResponse(f"/cadastros/seguradoras/{seguradora.value}", status_code=303)
    form = await request.form()
    f = _form_dict(form)
    base_url = f.get("base_url", "").rstrip("/")
    token_path = f.get("token_path", "")
    timeout, skew = f.get("timeout_segundos", ""), f.get("token_skew_segundos", "")
    erro = None
    if not base_url.startswith("https://") or len(base_url) <= len("https://"):
        erro = "A base URL é obrigatória e deve começar com https://."
    elif problema_na_url_da_seguradora(seguradora, base_url):
        erro = f"Base URL recusada. {problema_na_url_da_seguradora(seguradora, base_url)}"
    elif token_path and not token_path.startswith("/"):
        erro = "O caminho da autenticação deve começar com /."
    elif not timeout.isdigit() or not 1 <= int(timeout) <= 60:
        erro = "Timeout deve ficar entre 1 e 60 segundos."
    elif not skew.isdigit() or int(skew) > 3600:
        erro = "A antecedência de renovação do token deve ficar entre 0 e 3600 segundos."
    if erro:
        flash(request, erro, "erro")
        return destino
    amb = obter_ambiente(db, seguradora, amb_enum) or SeguradoraAmbiente(seguradora=seguradora, ambiente=amb_enum)
    novo = amb.id is None
    antes = _retrato_ambiente(amb)
    amb.base_url = base_url
    amb.token_path = token_path or None
    amb.timeout_segundos = int(timeout)
    amb.token_skew_segundos = int(skew)
    amb.observacoes = f.get("observacoes") or None
    amb.ativo = "ativo" in form
    db.add(amb)
    db.commit()
    depois = _retrato_ambiente(amb)
    campos = _campos_alterados(antes, depois)
    mudancas = "; ".join(f"{k}: {antes[k]} -> {depois[k]}" for k in campos if k != "observacoes")
    auditoria.registrar(db, request, usuario, auditoria.CRIAR if novo else auditoria.ALTERAR, "SeguradoraAmbiente",
                        amb.id, f"{seguradora.value} {amb_enum.value}" + (f"; {mudancas}" if mudancas else ""),
                        resultado=auditoria.OK, campos=campos or ["nenhum campo mudou"])
    flash(request, f"Ambiente de {amb_enum.rotulo.lower()} da {seguradora.rotulo} salvo.")
    return destino


@router.post("/seguradoras/{codigo}/ambientes/{ambiente}/testar", dependencies=[Depends(validar_csrf)])
def seg_ambiente_testar(codigo: str, ambiente: str, request: Request, db: Session = Depends(get_db),
                        usuario: Usuario = Depends(exigir_admin)):
    """Testa só se o endereço SALVO responde (sem credenciais); qualquer resposta HTTP conta como alcançável."""
    seguradora, amb_enum = _seguradora_ou_404(codigo), _ambiente_ou_404(ambiente)
    amb = obter_ambiente(db, seguradora, amb_enum)
    if not amb or not amb.base_url:
        raise HTTPException(404)
    relogio = Cronometro()
    try:
        resp = requests.get(amb.base_url, timeout=min(amb.timeout_segundos, 15), allow_redirects=False)
        ms = relogio.ms
        resultado, motivo = auditoria.OK, f"HTTP {resp.status_code}"
        flash(request, f"{seguradora.rotulo} ({amb_enum.rotulo.lower()}): endereço respondeu "
                       f"HTTP {resp.status_code} em {ms} ms.")
    except requests.RequestException as exc:
        resultado, motivo = auditoria.FALHA, type(exc).__name__
        flash(request, f"{seguradora.rotulo} ({amb_enum.rotulo.lower()}): endereço não respondeu "
                       f"({type(exc).__name__}).", "erro")
    auditoria.registrar(db, request, usuario, auditoria.TESTAR_CONEXAO, "SeguradoraAmbiente", amb.id,
                        f"{seguradora.value} {amb_enum.value}; endereço {amb.base_url}; {motivo}",
                        resultado=resultado, inicio=relogio.inicio, duracao_ms=relogio.ms)
    return RedirectResponse(f"/cadastros/seguradoras/{seguradora.value}", status_code=303)


# =============== USUÁRIOS ===============
# ADMIN gerencia todos. CLIENTE gerencia só usuários de perfil Cliente da PRÓPRIA administradora:
# o perfil e a administradora vêm do usuário logado, nunca do formulário.

def _gestor_cliente(usuario: Usuario) -> bool:
    return usuario.perfil == Perfil.CLIENTE


def _usuario_gerenciavel(db: Session, usuario: Usuario, item_id: int) -> Usuario:
    """O usuário pedido, se quem está logado pode gerenciá-lo; senão 404 (não revela que existe)."""
    item = db.get(Usuario, item_id)
    if not item:
        raise HTTPException(404)
    if _gestor_cliente(usuario) and (item.perfil != Perfil.CLIENTE or item.administradora_id is None
                                     or item.administradora_id != usuario.administradora_id):
        raise HTTPException(404)
    return item


def _ctx_usuario(db: Session, usuario: Usuario) -> dict:
    if _gestor_cliente(usuario):
        return dict(perfis=[Perfil.CLIENTE], administradoras=[usuario.administradora], restrito=True)
    return dict(perfis=list(Perfil), restrito=False,
                administradoras=db.query(Administradora).order_by(Administradora.razao_social).all())


@router.get("/usuarios")
def usr_lista(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_gestao_usuarios)):
    q = db.query(Usuario)
    if _gestor_cliente(usuario):
        q = q.filter(Usuario.perfil == Perfil.CLIENTE, Usuario.administradora_id == usuario.administradora_id)
    itens = q.order_by(Usuario.nome).all()
    momento = agora()
    bloqueados = {u.id for u in itens if u.bloqueado_ate and
                  (u.bloqueado_ate if u.bloqueado_ate.tzinfo else u.bloqueado_ate.replace(tzinfo=timezone.utc)) > momento}
    return render(request, "cadastros/usuarios.html", itens=itens, bloqueados=bloqueados,
                  restrito=_gestor_cliente(usuario))


@router.get("/usuarios/{item_id}")
@router.get("/usuarios/novo")
def usr_form(request: Request, item_id: int | None = None, db: Session = Depends(get_db),
             usuario: Usuario = Depends(exigir_gestao_usuarios)):
    item = _usuario_gerenciavel(db, usuario, item_id) if item_id else None
    dados = ({"nome": item.nome, "email": item.email, "perfil": item.perfil.value,
              "administradora_id": item.administradora_id, "ativo": item.ativo}
             if item else {"perfil": "CLIENTE", "ativo": True})
    return render(request, "cadastros/usuario_form.html", item=item, dados=dados, erros={},
                  **_ctx_usuario(db, usuario))


@router.post("/usuarios/{item_id}", dependencies=[Depends(validar_csrf)])
@router.post("/usuarios/novo", dependencies=[Depends(validar_csrf)])
async def usr_salvar(request: Request, item_id: int | None = None, db: Session = Depends(get_db),
                     usuario: Usuario = Depends(exigir_gestao_usuarios)):
    form = await request.form()
    f = _form_dict(form)
    f["ativo"] = "ativo" in form
    item = _usuario_gerenciavel(db, usuario, item_id) if item_id else Usuario()
    if _gestor_cliente(usuario):
        # Cliente só cria/edita usuários Cliente da própria administradora, venha o que vier no formulário.
        f["perfil"], f["administradora_id"] = Perfil.CLIENTE.value, str(usuario.administradora_id or "")
    erros = {}
    if len(f.get("nome", "")) < 3:
        erros["nome"] = "Informe o nome."
    if not email_valido(f.get("email", "")):
        erros["email"] = "E-mail inválido."
    if f.get("perfil") not in Perfil.__members__:
        erros["perfil"] = "Selecione o perfil."
    elif f["perfil"] == "CLIENTE" and not f.get("administradora_id", "").isdigit():
        erros["administradora_id"] = "Usuário cliente precisa de uma administradora."
    senha = f.get("senha", "")
    enviar_email = not item_id and "enviar_email" in form
    if senha and (problema := problema_na_senha(senha, f.get("email", ""), item.senha_hash if item_id else None)):
        erros["senha"] = problema
    elif senha and item_id and item.senha_revertida_em and usuario.perfil != Perfil.ADMIN:
        erros["senha"] = ("Esta conta teve uma troca de senha revertida (\"Não fui eu\"). "
                          "Só a equipe de TI da Fedcorp pode definir a senha.")
    elif not item_id and not senha and not enviar_email:
        erros["senha"] = "Informe uma senha ou deixe marcado o envio do e-mail de acesso."
    if item_id == usuario.id and (f.get("perfil") != usuario.perfil.value or not f["ativo"]):
        erros["perfil"] = "Você não pode mudar o próprio perfil nem desativar o próprio acesso."
    if erros:
        return render(request, "cadastros/usuario_form.html", status_code=422, item=item if item_id else None,
                      dados=f, erros=erros, **_ctx_usuario(db, usuario))
    item.nome = f["nome"]
    item.email = f["email"].lower()
    item.perfil = Perfil(f["perfil"])
    item.administradora_id = int(f["administradora_id"]) if item.perfil == Perfil.CLIENTE else None
    item.ativo = f["ativo"]
    senha_anterior = item.senha_hash if item_id else None
    if senha:
        item.senha_hash = hash_senha(senha)
    elif not item_id:
        # Sem senha digitada: nasce com uma senha aleatória que ninguém conhece; o usuário define a dele pelo link.
        item.senha_hash = hash_senha(secrets.token_urlsafe(32))
    db.add(item)
    try:
        db.flush()
        if enviar_email:  # o e-mail entra na fila na MESMA transação do cadastro
            acesso.enfileirar_boas_vindas(db, request, item)
        if senha and item_id:
            # Troca de senha pelo cadastro: links antigos deixam de valer e o dono recebe o "Foi você?".
            acesso.invalidar_tokens(db, item, (acesso.RESET, acesso.BOAS_VINDAS))
            acesso.notificar_troca_de_senha(db, request, item, senha_anterior, acesso.MEIO_CADASTRO)
            auditoria.registrar(db, request, usuario, auditoria.SENHA_ALTERADA, "Usuario", item.id,
                                "pelo cadastro de usuários" + ("" if item.id == usuario.id else f" (por outro usuário)")
                                + "; aviso \"Foi você?\" enviado", commit=False, resultado=auditoria.OK,
                                campos=["senha_hash"])
        db.commit()
    except IntegrityError:
        db.rollback()
        flash(request, "Já existe usuário com este e-mail.", "erro")
        return RedirectResponse(request.url.path, status_code=303)
    if senha and item.id == usuario.id:
        request.session["sv"] = marca_da_sessao(item)  # trocou a própria senha: mantém esta sessão
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR if item_id else auditoria.CRIAR, "Usuario", item.id,
                        f"perfil {item.perfil.value}; {'ativo' if item.ativo else 'inativo'}"
                        + ("; senha trocada" if senha and item_id else "")
                        + ("; e-mail de acesso enfileirado" if enviar_email else ""))
    flash(request, "Usuário salvo." + (" O e-mail de acesso, com o link do portal, entrou na fila de envio."
                                        if enviar_email else ""))
    return RedirectResponse("/cadastros/usuarios", status_code=303)


@router.post("/usuarios/{item_id}/enviar-acesso", dependencies=[Depends(validar_csrf)])
def usr_enviar_acesso(item_id: int, request: Request, db: Session = Depends(get_db),
                      usuario: Usuario = Depends(exigir_gestao_usuarios)):
    """Reenvia o e-mail de acesso: endereço do portal, login e link para definir a senha."""
    item = _usuario_gerenciavel(db, usuario, item_id)
    if not item.ativo:
        flash(request, "Usuário inativo: ative-o antes de enviar o acesso.", "erro")
    elif item.senha_revertida_em:
        flash(request, "Esta conta teve uma troca de senha revertida (\"Não fui eu\"). A equipe de TI precisa "
                       "desbloqueá-la antes de enviar um novo acesso.", "erro")
    else:
        acesso.enfileirar_boas_vindas(db, request, item)
        auditoria.registrar(db, request, usuario, auditoria.SENHA_PEDIDO, "Usuario", item.id,
                            "e-mail de acesso enviado pelo cadastro", commit=False)
        db.commit()
        flash(request, f"E-mail de acesso para {item.nome} entrou na fila de envio.")
    return RedirectResponse("/cadastros/usuarios", status_code=303)


@router.post("/usuarios/{item_id}/desbloquear", dependencies=[Depends(validar_csrf)])
def usr_desbloquear(item_id: int, request: Request, db: Session = Depends(get_db),
                    usuario: Usuario = Depends(exigir_gestao_usuarios)):
    """Libera na hora um usuário bloqueado por tentativas de login inválidas."""
    item = _usuario_gerenciavel(db, usuario, item_id)
    item.tentativas_login, item.bloqueado_ate = 0, None
    bloqueios.desbloquear_usuario(db, item)  # também os bloqueios da conta por IP
    detalhe, aviso = "bloqueio por tentativas de login", (f"Usuário {item.nome} desbloqueado.", "ok")
    if item.senha_revertida_em:
        if usuario.perfil == Perfil.ADMIN:
            # Só a TI (ADMIN) libera de novo o "Esqueci minha senha" depois de um "Não fui eu".
            item.senha_revertida_em = None
            detalhe += "; Esqueci minha senha liberado após a reversão"
        else:
            detalhe += "; reversão de senha mantida (só ADMIN libera)"
            aviso = (f"Bloqueio de tentativas de login de {item.nome} liberado. O bloqueio por \"Não fui eu\" "
                     "só pode ser liberado pela equipe de TI da Fedcorp.", "erro")
    auditoria.registrar(db, request, usuario, auditoria.DESBLOQUEAR, "Usuario", item.id, detalhe, commit=False,
                        resultado=auditoria.OK)
    db.commit()
    flash(request, *aviso)
    return RedirectResponse("/cadastros/usuarios", status_code=303)
