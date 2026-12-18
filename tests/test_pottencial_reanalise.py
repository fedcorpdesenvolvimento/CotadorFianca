"""Pottencial: reanálise de cotação recusada (mesma cotação, justificativa e anexos), pela API e pela tela."""

import base64
import json

import pytest
import responses

from app.database import SessionLocal
from app.enums import Seguradora, StatusResultado, TipoDocumento
from app.models import Cotacao, CotacaoResultado, Documento
from app.seguradoras.base import RespostaCotacao
from app.seguradoras.pottencial import PottencialAdapter, PottencialErro, cliente

from .conftest import csrf, login
from .test_ajustes_seguradora import _criar
from .test_pottencial import BASE, CRED, PEDIDO, QUOTE_ID, _token

REANALISE = f"{BASE}/insurance/v1/fianca-locaticia/quotes/reanalysis"
PDF = b"%PDF-1.4\n% comprovante de teste\n" + b"x" * 300


@pytest.fixture(autouse=True)
def _sem_token_guardado():
    cliente._tokens.clear()
    yield
    cliente._tokens.clear()


# ---------- adapter ----------

@responses.activate
def test_reanalise_envia_a_mesma_cotacao_com_justificativa_e_anexos():
    _token()
    responses.add(responses.POST, REANALISE, json={"quoteId": QUOTE_ID, "quoteNumber": 9, "status": "UnderAnalysis"})
    r = PottencialAdapter().reanalisar(PEDIDO, CRED, QUOTE_ID, "Renda complementar comprovada.",
                                       [("extrato.pdf", PDF)])
    corpo = json.loads(responses.calls[-1].request.body)
    assert corpo == {"quoteId": QUOTE_ID, "observation": "Renda complementar comprovada.",
                     "attachments": [{"name": "extrato.pdf", "content": base64.b64encode(PDF).decode()}]}
    assert r.status == StatusResultado.EM_ANALISE and r.reconsultar and r.protocolo == QUOTE_ID
    assert r.mensagem.startswith("Reanálise pedida à Pottencial")
    assert len([c for c in responses.calls if c.request.url == REANALISE]) == 1  # POST nunca repetido


@responses.activate
def test_reanalise_aceita_mas_ainda_recusada_fica_em_analise():
    _token()
    responses.add(responses.POST, REANALISE, json={"quoteId": QUOTE_ID, "status": "Refused"})
    r = PottencialAdapter().reanalisar(PEDIDO, CRED, QUOTE_ID, "Justificativa de teste.", [])
    assert r.status == StatusResultado.EM_ANALISE and r.reconsultar


@responses.activate
def test_reanalise_sem_numero_de_cotacao_nao_chama_a_api():
    with pytest.raises(PottencialErro, match="não há o que reanalisar"):
        PottencialAdapter().reanalisar(PEDIDO, CRED, None, "Justificativa de teste.", [])
    assert not responses.calls


# ---------- tela ----------

def _recusada_real(client, protocolo=QUOTE_ID) -> tuple[int, int]:
    cot_id = _criar(client, seguradoras=("POTTENCIAL",))
    with SessionLocal() as db:
        r = db.query(CotacaoResultado).filter_by(cotacao_id=cot_id, seguradora=Seguradora.POTTENCIAL).one()
        r.status, r.simulado, r.protocolo = StatusResultado.RECUSADA, False, protocolo
        r.mensagem = "Recusada pela Pottencial."
        db.commit()
        return cot_id, r.id


def _form(client, cot_id, **campos):
    return dict(campos, csrf_token=csrf(client, f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/alterar"))


def test_tela_pede_reanalise_e_guarda_os_anexos(client, monkeypatch):
    enviados = {}

    def falso_reanalisar(self, pedido, cred, protocolo, justificativa, anexos):
        enviados.update(protocolo=protocolo, justificativa=justificativa, anexos=anexos)
        return RespostaCotacao(Seguradora.POTTENCIAL, StatusResultado.EM_ANALISE, protocolo=protocolo,
                               mensagem="Reanálise pedida à Pottencial.", reconsultar=True)

    monkeypatch.setattr(PottencialAdapter, "reanalisar", falso_reanalisar)
    login(client, "fedcorp@demo.local")
    cot_id, res_id = _recusada_real(client)
    html = client.get(f"/cotacoes/{cot_id}").text
    assert "Alterar, cotar ou pedir reanálise" in html
    html = client.get(f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/alterar").text
    assert "Pedir reanálise à Pottencial" in html and 'name="reanalise_anexos"' in html

    url = f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/reanalise"
    r = client.post(url, data=_form(client, cot_id, reanalise_justificativa="curta"))
    assert r.status_code == 422 and "de 10 a 1.000 caracteres" in r.text
    r = client.post(url, data=_form(client, cot_id, reanalise_justificativa="Renda complementar comprovada."),
                    files={"reanalise_anexos": ("foto.jpg", b"MZ\x90\x00executavel", "image/jpeg")})
    assert r.status_code == 422 and "foto.jpg" in r.text and not enviados

    r = client.post(url, follow_redirects=False,
                    data=_form(client, cot_id, reanalise_justificativa="Renda complementar comprovada."),
                    files=[("reanalise_anexos", ("extrato.pdf", PDF, "application/pdf"))])
    assert r.status_code == 303 and r.headers["location"].endswith("#seguradora-POTTENCIAL")
    assert enviados == {"protocolo": QUOTE_ID, "justificativa": "Renda complementar comprovada.",
                        "anexos": [("extrato.pdf", PDF)]}
    with SessionLocal() as db:
        res = db.get(CotacaoResultado, res_id)
        assert res.status == StatusResultado.EM_ANALISE and res.proxima_consulta_em is not None
        docs = db.query(Documento).filter_by(cotacao_id=cot_id, tipo=TipoDocumento.OUTRO).all()
        assert [d.nome_arquivo for d in docs] == ["extrato.pdf"] and docs[0].mime == "application/pdf"

    # Já em análise: não há mais o que reanalisar.
    assert client.post(url, data=_form(client, cot_id, reanalise_justificativa="De novo, por favor.")).status_code == 409


def test_recusa_cadastral_sem_numero_e_simulada_nao_oferecem_reanalise(client):
    login(client, "admin@demo.local")
    cot_id, _ = _recusada_real(client, protocolo=None)
    html = client.get(f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/alterar").text
    assert "reanálise pela API não é possível" in html and 'name="reanalise_anexos"' not in html
    r = client.post(f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/reanalise",
                    data=_form(client, cot_id, reanalise_justificativa="Renda complementar comprovada."))
    assert r.status_code == 409

    cot_id = _criar(client, seguradoras=("POTTENCIAL",))  # resposta simulada
    html = client.get(f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/alterar").text
    assert 'name="reanalise_anexos"' not in html


def test_falha_na_seguradora_mantem_a_recusa(client, monkeypatch):
    def falha(self, *args):
        raise PottencialErro("Pottencial não respondeu em 90 s.")

    monkeypatch.setattr(PottencialAdapter, "reanalisar", falha)
    login(client, "admin@demo.local")
    cot_id, res_id = _recusada_real(client)
    r = client.post(f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/reanalise",
                    data=_form(client, cot_id, reanalise_justificativa="Renda complementar comprovada."))
    assert r.status_code == 200 and "não aceitou o pedido de reanálise" in r.text
    with SessionLocal() as db:
        assert db.get(CotacaoResultado, res_id).status == StatusResultado.RECUSADA
        assert not db.query(Documento).filter_by(cotacao_id=cot_id, tipo=TipoDocumento.OUTRO).count()
