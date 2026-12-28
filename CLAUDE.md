# CLAUDE.md — Projeto Fiança (Grupo Fedcorp)

Este arquivo é o contexto do projeto para o Claude Code. Leia-o inteiro antes de mudar qualquer coisa.

## 1. Objetivo

Sistema web de **cotação de seguro fiança locatícia** em várias seguradoras ao mesmo tempo, para o
Grupo Fedcorp e as administradoras (imobiliárias) clientes.

- Foco no **backend** (integrações, regras, segurança). Frontend simples, server-side (Jinja2).
- Primeira hospedagem: **Render** (testes). Depois será incorporado a um projeto maior; por isso
  a lógica de negócio fica em `services/` e `seguradoras/`, independente da camada web.
- Pasta do projeto na rede: `U:\--2021\08-PROJETO FIANCA`.

### Funcionalidades principais

1. **Nova cotação** (prioridade): envia o mesmo pedido a até 6 seguradoras em paralelo.
2. **Consultas**: lista e filtra cotações (CPF, administradora, situação, período).
3. **Documentos**: baixar PDFs de cotação gerados e documentos anexados (proposta, apólice).
4. **PDF da cotação**: quando mais de uma seguradora aceita, o usuário marca quais entram no PDF.
   Segue o modelo de relatório do produto Condomínio (`services/pdf_cotacao.py`): capa, grade com uma coluna por
   seguradora (logotipo, valor, LMI de cada cobertura), página de **franquias**, dados da cotação e as demais
   consultadas. Franquia: a da cotação (`Cobertura.franquia`, texto, preenchida pelo adapter) ou, sem ela, a regra das
   condições gerais em `seguradoras/franquias_cg.py` (fonte: `docs/reports/Franquias do seguro fiança.md`), com os
   avisos ao segurado e a nota SUSEP; sem as duas, "Não informada". Nunca inventar franquia (nem no simulador).
   Contato do rodapé em `CONTATO_TELEFONE`/`CONTATO_EMAIL`. Logos do topo configuráveis no cadastro da
   administradora (`pdf_logo_fedcorp`, `pdf_logo_administradora`): Fedcorp, o da administradora ao lado, os dois ou nenhum.
5. **Cadastros**: administradoras, corretoras (+ conexões com seguradoras) e usuários.

## 2. Seguradoras

| Código | Seguradora | Situação da integração |
| --- | --- | --- |
| `PORTO` | Porto Seguro | Pendente — aguardando documentação da API |
| `TOO` | Too Seguros | **Fiança V2 programada** (ficha → análise de crédito → cotação); aguardando as credenciais de homologação |
| `POTTENCIAL` | Pottencial | **Cotação e consulta funcionando na homologação** (API REST, testes reais em 08/12/2026); faltam as etapas de contratação |
| `TOKIO` | Tokio Marine | Pendente |
| `JUNTO` | Junto Seguros | **Conexão com o conector MCP pronta** (login OAuth, listar/chamar ferramentas); cotação a mapear |
| `ALLIANZ` | Allianz | Pendente |

`SEGURADORAS_MODO=mock` (padrão) usa `app/seguradoras/mock.py`: respostas **simuladas e
determinísticas** (mesmo CPF => mesmo resultado). CPF terminado em `00` => todas recusam.
`SEGURADORAS_MODO=real` usa os adapters reais (`registry.py`). Adapter ainda não implementado
gera status `ERRO` com mensagem clara, sem derrubar as demais seguradoras.

### Too Seguros (já levantado)

- Manual de uso da API: `docs/MANUAL_API_FIANCA_TOO.md`
- UAT: `POST https://openapi-uat.tooseguros.com.br/authentication`
- Header `Authorization: Basic base64(clientId:clientSecret)`, corpo form `grant_type=client_credentials`.
- Resposta traz `expiresIn`=36000 **e** `expires_in`=18000 (divergentes) → usamos o **menor**, renovando 5 min antes.
- O diagrama da Too fala em "URL de callback": não se aplica a client_credentials.
- Client em `app/seguradoras/too/cliente/` (cache de token thread-safe, retry em 429/5xx,
  renovação em 401, POST nunca repetido automaticamente).
