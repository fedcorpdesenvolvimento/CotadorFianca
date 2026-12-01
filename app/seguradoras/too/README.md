# Too Seguros

- `adapter.py`: adapter do portal (autenticação pronta; cotação aguardando a especificação da Too).
- `cliente/`: client HTTP (token em cache, nova tentativa em 429/5xx, renovação em 401).
- `referencia/too-seguros-client/`: protótipo original do client, fora dos testes do portal.

Detalhes de conexão: `docs/DOCUMENTACAO_TECNICA.md`, seção 6.1.
