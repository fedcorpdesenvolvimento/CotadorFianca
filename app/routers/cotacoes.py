from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile  # é o tipo que request.form() devolve

from ..database import get_db
from ..enums import (
    COBERTURAS_OPCIONAIS, COMPONENTES_LOCACAO, ESTADOS_CIVIS, MULTIPLO_GARANTIA_PADRAO, MULTIPLOS_GARANTIA, UFS, FinalidadeImovel, IndiceReajuste, Perfil,
    PERFIS_CADASTROS, PERFIS_FINANCEIRO, SEGURADORAS_SOMENTE_PJ, Seguradora, StatusCotacao, StatusResultado,
    TipoDocumento,
)
from ..models import (
    Administradora, Contratacao, Corretor, Corretora, Cotacao, CotacaoCorretor, CotacaoResultado, Documento,
    SeguradoraComercial, Usuario,
)
from ..security import administradoras_permitidas, exigir_admin, exigir_operacao, pode_ver_cotacao, validar_csrf
from ..protecao import ArquivoRecusado, conferir, conferir_pdf
from ..protecao.arquivos import JPEG, MIMES, PDF, PNG
from ..config import get_settings
from ..seguradoras import pagamento
from ..seguradoras.registry import faixa_comissao
from ..seguradoras.pottencial import formulario as form_pottencial
from ..seguradoras.too import formulario as form_too
from ..services import acesso, ajustes_seguradora, auditoria, comissoes, email, retencao
from ..services.cotacao_service import (baixar_documento_seguradora, pode_reanalisar, processar_cotacao,
                                        reanalisar_seguradora, recotar_seguradora,
                                        rotulo_documento_seguradora)
from ..services.pdf_cotacao import gerar_pdf_cotacao, nome_arquivo_pdf
from ..templating import flash, render
from .home import SITUACOES, situacao_da_cotacao
from ..validators import (
    cpf_cnpj_valido, email_valido, fmt_cpf_cnpj, fmt_moeda, fmt_telefone, parse_moeda, parse_pct, rotulo_documento,
    so_digitos, telefone_valido,
)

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
        multiplos=MULTIPLOS_GARANTIA, multiplo_padrao=MULTIPLO_GARANTIA_PADRAO,
        pot=form_pottencial, pot_comissao=usuario.perfil in PERFIS_FINANCEIRO,
        pot_estipulante=usuario.perfil != Perfil.CLIENTE, too=form_too,
        too_comissao=_comissao_da_tela(db, usuario, Seguradora.TOO),
    )


def _comissao_da_tela(db: Session, usuario: Usuario, s: Seguradora) -> dict | None:
    """Dados do campo de comissão de uma seguradora (cadastrada e faixa aceita), só para quem pode vê-la."""
    if not _pode_comissao_ajuste(usuario, s):
        return None
    comercial = db.query(SeguradoraComercial).filter_by(seguradora=s).first()
    return {"cadastrada": comercial.comissao_pct if comercial else None, "faixa": faixa_comissao(s)}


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

    f["multiplo_garantia"] = f.get("multiplo_garantia") or str(MULTIPLO_GARANTIA_PADRAO)
    if f["multiplo_garantia"] not in [str(m) for m in MULTIPLOS_GARANTIA]:
        e["multiplo_garantia"] = "Selecione o múltiplo da garantia."
    for campo, rotulo in [("desconto_pct", "Desconto"), ("agravo_pct", "Agravo")]:
        try:
            parse_pct(f.get(campo))
        except ValueError:
            e[campo] = f"{rotulo}: informe um percentual de 0 a 100."
    if not {"desconto_pct", "agravo_pct"} & e.keys() and parse_pct(f.get("desconto_pct")) and parse_pct(f.get("agravo_pct")):
        e["agravo_pct"] = "Informe desconto ou agravo, nunca os dois."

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

    # Campos próprios da Pottencial (fim da tela): só contam se ela for consultada.
    f["parametros_seguradoras"] = {}
    if Seguradora.POTTENCIAL.value in validas:
        params, erros_pot = form_pottencial.ler(f, permite_comissao=usuario.perfil in PERFIS_FINANCEIRO,
                                               permite_estipulante=usuario.perfil != Perfil.CLIENTE)
        e.update(erros_pot)
        if params:
            f["parametros_seguradoras"][Seguradora.POTTENCIAL.value] = params
    # Dados do pretendente para a ficha de crédito da Too: só contam se ela for consultada.
    if Seguradora.TOO.value in validas:
        params, erros_too = form_too.ler(f)
        e.update(erros_too)
        if _pode_comissao_ajuste(usuario, Seguradora.TOO):  # comissão só desta cotação, na Too
            comissao, erro = ajustes_seguradora.ler_comissao(f.get("too_comissao_pct"), Seguradora.TOO,
                                                             faixa_comissao(Seguradora.TOO))
            if erro:
                e["too_comissao_pct"] = erro
            elif comissao:
                params[ajustes_seguradora.CHAVE] = {"comissao_pct": comissao}
        if params:
            f["parametros_seguradoras"][Seguradora.TOO.value] = params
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
        multiplo_garantia=int(f["multiplo_garantia"]), imovel_habitado="imovel_habitado" in form,
        desconto_pct=parse_pct(f.get("desconto_pct")), agravo_pct=parse_pct(f.get("agravo_pct")),
        parametros_seguradoras=f["parametros_seguradoras"] or None,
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
    ajustes = {r.seguradora: ajustes_seguradora.resumo(c, r.seguradora) for r in c.resultados}
    docs_seguradora = {r.id: rotulo for r in c.resultados
                       if not c.anonimizada_em and (rotulo := rotulo_documento_seguradora(r))}
    return render(request, "cotacoes/detalhe.html", c=c, componentes=COMPONENTES_LOCACAO,
                  opcionais=COBERTURAS_OPCIONAIS, financeiro=financeiro, emissao=emissao, ajustes=ajustes,
                  docs_seguradora=docs_seguradora)


