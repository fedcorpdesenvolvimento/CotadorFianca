"""Seguradoras cuja integração real ainda não foi implementada.

Cada classe é o ponto de partida do adapter real. Ao receber a documentação da
seguradora, crie um módulo próprio (ex.: porto.py) seguindo o padrão de too.py
e troque o registro em registry.py.
"""

from __future__ import annotations

from ..enums import Seguradora
from .base import CredencialConexao, PedidoCotacao, RespostaCotacao, SeguradoraAdapter


class _Pendente(SeguradoraAdapter):
    def cotar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None) -> RespostaCotacao:
        raise NotImplementedError(
            f"Integração real com {self.seguradora.rotulo} ainda não implementada "
            "(aguardando documentação da API)."
        )


class PortoAdapter(_Pendente):
    seguradora = Seguradora.PORTO


class PottencialAdapter(_Pendente):
    seguradora = Seguradora.POTTENCIAL


class TokioAdapter(_Pendente):
    seguradora = Seguradora.TOKIO


class AllianzAdapter(_Pendente):
    seguradora = Seguradora.ALLIANZ
