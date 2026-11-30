"""Cotação na Junto pelo conector (guarantee_v2_traditional_create). Sem rede."""

import json
import time
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
import responses

from app.database import SessionLocal
from app.enums import Seguradora, StatusResultado
from app.models import CredencialSeguradora
from app.security import criptografar_json
from app.seguradoras import registry
from app.seguradoras.base import CredencialConexao, PedidoCotacao
from app.seguradoras.junto import JuntoAdapter, montar_argumentos
from app.seguradoras.mock import MockAdapter

from .conftest import csrf, login
from .test_junto_conector import BASE, MCP, PAGINA, _cred_junto, _mcp


CNPJ = "11222333000181"  # a Junto só atende pessoa jurídica


def _pedido(cpf: str = CNPJ) -> PedidoCotacao:
    return PedidoCotacao(
        cotacao_id=1, nome="Empresa Locatária Ltda", cpf=cpf, telefone="11987654321", email="m@example.com",
        finalidade="RESIDENCIAL", cep="01310100", logradouro="Av. Paulista", numero="1500", complemento=None,
        bairro="Bela Vista", cidade="São Paulo", uf="SP", vigencia_meses=12, inicio_vigencia=date(2027, 1, 1),
        indice_reajuste="IGP-M", valor_aluguel=D("2500.00"), valor_condominio=D("500.00"), valor_iptu=D("0"),
        valor_agua=D("0"), valor_energia=D("0"), valor_gas=D("0"), cob_danos_imovel=False,
        cob_multa_contratual=False, cob_pintura_interna=False, corretora_cnpj="1", administradora_cnpj="2")


def _conexao(**extras) -> CredencialConexao:
    return CredencialConexao(Seguradora.JUNTO, "PRODUCAO", MCP, None, None, None,
                             extras={"mcp": {"access_token": "tok-1", "mcp_url": MCP}, **extras})


def _conector(respostas: list, enviados: list | None = None, tomador: dict | None = None,
              taxa: dict | None = None):
    """Conector simulado: a consulta de tomador devolve `tomador` (padrão: cadastrado); as demais
    chamadas recebem, na ordem, o próximo item de `respostas`."""
    def callback(request):
        msg = json.loads(request.body)
        if msg["method"] != "tools/call":
            return _mcp(request)
        if enviados is not None:
            enviados.append(msg["params"])
        if msg["params"]["name"] == "guarantee_v2_policyholders_get":
            resultado = tomador or _texto({"federalId": "x", "name": "TOMADOR"})
        elif msg["params"]["name"] == "guarantee_v2_policyholders_rates":
            resultado = taxa or _texto({"limitAvailable": 500000.0, "rate": 3.75})
        else:
            resultado = respostas.pop(0)
        corpo = {"jsonrpc": "2.0", "id": msg["id"], "result": resultado}
        return 200, {"Content-Type": "application/json"}, json.dumps(corpo)
    return callback


def _texto(dados, erro: bool = False) -> dict:
    texto = dados if isinstance(dados, str) else json.dumps(dados)
    return {"content": [{"type": "text", "text": texto}], **({"isError": True} if erro else {})}


def test_argumentos_da_cotacao_seguem_o_schema_da_junto():
    args = montar_argumentos(_pedido(), {"modality_id": "77", "sub_modality_id": 3})
    assert args == {"modality_id": 77, "policyholder_federal_id": CNPJ, "insured_amount": 36000.0,
                    "duration_start": "2027-01-01T00:00:00", "duration_days": 365, "sub_modality_id": 3}
    # importância segurada configurável; sem submodalidade o campo não é enviado
    args = montar_argumentos(_pedido(), {"modality_id": 77, "meses_importancia_segurada": 30})
    assert args["insured_amount"] == 90000.0 and "sub_modality_id" not in args
    # sem nada nos Extras: Fiança Locatícia (123) com a submodalidade básica (46)
    args = montar_argumentos(_pedido(), {})
    assert args["modality_id"] == 123 and args["sub_modality_id"] == 46


@responses.activate
def test_cotacao_envia_e_interpreta_resposta():
    enviados = []
    resposta = _texto({"id": 987, "pricing": {"totalPrize": 1234.5}, "numberOfInstallments": 4})
    responses.add_callback(responses.POST, MCP, callback=_conector([resposta], enviados))
    r = JuntoAdapter().cotar(_pedido(), _conexao(modality_id=77))
    assert enviados == [
        {"name": "guarantee_v2_policyholders_get", "arguments": {"federal_id": CNPJ}},
        {"name": "guarantee_v2_policyholders_rates", "arguments": {"federal_id": CNPJ, "modality_id": 77}},
        {"name": "guarantee_v2_traditional_create", "arguments": {
            "modality_id": 77, "policyholder_federal_id": CNPJ, "insured_amount": 36000.0,
            "duration_start": "2027-01-01T00:00:00", "duration_days": 365}}]
    assert r.status == StatusResultado.ACEITA and r.protocolo == "987" and r.parcelas_max == 4
    assert r.premio_total == D("1234.50") and r.lmi_total == D("36000.00") and not r.simulado
    assert "tok-1" not in json.dumps(r.resposta_bruta)


