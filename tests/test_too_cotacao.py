"""Too Seguros — Fiança Locatícia V2: ficha, análise de crédito, situação e cotação (sem rede, com `responses`)."""

import json
from datetime import date
from decimal import Decimal as D

import pytest
import responses

from app.database import SessionLocal
from app.enums import Ambiente, Seguradora, StatusResultado
from app.models import Cotacao, CredencialSeguradora
from app.security import descriptografar_json
from app.seguradoras import registry
from app.seguradoras.base import CredencialConexao, PedidoCotacao
from app.seguradoras.mock import MockAdapter
from app.seguradoras.too import TooAdapter
from app.seguradoras.too.adapter import TooErro, montar_cotacao, montar_ficha, validar_pedido
from app.services import retencao

from .conftest import COTACAO_VALIDA, csrf, login

UAT = "https://openapi-uat.tooseguros.com.br"
CPF = "52998224725"
DADOS_TOO = {"data_nascimento": "1985-12-10", "renda_mensal": "12500.24", "vinculo": "Clt",
             "profissao": "Analista"}


def _pedido(**extra) -> PedidoCotacao:
    base = dict(
        cotacao_id=1, nome="Pretendente Teste", cpf=CPF, telefone="11987654321", email="p@example.com",
        finalidade="RESIDENCIAL", cep="01310100", logradouro="Avenida Paulista", numero="1000", complemento="Apto 1",
        bairro="Bela Vista", cidade="São Paulo", uf="SP", vigencia_meses=36, inicio_vigencia=date(2027, 1, 1),
        indice_reajuste="IGP-M", valor_aluguel=D("2500.00"), valor_condominio=D("600.00"), valor_iptu=D("150.00"),
        valor_agua=D(0), valor_energia=D(0), valor_gas=D(0), cob_danos_imovel=True, cob_multa_contratual=False,
        cob_pintura_interna=True, corretora_cnpj="11222333000181", administradora_cnpj="11444777000161",
        corretora_razao_social="Corretora Teste Ltda", multiplo_garantia=30, comissao_pct=D("15"),
        parametros_seguradoras={"TOO": dict(DADOS_TOO)},
    )
    base.update(extra)
    return PedidoCotacao(**base)


def _cred(**extras) -> CredencialConexao:
    return CredencialConexao(seguradora=Seguradora.TOO, ambiente="HOMOLOGACAO", base_url=UAT, client_id="id-uat",
                             client_secret="segredo-uat", codigo_corretor=None, extras=extras,
                             token_path="/authentication", timeout_segundos=30, token_skew_segundos=300)


def _token():
    responses.post(f"{UAT}/authentication", json={"access_token": "tok", "token_type": "Bearer",
                                                  "expires_in": 18000})


def _situacao(codigo, motivo=None, biometria=None, v3=True):
    corpo = {"proposta": {"status": codigo, "descricaoStatus": f"Situação {codigo}"}}
    if motivo:
        corpo["proposta"]["motivo"] = motivo
    if biometria:
        corpo["biometria"] = {"status": {"codigo": biometria}, "pretendente": {"url": "https://link"}}
    prefixo = "/fianca/proposta/v3" if v3 else "/fianca/proposta"
    return responses.get(f"{UAT}{prefixo}/{CPF}/status/4321", json=corpo)


COTACAO_V1 = {  # formato da resposta publicada na especificação V1 (a V2 ainda não tem especificação)
    "numeroCotacao": 2095172,
    "response": {
        "coberturas": [
            {"tipo": "Aluguel", "verba": 2500, "periodoIndenitario": 30, "premioLiquido": 100, "contratada": "True"},
            {"tipo": "Condominio", "verba": 600, "periodoIndenitario": 30, "premioLiquido": 10, "contratada": "True"},
            {"tipo": "PinturaExterna", "verba": 0, "periodoIndenitario": 1, "premioLiquido": 0, "contratada": "False"},
        ],
        "condicoesPagamento": {"premioBrutoTotal": 7546.95, "premioLiquido": 7028.26, "quantidadeParcelas": 12},
    },
}


def _cotacao_e_formas():
    responses.post(f"{UAT}/fianca/proposta/cotacao", json=COTACAO_V1)
    responses.get(f"{UAT}/fianca/proposta/formaspagamento/2095172",
                  json=[{"tipoPagamento": 1, "opcoes": [{"quantidadeParcelas": 1}, {"quantidadeParcelas": 36}]}])


