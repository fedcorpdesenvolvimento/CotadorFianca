# Manual simplificado – API de Fiança Locatícia V2 da Too Seguros

> Guia rápido para usar a API da Too no projeto **Fedcorp Fiança** (`08-PROJETO FIANCA`), no VS Code.
> Versão completa, com todos os payloads, cenários e divergências: `docs/guia-testes-homologacao-fianca-too-v2.md`.
> Escrito em 17/12/2026, a partir do guia V2 do projeto e do código em `app/seguradoras/too/`. O conteúdo do portal
> developers.tooseguros.com.br só abre logado e não foi relido nesta data.

---

## 1. O essencial em 30 segundos

| Item | Valor |
| --- | --- |
| Homologação (UAT) | `https://openapi-uat.tooseguros.com.br`, seg. a sex., 08:30–20:00 (Brasília) |
| Produção | `https://open-api.tooseguros.com.br`, 24x7 |
| Autenticação | OAuth 2.0 `client_credentials` em `POST /authentication` |
| Toda chamada de negócio | `Authorization: Bearer <token>` + `clientid` + `clientsecret` |
| Formato | JSON (anexos em `multipart/form-data`). PDFs voltam em Base64 dentro do JSON |
| Ordem do fluxo | Ficha → Análise de crédito → Cotação → Biometria → Proposta → Transmissão → Apólice |
| Suporte e credenciais | https://tooseguros.atlassian.net/servicedesk/customer/portal/23 |

---

## 2. Onde ficam as credenciais

- **No sistema (o que o portal usa):** Cadastros > Corretoras > Conexões > Too, campos **Client ID** e **Client secret**.
  Ficam no banco, criptografados com Fernet. Escolha também o **ambiente**: homologação ou produção.
- **Arquivos de credenciais da Too:** na pasta `Too/` do projeto, com valores de produção e de homologação. **Nunca copie esses
  valores para código, manuais ou commits.** A pasta `Too/` está no `.gitignore` e fica fora do repositório.
- **Para testes avulsos (scripts e Postman):** use as variáveis `TOO_ENV`, `TOO_BASE_URL`, `TOO_CLIENT_ID` e `TOO_CLIENT_SECRET`
  num `.env.uat` fora do Git.
- **Para o portal chamar a Too de verdade:** a corretora precisa ter Client ID e Client secret preenchidos.
  Sem isso, a Too fica em modo simulado (`SEGURADORAS_MODO=mock` / `SEGURADORAS_REAIS`, ver `app/config.py`).

---

## 3. Autenticação (gerar o token)

1. Monte `Basic base64(client_id:client_secret)`.
2. Faça `POST {base}/authentication` com `Content-Type: application/x-www-form-urlencoded` e o corpo `grant_type=client_credentials`.
3. A resposta traz `access_token`, `token_type` (`Bearer`) e `expires_in`. Não há refresh token: quando o token vencer, gere outro.

**PowerShell (terminal do VS Code):**

```powershell
$base   = 'https://openapi-uat.tooseguros.com.br'
$id     = $env:TOO_CLIENT_ID
$secret = $env:TOO_CLIENT_SECRET
$basic  = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("${id}:${secret}"))

$tok = Invoke-RestMethod -Method Post -Uri "$base/authentication" `
  -Headers @{ Authorization = "Basic $basic" } `
  -ContentType 'application/x-www-form-urlencoded' -Body 'grant_type=client_credentials'

$tok.access_token   # guarde: vale por expires_in segundos
```

**Erros comuns na autenticação:**

| Erro | Causa |
| --- | --- |
| `invalid_client` | O Basic está errado: confira o id e o secret, e se pertencem ao ambiente certo (UAT ou produção) |
| `unsupported_grant_type` | O corpo não está como `grant_type=client_credentials` |
| `invalid_scope` / `invalid_request` | Problema de escopo. Ver o ponto a confirmar nº 8 do guia |

---

## 4. Headers das chamadas de negócio

```powershell
$h = @{
  Authorization  = "Bearer $($tok.access_token)"
  clientid       = $id
  clientsecret   = $secret
  # 'X-Tenant'   = '<CNPJ da corretora>'   # só se a corretora tiver Assessor Digital (sem ele: erro A403)
}
```

O cliente do projeto envia também `Accept: application/json` e um `X-Correlation-Id` aleatório em cada chamada.

---

## 5. Fluxo resumido

