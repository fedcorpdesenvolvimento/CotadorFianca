"""Pottencial: montagem do pedido, leitura da resposta, client HTTP e campos novos da cotação (sem rede)."""

import base64
import json
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest
import requests
import responses

from app.database import SessionLocal
from app.enums import Ambiente, Seguradora, StatusResultado
from app.models import Cotacao, CotacaoResultado, SeguradoraAmbiente, SeguradoraComercial
from app.seguradoras import registry
from app.seguradoras.base import CredencialConexao, PedidoCotacao
from app.seguradoras.pottencial import PottencialAdapter, PottencialErro, cliente, montar_payload
from app.services import cotacao_service
from app.services.cotacao_service import pedido_da_seguradora

from .conftest import COTACAO_VALIDA, csrf, login

BASE = "https://api-hml.pottencial.com.br"
TOKEN = f"{BASE}/oauth/v3/access-token"
COTACOES = f"{BASE}/insurance/v1/fianca-locaticia/quotes"
QUOTE_ID = "1fa7ae66-8102-44fd-936d-3defd6b2b74f"

PEDIDO = PedidoCotacao(
    cotacao_id=7, nome="Maria da Silva", cpf="52998224725", telefone="11987654321", email="maria@example.com",
    finalidade="RESIDENCIAL", cep="01310100", logradouro="Av. Paulista", numero="1500", complemento="ap 12",
    bairro="Bela Vista", cidade="São Paulo", uf="SP", vigencia_meses=12, inicio_vigencia=date(2027, 1, 1),
    indice_reajuste="IGP-M", valor_aluguel=D("750.00"), valor_condominio=D("344.83"), valor_iptu=D("60.18"),
    valor_agua=D("0"), valor_energia=D("0"), valor_gas=D("0"), cob_danos_imovel=True, cob_multa_contratual=True,
    cob_pintura_interna=True, corretora_cnpj="10864690000180", administradora_cnpj="11222333000181",
    comissao_pct=D("10.00"),
)
CRED = CredencialConexao(seguradora=Seguradora.POTTENCIAL, ambiente="HOMOLOGACAO", base_url=None,
                         client_id="app-teste", client_secret="segredo-teste", codigo_corretor=None)

APROVADA = {
    "quoteId": QUOTE_ID, "quoteNumber": 45022, "status": "Approved", "commercialPremium": 774.99,
    "grossPremium": 832.18, "iof": 57.19,
    "riskObjects": [{"coverages": [{"key": "basica", "lmi": 22500, "grossPremium": 514.18},
                                    {"key": "agua", "lmi": 0}, {"key": "condominio", "lmi": 10344.9},
                                    {"key": "danos", "lmi": 4500}]}],
    "availableplans": [{"id": "traditional"}, {"id": "basic"}],
}


@pytest.fixture(autouse=True)
def _sem_token_guardado():
    cliente._tokens.clear()
    yield
    cliente._tokens.clear()


def _token(validade=3600):
    responses.add(responses.POST, TOKEN, json={"access_token": "tok-1", "expires_in": validade}, status=201)


# ---------- pedido ----------

