from .base import CredencialConexao, DocumentoSeguradora, PedidoCotacao, RespostaCotacao, SeguradoraAdapter
from .registry import get_adapter

__all__ = ["DocumentoSeguradora", "CredencialConexao", "PedidoCotacao", "RespostaCotacao", "SeguradoraAdapter", "get_adapter"]
