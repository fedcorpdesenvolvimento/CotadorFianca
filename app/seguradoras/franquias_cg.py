"""Franquia e participação obrigatória do segurado (POS) segundo as condições gerais (CG) de cada seguradora.

Camada ESTÁTICA: o que a CG registrada na SUSEP diz sobre cada cobertura. O número definitivo (percentual,
mínimo) fica na proposta e na apólice; quando a cotação da seguradora traz a franquia (`Cobertura.franquia`),
ela tem preferência sobre o que está aqui. Fonte e pendências: `docs/reports/Franquias do seguro fiança.md`
(CGs lidas em 21/12/2026). Mudou a versão da CG: atualizar este arquivo e o relatório.

Nunca lançar como franquia o teto da multa moratória (10% do aluguel, 2% do condomínio) nem os sublimites
de limpeza: eles vão nos avisos, não na coluna de franquia.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from ..enums import Seguradora

DATA_REFERENCIA = "21/12/2026"

BASICA, DANOS, MULTA, PINTURA_INTERNA, PINTURA_EXTERNA = "basica", "danos", "multa", "pintura_interna", "pintura_externa"

SEM_POS = "Sem participação nas condições gerais"
CONFORME_APOLICE = "Conforme apólice"


@dataclass(frozen=True)
class ReferenciaCG:
    processo: str | None          # processo SUSEP do produto (None = não consta no documento lido)
    versao: str                   # versão ou data da CG lida
    coberturas: dict[str, str]    # tipo de cobertura -> regra de franquia/POS
    aviso: str                    # prazo de aviso do sinistro e a consequência
    observacoes: tuple[str, ...] = field(default=())


REFERENCIAS: dict[Seguradora, ReferenciaCG] = {
    Seguradora.PORTO: ReferenciaCG(
        processo="15414.602624/2020-23", versao="AGO/26",
        coberturas={
            BASICA: SEM_POS,
            DANOS: "20% da indenização, mínimo de R$ 200,00 ou R$ 300,00 (conforme apólice)",
            PINTURA_INTERNA: "Sem participação ou 20% dos prejuízos, mínimo de R$ 300,00 (conforme apólice)",
            PINTURA_EXTERNA: "Sem participação ou 20% dos prejuízos, mínimo de R$ 300,00 (conforme apólice)",
            MULTA: SEM_POS,
        },
        aviso="avisar o sinistro logo após o vencimento do 2º aluguel não pago.",
        observacoes=(
            "há duas versões das condições gerais em vigor: uma com mínimo de R$ 300,00 e participação também "
            "nas pinturas (deduzida separadamente em cada uma), outra com mínimo de R$ 200,00 e sem participação "
            "nas pinturas. Vale a que constar na apólice.",
        ),
    ),
    Seguradora.TOKIO: ReferenciaCG(
        processo="15414.626840/2019-21", versao="junho/2026",
        coberturas={
            BASICA: CONFORME_APOLICE,
            DANOS: "Participação prevista; percentual conforme apólice",
            PINTURA_INTERNA: CONFORME_APOLICE,
            PINTURA_EXTERNA: CONFORME_APOLICE,
            MULTA: CONFORME_APOLICE,
        },
        aviso="se o aviso ou os documentos do sinistro chegarem depois do vencimento do 3º aluguel ou encargo, o "
              "período indenizado começa na data do aviso e o prejuízo anterior fica por conta do locador, a "
              "título de participação obrigatória.",
    ),
    Seguradora.POTTENCIAL: ReferenciaCG(
        processo=None, versao="Versão 1",  # arquivo CGFiancaLocaticia14; o PDF não traz o processo
        coberturas={
            BASICA: SEM_POS,
            DANOS: "Percentual definido na apólice",
            PINTURA_INTERNA: SEM_POS,
            PINTURA_EXTERNA: SEM_POS,
            MULTA: SEM_POS,
        },
        aviso="avisar o sinistro no vencimento do 2º aluguel não pago.",
    ),
    Seguradora.TOO: ReferenciaCG(
        processo="15414.601304/2020-56", versao="dezembro/2025",
        coberturas={tipo: CONFORME_APOLICE for tipo in (BASICA, DANOS, PINTURA_INTERNA, PINTURA_EXTERNA, MULTA)},
        aviso="avisar o sinistro na 2ª inadimplência.",
    ),
}


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.casefold()) if unicodedata.category(c) != "Mn")


def tipo_cobertura(nome: str) -> str:
    """Tipo da cobertura pelo nome que a seguradora devolve (o que não for dano, pintura ou multa é a básica)."""
    n = _sem_acento(nome or "")
    if "pintura" in n:
        return PINTURA_EXTERNA if "extern" in n else PINTURA_INTERNA
    if "dano" in n:
        return DANOS
    if "multa" in n:
        return MULTA
    return BASICA


def franquia_cg(seguradora: Seguradora, nome_cobertura: str) -> str | None:
    """Regra de franquia/POS da cobertura nas condições gerais; None se a CG da seguradora não foi lida."""
    ref = REFERENCIAS.get(seguradora)
    return ref.coberturas.get(tipo_cobertura(nome_cobertura)) if ref else None