@responses.activate
def test_erro_da_junto_e_resposta_sem_premio():
    respostas = [_texto("Tomador não cadastrado", erro=True), _texto({"id": 5, "status": "Em análise"})]
    responses.add_callback(responses.POST, MCP, callback=_conector(respostas))
    r = JuntoAdapter().cotar(_pedido(), _conexao(modality_id=77))
    assert r.status == StatusResultado.ERRO and "Tomador não cadastrado" in r.mensagem
    r = JuntoAdapter().cotar(_pedido(), _conexao(modality_id=77))
    assert r.status == StatusResultado.EM_ANALISE and r.protocolo == "5" and r.premio_total is None


ERRO_1013 = "Falha na operação (HTTP 400). Tomador não localizado ou não existe. (código 1013)"


@responses.activate
def test_tomador_e_conferido_e_cadastrado_antes_da_cotacao():
    nao_cadastrado = _texto(ERRO_1013, erro=True)
    # cadastro automático desligado nos Extras: só avisa, sem cadastrar nem cotar
    enviados = []
    responses.add_callback(responses.POST, MCP, callback=_conector([], enviados, tomador=nao_cadastrado))
    r = JuntoAdapter().cotar(_pedido(), _conexao(cadastrar_tomador=False))
    assert r.status == StatusResultado.ERRO and "tomador cadastrado" in r.mensagem
    assert [e["name"] for e in enviados] == ["guarantee_v2_policyholders_get"]
    # padrão: consulta, cadastra e só então cota
    enviados.clear()
    respostas = [_texto({"ok": True}), _texto({"id": 11, "totalPrize": 800})]
    responses.reset()
    responses.add_callback(responses.POST, MCP, callback=_conector(respostas, enviados, tomador=nao_cadastrado))
    r = JuntoAdapter().cotar(_pedido(), _conexao())
    assert r.status == StatusResultado.ACEITA and r.premio_total == D("800.00")
    assert [e["name"] for e in enviados] == [
        "guarantee_v2_policyholders_get", "guarantee_v2_policyholders_create",
        "guarantee_v2_policyholders_rates", "guarantee_v2_traditional_create"]
    assert enviados[1]["arguments"] == {"federal_id": CNPJ}


def test_extras_invalidos_ou_sem_conexao_dao_erro_claro():
    with pytest.raises(RuntimeError, match="modality_id"):
        JuntoAdapter().cotar(_pedido(), _conexao(modality_id="abc"))
    with pytest.raises(RuntimeError, match="não conectado"):
        JuntoAdapter().cotar(_pedido(), CredencialConexao(Seguradora.JUNTO, "PRODUCAO", MCP, None, None, None))


def test_seguradoras_reais_liga_so_a_junto(monkeypatch):
    monkeypatch.setattr(registry, "get_settings",
                        lambda: SimpleNamespace(seguradoras_modo="mock", seguradoras_reais=("JUNTO",)))
    assert isinstance(registry.get_adapter(Seguradora.JUNTO), JuntoAdapter)
    assert isinstance(registry.get_adapter(Seguradora.TOO), MockAdapter)


@responses.activate
def test_consulta_de_modalidades_do_tomador(client):
    enviados = []
    resposta = _texto([{"id": 77, "description": "Modalidade X"}])
    responses.add_callback(responses.POST, MCP, callback=_conector([resposta], enviados))
    cred_id = _cred_junto()
    with SessionLocal() as db:
        cred = db.get(CredencialSeguradora, cred_id)
        cred.extras_enc = criptografar_json({"mcp": {
            "access_token": "tok-1", "refresh_token": "r", "expira_em": int(time.time()) + 3600,
            "client_id": "c", "token_endpoint": f"{BASE}/token", "mcp_url": MCP}})
        db.commit()
    login(client, "admin@demo.local")
    url = f"/cadastros/credenciais/{cred_id}/junto/modalidades"
    r = client.post(url, data={"federal_id": "529.982.247-25", "csrf_token": csrf(client, PAGINA)})
    assert r.status_code == 200 and "Modalidade X" in r.text
    assert enviados == [{"name": "guarantee_v2_policyholders_modalities",
                         "arguments": {"federal_id": "52998224725"}}]
    assert "CPF (11" in client.post(url, data={"federal_id": "123", "csrf_token": csrf(client, PAGINA)}).text


