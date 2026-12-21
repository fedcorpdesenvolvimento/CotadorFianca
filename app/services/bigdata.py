"""BigDataCorp (Plataforma de Dados): nome e data de nascimento do pretendente pelo CPF e cidade/UF pelo CEP.

- Pessoas:   POST {BASE}/pessoas    {"Datasets": "basic_data",   "q": "doc{CPF}"}
- Empresas:  POST {BASE}/empresas   {"Datasets": "basic_data",   "q": "doc{CNPJ}"}
- Endereços: POST {BASE}/enderecos  {"Datasets": "counties_map", "q": "zipcode{CEP}"}
  (este dataset devolve só município e UF — não traz logradouro nem bairro).

Autenticação pelos headers `AccessToken` e `TokenId` (variáveis BIGDATA_* do ambiente).
Cada consulta é cobrada pela BigData. Nada aqui loga CPF, nome ou tokens.
"""

from __future__ import annotations

from datetime import date

import requests

from ..config import get_settings
from ..enums import UFS

BASE_URL = "https://plataforma.bigdatacorp.com.br"
TIMEOUT = 20  # a consulta de CEP chegou a levar ~10 s em teste


class BigDataError(RuntimeError):
    pass


def configurada() -> bool:
    cfg = get_settings()
    return bool(cfg.bigdata_access_token and cfg.bigdata_token_id)


def _consultar(api: str, dataset: str, q: str) -> dict:
    """Primeiro item de `Result` (ou {}). Levanta BigDataError em falha de rede, HTTP ou status do dataset."""
    cfg = get_settings()
    if not configurada():
        raise BigDataError("BigData não configurada (BIGDATA_ACCESS_TOKEN / BIGDATA_TOKEN_ID).")
    try:
        resp = requests.post(
            f"{BASE_URL}/{api}", timeout=TIMEOUT, json={"Datasets": dataset, "q": q, "Limit": 1},
            headers={"AccessToken": cfg.bigdata_access_token, "TokenId": cfg.bigdata_token_id,
                     "Accept": "application/json"})
    except requests.RequestException as exc:
        raise BigDataError(f"Falha de rede na BigData ({type(exc).__name__}).") from exc
    if resp.status_code != 200:
        raise BigDataError(f"BigData respondeu HTTP {resp.status_code}.")
    try:
        dados = resp.json()
    except ValueError as exc:
        raise BigDataError("BigData devolveu resposta inválida.") from exc
    status = ((dados.get("Status") or {}).get(dataset) or [{}])[0]
    if status.get("Code", 0) != 0:
        raise BigDataError(f"BigData: {str(status.get('Message', 'erro'))[:200]} (código {status.get('Code')}).")
    resultado = dados.get("Result") or []
    return resultado[0] if resultado and isinstance(resultado[0], dict) else {}


def consultar_pessoa(cpf: str) -> dict | None:
    """{"nome", "situacao", "nascimento"} da pessoa, ou None se a BigData não tiver o CPF. `cpf` só com dígitos.
    "nascimento" vem como AAAA-MM-DD (ou "" se a BigData não informar)."""
    basico = _consultar("pessoas", "basic_data", f"doc{{{cpf}}}").get("BasicData") or {}
    # "Não encontrado" vem com status OK e BasicData praticamente vazio.
    if not basico.get("Name"):
        return None
    return {"nome": basico["Name"], "situacao": basico.get("TaxIdStatus") or "",
            "nascimento": _data(basico.get("BirthDate"))}


def _data(valor) -> str:
    """Data da BigData ("1985-12-10T00:00:00Z") como AAAA-MM-DD; vazia, inválida ou "0001-01-01" vira ""."""
    texto = str(valor or "")[:10]
    try:
        d = date.fromisoformat(texto)
    except ValueError:
        return ""
    return texto if 1900 <= d.year <= date.today().year else ""


def consultar_empresa(cnpj: str) -> dict | None:
    """{"nome", "situacao"} da empresa (razão social e situação cadastral), ou None. `cnpj` só com dígitos."""
    basico = _consultar("empresas", "basic_data", f"doc{{{cnpj}}}").get("BasicData") or {}
    if not basico.get("OfficialName"):
        return None
    return {"nome": basico["OfficialName"], "situacao": basico.get("TaxIdStatus") or ""}


def consultar_cep(cep: str) -> dict | None:
    """{"cidade", "uf"} do CEP, ou None se não encontrado. `cep` só com dígitos."""
    municipios = (_consultar("enderecos", "counties_map", f"zipcode{{{cep}}}").get("CountiesData") or {}).get("Counties") or []
    # A lista repete o município com o estado em formatos diferentes ("SP", "35"); vale o que traz a sigla.
    for m in municipios:
        if m.get("City") and m.get("State") in UFS:
            return {"cidade": m["City"], "uf": m["State"]}
    return None
