import base64
import threading
from urllib.parse import parse_qs

import pytest
import responses

from app.seguradoras.clients.too_seguros import (
    ApiError,
    AuthenticationError,
    ConfigError,
    TokenProvider,
    TooSegurosClient,
    TooSegurosConfig,
    build_basic_auth_header,
)
from app.seguradoras.clients.too_seguros.auth import parse_ttl

BASE = "https://openapi-uat.tooseguros.com.br"
TOKEN_URL = BASE + "/authentication"


def make_config(**overrides):
    params = dict(client_id="meu-id", client_secret="meu-segredo", base_url=BASE)
    params.update(overrides)
    return TooSegurosConfig(**params)


def token_body(token="tok-1", expires_in=18000, expiresIn=36000):
    return {
        "access_token": token,
        "expiresIn": expiresIn,
        "token_type": "Bearer",
        "expires_in": expires_in,
        "scope": "authorized_apps email profile",
    }


# ---------------- config ----------------

def test_config_from_env_uat_default_url():
    cfg = TooSegurosConfig.from_env({"TOO_CLIENT_ID": "a", "TOO_CLIENT_SECRET": "b"})
    assert cfg.base_url == BASE
    assert cfg.token_url == TOKEN_URL


def test_config_prod_requires_base_url():
    with pytest.raises(ConfigError, match="TOO_BASE_URL"):
        TooSegurosConfig.from_env({"TOO_ENV": "prod", "TOO_CLIENT_ID": "a", "TOO_CLIENT_SECRET": "b"})


def test_config_rejects_http():
    with pytest.raises(ConfigError):
        TooSegurosConfig.from_env(
            {"TOO_BASE_URL": "http://x", "TOO_CLIENT_ID": "a", "TOO_CLIENT_SECRET": "b"}
        )


def test_secret_not_in_repr():
    assert "meu-segredo" not in repr(make_config())


# ---------------- auth ----------------

def test_basic_header_is_base64_of_id_colon_secret():
    header = build_basic_auth_header("meu-id", "meu-segredo")
    assert header == "Basic " + base64.b64encode(b"meu-id:meu-segredo").decode()


def test_parse_ttl_uses_smallest_value():
    assert parse_ttl({"expiresIn": 36000, "expires_in": 18000}) == 18000
    assert parse_ttl({"expiresIn": 36000}) == 36000
    assert parse_ttl({}) == 3600


@responses.activate
def test_token_request_format_and_cache():
    responses.post(TOKEN_URL, json=token_body())
    provider = TokenProvider(make_config())

    t1 = provider.get_token()
    t2 = provider.get_token()

    assert t1.value == "tok-1" and t1 is t2
    assert len(responses.calls) == 1  # segunda chamada veio do cache
    req = responses.calls[0].request
    assert req.headers["Content-Type"] == "application/x-www-form-urlencoded"
    assert req.headers["Authorization"] == build_basic_auth_header("meu-id", "meu-segredo")
    assert parse_qs(req.body) == {"grant_type": ["client_credentials"]}


@responses.activate
def test_token_renewed_when_inside_skew_window():
    responses.post(TOKEN_URL, json=token_body("tok-1", expires_in=100, expiresIn=100))
    responses.post(TOKEN_URL, json=token_body("tok-2"))
    provider = TokenProvider(make_config(token_skew_seconds=300))  # ttl < skew => sempre renova

    assert provider.get_token().value == "tok-1"
    assert provider.get_token().value == "tok-2"


@responses.activate
def test_token_error_raises_authentication_error():
    responses.post(TOKEN_URL, json={"error": "invalid_client"}, status=401)
    with pytest.raises(AuthenticationError) as exc:
        TokenProvider(make_config()).get_token()
    assert exc.value.status_code == 401


@responses.activate
def test_concurrent_calls_fetch_token_once():
    responses.post(TOKEN_URL, json=token_body())
    provider = TokenProvider(make_config())
    threads = [threading.Thread(target=provider.get_token) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(responses.calls) == 1


# ---------------- client ----------------

@responses.activate
def test_client_sends_bearer_and_returns_json():
    responses.post(TOKEN_URL, json=token_body())
    responses.get(BASE + "/fianca/ping", json={"ok": True})
    client = TooSegurosClient(make_config())

    assert client.get("/fianca/ping") == {"ok": True}
    assert responses.calls[1].request.headers["Authorization"] == "Bearer tok-1"
    assert "X-Correlation-Id" in responses.calls[1].request.headers


@responses.activate
def test_client_refreshes_token_once_on_401():
    responses.post(TOKEN_URL, json=token_body("tok-1"))
    responses.post(TOKEN_URL, json=token_body("tok-2"))
    responses.get(BASE + "/fianca/ping", status=401)
    responses.get(BASE + "/fianca/ping", json={"ok": True})
    client = TooSegurosClient(make_config())

    assert client.get("/fianca/ping") == {"ok": True}
    assert responses.calls[-1].request.headers["Authorization"] == "Bearer tok-2"


@responses.activate
def test_client_raises_api_error():
    responses.post(TOKEN_URL, json=token_body())
    responses.post(BASE + "/fianca/cotacao", json={"erro": "dados inválidos"}, status=422)
    client = TooSegurosClient(make_config())

    with pytest.raises(ApiError) as exc:
        client.post("/fianca/cotacao", json={})
    assert exc.value.status_code == 422