def test_payload_segue_o_plano_tradicional_do_guia():
    p = montar_payload(replace(PEDIDO, comissao_pct=D("10.00"), desconto_pct=D("5.00")))
    assert p["policyType"] == "Unique" and p["policyPeriodStart"] == "2027-01-01" and p["policyPeriodEnd"] == "2028-01-01"
    assert p["commissionedAgents"] == [{"documentNumber": "10864690000180", "role": "Broker", "lead": True,
                                        "isPayer": False, "commissionPercentage": 0.1}]
    tomador = p["participants"][0]
    assert tomador["role"] == "PolicyHolder" and tomador["main"] is True and tomador["documentNumber"] == "52998224725"
    assert tomador["contact"] == {"name": "Maria da Silva", "email": "maria@example.com", "cellPhoneNumber": "11987654321"}
    assert tomador["address"]["zipCode"] == "01310100" and tomador["address"]["type"] == "Residential"
    risco = p["riskObjects"][0]
    assert risco["type"] == "FiancaLocaticia" and risco["planKey"] == "Traditional" and risco["multiple"] == 30
    assert risco["tenantDocumentNumber"] == "52998224725" and risco["occupation"] == "Residencial"
    assert risco["inhabited"] is False and risco["riskLocation"]["nationalCoverage"] is False
    assert risco["expenses"] == [{"description": "VALOR_ALUGUEL", "value": 750.0},
                                 {"description": "VALOR_CONDOMINIO", "value": 344.83},
                                 {"description": "VALOR_IPTU", "value": 60.18}]
    # os mesmos números do exemplo do guia da Pottencial (aluguel 750, múltiplo 30)
    assert {c["key"]: c["insuredAmount"] for c in risco["coverages"]} == {
        "basica": 22500.0, "condominio": 10344.9, "iptu": 1805.4, "danos": 4500.0, "multa-rescisao": 2250.0,
        "pintura": 2250.0}
    assert p["discountPercentage"] == 5.0 and "commercialLoadingFee" not in p
    assert p["paymentConditions"] == {"paymentType": "Boleto", "installments": 1}
    json.dumps(p)  # tudo serializável


def test_payload_agravo_comercial_extras_e_validacoes():
    p = montar_payload(replace(PEDIDO, agravo_pct=D("2.50"), finalidade="COMERCIAL", multiplo_garantia=12,
                               imovel_habitado=True, telefone="1132654321", cob_pintura_interna=False),
                       {"forma_pagamento": "Invoice", "parcelas": "2", "multiplo_danos": 12})
    risco = p["riskObjects"][0]
    assert p["commercialLoadingFee"] == 2.5 and "discountPercentage" not in p
    assert p["commissionedAgents"][0]["commissionPercentage"] == 0.1
    assert risco["occupation"] == "Commercial" and risco["riskLocation"]["address"]["type"] == "Business"
    assert risco["inhabited"] is True and risco["multiple"] == 12
    assert {c["key"]: c["insuredAmount"] for c in risco["coverages"]}["danos"] == 9000.0
    assert "pintura" not in [c["key"] for c in risco["coverages"]]
    assert p["participants"][0]["contact"]["phoneNumber"] == "1132654321"
    assert p["paymentConditions"] == {"paymentType": "Invoice", "installments": 2}
    with pytest.raises(PottencialErro, match="desconto e agravo"):
        montar_payload(replace(PEDIDO, desconto_pct=D("1"), agravo_pct=D("1")))
    with pytest.raises(PottencialErro, match="múltiplos"):
        montar_payload(replace(PEDIDO, multiplo_garantia=20))
    with pytest.raises(PottencialErro, match="forma_pagamento"):
        montar_payload(PEDIDO, {"forma_pagamento": "Pix"})


def test_condicoes_comerciais_da_seguradora_entram_no_pedido():
    comercial = SeguradoraComercial(seguradora=Seguradora.POTTENCIAL, comissao_pct=D("15.00"), desconto_pct=D("3.00"))
    p = pedido_da_seguradora(PEDIDO, comercial)
    assert p.comissao_pct == D("15.00") and p.desconto_pct == D("3.00")  # sem pedido na cotação: desconto padrão
    assert pedido_da_seguradora(replace(PEDIDO, desconto_pct=D("7")), comercial).desconto_pct == D("7")
    com_agravo = pedido_da_seguradora(replace(PEDIDO, agravo_pct=D("2")), comercial)
    assert com_agravo.desconto_pct == 0 and com_agravo.agravo_pct == D("2")  # agravo não ganha desconto padrão
    assert pedido_da_seguradora(PEDIDO, None) is PEDIDO


# ---------- cotação ----------

