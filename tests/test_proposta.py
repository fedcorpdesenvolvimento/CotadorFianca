"""Consulta da proposta (janela do painel) e observações da cotação."""

from decimal import Decimal

from app.database import SessionLocal
from app.models import Apolice, Auditoria, Cotacao
from app.validators import fmt_moeda

from .conftest import COTACAO_VALIDA, csrf, login

SO_MIOLO = {"X-Requested-With": "fetch"}


def _nova(client, **extra) -> int:
    r = client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, seguradoras=["TOO", "PORTO"], **extra,
                                                csrf_token=csrf(client, "/cotacoes/nova")), follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def test_painel_tem_visualizar_proposta_e_menu_de_opcoes(client):
    login(client, "cliente@demo.local")
    cot_id = _nova(client)
    html = client.get("/").text
    assert f'href="/cotacoes/{cot_id}/proposta" data-janela="Visualizar proposta"' in html
    assert f'href="/cotacoes/{cot_id}/observacoes" data-janela="Observações"' in html
    assert f'href="/cotacoes/{cot_id}#documentos"' in html and 'id="janela"' in html
    assert 'id="documentos"' in client.get(f"/cotacoes/{cot_id}").text


def test_proposta_traz_todos_os_dados_em_janela_e_em_pagina(client):
    login(client, "cliente@demo.local")
    cot_id = _nova(client, observacoes="ligar depois das 14h", desconto_pct="5")
    miolo = client.get(f"/cotacoes/{cot_id}/proposta", headers=SO_MIOLO).text
    assert "<html" not in miolo  # só o conteúdo, para a janela
    for trecho in ("Seguro fiança residencial", "Cód. fiança", "Dados da imobiliária", "Seguradora(s)", "Too Seguros",
                   "Porto Seguro", "Dados do seguro", "30 meses", "IGP-M", "Coberturas", "R$ 2.500,00", "Valor condomínio",
                   "Danos ao imóvel", "Desconto pedido", "Imóvel", "Av. Paulista", "Dados do pretendente",
                   "MARIA DA SILVA", "529.982.247-25", "maria@example.com", "ligar depois das 14h",
                   "30 vezes o valor mensal", "NOVO"):
        assert trecho in miolo, trecho
    assert "Dados do pagamento" not in miolo and "Percentual de comissão" not in miolo  # sem apólice ainda
    pagina = client.get(f"/cotacoes/{cot_id}/proposta").text
    assert "<html" in pagina and "Visualizar proposta COT-" in pagina and "Voltar ao painel" in pagina
    with SessionLocal() as db:
        ultimo = db.query(Auditoria).filter_by(entidade="Cotacao", entidade_id=cot_id).order_by(Auditoria.id.desc()).first()
        assert ultimo.acao == "VISUALIZAR" and ultimo.detalhe == "proposta"
    assert client.get("/cotacoes/999999/proposta").status_code == 404


def test_proposta_com_apolice_mostra_pagamento_e_comissao_so_para_o_financeiro(client):
    login(client, "cliente@demo.local")
    cot_id = _nova(client)
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    login(client, "admin@demo.local")
    with SessionLocal() as db:
        resultado = db.get(Cotacao, cot_id).resultados_aceitos[0]
        resultado_id, seguradora = resultado.id, resultado.seguradora.rotulo
    r = client.post(f"/cotacoes/{cot_id}/apolice", data={
        "resultado_id": str(resultado_id), "numero": "AP-PROP-1", "parcelas": "10", "primeiro_vencimento": "2027-01-10",
        "premio_total": "3.000,00", "premio_liquido": "2.800,00", "inicio_vigencia": "2027-01-01",
        "fim_vigencia": "2029-07-01", "csrf_token": csrf(client, f"/cotacoes/{cot_id}")})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        apolice = db.query(Apolice).filter_by(numero="AP-PROP-1").one()
        parcela = fmt_moeda(apolice.itens[0].valor)
        apolice.comissao_seguradora_pct = Decimal("20.00")
        db.commit()
    miolo = client.get(f"/cotacoes/{cot_id}/proposta", headers=SO_MIOLO).text
    for trecho in ("VIGENTE", "AP-PROP-1", seguradora, "Dados do pagamento", "Quantidade de parcelas", parcela,
                   "0 de 10", "10/01/2027", "01/07/2029", "Percentual de comissão", "20,00"):
        assert trecho in miolo, trecho
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    login(client, "cliente@demo.local")
    miolo = client.get(f"/cotacoes/{cot_id}/proposta", headers=SO_MIOLO).text
    assert "Dados do pagamento" in miolo and "Percentual de comissão" not in miolo


def test_observacoes_pela_janela(client):
    login(client, "cliente@demo.local")
    cot_id = _nova(client)
    miolo = client.get(f"/cotacoes/{cot_id}/observacoes", headers=SO_MIOLO).text
    assert "<html" not in miolo and f'action="/cotacoes/{cot_id}/observacoes"' in miolo
    token = csrf(client, "/")
    assert client.post(f"/cotacoes/{cot_id}/observacoes", data={"observacoes": "x"}).status_code == 400  # sem CSRF
    r = client.post(f"/cotacoes/{cot_id}/observacoes", follow_redirects=False,
                    data={"observacoes": "  aguardando contrato assinado  ", "voltar": "//fora.example", "csrf_token": token})
    assert r.status_code == 303 and r.headers["location"] == "/"  # nunca redireciona para fora do portal
    with SessionLocal() as db:
        assert db.get(Cotacao, cot_id).observacoes == "aguardando contrato assinado"
        ultimo = db.query(Auditoria).filter_by(entidade="Cotacao", entidade_id=cot_id).order_by(Auditoria.id.desc()).first()
        assert ultimo.acao == "ALTERAR" and "contrato" not in (ultimo.detalhe or "")  # a trilha não guarda o texto
    assert "aguardando contrato assinado" in client.get(f"/cotacoes/{cot_id}/proposta", headers=SO_MIOLO).text


def test_financeiro_nao_abre_a_proposta(client):
    login(client, "financeiro@demo.local")
    assert client.get("/cotacoes/1/proposta").status_code == 403
    assert client.get("/cotacoes/1/observacoes").status_code == 403
