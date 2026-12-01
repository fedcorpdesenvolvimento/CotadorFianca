# Pottencial — Fiança Locatícia (Seguro Aluguel)

Fonte: portal do desenvolvedor, https://developers.pottencial.com.br (API "Fiança Locatícia (Aluguel)").
A especificação pública está em `referencia/openapi-fianca-locaticia.json` (baixada em 01/12/2026).

| Ambiente | Endereço |
| --- | --- |
| Homologação | `https://api-hml.pottencial.com.br` |
| Produção | `https://api.pottencial.com.br` |

## Autenticação

1. `POST /oauth/v3/access-token` com `Authorization: Basic base64(client_id:client_secret)`; a resposta
   (HTTP 201) traz o `access_token`.
2. As demais chamadas levam os cabeçalhos `client_id` e `access_token`.

As credenciais são pedidas pelo formulário oficial da Pottencial e são diferentes em cada ambiente.

## O que já está programado

| Operação | Caminho | Onde |
| --- | --- | --- |
| Solicitar cotação | `POST /insurance/v1/fianca-locaticia/quotes` | `adapter.py`, `cotar` |
| Consultar cotação | `GET /insurance/v1/fianca-locaticia/quotes/{quote_id}` | `adapter.py`, `consultar` |
| Consultar planos (teste de conexão) | `GET /riskobject/v1/products/fianca-locaticia/plans` | `adapter.py`, `testar_conexao` |

Regras do guia aplicadas: a cotação começa no plano tradicional; cada cobertura vai com a importância
segurada (valor mensal x múltiplo); o locatário é o tomador; desconto e agravo não vão juntos.

## Ainda não programado (próximas etapas do fluxo da Pottencial)

Atualizar cotação (segurado, beneficiário, plano e pagamento), biometria facial do locatário, carta de
aprovação ou recusa, reanálise, minuta, simulador de pagamento, proposta, emissão e renovação.

## A confirmar com a Pottencial no primeiro teste real

- Unidade dos percentuais: o portal envia desconto e agravo em pontos percentuais (5% = 5.0) e a
  comissão em fração (10% = 0.1), como nos exemplos do guia.
- Se o endereço do locatário pode ser o do imóvel em análise (o portal não tem outro).
- Se a autenticação pede corpo na chamada (a coleção Postman publicada não envia nenhum).
- Validade do token (`expires_in`) e limite de chamadas.
