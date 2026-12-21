"""Consultas à BigData pelo formulário de cotação (nome por CPF/CNPJ, cidade/UF por CEP). Sem rede."""

import json

import pytest
import responses

from app.database import SessionLocal
from app.models import Administradora, ConsultaExterna, Usuario
from app.routers import consultas

from .conftest import csrf, login

BASE = "https://plataforma.bigdatacorp.com.br"
OK = {"Code": 0, "Message": "OK"}
PESSOA = {"Result": [{"BasicData": {"Name": "MARIA DA SILVA", "TaxIdStatus": "REGULAR",
                                    "BirthDate": "1985-12-10T00:00:00Z"}}],
          "Status": {"basic_data": [OK]}}


def _liberar(valor: bool) -> int:
    """Liga/desliga a consulta automática na administradora do usuário cliente de demonstração."""
    with SessionLocal() as db:
        adm = db.query(Usuario).filter_by(email="cliente@demo.local").one().administradora
        adm.consulta_automatica = valor
        db.commit()
        return adm.id


@pytest.fixture
def liberada():
    adm_id = _liberar(True)
    yield adm_id
    _liberar(False)


def _post(client, tipo, **campos):
    return client.post(f"/api/consultas/{tipo}", data={**campos, "csrf_token": csrf(client, "/cotacoes/nova")})


@responses.activate
def test_nome_pelo_cpf_e_registro_da_consulta(client, liberada):
    responses.post(f"{BASE}/pessoas", json=PESSOA)
    login(client, "cliente@demo.local")
    r = _post(client, "documento", documento="529.982.247-25")
    assert r.status_code == 200 and r.json() == {"nome": "MARIA DA SILVA", "situacao": "REGULAR",
                                               "nascimento": "1985-12-10"}
    pedido = responses.calls[0].request
    assert json.loads(pedido.body) == {"Datasets": "basic_data", "q": "doc{52998224725}", "Limit": 1}
    assert pedido.headers["AccessToken"] == "token-de-teste" and pedido.headers["TokenId"] == "id-de-teste"
    with SessionLocal() as db:
        reg = db.query(ConsultaExterna).order_by(ConsultaExterna.id.desc()).first()
        assert (reg.tipo, reg.resultado, reg.administradora_id) == ("PESSOA", "OK", liberada)
        assert reg.referencia == "***982247**" and "52998224725" not in reg.referencia  # CPF mascarado


@responses.activate
def test_razao_social_pelo_cnpj(client, liberada):
    responses.post(f"{BASE}/empresas", json={
        "Result": [{"BasicData": {"OfficialName": "EMPRESA LOCATARIA LTDA", "TaxIdStatus": "ATIVA"}}],
        "Status": {"basic_data": [OK]}})
    login(client, "cliente@demo.local")
    r = _post(client, "documento", documento="11.222.333/0001-81")
    assert r.status_code == 200 and r.json() == {"nome": "EMPRESA LOCATARIA LTDA", "situacao": "ATIVA"}
    assert json.loads(responses.calls[0].request.body)["q"] == "doc{11222333000181}"


@responses.activate
def test_sem_a_flag_da_administradora_a_bigdata_nao_e_chamada(client):
    adm_id = _liberar(False)
    login(client, "cliente@demo.local")
    assert _post(client, "documento", documento="52998224725").status_code == 403
    assert _post(client, "cep", cep="01310100").status_code == 403
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    # usuário interno: vale a flag da administradora escolhida no formulário
    login(client, "fedcorp@demo.local")
    assert _post(client, "documento", documento="52998224725", administradora_id=str(adm_id)).status_code == 403
    assert _post(client, "documento", documento="52998224725").status_code == 403  # sem administradora
    assert not responses.calls
    assert 'data-consulta-adm=""' in client.get("/cotacoes/nova").text


@responses.activate
def test_nao_encontrado_invalido_falha_e_limite(client, liberada, monkeypatch):
    login(client, "cliente@demo.local")
    assert _post(client, "documento", documento="111.111.111-11").status_code == 422 and not responses.calls
    # "não encontrado" vem com status OK e BasicData quase vazio
    responses.post(f"{BASE}/pessoas", json={
        "Result": [{"BasicData": {"TaxIdStatusDate": "0001-01-01T00:00:00"}}], "Status": {"basic_data": [OK]}})
    assert _post(client, "documento", documento="52998224725").status_code == 404
    responses.replace(responses.POST, f"{BASE}/pessoas", status=500)
    r = _post(client, "documento", documento="52998224725")
    assert r.status_code == 502 and "HTTP 500" in r.json()["detail"]
    chamadas = len(responses.calls)
    monkeypatch.setattr(consultas, "LIMITE_POR_HORA", 1)
    assert _post(client, "documento", documento="52998224725").status_code == 429
    assert len(responses.calls) == chamadas  # no limite, nem chama a BigData


@responses.activate
def test_cidade_e_uf_pelo_cep(client, liberada):
    responses.post(f"{BASE}/enderecos", json={"Status": {"counties_map": [OK]}, "Result": [{"CountiesData": {
        "Counties": [{"State": "35", "City": "São Paulo"}, {"State": "SP", "City": "São Paulo"}]}}]})
    login(client, "cliente@demo.local")
    r = _post(client, "cep", cep="01310-100")
    assert r.status_code == 200 and r.json() == {"cidade": "São Paulo", "uf": "SP"}
    assert json.loads(responses.calls[0].request.body)["q"] == "zipcode{01310100}"
    assert _post(client, "cep", cep="123").status_code == 422


def test_consultas_exigem_login_e_csrf(client):
    assert client.post("/api/consultas/documento", data={"documento": "52998224725"}).status_code == 400  # sem CSRF
    token = csrf(client)  # página de login: sessão sem usuário
    r = client.post("/api/consultas/documento", data={"documento": "52998224725", "csrf_token": token},
                    follow_redirects=False)
    assert r.status_code == 303


def test_formulario_comeca_pelo_documento_e_indica_a_liberacao(client, liberada):
    login(client, "cliente@demo.local")
    html = client.get("/cotacoes/nova").text
    assert html.index('id="cpf"') < html.index('id="nome"') and 'data-doc="1"' in html
    assert 'data-consulta-adm="todas"' in html


def test_admin_liga_a_flag_no_cadastro_da_administradora(client):
    login(client, "admin@demo.local")
    with SessionLocal() as db:
        adm = db.query(Administradora).first()
        adm_id, dados = adm.id, {"razao_social": adm.razao_social, "cnpj": adm.cnpj,
                                 "corretora_padrao_id": str(adm.corretora_padrao_id or "")}
    url = f"/cadastros/administradoras/{adm_id}"
    assert "consulta_automatica" in client.get(url).text
    try:
        client.post(url, data={**dados, "ativa": "on", "consulta_automatica": "on", "csrf_token": csrf(client, url)})
        with SessionLocal() as db:
            assert db.get(Administradora, adm_id).consulta_automatica is True
    finally:
        client.post(url, data={**dados, "ativa": "on", "csrf_token": csrf(client, url)})
    with SessionLocal() as db:
        adm = db.get(Administradora, adm_id)
        assert adm.consulta_automatica is False and adm.ativa and adm.corretora_padrao_id


def test_data_de_nascimento_invalida_ou_vazia_vem_em_branco():
    from app.services.bigdata import _data
    assert _data("1985-12-10T00:00:00Z") == "1985-12-10"
    for ruim in (None, "", "0001-01-01T00:00:00", "10/12/1985", "2999-01-01"):
        assert _data(ruim) == "", ruim
