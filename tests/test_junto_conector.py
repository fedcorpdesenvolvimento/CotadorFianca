"""Conector MCP da Junto: login OAuth (DCR + PKCE), tokens criptografados e chamadas MCP. Sem rede."""

import json
import time
from urllib.parse import parse_qs, urlparse

import responses

from app.database import SessionLocal
from app.enums import Ambiente, Seguradora
from app.models import Corretora, CredencialSeguradora
from app.security import criptografar_json, descriptografar_json
from app.seguradoras.clients.junto_mcp import JuntoMcpClient
from app.services import junto_conector

from .conftest import csrf, login

BASE = "https://ms-gateway.juntoseguros.com/mcp-api-guarantee"
MCP = f"{BASE}/mcp"
PAGINA = "/cadastros/seguradoras/JUNTO"
FERRAMENTAS = [{"name": "cotar", "description": "Cria cotação", "inputSchema": {"type": "object"}}]


def _mock_oauth():
    responses.get(f"{BASE}/.well-known/oauth-protected-resource",
                  json={"resource": MCP, "authorization_servers": [BASE]})
    responses.get(f"{BASE}/.well-known/oauth-authorization-server", json={
        "authorization_endpoint": f"{BASE}/authorize", "token_endpoint": f"{BASE}/token",
        "registration_endpoint": f"{BASE}/register"})
    responses.post(f"{BASE}/register", json={"client_id": "cli-123", "client_secret": "seg-dcr"}, status=201)


def _mcp(request):
    """Simula o conector: 401 sem token; JSON-RPC (em SSE no tools/list) com token."""
    if request.headers.get("Authorization") != "Bearer tok-1":
        return 401, {"WWW-Authenticate": f'Bearer resource_metadata="{BASE}/.well-known/oauth-protected-resource"'}, ""
    msg = json.loads(request.body)
    if msg["method"] == "initialize":
        corpo = {"jsonrpc": "2.0", "id": msg["id"], "result": {"protocolVersion": "2025-06-18"}}
        return 200, {"Content-Type": "application/json", "Mcp-Session-Id": "sessao-9"}, json.dumps(corpo)
    if msg["method"] == "notifications/initialized":
        return 202, {}, ""
    assert request.headers["Mcp-Session-Id"] == "sessao-9"
    if msg["method"] == "tools/list":
        corpo = {"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": FERRAMENTAS}}
        return 200, {"Content-Type": "text/event-stream"}, f"event: message\ndata: {json.dumps(corpo)}\n\n"
    corpo = {"jsonrpc": "2.0", "id": msg["id"], "result": {"content": [{"type": "text", "text": "ok"}],
                                                          "structuredContent": {"eco": msg["params"]}}}
    return 200, {"Content-Type": "application/json"}, json.dumps(corpo)


def _cred_junto() -> int:
    with SessionLocal() as db:
        cor_id = db.query(Corretora).first().id
        cred = db.query(CredencialSeguradora).filter_by(
            corretora_id=cor_id, seguradora=Seguradora.JUNTO, ambiente=Ambiente.PRODUCAO).first()
        if not cred:
            cred = CredencialSeguradora(corretora_id=cor_id, seguradora=Seguradora.JUNTO, ambiente=Ambiente.PRODUCAO)
        cred.extras_enc = criptografar_json({"produto": "x"})
        db.add(cred)
        db.commit()
        return cred.id


def _extras(cred_id: int) -> dict:
    with SessionLocal() as db:
        return descriptografar_json(db.get(CredencialSeguradora, cred_id).extras_enc)


