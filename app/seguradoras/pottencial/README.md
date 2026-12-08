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

## Testes reais na homologação (08/12/2026)

Feitos com as credenciais de homologação e os CPFs fictícios enviados pela Pottencial (guardados no e-mail
da seguradora; não entram no repositório).

- Token e lista de planos (`basic`, `complete`, `traditional`): funcionam, sem corpo na autenticação.
- CPF aprovado: `PendingBiometry`, com prêmio e coberturas; o portal mostra como Aceita.
- Comissão em fração confirmada (0.11 = 11%) e **obrigatória** (400 se faltar).
- Estipulante: agente `PolicyOwner` com o CNPJ de teste, aceito.
- CPF reprovado: HTTP 422 genérico, sem cotação criada; o portal mostra como Recusada.
- CPF de menor de idade: aceito na cotação; a recusa deve vir na biometria.
- Tempo de resposta da criação: 40 a 52 s. O adapter espera no mínimo 90 s.

Extras da conexão usados no teste:

    {"estipulante_cnpj": "<CNPJ de teste>", "comissao_por_multiplo": {"12": 11, "15": 12, "18": 15, "24": 20, "30": 25}}

## A confirmar com a Pottencial

- Se todo HTTP 422 na criação da cotação é recusa cadastral.
- Unidade do desconto e do agravo (o portal envia em pontos percentuais, 5% = 5.0; ainda não testado).
- Validade do token (`expires_in`) e limite de chamadas.
- Em produção, se o estipulante é sempre a imobiliária da cotação (Extras `"estipulante_cnpj": "ADMINISTRADORA"`).