- Fiança V2 (guia em `docs/guia-testes-homologacao-fianca-too-v2.md`):
  - fluxo da cotação: ficha → análise de crédito → situação → (8/16) cotação + formas de pagamento;
  - em análise, a consulta periódica acompanha pelo número da proposta (`protocolo`);
  - uma função por passo em `too/api.py`;
  - dados do pretendente no bloco "Dados exigidos pela Too" (`too/formulario.py`);
  - opções para as divergências da documentação nos Extras da conexão (bloco "Só para a Too Seguros").
- **Simulada × real:** com Client ID e Client secret na conexão da corretora, a Too deixa de ser simulada
  (`real_com_credencial` + `registry.adapter_da_conexao`), sem `SEGURADORAS_REAIS`. Os testes apagam as
  conexões da Too ao fim de cada teste (`tests/conftest.py`).
- Produção `https://open-api.tooseguros.com.br`, desativada até a homologação terminar. A homologação
  funciona de segunda a sexta, das 8h30 às 20h.
- Pendências com a Too: credenciais e os pontos da seção 11 do guia.

### Junto Seguros (conector MCP)

- Conector: `https://ms-gateway.juntoseguros.com/mcp-api-guarantee/mcp` (JSON-RPC sobre HTTP).
- **Não aceita client_credentials**: exige registro dinâmico (DCR, expira) + authorization_code com
  PKCE, ou seja, login no navegador. Fluxo no portal: Cadastros > Seguradoras > Junto Seguros >
  "Conectar" (por conexão de corretora) → login na Junto → `/cadastros/junto/callback`.
- Tokens e registro ficam em `extras_enc` da conexão (chaves `mcp` / `mcp_pendente`), criptografados;
  o access token é renovado sozinho pelo refresh token.
- Código: `app/seguradoras/junto/` (`mcp.py` = OAuth + client MCP; `adapter.py` = cotação) e `app/services/junto_conector.py`.
- **Bloqueio (30/11/2026):** a modalidade 123 Fiança Locatícia existe na Junto, mas no grupo Financeiro;
  `guarantee_v2_traditional_create` responde "Domínio não permitido para esta modalidade" e o conector não
  tem operação de cotação para esse grupo (só Tradicional, Judicial e Fiscal). Falta a Junto indicar a API.
- Pendências antigas: ver as ferramentas reais do conector (tela "Ferramentas") para mapear a cotação no
  adapter; confirmar se o endereço é produção, se há homologação e se o produto cobre fiança locatícia.

### Pottencial (API REST de Fiança Locatícia)

- Portal: `https://developers.pottencial.com.br`; especificação em `app/seguradoras/pottencial/referencia/`.
- Homologação `https://api-hml.pottencial.com.br`; produção `https://api.pottencial.com.br` (ambiente
  cadastrado DESATIVADO até a homologação terminar).
- Token: `POST /oauth/v3/access-token` com Basic `client_id:client_secret` (resposta 201); as chamadas levam
  os cabeçalhos `client_id` e `access_token`.
- Cotação: `POST /insurance/v1/fianca-locaticia/quotes`, sempre no plano `Traditional` (regra da Pottencial);
  consulta periódica por `GET .../quotes/{quote_id}` (o `quoteId` fica em `protocolo`).
- Desconto e agravo são mutuamente exclusivos e vão em pontos percentuais; comissão vai em fração e é obrigatória.
- A criação da cotação leva 40 a 52 s (o adapter espera no mínimo 90 s); recusa cadastral chega como HTTP 422.
- Reanálise de cotação recusada: `POST .../quotes/reanalysis` (mesmo `quoteId`, justificativa e anexos em base64),
  pelo bloco "Pedir reanálise" do "Alterar e cotar" (`POST /cotacoes/{id}/seguradoras/{codigo}/reanalise`). Só resposta
  real recusada com `protocolo` (a recusa 422 não tem); anexos PDF/PNG/JPEG conferidos por `protecao.conferir`, até 5
  de 5 MB, cópia em Documentos (OUTRO); depois a consulta periódica acompanha. Contrato: `aceita_reanalise` +
  `reanalisar()` no adapter.
- Extras da conexão: `estipulante_cnpj` (CNPJ fixo ou `ADMINISTRADORA`) e `comissao_por_multiplo`.
- Ambiente de testes: `SEGURADORAS_REAIS=POTTENCIAL` (as demais seguem simuladas). CPFs de teste e
  credenciais nunca entram no repositório.
