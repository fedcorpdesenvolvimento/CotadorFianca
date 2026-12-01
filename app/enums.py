"""Listas fixas do domínio."""

from __future__ import annotations

import enum


class Perfil(str, enum.Enum):
    ADMIN = "ADMIN"        # todas as funções, inclusive credenciais das seguradoras
    FEDCORP = "FEDCORP"    # cota para qualquer administradora/corretora; sem Financeiro e Administrativo
    CLIENTE = "CLIENTE"    # cota apenas para a própria administradora
    FINANCEIRO = "FINANCEIRO"  # só a área Financeiro e os relatórios

    @property
    def rotulo(self) -> str:
        return {"ADMIN": "Administrador", "FEDCORP": "Usuário Fedcorp", "CLIENTE": "Cliente (administradora)",
                "FINANCEIRO": "Financeiro"}[self.value]


# Quem acessa cada área do sistema (o menu e as rotas usam estas mesmas listas).
PERFIS_OPERACAO = frozenset({Perfil.ADMIN, Perfil.FEDCORP, Perfil.CLIENTE})      # fiança locatícia e sinistros
PERFIS_CADASTROS = frozenset({Perfil.ADMIN, Perfil.FEDCORP})                     # cadastros (alterar: só ADMIN)
PERFIS_FINANCEIRO = frozenset({Perfil.ADMIN, Perfil.FINANCEIRO})                 # contas a pagar, apólices, comissões
PERFIS_RELATORIOS = frozenset({Perfil.ADMIN, Perfil.FEDCORP, Perfil.FINANCEIRO})
PERFIS_GESTAO_USUARIOS = frozenset({Perfil.ADMIN, Perfil.CLIENTE})               # CLIENTE: só os da sua administradora


class Seguradora(str, enum.Enum):
    PORTO = "PORTO"
    TOO = "TOO"
    POTTENCIAL = "POTTENCIAL"
    TOKIO = "TOKIO"
    JUNTO = "JUNTO"
    ALLIANZ = "ALLIANZ"

    @property
    def rotulo(self) -> str:
        return {
            "PORTO": "Porto Seguro",
            "TOO": "Too Seguros",
            "POTTENCIAL": "Pottencial",
            "TOKIO": "Tokio Marine",
            "JUNTO": "Junto Seguros",
            "ALLIANZ": "Allianz",
        }[self.value]


# Seguradoras que só aceitam pretendente pessoa jurídica (CNPJ). Com CPF elas não são consultadas.
SEGURADORAS_SOMENTE_PJ: frozenset[Seguradora] = frozenset({Seguradora.JUNTO})


class Ambiente(str, enum.Enum):
    HOMOLOGACAO = "HOMOLOGACAO"
    PRODUCAO = "PRODUCAO"

    @property
    def rotulo(self) -> str:
        return {"HOMOLOGACAO": "Homologação", "PRODUCAO": "Produção"}[self.value]


class IndiceReajuste(str, enum.Enum):
    IGPM = "IGP-M"
    IGPDI = "IGP-DI"
    IPC = "IPC"
    IPCA = "IPCA"
    INPC = "INPC"
    ICV = "ICV"
    SALMIN = "SALMIN"
    TJSP = "TJSP"
    IVAR = "IVAR"
    INCC = "INCC"
    IPCFGV = "IPC-FGV"


class FinalidadeImovel(str, enum.Enum):
    RESIDENCIAL = "RESIDENCIAL"
    COMERCIAL = "COMERCIAL"


class StatusCotacao(str, enum.Enum):
    PROCESSANDO = "PROCESSANDO"
    CONCLUIDA = "CONCLUIDA"      # todas as seguradoras responderam
    PARCIAL = "PARCIAL"          # ao menos uma falhou
    ERRO = "ERRO"


class StatusResultado(str, enum.Enum):
    ACEITA = "ACEITA"
    RECUSADA = "RECUSADA"
    EM_ANALISE = "EM_ANALISE"    # seguradora pediu análise manual
    ERRO = "ERRO"                # falha técnica (rede, credencial, endpoint)


class TipoDocumento(str, enum.Enum):
    COTACAO_PDF = "COTACAO_PDF"
    PROPOSTA = "PROPOSTA"
    APOLICE = "APOLICE"
    OUTRO = "OUTRO"


# Componentes da locação, na ordem em que aparecem no formulário e no PDF.
COMPONENTES_LOCACAO: list[tuple[str, str]] = [
    ("valor_aluguel", "Aluguel"),
    ("valor_condominio", "Condomínio"),
    ("valor_iptu", "IPTU"),
    ("valor_agua", "Água"),
    ("valor_energia", "Energia"),
    ("valor_gas", "Gás canalizado"),
]

COBERTURAS_OPCIONAIS: list[tuple[str, str]] = [
    ("cob_danos_imovel", "Danos ao imóvel"),
    ("cob_multa_contratual", "Multa contratual (rescisória)"),
    ("cob_pintura_interna", "Pintura interna"),
]

# Formas de pagamento oferecidas na contratação (código interno, rótulo). Cada adapter traduz para a seguradora.
# Quais formas e parcelas cada seguradora oferece fica em seguradoras/pagamento.py.
FORMAS_PAGAMENTO: tuple[tuple[str, str], ...] = (
    ("CARTAO_CREDITO", "Cartão de crédito"),
    ("DEBITO_AUTOMATICO", "Débito em conta corrente"),
    ("BOLETO", "Boleto"),
    ("FATURA", "Fatura mensal"),
)

ESTADOS_CIVIS: tuple[str, ...] = ("Solteiro(a)", "Casado(a)", "União estável", "Divorciado(a)", "Viúvo(a)")

# Múltiplos do valor mensal que formam a garantia (LMI) de cada verba; o padrão é 30.
MULTIPLOS_GARANTIA: tuple[int, ...] = (12, 15, 18, 24, 30, 45)
MULTIPLO_GARANTIA_PADRAO = 30

UFS = ["AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB",
       "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"]
