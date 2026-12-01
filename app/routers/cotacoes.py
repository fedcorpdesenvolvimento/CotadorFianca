from __future__ import annotations

from datetime import date, datetime

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..enums import (
    COBERTURAS_OPCIONAIS, COMPONENTES_LOCACAO, UFS, FinalidadeImovel, IndiceReajuste, Perfil,
    PERFIS_CADASTROS, PERFIS_FINANCEIRO, SEGURADORAS_SOMENTE_PJ, Seguradora, StatusCotacao, StatusResultado,
    TipoDocumento,
)
from ..models import (
    Administradora, Corretor, Corretora, Cotacao, CotacaoCorretor, CotacaoResultado, Documento, Usuario,
)
from ..security import administradoras_permitidas, exigir_admin, exigir_operacao, pode_ver_cotacao, validar_csrf
from ..services import auditoria, comissoes, retencao
from ..services.cotacao_service import processar_cotacao
from ..services.pdf_cotacao import gerar_pdf_cotacao, nome_arquivo_pdf
from ..templating import flash, render
from ..validators import cpf_cnpj_valido, email_valido, parse_moeda, so_digitos, telefone_valido

router = APIRouter(prefix="/cotacoes")


def _obter_cotacao(db: Session, cotacao_id: int, usuario: Usuario) -> Cotacao:
    c = db.get(Cotacao, cotacao_id)
    if not c or not pode_ver_cotacao(usuario, c.administradora_id):
        raise HTTPException(404, "Cotação não encontrada.")
    return c


def _ctx_form(db: Session, usuario: Usuario) -> dict:
    return dict(
        administradoras=administradoras_permitidas(db, usuario),
        corretoras=db.query(Corretora).filter_by(ativa=True).order_by(Corretora.razao_social).all()
        if usuario.perfil != Perfil.CLIENTE else [],
        indices=list(IndiceReajuste), finalidades=list(FinalidadeImovel), ufs=UFS,
        componentes=COMPONENTES_LOCACAO, opcionais=COBERTURAS_OPCIONAIS, seguradoras=list(Seguradora),
    )


# ---------------- consulta ----------------

@router.get("")
def listar(request: Request, cpf: str = "", administradora_id: str = "", status: str = "",
           de: str = "", ate: str = "", db: Session = Depends(get_db),
           usuario: Usuario = Depends(exigir_operacao)):
    q = db.query(Cotacao)
    if usuario.perfil == Perfil.CLIENTE:
        q = q.filter(Cotacao.administradora_id == usuario.administradora_id)
    elif administradora_id.isdigit():
        q = q.filter(Cotacao.administradora_id == int(administradora_id))
    doc = so_digitos(cpf)
    if len(doc) in (11, 14):  # documento completo: igualdade, que usa o índice
        q = q.filter(Cotacao.cpf == doc)
    elif doc:
        q = q.filter(Cotacao.cpf.contains(doc))
    if status in StatusCotacao.__members__:
        q = q.filter(Cotacao.status == StatusCotacao(status))
    try:
        if de:
            q = q.filter(Cotacao.criado_em >= datetime.fromisoformat(de))
        if ate:
            q = q.filter(Cotacao.criado_em < datetime.fromisoformat(ate).replace(hour=23, minute=59, second=59))
    except ValueError:
        pass
    cotacoes = q.order_by(Cotacao.id.desc()).limit(200).all()
    return render(request, "cotacoes/lista.html", cotacoes=cotacoes,
                  administradoras=administradoras_permitidas(db, usuario), status_lista=list(StatusCotacao),
                  filtros=dict(cpf=cpf, administradora_id=administradora_id, status=status, de=de, ate=ate))


# ---------------- nova cotação ----------------

@router.get("/nova")
def nova_form(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_operacao)):
    dados = {"vigencia_meses": "30", "indice_reajuste": "IGP-M", "finalidade": "RESIDENCIAL",
             "inicio_vigencia": date.today().isoformat(), "seguradoras": [s.value for s in Seguradora]}
    return render(request, "cotacoes/nova.html", dados=dados, erros={}, **_ctx_form(db, usuario))


