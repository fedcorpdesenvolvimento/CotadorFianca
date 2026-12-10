"""Parâmetros de conexão por seguradora × ambiente e montagem da conexão usada pelos adapters."""

from __future__ import annotations

from sqlalchemy.orm import Session

from ..enums import Ambiente, Seguradora
from ..models import CredencialSeguradora, SeguradoraAmbiente, SeguradoraRegistro
from ..security import descriptografar, descriptografar_json
from ..seguradoras.base import CredencialConexao

TIMEOUT_PADRAO = 30
TOKEN_SKEW_PADRAO = 300

# Ambientes já levantados com as seguradoras; gravados no banco no 1º start (editáveis depois).
AMBIENTES_PADRAO: dict[tuple[Seguradora, Ambiente], dict] = {
    (Seguradora.TOO, Ambiente.HOMOLOGACAO): {
        "base_url": "https://openapi-uat.tooseguros.com.br",
        "token_path": "/authentication",
        "timeout_segundos": TIMEOUT_PADRAO,
        "token_skew_segundos": TOKEN_SKEW_PADRAO,
        "observacoes": "UAT. OAuth 2.0 client_credentials (Basic clientId:clientSecret). "
                       "Fiança Locatícia V2: seg. a sex., 8h30 às 20h (Brasília).",
    },
    # Produção só depois da homologação (credenciais de produção são pedidas em outro chamado).
    (Seguradora.TOO, Ambiente.PRODUCAO): {
        "base_url": "https://open-api.tooseguros.com.br",
        "token_path": "/authentication",
        "timeout_segundos": TIMEOUT_PADRAO,
        "token_skew_segundos": TOKEN_SKEW_PADRAO,
        "ativo": False,
        "observacoes": "Desativado até a homologação terminar. As credenciais de produção são outras.",
    },
    # Conector MCP: não usa caminho de token; o login é feito pelo botão "Conectar".
    (Seguradora.JUNTO, Ambiente.PRODUCAO): {
        "base_url": "https://ms-gateway.juntoseguros.com/mcp-api-guarantee/mcp",
        "token_path": None,
        "timeout_segundos": TIMEOUT_PADRAO,
        "token_skew_segundos": TOKEN_SKEW_PADRAO,
        "observacoes": "Conector MCP (OAuth com login no navegador). Confirmar com a Junto se este "
                       "endereço é produção e se existe um de homologação.",
    },
    (Seguradora.POTTENCIAL, Ambiente.HOMOLOGACAO): {
        "base_url": "https://api-hml.pottencial.com.br",
        "token_path": "/oauth/v3/access-token",
        "timeout_segundos": 90,
        "token_skew_segundos": TOKEN_SKEW_PADRAO,
        "observacoes": "Homologação. Token por client_id + client_secret (Basic); as chamadas levam os "
                       "cabeçalhos client_id e access_token. A cotação leva de 40 a 52 s.",
    },
    # Produção fica desligada até a homologação terminar: a conexão antiga da corretora guarda o
    # acesso do portal do corretor, que não serve para a API.
    (Seguradora.POTTENCIAL, Ambiente.PRODUCAO): {
        "base_url": "https://api.pottencial.com.br",
        "token_path": "/oauth/v3/access-token",
        "timeout_segundos": TIMEOUT_PADRAO,
        "token_skew_segundos": TOKEN_SKEW_PADRAO,
        "ativo": False,
        "observacoes": "Desativado até a homologação terminar. As credenciais de produção são outras.",
    },
}

# O que cada integração real já faz (exibido no cadastro de seguradoras).
SITUACAO_INTEGRACAO: dict[Seguradora, str] = {
    Seguradora.TOO: ("Fiança V2 programada (ficha, análise de crédito, situação e cotação), aguardando as "
                     "credenciais de homologação; com client_id e client_secret na conexão, deixa de ser simulada"),
    Seguradora.POTTENCIAL: "Cotação e consulta funcionando na homologação (testadas em 08/12/2026); faltam as etapas de contratação",
    Seguradora.JUNTO: "Conector MCP conectado, mas sem operação para Fiança Locatícia (grupo Financeiro); aguardando a Junto",
}
SITUACAO_PENDENTE = "Pendente — aguardando documentação da API"


def situacao_integracao(seguradora: Seguradora) -> str:
    return SITUACAO_INTEGRACAO.get(seguradora, SITUACAO_PENDENTE)


def obter_ambiente(db: Session, seguradora: Seguradora, ambiente: Ambiente) -> SeguradoraAmbiente | None:
    return db.query(SeguradoraAmbiente).filter_by(seguradora=seguradora, ambiente=ambiente).first()


def garantir_seguradoras(db: Session) -> None:
    """Mantém a tabela `seguradoras` igual ao enum (as demais tabelas apontam para ela)."""
    existentes = {s.codigo: s for s in db.query(SeguradoraRegistro).all()}
    for s in Seguradora:
        if s.value not in existentes:
            db.add(SeguradoraRegistro(codigo=s.value, nome=s.rotulo))
        elif existentes[s.value].nome != s.rotulo:
            existentes[s.value].nome = s.rotulo
    db.commit()


def garantir_ambientes_padrao(db: Session) -> None:
    """Cria os ambientes já conhecidos que ainda não existem (não sobrescreve o que foi editado)."""
    for (seguradora, ambiente), dados in AMBIENTES_PADRAO.items():
        if not obter_ambiente(db, seguradora, ambiente):
            db.add(SeguradoraAmbiente(seguradora=seguradora, ambiente=ambiente, **dados))
    db.commit()


def ambiente_ativo(db: Session, seguradora: Seguradora, ambiente: Ambiente) -> bool:
    amb = obter_ambiente(db, seguradora, ambiente)
    return amb.ativo if amb else True  # sem cadastro = não bloqueia


def montar_conexao(db: Session, cred: CredencialSeguradora) -> CredencialConexao:
    """Junta a credencial da corretora (descriptografada) com os parâmetros do ambiente da seguradora.

    A base URL informada na conexão da corretora, se houver, tem preferência sobre a do ambiente.
    """
    if cred.seguradora == Seguradora.JUNTO:
        # As cotações rodam em threads sem acesso ao banco: o token é renovado (e gravado) aqui, antes.
        from . import junto_conector  # import tardio: junto_conector importa este módulo
        if junto_conector.conectada(cred):
            try:
                junto_conector.token_em_dia(db, cred)
            except junto_conector.JuntoMcpError:
                pass  # o adapter devolve o erro da Junto na cotação
    amb = obter_ambiente(db, cred.seguradora, cred.ambiente)
    return CredencialConexao(
        seguradora=cred.seguradora, ambiente=cred.ambiente.value,
        base_url=cred.base_url or (amb.base_url if amb else None),
        client_id=cred.client_id, client_secret=descriptografar(cred.client_secret_enc),
        codigo_corretor=cred.codigo_corretor, extras=descriptografar_json(cred.extras_enc),
        token_path=amb.token_path if amb else None,
        timeout_segundos=amb.timeout_segundos if amb else None,
        token_skew_segundos=amb.token_skew_segundos if amb else None,
    )
