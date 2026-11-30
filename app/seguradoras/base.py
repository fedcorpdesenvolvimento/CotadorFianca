"""Contrato comum a todas as seguradoras.

Cada seguradora implementa um adapter que recebe `PedidoCotacao` (formato interno,
igual para todas) e devolve `RespostaCotacao`. Toda a tradução de/para o formato
da API da seguradora fica DENTRO do adapter.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from ..enums import Seguradora, StatusResultado


@dataclass(frozen=True)
class CredencialConexao:
    """Credencial já descriptografada, só em memória durante a chamada."""
    seguradora: Seguradora
    ambiente: str
    base_url: str | None
    client_id: str | None
    client_secret: str | None
    codigo_corretor: str | None
    extras: dict = field(default_factory=dict)
    # Parâmetros do ambiente (cadastro de seguradoras); None = padrão do adapter
    token_path: str | None = None
    timeout_segundos: int | None = None
    token_skew_segundos: int | None = None


@dataclass(frozen=True)
class PedidoCotacao:
    cotacao_id: int
    # pretendente
    nome: str
    cpf: str  # CPF (11 dígitos) ou CNPJ (14) — pretendente pode ser PF ou PJ
    telefone: str
    email: str
    # imóvel
    finalidade: str
    cep: str
    logradouro: str
    numero: str
    complemento: str | None
    bairro: str
    cidade: str
    uf: str
    # contrato
    vigencia_meses: int
    inicio_vigencia: date
    indice_reajuste: str
    # valores mensais
    valor_aluguel: Decimal
    valor_condominio: Decimal
    valor_iptu: Decimal
    valor_agua: Decimal
    valor_energia: Decimal
    valor_gas: Decimal
    # opcionais
    cob_danos_imovel: bool
    cob_multa_contratual: bool
    cob_pintura_interna: bool
    # corretora / administradora
    corretora_cnpj: str
    administradora_cnpj: str

    @property
    def encargos_mensais(self) -> Decimal:
        return (self.valor_aluguel + self.valor_condominio + self.valor_iptu + self.valor_agua
                + self.valor_energia + self.valor_gas)


@dataclass
class Cobertura:
    nome: str
    lmi: Decimal | None
    incluida: bool = True

    def to_dict(self) -> dict:
        return {"nome": self.nome, "lmi": str(self.lmi) if self.lmi is not None else None,
                "incluida": self.incluida}


@dataclass
class RespostaCotacao:
    seguradora: Seguradora
    status: StatusResultado
    premio_mensal: Decimal | None = None
    premio_total: Decimal | None = None
    parcelas_max: int | None = None
    lmi_total: Decimal | None = None
    coberturas: list[Cobertura] = field(default_factory=list)
    protocolo: str | None = None
    validade_dias: int | None = None
    mensagem: str | None = None
    simulado: bool = False
    resposta_bruta: dict | None = None
    # True = a seguradora ainda vai decidir (ex.: tomador em análise); o portal consulta de novo sozinho
    reconsultar: bool = False


class SeguradoraAdapter(ABC):
    seguradora: Seguradora

    @abstractmethod
    def cotar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None) -> RespostaCotacao:
        """Envia a cotação à seguradora. Não deve levantar exceção por recusa de negócio:
        recusa vira status RECUSADA. Falhas técnicas podem levantar exceção — o serviço
        converte em status ERRO."""