- Pendências: etapas seguintes do fluxo (atualizar cotação com locador e plano, biometria, proposta,
  emissão) e credenciais de produção. Detalhes na seção 6.4 da documentação técnica.

### BigData, LGPD e segurança — Consultas automáticas (BigData) e proteção de dados

Detalhes em `docs/DOCUMENTACAO_TECNICA.md` (seção 6-A). Resumo: consultas BigData (CPF, CNPJ, CEP) só com a
flag `consulta_automatica` da administradora; rotas `POST /api/consultas/*` com CSRF e documento no corpo;
registro em `consultas_externas` com documento mascarado; limite de 60/h por usuário; login: 3 erros na
conta num mesmo IP bloqueiam a conta naquele IP por 10 min, 10 erros num IP bloqueiam o IP por 30 min e 10 erros
seguidos bloqueiam a conta inteira, com alertas por e-mail (`services/bloqueios.py`; tela Administrativo > Bloqueios
de acesso); IP real SEMPRE por `contexto.ip_da_requisicao` (o X-Forwarded-For é lido da direita; nunca
`request.client.host`); limite geral de 300 req/min por IP; nenhum campo de formulário aceita link (`recusar_links`
em `validar_csrf`; campo que precisa de URL entra em `campo_aceita_link`); arquivo enviado ou baixado de seguradora
passa por `protecao.conferir`/`conferir_pdf` (tipo pelo conteúdo, sem executável, macro nem PDF ativo); URL de
seguradora (ambiente e conexão) só https e só nos domínios FIXOS de `seguradoras/dominios.py` (seguradora nova entra
lá), conferida ao salvar e de novo no client, que nunca segue redirecionamento (`allow_redirects=False`); endereço
público do portal SEMPRE por `acesso.url_do_portal` (APP_BASE_URL; nunca `request.base_url`); falha de integração na
tela por `_falha_para_tela` (só o status HTTP, nunca o corpo da resposta); o portal não sobe com APP_BASE_URL em
https e `SESSION_HTTPS_ONLY` falso. Regras
puras em `app/protecao/` e especificação para levar ao Sistema de Sinistros em `docs/REGRAS_SEGURANCA_ACESSO.md`; e-mails por fila no banco (`email_fila` + worker; Brevo ou SMTP; seção 6-B da documentação):
toda rota que manda e-mail usa `email.enfileirar(db, ...)` na mesma transação, nunca envia direto; recuperação de
senha com token de uso único (1 h, só o hash no banco, só o link mais recente vale) e boas-vindas com link para
definir a senha; regra de senha única em `security.problema_na_senha`; toda troca de senha manda ao dono o
"Foi você?" com o link "Não fui eu" (`/senha/reverter`: restaura a senha anterior ou trava, derruba as sessões,
trava o "Esqueci" até um ADMIN desbloquear e avisa `EMAIL_TI_SEGURANCA`); toda autenticação nas seguradoras
(token, renovação, recusa, conector) vai para a auditoria pelos eventos de `seguradoras/eventos.py`, e mudança de
credencial registra os NOMES dos campos alterados, nunca valores; o contexto (perfil, IP, X-Forwarded-For,
navegador, rota, origem, início, duração, resultado) vem de `services/contexto.py` — thread nova que chame
seguradora usa `contexto.submeter`;
trilha de auditoria (`services/auditoria.py`, tela `/auditoria`, nunca grava dado pessoal) — TODA rota nova que
cria, altera, exclui, exibe ou baixa dado restrito deve chamar `auditoria.registrar`; retenção em
`services/retencao.py` (anonimiza cotações e apaga logs após RETENCAO_*_DIAS, padrão 5 anos); `Cache-Control: no-store`; telas `/cotacoes` com cópia/impressão desabilitadas e marca
d'água (desligada por enquanto: `MARCA_DAGUA=false`, padrão). Colunas novas em banco existente: `ajustar_banco_existente()` em `app/main.py`.

### Comercial e financeiro

