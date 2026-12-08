"""Campos que a Pottencial exige (ou usa) e que o formulário geral da cotação não tem.

Ficam no fim da tela "Nova cotação", todos opcionais: em branco, vale o que estiver nos Extras da conexão da
corretora com a Pottencial (e, para a comissão, a tabela por múltiplo ou o cadastro comercial). O que for
preenchido é gravado na cotação (`Cotacao.parametros_seguradoras["POTTENCIAL"]`) com as mesmas chaves dos
Extras, e tem preferência sobre eles.

A comissão é informação comercial: só quem tem a área Financeiro a vê e informa. O estipulante não pode ser
trocado pelo perfil Cliente (em produção ele tende a ser a própria administradora).
"""

from __future__ import annotations

from ...validators import cnpj_valido, parse_pct, so_digitos

PREFIXO = "pot_"

# Formas aceitas pela API (enum PaymentType) e o rótulo na tela
FORMAS_PAGAMENTO = (("Boleto", "Boleto"), ("Invoice", "Fatura"), ("AutomaticDebit", "Débito em conta"))
PARCELAS_MAX = 12
MULTIPLOS_OPCIONAIS = (  # campo, rótulo, padrão do adapter
    ("multiplo_danos", "Danos ao imóvel", 6),
    ("multiplo_multa", "Multa por rescisão", 3),
    ("multiplo_pintura", "Pintura", 3),
)
MULTIPLO_OPCIONAL_MAX = 60


def ler(form: dict, *, permite_comissao: bool, permite_estipulante: bool) -> tuple[dict, dict]:
    """Lê os campos `pot_*` do formulário. Devolve (parâmetros, erros), erros indexados pelo nome do campo."""
    p, e = {}, {}

    if permite_estipulante:
        cnpj = so_digitos(form.get(PREFIXO + "estipulante_cnpj"))
        if cnpj:
            if cnpj_valido(cnpj):
                p["estipulante_cnpj"] = cnpj
            else:
                e[PREFIXO + "estipulante_cnpj"] = "CNPJ do estipulante inválido."

    if permite_comissao and str(form.get(PREFIXO + "comissao_pct") or "").strip():
        try:
            comissao = parse_pct(form.get(PREFIXO + "comissao_pct"))
            if comissao <= 0:
                raise ValueError
            p["comissao_pct"] = str(comissao)  # texto: a coluna é JSON e o valor volta como Decimal
        except ValueError:
            e[PREFIXO + "comissao_pct"] = "Comissão: informe um percentual maior que 0 e até 100."

    forma = str(form.get(PREFIXO + "forma_pagamento") or "")
    if forma:
        if forma in dict(FORMAS_PAGAMENTO):
            p["forma_pagamento"] = forma
        else:
            e[PREFIXO + "forma_pagamento"] = "Selecione a forma de pagamento."

    def inteiro(campo: str, maximo: int, rotulo: str) -> None:
        valor = str(form.get(PREFIXO + campo) or "").strip()
        if not valor:
            return
        if valor.isdigit() and 1 <= int(valor) <= maximo:
            p[campo] = int(valor)
        else:
            e[PREFIXO + campo] = f"{rotulo}: de 1 a {maximo}."

    inteiro("parcelas", PARCELAS_MAX, "Parcelas")
    for campo, rotulo, _ in MULTIPLOS_OPCIONAIS:
        inteiro(campo, MULTIPLO_OPCIONAL_MAX, f"Múltiplo de {rotulo.lower()}")

    if form.get(PREFIXO + "cobertura_nacional"):
        p["cobertura_nacional"] = True
    return p, e