@pytest.fixture(autouse=True)
def _limpa_tokens():
    from app.seguradoras.too import adapter
    adapter._tokens.clear()
    yield
    adapter._tokens.clear()


# ---------------- tradução do pedido ----------------

def test_ficha_e_cotacao_seguem_o_guia_v2():
    ficha = montar_ficha(_pedido(), "Corretora Teste Ltda", {})
    p = ficha["pretendentes"][0]
    assert ficha["cnpjCorretor"] == "11222333000181" and ficha["razaoSocialCorretor"] == "Corretora Teste Ltda"
    assert p["cpf"] == CPF and p["dataNascimento"] == "1985-12-10" and p["rendaFixaMensal"] == 12500.24
    assert p["vinculoEmpregaticio"] == "Clt" and p["principal"] and p["residiraImovel"]
    assert ficha["locacao"]["finalidadeLocacao"] == "Residencial" and ficha["locacao"]["uf"] == "SP"
    cob = ficha["coberturas"]
    # opcionais: valor igual ao aluguel ou zero
    assert cob["valorDanosAoImovel"] == 2500.0 and cob["valorPinturaInterna"] == 2500.0
    assert cob["valorMultasContratuais"] == 0 and cob["valorAgua"] == 0 and cob["valorLuz"] == 0

    cot = montar_cotacao(_pedido(), "4321", "Corretora Teste Ltda", {})
    assert cot["numeroFicha"] == 4321 and cot["periodoIndenitario"] == 30 and cot["percentualComissao"] == 0.15
    assert cot["indiceDeReajusteAluguel"] == "IGP_M"
    assert cot["inicioVigenciaContratoLocacao"] == "2027-01-01"
    assert cot["finalVigenciaContratoLocacao"] == "2029-12-31"  # 36 meses, como no exemplo do guia


def test_opcoes_da_conexao_para_as_divergencias_da_documentacao():
    extras = {"comissao_formato": "percentual", "data_formato": "barra", "encargos_zerados": "omitir"}
    cot = montar_cotacao(_pedido(), "4321", "X", extras)
    assert cot["percentualComissao"] == 15.0 and cot["inicioVigenciaContratoLocacao"] == "2027/01/01"
    assert "valorAgua" not in cot["coberturas"] and "valorMultasContratuais" not in cot["coberturas"]
    assert cot["coberturas"]["valorAluguel"] == 2500.0


def test_dados_do_pretendente_e_comissao_sao_exigidos():
    with pytest.raises(TooErro, match="data de nascimento, renda mensal"):
        montar_ficha(_pedido(parametros_seguradoras={}), "X", {})
    with pytest.raises(TooErro, match="faixa de 10% a 40%"):
        montar_cotacao(_pedido(comissao_pct=D("5")), "1", "X", {})


@pytest.mark.parametrize("extra, trecho", [
    ({"cpf": "11222333000181"}, "pessoa física"),
    ({"multiplo_garantia": 45}, "12, 15, 18, 24, 30 vezes"),
    ({"indice_reajuste": "INCC"}, "não aceita o índice INCC"),
    ({"vigencia_meses": 3}, "de 4 a 60 meses"),
    ({"valor_aluguel": D("199.99")}, "pelo menos R$ 200,00"),
    ({"valor_agua": D("14.99")}, "água"),
    ({"valor_aluguel": D("24500"), "valor_condominio": D("600")}, "24.999,00"),
])
def test_regras_do_produto_viram_recusa_sem_chamar_a_too(extra, trecho):
    assert trecho in validar_pedido(_pedido(**extra))
    r = TooAdapter(espera_analise=0).cotar(_pedido(**extra), _cred())
    assert r.status == StatusResultado.RECUSADA and trecho in r.mensagem


# ---------------- fluxo na API ----------------