Detalhes em `docs/DOCUMENTACAO_TECNICA.md` (seção 6-D). Resumo: gerentes comerciais, corretores (≠ `Corretora`),
% de comissão/desconto por seguradora, % da administradora e dos corretores vinculados; repasse acima da comissão
da seguradora só ALERTA; cotação copia os corretores da administradora; registrar apólice gera parcelas e
`comissoes_pagar` (PREVISTA → LIBERADA → PAGA). COMISSÃO SEMPRE SOBRE O PRÊMIO LÍQUIDO, dividida pelas parcelas;
antecipação da seguradora libera todas; renovação marcada em `apolices.renovacao_de_id`; comissão do gerente =
(recebido − pago) × % no período; relatórios em `/relatorios/*`; apólice vencida sem renovação trava a tela até
a declaração (`apolice_nao_renovacoes`). Baixa manual hoje (importação e API depois); importação de
administradoras e corretores por planilha. Percentuais sempre `Decimal` (`Pct = Numeric(5,2)`, `parse_pct`).

**Tema visual (padrão comum Fedcorp, `docs/PADRAO_VISUAL.md`, mesmo arquivo no Sistema de Sinistros):** cores,
fontes, raios, sombras e logos vêm de `app/temas/<TEMA>.json` (padrão `fedcorp`; exemplo `fedcorp-noite`), validado
por `app/tema.py` e servido em `GET /tema.css` antes do `style.css`. NENHUMA cor fixa (`#hex`, `rgb(`, `rgba(`) em
`style.css`, `app.js` ou templates: só `var(--cor-...)`, `var(--fonte-...)`, `var(--raio...)`, `var(--sombra...)`
(transparência com `color-mix`); PDF e e-mail usam `tema.ativo().cor_pdf()`/`cor_email()`; logos por
`tema().logo(...)`. Cor nova entra no contrato (`tema.CORES`), em TODOS os temas, no documento e no Sinistros.
`tests/test_tema.py` confere. Detalhes na seção 6-H da documentação técnica.

Menu lateral em `templates/partials/menu.html` (grupos `<details>`; item novo de menu entra lá). Logo da
administradora no cadastro (PNG/JPEG, no banco). Sinistros em `routers/sinistros.py`, ligados a apólice.

SSO com o Sistema de Sinistros FedCorp: `services/sinistros_sso.py` + `GET /sinistros/entrar` (seção 6-F da
documentação técnica). Chave por administradora, criptografada; link pedido a cada clique, nunca guardado.

## 3. Perfis de usuário e permissões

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

Regras implementadas no servidor (nunca confiar no formulário):
- `CLIENTE`: `administradora_id` e `corretora_id` vêm do cadastro, ignorando o que vier no POST.
- Cotação/documento de outra administradora retorna **404** para `CLIENTE`.
- Credenciais das seguradoras: rotas só com `exigir_admin`; segredos nunca voltam para a tela.
- `CLIENTE` no cadastro de usuários: perfil e administradora vêm de quem está logado; usuário de outra
  administradora ou de outro perfil responde **404**.
- Rota nova: escolha a dependência da área (`exigir_*`), nunca só `usuario_atual`, salvo se for para todos.

## 4. Cadastros

**Administradora**: razão social, nome fantasia, CNPJ (validado), CRECI, e-mail, telefone,
endereço completo, **corretora padrão** (obrigatória para seus usuários CLIENTE cotarem), ativa.

**Corretora**: razão social, nome fantasia, CNPJ, código SUSEP, e-mail, telefone, ativa.
Cada corretora tem N **conexões** (`CredencialSeguradora`), uma por seguradora × ambiente
(`HOMOLOGACAO`/`PRODUCAO`): base URL, client_id, **client_secret criptografado (Fernet)**,
código do corretor na seguradora e `extras` (JSON criptografado, para o que cada API exigir).
Na cotação, a conexão de PRODUÇÃO tem preferência sobre a de HOMOLOGAÇÃO. Botão **Editar** em cada conexão
(`GET/POST /cadastros/credenciais/{id}/editar`, só ADMIN): muda ambiente, base URL, client_id, código, Extras e
situação; segredo em branco = mantido; Extras secretos aparecem como `••••••` (mantidos se não mexer); a
auditoria leva só os nomes dos campos.

**Seguradora** (`/cadastros/seguradoras`, só ADMIN): parâmetros de conexão por seguradora × ambiente
(`SeguradoraAmbiente`): base URL (https), caminho da autenticação, timeout, antecedência de renovação
do token, observações, ativo. Valem para todas as corretoras; a base URL da conexão da corretora,
se preenchida, tem preferência. Ambiente inativo não é usado nas cotações. O ambiente de homologação
da Too é criado no 1º start (`services/conexoes.py`). A tela também lista as conexões das corretoras
com "Testar" (autenticação) e tem "Testar endereço" (sem credenciais).

