# Fedcorp Fiança — Documentação técnica

Situação em 01/12/2026. Este documento **não contém senhas, segredos nem tokens**: ele diz onde cada
um fica guardado e como é usado. Para o dia a dia de desenvolvimento, veja também `README.md` e `CLAUDE.md`.

## 1. O que é o sistema

Portal web de **cotação de seguro fiança locatícia** em várias seguradoras ao mesmo tempo, para o
Grupo Fedcorp e as administradoras (imobiliárias) clientes. O usuário preenche um pedido; o sistema
consulta as seguradoras em paralelo, mostra o resultado de cada uma e gera um PDF comparativo.

| Item | Valor |
| --- | --- |
| Linguagem / framework | Python 3.12, FastAPI, SQLAlchemy 2, Jinja2 (páginas renderizadas no servidor) |
| PDF | ReportLab |
| Banco | SQLite local (`fianca.db`); Postgres no Render |
| Hospedagem de testes | Render (`render.yaml`: serviço web + Postgres, plano free) |
| Pasta do projeto | `U:\--2021\08-PROJETO FIANCA` |
| Testes | `pytest -q` (118 testes, todos sem rede) |

### Situação das integrações

| Código | Seguradora | Como conecta | O que funciona hoje | O que falta |
| --- | --- | --- | --- | --- |
| `TOO` | Too Seguros | API REST, OAuth2 client_credentials | Fiança V2 programada: ficha, análise de crédito, situação, cotação e formas de pagamento (seção 6.1); deixa de ser simulada assim que a conexão tem as credenciais | Credenciais de homologação; testes reais; contratação e emissão (passos 7 a 15) |
| `JUNTO` | Junto Seguros | Conector MCP, OAuth2 com login no navegador | Conexão real da Peaga; fluxo tomador → limite → cotação; só pessoa jurídica | A Junto indicar a operação que cota Fiança Locatícia (seção 6.2) |
| `TOKIO` | Tokio Marine | A definir | Nada | Caminho e layout da API de fiança |
| `ALLIANZ` | Allianz | A definir | Nada | Caminho e layout da API de fiança |
| `PORTO` | Porto Seguro | A definir | Nada | Documentação de API (só há documentos comerciais) |
| `POTTENCIAL` | Pottencial | API REST; token por client_id + client_secret | Cotação e consulta funcionando na homologação (testes reais em 08/12/2026) | Etapas seguintes (locador, plano, biometria, proposta, emissão); credenciais de produção |

Enquanto `SEGURADORAS_MODO=mock` (padrão), todas as respostas são **simuladas** e determinísticas
(mesmo CPF, mesmo resultado; CPF terminado em `00` é recusado por todas).

## 2. Arquitetura

```
app/
  main.py                 FastAPI, sessão, erros, criação de tabelas, admin inicial, ambientes padrão
  config.py               variáveis de ambiente
  database.py             engine e sessão SQLAlchemy
  models.py               tabelas (seção 4)
  enums.py                perfis, seguradoras, ambientes, índices, status
  security.py             bcrypt, Fernet, CSRF, usuário atual, exigir_admin / exigir_interno
  validators.py           CPF, CNPJ, e-mail, telefone, moeda
  templating.py           Jinja2 e filtros
  routers/                auth, home, cotacoes, documentos, cadastros
  services/
    cotacao_service.py    monta o pedido, carrega a conexão, chama as seguradoras em paralelo
    conexoes.py           ambientes das seguradoras; junta credencial + parâmetros do ambiente
    junto_conector.py     login OAuth e tokens do conector da Junto
    pdf_cotacao.py        PDF comparativo
  seguradoras/
    base.py               contrato único: PedidoCotacao -> RespostaCotacao
    registry.py           escolhe mock ou adapter real
    mock.py               simulador
    too/                  adapter.py, cliente/ (token em cache, retry) e referencia/ (protótipo original)
    junto/                adapter.py, mcp.py (OAuth + client MCP) e referencia/ (roteiro original)
    pottencial/           adapter.py, cliente.py e referencia/ (especificação da API)
    porto/, tokio/, allianz/   adapter.py que avisa "ainda não implementada"
  templates/, static/     telas (CSS próprio, JS sem dependências)
scripts/                  gerar_chave.py, seed_demo.py
tests/                    pytest
```

### Fluxo de uma cotação

1. Formulário em `/cotacoes/nova` → validação no servidor → grava `Cotacao`.
2. `processar_cotacao` carrega, para cada seguradora escolhida, a conexão da corretora
   (seção 5.1) e dispara uma thread por seguradora, com limite de 60 s.
3. Cada resposta vira um `CotacaoResultado` com status `ACEITA`, `RECUSADA`, `EM_ANALISE` ou `ERRO`.
   Falha técnica de uma seguradora vira `ERRO` e não derruba as outras.
4. O usuário marca quais aceitas entram no PDF; o PDF é gravado como `Documento` no banco
   (o disco do Render é efêmero).
5. Respostas que ficaram de vir depois são consultadas de novo sozinhas (seção 6-C).
6. Escolhida a seguradora, a **contratação** recolhe os dados do proprietário e avisa a equipe por
   e-mail (seção 6-G).
7. A equipe interna registra a apólice emitida, que gera parcelas e comissões (seção 6-D).

A consulta completa de uma cotação, em qualquer etapa, é a "Visualizar proposta" (seção 6-G).

### Perfis

| Perfil | Quem | Áreas |
| --- | --- | --- |
| `ADMIN` | TI / gestão Fedcorp | Todas: fiança locatícia, cadastros (inclusive conexões e usuários), financeiro, relatórios, administrativo e sinistros |
| `FEDCORP` | Operadores Fedcorp | Fiança locatícia (qualquer administradora e corretora), cadastros só para consulta, relatórios e sinistros. **Sem Financeiro e sem Administrativo.** Registra a apólice emitida, mas não vê comissões |
| `FINANCEIRO` | Equipe financeira | **Só Financeiro e Relatórios.** Não vê cotações, cadastros nem sinistros; a tela inicial dele é o contas a pagar |
| `CLIENTE` | Usuário da administradora | Fiança locatícia e sinistros **só da própria administradora**, e o cadastro de usuários de perfil Cliente dela |

As listas de quem acessa cada área ficam em `app/enums.py` (`PERFIS_OPERACAO`, `PERFIS_CADASTROS`,
`PERFIS_FINANCEIRO`, `PERFIS_RELATORIOS`, `PERFIS_GESTAO_USUARIOS`); o menu e as rotas usam as mesmas
listas (`exigir_operacao`, `exigir_interno`, `exigir_financeiro`, `exigir_relatorios`,
`exigir_gestao_usuarios`, `exigir_admin` em `app/security.py`). `tests/test_perfis.py` confere a
matriz inteira, no servidor e no menu.

Decisões de fronteira (revisão de 01/12/2026):

- **Registrar a apólice emitida** é operação (`ADMIN` e `FEDCORP`), feita na tela da cotação. O
  usuário Fedcorp informa número, prêmio líquido, parcelas e vigência, mas não vê percentuais nem
  valores de comissão, e depois de registrar volta para a cotação.
- **Comissões, parcelas, baixas, quitação antecipada e renovação** são Financeiro (`ADMIN` e
  `FINANCEIRO`), em `/financeiro/*`.
- **Relatórios** continuam com o usuário Fedcorp, e eles mostram valores de comissão. Os atalhos
  para a apólice só aparecem para quem tem Financeiro.
- O alerta de apólice vencida aparece para todos; "Renovar esta apólice" só para quem tem
  Financeiro. Os demais registram a declaração de não renovação.

Para `CLIENTE`, administradora e corretora vêm do cadastro e o que chegar no formulário é ignorado;
cotação ou documento de outra administradora responde 404.

## 3. Configuração (variáveis de ambiente)

Em desenvolvimento ficam no arquivo `.env` (fora do controle de versão); no Render, no painel.
`.env.example` lista todas, sem valores.

| Variável | Para que serve | Padrão |
| --- | --- | --- |
| `APP_NAME` | Nome exibido | `Fedcorp Fiança` |
| `TEMA` | Tema visual: arquivo `app/temas/<TEMA>.json` (seção 6-H e `docs/PADRAO_VISUAL.md`) | `fedcorp` |
| `DATABASE_URL` | Banco | `sqlite:///./fianca.db` |
| `SECRET_KEY` | Assina o cookie de sessão | valor inseguro de desenvolvimento — **trocar** |
| `FERNET_KEY` | Criptografa as credenciais das seguradoras | vazio (sem ela não grava conexões) |
| `SEGURADORAS_MODO` | `mock` ou `real` | `mock` |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Criam o primeiro administrador se o banco estiver sem usuários | vazio |
| `SESSION_HTTPS_ONLY` | Cookie só em HTTPS (`true` em todo ambiente https). Com `APP_BASE_URL` em https e esta variável falsa, o portal não sobe | `false` |
| `HOMOLOGACAO` | Mostra o botão "Sair" na tela de login | `true` |
| `SEGURADORAS_REAIS` | Seguradoras reais mesmo em modo `mock`, separadas por vírgula (ex.: `POTTENCIAL`) | vazio |
| `APP_BASE_URL` | Endereço público do portal, usado nos links dos e-mails e no retorno do login da Junto. Obrigatória fora do computador local | vazio (só vale o endereço da requisição em `localhost`) |
| `MAIL_FROM`, `BREVO_API_KEY`, `SMTP_*` | Remetente e provedor de e-mail (seção 6-B) | vazio (e-mails em simulação) |
| `EMAIL_CONTRATACAO` | Quem recebe o aviso de cada contratação (seção 6-G) | `segurofianca@grupofedcorp.com.br`; vazio não avisa |
| `CONTATO_TELEFONE` / `CONTATO_EMAIL` | Contato no rodapé do PDF da cotação | `(21) 2516-6001`; e-mail vazio usa o `EMAIL_CONTRATACAO` |
| `EMAIL_WORKER_SEGUNDOS` | Intervalo do envio da fila de e-mails; `0` desliga | `10` |
| `BIGDATA_ACCESS_TOKEN`, `BIGDATA_TOKEN_ID` | Consultas automáticas de CPF, CNPJ e CEP (seção 6-A) | vazio (sem consulta) |
| `SINISTROS_BASE_URL` | Endereço do Sistema de Sinistros (seção 6-F) | vazio |
| `RETENCAO_COTACOES_DIAS`, `RETENCAO_LOGS_DIAS` | Prazos de retenção (seção 6-B) | `1825` |
| `CONSULTA_PERIODICA_MINUTOS`, `CONSULTA_PERIODICA_DIAS` | Intervalo e prazo da consulta periódica (seção 6-C) | `30` e `7` |
| `LIMITE_REQUISICOES_MINUTO` | Limite geral de requisições por IP e por minuto; `0` desliga (seção 6-A) | `300` |
| `IP_CABECALHO_CONFIAVEL` | Cabeçalho que só a hospedagem escreve com o IP do usuário (ex.: `True-Client-IP`) | vazio (lê o X-Forwarded-For da direita) |
| `IP_PROXIES_EXTRAS` | Redes de proxy a mais, em CIDR, separadas por vírgula | vazio |
| `JUNTO_CLIENT_ID`, `JUNTO_CLIENT_SECRET_PRODUCAO`, `JUNTO_CLIENT_SECRET_HOMOLOGACAO` | Credenciais de API da Junto (corretora PEAGA) | **nenhum código lê ainda** (seção 6.2) |

