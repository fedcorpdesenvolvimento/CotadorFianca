"""Modelos do banco (SQLAlchemy 2)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean, Date, DateTime, Enum, ForeignKey, Integer, LargeBinary, Numeric, String, Text,
    UniqueConstraint, JSON,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .enums import (
    COMPONENTES_LOCACAO, Ambiente, FinalidadeImovel, IndiceReajuste, Perfil, Seguradora,
    StatusCotacao, StatusResultado, TipoDocumento,
)

Money = Numeric(12, 2)


def agora() -> datetime:
    return datetime.now(timezone.utc)


def _enum(e):
    # Guarda o VALUE do enum (ex.: "IGP-M"), não o nome.
    return Enum(e, values_callable=lambda x: [m.value for m in x], native_enum=False, length=20)


class Corretora(Base):
    __tablename__ = "corretoras"

    id: Mapped[int] = mapped_column(primary_key=True)
    razao_social: Mapped[str] = mapped_column(String(200))
    nome_fantasia: Mapped[str | None] = mapped_column(String(200))
    cnpj: Mapped[str] = mapped_column(String(14), unique=True)
    codigo_susep: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(200))
    telefone: Mapped[str | None] = mapped_column(String(20))
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    credenciais: Mapped[list["CredencialSeguradora"]] = relationship(
        back_populates="corretora", cascade="all, delete-orphan"
    )

    @property
    def nome(self) -> str:
        return self.nome_fantasia or self.razao_social


class CredencialSeguradora(Base):
    """Dados de conexão de UMA corretora com UMA seguradora. Só perfil ADMIN vê/edita."""

    __tablename__ = "credenciais_seguradora"
    __table_args__ = (UniqueConstraint("corretora_id", "seguradora", "ambiente"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    corretora_id: Mapped[int] = mapped_column(ForeignKey("corretoras.id"))
    seguradora: Mapped[Seguradora] = mapped_column(_enum(Seguradora))
    ambiente: Mapped[Ambiente] = mapped_column(_enum(Ambiente), default=Ambiente.HOMOLOGACAO)
    base_url: Mapped[str | None] = mapped_column(String(300))
    client_id: Mapped[str | None] = mapped_column(String(300))
    # Segredos SEMPRE criptografados (Fernet) — ver app/security.py
    client_secret_enc: Mapped[str | None] = mapped_column(Text)
    codigo_corretor: Mapped[str | None] = mapped_column(String(60))  # código da corretora na seguradora
    extras_enc: Mapped[str | None] = mapped_column(Text)  # JSON criptografado (usuário/senha, certificado etc.)
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)

    corretora: Mapped[Corretora] = relationship(back_populates="credenciais")


class SeguradoraAmbiente(Base):
    """Parâmetros de conexão de UMA seguradora em UM ambiente (valem para todas as corretoras).

    As credenciais (client_id/secret) continuam por corretora, em `CredencialSeguradora`.
    """

    __tablename__ = "seguradora_ambientes"
    __table_args__ = (UniqueConstraint("seguradora", "ambiente"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    seguradora: Mapped[Seguradora] = mapped_column(_enum(Seguradora))
    ambiente: Mapped[Ambiente] = mapped_column(_enum(Ambiente))
    base_url: Mapped[str | None] = mapped_column(String(300))
    token_path: Mapped[str | None] = mapped_column(String(200))  # caminho do endpoint de autenticação
    timeout_segundos: Mapped[int] = mapped_column(Integer, default=30)
    token_skew_segundos: Mapped[int] = mapped_column(Integer, default=300)  # renova o token N s antes de expirar
    observacoes: Mapped[str | None] = mapped_column(Text)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class Administradora(Base):
    __tablename__ = "administradoras"

    id: Mapped[int] = mapped_column(primary_key=True)
    razao_social: Mapped[str] = mapped_column(String(200))
    nome_fantasia: Mapped[str | None] = mapped_column(String(200))
    cnpj: Mapped[str] = mapped_column(String(14), unique=True)
    creci: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(200))
    telefone: Mapped[str | None] = mapped_column(String(20))
    cep: Mapped[str | None] = mapped_column(String(8))
    logradouro: Mapped[str | None] = mapped_column(String(200))
    numero: Mapped[str | None] = mapped_column(String(20))
    complemento: Mapped[str | None] = mapped_column(String(100))
    bairro: Mapped[str | None] = mapped_column(String(100))
    cidade: Mapped[str | None] = mapped_column(String(100))
    uf: Mapped[str | None] = mapped_column(String(2))
    # Corretora usada quando um usuário CLIENTE desta administradora faz cotação
    corretora_padrao_id: Mapped[int | None] = mapped_column(ForeignKey("corretoras.id"))
    # Libera as consultas automáticas pagas (BigData) no formulário de cotação desta administradora
    consulta_automatica: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    corretora_padrao: Mapped[Corretora | None] = relationship()

    @property
    def nome(self) -> str:
        return self.nome_fantasia or self.razao_social


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    senha_hash: Mapped[str] = mapped_column(String(200))
    perfil: Mapped[Perfil] = mapped_column(_enum(Perfil))
    # Obrigatório para perfil CLIENTE
    administradora_id: Mapped[int | None] = mapped_column(ForeignKey("administradoras.id"))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    ultimo_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Bloqueio temporário após senhas erradas seguidas
    tentativas_login: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    bloqueado_ate: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    administradora: Mapped[Administradora | None] = relationship()


class ConsultaExterna(Base):
    """Registro de cada consulta a base externa (BigData): quem consultou o quê e quando (LGPD e custo)."""

    __tablename__ = "consultas_externas"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    administradora_id: Mapped[int | None] = mapped_column(ForeignKey("administradoras.id"))
    tipo: Mapped[str] = mapped_column(String(20))        # PESSOA | EMPRESA | CEP
    referencia: Mapped[str] = mapped_column(String(20))  # documento MASCARADO ou CEP
    resultado: Mapped[str] = mapped_column(String(20))   # OK | NAO_ENCONTRADO | ERRO
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)


class Auditoria(Base):
    """Trilha de auditoria (LGPD). Ver services/auditoria.py — nunca guarda o dado pessoal em si."""

    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    usuario_id: Mapped[int | None] = mapped_column(Integer, index=True)  # sem FK: sobrevive à exclusão do usuário
    usuario_email: Mapped[str | None] = mapped_column(String(200))
    acao: Mapped[str] = mapped_column(String(30), index=True)
    entidade: Mapped[str] = mapped_column(String(40))
    entidade_id: Mapped[int | None] = mapped_column(Integer)
    detalhe: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(String(45))


class Cotacao(Base):
    __tablename__ = "cotacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    administradora_id: Mapped[int] = mapped_column(ForeignKey("administradoras.id"))
    corretora_id: Mapped[int] = mapped_column(ForeignKey("corretoras.id"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    status: Mapped[StatusCotacao] = mapped_column(_enum(StatusCotacao), default=StatusCotacao.PROCESSANDO)

    # Pretendente (locatário)
    nome: Mapped[str] = mapped_column(String(200))
    cpf: Mapped[str] = mapped_column(String(14), index=True)  # CPF (11) ou CNPJ (14), só dígitos
    telefone: Mapped[str] = mapped_column(String(20))
    email: Mapped[str] = mapped_column(String(200))

    # Imóvel em análise
    finalidade: Mapped[FinalidadeImovel] = mapped_column(_enum(FinalidadeImovel), default=FinalidadeImovel.RESIDENCIAL)
    cep: Mapped[str] = mapped_column(String(8))
    logradouro: Mapped[str] = mapped_column(String(200))
    numero: Mapped[str] = mapped_column(String(20))
    complemento: Mapped[str | None] = mapped_column(String(100))
    bairro: Mapped[str] = mapped_column(String(100))
    cidade: Mapped[str] = mapped_column(String(100))
    uf: Mapped[str] = mapped_column(String(2))

    # Contrato
    vigencia_meses: Mapped[int] = mapped_column(Integer)  # 1 a 60
    inicio_vigencia: Mapped[date] = mapped_column(Date)
    indice_reajuste: Mapped[IndiceReajuste] = mapped_column(_enum(IndiceReajuste))

    # Valores mensais da locação
    valor_aluguel: Mapped[Decimal] = mapped_column(Money)
    valor_condominio: Mapped[Decimal] = mapped_column(Money, default=0)
    valor_iptu: Mapped[Decimal] = mapped_column(Money, default=0)
    valor_agua: Mapped[Decimal] = mapped_column(Money, default=0)
    valor_energia: Mapped[Decimal] = mapped_column(Money, default=0)
    valor_gas: Mapped[Decimal] = mapped_column(Money, default=0)

    # Coberturas opcionais
    cob_danos_imovel: Mapped[bool] = mapped_column(Boolean, default=False)
    cob_multa_contratual: Mapped[bool] = mapped_column(Boolean, default=False)
    cob_pintura_interna: Mapped[bool] = mapped_column(Boolean, default=False)

    observacoes: Mapped[str | None] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    # Preenchido quando os dados pessoais foram removidos (retenção vencida ou pedido do titular)
    anonimizada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    administradora: Mapped[Administradora] = relationship()
    corretora: Mapped[Corretora] = relationship()
    usuario: Mapped[Usuario] = relationship()
    resultados: Mapped[list["CotacaoResultado"]] = relationship(
        back_populates="cotacao", cascade="all, delete-orphan", order_by="CotacaoResultado.id"
    )
    documentos: Mapped[list["Documento"]] = relationship(
        back_populates="cotacao", cascade="all, delete-orphan", order_by="Documento.id.desc()"
    )

    @property
    def codigo(self) -> str:
        """Número de exibição da cotação (ex.: COT-2026-000123)."""
        return f"COT-{self.criado_em:%Y}-{self.id:06d}"

    @property
    def total_mensal(self) -> Decimal:
        return sum((getattr(self, campo) or Decimal(0)) for campo, _ in COMPONENTES_LOCACAO)

    @property
    def endereco_completo(self) -> str:
        comp = f", {self.complemento}" if self.complemento else ""
        return (f"{self.logradouro}, {self.numero}{comp} - {self.bairro}, "
                f"{self.cidade}/{self.uf} - CEP {self.cep[:5]}-{self.cep[5:]}")

    @property
    def resultados_aceitos(self) -> list["CotacaoResultado"]:
        return [r for r in self.resultados if r.status == StatusResultado.ACEITA]


class CotacaoResultado(Base):
    """Resposta de UMA seguradora para uma cotação."""

    __tablename__ = "cotacao_resultados"

    id: Mapped[int] = mapped_column(primary_key=True)
    cotacao_id: Mapped[int] = mapped_column(ForeignKey("cotacoes.id"))
    seguradora: Mapped[Seguradora] = mapped_column(_enum(Seguradora))
    status: Mapped[StatusResultado] = mapped_column(_enum(StatusResultado))
    protocolo: Mapped[str | None] = mapped_column(String(100))
    premio_mensal: Mapped[Decimal | None] = mapped_column(Money)
    premio_total: Mapped[Decimal | None] = mapped_column(Money)
    parcelas_max: Mapped[int | None] = mapped_column(Integer)
    lmi_total: Mapped[Decimal | None] = mapped_column(Money)  # limite máximo de indenização
    coberturas: Mapped[list | None] = mapped_column(JSON)  # [{nome, lmi, incluida}]
    validade_dias: Mapped[int | None] = mapped_column(Integer)
    mensagem: Mapped[str | None] = mapped_column(Text)
    simulado: Mapped[bool] = mapped_column(Boolean, default=False)
    resposta_bruta: Mapped[dict | None] = mapped_column(JSON)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    # Consulta periódica: preenchidos enquanto a seguradora ainda vai responder (services/cotacao_service.py)
    proxima_consulta_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    consultar_ate: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consultas: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    cotacao: Mapped[Cotacao] = relationship(back_populates="resultados")


class Notificacao(Base):
    """Aviso do sino: novidade numa cotação do usuário. A mensagem não leva dado pessoal."""

    __tablename__ = "notificacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    cotacao_id: Mapped[int | None] = mapped_column(ForeignKey("cotacoes.id"))
    mensagem: Mapped[str] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    lida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Documento(Base):
    """Arquivos gerados/baixados. Ficam no banco porque o disco do Render é efêmero."""

    __tablename__ = "documentos"

    id: Mapped[int] = mapped_column(primary_key=True)
    cotacao_id: Mapped[int] = mapped_column(ForeignKey("cotacoes.id"))
    tipo: Mapped[TipoDocumento] = mapped_column(_enum(TipoDocumento))
    nome_arquivo: Mapped[str] = mapped_column(String(200))
    mime: Mapped[str] = mapped_column(String(100), default="application/pdf")
    conteudo: Mapped[bytes] = mapped_column(LargeBinary)
    descricao: Mapped[str | None] = mapped_column(String(300))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    cotacao: Mapped[Cotacao] = relationship(back_populates="documentos")