**Usuário**: nome, e-mail (login), senha (bcrypt, mínimo 8), perfil, administradora (se CLIENTE), ativo.

## 5. Campos da cotação

- **Administradora / corretora** (conforme perfil).
- **Pretendente**: nome, **CPF** (dígito verificador), **telefone** (10/11 dígitos), **e-mail**.
- Trocar o CPF/CNPJ ou o CEP na tela troca TUDO o que veio da consulta (nome e situação; logradouro, bairro, cidade,
  UF, e limpa número e complemento). Campos de data: ano de no máximo 4 dígitos (`max` posto pelo `app.js`).
- **Endereço completo do imóvel em análise**: CEP (preenche via ViaCEP), logradouro, número,
  complemento, bairro, cidade, UF, finalidade (residencial/comercial).
- **Contrato**: vigência **1 a 60 meses**, início da vigência, **índice de reajuste**:
  IGP-M, IGP-DI, IPC, IPCA, INPC, ICV, SALMIN, TJSP, IVAR, INCC, IPC-FGV.
- **Garantia e condições comerciais**: múltiplo da garantia (12, 15, 18, 24, 30 ou 45 vezes o valor mensal;
  padrão 30), **% de desconto** ou **% de agravo** (nunca os dois; em branco vale o desconto cadastrado para
  cada seguradora) e se o locatário já ocupa o imóvel.
- **Valores mensais da locação**: aluguel (obrigatório), água, condomínio, gás canalizado, IPTU, energia.
- **Coberturas opcionais**: danos ao imóvel, multa contratual, pintura interna
  (a cobertura básica de aluguel e encargos é sempre incluída).
- **Seguradoras a consultar** (checkbox, padrão todas) e observações.
- **Dados exigidos pela Pottencial** (fim da tela, só com ela marcada, tudo opcional): estipulante, comissão (só
  perfis com Financeiro), forma de pagamento, parcelas, múltiplos de danos/multa/pintura e cobertura nacional.
  Gravados em `Cotacao.parametros_seguradoras["POTTENCIAL"]` com as chaves dos Extras da conexão, que eles
  substituem; em branco vale a conexão. Leitura e validação em `seguradoras/pottencial/formulario.py`.

**Resultado em cards** (`cotacoes/_card_resultado.html`): um card por seguradora com logotipo
(`static/img/seguradoras/<codigo>.svg|png`, senão iniciais), valores, botões e mensagens. **Alterar e cotar**
(`GET/POST /cotacoes/{id}/seguradoras/{codigo}/alterar`) muda as condições só daquela seguradora (múltiplo,
desconto/agravo, coberturas opcionais, imóvel ocupado e, na Pottencial, os campos dela) e cota só ela de novo,
atualizando o mesmo `CotacaoResultado`. Os ajustes ficam em `parametros_seguradoras[<SEG>]["ajustes"]`, só com o que
difere da cotação, e entram no pedido por `services/ajustes_seguradora.py` (via `pedido_da_seguradora`).
Comissão por seguradora (`ajustes["comissao_pct"]`, só perfis com Financeiro, fora da Pottencial que tem campo
próprio): vale sobre a cadastrada e é validada pela faixa do adapter (`comissao_faixa`; Too 10% a 40%). Na nova
cotação o mesmo ajuste entra pelo campo `too_comissao_pct` do bloco da Too. Comissão ZERADA em seguradora com faixa:
o pedido vai com o mínimo (`_comissao_minima` em `cotacao_service`); a tela preenche o mínimo e pergunta se mantém
(`data-comissao-min` + `app.js`; Cancelar volta com o cursor no campo).
Bloqueado com contratação solicitada para aquela seguradora, apólice registrada ou cotação anonimizada.
**Proposta da seguradora (PDF)**: botão no card de resposta REAL aceita (`POST /cotacoes/{id}/seguradoras/{codigo}/documento`).
O portal não monta nada: baixa na hora o documento que a seguradora disponibiliza na API (`documento_proposta` do
adapter, `documento_rotulo` liga o botão) e guarda uma cópia em Documentos (tipo PROPOSTA). Pottencial: documento da
proposta ou, antes dela, a minuta da cotação (`quotes/{id}/draft`); Too: PDF da cotação (passo 6.1) e, depois da
contratação, o da proposta (passo 8). Indisponível na seguradora = aviso na tela. Seguradora nova: implementar os dois.

