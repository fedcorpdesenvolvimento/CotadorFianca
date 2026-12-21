"""Pottencial — cotação de Fiança Locatícia (Seguro Aluguel) pela API REST.

Fonte: portal do desenvolvedor da Pottencial (especificação em `referencia/` e guia "FiancaLocaticia").

    POST /insurance/v1/fianca-locaticia/quotes              solicita a cotação
    GET  /insurance/v1/fianca-locaticia/quotes/{quote_id}   consulta (usada na consulta periódica)

Regras do guia aplicadas aqui:
- a cotação COMEÇA no plano tradicional (`planKey = Traditional`); os planos básico e completo só podem
  ser escolhidos depois, entre os que a resposta trouxer em `availableplans`;
- no tradicional as coberturas vão uma a uma, cada qual com a importância segurada (valor mensal x múltiplo);
- o locatário é o tomador (`PolicyHolder`); segurado e beneficiário (o locador) entram depois, na
  atualização da cotação, antes da proposta;
- desconto e agravo são mutuamente exclusivos.

O que o formulário do portal não tem pode vir dos "Extras" da conexão da corretora (JSON), tudo opcional:

    {"forma_pagamento": "Boleto", "parcelas": 1, "multiplo_danos": 6, "multiplo_multa": 3,
     "multiplo_pintura": 3, "cobertura_nacional": false, "access_token": "...",
     "estipulante_cnpj": "<CNPJ fixo>  ou  ADMINISTRADORA", "comissao_por_multiplo": {"12": 11, "30": 25}}

Os mesmos campos podem ser preenchidos no fim da tela "Nova cotação" (`formulario.py`); o que for
preenchido ali vale para aquela cotação e tem preferência sobre os Extras.

`comissao_por_multiplo` ({"12": 11, "15": 12, ...}) troca a comissão do cadastro comercial pela cadastrada na
Pottencial para aquele múltiplo. A comissão é obrigatória: sem ela a API recusa a cotação.
`estipulante_cnpj` inclui o estipulante (a imobiliária) como agente `PolicyOwner`: um CNPJ fixo (o de teste,
na homologação) ou a palavra ADMINISTRADORA, para mandar o CNPJ da administradora da cotação.

A chamada CRIA uma cotação de verdade na Pottencial e nunca é repetida automaticamente.
"""

from __future__ import annotations

import base64
import json
from decimal import ROUND_HALF_UP, Decimal

from dateutil.relativedelta import relativedelta

from ...enums import Seguradora, StatusResultado
from ..base import (Cobertura, CredencialConexao, DocumentoSeguradora, PedidoCotacao, RespostaCotacao,
                    SeguradoraAdapter)
from ..documentos import extrair_pdf
from .cliente import TOKEN_PATH, URL_HOMOLOGACAO, PottencialClient, PottencialConfig, PottencialErro

COTACOES = "/insurance/v1/fianca-locaticia/quotes"
REANALISE = COTACOES + "/reanalysis"   # POST {quoteId, observation, attachments[{name, content(base64)}]}
PLANOS = "/riskobject/v1/products/fianca-locaticia/plans"
PROPOSTAS = "/insurance/v1/fianca-locaticia/proposals"

CENT = Decimal("0.01")
# Na homologação a criação da cotação levou de 40 a 52 s (testes de 08/12/2026): abaixo disto o portal
# desistiria com a cotação já criada na Pottencial.
TIMEOUT_MINIMO = 90
MULTIPLOS_ACEITOS = (12, 15, 18, 24, 30, 45)  # enum `multiple` da especificação
FORMAS_PAGAMENTO = ("Boleto", "Invoice", "AutomaticDebit")