```
0  POST /authentication ............................ token
1  POST /fianca/proposta/ficha ..................... registra a ficha (status 1) → guarde o nº da proposta
2  POST /fianca/proposta/{prop}/proponentes/{cpf}/documentos  (multipart, opcional)
3  POST /fianca/credito/{cpf}/{prop}/analisar ...... envia para a análise de crédito (sem corpo)
4  GET  /fianca/proposta/v3/{cpf}/status/{prop} ... consulta a situação até sair 16 ou 8 (ou 6/7)
5  POST /fianca/proposta/cotacao ................... cota (até 30 dias depois da aprovação) → nº da cotação
6  GET  /fianca/proposta/formaspagamento/{cot} ..... formas de pagamento
6.1     /fianca/proposta/cotacao/{cot}/pdf .......... PDF da cotação, com o link e o QR Code da biometria
   ── biometria facial do locatário (link único, válido por 30 dias) ──
7  PUT  /fianca/proposta/ficha/{prop} ............... completa a proposta (pagamento, contatos, proprietário)
8  GET  /fianca/proposta/{cpf}/{prop}/pdf ........... PDF da proposta
9  POST /fianca/proposta/{prop}/transmitir ......... emite (somente com status 8, e UMA única vez)
10 GET  /fianca/apolice/{apolice} ................... apólice, e depois /pdf, /endosso, /parcelas, /boletos e /boleto/{n}
```

**Caminhos alternativos:**

- **Reprovada (status 6):**
  1. Atualize os dados básicos: `PUT /fianca/proposta/ficha/{ficha}/dados-basicos`.
  2. Consulte os motivos: `GET /fianca/credito/motivos-reanalise`.
  3. Peça a reanálise: `POST /fianca/credito/{cpf}/{prop}/solicitar-reanalise`. São no máximo 2 reanálises.
- **Pendenciada (status 7):**
  1. Anexe o documento pedido (passo 2).
  2. Resolva a pendência: `POST /fianca/credito/{cpf}/{prop}/resolver-pendencia`.
- **Cancelamento de apólice:** não existe pela API. Abra um chamado no suporte.

---

## 6. Exemplo mínimo (PowerShell) – ficha, análise e situação

```powershell
$ficha = @{
  cnpjCorretor        = '<CNPJ da corretora>'
  razaoSocialCorretor = '<Razão social>'
  pretendentes = @(@{
    nome='Pretendente Teste'; cpf='<CPF de teste>'; dataNascimento='1985-12-10'
    residiraImovel=$true; responsavelFinanceiroPeloImovel=$true; principal=$true
    rendaFixaMensal=12500.24; vinculoEmpregaticio='Clt'; profissao='Analista'
  })
  locacao = @{ finalidadeLocacao='Residencial'; cep='01310100'; logradouro='Avenida Paulista'
               numero='1000'; bairro='Bela Vista'; cidade='São Paulo'; uf='SP' }
  coberturas = @{ valorAluguel=2500.00; valorCondominio=600.00; valorIptu=150.00
                  valorDanosAoImovel=2500.00; valorPinturaInterna=2500.00 }
} | ConvertTo-Json -Depth 5

$r = Invoke-RestMethod -Method Post -Uri "$base/fianca/proposta/ficha" -Headers $h `
       -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($ficha))
$r   # localize o número da proposta na resposta

$prop = '<numero da proposta>'; $cpf = '<CPF de teste>'
Invoke-RestMethod -Method Post -Uri "$base/fianca/credito/$cpf/$prop/analisar" -Headers $h
Invoke-RestMethod -Method Get  -Uri "$base/fianca/proposta/v3/$cpf/status/$prop" -Headers $h
```

**Em homologação:**
- **CEP em SP ou MG:** o crédito é aprovado automaticamente.
- **CEP em PE:** o crédito é reprovado.
- **Biometria aprovada:** só os 2 CPFs de teste da Too. Eles estão em `docs/guia-testes-homologacao-fianca-too-v2.privado.md`.

Os payloads completos de cotação (passo 5), PDF da cotação (6.1) e proposta (7) estão na seção 6 do guia completo.

---

## 7. Usando o código do projeto (Python)

A integração já está pronta em `app/seguradoras/too/`:

| Arquivo | Papel |
| --- | --- |
| `cliente/config.py` | `TooSegurosConfig`: URL, id, secret, timeout (`from_env()` lê as variáveis `TOO_*`) |
| `cliente/auth.py` | `TokenProvider`: gera e guarda o token em cache, renovando antes de vencer |
| `cliente/client.py` | `TooSegurosClient`: Bearer automático, renova o token e repete uma vez em caso de 401, retry só em GET/PUT |
| `api.py` | `TooFiancaApi`: um método por passo do fluxo (`registrar_ficha`, `analisar`, `situacao`, `cotar`…) |
| `adapter.py` | Regras de negócio, montagem dos payloads e integração com o portal (`cotar`, `consultar`, `testar_conexao`) |
| `formulario.py` | Campos da Too na tela de cotação e na tela de conexão |

**Script avulso (terminal do VS Code, com o venv ativo):**

```python
# python -m scripts.teste_too   (salve em scripts/teste_too.py; variáveis TOO_* no ambiente)
from app.seguradoras.too.cliente import TooSegurosClient
from app.seguradoras.too.api import TooFiancaApi
import os

client = TooSegurosClient.from_env()
client.default_headers.update({"clientid": os.environ["TOO_CLIENT_ID"],
                               "clientsecret": os.environ["TOO_CLIENT_SECRET"]})
api = TooFiancaApi(client, rota_status_v3=True, pdf_cotacao_post=True)