@router.post("/{cotacao_id}/seguradoras/{codigo}/documento", dependencies=[Depends(validar_csrf)])
def documento_seguradora(cotacao_id: int, codigo: str, request: Request, db: Session = Depends(get_db),
                         usuario: Usuario = Depends(exigir_operacao)):
    """Baixa da seguradora o documento da proposta (na Pottencial, a minuta enquanto a proposta não existe; na Too,
    o PDF da cotação), guarda em Documentos e entrega o arquivo."""
    c = _obter_cotacao(db, cotacao_id, usuario)
    r = next((x for x in c.resultados if x.seguradora.value == codigo), None)
    if r is None or c.anonimizada_em or not rotulo_documento_seguradora(r):
        raise HTTPException(404, "Documento da seguradora indisponível.")
    try:
        arquivo = baixar_documento_seguradora(db, c, r)
    except Exception as exc:  # noqa: BLE001 — falha da seguradora vira aviso na tela
        flash(request, f"{r.seguradora.rotulo}: não foi possível baixar o documento. {str(exc)[:300]}", "erro")
        return RedirectResponse(f"/cotacoes/{c.id}#seguradora-{codigo}", status_code=303)
    try:  # o mesmo cuidado de um arquivo enviado: PDF de verdade e sem conteúdo ativo
        if arquivo.mime == "application/pdf":
            conferir_pdf(arquivo.conteudo)
        else:
            raise ArquivoRecusado(f"a seguradora mandou um arquivo do tipo {arquivo.mime}, que o portal não aceita.")
    except ArquivoRecusado as exc:
        auditoria.registrar(db, request, usuario, auditoria.BAIXAR, "Cotacao", c.id,
                            f"documento da seguradora {r.seguradora.value} recusado: {str(exc)[:200]}",
                            resultado=auditoria.RECUSADO)
        flash(request, f"{r.seguradora.rotulo}: documento recusado por segurança. {exc}", "erro")
        return RedirectResponse(f"/cotacoes/{c.id}#seguradora-{codigo}", status_code=303)
    doc = Documento(cotacao_id=c.id, tipo=TipoDocumento.PROPOSTA, nome_arquivo=arquivo.nome_arquivo,
                    mime=arquivo.mime, conteudo=arquivo.conteudo, descricao=arquivo.descricao[:300],
                    usuario_id=usuario.id)
    db.add(doc)
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.BAIXAR, "Cotacao", c.id,
                        f"documento da seguradora {r.seguradora.value}; documento {doc.id}")
    return RedirectResponse(f"/documentos/{doc.id}/download", status_code=303)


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


# ---------------- contratação: seguradora escolhida + proprietário ----------------

CAMPOS_ENDERECO = [("logradouro", "Logradouro"), ("numero", "Número"), ("bairro", "Bairro"), ("cidade", "Cidade")]