@responses.activate
def test_cadastro_do_tomador_recusado_vira_erro_com_o_motivo_e_nao_cota():
    # resposta real da Junto em 30/11/2026 ao tentar cadastrar um CPF
    recusa = _texto("Corretor não possui permissão para visualizar o Tomador. (código 3002)", erro=True)
    enviados = []
    responses.add_callback(responses.POST, MCP, callback=_conector(
        [recusa], enviados, tomador=_texto(ERRO_1013, erro=True)))
    r = JuntoAdapter().cotar(_pedido(), _conexao())
    assert r.status == StatusResultado.ERRO and "recusou o cadastro" in r.mensagem and "3002" in r.mensagem
    assert [e["name"] for e in enviados] == ["guarantee_v2_policyholders_get", "guarantee_v2_policyholders_create"]


@responses.activate
def test_recusa_de_dominio_vira_mensagem_clara():
    erro = "Falha (HTTP 400). - Domínio não permitido para esta modalidade. (código 20005)"
    responses.add_callback(responses.POST, MCP, callback=_conector([_texto(erro, erro=True)]))
    r = JuntoAdapter().cotar(_pedido(), _conexao())
    assert r.status == StatusResultado.ERRO and "não cota Fiança Locatícia por este conector" in r.mensagem


def test_junto_nao_atende_pessoa_fisica():
    with pytest.raises(RuntimeError, match="só atende pessoa jurídica"):
        JuntoAdapter().cotar(_pedido(cpf="52998224725"), _conexao())


def test_cotacao_de_pessoa_fisica_nao_consulta_a_junto(client):
    from app.models import Cotacao
    from .conftest import COTACAO_VALIDA
    login(client, "cliente@demo.local")
    assert 'data-somente-pj="1"' in client.get("/cotacoes/nova").text

    def cotar(doc, seguradoras):
        return client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, cpf=doc, seguradoras=seguradoras,
                                                       csrf_token=csrf(client, "/cotacoes/nova")))

    def consultadas():
        with SessionLocal() as db:
            c = db.query(Cotacao).order_by(Cotacao.id.desc()).first()
            return {r.seguradora.value for r in c.resultados}

    # CPF: a Junto fica de fora e a tela avisa
    r = cotar("529.982.247-25", ["TOO", "JUNTO"])
    assert r.status_code == 200 and "só atende pessoa jurídica" in r.text and consultadas() == {"TOO"}
    # CPF só com a Junto marcada: não há quem consultar
    r = cotar("529.982.247-25", ["JUNTO"])
    assert r.status_code == 422 and "atenda pessoa física" in r.text
    # CNPJ: a Junto é consultada normalmente
    r = cotar("11.222.333/0001-81", ["TOO", "JUNTO"])
    assert r.status_code == 200 and consultadas() == {"TOO", "JUNTO"}


@responses.activate
def test_sem_limite_na_junto_vai_para_analise_sem_criar_cotacao():
    enviados = []
    responses.add_callback(responses.POST, MCP, callback=_conector(
        [], enviados, taxa=_texto({"limitAvailable": 1000.0, "rate": 5.0})))
    r = JuntoAdapter().cotar(_pedido(), _conexao())
    assert r.status == StatusResultado.EM_ANALISE and "análise de subscrição" in r.mensagem and r.reconsultar
    assert "R$ 1.000,00" in r.mensagem and "R$ 36.000,00" in r.mensagem
    assert "guarantee_v2_traditional_create" not in [e["name"] for e in enviados]


@responses.activate
def test_taxa_e_limite_ficam_guardados_e_falha_na_consulta_de_taxa_nao_impede_a_cotacao():
    resposta = _texto({"id": 1, "totalPrize": 900})
    responses.add_callback(responses.POST, MCP, callback=_conector([resposta]))
    r = JuntoAdapter().cotar(_pedido(), _conexao())
    assert r.status == StatusResultado.ACEITA and r.resposta_bruta["taxa_limite"] == {"limitAvailable": 500000.0, "rate": 3.75}
    responses.reset()
    responses.add_callback(responses.POST, MCP, callback=_conector(
        [_texto({"id": 2, "totalPrize": 900})], taxa=_texto("indisponível", erro=True)))
    assert JuntoAdapter().cotar(_pedido(), _conexao()).status == StatusResultado.ACEITA


@responses.activate
def test_cadastro_do_tomador_sem_resposta_fica_para_a_consulta_periodica():
    import requests

    def conector(request):
        msg = json.loads(request.body)
        if msg["method"] == "tools/call" and msg["params"]["name"] == "guarantee_v2_policyholders_create":
            raise requests.exceptions.ReadTimeout("sem resposta")
        return _conector([], tomador=_texto(ERRO_1013, erro=True))(request)

    responses.add_callback(responses.POST, MCP, callback=conector)
    r = JuntoAdapter().cotar(_pedido(), _conexao())
    assert r.status == StatusResultado.EM_ANALISE and r.reconsultar and "consultar de novo sozinho" in r.mensagem