Regras:

- `FERNET_KEY` **não pode mudar** depois que houver conexões salvas: elas ficariam ilegíveis. Guardar cópia em local seguro.
- A chave local e a do Render são diferentes, então conexões gravadas num ambiente não são lidas no outro.
- Gerar chaves: `python scripts\gerar_chave.py`.

## 4. Banco de dados

| Tabela | Conteúdo |
| --- | --- |
| `usuarios` | Nome, e-mail (login), senha em bcrypt, perfil, administradora (se `CLIENTE`) |
| `administradoras` | Dados cadastrais, CNPJ, corretora padrão |
| `corretoras` | Dados cadastrais, CNPJ, código SUSEP |
| `seguradora_ambientes` | Parâmetros de conexão por seguradora × ambiente (seção 5.1) |
| `credenciais_seguradora` | Conexão de uma corretora com uma seguradora num ambiente (seção 5.1) |
| `cotacoes` | Pedido: pretendente, imóvel, contrato, valores, coberturas, múltiplo da garantia, % de desconto ou de agravo, imóvel ocupado |
| `cotacao_resultados` | Resposta de cada seguradora, com o JSON original em `resposta_bruta` |
| `contratacoes` | Pedido de contratação: seguradora escolhida e dados do proprietário (uma por cotação) |
| `documentos` | PDFs gerados e anexos (conteúdo binário no banco) |

A lista acima traz as tabelas principais; a relação completa, com as chaves, está na seção 4.1.

As tabelas são criadas com `create_all` na subida, que cria tabelas novas mas **não altera colunas
de tabelas existentes**. As colunas acrescentadas depois entram por `ajustar_banco_existente()`
(`app/main.py`), também na subida. Antes de dados reais é preciso adotar migrações (Alembic).

### 4.1 Chaves e integridade (revisão de 30/11/2026)

Regra do projeto: **toda tabela tem chave primária e está ligada a pelo menos outra por chave
estrangeira; não há tabela solta.** O teste `tests/test_modelo_dados.py` falha se isso deixar de
valer, e também confere que o banco criado tem exatamente as chaves do modelo.

| Tabela | PK | FKs de saída | Referenciada por |
| --- | --- | --- | --- |
| `administradora_corretores` | `id` | `administradora_id` → administradoras, `corretor_id` → corretores | — |
| `administradoras` | `id` | `corretora_padrao_id` → corretoras, `gerente_id` → gerentes_comerciais | administradora_corretores, comissoes_pagar, consultas_externas, cotacoes, usuarios |
| `apolice_nao_renovacoes` | `id` | `apolice_id` → apolices, `usuario_id` → usuarios | — |
| `apolices` | `id` | `cotacao_id` → cotacoes, `renovacao_de_id` → apolices, `seguradora` → seguradoras, `usuario_id` → usuarios | apolice_nao_renovacoes, apolices, parcelas, sinistros |
| `auditoria` | `id` | `usuario_id` → usuarios | — |
| `comissoes_pagar` | `id` | `administradora_id` → administradoras, `corretor_id` → corretores, `parcela_id` → parcelas | — |
| `consultas_externas` | `id` | `administradora_id` → administradoras, `usuario_id` → usuarios | — |
| `corretoras` | `id` | — | administradoras, cotacoes, credenciais_seguradora |
| `corretores` | `id` | — | administradora_corretores, comissoes_pagar, cotacao_corretores |
| `cotacao_corretores` | `id` | `corretor_id` → corretores, `cotacao_id` → cotacoes | — |
| `cotacao_resultados` | `id` | `cotacao_id` → cotacoes, `seguradora` → seguradoras | — |
| `cotacoes` | `id` | `administradora_id` → administradoras, `corretora_id` → corretoras, `usuario_id` → usuarios | apolices, cotacao_corretores, cotacao_resultados, documentos, notificacoes |
| `credenciais_seguradora` | `id` | `corretora_id` → corretoras, `seguradora` → seguradoras | — |
| `contratacoes` | `id` | `cotacao_id` → cotacoes (única), `resultado_id` → cotacao_resultados, `usuario_id` → usuarios | — |
| `documentos` | `id` | `cotacao_id` → cotacoes, `usuario_id` → usuarios | — |
| `gerentes_comerciais` | `id` | — | administradoras |
| `notificacoes` | `id` | `cotacao_id` → cotacoes, `usuario_id` → usuarios | — |
| `parcelas` | `id` | `apolice_id` → apolices | comissoes_pagar |
| `seguradora_ambientes` | `id` | `seguradora` → seguradoras | — |
| `seguradoras` | `codigo` | — | apolices, cotacao_resultados, credenciais_seguradora, seguradora_ambientes, seguradoras_comercial |
| `seguradoras_comercial` | `id` | `seguradora` → seguradoras | — |
| `sinistros` | `id` | `apolice_id` → apolices, `usuario_id` → usuarios | — |
| `usuarios` | `id` | `administradora_id` → administradoras | apolice_nao_renovacoes, apolices, auditoria, consultas_externas, cotacoes, documentos, notificacoes, sinistros |

São 26 tabelas, todas com PK; a única solta é `limites`, justificada abaixo. As quatro sem FK de saída (`corretoras`, `corretores`,
`gerentes_comerciais`, `seguradoras`) são cadastros-base, referenciados por outras.

O que a revisão encontrou e como ficou:

| Achado | Solução |
| --- | --- |
| `seguradora_ambientes` e `seguradoras_comercial` estavam soltas: guardavam só o código da seguradora, que não era tabela | Criada a tabela `seguradoras` (chave = código; espelha a lista fixa do sistema, preenchida na subida). As cinco tabelas que guardam uma seguradora apontam para ela |
| `auditoria` estava solta: `usuario_id` não era FK, para o registro sobreviver à exclusão do usuário | `usuario_id` virou FK com `ON DELETE SET NULL`: o vínculo existe e, se o usuário for excluído, o registro fica, com o e-mail copiado em `usuario_email` |
| No banco local faltavam as FKs de `administradoras.gerente_id` e `apolices.renovacao_de_id` (colunas acrescentadas depois; o SQLite não aceita FK em tabela pronta) | Tabelas refeitas com `python -m scripts.reconstruir_banco_sqlite` (faz cópia de segurança e mantém os dados). Colunas novas passam a ser criadas já com a referência |
| O SQLite não conferia as chaves estrangeiras (vem desligado por padrão) | Ligado em toda conexão (`app/database.py`). No Postgres já é o padrão |

Exceções justificadas — colunas terminadas em `_id` que **não** são chave estrangeira:

| Coluna | Por que não é FK |
| --- | --- |
| `auditoria.entidade_id` | Referência polimórfica: aponta para tabelas diferentes conforme a coluna `entidade` (cotação, apólice, usuário, parcela...). Uma FK só pode apontar para uma tabela. A auditoria também registra itens já excluídos, que uma FK impediria |
| `credenciais_seguradora.client_id` | Não é referência a outra tabela: é o identificador de cliente (login) da corretora na API da seguradora |

Tabelas soltas justificadas: **uma**.

| Tabela | Por que não tem FK |
| --- | --- |
| `limites` | Contador técnico do limitador de requisições. A chave é um texto livre: o IP ou o e-mail digitado na tela de "esqueci minha senha", que pode nem pertencer a um usuário cadastrado. Não existe tabela para a qual apontar, e ligar ao usuário revelaria quem tem cadastro |

As outras duas tabelas de e-mail estão ligadas: `email_fila.usuario_id` e `reset_senha.usuario_id`
apontam para `usuarios`.

### 4.2 Índices, restrições e consultas (revisão de desempenho de 30/11/2026)

- **Toda chave estrangeira tem índice** (próprio, ou por ser a primeira coluna de uma restrição
  única). Nem o SQLite nem o Postgres criam esse índice sozinhos; sem ele, listar os filhos de um
  registro varre a tabela inteira. Também têm índice as datas usadas como filtro nos relatórios
  (`apolices.inicio_vigencia`, `apolices.fim_vigencia`, `parcelas.comissao_recebida_em`,
  `comissoes_pagar.pago_em`). São 40 índices no modelo.
- **Uma resposta por seguradora em cada cotação**: índice único em
  `cotacao_resultados (cotacao_id, seguradora)`.
- **Comissão com exatamente um beneficiário, coerente com o tipo**: regra CHECK
  `ck_comissoes_pagar_beneficiario` em `comissoes_pagar`.
- **Busca por documento**: com o CPF/CNPJ completo usa igualdade (aproveita o índice); com parte do
  número continua sendo "contém", que nenhum índice acelera.
- **Relatórios**: o de gerentes faz quatro consultas no total (somas agrupadas por administradora),
  e o de produção e o de apólices a vencer carregam os relacionamentos em bloco, em vez de uma
  consulta por linha. O painel inicial só busca renovações e declarações das apólices exibidas.
- `tests/test_modelo_dados.py` confere tudo isso: FK sem índice, índices presentes no banco e
  usados nos planos de consulta, as duas restrições e o número de consultas do relatório de gerentes.
- Banco existente: os índices novos são criados na subida (`ajustar_banco_existente`); a regra
  CHECK em SQLite pronto exige `python -m scripts.reconstruir_banco_sqlite`.

Bancos já existentes: o `create_all` cria tabelas novas e `ajustar_banco_existente()` acrescenta
colunas, mas mudança de chave em tabela SQLite pronta exige o script acima. Antes de dados reais em
produção, adotar migrações (Alembic).

## 5. Modelo de conexão com as seguradoras

### 5.1 Dois cadastros que se combinam

**Ambiente da seguradora** — `Cadastros > Seguradoras` (só `ADMIN`), tabela `seguradora_ambientes`.
Vale para todas as corretoras. Um registro por seguradora × ambiente (`HOMOLOGACAO` / `PRODUCAO`):

| Campo | Significado |
| --- | --- |
| `base_url` | Endereço base da API; obrigatório e sempre `https://` |
| `token_path` | Caminho do endpoint de autenticação |
| `timeout_segundos` | 1 a 60 |
| `token_skew_segundos` | Antecedência com que o token é renovado (0 a 3600) |
| `observacoes` | Texto livre |
| `ativo` | Ambiente inativo não é usado nas cotações |

**Conexão da corretora** — `Cadastros > Corretoras > (corretora)` (só `ADMIN`), tabela
`credenciais_seguradora`. Uma por corretora × seguradora × ambiente:

| Campo | Significado | Armazenamento |
| --- | --- | --- |
| `client_id` | Identificador ou usuário | texto |
| `client_secret_enc` | Segredo ou senha | **criptografado (Fernet)** |
| `codigo_corretor` | Código da corretora na seguradora | texto |
| `extras_enc` | JSON com o que mais a API exigir | **criptografado (Fernet)** |
| `base_url` | Opcional; se preenchida, tem preferência sobre a do ambiente | texto |
| `ativa` | Liga/desliga a conexão | — |