@responses.activate
def test_credito_aprovado_cota_na_hora():
    _token()
    responses.post(f"{UAT}/fianca/proposta/ficha", json={"numeroProposta": 4321})
    responses.post(f"{UAT}/fianca/credito/{CPF}/4321/analisar", json={})
    _situacao(8, biometria=3)
    _cotacao_e_formas()

    r = TooAdapter(espera_analise=0).cotar(_pedido(), _cred(x_tenant="11.222.333/0001-81"))

    assert r.status == StatusResultado.ACEITA and not r.simulado
    assert r.premio_total == D("7546.95") and r.premio_mensal == D("209.64") and r.parcelas_max == 36
    assert r.protocolo == "4321/2095172"
    assert [c.nome for c in r.coberturas] == ["Aluguel", "Condominio"]  # a não contratada fica de fora
    assert r.lmi_total == D("93000.00")  # verba x período indenitário
    assert "Crédito aprovado" in r.mensagem and "biometria" not in r.mensagem
    chamada = responses.calls[1].request  # a ficha
    assert chamada.headers["Authorization"] == "Bearer tok"
    assert chamada.headers["clientid"] == "id-uat" and chamada.headers["clientsecret"] == "segredo-uat"
    assert chamada.headers["X-Tenant"] == "11222333000181"
    assert json.loads(responses.calls[4].request.body)["numeroFicha"] == 4321


@responses.activate
def test_em_analise_e_depois_consultada_sem_abrir_outra_ficha():
    _token()
    ficha = responses.post(f"{UAT}/fianca/proposta/ficha", json={"proposta": {"numeroProposta": "4321"}})
    responses.post(f"{UAT}/fianca/credito/{CPF}/4321/analisar")
    _situacao(5)
    adapter = TooAdapter(espera_analise=0)

    r = adapter.cotar(_pedido(), _cred())
    assert r.status == StatusResultado.EM_ANALISE and r.reconsultar and r.protocolo == "4321"

    responses.replace(responses.GET, f"{UAT}/fianca/proposta/v3/{CPF}/status/4321",
                      json={"proposta": {"status": 16}, "biometria": {"status": {"codigo": 2}}})
    _cotacao_e_formas()
    r = adapter.consultar(_pedido(), _cred(), "4321")
    assert r.status == StatusResultado.ACEITA and "pré-aprovado" in r.mensagem
    assert "biometria facial" in r.mensagem and "pendente" in r.mensagem
    assert ficha.call_count == 1


@responses.activate
def test_espera_a_analise_automatica_dentro_do_prazo():
    _token()
    responses.post(f"{UAT}/fianca/proposta/ficha", json=4321)
    responses.post(f"{UAT}/fianca/credito/{CPF}/4321/analisar")
    url = f"{UAT}/fianca/proposta/{CPF}/status/4321"  # rota sem /v3, escolhida na conexão
    responses.get(url, json={"status": 2})
    responses.get(url, json={"status": 8})
    _cotacao_e_formas()
    esperas = []
    r = TooAdapter(espera_analise=30, dormir=esperas.append).cotar(_pedido(), _cred(rota_status="sem_v3"))
    assert r.status == StatusResultado.ACEITA and esperas == [5]


@responses.activate
def test_credito_reprovado_vira_recusada_com_o_motivo():
    _token()
    responses.post(f"{UAT}/fianca/proposta/ficha", json={"numeroProposta": 4321})
    responses.post(f"{UAT}/fianca/credito/{CPF}/4321/analisar")
    _situacao(6, motivo="Restrição cadastral")
    r = TooAdapter(espera_analise=0).cotar(_pedido(), _cred())
    assert r.status == StatusResultado.RECUSADA and "Restrição cadastral" in r.mensagem
    assert "reanálise" in r.mensagem and not r.reconsultar


@responses.activate
def test_pendenciada_continua_sendo_acompanhada():
    _token()
    responses.post(f"{UAT}/fianca/proposta/ficha", json={"numeroProposta": 4321})
    responses.post(f"{UAT}/fianca/credito/{CPF}/4321/analisar")
    _situacao(7, motivo="Enviar comprovante de renda")
    r = TooAdapter(espera_analise=0).cotar(_pedido(), _cred())
    assert r.status == StatusResultado.EM_ANALISE and r.reconsultar and "comprovante de renda" in r.mensagem


@responses.activate
def test_erro_http_mostra_a_resposta_da_too_e_nao_repete_o_post():
    _token()
    ficha = responses.post(f"{UAT}/fianca/proposta/ficha", status=400, json={"mensagem": "CEP inválido"})
    with pytest.raises(TooErro, match="HTTP 400.*CEP inválido"):
        TooAdapter(espera_analise=0).cotar(_pedido(), _cred())
    assert ficha.call_count == 1


# ---------------- simulado x real ----------------

