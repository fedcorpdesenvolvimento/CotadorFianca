"""Chamadas da API de Fiança Locatícia V2 da Too Seguros (roteiro em docs/guia-testes-homologacao-fianca-too-v2.md).

Uma função por passo do guia, sem regra de negócio: a tradução do pedido do portal fica no adapter. Os pontos
em que a documentação da Too diverge (rota da situação com ou sem /v3, PDF da cotação por GET ou POST) são
escolhidos pelos Extras da conexão, para a homologação poder testar as duas formas sem mexer no código.

POST nunca é repetido automaticamente (o client só repete GET/PUT em 429/5xx): registrar a ficha ou transmitir
a proposta duas vezes criaria duplicidade na Too.
"""

from __future__ import annotations

from typing import Any

from .cliente import TooSegurosClient


class TooFiancaApi:
    def __init__(self, client: TooSegurosClient, rota_status_v3: bool = True, pdf_cotacao_post: bool = True):
        self.client = client
        self.rota_status_v3 = rota_status_v3
        self.pdf_cotacao_post = pdf_cotacao_post

    # ---- crédito (passos 1 a 4 e 16) ----

    def registrar_ficha(self, ficha: dict) -> Any:                               # passo 1
        return self.client.post("/fianca/proposta/ficha", json=ficha)

    def anexar_documento(self, numero_proposta: str, cpf: str, nome_arquivo: str, conteudo: bytes,
                         tipo_documento: int, descricao: str) -> Any:            # passo 2
        return self.client.post(
            f"/fianca/proposta/{numero_proposta}/proponentes/{cpf}/documentos",
            files={"anexo": (nome_arquivo, conteudo)},
            data={"tipoDocumento": str(tipo_documento), "descricao": descricao},
        )

    def analisar(self, cpf: str, numero_proposta: str) -> Any:                   # passo 3
        return self.client.post(f"/fianca/credito/{cpf}/{numero_proposta}/analisar")

    def atualizar_dados_basicos(self, numero_ficha: str, ficha: dict) -> Any:    # passo 3.1
        return self.client.put(f"/fianca/proposta/ficha/{numero_ficha}/dados-basicos", json=ficha)

    def motivos_reanalise(self) -> Any:                                           # passo 3.2
        return self.client.get("/fianca/credito/motivos-reanalise")

    def solicitar_reanalise(self, cpf: str, numero_proposta: str, motivos: list[int],
                            observacoes: str | None = None) -> Any:               # passo 3.3
        corpo: dict = {"motivosReanalise": motivos}
        if observacoes:
            corpo["observacoes"] = observacoes
        return self.client.post(f"/fianca/credito/{cpf}/{numero_proposta}/solicitar-reanalise", json=corpo)

    def situacao(self, cpf: str, numero_proposta: str) -> Any:                   # passo 4
        prefixo = "/fianca/proposta/v3" if self.rota_status_v3 else "/fianca/proposta"
        return self.client.get(f"{prefixo}/{cpf}/status/{numero_proposta}")

    def carta_parecer(self, cpf: str, numero_proposta: str) -> Any:              # passo 4.1
        return self.client.get(f"/fianca/credito/{cpf}/{numero_proposta}/parecer")

    def resolver_pendencia(self, cpf: str, numero_proposta: str, observacoes: str) -> Any:  # passo 16
        return self.client.post(f"/fianca/credito/{cpf}/{numero_proposta}/resolver-pendencia",
                                json={"Observacoes": observacoes})

    # ---- cotação (passos 5 a 6.1) ----

    def cotar(self, corpo: dict) -> Any:                                          # passo 5
        return self.client.post("/fianca/proposta/cotacao", json=corpo)

    def formas_pagamento(self, numero_cotacao: str) -> Any:                       # passo 6
        return self.client.get(f"/fianca/proposta/formaspagamento/{numero_cotacao}")

    def pdf_cotacao(self, numero_cotacao: str, corpo: dict | None = None) -> bytes:  # passo 6.1
        """Conteúdo cru (PDF ou JSON com o PDF em Base64, conforme o guia)."""
        caminho = f"/fianca/proposta/cotacao/{numero_cotacao}/pdf"
        if self.pdf_cotacao_post:
            return self.client.baixar("POST", caminho, json=corpo or {}).content
        return self.client.baixar("GET", caminho).content

    # ---- contratação e emissão (passos 7 a 9) ----

    def atualizar_proposta(self, numero_proposta: str, corpo: dict) -> Any:      # passo 7
        return self.client.put(f"/fianca/proposta/ficha/{numero_proposta}", json=corpo)

    def pdf_proposta(self, cpf: str, numero_proposta: str) -> bytes:             # passo 8
        return self.client.baixar("GET", f"/fianca/proposta/{cpf}/{numero_proposta}/pdf").content

    def transmitir(self, numero_proposta: str) -> Any:                            # passo 9
        return self.client.post(f"/fianca/proposta/{numero_proposta}/transmitir")

    # ---- apólice (passos 10 a 15) ----

    def apolice(self, numero_apolice: str) -> Any:                                # passo 10
        return self.client.get(f"/fianca/apolice/{numero_apolice}")

    def pdf_apolice(self, numero_apolice: str) -> Any:                            # passo 11
        return self.client.get(f"/fianca/apolice/{numero_apolice}/pdf")

    def endossos(self, numero_apolice: str) -> Any:                               # passo 12
        return self.client.get(f"/fianca/apolice/{numero_apolice}/endosso")

    def parcelas(self, numero_apolice: str) -> Any:                               # passo 13
        return self.client.get(f"/fianca/apolice/{numero_apolice}/parcelas")

    def boletos(self, numero_apolice: str) -> Any:                                # passo 14
        return self.client.get(f"/fianca/apolice/{numero_apolice}/boletos")

    def boleto(self, numero_apolice: str, numero_parcela: int) -> Any:            # passo 15
        return self.client.get(f"/fianca/apolice/{numero_apolice}/boleto/{numero_parcela}")
