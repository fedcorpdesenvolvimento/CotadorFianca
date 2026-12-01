"""Entrada sem login no Sistema de Sinistros FedCorp (SSO por token de uso único).

Especificação: docs/API-INTEGRACAO.md do projeto de Sinistros, seção 3. Resumo do lado deste portal:
- a chave de integração é uma por administradora, guardada criptografada no cadastro dela;
- o SERVIDOR (nunca o navegador) pede o link em `POST {base}/api/integracao/sso/token`, com a chave
  no cabeçalho `X-API-Key` e o e-mail do usuário logado; nenhuma senha trafega;
- o link devolvido vale 60 segundos e uma única vez: pede-se um novo a cada clique, sem guardar.

Nada aqui loga a chave nem o link (o token vai no fragmento da URL).
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

import requests

from ..config import get_settings
from ..models import Administradora, Usuario
from ..security import descriptografar

TIMEOUT = 5  # segundos, como pede a especificação
DESTINO_PADRAO = "#/"
# Rotas do sistema de sinistros que podem ser abertas na entrada
DESTINOS = re.compile(r"^#/(|sinistros|sinistros/novo|sinistros/\d{1,12}|relatorios)$")

SEM_ACESSO, RECUSADO, INDISPONIVEL, NAO_CONFIGURADO = "SEM_ACESSO", "RECUSADO", "INDISPONIVEL", "NAO_CONFIGURADO"


class SsoErro(RuntimeError):
    def __init__(self, tipo: str, mensagem: str, status: int | None = None, motivo: str | None = None):
        super().__init__(mensagem)
        # `motivo` é o texto que o próprio sistema de sinistros devolveu (ex.: "O usuário não pertence
        # à administradora desta chave"); ajuda a corrigir a configuração e não traz dado sigiloso.
        self.tipo, self.status, self.motivo = tipo, status, motivo


def _motivo(resp: requests.Response) -> str | None:
    try:
        corpo = resp.json()
    except ValueError:
        return None
    texto = corpo.get("erro") or corpo.get("mensagem") or corpo.get("message") if isinstance(corpo, dict) else None
    return str(texto)[:200] if texto else None


def url_base() -> str:
    return get_settings().sinistros_base_url.rstrip("/")


def url_login() -> str | None:
    """Login tradicional do sistema de sinistros (alternativa quando o SSO não está disponível)."""
    return url_base() or None


def _base_valida(base: str) -> bool:
    partes = urlsplit(base)
    local = partes.hostname in ("localhost", "127.0.0.1")
    return bool(partes.hostname) and (partes.scheme == "https" or (partes.scheme == "http" and local))


def disponivel_para(usuario: Usuario) -> bool:
    adm = usuario.administradora
    return bool(url_base() and adm is not None and adm.sinistros_chave_enc)


def gerar_link(adm: Administradora | None, usuario: Usuario, destino: str = DESTINO_PADRAO) -> str:
    """URL de entrada (uso único, 60 s) para o usuário logado. Levanta SsoErro com o motivo."""
    base = url_base()
    if not base or not _base_valida(base):
        raise SsoErro(NAO_CONFIGURADO, "O endereço do sistema de sinistros não está configurado.")
    if adm is None or not adm.sinistros_chave_enc:
        raise SsoErro(NAO_CONFIGURADO, "A sua administradora ainda não tem a entrada automática no sistema de "
                                       "sinistros configurada.")
    if not DESTINOS.match(destino):
        destino = DESTINO_PADRAO
    try:
        resp = requests.post(
            f"{base}/api/integracao/sso/token", timeout=TIMEOUT, allow_redirects=False,
            headers={"X-API-Key": descriptografar(adm.sinistros_chave_enc), "Accept": "application/json"},
            json={"email": usuario.email, "nome": usuario.nome, "destino": destino})
    except requests.RequestException as exc:
        raise SsoErro(INDISPONIVEL, "O sistema de sinistros não respondeu.") from exc
    if resp.status_code == 404:
        raise SsoErro(SEM_ACESSO, "O seu usuário não tem acesso ao sistema de sinistros.", 404, _motivo(resp))
    if resp.status_code in (400, 401, 403):
        raise SsoErro(RECUSADO, "O sistema de sinistros não autorizou a entrada automática.", resp.status_code,
                      _motivo(resp))
    if resp.status_code != 201:
        raise SsoErro(INDISPONIVEL, "O sistema de sinistros está indisponível no momento.", resp.status_code)
    try:
        url = str(resp.json()["url"])
    except (ValueError, KeyError, TypeError) as exc:
        raise SsoErro(INDISPONIVEL, "O sistema de sinistros devolveu uma resposta inesperada.") from exc
    # Só redireciona para o próprio sistema de sinistros configurado (nunca para outro endereço).
    esperado, recebido = urlsplit(base), urlsplit(url)
    if (recebido.scheme, recebido.netloc) != (esperado.scheme, esperado.netloc):
        raise SsoErro(INDISPONIVEL, "O sistema de sinistros devolveu um endereço inesperado.")
    return url