# Verbas do portal -> despesa (`expenses.description`) e cobertura (`coverages.key`) da Pottencial.
VERBAS = (
    ("valor_aluguel", "VALOR_ALUGUEL", "basica"),
    ("valor_condominio", "VALOR_CONDOMINIO", "condominio"),
    ("valor_iptu", "VALOR_IPTU", "iptu"),
    ("valor_agua", "VALOR_AGUA", "agua"),
    ("valor_energia", "VALOR_LUZ", "luz"),
    ("valor_gas", "VALOR_GAS", "gas"),
)
# Coberturas opcionais do portal -> chave da Pottencial, nome nos Extras e múltiplo padrão sobre o aluguel
# (os mesmos do exemplo do guia: danos 6x, multa 3x, pintura 3x).
OPCIONAIS = (
    ("cob_danos_imovel", "danos", "multiplo_danos", 6),
    ("cob_multa_contratual", "multa-rescisao", "multiplo_multa", 3),
    ("cob_pintura_interna", "pintura", "multiplo_pintura", 3),
)
NOMES_COBERTURA = {
    "basica": "Aluguel (básica)", "condominio": "Condomínio", "iptu": "IPTU", "agua": "Água", "luz": "Energia",
    "gas": "Gás canalizado", "danos": "Danos ao imóvel", "multa-rescisao": "Multa por rescisão",
    "pintura": "Pintura",
}
OCUPACAO = {"RESIDENCIAL": ("Residencial", "Residential"), "COMERCIAL": ("Commercial", "Business")}

# Situação da cotação na Pottencial (QuoteStatus) -> situação no portal.
ACEITAS = {"approved", "approvedbiometry", "pendingbiometry", "performed"}
RECUSADAS = {"refused", "refusedbiometry", "denied", "expired"}
EM_ANALISE = {"underanalysis", "pending", "creating"}
AVISOS = {
    "pendingbiometry": "Pré-aprovada: falta a biometria facial do locatário.",
    "performed": "Cotação já usada em uma proposta.",
    "refusedbiometry": "Recusada na biometria facial do locatário.",
    "expired": "Cotação expirada na Pottencial.",
    "underanalysis": "Em análise pela subscrição da Pottencial.",
    "pending": "Pendente na subscrição da Pottencial.",
    "creating": "Cotação criada, ainda não enviada à subscrição.",
}
RECUSA_422 = ("Não aprovada pela Pottencial na análise cadastral (a seguradora não informa o motivo). "
              "Se achar que houve engano, fale com a seguradora.")
RECUSA_PADRAO = ("Recusada pela Pottencial. Se o aluguel e os encargos passaram do limite liberado, "
                 "é possível pedir reanálise à seguradora.")


def _numero(valor: Decimal) -> float:
    """A API recebe número JSON; o arredondamento é feito antes, em Decimal."""
    return float(Decimal(valor).quantize(CENT, rounding=ROUND_HALF_UP))


def _inteiro(extras: dict, nome: str, padrao: int) -> int:
    valor = extras.get(nome)
    if valor in (None, ""):
        return padrao
    try:
        return int(valor)
    except (TypeError, ValueError):
        raise PottencialErro(f'"{nome}" nos Extras da conexão da Pottencial deve ser um número inteiro.') from None


def _comissao(pedido: PedidoCotacao, extras: dict) -> Decimal:
    """Comissão em pontos percentuais, nesta ordem: a informada na tela da cotação ("comissao_pct"); a da
    tabela "comissao_por_multiplo" dos Extras, se houver uma para o múltiplo da cotação (a Pottencial cadastra
    a taxa por múltiplo e comissão); a do cadastro comercial."""
    if extras.get("comissao_pct") not in (None, ""):
        try:
            return Decimal(str(extras["comissao_pct"]).replace(",", "."))
        except ArithmeticError:
            raise PottencialErro("Comissão da Pottencial informada na cotação é inválida.") from None
    tabela = extras.get("comissao_por_multiplo")
    if isinstance(tabela, dict):
        valor = tabela.get(str(pedido.multiplo_garantia))
        if valor not in (None, ""):
            try:
                return Decimal(str(valor).replace(",", "."))
            except ArithmeticError:
                raise PottencialErro('"comissao_por_multiplo" nos Extras da conexão da Pottencial deve ter '
                                     'percentuais numéricos, ex.: {"12": 11, "30": 25}.') from None
    return Decimal(pedido.comissao_pct or 0)