@responses.activate
def test_cotacao_aprovada():
    _token()
    responses.add(responses.POST, COTACOES, json=APROVADA, status=200)
    r = PottencialAdapter().cotar(PEDIDO, CRED)
    assert r.status == StatusResultado.ACEITA and r.protocolo == QUOTE_ID and not r.reconsultar
    assert r.premio_total == D("832.18") and r.premio_mensal == D("69.35")
    assert [(c.nome, c.lmi) for c in r.coberturas] == [
        ("Aluguel (básica)", D("22500.00")), ("Condomínio", D("10344.90")), ("Danos ao imóvel", D("4500.00"))]
    assert r.lmi_total == D("37344.90")
    assert "45022" in r.mensagem and "traditional, basic" in r.mensagem
    autenticacao, cotacao = responses.calls[0].request, responses.calls[1].request
    assert autenticacao.headers["Authorization"] == "Basic " + base64.b64encode(b"app-teste:segredo-teste").decode()
    assert cotacao.headers["client_id"] == "app-teste" and cotacao.headers["access_token"] == "tok-1"
    assert json.loads(cotacao.body)["riskObjects"][0]["planKey"] == "Traditional"


@responses.activate
def test_pre_aprovada_com_biometria_pendente_conta_como_aceita():
    _token()
    responses.add(responses.POST, COTACOES, json=dict(APROVADA, status="PendingBiometry"), status=200)
    r = PottencialAdapter().cotar(PEDIDO, CRED)
    assert r.status == StatusResultado.ACEITA and "biometria" in r.mensagem and r.premio_total == D("832.18")


@responses.activate
def test_recusa_de_negocio_nao_e_erro():
    _token()
    responses.add(responses.POST, COTACOES, json={"quoteId": QUOTE_ID, "quoteNumber": 9, "status": "Refused"})
    r = PottencialAdapter().cotar(PEDIDO, CRED)
    assert r.status == StatusResultado.RECUSADA and "reanálise" in r.mensagem and r.premio_total is None


@responses.activate
def test_em_analise_e_depois_consultada_sem_criar_outra_cotacao():
    _token()
    responses.add(responses.POST, COTACOES, json={"quoteId": QUOTE_ID, "status": "UnderAnalysis"})
    responses.add(responses.GET, f"{COTACOES}/{QUOTE_ID}", json=APROVADA)
    adapter = PottencialAdapter()
    r = adapter.cotar(PEDIDO, CRED)
    assert r.status == StatusResultado.EM_ANALISE and r.reconsultar and r.protocolo == QUOTE_ID
    r = adapter.consultar(PEDIDO, CRED, r.protocolo)
    assert r.status == StatusResultado.ACEITA and not r.reconsultar
    assert [c.request.method for c in responses.calls] == ["POST", "POST", "GET"]  # token, cotação, consulta


@responses.activate
def test_erro_de_validacao_mostra_a_mensagem_da_pottencial():
    _token()
    responses.add(responses.POST, COTACOES, status=400, json={"errors": [
        {"code": "X1", "message": "The risk object is linked to another quote within 30 days"}]})
    with pytest.raises(PottencialErro, match="Dados recusados pela Pottencial: The risk object") as erro:
        PottencialAdapter().cotar(PEDIDO, CRED)
    assert erro.value.status == 400
    assert len(responses.calls) == 2  # POST não é repetido


@responses.activate
def test_recusa_cadastral_chega_como_422_e_vira_recusada():
    """Como a homologação respondeu ao CPF reprovado de teste em 08/12/2026."""
    _token()
    responses.add(responses.POST, COTACOES, status=422, json={"errors": [
        {"code": "422", "message": "Algo deu errado ! Entre em contato conosco através dos nossos Canais de Atendimento."}]})
    r = PottencialAdapter().cotar(PEDIDO, CRED)
    assert r.status == StatusResultado.RECUSADA and "análise cadastral" in r.mensagem
    assert r.protocolo is None and not r.reconsultar and r.resposta_bruta["status"] == 422