def _resultado_para_contratar(c: Cotacao, resultado_id: str) -> CotacaoResultado:
    """A seguradora escolhida precisa ter ACEITADO esta cotação; sem escolha, vale a já contratada ou a única aceita."""
    if c.anonimizada_em:
        raise HTTPException(409, "Cotação com os dados pessoais excluídos: não pode ser contratada.")
    if c.apolices:
        raise HTTPException(409, "Esta cotação já tem apólice registrada.")
    aceitos = c.resultados_aceitos
    if str(resultado_id).isdigit():
        escolhido = next((r for r in aceitos if r.id == int(resultado_id)), None)
    elif c.contratacao:
        escolhido = next((r for r in aceitos if r.id == c.contratacao.resultado_id), None)
    else:
        escolhido = aceitos[0] if len(aceitos) == 1 else None
    if escolhido is None:
        raise HTTPException(400, "Escolha, na cotação, uma seguradora que tenha aceitado.")
    return escolhido


def _validar_proprietario(form, c: Cotacao, r: CotacaoResultado) -> tuple[dict, dict]:
    f = {k: str(v).strip() for k, v in form.items()}
    e: dict[str, str] = {}
    # A condição precisa existir na tabela da seguradora escolhida (seguradoras/pagamento.py).
    f["_pagamento"] = pagamento.localizar(r.seguradora, r.premio_total, c.vigencia_meses, f.get("pagamento", ""))
    if f["_pagamento"] is None:
        e["pagamento"] = "Selecione a forma de pagamento e o parcelamento."
    doc = so_digitos(f.get("documento"))
    if not cpf_cnpj_valido(doc):
        e["documento"] = "CPF ou CNPJ inválido."
    if len(f.get("nome", "")) < 3:
        e["nome"] = "Informe o nome completo."
    f["_nascimento"] = None
    if len(doc) == 14:
        f["nascimento"] = ""  # pessoa jurídica não tem data de nascimento
    else:
        try:
            nascimento = date.fromisoformat(f.get("nascimento", ""))
            if not date(1900, 1, 1) <= nascimento <= date.today():
                raise ValueError
            f["_nascimento"] = nascimento
        except ValueError:
            e["nascimento"] = "Informe a data de nascimento."
    if f.get("estado_civil") and f["estado_civil"] not in ESTADOS_CIVIS:
        e["estado_civil"] = "Selecione um estado civil da lista."
    if not email_valido(f.get("email", "")):
        e["email"] = "E-mail inválido."
    if not telefone_valido(f.get("telefone", "")):
        e["telefone"] = "Telefone com DDD (10 ou 11 dígitos)."
    if len(so_digitos(f.get("cep"))) != 8:
        e["cep"] = "CEP com 8 dígitos."
    for campo, rotulo in CAMPOS_ENDERECO:
        if not f.get(campo):
            e[campo] = f"{rotulo} obrigatório."
    if f.get("uf") not in UFS:
        e["uf"] = "Selecione a UF."
    return f, e


def _tela_contratar(request: Request, c: Cotacao, r: CotacaoResultado, dados: dict, erros: dict, status: int = 200):
    return render(request, "cotacoes/contratar.html", status_code=status, c=c, r=r, dados=dados, erros=erros,
                  ufs=UFS, aceitos=c.resultados_aceitos, estados_civis=ESTADOS_CIVIS,
                  pagamentos=pagamento.opcoes(r.seguradora, r.premio_total, c.vigencia_meses))


def _avisar_contratacao(db: Session, request: Request, c: Cotacao, r: CotacaoResultado, k: Contratacao,
                        usuario: Usuario, nova: bool) -> None:
    """E-mail à equipe de fiança com os dados da contratação (EMAIL_CONTRATACAO; vazio = não avisa).

    Leva dados pessoais: vai marcado como sensível, e o conteúdo é apagado da fila depois do envio.
    """
    destino = get_settings().email_contratacao
    if not destino:
        return
    base = acesso.url_do_portal(request)
    fim = c.inicio_vigencia + relativedelta(months=c.vigencia_meses)
    nascimento = k.proprietario_nascimento.strftime("%d/%m/%Y") if k.proprietario_nascimento else ""
    blocos = [
        ("Contratação", [("Cotação", c.codigo), ("Seguradora escolhida", r.seguradora.rotulo),
                         ("Prêmio total", fmt_moeda(r.premio_total)), ("Prêmio mensal", fmt_moeda(r.premio_mensal)),
                         ("Pagamento escolhido", f"{k.pagamento_resumo} (estimativa)"),
                         ("Protocolo na seguradora", r.protocolo or ""),
                         ("Valores simulados", "Sim" if r.simulado else "Não"),
                         ("Imobiliária", c.administradora.nome), ("Solicitada por", f"{usuario.nome} ({usuario.email})")]),
        ("Contrato", [("Vigência", f"{c.inicio_vigencia:%d/%m/%Y} a {fim:%d/%m/%Y} ({c.vigencia_meses} meses)"),
                      ("Total mensal", fmt_moeda(c.total_mensal)), ("Imóvel", c.endereco_completo)]),
        ("Pretendente (locatário)", [("Nome", c.nome), (rotulo_documento(c.cpf), fmt_cpf_cnpj(c.cpf)),
                                     ("E-mail", c.email), ("Telefone", fmt_telefone(c.telefone))]),
        ("Proprietário (locador)", [("Nome", k.proprietario_nome),
                                    (rotulo_documento(k.proprietario_documento), fmt_cpf_cnpj(k.proprietario_documento)),
                                    ("Data de nascimento", nascimento), ("Estado civil", k.proprietario_estado_civil or ""),
                                    ("E-mail", k.proprietario_email), ("Telefone", fmt_telefone(k.proprietario_telefone)),
                                    ("Endereço", k.endereco_completo)]),
    ]
    titulo = f"Contratação {'confirmada' if nova else 'alterada'}: {c.codigo} · {r.seguradora.rotulo}"
    email.enfileirar(db, destino, titulo, email.email_contratacao(titulo, blocos, f"{base}/cotacoes/{c.id}", base),
                     usuario.id, sensivel=True)