**Contratação** (segunda tela, `GET/POST /cotacoes/{id}/contratar`, tabela `contratacoes`, uma por cotação):
depois de escolher uma seguradora que ACEITOU, o usuário informa o pagamento e o proprietário (locador), tudo
obrigatório. Formas e parcelas vêm de `app/seguradoras/pagamento.py` (regra provisória: cartão, débito em conta
e boleto, à vista ou até 12x; a Porto tem tabela própria em `porto/pagamento.py`). Dados do proprietário:
CPF/CNPJ, nome, data de nascimento (só PF), e-mail, telefone e endereço completo; estado civil é opcional.
Ao confirmar ou alterar, enfileira um e-mail com os dados para `EMAIL_CONTRATACAO` (padrão
segurofianca@grupofedcorp.com.br; vazio = não avisa), marcado como sensível. Pode ser alterada até a
apólice ser registrada; é apagada junto com os dados pessoais da cotação (retenção). A consulta completa
fica em `GET /cotacoes/{id}/proposta` (janela "Visualizar proposta" do painel).

## 6. Arquitetura

```
app/
  main.py               FastAPI, sessão, handlers de erro, criação de tabelas, admin inicial
  config.py             variáveis de ambiente (.env em dev)
  database.py           engine/sessão SQLAlchemy (SQLite local, Postgres no Render)
  models.py             Usuario, Administradora, Corretora, CredencialSeguradora, SeguradoraAmbiente,
                        Cotacao, CotacaoResultado, Documento
  enums.py              perfis, seguradoras, índices, status, listas do formulário
  security.py           bcrypt, Fernet, CSRF, usuário atual, exigir_admin/exigir_interno
  validators.py         CPF, CNPJ, e-mail, telefone, moeda (pt-BR)
  templating.py         Jinja2 + filtros (moeda, cpf, cnpj, telefone, dt = horário de Brasília)
  routers/              auth, home, cotacoes, documentos, cadastros
  services/
    cotacao_service.py  monta PedidoCotacao, carrega credenciais, chama seguradoras em paralelo
    conexoes.py         ambientes das seguradoras + montagem da conexão (credencial + ambiente)
    pdf_cotacao.py      PDF com ReportLab (sem dependência de sistema)
  seguradoras/
    base.py             contrato: PedidoCotacao -> RespostaCotacao (formato interno único)
    registry.py         escolhe mock ou real
    mock.py             simulador
    <seguradora>/       UMA PASTA POR SEGURADORA (too, junto, pottencial, porto, tokio, allianz):
                        adapter.py, client HTTP, referencia/ (especificações, protótipos) e README.md
  tema.py, temas/       tema visual parametrizável (TEMA; docs/PADRAO_VISUAL.md)
  templates/, static/   frontend simples (CSS próprio só com variáveis do tema, JS sem dependências)
scripts/                gerar_chave.py, seed_demo.py
tests/                  pytest (app + client Too)
```

Fluxo da cotação: formulário → validação → grava `Cotacao` → `processar_cotacao` dispara um
thread por seguradora (timeout 100 s, `TIMEOUT_POR_SEGURADORA`) → cada resposta vira `CotacaoResultado`
(`ACEITA`/`RECUSADA`/`EM_ANALISE`/`ERRO`) → tela de resultado → PDF com as aceitas marcadas
→ `Documento` gravado no banco (disco do Render é efêmero).

## 7. Como adicionar a integração real de uma seguradora

Tudo da seguradora fica na pasta dela, `app/seguradoras/<seguradora>/` (modelo completo: `pottencial/`).

1. Client HTTP com autenticação/sessão na pasta (`cliente.py` ou `cliente/`).
2. `adapter.py` com uma classe `SeguradoraAdapter`, exportada no `__init__.py` da pasta:
   - traduzir `PedidoCotacao` → payload da API (índice, coberturas, valores, vigência);
   - traduzir a resposta → `RespostaCotacao` (recusa de negócio = `RECUSADA`, não exceção);
   - guardar o JSON original em `resposta_bruta` para auditoria.
3. Registrar em `ADAPTERS_REAIS` (`registry.py`) e, se possível, implementar o "Testar conexão"
   em `routers/cadastros.py`.
