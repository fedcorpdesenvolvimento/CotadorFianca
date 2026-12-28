"""Correções da auditoria de segurança de 28/12/2026: URLs das seguradoras, endereço público, erros e cookie."""
from types import SimpleNamespace

import pytest
import responses

from app import config
from app.database import SessionLocal
from app.enums import Ambiente, Seguradora
from app.models import Corretora, CredencialSeguradora, SeguradoraAmbiente
from app.protecao import problema_na_url
from app.routers import cadastros
from app.security import criptografar
from app.seguradoras.dominios import DOMINIOS, problema_na_url_da_seguradora
from app.seguradoras.junto import mcp as junto_mcp
from app.seguradoras.pottencial.cliente import PottencialConfig, PottencialErro
from app.services import acesso

from .conftest import csrf, login

TOO = ("tooseguros.com.br",)


@pytest.mark.parametrize("url", [
    "https://openapi-uat.tooseguros.com.br", "https://tooseguros.com.br/api/v2", "https://API.TooSeguros.com.br:443/",
])
def test_url_autorizada_passa(url):
    assert problema_na_url(url, TOO) is None


@pytest.mark.parametrize("url", [
    "", "http://openapi-uat.tooseguros.com.br", "ftp://tooseguros.com.br",
    "https://malicioso.exemplo", "https://tooseguros.com.br.malicioso.exemplo", "https://falsotooseguros.com.br",
    "https://usuario:senha@tooseguros.com.br", "https://tooseguros.com.br@malicioso.exemplo",
    "https://127.0.0.1", "https://10.0.0.5/api", "https://[::1]/", "https://169.254.169.254/latest",
    "https://tooseguros.com.br:8443", "https://tooseguros.com.br\\@malicioso.exemplo", "https://too seguros.com.br",
    "https://", "//tooseguros.com.br",
])
def test_url_fora_da_regra_e_recusada(url):
    assert problema_na_url(url, TOO)


def test_toda_seguradora_tem_dominio_e_um_nao_vale_para_a_outra():
    assert set(DOMINIOS) == {s.value for s in Seguradora}
    assert problema_na_url_da_seguradora(Seguradora.POTTENCIAL, "https://api-hml.pottencial.com.br") is None
    assert problema_na_url_da_seguradora(Seguradora.TOO, "https://api-hml.pottencial.com.br")
    assert problema_na_url_da_seguradora("JUNTO", "https://ms-gateway.juntoseguros.com/mcp-api-guarantee/mcp") is None


def test_ambiente_da_seguradora_recusa_dominio_de_fora(client):
    login(client, "admin@demo.local")
    url = "/cadastros/seguradoras/PORTO"
    dados = {"base_url": "https://malicioso.exemplo", "token_path": "/token", "timeout_segundos": "30",
             "token_skew_segundos": "300", "ativo": "on", "csrf_token": csrf(client, url)}
    r = client.post(f"{url}/ambientes/PRODUCAO", data=dados)
    assert "Base URL recusada" in r.text and "portoseguro.com.br" in r.text
    with SessionLocal() as db:
        assert not db.query(SeguradoraAmbiente).filter_by(base_url="https://malicioso.exemplo").first()


def _conexao_tokio() -> tuple[int, int]:
    with SessionLocal() as db:
        cor_id = db.query(Corretora).first().id
        db.query(CredencialSeguradora).filter_by(corretora_id=cor_id, seguradora=Seguradora.TOKIO).delete()
        cred = CredencialSeguradora(corretora_id=cor_id, seguradora=Seguradora.TOKIO, ambiente=Ambiente.HOMOLOGACAO,
                                    client_id="cliente-1", client_secret_enc=criptografar("segredo-de-teste"), ativa=True)
        db.add(cred)
        db.commit()
        return cor_id, cred.id


def _apagar_tokio():
    with SessionLocal() as db:
        db.query(CredencialSeguradora).filter_by(seguradora=Seguradora.TOKIO).delete()
        db.commit()


def test_conexao_da_corretora_recusa_dominio_de_fora_na_criacao_e_na_edicao(client):
    cor_id, cred_id = _conexao_tokio()
    try:
        login(client, "admin@demo.local")
        pagina = f"/cadastros/corretoras/{cor_id}"
        r = client.post(f"{pagina}/credenciais", data={
            "seguradora": "TOKIO", "ambiente": "HOMOLOGACAO", "client_id": "cliente-1",
            "base_url": "https://10.0.0.5", "csrf_token": csrf(client, pagina)})
        assert "Base URL recusada" in r.text
        editar = f"/cadastros/credenciais/{cred_id}/editar"
        r = client.post(editar, follow_redirects=False, data={
            "ambiente": "HOMOLOGACAO", "base_url": "https://usuario:senha@tokiomarine.com.br",
            "client_id": "cliente-1", "client_secret": "", "codigo_corretor": "", "extras": "", "ativa": "on",
            "csrf_token": csrf(client, editar)})
        assert r.status_code == 422 and "Base URL recusada" in r.text
        with SessionLocal() as db:
            assert db.get(CredencialSeguradora, cred_id).base_url is None
    finally:
        _apagar_tokio()