@router.get("/{cotacao_id}/contratar")
def contratar_form(cotacao_id: int, request: Request, resultado_id: str = "", db: Session = Depends(get_db),
                   usuario: Usuario = Depends(exigir_operacao)):
    """Segunda tela: depois de escolher a seguradora, os dados do proprietário para finalizar o seguro."""
    c = _obter_cotacao(db, cotacao_id, usuario)
    r = _resultado_para_contratar(c, resultado_id)
    dados, k = {}, c.contratacao
    if k:
        auditoria.registrar(db, request, usuario, auditoria.VISUALIZAR, "Contratacao", k.id)
        dados = dict(documento=fmt_cpf_cnpj(k.proprietario_documento), nome=k.proprietario_nome,
                     nascimento=k.proprietario_nascimento.isoformat() if k.proprietario_nascimento else "",
                     email=k.proprietario_email, telefone=k.proprietario_telefone, cep=k.cep,
                     estado_civil=k.proprietario_estado_civil or "",
                     # trocou de seguradora: a condição antiga pode não existir na nova
                     pagamento=f"{k.forma_pagamento}:{k.parcelas}" if k.resultado_id == r.id and k.parcelas else "",
                     logradouro=k.logradouro, numero=k.numero, complemento=k.complemento or "", bairro=k.bairro,
                     cidade=k.cidade, uf=k.uf)
    return _tela_contratar(request, c, r, dados, {})


@router.post("/{cotacao_id}/contratar", dependencies=[Depends(validar_csrf)])
async def contratar(cotacao_id: int, request: Request, db: Session = Depends(get_db),
                    usuario: Usuario = Depends(exigir_operacao)):
    c = _obter_cotacao(db, cotacao_id, usuario)
    form = await request.form()
    r = _resultado_para_contratar(c, str(form.get("resultado_id") or ""))
    f, erros = _validar_proprietario(form, c, r)
    if erros:
        return _tela_contratar(request, c, r, f, erros, 422)
    nova = c.contratacao is None
    k = c.contratacao or Contratacao(cotacao_id=c.id)
    k.resultado_id, k.usuario_id = r.id, usuario.id
    k.proprietario_nome, k.proprietario_documento = f["nome"], so_digitos(f["documento"])
    k.proprietario_nascimento, k.proprietario_email = f["_nascimento"], f["email"].lower()
    k.proprietario_telefone, k.cep = so_digitos(f["telefone"]), so_digitos(f["cep"])
    k.logradouro, k.numero, k.complemento = f["logradouro"], f["numero"], f.get("complemento") or None
    k.bairro, k.cidade, k.uf = f["bairro"], f["cidade"], f["uf"]
    k.proprietario_estado_civil = f.get("estado_civil") or None
    k.forma_pagamento, k.parcelas = f["_pagamento"].forma, f["_pagamento"].parcelas
    k.desconto_pagamento_pct = f["_pagamento"].desconto_pct
    if nova:
        c.contratacao = k
    db.flush()
    _avisar_contratacao(db, request, c, r, k, usuario, nova)  # na mesma transação da contratação
    # A trilha registra a seguradora escolhida, nunca os dados do proprietário.
    auditoria.registrar(db, request, usuario, auditoria.CRIAR if nova else auditoria.ALTERAR, "Contratacao", k.id,
                        f"cotação {c.id}; {r.seguradora.value}")
    db.commit()
    flash(request, f"Contratação da cotação {c.codigo} com a {r.seguradora.rotulo} "
                   f"{'solicitada' if nova else 'atualizada'}. Falta registrar a apólice emitida.")
    return RedirectResponse(f"/cotacoes/{c.id}", status_code=303)