Na cotação, `services/conexoes.py` junta os dois e entrega ao adapter uma `CredencialConexao`
descriptografada, que existe só em memória durante a chamada. Havendo conexão de produção e de
homologação ativas, **produção tem preferência**.

### 5.2 Regras de segurança

- Segredos nunca voltam para a tela (aparece só "salvo") e nunca vão para o log.
- Não logar tokens, CPF completo nem payloads com dados pessoais (LGPD).
- Todas as rotas de seguradoras e conexões exigem perfil `ADMIN`; todo POST leva token CSRF.
- POST para seguradora nunca é repetido automaticamente (evita cotação ou emissão duplicada).

### 5.3 Testes de conexão disponíveis na tela

| Botão | Onde | O que faz |
| --- | --- | --- |
| Testar endereço | Seguradoras > ambiente | GET no endereço salvo, sem credenciais; qualquer resposta HTTP conta como alcançável |
| Testar | Lista de conexões | Too: obtém um token real. Junto: lista as ferramentas do conector |
| Conectar / Ferramentas / Desconectar | Seguradoras > Junto Seguros | Seção 6.2 |

## 6. Detalhes de conexão por seguradora

### 6.1 Too Seguros

| Item | Valor |
| --- | --- |
| Homologação (UAT) | `https://openapi-uat.tooseguros.com.br` — criado automaticamente no cadastro na 1ª subida |
| Produção | Não informada pela Too. Sem URL cadastrada, a chamada em produção falha com mensagem clara |
| Autenticação | `POST {base_url}/authentication` |
| Cabeçalho | `Authorization: Basic base64(client_id:client_secret)` |
| Corpo | formulário `grant_type=client_credentials` |
| Chamadas seguintes | `Authorization: Bearer <token>`, `Accept: application/json`, `X-Correlation-Id` |

Comportamento do client (`app/seguradoras/too/cliente/`):

- A resposta traz `expiresIn` (36000) e `expires_in` (18000), divergentes; usa-se o **menor**.
- Token em cache na memória, renovado `token_skew_segundos` antes de expirar; em 401 renova e repete uma vez.
- Retry com espera crescente em 429/502/503/504 para GET/PUT/DELETE; POST não é repetido.
- A "URL de callback" do diagrama da Too não se aplica a client_credentials.

Onde entram as credenciais: conexão da corretora, campos Client ID e Client secret.

**Fiança Locatícia V2 (10/12/2026).** Roteiro completo em `docs/guia-testes-homologacao-fianca-too-v2.md`.
Produção: `https://open-api.tooseguros.com.br`, criada **desativada** no cadastro de seguradoras até a
homologação terminar.

- **Simulada × real:** a Too deixa de ser simulada para uma corretora assim que a conexão dela tem Client ID e
  Client secret (`real_com_credencial` no adapter, `registry.adapter_da_conexao`), sem precisar de
  `SEGURADORAS_REAIS`. Conexão em ambiente desativado não conta.
- **Cabeçalhos das chamadas de negócio:** `Authorization: Bearer`, `clientid`, `clientsecret` e, só com Assessor
  Digital, `X-Tenant` (CNPJ). O token fica em cache entre as cotações.
- **Fluxo na cotação** (`too/adapter.py`; uma função por passo em `too/api.py`):
  1. ficha (passo 1);
  2. enviar para análise (passo 3);
  3. situação (passo 4), esperando até 20 s pela análise automática;
  4. com a situação 16 (pré-aprovada) ou 8 (aprovada): cotação (passo 5) e formas de pagamento (passo 6).
  O número da proposta fica em `protocolo` (`proposta/cotação`). Em análise (1, 2, 5) ou pendenciada (7), o
  card fica "Em análise" e a consulta periódica chama `consultar`, que só lê a situação, sem outra ficha.
  Reprovada (6, 15), expirada ou cancelada vira RECUSADA com o motivo.
- **Regras conferidas antes de chamar a Too** (viram RECUSADA com o motivo):
  - só pessoa física;
  - garantia de 12, 15, 18, 24 ou 30 vezes (vai como `periodoIndenitario`);
  - contrato de 4 a 60 meses;
  - aluguel de pelo menos R$ 200 e aluguel + encargos até R$ 24.999;
  - encargo informado de pelo menos R$ 15;
  - índices aceitos (IPC, INCC e IPC-FGV não existem na Too).

  A comissão (cadastro comercial) deve estar entre 10% e 40%.
- **Coberturas opcionais:** danos ao imóvel, multa e pintura interna vão com valor igual ao aluguel ou zero.
  Danos a móveis e pintura externa, zero.
- **Dados do pretendente** que a ficha exige e a cotação geral não tem (nascimento, renda, vínculo, profissão):
  bloco "Dados exigidos pela Too" (`too/formulario.py`), gravado em `parametros_seguradoras["TOO"]` e
  removido na anonimização.
- **Divergências da documentação da Too** (seção 11 do guia), escolhidas por conexão na tela da corretora
  (bloco "Só para a Too Seguros", gravado nos Extras), com o padrão do guia V2:
  - rota da situação com ou sem `/v3`;
  - PDF da cotação por POST ou GET;
  - comissão como fração (0.15) ou percentual (15);
  - data `aaaa-mm-dd` ou `aaaa/mm/dd`;
  - encargos zerados enviados ou omitidos;
  - segundos de espera pela análise.
- **Resposta da cotação:** a V2 não tem especificação publicada. A leitura segue a V1
  (`too/referencia/api/openapi-v1.yaml`):
  - `numeroCotacao`;
  - `condicoesPagamento.premioBrutoTotal` e `quantidadeParcelas`;
  - `coberturas[]`: `tipo`, `verba`, `periodoIndenitario` e `contratada`.

  Os campos são procurados em qualquer nível. Conferir com a primeira resposta real da homologação.
- **Horário:** a homologação funciona de segunda a sexta, das 8h30 às 20h. Fora disso, o erro de conexão
  avisa o horário.
- **Ainda não ligados à tela** (já existem em `too/api.py`):
  - anexar documentos;
  - reanálise e pendência;
  - PDF da cotação com o link da biometria;
  - contratação (atualizar proposta, PDF, transmitir);
  - apólice, parcelas e boletos;
  - webhook.

Pendências com a Too: as credenciais de homologação e os 18 pontos da seção 11 do guia (rota da situação,
formato da comissão e das datas, `scope`, mTLS, limite de requisições, webhook etc.).

### 6.2 Junto Seguros (conector MCP)

| Item | Valor |
| --- | --- |
| Conector | `https://ms-gateway.juntoseguros.com/mcp-api-guarantee/mcp` (aceita só POST e DELETE) |
| Ambiente no cadastro | Gravado como **produção por suposição** — confirmar com a Junto e perguntar se há homologação |
| Protocolo | MCP sobre HTTP: JSON-RPC 2.0; a resposta pode vir como JSON ou como eventos SSE |
| Metadados do recurso | `.../mcp-api-guarantee/.well-known/oauth-protected-resource` |
| Metadados de autorização | `.../mcp-api-guarantee/.well-known/oauth-authorization-server` |
| Registro do cliente | `.../mcp-api-guarantee/register` (registro dinâmico; **expira**) |
| Autorização (login) | `.../mcp-api-guarantee/authorize` |
| Token | `.../mcp-api-guarantee/token`, autenticação `client_secret_post` |
| Revogação | `.../mcp-api-guarantee/revoke` |
| Fluxos aceitos | `authorization_code` com PKCE `S256`, e `refresh_token`. **Não aceita client_credentials** |

Fluxo implementado no portal:

1. `ADMIN` clica em **Conectar** na conexão da corretora (`POST /cadastros/credenciais/{id}/junto/conectar`).
2. O portal lê os metadados, registra-se na Junto, gera o par PKCE e redireciona para a página de login da Junto.
3. A Junto devolve o navegador para `GET /cadastros/junto/callback?code=...&state=...`.
4. O portal confere o `state`, troca o código por access token e refresh token e grava tudo em
   `extras_enc` da conexão (chave `mcp`). O login em andamento fica na chave `mcp_pendente` e vale 15 minutos.
5. A cada uso, se faltarem menos de 2 minutos para expirar, o token é renovado e regravado.
   Se a renovação falhar ou o conector responder 401, a tela pede para conectar de novo.

Chamadas ao conector (`JuntoMcpClient`): `initialize` → `notifications/initialized` →
`tools/list` (lista as operações) e `tools/call` (executa uma). Cabeçalhos: `Authorization: Bearer`,
`Mcp-Session-Id` (devolvido no `initialize`) e `MCP-Protocol-Version`.

Pontos de atenção:

- O endereço do portal precisa ser o mesmo na ida e na volta do login (o retorno é montado a partir
  do endereço acessado). Se a Junto recusar `localhost`, testar pelo Render.
- O identificador `peaga_cor_api` **não** é reconhecido como cliente desse login. Ele e os dois
  segredos (produção e homologação) estão no `.env` e ainda não são usados; servem se a página de
  login os pedir ou se a Junto tiver uma API direta por trás do conector.
- O conector se chama "api-guarantee": **não está confirmado que cobre fiança locatícia**. A tela
  "Ferramentas" mostra cada operação e os campos que ela espera; é a base para mapear a cotação.
- O fluxo foi testado apenas com a Junto simulada. O primeiro login real ainda não foi feito.

### 6.3 Tokio Marine, Allianz e Porto Seguro — referência do Multicálculo

O sistema Multicálculo da Fedcorp já integra estas seguradoras, mas para o produto **Condomínio**.
Nada abaixo é de fiança; serve para saber o formato de acesso de cada uma. Fonte: "Manual de acesso
das seguradoras" de 17/11/2026, que **contém senhas e deve ficar só no servidor da Fedcorp**.

| Seguradora | Como o Multicálculo acessa (Condomínio) | Endereços | Como caberia neste portal |
| --- | --- | --- | --- |
| Tokio Marine | REST com JSON, sem token e sem certificado; quatro códigos no corpo de cada chamada (corretor, usuário, operadora, indicador de venda) | Produção `https://wscotador.tokiomarine.com.br`; desenvolvimento `https://servicos-aceitew.tokiomarine.com.br`. Serviço em `/TmsWS/Condominio/rest/...` | Código do corretor, Client ID (usuário), Client secret (operadora) e indicador de venda em Extras |
| Allianz | REST com token OAuth: `POST /oauth/v1/accesstoken?grant_type=cert` com Basic `client_id:client_secret`; depois três cabeçalhos (`mediador`, `parceiro`, `usuario`) | Produção `https://eu-brazil.apis.allianz.com` | Client ID, Client secret e os três cabeçalhos em Extras |
| Porto Seguro | Não é API: robô de navegador no portal do corretor, hoje com muitas falhas | — | Depende de a Porto fornecer API |

Consulta feita em 30/11/2026, sem credenciais: nos dois servidores da Tokio o serviço de Condomínio
responde, e os nomes testados para fiança (`Fianca`, `Aluguel`, `FiancaLocaticia`) se comportam como
um nome inexistente. É preciso pedir à Tokio e à Allianz o caminho e o layout do serviço de fiança
e confirmar se os mesmos códigos valem para esse produto.

### 6.4 Pottencial

Fonte: portal do desenvolvedor (`https://developers.pottencial.com.br`, API "Fiança Locatícia (Aluguel)").
A especificação pública está guardada em `app/seguradoras/pottencial/referencia/`.

