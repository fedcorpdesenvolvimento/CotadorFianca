"""Simulador de seguradora para desenvolvimento/testes (SEGURADORAS_MODO=mock).

Gera valores DETERMINÍSTICOS (mesma entrada => mesma saída) a partir do CPF e da
seguradora, para que testes e demonstrações sejam reproduzíveis. Valores fictícios.
"""

from __future__ import annotations

import hashlib
from decimal import ROUND_HALF_UP, Decimal

from ..enums import Seguradora, StatusResultado
from .base import Cobertura, CredencialConexao, PedidoCotacao, RespostaCotacao, SeguradoraAdapter

# Taxa mensal sobre os encargos e multiplicador de LMI por seguradora (fictícios)
_PERFIL = {
    Seguradora.PORTO: (Decimal("0.095"), 30),
    Seguradora.TOO: (Decimal("0.088"), 30),
    Seguradora.POTTENCIAL: (Decimal("0.092"), 30),
    Seguradora.TOKIO: (Decimal("0.100"), 30),
    Seguradora.JUNTO: (Decimal("0.085"), 24),
    Seguradora.ALLIANZ: (Decimal("0.105"), 30),
}

CENT = Decimal("0.01")


def _sorteio(pedido: PedidoCotacao, seguradora: Seguradora) -> int:
    h = hashlib.sha256(f"{pedido.cpf}:{seguradora.value}".encode()).hexdigest()
    return int(h[:8], 16) % 100


class MockAdapter(SeguradoraAdapter):
    def __init__(self, seguradora: Seguradora):
        self.seguradora = seguradora

    def cotar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None) -> RespostaCotacao:
        sorteio = _sorteio(pedido, self.seguradora)
        # CPF terminado em 00 => recusa em todas (útil para testar o fluxo de recusa)
        if pedido.cpf.endswith("00") or sorteio < 15:
            return RespostaCotacao(self.seguradora, StatusResultado.RECUSADA, simulado=True,
                                   mensagem="Pretendente não aprovado na análise de crédito (simulado).")
        if sorteio < 25:
            return RespostaCotacao(self.seguradora, StatusResultado.EM_ANALISE, simulado=True,
                                   protocolo=f"SIM-{self.seguradora.value}-{pedido.cotacao_id}",
                                   mensagem="Encaminhado para análise manual da seguradora (simulado).")

        taxa, mult = _PERFIL[self.seguradora]
        taxa += Decimal(sorteio % 10) / Decimal(1000)  # pequena variação por pretendente
        encargos = pedido.encargos_mensais
        premio = encargos * taxa
        coberturas = [Cobertura("Aluguel e encargos (básica)", (encargos * mult).quantize(CENT))]
        if pedido.cob_danos_imovel:
            premio += pedido.valor_aluguel * Decimal("0.010")
            coberturas.append(Cobertura("Danos ao imóvel", (pedido.valor_aluguel * 6).quantize(CENT)))
        if pedido.cob_multa_contratual:
            premio += pedido.valor_aluguel * Decimal("0.006")
            coberturas.append(Cobertura("Multa contratual", (pedido.valor_aluguel * 3).quantize(CENT)))
        if pedido.cob_pintura_interna:
            premio += pedido.valor_aluguel * Decimal("0.005")
            coberturas.append(Cobertura("Pintura interna", (pedido.valor_aluguel * 3).quantize(CENT)))

        premio = premio.quantize(CENT, rounding=ROUND_HALF_UP)
        total = (premio * pedido.vigencia_meses).quantize(CENT)
        return RespostaCotacao(
            seguradora=self.seguradora,
            status=StatusResultado.ACEITA,
            premio_mensal=premio,
            premio_total=total,
            parcelas_max=min(12, pedido.vigencia_meses),
            lmi_total=sum((c.lmi or Decimal(0)) for c in coberturas),
            coberturas=coberturas,
            protocolo=f"SIM-{self.seguradora.value}-{pedido.cotacao_id}",
            validade_dias=30,
            mensagem="Valores SIMULADOS — não representam oferta real da seguradora.",
            simulado=True,
        )