# ---------------- proposta (consulta completa) e observações ----------------

ROTULOS_RESULTADO = {StatusResultado.ACEITA: "Pré-aprovado", StatusResultado.RECUSADA: "Recusado",
                     StatusResultado.EM_ANALISE: "Em análise", StatusResultado.ERRO: "Erro na consulta"}


def _janela(request: Request, parcial: str, titulo: str, **ctx):
    """O painel pede só o miolo (cabeçalho X-Requested-With) e mostra em janela; aberto direto, vira página."""
    if request.headers.get("x-requested-with") == "fetch":
        return render(request, parcial, **ctx)
    return render(request, "cotacoes/janela.html", parcial=parcial, titulo=titulo, **ctx)


def dados_proposta(c: Cotacao, usuario: Usuario, hoje: date) -> dict:
    """Tudo o que a consulta da proposta mostra, já calculado."""
    situacao = situacao_da_cotacao(c, hoje)
    rotulo, cor = next((r, cor) for codigo, r, cor in SITUACOES if codigo == situacao)
    apolice = c.apolices[-1] if c.apolices else None
    seguradoras = []
    for r in c.resultados:
        da_seguradora = next((a for a in reversed(c.apolices) if a.seguradora == r.seguradora), None)
        status = ROTULOS_RESULTADO[r.status]
        if da_seguradora:
            fim = da_seguradora.fim_vigencia
            status = "Vigente" if fim is None or fim >= hoje else "Vencido"
        elif c.contratacao and c.contratacao.resultado_id == r.id:
            status = "Contratação solicitada"
        elif (r.status == StatusResultado.ACEITA and r.validade_dias
              and c.criado_em.date() + timedelta(days=r.validade_dias) < hoje):
            status = "Expirado"
        parcelas = None
        if da_seguradora is None and r.premio_total and r.parcelas_max:
            parcela = (r.premio_total / r.parcelas_max).quantize(Decimal("0.01"))
            parcelas = f"até {r.parcelas_max} x R$ {parcela:.2f}".replace(".", ",")
        seguradoras.append(dict(
            nome=r.seguradora.rotulo, status=status, protocolo=r.protocolo, simulado=r.simulado, lmi=r.lmi_total,
            valor_total=da_seguradora.premio_total if da_seguradora else r.premio_total, parcelas=parcelas,
            apolice=da_seguradora.numero if da_seguradora else None,
            mensagem=r.mensagem if r.status != StatusResultado.ACEITA else None))
    resultado_contratado = next((r for r in c.resultados if apolice and r.seguradora == apolice.seguradora), None)
    itens = apolice.itens if apolice else []
    abertas = [i.vencimento for i in itens if not i.paga_em]
    return dict(
        c=c, situacao=situacao, rotulo=rotulo, cor=cor, apolice=apolice, seguradoras=seguradoras,
        tipo="RENOVAÇÃO" if apolice and apolice.renovacao_de_id else "NOVO",
        inicio=(apolice.inicio_vigencia if apolice and apolice.inicio_vigencia else c.inicio_vigencia),
        fim=(apolice.fim_vigencia if apolice and apolice.fim_vigencia
             else c.inicio_vigencia + relativedelta(months=c.vigencia_meses)),
        protocolo=resultado_contratado.protocolo if resultado_contratado else None,
        valor_parcela=itens[0].valor if itens else None, pagas=sum(1 for i in itens if i.paga_em),
        proximo=min(abertas) if abertas else None,
        contratacao=c.contratacao,
        # comissão: só para quem tem a área Financeiro
        comissao_pct=(apolice.comissao_seguradora_pct if apolice and usuario.perfil in PERFIS_FINANCEIRO else None),
    )


@router.get("/{cotacao_id}/proposta")
def proposta(cotacao_id: int, request: Request, db: Session = Depends(get_db),
             usuario: Usuario = Depends(exigir_operacao)):
    """Consulta com todos os dados da proposta: seguradoras, seguro, coberturas, pretendente e pagamento."""
    c = _obter_cotacao(db, cotacao_id, usuario)
    auditoria.registrar(db, request, usuario, auditoria.VISUALIZAR, "Cotacao", c.id, "proposta")
    return _janela(request, "cotacoes/_proposta.html", f"Visualizar proposta {c.codigo}",
                   prop=dados_proposta(c, usuario, date.today()),
                   componentes=COMPONENTES_LOCACAO, opcionais=COBERTURAS_OPCIONAIS)


