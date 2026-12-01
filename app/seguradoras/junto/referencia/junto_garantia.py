"""
Integração Junto Seguros — Seguro Garantia (API Guarantee v2)
Fluxo para multicálculo: tomador -> limites/taxas -> segurado -> cotação -> minuta -> emissão.

ATENÇÃO
- Os NOMES DOS CAMPOS (camelCase) vêm do schema da API v2 da Junto.
- Das ROTAS, só POST /guarantee/api/v2/insured foi confirmada. As demais
  estão em ENDPOINTS, marcadas "CONFIRMAR", e precisam ser conferidas no
  Swagger da Junto antes de ir para produção.
- Autenticação: ajuste _get_token() conforme as credenciais que a Junto
  liberou para a sua corretora.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

import requests

# ----------------------------------------------------------------------------
# Configuração
# ----------------------------------------------------------------------------
BASE_URL = "https://api.juntoseguros.com"  # CONFIRMAR (sandbox x produção)

ENDPOINTS = {
    # Tomador
    "policyholder_get":        "GET  /guarantee/api/v2/policyholders/{federal_id}",              # CONFIRMAR
    "policyholder_create":     "POST /guarantee/api/v2/policyholders",                           # CONFIRMAR
    "policyholder_limits":     "GET  /guarantee/api/v2/policyholders/{federal_id}/limits",       # CONFIRMAR
    "policyholder_modalities": "GET  /guarantee/api/v2/policyholders/{federal_id}/modalities",   # CONFIRMAR
    "policyholder_rates":      "GET  /guarantee/api/v2/policyholders/{federal_id}/modalities/{modality_id}/rates",  # CONFIRMAR
    # Segurado
    "insured_list":            "GET  /guarantee/api/v2/insured",                                 # CONFIRMAR
    "insured_create":          "POST /guarantee/api/v2/insured",                                 # confirmada
    # Cotação tradicional
    "traditional_create":      "POST /guarantee/api/v2/quotations/traditional",                  # CONFIRMAR
    "traditional_get":         "GET  /guarantee/api/v2/quotations/traditional/{id}",             # CONFIRMAR
    "traditional_draft":       "PUT  /guarantee/api/v2/quotations/traditional/{id}/draft",       # CONFIRMAR
    "traditional_issue":       "POST /guarantee/api/v2/quotations/traditional/{id}/issue",       # CONFIRMAR
}

INSURED_TYPE_PUBLICA = 8
INSURED_TYPE_PRIVADA = 9


class JuntoError(Exception):
    def __init__(self, status: int, body: Any, step: str):
        super().__init__(f"[{step}] HTTP {status}: {body}")
        self.status, self.body, self.step = status, body, step


def so_digitos(doc: str) -> str:
    return re.sub(r"\D", "", doc or "")


# ----------------------------------------------------------------------------
# Modelos de entrada
# ----------------------------------------------------------------------------
@dataclass
class Endereco:
    street: str
    city: str
    state: str          # UF, ex.: "SP"
    zip_code: str
    complement: Optional[str] = None


@dataclass
class Segurado:
    federal_id: str     # CNPJ
    name: str
    insured_type: int   # 8 pública | 9 privada
    address: Endereco
    email: Optional[str] = None
    phone: Optional[str] = None


@dataclass
class PedidoCotacao:
    tomador_cnpj: str
    segurado: Segurado
    modality_id: int
    insured_amount: float
    duration_start: datetime
    duration_days: int
    public_notice_or_contract: str          # nº do edital/contrato
    sub_modality_id: Optional[int] = None   # ex.: licitante
    adicional_trabalhista: bool = False
    agravo_cobertura_50: bool = False
    contatos_apolice: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------------
# Cliente HTTP
# ----------------------------------------------------------------------------
class JuntoClient:
    def __init__(self, client_id: str, client_secret: str, base_url: str = BASE_URL, timeout: int = 30):
        self.base_url = base_url.rstrip("/")
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout = timeout
        self._token: Optional[str] = None
        self._token_exp = 0.0
        self.s = requests.Session()

    # --- auth (AJUSTAR conforme credenciais da Junto) ---
    def _get_token(self) -> str:
        if self._token and time.time() < self._token_exp - 60:
            return self._token
        r = self.s.post(
            f"{self.base_url}/oauth/token",  # CONFIRMAR
            data={"grant_type": "client_credentials",
                  "client_id": self.client_id, "client_secret": self.client_secret},
            timeout=self.timeout,
        )
        if r.status_code >= 400:
            raise JuntoError(r.status_code, r.text, "auth")
        data = r.json()
        self._token = data["access_token"]
        self._token_exp = time.time() + int(data.get("expires_in", 3600))
        return self._token

    def _call(self, key: str, *, path_params: dict | None = None,
              params: dict | None = None, json: dict | None = None) -> Any:
        method, path = ENDPOINTS[key].split(maxsplit=1)
        url = self.base_url + path.format(**(path_params or {}))
        r = self.s.request(
            method, url, params=params, json=json, timeout=self.timeout,
            headers={"Authorization": f"Bearer {self._get_token()}"},
        )
        if r.status_code == 404 and method == "GET":
            return None
        if r.status_code >= 400:
            try:
                body = r.json()
            except ValueError:
                body = r.text
            raise JuntoError(r.status_code, body, key)
        return r.json() if r.content else None

    # ------------------------------------------------------------------
    # PASSO 1/2 — Tomador
    # ------------------------------------------------------------------
    def obter_ou_cadastrar_tomador(self, cnpj: str) -> dict:
        cnpj = so_digitos(cnpj)
        if len(cnpj) != 14:
            raise ValueError("Junto aceita apenas tomador PJ (CNPJ com 14 dígitos).")
        tomador = self._call("policyholder_get", path_params={"federal_id": cnpj})
        if tomador:
            return tomador
        self._call("policyholder_create", json={"federalId": cnpj})
        return self._call("policyholder_get", path_params={"federal_id": cnpj}) or {"federalId": cnpj}

    # ------------------------------------------------------------------
    # PASSO 3 — Limites, modalidades e taxa
    # ------------------------------------------------------------------
    def limites(self, cnpj: str) -> Any:
        return self._call("policyholder_limits", path_params={"federal_id": so_digitos(cnpj)})

    def modalidades(self, cnpj: str) -> Any:
        return self._call("policyholder_modalities", path_params={"federal_id": so_digitos(cnpj)})

    def taxa(self, cnpj: str, modality_id: int) -> Any:
        return self._call("policyholder_rates",
                          path_params={"federal_id": so_digitos(cnpj), "modality_id": modality_id})

    # ------------------------------------------------------------------
    # PASSO 4 — Segurado
    # ------------------------------------------------------------------
    def obter_ou_cadastrar_segurado(self, seg: Segurado) -> dict:
        fid = so_digitos(seg.federal_id)
        existentes = self._call("insured_list", params={"federalId": fid})
        if existentes:
            lista = existentes.get("data", existentes) if isinstance(existentes, dict) else existentes
            if lista:
                return lista[0]
        body = {
            "federalId": fid,
            "name": seg.name,
            "insuredType": seg.insured_type,
            "email": seg.email,
            "phone": seg.phone,
            "address": {
                "street": seg.address.street,
                "city": seg.address.city,
                "state": seg.address.state,
                "zipCode": so_digitos(seg.address.zip_code),
                "addressComplement": seg.address.complement,
            },
        }
        # Obs.: segurado novo nasce com status "Pendente" e é liberado manualmente pela Junto.
        return self._call("insured_create", json=body)

    # ------------------------------------------------------------------
    # PASSO 5 — Cotação
    # ------------------------------------------------------------------
    def criar_cotacao(self, p: PedidoCotacao) -> dict:
        body = {
            "policyholderFederalId": so_digitos(p.tomador_cnpj),
            "modalityId": p.modality_id,
            "subModalityId": p.sub_modality_id,
            "insuredAmount": round(p.insured_amount, 2),
            "durationStart": p.duration_start.strftime("%Y-%m-%dT00:00:00"),
            "durationDays": p.duration_days,
            "additionGuarantee": {
                "isAdditionalLabor": p.adicional_trabalhista,
                "isAggravateCoverage50": p.agravo_cobertura_50,
            },
        }
        return self._call("traditional_create", json=body)

    def consultar_cotacao(self, quote_id: int) -> dict:
        return self._call("traditional_get", path_params={"id": quote_id})

    # ------------------------------------------------------------------
    # PASSO 6 — Minuta
    # ------------------------------------------------------------------
    def gerar_minuta(self, quote_id: int, p: PedidoCotacao, segurado: dict) -> dict:
        body = {
            "publicNoticeOrContract": p.public_notice_or_contract,
            "insured": {
                "federalId": so_digitos(p.segurado.federal_id),
                "insuredId": segurado.get("insuredId") or segurado.get("id"),
                "insuredAddressId": segurado.get("insuredAddressId") or segurado.get("addressId"),
            },
            "policyContacts": p.contatos_apolice or None,
            "isForceDraftUrl": True,
        }
        return self._call("traditional_draft", path_params={"id": quote_id}, json=body)

    # ------------------------------------------------------------------
    # PASSO 7 — Emissão (irreversível: só chame após aceite do cliente)
    # ------------------------------------------------------------------
    def emitir(self, quote_id: int, aguardar: bool = True, max_tentativas: int = 20) -> dict:
        self._call("traditional_issue", path_params={"id": quote_id})
        if not aguardar:
            return {"id": quote_id, "status": "solicitada"}
        for _ in range(max_tentativas):
            q = self.consultar_cotacao(quote_id)
            if q and str(q.get("status", "")).lower() in {"issued", "emitida"}:  # CONFIRMAR valores
                return q
            time.sleep(3)
        return {"id": quote_id, "status": "pendente", "detalhe": "emissão não confirmada no tempo limite"}


# ----------------------------------------------------------------------------
# Orquestração para o multicálculo (passos 1 a 6; emissão fica separada)
# ----------------------------------------------------------------------------
def cotar_junto(client: JuntoClient, p: PedidoCotacao) -> dict:
    """Retorna um dicionário padronizado para comparar com outras seguradoras."""
    resultado = {"seguradora": "Junto", "ok": False}
    try:
        client.obter_ou_cadastrar_tomador(p.tomador_cnpj)

        taxa = client.taxa(p.tomador_cnpj, p.modality_id)
        resultado["taxa_limite"] = taxa
        # TODO: se o limite disponível < p.insured_amount, interrompa aqui
        #       e marque "necessita análise de subscrição".

        segurado = client.obter_ou_cadastrar_segurado(p.segurado)
        cot = client.criar_cotacao(p)
        quote_id = cot.get("id") or cot.get("quotationId")
        resultado.update({"quote_id": quote_id, "cotacao": cot,
                          "premio": cot.get("totalPremium") or cot.get("premium")})  # CONFIRMAR campo

        minuta = client.gerar_minuta(quote_id, p, segurado)
        resultado["minuta_url"] = (minuta or {}).get("draftUrl") or (minuta or {}).get("url")  # CONFIRMAR
        resultado["ok"] = True
    except JuntoError as e:
        resultado.update({"erro_etapa": e.step, "erro_status": e.status, "erro": e.body})
    except ValueError as e:
        resultado.update({"erro_etapa": "validacao", "erro": str(e)})
    return resultado


if __name__ == "__main__":
    cli = JuntoClient(client_id="SEU_CLIENT_ID", client_secret="SEU_SECRET")
    pedido = PedidoCotacao(
        tomador_cnpj="00.000.000/0001-00",
        segurado=Segurado(
            federal_id="00.000.000/0001-00", name="Prefeitura Exemplo",
            insured_type=INSURED_TYPE_PUBLICA,
            address=Endereco("Rua Exemplo, 100", "São Paulo", "SP", "01000-000"),
        ),
        modality_id=0,            # pegue em client.modalidades(cnpj)
        sub_modality_id=None,
        insured_amount=100_000.00,
        duration_start=datetime(2026, 12, 1),
        duration_days=365,
        public_notice_or_contract="Contrato 123/2026",
    )
    print(cotar_junto(cli, pedido))
    # Depois do aceite do cliente:
    # cli.emitir(quote_id)
