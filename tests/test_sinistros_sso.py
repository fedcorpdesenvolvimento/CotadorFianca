"""Entrada sem login no Sistema de Sinistros (SSO por token de uso único). Sem rede."""

import json
from types import SimpleNamespace

import pytest
import requests
import responses

from app.config import get_settings
from app.database import SessionLocal
from app.models import Administradora, Auditoria, Usuario
from app.security import descriptografar
from app.services import sinistros_sso

from .conftest import csrf, login

BASE = "https://sinistros.exemplo.com.br"
TOKEN = f"{BASE}/api/integracao/sso/token"
CHAVE = "fcs_" + "a" * 43
EMAIL = "cliente@demo.local"


@pytest.fixture
def integracao(monkeypatch):
    """Endereço do sistema de sinistros configurado e chave gravada na administradora do cliente."""
    cfg = SimpleNamespace(**{**get_settings().__dict__, "sinistros_base_url": BASE})
    monkeypatch.setattr(sinistros_sso, "get_settings", lambda: cfg)
    from app.templating import templates
    monkeypatch.setitem(templates.env.globals, "sinistros_url", BASE)
    with SessionLocal() as db:
        adm_id = db.query(Usuario).filter_by(email=EMAIL).one().administradora_id
    yield adm_id
    with SessionLocal() as db:
        db.get(Administradora, adm_id).sinistros_chave_enc = None
        db.commit()


def _gravar_chave(client, adm_id, chave=CHAVE, **extra):
    url = f"/cadastros/administradoras/{adm_id}"
    login(client, "admin@demo.local")
    r = client.post(f"{url}/sinistros-chave", data={"chave": chave, "csrf_token": csrf(client, url), **extra})
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    return r


def test_chave_fica_criptografada_e_nunca_volta_para_a_tela(client, integracao):
    assert "Chave inválida" in _gravar_chave(client, integracao, chave="123").text
    r = _gravar_chave(client, integracao)
    assert "Chave gravada" in r.text and CHAVE not in r.text
    with SessionLocal() as db:
        gravada = db.get(Administradora, integracao).sinistros_chave_enc
        assert gravada != CHAVE and descriptografar(gravada) == CHAVE
        assert CHAVE not in " ".join(str(a.detalhe) for a in db.query(Auditoria))
    assert "Chave removida" in _gravar_chave(client, integracao, chave="", remover="1").text
    with SessionLocal() as db:
        assert db.get(Administradora, integracao).sinistros_chave_enc is None


@responses.activate
def test_entrada_pede_o_link_de_servidor_a_servidor_e_redireciona(client, integracao):
    _gravar_chave(client, integracao)
    link = f"{BASE}/sso#t=TOKENDEUSOUNICO"
    responses.post(TOKEN, json={"url": link, "validade_segundos": 60}, status=201)
    login(client, EMAIL)
    menu = client.get("/").text.split('class="menu"')[1]
    assert "/sinistros/entrar?destino=%23/sinistros/novo" in menu and 'href="/sinistros/novo"' not in menu

    r = client.get("/sinistros/entrar?destino=%23/sinistros/novo", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == link
    pedido = responses.calls[0].request
    assert pedido.headers["X-API-Key"] == CHAVE  # a chave vai no cabeçalho, do servidor
    assert json.loads(pedido.body) == {"email": EMAIL, "nome": "Cliente Imobiliária", "destino": "#/sinistros/novo"}
    assert "senha" not in pedido.body.decode().lower()

    # um link novo a cada clique; destino fora da lista cai no painel
    client.get("/sinistros/entrar?destino=https://malicioso.exemplo", follow_redirects=False)
    assert len(responses.calls) == 2 and json.loads(responses.calls[1].request.body)["destino"] == "#/"
    with SessionLocal() as db:
        registro = db.query(Auditoria).filter_by(acao="SSO_SINISTROS").order_by(Auditoria.id.desc()).first()
        assert registro.usuario_email == EMAIL and "TOKENDEUSOUNICO" not in str(registro.detalhe)


@responses.activate
def test_falhas_do_sso_mostram_mensagem_e_o_login_tradicional(client, integracao):
    _gravar_chave(client, integracao)
    login(client, EMAIL)

    responses.post(TOKEN, status=404, json={"erro": "usuário não cadastrado"})
    r = client.get("/sinistros/entrar", follow_redirects=False)
    assert r.status_code == 403 and "não tem acesso ao sistema de sinistros" in r.text and BASE in r.text

    # resposta real do sistema de sinistros em 01/12/2026: o motivo aparece na tela e na auditoria
    responses.replace(responses.POST, TOKEN, status=403,
                      json={"erro": "O usuário não pertence à administradora desta chave."})
    r = client.get("/sinistros/entrar", follow_redirects=False)
    assert r.status_code == 403 and "não autorizou a entrada automática" in r.text and "Tentar de novo" in r.text
    assert "Motivo informado pelo sistema de sinistros" in r.text and "não pertence à administradora desta chave" in r.text
    with SessionLocal() as db:
        ultimo = db.query(Auditoria).filter_by(acao="SSO_SINISTROS").order_by(Auditoria.id.desc()).first()
        assert "não pertence à administradora" in ultimo.detalhe

    responses.replace(responses.POST, TOKEN, body=requests.exceptions.ConnectTimeout("sem resposta"))
    r = client.get("/sinistros/entrar", follow_redirects=False)
    assert r.status_code == 503 and "não respondeu" in r.text and "Abrir o login do sistema de sinistros" in r.text

    # resposta apontando para outro endereço nunca vira redirecionamento
    responses.replace(responses.POST, TOKEN, status=201, json={"url": "https://outro.exemplo/sso#t=x"})
    r = client.get("/sinistros/entrar", follow_redirects=False)
    assert r.status_code == 503 and "endereço inesperado" in r.text
    assert CHAVE not in r.text


@responses.activate
def test_sem_chave_ou_usuario_interno_nao_chama_o_sistema_de_sinistros(client, integracao):
    login(client, EMAIL)  # administradora sem chave: menu local e mensagem de não configurado
    assert 'href="/sinistros/novo"' in client.get("/").text
    r = client.get("/sinistros/entrar", follow_redirects=False)
    assert r.status_code == 403 and "ainda não tem a entrada automática" in r.text
    client.post("/logout", data={"csrf_token": csrf(client, "/")})

    _gravar_chave(client, integracao)
    login(client, "fedcorp@demo.local")  # usuário interno não pertence a administradora: sem SSO
    menu = client.get("/").text.split('class="menu"')[1]
    assert "Sistema de sinistros (login)" in menu and f'href="{BASE}"' in menu
    assert client.get("/sinistros/entrar", follow_redirects=False).status_code == 403
    assert not responses.calls
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    assert client.get("/sinistros/entrar", follow_redirects=False).status_code == 303  # exige login no portal
