"""Conexão do portal com o conector MCP da Junto, por conexão de corretora (`CredencialSeguradora`).

Tokens e o registro do portal na Junto ficam em `extras_enc` (JSON criptografado), nas chaves
`mcp` (conexão ativa) e `mcp_pendente` (login em andamento). Nunca vão para a tela nem para o log.
"""

from __future__ import annotations

import json
import secrets
import time

from sqlalchemy.orm import Session

from ..enums import Seguradora
from ..models import CredencialSeguradora
from ..security import criptografar_json, descriptografar_json
from ..seguradoras.junto import mcp as junto_mcp
from ..seguradoras.junto.mcp import JuntoMcpClient, JuntoMcpError
from ..seguradoras.junto import ler_resultado
from ..seguradoras.dominios import problema_na_url_da_seguradora
from .conexoes import obter_ambiente

CHAVES_INTERNAS = ("mcp", "mcp_pendente")  # preservadas quando o admin edita os "extras" na tela
FOLGA_RENOVACAO = 120  # renova o token este tanto de segundos antes de expirar
VALIDADE_PENDENTE = 15 * 60


def url_conector(db: Session, cred: CredencialSeguradora) -> str:
    amb = obter_ambiente(db, Seguradora.JUNTO, cred.ambiente)
    url = cred.base_url or (amb.base_url if amb else None)
    if not url:
        raise JuntoMcpError(f"Endereço do conector da Junto não cadastrado para {cred.ambiente.rotulo.lower()} "
                            "(Cadastros > Seguradoras > Junto Seguros).")
    if not url.startswith("https://"):
        raise JuntoMcpError("O endereço do conector da Junto deve usar https://.")
    problema = problema_na_url_da_seguradora(Seguradora.JUNTO, url)
    if problema:
        raise JuntoMcpError(f"Endereço do conector da Junto recusado. {problema}")
    return url


def _gravar(db: Session, cred: CredencialSeguradora, extras: dict) -> None:
    cred.extras_enc = criptografar_json(extras)
    db.add(cred)
    db.commit()


def conectada(cred: CredencialSeguradora) -> bool:
    return bool(descriptografar_json(cred.extras_enc).get("mcp", {}).get("access_token"))


def iniciar_conexao(db: Session, cred: CredencialSeguradora, redirect_uri: str, nome_portal: str) -> tuple[str, str]:
    """Registra o portal na Junto e devolve (URL de login na Junto, state)."""
    mcp_url = url_conector(db, cred)
    meta = junto_mcp.descobrir(mcp_url)
    registro = junto_mcp.registrar_cliente(meta, redirect_uri, nome_portal)
    verifier, challenge = junto_mcp.gerar_pkce()
    state = secrets.token_urlsafe(24)
    extras = descriptografar_json(cred.extras_enc)
    extras["mcp_pendente"] = {
        "state": state, "verifier": verifier, "redirect_uri": redirect_uri, "mcp_url": mcp_url,
        "client_id": registro["client_id"], "client_secret": registro.get("client_secret"),
        "token_endpoint": meta["token_endpoint"], "criado_em": int(time.time()),
    }
    _gravar(db, cred, extras)
    return junto_mcp.url_autorizacao(meta, registro["client_id"], redirect_uri, challenge, state, mcp_url), state


def concluir_conexao(db: Session, cred: CredencialSeguradora, code: str, state: str) -> None:
    extras = descriptografar_json(cred.extras_enc)
    p = extras.get("mcp_pendente") or {}
    if not p or not secrets.compare_digest(str(p.get("state", "")), state):
        raise JuntoMcpError("Retorno da Junto não corresponde a uma conexão iniciada neste portal.")
    if time.time() - p.get("criado_em", 0) > VALIDADE_PENDENTE:
        raise JuntoMcpError("A conexão com a Junto expirou. Clique em Conectar de novo.")
    tokens = junto_mcp.trocar_codigo(p["token_endpoint"], p["client_id"], p.get("client_secret"), code,
                                     p["verifier"], p["redirect_uri"], p["mcp_url"])
    extras.pop("mcp_pendente", None)
    extras["mcp"] = {**tokens, "client_id": p["client_id"], "client_secret": p.get("client_secret"),
                     "token_endpoint": p["token_endpoint"], "mcp_url": p["mcp_url"]}
    _gravar(db, cred, extras)


def desconectar(db: Session, cred: CredencialSeguradora) -> None:
    extras = descriptografar_json(cred.extras_enc)
    for chave in CHAVES_INTERNAS:
        extras.pop(chave, None)
    _gravar(db, cred, extras)


def token_em_dia(db: Session, cred: CredencialSeguradora) -> dict:
    """Dados da conexão (`mcp`) com token válido; renova e grava o novo quando está perto de expirar."""
    extras = descriptografar_json(cred.extras_enc)
    mcp = extras.get("mcp") or {}
    if not mcp.get("access_token"):
        raise JuntoMcpError("Conector da Junto ainda não conectado para esta corretora "
                            "(Cadastros > Seguradoras > Junto Seguros > Conectar).")
    if mcp.get("expira_em", 0) - time.time() < FOLGA_RENOVACAO:
        if not mcp.get("refresh_token"):
            raise JuntoMcpError("O acesso à Junto expirou. Clique em Conectar de novo.")
        try:
            tokens = junto_mcp.renovar_token(mcp["token_endpoint"], mcp["client_id"], mcp.get("client_secret"),
                                             mcp["refresh_token"], mcp["mcp_url"])
        except JuntoMcpError as exc:
            raise JuntoMcpError(f"Não foi possível renovar o acesso à Junto; conecte de novo. ({exc})") from exc
        mcp.update(tokens)
        extras["mcp"] = mcp
        _gravar(db, cred, extras)
    return mcp


def cliente(db: Session, cred: CredencialSeguradora) -> JuntoMcpClient:
    mcp = token_em_dia(db, cred)
    return JuntoMcpClient(mcp["mcp_url"], mcp["access_token"])


def consultar_modalidades(db: Session, cred: CredencialSeguradora, federal_id: str) -> str:
    """Modalidades disponíveis para um tomador (somente leitura). Devolve o texto da Junto."""
    resultado = cliente(db, cred).chamar("guarantee_v2_policyholders_modalities", {"federal_id": federal_id})
    dados, texto = ler_resultado(resultado)
    return json.dumps(dados, ensure_ascii=False, indent=2) if dados is not None else (texto or "Sem resposta.")


def listar_ferramentas(db: Session, cred: CredencialSeguradora) -> list[dict]:
    return cliente(db, cred).listar_ferramentas()
