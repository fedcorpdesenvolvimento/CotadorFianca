"""Comissões na cotação, apólices (registro, renovação, vencimento), parcelas e contas a pagar."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..enums import PERFIS_FINANCEIRO, StatusResultado
from ..models import (
    Apolice, ApoliceNaoRenovacao, ComissaoPagar, Corretor, Cotacao, CotacaoCorretor, CotacaoResultado, Parcela,
    Usuario,
)
from ..security import exigir_financeiro, exigir_interno, pode_ver_cotacao, usuario_atual, validar_csrf
from ..services import auditoria, comissoes
from ..templating import flash, render
from ..validators import parse_moeda, parse_pct

router = APIRouter()

FRASE_MINIMA = 15  # caracteres da declaração de não renovação


def _form(form) -> dict:
    return {k: str(v).strip() for k, v in form.items() if k != "csrf_token"}


def _data(texto: str) -> date | None:
    try:
        return date.fromisoformat(texto)
    except (TypeError, ValueError):
        return None


def _cotacao(db: Session, cotacao_id: int) -> Cotacao:
    c = db.get(Cotacao, cotacao_id)
    if not c:
        raise HTTPException(404, "Cotação não encontrada.")
    return c


def _apolice(db: Session, apolice_id: int) -> Apolice:
    a = db.get(Apolice, apolice_id)
    if not a:
        raise HTTPException(404, "Apólice não encontrada.")
    return a


def _dados_apolice(f: dict, premio_total: Decimal | None) -> tuple[dict, str | None]:
    """Valida os campos comuns ao registro e à renovação. Devolve (dados, erro)."""
    d: dict = {"numero": f.get("numero", "")[:60], "parcelas": int(f["parcelas"]) if f.get("parcelas", "").isdigit() else 0,
               "primeiro_vencimento": _data(f.get("primeiro_vencimento", "")),
               "inicio_vigencia": _data(f.get("inicio_vigencia", "")), "fim_vigencia": _data(f.get("fim_vigencia", ""))}
    try:
        d["premio_total"] = premio_total if premio_total is not None else parse_moeda(f.get("premio_total"))
        # Sem prêmio líquido informado, vale o total (a comissão é sempre sobre o líquido).
        d["premio_liquido"] = parse_moeda(f.get("premio_liquido")) or d["premio_total"]
    except ValueError:
        return d, "Informe valores válidos para o prêmio."
    if len(d["numero"]) < 3:
        return d, "Informe o número da apólice."
    if d["premio_total"] <= 0:
        return d, "Informe o prêmio total."
    if d["premio_liquido"] > d["premio_total"]:
        return d, "O prêmio líquido não pode ser maior que o prêmio total."
    if not 1 <= d["parcelas"] <= 60:
        return d, "Informe a quantidade de parcelas (1 a 60; 1 = à vista)."
    if not d["primeiro_vencimento"]:
        return d, "Informe o vencimento da primeira parcela."
    if not d["inicio_vigencia"] or not d["fim_vigencia"] or d["fim_vigencia"] <= d["inicio_vigencia"]:
        return d, "Informe o início e o fim da vigência (o fim depois do início)."
    return d, None


# ---------------- corretores da cotação ----------------

@router.post("/cotacoes/{cotacao_id}/corretores", dependencies=[Depends(validar_csrf)])
async def cotacao_corretor_salvar(cotacao_id: int, request: Request, db: Session = Depends(get_db),
                                  usuario: Usuario = Depends(exigir_financeiro)):
    c = _cotacao(db, cotacao_id)
    destino = RedirectResponse(f"/cotacoes/{c.id}", status_code=303)
    if c.apolices:
        flash(request, "Cotação já tem apólice registrada: as comissões não podem mais ser alteradas.", "erro")
        return destino
    f = _form(await request.form())
    corretor = db.get(Corretor, int(f["corretor_id"])) if f.get("corretor_id", "").isdigit() else None
    try:
        pct = parse_pct(f.get("comissao_pct"))
    except ValueError:
        pct = None
    if not corretor or pct is None:
        flash(request, "Selecione o corretor e informe um percentual de 0 a 100.", "erro")
        return destino
    vinculo = (db.query(CotacaoCorretor).filter_by(cotacao_id=c.id, corretor_id=corretor.id).first()
               or CotacaoCorretor(cotacao_id=c.id, corretor_id=corretor.id))
    vinculo.comissao_pct = pct
    db.add(vinculo)
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "Cotacao", c.id, f"corretor {corretor.id} com {pct}%")
    flash(request, f"Corretor {corretor.nome} incluído com {str(pct).replace('.', ',')}%.")
    return destino


@router.post("/cotacoes/{cotacao_id}/corretores/{vinculo_id}/remover", dependencies=[Depends(validar_csrf)])
def cotacao_corretor_remover(cotacao_id: int, vinculo_id: int, request: Request, db: Session = Depends(get_db),
                             usuario: Usuario = Depends(exigir_financeiro)):
    c = _cotacao(db, cotacao_id)
    vinculo = db.get(CotacaoCorretor, vinculo_id)
    if not vinculo or vinculo.cotacao_id != c.id:
        raise HTTPException(404)
    if c.apolices:
        flash(request, "Cotação já tem apólice registrada: as comissões não podem mais ser alteradas.", "erro")
    else:
        corretor_id = vinculo.corretor_id
        db.delete(vinculo)
        db.commit()
        auditoria.registrar(db, request, usuario, auditoria.EXCLUIR, "Cotacao", c.id, f"corretor {corretor_id} retirado")
        flash(request, "Corretor retirado da cotação.")
    return RedirectResponse(f"/cotacoes/{c.id}", status_code=303)


# ---------------- apólice: registro e renovação ----------------

@router.post("/cotacoes/{cotacao_id}/apolice", dependencies=[Depends(validar_csrf)])
async def apolice_registrar(cotacao_id: int, request: Request, db: Session = Depends(get_db),
                            usuario: Usuario = Depends(exigir_interno)):
    c = _cotacao(db, cotacao_id)
    destino = RedirectResponse(f"/cotacoes/{c.id}", status_code=303)
    f = _form(await request.form())
    resultado = db.get(CotacaoResultado, int(f["resultado_id"])) if f.get("resultado_id", "").isdigit() else None
    erro = None
    if c.anonimizada_em:
        erro = "Cotação anonimizada: não é possível registrar apólice."
    elif not resultado or resultado.cotacao_id != c.id or resultado.status != StatusResultado.ACEITA:
        erro = "Escolha uma seguradora que aceitou esta cotação."
    elif resultado.simulado and not get_settings().homologacao:
        erro = "Resultado simulado não gera apólice."
    elif resultado.premio_total is None:
        erro = "A seguradora escolhida não tem prêmio nesta cotação."
    d: dict = {}
    if not erro:
        d, erro = _dados_apolice(f, resultado.premio_total)
    if erro:
        flash(request, erro, "erro")
        return destino
    try:
        apolice = comissoes.registrar_apolice(db, c, resultado.seguradora, usuario=usuario, **d)
        db.commit()
    except IntegrityError:
        db.rollback()
        flash(request, "Já existe apólice com este número nesta seguradora.", "erro")
        return destino
    auditoria.registrar(db, request, usuario, auditoria.CRIAR, "Apolice", apolice.id,
                        f"cotação {c.id}; {apolice.seguradora.value}; {d['parcelas']} parcela(s); seguro novo")
    flash(request, f"Apólice registrada com {d['parcelas']} parcela(s). O contas a pagar das comissões foi gerado.")
    if usuario.perfil not in PERFIS_FINANCEIRO:
        return destino
    return RedirectResponse(f"/financeiro/apolices/{apolice.id}", status_code=303)


@router.get("/financeiro/apolices/{apolice_id}")
def apolice_detalhe(apolice_id: int, request: Request, db: Session = Depends(get_db),
                    usuario: Usuario = Depends(exigir_financeiro)):
    a = _apolice(db, apolice_id)
    sugestao = None
    if a.fim_vigencia and a.inicio_vigencia:
        meses = relativedelta(a.fim_vigencia, a.inicio_vigencia)
        sugestao = {"inicio": a.fim_vigencia.isoformat(), "fim": (a.fim_vigencia + meses).isoformat()}
    return render(request, "financeiro/apolice.html", a=a, hoje=date.today().isoformat(),
                  renovacao=comissoes.renovada(db, a), sugestao=sugestao)


@router.post("/financeiro/apolices/{apolice_id}/renovar", dependencies=[Depends(validar_csrf)])
async def apolice_renovar(apolice_id: int, request: Request, db: Session = Depends(get_db),
                          usuario: Usuario = Depends(exigir_financeiro)):
    """Cria a apólice seguinte, marcada como RENOVAÇÃO da atual (não é seguro novo)."""
    anterior = _apolice(db, apolice_id)
    destino = RedirectResponse(f"/financeiro/apolices/{anterior.id}", status_code=303)
    if comissoes.renovada(db, anterior):
        flash(request, "Esta apólice já foi renovada.", "erro")
        return destino
    if anterior.cotacao.anonimizada_em:
        flash(request, "Cotação anonimizada: não é possível renovar.", "erro")
        return destino
    d, erro = _dados_apolice(_form(await request.form()), None)
    if erro:
        flash(request, erro, "erro")
        return destino
    try:
        nova = comissoes.registrar_apolice(db, anterior.cotacao, anterior.seguradora, usuario=usuario,
                                           renovacao_de=anterior, **d)
        db.commit()
    except IntegrityError:
        db.rollback()
        flash(request, "Já existe apólice com este número nesta seguradora.", "erro")
        return destino
    auditoria.registrar(db, request, usuario, auditoria.CRIAR, "Apolice", nova.id,
                        f"RENOVAÇÃO da apólice {anterior.id}; {d['parcelas']} parcela(s)")
    flash(request, f"Apólice renovada: {nova.numero} registrada como renovação de {anterior.numero}.")
    return RedirectResponse(f"/financeiro/apolices/{nova.id}", status_code=303)


@router.post("/apolices/{apolice_id}/nao-renovacao", dependencies=[Depends(validar_csrf)])
async def apolice_nao_renovacao(apolice_id: int, request: Request, db: Session = Depends(get_db),
                                usuario: Usuario = Depends(usuario_atual)):
    """Declaração de que a apólice vencida não será renovada e de que o cliente está ciente."""
    a = _apolice(db, apolice_id)
    if not pode_ver_cotacao(usuario, a.cotacao.administradora_id):
        raise HTTPException(404, "Apólice não encontrada.")
    f = _form(await request.form())
    voltar = f.get("voltar", "/")
    destino = RedirectResponse(voltar if voltar.startswith("/") and not voltar.startswith("//") else "/",
                               status_code=303)
    frase = " ".join(f.get("frase", "").split())
    if len(frase) < FRASE_MINIMA:
        flash(request, f"Escreva a declaração de não renovação (mínimo de {FRASE_MINIMA} caracteres).", "erro")
    elif a.nao_renovacao or comissoes.renovada(db, a):
        flash(request, "Esta apólice já estava resolvida.", "erro")
    else:
        db.add(ApoliceNaoRenovacao(apolice_id=a.id, usuario_id=usuario.id, usuario_email=usuario.email,
                                   frase=frase[:500]))
        db.commit()
        auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "Apolice", a.id, "declarada a não renovação")
        flash(request, f"Não renovação da apólice {a.numero} registrada.")
    return destino


# ---------------- baixas ----------------

@router.post("/financeiro/parcelas/{parcela_id}/pagar", dependencies=[Depends(validar_csrf)])
async def parcela_pagar(parcela_id: int, request: Request, db: Session = Depends(get_db),
                        usuario: Usuario = Depends(exigir_financeiro)):
    """Baixa manual da parcela paga pelo cliente; libera as comissões dela."""
    parcela = db.get(Parcela, parcela_id)
    if not parcela:
        raise HTTPException(404)
    destino = RedirectResponse(f"/financeiro/apolices/{parcela.apolice_id}", status_code=303)
    data = _data(_form(await request.form()).get("data", ""))
    if not data or data > date.today():
        flash(request, "Informe a data do pagamento (não pode ser futura).", "erro")
    elif parcela.paga_em:
        flash(request, "Esta parcela já estava baixada.", "erro")
    else:
        liberadas = comissoes.marcar_parcela_paga(parcela, data, comissoes.MANUAL)
        db.commit()
        auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "Parcela", parcela.id,
                            f"baixa manual; {liberadas} comissão(ões) liberada(s)")
        flash(request, f"Parcela {parcela.numero} baixada. {liberadas} comissão(ões) liberada(s) para pagamento.")
    return destino


@router.post("/financeiro/apolices/{apolice_id}/quitar", dependencies=[Depends(validar_csrf)])
async def apolice_quitar(apolice_id: int, request: Request, db: Session = Depends(get_db),
                         usuario: Usuario = Depends(exigir_financeiro)):
    """Antecipação: a seguradora quitou toda a comissão dela; libera todas as comissões da apólice."""
    a = _apolice(db, apolice_id)
    destino = RedirectResponse(f"/financeiro/apolices/{a.id}", status_code=303)
    data = _data(_form(await request.form()).get("data", ""))
    if not data or data > date.today():
        flash(request, "Informe a data em que a seguradora quitou a comissão (não pode ser futura).", "erro")
    elif a.comissao_quitada_em:
        flash(request, "A comissão desta apólice já estava quitada pela seguradora.", "erro")
    else:
        liberadas = comissoes.quitar_comissao_seguradora(a, data)
        db.commit()
        auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "Apolice", a.id,
                            f"comissão quitada pela seguradora; {liberadas} comissão(ões) liberada(s)")
        flash(request, f"Comissão quitada pela seguradora. {liberadas} comissão(ões) liberada(s) para pagamento.")
    return destino


@router.post("/financeiro/comissoes/{comissao_id}/pagar", dependencies=[Depends(validar_csrf)])
async def comissao_pagar(comissao_id: int, request: Request, db: Session = Depends(get_db),
                         usuario: Usuario = Depends(exigir_financeiro)):
    comissao = db.get(ComissaoPagar, comissao_id)
    if not comissao:
        raise HTTPException(404)
    f = _form(await request.form())
    voltar = f.get("voltar", "")
    destino = RedirectResponse(voltar if voltar.startswith("/financeiro/") else "/financeiro/contas-a-pagar",
                               status_code=303)
    data = _data(f.get("data", ""))
    if not data or data > date.today():
        flash(request, "Informe a data do pagamento (não pode ser futura).", "erro")
        return destino
    try:
        comissoes.pagar_comissao(comissao, data)
    except ValueError as exc:
        flash(request, str(exc), "erro")
        return destino
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "ComissaoPagar", comissao.id, "comissão paga")
    flash(request, f"Comissão de {comissao.beneficiario_nome} marcada como paga.")
    return destino


# ---------------- contas a pagar ----------------

@router.get("/financeiro/contas-a-pagar")
def contas_a_pagar(request: Request, status: str = "", beneficiario: str = "", db: Session = Depends(get_db),
                   usuario: Usuario = Depends(exigir_financeiro)):
    q = db.query(ComissaoPagar).join(Parcela).join(Apolice)
    if status in (comissoes.PREVISTA, comissoes.LIBERADA, comissoes.PAGA):
        q = q.filter(ComissaoPagar.status == status)
    if beneficiario.strip():
        q = q.filter(ComissaoPagar.beneficiario_nome.ilike(f"%{beneficiario.strip()}%"))
    itens = q.order_by(Parcela.vencimento, ComissaoPagar.id).limit(500).all()
    totais = {s: sum((i.valor for i in itens if i.status == s), Decimal("0"))
              for s in (comissoes.PREVISTA, comissoes.LIBERADA, comissoes.PAGA)}
    return render(request, "financeiro/contas_pagar.html", itens=itens, totais=totais, hoje=date.today().isoformat(),
                  filtros=dict(status=status, beneficiario=beneficiario))
