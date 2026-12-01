"""Exceções do client Too Seguros."""


class TooSegurosError(Exception):
    """Erro base da integração."""


class ConfigError(TooSegurosError):
    """Configuração ausente ou inválida."""


class AuthenticationError(TooSegurosError):
    """Falha ao obter o access_token (credenciais inválidas, resposta inesperada etc.)."""

    def __init__(self, message: str, status_code: int | None = None, body: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class ApiError(TooSegurosError):
    """Erro retornado por uma API de negócio da Too Seguros."""

    def __init__(self, message: str, status_code: int, body: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body