def _validar(form, usuario: Usuario, db: Session) -> tuple[dict, dict]:
    """Retorna (dados_limpos, erros). Erros indexados pelo nome do campo."""
    f = {k: str(v).strip() for k, v in form.items() if k != "seguradoras"}
    f["seguradoras"] = form.getlist("seguradoras")
    e: dict[str, str] = {}

    # administradora / corretora conforme perfil
    if usuario.perfil == Perfil.CLIENTE:
        adm = usuario.administradora
        if not adm or not adm.corretora_padrao_id:
            e["administradora_id"] = "Sua administradora não tem corretora padrão. Fale com a Fedcorp."
        f["administradora_id"] = str(adm.id) if adm else ""
        f["corretora_id"] = str(adm.corretora_padrao_id) if adm and adm.corretora_padrao_id else ""
    else:
        if not f.get("administradora_id", "").isdigit() or not db.get(Administradora, int(f["administradora_id"])):
            e["administradora_id"] = "Selecione a administradora."
        if not f.get("corretora_id", "").isdigit() or not db.get(Corretora, int(f["corretora_id"])):
            e["corretora_id"] = "Selecione a corretora."

    if len(f.get("nome", "")) < 3:
        e["nome"] = "Informe o nome completo."
    if not cpf_cnpj_valido(f.get("cpf", "")):
        e["cpf"] = "CPF ou CNPJ inválido."
    if not telefone_valido(f.get("telefone", "")):
        e["telefone"] = "Telefone com DDD (10 ou 11 dígitos)."
    if not email_valido(f.get("email", "")):
        e["email"] = "E-mail inválido."

    if len(so_digitos(f.get("cep"))) != 8:
        e["cep"] = "CEP com 8 dígitos."
    for campo, rotulo in [("logradouro", "Logradouro"), ("numero", "Número"), ("bairro", "Bairro"),
                          ("cidade", "Cidade")]:
        if not f.get(campo):
            e[campo] = f"{rotulo} obrigatório."
    if f.get("uf") not in UFS:
        e["uf"] = "Selecione a UF."
    if f.get("finalidade") not in FinalidadeImovel.__members__:
        e["finalidade"] = "Selecione a finalidade."

    try:
        vig = int(f.get("vigencia_meses", ""))
        if not 1 <= vig <= 60:
            raise ValueError
    except ValueError:
        e["vigencia_meses"] = "Vigência entre 1 e 60 meses."
    try:
        date.fromisoformat(f.get("inicio_vigencia", ""))
    except ValueError:
        e["inicio_vigencia"] = "Data de início inválida."
    if f.get("indice_reajuste") not in [i.value for i in IndiceReajuste]:
        e["indice_reajuste"] = "Selecione o índice de reajuste."

    for campo, rotulo in COMPONENTES_LOCACAO:
        try:
            parse_moeda(f.get(campo))
        except ValueError:
            e[campo] = f"{rotulo}: valor inválido."
    if "valor_aluguel" not in e and parse_moeda(f.get("valor_aluguel")) <= 0:
        e["valor_aluguel"] = "Informe o valor do aluguel."

    validas = [s for s in f["seguradoras"] if s in Seguradora.__members__]
    # Pretendente pessoa física: seguradoras que só trabalham com pessoa jurídica ficam de fora.
    f["fora_por_pf"] = []
    if len(so_digitos(f.get("cpf", ""))) == 11:
        f["fora_por_pf"] = [s for s in validas if Seguradora(s) in SEGURADORAS_SOMENTE_PJ]
        validas = [s for s in validas if s not in f["fora_por_pf"]]
    if not validas:
        e["seguradoras"] = ("Selecione ao menos uma seguradora que atenda pessoa física."
                            if f["fora_por_pf"] else "Selecione ao menos uma seguradora.")
    f["seguradoras"] = validas
    return f, e