print(api.motivos_reanalise())          # teste rápido: se responder, o token e os headers estão ok
# r = api.registrar_ficha(ficha); api.analisar(cpf, prop); api.situacao(cpf, prop) ...
```

**Pelo portal:**
1. Em Cadastros > Corretoras > Conexões, cadastre a Too.
2. Clique em **Testar conexão**. Ele gera o token e chama os motivos de reanálise.
3. Faça uma cotação normalmente.

O adapter registra a ficha, pede a análise e espera alguns segundos. Se ainda estiver "Em análise", a consulta periódica acompanha o andamento pelo número da proposta.

**Extras da conexão (JSON):** servem para ajustar as divergências da documentação sem mexer no código.

```json
{"x_tenant": "", "rota_status": "v3", "pdf_cotacao": "post", "comissao_formato": "fracao",
 "data_formato": "iso", "encargos_zerados": "enviar", "espera_analise_segundos": 20}
```

**Debug e testes:**
- **Rodar e depurar:** use o F5 com "Fiança: rodar app (uvicorn --reload)".
- **Testes automáticos:** use o F5 com "Fiança: testes (pytest)", ou rode `pytest -q tests/test_too_client.py tests/test_too_cotacao.py`.

---

## 8. Regras que mais derrubam chamadas

- **Aluguel:** mínimo de R$ 200. Aluguel + encargos: até R$ 24.999.
- **Encargos** (água, condomínio, gás, IPTU, luz): mínimo de R$ 15 cada, quando informados.
- **Danos e pintura:** valor igual ao aluguel, ou 0.
- **Pretendentes:** de 1 a 4 pessoas físicas, sem CPF repetido. Pelo menos 1 responsável financeiro e pelo menos 1 morador.
- **Contrato:** de 4 a 60 meses.
- **Período indenitário:** 12, 15, 18, 24 ou 30.
- **Comissão:** de 10% a 40%.
- **Formatos:**
  - inteiros sem aspas;
  - valores com ponto decimal (`2500.00`);
  - CPF, CNPJ e CEP como texto, só com dígitos;
  - datas em `aaaa-mm-dd`.
- **Biometria:** sem biometria aprovada, os passos 7, 8 e 9 são recusados.
- **Transmissão:** só com status 8, e uma única vez. O projeto **nunca repete POST automaticamente**.

---

## 9. Status da proposta

| Código | Situação | Código | Situação |
| --- | --- | --- | --- |
| 1 | Criada | 10 | Emitida |
| 2 | Aguardando análise automática | 11 | Expirada |
| 5 | Em análise de crédito | 12 | Cancelada |
| 6 | Reprovada | 13 | Pagamento autorizado |
| 7 | Pendenciada | 14 | Pagamento não autorizado |
| 8 | **Aprovada** | 15 | Crédito reprovado I |
| 9 | Aguardando emissão | 16 | **Pré-aprovada**: falta a biometria |

**Biometria:** 1 não requerida · 2 pendente · 3 aprovada · 4 reprovada · 5 falha · 6 expirada.

---

## 10. Erros HTTP e o que fazer

| HTTP | Significado | Ação |
| --- | --- | --- |
| 400 / 422 | Payload inválido | Leia a mensagem: geralmente é uma regra da seção 8 ou um formato |
| 401 | Token ausente, vencido ou inválido | Gere um token novo (o cliente do projeto faz isso uma vez sozinho) |
| 403 / `A403` | Sem permissão, ou falta o `X-Tenant` | Confira se o produto está liberado para a corretora e se ela tem Assessor Digital |
| 429 | Limite de requisições | Espere e repita (o cliente repete GET e PUT com backoff) |
| 502/503/504 | Instabilidade da Too | Tente de novo mais tarde. Em UAT, confira o horário (seg. a sex., 08:30–20:00) |

**Para abrir chamado na Too:** informe o endpoint, o horário, o ambiente e o corpo da resposta, **sem** credenciais e sem CPF real.

---

## 11. Pendências conhecidas com a Too

O guia completo (seção 11) lista 18 pontos a confirmar. Os principais:

1. Rota da situação: com ou sem `/v3`.
2. Método do PDF da cotação: POST ou GET.
3. Formato da comissão: `0.15` ou `15`.
4. Formato da data.
5. Validade do token.
6. Uso do `X-Tenant`.
7. Envio de encargo `0`: enviar ou omitir.

Por enquanto, essas escolhas ficam configuráveis nos Extras da conexão (seção 7).

---

## 12. Referências

- Guia completo do projeto: `docs/guia-testes-homologacao-fianca-too-v2.md`
- Documentação técnica: `docs/DOCUMENTACAO_TECNICA.md`, §6.1 (Too Seguros)
- Manual do programador: `docs/MANUAL_DO_PROGRAMADOR.md`, §6.4
- OpenAPI V1 da Too: `app/seguradoras/too/referencia/api/openapi-v1.yaml`
- Portal: https://developers.tooseguros.com.br/documentacao (seções "API Fiança Locatícia" e "Segurança")
- Collections Postman V2: link na seção 1 do guia completo
