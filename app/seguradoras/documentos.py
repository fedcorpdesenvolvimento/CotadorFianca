"""Leitura dos documentos (PDF) devolvidos pelas seguradoras: alguns vêm como arquivo, outros em Base64 dentro
de um JSON (a Too devolve assim; a Pottencial devolve o PDF direto)."""

from __future__ import annotations

import base64
import binascii
import json
from typing import Any

ASSINATURA_PDF = b"%PDF"


def _base64_pdf(obj: Any) -> bytes | None:
    if isinstance(obj, str) and len(obj) > 200:
        texto = obj.split(",", 1)[1] if obj.startswith("data:") else obj  # "data:application/pdf;base64,..."
        try:
            dados = base64.b64decode(texto, validate=False)
        except (binascii.Error, ValueError):
            return None
        return dados if dados.startswith(ASSINATURA_PDF) else None
    if isinstance(obj, dict):
        obj = list(obj.values())
    if isinstance(obj, list):
        for item in obj:
            achado = _base64_pdf(item)
            if achado:
                return achado
    return None


def extrair_pdf(conteudo: bytes | str | dict | list | None) -> bytes:
    """PDF a partir da resposta da seguradora (binário, JSON com Base64 ou JSON já lido). Erro se não houver."""
    if isinstance(conteudo, bytes):
        if conteudo.startswith(ASSINATURA_PDF):
            return conteudo
        try:
            conteudo = json.loads(conteudo.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ValueError("A seguradora devolveu um arquivo que não é PDF.") from None
    elif isinstance(conteudo, str):
        try:
            conteudo = json.loads(conteudo)
        except ValueError:
            pass
    pdf = _base64_pdf(conteudo)
    if not pdf:
        raise ValueError("A seguradora não devolveu o documento (resposta sem PDF).")
    return pdf
