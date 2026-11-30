# too-seguros-client

Client Python para as APIs de seguro fiança da Too Seguros (OAuth 2.0 `client_credentials`).

## Instalação

```bash
pip install -r requirements.txt
cp .env.example .env   # preencha TOO_CLIENT_ID / TOO_CLIENT_SECRET
```

## Uso

```python
from too_seguros import TooSegurosClient

client = TooSegurosClient.from_env()          # lê TOO_* do ambiente
dados = client.get("/caminho/da/api")          # token obtido e renovado automaticamente
resp = client.post("/caminho/da/api", json={...})
```

- O token é cacheado em memória e renovado `TOO_TOKEN_SKEW_SECONDS` (padrão 300 s) antes de expirar.
- A Too devolve `expiresIn` e `expires_in` com valores diferentes; o client usa o menor.
- Em HTTP 401 o client renova o token e repete a chamada uma vez.
- GET/PUT/DELETE têm retry com backoff em 429/502/503/504. POST não é repetido automaticamente (evita emissão duplicada).

## Testes

```bash
pytest -q                       # testes unitários (sem rede)
python examples/smoke_uat.py    # obtém um token real em UAT
```
