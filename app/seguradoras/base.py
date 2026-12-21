"""Contrato comum a todas as seguradoras.

Cada seguradora implementa um adapter que recebe `PedidoCotacao` (formato interno,
igual para todas) e devolve `RespostaCotacao`. Toda a tradução de/para o formato
da API da seguradora fica DENTRO do adapter.

Cada seguradora tem a própria pasta (too/, junto/, pottencial/, porto/, tokio/, allianz/), com o
adapter, o client HTTP e o material de referência daquele relacionamento.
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
    corretora_razao_social: str = ""
    # condições da garantia e comerciais (percentuais de 0 a 100)
    multiplo_garantia: int = 30          # garantia de cada verba = valor mensal x este múltiplo
    imovel_habitado: bool = False        # o locatário já ocupa o imóvel
    desconto_pct: Decimal = Decimal(0)   # desconto pedido no prêmio (exclui o agravo)
    agravo_pct: Decimal = Decimal(0)     # agravo comercial pedido no prêmio (exclui o desconto)
    comissao_pct: Decimal = Decimal(0)   # comissão da corretora NESTA seguradora (cadastro comercial)
    # Campos próprios de cada seguradora informados na tela: {"POTTENCIAL": {...}}
    parametros_seguradoras: dict = field(default_factory=dict)

    def parametros(self, seguradora: Seguradora) -> dict:
        """Campos próprios da seguradora (mesmas chaves dos Extras da conexão). Os "ajustes" gerais da
        seguradora (múltiplo, desconto, coberturas...) já entram nos campos do pedido e ficam de fora."""
        p = dict((self.parametros_seguradoras or {}).get(seguradora.value) or {})
        p.pop("ajustes", None)
        return p

    @property
    def encargos_mensais(self) -> Decimal:
        return (self.valor_aluguel + self.valor_condominio + self.valor_iptu + self.valor_agua
                + self.valor_energia + self.valor_gas)


@dataclass
class Cobertura:
    nome: str
    lmi: Decimal | None
    incluida: bool = True
    # Franquia como a seguradora informa (ex.: "10% dos prejuízos, mínimo R$ 500,00" ou "Sem franquia").
    # None = a seguradora não informou pela integração. Vai para a página de franquias do PDF da cotação.
    franquia: str | None = None

    def to_dict(self) -> dict:
        d = {"nome": self.nome, "lmi": str(self.lmi) if self.lmi is not None else None,
             "incluida": self.incluida}
        if self.franquia:
            d["franquia"] = self.franquia
        return d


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


@dataclass
class DocumentoSeguradora:
    """Arquivo devolvido pela seguradora (proposta, minuta, PDF da cotação), já pronto para gravar em Documento."""
    nome_arquivo: str
    conteudo: bytes
    descricao: str
    mime: str = "application/pdf"


class SeguradoraAdapter(ABC):
    seguradora: Seguradora
    # Rótulo do botão de download do documento da seguradora no card; None = a integração não oferece.
    documento_rotulo: str | None = None
    # True = com client_id e client_secret na conexão da corretora, a seguradora deixa de ser simulada mesmo
    # sem SEGURADORAS_REAIS (registry.adapter_da_conexao).
    real_com_credencial: bool = False
    # Faixa de comissão (%) que a seguradora aceita; None = sem limite conhecido. Validada no "Alterar e cotar".
    comissao_faixa: tuple[Decimal, Decimal] | None = None
    # True = a integração pede reanálise de uma cotação recusada (justificativa + anexos), sem cotar de novo.
    aceita_reanalise: bool = False

    @abstractmethod
    def cotar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None) -> RespostaCotacao:
        """Envia a cotação à seguradora. Não deve levantar exceção por recusa de negócio:
        recusa vira status RECUSADA. Falhas técnicas podem levantar exceção — o serviço
        converte em status ERRO."""

    def consultar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None,
                  protocolo: str | None) -> RespostaCotacao:
        """Consulta periódica de uma cotação que ficou pendente. `protocolo` é o que a seguradora
        devolveu na primeira chamada. Padrão: cotar de novo; quem tem operação de consulta sobrescreve
        (para não criar outra cotação na seguradora)."""
        return self.cotar(pedido, credencial)

    def documento_proposta(self, pedido: PedidoCotacao, credencial: CredencialConexao | None,
                           protocolo: str | None, resposta_bruta: dict | None) -> DocumentoSeguradora:
        """Baixa da seguradora o documento da proposta (ou, antes dela, o da cotação), na hora do clique."""
        raise NotImplementedError(f"{self.seguradora.rotulo} não oferece download de documento pela API.")

    def reanalisar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None, protocolo: str | None,
                   justificativa: str, anexos: list[tuple[str, bytes]]) -> RespostaCotacao:
        """Pede à seguradora a reanálise da cotação recusada `protocolo`, com a justificativa e os anexos
        (nome, conteúdo) já conferidos pelo portal. A resposta segue o formato da cotação."""
        raise NotImplementedError(f"{self.seguradora.rotulo} não oferece reanálise pela API.")


class AdapterPendente(SeguradoraAdapter):
    """Seguradora cuja integração real ainda não existe: responde com um erro claro."""

    def cotar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None) -> RespostaCotacao:
        raise NotImplementedError(
            f"Integração real com {self.seguradora.rotulo} ainda não implementada "
            "(aguardando documentação da API)."
        )
