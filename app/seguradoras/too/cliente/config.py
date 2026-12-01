"""Configuração do client, lida de variáveis de ambiente."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from .exceptions import ConfigError

DEFAULT_BASE_URLS = {
    "uat": "https://openapi-uat.tooseguros.com.br",
    # Produção: URL a confirmar com a Too Seguros. Informe via TOO_BASE_URL.
}


@dataclass(frozen=True)
class TooSegurosConfig:
    client_id: str
    client_secret: str = field(repr=False)  # nunca aparece em logs/repr
    base_url: str
    env: str = "uat"
    token_path: str = "/authentication"
    timeout_seconds: float = 30.0
    # Renova o token este tanto de segundos ANTES de expirar.
    token_skew_seconds: int = 300

    @property
    def token_url(self) -> str:
        return self.base_url.rstrip("/") + "/" + self.token_path.lstrip("/")

    @classmethod
    def from_env(cls, environ: dict | None = None) -> "TooSegurosConfig":
        env_vars = os.environ if environ is None else environ
        env = env_vars.get("TOO_ENV", "uat").strip().lower()

        base_url = env_vars.get("TOO_BASE_URL") or DEFAULT_BASE_URLS.get(env)
        client_id = env_vars.get("TOO_CLIENT_ID")
        client_secret = env_vars.get("TOO_CLIENT_SECRET")

        missing = [
            name
            for name, value in (
                ("TOO_BASE_URL", base_url),
                ("TOO_CLIENT_ID", client_id),
                ("TOO_CLIENT_SECRET", client_secret),
            )
            if not value
        ]
        if missing:
            raise ConfigError(f"Variáveis obrigatórias ausentes: {', '.join(missing)}")

        if not base_url.startswith("https://"):
            raise ConfigError("TOO_BASE_URL deve usar https://")

        return cls(
            client_id=client_id,
            client_secret=client_secret,
            base_url=base_url,
            env=env,
            token_path=env_vars.get("TOO_TOKEN_PATH", "/authentication"),
            timeout_seconds=float(env_vars.get("TOO_TIMEOUT_SECONDS", 30)),
            token_skew_seconds=int(env_vars.get("TOO_TOKEN_SKEW_SECONDS", 300)),
        )
