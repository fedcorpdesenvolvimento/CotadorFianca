"""Teste de fumaça: obtém um token real em homologação (UAT).

Uso:
    export TOO_CLIENT_ID=...
    export TOO_CLIENT_SECRET=...
    python examples/smoke_uat.py
"""

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from too_seguros import AuthenticationError, TooSegurosClient  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main() -> int:
    client = TooSegurosClient.from_env()
    try:
        token = client.tokens.get_token()
    except AuthenticationError as exc:
        print(f"FALHOU: {exc} (HTTP {exc.status_code})")
        return 1
    # Mostra só o início do token: nunca imprima o token inteiro.
    print(f"OK: token {token.token_type} {token.value[:8]}... | scope={token.scope}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
