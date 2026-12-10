# Guia de Testes em Homologação – API Fiança Locatícia V2 (Too Seguros)

> Roteiro de desenvolvimento para usar **assim que as credenciais de homologação forem liberadas**.
> Levantamento feito em 09/12/2026 a partir do portal Developers ,too, da collection Postman V2 e do OpenAPI V1.
> Os CPFs de teste da Too estão mascarados (`<<TOO_CPF_TESTE_1>>`, `<<TOO_CPF_TESTE_2>>`): regra do projeto, nenhum CPF
> entra no repositório. Os valores ficam na cópia local `guia-testes-homologacao-fianca-too-v2.privado.md`
> (fora do Git) ou na página "Instruções para Testes" do portal da Too.
> Itens marcados com **⚠️ CONFIRMAR** têm divergência na documentação e devem ser validados com a Too (ver seção 11).

---

## Sumário

1. [Pré-requisitos e credenciamento](#1-pré-requisitos-e-credenciamento)
2. [Ambientes e disponibilidade](#2-ambientes-e-disponibilidade)
3. [Configuração do projeto de testes](#3-configuração-do-projeto-de-testes)
4. [Autenticação](#4-autenticação)
5. [Fluxo ponta a ponta](#5-fluxo-ponta-a-ponta)
6. [Roteiro de chamadas (passo a passo)](#6-roteiro-de-chamadas-passo-a-passo)
7. [Massa de dados de homologação](#7-massa-de-dados-de-homologação)
8. [Regras de negócio e validações](#8-regras-de-negócio-e-validações)
9. [Domínios (enums e status)](#9-domínios-enums-e-status)
10. [Webhook](#10-webhook)
11. [Pontos a confirmar com a Too](#11-pontos-a-confirmar-com-a-too)
12. [Cenários de teste](#12-cenários-de-teste)
13. [Checklist de execução](#13-checklist-de-execução)
14. [Fontes](#14-fontes)

---

## 1. Pré-requisitos e credenciamento

Todos os pedidos são feitos no **portal de suporte (Jira Service Desk)**: https://tooseguros.atlassian.net/servicedesk/customer/portal/23
O portal do desenvolvedor só publica documentação. Não há autocadastro de credenciais.

- [ ] Conta no portal de suporte Jira da Too
- [ ] `clientId` e `clientSecret` de **homologação (UAT)** para o produto Fiança Locatícia V2
- [ ] Confirmação sobre a exigência de **certificado digital (mTLS)**
- [ ] **CNPJ e razão social da corretora** habilitada no produto em UAT
- [ ] Confirmação sobre o **Assessor Digital**: se a corretora tiver um, o header `X-Tenant` é obrigatório
- [ ] **Faixa de comissão** autorizada (regra geral: de 10% a 40%)
- [ ] **URLs HTTPS** do callback para inscrição no webhook (uma por evento)
- [ ] Liberação de IP ou firewall, se for exigida (não documentado)
- [ ] Credenciais de **produção**, pedidas somente depois da homologação, em um novo chamado

Material de apoio para baixar:

| Arquivo | Link |
| --- | --- |
| Collection + Environment Postman – Regras e Payloads V2 | https://developers.tooseguros.com.br/files/Collection_-_Regras_e_Payloads_-_API_V2.zip?v=1730214476000 |
| Collection Postman – Reanálise | https://developers.tooseguros.com.br/files/Collection_-_Reanalise.zip?v=1730214462000 |
| Collection Postman – Assessoria Digital | https://developers.tooseguros.com.br/files/Collection_-_Assessoria_Digital.zip?v=1730214381000 |
| OpenAPI 3.0 – **V1** (a V2 ainda não foi publicada) | https://developers.tooseguros.com.br/files/openapi_final.yaml?v=1729907120000 |

---

## 2. Ambientes e disponibilidade

| Ambiente | URL base | Disponibilidade | Dados |
| --- | --- | --- | --- |
| Homologação (UAT) | `https://openapi-uat.tooseguros.com.br` | **Seg. a sex., 08:30–20:00 (Brasília)** | Fictícios, parcialmente mockados. Não serve para teste de carga |
| Produção | `https://open-api.tooseguros.com.br` | 24x7 | Reais |

- A análise de crédito é **assíncrona**, com **SLA de até 2 horas úteis** quando a proposta cai na mesa de crédito.
- Os PDFs voltam em **Base64** dentro do JSON.
- **Não existe cancelamento de apólice pela API.** O pedido é feito via suporte.

---

## 3. Configuração do projeto de testes

### 3.1 Variáveis de ambiente (`.env.uat`)

```dotenv
# --- Too Seguros | Fiança Locatícia V2 | HOMOLOGAÇÃO ---
TOO_BASE_URL=https://openapi-uat.tooseguros.com.br
TOO_CLIENT_ID=
TOO_CLIENT_SECRET=
# Preencher somente se a corretora tiver Assessor Digital
TOO_X_TENANT=

# Corretora habilitada pela Too
TOO_CNPJ_CORRETOR=
TOO_RAZAO_SOCIAL_CORRETOR=

# Preenchidas durante a execução do fluxo
TOO_TOKEN=
TOO_NUMERO_PROPOSTA=
TOO_NUMERO_COTACAO=
TOO_NUMERO_APOLICE=
TOO_CPF_PRINCIPAL=<<TOO_CPF_TESTE_1>>
```

> Não versione o `.env.uat`. Adicione-o ao `.gitignore`.

### 3.2 Headers padrão (conforme a collection V2)

| Header | Valor | Obrigatório |
| --- | --- | --- |
| `Authorization` | `Bearer {TOO_TOKEN}` | Sim |
| `clientid` | `{TOO_CLIENT_ID}` | Sim |
| `clientsecret` | `{TOO_CLIENT_SECRET}` | Sim |
| `Content-Type` | `application/json` (no anexo de documentos: `multipart/form-data`) | Sim |
| `X-Tenant` | CNPJ da corretora | Somente com Assessor Digital (sem ele, a API retorna erro `A403`) |

### 3.3 Convenções de formato (página Instruções para Testes)

- **Inteiros:** sem aspas e sem zero à esquerda (`1`, não `01`).
- **Valores monetários:** sem aspas, com ponto decimal (`750` ou `750.00`).
- **Percentuais:** decimal entre 0 e 1 (18% = `0.18`). ⚠️ CONFIRMAR, porque as respostas mostram `15.0`.
- **CPF, CNPJ e CEP:** string com apenas dígitos, mantendo os zeros à esquerda (`"<<CPF_EXEMPLO>>"`).
- **Datas:** `aaaa-mm-dd`. ⚠️ CONFIRMAR, porque os exemplos de payload usam `1985/12/10`.

---

## 4. Autenticação

Fluxo OAuth 2.0 `client_credentials`. Não há refresh token: quando o token expirar, gere outro.

```bash
set -a; source .env.uat; set +a

BASIC=$(printf '%s:%s' "$TOO_CLIENT_ID" "$TOO_CLIENT_SECRET" | base64 | tr -d '\n')

curl -s -X POST "$TOO_BASE_URL/authentication" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  -H "Authorization: Basic $BASIC" \
  --data-urlencode 'grant_type=client_credentials'
```

Resposta esperada:

```json
{
  "access_token": "xxxx",
  "token_type": "Bearer",
  "expires_in": 18000,
  "scope": "authorized_apps email profile"
}
```

- Validade do token: ⚠️ CONFIRMAR. A documentação cita 10 h, "36000 milissegundos" e `expires_in: 18000`. Use o `expires_in` da resposta e renove o token antes de ele vencer.
- Envio de `scope`: ⚠️ CONFIRMAR se é obrigatório.
- Erros comuns:
  - `invalid_client`: o Basic está mal formatado.
  - `unsupported_grant_type`: o `grant_type` está errado.
  - `invalid_scope`: o escopo não é autorizado.
  - `invalid_request`: o escopo não foi informado.

Função auxiliar para as demais chamadas:

```bash
too() {  # uso: too METODO /caminho [arquivo.json]
  local extra=()
  [ -n "$TOO_X_TENANT" ] && extra+=(-H "X-Tenant: $TOO_X_TENANT")
  [ -n "$3" ] && extra+=(--data @"$3")
  curl -s -X "$1" "$TOO_BASE_URL$2" \
    -H "Authorization: Bearer $TOO_TOKEN" \
    -H "clientid: $TOO_CLIENT_ID" \
    -H "clientsecret: $TOO_CLIENT_SECRET" \
    -H 'Content-Type: application/json' "${extra[@]}"
}
```

---

## 5. Fluxo ponta a ponta

```mermaid
flowchart TD
    T[Gerar token OAuth<br/>POST /authentication] --> F[1. Registrar ficha<br/>2. Anexar documentos<br/>status 1]
    F --> A[3. Enviar para análise de crédito]
    A --> R{4. Consultar situação<br/>ou webhook}
    R -- reprovada 6 --> RE[3.1 Atualizar dados básicos<br/>3.3 Solicitar reanálise<br/>máx. 2]
    R -- pendenciada 7 --> P[2. Anexar documento<br/>16. Resolver pendência]
    RE --> A
    P --> A
    R -- pré-aprovada 16 / aprovada 8 --> C[5. Cotação<br/>6. Formas de pagamento<br/>6.1 PDF da cotação c/ link da biometria]
    C --> B[Biometria facial do locatário<br/>link único, válido por 30 dias]
    B -- aprovada --> U[7. Atualizar proposta<br/>8. PDF da proposta]
    U --> X[9. Transmitir<br/>status 9 → 10 Emitida]
    X --> PE[10–15. Apólice, PDF, endossos,<br/>parcelas e boletos]
```

**Sem biometria aprovada, os passos 7, 8 e 9 são recusados.**

---

## 6. Roteiro de chamadas (passo a passo)

| # | Recurso | Método | Caminho |
| --- | --- | --- | --- |
| 0 | Gerar token | POST | `/authentication` |
| 1 | Registrar ficha/proposta | POST | `/fianca/proposta/ficha` |
| 2 | Anexar documentos | POST | `/fianca/proposta/{numeroProposta}/proponentes/{cpf}/documentos` |
| 3 | Enviar para análise | POST | `/fianca/credito/{cpfPrincipal}/{numeroProposta}/analisar` |
| 3.1 | Atualizar dados básicos | PUT | `/fianca/proposta/ficha/{numeroFicha}/dados-basicos` |
| 3.2 | Motivos de reanálise | GET | `/fianca/credito/motivos-reanalise` |
| 3.3 | Solicitar reanálise | POST | `/fianca/credito/{cpf}/{numeroProposta}/solicitar-reanalise` |
| 4 | Situação da proposta | GET | `/fianca/proposta/v3/{cpf}/status/{numeroProposta}` ⚠️ |
| 4.1 | PDF da carta de parecer | GET | `/fianca/credito/{cpf}/{numeroProposta}/parecer` |
| 5 | Solicitar cotação | POST | `/fianca/proposta/cotacao` |
| 6 | Formas de pagamento | GET | `/fianca/proposta/formaspagamento/{numeroCotacao}` |
| 6.1 | PDF da cotação | POST ⚠️ | `/fianca/proposta/cotacao/{numeroCotacao}/pdf` |
| 7 | Atualizar proposta | PUT | `/fianca/proposta/ficha/{numeroProposta}` |
| 8 | PDF da proposta | GET | `/fianca/proposta/{cpf}/{numeroProposta}/pdf` |
| 9 | Transmitir proposta | POST | `/fianca/proposta/{numeroProposta}/transmitir` |
| 10 | Consultar apólice | GET | `/fianca/apolice/{numeroApolice}` |
| 11 | PDF da apólice | GET | `/fianca/apolice/{numeroApolice}/pdf` |
| 12 | PDF dos endossos | GET | `/fianca/apolice/{numeroApolice}/endosso` |
| 13 | Listar parcelas | GET | `/fianca/apolice/{numeroApolice}/parcelas` |
| 14 | Todos os boletos | GET | `/fianca/apolice/{numeroApolice}/boletos` |
| 15 | Boleto de uma parcela | GET | `/fianca/apolice/{numeroApolice}/boleto/{numeroParcela}` |
| 16 | Resolver pendência | POST | `/fianca/credito/{cpf}/{numeroProposta}/resolver-pendencia` |

### Passo 1 – Registrar ficha (`payloads/01-ficha.json`)

Os dados abaixo são fictícios. O CEP é de SP, para que o crédito seja aprovado automaticamente, e o CPF é um dos dois que têm a biometria aprovada em UAT.

```json
{
  "cnpjCorretor": "<<TOO_CNPJ_CORRETOR>>",
  "razaoSocialCorretor": "<<TOO_RAZAO_SOCIAL_CORRETOR>>",
  "pretendentes": [
    {
      "nome": "Pretendente Teste Um",
      "cpf": "<<TOO_CPF_TESTE_1>>",
      "dataNascimento": "1985-12-10",
      "residiraImovel": true,
      "responsavelFinanceiroPeloImovel": true,
      "rendaFixaMensal": 12500.24,
      "vinculoEmpregaticio": "Clt",
      "profissao": "Analista",
      "principal": true
    }
  ],
  "locacao": {
    "finalidadeLocacao": "Residencial",
    "cep": "01310100",
    "logradouro": "Avenida Paulista",
    "numero": "1000",
    "complemento": "Apto 101",
    "bairro": "Bela Vista",
    "cidade": "São Paulo",
    "uf": "SP"
  },
  "coberturas": {
    "valorAluguel": 2500.00,
    "valorCondominio": 600.00,
    "valorIptu": 150.00,
    "valorAgua": 0,
    "valorLuz": 0,
    "valorGas": 0,
    "valorDanosAoImovel": 2500.00,
    "valorDanosAMoveis": 0,
    "valorMultasContratuais": 0,
    "valorPinturaExterna": 0,
    "valorPinturaInterna": 2500.00
  }
}
```

> ⚠️ O campo `principal` aparece na collection e no passo 3.1, mas não no payload do passo 1 na página da V2. Confirme se é obrigatório.
> ⚠️ Os encargos não contratados estão com `0`. Confirme se a API aceita `0` ou se exige omitir o campo, já que o mínimo é 15.
> ⚠️ O formato de data está como `aaaa-mm-dd`. Se der erro, teste `aaaa/mm/dd`.

```bash
too POST /fianca/proposta/ficha payloads/01-ficha.json
# guardar o número da proposta/ficha em TOO_NUMERO_PROPOSTA
```

### Passo 2 – Anexar documentos (multipart)

Formatos aceitos: `.pdf`, `.doc`, `.docx`, `.jpg`, `.jpeg`, `.png`, com até **10 MB** por arquivo.
Tipos de documento: 1 = RG, 2 = CNH, 3 = CPF, 4 = CNPJ, 5 = Comprovante de renda, 6 = Outros.
Depois de enviado, o documento **não pode ser removido**.

```bash
curl -s -X POST "$TOO_BASE_URL/fianca/proposta/$TOO_NUMERO_PROPOSTA/proponentes/$TOO_CPF_PRINCIPAL/documentos" \
  -H "Authorization: Bearer $TOO_TOKEN" \
  -H "clientid: $TOO_CLIENT_ID" -H "clientsecret: $TOO_CLIENT_SECRET" \
  -F "anexo=@docs/rg-ficticio.pdf" \
  -F "tipoDocumento=1" \
  -F "descricao=RG – documento de identidade"
```

### Passo 3 – Enviar para análise (sem corpo)

```bash
too POST /fianca/credito/$TOO_CPF_PRINCIPAL/$TOO_NUMERO_PROPOSTA/analisar
```

### Passo 4 – Consultar situação (polling)

```bash
# Página V2:
too GET /fianca/proposta/v3/$TOO_CPF_PRINCIPAL/status/$TOO_NUMERO_PROPOSTA
# Collection / Assessoria Digital (sem /v3) – ⚠️ CONFIRMAR qual vale:
too GET /fianca/proposta/$TOO_CPF_PRINCIPAL/status/$TOO_NUMERO_PROPOSTA
```

Campos importantes da resposta:
- `proposta.status` e `descricaoStatus`;
- `motivo`, preenchido quando a proposta está pendenciada ou reprovada;
- `biometria.status.codigo`;
- `biometria.pretendente.url`, com o link da biometria facial.

### Passo 3.1 / 3.2 / 3.3 – Reanálise

```bash
too GET /fianca/credito/motivos-reanalise
too PUT /fianca/proposta/ficha/$TOO_NUMERO_PROPOSTA/dados-basicos payloads/01-ficha.json   # mesmo formato do passo 1, com "principal"
too POST /fianca/credito/$TOO_CPF_PRINCIPAL/$TOO_NUMERO_PROPOSTA/solicitar-reanalise payloads/03-reanalise.json
```

```json
{ "motivosReanalise": [3], "observacoes": "Contestação da recusa – teste de homologação" }
```

### Passo 16 – Resolver pendência

Antes desta chamada, anexe o documento pedido usando o passo 2.

```json
{ "Observacoes": "Resolvendo a pendência da proposta – teste de homologação" }
```

### Passo 5 – Solicitar cotação (`payloads/05-cotacao.json`)

```json
{
  "cnpjCorretor": "<<TOO_CNPJ_CORRETOR>>",
  "razaoSocialCorretor": "<<TOO_RAZAO_SOCIAL_CORRETOR>>",
  "numeroFicha": 0,
  "inicioVigenciaContratoLocacao": "2027-01-01",
  "finalVigenciaContratoLocacao": "2029-12-31",
  "indiceDeReajusteAluguel": "IGP_M",
  "periodoIndenitario": 30,
  "percentualComissao": 0.15,
  "coberturas": {
    "valorAluguel": 2500.00,
    "valorCondominio": 600.00,
    "valorIptu": 150.00,
    "valorDanosAoImovel": 2500.00,
    "valorPinturaInterna": 2500.00
  }
}
```

> Substitua `numeroFicha` pelo número da ficha, como número inteiro.
> ⚠️ Confirme o formato da comissão: `0.15` (conforme as Instruções) ou `15`.
> A cotação deve ser pedida em até **30 dias** depois da aprovação do crédito.

### Passo 6 – Formas de pagamento

```bash
too GET /fianca/proposta/formaspagamento/$TOO_NUMERO_COTACAO
```

### Passo 6.1 – PDF da cotação (inclui o link e o QR Code da biometria)

```json
{
  "numeroFicha": 0,
  "formaPagamento": {
    "tipoPagamento": 1,
    "tipoEntrada": 2,
    "opcaoParcelamento": [
      { "tipoOpcaoParcelamento": 1, "quantidadeParcelas": 1 },
      { "tipoOpcaoParcelamento": 4, "quantidadeParcelas": 12 }
    ]
  }
}
```

> ⚠️ A página da V2 indica **POST com corpo**. A collection indica **GET sem corpo**. Teste as duas formas e confirme com a Too.

### Passo 7 – Atualizar proposta (`payloads/07-atualizar.json`)

Este passo só funciona com o crédito aprovado **e** a biometria aprovada.

```json
{
  "numeroCotacao": 0,
  "formaPagamento": {
    "tipoPagamento": 1,
    "tipoEntrada": 2,
    "tipoOpcaoParcelamento": 1,
    "quantidadeParcelas": 1
  },
  "pretendentes": [
    {
      "cpf": "<<TOO_CPF_TESTE_1>>",
      "cep": "01310100",
      "telefone": { "ddd": "11", "numero": "999999999", "tiposNotificacao": ["SMS"], "tipoTelefone": 1 },
      "email": "pretendente.teste@exemplo.com",
      "pessoaPoliticamenteExposta": "Nao"
    }
  ],
  "locacao": {
    "imobiliaria": { "razaoSocial": "Imobiliária Teste Ltda", "cnpj": "00000000000000" },
    "possuiEmpresaConstituida": false
  },
  "proprietario": {
    "tipoPessoa": "Fisica",
    "nome": "Proprietário Teste",
    "cpf": "<<TOO_CPF_TESTE_2>>",
    "dataNascimento": "1970-04-05",
    "estadoCivil": "Casado",
    "nacionalidade": "Brasil",
    "informarRendaFixa": false,
    "rendaFixaMensal": 0,
    "pessoaPoliticamenteExposta": "Nao",
    "email": "proprietario.teste@exemplo.com",
    "telefone": { "ddd": "11", "numero": "988888888", "tiposNotificacao": ["SMS"], "tipoTelefone": 1 },
    "cep": "01310100",
    "logradouro": "Avenida Paulista",
    "numero": "2000",
    "bairro": "Bela Vista",
    "cidade": "São Paulo",
    "uf": "SP"
  }
}
```

> Na locação comercial com empresa constituída, inclua `cnpjEmpresaConstituida` e `ramoAtividade` (`Comercio`, `Industria` ou `Servico`).
> Se o proprietário for PJ, use `tipoPessoa`, `cnpj`, `razaoSocial` e `faturamento`.
> ⚠️ Confirme a grafia de `tipoPessoa` (`Fisica` ou `Física`).
> O CNPJ da imobiliária acima é um marcador. Troque por um CNPJ válido ou remova o bloco, que é opcional.

### Passos 8 a 15

```bash
too GET  /fianca/proposta/$TOO_CPF_PRINCIPAL/$TOO_NUMERO_PROPOSTA/pdf
too POST /fianca/proposta/$TOO_NUMERO_PROPOSTA/transmitir          # somente com status 8, e uma única vez
too GET  /fianca/proposta/v3/$TOO_CPF_PRINCIPAL/status/$TOO_NUMERO_PROPOSTA   # pegar numeroApolice
too GET  /fianca/apolice/$TOO_NUMERO_APOLICE
too GET  /fianca/apolice/$TOO_NUMERO_APOLICE/pdf
too GET  /fianca/apolice/$TOO_NUMERO_APOLICE/endosso
too GET  /fianca/apolice/$TOO_NUMERO_APOLICE/parcelas
too GET  /fianca/apolice/$TOO_NUMERO_APOLICE/boletos
too GET  /fianca/apolice/$TOO_NUMERO_APOLICE/boleto/1
```

Para salvar um PDF em Base64:

```bash
too GET /fianca/apolice/$TOO_NUMERO_APOLICE/pdf | jq -r '.apolice' | base64 -d > apolice.pdf
```

---

## 7. Massa de dados de homologação

| Dado | Valor em UAT | Efeito |
| --- | --- | --- |
| CPF para biometria aprovada | `<<TOO_CPF_TESTE_1>>` ou `<<TOO_CPF_TESTE_2>>` | Biometria facial aprovada |
| CEP do imóvel em **SP** ou **MG** | Qualquer CEP válido (ex.: `01310100`) | Crédito aprovado automaticamente |
| CEP do imóvel em **PE** | Qualquer CEP válido de PE (ex.: `50030230`) | Crédito reprovado |
| CEP de outros estados | — | Não documentado ⚠️ |

Prepare também:

- **Corretora:** CNPJ e razão social habilitados pela Too.
- **Pretendentes (de 1 a 4):** nome, CPF válido, data de nascimento, renda, vínculo, profissão (até 40 caracteres), e-mail, telefone, CEP residencial e situação de PEP.
- **Proprietário PF ou PJ:** os campos listados no passo 7.
- **Arquivos de teste:**
  - um PDF ou JPG válido de até 10 MB;
  - um arquivo **acima de 10 MB**;
  - um arquivo com **extensão inválida**.
- **Celular com câmera** para abrir o link ou o QR Code e fazer a biometria facial.

---

## 8. Regras de negócio e validações

| Área | Regra |
| --- | --- |
| Pretendentes | De 1 a 4, todos PF, sem CPF repetido |
| Pretendentes | Pelo menos 1 responsável financeiro (máx. 3) e pelo menos 1 morador (máx. 4) |
| Pretendentes | Vínculo e profissão são obrigatórios para quem é responsável financeiro |
| Coberturas | Aluguel mínimo de R$ 200,00. Aluguel + encargos até R$ 24.999,00 |
| Coberturas | Água, condomínio, gás, IPTU e luz: mínimo de R$ 15,00 cada, quando informados |
| Coberturas | Danos ao imóvel, danos aos móveis, multas contratuais, pintura interna e pintura externa: valor igual ao aluguel ou zero |
| Crédito | Análise assíncrona, com SLA de até 2 horas úteis |
| Crédito | Reanálise só nos status 1, 6 ou 8, com **no máximo 2 reanálises** |
| Crédito | Os motivos 3, 7 e 10 exigem `observacoes` |
| Crédito | O passo 3.1 é bloqueado nos status 9, 10 e 12 |
| Biometria | Obrigatória para toda ficha PF (residencial e comercial), somente depois da pré-aprovação (status 16) |
| Biometria | Link de uso único, válido por 30 dias. Sem biometria aprovada, os passos 7, 8 e 9 falham |
| Cotação | Deve ser feita em até 30 dias depois da aprovação do crédito |
| Cotação | Contrato de 4 a 60 meses. O início deve ser anterior ao fim, e o fim do seguro é igual ao fim do contrato |
| Cotação | Início retroativo há mais de 30 dias: a vigência começa na transmissão. Início futuro em até 30 dias: a vigência começa no início do contrato |
| Cotação | Período indenitário de 12, 15, 18, 24 ou 30 meses |
| Cotação | Comissão entre 10% e 40% |
| Proprietário | PF exige `nome`. PJ exige `razaoSocial` |
| Emissão | Somente com status 8, depois do passo 7, e uma única vez por proposta |

---

## 9. Domínios (enums e status)

**Status da proposta**

| Código | Descrição |
| --- | --- |
| 1 | Proposta Criada |
| 2 | Aguardando Análise Automática |
| 5 | Em Análise de Crédito |
| 6 | Análise Reprovada |
| 7 | Análise Pendenciada |
| 8 | Análise Aprovada |
| 9 | Aguardando Emissão |
| 10 | Proposta Emitida |
| 11 | Proposta Expirada |
| 12 | Proposta Cancelada |
| 13 | Pagamento Autorizado |
| 14 | Pagamento Não Autorizado |
| 15 | Crédito Reprovado I |
| 16 | Análise Pré-aprovada |

**Status da biometria:** 1 Não requerido · 2 Pendente · 3 Aprovado · 4 Reprovado · 5 Falha · 6 Expirado

**Motivos de reanálise:**

| Código | Motivo |
| --- | --- |
| 1 | Ajuste do valor da locação |
| 2 | Alteração do local de risco |
| 3 | Contestação da recusa (obrigatório informar `observacoes`) |
| 4 | Inclusão/exclusão de locatário |
| 5 | Atualização dos dados dos pretendentes |
| 6 | Atualização de renda e de dados profissionais |
| 7 | Nenhum dos anteriores (obrigatório informar `observacoes`) |
| 8 | Acúmulo de locações |
| 9 | Inclusão/exclusão de pretendentes |
| 10 | Observações (obrigatório informar `observacoes`) |

**Demais enums:**

| Campo | Valores |
| --- | --- |
| `vinculoEmpregaticio` | `Clt`, `Autonomo`, `Empresario`, `FuncionarioPublico`, `Aposentado`, `RendaProvenienteAluguel`, `Estudante` |
| `finalidadeLocacao` | `Residencial`, `Comercial` |
| `indiceDeReajusteAluguel` | `IPCA`, `SALMIN`, `INPC`, `MAIOR`, `IGP_DI`, `IGP_M`, `IP`, `ICV`, `TJSP`, `IVAR` |
| `tipoPagamento` | 1 Boleto, 2 Fatura |
| `tipoEntrada` | 1 Com entrada, 2 Sem entrada |
| `tipoOpcaoParcelamento` | 1 À vista, 2 Mensal, 3 Até 4x, 4 Até 36x |
| `tipoTelefone` | 1 Celular, 2 Fixo |
| `pessoaPoliticamenteExposta` | `NaoInformado`, `Sim`, `Nao`, `Proximo` (com `Proximo`, informar também nome, CPF e grau de parentesco) |
| `estadoCivil` | `NaoInformado`, `Solteiro`, `Casado`, `Viuvo`, `SeparadoJudicialmente`, `Divorciado`, `UniaoEstavel` |
| `ramoAtividade` | `Comercio`, `Industria`, `Servico` |
| `tipoDocumento` | 1 RG, 2 CNH, 3 CPF, 4 CNPJ, 5 Comprovante de renda, 6 Outros |

---

## 10. Webhook

Construa uma API de callback que receba `HTTP POST` da Too. A inscrição é feita por chamado no suporte, com uma URL **HTTPS (TLS)** para cada evento.

| Evento | Quando ocorre |
| --- | --- |
| `TooSeguros.Eventos.AnaliseCredito.AnaliseCreditoIniciada` | Análise iniciada |
| Análise pré-aprovada (nome técnico ⚠️) | Biometria pendente |
| Análise aprovada (nome técnico ⚠️) | Crédito aprovado |
| Análise reprovada (nome técnico ⚠️) | Crédito reprovado |
| `TooSeguros.Eventos.AnaliseCredito.AnaliseCreditoCancelada` | Análise cancelada |
| Apólice emitida (nome técnico ⚠️) | Apólice gerada |

Exemplo de payload (apólice emitida):

```json
{
  "Id": "90763f6e-53c0-4d0b-9b82-3f08b315f1ec",
  "NumeroApolice": "1074600000000",
  "DataEmissao": "2021-06-07T14:24:55.0025182-03:00",
  "NumeroProposta": 2106073460000,
  "Ramo": 0,
  "VigenciaInicio": "2021-06-07T00:00:00",
  "VigenciaFim": "2024-06-07T00:00:00",
  "DataOwnerClientId": ""
}
```

Requisitos do callback:

- Responder com 2xx rapidamente e processar a notificação de forma assíncrona.
- Ser idempotente, usando o campo `Id`.
- Registrar o payload bruto em log.
- Manter o polling no passo 4 como contingência.

---

## 11. Pontos a confirmar com a Too

Inclua estes itens no chamado de credenciamento.

| # | Ponto | Divergência | Pergunta |
| --- | --- | --- | --- |
| 1 | Rota do passo 4 | A página da V2 usa `/v3/...`. A collection e a página de Assessoria Digital não usam | Qual rota usar? |
| 2 | Método do passo 6.1 | A página indica POST com corpo. A collection indica GET sem corpo | Qual método e qual corpo? |
| 3 | Campo `principal` no passo 1 | Ausente na página, presente na collection | É obrigatório? |
| 4 | Comissão | `0.15` (Instruções) ou `15.0` (respostas) | Qual formato? |
| 5 | Data | `aaaa-mm-dd` ou `aaaa/mm/dd` | Qual formato? |
| 6 | Tipos JSON | Os exemplos trazem valores entre aspas | Confirmar os tipos |
| 7 | Validade do token | 10 h, "36000 ms" ou 18000 s | Qual é a validade real? |
| 8 | Escopo OAuth | — | Precisa enviar `scope`? |
| 9 | Certificado digital | "Algumas APIs" exigem | A Fiança exige? |
| 10 | Cotação "somente PF residencial" | Contradiz a página de Regras V2 | Vale para a V2? |
| 11 | CEPs fora de SP, MG e PE | Não documentado | Qual resultado em UAT? |
| 12 | Biometria em UAT | — | Como simular reprovação, falha e expiração? |
| 13 | Mesa de crédito em UAT | — | Como gerar o status 7? |
| 14 | Webhook | — | Assinatura, retry, timeout, IPs de origem e nomes dos eventos |
| 15 | Rate limit | O código 429 é citado | Quais são os limites? |
| 16 | Catálogo de erros | Não existe para a Fiança | Existe essa documentação? |
| 17 | X-Tenant | — | A corretora tem Assessor Digital? |
| 18 | Encargos com valor `0` | Mínimo de 15 | Enviar `0` ou omitir o campo? |

---

## 12. Cenários de teste

| ID | Cenário | Dados-chave | Resultado esperado |
| --- | --- | --- | --- |
| CT01 | Token válido | Basic correto | 200 com `access_token` |
| CT02 | Credencial inválida | Basic errado | `invalid_client` |
| CT03 | Sem token ou com token expirado | — | 401 |
| CT04 | Caminho feliz residencial | CEP SP + CPF de biometria aprovada | Status 1 → 16 → 8 → 9 → 10, com apólice e PDFs retornados |
| CT05 | Caminho feliz comercial com empresa constituída | CEP MG, `Comercial`, CNPJ e ramo | Apólice emitida |
| CT06 | Crédito reprovado | CEP PE | Status 6 e carta de parecer disponível |
| CT07 | Reanálise | CT06 + passo 3.1 + motivo 3 com observação | Solicitação criada |
| CT08 | 3ª reanálise | Mesma proposta | Erro de limite de reanálises |
| CT09 | Reanálise sem análise anterior | Proposta apenas criada | Erro |
| CT10 | Pendência resolvida | Status 7 + documento + passo 16 | Nova análise |
| CT11 | Biometria pendente | CPF diferente dos dois de teste | Passos 7, 8 e 9 retornam erro |
| CT12 | Limites de cobertura | Aluguel de 199,99; encargo de 14,99; soma de 25.000 | Erros de validação |
| CT13 | Cobertura "igual ao aluguel ou zero" | Danos ao imóvel ≠ aluguel | Erro de validação |
| CT14 | Regras de pretendentes | 0 ou 5 pretendentes; CPF repetido; nenhum morador; 4 responsáveis | Erros de validação |
| CT15 | Vigência do contrato | 3 meses; 61 meses; início depois do fim | Erros de validação |
| CT16 | Período indenitário e comissão | Período de 20; comissão de 9% e de 41% | Erros de validação |
| CT17 | Formas de pagamento | Todas as combinações do passo 6 | Parcelas coerentes |
| CT18 | Proprietário | PF sem nome; PJ sem razão social | Erros de validação |
| CT19 | Documento inválido | Arquivo acima de 10 MB; extensão .exe | Rejeição |
| CT20 | Transmissão duplicada | Transmitir duas vezes | Segunda chamada recusada |
| CT21 | Cotação fora do prazo | Mais de 30 dias depois da aprovação | Recusa (confirmar como simular) |
| CT22 | Pós-emissão | Apólice emitida | Parcelas, boletos e endossos retornados |
| CT23 | Webhook | URL inscrita | Eventos recebidos e resposta 2xx |
| CT24 | X-Tenant | Corretora com assessor, sem o header | Erro A403 |

---

## 13. Checklist de execução

- [ ] Credenciais de UAT recebidas e salvas no `.env.uat`, fora do controle de versão
- [ ] Collection e Environment Postman V2 importados, com `clientid` e `clientsecret` preenchidos
- [ ] Respostas da Too para as divergências da seção 11 registradas
- [ ] CT01 a CT03: autenticação
- [ ] CT04: caminho feliz completo, com os números de proposta, cotação e apólice anotados
- [ ] CT05 a CT11: desvios de crédito e de biometria
- [ ] CT12 a CT21: validações negativas
- [ ] CT22: pós-emissão
- [ ] CT23: webhook inscrito e testado
- [ ] Evidências salvas (requests, responses e PDFs) por cenário
- [ ] Credenciais de produção pedidas via suporte

> Execute os testes em dias úteis, entre 08:30 e 20:00 (Brasília). Reserve até 2 horas úteis por análise que cair na mesa de crédito.

---

## 14. Fontes

- Regras e Payloads V2: https://developers.tooseguros.com.br/documentacao/api-fianca-locaticia-regras-e-payloads-v2
- Assessoria Digital (X-Tenant): https://developers.tooseguros.com.br/documentacao/api-fianca-locaticia-assessoria-digital
- Instruções para Testes: https://developers.tooseguros.com.br/documentacao/api-fianca-locaticia-instrucoes-para-testes
- Dúvidas Gerais: https://developers.tooseguros.com.br/documentacao/api-fianca-locaticia-duvidas-gerais
- Webhook: https://developers.tooseguros.com.br/documentacao/api-fianca-locaticia-webhook
- Disponibilidade e Performance: https://developers.tooseguros.com.br/documentacao/api-fianca-locaticia-disponibilidade-e-performance
- Especificação OpenAPI e Collections: https://developers.tooseguros.com.br/documentacao/api-fianca-locaticia-especificacao-openapi
- Segurança – Visão geral: https://developers.tooseguros.com.br/documentacao/seguranca-visao-geral
- Segurança – Fluxo Client Credentials: https://developers.tooseguros.com.br/documentacao/seguranca-fluxo-client-credentials
- Portal de suporte: https://tooseguros.atlassian.net/servicedesk/customer/portal/23
