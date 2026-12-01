"""Escolhe o adapter de cada seguradora conforme SEGURADORAS_MODO."""

from __future__ import annotations

from ..config import get_settings
from ..enums import Seguradora
from .base import SeguradoraAdapter
from .mock import MockAdapter
from .allianz import AllianzAdapter
from .junto import JuntoAdapter
from .porto import PortoAdapter
from .pottencial import PottencialAdapter
from .tokio import TokioAdapter
from .too import TooAdapter

ADAPTERS_REAIS: dict[Seguradora, type[SeguradoraAdapter]] = {
    Seguradora.PORTO: PortoAdapter,
    Seguradora.TOO: TooAdapter,
    Seguradora.POTTENCIAL: PottencialAdapter,
    Seguradora.TOKIO: TokioAdapter,
    Seguradora.JUNTO: JuntoAdapter,
    Seguradora.ALLIANZ: AllianzAdapter,
}


def get_adapter(seguradora: Seguradora) -> SeguradoraAdapter:
    cfg = get_settings()
    # SEGURADORAS_REAIS permite testar uma integração real mantendo as demais simuladas.
    if cfg.seguradoras_modo == "real" or seguradora.value in cfg.seguradoras_reais:
        return ADAPTERS_REAIS[seguradora]()
    return MockAdapter(seguradora)