@router.post("/nova", dependencies=[Depends(validar_csrf)])
async def nova(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_operacao)):
    form = await request.form()
    f, erros = _validar(form, usuario, db)
    if erros:
        return render(request, "cotacoes/nova.html", status_code=422, dados=f, erros=erros,
                      **_ctx_form(db, usuario))

    c = Cotacao(
        administradora_id=int(f["administradora_id"]), corretora_id=int(f["corretora_id"]), usuario_id=usuario.id,
        nome=f["nome"], cpf=so_digitos(f["cpf"]), telefone=so_digitos(f["telefone"]), email=f["email"].lower(),
        finalidade=FinalidadeImovel(f["finalidade"]), cep=so_digitos(f["cep"]), logradouro=f["logradouro"],
        numero=f["numero"], complemento=f.get("complemento") or None, bairro=f["bairro"], cidade=f["cidade"],
        uf=f["uf"], vigencia_meses=int(f["vigencia_meses"]), inicio_vigencia=date.fromisoformat(f["inicio_vigencia"]),
        indice_reajuste=IndiceReajuste(f["indice_reajuste"]), observacoes=f.get("observacoes") or None,
        **{campo: parse_moeda(f.get(campo)) for campo, _ in COMPONENTES_LOCACAO},
        **{campo: campo in form for campo, _ in COBERTURAS_OPCIONAIS},
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    # A cotação nasce com os corretores (e percentuais) vinculados à administradora.
    for v in c.administradora.corretores:
        if v.corretor.ativo:
            c.corretores.append(CotacaoCorretor(corretor_id=v.corretor_id, comissao_pct=v.comissao_pct))
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.CRIAR, "Cotacao", c.id,
                        "seguradoras: " + ", ".join(f["seguradoras"]))
    processar_cotacao(db, c, [Seguradora(s) for s in f["seguradoras"]])
    aceitas = len(c.resultados_aceitos)
    aviso = ""
    if f["fora_por_pf"]:
        nomes = ", ".join(Seguradora(s).rotulo for s in f["fora_por_pf"])
        aviso = f" {nomes} não foi consultada: só atende pessoa jurídica."
    flash(request, f"Cotação {c.codigo} processada: {aceitas} de {len(c.resultados)} seguradora(s) aceitaram.{aviso}")
    return RedirectResponse(f"/cotacoes/{c.id}", status_code=303)


# ---------------- detalhe / PDF ----------------

@router.get("/{cotacao_id}")
def detalhe(cotacao_id: int, request: Request, db: Session = Depends(get_db),
            usuario: Usuario = Depends(exigir_operacao)):
    c = _obter_cotacao(db, cotacao_id, usuario)
    auditoria.registrar(db, request, usuario, auditoria.VISUALIZAR, "Cotacao", c.id)
    financeiro, emissao = None, None
    if usuario.perfil in PERFIS_CADASTROS:  # registrar a apólice emitida: operação da Fedcorp
        emissao = dict(hoje=date.today().isoformat(),
                       fim_vigencia=(c.inicio_vigencia + relativedelta(months=c.vigencia_meses)).isoformat())
    if usuario.perfil in PERFIS_FINANCEIRO:  # comissões: só quem tem a área Financeiro
        repasse = comissoes.repasse_cotacao(c)
        financeiro = dict(
            repasse=repasse, comerciais=comissoes.comerciais(db),
            alertas=comissoes.alertas_repasse(db, repasse, [r.seguradora for r in c.resultados]),
            corretores=db.query(Corretor).filter_by(ativo=True).order_by(Corretor.nome).all(),
            hoje=date.today().isoformat(),
            fim_vigencia=(c.inicio_vigencia + relativedelta(months=c.vigencia_meses)).isoformat())
    return render(request, "cotacoes/detalhe.html", c=c, componentes=COMPONENTES_LOCACAO,
                  opcionais=COBERTURAS_OPCIONAIS, financeiro=financeiro, emissao=emissao)