def test_comissao_e_obrigatoria_e_pode_vir_da_tabela_por_multiplo():
    with pytest.raises(PottencialErro, match="exige o percentual de comissão"):
        montar_payload(replace(PEDIDO, comissao_pct=D(0)))
    tabela = {"comissao_por_multiplo": {"12": 11, "30": "25"}}
    assert montar_payload(replace(PEDIDO, comissao_pct=D(0)), tabela)["commissionedAgents"][0]["commissionPercentage"] == 0.25
    doze = montar_payload(replace(PEDIDO, multiplo_garantia=12), tabela)
    assert doze["commissionedAgents"][0]["commissionPercentage"] == 0.11
    fora = montar_payload(replace(PEDIDO, multiplo_garantia=45), tabela)  # múltiplo fora da tabela: cadastro comercial
    assert fora["commissionedAgents"][0]["commissionPercentage"] == 0.1
    with pytest.raises(PottencialErro, match="comissao_por_multiplo"):
        montar_payload(PEDIDO, {"comissao_por_multiplo": {"30": "vinte"}})


def test_estipulante_vem_dos_extras_da_conexao():
    corretora = montar_payload(PEDIDO)["commissionedAgents"]
    assert [a["role"] for a in corretora] == ["Broker"]  # sem a opção, a cotação vai sem estipulante
    fixo = montar_payload(PEDIDO, {"estipulante_cnpj": "11.444.777/0001-61"})["commissionedAgents"]
    assert fixo[1] == {"documentNumber": "11444777000161", "role": "PolicyOwner", "isPayer": False}
    da_cotacao = montar_payload(PEDIDO, {"estipulante_cnpj": "administradora"})["commissionedAgents"]
    assert da_cotacao[1]["documentNumber"] == "11222333000181"
    with pytest.raises(PottencialErro, match="estipulante_cnpj"):
        montar_payload(PEDIDO, {"estipulante_cnpj": "123"})


@responses.activate
def test_valores_em_texto_e_espera_minima_como_na_homologacao():
    _token()
    responses.add(responses.POST, COTACOES, json=dict(APROVADA, status="PendingBiometry", grossPremium="1061.84",
                                                      commercialPremium="988.86", iof="72.98"))
    adapter = PottencialAdapter()
    r = adapter.cotar(PEDIDO, CRED)
    assert r.premio_total == D("1061.84") and "988,86" in r.mensagem
    json.dumps(r.resposta_bruta)  # vai para uma coluna JSON: nada de Decimal (o client lê 774.99 como Decimal)
    assert r.lmi_total == D("37344.90")
    assert adapter._client(replace(CRED, timeout_segundos=30)).config.timeout == 90  # a cotação leva 40 a 52 s
    assert adapter._client(replace(CRED, timeout_segundos=120)).config.timeout == 120


@responses.activate
def test_token_vencido_renova_e_repete_uma_vez():
    responses.add(responses.POST, TOKEN, json={"access_token": "tok-velho", "expires_in": 3600}, status=201)
    responses.add(responses.POST, TOKEN, json={"access_token": "tok-novo", "expires_in": 3600}, status=201)
    responses.add(responses.POST, COTACOES, status=401, json={"errors": [{"message": "expirado"}]})
    responses.add(responses.POST, COTACOES, json=APROVADA)
    assert PottencialAdapter().cotar(PEDIDO, CRED).status == StatusResultado.ACEITA
    assert [c.request.headers.get("access_token") for c in responses.calls] == [None, "tok-velho", None, "tok-novo"]


@responses.activate
def test_token_fica_guardado_entre_chamadas_e_credencial_errada_explica():
    _token()
    responses.add(responses.GET, f"{COTACOES}/{QUOTE_ID}", json=APROVADA)
    adapter = PottencialAdapter()
    adapter.consultar(PEDIDO, CRED, QUOTE_ID)
    adapter.consultar(PEDIDO, CRED, QUOTE_ID)
    assert [c.request.method for c in responses.calls] == ["POST", "GET", "GET"]
    responses.replace(responses.POST, TOKEN, status=401, json={"message": "invalid client"})
    with pytest.raises(PottencialErro, match="recusou a autenticação"):
        PottencialAdapter().cotar(PEDIDO, replace(CRED, client_id="outro"))


