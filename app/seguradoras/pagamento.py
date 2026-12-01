"""Formas de pagamento e parcelamento oferecidos na contratação, por seguradora.

Regra provisória, definida pela Fedcorp em 01/12/2026, enquanto as APIs não informam as condições reais:
cartão de crédito, débito em conta corrente e boleto, cada um à vista ou em até 12 vezes. A seguradora que
tiver condições próprias guarda a tabela dela na pasta dela (ex.: `porto/pagamento.py`) e é registrada em
`POR_SEGURADORA`. Os valores são estimativas: as condições finais saem na emissão.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from ..enums import Seguradora

CENT = Decimal("0.01")

# Códigos internos das formas (os mesmos gravados em `contratacoes.forma_pagamento`)
CARTAO, DEBITO, BOLETO, FATURA = "CARTAO_CREDITO", "DEBITO_AUTOMATICO", "BOLETO", "FATURA"


@dataclass(frozen=True)
class Faixa:
    """Intervalo de parcelas com a mesma condição."""
    de: int
    ate: int
    desconto_pct: Decimal = Decimal(0)  # desconto sobre o prêmio total
    nota: str = "sem juros"


@dataclass(frozen=True)
class FormaPagamento:
    codigo: str
    rotulo: str
    faixas: tuple[Faixa, ...]
    observacao: str = ""


@dataclass(frozen=True)
class OpcaoPagamento:
    forma: str
    parcelas: int
    valor_parcela: Decimal
    total: Decimal
    desconto_pct: Decimal
    nota: str

    @property
    def chave(self) -> str:
        return f"{self.forma}:{self.parcelas}"


ATE_12 = (Faixa(1, 12),)

PADRAO: tuple[FormaPagamento, ...] = (
    FormaPagamento(CARTAO, "Cartão de crédito", ATE_12),
    FormaPagamento(DEBITO, "Débito em conta corrente", ATE_12),
    FormaPagamento(BOLETO, "Boleto", ATE_12),
)


def formas_da_seguradora(seguradora: Seguradora) -> tuple[FormaPagamento, ...]:
    from .porto.pagamento import FORMAS as porto  # import tardio: as pastas importam este módulo

    return {Seguradora.PORTO: porto}.get(seguradora, PADRAO)


def opcoes(seguradora: Seguradora, premio_total: Decimal | None,
           vigencia_meses: int) -> list[tuple[FormaPagamento, list[OpcaoPagamento]]]:
    """Opções de cada forma, com o valor estimado da parcela. Nunca mais parcelas que meses de vigência."""
    total = premio_total or Decimal(0)
    resultado = []
    for forma in formas_da_seguradora(seguradora):
        lista = []
        for faixa in forma.faixas:
            for n in range(faixa.de, min(faixa.ate, max(vigencia_meses, 1)) + 1):
                com_desconto = (total * (100 - faixa.desconto_pct) / 100).quantize(CENT, rounding=ROUND_HALF_UP)
                lista.append(OpcaoPagamento(forma.codigo, n, (com_desconto / n).quantize(CENT, rounding=ROUND_HALF_UP),
                                            com_desconto, faixa.desconto_pct, faixa.nota))
        if lista:
            resultado.append((forma, lista))
    return resultado


def localizar(seguradora: Seguradora, premio_total: Decimal | None, vigencia_meses: int,
              chave: str) -> OpcaoPagamento | None:
    """A opção escolhida no formulário ("FORMA:parcelas"), se ela existir para esta seguradora."""
    for _, lista in opcoes(seguradora, premio_total, vigencia_meses):
        for opcao in lista:
            if opcao.chave == chave:
                return opcao
    return None