@router.post("/{cotacao_id}/pdf", dependencies=[Depends(validar_csrf)])
async def gerar_pdf(cotacao_id: int, request: Request, db: Session = Depends(get_db),
                    usuario: Usuario = Depends(exigir_operacao)):
    c = _obter_cotacao(db, cotacao_id, usuario)
    if c.anonimizada_em:
        flash(request, "Cotação anonimizada: não é possível gerar PDF.", "erro")
        return RedirectResponse(f"/cotacoes/{c.id}", status_code=303)
    form = await request.form()
    ids = {int(x) for x in form.getlist("resultado_ids") if str(x).isdigit()}
    escolhidos = [r for r in c.resultados if r.id in ids and r.status == StatusResultado.ACEITA]
    if not escolhidos:
        flash(request, "Selecione ao menos uma seguradora que aceitou a cotação.", "erro")
        return RedirectResponse(f"/cotacoes/{c.id}", status_code=303)

    pdf = gerar_pdf_cotacao(c, escolhidos, incluir_demais="incluir_demais" in form, emitido_por=usuario.nome)
    nomes = ", ".join(r.seguradora.rotulo for r in escolhidos)
    doc = Documento(cotacao_id=c.id, tipo=TipoDocumento.COTACAO_PDF, nome_arquivo=nome_arquivo_pdf(c),
                    conteudo=pdf, descricao=f"Cotação — {nomes}", usuario_id=usuario.id)
    db.add(doc)
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.GERAR_PDF, "Cotacao", c.id, f"documento {doc.id}")
    flash(request, f"PDF gerado com {len(escolhidos)} seguradora(s).")
    return RedirectResponse(f"/documentos/{doc.id}/download", status_code=303)


@router.post("/{cotacao_id}/reprocessar", dependencies=[Depends(validar_csrf)])
async def reprocessar(cotacao_id: int, request: Request, db: Session = Depends(get_db),
                      usuario: Usuario = Depends(exigir_operacao)):
    """Reenvia às seguradoras que deram ERRO (ex.: indisponibilidade temporária)."""
    c = _obter_cotacao(db, cotacao_id, usuario)
    com_erro = [r for r in c.resultados if r.status == StatusResultado.ERRO] if not c.anonimizada_em else []
    if not com_erro:
        flash(request, "Nenhuma seguradora com erro para reprocessar.", "erro")
        return RedirectResponse(f"/cotacoes/{c.id}", status_code=303)
    seguradoras = [r.seguradora for r in com_erro]
    for r in com_erro:
        db.delete(r)
    db.flush()
    db.refresh(c)
    processar_cotacao(db, c, seguradoras)
    auditoria.registrar(db, request, usuario, auditoria.REPROCESSAR, "Cotacao", c.id,
                        "seguradoras: " + ", ".join(s.value for s in seguradoras))
    flash(request, f"Reprocessadas: {', '.join(s.rotulo for s in seguradoras)}.")
    return RedirectResponse(f"/cotacoes/{c.id}", status_code=303)


@router.post("/{cotacao_id}/anonimizar", dependencies=[Depends(validar_csrf)])
def anonimizar(cotacao_id: int, request: Request, db: Session = Depends(get_db),
               usuario: Usuario = Depends(exigir_admin)):
    """Exclusão dos dados pessoais a pedido do titular (LGPD, art. 18). Não pode ser desfeita."""
    c = db.get(Cotacao, cotacao_id)
    if not c:
        raise HTTPException(404, "Cotação não encontrada.")
    if c.anonimizada_em:
        flash(request, "Esta cotação já estava anonimizada.", "erro")
    else:
        retencao.anonimizar_cotacao(db, c, usuario, "exclusão manual por administrador", request)
        flash(request, "Dados pessoais e documentos desta cotação foram excluídos.")
    return RedirectResponse(f"/cotacoes/{c.id}", status_code=303)