@responses.activate
def test_tempo_esgotado_e_conexao_incompleta():
    _token()
    responses.add(responses.POST, COTACOES, body=requests.Timeout())
    with pytest.raises(PottencialErro, match="não respondeu"):
        PottencialAdapter().cotar(PEDIDO, CRED)
    with pytest.raises(PottencialErro, match="sem conexão"):
        PottencialAdapter().cotar(PEDIDO, None)
    with pytest.raises(PottencialErro, match="client_secret"):
        PottencialAdapter().cotar(PEDIDO, replace(CRED, client_secret=None))
    with pytest.raises(PottencialErro, match="produção"):
        PottencialAdapter().cotar(PEDIDO, replace(CRED, ambiente="PRODUCAO"))
    with pytest.raises(PottencialErro, match="https"):
        PottencialAdapter().cotar(PEDIDO, replace(CRED, base_url="http://api-hml.pottencial.com.br"))


@responses.activate
def test_token_fixo_nos_extras_dispensa_a_autenticacao():
    responses.add(responses.GET, f"{BASE}/riskobject/v1/products/fianca-locaticia/plans",
                  json=[{"name": "basic"}, {"name": "traditional"}])
    msg = PottencialAdapter().testar_conexao(replace(CRED, client_secret=None, extras={"access_token": "fixo"}))
    assert "basic, traditional" in msg and responses.calls[0].request.headers["access_token"] == "fixo"


# ---------- portal ----------

def test_registro_e_ambientes_da_pottencial(client):
    assert registry.ADAPTERS_REAIS[Seguradora.POTTENCIAL] is PottencialAdapter
    with SessionLocal() as db:
        ambientes = {a.ambiente: a for a in db.query(SeguradoraAmbiente).filter_by(seguradora=Seguradora.POTTENCIAL)}
        assert ambientes[Ambiente.HOMOLOGACAO].ativo and ambientes[Ambiente.HOMOLOGACAO].base_url == BASE
        assert ambientes[Ambiente.HOMOLOGACAO].token_path == "/oauth/v3/access-token"
        assert not ambientes[Ambiente.PRODUCAO].ativo  # desligado até a homologação terminar


def test_formulario_grava_multiplo_desconto_e_imovel_ocupado(client):
    login(client, "cliente@demo.local")
    html = client.get("/cotacoes/nova").text
    assert "Múltiplo da garantia" in html and "Agravo (%)" in html and "já ocupa o imóvel" in html
    dados = dict(COTACAO_VALIDA, seguradoras=["TOO"], multiplo_garantia="24", desconto_pct="5,5", imovel_habitado="on",
                 csrf_token=csrf(client, "/cotacoes/nova"))
    r = client.post("/cotacoes/nova", data=dados, follow_redirects=False)
    assert r.status_code == 303, r.text
    cot_id = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        c = db.get(Cotacao, cot_id)
        assert c.multiplo_garantia == 24 and c.desconto_pct == D("5.50") and c.agravo_pct == 0 and c.imovel_habitado
        pedido = cotacao_service.montar_pedido(c)
        assert pedido.multiplo_garantia == 24 and pedido.desconto_pct == D("5.50") and pedido.imovel_habitado
    detalhe = client.get(f"/cotacoes/{cot_id}").text
    assert "24 vezes o valor mensal" in detalhe and "Desconto pedido" in detalhe


def test_formulario_recusa_desconto_com_agravo_e_multiplo_fora_da_lista(client):
    login(client, "cliente@demo.local")
    dados = dict(COTACAO_VALIDA, seguradoras=["TOO"], desconto_pct="5", agravo_pct="2", multiplo_garantia="20",
                 csrf_token=csrf(client, "/cotacoes/nova"))
    r = client.post("/cotacoes/nova", data=dados)
    assert r.status_code == 422 and "nunca os dois" in r.text and "Selecione o múltiplo" in r.text
    r = client.post("/cotacoes/nova", data=dict(dados, agravo_pct="abc", multiplo_garantia="30"))
    assert r.status_code == 422 and "Agravo: informe um percentual" in r.text
    # sem os campos novos vale o padrão (múltiplo 30, sem desconto nem agravo)
    r = client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, seguradoras=["TOO"],
                                                csrf_token=csrf(client, "/cotacoes/nova")), follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        c = db.get(Cotacao, int(r.headers["location"].rsplit("/", 1)[1]))
        assert c.multiplo_garantia == 30 and c.desconto_pct == 0 and not c.imovel_habitado