@router.get("/{cotacao_id}/observacoes")
def observacoes_form(cotacao_id: int, request: Request, voltar: str = "/", db: Session = Depends(get_db),
                     usuario: Usuario = Depends(exigir_operacao)):
    c = _obter_cotacao(db, cotacao_id, usuario)
    auditoria.registrar(db, request, usuario, auditoria.VISUALIZAR, "Cotacao", c.id, "observações")
    return _janela(request, "cotacoes/_observacoes.html", f"Observações da cotação {c.codigo}", c=c, voltar=voltar)


@router.post("/{cotacao_id}/observacoes", dependencies=[Depends(validar_csrf)])
async def observacoes_salvar(cotacao_id: int, request: Request, db: Session = Depends(get_db),
                             usuario: Usuario = Depends(exigir_operacao)):
    c = _obter_cotacao(db, cotacao_id, usuario)
    f = await request.form()
    voltar = str(f.get("voltar") or "/")
    destino = RedirectResponse(voltar if voltar.startswith("/") and not voltar.startswith("//") else "/",
                               status_code=303)
    if c.anonimizada_em:
        flash(request, "Cotação com os dados pessoais excluídos: as observações não podem ser alteradas.", "erro")
        return destino
    c.observacoes = str(f.get("observacoes") or "").strip()[:2000] or None
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "Cotacao", c.id, "observações")
    db.commit()
    flash(request, f"Observações da cotação {c.codigo} salvas.")
    return destino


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


# ---------------- alterar as condições de UMA seguradora e cotar só ela de novo ----------------

def _resultado_para_ajustar(c: Cotacao, codigo: str) -> CotacaoResultado:
    r = next((r for r in c.resultados if r.seguradora.value == codigo), None)
    if r is None:
        raise HTTPException(404, "Seguradora não consultada nesta cotação.")
    if c.anonimizada_em:
        raise HTTPException(409, "Cotação com os dados pessoais excluídos: não pode ser cotada de novo.")
    if c.apolices:
        raise HTTPException(409, "Esta cotação já tem apólice registrada: não pode ser cotada de novo.")
    if c.contratacao and c.contratacao.resultado_id == r.id:
        raise HTTPException(409, f"Já há contratação solicitada com a {r.seguradora.rotulo}: "
                                 "altere os dados da contratação em vez de cotar de novo.")
    return r


def _pode_comissao_ajuste(usuario: Usuario, s: Seguradora) -> bool:
    """Comissão por seguradora no "Alterar e cotar": informação comercial, só perfis com Financeiro.
    Na Pottencial ela fica no bloco próprio da seguradora."""
    return usuario.perfil in PERFIS_FINANCEIRO and s != Seguradora.POTTENCIAL


