"""Client Python para as APIs de fiança da Too Seguros."""

from .auth import AccessToken, TokenProvider, build_basic_auth_header
from .client import TooSegurosClient
from .config import TooSegurosConfig
from .exceptions import ApiError, AuthenticationError, ConfigError, TooSegurosError

__all__ = [
    "AccessToken",
    "ApiError",
    "AuthenticationError",
    "ConfigError",
    "TokenProvider",
    "TooSegurosClient",
    "TooSegurosConfig",
    "TooSegurosError",
    "build_basic_auth_header",
]