@responses.activate
def test_fluxo_conectar_listar_e_desconectar(client):
    _mock_oauth()
    responses.add_callback(responses.POST, MCP, callback=_mcp)
    responses.post(f"{BASE}/token", json={"access_token": "tok-1", "refresh_token": "ref-1", "expires_in": 3600})
    cred_id = _cred_junto()
    login(client, "admin@demo.local")

    r = client.post(f"/cadastros/credenciais/{cred_id}/junto/conectar",
                    data={"csrf_token": csrf(client, PAGINA)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"{BASE}/authorize?")
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["client_id"] == ["cli-123"] and q["code_challenge_method"] == ["S256"] and q["resource"] == [MCP]
    assert q["redirect_uri"][0].endswith("/cadastros/junto/callback")

    # state errado não conclui
    assert "inválido" in client.get("/cadastros/junto/callback?code=abc&state=errado").text
    assert "mcp" not in _extras(cred_id)

    client.post(f"/cadastros/credenciais/{cred_id}/junto/conectar", data={"csrf_token": csrf(client, PAGINA)},
                follow_redirects=False)
    state = _extras(cred_id)["mcp_pendente"]["state"]
    r = client.get(f"/cadastros/junto/callback?code=abc&state={state}")
    assert "conectado" in r.text and "tok-1" not in r.text and "Ferramentas" in r.text
    extras = _extras(cred_id)
    assert extras["mcp"]["access_token"] == "tok-1" and "mcp_pendente" not in extras and extras["produto"] == "x"
    troca = parse_qs(next(c.request.body for c in responses.calls if c.request.url == f"{BASE}/token"))
    assert troca["grant_type"] == ["authorization_code"] and troca["client_secret"] == ["seg-dcr"]
    assert troca["code_verifier"][0]

    r = client.post(f"/cadastros/credenciais/{cred_id}/testar",
                    data={"voltar": PAGINA, "csrf_token": csrf(client, PAGINA)})
    assert "conexão OK" in r.text and "cotar" in r.text
    r = client.get(f"/cadastros/credenciais/{cred_id}/junto/ferramentas")
    assert r.status_code == 200 and "Cria cotação" in r.text

    # editar "extras" pela tela não apaga os tokens do conector
    with SessionLocal() as db:
        cor_id = db.get(CredencialSeguradora, cred_id).corretora_id
    client.post(f"/cadastros/corretoras/{cor_id}/credenciais", data={
        "seguradora": "JUNTO", "ambiente": "PRODUCAO", "extras": '{"produto": "y", "mcp": {"access_token": "falso"}}',
        "csrf_token": csrf(client, f"/cadastros/corretoras/{cor_id}")})
    extras = _extras(cred_id)
    assert extras["produto"] == "y" and extras["mcp"]["access_token"] == "tok-1"

    client.post(f"/cadastros/credenciais/{cred_id}/junto/desconectar", data={"csrf_token": csrf(client, PAGINA)})
    assert "mcp" not in _extras(cred_id)


@responses.activate
def test_token_vencido_e_renovado_antes_da_chamada():
    responses.add_callback(responses.POST, MCP, callback=_mcp)
    responses.post(f"{BASE}/token", json={"access_token": "tok-1", "expires_in": 600})
    cred_id = _cred_junto()
    with SessionLocal() as db:
        cred = db.get(CredencialSeguradora, cred_id)
        cred.extras_enc = criptografar_json({"mcp": {
            "access_token": "velho", "refresh_token": "ref-1", "expira_em": int(time.time()) - 10,
            "client_id": "cli-123", "client_secret": "seg-dcr", "token_endpoint": f"{BASE}/token", "mcp_url": MCP}})
        db.commit()
        resultado = junto_conector.cliente(db, cred).chamar("cotar", {"valor": "1"})
    assert resultado["structuredContent"]["eco"] == {"name": "cotar", "arguments": {"valor": "1"}}
    mcp = _extras(cred_id)["mcp"]
    assert mcp["access_token"] == "tok-1" and mcp["refresh_token"] == "ref-1" and mcp["expira_em"] > time.time()


@responses.activate
def test_token_recusado_pede_reconexao():
    responses.add_callback(responses.POST, MCP, callback=_mcp)
    try:
        JuntoMcpClient(MCP, "invalido").listar_ferramentas()
        raise AssertionError("deveria falhar")
    except RuntimeError as exc:
        assert "401" in str(exc)


def test_rotas_do_conector_so_admin(client):
    cred_id = _cred_junto()
    login(client, "fedcorp@demo.local")
    assert client.get(f"/cadastros/credenciais/{cred_id}/junto/ferramentas").status_code == 403
    assert client.get("/cadastros/junto/callback?code=a&state=b").status_code == 403