def test_consulta_periodica_usa_o_protocolo_em_vez_de_cotar_de_novo(client, monkeypatch):
    login(client, "cliente@demo.local")
    r = client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, seguradoras=["POTTENCIAL"],
                                                csrf_token=csrf(client, "/cotacoes/nova")), follow_redirects=False)
    cot_id = int(r.headers["location"].rsplit("/", 1)[1])
    chamadas = []

    class Falso:
        def cotar(self, pedido, cred):
            raise AssertionError("não deve cotar de novo")

        def consultar(self, pedido, cred, protocolo):
            chamadas.append(protocolo)
            return cotacao_service.RespostaCotacao(Seguradora.POTTENCIAL, StatusResultado.ACEITA, protocolo=protocolo,
                                                   premio_total=D("832.18"))

    monkeypatch.setattr(cotacao_service, "get_adapter", lambda s: Falso())
    with SessionLocal() as db:
        res = db.query(CotacaoResultado).filter_by(cotacao_id=cot_id).one()
        res.status, res.protocolo = StatusResultado.EM_ANALISE, QUOTE_ID
        res.proxima_consulta_em = cotacao_service.agora()
        res.consultar_ate = None
        db.commit()
        assert cotacao_service.reconsultar_pendentes(db) >= 1
        db.refresh(res)
        assert res.status == StatusResultado.ACEITA and res.proxima_consulta_em is None
    assert chamadas == [QUOTE_ID]


# ---------- campos da Pottencial na tela da cotação ----------

def test_campos_da_tela_tem_preferencia_sobre_os_extras():
    extras = {"estipulante_cnpj": "11444777000161", "forma_pagamento": "Boleto", "parcelas": 1,
              "comissao_por_multiplo": {"30": 25}}
    tela = {"estipulante_cnpj": "11222333000181", "comissao_pct": "18.50", "forma_pagamento": "Invoice",
            "parcelas": 4, "multiplo_danos": 10, "cobertura_nacional": True}
    p = montar_payload(replace(PEDIDO, parametros_seguradoras={"POTTENCIAL": tela}), extras)
    assert p["commissionedAgents"][0]["commissionPercentage"] == 0.185  # tela > tabela por múltiplo
    assert p["commissionedAgents"][1]["documentNumber"] == "11222333000181"
    assert p["paymentConditions"] == {"paymentType": "Invoice", "installments": 4}
    risco = p["riskObjects"][0]
    assert {c["key"]: c["insuredAmount"] for c in risco["coverages"]}["danos"] == 7500.0
    assert risco["riskLocation"]["nationalCoverage"] is True
    # o que a tela não preencheu continua vindo dos Extras; parâmetros de outra seguradora não contam
    p = montar_payload(replace(PEDIDO, parametros_seguradoras={"TOO": {"parcelas": 9}}), extras)
    assert p["commissionedAgents"][0]["commissionPercentage"] == 0.25
    assert p["paymentConditions"] == {"paymentType": "Boleto", "installments": 1}


def test_leitura_dos_campos_da_tela():
    from app.seguradoras.pottencial import formulario
    form = {"pot_estipulante_cnpj": "11.222.333/0001-81", "pot_comissao_pct": "12,5", "pot_forma_pagamento": "AutomaticDebit",
            "pot_parcelas": "3", "pot_multiplo_multa": "5", "pot_cobertura_nacional": "on"}
    p, e = formulario.ler(form, permite_comissao=True, permite_estipulante=True)
    assert not e and p == {"estipulante_cnpj": "11222333000181", "comissao_pct": "12.50",
                           "forma_pagamento": "AutomaticDebit", "parcelas": 3, "multiplo_multa": 5,
                           "cobertura_nacional": True}
    p, e = formulario.ler(form, permite_comissao=False, permite_estipulante=False)
    assert "comissao_pct" not in p and "estipulante_cnpj" not in p and not e  # perfil sem permissão: ignorado
    _, e = formulario.ler({"pot_estipulante_cnpj": "123", "pot_comissao_pct": "0", "pot_forma_pagamento": "Pix",
                           "pot_parcelas": "13", "pot_multiplo_danos": "abc"}, permite_comissao=True, permite_estipulante=True)
    assert set(e) == {"pot_estipulante_cnpj", "pot_comissao_pct", "pot_forma_pagamento", "pot_parcelas",
                      "pot_multiplo_danos"}
    assert formulario.ler({}, permite_comissao=True, permite_estipulante=True) == ({}, {})


