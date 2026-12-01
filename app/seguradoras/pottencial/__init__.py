"""Pottencial: adapter (adapter.py), client HTTP (cliente.py) e material de referência (referencia/)."""

from .adapter import PottencialAdapter, interpretar, montar_payload
from .cliente import PottencialClient, PottencialConfig, PottencialErro

__all__ = ["PottencialAdapter", "PottencialClient", "PottencialConfig", "PottencialErro", "interpretar",
           "montar_payload"]