def test_too_so_deixa_de_ser_simulada_com_as_credenciais_na_conexao():
    mock = registry.get_adapter(Seguradora.TOO)
    assert isinstance(mock, MockAdapter)
    assert registry.adapter_da_conexao(mock, Seguradora.TOO, None) is mock
    sem_segredo = CredencialConexao(Seguradora.TOO, "HOMOLOGACAO", UAT, "id", None, None)
    assert registry.adapter_da_conexao(mock, Seguradora.TOO, sem_segredo) is mock
    assert isinstance(registry.adapter_da_conexao(mock, Seguradora.TOO, _cred()), TooAdapter)
    # Integrações sem a marca continuam dependendo de SEGURADORAS_REAIS
    junto = registry.get_adapter(Seguradora.JUNTO)
    cred_junto = CredencialConexao(Seguradora.JUNTO, "PRODUCAO", None, "id", "segredo", None)
    assert registry.adapter_da_conexao(junto, Seguradora.JUNTO, cred_junto) is junto


def _ids():
    from app.models import Corretora
    with SessionLocal() as db:
        return db.query(Corretora).order_by(Corretora.id).first().id


def test_conexao_da_too_grava_as_opcoes_no_cadastro(client):
    login(client, "admin@demo.local")
    cor_id = _ids()
    url = f"/cadastros/corretoras/{cor_id}"
    client.post(f"{url}/credenciais", data={
        "seguradora": "TOO", "ambiente": "HOMOLOGACAO", "client_id": "id", "client_secret": "s3gr3d0-xyz",
        "too_cx_x_tenant": "11.222.333/0001-81", "too_cx_rota_status": "sem_v3", "too_cx_espera": "10",
        "too_cx_comissao_formato": "fracao", "csrf_token": csrf(client, url)})
    with SessionLocal() as db:
        cred = db.query(CredencialSeguradora).filter_by(corretora_id=cor_id, seguradora=Seguradora.TOO,
                                                        ambiente=Ambiente.HOMOLOGACAO).one()
        assert descriptografar_json(cred.extras_enc) == {"x_tenant": "11222333000181", "rota_status": "sem_v3",
                                                         "espera_analise_segundos": 10}
    tela = client.get(url).text
    assert "X-Tenant informado" in tela and "s3gr3d0-xyz" not in tela

    r = client.post(f"{url}/credenciais", data={"seguradora": "TOO", "ambiente": "HOMOLOGACAO",
                                                "too_cx_x_tenant": "123", "csrf_token": csrf(client, url)})
    assert "X-Tenant da Too" in r.text
    client.post(f"{url}/credenciais", data={"seguradora": "TOO", "ambiente": "HOMOLOGACAO", "client_id": "id",
                                            "too_cx_sem_tenant": "on", "too_cx_rota_status": "v3",
                                            "csrf_token": csrf(client, url)})
    with SessionLocal() as db:
        cred = db.query(CredencialSeguradora).filter_by(corretora_id=cor_id, seguradora=Seguradora.TOO).one()
        assert descriptografar_json(cred.extras_enc) == {"espera_analise_segundos": 10}


def test_formulario_grava_os_dados_da_too_e_a_retencao_apaga(client):
    login(client, "cliente@demo.local")
    dados = dict(COTACAO_VALIDA, seguradoras=["TOO"], too_data_nascimento="1985-12-10",
                 too_renda_mensal="12.500,24", too_vinculo="Clt", too_profissao="Analista")
    r = client.post("/cotacoes/nova", data=dict(dados, too_profissao="x" * 41, csrf_token=csrf(client, "/cotacoes/nova")))
    assert r.status_code == 422 and "até 40 caracteres" in r.text
    r = client.post("/cotacoes/nova", follow_redirects=False,
                    data=dict(dados, csrf_token=csrf(client, "/cotacoes/nova")))
    cot_id = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        c = db.get(Cotacao, cot_id)
        assert c.parametros_seguradoras["TOO"] == DADOS_TOO
        assert c.resultados[0].simulado  # sem conexão com credenciais, a Too segue simulada
    tela = client.get(f"/cotacoes/{cot_id}/seguradoras/TOO/alterar").text
    assert 'value="12500,24"' in tela and "Dados exigidos pela Too" in tela
    login(client, "admin@demo.local")
    with SessionLocal() as db:
        retencao.anonimizar_cotacao(db, db.get(Cotacao, cot_id), None, "teste")
        assert "TOO" not in (db.get(Cotacao, cot_id).parametros_seguradoras or {})