| Item | Valor |
| --- | --- |
| Homologação | `https://api-hml.pottencial.com.br` |
| Produção | `https://api.pottencial.com.br` (ambiente cadastrado **desativado** até a homologação terminar) |
| Token | `POST /oauth/v3/access-token`, `Authorization: Basic base64(client_id:client_secret)`, resposta 201 com `access_token` |
| Chamadas seguintes | cabeçalhos `client_id` e `access_token` |
| Solicitar cotação | `POST /insurance/v1/fianca-locaticia/quotes` |
| Consultar cotação | `GET /insurance/v1/fianca-locaticia/quotes/{quote_id}` |
| Consultar planos | `GET /riskobject/v1/products/fianca-locaticia/plans` (usado em "Testar") |

Onde informar as credenciais: Cadastros > Corretoras > conexão **Pottencial / Homologação**, campos
client_id e client_secret (o segredo fica criptografado). Se a Pottencial entregar um token fixo em vez
do segredo, ele vai nos Extras: `{"access_token": "..."}`.

Como o pedido do portal vira o pedido da Pottencial (`montar_payload`):

| Portal | Pottencial |
| --- | --- |
| Pretendente (CPF ou CNPJ, nome, e-mail, telefone) | `participants` com `role = PolicyHolder` e `tenantDocumentNumber` |
| Endereço do imóvel | `riskLocation.address` e também o endereço do tomador (o portal não tem outro) |
| Finalidade | `occupation` (`Residencial` / `Commercial`) e tipo do endereço (`Residential` / `Business`) |
| Início e meses de vigência | `policyPeriodStart/End` e `startLeaseContract/endLeaseContract` |
| Aluguel, condomínio, IPTU, água, energia, gás | `expenses` e uma cobertura por verba (`basica`, `condominio`, `iptu`, `agua`, `luz`, `gas`), com importância segurada = valor x múltiplo |
| Danos, multa, pintura | coberturas `danos` (6 x aluguel), `multa-rescisao` (3 x) e `pintura` (3 x) |
| Múltiplo da garantia | `multiple` |
| Locatário já ocupa o imóvel | `inhabited` |
| % de desconto / % de agravo | `discountPercentage` / `commercialLoadingFee`, em pontos percentuais; só um dos dois |
| Corretora da cotação e a comissão dela na Pottencial (cadastro comercial ou tabela por múltiplo) | `commissionedAgents` com `role = Broker`; comissão em fração (10% = 0.1); **obrigatória** |
| Estipulante (a imobiliária), se configurado nos Extras | `commissionedAgents` com `role = PolicyOwner` |
| Número da cotação no portal | `externalControlNumber` |

Regras da Pottencial respeitadas: a cotação sempre começa no plano `Traditional`; os planos básico e
completo só podem ser escolhidos depois, entre os que a resposta trouxer em `availableplans`. Segurado
e beneficiário (o locador) entram na atualização da cotação, antes da proposta.

**Campos da Pottencial na tela da cotação.** Os mesmos parâmetros podem ser informados no fim da tela
"Nova cotação", no bloco "Dados exigidos pela Pottencial", que só aparece com ela marcada. Tudo é
opcional; o que for preenchido é gravado em `cotacoes.parametros_seguradoras` (JSON,
`{"POTTENCIAL": {...}}`, com as chaves dos Extras) e vale só para aquela cotação, com preferência sobre os
Extras da conexão (`PedidoCotacao.parametros`). Regras: a comissão só aparece e só é aceita para perfis
com a área Financeiro (`PERFIS_FINANCEIRO`); o estipulante não é aceito do perfil Cliente; campos
enviados sem a Pottencial marcada são ignorados. A ordem da comissão fica: tela → `comissao_por_multiplo`
→ cadastro comercial. Leitura e validação em `app/seguradoras/pottencial/formulario.py`. Ainda não há
pré-preenchimento: a decisão de trazer os valores da corretora × administradora ou da corretora ×
seguradora fica para depois.

Extras opcionais da conexão: `forma_pagamento` (`Boleto`, `Invoice` ou `AutomaticDebit`; padrão `Boleto`),
`parcelas` (padrão 1), `multiplo_danos`, `multiplo_multa`, `multiplo_pintura`, `cobertura_nacional`,
`estipulante_cnpj` (um CNPJ fixo, como o de teste da homologação, ou a palavra `ADMINISTRADORA` para enviar o
CNPJ da administradora da cotação; vazio = sem estipulante) e `comissao_por_multiplo` (ex.:
`{"12": 11, "15": 12, "18": 15, "24": 20, "30": 25}`: a Pottencial cadastra a taxa por múltiplo e comissão;
quando o múltiplo da cotação está na tabela, essa comissão substitui a do cadastro comercial).

Situação devolvida pela Pottencial e como aparece no portal:

| Pottencial | Portal |
| --- | --- |
| `Approved`, `ApprovedBiometry`, `Performed` | Aceita |
| `PendingBiometry` | Aceita, com o aviso de que falta a biometria facial do locatário |
| `Refused`, `Denied`, `RefusedBiometry`, `Expired` | Recusada |
| HTTP 422 na criação da cotação (texto genérico, sem cotação criada) | Recusada na análise cadastral, sem motivo informado |
| `UnderAnalysis`, `Pending`, `Creating` | Em análise; entra na consulta periódica (seção 6-C) |

O prêmio total do portal é o `grossPremium` (com IOF); o mensal é o total dividido pelos meses de
vigência. O identificador `quoteId` fica no protocolo do resultado e é ele que a consulta periódica usa,
sem criar outra cotação.

Comportamento do client (`cliente.py`): token em memória por endereço + client_id, renovado antes de
vencer; em 401 renova o token e repete uma vez; GET é repetido em 429/502/503/504; POST e PUT nunca são
repetidos sozinhos; o log registra só método, caminho e status.

**Testes reais na homologação (08/12/2026)**, com as credenciais da corretora Peaga e os CPFs fictícios
enviados pela Pottencial (ficam no e-mail da seguradora, não no repositório):

- Autenticação sem corpo na chamada funciona; "Testar" lista os planos `basic`, `complete` e `traditional`.
- CPF aprovado: a cotação volta `PendingBiometry` (aceita, falta a biometria), com prêmio por cobertura e
  `availableplans`. O endereço do imóvel foi aceito como endereço do locatário.
- A comissão em fração está certa (0.11 gerou 11% do prêmio líquido) e é obrigatória: sem ela a API responde
  400 "CommissionPercentage must be greater than zero". O adapter avisa antes de chamar.
- O estipulante de teste foi aceito como `PolicyOwner`. Comissão diferente da cadastrada para o múltiplo
  também foi aceita.
- CPF reprovado: HTTP 422 em menos de 1 s, com o texto genérico "Algo deu errado", sem cotação criada. O
  portal mostra como Recusada. Confirmar com a Pottencial se todo 422 é recusa.
- CPF de menor de idade: a cotação foi aceita (`PendingBiometry`); a recusa deve ocorrer na biometria.
- **A criação da cotação leva de 40 a 52 s.** Por isso o adapter espera no mínimo 90 s
  (`TIMEOUT_MINIMO`), mesmo que o cadastro do ambiente diga menos, e o limite por seguradora do portal
  subiu para 100 s. Se o prazo estourar, a cotação pode ter sido criada na Pottencial sem o portal saber.
- Os valores vêm como número ou como texto ("988.86"); os dois são lidos em `Decimal`.

Testes com os campos da tela (08/12/2026, à tarde):

- Boleto em 2 parcelas, com danos ao imóvel em 6 vezes o aluguel: aceita (nº 51328), sem custo de
  parcelamento; a cobertura de danos voltou com LMI de 6 x aluguel.
- Fatura (`Invoice`) em 2 parcelas: recusada com 400 "For the given policy owner payment conditions,
  Installments value must be 12". Com o estipulante de teste, a fatura só aceita 12 parcelas.
- Fatura em 12 parcelas: HTTP 502 do Cloudflare após 62 s ("origin web server returned an invalid or
  incomplete response"). Inconclusivo: a homologação pode ter criado a cotação sem devolver a resposta.

Ainda a confirmar: unidade do desconto e do agravo (não testados), validade do token, limite de chamadas,
regras de parcelas por forma de pagamento e estipulante, e se o 502 perto de 60 s é limite do gateway.

**Ambiente de testes (Pottencial real, demais simuladas):** `SEGURADORAS_MODO=mock` com
`SEGURADORAS_REAIS=POTTENCIAL`, mais a conexão Pottencial / Homologação da corretora com client_id,
client_secret e os Extras acima. Corretora sem essa conexão recebe o erro "Corretora sem conexão
cadastrada para a Pottencial", sem afetar as outras seguradoras.

Ainda não programado: atualizar cotação, biometria, carta de aprovação ou recusa, reanálise, minuta,
simulador de pagamento, proposta, emissão e renovação.

## 6-A. Consultas automáticas (BigData) e proteção de dados

**BigData** (`app/services/bigdata.py`, rotas em `app/routers/consultas.py`), base
`https://plataforma.bigdatacorp.com.br`, headers `AccessToken` e `TokenId` (variáveis `BIGDATA_*`):

| Uso no formulário de cotação | Chamada | Retorno aproveitado |
| --- | --- | --- |
| Nome pelo CPF | `POST /pessoas` `{"Datasets": "basic_data", "q": "doc{CPF}"}` | `Result[0].BasicData.Name`, `TaxIdStatus` |
| Razão social pelo CNPJ | `POST /empresas` `{"Datasets": "basic_data", "q": "doc{CNPJ}"}` | `Result[0].BasicData.OfficialName`, `TaxIdStatus` |
| Cidade/UF pelo CEP (reserva do ViaCEP) | `POST /enderecos` `{"Datasets": "counties_map", "q": "zipcode{CEP}"}` | `Result[0].CountiesData.Counties[].City/State` |

A BigData **não devolve logradouro nem bairro** pelo CEP; por isso o ViaCEP continua sendo a fonte
principal do endereço. "Não encontrado" vem com status OK e dados vazios.

Regras:

- Só há consulta se a **administradora da cotação** tiver a flag "Liberar consulta automática"
  (`Administradora.consulta_automatica`, desligada por padrão). O servidor confere; para `CLIENTE`
  vale sempre a administradora do usuário.
- As rotas são `POST /api/consultas/documento` e `/api/consultas/cep`, com CSRF; o documento vai no
  corpo para não aparecer no log de acesso.
- Cada consulta é registrada em `consultas_externas` (usuário, administradora, tipo, documento
  **mascarado**, resultado). Limite de 60 consultas por usuário por hora.

Segurança e LGPD já aplicadas:

- **Login**: 3 senhas erradas seguidas bloqueiam o usuário por 10 minutos (contador em
  `usuarios.tentativas_login`); a mensagem de erro é a mesma para e-mail inexistente e senha
  errada. Um administrador pode desbloquear na lista de usuários; redefinir a senha também libera.
- **Cabeçalhos**: `Cache-Control: no-store` em todas as páginas (dados pessoais fora do cache),
  `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`.
- **Telas de cotação** (`/cotacoes...`): seleção de texto, copiar, recortar, menu de contexto e
  impressão desabilitados, e marca d'água com o e-mail do usuário e a data/hora (a marca d'água está
  desligada por enquanto, pedido de 08/12/2026; liga com `MARCA_DAGUA=true`). Isso **inibe e
  rastreia**, mas não impede captura de tela pelo sistema operacional nem foto da tela — nenhum
  site consegue impedir.
