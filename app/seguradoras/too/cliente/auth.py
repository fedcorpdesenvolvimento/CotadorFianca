"""Obtenção e cache do access_token (OAuth 2.0 client_credentials)."""

from __future__ import annotations

import base64
import logging
import threading
import time
from dataclasses import dataclass

import requests

from ... import eventos
from .config import TooSegurosConfig
from .exceptions import AuthenticationError

logger = logging.getLogger(__name__)

# Usado só se a resposta não trouxer nenhuma validade.
FALLBACK_TTL_SECONDS = 3600


@dataclass(frozen=True)
class AccessToken:
    value: str
    token_type: str
    expires_at: float  # epoch (time.monotonic) em que o token expira
    scope: str | None = None

    def is_valid(self, skew_seconds: int, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        return now < self.expires_at - skew_seconds


def build_basic_auth_header(client_id: str, client_secret: str) -> str:
    """Authorization: Basic base64(clientId:clientSecret)."""
    raw = f"{client_id}:{client_secret}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def parse_ttl(payload: dict) -> int:
    """Validade do token em segundos.

    A Too Seguros devolve dois campos divergentes (`expiresIn`=36000 e
    `expires_in`=18000). Por segurança, usamos o MENOR valor válido.
    """
    candidates = []
    for key in ("expires_in", "expiresIn"):
        value = payload.get(key)
        try:
            if value is not None and int(value) > 0:
                candidates.append(int(value))
        except (TypeError, ValueError):
            logger.warning("Campo %s com valor inválido na resposta de token", key)
    return min(candidates) if candidates else FALLBACK_TTL_SECONDS


class TokenProvider:
    """Busca o token, guarda em memória e renova antes de expirar. Thread-safe."""

    def __init__(self, config: TooSegurosConfig, session: requests.Session | None = None):
        self._config = config
        self._session = session or requests.Session()
        self._lock = threading.Lock()
        self._token: AccessToken | None = None

    def get_token(self, force_refresh: bool = False) -> AccessToken:
        token = self._token
        if not force_refresh and token and token.is_valid(self._config.token_skew_seconds):
            return token
        with self._lock:
            # Outra thread pode ter renovado enquanto esperávamos o lock.
            token = self._token
            if not force_refresh and token and token.is_valid(self._config.token_skew_seconds):
                return token
            if force_refresh:
                motivo = "renovação após HTTP 401"
            elif token is not None:
                motivo = "renovação antes de expirar"
            else:
                motivo = "primeiro token"
            self._token = self._fetch_token(motivo)
            return self._token

    def invalidate(self) -> None:
        with self._lock:
            self._token = None

    def _fetch_token(self, motivo: str = "primeiro token") -> AccessToken:
        """Pede o token e emite o evento de auditoria (sem o token, sem o segredo)."""
        cfg = self._config
        tipo = eventos.TOKEN_OBTIDO if motivo == "primeiro token" else eventos.TOKEN_RENOVADO
        relogio = eventos.Cronometro()

        def avisar(resultado: str, status: int | None = None, detalhe: str = "", tipo_evento: str = tipo) -> None:
            eventos.evento("TOO", tipo_evento, resultado, cfg.token_url, cfg.client_id, relogio, status, motivo, detalhe)

        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "Authorization": build_basic_auth_header(cfg.client_id, cfg.client_secret),
        }
        started = time.monotonic()
        try:
            resp = self._session.post(
                cfg.token_url,
                headers=headers,
                data={"grant_type": "client_credentials"},
                allow_redirects=False,
                timeout=cfg.timeout_seconds,
            )
        except requests.RequestException as exc:
            avisar(eventos.FALHA, detalhe=type(exc).__name__, tipo_evento=eventos.TOKEN_FALHA)
            raise AuthenticationError(f"Falha de rede ao obter token: {exc}") from exc

        if resp.status_code != 200:
            avisar(eventos.RECUSADO, resp.status_code, tipo_evento=eventos.TOKEN_RECUSADO)
            # Não logamos o corpo completo para não vazar dados sensíveis.
            raise AuthenticationError(
                f"Token recusado pela Too Seguros (HTTP {resp.status_code})",
                status_code=resp.status_code,
                body=resp.text[:500],
            )

        try:
            payload = resp.json()
            access_token = payload["access_token"]
        except (ValueError, KeyError) as exc:
            avisar(eventos.FALHA, resp.status_code, "resposta sem access_token", eventos.TOKEN_FALHA)
            raise AuthenticationError(
                "Resposta de token sem access_token", status_code=resp.status_code
            ) from exc

        ttl = parse_ttl(payload)
        avisar(eventos.OK, resp.status_code, f"validade {ttl}s")
        logger.info("Token Too Seguros obtido (env=%s, ttl=%ss)", cfg.env, ttl)
        return AccessToken(
            value=access_token,
            token_type=payload.get("token_type", "Bearer"),
            expires_at=started + ttl,
            scope=payload.get("scope"),
        )
