# Seguradoras

Uma pasta por seguradora. Tudo o que diz respeito ao relacionamento com ela fica ali: o adapter
(`adapter.py`), o client HTTP e o material de referência (`referencia/`: especificações, protótipos,
exemplos). Senhas e chaves nunca entram aqui; ficam no `.env` ou criptografadas no banco.

| Pasta | Seguradora | Situação |
| --- | --- | --- |
| `pottencial/` | Pottencial | Cotação e consulta programadas; falta receber client_id e client_secret de homologação |
| `too/` | Too Seguros | Autenticação pronta; falta a especificação dos endpoints de fiança |
| `junto/` | Junto Seguros | Conector MCP ligado; a Junto não tem operação de cotação para Fiança Locatícia |
| `porto/` | Porto Seguro | Aguardando documentação da API |
| `tokio/` | Tokio Marine | Aguardando documentação da API |
| `allianz/` | Allianz | Aguardando documentação da API |

Na raiz ficam só as peças comuns: `base.py` (contrato `PedidoCotacao` -> `RespostaCotacao`),
`registry.py` (escolhe simulado ou real) e `mock.py` (simulador).
