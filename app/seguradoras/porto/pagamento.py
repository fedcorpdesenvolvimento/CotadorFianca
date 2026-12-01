"""Porto Seguro: formas de pagamento da fiança (tabela informada pela Fedcorp em 01/12/2026).

| Forma | Condições |
| --- | --- |
| Débito em conta corrente | À vista ou em até 12x sem juros |
| Boleto | À vista ou em até 4x sem juros com 10% de desconto, ou de 5x a 12x sem juros |
| Cartão de crédito Porto Seguro | Até 10x sem juros com 10% de desconto, ou de 11x a 60x sem juros, sem ocupar o limite |
| Fatura mensal (só imobiliárias cadastradas) | Até 59x sem juros e sem entrada, ou até 4x com 10% de desconto, ou de 5x a 60x sem juros com entrada |

Na fatura mensal as faixas da tabela se sobrepõem; aqui ficou: 1 a 4x com 10% de desconto, 5 a 59x sem
entrada e 60x com entrada. Confirmar com a Porto quando a API estiver disponível.
"""

from __future__ import annotations

from decimal import Decimal

from ..pagamento import BOLETO, CARTAO, DEBITO, FATURA, Faixa, FormaPagamento

DEZ = Decimal(10)

FORMAS: tuple[FormaPagamento, ...] = (
    FormaPagamento(CARTAO, "Cartão de crédito Porto Seguro",
                   (Faixa(1, 10, DEZ, "sem juros, com 10% de desconto"), Faixa(11, 60)),
                   "Não ocupa o limite do cartão."),
    FormaPagamento(DEBITO, "Débito em conta corrente", (Faixa(1, 12),)),
    FormaPagamento(BOLETO, "Boleto", (Faixa(1, 4, DEZ, "sem juros, com 10% de desconto"), Faixa(5, 12))),
    FormaPagamento(FATURA, "Fatura mensal",
                   (Faixa(1, 4, DEZ, "com 10% de desconto"), Faixa(5, 59, nota="sem juros e sem entrada"),
                    Faixa(60, 60, nota="sem juros, com entrada")),
                   "Só para imobiliárias cadastradas na Porto Seguro."),
)
