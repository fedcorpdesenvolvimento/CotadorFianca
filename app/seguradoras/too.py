"""Too Seguros — autenticação OAuth 2.0 client_credentials já implementada.

Endpoint de cotação: AGUARDANDO especificação da Too (OpenAPI/Postman).
Quando chegar, implementar `_montar_payload` e `_interpretar_resposta`.
"""

from __future__ import annotations

from ..enums import Seguradora
from .base import CredencialConexao, PedidoCotacao, RespostaCotacao, SeguradoraAdapter
from .clients.too_seguros import TooSegurosClient, TooSegurosConfig

UAT_URL = "https://openapi-uat.tooseguros.com.br"
COTACAO_PATH = None  # TODO: preencher quando a Too enviar a especificação


class TooAdapter(SeguradoraAdapter):
    seguradora = Seguradora.TOO

    def _client(self, cred: CredencialConexao) -> TooSegurosClient:
        if not (cred.client_id and cred.client_secret):
            raise RuntimeError("Credencial Too sem client_id/client_secret.")
        producao = cred.ambiente == "PRODUCAO"
        # Só homologação tem URL padrão; produção precisa estar no cadastro da seguradora.
        base_url = cred.base_url or (None if producao else UAT_URL)
        if not base_url:
            raise RuntimeError("URL de produção da Too não cadastrada (Cadastros > Seguradoras).")
        if not base_url.startswith("https://"):
            raise RuntimeError("A base URL da Too deve usar https://.")
        cfg = TooSegurosConfig(
            client_id=cred.client_id,
            client_secret=cred.client_secret,
            base_url=base_url,
            env="prod" if producao else "uat",
            token_path=cred.token_path or "/authentication",
            timeout_seconds=float(cred.timeout_segundos or 30),
            token_skew_seconds=cred.token_skew_segundos if cred.token_skew_segundos is not None else 300,
        )
        return TooSegurosClient(cfg)

    def testar_conexao(self, cred: CredencialConexao) -> str:
        token = self._client(cred).tokens.get_token()
        return f"Token obtido em {cred.base_url or UAT_URL} ({token.token_type}, scope={token.scope})"

    def cotar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None) -> RespostaCotacao:
        if credencial is None:
            raise RuntimeError("Corretora sem credencial cadastrada para a Too Seguros.")
        client = self._client(credencial)
        if COTACAO_PATH is None:
            # Garante ao menos que a autenticação funciona antes de falhar de forma clara.
            client.tokens.get_token()
            raise NotImplementedError(
                "Autenticação Too OK, mas o endpoint de cotação ainda não foi implementado "
                "(aguardando especificação da Too)."
            )
        raise NotImplementedError  # pragma: no cover
