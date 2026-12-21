"""Condições próprias de UMA seguradora dentro de uma cotação.

Na tela do resultado, cada seguradora tem o botão "Alterar e cotar de novo": o usuário muda as condições só
para ela (múltiplo da garantia, desconto ou agravo, coberturas opcionais, imóvel ocupado) e só ela é cotada
de novo. Os dados do pretendente, do imóvel, do contrato e os valores da locação continuam os da cotação.

O que muda fica em `Cotacao.parametros_seguradoras[<SEGURADORA>]["ajustes"]`, só com o que difere da
cotação; em branco (sem ajustes) vale o que foi pedido na cotação.

A comissão (`comissao_pct`) também pode ser ajustada por seguradora, porque cada uma aceita uma faixa própria
(ex.: Too de 10% a 40%). É informação comercial: só os perfis com Financeiro a veem e informam; em branco vale a
comissão cadastrada em Financeiro > Comissões e descontos. Na Pottencial a comissão continua no bloco dela.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from ..enums import COBERTURAS_OPCIONAIS, MULTIPLOS_GARANTIA, Seguradora
from ..models import Cotacao
from ..seguradoras.base import PedidoCotacao
from ..validators import fmt_pct, parse_pct

CHAVE = "ajustes"
CAMPOS_BOOL = [campo for campo, _ in COBERTURAS_OPCIONAIS] + ["imovel_habitado"]
ROTULOS = dict(COBERTURAS_OPCIONAIS) | {"imovel_habitado": "Locatário já ocupa o imóvel"}


def ajustes(c: Cotacao, s: Seguradora) -> dict:
    return dict(((c.parametros_seguradoras or {}).get(s.value) or {}).get(CHAVE) or {})


def valores(c: Cotacao, s: Seguradora) -> dict:
    """Condições que valem para a seguradora: as da cotação com os ajustes por cima (tipos do modelo)."""
    v = {"multiplo_garantia": c.multiplo_garantia or 30, "desconto_pct": c.desconto_pct or Decimal(0),
         "agravo_pct": c.agravo_pct or Decimal(0)}
    v |= {campo: bool(getattr(c, campo)) for campo in CAMPOS_BOOL}
    a = ajustes(c, s)
    if "multiplo_garantia" in a:
        v["multiplo_garantia"] = int(a["multiplo_garantia"])
    for campo in ("desconto_pct", "agravo_pct"):
        if campo in a:
            v[campo] = Decimal(str(a[campo]))
    for campo in CAMPOS_BOOL:
        if campo in a:
            v[campo] = bool(a[campo])
    return v


def aplicar(pedido: PedidoCotacao, s: Seguradora) -> PedidoCotacao:
    """Pedido com os ajustes próprios da seguradora (se houver)."""
    a = ((pedido.parametros_seguradoras or {}).get(s.value) or {}).get(CHAVE) or {}
    if not a:
        return pedido
    mudar: dict = {}
    if "multiplo_garantia" in a:
        mudar["multiplo_garantia"] = int(a["multiplo_garantia"])
    for campo in ("desconto_pct", "agravo_pct"):
        if campo in a:
            mudar[campo] = Decimal(str(a[campo]))
    for campo in CAMPOS_BOOL:
        if campo in a:
            mudar[campo] = bool(a[campo])
    if "comissao_pct" in a:
        mudar["comissao_pct"] = Decimal(str(a["comissao_pct"]))
    return replace(pedido, **mudar)


def comissao_ajustada(pedido: PedidoCotacao, s: Seguradora) -> bool:
    """True se a comissão desta seguradora foi informada no "Alterar e cotar" (vale sobre a cadastrada)."""
    return "comissao_pct" in (((pedido.parametros_seguradoras or {}).get(s.value) or {}).get(CHAVE) or {})


def ler_comissao(valor, s: Seguradora, faixa: tuple[Decimal, Decimal] | None) -> tuple[str | None, str | None]:
    """Comissão digitada para uma seguradora. Devolve (valor em texto para o JSON, erro); em branco = (None, None),
    ou seja, vale a comissão cadastrada."""
    texto = str(valor or "").strip()
    if not texto:
        return None, None
    try:
        comissao = parse_pct(texto)
    except ValueError:
        return None, "Comissão: informe um percentual de 0 a 100."
    if faixa and not faixa[0] <= comissao <= faixa[1]:
        return None, f"Comissão: a {s.rotulo} aceita de {fmt_pct(faixa[0])} a {fmt_pct(faixa[1])}."
    if comissao <= 0:
        return None, "Comissão: informe um percentual maior que 0."
    return str(comissao), None


def ler(form, c: Cotacao, s: Seguradora | None = None, *, permite_comissao: bool = False,
        faixa_comissao: tuple[Decimal, Decimal] | None = None) -> tuple[dict, dict]:
    """Lê o formulário de ajuste. Devolve (ajustes só com o que difere da cotação, erros por campo).

    Comissão: só com `permite_comissao`; sem ela, a comissão já ajustada para a seguradora é mantida.
    """
    a, e = {}, {}
    if s is not None:
        if permite_comissao:
            comissao, erro = ler_comissao(form.get("comissao_pct"), s, faixa_comissao)
            if erro:
                e["comissao_pct"] = erro
            elif comissao:
                a["comissao_pct"] = comissao
        elif "comissao_pct" in ajustes(c, s):
            a["comissao_pct"] = ajustes(c, s)["comissao_pct"]
    multiplo = str(form.get("multiplo_garantia") or "").strip()
    if multiplo not in [str(m) for m in MULTIPLOS_GARANTIA]:
        e["multiplo_garantia"] = "Selecione o múltiplo da garantia."
    elif int(multiplo) != (c.multiplo_garantia or 30):
        a["multiplo_garantia"] = int(multiplo)

    pct = {}
    for campo, rotulo in (("desconto_pct", "Desconto"), ("agravo_pct", "Agravo")):
        try:
            pct[campo] = parse_pct(form.get(campo))
        except ValueError:
            e[campo] = f"{rotulo}: informe um percentual de 0 a 100."
    if len(pct) == 2:
        if pct["desconto_pct"] and pct["agravo_pct"]:
            e["agravo_pct"] = "Informe desconto ou agravo, nunca os dois."
        else:
            for campo, valor in pct.items():
                if valor != (getattr(c, campo) or Decimal(0)):
                    a[campo] = str(valor)  # texto: a coluna é JSON

    for campo in CAMPOS_BOOL:
        marcado = bool(form.get(campo))
        if marcado != bool(getattr(c, campo)):
            a[campo] = marcado
    return a, e


def resumo(c: Cotacao, s: Seguradora) -> list[str]:
    """Descrição curta, para o card, do que esta seguradora tem de diferente da cotação."""
    a, itens = ajustes(c, s), []
    if "multiplo_garantia" in a:
        itens.append(f"Garantia {a['multiplo_garantia']}x")
    if "desconto_pct" in a:
        itens.append(f"Desconto {fmt_pct(Decimal(a['desconto_pct']))}")
    if "agravo_pct" in a:
        itens.append(f"Agravo {fmt_pct(Decimal(a['agravo_pct']))}")
    for campo in CAMPOS_BOOL:
        if campo == "imovel_habitado" and campo in a:
            itens.append("Imóvel já ocupado" if a[campo] else "Imóvel ainda não ocupado")
        elif campo in a:
            itens.append(("Com " if a[campo] else "Sem ") + ROTULOS[campo].lower())
    return itens