def _tela_ajustar(request: Request, c: Cotacao, r: CotacaoResultado, usuario: Usuario, dados: dict,
                  erros: dict, status: int = 200, db: Session | None = None):
    comissao = _comissao_da_tela(db, usuario, r.seguradora) if db else None
    return render(request, "cotacoes/ajustar.html", status_code=status, c=c, r=r, dados=dados, erros=erros,
                  comissao=comissao, reanalise=pode_reanalisar(r), reanalise_max=(MAX_ANEXOS_REANALISE,
                                                                                    MAX_ANEXO_REANALISE // 2**20),
                  multiplos=MULTIPLOS_GARANTIA, opcionais=COBERTURAS_OPCIONAIS, pot=form_pottencial,
                  pot_comissao=usuario.perfil in PERFIS_FINANCEIRO, pot_estipulante=usuario.perfil != Perfil.CLIENTE,
                  e_pottencial=r.seguradora == Seguradora.POTTENCIAL, too=form_too,
                  e_too=r.seguradora == Seguradora.TOO)


@router.get("/{cotacao_id}/seguradoras/{codigo}/alterar")
def ajustar_form(cotacao_id: int, codigo: str, request: Request, db: Session = Depends(get_db),
                 usuario: Usuario = Depends(exigir_operacao)):
    c = _obter_cotacao(db, cotacao_id, usuario)
    r = _resultado_para_ajustar(c, codigo)
    return _tela_ajustar(request, c, r, usuario, _dados_ajuste(c, r, usuario), {}, db=db)


def _dados_ajuste(c: Cotacao, r: CotacaoResultado, usuario: Usuario) -> dict:
    """Valores atuais das condições da seguradora, para preencher a tela do "Alterar e cotar"."""
    v = ajustes_seguradora.valores(c, r.seguradora)
    dados = {"multiplo_garantia": str(v["multiplo_garantia"]),
             "desconto_pct": fmt_pct_campo(v["desconto_pct"]), "agravo_pct": fmt_pct_campo(v["agravo_pct"]),
             **{campo: v[campo] for campo in ajustes_seguradora.CAMPOS_BOOL}}
    if _pode_comissao_ajuste(usuario, r.seguradora):
        atual = ajustes_seguradora.ajustes(c, r.seguradora).get("comissao_pct")
        dados["comissao_pct"] = fmt_pct_campo(Decimal(str(atual))) if atual else ""
    if r.seguradora == Seguradora.POTTENCIAL:
        params = dict((c.parametros_seguradoras or {}).get(r.seguradora.value) or {})
        params.pop(ajustes_seguradora.CHAVE, None)
        if usuario.perfil not in PERFIS_FINANCEIRO:
            params.pop("comissao_pct", None)
        if usuario.perfil == Perfil.CLIENTE:
            params.pop("estipulante_cnpj", None)
        dados |= {form_pottencial.PREFIXO + k: v for k, v in params.items()}
    elif r.seguradora == Seguradora.TOO:
        params = dict((c.parametros_seguradoras or {}).get(r.seguradora.value) or {})
        params.pop(ajustes_seguradora.CHAVE, None)
        if params.get("renda_mensal"):
            params["renda_mensal"] = f"{Decimal(params['renda_mensal']):.2f}".replace(".", ",")
        dados |= {form_too.PREFIXO + k: v for k, v in params.items()}
    return dados


def fmt_pct_campo(valor: Decimal) -> str:
    return "" if not valor else f"{valor:.2f}".replace(".", ",")


@router.post("/{cotacao_id}/seguradoras/{codigo}/alterar", dependencies=[Depends(validar_csrf)])
async def ajustar(cotacao_id: int, codigo: str, request: Request, db: Session = Depends(get_db),
                  usuario: Usuario = Depends(exigir_operacao)):
    c = _obter_cotacao(db, cotacao_id, usuario)
    r = _resultado_para_ajustar(c, codigo)
    form = await request.form()
    s = r.seguradora
    params = dict((c.parametros_seguradoras or {}).get(s.value) or {})

    if form.get("acao") == "restaurar":  # volta às condições da cotação (mantém os campos da Pottencial)
        params.pop(ajustes_seguradora.CHAVE, None)
    else:
        novos, erros = ajustes_seguradora.ler(form, c, s, permite_comissao=_pode_comissao_ajuste(usuario, s),
                                              faixa_comissao=faixa_comissao(s))
        if s == Seguradora.POTTENCIAL:
            pode_comissao, pode_estipulante = usuario.perfil in PERFIS_FINANCEIRO, usuario.perfil != Perfil.CLIENTE
            pot, erros_pot = form_pottencial.ler({k: str(v).strip() for k, v in form.items()},
                                                 permite_comissao=pode_comissao, permite_estipulante=pode_estipulante)
            erros |= erros_pot
            # O que o perfil não vê (comissão, estipulante) continua como estava.
            preservar = [k for k, pode in (("comissao_pct", pode_comissao), ("estipulante_cnpj", pode_estipulante))
                         if not pode and k in params]
            params = {**pot, **{k: params[k] for k in preservar}}
        elif s == Seguradora.TOO:
            too, erros_too = form_too.ler({k: str(v).strip() for k, v in form.items()})
            erros |= erros_too
            params = too
        if erros:
            dados = {k: str(v).strip() for k, v in form.items()}
            return _tela_ajustar(request, c, r, usuario, dados, erros, status=422, db=db)
        params.pop(ajustes_seguradora.CHAVE, None)
        if novos:
            params[ajustes_seguradora.CHAVE] = novos

    todos = dict(c.parametros_seguradoras or {})  # dicionário novo: o SQLAlchemy só grava JSON reatribuído
    if params:
        todos[s.value] = params
    else:
        todos.pop(s.value, None)
    c.parametros_seguradoras = todos or None
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.ALTERAR, "Cotacao", c.id,
                        f"condições da seguradora {s.value}")
    recotar_seguradora(db, c, r)
    auditoria.registrar(db, request, usuario, auditoria.REPROCESSAR, "Cotacao", c.id, f"seguradoras: {s.value}")
    situacao = r.status.value.replace("_", " ").lower()
    flash(request, f"{s.rotulo} cotada de novo: {situacao}.", "ok" if r.status != StatusResultado.ERRO else "erro")
    return RedirectResponse(f"/cotacoes/{c.id}#seguradora-{s.value}", status_code=303)