- Colunas novas em bancos já existentes são criadas na subida por `ajustar_banco_existente()`
  (`app/main.py`), provisório até a adoção do Alembic.

### Proteção de acesso, links e arquivos (14/12/2026)

Especificação completa, com os números e o roteiro para levar as regras ao Sistema de Sinistros, em
`docs/REGRAS_SEGURANCA_ACESSO.md`. Em resumo:

- **IP real:** `contexto.ip_da_requisicao` / `protecao.ip_real`. O `X-Forwarded-For` é lido da direita para a
  esquerda, pulando redes internas e o Cloudflare. O uvicorn com `--forwarded-allow-ips="*"` usaria o primeiro IP
  da lista, que o navegador pode inventar. Depois de publicar, conferir em Administrativo > Bloqueios de acesso
  ("Seu IP, como o sistema enxerga").
- **Login** (`services/bloqueios.py`):
  - 3 erros na mesma conta, do mesmo IP, em 10 min bloqueiam a conta só naquele IP por 10 min (avisa o dono);
  - 10 erros num IP em 15 min bloqueiam o IP por 30 min no login e no "Esqueci minha senha" (avisa TI, ADMINs e
    os donos das contas tentadas);
  - 10 erros seguidos, de qualquer IP, bloqueiam a conta inteira por 10 min (avisa o dono, TI e ADMINs);
  - um alerta por bloqueio, nunca com a senha digitada;
  - desbloqueio em Administrativo > Bloqueios de acesso, ou pelo Desbloquear do cadastro de usuários.
- **Limite geral:** 300 requisições por minuto por IP, na memória (`main.py`). Ataque de volume (DDoS) se resolve
  na borda: Render ou Cloudflare.
- **Links:** `security.recusar_links`, chamado em `validar_csrf`, recusa link ou endereço de site em qualquer
  campo de formulário, menos os de `protecao.campo_aceita_link` (URL, Extras, e-mail, senha). A importação por
  planilha segue a mesma regra.
- **Arquivos:** `protecao.conferir` (uploads e importação) e `protecao.conferir_pdf` (documentos baixados das
  seguradoras):
  - o tipo vale pelo conteúdo, não pelo que o navegador informa;
  - lista de permitidos por tela;
  - recusa executáveis, scripts, nome duplo, planilha com macro e PDF com JavaScript, `/Launch` ou arquivo embutido;
  - o `defusedxml` protege a leitura dos .xlsx.

### Correções da auditoria de segurança (28/12/2026)

Auditoria estática de 28/12/2026 (card 1dfqjx71t7r). O que mudou:

- **URLs das seguradoras só em domínios autorizados.** A base URL do ambiente (Cadastros > Seguradoras) e a da
  conexão da corretora recebem tokens e segredos. Regra pura em `app/protecao/urls.py` (`problema_na_url`):
  - só `https://`, porta 443;
  - sem usuário e senha na URL;
  - sem endereço IP (interno ou externo);
  - só o domínio da seguradora ou um subdomínio dele.
- **Lista fixa no código:** `app/seguradoras/dominios.py`. Too `tooseguros.com.br`, Pottencial `pottencial.com.br`,
  Junto `juntoseguros.com`; Porto `portoseguro.com.br`, Tokio `tokiomarine.com.br` e Allianz `allianz.com.br` são os
  domínios institucionais, a confirmar quando a documentação das APIs chegar. Nem o ADMIN muda a lista pela tela:
  seguradora nova ou endereço novo exige alterar o arquivo e publicar.
- **Conferência em dois pontos:** ao salvar (as três rotas de `routers/cadastros.py`) e de novo na hora de usar
  (configuração da Too e da Pottencial, endereço do conector da Junto), para valer também para o que já estava
  gravado.
- **Sem redirecionamento:** os clients da Too, da Pottencial e da Junto chamam com `allow_redirects=False`. Uma
  resposta 3xx vira erro, e o token não segue para outro endereço.
- **Endereço público do portal:** o retorno do login OAuth da Junto e os links dos e-mails vêm de
  `acesso.url_do_portal`, que usa `APP_BASE_URL`. Sem ela, "Conectar" da Junto é recusado com aviso na tela.
- **Falha de integração na tela:** `_falha_para_tela` mostra só o status HTTP quando a seguradora respondeu; a
  mensagem completa só aparece quando o erro é do próprio portal (configuração, rede). O erro OAuth da Junto leva só
  o código (por exemplo `invalid_grant`), nunca o corpo da resposta. As mensagens de recusa de cotação continuam
  aparecendo no card, porque o usuário precisa delas.
- **Cookie de sessão:** `config.problema_na_configuracao` impede o portal de subir com `APP_BASE_URL` em https e
  `SESSION_HTTPS_ONLY` diferente de `true`.
- **Proxy (`--forwarded-allow-ips="*"`):** mantido. O IP usado no bloqueio de login e na auditoria já vem de
  `contexto.ip_da_requisicao`, que lê o X-Forwarded-For da direita; e nenhuma decisão de segurança usa mais o Host
  ou o esquema informados pelo proxy.
- **Fora do código (decisão da gestão):** segredos do `.env` local, bancos e backups na pasta de rede e o prazo de
  retenção.
- Testes em `tests/test_auditoria_seguranca.py`.

## 6-B. Redefinição de senha, auditoria e retenção (LGPD)

**E-mails** (`app/services/email.py`, `acesso.py`, `limites.py`; mesmo desenho do Sistema de Sinistros)

- **Fila no banco.** Nenhuma rota envia e-mail na hora: grava em `email_fila`, na mesma transação do
  dado, e responde. Um worker (iniciado em `main.py`, a cada `EMAIL_WORKER_SEGUNDOS`, padrão 10)
  envia em lotes de 20. Falhou: até 8 tentativas, com espera de 1, 2, 4 ... 128 minutos; depois a
  mensagem fica parada e o administrador reenvia em Administrativo > Fila de e-mails.
- **Provedor pelas variáveis de ambiente:** `BREVO_API_KEY` (API HTTPS, tem prioridade); senão
  `SMTP_HOST` (+ `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`; porta 465 ou `SMTP_SECURE=true` usa SSL);
  senão **simulação**, que não envia nada. Remetente em `MAIL_FROM` (`"Nome <email>"`).
  O Render gratuito bloqueia as portas de SMTP: lá, usar a Brevo.
- **Links e logo** usam `APP_BASE_URL` (também aceita `APP_URL`). Sem ela, o endereço da requisição só vale no
  computador local (`localhost`); fora disso o link sai vazio e o log registra o erro, para um cabeçalho Host
  forjado não mudar o destino do link.
- **LGPD:** o log traz só o número da mensagem. Mensagens com link de acesso têm o corpo apagado
  da fila depois de enviadas. A fila guarda 90 dias.
- Entregabilidade (SPF, DKIM e DMARC do domínio remetente): ver a seção 5 de
  `EMAIL-COMO-FUNCIONA.md` do projeto de Sinistros; vale igual aqui.

**Recuperação de senha** (`routers/auth.py`)

- "Esqueci minha senha" → `POST /senha/esqueci` → e-mail com link para `/senha/redefinir`.
- Token aleatório de 256 bits; no banco fica só o SHA-256 (`reset_senha`). Vale 1 hora e uma vez.
- Resposta igual para e-mail cadastrado ou não. Limites (`limites`): 5 pedidos por IP em 15 minutos
  (depois responde 429); por destinatário, 3 por hora e 1 a cada 2 minutos (aceita, mas não envia);
  10 trocas de senha por IP em 15 minutos.
- Ao trocar a senha, os logins antigos do usuário caem: a sessão guarda uma marca da senha
  (`security.marca_da_sessao`) conferida a cada requisição.
- **Só o link mais recente vale:** um pedido novo invalida os links de redefinição anteriores; redefinir
  a senha invalida todos os links de redefinição e de boas-vindas da conta (`acesso.invalidar_tokens`).
- **Regra de senha única** (`security.problema_na_senha`, usada na redefinição e no cadastro): mínimo de
  8 caracteres, máximo de 72 bytes (limite do bcrypt), letras e números, fora de uma lista de senhas
  óbvias, sem o e-mail do usuário e diferente da senha atual.
- Páginas com token na URL respondem `Referrer-Policy: no-referrer`.
- Todo pedido fica na auditoria com IP e navegador, inclusive para e-mail sem cadastro (sem guardar o que
  foi digitado), limite atingido e usuário inativo (resultado `RECUSADO`).

**"Foi você?" e "Não fui eu"** (`services/acesso.py`, `GET/POST /senha/reverter`)

- Toda troca de senha (pelo "Esqueci minha senha" ou pelo cadastro de usuários) põe na fila um aviso ao
  dono da conta com data, meio, IP e navegador da troca e o botão **"Não fui eu"**. O primeiro acesso
  (boas-vindas) não gera aviso: não havia senha conhecida a proteger.
- O link vale 7 dias e uma vez (`reset_senha`, tipo `REVERTER`). Ele guarda o hash bcrypt da senha
  anterior, a marca da senha nova e o IP/navegador da troca; o hash é apagado assim que o link é usado,
  e a retenção diária apaga links usados ou vencidos.
- O GET só mostra a confirmação (leitores de e-mail abrem links sozinhos); a reversão é o POST, com CSRF
  e limite de 10 por IP em 15 minutos. Ao confirmar:
  - se a senha ainda é a definida naquela troca, a **senha anterior volta a valer**; se já mudou de novo,
    a conta fica com uma senha aleatória que ninguém conhece (travada);
  - todos os logins abertos caem e todos os outros links da conta deixam de valer;
  - `usuarios.senha_revertida_em` é preenchido: o "Esqueci minha senha" não envia link para a conta
    (`SENHA_PEDIDO_BLOQUEADO`), o "Enviar acesso" é recusado e só um `ADMIN` define a senha;
  - a equipe de TI recebe um alerta (`EMAIL_TI_SEGURANCA`, padrão suporte.ti@, ti@ e
    desenvolvimento@grupofedcorp.com.br) com usuário, perfil, administradora, IP e navegador da troca e da
    reversão, e o link para a trilha de auditoria;
  - a auditoria registra `SENHA_REVERTIDA`.
- Só `ADMIN` libera a conta, pelo botão **Desbloquear** da lista de usuários (a lista mostra
  "Senha revertida"). O gestor `CLIENTE` libera só o bloqueio por tentativas de login.

**Boas-vindas ao criar usuário** (`routers/cadastros.py`)

- Com "Enviar e-mail de acesso" marcado (padrão), o usuário recebe o endereço do portal, o login e
  um link para **definir a própria senha** (48 horas, uso único). A senha nunca vai por e-mail.
- A senha no cadastro é opcional: vazia, o usuário nasce com uma senha aleatória que ninguém conhece.
- "Enviar acesso", na lista de usuários, manda o mesmo e-mail a um usuário existente.