# Campos em que a franquia de uma cobertura pode vir. A especificação publicada não descreve a franquia por
# cobertura (a cotação traz só "deductibleType"); a leitura é tolerante para aproveitar o que a API mandar.
_CAMPOS_FRANQUIA_TEXTO = ("deductibleDescription", "deductible", "franchiseDescription", "franchise")
_CAMPOS_FRANQUIA_PCT = ("deductiblePercentage", "deductiblePercent", "franchisePercentage")
_CAMPOS_FRANQUIA_VALOR = ("deductibleAmount", "deductibleValue", "minimumDeductible", "franchiseAmount",
                          "franchiseValue")


def _franquia(cobertura: dict) -> str | None:
    """Franquia da cobertura como texto ("10% - R$ 500,00"), ou None se a Pottencial não informou."""
    for campo in _CAMPOS_FRANQUIA_TEXTO:
        valor = cobertura.get(campo)
        if isinstance(valor, str) and valor.strip():
            return " ".join(valor.split())[:160]
        if isinstance(valor, dict):  # {"percentage": ..., "amount": ...}
            cobertura = {**cobertura, **{"deductiblePercentage": valor.get("percentage") or valor.get("percent"),
                                         "deductibleAmount": valor.get("amount") or valor.get("value")
                                         or valor.get("minimum")}}
    pct = next((_decimal(cobertura.get(c)) for c in _CAMPOS_FRANQUIA_PCT if cobertura.get(c) not in (None, "")), None)
    valor = next((_decimal(cobertura.get(c)) for c in _CAMPOS_FRANQUIA_VALOR if cobertura.get(c) not in (None, "")),
                 None)
    if pct is None and valor is None:
        return None
    if not pct and not valor:
        return "Sem franquia"
    partes = []
    if pct:
        pct = pct * 100 if pct <= 1 else pct  # a Pottencial usa fração (0.10) nos percentuais
        partes.append(f"{pct:.2f}".rstrip("0").rstrip(".").replace(".", ",") + "%")
    if valor:
        partes.append("R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
    return " - ".join(partes)


def _estipulante(pedido: PedidoCotacao, extras: dict) -> str | None:
    """CNPJ do estipulante (a imobiliária), conforme "estipulante_cnpj" nos Extras da conexão:
    um CNPJ fixo (o de teste, na homologação), "ADMINISTRADORA" (o CNPJ da administradora da cotação)
    ou vazio (a cotação vai sem estipulante)."""
    valor = str(extras.get("estipulante_cnpj") or "").strip()
    if not valor:
        return None
    if valor.upper() == "ADMINISTRADORA":
        return pedido.administradora_cnpj or None
    digitos = "".join(ch for ch in valor if ch.isdigit())
    if len(digitos) != 14:
        raise PottencialErro('"estipulante_cnpj" nos Extras da conexão da Pottencial deve ser um CNPJ '
                             'ou a palavra ADMINISTRADORA.')
    return digitos


def _endereco(pedido: PedidoCotacao) -> dict:
    endereco = {
        "street": pedido.logradouro, "number": pedido.numero, "district": pedido.bairro, "city": pedido.cidade,
        "state": pedido.uf, "zipCode": pedido.cep, "country": "BRA",
        "type": OCUPACAO.get(pedido.finalidade, OCUPACAO["RESIDENCIAL"])[1],
    }
    if pedido.complemento:
        endereco["complement"] = pedido.complemento
    return endereco


def montar_payload(pedido: PedidoCotacao, extras: dict | None = None) -> dict:
    """Traduz o pedido do portal para o corpo de `POST /quotes` (QuoteRequest)."""
    # O que foi preenchido na tela da cotação tem preferência sobre os Extras da conexão.
    extras = {**(extras or {}), **pedido.parametros(Seguradora.POTTENCIAL)}
    if pedido.multiplo_garantia not in MULTIPLOS_ACEITOS:
        raise PottencialErro("A Pottencial aceita os múltiplos de garantia "
                             + ", ".join(str(m) for m in MULTIPLOS_ACEITOS) + ".")
    if pedido.desconto_pct and pedido.agravo_pct:
        raise PottencialErro("A Pottencial não aceita desconto e agravo na mesma cotação.")
    forma = extras.get("forma_pagamento") or "Boleto"
    if forma not in FORMAS_PAGAMENTO:
        raise PottencialErro('"forma_pagamento" nos Extras da conexão da Pottencial deve ser '
                             + ", ".join(FORMAS_PAGAMENTO) + ".")

    inicio = pedido.inicio_vigencia
    fim = inicio + relativedelta(months=pedido.vigencia_meses)
    multiplo = pedido.multiplo_garantia

    despesas, coberturas = [], []
    for campo, despesa, chave in VERBAS:
        valor = getattr(pedido, campo) or Decimal(0)
        if valor > 0:
            despesas.append({"description": despesa, "value": _numero(valor)})
            coberturas.append({"key": chave, "insuredAmount": _numero(valor * multiplo)})
    for campo, chave, nome_extra, padrao in OPCIONAIS:
        if getattr(pedido, campo):
            coberturas.append({"key": chave,
                               "insuredAmount": _numero(pedido.valor_aluguel * _inteiro(extras, nome_extra, padrao))})

    comissao = _comissao(pedido, extras)
    if comissao <= 0:
        # A API recusa a cotação sem comissão ("CommissionPercentage must be greater than zero").
        raise PottencialErro("A Pottencial exige o percentual de comissão da corretora: informe-o nas condições "
                             "comerciais da seguradora (Cadastros > Seguradoras > Pottencial).")
    # comissão vai em fração com até 3 casas (10% = 0.1), como nos exemplos da Pottencial
    corretora = {"documentNumber": pedido.corretora_cnpj, "role": "Broker", "lead": True, "isPayer": False,
                 "commissionPercentage": float((comissao / 100).quantize(Decimal("0.001")))}

    agentes = [corretora]
    estipulante = _estipulante(pedido, extras)
    if estipulante:
        agentes.append({"documentNumber": estipulante, "role": "PolicyOwner", "isPayer": False})

    contato = {"name": pedido.nome, "email": pedido.email}
    contato["cellPhoneNumber" if len(pedido.telefone) == 11 else "phoneNumber"] = pedido.telefone

    payload = {
        "policyType": "Unique",
        "policyPeriodStart": inicio.isoformat(),
        "policyPeriodEnd": fim.isoformat(),
        "externalControlNumber": f"FIANCA-{pedido.cotacao_id}",
        "commissionedAgents": agentes,
        # O portal só tem o endereço do imóvel em análise; ele vai também como endereço do locatário.
        "participants": [{"documentNumber": pedido.cpf, "role": "PolicyHolder", "main": True,
                          "address": _endereco(pedido), "contact": contato}],
        "riskObjects": [{
            "type": "FiancaLocaticia",
            "tenantDocumentNumber": pedido.cpf,
            "startLeaseContract": inicio.isoformat(),
            "endLeaseContract": fim.isoformat(),
            "coverages": coberturas,
            "expenses": despesas,
            "planKey": "Traditional",
            "multiple": multiplo,
            "occupation": OCUPACAO.get(pedido.finalidade, OCUPACAO["RESIDENCIAL"])[0],
            "inhabited": bool(pedido.imovel_habitado),
            "riskLocation": {"nationalCoverage": bool(extras.get("cobertura_nacional", False)),
                             "address": _endereco(pedido)},
        }],
        "paymentConditions": {"paymentType": forma, "installments": _inteiro(extras, "parcelas", 1)},
    }
    # Percentuais de desconto e agravo vão em pontos percentuais (5% = 5.0), como no exemplo do guia.
    if pedido.desconto_pct:
        payload["discountPercentage"] = _numero(pedido.desconto_pct)
    elif pedido.agravo_pct:
        payload["commercialLoadingFee"] = _numero(pedido.agravo_pct)
    return payload


def _decimal(valor) -> Decimal | None:
    if valor in (None, ""):
        return None
    try:
        return Decimal(str(valor)).quantize(CENT, rounding=ROUND_HALF_UP)
    except ArithmeticError:
        return None


def interpretar(dados: dict, pedido: PedidoCotacao) -> RespostaCotacao:
    """Traduz a cotação devolvida pela Pottencial (Quote) para o formato do portal."""
    if not isinstance(dados, dict):
        raise PottencialErro("Pottencial devolveu a cotação em um formato inesperado.")
    # O client lê os números como Decimal; a coluna JSON do banco só aceita tipos simples.
    dados = json.loads(json.dumps(dados, default=str))
    situacao_original = str(dados.get("status") or "")
    situacao = situacao_original.lower()
    protocolo = str(dados.get("quoteId") or "") or None
    numero = dados.get("quoteNumber")
    partes = [f"Cotação nº {numero} na Pottencial." if numero else None, AVISOS.get(situacao)]

    if situacao in RECUSADAS:
        if situacao in ("refused", "denied"):
            partes.append(RECUSA_PADRAO)
        return RespostaCotacao(Seguradora.POTTENCIAL, StatusResultado.RECUSADA, protocolo=protocolo,
                               mensagem=" ".join(p for p in partes if p), resposta_bruta=dados)
    if situacao not in ACEITAS:
        if situacao not in EM_ANALISE:
            partes.append(f'Situação "{situacao_original or "não informada"}" ainda não conhecida pelo portal.')
        # Sem o identificador não há o que consultar depois.
        return RespostaCotacao(Seguradora.POTTENCIAL, StatusResultado.EM_ANALISE, protocolo=protocolo,
                               mensagem=" ".join(p for p in partes if p), resposta_bruta=dados,
                               reconsultar=bool(protocolo) and situacao in EM_ANALISE)

    objetos = dados.get("riskObjects") or [{}]
    coberturas = []
    for c in (objetos[0].get("coverages") or []):
        lmi = _decimal(c.get("lmi"))
        if lmi:
            chave = str(c.get("key") or "")
            coberturas.append(Cobertura(NOMES_COBERTURA.get(chave, chave or "Cobertura"), lmi,
                                        franquia=_franquia(c)))
    total = _decimal(dados.get("grossPremium"))
    liquido = _decimal(dados.get("commercialPremium"))
    if total is not None:
        iof = _decimal(dados.get("iof"))
        partes.append("Prêmio total com IOF"
                      + (f" (sem IOF: R$ {liquido:.2f}; IOF: R$ {iof:.2f})".replace(".", ",") if liquido and iof else "")
                      + "; o valor mensal é o total dividido pelos meses de vigência.")
    planos = [str(p.get("id")) for p in (dados.get("availableplans") or dados.get("availablePlans") or []) if p.get("id")]
    if planos:
        partes.append("Planos liberados: " + ", ".join(planos) + ".")
    return RespostaCotacao(
        Seguradora.POTTENCIAL, StatusResultado.ACEITA, protocolo=protocolo,
        premio_total=total,
        premio_mensal=(total / pedido.vigencia_meses).quantize(CENT, rounding=ROUND_HALF_UP) if total is not None else None,
        parcelas_max=None,
        lmi_total=sum((c.lmi for c in coberturas), Decimal(0)) or None,
        coberturas=coberturas,
        mensagem=" ".join(p for p in partes if p)[:500] or None,
        resposta_bruta=dados,
    )


class PottencialAdapter(SeguradoraAdapter):
    seguradora = Seguradora.POTTENCIAL
    documento_rotulo = "Proposta da seguradora"
    aceita_reanalise = True

    def _client(self, cred: CredencialConexao | None) -> PottencialClient:
        if cred is None:
            raise PottencialErro("Corretora sem conexão cadastrada para a Pottencial.")
        producao = cred.ambiente == "PRODUCAO"
        # Só a homologação tem endereço padrão; o de produção precisa estar no cadastro da seguradora.
        base_url = cred.base_url or (None if producao else URL_HOMOLOGACAO)
        if not base_url:
            raise PottencialErro("Endereço de produção da Pottencial não cadastrado (Cadastros > Seguradoras).")
        return PottencialClient(PottencialConfig(
            base_url=base_url, client_id=cred.client_id or "", client_secret=cred.client_secret,
            access_token=(cred.extras or {}).get("access_token") or None,
            token_path=cred.token_path or TOKEN_PATH, timeout=float(max(cred.timeout_segundos or 0, TIMEOUT_MINIMO)),
            token_skew=cred.token_skew_segundos if cred.token_skew_segundos is not None else 300,
        ))

    def testar_conexao(self, cred: CredencialConexao) -> str:
        cliente = self._client(cred)
        cliente.token(renovar=True)
        planos = cliente.get(PLANOS)
        nomes = ", ".join(str(p.get("name")) for p in planos if isinstance(p, dict)) if isinstance(planos, list) else ""
        return f"Token obtido em {cliente.config.base_url}; planos de fiança: {nomes or 'nenhum listado'}."

    def cotar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None) -> RespostaCotacao:
        cliente = self._client(credencial)
        payload = montar_payload(pedido, credencial.extras)
        try:
            dados = cliente.post(COTACOES, payload)
        except PottencialErro as exc:
            if exc.status != 422:
                raise
            # A recusa na análise de crédito chega como HTTP 422 com um texto genérico, sem cotação criada
            # (CPF reprovado de teste, 08/12/2026). Dado inválido volta como 400.
            return RespostaCotacao(Seguradora.POTTENCIAL, StatusResultado.RECUSADA, mensagem=RECUSA_422,
                                   resposta_bruta={"status": 422, "errors": exc.erros})
        return interpretar(dados, pedido)

    def consultar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None,
                  protocolo: str | None) -> RespostaCotacao:
        if not protocolo:
            raise PottencialErro("Cotação sem o identificador da Pottencial; não há o que consultar.")
        return interpretar(self._client(credencial).get(f"{COTACOES}/{protocolo}"), pedido)

    def reanalisar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None, protocolo: str | None,
                   justificativa: str, anexos: list[tuple[str, bytes]]) -> RespostaCotacao:
        """Reanálise de cotação recusada (`POST .../quotes/reanalysis`): mesma cotação, com justificativa e anexos.

        A recusa que chega como HTTP 422 não cria cotação na Pottencial e, por isso, não tem o que reanalisar."""
        if not protocolo:
            raise PottencialErro("A Pottencial não criou cotação nesta recusa (análise cadastral): não há o que "
                                 "reanalisar pela API. Fale com a seguradora.")
        corpo = {"quoteId": protocolo, "observation": justificativa,
                 "attachments": [{"name": nome, "content": base64.b64encode(conteudo).decode("ascii")}
                                 for nome, conteudo in anexos]}
        dados = self._client(credencial).post(REANALISE, corpo)
        resposta = interpretar(dados if isinstance(dados, dict) and dados else {"quoteId": protocolo,
                                                                                 "status": "UnderAnalysis"}, pedido)
        resposta.protocolo = resposta.protocolo or protocolo
        if resposta.status == StatusResultado.RECUSADA:
            # A Pottencial aceitou o pedido; a mudança de situação vem depois, pela consulta periódica.
            resposta.status, resposta.reconsultar = StatusResultado.EM_ANALISE, True
        resposta.mensagem = ("Reanálise pedida à Pottencial; o portal acompanha a resposta sozinho. "
                             + (resposta.mensagem or ""))[:500]
        return resposta

    def documento_proposta(self, pedido: PedidoCotacao, credencial: CredencialConexao | None,
                           protocolo: str | None, resposta_bruta: dict | None) -> DocumentoSeguradora:
        """Com proposta enviada (etapa de contratação, ainda por programar), o documento da proposta; antes disso,
        a minuta da cotação (`GET .../quotes/{quote_id}/draft`), que a Pottencial gera para a cotação aceita."""
        if not protocolo:
            raise PottencialErro("Cotação sem o identificador da Pottencial; não há documento a baixar.")
        bruta = resposta_bruta if isinstance(resposta_bruta, dict) else {}
        proposta = bruta.get("proposalId") or bruta.get("proposal_id")
        if proposta:
            caminho, tipo, nome = f"{PROPOSTAS}/{proposta}/document", "Proposta", f"proposta-{proposta}"
        else:
            caminho, tipo, nome = f"{COTACOES}/{protocolo}/draft", "Minuta da cotação", f"minuta-{protocolo}"
        conteudo, _ = self._client(credencial).baixar(caminho)
        try:
            pdf = extrair_pdf(conteudo)
        except ValueError as exc:
            raise PottencialErro(str(exc)) from None
        return DocumentoSeguradora(nome_arquivo=f"pottencial-{nome}.pdf"[:200], conteudo=pdf,
                                   descricao=f"{tipo} da Pottencial nº {proposta or protocolo}")
