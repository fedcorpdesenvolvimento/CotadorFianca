"""Junto Seguros: adapter (adapter.py), OAuth + client MCP (mcp.py) e material de referência (referencia/)."""

from .adapter import *  # noqa: F401,F403
from .adapter import JuntoAdapter, importancia_segurada, ler_resultado, montar_argumentos

__all__ = ["JuntoAdapter", "importancia_segurada", "ler_resultado", "montar_argumentos"]
