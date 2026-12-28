"""Client HTTP autenticado para as APIs de fiança da Too Seguros."""

from __future__ import annotations

import logging
import uuid
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .auth import TokenProvider
from .config import TooSegurosConfig
from .exceptions import ApiError

logger = logging.getLogger(__name__)


def _build_session() -> requests.Session:
    """Sessão com retry para falhas transitórias (429/5xx) com backoff exponencial."""
    retry = Retry(
        total=3,
        backoff_factor=1,  # 1s, 2s, 4s
        status_forcelist=(429, 502, 503, 504),
        allowed_methods=frozenset({"GET", "PUT", "DELETE", "HEAD", "OPTIONS"}),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    return session


class TooSegurosClient:
    """Uso:

        client = TooSegurosClient.from_env()
        data = client.get("/caminho-da-api-de-fianca")
    """

    def __init__(
        self,
        config: TooSegurosConfig,
        session: requests.Session | None = None,
        token_provider: TokenProvider | None = None,
        default_headers: dict[str, str] | None = None,
    ):
        self.config = config
        self.session = session or _build_session()
        self.tokens = token_provider or TokenProvider(config, session=self.session)
        # Cabeçalhos enviados em toda chamada de negócio (a API de fiança exige clientid/clientsecret
        # além do Bearer, e X-Tenant quando a corretora tem Assessor Digital). Nunca vão para o log.
        self.default_headers = dict(default_headers or {})

    @classmethod
    def from_env(cls) -> "TooSegurosClient":
        return cls(TooSegurosConfig.from_env())

    # ---- API pública -------------------------------------------------------

    def get(self, path: str, **kwargs: Any) -> Any:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, json: Any = None, **kwargs: Any) -> Any:
        return self.request("POST", path, json=json, **kwargs)

    def put(self, path: str, json: Any = None, **kwargs: Any) -> Any:
        return self.request("PUT", path, json=json, **kwargs)

    def delete(self, path: str, **kwargs: Any) -> Any:
        return self.request("DELETE", path, **kwargs)

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Executa a chamada; em 401 renova o token e tenta UMA vez de novo."""
        resp = self._send(method, path, force_refresh=False, **kwargs)
        if resp.status_code == 401:
            logger.info("401 em %s %s; renovando token e repetindo", method, path)
            resp = self._send(method, path, force_refresh=True, **kwargs)
        return self._handle(resp, method, path)

    def baixar(self, method: str, path: str, **kwargs: Any) -> requests.Response:
        """Como `request`, mas devolve a resposta crua (documentos em PDF não podem passar por `resp.text`)."""
        resp = self._send(method, path, force_refresh=False, **kwargs)
        if resp.status_code == 401:
            resp = self._send(method, path, force_refresh=True, **kwargs)
        if 200 <= resp.status_code < 300:
            return resp
        raise ApiError(f"{method} {path} falhou com HTTP {resp.status_code}", status_code=resp.status_code,
                       body=resp.text[:1000])

    # ---- internos ----------------------------------------------------------

    def _url(self, path: str) -> str:
        return self.config.base_url.rstrip("/") + "/" + path.lstrip("/")

    def _send(self, method: str, path: str, force_refresh: bool, **kwargs: Any) -> requests.Response:
        token = self.tokens.get_token(force_refresh=force_refresh)
        headers = dict(kwargs.pop("headers", None) or {})
        for nome, valor in self.default_headers.items():
            headers.setdefault(nome, valor)
        headers.setdefault("Accept", "application/json")
        headers["Authorization"] = f"{token.token_type} {token.value}"
        headers.setdefault("X-Correlation-Id", str(uuid.uuid4()))
        kwargs.setdefault("timeout", self.config.timeout_seconds)
        kwargs.setdefault("allow_redirects", False)  # o token não segue para outro endereço
        return self.session.request(method, self._url(path), headers=headers, **kwargs)

    @staticmethod
    def _handle(resp: requests.Response, method: str, path: str) -> Any:
        if 200 <= resp.status_code < 300:
            if not resp.content:
                return None
            try:
                return resp.json()
            except ValueError:
                return resp.text
        raise ApiError(
            f"{method} {path} falhou com HTTP {resp.status_code}",
            status_code=resp.status_code,
            body=resp.text[:1000],
        )