MAX_ANEXOS_REANALISE = 5
MAX_ANEXO_REANALISE = 5 * 1024 * 1024   # por arquivo; vão em base64 no corpo da chamada à seguradora
TIPOS_ANEXO_REANALISE = {PDF, PNG, JPEG}


@router.post("/{cotacao_id}/seguradoras/{codigo}/reanalise", dependencies=[Depends(validar_csrf)])
async def reanalise(cotacao_id: int, codigo: str, request: Request, db: Session = Depends(get_db),
                    usuario: Usuario = Depends(exigir_operacao)):
    """Reanálise de cotação recusada na seguradora (hoje a Pottencial): mesma cotação, com justificativa e anexos."""
    c = _obter_cotacao(db, cotacao_id, usuario)
    r = _resultado_para_ajustar(c, codigo)
    if not pode_reanalisar(r):
        raise HTTPException(409, f"Reanálise indisponível: só para resposta real recusada da {r.seguradora.rotulo} "
                                 "com número de cotação.")
    form = await request.form()
    justificativa = str(form.get("reanalise_justificativa") or "").strip()
    erros: dict = {}
    if not 10 <= len(justificativa) <= 1000:
        erros["reanalise_justificativa"] = "Explique o motivo do pedido (de 10 a 1.000 caracteres)."
    arquivos = [a for a in form.getlist("reanalise_anexos") if isinstance(a, UploadFile) and a.filename]
    anexos: list[tuple[str, bytes, str]] = []
    if len(arquivos) > MAX_ANEXOS_REANALISE:
        erros["reanalise_anexos"] = f"Envie no máximo {MAX_ANEXOS_REANALISE} arquivos."
    else:
        for arquivo in arquivos:
            conteudo = await arquivo.read(MAX_ANEXO_REANALISE + 1)
            try:  # tipo pelo conteúdo real, nunca pelo que o navegador informa (app/protecao/arquivos.py)
                real = conferir(arquivo.filename, conteudo, TIPOS_ANEXO_REANALISE, MAX_ANEXO_REANALISE)
            except ArquivoRecusado as exc:
                erros["reanalise_anexos"] = f"{arquivo.filename[:80]}: {exc}"
                auditoria.registrar(db, request, usuario, auditoria.CRIAR, "Documento", None,
                                    f"cotação {c.id}; anexo de reanálise recusado: {str(exc)[:200]}",
                                    resultado=auditoria.RECUSADO)
                break
            anexos.append((arquivo.filename[:200], conteudo, MIMES[real]))
    if erros:
        dados = _dados_ajuste(c, r, usuario) | {"reanalise_justificativa": justificativa}
        return _tela_ajustar(request, c, r, usuario, dados, erros, status=422, db=db)

    try:
        reanalisar_seguradora(db, c, r, justificativa, [(nome, conteudo) for nome, conteudo, _ in anexos])
    except RuntimeError as exc:
        db.rollback()
        auditoria.registrar(db, request, usuario, auditoria.REPROCESSAR, "Cotacao", c.id,
                            f"reanálise na seguradora {r.seguradora.value}: falha", resultado=auditoria.FALHA)
        flash(request, f"A {r.seguradora.rotulo} não aceitou o pedido de reanálise: {exc}", "erro")
        return RedirectResponse(f"/cotacoes/{c.id}#seguradora-{r.seguradora.value}", status_code=303)

    # Cópia dos anexos enviados, em Documentos (apagados junto com os dados pessoais da cotação).
    for nome, conteudo, mime in anexos:
        db.add(Documento(cotacao_id=c.id, tipo=TipoDocumento.OUTRO, nome_arquivo=nome, mime=mime, conteudo=conteudo,
                         descricao=f"Anexo do pedido de reanálise na {r.seguradora.rotulo}", usuario_id=usuario.id))
    db.commit()
    auditoria.registrar(db, request, usuario, auditoria.REPROCESSAR, "Cotacao", c.id,
                        f"reanálise pedida à seguradora {r.seguradora.value}; {len(anexos)} anexo(s)")
    situacao = r.status.value.replace("_", " ").lower()
    flash(request, f"Reanálise pedida à {r.seguradora.rotulo}: {situacao}.")
    return RedirectResponse(f"/cotacoes/{c.id}#seguradora-{r.seguradora.value}", status_code=303)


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
