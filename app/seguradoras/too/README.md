# Too Seguros

- `adapter.py`: cotação de Fiança Locatícia V2: ficha → análise de crédito → situação → cotação → formas de
  pagamento. Recusas de produto, consulta periódica e as opções da conexão para as divergências da
  documentação estão explicadas no início do arquivo.
- `api.py`: uma função por passo do guia de homologação (inclusive contratação, apólice e boletos, ainda não
  ligados à tela).
- `formulario.py`: bloco "Dados exigidos pela Too" da cotação e campos da Too na tela de conexões.
- `cliente/`: client HTTP (token em cache, nova tentativa em 429/5xx só em GET/PUT, renovação em 401,
  cabeçalhos `clientid`/`clientsecret`/`X-Tenant`).
- `referencia/api/openapi-v1.yaml`: especificação pública V1 (a V2 ainda não foi publicada). Daqui sai o formato
  da resposta da cotação.
- `referencia/too-seguros-client/`: protótipo original do client, fora dos testes do portal.

Roteiro dos testes de homologação: `docs/guia-testes-homologacao-fianca-too-v2.md`. Detalhes de conexão:
`docs/DOCUMENTACAO_TECNICA.md`, seção 6.1.