**Trilha de auditoria** (tabela `auditoria`, `app/services/auditoria.py`, tela `/auditoria`, só `ADMIN`)

Cada registro tem data/hora, usuário (id, e-mail e perfil), ação, resultado (`OK`, `FALHA`,
`RECUSADO`), entidade, identificador, detalhe curto, IP, a cadeia `X-Forwarded-For` do proxy, navegador
(User-Agent), rota chamada, origem (`portal` ou a tarefa automática, como `consulta periódica`), início,
duração em ms e os **nomes** dos campos alterados. Nunca guarda nome, CPF, senha, token ou segredo. Não há
edição nem exclusão pela tela; a tela filtra por resultado e mostra o contexto em "mais".

O contexto vem de `services/contexto.py`: o middleware de `main.py` abre o contexto de cada requisição,
`security.usuario_atual` acrescenta o usuário, `contexto.submeter` leva o contexto às threads das
seguradoras e as tarefas de fundo usam `contexto.de_sistema(...)`.

**Autenticação nas seguradoras.** Os clients (Too, Pottencial e conector da Junto) emitem um evento a cada
token pedido, renovado (expiração, HTTP 401 ou refresh_token) ou recusado, e a cada registro dinâmico de
cliente da Junto (`seguradoras/eventos.py`). O ouvinte registrado em `main.py`
(`auditoria.registrar_evento_seguradora`) grava `SEG_AUTENTICACAO` com a seguradora, o servidor, o
client_id mascarado (só os 4 últimos caracteres), o HTTP, o motivo, a duração e quem disparou. Nunca o
token, o segredo ou o corpo da resposta. Uma falha na gravação não interrompe a chamada à seguradora.

**Credenciais e ambientes das seguradoras.** Criar ou alterar uma conexão registra `CRIAR`/`ALTERAR` com
os nomes dos campos que mudaram (`client_id`, `client_secret`, `base_url`, `extras.<chave>`...). O
segredo é comparado por uma impressão digital em memória e nunca vai para a auditoria; o client_id aparece
mascarado (antes → depois). Ambientes registram os valores antigos e novos (não são segredos). "Testar"
conexão ou endereço registra `TESTAR_CONEXAO` com resultado e duração. O conector da Junto registra
`CONECTAR` (início, retorno recusado ou inválido, conclusão) e `DESCONECTAR`.

| O que é registrado | Ações |
| --- | --- |
| Cotações | `CRIAR`, `VISUALIZAR` (abrir o detalhe), `GERAR_PDF`, `REPROCESSAR`, `ANONIMIZAR` |
| Documentos | `CRIAR` (anexo), `BAIXAR` |
| Cadastros (administradora, corretora, usuário, ambiente de seguradora, conexão) | `CRIAR`, `ALTERAR`, `EXCLUIR` |
| Conexões com seguradoras | `SEG_AUTENTICACAO`, `TESTAR_CONEXAO`, `CONECTAR`, `DESCONECTAR` |
| Acesso | `LOGIN`, `LOGIN_RECUSADO`, `LOGIN_BLOQUEADO`, `LOGOUT`, `DESBLOQUEAR`, `SENHA_PEDIDO`, `SENHA_PEDIDO_BLOQUEADO`, `SENHA_REDEFINIDA`, `SENHA_ALTERADA`, `SENHA_REVERTIDA` |
| Política de retenção | `RETENCAO` |

As consultas à BigData ficam na tabela própria `consultas_externas`. A listagem de cotações não é registrada.

**Retenção e exclusão** (`app/services/retencao.py`)

A LGPD não fixa prazos; manda eliminar o dado quando a finalidade acaba, salvo obrigação de guarda.
Os prazos são parâmetros e **precisam ser validados pelo encarregado de dados / jurídico**:

| Variável | Padrão | Efeito |
| --- | --- | --- |
| `RETENCAO_COTACOES_DIAS` | 1825 (5 anos) | Cotação mais antiga que isso é anonimizada |
| `RETENCAO_LOGS_DIAS` | 1825 (5 anos) | Registros de auditoria e de consultas externas mais antigos são apagados |

- Anonimizar remove nome, CPF/CNPJ, telefone, e-mail, CEP, logradouro, número, complemento, bairro,
  observações, o JSON original das seguradoras e os protocolos, e **apaga os documentos anexos**.
  Ficam cidade, UF, valores, datas e resultados. Não pode ser desfeito.
- Roda sozinha na subida do sistema e a cada 24 horas; há também o botão "Aplicar agora" em `/auditoria`.
- Pedido do titular (art. 18): botão "Excluir dados pessoais" no detalhe da cotação, só `ADMIN`.
- Ainda não há distinção entre cotação contratada e não contratada (o fluxo de apólice não existe);
  quando existir, a apólice terá prazo próprio de guarda.

## 6-C. Consulta periódica e sino de novidades

**Consulta periódica** (`services/cotacao_service.py`, `reconsultar_pendentes`)

- Um adapter devolve `RespostaCotacao(..., reconsultar=True)` quando a seguradora ainda vai decidir.
  A Junto usa para tomador sem limite ou cadastro de tomador que não respondeu a tempo; a Pottencial,
  para cotação em análise ou pendente na subscrição.
- O resultado guarda `proxima_consulta_em`, `consultar_ate` e `consultas`. Uma tarefa do sistema
  varre a cada 5 minutos e consulta de novo os que chegaram na hora.
- Se o resultado tem protocolo, a tarefa chama `adapter.consultar(pedido, credencial, protocolo)`.
  O padrão desse método é cotar de novo (Junto, que refaz o próprio fluxo); a Pottencial o sobrescreve
  para buscar a cotação que já existe, sem criar outra.
- `CONSULTA_PERIODICA_MINUTOS` (padrão 30) é o intervalo por resultado; `CONSULTA_PERIODICA_DIAS`
  (padrão 7) é o prazo máximo de espera, depois do qual o portal encerra e avisa.
- Não é webhook: o conector da Junto não avisa o portal; é o portal que pergunta.
- A tarefa só roda com o sistema no ar (no plano gratuito do Render ele dorme sem uso).

**Sino** (`routers/notificacoes.py`, tabela `notificacoes`)

- Aviso para quem criou a cotação quando a situação de uma seguradora muda na consulta periódica
  ou quando o prazo de espera se esgota. O texto traz só o número da cotação, a seguradora e a
  situação — nenhum dado pessoal.
- O sino fica no topo com o número de avisos não lidos e se atualiza a cada minuto
  (`GET /api/notificacoes/contagem`). `/notificacoes` lista os avisos e marca todos como lidos.

## 6-D. Comercial, comissões e contas a pagar

**Cadastros** (`routers/comercial.py`; ver: interno, alterar: `ADMIN`)

| Cadastro | Tabela | Observação |
| --- | --- | --- |
| Gerente comercial | `gerentes_comerciais` | Toda administradora aponta para um (exigido assim que houver gerente ativo) |
| Corretor | `corretores` | Quem recebe comissão; CPF ou CNPJ; tem um % padrão. **Não é a `Corretora`** (titular das conexões com as seguradoras, ex.: Peaga) |
| Corretores da administradora | `administradora_corretores` | 0..N por administradora, cada vínculo com o seu % |
| Condições da seguradora | `seguradoras_comercial` | % de comissão que a Peaga recebe e % de desconto |
| Administradora | `administradoras.comissao_pct`, `.gerente_id` | % de comissão da própria administradora |

**Regra do repasse** (`services/comissoes.py`): repasse = % da administradora + soma dos % dos
corretores. Se passar da comissão recebida de alguma seguradora, o sistema **alerta** (ao salvar a
administradora, ao vincular corretor e no detalhe da cotação) e não bloqueia. O % de desconto da
seguradora é só armazenado; ainda não entra em nenhum cálculo.

**Na cotação**: ela nasce com uma cópia dos corretores da administradora (`cotacao_corretores`), que
a equipe interna pode ajustar até registrar a apólice. Usuários `CLIENTE` não veem comissões.

**Apólice e contas a pagar** (`routers/financeiro.py`)

- "Registrar apólice emitida" no detalhe da cotação (seguradora aceita, número, prêmio líquido,
  nº de parcelas, 1º vencimento, início e fim da vigência) cria `apolices` e `parcelas` (mensais).
- **A comissão é sempre sobre o prêmio líquido**: líquido × %, dividido igualmente pelas parcelas
  (a sobra de centavos fica na última). À vista (1 parcela) sai de uma vez. Cada parcela guarda
  também o que a Peaga recebe da seguradora (`parcelas.comissao_seguradora`).
