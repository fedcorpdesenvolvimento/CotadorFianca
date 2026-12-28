"""Auditoria das conexões com as seguradoras: tokens pedidos/renovados/recusados, alteração de credenciais
(campos, nunca valores secretos), testes de conexão e o contexto (quem, IP, navegador, rota, duração)."""

import pytest
import responses

from app.database import SessionLocal
from app.enums import Seguradora
from app.models import Auditoria, CredencialSeguradora, Corretora
from app.seguradoras.pottencial import cliente as pottencial
from app.seguradoras.too.cliente import TokenProvider, TooSegurosConfig
from app.services import contexto

from .conftest import csrf, login

CLIENT_ID = "cliente-id-de-teste-1234"
SEGREDO = "segredo-muito-secreto-987"
POTTENCIAL_TOKEN = "https://api-hml.pottencial.com.br/oauth/v3/access-token"
TOO_TOKEN = "https://openapi-uat.tooseguros.com.br/authentication"


def _registros(acao, **filtros):
    with SessionLocal() as db:
        return db.query(Auditoria).filter_by(acao=acao, **filtros).order_by(Auditoria.id).all()


def _sem_segredo(registro):
    texto = " ".join(str(v) for v in vars(registro).values())
    assert SEGREDO not in texto and CLIENT_ID not in texto and "tok-secreto" not in texto


@pytest.fixture(autouse=True)
def _limpo():
    pottencial._tokens.clear()
    yield
    pottencial._tokens.clear()
    with SessionLocal() as db:
        db.query(CredencialSeguradora).filter_by(seguradora=Seguradora.TOKIO).delete()
        db.commit()


@responses.activate
def test_token_da_pottencial_fica_na_auditoria_com_quem_disparou():
    responses.post(POTTENCIAL_TOKEN, json={"access_token": "tok-secreto", "expires_in": 3600}, status=201)
    antes = len(_registros("SEG_AUTENTICACAO"))
    marca = contexto.abrir({"usuario_id": None, "usuario_email": "operador@teste.local", "usuario_perfil": "FEDCORP",
                            "ip": "200.1.2.3", "navegador": "Navegador de Teste", "rota": "POST /cotacoes/nova",
                            "origem": "portal"})
    try:
        config = pottencial.PottencialConfig(base_url="https://api-hml.pottencial.com.br", client_id=CLIENT_ID,
                                             client_secret=SEGREDO)
        pottencial.PottencialClient(config).token()
        pottencial.PottencialClient(config).token(renovar=True)
    finally:
        contexto.fechar(marca)
    novos = _registros("SEG_AUTENTICACAO")[antes:]
    assert len(novos) == 2
    primeiro, renovado = novos
    assert primeiro.entidade == "Seguradora POTTENCIAL" and primeiro.resultado == "OK"
    assert "TOKEN_OBTIDO" in primeiro.detalhe and "primeiro token" in primeiro.detalhe
    assert "client_id …1234" in primeiro.detalhe and "api-hml.pottencial.com.br" in primeiro.detalhe
    assert primeiro.usuario_email == "operador@teste.local" and primeiro.usuario_perfil == "FEDCORP"
    assert primeiro.ip == "200.1.2.3" and primeiro.navegador == "Navegador de Teste"
    assert primeiro.rota == "POST /cotacoes/nova" and primeiro.duracao_ms is not None and primeiro.inicio_em
    assert "TOKEN_RENOVADO" in renovado.detalhe and "HTTP 401" in renovado.detalhe
    for r in novos:
        _sem_segredo(r)


@responses.activate
def test_token_recusado_da_too_fica_como_recusado_e_tarefa_automatica_aparece_como_origem():
    responses.post(TOO_TOKEN, json={"error": "invalid_client"}, status=401)
    antes = len(_registros("SEG_AUTENTICACAO"))
    provedor = TokenProvider(TooSegurosConfig(client_id=CLIENT_ID, client_secret=SEGREDO,
                                              base_url="https://openapi-uat.tooseguros.com.br"))
    with contexto.de_sistema("consulta periódica"), pytest.raises(Exception):
        provedor.get_token()
    (registro,) = _registros("SEG_AUTENTICACAO")[antes:]
    assert registro.resultado == "RECUSADO" and "TOKEN_RECUSADO" in registro.detalhe and "HTTP 401" in registro.detalhe
    assert registro.origem == "consulta periódica" and registro.usuario_email is None
    _sem_segredo(registro)


def test_alterar_credencial_registra_campos_alterados_sem_valores(client):
    login(client, "admin@demo.local")
    with SessionLocal() as db:
        cor_id = db.query(Corretora).first().id
    url = f"/cadastros/corretoras/{cor_id}"

    def salvar(**campos):
        client.post(f"{url}/credenciais", data={"seguradora": "TOKIO", "ambiente": "HOMOLOGACAO",
                                                "csrf_token": csrf(client, url), **campos},
                    headers={"User-Agent": "Navegador-Auditoria/1.0", "X-Forwarded-For": "189.10.20.30"})

    salvar(client_id=CLIENT_ID, client_secret=SEGREDO, base_url="https://api.tokiomarine.com.br")
    criado = _registros("CRIAR", entidade="CredencialSeguradora")[-1]
    assert criado.resultado == "OK" and criado.usuario_perfil == "ADMIN"
    assert {"client_id", "client_secret", "base_url"} <= set(criado.campos.split(", "))
    assert criado.navegador == "Navegador-Auditoria/1.0" and criado.ip_encaminhado == "189.10.20.30"
    assert criado.rota == f"POST {url}/credenciais" and "client_id (vazio) -> …1234" in criado.detalhe
    _sem_segredo(criado)

    salvar(client_id=CLIENT_ID, client_secret="outro-segredo", base_url="https://api.tokiomarine.com.br")
    alterado = _registros("ALTERAR", entidade="CredencialSeguradora")[-1]
    assert alterado.campos == "client_secret" and "outro-segredo" not in str(vars(alterado))

    salvar(client_id=CLIENT_ID, base_url="https://api.tokiomarine.com.br")  # segredo em branco = mantém
    assert _registros("ALTERAR", entidade="CredencialSeguradora")[-1].campos == "nenhum campo mudou"

    with SessionLocal() as db:
        cred_id = db.query(CredencialSeguradora).filter_by(seguradora=Seguradora.TOKIO).one().id
    client.post(f"/cadastros/credenciais/{cred_id}/testar", data={"csrf_token": csrf(client, url)})
    teste = _registros("TESTAR_CONEXAO", entidade="CredencialSeguradora")[-1]
    assert teste.resultado == "FALHA" and teste.duracao_ms is not None and "TOKIO" in teste.detalhe


def test_tela_de_auditoria_mostra_o_contexto(client):
    login(client, "admin@demo.local")
    r = client.get("/auditoria?acao=LOGIN&resultado=")
    assert r.status_code == 200 and "Navegador:" in r.text and "Rota: POST /login" in r.text
