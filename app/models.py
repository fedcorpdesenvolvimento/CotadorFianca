"""Modelos do banco (SQLAlchemy 2)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, Enum, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text,
    UniqueConstraint, JSON,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .enums import (
    COMPONENTES_LOCACAO, FORMAS_PAGAMENTO, Ambiente, FinalidadeImovel, IndiceReajuste, Perfil, Seguradora,
    StatusCotacao, StatusResultado, TipoDocumento,
)

Money = Numeric(12, 2)
Pct = Numeric(5, 2)  # percentual com duas casas (ex.: 12.50)


def agora() -> datetime:
    return datetime.now(timezone.utc)


def _enum(e):
    # Guarda o VALUE do enum (ex.: "IGP-M"), não o nome.
    return Enum(e, values_callable=lambda x: [m.value for m in x], native_enum=False, length=20)


class SeguradoraRegistro(Base):
    """Seguradoras com que o sistema trabalha. Espelha o enum `Seguradora` (o código é a chave).

    Existe para dar integridade referencial: toda tabela que guarda uma seguradora aponta para cá.
    As linhas são criadas na subida do sistema (`services/conexoes.garantir_seguradoras`).
    """

    __tablename__ = "seguradoras"

    codigo: Mapped[str] = mapped_column(String(20), primary_key=True)
    nome: Mapped[str] = mapped_column(String(60))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


FK_SEGURADORA = "seguradoras.codigo"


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
    seguradora: Mapped[Seguradora] = mapped_column(_enum(Seguradora), ForeignKey(FK_SEGURADORA), index=True)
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
    seguradora: Mapped[Seguradora] = mapped_column(_enum(Seguradora), ForeignKey(FK_SEGURADORA))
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
    corretora_padrao_id: Mapped[int | None] = mapped_column(ForeignKey("corretoras.id"), index=True)
    # Libera as consultas automáticas pagas (BigData) no formulário de cotação desta administradora
    consulta_automatica: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # Comercial: % de comissão da administradora e o gerente comercial responsável
    comissao_pct: Mapped[Decimal] = mapped_column(Pct, default=0, server_default="0")
    gerente_id: Mapped[int | None] = mapped_column(ForeignKey("gerentes_comerciais.id"), index=True)
    # Logo exibido no menu dos usuários desta administradora (PNG ou JPEG; `deferred` = só carrega quando usado)
    logo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    logo_mime: Mapped[str | None] = mapped_column(String(20))
    # Logos no topo do PDF da cotação: o da Fedcorp e, ao lado, o desta administradora (os dois, um só ou nenhum)
    pdf_logo_fedcorp: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    pdf_logo_administradora: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    # Chave de integração desta administradora no Sistema de Sinistros (SSO), criptografada (Fernet)
    sinistros_chave_enc: Mapped[str | None] = mapped_column(Text)
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    corretora_padrao: Mapped[Corretora | None] = relationship()
    gerente: Mapped["GerenteComercial | None"] = relationship()
    corretores: Mapped[list["AdministradoraCorretor"]] = relationship(
        back_populates="administradora", cascade="all, delete-orphan", order_by="AdministradoraCorretor.id")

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
    administradora_id: Mapped[int | None] = mapped_column(ForeignKey("administradoras.id"), index=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    ultimo_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Bloqueio temporário após senhas erradas seguidas
    tentativas_login: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    bloqueado_ate: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # "Não fui eu": o usuário reverteu uma troca de senha. Enquanto preenchido, o "Esqueci minha senha"
    # não envia link para esta conta; só a equipe de TI libera (botão Desbloquear do cadastro).
    senha_revertida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    administradora: Mapped[Administradora | None] = relationship()


class ConsultaExterna(Base):
    """Registro de cada consulta a base externa (BigData): quem consultou o quê e quando (LGPD e custo)."""

    __tablename__ = "consultas_externas"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    administradora_id: Mapped[int | None] = mapped_column(ForeignKey("administradoras.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(20))        # PESSOA | EMPRESA | CEP
    referencia: Mapped[str] = mapped_column(String(20))  # documento MASCARADO ou CEP
    resultado: Mapped[str] = mapped_column(String(20))   # OK | NAO_ENCONTRADO | ERRO
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)


class Auditoria(Base):
    """Trilha de auditoria (LGPD). Ver services/auditoria.py — nunca guarda o dado pessoal em si."""

    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    # ON DELETE SET NULL: o registro sobrevive à exclusão do usuário (o e-mail fica copiado abaixo)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"), index=True)
    usuario_email: Mapped[str | None] = mapped_column(String(200))
    acao: Mapped[str] = mapped_column(String(30), index=True)
    entidade: Mapped[str] = mapped_column(String(40))
    # Sem FK de propósito: aponta para tabelas diferentes conforme `entidade` (Cotacao, Apolice, Usuario...)
    entidade_id: Mapped[int | None] = mapped_column(Integer)
    detalhe: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(String(45))
    # Contexto técnico (quem, de onde, como): perfil no momento da ação, cadeia X-Forwarded-For do proxy,
    # navegador (User-Agent), rota chamada, origem (portal, consulta periódica...), início, duração e
    # resultado da operação, e os NOMES dos campos alterados (nunca os valores secretos).
    usuario_perfil: Mapped[str | None] = mapped_column(String(20))
    ip_encaminhado: Mapped[str | None] = mapped_column(String(200))
    navegador: Mapped[str | None] = mapped_column(String(300))
    rota: Mapped[str | None] = mapped_column(String(200))
    origem: Mapped[str | None] = mapped_column(String(60))
    inicio_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duracao_ms: Mapped[int | None] = mapped_column(Integer)
    resultado: Mapped[str | None] = mapped_column(String(20), index=True)
    campos: Mapped[str | None] = mapped_column(String(500))


class Cotacao(Base):
    __tablename__ = "cotacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    administradora_id: Mapped[int] = mapped_column(ForeignKey("administradoras.id"), index=True)
    corretora_id: Mapped[int] = mapped_column(ForeignKey("corretoras.id"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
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

    # Condições da garantia e comerciais pedidas às seguradoras
    multiplo_garantia: Mapped[int] = mapped_column(Integer, default=30, server_default="30")
    imovel_habitado: Mapped[bool] = mapped_column(Boolean, default=False)
    desconto_pct: Mapped[Decimal] = mapped_column(Pct, default=0, server_default="0")  # exclui o agravo
    agravo_pct: Mapped[Decimal] = mapped_column(Pct, default=0, server_default="0")    # exclui o desconto
    # Campos próprios de cada seguradora informados na tela, ex.: {"POTTENCIAL": {"estipulante_cnpj": ...}}
    # (mesmas chaves dos Extras da conexão, que eles substituem). Ver seguradoras/pottencial/formulario.py.
    parametros_seguradoras: Mapped[dict | None] = mapped_column(JSON)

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
    # Corretores que recebem comissão nesta cotação (cópia dos da administradora, ajustável)
    corretores: Mapped[list["CotacaoCorretor"]] = relationship(
        back_populates="cotacao", cascade="all, delete-orphan", order_by="CotacaoCorretor.id")
    apolices: Mapped[list["Apolice"]] = relationship(back_populates="cotacao", order_by="Apolice.id")
    # Pedido de contratação: seguradora escolhida e dados do proprietário (uma por cotação)
    contratacao: Mapped["Contratacao | None"] = relationship(
        back_populates="cotacao", uselist=False, cascade="all, delete-orphan")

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
    # Uma resposta por seguradora em cada cotação (índice único: também serve às buscas por cotação)
    __table_args__ = (Index("uq_cotacao_resultados_cotacao_seguradora", "cotacao_id", "seguradora", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cotacao_id: Mapped[int] = mapped_column(ForeignKey("cotacoes.id"))
    seguradora: Mapped[Seguradora] = mapped_column(_enum(Seguradora), ForeignKey(FK_SEGURADORA), index=True)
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
    cotacao_id: Mapped[int | None] = mapped_column(ForeignKey("cotacoes.id"), index=True)
    mensagem: Mapped[str] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    lida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Contratacao(Base):
    """Pedido de contratação de uma cotação: a seguradora escolhida e o proprietário do imóvel (locador).

    Fica entre a cotação aceita e o registro da apólice. Guarda dados pessoais do proprietário:
    é apagada junto com os dados pessoais da cotação (services/retencao.py).
    """

    __tablename__ = "contratacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    cotacao_id: Mapped[int] = mapped_column(ForeignKey("cotacoes.id"), unique=True)
    resultado_id: Mapped[int] = mapped_column(ForeignKey("cotacao_resultados.id"), index=True)  # seguradora escolhida
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    # Pagamento escolhido (estimativa: as condições finais saem na emissão)
    forma_pagamento: Mapped[str | None] = mapped_column(String(20))
    parcelas: Mapped[int | None] = mapped_column(Integer)
    desconto_pagamento_pct: Mapped[Decimal] = mapped_column(Pct, default=0, server_default="0")  # da condição escolhida
    # Proprietário (locador)
    proprietario_nome: Mapped[str] = mapped_column(String(200))
    proprietario_documento: Mapped[str] = mapped_column(String(14))  # CPF (11) ou CNPJ (14), só dígitos
    proprietario_nascimento: Mapped[date | None] = mapped_column(Date)  # só pessoa física
    proprietario_estado_civil: Mapped[str | None] = mapped_column(String(20))  # opcional
    proprietario_email: Mapped[str] = mapped_column(String(200))
    proprietario_telefone: Mapped[str] = mapped_column(String(20))
    cep: Mapped[str] = mapped_column(String(8))
    logradouro: Mapped[str] = mapped_column(String(200))
    numero: Mapped[str] = mapped_column(String(20))
    complemento: Mapped[str | None] = mapped_column(String(100))
    bairro: Mapped[str] = mapped_column(String(100))
    cidade: Mapped[str] = mapped_column(String(100))
    uf: Mapped[str] = mapped_column(String(2))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)

    cotacao: Mapped[Cotacao] = relationship(back_populates="contratacao")
    resultado: Mapped["CotacaoResultado"] = relationship()

    @property
    def forma_pagamento_rotulo(self) -> str:
        return dict(FORMAS_PAGAMENTO).get(self.forma_pagamento or "", "")

    @property
    def valor_parcela(self) -> Decimal | None:
        """Estimativa: prêmio total da seguradora escolhida, menos o desconto da condição, dividido pelas parcelas."""
        total = self.resultado.premio_total if self.resultado else None
        if not total or not self.parcelas:
            return None
        com_desconto = total * (100 - (self.desconto_pagamento_pct or 0)) / 100
        return (com_desconto / self.parcelas).quantize(Decimal("0.01"))

    @property
    def pagamento_resumo(self) -> str:
        """Ex.: "Boleto · 3 x R$ 100,00 (com 10% de desconto)"."""
        if not self.parcelas or not self.forma_pagamento:
            return ""
        from .validators import fmt_moeda, fmt_pct  # import tardio: só para exibição
        parcela = "À vista" if self.parcelas == 1 else f"{self.parcelas} x"
        desconto = f" (com {fmt_pct(self.desconto_pagamento_pct)} de desconto)" if self.desconto_pagamento_pct else ""
        return f"{self.forma_pagamento_rotulo} · {parcela} {fmt_moeda(self.valor_parcela)}{desconto}"

    @property
    def endereco_completo(self) -> str:
        comp = f", {self.complemento}" if self.complemento else ""
        return (f"{self.logradouro}, {self.numero}{comp} - {self.bairro}, "
                f"{self.cidade}/{self.uf} - CEP {self.cep[:5]}-{self.cep[5:]}")


class Documento(Base):
    """Arquivos gerados/baixados. Ficam no banco porque o disco do Render é efêmero."""

    __tablename__ = "documentos"

    id: Mapped[int] = mapped_column(primary_key=True)
    cotacao_id: Mapped[int] = mapped_column(ForeignKey("cotacoes.id"), index=True)
    tipo: Mapped[TipoDocumento] = mapped_column(_enum(TipoDocumento))
    nome_arquivo: Mapped[str] = mapped_column(String(200))
    mime: Mapped[str] = mapped_column(String(100), default="application/pdf")
    conteudo: Mapped[bytes] = mapped_column(LargeBinary)
    descricao: Mapped[str | None] = mapped_column(String(300))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    cotacao: Mapped[Cotacao] = relationship(back_populates="documentos")


# =============== Comercial: gerentes, corretores e comissões ===============

class GerenteComercial(Base):
    """Gerente comercial da Fedcorp responsável por um grupo de administradoras."""

    __tablename__ = "gerentes_comerciais"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(150))
    email: Mapped[str | None] = mapped_column(String(200))
    telefone: Mapped[str | None] = mapped_column(String(20))
    # % sobre o resultado (recebido das seguradoras − comissões pagas) das administradoras dele
    comissao_pct: Mapped[Decimal] = mapped_column(Pct, default=0, server_default="0")
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Corretor(Base):
    """Quem recebe comissão nas cotações (muitas vezes a própria administradora).

    Não confundir com `Corretora`, que é a corretora titular das conexões com as seguradoras (ex.: Peaga).
    """

    __tablename__ = "corretores"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(200))
    documento: Mapped[str] = mapped_column(String(14), unique=True)  # CPF ou CNPJ, só dígitos
    codigo_susep: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(200))
    telefone: Mapped[str | None] = mapped_column(String(20))
    comissao_pct: Mapped[Decimal] = mapped_column(Pct, default=0)  # % sugerido ao vincular
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class AdministradoraCorretor(Base):
    """Corretor vinculado a uma administradora, com o % de comissão nas cotações dela."""

    __tablename__ = "administradora_corretores"
    __table_args__ = (UniqueConstraint("administradora_id", "corretor_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    administradora_id: Mapped[int] = mapped_column(ForeignKey("administradoras.id"))
    corretor_id: Mapped[int] = mapped_column(ForeignKey("corretores.id"), index=True)
    comissao_pct: Mapped[Decimal] = mapped_column(Pct, default=0)

    administradora: Mapped[Administradora] = relationship(back_populates="corretores")
    corretor: Mapped[Corretor] = relationship()


class SeguradoraComercial(Base):
    """Condições comerciais por seguradora: % de comissão que a corretora (Peaga) recebe e % de desconto."""

    __tablename__ = "seguradoras_comercial"

    id: Mapped[int] = mapped_column(primary_key=True)
    seguradora: Mapped[Seguradora] = mapped_column(_enum(Seguradora), ForeignKey(FK_SEGURADORA), unique=True)
    comissao_pct: Mapped[Decimal] = mapped_column(Pct, default=0)
    desconto_pct: Mapped[Decimal] = mapped_column(Pct, default=0)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class CotacaoCorretor(Base):
    __tablename__ = "cotacao_corretores"
    __table_args__ = (UniqueConstraint("cotacao_id", "corretor_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cotacao_id: Mapped[int] = mapped_column(ForeignKey("cotacoes.id"))
    corretor_id: Mapped[int] = mapped_column(ForeignKey("corretores.id"), index=True)
    comissao_pct: Mapped[Decimal] = mapped_column(Pct, default=0)

    cotacao: Mapped[Cotacao] = relationship(back_populates="corretores")
    corretor: Mapped[Corretor] = relationship()


class Apolice(Base):
    """Apólice emitida a partir de uma cotação aceita. Origem das parcelas e do contas a pagar."""

    __tablename__ = "apolices"
    __table_args__ = (UniqueConstraint("seguradora", "numero"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cotacao_id: Mapped[int] = mapped_column(ForeignKey("cotacoes.id"), index=True)
    seguradora: Mapped[Seguradora] = mapped_column(_enum(Seguradora), ForeignKey(FK_SEGURADORA))
    numero: Mapped[str] = mapped_column(String(60))
    premio_total: Mapped[Decimal] = mapped_column(Money)
    premio_liquido: Mapped[Decimal | None] = mapped_column(Money)  # base de TODAS as comissões
    parcelas_qtd: Mapped[int] = mapped_column(Integer)  # 1 = à vista
    inicio_vigencia: Mapped[date | None] = mapped_column(Date, index=True)
    fim_vigencia: Mapped[date | None] = mapped_column(Date, index=True)
    # Preenchido quando esta apólice é RENOVAÇÃO de outra (vazio = seguro novo)
    renovacao_de_id: Mapped[int | None] = mapped_column(ForeignKey("apolices.id"), index=True)
    comissao_seguradora_pct: Mapped[Decimal | None] = mapped_column(Pct)  # o que a Peaga recebia na data do registro
    comissao_quitada_em: Mapped[date | None] = mapped_column(Date)  # seguradora antecipou toda a comissão
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    cotacao: Mapped[Cotacao] = relationship(back_populates="apolices")
    itens: Mapped[list["Parcela"]] = relationship(
        back_populates="apolice", cascade="all, delete-orphan", order_by="Parcela.numero")
    renovacao_de: Mapped["Apolice | None"] = relationship(remote_side="Apolice.id")
    nao_renovacao: Mapped["ApoliceNaoRenovacao | None"] = relationship(
        back_populates="apolice", uselist=False, cascade="all, delete-orphan")


class ApoliceNaoRenovacao(Base):
    """Declaração do usuário de que a apólice vencida não será renovada e de que o cliente está ciente."""

    __tablename__ = "apolice_nao_renovacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    apolice_id: Mapped[int] = mapped_column(ForeignKey("apolices.id"), unique=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    usuario_email: Mapped[str] = mapped_column(String(200))  # cópia: prova de quem declarou
    frase: Mapped[str] = mapped_column(String(500))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    apolice: Mapped["Apolice"] = relationship(back_populates="nao_renovacao")


class Parcela(Base):
    """Parcela do prêmio paga pelo cliente à seguradora."""

    __tablename__ = "parcelas"

    id: Mapped[int] = mapped_column(primary_key=True)
    apolice_id: Mapped[int] = mapped_column(ForeignKey("apolices.id"), index=True)
    numero: Mapped[int] = mapped_column(Integer)
    vencimento: Mapped[date] = mapped_column(Date)
    valor: Mapped[Decimal] = mapped_column(Money)
    paga_em: Mapped[date | None] = mapped_column(Date)
    origem_pagamento: Mapped[str | None] = mapped_column(String(20))  # MANUAL | IMPORTACAO | API
    # Comissão que a Peaga recebe da seguradora por esta parcela e quando entrou
    comissao_seguradora: Mapped[Decimal] = mapped_column(Money, default=0, server_default="0")
    comissao_recebida_em: Mapped[date | None] = mapped_column(Date, index=True)

    apolice: Mapped[Apolice] = relationship(back_populates="itens")
    comissoes: Mapped[list["ComissaoPagar"]] = relationship(
        back_populates="parcela", cascade="all, delete-orphan", order_by="ComissaoPagar.id")


class ComissaoPagar(Base):
    """Contas a pagar: comissão devida a uma administradora ou corretor por uma parcela."""

    __tablename__ = "comissoes_pagar"
    # Exatamente um beneficiário, coerente com o tipo
    __table_args__ = (CheckConstraint(
        "(tipo_beneficiario = 'ADMINISTRADORA' AND administradora_id IS NOT NULL AND corretor_id IS NULL) OR "
        "(tipo_beneficiario = 'CORRETOR' AND corretor_id IS NOT NULL AND administradora_id IS NULL)",
        name="ck_comissoes_pagar_beneficiario"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    parcela_id: Mapped[int] = mapped_column(ForeignKey("parcelas.id"), index=True)
    tipo_beneficiario: Mapped[str] = mapped_column(String(20))  # ADMINISTRADORA | CORRETOR
    administradora_id: Mapped[int | None] = mapped_column(ForeignKey("administradoras.id"), index=True)
    corretor_id: Mapped[int | None] = mapped_column(ForeignKey("corretores.id"), index=True)
    beneficiario_nome: Mapped[str] = mapped_column(String(200))  # cópia do nome na data do registro
    percentual: Mapped[Decimal] = mapped_column(Pct)
    valor: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(12), default="PREVISTA", index=True)  # PREVISTA | LIBERADA | PAGA
    pago_em: Mapped[date | None] = mapped_column(Date, index=True)

    parcela: Mapped[Parcela] = relationship(back_populates="comissoes")


class Sinistro(Base):
    """Sinistro avisado numa apólice (falta de pagamento, danos etc.). Ver routers/sinistros.py."""

    __tablename__ = "sinistros"

    id: Mapped[int] = mapped_column(primary_key=True)
    apolice_id: Mapped[int] = mapped_column(ForeignKey("apolices.id"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(20))          # ALUGUEL | DANOS | MULTA | PINTURA | OUTRO
    data_ocorrencia: Mapped[date] = mapped_column(Date)
    valor_reclamado: Mapped[Decimal | None] = mapped_column(Money)
    descricao: Mapped[str] = mapped_column(Text)            # texto livre: pode conter dado pessoal
    situacao: Mapped[str] = mapped_column(String(20), default="ABERTO", index=True)
    numero_seguradora: Mapped[str | None] = mapped_column(String(60))  # nº do sinistro na seguradora
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    apolice: Mapped[Apolice] = relationship()


# =============== E-mail: fila de envio, links de acesso e limitador ===============

class EmailFila(Base):
    """Fila de e-mails (outbox): as rotas gravam aqui e o worker envia. Ver services/email.py."""

    __tablename__ = "email_fila"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Destinatário, quando é um usuário do portal; se ele for excluído, a mensagem fica para auditoria
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"), index=True)
    para: Mapped[str] = mapped_column(String(200))
    assunto: Mapped[str] = mapped_column(String(200))
    html: Mapped[str] = mapped_column(Text)
    sensivel: Mapped[bool] = mapped_column(Boolean, default=False)  # traz link de acesso: corpo apagado após o envio
    tentativas: Mapped[int] = mapped_column(Integer, default=0)
    enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    erro: Mapped[str | None] = mapped_column(String(500))
    proxima_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class ResetSenha(Base):
    """Link de acesso enviado por e-mail (redefinição de senha ou boas-vindas). Só o hash do token fica aqui."""

    __tablename__ = "reset_senha"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)  # SHA-256 do token
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(20), default="RESET")  # RESET | BOAS_VINDAS | REVERTER
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    usado: Mapped[bool] = mapped_column(Boolean, default=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    # Só no tipo REVERTER ("Não fui eu"): hash bcrypt da senha ANTERIOR (para restaurá-la), a marca da
    # senha nova (a reversão só restaura se a senha ainda for aquela) e de onde veio a troca.
    # Apagados assim que o link é usado ou vence.
    senha_anterior_hash: Mapped[str | None] = mapped_column(String(200))
    senha_nova_marca: Mapped[str | None] = mapped_column(String(16))
    troca_ip: Mapped[str | None] = mapped_column(String(45))
    troca_navegador: Mapped[str | None] = mapped_column(String(300))
    troca_meio: Mapped[str | None] = mapped_column(String(60))  # "Esqueci minha senha", "cadastro de usuários"...


class Limite(Base):
    """Contador do limitador de requisições (janela fixa por chave). Ver services/limites.py.

    Tabela técnica sem FK de propósito: a chave é um texto livre (IP ou e-mail informado na tela,
    que pode nem ser de um usuário cadastrado). Exceção registrada em tests/test_modelo_dados.py.
    """

    __tablename__ = "limites"

    chave: Mapped[str] = mapped_column(String(200), primary_key=True)
    contagem: Mapped[int] = mapped_column(Integer)
    janela_fim: Mapped[datetime] = mapped_column(DateTime(timezone=True))