def test_cliente_da_pottencial_recusa_endereco_de_fora_mesmo_ja_gravado():
    with pytest.raises(PottencialErro, match="recusada"):
        PottencialConfig(base_url="https://malicioso.exemplo", client_id="c", client_secret="s")
    assert PottencialConfig(base_url="https://api-hml.pottencial.com.br", client_id="c", client_secret="s")


def test_url_do_portal_nao_segue_o_cabecalho_host(monkeypatch):
    def pedido(host):
        return SimpleNamespace(url=SimpleNamespace(hostname=host), base_url=f"http://{host}/")

    assert acesso.url_do_portal(pedido("testserver")) == "http://testserver"      # desenvolvimento e testes
    assert acesso.url_do_portal(pedido("malicioso.exemplo")) == ""                # Host forjado não vira link
    cfg = SimpleNamespace(app_base_url="https://portal.exemplo.com.br/")
    monkeypatch.setattr(acesso, "get_settings", lambda: cfg)
    assert acesso.url_do_portal(pedido("malicioso.exemplo")) == "https://portal.exemplo.com.br"
    assert acesso.url_do_portal(None) == "https://portal.exemplo.com.br"


def test_junto_conectar_exige_app_base_url_quando_o_host_nao_e_local(client):
    with SessionLocal() as db:
        cor_id = db.query(Corretora).first().id
        db.query(CredencialSeguradora).filter_by(corretora_id=cor_id, seguradora=Seguradora.JUNTO).delete()
        cred = CredencialSeguradora(corretora_id=cor_id, seguradora=Seguradora.JUNTO, ambiente=Ambiente.PRODUCAO,
                                    ativa=True)
        db.add(cred)
        db.commit()
        cred_id = cred.id
    try:
        login(client, "admin@demo.local")
        token = csrf(client, "/cadastros/seguradoras/JUNTO")
        r = client.post(f"/cadastros/credenciais/{cred_id}/junto/conectar", data={"csrf_token": token},
                        headers={"host": "malicioso.exemplo"})
        assert "Configure APP_BASE_URL" in r.text
    finally:
        with SessionLocal() as db:
            db.query(CredencialSeguradora).filter_by(id=cred_id).delete()
            db.commit()


def test_falha_de_integracao_na_tela_nao_repete_a_resposta_da_seguradora():
    class Resposta(Exception):
        status_code = 401

    assert cadastros._falha_para_tela(Resposta("corpo com CPF 000.000.000-00")) == "a seguradora respondeu HTTP 401."
    assert "sem client_id" in cadastros._falha_para_tela(PottencialErro("Conexão da Pottencial sem client_id."))
    assert cadastros._falha_para_tela(KeyError("dado interno")) == "erro inesperado (KeyError)."


@responses.activate
def test_erro_oauth_da_junto_leva_so_o_codigo_nunca_o_corpo():
    url = "https://ms-gateway.juntoseguros.com/oauth/token"
    responses.add(responses.POST, url, status=400,
                  json={"error": "invalid_grant", "error_description": "detalhe interno que não deve aparecer"})
    with pytest.raises(junto_mcp.JuntoMcpError) as erro:
        junto_mcp._pedir_token(url, {"grant_type": "refresh_token"}, None)
    assert "invalid_grant" in str(erro.value) and "detalhe interno" not in str(erro.value)


@responses.activate
def test_cliente_nao_segue_redirecionamento_para_outro_endereco():
    url = "https://ms-gateway.juntoseguros.com/oauth/token"
    responses.add(responses.POST, url, status=302, headers={"Location": "https://malicioso.exemplo/token"})
    responses.add(responses.POST, "https://malicioso.exemplo/token", json={"access_token": "x"})
    with pytest.raises(junto_mcp.JuntoMcpError):
        junto_mcp._pedir_token(url, {"grant_type": "refresh_token"}, None)
    assert [c.request.url for c in responses.calls] == [url]


def test_portal_nao_sobe_em_https_com_cookie_sem_secure():
    def cfg(base, seguro):
        return SimpleNamespace(app_base_url=base, session_https_only=seguro)

    assert "SESSION_HTTPS_ONLY" in config.problema_na_configuracao(cfg("https://portal.exemplo.com.br", False))
    assert config.problema_na_configuracao(cfg("https://portal.exemplo.com.br", True)) is None
    assert config.problema_na_configuracao(cfg("http://localhost:8000", False)) is None
    assert config.problema_na_configuracao(cfg("", False)) is None