4. Testes com `responses` (sem rede), cobrindo aceita, recusa, erro HTTP e timeout.
   Se a seguradora tiver operação de consulta, sobrescrever `consultar(pedido, credencial, protocolo)`:
   a consulta periódica usa esse método para não criar outra cotação.
5. Mapear o índice de reajuste e as coberturas para os códigos da seguradora num dicionário
   no próprio adapter — nunca espalhar códigos de seguradora pelo resto do sistema.

## 8. Convenções

- **Banco: toda tabela tem PK e ao menos uma FK (de saída ou de entrada); não há tabela solta.** Coluna que
  guarda uma seguradora aponta para `seguradoras.codigo`. Exceção só com justificativa em
  `tests/test_modelo_dados.py`, em `docs/DOCUMENTACAO_TECNICA.md` (seção 4.1) e em `docs/MANUAL_DO_SISTEMA.md`.
  Mudou FK ou CHECK de tabela existente no SQLite: `python -m scripts.reconstruir_banco_sqlite`.
- Toda FK nova leva `index=True` (ou é a 1ª coluna de uma restrição única); relatórios e listas carregam
  relacionamentos com `selectinload` ou somas agrupadas, nunca uma consulta por linha.

- Python 3.12, código e mensagens em **português**; nomes de domínio em pt-BR.
- Dinheiro sempre `Decimal` / `Numeric(12,2)`; nunca `float`.
- CPF/CNPJ/CEP/telefone gravados **só com dígitos**; formatar só na exibição.
- Datas gravadas em UTC; exibir com o filtro `|dt` (America/Sao_Paulo).
- Todo POST de formulário leva `csrf_token` e usa `Depends(validar_csrf)`.
- Nunca logar tokens, segredos, CPF completo ou payloads com dados pessoais (LGPD).
- Segredos só em variáveis de ambiente / cofre. `FERNET_KEY` **não pode mudar** depois que
  houver credenciais salvas (elas ficariam ilegíveis).
- Rodar `pytest -q` antes de cada commit.

## 9. Rodar localmente (Windows / VS Code)

```powershell
cd "U:\--2021\08-PROJETO FIANCA"
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env          # depois preencha; gere chaves com:
python scripts\gerar_chave.py
python -m scripts.seed_demo     # opcional: dados e usuários de demonstração
uvicorn app.main:app --reload   # http://localhost:8000
pytest -q
```

Usuários demo (seed): `admin@demo.local`, `fedcorp@demo.local`, `financeiro@demo.local`, `cliente@demo.local` — senha `Demo@1234`.

> Dica: o venv em unidade de rede fica lento. Se incomodar, crie o `.venv` numa pasta local
> (ex.: `C:\venvs\fianca`) e aponte o VS Code para ele.

## 10. Deploy no Render

1. Subir o projeto para um repositório Git (GitHub/GitLab).
2. Render → **New + → Blueprint** → selecionar o repositório (usa `render.yaml`: web + Postgres).
3. Preencher `FERNET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` no painel. O admin é criado no 1º start.
4. Plano free: o serviço "dorme" sem uso (1º acesso demora ~1 min) e o Postgres free expira;
   serve para testes, não para produção.

## 11. Próximos passos (backlog)

- [ ] Receber especificações das APIs (Too, Porto, Pottencial, Tokio, Junto, Allianz) e implementar adapters.
- [ ] Alembic (migrações) no lugar de `create_all` antes de dados reais.
- [x] Logo e identidade visual Fedcorp no topo e no login (falta no PDF da cotação).
- [ ] Processamento assíncrono (fila) se alguma seguradora demorar mais que alguns segundos.
- [x] Consulta periódica (`reconsultar=True` no adapter → `reconsultar_pendentes`) e sino de novidades
      (`notificacoes`). Detalhes em `docs/DOCUMENTACAO_TECNICA.md`, seção 6-C.
- [ ] Fluxo pós-cotação: proposta → emissão → apólice (download automático dos documentos). Já existe a
      contratação com os dados do proprietário; falta enviá-la à seguradora (na Pottencial: atualizar cotação).
- [x] Trilha de auditoria e política de retenção LGPD (prazos a validar com o DPO).
- [x] Recuperação de senha por e-mail e bloqueio após tentativas de login (falta configurar o SMTP).
- [ ] API JSON (`/api/...`) para integração com o projeto maior.
