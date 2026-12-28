"""Configuração da aplicação (variáveis de ambiente)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

try:  # carrega .env em desenvolvimento (no Render as variáveis vêm do painel)
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover
    pass


def _normalize_db_url(url: str) -> str:
    # O Render entrega "postgres://..."; o SQLAlchemy 2 exige "postgresql+psycopg://..."
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


EMAIL_TI_PADRAO = "suporte.ti@grupofedcorp.com.br,ti@grupofedcorp.com.br,desenvolvimento@grupofedcorp.com.br"


@dataclass(frozen=True)
class Settings:
    app_name: str = "Fedcorp Fiança"
    # Tema visual (arquivo app/temas/<tema>.json; padrão comum em docs/PADRAO_VISUAL.md)
    tema: str = "fedcorp"
    database_url: str = "sqlite:///./fianca.db"
    secret_key: str = "dev-inseguro-troque-em-producao"
    # Chave Fernet para criptografar credenciais das seguradoras (gerar com scripts/gerar_chave.py)
    fernet_key: str = ""
    # "mock" = simula as respostas das seguradoras; "real" = chama as APIs
    seguradoras_modo: str = "mock"
    # Seguradoras que usam a integração real mesmo com o modo "mock" (ex.: "JUNTO" ou "JUNTO,TOO")
    seguradoras_reais: tuple[str, ...] = ()
    # BigDataCorp: consulta de pessoa por CPF e de cidade/UF por CEP
    bigdata_access_token: str = ""
    bigdata_token_id: str = ""
    # E-mail (redefinição de senha)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_tls: bool = True      # STARTTLS (porta 587)
    smtp_secure: bool = False  # SSL direto (porta 465)
    brevo_api_key: str = ""    # se preenchida, envia pela API HTTPS da Brevo e ignora o SMTP
    mail_from: str = ""        # remetente: "Nome <email@dominio>"
    email_worker_segundos: int = 10  # intervalo do worker da fila; 0 desliga (testes)
    # Quem recebe o aviso de cada contratação confirmada (vazio = não avisa)
    email_contratacao: str = "segurofianca@grupofedcorp.com.br"
    # Contato no rodapé do PDF da cotação (e-mail vazio = usa o EMAIL_CONTRATACAO; telefone vazio = não aparece)
    contato_telefone: str = "(21) 2516-6001"
    contato_email: str = ""
    # Equipe de TI avisada quando um usuário reverte uma troca de senha ("Não fui eu"); separar por vírgula
    email_ti_seguranca: str = EMAIL_TI_PADRAO
    # Endereço público do portal, usado nos links enviados por e-mail (ex.: https://fianca.exemplo.com.br)
    app_base_url: str = ""
    # LGPD: prazos de retenção em dias (validar com o encarregado de dados)
    retencao_cotacoes_dias: int = 1825
    retencao_logs_dias: int = 1825
    # Consulta periódica das seguradoras que ficaram de responder depois
    consulta_periodica_minutos: int = 30   # intervalo entre consultas de um mesmo resultado
    consulta_periodica_dias: int = 7       # depois disso o portal desiste de esperar
    # Sistema de Sinistros FedCorp: endereço usado na entrada sem login (ex.: https://sinistros.grupofedcorp.com.br)
    sinistros_base_url: str = ""
    admin_email: str = ""
    admin_password: str = ""
    session_https_only: bool = False
    # Fase de homologação: mostra o botão "Sair" (encerrar) na tela de login
    homologacao: bool = True
    # Marca d'água com o e-mail do usuário nas telas de cotação (desligada por enquanto, pedido de 08/12/2026)
    marca_dagua: bool = False
    # IP real (app/protecao/ip.py): cabeçalho que só a hospedagem escreve (ex.: True-Client-IP; vazio = usa o
    # X-Forwarded-For lido da direita) e redes de proxy a mais, em CIDR separadas por vírgula
    ip_cabecalho_confiavel: str = ""
    ip_proxies_extras: tuple[str, ...] = ()
    # Limite geral de requisições por IP e por minuto (0 desliga)
    limite_requisicoes_minuto: int = 300


def banco_temporario(database_url: str, ambiente: dict | None = None) -> bool:
    """True quando o sistema roda hospedado (Render) gravando em arquivo SQLite.

    O disco do Render é apagado a cada publicação ou reinício: sem DATABASE_URL apontando para um
    Postgres, todos os dados se perdem. O Render define a variável RENDER em todo serviço.
    """
    ambiente = os.environ if ambiente is None else ambiente
    return database_url.startswith("sqlite") and bool(ambiente.get("RENDER"))


def problema_na_configuracao(cfg) -> str | None:
    """Configuração que não pode ir ao ar. Devolve o motivo, ou None quando está tudo certo."""
    if cfg.app_base_url.lower().startswith("https://") and not cfg.session_https_only:
        return ("APP_BASE_URL usa https, mas SESSION_HTTPS_ONLY não está \"true\": o cookie de sessão sairia sem "
                "a marca Secure. Defina SESSION_HTTPS_ONLY=true.")
    return None


@lru_cache
def get_settings() -> Settings:
    return Settings(
        app_name=os.getenv("APP_NAME", "Fedcorp Fiança"),
        tema=(os.getenv("TEMA", "fedcorp").strip().lower() or "fedcorp"),
        database_url=_normalize_db_url(os.getenv("DATABASE_URL", "sqlite:///./fianca.db")),
        secret_key=os.getenv("SECRET_KEY", "dev-inseguro-troque-em-producao"),
        fernet_key=os.getenv("FERNET_KEY", ""),
        seguradoras_modo=os.getenv("SEGURADORAS_MODO", "mock").lower(),
        seguradoras_reais=tuple(s.strip().upper() for s in os.getenv("SEGURADORAS_REAIS", "").split(",") if s.strip()),
        bigdata_access_token=os.getenv("BIGDATA_ACCESS_TOKEN", "").strip(),
        bigdata_token_id=os.getenv("BIGDATA_TOKEN_ID", "").strip(),
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=int(os.getenv("SMTP_PORT", "587") or 587),
        smtp_user=os.getenv("SMTP_USER", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD") or os.getenv("SMTP_PASS", ""),
        smtp_tls=os.getenv("SMTP_TLS", "true").lower() == "true",
        smtp_secure=(os.getenv("SMTP_SECURE", "").lower() == "true") or os.getenv("SMTP_PORT", "") == "465",
        brevo_api_key=os.getenv("BREVO_API_KEY", "").strip(),
        mail_from=(os.getenv("MAIL_FROM") or os.getenv("SMTP_FROM", "")).strip(),
        email_worker_segundos=int(os.getenv("EMAIL_WORKER_SEGUNDOS", "10") or 0),
        email_contratacao=os.getenv("EMAIL_CONTRATACAO", "segurofianca@grupofedcorp.com.br").strip(),
        contato_telefone=os.getenv("CONTATO_TELEFONE", "(21) 2516-6001").strip(),
        contato_email=os.getenv("CONTATO_EMAIL", "").strip(),
        email_ti_seguranca=os.getenv("EMAIL_TI_SEGURANCA", EMAIL_TI_PADRAO).strip(),
        # APP_URL é o nome usado no Sistema de Sinistros; aqui valem os dois
        app_base_url=(os.getenv("APP_BASE_URL") or os.getenv("APP_URL", "")).strip(),
        retencao_cotacoes_dias=int(os.getenv("RETENCAO_COTACOES_DIAS", "1825") or 1825),
        retencao_logs_dias=int(os.getenv("RETENCAO_LOGS_DIAS", "1825") or 1825),
        consulta_periodica_minutos=max(1, int(os.getenv("CONSULTA_PERIODICA_MINUTOS", "30") or 30)),
        consulta_periodica_dias=max(1, int(os.getenv("CONSULTA_PERIODICA_DIAS", "7") or 7)),
        sinistros_base_url=os.getenv("SINISTROS_BASE_URL", "").strip(),
        admin_email=os.getenv("ADMIN_EMAIL", ""),
        admin_password=os.getenv("ADMIN_PASSWORD", ""),
        session_https_only=os.getenv("SESSION_HTTPS_ONLY", "false").lower() == "true",
        homologacao=os.getenv("HOMOLOGACAO", "true").lower() == "true",
        marca_dagua=os.getenv("MARCA_DAGUA", "false").lower() == "true",
        ip_cabecalho_confiavel=os.getenv("IP_CABECALHO_CONFIAVEL", "").strip(),
        ip_proxies_extras=tuple(r.strip() for r in os.getenv("IP_PROXIES_EXTRAS", "").split(",") if r.strip()),
        limite_requisicoes_minuto=max(0, int(os.getenv("LIMITE_REQUISICOES_MINUTO", "300") or 0)),
    )
