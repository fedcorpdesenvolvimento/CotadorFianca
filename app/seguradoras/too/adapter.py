"""Too Seguros — Fiança Locatícia V2 (roteiro em docs/guia-testes-homologacao-fianca-too-v2.md).

Na Too a cotação vem DEPOIS da análise de crédito do pretendente:

    ficha (passo 1) → enviar para análise (3) → situação (4) → pré-aprovada/aprovada → cotação (5)
    → formas de pagamento (6)

`cotar` registra a ficha, pede a análise e espera alguns segundos (a análise automática da homologação é
rápida). Se a Too já decidiu, cota na hora; se não, o card fica "Em análise" e a consulta periódica do portal
(`consultar`, a cada CONSULTA_PERIODICA_MINUTOS) acompanha pelo número da proposta, guardado em `protocolo`,
sem registrar outra ficha. A mesa de crédito da Too responde em até 2 horas úteis.

Biometria facial: obrigatória para pessoa física, depois da pré-aprovação (situação 16). A cotação sai assim
mesmo; o aviso no card lembra que sem biometria aprovada a Too não aceita a contratação (passos 7 a 9).

Pontos em que a documentação da Too diverge (seção 11 do guia) ficam nos Extras da conexão, com o padrão do
guia V2, para a homologação testar as duas formas sem mexer no código:

    {"x_tenant": "<CNPJ, só se a corretora tiver Assessor Digital>",
     "rota_status": "v3" | "sem_v3",          "pdf_cotacao": "post" | "get",
     "comissao_formato": "fracao" | "percentual",   "data_formato": "iso" | "barra",
     "encargos_zerados": "enviar" | "omitir",       "espera_analise_segundos": 20}
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

import requests
from dateutil.relativedelta import relativedelta

from ...enums import Seguradora, StatusResultado
from ...validators import so_digitos
from ..base import (Cobertura, CredencialConexao, DocumentoSeguradora, PedidoCotacao, RespostaCotacao,
                    SeguradoraAdapter)
from ..documentos import extrair_pdf
from ..dominios import problema_na_url_da_seguradora
from . import formulario
from .api import TooFiancaApi
from .cliente import ApiError, AuthenticationError, TokenProvider, TooSegurosClient, TooSegurosConfig

UAT_URL = "https://openapi-uat.tooseguros.com.br"
PRODUCAO_URL = "https://open-api.tooseguros.com.br"
CENT = Decimal("0.01")

# Regras da Too (seção 8 do guia)
PERIODOS_INDENITARIOS = (12, 15, 18, 24, 30)   # o "múltiplo da garantia" do portal
VIGENCIA_MIN, VIGENCIA_MAX = 4, 60              # meses de contrato
ALUGUEL_MIN = Decimal("200.00")
TOTAL_MAX = Decimal("24999.00")                 # aluguel + encargos
ENCARGO_MIN = Decimal("15.00")                  # cada encargo, quando informado
COMISSAO_MIN, COMISSAO_MAX = Decimal(10), Decimal(40)
ESPERA_ANALISE_PADRAO = 20                      # segundos esperando a análise automática dentro de `cotar`
INTERVALO_SITUACAO = 5                          # segundos entre as consultas dessa espera

# Índice do portal → enum indiceDeReajusteAluguel da Too. IPC, INCC e IPC-FGV não estão na lista da Too.
INDICES = {"IGP-M": "IGP_M", "IGP-DI": "IGP_DI", "IPCA": "IPCA", "INPC": "INPC", "ICV": "ICV",
           "SALMIN": "SALMIN", "TJSP": "TJSP", "IVAR": "IVAR"}

# Situação da proposta (seção 9 do guia)
APROVADA, PRE_APROVADA, PENDENCIADA = 8, 16, 7
EM_ANDAMENTO = {1, 2, 5}
RECUSADAS = {6: "Análise de crédito reprovada pela Too.", 15: "Crédito reprovado pela Too.",
             11: "Proposta expirada na Too.", 12: "Proposta cancelada na Too.",
             14: "Pagamento não autorizado pela Too."}
EM_EMISSAO = {9, 10, 13}
BIOMETRIA = {1: "não requerida", 2: "pendente", 3: "aprovada", 4: "reprovada", 5: "com falha", 6: "expirada"}

HORARIO_UAT = "A homologação da Too funciona de segunda a sexta, das 8h30 às 20h (Brasília)."
FUSO = ZoneInfo("America/Sao_Paulo")

# Token por credencial, guardado entre as cotações (cada cotação cria um client novo).
_tokens: dict[tuple, TokenProvider] = {}
_tokens_lock = threading.Lock()


class TooErro(Exception):
    """Falha técnica ou de configuração da integração (vira ERRO no card)."""


# ---------------- utilitários ----------------

def _numero(valor: Decimal) -> float:
    return float(Decimal(valor).quantize(CENT, rounding=ROUND_HALF_UP))


def _decimal(valor) -> Decimal | None:
    if valor in (None, "") or isinstance(valor, bool):
        return None
    try:
        return Decimal(str(valor).replace(",", ".")).quantize(CENT, rounding=ROUND_HALF_UP)
    except ArithmeticError:
        return None


def _procurar(obj: Any, nomes: tuple[str, ...]) -> Any:
    """Primeiro valor não vazio de uma das chaves, procurando também nos objetos internos (a Too não publicou
    o formato de todas as respostas da V2)."""
    if isinstance(obj, dict):
        for nome in nomes:
            if obj.get(nome) not in (None, "", [], {}):
                return obj[nome]
        for valor in obj.values():
            achado = _procurar(valor, nomes)
            if achado is not None:
                return achado
    elif isinstance(obj, list):
        for item in obj:
            achado = _procurar(item, nomes)
            if achado is not None:
                return achado
    return None


def _inteiros(obj: Any, nome: str) -> list[int]:
    """Todos os valores inteiros da chave `nome`, em qualquer nível."""
    achados: list[int] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == nome and str(v).isdigit():
                achados.append(int(v))
            else:
                achados += _inteiros(v, nome)
    elif isinstance(obj, list):
        for item in obj:
            achados += _inteiros(item, nome)
    return achados


def _texto(valor: Any) -> str:
    if valor in (None, ""):
        return ""
    if isinstance(valor, dict):
        return str(valor.get("descricao") or valor.get("mensagem") or valor.get("motivo") or "")
    if isinstance(valor, list):
        return "; ".join(t for t in (_texto(v) for v in valor) if t)
    return str(valor)


def _fora_do_horario_uat(agora: datetime | None = None) -> bool:
    agora = (agora or datetime.now(FUSO)).astimezone(FUSO)
    minutos = agora.hour * 60 + agora.minute
    return agora.weekday() >= 5 or not (8 * 60 + 30 <= minutos < 20 * 60)


# ---------------- tradução do pedido ----------------

def _fim_contrato(pedido: PedidoCotacao) -> date:
    # Contrato de 01/01/2027 por 36 meses termina em 31/12/2029 (exemplo do guia).
    return pedido.inicio_vigencia + relativedelta(months=pedido.vigencia_meses) - timedelta(days=1)


def _data(d: date, extras: dict) -> str:
    return d.strftime("%Y/%m/%d") if extras.get("data_formato") == "barra" else d.isoformat()


def _coberturas(pedido: PedidoCotacao, extras: dict) -> dict:
    aluguel = pedido.valor_aluguel
    valores = {
        "valorAluguel": aluguel,
        "valorCondominio": pedido.valor_condominio,
        "valorIptu": pedido.valor_iptu,
        "valorAgua": pedido.valor_agua,
        "valorLuz": pedido.valor_energia,
        "valorGas": pedido.valor_gas,
        # Coberturas opcionais: na Too o valor é igual ao aluguel ou zero.
        "valorDanosAoImovel": aluguel if pedido.cob_danos_imovel else Decimal(0),
        "valorDanosAMoveis": Decimal(0),
        "valorMultasContratuais": aluguel if pedido.cob_multa_contratual else Decimal(0),
        "valorPinturaExterna": Decimal(0),
        "valorPinturaInterna": aluguel if pedido.cob_pintura_interna else Decimal(0),
    }
    omitir = extras.get("encargos_zerados") == "omitir"
    return {k: _numero(v) for k, v in valores.items() if not (omitir and k != "valorAluguel" and not v)}


def validar_pedido(pedido: PedidoCotacao) -> str | None:
    """Regras do produto que a Too recusaria; devolve o motivo (o card mostra como Recusada)."""
    if len(pedido.cpf) != 11:
        return "A Too cota fiança locatícia só para pretendente pessoa física."
    if pedido.indice_reajuste not in INDICES:
        return (f"A Too não aceita o índice {pedido.indice_reajuste}. Aceitos: "
                f"{', '.join(INDICES)}.")
    if pedido.multiplo_garantia not in PERIODOS_INDENITARIOS:
        return (f"A Too aceita garantia de {', '.join(map(str, PERIODOS_INDENITARIOS))} vezes o valor mensal "
                f"(pedido: {pedido.multiplo_garantia}x). Use \"Alterar e cotar\" para mudar só na Too.")
    if not VIGENCIA_MIN <= pedido.vigencia_meses <= VIGENCIA_MAX:
        return f"A Too aceita contrato de {VIGENCIA_MIN} a {VIGENCIA_MAX} meses."
    if pedido.valor_aluguel < ALUGUEL_MIN:
        return "A Too exige aluguel de pelo menos R$ 200,00."
    if pedido.encargos_mensais > TOTAL_MAX:
        return "Na Too, aluguel mais encargos não pode passar de R$ 24.999,00."
    pequenos = [nome for nome, v in (("água", pedido.valor_agua), ("condomínio", pedido.valor_condominio),
                                     ("gás", pedido.valor_gas), ("IPTU", pedido.valor_iptu),
                                     ("energia", pedido.valor_energia)) if 0 < v < ENCARGO_MIN]
    if pequenos:
        return f"Na Too cada encargo informado deve ser de pelo menos R$ 15,00 ({', '.join(pequenos)})."
    return None


def _comissao(pedido: PedidoCotacao, extras: dict) -> float:
    pct = Decimal(pedido.comissao_pct or 0)
    if not COMISSAO_MIN <= pct <= COMISSAO_MAX:
        raise TooErro(f"Comissão da corretora na Too fora da faixa de {COMISSAO_MIN:.0f}% a {COMISSAO_MAX:.0f}% "
                      f"(informada: {pct:.2f}%). Ajuste em \"Alterar e cotar\" da Too ou em Financeiro > "
                      "Comissões e descontos.")
    if extras.get("comissao_formato") == "percentual":
        return float(pct)
    return float((pct / 100).quantize(Decimal("0.0001")))


def montar_ficha(pedido: PedidoCotacao, razao_social_corretor: str, extras: dict) -> dict:
    """Corpo do passo 1. Exige os dados do bloco "Dados exigidos pela Too"."""
    p = pedido.parametros(Seguradora.TOO)
    falta = formulario.faltando(p)
    if falta:
        raise TooErro("Faltam dados do pretendente exigidos pela Too: " + ", ".join(falta)
                      + ". Complete em \"Alterar e cotar\" da Too.")
    return {
        "cnpjCorretor": pedido.corretora_cnpj,
        "razaoSocialCorretor": razao_social_corretor,
        "pretendentes": [{
            "nome": pedido.nome,
            "cpf": pedido.cpf,
            "dataNascimento": _data(date.fromisoformat(p["data_nascimento"]), extras),
            "residiraImovel": True,
            "responsavelFinanceiroPeloImovel": True,
            "rendaFixaMensal": _numero(Decimal(p["renda_mensal"])),
            "vinculoEmpregaticio": p["vinculo"],
            "profissao": p["profissao"],
            "principal": True,
        }],
        "locacao": {
            "finalidadeLocacao": "Comercial" if pedido.finalidade == "COMERCIAL" else "Residencial",
            "cep": pedido.cep,
            "logradouro": pedido.logradouro,
            "numero": pedido.numero,
            "complemento": pedido.complemento or "",
            "bairro": pedido.bairro,
            "cidade": pedido.cidade,
            "uf": pedido.uf,
        },
        "coberturas": _coberturas(pedido, extras),
    }


def montar_cotacao(pedido: PedidoCotacao, numero_ficha: str, razao_social_corretor: str, extras: dict) -> dict:
    """Corpo do passo 5."""
    return {
        "cnpjCorretor": pedido.corretora_cnpj,
        "razaoSocialCorretor": razao_social_corretor,
        "numeroFicha": int(numero_ficha) if str(numero_ficha).isdigit() else numero_ficha,
        "inicioVigenciaContratoLocacao": _data(pedido.inicio_vigencia, extras),
        "finalVigenciaContratoLocacao": _data(_fim_contrato(pedido), extras),
        "indiceDeReajusteAluguel": INDICES[pedido.indice_reajuste],
        "periodoIndenitario": pedido.multiplo_garantia,
        "percentualComissao": _comissao(pedido, extras),
        "coberturas": _coberturas(pedido, extras),
    }


# ---------------- leitura das respostas ----------------

def ler_situacao(resp: Any) -> dict:
    """Situação da proposta (passo 4): código, descrição, motivo e biometria."""
    proposta = resp.get("proposta") if isinstance(resp, dict) and isinstance(resp.get("proposta"), dict) else resp
    proposta = proposta if isinstance(proposta, dict) else {}
    raiz = resp if isinstance(resp, dict) else {}
    status = proposta.get("status", raiz.get("status"))
    codigo, descricao = status, ""
    if isinstance(status, dict):
        codigo, descricao = status.get("codigo"), _texto(status)
    descricao = descricao or _texto(proposta.get("descricaoStatus") or raiz.get("descricaoStatus"))
    biometria = raiz.get("biometria") or proposta.get("biometria") or {}
    bio_status = biometria.get("status") if isinstance(biometria, dict) else None
    bio_codigo = bio_status.get("codigo") if isinstance(bio_status, dict) else bio_status
    return {
        "codigo": int(codigo) if str(codigo).isdigit() else None,
        "descricao": descricao,
        "motivo": _texto(proposta.get("motivo") or raiz.get("motivo")),
        "biometria": int(bio_codigo) if str(bio_codigo).isdigit() else None,
        "numero_apolice": _procurar(resp, ("numeroApolice",)),
    }


def ler_cotacao(resp: Any) -> dict:
    """Prêmio, parcelas e coberturas da cotação (formato da V1 publicada; a V2 ainda não tem especificação)."""
    condicoes = _procurar(resp, ("condicoesPagamento",)) or {}
    total = _decimal(_procurar(condicoes, ("premioBrutoTotal", "premioTotal")) if condicoes else None) \
        or _decimal(_procurar(resp, ("premioBrutoTotal", "premioTotal", "valorPremio", "premio")))
    liquido = _decimal(_procurar(condicoes, ("premioLiquido",)) if condicoes else None)
    coberturas = []
    for item in _procurar(resp, ("coberturas",)) or []:
        if not isinstance(item, dict) or str(item.get("contratada", "True")).lower() == "false":
            continue
        verba, periodo = _decimal(item.get("verba")), item.get("periodoIndenitario")
        lmi = verba * int(periodo) if verba is not None and str(periodo).isdigit() else verba
        coberturas.append(Cobertura(str(item.get("tipo") or "Cobertura"), lmi))
    parcelas = _inteiros(resp, "quantidadeParcelas")
    return {"numero": _procurar(resp, ("numeroCotacao",)), "total": total, "liquido": liquido,
            "coberturas": coberturas, "parcelas": max(parcelas) if parcelas else None}


def _erro_api(exc: ApiError) -> str:
    corpo = (exc.body or "").strip()
    try:  # a Too não publicou o formato de erro: mostra a mensagem, se houver, ou o JSON legível
        dados = json.loads(corpo)
        corpo = _texto(dados) or json.dumps(dados, ensure_ascii=False)
    except ValueError:
        pass
    return f"A Too respondeu HTTP {exc.status_code}" + (f": {corpo[:300]}" if corpo else ".")


# ---------------- adapter ----------------

class TooAdapter(SeguradoraAdapter):
    seguradora = Seguradora.TOO
    # Com client_id e client_secret na conexão da corretora, a Too deixa de ser simulada (registry.py).
    real_com_credencial = True
    comissao_faixa = (COMISSAO_MIN, COMISSAO_MAX)
    documento_rotulo = "Proposta da seguradora"

    def __init__(self, espera_analise: int | None = None, dormir=time.sleep):
        self._espera_analise = espera_analise
        self._dormir = dormir

    # ---- conexão ----

    def _client(self, cred: CredencialConexao) -> TooSegurosClient:
        if not (cred.client_id and cred.client_secret):
            raise TooErro("Conexão da Too sem client_id/client_secret (Cadastros > Corretoras > Conexões).")
        producao = cred.ambiente == "PRODUCAO"
        # Só homologação tem URL padrão; produção precisa estar no cadastro da seguradora.
        base_url = cred.base_url or (None if producao else UAT_URL)
        if not base_url:
            raise TooErro("URL de produção da Too não cadastrada (Cadastros > Seguradoras).")
        if not base_url.startswith("https://"):
            raise TooErro("A base URL da Too deve usar https://.")
        problema = problema_na_url_da_seguradora("TOO", base_url)
        if problema:
            raise TooErro(f"Base URL da Too recusada. {problema}")
        cfg = TooSegurosConfig(
            client_id=cred.client_id,
            client_secret=cred.client_secret,
            base_url=base_url,
            env="prod" if producao else "uat",
            token_path=cred.token_path or "/authentication",
            timeout_seconds=float(cred.timeout_segundos or 30),
            token_skew_seconds=cred.token_skew_segundos if cred.token_skew_segundos is not None else 300,
        )
        chave = (base_url, cfg.token_path, cred.client_id,
                 hashlib.sha256(cred.client_secret.encode()).hexdigest())
        with _tokens_lock:
            tokens = _tokens.get(chave)
            if tokens is None:
                tokens = _tokens[chave] = TokenProvider(cfg, session=requests.Session())
        headers = {"clientid": cred.client_id, "clientsecret": cred.client_secret}
        tenant = so_digitos(str((cred.extras or {}).get("x_tenant") or ""))
        if tenant:
            headers["X-Tenant"] = tenant
        return TooSegurosClient(cfg, token_provider=tokens, default_headers=headers)

    def _api(self, cred: CredencialConexao) -> TooFiancaApi:
        extras = cred.extras or {}
        return TooFiancaApi(self._client(cred),
                            rota_status_v3=extras.get("rota_status", "v3") != "sem_v3",
                            pdf_cotacao_post=extras.get("pdf_cotacao", "post") != "get")

    def testar_conexao(self, cred: CredencialConexao) -> str:
        api = self._api(cred)
        token = api.client.tokens.get_token()
        msg = f"Token obtido em {api.client.config.base_url} ({token.token_type}, scope={token.scope})."
        try:  # chamada de leitura, sem dado pessoal: confere os cabeçalhos clientid/clientsecret da API de fiança
            api.motivos_reanalise()
            msg += " API de fiança respondeu (motivos de reanálise)."
        except ApiError as exc:
            msg += f" API de fiança: HTTP {exc.status_code}."
        except requests.RequestException as exc:
            msg += f" API de fiança sem resposta ({type(exc).__name__})."
        return msg

    # ---- cotação ----

    def cotar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None) -> RespostaCotacao:
        if credencial is None:
            raise TooErro("Corretora sem conexão cadastrada para a Too Seguros.")
        motivo = validar_pedido(pedido)
        if motivo:
            return RespostaCotacao(self.seguradora, StatusResultado.RECUSADA, mensagem=motivo)
        extras = credencial.extras or {}
        razao = str(extras.get("razao_social_corretor") or pedido.corretora_razao_social or "")
        ficha = montar_ficha(pedido, razao, extras)
        _comissao(pedido, extras)  # confere a comissão antes de abrir a ficha na Too
        api = self._api(credencial)
        return self._tratar(credencial, lambda: self._abrir_e_acompanhar(api, pedido, ficha, razao, extras))

    def consultar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None,
                  protocolo: str | None) -> RespostaCotacao:
        if not protocolo:
            return self.cotar(pedido, credencial)
        if credencial is None:
            raise TooErro("Corretora sem conexão cadastrada para a Too Seguros.")
        extras = credencial.extras or {}
        razao = str(extras.get("razao_social_corretor") or pedido.corretora_razao_social or "")
        api = self._api(credencial)
        numero = protocolo.split("/")[0]
        return self._tratar(credencial, lambda: self._decidir(api, pedido, numero, razao, extras,
                                                              api.situacao(pedido.cpf, numero)))

    def _tratar(self, cred: CredencialConexao, chamada) -> RespostaCotacao:
        """Erros técnicos com mensagem clara (o serviço transforma a exceção em ERRO no card)."""
        try:
            return chamada()
        except ApiError as exc:
            raise TooErro(self._com_horario(cred, _erro_api(exc), exc.status_code >= 500)) from exc
        except AuthenticationError as exc:
            raise TooErro(self._com_horario(cred, f"Autenticação recusada pela Too: {exc}",
                                            (exc.status_code or 500) >= 500)) from exc
        except requests.RequestException as exc:
            raise TooErro(self._com_horario(cred, f"Sem resposta da Too ({type(exc).__name__}).", True)) from exc

    @staticmethod
    def _com_horario(cred: CredencialConexao, msg: str, indisponivel: bool) -> str:
        if indisponivel and cred.ambiente != "PRODUCAO" and _fora_do_horario_uat():
            return f"{msg} {HORARIO_UAT}"
        return msg

    def _abrir_e_acompanhar(self, api: TooFiancaApi, pedido: PedidoCotacao, ficha: dict, razao: str,
                            extras: dict) -> RespostaCotacao:
        resp = api.registrar_ficha(ficha)
        numero = _procurar(resp, ("numeroProposta", "numeroFicha", "numero")) if isinstance(resp, (dict, list)) \
            else resp
        if numero in (None, "") or not str(numero).strip().isdigit():
            raise TooErro("A Too registrou a ficha, mas não devolveu o número da proposta.")
        numero = str(numero).strip()
        api.analisar(pedido.cpf, numero)
        espera = self._espera_analise
        if espera is None:
            espera = int(extras.get("espera_analise_segundos", ESPERA_ANALISE_PADRAO) or 0)
        limite = time.monotonic() + espera
        situacao = api.situacao(pedido.cpf, numero)
        while time.monotonic() < limite and ler_situacao(situacao)["codigo"] in EM_ANDAMENTO:
            self._dormir(INTERVALO_SITUACAO)
            situacao = api.situacao(pedido.cpf, numero)
        return self._decidir(api, pedido, numero, razao, extras, situacao)

    def _decidir(self, api: TooFiancaApi, pedido: PedidoCotacao, numero: str, razao: str, extras: dict,
                 situacao: Any) -> RespostaCotacao:
        s = ler_situacao(situacao)
        codigo, rotulo = s["codigo"], s["descricao"] or f"situação {s['codigo']}"
        bruta = {"proposta": numero, "situacao": situacao}
        if codigo in (APROVADA, PRE_APROVADA):
            return self._cotar_aprovada(api, pedido, numero, razao, extras, s, bruta)
        if codigo in RECUSADAS:
            msg = RECUSADAS[codigo] + (f" Motivo: {s['motivo']}" if s["motivo"] else "")
            if codigo in (6, 15):
                msg += " Dá para pedir reanálise à Too (até 2 vezes)."
            return RespostaCotacao(self.seguradora, StatusResultado.RECUSADA, protocolo=numero,
                                   mensagem=msg[:500], resposta_bruta=bruta)
        if codigo == PENDENCIADA:
            msg = ("Análise pendenciada pela mesa de crédito da Too"
                   + (f": {s['motivo']}" if s["motivo"] else "") + ". Envie o documento pedido à Too; o portal "
                   "continua acompanhando.")
            return RespostaCotacao(self.seguradora, StatusResultado.EM_ANALISE, protocolo=numero,
                                   mensagem=msg[:500], resposta_bruta=bruta, reconsultar=True)
        if codigo in EM_EMISSAO:
            return RespostaCotacao(self.seguradora, StatusResultado.EM_ANALISE, protocolo=numero,
                                   mensagem=f"Proposta já em emissão na Too ({rotulo}).", resposta_bruta=bruta)
        return RespostaCotacao(self.seguradora, StatusResultado.EM_ANALISE, protocolo=numero,
                               mensagem=f"Em análise de crédito na Too ({rotulo}). A mesa de crédito responde em "
                                        "até 2 horas úteis; o portal consulta sozinho.",
                               resposta_bruta=bruta, reconsultar=True)

    def _cotar_aprovada(self, api: TooFiancaApi, pedido: PedidoCotacao, numero: str, razao: str, extras: dict,
                        s: dict, bruta: dict) -> RespostaCotacao:
        resp = api.cotar(montar_cotacao(pedido, numero, razao, extras))
        cot = ler_cotacao(resp)
        bruta["cotacao"] = resp
        if cot["numero"] not in (None, ""):
            try:
                formas = api.formas_pagamento(str(cot["numero"]))
                bruta["formas_pagamento"] = formas
                parcelas = _inteiros(formas, "quantidadeParcelas")
                if parcelas:
                    cot["parcelas"] = max(parcelas + ([cot["parcelas"]] if cot["parcelas"] else []))
            except ApiError:
                pass  # as formas de pagamento são complemento: a cotação vale sem elas
        total = cot["total"]
        if total is None:
            raise TooErro("A Too devolveu a cotação sem o valor do prêmio.")
        partes = ["Crédito aprovado pela Too." if s["codigo"] == APROVADA else "Crédito pré-aprovado pela Too."]
        if s["biometria"] != 3 and s["biometria"] != 1:
            partes.append("Antes de contratar, o locatário precisa fazer a biometria facial (link único, válido "
                          "por 30 dias, no PDF da cotação da Too)"
                          + (f"; situação da biometria: {BIOMETRIA[s['biometria']]}" if s["biometria"] in BIOMETRIA
                             else "") + ".")
        protocolo = f"{numero}/{cot['numero']}" if cot["numero"] not in (None, "") else numero
        return RespostaCotacao(
            self.seguradora, StatusResultado.ACEITA,
            premio_total=total,
            premio_mensal=(total / pedido.vigencia_meses).quantize(CENT, rounding=ROUND_HALF_UP),
            parcelas_max=cot["parcelas"],
            lmi_total=sum((c.lmi for c in cot["coberturas"] if c.lmi), Decimal(0)) or None,
            coberturas=cot["coberturas"],
            protocolo=protocolo,
            mensagem=" ".join(partes)[:500], resposta_bruta=bruta,
        )

    # ---- documento da seguradora ----

    def documento_proposta(self, pedido: PedidoCotacao, credencial: CredencialConexao | None,
                           protocolo: str | None, resposta_bruta: dict | None) -> DocumentoSeguradora:
        """PDF da cotação da Too (passo 6.1, com o link e o QR Code da biometria facial). Depois da contratação
        (passo 7, ainda por ligar à tela) a Too gera também o PDF da proposta (passo 8): ele é usado quando a
        resposta guardada marcar `proposta_atualizada`."""
        if credencial is None:
            raise TooErro("Corretora sem conexão cadastrada para a Too Seguros.")
        numero, _, cotacao = (protocolo or "").partition("/")
        if not numero:
            raise TooErro("Cotação sem o número da proposta da Too; não há documento a baixar.")
        api = self._api(credencial)
        bruta = resposta_bruta if isinstance(resposta_bruta, dict) else {}
        if bruta.get("proposta_atualizada"):
            chamada, tipo, nome = (lambda: api.pdf_proposta(pedido.cpf, numero)), "Proposta", f"proposta-{numero}"
        elif cotacao:
            corpo = {"numeroFicha": int(numero) if numero.isdigit() else numero,
                     "formaPagamento": {"tipoPagamento": 1, "tipoEntrada": 2,
                                        "opcaoParcelamento": [{"tipoOpcaoParcelamento": 1, "quantidadeParcelas": 1}]}}
            chamada, tipo, nome = (lambda: api.pdf_cotacao(cotacao, corpo)), "Cotação", f"cotacao-{cotacao}"
        else:
            raise TooErro("A Too ainda não cotou esta proposta (crédito em análise): não há documento a baixar.")
        conteudo = self._tratar(credencial, chamada)
        try:
            pdf = extrair_pdf(conteudo)
        except ValueError as exc:
            raise TooErro(str(exc)) from None
        return DocumentoSeguradora(nome_arquivo=f"too-{nome}.pdf", conteudo=pdf,
                                   descricao=f"{tipo} da Too Seguros nº {cotacao or numero}")
