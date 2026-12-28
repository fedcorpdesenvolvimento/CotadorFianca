"""Client HTTP da API da Pottencial (gateway com os cabeçalhos `client_id` e `access_token`).

Autenticação (coleção Postman publicada pela Pottencial, "Autenticar - OAuth client credentials"):

    POST {base}/oauth/v3/access-token      Authorization: Basic base64(client_id:client_secret)
    -> 201 {"access_token": "...", "expires_in": <segundos>}

As demais chamadas levam os cabeçalhos `client_id` e `access_token`.

- O token fica em memória por base URL + client_id (cache thread-safe) e é renovado antes de vencer.
- 401 em qualquer chamada: renova o token e tenta UMA vez de novo (o pedido não chegou a ser processado).
- GET é repetido em 429/502/503/504; POST e PUT nunca são repetidos sozinhos (criariam outra cotação).
- Nada daqui vai para o log além de método, caminho e status: sem token, sem corpo, sem documento.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .. import eventos
from ..dominios import problema_na_url_da_seguradora

logger = logging.getLogger(__name__)

URL_HOMOLOGACAO = "https://api-hml.pottencial.com.br"
URL_PRODUCAO = "https://api.pottencial.com.br"
TOKEN_PATH = "/oauth/v3/access-token"
VALIDADE_PADRAO = 3600  # segundos, quando a resposta não informa `expires_in`

_tokens: dict[tuple[str, str], tuple[str, float]] = {}
_trava = threading.Lock()


class PottencialErro(RuntimeError):
    """Falha técnica ou de validação devolvida pela Pottencial. A mensagem pode ser mostrada ao usuário."""

    def __init__(self, mensagem: str, status: int | None = None, erros: list[dict] | None = None):
        super().__init__(mensagem)
        self.status = status
        self.erros = erros or []


@dataclass(frozen=True)
class PottencialConfig:
    base_url: str
    client_id: str
    client_secret: str | None = None
    access_token: str | None = None  # token fixo, se a Pottencial entregar um em vez do client_secret
    token_path: str = TOKEN_PATH
    timeout: float = 30
    token_skew: int = 300

    def __post_init__(self):
        if not self.base_url.startswith("https://"):
            raise PottencialErro("A base URL da Pottencial deve usar https://.")
        problema = problema_na_url_da_seguradora("POTTENCIAL", self.base_url)
        if problema:
            raise PottencialErro(f"Base URL da Pottencial recusada. {problema}")
        if not self.client_id:
            raise PottencialErro("Conexão da Pottencial sem client_id.")
        if not (self.client_secret or self.access_token):
            raise PottencialErro('Conexão da Pottencial sem client_secret (ou "access_token" nos Extras).')


def _sessao() -> requests.Session:
    retry = Retry(total=2, backoff_factor=1, status_forcelist=(429, 502, 503, 504),
                  allowed_methods=frozenset({"GET"}), respect_retry_after_header=True, raise_on_status=False)
    sessao = requests.Session()
    sessao.mount("https://", HTTPAdapter(max_retries=retry))
    return sessao


def _mensagens(resp: requests.Response) -> list[dict]:
    """Lista `errors` do corpo de erro (ErrorResult), tolerando outros formatos."""
    try:
        corpo = resp.json()
    except ValueError:
        return []
    erros = corpo.get("errors") if isinstance(corpo, dict) else None
    if isinstance(erros, list):
        return [e for e in erros if isinstance(e, dict)]
    if isinstance(corpo, dict):
        texto = corpo.get("message") or corpo.get("detail") or corpo.get("error_description") or corpo.get("error")
        if texto:
            return [{"code": str(resp.status_code), "message": str(texto)}]
    return []


class PottencialClient:
    def __init__(self, config: PottencialConfig, sessao: requests.Session | None = None):
        self.config = config
        self.sessao = sessao or _sessao()

    def _url(self, caminho: str) -> str:
        return self.config.base_url.rstrip("/") + "/" + caminho.lstrip("/")

    # ---- token ----

    def token(self, renovar: bool = False) -> str:
        if self.config.access_token:
            return self.config.access_token
        chave = (self.config.base_url.rstrip("/"), self.config.client_id)
        with _trava:
            guardado = _tokens.get(chave)
            if guardado and not renovar and guardado[1] > time.monotonic():
                return guardado[0]
            motivo = ("renovação após HTTP 401" if renovar else
                      "renovação antes de expirar" if guardado else "primeiro token")
            valor, validade = self._pedir_token(motivo)
            _tokens[chave] = (valor, time.monotonic() + max(validade - self.config.token_skew, 30))
            return valor

    def _pedir_token(self, motivo: str = "primeiro token") -> tuple[str, int]:
        """Pede o token e emite o evento de auditoria (sem o token, sem o segredo)."""
        basic = base64.b64encode(f"{self.config.client_id}:{self.config.client_secret}".encode()).decode()
        url, relogio = self._url(self.config.token_path), eventos.Cronometro()
        tipo = eventos.TOKEN_OBTIDO if motivo == "primeiro token" else eventos.TOKEN_RENOVADO

        def avisar(resultado: str, status: int | None = None, detalhe: str = "", tipo_evento: str = tipo) -> None:
            eventos.evento("POTTENCIAL", tipo_evento, resultado, url, self.config.client_id, relogio, status, motivo,
                           detalhe)

        try:
            resp = self.sessao.post(url, timeout=self.config.timeout, allow_redirects=False,
                                    headers={"Authorization": f"Basic {basic}", "Accept": "application/json"})
        except requests.RequestException as exc:
            avisar(eventos.FALHA, detalhe=type(exc).__name__, tipo_evento=eventos.TOKEN_FALHA)
            raise PottencialErro(f"Pottencial fora do ar ou sem resposta na autenticação ({type(exc).__name__}).") from None
        if resp.status_code not in (200, 201):
            logger.warning("Pottencial: autenticação falhou com HTTP %s", resp.status_code)
            avisar(eventos.RECUSADO, resp.status_code, tipo_evento=eventos.TOKEN_RECUSADO)
            raise PottencialErro(
                f"Pottencial recusou a autenticação (HTTP {resp.status_code}). Confira client_id, client_secret "
                "e se a credencial é deste ambiente.", status=resp.status_code, erros=_mensagens(resp))
        try:
            corpo = resp.json()
            valor = corpo["access_token"]
        except (ValueError, KeyError, TypeError):
            avisar(eventos.FALHA, resp.status_code, "resposta sem access_token", eventos.TOKEN_FALHA)
            raise PottencialErro("Pottencial respondeu à autenticação sem access_token.") from None
        try:
            validade = int(corpo.get("expires_in") or VALIDADE_PADRAO)
        except (TypeError, ValueError):
            validade = VALIDADE_PADRAO
        avisar(eventos.OK, resp.status_code, f"validade {validade}s")
        return valor, validade

    # ---- chamadas ----

    def get(self, caminho: str) -> Any:
        return self._chamar("GET", caminho)

    def post(self, caminho: str, corpo: dict) -> Any:
        return self._chamar("POST", caminho, corpo)

    def put(self, caminho: str, corpo: dict) -> Any:
        return self._chamar("PUT", caminho, corpo)

    def baixar(self, caminho: str) -> tuple[bytes, str]:
        """Documento (PDF) da Pottencial: devolve (conteúdo, tipo do conteúdo)."""
        resp = self._enviar("GET", caminho, None, renovar=False, aceitar="application/pdf, application/json")
        if resp.status_code == 401 and not self.config.access_token:
            resp = self._enviar("GET", caminho, None, renovar=True, aceitar="application/pdf, application/json")
        if 200 <= resp.status_code < 300:
            return resp.content, resp.headers.get("Content-Type", "")
        self._erro(resp, "GET", caminho)

    def _enviar(self, metodo: str, caminho: str, corpo: dict | None, renovar: bool,
                aceitar: str = "application/json") -> requests.Response:
        cabecalhos = {"client_id": self.config.client_id, "access_token": self.token(renovar),
                      "Accept": aceitar}
        if corpo is not None:
            cabecalhos["Content-Type"] = "application/json"
        try:
            return self.sessao.request(metodo, self._url(caminho), headers=cabecalhos, timeout=self.config.timeout,
                                       allow_redirects=False,
                                       data=json.dumps(corpo) if corpo is not None else None)
        except requests.Timeout:
            raise PottencialErro(f"Pottencial não respondeu em {self.config.timeout:g} s.") from None
        except requests.RequestException as exc:
            raise PottencialErro(f"Falha de comunicação com a Pottencial ({type(exc).__name__}).") from None

    def _chamar(self, metodo: str, caminho: str, corpo: dict | None = None) -> Any:
        resp = self._enviar(metodo, caminho, corpo, renovar=False)
        if resp.status_code == 401 and not self.config.access_token:
            resp = self._enviar(metodo, caminho, corpo, renovar=True)
        if 200 <= resp.status_code < 300:
            if not resp.content:
                return None
            try:
                return json.loads(resp.text, parse_float=Decimal)  # valores em Decimal, nunca float
            except ValueError:
                raise PottencialErro("Pottencial devolveu uma resposta que não é JSON.", status=resp.status_code) from None
        self._erro(resp, metodo, caminho)

    @staticmethod
    def _erro(resp: requests.Response, metodo: str, caminho: str) -> None:
        logger.warning("Pottencial: %s %s -> HTTP %s", metodo, caminho.split("/quotes/")[0], resp.status_code)
        erros = _mensagens(resp)
        detalhe = "; ".join(str(e.get("message") or e.get("code")) for e in erros)[:400]
        motivo = {400: "Dados recusados pela Pottencial", 401: "Credencial da Pottencial inválida",
                  403: "Credencial da Pottencial sem acesso a esta operação ou a este ambiente",
                  404: "Registro não encontrado na Pottencial",
                  429: "Limite de chamadas da Pottencial atingido; tente de novo em instantes"}.get(
            resp.status_code, f"Pottencial respondeu com erro (HTTP {resp.status_code})")
        raise PottencialErro(f"{motivo}{': ' + detalhe if detalhe else '.'}", status=resp.status_code, erros=erros)
