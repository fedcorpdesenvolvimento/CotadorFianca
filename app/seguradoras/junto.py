"""Junto Seguros — cotação pelo conector MCP (ferramenta `guarantee_v2_traditional_create`).

O conector é de SEGURO GARANTIA: a cotação tem tomador, modalidade, importância segurada e vigência
em dias. Aqui o tomador é o pretendente (locatário), que precisa ser PESSOA JURÍDICA: a Junto não
atende pessoa física (enums.SEGURADORAS_SOMENTE_PJ). O que o formulário do portal não tem vem dos
"Extras" da conexão da corretora (JSON):

    {"meses_importancia_segurada": 30, "cadastrar_tomador": false}

- `modality_id` / `sub_modality_id` (opcionais): o padrão é Fiança Locatícia (123) com a
  submodalidade básica de coberturas (46). Só informar para usar outra modalidade.
- `cadastrar_tomador` (opcional, padrão LIGADO): antes de cotar, o portal consulta se o pretendente
  é tomador cadastrado na Junto; se não for, tenta cadastrá-lo. `false` desliga o cadastro.
- `meses_importancia_segurada` (opcional): importância segurada = total mensal × este número.
  Sem ele, usa a vigência do contrato em meses.

Passo a passo (o mesmo de `junto_garantia.py`, na raiz, feito pelas operações do conector):
  1. tomador: consulta e, se preciso, cadastra (`policyholders_get` / `policyholders_create`);
  2. limite e taxa na modalidade (`policyholders_rates`); sem limite, vai para análise;
  3. cotação (`traditional_create`).
Segurado (`insured_list` / `insured_create`), minuta (`traditional_draft`) e emissão
(`traditional_issue`) pertencem ao pós-cotação e ainda não estão no portal: exigem o segurado
(locador) e o número do contrato, que o formulário de cotação não tem.

A chamada CRIA uma cotação de verdade na Junto e nunca é repetida automaticamente.
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation

from dateutil.relativedelta import relativedelta

from ..enums import Seguradora, StatusResultado
from ..validators import fmt_moeda
from .base import Cobertura, CredencialConexao, PedidoCotacao, RespostaCotacao, SeguradoraAdapter
from .clients.junto_mcp import JuntoMcpClient, JuntoMcpError

FERRAMENTA_COTACAO = "guarantee_v2_traditional_create"
FERRAMENTA_CONSULTA_TOMADOR = "guarantee_v2_policyholders_get"
FERRAMENTA_CADASTRO_TOMADOR = "guarantee_v2_policyholders_create"
FERRAMENTA_TAXA = "guarantee_v2_policyholders_rates"

# Identificadores lidos da própria Junto (guarantee_v2_policyholders_modalities) em 30/11/2026.
MODALIDADE_FIANCA_LOCATICIA = 123
SUBMODALIDADE_FIANCA_COBERTURAS = 46  # "Fiança Locatícia - Coberturas" (básica)
# Teste real em 30/11/2026 com um CNPJ recém-cadastrado: a cotação voltou com "Domínio não permitido
# para esta modalidade" e "Submodalidade não permitida" (sem o erro de CPF/CNPJ). O tomador novo nasce
# sem nome, sem modalidades e com limite zero em todos os grupos, aguardando análise da Junto.
# Submodalidades adicionais existentes na Junto, ainda NÃO enviadas: a cotação aceita um único
# sub_modality_id e a Junto não documenta como combinar coberturas.
#   47 danos ao imóvel · 48 encargos legais · 49 multa por rescisão · 50 pintura externa
#   51 pintura interna · 55 fundo de promoção e propaganda · 56 encargos com ar condicionado
ERRO_DOMINIO = "Domínio não permitido para esta modalidade"
ERRO_TOMADOR_NAO_CADASTRADO = "1013"  # "Tomador não localizado ou não existe."

# Nomes (sem distinção de maiúsculas, "_" ou "-") em que a resposta pode trazer cada informação.
# A Junto não publica o formato de saída; ajustar aqui quando houver respostas reais.
CHAVES_PREMIO = ("totalprize", "totalpremium", "finalprize", "prize", "premium", "premiototal", "premio", "netprize")
CHAVES_PROTOCOLO = ("documentnumber", "quotationnumber", "quotationid", "id")
CHAVES_PARCELAS = ("maxnumberofinstallments", "numberofinstallments", "installmentnumber")


def _inteiro(valor, nome: str, obrigatorio: bool = False) -> int | None:
    if valor in (None, ""):
        if obrigatorio:
            raise RuntimeError(
                f'Conexão da Junto sem "{nome}". Informe nos Extras da conexão da corretora, '
                f'por exemplo {{"{nome}": 123}}.')
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        raise RuntimeError(f'"{nome}" nos Extras da conexão da Junto deve ser um número inteiro.') from None


def importancia_segurada(pedido: PedidoCotacao, extras: dict) -> Decimal:
    meses = _inteiro(extras.get("meses_importancia_segurada"), "meses_importancia_segurada") or pedido.vigencia_meses
    return (pedido.encargos_mensais * meses).quantize(Decimal("0.01"))


def montar_argumentos(pedido: PedidoCotacao, extras: dict) -> dict:
    """PedidoCotacao -> argumentos de `guarantee_v2_traditional_create` (só os campos com valor)."""
    fim = pedido.inicio_vigencia + relativedelta(months=pedido.vigencia_meses)
    modalidade = _inteiro(extras.get("modality_id"), "modality_id") or MODALIDADE_FIANCA_LOCATICIA
    argumentos = {
        "modality_id": modalidade,
        "policyholder_federal_id": pedido.cpf,  # tomador = pretendente: CPF ou CNPJ da tela de cotação
        # O schema da Junto pede número JSON; a conversão para float acontece só aqui, na borda.
        "insured_amount": float(importancia_segurada(pedido, extras)),
        "duration_start": f"{pedido.inicio_vigencia.isoformat()}T00:00:00",
        "duration_days": (fim - pedido.inicio_vigencia).days,
    }
    sub = _inteiro(extras.get("sub_modality_id"), "sub_modality_id")
    if sub is None and modalidade == MODALIDADE_FIANCA_LOCATICIA:
        sub = SUBMODALIDADE_FIANCA_COBERTURAS
    if sub is not None:
        argumentos["sub_modality_id"] = sub
    return argumentos


def _normalizar(chave: str) -> str:
    return chave.replace("_", "").replace("-", "").lower()


def _procurar(dados, chaves: tuple[str, ...]):
    """Primeiro valor simples encontrado sob uma das chaves, na ordem de preferência (busca em profundidade)."""
    achados: dict[str, object] = {}

    def andar(no):
        if isinstance(no, dict):
            for k, v in no.items():
                nk = _normalizar(str(k))
                if nk in chaves and nk not in achados and isinstance(v, (str, int, float)) and not isinstance(v, bool):
                    achados[nk] = v
                andar(v)
        elif isinstance(no, list):
            for item in no:
                andar(item)

    andar(dados)
    return next((achados[c] for c in chaves if c in achados), None)


def _decimal(valor) -> Decimal | None:
    try:
        return Decimal(str(valor)).quantize(Decimal("0.01")) if valor is not None else None
    except (InvalidOperation, ValueError):
        return None


def ler_resultado(resultado: dict) -> tuple[object, str]:
    """(dados estruturados ou None, texto) de um resultado MCP — a Junto devolve JSON dentro de texto."""
    texto = "\n".join(c.get("text", "") for c in resultado.get("content") or [] if c.get("type") == "text").strip()
    dados = resultado.get("structuredContent")
    if dados is None and texto:
        try:
            dados = json.loads(texto)
        except ValueError:
            dados = None
    return dados, texto


def interpretar(resultado: dict, pedido: PedidoCotacao, argumentos: dict) -> RespostaCotacao:
    dados, texto = ler_resultado(resultado)
    bruta = {"ferramenta": FERRAMENTA_COTACAO, "argumentos": argumentos, "resultado": resultado}
    if resultado.get("isError") and ERRO_DOMINIO in texto:
        # Verificado em 30/11/2026: a Fiança Locatícia (123) é do grupo "Financeiro" da Junto e o
        # conector só tem operações de cotação para Tradicional, Judicial e Fiscal.
        return RespostaCotacao(
            Seguradora.JUNTO, StatusResultado.ERRO, resposta_bruta=bruta,
            mensagem="A Junto não cota Fiança Locatícia por este conector: a modalidade pertence ao grupo "
                     "Financeiro e a operação disponível só aceita modalidades tradicionais. "
                     "Aguardando a Junto informar a operação correta.")
    if resultado.get("isError"):
        # Ainda não dá para separar recusa de negócio de falha técnica: fica como ERRO, com o texto da Junto.
        return RespostaCotacao(Seguradora.JUNTO, StatusResultado.ERRO, resposta_bruta=bruta,
                               mensagem=f"Junto: {texto[:450] or 'erro sem descrição'}")
    is_total = Decimal(str(argumentos["insured_amount"])).quantize(Decimal("0.01"))
    protocolo = _procurar(dados, CHAVES_PROTOCOLO)
    premio = _decimal(_procurar(dados, CHAVES_PREMIO))
    parcelas = _procurar(dados, CHAVES_PARCELAS)
    resposta = RespostaCotacao(
        Seguradora.JUNTO, StatusResultado.ACEITA, protocolo=str(protocolo)[:100] if protocolo is not None else None,
        lmi_total=is_total, coberturas=[Cobertura("Importância segurada (garantia)", is_total)],
        parcelas_max=int(parcelas) if isinstance(parcelas, int) else None, resposta_bruta=bruta)
    if premio is None:
        resposta.status = StatusResultado.EM_ANALISE
        resposta.mensagem = ("Cotação criada na Junto, mas o prêmio não foi identificado na resposta. "
                             "Consulte a resposta original da seguradora.")
    else:
        resposta.premio_total = premio
        resposta.premio_mensal = (premio / pedido.vigencia_meses).quantize(Decimal("0.01"))
    return resposta


class JuntoAdapter(SeguradoraAdapter):
    seguradora = Seguradora.JUNTO

    def cotar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None) -> RespostaCotacao:
        if credencial is None:
            raise RuntimeError("Corretora sem conexão cadastrada para a Junto Seguros.")
        mcp = credencial.extras.get("mcp") or {}
        if not mcp.get("access_token"):
            raise RuntimeError("Conector da Junto não conectado para esta corretora "
                               "(Cadastros > Seguradoras > Junto Seguros > Conectar).")
        if len(pedido.cpf) != 14:
            raise RuntimeError("A Junto Seguros só atende pessoa jurídica (CNPJ).")
        argumentos = montar_argumentos(pedido, credencial.extras)
        cliente = JuntoMcpClient(mcp["mcp_url"], mcp["access_token"], timeout=credencial.timeout_segundos or 30)
        # 1º passo: o pretendente precisa ser tomador cadastrado na Junto. A cotação enviada para um
        # documento sem cadastro volta como "CPF/CNPJ do Tomador é inválido", sem dizer o motivo.
        consulta = cliente.chamar(FERRAMENTA_CONSULTA_TOMADOR, {"federal_id": pedido.cpf})
        if consulta.get("isError"):
            if ERRO_TOMADOR_NAO_CADASTRADO not in ler_resultado(consulta)[1]:
                return self._erro(FERRAMENTA_CONSULTA_TOMADOR, consulta,
                                  f"Junto não permitiu consultar o tomador: {ler_resultado(consulta)[1][:400]}")
            if credencial.extras.get("cadastrar_tomador") is False:
                return self._erro(FERRAMENTA_CONSULTA_TOMADOR, consulta,
                                  "O pretendente ainda não é tomador cadastrado na Junto e o cadastro automático "
                                  "está desligado nos Extras da conexão (cadastrar_tomador).")
            try:
                cadastro = cliente.chamar(FERRAMENTA_CADASTRO_TOMADOR, {"federal_id": pedido.cpf})
            except JuntoMcpError:
                # Visto em 30/11/2026: o cadastro passa de 30 s e mesmo assim é criado na Junto.
                # O portal consulta de novo sozinho (reconsultar=True).
                return RespostaCotacao(
                    Seguradora.JUNTO, StatusResultado.EM_ANALISE, reconsultar=True,
                    mensagem="Cadastro do tomador enviado à Junto, que não respondeu a tempo. O portal vai "
                             "consultar de novo sozinho e avisar pelo sino quando houver novidade.")
            if cadastro.get("isError"):
                return self._erro(FERRAMENTA_CADASTRO_TOMADOR, cadastro,
                                  "O pretendente não é tomador cadastrado na Junto e ela recusou o cadastro "
                                  f"automático: {ler_resultado(cadastro)[1][:350]}")
        # 2º passo: limite e taxa do tomador na modalidade. Sem limite para a importância segurada a
        # cotação não é criada: vai para análise de subscrição da Junto.
        consulta_taxa = cliente.chamar(FERRAMENTA_TAXA, {"federal_id": pedido.cpf,
                                                        "modality_id": argumentos["modality_id"]})
        taxa = ler_resultado(consulta_taxa)[0] if not consulta_taxa.get("isError") else None
        limite = _decimal(taxa.get("limitAvailable")) if isinstance(taxa, dict) else None
        importancia = Decimal(str(argumentos["insured_amount"]))
        if limite is not None and limite < importancia:
            return RespostaCotacao(
                Seguradora.JUNTO, StatusResultado.EM_ANALISE, lmi_total=importancia, reconsultar=True,
                resposta_bruta={"ferramenta": FERRAMENTA_TAXA, "resultado": consulta_taxa},
                mensagem=f"Limite disponível do tomador na Junto ({fmt_moeda(limite)}) é menor que a importância "
                         f"segurada ({fmt_moeda(importancia)}): necessita análise de subscrição. O portal consulta "
                         "de novo sozinho e avisa pelo sino quando o limite for liberado.")
        # 3º passo: a cotação (nunca repetida automaticamente).
        # Os passos seguintes do fluxo da Junto — segurado, minuta e emissão — são do pós-cotação.
        resultado = cliente.chamar(FERRAMENTA_COTACAO, argumentos)
        if isinstance(taxa, dict):
            resposta = interpretar(resultado, pedido, argumentos)
            resposta.resposta_bruta["taxa_limite"] = taxa
            return resposta
        return interpretar(resultado, pedido, argumentos)

    @staticmethod
    def _erro(ferramenta: str, resultado: dict, mensagem: str) -> RespostaCotacao:
        return RespostaCotacao(Seguradora.JUNTO, StatusResultado.ERRO, mensagem=mensagem[:500],
                               resposta_bruta={"ferramenta": ferramenta, "resultado": resultado})
