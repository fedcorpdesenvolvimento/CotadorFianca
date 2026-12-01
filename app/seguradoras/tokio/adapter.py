"""Tokio Marine: integração real ainda não implementada (aguardando a documentação da API de fiança)."""

from __future__ import annotations

from ...enums import Seguradora
from ..base import AdapterPendente


class TokioAdapter(AdapterPendente):
    seguradora = Seguradora.TOKIO
