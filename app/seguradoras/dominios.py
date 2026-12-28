"""Domínios autorizados para as URLs de integração de cada seguradora (lista FIXA, decisão de 28/12/2026).

As URLs cadastradas (ambiente da seguradora e conexão da corretora) recebem tokens e segredos; por isso só
valem endereços https nestes domínios ou em subdomínios deles. Nem um ADMIN muda a lista pela tela: seguradora
nova ou mudança de endereço exige alterar este arquivo e publicar.

Too, Pottencial e Junto: domínios das APIs em uso. Porto, Tokio e Allianz: domínio institucional, a confirmar
quando a documentação da API chegar.
"""
from __future__ import annotations

from ..protecao.urls import problema_na_url

DOMINIOS: dict[str, tuple[str, ...]] = {
    "TOO": ("tooseguros.com.br",),
    "POTTENCIAL": ("pottencial.com.br",),
    "JUNTO": ("juntoseguros.com",),
    "PORTO": ("portoseguro.com.br",),
    "TOKIO": ("tokiomarine.com.br",),
    "ALLIANZ": ("allianz.com.br",),
}


def _codigo(seguradora) -> str:
    return str(getattr(seguradora, "value", seguradora))


def dominios_de(seguradora) -> tuple[str, ...]:
    return DOMINIOS.get(_codigo(seguradora), ())


def problema_na_url_da_seguradora(seguradora, url: str | None) -> str | None:
    """Motivo da recusa da URL para a seguradora, ou None quando ela pode ser usada."""
    return problema_na_url(url, dominios_de(seguradora))
