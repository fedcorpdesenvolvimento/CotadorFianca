"""Client do conector MCP da Junto Seguros (HTTP "streamable" + OAuth 2.1).

O conector NÃO aceita client_credentials: exige registro dinâmico do cliente (DCR) e
authorization_code com PKCE, ou seja, um login no navegador feito por um administrador.
Depois disso o portal guarda access/refresh token e chama as ferramentas (JSON-RPC).

Nada aqui loga tokens, segredos ou payloads.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import time
from typing import Any
from urllib.parse import urlencode

import requests

from .. import eventos

TIMEOUT = 30
VERSAO_PROTOCOLO = "2025-06-18"


class JuntoMcpError(RuntimeError):
    def __init__(self, mensagem: str, status_code: int | None = None):
        super().__init__(mensagem)
        self.status_code = status_code


def _json(resp: requests.Response, o_que: str) -> dict:
    if resp.status_code >= 400:
        # Só o código do erro OAuth (ex.: invalid_grant) entra na mensagem; o corpo da resposta, nunca.
        try:
            codigo = str(resp.json().get("error", ""))
        except (ValueError, AttributeError):
            codigo = ""
        codigo = codigo if re.fullmatch(r"[a-z_]{1,40}", codigo) else ""
        raise JuntoMcpError(f"{o_que}: HTTP {resp.status_code}" + (f" ({codigo})" if codigo else ""),
                            resp.status_code)
    try:
        return resp.json()
    except ValueError as exc:
        raise JuntoMcpError(f"{o_que}: resposta não é JSON") from exc


# ---------------- OAuth ----------------

def descobrir(mcp_url: str, session: requests.Session | None = None) -> dict:
    """Metadados do servidor de autorização, a partir do 401 do próprio conector (RFC 9728/8414)."""
    http = session or requests
    resp = http.post(mcp_url, json={}, headers={"Accept": "application/json, text/event-stream"}, timeout=TIMEOUT,
                     allow_redirects=False)
    achado = re.search(r'resource_metadata="([^"]+)"', resp.headers.get("WWW-Authenticate", ""))
    if not achado:
        raise JuntoMcpError(f"O conector não informou onde autenticar (HTTP {resp.status_code}).", resp.status_code)
    recurso = _json(http.get(achado.group(1), timeout=TIMEOUT, allow_redirects=False), "Metadados do conector")
    servidores = recurso.get("authorization_servers") or []
    if not servidores:
        raise JuntoMcpError("O conector não informou o servidor de autorização.")
    meta = _json(http.get(servidores[0].rstrip("/") + "/.well-known/oauth-authorization-server", timeout=TIMEOUT,
                          allow_redirects=False),
                 "Metadados de autorização")
    faltando = [k for k in ("authorization_endpoint", "token_endpoint", "registration_endpoint") if not meta.get(k)]
    if faltando or not all(str(meta[k]).startswith("https://") for k in
                           ("authorization_endpoint", "token_endpoint", "registration_endpoint")):
        raise JuntoMcpError("Metadados de autorização incompletos ou sem https.")
    return meta


def registrar_cliente(meta: dict, redirect_uri: str, nome: str, session: requests.Session | None = None) -> dict:
    """Registro dinâmico (DCR). A Junto expira o registro; refazer a cada nova conexão."""
    relogio, url = eventos.Cronometro(), meta["registration_endpoint"]
    try:
        resp = (session or requests).post(url, timeout=TIMEOUT, allow_redirects=False, json={
            "client_name": nome, "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "token_endpoint_auth_method": "client_secret_post",
        })
        dados = _json(resp, "Registro do portal na Junto")
        if not dados.get("client_id"):
            raise JuntoMcpError("Registro na Junto não devolveu client_id.")
    except (requests.RequestException, JuntoMcpError) as exc:
        eventos.evento("JUNTO", eventos.CLIENTE_REGISTRADO, eventos.FALHA, url, None, relogio,
                       getattr(exc, "status_code", None), "registro dinâmico (DCR)", type(exc).__name__)
        raise
    eventos.evento("JUNTO", eventos.CLIENTE_REGISTRADO, eventos.OK, url, dados["client_id"], relogio,
                   resp.status_code, "registro dinâmico (DCR)")
    return dados


def gerar_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def url_autorizacao(meta: dict, client_id: str, redirect_uri: str, challenge: str, state: str, mcp_url: str) -> str:
    return meta["authorization_endpoint"] + "?" + urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state, "resource": mcp_url,
    })


def _pedir_token(token_endpoint: str, dados: dict, session: requests.Session | None) -> dict:
    """Pede o token e emite o evento de auditoria (sem token nem segredo)."""
    renovacao = dados.get("grant_type") == "refresh_token"
    tipo = eventos.TOKEN_RENOVADO if renovacao else eventos.TOKEN_OBTIDO
    motivo = "renovação pelo refresh_token" if renovacao else "login OAuth (authorization_code + PKCE)"
    relogio = eventos.Cronometro()
    try:
        resp = (session or requests).post(token_endpoint, data=dados, timeout=TIMEOUT, allow_redirects=False,
                                          headers={"Accept": "application/json"})
        tokens = _json(resp, "Token da Junto")
        if not tokens.get("access_token"):
            raise JuntoMcpError("A Junto não devolveu access_token.", resp.status_code)
    except (requests.RequestException, JuntoMcpError) as exc:
        status = getattr(exc, "status_code", None)
        recusado = status in (400, 401, 403)
        eventos.evento("JUNTO", eventos.TOKEN_RECUSADO if recusado else eventos.TOKEN_FALHA,
                       eventos.RECUSADO if recusado else eventos.FALHA, token_endpoint, dados.get("client_id"),
                       relogio, status, motivo, type(exc).__name__)
        raise
    eventos.evento("JUNTO", tipo, eventos.OK, token_endpoint, dados.get("client_id"), relogio, resp.status_code, motivo)
    try:
        validade = int(tokens.get("expires_in") or 3600)
    except (TypeError, ValueError):
        validade = 3600
    return {"access_token": tokens["access_token"], "refresh_token": tokens.get("refresh_token"),
            "expira_em": int(time.time()) + validade}


def trocar_codigo(token_endpoint: str, client_id: str, client_secret: str | None, code: str, verifier: str,
                  redirect_uri: str, mcp_url: str, session: requests.Session | None = None) -> dict:
    dados = {"grant_type": "authorization_code", "code": code, "code_verifier": verifier,
             "redirect_uri": redirect_uri, "client_id": client_id, "resource": mcp_url}
    if client_secret:
        dados["client_secret"] = client_secret
    return _pedir_token(token_endpoint, dados, session)


def renovar_token(token_endpoint: str, client_id: str, client_secret: str | None, refresh_token: str,
                  mcp_url: str, session: requests.Session | None = None) -> dict:
    dados = {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client_id,
             "resource": mcp_url}
    if client_secret:
        dados["client_secret"] = client_secret
    tokens = _pedir_token(token_endpoint, dados, session)
    tokens["refresh_token"] = tokens["refresh_token"] or refresh_token  # nem todo servidor gira o refresh
    return tokens


# ---------------- MCP (JSON-RPC sobre HTTP) ----------------

class JuntoMcpClient:
    """Uso: `c = JuntoMcpClient(url, token); c.listar_ferramentas(); c.chamar("nome", {...})`."""

    def __init__(self, mcp_url: str, access_token: str, session: requests.Session | None = None,
                 nome_cliente: str = "portal-fianca", timeout: float = TIMEOUT):
        self.mcp_url = mcp_url
        self._token = access_token
        self._http = session or requests.Session()
        self._nome = nome_cliente
        self._timeout = timeout
        self._sessao_mcp: str | None = None
        self._versao = VERSAO_PROTOCOLO
        self._iniciado = False
        self._id = 0

    def _enviar(self, metodo: str, params: dict | None = None, notificacao: bool = False) -> Any:
        corpo: dict[str, Any] = {"jsonrpc": "2.0", "method": metodo}
        if params is not None:
            corpo["params"] = params
        if not notificacao:
            self._id += 1
            corpo["id"] = self._id
        headers = {"Authorization": f"Bearer {self._token}", "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if self._sessao_mcp:
            headers["Mcp-Session-Id"] = self._sessao_mcp
        if self._iniciado:
            headers["MCP-Protocol-Version"] = self._versao
        try:
            resp = self._http.post(self.mcp_url, json=corpo, headers=headers, timeout=self._timeout,
                                   allow_redirects=False)
        except requests.RequestException as exc:
            raise JuntoMcpError(f"Falha de rede no conector da Junto ({type(exc).__name__}).") from exc
        if resp.status_code == 401:
            raise JuntoMcpError("Conector da Junto recusou o token (401). Refaça a conexão.", 401)
        if resp.status_code >= 400:
            raise JuntoMcpError(f"Conector da Junto: HTTP {resp.status_code} em {metodo}.", resp.status_code)
        if resp.headers.get("Mcp-Session-Id"):
            self._sessao_mcp = resp.headers["Mcp-Session-Id"]
        if notificacao:
            return None
        msg = self._extrair(resp, corpo["id"])
        if "error" in msg:
            erro = msg["error"] or {}
            raise JuntoMcpError(f"Conector da Junto: {erro.get('message', 'erro')} (código {erro.get('code')}).")
        return msg.get("result") or {}

    @staticmethod
    def _extrair(resp: requests.Response, id_pedido: int) -> dict:
        """A resposta pode vir como JSON puro ou como eventos SSE (`data: {...}`)."""
        if "text/event-stream" in resp.headers.get("Content-Type", ""):
            for bloco in re.split(r"\r?\n\r?\n", resp.content.decode("utf-8", "replace")):
                dados = "\n".join(l[5:].lstrip() for l in bloco.splitlines() if l.startswith("data:"))
                if not dados:
                    continue
                try:
                    msg = json.loads(dados)
                except ValueError:
                    continue
                if isinstance(msg, dict) and msg.get("id") == id_pedido:
                    return msg
            raise JuntoMcpError("Conector da Junto não devolveu resposta para a chamada.")
        try:
            msg = resp.json()
        except ValueError as exc:
            raise JuntoMcpError("Conector da Junto devolveu resposta inválida.") from exc
        if not isinstance(msg, dict):
            raise JuntoMcpError("Conector da Junto devolveu resposta inesperada.")
        return msg

    def iniciar(self) -> dict:
        if self._iniciado:
            return {}
        resultado = self._enviar("initialize", {
            "protocolVersion": VERSAO_PROTOCOLO, "capabilities": {},
            "clientInfo": {"name": self._nome, "version": "1.0"}})
        self._versao = resultado.get("protocolVersion") or VERSAO_PROTOCOLO
        self._iniciado = True
        self._enviar("notifications/initialized", notificacao=True)
        return resultado

    def listar_ferramentas(self) -> list[dict]:
        self.iniciar()
        ferramentas, cursor = [], None
        for _ in range(20):  # paginação, com limite de segurança
            resultado = self._enviar("tools/list", {"cursor": cursor} if cursor else {})
            ferramentas.extend(resultado.get("tools") or [])
            cursor = resultado.get("nextCursor")
            if not cursor:
                break
        return ferramentas

    def chamar(self, nome: str, argumentos: dict | None = None) -> dict:
        """Devolve o `result` bruto: `content`, `structuredContent` e `isError`."""
        self.iniciar()
        return self._enviar("tools/call", {"name": nome, "arguments": argumentos or {}})
