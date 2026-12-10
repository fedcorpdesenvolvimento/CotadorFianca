"""Download do documento da seguradora (proposta / minuta / PDF da cotação) a partir do card do resultado."""

import base64
from dataclasses import replace

import pytest
import responses

from app.database import SessionLocal
from app.enums import Seguradora, StatusResultado, TipoDocumento
from app.models import Cotacao, Documento
from app.routers import cotacoes as rotas_cotacoes
from app.seguradoras.base import CredencialConexao, DocumentoSeguradora
from app.seguradoras.documentos import extrair_pdf
from app.seguradoras.pottencial import PottencialAdapter, PottencialErro, cliente
from app.seguradoras.too import TooAdapter
from app.seguradoras.too import adapter as too_adapter

from .conftest import COTACAO_VALIDA, csrf, login
from .test_pottencial import BASE, CRED, PEDIDO, QUOTE_ID, _token
from .test_too_cotacao import CPF, UAT, _cred, _pedido
from .test_too_cotacao import _token as _token_too

PDF = b"%PDF-1.4\n% documento de teste\n" + b"x" * 300


@pytest.fixture(autouse=True)
def _limpa():
    cliente._tokens.clear()
    too_adapter._tokens.clear()
    yield
    cliente._tokens.clear()
    too_adapter._tokens.clear()


def test_extrai_pdf_binario_ou_base64_dentro_do_json():
    assert extrair_pdf(PDF) == PDF
    b64 = base64.b64encode(PDF).decode()
    assert extrair_pdf(f'{{"arquivo": {{"conteudo": "{b64}"}}}}'.encode()) == PDF
    assert extrair_pdf({"pdf": "data:application/pdf;base64," + b64}) == PDF
    with pytest.raises(ValueError, match="sem PDF"):
        extrair_pdf(b'{"mensagem": "ok"}')
    with pytest.raises(ValueError, match="não é PDF"):
        extrair_pdf(b"\x89PNG....")


@responses.activate
def test_pottencial_baixa_a_minuta_da_cotacao_e_depois_a_proposta():
    _token()
    minuta = responses.get(f"{BASE}/insurance/v1/fianca-locaticia/quotes/{QUOTE_ID}/draft", body=PDF,
                           content_type="application/pdf")
    doc = PottencialAdapter().documento_proposta(PEDIDO, CRED, QUOTE_ID, {"quoteId": QUOTE_ID})
    assert isinstance(doc, DocumentoSeguradora) and doc.conteudo == PDF
    assert doc.nome_arquivo == f"pottencial-minuta-{QUOTE_ID}.pdf" and "Minuta" in doc.descricao
    assert minuta.calls[0].request.headers["Accept"].startswith("application/pdf")

    responses.get(f"{BASE}/insurance/v1/fianca-locaticia/proposals/P-9/document", body=PDF,
                  content_type="application/pdf")
    doc = PottencialAdapter().documento_proposta(PEDIDO, CRED, QUOTE_ID, {"proposalId": "P-9"})
    assert doc.nome_arquivo == "pottencial-proposta-P-9.pdf"


@responses.activate
def test_pottencial_sem_documento_explica_o_erro():
    _token()
    responses.get(f"{BASE}/insurance/v1/fianca-locaticia/quotes/{QUOTE_ID}/draft", status=404, json={})
    with pytest.raises(PottencialErro, match="não encontrado"):
        PottencialAdapter().documento_proposta(PEDIDO, CRED, QUOTE_ID, {})


@responses.activate
def test_too_baixa_o_pdf_da_cotacao_em_base64():
    _token_too()
    rota = responses.post(f"{UAT}/fianca/proposta/cotacao/2095172/pdf",
                          json={"cotacao": base64.b64encode(PDF).decode()})
    doc = TooAdapter().documento_proposta(_pedido(), _cred(), "4321/2095172", {})
    assert doc.conteudo == PDF and doc.nome_arquivo == "too-cotacao-2095172.pdf"
    assert b'"numeroFicha": 4321' in rota.calls[0].request.body

    responses.get(f"{UAT}/fianca/proposta/cotacao/2095172/pdf", body=PDF, content_type="application/pdf")
    doc = TooAdapter().documento_proposta(_pedido(), _cred(pdf_cotacao="get"), "4321/2095172", {})
    assert doc.conteudo == PDF


def test_too_sem_cotacao_ainda_nao_tem_documento():
    with pytest.raises(Exception, match="ainda não cotou"):
        TooAdapter().documento_proposta(_pedido(), _cred(), "4321", {})


def _cotacao_real_aceita(client) -> tuple[int, int]:
    """Cotação simulada em que a Pottencial passa a constar como resposta real aceita (com protocolo)."""
    r = client.post("/cotacoes/nova", follow_redirects=False,
                    data=dict(COTACAO_VALIDA, seguradoras=["POTTENCIAL"], csrf_token=csrf(client, "/cotacoes/nova")))
    cot_id = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        res = db.get(Cotacao, cot_id).resultados[0]
        res.status, res.simulado, res.protocolo = StatusResultado.ACEITA, False, QUOTE_ID
        res.premio_total = res.premio_total or 1000
        res.premio_mensal = res.premio_mensal or 100
        db.commit()
        return cot_id, res.id


def test_botao_no_card_baixa_e_guarda_em_documentos(client, monkeypatch):
    login(client, "cliente@demo.local")
    cot_id, _ = _cotacao_real_aceita(client)
    tela = client.get(f"/cotacoes/{cot_id}").text
    assert "Proposta da seguradora (PDF)" in tela
    assert f'formaction="/cotacoes/{cot_id}/seguradoras/POTTENCIAL/documento"' in tela

    monkeypatch.setattr(rotas_cotacoes, "baixar_documento_seguradora",
                        lambda db, c, r: DocumentoSeguradora("pottencial-minuta-x.pdf", PDF, "Minuta da Pottencial"))
    r = client.post(f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/documento", follow_redirects=False,
                    data={"csrf_token": csrf(client, f"/cotacoes/{cot_id}")})
    assert r.status_code == 303 and r.headers["location"].startswith("/documentos/")
    with SessionLocal() as db:
        doc = db.query(Documento).filter_by(cotacao_id=cot_id, tipo=TipoDocumento.PROPOSTA).one()
        assert doc.conteudo == PDF and doc.nome_arquivo == "pottencial-minuta-x.pdf"
    assert client.get(r.headers["location"]).content == PDF


def test_falha_da_seguradora_vira_aviso_e_simulado_nao_tem_botao(client, monkeypatch):
    login(client, "cliente@demo.local")
    cot_id, _ = _cotacao_real_aceita(client)

    def falha(db, c, r):
        raise PottencialErro("Registro não encontrado na Pottencial.")
    monkeypatch.setattr(rotas_cotacoes, "baixar_documento_seguradora", falha)
    r = client.post(f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/documento",
                    data={"csrf_token": csrf(client, f"/cotacoes/{cot_id}")})
    assert "não foi possível baixar o documento" in r.text

    with SessionLocal() as db:
        db.get(Cotacao, cot_id).resultados[0].simulado = True
        db.commit()
    assert "Proposta da seguradora (PDF)" not in client.get(f"/cotacoes/{cot_id}").text
    r = client.post(f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/documento", follow_redirects=False,
                    data={"csrf_token": csrf(client, f"/cotacoes/{cot_id}")})
    assert r.status_code == 404