- Situações da comissão: `PREVISTA` → `LIBERADA` → `PAGA`. Libera quando a parcela é baixada
  (cliente pagou) ou quando a seguradora **antecipa** toda a comissão dela ("Registrar quitação
  antecipada" na apólice), o que libera todas de uma vez. Tela: Financeiro > Contas a pagar.
- **Renovação**: "Renovar apólice" na tela da apólice cria a seguinte com `renovacao_de_id`
  preenchido (vazio = seguro novo), aproveitando as comissões da cotação.
- **Comissão do gerente** (`gerentes_comerciais.comissao_pct`, Relatórios > Comissão dos gerentes):
  no período escolhido, (recebido das seguradoras − comissões pagas) das administradoras dele × %.
  Regime de caixa: conta `parcelas.comissao_recebida_em` e `comissoes_pagar.pago_em`.

**Relatórios** (`routers/relatorios.py`, só equipe interna; cada abertura fica na auditoria)

| Relatório | Filtros | O que mostra |
| --- | --- | --- |
| Apólices a vencer | período do fim da vigência, situação | Pendente / Renovada / Não será renovada (com a declaração) |
| Produção | período do início da vigência, seguradora, administradora, corretor, gerente, tipo | Apólices, prêmio líquido, a receber, repasse e resultado |
| Comissão dos gerentes | período | Recebido, pago, resultado e comissão por gerente e por administradora |

**Alerta de apólice vencida**: enquanto houver apólice com fim de vigência até hoje, sem renovação
e sem declaração, um quadro cobre a tela de todos os usuários que a enxergam (interno: todas;
`CLIENTE`: as da sua administradora). Para liberar, o usuário escreve a declaração de não renovação
(mínimo de 15 caracteres), gravada em `apolice_nao_renovacoes` com e-mail, data e hora, ou renova
a apólice. O alerta não aparece na página da própria apólice, para permitir a renovação. É uma
trava de tela; as rotas do servidor não são bloqueadas.
- A baixa da parcela é manual. O campo `parcelas.origem_pagamento` já prevê `IMPORTACAO` e `API`,
  para a importação de arquivo (layout a definir) e a consulta às seguradoras.
- Resultado simulado só gera apólice com `HOMOLOGACAO=true`.

**Importação por planilha** (`services/importacao.py`): administradoras e corretores, `.xlsx` ou
`.csv` (até 5 MB e 5.000 linhas), cabeçalho na primeira linha, com planilha modelo para baixar.
Atualiza quem já existe pelo CPF/CNPJ; linhas com erro não são gravadas e voltam listadas.

**Identidade visual**: cores do padrão cromático (primária `#104D7F`, secundária `#3F92CF`) em
`static/style.css`; logo e símbolo em `static/img/`. Telas públicas divididas ao meio: marca à
esquerda, formulário à direita.

## 6-E. Menu, logo da administradora e sinistros

- **Menu lateral** (`templates/partials/menu.html`): grupos com ícone que abrem ao clicar
  (`<details>`), o grupo da página atual já vem aberto. Grupos: Fiança locatícia, Cadastros,
  Financeiro, Relatórios, Administrativo e Sinistro; cada perfil vê só os seus. No rodapé do menu
  fica o logo da Fedcorp e, para usuários de administradora que tenha logo, o logo dela ao lado.
- **Logo da administradora**: enviado no cadastro (só `ADMIN`), PNG ou JPEG de até 500 KB,
  reconhecido pelos primeiros bytes do arquivo (SVG é recusado). Fica no banco
  (`administradoras.logo`, carregado só quando usado) e é servido em
  `/cadastros/administradoras/{id}/logo` para a equipe interna e para os usuários dela.
- **Sinistros** (`routers/sinistros.py`, tabela `sinistros`): sempre ligados a uma apólice; tipo,
  data da ocorrência, valor reclamado e descrição. Qualquer usuário cadastra e consulta (`CLIENTE`
  só nas apólices da sua administradora); situação e número na seguradora são atualizados pela
  equipe interna. A descrição é apagada quando a cotação é anonimizada.

**Tela inicial** (`routers/home.py`): painel das 500 cotações mais recentes, uma situação por
cotação — Orçamento solicitado, Em análise na seguradora, Aprovado, Recusado, Vigente (tem apólice
dentro da vigência) e Vencido. Os cartões e a caixa de busca filtram a lista no navegador. A lista
mostra pendências (seguradora com erro ou aguardando resposta, apólice não registrada, apólice
vencida sem renovação) e os dias até o fim da vigência ou da validade da cotação. Como exibe nomes
e documentos, tem a mesma proteção das telas de cotação (sem cópia/impressão, com marca d'água).
Cada linha tem a prancheta "Visualizar proposta" e o menu "opções" (Anexos e Observações), descritos
na seção 6-G.

## 6-G. Condições da cotação, consulta da proposta e contratação

**Documento da seguradora (10/12/2026).** Botão "Proposta da seguradora (PDF)" no card de resposta real aceita.
`POST /cotacoes/{id}/seguradoras/{codigo}/documento` chama `cotacao_service.baixar_documento_seguradora`, que usa
`documento_proposta` do adapter. A rota grava o arquivo como `Documento` (tipo `PROPOSTA`), registra `BAIXAR` na
auditoria e entrega o download.

- O portal não gera o arquivo: só baixa o que a seguradora disponibiliza.
- PDF binário ou em Base64 dentro de JSON é lido por `seguradoras/documentos.py`.
- **Pottencial:**
  - com `proposalId` na resposta guardada: `GET /insurance/v1/fianca-locaticia/proposals/{id}/document`;
  - antes disso: a minuta da cotação, `GET .../quotes/{quote_id}/draft`.
- **Too:**
  - PDF da cotação (passo 6.1, com o link da biometria);
  - depois da contratação: o PDF da proposta (passo 8).
- Sem documento na seguradora, a tela mostra um aviso.
- Simulador e integrações pendentes não mostram o botão (`documento_rotulo = None`).

**Campos de garantia e condições comerciais da cotação** (`cotacoes`)

| Campo | Coluna | Regra |
| --- | --- | --- |
| Múltiplo da garantia | `multiplo_garantia` | 12, 15, 18, 24, 30 ou 45 vezes o valor mensal; padrão 30 (`enums.MULTIPLOS_GARANTIA`) |
| % de desconto | `desconto_pct` | 0 a 100; não pode vir junto com o agravo |
| % de agravo | `agravo_pct` | 0 a 100; não pode vir junto com o desconto |
| Locatário já ocupa o imóvel | `imovel_habitado` | Sim ou não |

Esses campos vão no `PedidoCotacao` para todos os adapters. `pedido_da_seguradora`
(`services/cotacao_service.py`) monta o pedido de cada seguradora com as condições do cadastro
comercial dela: a comissão da corretora e, quando a cotação não pediu desconto nem agravo, o desconto
padrão daquela seguradora. Hoje só o adapter da Pottencial envia esses valores.

**Resultado em cards e "Alterar e cotar" por seguradora**

- A tela da cotação (`cotacoes/detalhe.html`) mostra um card por seguradora (`cotacoes/_card_resultado.html`):
  logotipo, situação, caixa do PDF (só aceitas), prêmio mensal e total, parcelas, LMI, botões "Alterar e cotar"
  e "Contratar", e embaixo o protocolo e a mensagem da seguradora (pendências e erros). Aceitas primeiro, por
  prêmio.
- Logotipo: `static/img/seguradoras/<codigo>.svg|png|webp|jpg`, procurado por `logo_seguradora`
  (`templating.py`); sem arquivo, o card mostra as iniciais.
- `GET/POST /cotacoes/{id}/seguradoras/{codigo}/alterar` (`exigir_operacao`, CSRF, escopo da cotação): muda o
  múltiplo da garantia, o desconto ou agravo, o imóvel ocupado e as coberturas opcionais **só daquela
  seguradora**; na Pottencial, também o bloco "Dados exigidos pela Pottencial", com as mesmas regras de perfil
  (comissão e estipulante que o perfil não vê são mantidos). Pretendente, imóvel, vigência e valores da locação
  continuam os da cotação.
- Os ajustes ficam em `cotacoes.parametros_seguradoras[<SEG>]["ajustes"]`, só com o que difere da cotação
  (`services/ajustes_seguradora.ler`). `pedido_da_seguradora(pedido, comercial, seguradora)` aplica os ajustes
  antes das condições comerciais, na cotação, na nova cotação de uma seguradora e na consulta periódica.
  `PedidoCotacao.parametros()` não devolve a chave `ajustes` (ela não vai para os Extras dos adapters).
- **Comissão mínima (21/12/2026).** Seguradora com faixa de comissão (`comissao_faixa` do adapter; Too de 10% a
  40%) e comissão zerada (sem ajuste e sem cadastro): `_comissao_minima` manda o mínimo da faixa em vez de dar
  erro. Quem vê comissões (perfis com Financeiro) tem o campo "Comissão da corretora na Too (%)" também na nova
  cotação (`too_comissao_pct`, gravado como `ajustes["comissao_pct"]`). Ao enviar com a comissão zerada, a tela
  preenche o mínimo e pergunta se o usuário mantém; "Cancelar" volta ao formulário com o cursor no campo
  (`data-comissao-min`, `data-comissao-cadastrada` e o tratamento em `app.js`).
- **Troca de CPF/CNPJ e de CEP (21/12/2026).** Mudou o documento, o nome e a situação passam a ser os do novo
  (o nome que veio da consulta anterior é apagado se o novo não for encontrado). Mudou o CEP, logradouro, bairro,
  cidade e UF são trocados e número e complemento são limpos. Vale para todas as telas com CEP. Campos de data
  recebem `max="9999-12-31"`: o ano tem no máximo 4 dígitos.
- Ao salvar, `recotar_seguradora` (`services/cotacao_service.py`) chama só aquela seguradora e atualiza o
  mesmo `CotacaoResultado` (mesmo id; a consulta periódica recomeça). Numa seguradora real, isso cria outra
  cotação na seguradora. O botão "Voltar às condições da cotação" apaga os ajustes e cota de novo.
- Bloqueios: seguradora não consultada (404), cotação anonimizada ou com apólice (409), seguradora com
  contratação solicitada (409: altere a contratação). A auditoria registra ALTERAR e REPROCESSAR com o código
  da seguradora, sem valores.
- O PDF da cotação ainda mostra as condições gerais da cotação, não os ajustes de cada seguradora.

**Consulta da proposta** (`GET /cotacoes/{id}/proposta`)

- Reúne tudo sobre a cotação: situação, imobiliária, um cartão por seguradora (situação, valor,
  parcelas estimadas, protocolo, apólice), vigência, coberturas, imóvel, pretendente, proprietário e,
  havendo apólice, o pagamento. Os dados são calculados em `dados_proposta` (`routers/cotacoes.py`).
- O painel abre a consulta em janela: o link leva `data-janela`, o navegador pede a página com o
  cabeçalho `X-Requested-With: fetch` e o servidor devolve só o miolo (`cotacoes/_proposta.html`).
  Aberto direto, o mesmo endereço devolve a página completa (`cotacoes/janela.html`).
- Situação de cada seguradora no cartão: Pré-aprovado, Recusado, Em análise, Erro na consulta,
  Expirado (aceita com a validade vencida), Contratação solicitada, Vigente ou Vencido (com apólice).
- O percentual de comissão só aparece para os perfis da área Financeiro. A consulta é registrada na
  auditoria e segue a regra de escopo das cotações (`CLIENTE` só vê as da sua administradora).

**Observações** (`GET` e `POST /cotacoes/{id}/observacoes`): leitura e alteração do texto livre da
cotação, pela janela do painel. A auditoria registra a alteração sem o texto. Cotação anonimizada
não aceita alteração.

**Contratação** (`GET` e `POST /cotacoes/{id}/contratar`, tabela `contratacoes`)

- É a segunda tela do fluxo: o usuário escolhe uma seguradora que **aceitou** a cotação e informa o
  proprietário do imóvel (locador). Há uma contratação por cotação (`cotacao_id` único), ligada ao
  resultado escolhido (`resultado_id`).
- Pagamento, obrigatório: um campo só (`pagamento` = `FORMA:parcelas`), validado contra a tabela da
  seguradora escolhida em `app/seguradoras/pagamento.py`. Regra provisória (Fedcorp, 01/12/2026) para
  todas: cartão de crédito, débito em conta corrente e boleto, à vista ou em até 12 vezes. A Porto
  Seguro tem tabela própria em `app/seguradoras/porto/pagamento.py` (cartão Porto até 60 vezes, boleto
  e cartão com 10% de desconto nas faixas curtas, fatura mensal). Seguradora nova com condições
  próprias: criar `pagamento.py` na pasta dela e registrar em `formas_da_seguradora`.
- As parcelas nunca passam dos meses de vigência. O `parcelas_max` devolvido pela seguradora ainda não
  limita a lista: entra quando as APIs informarem as condições reais.
- A contratação grava `forma_pagamento`, `parcelas` e `desconto_pagamento_pct`; o valor da parcela é
  estimativa (prêmio total, menos o desconto da condição, dividido pelas parcelas).
- Obrigatórios: CPF ou CNPJ (com dígito verificador), nome, data de nascimento (só pessoa física),
  e-mail, telefone e endereço completo. Opcionais: estado civil (`enums.ESTADOS_CIVIS`) e complemento.
- Pode ser alterada, inclusive trocando de seguradora, até existir apólice; depois responde 409.
  Resultado de outra cotação, ou que não aceitou, responde 400.
- Ao confirmar ou alterar, `_avisar_contratacao` enfileira um e-mail para `EMAIL_CONTRATACAO`, na
  mesma transação, com a seguradora, os valores, o contrato, o pretendente e o proprietário. Como
  leva dados pessoais, vai marcado como sensível: o conteúdo é apagado da fila depois do envio.
- A auditoria registra a seguradora escolhida, nunca os dados do proprietário. A anonimização da
  cotação apaga a contratação (`services/retencao.py`).
- No painel, a cotação aprovada com contratação mostra a pendência "Contratação solicitada: falta
  registrar a apólice".
- Ainda não há envio à seguradora: na Pottencial, o passo seguinte é a operação "atualizar cotação",
  com segurado e beneficiário (seção 6.4).

### PDF da cotação no modelo de relatório Fedcorp (21/12/2026)

O PDF (`services/pdf_cotacao.py`) segue o modelo do relatório de cotação do produto Condomínio:

1. **Capa:** marca, número e data, faixa com formas diagonais nas cores do tema (no lugar da foto do modelo),
   pretendente, documento, endereço do imóvel, duas colunas (locação e contrato) e a barra da administradora
   e da corretora.
2. **Cotação de seguro:** uma coluna por seguradora escolhida (logotipo de `static/img/seguradoras/`, senão o
   nome), com número da cotação, valor (total, por mês e parcelas), validade, o LMI de cada cobertura e o limite
   total. Até 4 seguradoras lado a lado; 5 ou 6 viram duas grades. Ordem: menor prêmio mensal primeiro.
3. **Franquias:** a mesma grade com a franquia de cada cobertura.
4. **Dados da cotação:** administradora, corretora, pretendente, imóvel, composição mensal, demais seguradoras
   consultadas e condições importantes.

- **Franquia em dois níveis** (relatório `docs/reports/Franquias do seguro fiança.md`):
  - dinâmico: campo opcional `franquia` (texto) em `Cobertura` (`seguradoras/base.py`), gravado em
    `CotacaoResultado.coberturas`; cada adapter preenche com o que a API trouxer (sai em negrito no PDF);
  - estático: `seguradoras/franquias_cg.py`, com a regra das condições gerais por seguradora e tipo de cobertura
    (Porto, Tokio, Pottencial e Too), o prazo de aviso e o processo SUSEP. Vale quando a cotação não traz a franquia.
  - sem os dois (Allianz e Junto, CG não lida): "Não informada"; seguradora sem a cobertura: "-".
  - O simulador não inventa franquia. Teto de multa moratória (10%, 2%) e sublimites nunca vão na coluna de franquia.
  - Mudou a versão da CG de uma seguradora: atualizar `franquias_cg.py` (e `DATA_REFERENCIA`) e o relatório.
- **Informações importantes sobre as franquias** (`_avisos_franquia`): o que é franquia/POS, destaque obrigatório na
  proposta e na apólice (Circular SUSEP 621/2021, art. 28), efeito do mínimo, limites que não são franquia, prazo de
  aviso de cada seguradora escolhida e a **nota SUSEP** (Circulares 671/2022 e 621/2021, registro automático,
  consulta pelo processo). Vigência das circulares e efeito da Lei 15.040/2024: a confirmar (pendência do relatório).
- **Pottencial:** a especificação publicada e as respostas da homologação trazem só `deductibleType` na cotação,
  sem franquia por cobertura. O adapter (`_franquia`) lê os campos prováveis (`deductibleDescription`,
  `deductible`, `deductiblePercentage`, `deductibleAmount` e variações); **falta a Pottencial confirmar o campo**.
- **Logos do topo, por administradora** (cadastro da administradora, só ADMIN): `pdf_logo_fedcorp` e
  `pdf_logo_administradora` (as duas nascem marcadas). O logo da Fedcorp fica à esquerda e o da administradora ao
  lado, na capa e no cabeçalho das páginas; dá para imprimir os dois, um só ou nenhum. O da administradora é o logo
  enviado no cadastro (o mesmo do menu); sem arquivo enviado, não aparece. Com o da Fedcorp desmarcado, o símbolo do
  rodapé também sai. A auditoria registra as duas opções.
- Rodapé de todas as páginas: símbolo, telefone e e-mail (`CONTATO_TELEFONE`, `CONTATO_EMAIL`), número da
  cotação e página. Cores só do tema (`cor_pdf`); logotipos reduzidos na memória para o arquivo ficar leve.
- Fora do PDF por enquanto: assistências (a Pottencial devolve `assistanceServices`) e os ajustes por seguradora.

## 6-F. Entrada sem login no Sistema de Sinistros FedCorp (SSO)

Implementa, do lado deste portal, a seção 3 de `docs/API-INTEGRACAO.md` do projeto de Sinistros.

| Item | Como está aqui |
| --- | --- |
| Endereço do sistema de sinistros | Variável `SINISTROS_BASE_URL` (https; http só em `localhost`) |
| Chave de integração | Uma por administradora, em `administradoras.sinistros_chave_enc`, criptografada (Fernet). Cadastrada por `ADMIN` na tela da administradora; nunca é exibida nem vai para o log |
| Rota de entrada | `GET /sinistros/entrar?destino=...`, só para usuário logado (`routers/sinistros.py`) |
| Chamada | `POST {base}/api/integracao/sso/token`, de servidor a servidor, cabeçalho `X-API-Key`, corpo `{email, nome, destino}`, tempo limite de 5 s. Nenhuma senha trafega |
| Resposta | `201` com `url` → redirecionamento `302`. O link vale 60 s e uma única vez: é pedido a cada clique e nunca é guardado |
| Destinos aceitos | `#/`, `#/sinistros`, `#/sinistros/novo`, `#/sinistros/{id}`, `#/relatorios`; qualquer outro vira `#/` |

- O portal só redireciona se a `url` devolvida for do mesmo endereço configurado.
- Falhas: `404` → "usuário sem acesso"; `400/401/403` → "entrada não autorizada" (registrada no
  log, sem a chave); sem resposta ou outro código → "indisponível". Em todas, a tela oferece o login
  tradicional do sistema de sinistros.
- Cada entrada (ou falha) fica na auditoria como `SSO_SINISTROS`, sem o link.
- Menu: para usuário de administradora com chave gravada, o grupo Sinistro abre o sistema de
  sinistros em nova aba. Sem chave, valem as telas locais de sinistro. Usuários internos não
  pertencem a uma administradora, então não usam o SSO: veem o link do login tradicional.
- Serviço: `app/services/sinistros_sso.py`.

## 6-H. Tema visual parametrizável (21/12/2026)

Padrão comum a todos os sistemas da Fedcorp, descrito em `docs/PADRAO_VISUAL.md` (o mesmo arquivo existe no
Sistema de Sinistros). Objetivo: trocar cores, fontes, raios, sombras e logos só por configuração.

- **Temas:** `app/temas/<nome>.json`. `fedcorp` é o padrão e reproduz o visual de antes (as poucas unificações
  de tons quase iguais diferem em no máximo 21/255 por canal, imperceptível). `fedcorp-noite` é um exemplo
  (marinho, marfim e ouro) para testar a troca; não é usado em produção.
- **Escolha:** variável `TEMA` (padrão `fedcorp`). Tema inexistente, chave faltando ou valor suspeito: vale o
  valor do `fedcorp`, com aviso no log; o portal nunca deixa de subir por causa do tema.
- **Código:** `app/tema.py` lê e valida o JSON contra o contrato (`CORES`, `FONTES`, `MEDIDAS`, `LOGOS`), recusa
  valores com `url(`, `;`, `{`, `}`, `<`, `@` ou `..` e gera o CSS. `GET /tema.css` (pública, em cache com
  `?v=<versão>`) entrega as variáveis; `base.html` carrega `/tema.css` antes do `style.css`. Logos e favicon vêm de
  `tema().logo(...)` nos templates.
- **Regra:** `style.css`, `app.js` e os templates não têm cor fixa (`#hex`, `rgb(`, `rgba(`), só `var(--...)`;
  transparências com `color-mix`. O teste `tests/test_tema.py` falha se aparecer cor fixa, se um tema não cumprir
  o contrato ou se as variáveis próprias (`extras`, ex.: `--painel-*` das situações da tela inicial) diferirem
  entre os temas.
- **PDF e e-mails:** `services/pdf_cotacao.py` e `services/email.py` usam `cor_pdf()`/`cor_email()` (blocos
  `pdf` e `email` do tema; faltando a chave, vale a de `cores`). O PDF continua com o azul `#1f3a5f` no tema
  padrão.
- **Tema novo:** copie `fedcorp.json`, troque os valores, confira o contraste, rode `pytest -q` e teste com
  `TEMA=<nome>`. Copie o mesmo arquivo para o Sistema de Sinistros (mesmo contrato).

## 7. Como adicionar a integração real de uma seguradora

Cada seguradora tem a própria pasta em `app/seguradoras/` (modelo completo: `pottencial/`), com um
`README.md` curto e o material de referência em `referencia/`.

1. Client de baixo nível na pasta da seguradora (`cliente.py`).
2. Adapter em `app/seguradoras/<seguradora>/adapter.py`: traduz `PedidoCotacao` para o formato da
   seguradora e a resposta para `RespostaCotacao`. Recusa de negócio é `RECUSADA`, não exceção.
   O JSON original vai em `resposta_bruta`.
3. Registrar em `ADAPTERS_REAIS` (`registry.py`) e incluir o teste de conexão em `routers/cadastros.py`.
4. Se o endereço já for conhecido, acrescentar em `AMBIENTES_PADRAO` (`services/conexoes.py`).
5. Códigos de índice de reajuste e de coberturas ficam num dicionário dentro do adapter.
6. Se a seguradora tiver operação de consulta, sobrescrever `consultar(pedido, credencial, protocolo)`:
   a consulta periódica chama esse método quando o resultado já tem protocolo.
6. Testes com `responses` (sem rede): aceita, recusa, erro HTTP e tempo esgotado.

## 8. Rodar e publicar

```powershell
cd "U:\--2021\08-PROJETO FIANCA"
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env            # preencher; chaves com: python scripts\gerar_chave.py
python -m scripts.seed_demo       # opcional: dados de demonstração
uvicorn app.main:app --reload     # http://localhost:8000
pytest -q
```

Render: `New + > Blueprint` apontando para o repositório (usa `render.yaml`). Preencher no painel
`FERNET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` e, quando forem usadas, as variáveis `JUNTO_*`.
No plano free o serviço dorme sem uso e o Postgres expira: serve para testes, não para produção.

## 9. Pendências

A lista de trabalho, com os próximos passos, fica em `docs/PENDENCIAS.md`. Resumo técnico:

- Pottencial: etapas seguintes do fluxo (atualizar cotação com o proprietário, biometria, proposta,
  emissão) e credenciais de produção. Cotação e consulta já funcionam na homologação.
- Too: URL de produção e especificação dos endpoints de fiança.
- Junto: indicar a operação que cota Fiança Locatícia (grupo Financeiro).
- Tokio, Allianz e Porto: documentação da API de fiança.
- Enviar a contratação à seguradora e baixar os documentos emitidos (hoje a apólice é registrada à mão).
- Migrações de banco (Alembic) antes de dados reais; o Postgres ainda não é coberto pelos testes.
- `SECRET_KEY` própria em cada ambiente.
- Configurar o provedor de e-mail (`BREVO_API_KEY` ou `SMTP_*`, `MAIL_FROM`) e `APP_BASE_URL`.
- Validar com o encarregado de dados os prazos de retenção (hoje 5 anos).