def _adm_e_corretora():
    from app.models import Administradora
    with SessionLocal() as db:
        adm = db.query(Administradora).filter(Administradora.corretora_padrao_id.isnot(None)).first()
        return str(adm.id), str(adm.corretora_padrao_id)


def test_tela_grava_os_campos_da_pottencial_conforme_o_perfil(client):
    adm, cor = _adm_e_corretora()
    campos = {"pot_estipulante_cnpj": "11.222.333/0001-81", "pot_comissao_pct": "20", "pot_forma_pagamento": "Invoice",
              "pot_parcelas": "2"}

    def enviar(seguradoras, **extra):
        dados = dict(COTACAO_VALIDA, administradora_id=adm, corretora_id=cor, seguradoras=seguradoras,
                     csrf_token=csrf(client, "/cotacoes/nova"), **{**campos, **extra})
        return client.post("/cotacoes/nova", data=dados, follow_redirects=False)

    def parametros(r):
        with SessionLocal() as db:
            return db.get(Cotacao, int(r.headers["location"].rsplit("/", 1)[1])).parametros_seguradoras

    login(client, "admin@demo.local")
    html = client.get("/cotacoes/nova").text
    assert "Dados exigidos pela Pottencial" in html and "Comissão da corretora (%)" in html and "Estipulante (CNPJ)" in html
    assert parametros(enviar(["POTTENCIAL"])) == {"POTTENCIAL": {
        "estipulante_cnpj": "11222333000181", "comissao_pct": "20.00", "forma_pagamento": "Invoice", "parcelas": 2}}
    assert parametros(enviar(["TOO"])) is None  # Pottencial não consultada: campos ignorados
    r = enviar(["POTTENCIAL"], pot_parcelas="99")
    assert r.status_code == 422 and "Parcelas: de 1 a 12" in r.text

    login(client, "fedcorp@demo.local")  # sem a área Financeiro: não vê nem informa a comissão
    assert "Comissão da corretora (%)" not in client.get("/cotacoes/nova").text
    assert "comissao_pct" not in parametros(enviar(["POTTENCIAL"]))["POTTENCIAL"]

    login(client, "cliente@demo.local")  # Cliente: nem comissão nem estipulante
    html = client.get("/cotacoes/nova").text
    assert "Dados exigidos pela Pottencial" in html and "Estipulante (CNPJ)" not in html
    assert parametros(enviar(["POTTENCIAL"]))["POTTENCIAL"] == {"forma_pagamento": "Invoice", "parcelas": 2}


def test_franquia_da_cobertura_quando_a_pottencial_informar():
    """A especificação não descreve a franquia por cobertura; o que vier é aproveitado, senão fica em branco."""
    from app.seguradoras.base import Cobertura
    from app.seguradoras.pottencial.adapter import _franquia
    assert _franquia({"key": "Rent", "lmi": 1000}) is None
    assert _franquia({"deductibleDescription": " 10% dos prejuízos,\n mínimo R$ 500,00 "}) == \
        "10% dos prejuízos, mínimo R$ 500,00"
    assert _franquia({"deductiblePercentage": 0.1, "deductibleAmount": 500}) == "10% - R$ 500,00"
    assert _franquia({"deductible": {"percentage": 15, "amount": "1250.5"}}) == "15% - R$ 1.250,50"
    assert _franquia({"deductibleAmount": 0}) == "Sem franquia"
    assert "franquia" not in Cobertura("Aluguel", D("10")).to_dict()
    assert Cobertura("Aluguel", D("10"), franquia="Sem franquia").to_dict()["franquia"] == "Sem franquia"
