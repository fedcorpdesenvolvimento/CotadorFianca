# Fedcorp Fiança — Manual do Sistema (guia do programador)

**Versão:** 10/12/2026

Este manual descreve, para quem vai manter ou evoluir o código, como o portal Fedcorp Fiança é feito: tecnologias,
arquitetura, fluxo dos dados, modelo do banco, integrações externas, rotas, segurança, configuração, testes e
publicação. Foi conferido contra o código em 10/12/2026; quando a documentação técnica
(`docs/DOCUMENTACAO_TECNICA.md`) e o código divergem, vale o código e a divergência está listada no Apêndice A.

Este documento **não contém senhas, chaves, tokens, identificadores de cliente nem CPFs/CNPJs reais**. Ele diz
onde cada segredo fica e como é usado; os valores ficam no `.env` (desenvolvimento), no painel do Render ou
criptografados no banco.

Documentos relacionados: `CLAUDE.md` (contexto e regras do projeto), `docs/DOCUMENTACAO_TECNICA.md` (detalhes
de negócio e de cada integração), `docs/PENDENCIAS.md` (lista de trabalho),
`docs/guia-testes-homologacao-fianca-too-v2.md` (roteiro da Too) e o `README.md` de cada pasta em
`app/seguradoras/`.

[TOC]

## 1. Visão geral

O portal cota **seguro fiança locatícia** em até seis seguradoras ao mesmo tempo, para o Grupo Fedcorp e as
administradoras (imobiliárias) clientes. O usuário preenche um pedido; o servidor consulta as seguradoras em
paralelo, grava a resposta de cada uma, mostra o resultado em cards e gera um PDF comparativo. Depois vêm a
contratação (dados do proprietário e do pagamento), o registro da apólice emitida, as parcelas e as comissões.

| Item | Valor |
| --- | --- |
| Tipo de aplicação | Web, páginas renderizadas no servidor (sem SPA) |
| Linguagem | Python 3.12 (o Render usa 3.12.7) |
| Framework web | FastAPI + Starlette, templates Jinja2 |
| Persistência | SQLAlchemy 2 (ORM declarativo, `Mapped[...]`) |
| Banco | SQLite em desenvolvimento (`fianca.db`); PostgreSQL no Render |
| Hospedagem de testes | Render (`render.yaml`: serviço web + Postgres, plano free) |
| Testes | `pytest -q`, sem rede (HTTP simulado com `responses`) |
| Pasta do projeto | `U:\--2021\08-PROJETO FIANCA` |

Seguradoras e situação das integrações (10/12/2026):

| Código | Seguradora | Como conecta | Situação no código |
| --- | --- | --- | --- |
| `POTTENCIAL` | Pottencial | API REST, token por client_id + client_secret | Cotação e consulta funcionando na homologação (testes reais em 08/12/2026); faltam as etapas de contratação |
| `TOO` | Too Seguros | API REST, OAuth2 client_credentials | Fiança Locatícia V2 programada (ficha, análise de crédito, situação, cotação, formas de pagamento); aguarda credenciais de homologação |
| `JUNTO` | Junto Seguros | Conector MCP, OAuth2 com login no navegador (PKCE) | Conexão pronta; cotação bloqueada: o conector não tem operação para Fiança Locatícia (grupo Financeiro) |
| `PORTO` | Porto Seguro | A definir | Adapter pendente (responde ERRO claro) |
| `TOKIO` | Tokio Marine | A definir | Adapter pendente |
| `ALLIANZ` | Allianz | A definir | Adapter pendente |

## 2. Linguagens, frameworks e bibliotecas

### 2.1 Linguagens

| Camada | Linguagem | Observação |
| --- | --- | --- |
| Servidor | Python 3.12 | Código, nomes de domínio e mensagens em português |
| Telas | HTML (Jinja2) | `app/templates/` |
| Estilo | CSS próprio | `app/static/style.css` (primária `#104D7F`, secundária `#3F92CF`) |
| Navegador | JavaScript puro, sem dependências | `app/static/app.js` (máscaras, ViaCEP, consultas BigData, janela da proposta, sino) |
| Banco | SQL gerado pelo SQLAlchemy | SQL manual só em `ajustar_banco_existente()` e no script de reconstrução do SQLite |

Não há etapa de build de front-end, `npm` nem bibliotecas JavaScript de terceiros.

### 2.2 Dependências (`requirements.txt`)

| Pacote | Versão mínima | Papel no projeto |
| --- | --- | --- |
| `fastapi` | 0.115 | Framework web: rotas, dependências (`Depends`), tratamento de erros |
| `uvicorn[standard]` | 0.30 | Servidor ASGI (`uvicorn app.main:app`) |
| `sqlalchemy` | 2.0 | ORM e criação das tabelas (`Base.metadata.create_all`) |
| `psycopg[binary]` | 3.2 | Driver PostgreSQL (Render); a URL é normalizada para `postgresql+psycopg://` |
| `jinja2` | 3.1 | Templates das páginas e dos e-mails |
| `python-multipart` | 0.0.9 | Leitura de formulários e uploads (`request.form()`) |
| `itsdangerous` | 2.2 | Assinatura do cookie de sessão (`SessionMiddleware`) |
| `bcrypt` | 4.1 | Hash das senhas dos usuários |
| `cryptography` | 42 | Fernet: criptografia das credenciais das seguradoras e da chave de sinistros |
| `reportlab` | 4.2 | PDF da cotação (puro Python, roda no Render sem pacotes de sistema) |
| `python-dateutil` | 2.9 | `relativedelta` para vigências e vencimentos |
| `python-dotenv` | 1.0 | Carrega o `.env` em desenvolvimento |
| `requests` | 2.31 | Chamadas HTTP às seguradoras, BigData, Brevo e Sistema de Sinistros |
| `urllib3` | 2.0 | `Retry` dos clients HTTP (novas tentativas em 429/5xx, só métodos idempotentes) |
| `openpyxl` | 3.1 | Importação de administradoras e corretores por planilha `.xlsx` |
| `pytest` | 8.0 | Testes |
| `httpx` | 0.27 | Exigido pelo `TestClient` do FastAPI |
| `responses` | 0.25 | Simula as APIs externas nos testes (nenhum teste usa a rede) |

Pydantic chega como dependência do FastAPI, mas o projeto **não** usa `pydantic-settings`: a configuração é um
`dataclass` congelado (`Settings`) preenchido por `os.getenv` em `app/config.py` (seção 9.1). Os formulários são
lidos com `await request.form()` e validados à mão em cada router (`app/validators.py`), não por modelos Pydantic.

Bibliotecas da biblioteca padrão com papel relevante: `concurrent.futures.ThreadPoolExecutor` (seguradoras em
paralelo), `asyncio` (tarefas de fundo), `zoneinfo` (horário de Brasília), `decimal` (dinheiro), `smtplib`
(e-mail por SMTP), `hashlib`/`secrets` (tokens, PKCE, CSRF).

### 2.3 Bancos de dados e hospedagem

| Ambiente | Banco | Observações |
| --- | --- | --- |
| Desenvolvimento | SQLite, arquivo `fianca.db` na raiz | `PRAGMA foreign_keys=ON` ligado em toda conexão (`app/database.py`); `check_same_thread=False` |
| Testes | SQLite temporário | Criado por `tests/conftest.py` numa pasta temporária |
| Render | PostgreSQL (`fedcorp-fianca-db`) | `DATABASE_URL` vem do banco do Blueprint; `postgres://` vira `postgresql+psycopg://` |

O disco do Render é efêmero: por isso PDFs, anexos e logos ficam **no banco** (`LargeBinary`). Se o serviço subir
no Render com SQLite (variável `RENDER` presente e `DATABASE_URL` em `sqlite`), o log registra o aviso
"BANCO TEMPORÁRIO" (`config.banco_temporario`).

## 3. Arquitetura e estrutura de diretórios

### 3.1 Princípio de camadas

A regra de negócio fica em `app/services/` e `app/seguradoras/`, **independente da camada web**: esses módulos
recebem uma `Session` do SQLAlchemy e objetos do modelo, nunca `Request` (exceção: `auditoria.registrar` e
`retencao` aceitam o `Request` só para ler o IP). Os routers só leem o formulário, validam, conferem permissão e
escopo, chamam os serviços e renderizam. Isso permite incorporar o núcleo a um projeto maior depois.

```
 Navegador ──HTTP──> routers/ (FastAPI, Jinja2) ──> services/ ──> seguradoras/<seguradora>/
                         │                              │                 │
                         │                              v                 v
                         └──────── models.py (SQLAlchemy) <──── APIs externas (requests)
```

Regras práticas:

- Código específico de uma seguradora (URLs, códigos de índice e de cobertura, formatos) fica **só** na pasta
  dela. O resto do sistema fala o formato interno `PedidoCotacao` → `RespostaCotacao` (`seguradoras/base.py`).
- Os adapters rodam em threads **sem acesso ao banco**: tudo de que precisam chega descriptografado na
  `CredencialConexao` montada antes (`services/conexoes.montar_conexao`).
- Listas fixas do domínio (perfis, seguradoras, índices, status, múltiplos) ficam em `app/enums.py`.

### 3.2 Árvore do projeto

```
08-PROJETO FIANCA/
  app/
    main.py                FastAPI, middlewares, handlers de erro, lifespan (create_all, ajustes, admin
                           inicial, seguradoras e ambientes padrão, tarefas de fundo)
    config.py              Settings (variáveis de ambiente) e banco_temporario()
    database.py            engine, SessionLocal, Base, get_db; PRAGMA foreign_keys no SQLite
    models.py              26 tabelas (seção 5)
    enums.py               Perfil, PERFIS_*, Seguradora, SEGURADORAS_SOMENTE_PJ, Ambiente, IndiceReajuste,
                           FinalidadeImovel, StatusCotacao, StatusResultado, TipoDocumento, listas do formulário
    security.py            bcrypt, Fernet, CSRF, usuario_atual, exigir_*, escopo de administradora
    validators.py          CPF, CNPJ, e-mail, telefone, moeda e percentual (parse e formatação pt-BR)
    templating.py          Jinja2, filtros (moeda, cpf, cnpj, telefone, dt), logo_seguradora, render, flash
    routers/
      auth.py              login, logout, "Sair" da homologação, esqueci/redefinir senha
      home.py              painel inicial
      cotacoes.py          nova cotação, detalhe, PDF, contratação, proposta, observações, reprocessar,
                           alterar e cotar, anonimizar
      documentos.py        lista, download e anexos
      cadastros.py         administradoras, corretoras, conexões (credenciais), Junto MCP, seguradoras, usuários
      comercial.py         gerentes, corretores, importação por planilha, logo, chave de sinistros,
                           vínculos administradora × corretor, condições comerciais da seguradora
      financeiro.py        corretores da cotação, registro de apólice, renovação, não renovação, baixas,
                           quitação antecipada, pagamento de comissões, contas a pagar
      relatorios.py        apólices a vencer, produção, comissão dos gerentes
      sinistros.py         SSO com o Sistema de Sinistros e telas locais de sinistro
      consultas.py         /api/consultas/* (BigData)
      notificacoes.py      sino (/api/notificacoes/contagem e /notificacoes)
      auditoria.py         trilha de auditoria e "Aplicar retenção agora"
      emails.py            fila de e-mails (Administrativo)
    services/
      cotacao_service.py   monta o pedido, carrega a conexão, chama as seguradoras em paralelo,
                           recotar_seguradora, reconsultar_pendentes, notificar
      ajustes_seguradora.py condições próprias de uma seguradora ("Alterar e cotar")
      conexoes.py          seguradoras, ambientes padrão, montagem da CredencialConexao
      junto_conector.py    login OAuth/PKCE e tokens do conector MCP da Junto
      pdf_cotacao.py       PDF comparativo (ReportLab)
      comissoes.py         repasse, apólice, parcelas, contas a pagar, comissão dos gerentes
      importacao.py        planilhas de administradoras e corretores (.xlsx/.csv)
      bigdata.py           BigDataCorp (CPF, CNPJ, CEP)
      email.py             fila de e-mails, worker, Brevo/SMTP/simulação, modelos de e-mail
      acesso.py            links de acesso por e-mail (redefinição e boas-vindas)
      limites.py           limitador de requisições guardado no banco
      auditoria.py         registrar() da trilha de auditoria
      retencao.py          anonimização e prazos de retenção (LGPD)
      sinistros_sso.py     entrada sem login no Sistema de Sinistros
    seguradoras/
      base.py              contrato: CredencialConexao, PedidoCotacao, RespostaCotacao, SeguradoraAdapter,
                           AdapterPendente
      registry.py          ADAPTERS_REAIS, get_adapter, adapter_da_conexao
      mock.py              simulador determinístico
      pagamento.py         formas e parcelas da contratação (regra provisória)
      too/                 adapter.py, api.py (um método por passo), formulario.py, cliente/ (token, retry),
                           referencia/ (openapi-v1.yaml e protótipo do client)
      pottencial/          adapter.py, cliente.py, formulario.py, referencia/ (OpenAPI de fiança)
      junto/               adapter.py, mcp.py (OAuth + client MCP), referencia/
      porto/               adapter.py (pendente), pagamento.py (tabela própria da Porto)
      tokio/, allianz/     adapter.py (pendente)
    templates/             base.html, partials/ (menu.html, campo.html, carregando.html), cotacoes/,
                           cadastros/, financeiro/, relatorios/, sinistros/, documentos/ e telas avulsas
    static/                style.css, app.js, img/ (logo, símbolo, img/seguradoras/<codigo>.png|svg)
  scripts/
    gerar_chave.py         gera SECRET_KEY e FERNET_KEY
    seed_demo.py           dados e usuários de demonstração
    reconstruir_banco_sqlite.py  recria tabelas SQLite cujas FKs/CHECKs não conferem, mantendo os dados
  tests/                   pytest (conftest.py + um arquivo por área)
  docs/                    documentação técnica, pendências, guias das seguradoras e este manual
  render.yaml              Blueprint do Render
  requirements.txt, pytest.ini, .env.example, CLAUDE.md, README.md
```

### 3.3 Subida da aplicação (`lifespan` em `app/main.py`)

```
uvicorn app.main:app
  └─ lifespan
       1. aviso se o banco for temporário (SQLite no Render)
       2. Base.metadata.create_all(engine)        cria tabelas novas
       3. ajustar_banco_existente()               colunas e índices acrescentados depois
       4. criar_admin_inicial()                   ADMIN_EMAIL/ADMIN_PASSWORD se não houver usuários
       5. garantir_seguradoras(db)                tabela `seguradoras` = enum Seguradora
       6. garantir_ambientes_padrao(db)           AMBIENTES_PADRAO (não sobrescreve o que foi editado)
       7. tarefas de fundo (asyncio):
            _retencao_diaria       na subida e a cada 24 h
            _consulta_periodica    varredura a cada 5 min (MINUTOS_ENTRE_VARREDURAS)
            _worker_email          a cada EMAIL_WORKER_SEGUNDOS (0 = desligado)
```

As tarefas chamam funções síncronas com `asyncio.to_thread`, cada uma com a própria sessão, e registram a exceção
sem morrer. Só rodam com o serviço no ar (no plano free do Render o serviço dorme sem uso).

Middlewares e handlers:

| Peça | Função |
| --- | --- |
| `SessionMiddleware` | Cookie assinado com `SECRET_KEY`, `same_site=lax`, `https_only=SESSION_HTTPS_ONLY`, validade de 10 h |
| `_cabecalhos_de_seguranca` | `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin` e `Cache-Control: no-store` em tudo que não é `/static` |
| `NaoAutenticado` | Redireciona para `/login?next=<caminho>` (303) |
| `StarletteHTTPException` | JSON `{"detail": ...}` em `/api/*`; página `erro.html` nas demais |
| `/healthz` | Resposta `ok` (health check do Render) |

A documentação automática do FastAPI está desligada (`docs_url=None`, `redoc_url=None`).

## 4. Fluxo de dados

### 4.1 Ciclo de vida de uma requisição

```
Requisição
  │
  ├─ SessionMiddleware: lê o cookie assinado (uid, sv, csrf, mensagens flash)
  ├─ Rota com Depends:
  │    get_db               abre a Session (fechada no fim)
  │    usuario_atual        uid na sessão? usuário ativo? marca "sv" = hash da senha atual?
  │                         falhou -> limpa a sessão e NaoAutenticado -> /login
  │    exigir_<área>        perfil dentro da lista da área? senão 403
  │    validar_csrf         POST/PUT/DELETE: csrf_token do formulário = csrf da sessão? senão 400
  ├─ Escopo: CLIENTE só enxerga a própria administradora (pode_ver_cotacao -> 404)
  ├─ Serviço (services/, seguradoras/)
  ├─ auditoria.registrar(...) quando cria, altera, exclui, exibe ou baixa dado restrito
  ├─ email.enfileirar(...) na mesma transação, se a ação avisa alguém
  └─ render(template) ou RedirectResponse 303 (+ flash)
        └─ middleware acrescenta os cabeçalhos de segurança e no-store
```

`render()` (`templating.py`) injeta no contexto o usuário, o token CSRF, as mensagens flash, o número de
notificações não lidas e os alertas de apólice vencida sem renovação. Filtros Jinja2: `moeda`, `cpf`, `cnpj`, `telefone` e `dt` (UTC para
America/Sao_Paulo).

### 4.2 Cotação de ponta a ponta

```
GET /cotacoes/nova ──> formulário (nova.html; blocos "Dados exigidos pela Pottencial" e pela Too)
        │
POST /cotacoes/nova (exigir_operacao + CSRF)
        │  _validar(): CPF/CNPJ, telefone, e-mail, CEP, vigência 1..60, índice, múltiplo, desconto XOR agravo,
        │              valores em Decimal; CLIENTE: administradora e corretora do cadastro;
        │              seguradoras só-PJ (Junto) fora quando o pretendente é CPF;
        │              form_pottencial.ler / form_too.ler -> parametros_seguradoras
        v
  Cotacao gravada (status PROCESSANDO) + cópia dos corretores da administradora (cotacao_corretores)
  auditoria CRIAR
        │
  processar_cotacao(db, cotacao, seguradoras)            services/cotacao_service.py
        │  montar_pedido(cotacao) -> PedidoCotacao (imutável)
        │  carregar_credencial(): conexão ativa da corretora, ambiente ativo, PRODUCAO antes de HOMOLOGACAO
        │                         -> montar_conexao() descriptografa (Junto: renova o token antes)
        │  _comerciais(): SeguradoraComercial de cada seguradora
        │
        ├── ThreadPoolExecutor (uma thread por seguradora, limite de 100 s cada)
        │     _executar(seg, pedido_da_seguradora(pedido, comercial, seg), cred)
        │        get_adapter(seg)            mock ou real (SEGURADORAS_MODO / SEGURADORAS_REAIS)
        │        adapter_da_conexao(...)     mock -> real se real_com_credencial e a conexão tem id+segredo
        │        adapter.cotar(pedido, cred) -> RespostaCotacao
        │        exceção -> RespostaCotacao(ERRO, mensagem); log só com o tipo do erro
        v
  CotacaoResultado por seguradora (ACEITA / RECUSADA / EM_ANALISE / ERRO)
  _aplicar(): copia valores, coberturas (JSON), resposta_bruta; reconsultar=True agenda a consulta periódica
  _atualizar_status(): CONCLUIDA, PARCIAL (alguma com ERRO) ou ERRO (todas)
        │
GET /cotacoes/{id} ──> detalhe.html: um card por seguradora (_card_resultado.html), aceitas primeiro por prêmio
        │
POST /cotacoes/{id}/pdf (resultado_ids marcados, incluir_demais)
        │  gerar_pdf_cotacao() (ReportLab) -> Documento(tipo COTACAO_PDF, conteúdo no banco)
        │  auditoria GERAR_PDF
        v
GET /documentos/{id}/download
```

`pedido_da_seguradora(pedido, comercial, seguradora)` aplica, nesta ordem:

1. os ajustes próprios da seguradora (`ajustes_seguradora.aplicar`, seção 4.3);
2. a comissão da corretora naquela seguradora (`SeguradoraComercial.comissao_pct` → `PedidoCotacao.comissao_pct`);
3. o desconto padrão da seguradora, **só** se a cotação não pediu desconto nem agravo.

Campos próprios de uma seguradora (`Cotacao.parametros_seguradoras["POTTENCIAL"]` ou `["TOO"]`) chegam ao
adapter por `PedidoCotacao.parametros(seguradora)`, que devolve as mesmas chaves dos Extras da conexão (com
preferência sobre eles) e omite a chave `ajustes`.

`POST /cotacoes/{id}/reprocessar` apaga os resultados com `ERRO` e cota de novo só essas seguradoras (auditoria `REPROCESSAR`).

### 4.3 "Alterar e cotar" de uma seguradora

```
GET  /cotacoes/{id}/seguradoras/{codigo}/alterar   (ajustar.html)
POST /cotacoes/{id}/seguradoras/{codigo}/alterar   (exigir_operacao + CSRF + escopo)
        │  bloqueios: seguradora não consultada (404); cotação anonimizada ou com apólice (409);
        │             contratação solicitada para essa seguradora (409)
        │  ajustes_seguradora.ler(form, cotacao) -> só o que difere da cotação:
        │      multiplo_garantia, desconto_pct, agravo_pct, cob_danos_imovel, cob_multa_contratual,
        │      cob_pintura_interna, imovel_habitado
        │  Pottencial: também os campos pot_* (comissão só para PERFIS_FINANCEIRO; estipulante nunca do CLIENTE)
        │  grava em Cotacao.parametros_seguradoras[<SEG>]["ajustes"] (dicionário novo: JSON reatribuído)
        v
  recotar_seguradora(db, cotacao, resultado)
        │  mesma rota de _executar, uma seguradora só, limite de 100 s
        │  atualiza o MESMO CotacaoResultado (mesmo id), zera consultas e consultar_ate
        v
  auditoria ALTERAR e REPROCESSAR (só o código da seguradora, sem valores)
```

"Voltar às condições da cotação" apaga os ajustes e cota de novo. Numa seguradora real, cada nova cotação cria
outra cotação do lado da seguradora. O PDF ainda mostra as condições gerais da cotação, não os ajustes.

### 4.4 Consulta periódica e notificações

```
_consulta_periodica (a cada 5 min)
  └─ reconsultar_pendentes(db)
       para cada CotacaoResultado com proxima_consulta_em <= agora:
         cotação anonimizada?        -> encerra (proxima_consulta_em = consultar_ate = None)
         consultar_ate vencido?      -> encerra, mensagem "Prazo de espera esgotado...", notificação
         senão:
           cred  = carregar_credencial(...)
           resp  = _executar(seg, pedido_da_seguradora(...), cred, protocolo)
                     protocolo presente -> adapter.consultar(pedido, cred, protocolo)
                     (padrão de SeguradoraAdapter: cotar de novo; Pottencial e Too sobrescrevem)
           _aplicar(); consultas += 1
           mudou a situação ou acabou a espera -> notificar(db, cotacao, "Cotação COT-...: <seguradora> respondeu — ...")
         commit por resultado
```

| Parâmetro | Origem | Padrão |
| --- | --- | --- |
| Varredura | `MINUTOS_ENTRE_VARREDURAS` em `main.py` | 5 min |
| Intervalo por resultado | `CONSULTA_PERIODICA_MINUTOS` | 30 min |
| Prazo máximo de espera | `CONSULTA_PERIODICA_DIAS` | 7 dias |

Quem usa `reconsultar=True`: Pottencial (cotação `UnderAnalysis`, `Pending` ou `Creating` com `quoteId`), Too
(proposta em análise ou pendenciada) e Junto (tomador sem limite ou cadastro que não respondeu a tempo). Não há
webhook: é o portal que pergunta.

O sino (`notificacoes`) avisa quem criou a cotação; o texto leva só o número da cotação, a seguradora e a situação.
O topo consulta `GET /api/notificacoes/contagem` a cada minuto; `/notificacoes` lista e marca como lidas.

### 4.5 Contratação

```
GET  /cotacoes/{id}/contratar   escolhe uma seguradora que ACEITOU + pagamento + proprietário (locador)
POST /cotacoes/{id}/contratar
   │  _resultado_para_contratar(): anonimizada ou com apólice -> 409; resultado alheio ou não aceito -> 400
   │  pagamento "FORMA:parcelas" validado em seguradoras/pagamento.py (formas_da_seguradora;
   │      PADRAO = cartão, débito em conta e boleto, 1 a 12x; Porto: porto/pagamento.py);
   │      parcelas nunca passam dos meses de vigência
   │  proprietário: CPF/CNPJ com DV, nome, nascimento (só PF), e-mail, telefone, endereço; estado civil opcional
   v
Contratacao (uma por cotação, cotacao_id único) -> auditoria CRIAR/ALTERAR (só a seguradora)
   └─ _avisar_contratacao(): email.enfileirar(para=EMAIL_CONTRATACAO, sensivel=True) na mesma transação
```

Pode ser alterada (inclusive trocando de seguradora) até existir apólice. Ainda não é enviada à seguradora
(na Pottencial o próximo passo seria "atualizar cotação" com segurado e beneficiário). A consulta completa fica
em `GET /cotacoes/{id}/proposta`: com o cabeçalho `X-Requested-With: fetch` devolve só o miolo
(`cotacoes/_proposta.html`, janela do painel); aberto direto, a página completa (`cotacoes/janela.html`).

### 4.6 Apólice, parcelas e comissões

```
POST /cotacoes/{id}/apolice (exigir_interno: ADMIN e FEDCORP)
   │  resultado ACEITO desta cotação; simulado só com HOMOLOGACAO=true; prêmio presente
   v
comissoes.registrar_apolice()
   ├─ Apolice (seguradora + número únicos; premio_liquido; vigência; comissao_seguradora_pct copiado)
   ├─ Parcela x N (mensais; comissao_seguradora por parcela)
   └─ ComissaoPagar por parcela e beneficiário (administradora e cada corretor da cotação):
         valor = prêmio LÍQUIDO x % / nº de parcelas (sobra de centavos na última), status PREVISTA

PREVISTA ──(parcela baixada: /financeiro/parcelas/{id}/pagar)──────────────> LIBERADA ──(/financeiro/comissoes/{id}/pagar)──> PAGA
PREVISTA ──(quitação antecipada da seguradora: /financeiro/apolices/{id}/quitar)─> LIBERADA (todas)
```

- Renovação: `/financeiro/apolices/{id}/renovar` cria nova apólice com `renovacao_de_id`.
- Apólice vencida sem renovação nem declaração trava a tela de quem a enxerga até a declaração de não renovação
  (`/apolices/{id}/nao-renovacao`, mínimo de 15 caracteres, tabela `apolice_nao_renovacoes`). É trava de tela;
  as rotas não são bloqueadas.
- Comissão do gerente (relatório): (comissão recebida das seguradoras − comissões pagas) das administradoras dele
  × `gerentes_comerciais.comissao_pct`, em regime de caixa (`parcelas.comissao_recebida_em`, `comissoes_pagar.pago_em`).
- Repasse (administradora + corretores) acima da comissão da seguradora só gera **alerta** (`alertas_repasse`).
- A baixa de parcela é manual (`origem_pagamento = MANUAL`); `IMPORTACAO` e `API` estão previstos.

### 4.7 Fila de e-mails

```
rota ──> email.enfileirar(db, para, assunto, html, usuario_id, sensivel)   (mesma transação do dado)
                     │
               tabela email_fila
                     │
_worker_email (a cada EMAIL_WORKER_SEGUNDOS, padrão 10 s)
   └─ processar_fila(): até 20 mensagens pendentes com proxima_em <= agora e tentativas < 8
        provedor: BREVO_API_KEY (POST https://api.brevo.com/v3/smtp/email) > SMTP_HOST > simulação
        ok    -> enviado_em; sensivel=True apaga o corpo
        falha -> tentativas += 1; proxima_em = agora + 2^tentativas min; erro gravado
        após 8 falhas: parada; ADMIN reenvia em /administrativo/emails
```

Mensagens existentes: redefinição de senha (link de 1 h), boas-vindas (link para definir a senha, 48 h) e aviso
de contratação. O log traz só o número da mensagem. A fila guarda 90 dias (`retencao.DIAS_FILA_EMAIL`).

### 4.8 Retenção e anonimização (LGPD)

`aplicar_retencao(db)` roda na subida, a cada 24 h e pelo botão em `/auditoria` (`POST /auditoria/retencao`):

| Alvo | Regra |
| --- | --- |
| Cotações com mais de `RETENCAO_COTACOES_DIAS` (1825) | `anonimizar_cotacao()` |
| `auditoria`, `consultas_externas`, `notificacoes` | apagadas após `RETENCAO_LOGS_DIAS` (1825) |
| `email_fila` | apagada após 90 dias |
| `reset_senha` e `limites` | apagados 1 dia após vencer |

`anonimizar_cotacao()` substitui nome, documento, telefone, e-mail, CEP e endereço; apaga observações, a
contratação, os dados da Too em `parametros_seguradoras`, `resposta_bruta` e protocolos dos resultados, todos os
documentos e a descrição dos sinistros das apólices; encerra a consulta periódica; grava `anonimizada_em` e
registra `ANONIMIZAR`. Ficam cidade, UF, valores, datas e situações. O pedido do titular é atendido por
`POST /cotacoes/{id}/anonimizar` (só `ADMIN`).

### 4.9 Consultas BigData

```
app.js (botão/blur no CPF, CNPJ ou CEP)
  └─ POST /api/consultas/documento | /api/consultas/cep  (CSRF no corpo; documento no corpo, nunca na URL)
       exigir_operacao; administradora da cotação com consulta_automatica=True (CLIENTE: a dele)
       limite de 60 consultas por usuário por hora
       services/bigdata.py -> POST https://plataforma.bigdatacorp.com.br/{pessoas|empresas|enderecos}
       grava ConsultaExterna (documento MASCARADO, tipo, resultado)
       resposta JSON para o navegador preencher o formulário
```

O endereço pelo CEP vem primeiro do **ViaCEP**, chamado direto pelo navegador (`https://viacep.com.br/ws/<cep>/json/`
em `app.js`); a BigData é reserva e só devolve cidade e UF.

### 4.10 Entrada sem login no Sistema de Sinistros (SSO)

```
GET /sinistros/entrar?destino=#/sinistros  (exigir_operacao)
  └─ sinistros_sso.gerar_link(adm, usuario, destino)
       destino fora da lista -> "#/"
       POST {SINISTROS_BASE_URL}/api/integracao/sso/token   (servidor a servidor, 5 s)
            cabeçalho X-API-Key = chave da administradora (descriptografada na hora)
            corpo {email, nome, destino}
       201 {url} do mesmo endereço configurado -> 302 para a url (vale 60 s, uso único, nunca guardada)
       404 -> sem acesso; 400/401/403 -> não autorizada; outro/sem resposta -> indisponível
  └─ auditoria SSO_SINISTROS (sem o link)
```

Destinos aceitos: `#/`, `#/sinistros`, `#/sinistros/novo`, `#/sinistros/{id}`, `#/relatorios`. Usuários internos
não pertencem a uma administradora e veem o link do login tradicional.

## 5. Modelo de dados

### 5.1 Convenções do modelo

| Regra | Como está no código |
| --- | --- |
| Dinheiro | `Money = Numeric(12, 2)`, sempre `Decimal`; nunca `float` (só na serialização para APIs) |
| Percentual | `Pct = Numeric(5, 2)`, lido com `validators.parse_pct` (0 a 100) |
| Enums | `_enum(E)`: grava o **valor** (ex.: `IGP-M`), `native_enum=False`, `length=20` |
| Datas/horas | `DateTime(timezone=True)`, gravadas em UTC (`models.agora()`); exibidas com o filtro Jinja2 `dt` |
| Documentos | CPF, CNPJ, CEP e telefone só com dígitos; formatação só na exibição |
| Binários | `LargeBinary` (PDFs, anexos, logo); `administradoras.logo` é `deferred` |
| JSON | `cotacoes.parametros_seguradoras`, `cotacao_resultados.coberturas` e `.resposta_bruta`; para gravar mudança, reatribuir um dicionário novo |
| Criptografia | Colunas `*_enc` guardam texto Fernet (seção 8.3) |
| Integridade | Toda tabela tem PK e ao menos uma FK (de saída ou de entrada); toda FK tem índice (próprio ou 1ª coluna de restrição única) |

### 5.2 Visão geral das relações

```
                                   seguradoras (codigo)
        ┌───────────────┬──────────────┬─────┴──────────┬─────────────────┐
 seguradora_ambientes  credenciais_seguradora   seguradoras_comercial  cotacao_resultados  apolices
                              │ (corretora_id)                              │                 │
                          corretoras <── administradoras.corretora_padrao_id │                 │
                              ^                │   │                         │                 │
                              │                │   └── gerente_id ──> gerentes_comerciais     │
      cotacoes.corretora_id ──┘                │                                               │
                                               v                                               │
 usuarios ──administradora_id──> administradoras <── administradora_corretores ──> corretores   │
    ^                                  ^                                               ^         │
    │                                  │                                               │         │
    ├── cotacoes ──────────────────────┘ (administradora_id)                           │         │
    │     ├── cotacao_resultados (1 por seguradora) <── contratacoes.resultado_id      │         │
    │     ├── contratacoes (1 por cotação)                                             │         │
    │     ├── cotacao_corretores ──────────────────────────────────────────────────────┤         │
    │     ├── documentos                                                               │         │
    │     ├── notificacoes                                                             │         │
    │     └── apolices <───────────────────────────────────────────────────────────────┼─────────┘
    │           ├── apolices (renovacao_de_id)                                         │
    │           ├── apolice_nao_renovacoes (1 por apólice)                             │
    │           ├── sinistros                                                          │
    │           └── parcelas ── comissoes_pagar ──> corretores | administradoras ──────┘
    │
    ├── auditoria (SET NULL)      ├── consultas_externas      ├── email_fila (SET NULL)
    └── reset_senha (CASCADE)

 limites  (sem FK, justificada)
```

### 5.3 Tabelas

São 26 tabelas, todas criadas a partir de `app/models.py`.

#### Cadastros-base e conexões

| Tabela (classe) | Finalidade | Colunas principais | PK / FKs e restrições |
| --- | --- | --- | --- |
| `seguradoras` (`SeguradoraRegistro`) | Espelho do enum `Seguradora`, para integridade referencial | `codigo` String(20), `nome`, `criado_em` | PK `codigo`. Preenchida na subida (`garantir_seguradoras`). Referenciada por `seguradora_ambientes`, `credenciais_seguradora`, `seguradoras_comercial`, `cotacao_resultados`, `apolices` |
| `corretoras` (`Corretora`) | Corretora titular das conexões com as seguradoras | `razao_social`, `nome_fantasia`, `cnpj` (14, único), `codigo_susep`, `email`, `telefone`, `ativa` | PK `id`. Sem FK de saída; referenciada por `administradoras`, `cotacoes`, `credenciais_seguradora` |
| `seguradora_ambientes` (`SeguradoraAmbiente`) | Parâmetros de conexão por seguradora × ambiente, para todas as corretoras | `seguradora`, `ambiente` (HOMOLOGACAO/PRODUCAO), `base_url`, `token_path`, `timeout_segundos` (30), `token_skew_segundos` (300), `observacoes`, `ativo` | PK `id`; FK `seguradora` → `seguradoras.codigo`; único (`seguradora`, `ambiente`) |
| `credenciais_seguradora` (`CredencialSeguradora`) | Conexão de uma corretora com uma seguradora num ambiente | `seguradora` (índice), `ambiente`, `base_url` (opcional, prevalece), `client_id`, **`client_secret_enc`**, `codigo_corretor`, **`extras_enc`** (JSON), `ativa` | PK `id`; FK `corretora_id` → `corretoras`, `seguradora` → `seguradoras`; único (`corretora_id`, `seguradora`, `ambiente`). `client_id` não é FK (identificador na API da seguradora) |
| `administradoras` (`Administradora`) | Imobiliárias clientes | razão social, fantasia, `cnpj` (único), `creci`, contato, endereço, `consulta_automatica` (BigData, padrão falso), `comissao_pct` (Pct), `logo` (LargeBinary, deferred) + `logo_mime`, **`sinistros_chave_enc`**, `ativa` | PK `id`; FK `corretora_padrao_id` → `corretoras`, `gerente_id` → `gerentes_comerciais` (ambas indexadas) |
| `usuarios` (`Usuario`) | Login e perfil | `nome`, `email` (único, índice), `senha_hash` (bcrypt), `perfil`, `ativo`, `ultimo_login`, `tentativas_login`, `bloqueado_ate` | PK `id`; FK `administradora_id` → `administradoras` (obrigatória para `CLIENTE`) |

#### Cotação

| Tabela (classe) | Finalidade | Colunas principais | PK / FKs e restrições |
| --- | --- | --- | --- |
| `cotacoes` (`Cotacao`) | Pedido de cotação | `status`; pretendente (`nome`, `cpf` String(14) com CPF ou CNPJ, índice, `telefone`, `email`); imóvel (`finalidade`, `cep`, endereço, `cidade`, `uf`); contrato (`vigencia_meses`, `inicio_vigencia`, `indice_reajuste`); valores Money (`valor_aluguel`, `valor_condominio`, `valor_iptu`, `valor_agua`, `valor_energia`, `valor_gas`); coberturas (`cob_danos_imovel`, `cob_multa_contratual`, `cob_pintura_interna`); `multiplo_garantia` (30), `imovel_habitado`, `desconto_pct`, `agravo_pct`; `parametros_seguradoras` (JSON); `observacoes`; `anonimizada_em` | PK `id`; FKs `administradora_id`, `corretora_id`, `usuario_id` (indexadas). Código de exibição `COT-AAAA-NNNNNN` (propriedade `codigo`) |
| `cotacao_resultados` (`CotacaoResultado`) | Resposta de uma seguradora | `seguradora`, `status`, `protocolo`, `premio_mensal`, `premio_total`, `parcelas_max`, `lmi_total`, `coberturas` (JSON `[{nome, lmi, incluida}]`), `validade_dias`, `mensagem`, `simulado`, `resposta_bruta` (JSON), `proxima_consulta_em` (índice), `consultar_ate`, `consultas` | PK `id`; FKs `cotacao_id` → `cotacoes`, `seguradora` → `seguradoras`; índice único `uq_cotacao_resultados_cotacao_seguradora` (`cotacao_id`, `seguradora`) |
| `contratacoes` (`Contratacao`) | Pedido de contratação: seguradora escolhida, pagamento e proprietário | `forma_pagamento`, `parcelas`, `desconto_pagamento_pct`; `proprietario_nome`, `proprietario_documento`, `proprietario_nascimento`, `proprietario_estado_civil`, `proprietario_email`, `proprietario_telefone`; endereço completo | PK `id`; FK `cotacao_id` (único), `resultado_id` → `cotacao_resultados`, `usuario_id` → `usuarios`. Dados pessoais: apagada na anonimização |
| `cotacao_corretores` (`CotacaoCorretor`) | Corretores que recebem comissão na cotação (cópia ajustável dos da administradora) | `comissao_pct` | PK `id`; FKs `cotacao_id`, `corretor_id`; único (`cotacao_id`, `corretor_id`) |
| `documentos` (`Documento`) | PDFs gerados e anexos | `tipo` (COTACAO_PDF, PROPOSTA, APOLICE, OUTRO), `nome_arquivo`, `mime`, `conteudo` (LargeBinary), `descricao` | PK `id`; FKs `cotacao_id`, `usuario_id` |
| `notificacoes` (`Notificacao`) | Avisos do sino | `mensagem` (sem dado pessoal), `criado_em`, `lida_em` | PK `id`; FKs `usuario_id`, `cotacao_id` |

#### Comercial e financeiro

| Tabela (classe) | Finalidade | Colunas principais | PK / FKs e restrições |
| --- | --- | --- | --- |
| `gerentes_comerciais` (`GerenteComercial`) | Gerente responsável por administradoras | `nome`, `email`, `telefone`, `comissao_pct`, `ativo` | PK `id`; referenciada por `administradoras` |
| `corretores` (`Corretor`) | Quem recebe comissão (≠ `Corretora`) | `nome`, `documento` (CPF/CNPJ, único), `codigo_susep`, contato, `comissao_pct` (sugerido), `ativo` | PK `id`; referenciada por `administradora_corretores`, `cotacao_corretores`, `comissoes_pagar` |
| `administradora_corretores` (`AdministradoraCorretor`) | Vínculo administradora × corretor com o % | `comissao_pct` | PK `id`; FKs `administradora_id`, `corretor_id`; único (`administradora_id`, `corretor_id`) |
| `seguradoras_comercial` (`SeguradoraComercial`) | % de comissão que a corretora recebe e % de desconto padrão por seguradora | `comissao_pct`, `desconto_pct` | PK `id`; FK `seguradora` (única) |
| `apolices` (`Apolice`) | Apólice emitida (registrada à mão) | `numero`, `premio_total`, `premio_liquido` (base de todas as comissões), `parcelas_qtd`, `inicio_vigencia`/`fim_vigencia` (índices), `comissao_seguradora_pct`, `comissao_quitada_em` | PK `id`; FKs `cotacao_id`, `seguradora`, `renovacao_de_id` → `apolices` (autorreferência), `usuario_id`; único (`seguradora`, `numero`) |
| `apolice_nao_renovacoes` (`ApoliceNaoRenovacao`) | Declaração de não renovação | `usuario_email` (cópia), `frase`, `criado_em` | PK `id`; FKs `apolice_id` (único), `usuario_id` |
| `parcelas` (`Parcela`) | Parcelas do prêmio | `numero`, `vencimento`, `valor`, `paga_em`, `origem_pagamento` (MANUAL/IMPORTACAO/API), `comissao_seguradora`, `comissao_recebida_em` (índice) | PK `id`; FK `apolice_id` |
| `comissoes_pagar` (`ComissaoPagar`) | Contas a pagar de comissão | `tipo_beneficiario` (ADMINISTRADORA/CORRETOR), `beneficiario_nome` (cópia), `percentual`, `valor`, `status` (PREVISTA/LIBERADA/PAGA, índice), `pago_em` (índice) | PK `id`; FKs `parcela_id`, `administradora_id`, `corretor_id`; CHECK `ck_comissoes_pagar_beneficiario` (exatamente um beneficiário, coerente com o tipo) |
| `sinistros` (`Sinistro`) | Sinistro avisado numa apólice | `tipo` (ALUGUEL, DANOS, MULTA, PINTURA, OUTRO), `data_ocorrencia`, `valor_reclamado`, `descricao` (anonimizada junto com a cotação), `situacao` (índice), `numero_seguradora` | PK `id`; FKs `apolice_id`, `usuario_id` |

#### Segurança, LGPD e e-mail

| Tabela (classe) | Finalidade | Colunas principais | PK / FKs e restrições |
| --- | --- | --- | --- |
| `auditoria` (`Auditoria`) | Trilha de auditoria | `criado_em` (índice), `usuario_email` (cópia), `acao` (índice), `entidade`, `entidade_id`, `detalhe` (até 300), `ip` | PK `id`; FK `usuario_id` → `usuarios` **ON DELETE SET NULL**. `entidade_id` sem FK (polimórfica) |
| `consultas_externas` (`ConsultaExterna`) | Registro das consultas BigData | `tipo` (PESSOA/EMPRESA/CEP), `referencia` (documento mascarado ou CEP), `resultado` (OK/NAO_ENCONTRADO/ERRO), `criado_em` (índice) | PK `id`; FKs `usuario_id`, `administradora_id` |
| `email_fila` (`EmailFila`) | Fila de saída de e-mails | `para`, `assunto`, `html`, `sensivel`, `tentativas`, `enviado_em`, `erro`, `proxima_em` (índice) | PK `id`; FK `usuario_id` **ON DELETE SET NULL** |
| `reset_senha` (`ResetSenha`) | Links de acesso por e-mail | `tipo` (RESET/BOAS_VINDAS), `expira_em`, `usado` | PK `token_hash` (SHA-256 do token); FK `usuario_id` **ON DELETE CASCADE** |
| `limites` (`Limite`) | Contador do limitador de requisições | `contagem`, `janela_fim` | PK `chave` (texto livre: IP ou e-mail digitado). **Sem FK, justificada** |

### 5.4 Colunas criptografadas

| Coluna | Conteúdo | Quem grava |
| --- | --- | --- |
| `credenciais_seguradora.client_secret_enc` | Segredo/senha da API da seguradora | Cadastros > Corretoras > conexão (ADMIN) |
| `credenciais_seguradora.extras_enc` | JSON de parâmetros da API; na Junto também os tokens MCP (`mcp`, `mcp_pendente`) | Tela da conexão e `services/junto_conector.py` |
| `administradoras.sinistros_chave_enc` | Chave de integração com o Sistema de Sinistros | Tela da administradora (ADMIN) |

Funções: `security.criptografar`, `descriptografar`, `criptografar_json`, `descriptografar_json`. Segredos nunca
voltam para a tela (aparece "salvo") nem vão para o log.

### 5.5 Regra "nenhuma tabela solta" e exceções

`tests/test_modelo_dados.py` falha se uma tabela não tiver FK de saída nem de entrada, se uma coluna terminada em
`_id` não for FK, se uma FK ficar sem índice, se o banco criado tiver chaves diferentes do modelo, e confere as
duas restrições (índice único de resultados e CHECK de comissões) e o número de consultas do relatório de
gerentes. Exceções registradas no próprio teste:

| Tipo | Item | Justificativa |
| --- | --- | --- |
| Tabela solta | `limites` | A chave é texto livre (IP ou e-mail digitado na tela de senha), que pode nem ser de usuário cadastrado; ligar ao usuário revelaria quem tem cadastro |
| Coluna `_id` sem FK | `auditoria.entidade_id` | Referência polimórfica conforme `entidade`; a auditoria também registra itens já excluídos |
| Coluna `_id` sem FK | `credenciais_seguradora.client_id` | Não é referência: é o login da corretora na API da seguradora |

Exceção nova exige justificativa no teste, em `docs/DOCUMENTACAO_TECNICA.md` (seção 4.1) e em
`docs/MANUAL_DO_SISTEMA.md`.

### 5.6 Evolução do esquema (sem Alembic, por enquanto)

| Situação | O que fazer |
| --- | --- |
| Tabela nova | Nada: `create_all` cria na subida |
| Coluna nova em tabela existente | Acrescentar `(tabela, coluna, tipo SQL)` na lista `novas` de `ajustar_banco_existente()` (`app/main.py`), com tipos que valham em SQLite e Postgres (`falso`, `data_hora`, `BYTEA`/`BLOB`) |
| Índice novo | Automático: `ajustar_banco_existente()` cria os índices do modelo que faltam |
| FK ou CHECK nova em tabela SQLite existente | `python -m scripts.reconstruir_banco_sqlite` (cópia de segurança `fianca.db.bak-AAAAMMDD-HHMMSS`, transação única, aborta se houver órfãos) |
| Mudança de tipo em Postgres | SQL explícito em `ajustar_banco_existente()` (exemplo: `cotacoes.cpf` para VARCHAR(14)) |

Antes de dados reais em produção, substituir isso por migrações Alembic (backlog).

## 6. APIs externas

### 6.1 Seleção entre simulador e integração real

```
get_adapter(seguradora)                                     seguradoras/registry.py
   SEGURADORAS_MODO == "real"  ou  seguradora em SEGURADORAS_REAIS  -> ADAPTERS_REAIS[seguradora]()
   senão                                                            -> MockAdapter(seguradora)

adapter_da_conexao(adapter, seguradora, cred)
   adapter é MockAdapter  e  classe real tem real_com_credencial = True
   e a conexão da corretora tem client_id e client_secret            -> classe real
   (hoje só a Too; conexão em ambiente desativado não é carregada)
```

| Variável / atributo | Efeito |
| --- | --- |
| `SEGURADORAS_MODO=mock` (padrão) | Todas simuladas, salvo as abaixo |
| `SEGURADORAS_MODO=real` | Todas reais; adapter pendente responde `ERRO` com mensagem clara |
| `SEGURADORAS_REAIS=POTTENCIAL` | Pottencial real mesmo em modo mock (é o valor do `render.yaml`) |
| `real_com_credencial = True` | A Too fica real para a corretora que tiver client_id e client_secret na conexão |

O simulador (`mock.py`) é determinístico: o resultado depende de SHA-256(documento + seguradora). Documento
terminado em `00` é recusado por todas; parte dos casos volta `EM_ANALISE` com protocolo `SIM-...`; valores e
coberturas são fictícios e marcados `simulado=True`.

### 6.2 Contrato interno (`seguradoras/base.py`)

| Classe | Papel |
| --- | --- |
| `CredencialConexao` | Conexão descriptografada, só em memória: `ambiente`, `base_url`, `client_id`, `client_secret`, `codigo_corretor`, `extras`, `token_path`, `timeout_segundos`, `token_skew_segundos` |
| `PedidoCotacao` | Pedido imutável: pretendente, imóvel, contrato, valores, coberturas, CNPJs da corretora e da administradora, `multiplo_garantia`, `imovel_habitado`, `desconto_pct`, `agravo_pct`, `comissao_pct`, `parametros_seguradoras`; `encargos_mensais`, `parametros(seg)` |
| `RespostaCotacao` | `status`, prêmios, `parcelas_max`, `lmi_total`, `coberturas` (`Cobertura`), `protocolo`, `validade_dias`, `mensagem`, `simulado`, `resposta_bruta`, `reconsultar` |
| `SeguradoraAdapter` | `cotar(pedido, cred)` obrigatório; `consultar(pedido, cred, protocolo)` (padrão: cotar de novo); `real_com_credencial` |
| `AdapterPendente` | Levanta `NotImplementedError` com mensagem clara (vira `ERRO`) |

Recusa de negócio vira `RECUSADA`, nunca exceção. Falha técnica pode levantar exceção: o serviço converte em `ERRO`.

### 6.3 Pottencial (`app/seguradoras/pottencial/`)

| Item | Valor |
| --- | --- |
| Situação | Cotação e consulta funcionando na homologação (08/12/2026) |
| Homologação | `https://api-hml.pottencial.com.br` (ambiente padrão, timeout 90 s) |
| Produção | `https://api.pottencial.com.br` (ambiente criado **desativado**) |
| Autenticação | `POST /oauth/v3/access-token`, `Authorization: Basic base64(client_id:client_secret)`, resposta 201 com `access_token` e `expires_in` (padrão 3600 s se ausente) |
| Chamadas seguintes | Cabeçalhos `client_id` e `access_token` |
| Endpoints usados | `POST /insurance/v1/fianca-locaticia/quotes` (cria cotação), `GET /insurance/v1/fianca-locaticia/quotes/{quote_id}` (consulta periódica), `GET /riskobject/v1/products/fianca-locaticia/plans` ("Testar") |
| Arquivos | `cliente.py` (token em cache por base + client_id, 401 renova e repete uma vez, GET repetido em 429/502/503/504, POST/PUT nunca), `adapter.py` (`montar_payload`, `interpretar`), `formulario.py` (campos `pot_*` da tela), `referencia/openapi-fianca-locaticia.json` |
| Tempo | Criação leva 40 a 52 s; `TIMEOUT_MINIMO = 90` s no adapter; `TIMEOUT_POR_SEGURADORA = 100` s no serviço |

Mapeamento principal (`montar_payload`): pretendente como `participants` com `role = PolicyHolder`; endereço do
imóvel em `riskLocation.address` (e como endereço do tomador); finalidade em `occupation`; vigência em
`policyPeriodStart/End` e `startLeaseContract/endLeaseContract`; cada verba (`basica`, `condominio`, `iptu`, `agua`,
`luz`, `gas`) com importância = valor mensal × `multiple`; opcionais `danos` (6×), `multa-rescisao` (3×), `pintura`
(3×) sobre o aluguel; `inhabited`; `discountPercentage` **ou** `commercialLoadingFee` em pontos percentuais;
`commissionedAgents` `Broker` com comissão em **fração** (obrigatória; o adapter recusa antes de chamar se faltar) e,
se configurado, `PolicyOwner` (estipulante); `externalControlNumber` = número da cotação; plano sempre
`Traditional`.

Extras da conexão (todos opcionais; os campos da tela têm preferência): `forma_pagamento` (`Boleto`, `Invoice`,
`AutomaticDebit`), `parcelas`, `multiplo_danos`, `multiplo_multa`, `multiplo_pintura`, `cobertura_nacional`,
`estipulante_cnpj` (CNPJ fixo ou `ADMINISTRADORA`), `comissao_por_multiplo` (tabela múltiplo → %) e `access_token`
(se a seguradora entregar token fixo). Ordem da comissão: tela → `comissao_por_multiplo` → cadastro comercial.

| Situação Pottencial | Portal |
| --- | --- |
| `Approved`, `ApprovedBiometry`, `Performed`, `PendingBiometry` | ACEITA (`PendingBiometry` com aviso de biometria pendente) |
| `Refused`, `Denied`, `RefusedBiometry`, `Expired` | RECUSADA |
| HTTP 422 na criação | RECUSADA (análise cadastral, sem motivo) |
| `UnderAnalysis`, `Pending`, `Creating` | EM_ANALISE com `reconsultar` (protocolo = `quoteId`) |

Prêmio total = `grossPremium` (com IOF); mensal = total ÷ meses de vigência. Valores numéricos ou texto são lidos em
`Decimal`.

### 6.4 Too Seguros (`app/seguradoras/too/`)

| Item | Valor |
| --- | --- |
| Situação | Fiança Locatícia V2 programada; aguarda credenciais de homologação para teste real |
| Homologação (UAT) | `https://openapi-uat.tooseguros.com.br` (ambiente padrão; seg. a sex., 8h30 às 20h) |
| Produção | `https://open-api.tooseguros.com.br` (ambiente criado **desativado**) |
| Autenticação | `POST {base}/authentication`, `Authorization: Basic base64(client_id:client_secret)`, corpo `grant_type=client_credentials` |
| Validade do token | A resposta traz `expiresIn` e `expires_in` divergentes: usa-se o **menor**, renovando `token_skew_segundos` antes (padrão 300) |
| Cabeçalhos de negócio | `Authorization: Bearer`, `clientid`, `clientsecret`, `X-Correlation-Id` e, com Assessor Digital, `X-Tenant` (Extras `x_tenant`) |
| Client | `cliente/` (`auth.py` TokenProvider thread-safe; `client.py` com `Retry` em 429/502/503/504 só para GET/PUT/DELETE; 401 renova e repete uma vez; POST nunca repetido) |
| Simulada × real | `real_com_credencial = True`: real assim que a conexão tem client_id e client_secret |

Endpoints em `too/api.py` (um método por passo do guia V2):

| Passo | Método e caminho | Usado na cotação |
| --- | --- | --- |
| 1 Ficha | `POST /fianca/proposta/ficha` | Sim |
| 2 Anexar documento | `POST /fianca/proposta/{proposta}/proponentes/{cpf}/documentos` | Não (pronto) |
| 3 Análise | `POST /fianca/credito/{cpf}/{proposta}/analisar` | Sim |
| 3.1 Dados básicos | `PUT /fianca/proposta/ficha/{ficha}/dados-basicos` | Não |
| 3.2 Reanálise | `GET /fianca/credito/motivos-reanalise` (também no "Testar"), `POST .../solicitar-reanalise` | Só o GET no teste |
| 4 Situação | `GET /fianca/proposta/v3/...` ou sem `/v3` (Extras `rota_status`) | Sim (cotar e consultar) |
| 4.1 Parecer | `GET /fianca/credito/{cpf}/{proposta}/parecer` | Não |
| 5 Cotação | `POST /fianca/proposta/cotacao` | Sim |
| 6 Formas de pagamento | `GET /fianca/proposta/formaspagamento/{cotacao}` | Sim |
| 6.1 PDF da cotação | `POST` ou `GET /fianca/proposta/cotacao/{cotacao}/pdf` (Extras `pdf_cotacao`) | Não |
| 7 a 9 Contratação | `PUT /fianca/proposta/ficha/{proposta}`, `GET /fianca/proposta/{cpf}/{proposta}/pdf`, `POST /fianca/proposta/{proposta}/transmitir` | Não |
| 10 a 15 Apólice | `GET /fianca/apolice/{n}`, `/pdf`, `/endosso`, `/parcelas`, `/boletos`, `/boleto/{parcela}` | Não |
| 16 Pendência | `POST /fianca/credito/{cpf}/{proposta}/resolver-pendencia` | Não |

Fluxo em `cotar`: valida as regras (só PF; garantia 12/15/18/24/30 como `periodoIndenitario`; contrato de 4 a 60
meses; aluguel ≥ R$ 200; aluguel + encargos ≤ R$ 24.999; encargo informado ≥ R$ 15; índice em `INDICES` — IPC,
INCC e IPC-FGV não existem na Too) e devolve `RECUSADA` com o motivo; comissão do cadastro comercial fora de 10% a
40% é erro de configuração. Depois: ficha → análise → situação (espera até 20 s, Extras `espera_analise_segundos`).
Situação 16 (pré-aprovada) ou 8 (aprovada): cota e lê formas de pagamento (`ACEITA`). Situações 1, 2, 5 (em
andamento) ou 7 (pendenciada): `EM_ANALISE` com `reconsultar`; `consultar` só lê a situação, sem nova ficha.
Situações 6, 15, 11, 12, 14: `RECUSADA` com o motivo. O número da proposta fica em `protocolo`.

Extras para as divergências da documentação da Too: `rota_status` (`v3`/`sem_v3`), `pdf_cotacao` (`post`/`get`),
`comissao_formato` (`fracao`/`percentual`), `data_formato` (`iso`/`barra`), `encargos_zerados` (`enviar`/`omitir`),
`espera_analise_segundos`, `x_tenant`. Dados do pretendente que a ficha exige (nascimento, renda, vínculo,
profissão) vêm do bloco "Dados exigidos pela Too" (`too/formulario.py`, `parametros_seguradoras["TOO"]`), apagados
na anonimização. A leitura da resposta da cotação segue a V1 (`referencia/api/openapi-v1.yaml`), procurando os
campos em qualquer nível, até a primeira resposta real confirmar o formato V2.

### 6.5 Junto Seguros — conector MCP (`app/seguradoras/junto/`)

| Item | Valor |
| --- | --- |
| Situação | Conexão pronta; cotação bloqueada (sem operação para Fiança Locatícia no grupo Financeiro) |
| Conector | `https://ms-gateway.juntoseguros.com/mcp-api-guarantee/mcp` (gravado como PRODUÇÃO por suposição) |
| Protocolo | MCP sobre HTTP: JSON-RPC 2.0, resposta em JSON ou SSE; versão `2025-06-18` |
| Autorização | Descoberta (`.well-known/oauth-protected-resource` e `oauth-authorization-server`), registro dinâmico (`/register`, expira), `authorization_code` com PKCE S256 (`/authorize`), token `client_secret_post` (`/token`), `refresh_token`, revogação (`/revoke`). **Não aceita client_credentials** |
| Cabeçalhos | `Authorization: Bearer`, `Mcp-Session-Id` (devolvido no `initialize`), `MCP-Protocol-Version` |
| Arquivos | `mcp.py` (OAuth + `JuntoMcpClient`: `initialize`, `notifications/initialized`, `tools/list`, `tools/call`), `adapter.py`, `services/junto_conector.py` |
| Restrição | Só pessoa jurídica (`SEGURADORAS_SOMENTE_PJ`): com CPF a Junto nem é consultada |

Login no portal (só ADMIN): `POST /cadastros/credenciais/{id}/junto/conectar` → descoberta, registro e PKCE →
redireciona para a Junto → `GET /cadastros/junto/callback?code&state` → troca o código e grava os tokens em
`extras_enc["mcp"]` (login pendente em `mcp_pendente`, 15 min). O token é renovado 2 min antes de vencer, em
`montar_conexao`, antes das threads. O endereço do portal precisa ser o mesmo na ida e na volta.

Fluxo do adapter: `guarantee_v2_policyholders_get` (tomador) → `guarantee_v2_policyholders_create` se preciso
(Extras `cadastrar_tomador`) → `guarantee_v2_policyholders_rates` (sem limite: `EM_ANALISE` com `reconsultar`) →
`guarantee_v2_traditional_create` (modalidade 123, submodalidade 46). Hoje a última responde "Domínio não
permitido para esta modalidade". Extras: `meses_importancia_segurada`, `cadastrar_tomador`, `modality_id`,
`sub_modality_id`. Telas de apoio: "Ferramentas" e "Modalidades" na conexão.

As variáveis `JUNTO_CLIENT_ID`, `JUNTO_CLIENT_SECRET_PRODUCAO` e `JUNTO_CLIENT_SECRET_HOMOLOGACAO` existem no
`.env.example`, mas **nenhum código as lê**.

### 6.6 Porto Seguro, Tokio Marine e Allianz

| Seguradora | Código | Situação |
| --- | --- | --- |
| Porto Seguro | `porto/adapter.py` (`AdapterPendente`); `porto/pagamento.py` com a tabela de pagamento própria (cartão Porto até 60x, descontos em faixas curtas, fatura mensal) | Sem API de fiança; o Multicálculo usa robô de navegador |
| Tokio Marine | `tokio/adapter.py` (`AdapterPendente`) | Falta caminho e layout do serviço de fiança (o de Condomínio é REST/JSON com códigos no corpo) |
| Allianz | `allianz/adapter.py` (`AdapterPendente`) | Falta caminho e layout de fiança (Condomínio usa OAuth `grant_type=cert` e cabeçalhos `mediador`, `parceiro`, `usuario`) |

Referências do Multicálculo (produto Condomínio) estão na seção 6.3 da documentação técnica.

### 6.7 Demais serviços externos

| Serviço | Onde | Endereço / chamada | Autenticação | Observações |
| --- | --- | --- | --- | --- |
| BigDataCorp | `services/bigdata.py` | `POST https://plataforma.bigdatacorp.com.br/pessoas` (`basic_data`, `doc{CPF}`), `/empresas` (`basic_data`, `doc{CNPJ}`), `/enderecos` (`counties_map`, `zipcode{CEP}`) | Cabeçalhos `AccessToken` e `TokenId` (`BIGDATA_*`) | Timeout 20 s; consulta paga; só com `consulta_automatica` |
| ViaCEP | `static/app.js` (navegador) | `GET https://viacep.com.br/ws/<cep>/json/` | Nenhuma | Fonte principal do endereço |
| Brevo | `services/email.py` | `POST https://api.brevo.com/v3/smtp/email` | `BREVO_API_KEY` | Prioridade sobre o SMTP; funciona no Render free |
| SMTP | `services/email.py` | `SMTP_HOST`:`SMTP_PORT` | `SMTP_USER`/`SMTP_PASSWORD` | STARTTLS (587) ou SSL (465 ou `SMTP_SECURE=true`); bloqueado no Render free |
| Sistema de Sinistros | `services/sinistros_sso.py` | `POST {SINISTROS_BASE_URL}/api/integracao/sso/token` | `X-API-Key` por administradora | Timeout 5 s; https (http só em localhost) |

## 7. Rotas internas do portal

Legenda das dependências (`app/security.py`): `admin` = só ADMIN; `interno` = ADMIN e FEDCORP; `operacao` = ADMIN,
FEDCORP e CLIENTE; `financeiro` = ADMIN e FINANCEIRO; `relatorios` = ADMIN, FEDCORP e FINANCEIRO;
`gestao_usuarios` = ADMIN e CLIENTE; `logado` = `usuario_atual` (qualquer perfil); `público` = sem login. Todo POST
leva `validar_csrf`, inclusive as rotas `/api/consultas/*`.

### 7.1 Acesso (`routers/auth.py`)

| Método | Caminho | Acesso | Função |
| --- | --- | --- | --- |
| GET | `/login` | público | Tela de login |
| POST | `/login` | público | Autentica; 3 erros seguidos bloqueiam por 10 min |
| POST | `/logout` | público (limpa a sessão) | Sai |
| POST | `/encerrar` | público | Botão "Sair" da tela de login, só com `HOMOLOGACAO=true` |
| GET/POST | `/senha/esqueci` | público | Pede o link (5 pedidos por IP em 15 min; 3 por e-mail por hora e 1 a cada 2 min) |
| GET/POST | `/senha/redefinir` | público | Troca a senha com o token (10 trocas por IP em 15 min) |
| GET | `/healthz` | público | Health check (`main.py`) |

### 7.2 Painel, notificações e auditoria

| Método | Caminho | Acesso | Função |
| --- | --- | --- | --- |
| GET | `/` | logado | Painel das 500 cotações mais recentes; FINANCEIRO é redirecionado para `/financeiro/contas-a-pagar` |
| GET | `/api/notificacoes/contagem` | logado | JSON com avisos não lidos |
| GET | `/notificacoes` | logado | Lista e marca como lidos |
| GET | `/auditoria` | admin | Trilha de auditoria com filtros |
| POST | `/auditoria/retencao` | admin | Aplica a política de retenção agora |
| GET | `/administrativo/emails` | admin | Fila de e-mails |
| POST | `/administrativo/emails/{id}/reenviar` | admin | Reenvia mensagem parada |

### 7.3 Cotações (`routers/cotacoes.py`)

| Método | Caminho | Acesso | Função |
| --- | --- | --- | --- |
| GET | `/cotacoes` | operacao | Lista com filtros |
| GET/POST | `/cotacoes/nova` | operacao | Formulário e criação |
| GET | `/cotacoes/{id}` | operacao | Detalhe com cards (auditoria VISUALIZAR) |
| POST | `/cotacoes/{id}/pdf` | operacao | Gera o PDF das aceitas marcadas |
| GET/POST | `/cotacoes/{id}/contratar` | operacao | Contratação |
| GET | `/cotacoes/{id}/proposta` | operacao | Consulta completa (janela ou página) |
| GET/POST | `/cotacoes/{id}/observacoes` | operacao | Lê e altera as observações |
| POST | `/cotacoes/{id}/reprocessar` | operacao | Cota de novo as seguradoras que deram ERRO |
| GET/POST | `/cotacoes/{id}/seguradoras/{codigo}/alterar` | operacao | "Alterar e cotar" de uma seguradora |
| POST | `/cotacoes/{id}/anonimizar` | admin | Exclui os dados pessoais (pedido do titular) |
| POST | `/cotacoes/{id}/documentos` | interno | Anexa documento (PDF, JPEG ou PNG, até 10 MB) |
| GET | `/documentos` | operacao | Lista de documentos |
| GET | `/documentos/{id}/download` | operacao | Download (auditoria BAIXAR) |

CLIENTE recebe 404 para cotação ou documento de outra administradora (`pode_ver_cotacao`).

### 7.4 Cadastros (`routers/cadastros.py` e `routers/comercial.py`, prefixo `/cadastros`)

| Método | Caminho | Acesso | Função |
| --- | --- | --- | --- |
| GET | `/cadastros/administradoras` | interno | Lista |
| GET/POST | `/cadastros/administradoras/nova` e `/{id}` | admin | Formulário e gravação |
| GET/POST | `/cadastros/administradoras/importar`, GET `/modelo.xlsx` | admin | Importação por planilha (até 5 MB e 5.000 linhas) |
| GET | `/cadastros/administradoras/{id}/logo` | logado | Logo (interno: todas; CLIENTE: a própria) |
| POST | `/cadastros/administradoras/{id}/logo`, `/logo/remover` | admin | Envia (PNG/JPEG até 500 KB) ou remove o logo |
| POST | `/cadastros/administradoras/{id}/sinistros-chave` | admin | Grava a chave do SSO (criptografada) |
| POST | `/cadastros/administradoras/{id}/corretores`, `/corretores/{vinculo}/remover` | admin | Vincula ou remove corretor |
| GET | `/cadastros/corretoras` | interno | Lista |
| GET/POST | `/cadastros/corretoras/nova` e `/{id}` | admin | Formulário e gravação |
| POST | `/cadastros/corretoras/{id}/credenciais` | admin | Cria ou altera conexão com seguradora |
| POST | `/cadastros/credenciais/{id}/excluir` | admin | Exclui conexão |
| POST | `/cadastros/credenciais/{id}/testar` | admin | Testa (Too: token + leitura; Pottencial: planos; Junto: ferramentas) |
| POST | `/cadastros/credenciais/{id}/junto/conectar` | admin | Inicia o login OAuth na Junto |
| GET | `/cadastros/junto/callback` | admin | Retorno do login da Junto |
| POST | `/cadastros/credenciais/{id}/junto/desconectar` | admin | Apaga os tokens |
| GET | `/cadastros/credenciais/{id}/junto/ferramentas` | admin | Lista as ferramentas do conector |
| POST | `/cadastros/credenciais/{id}/junto/modalidades` | admin | Consulta modalidades de um tomador |
| GET | `/cadastros/seguradoras`, `/cadastros/seguradoras/{codigo}` | admin | Parâmetros por seguradora |
| POST | `/cadastros/seguradoras/{codigo}/ambientes/{ambiente}` | admin | Grava o ambiente |
| POST | `/cadastros/seguradoras/{codigo}/ambientes/{ambiente}/testar` | admin | "Testar endereço" (sem credenciais) |
| POST | `/cadastros/seguradoras/{codigo}/comercial` | admin | % de comissão e de desconto da seguradora |
| GET | `/cadastros/gerentes`, `/cadastros/corretores` | interno | Listas |
| GET/POST | `/cadastros/gerentes/novo` e `/{id}`; `/cadastros/corretores/novo` e `/{id}` | admin | Formulários |
| GET/POST | `/cadastros/corretores/importar`, GET `/modelo.xlsx` | admin | Importação por planilha |
| GET | `/cadastros/usuarios` | gestao_usuarios | Lista (CLIENTE: só CLIENTE da sua administradora) |
| GET/POST | `/cadastros/usuarios/novo` e `/{id}` | gestao_usuarios | Formulário; CLIENTE não escolhe perfil nem administradora |
| POST | `/cadastros/usuarios/{id}/enviar-acesso` | gestao_usuarios | Reenvia o e-mail de boas-vindas |
| POST | `/cadastros/usuarios/{id}/desbloquear` | gestao_usuarios | Desbloqueia o login |

### 7.5 Financeiro, relatórios e sinistros

| Método | Caminho | Acesso | Função |
| --- | --- | --- | --- |
| POST | `/cotacoes/{id}/corretores`, `/cotacoes/{id}/corretores/{vinculo}/remover` | financeiro | Ajusta corretores da cotação |
| POST | `/cotacoes/{id}/apolice` | interno | Registra a apólice emitida |
| GET | `/financeiro/apolices/{id}` | financeiro | Apólice, parcelas e comissões |
| POST | `/financeiro/apolices/{id}/renovar` | financeiro | Renovação |
| POST | `/financeiro/apolices/{id}/quitar` | financeiro | Quitação antecipada da comissão pela seguradora |
| POST | `/financeiro/parcelas/{id}/pagar` | financeiro | Baixa de parcela |
| POST | `/financeiro/comissoes/{id}/pagar` | financeiro | Pagamento de comissão |
| GET | `/financeiro/contas-a-pagar` | financeiro | Contas a pagar |
| POST | `/apolices/{id}/nao-renovacao` | logado | Declaração de não renovação |
| GET | `/relatorios/apolices-a-vencer`, `/relatorios/producao`, `/relatorios/gerentes` | relatorios | Relatórios |
| GET | `/sinistros/entrar` | operacao | SSO com o Sistema de Sinistros |
| GET | `/sinistros` | operacao | Lista |
| GET/POST | `/sinistros/novo` | operacao | Aviso de sinistro |
| POST | `/sinistros/{id}/situacao` | interno | Situação e número na seguradora |

### 7.6 Rotas JSON (`/api/...`)

| Método | Caminho | Acesso | Corpo / resposta |
| --- | --- | --- | --- |
| POST | `/api/consultas/documento` | operacao + CSRF | Formulário com o documento e a administradora → JSON com nome/razão social |
| POST | `/api/consultas/cep` | operacao + CSRF | Formulário com o CEP → JSON com cidade e UF |
| GET | `/api/notificacoes/contagem` | logado | JSON com o número de avisos não lidos |

Erros HTTP em `/api/*` voltam como JSON `{"detail": ...}`. Ainda **não existe** uma API JSON para integração com o
projeto maior (backlog).

## 8. Segurança e LGPD

### 8.1 Sessão, senhas e login

- Sessão em cookie assinado (`itsdangerous`, `SECRET_KEY`), 10 h, `SameSite=Lax`, `Secure` com
  `SESSION_HTTPS_ONLY=true`. Guarda `uid`, `sv` (marca da senha) e `csrf`.
- `sv = sha256(senha_hash)[:16]`: trocar ou redefinir a senha derruba todos os logins antigos.
- Senhas com bcrypt (mínimo de 8 caracteres). Usuário criado sem senha nasce com senha aleatória e recebe link
  para defini-la (48 h, uso único).
- Login: mensagem igual para e-mail inexistente e senha errada; 3 erros seguidos bloqueiam por 10 min
  (`tentativas_login`, `bloqueado_ate`); ADMIN pode desbloquear; redefinir a senha também libera.
- Redefinição: token de 256 bits, só o SHA-256 no banco (`reset_senha`), 1 h, uso único, resposta neutra e
  limites por IP e destinatário (`services/limites.py`, guardados no banco).
- `next` do login passa por `_destino_seguro` (evita redirecionamento aberto).

### 8.2 CSRF e cabeçalhos

- Todo POST/PUT/DELETE com formulário leva `csrf_token` e `Depends(validar_csrf)` (comparação em tempo
  constante). O router `/api/consultas` aplica a dependência em todas as rotas.
- `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Cache-Control:
  no-store` em todas as páginas.
- Telas de cotação e painel: seleção, cópia, menu de contexto e impressão desabilitados; marca d'água com e-mail e
  data/hora desligada por padrão (`MARCA_DAGUA=false`). Isso inibe e rastreia, não impede captura de tela.

### 8.3 Criptografia (Fernet) e segredos

- `FERNET_KEY` criptografa `client_secret_enc`, `extras_enc` e `sinistros_chave_enc`. Sem ela não se grava conexão.
- **`FERNET_KEY` não pode mudar** depois que houver dados criptografados: eles ficam ilegíveis
  ("FERNET_KEY mudou?"). Guardar cópia em local seguro. A chave local e a do Render são diferentes; conexões de um
  ambiente não são lidas no outro.
- Gerar chaves: `python scripts\gerar_chave.py`.
- Segredos só em variáveis de ambiente ou criptografados no banco; nunca no repositório, na tela ou no log.

### 8.4 Perfis e escopo

| Área | Lista em `enums.py` | Dependência | Perfis |
| --- | --- | --- | --- |
| Fiança locatícia e sinistros | `PERFIS_OPERACAO` | `exigir_operacao` | ADMIN, FEDCORP, CLIENTE |
| Cadastros (consulta) | `PERFIS_CADASTROS` | `exigir_interno` | ADMIN, FEDCORP (alterar: só ADMIN) |
| Financeiro | `PERFIS_FINANCEIRO` | `exigir_financeiro` | ADMIN, FINANCEIRO |
| Relatórios | `PERFIS_RELATORIOS` | `exigir_relatorios` | ADMIN, FEDCORP, FINANCEIRO |
| Usuários | `PERFIS_GESTAO_USUARIOS` | `exigir_gestao_usuarios` | ADMIN, CLIENTE (só os da sua administradora) |
| Administrativo, seguradoras, conexões | — | `exigir_admin` | ADMIN |

Regras no servidor (nunca confiar no formulário): para CLIENTE, `administradora_id` e `corretora_id` vêm do
cadastro; cotação, documento ou usuário de outra administradora responde 404; comissão só é exibida e aceita para
`PERFIS_FINANCEIRO`; estipulante da Pottencial nunca vem do CLIENTE. O menu (`templates/partials/menu.html`) usa as
mesmas listas; `tests/test_perfis.py` confere a matriz no servidor e no menu. Rota nova escolhe a dependência da
área, nunca só `usuario_atual`, salvo se for para todos.

### 8.5 Log, auditoria e retenção

- Nunca logar tokens, segredos, CPF completo ou payloads com dados pessoais. Falha de seguradora loga só o tipo do
  erro; os clients logam só método, caminho e status; o e-mail loga só o número da mensagem.
- `auditoria.registrar(db, request, usuario, acao, entidade, entidade_id, detalhe)` em toda rota que cria, altera,
  exclui, exibe ou baixa dado restrito. Ações: `CRIAR`, `ALTERAR`, `EXCLUIR`, `VISUALIZAR`, `BAIXAR`, `GERAR_PDF`,
  `REPROCESSAR`, `ANONIMIZAR`, `LOGIN`, `LOGIN_RECUSADO`, `LOGIN_BLOQUEADO`, `LOGOUT`, `DESBLOQUEAR`,
  `SENHA_PEDIDO`, `SENHA_REDEFINIDA`, `RETENCAO`, além de `SSO_SINISTROS`. O detalhe nunca leva nome, documento,
  senha ou token. Não há edição nem exclusão pela tela.
- Consultas BigData ficam em `consultas_externas`, com documento mascarado.
- Retenção e anonimização: seção 4.8. Prazos (5 anos) ainda a validar com o encarregado de dados.

## 9. Configuração, execução, testes e publicação

### 9.1 Variáveis de ambiente (`app/config.py`)

| Variável | Padrão | Uso |
| --- | --- | --- |
| `APP_NAME` | `Fedcorp Fiança` | Nome exibido |
| `DATABASE_URL` | `sqlite:///./fianca.db` | Banco (`postgres://` é normalizado) |
| `SECRET_KEY` | valor inseguro de desenvolvimento | Assina o cookie de sessão — trocar em todo ambiente |
| `FERNET_KEY` | vazio | Criptografia das credenciais (obrigatória para gravar conexões) |
| `SEGURADORAS_MODO` | `mock` | `mock` ou `real` |
| `SEGURADORAS_REAIS` | vazio | Lista separada por vírgula, reais mesmo em `mock` |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | vazio | Primeiro ADMIN, criado se não houver usuários |
| `SESSION_HTTPS_ONLY` | `false` | Cookie só em HTTPS (`true` no Render) |
| `HOMOLOGACAO` | `true` | Botão "Sair" no login e apólice a partir de resultado simulado; `false` em produção |
| `MARCA_DAGUA` | `false` | Marca d'água nas telas de cotação |
| `APP_BASE_URL` (ou `APP_URL`) | vazio | Endereço público para links e logo dos e-mails |
| `MAIL_FROM` (ou `SMTP_FROM`) | vazio | Remetente `"Nome <email>"` |
| `BREVO_API_KEY` | vazio | Envio pela Brevo (prioridade) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` (ou `SMTP_PASS`) | vazio, `587` | Envio por SMTP |
| `SMTP_TLS` | `true` | STARTTLS |
| `SMTP_SECURE` | `false` (ou porta 465) | SSL direto |
| `EMAIL_WORKER_SEGUNDOS` | `10` | Intervalo do worker; `0` desliga |
| `EMAIL_CONTRATACAO` | `segurofianca@grupofedcorp.com.br` | Aviso de contratação; vazio não avisa |
| `BIGDATA_ACCESS_TOKEN`, `BIGDATA_TOKEN_ID` | vazio | Consultas BigData |
| `SINISTROS_BASE_URL` | vazio | Sistema de Sinistros (SSO) |
| `RETENCAO_COTACOES_DIAS`, `RETENCAO_LOGS_DIAS` | `1825` | Prazos de retenção |
| `CONSULTA_PERIODICA_MINUTOS`, `CONSULTA_PERIODICA_DIAS` | `30`, `7` | Consulta periódica (mínimo 1) |
| `RENDER` | definida pelo Render | Só para o aviso de banco temporário |

O `.env.example` lista as variáveis sem valores reais e ainda traz `JUNTO_CLIENT_ID`,
`JUNTO_CLIENT_SECRET_PRODUCAO` e `JUNTO_CLIENT_SECRET_HOMOLOGACAO`, que nenhum código lê. O client da Too em
`too/cliente/config.py` tem um `from_env` (`TOO_ENV`, `TOO_BASE_URL`, `TOO_CLIENT_ID`, `TOO_CLIENT_SECRET`,
`TOO_TOKEN_PATH`) herdado do protótipo; o portal não o usa: as credenciais vêm da conexão da corretora.

### 9.2 Rodar localmente (Windows / VS Code)

```powershell
cd "U:\--2021\08-PROJETO FIANCA"
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env            # preencher; gerar chaves com:
python scripts\gerar_chave.py
python -m scripts.seed_demo       # opcional: dados e usuários de demonstração
uvicorn app.main:app --reload     # http://localhost:8000
pytest -q
```

Usuários do seed: `admin@demo.local`, `fedcorp@demo.local`, `financeiro@demo.local`, `cliente@demo.local`
(senha de demonstração definida em `scripts/seed_demo.py`). O venv em unidade de rede fica lento: pode ficar numa
pasta local (ex.: `C:\venvs\fianca`).

Para testar a Pottencial real com as demais simuladas: `SEGURADORAS_MODO=mock`, `SEGURADORAS_REAIS=POTTENCIAL` e a
conexão Pottencial / Homologação da corretora com client_id, client_secret e Extras. Para a Too, basta cadastrar
client_id e client_secret na conexão de homologação.

### 9.3 Testes

| Item | Como funciona |
| --- | --- |
| Comando | `pytest -q` (`pytest.ini`: `testpaths = tests`); em 10/12/2026: 182 testes, todos passando, cerca de 70 s |
| Banco | SQLite temporário criado por `tests/conftest.py` antes de importar o app |
| Ambiente forçado | `SEGURADORAS_MODO=mock`, `SEGURADORAS_REAIS` vazio, `FERNET_KEY` gerada na hora, e-mail em simulação, `EMAIL_WORKER_SEGUNDOS=0` (o teste chama o worker), BigData com tokens fictícios |
| Dados | Fixture de sessão sobe o app (`TestClient`, dispara o lifespan) e roda o `seed_demo` |
| Limpeza da Too | Fixture `_sem_conexao_too_real` (autouse) apaga as conexões da Too e o cache de tokens depois de cada teste, porque conexão com id e segredo tornaria a Too real nos testes seguintes |
| Ajudantes | `csrf(client, url)` extrai o token CSRF da página; `login(client, email)`; `COTACAO_VALIDA` (formulário padrão) |
| Rede | Nenhuma: as APIs externas são simuladas com `responses` ou com doubles |

Arquivos: `test_app`, `test_perfis` (matriz de permissões), `test_modelo_dados` (FKs, índices, restrições),
`test_seguranca`, `test_lgpd`, `test_email`, `test_bigdata`, `test_comercial`, `test_contratacao`, `test_proposta`,
`test_ajustes_seguradora`, `test_consulta_periodica`, `test_pottencial`, `test_too_client`, `test_too_cotacao`,
`test_junto_conector`, `test_junto_cotacao`, `test_sinistros_sso`, `test_menu_sinistros`. Rodar `pytest -q` antes
de cada commit.

### 9.4 Publicação no Render

1. Subir o projeto para o repositório Git.
2. Render → **New + → Blueprint** → selecionar o repositório (`render.yaml`: serviço `fedcorp-fianca` + banco
   `fedcorp-fianca-db`).
3. Preencher no painel as variáveis `sync: false`: `FERNET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `APP_BASE_URL` e,
   quando usadas, `BIGDATA_*`, `SINISTROS_BASE_URL`, `MAIL_FROM`, `BREVO_API_KEY`, `SMTP_*`. `SECRET_KEY` é gerada
   pelo Render.
4. Valores já definidos no Blueprint: `PYTHON_VERSION=3.12.7`, `SESSION_HTTPS_ONLY=true`, `SEGURADORAS_MODO=mock`,
   `SEGURADORAS_REAIS=POTTENCIAL`, `HOMOLOGACAO=true`, `EMAIL_CONTRATACAO`, `SMTP_PORT=587`, prazos padrão.
5. Comando de início: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"`
   (o `--proxy-headers` dá o IP real ao limitador e à auditoria). Health check: `/healthz`.
6. O admin é criado no 1º start. No plano free o serviço dorme sem uso (1º acesso ~1 min) e o Postgres expira:
   serve para testes, não para produção. As portas SMTP são bloqueadas: usar a Brevo.

## 10. Como adicionar uma seguradora e convenções

### 10.1 Passo a passo

Tudo da seguradora fica em `app/seguradoras/<seguradora>/` (modelo completo: `pottencial/`; fluxo com várias etapas:
`too/`), com `README.md` curto e o material de referência em `referencia/`.

1. **Client HTTP** na pasta (`cliente.py` ou `cliente/`): autenticação com token em cache thread-safe, renovação
   antes de vencer, 401 renova e repete uma vez, `Retry` só para métodos idempotentes, **POST nunca repetido**
   automaticamente, log só com método, caminho e status. Exemplos: `pottencial/cliente.py` e `too/cliente/`.
2. **Adapter** (`adapter.py`) com uma classe filha de `SeguradoraAdapter`, exportada no `__init__.py`:
   - `seguradora = Seguradora.<CODIGO>`;
   - `cotar(pedido, credencial)`: traduz `PedidoCotacao` → payload (índice, coberturas, valores, vigência), chama a
     API e traduz a resposta → `RespostaCotacao`; recusa de negócio é `RECUSADA`; guarda o JSON original em
     `resposta_bruta`; use `reconsultar=True` quando a decisão vier depois;
   - regras da seguradora conferidas antes da chamada, devolvendo `RECUSADA` com o motivo (ex.: `too.validar_pedido`);
   - se houver operação de consulta, sobrescrever `consultar(pedido, credencial, protocolo)` para não criar outra
     cotação (Pottencial: `GET quotes/{id}`; Too: só a situação da proposta);
   - `real_com_credencial = True` se a seguradora deve ficar real assim que a conexão tiver id e segredo (Too);
   - `testar_conexao(cred)` com uma chamada sem dado pessoal (Too: token + motivos de reanálise; Pottencial: planos).
3. **Dicionários de códigos no adapter**: índices de reajuste (`INDICES` da Too), coberturas e verbas (`VERBAS`,
   `OPCIONAIS` da Pottencial), situações (`ACEITAS`, `RECUSADAS`, `EM_ANALISE`). Nunca espalhar códigos da
   seguradora pelo resto do sistema.
4. **Registrar** em `ADAPTERS_REAIS` (`seguradoras/registry.py`) e incluir o "Testar" em
   `routers/cadastros.py` (`/cadastros/credenciais/{id}/testar`).
5. **Ambientes conhecidos** em `AMBIENTES_PADRAO` (`services/conexoes.py`), produção com `"ativo": False` até a
   homologação terminar; texto de situação em `SITUACAO_INTEGRACAO`.
6. **Campos próprios** que o formulário geral não tem: `formulario.py` na pasta (`ler(form, ...)`), bloco
   `templates/cotacoes/_campos_<seguradora>.html`, gravação em `Cotacao.parametros_seguradoras["<CODIGO>"]` com as
   mesmas chaves dos Extras; dados pessoais ali devem ser removidos em `retencao.anonimizar_cotacao`.
7. **Pagamento próprio**: `pagamento.py` na pasta e registro em `formas_da_seguradora` (`seguradoras/pagamento.py`).
8. **Logotipo**: `static/img/seguradoras/<codigo>.svg|png|webp|jpg`.
9. **Testes** com `responses` (sem rede): aceita, recusa, erro HTTP e tempo esgotado; consulta periódica se houver.
10. Atualizar `CLAUDE.md`, `docs/DOCUMENTACAO_TECNICA.md` (seção 6.x), o `README.md` da pasta e este manual.

Esqueleto mínimo:

```python
# app/seguradoras/nova/adapter.py
from ...enums import Seguradora, StatusResultado
from ..base import CredencialConexao, PedidoCotacao, RespostaCotacao, SeguradoraAdapter

INDICES = {"IGP-M": "IGPM", "IPCA": "IPCA"}          # códigos da seguradora ficam aqui


class NovaAdapter(SeguradoraAdapter):
    seguradora = Seguradora.NOVA

    def cotar(self, pedido: PedidoCotacao, credencial: CredencialConexao | None) -> RespostaCotacao:
        if pedido.indice_reajuste not in INDICES:
            return RespostaCotacao(self.seguradora, StatusResultado.RECUSADA,
                                   mensagem="Índice de reajuste não aceito pela seguradora.")
        dados = ...  # client da pasta: POST nunca repetido automaticamente
        return RespostaCotacao(self.seguradora, StatusResultado.ACEITA, premio_total=...,
                               protocolo=dados.get("id"), resposta_bruta=dados)
```

Seguradora nova no domínio também exige o membro em `enums.Seguradora` (a tabela `seguradoras` acompanha na
subida) e a entrada em `mock._PERFIL`.

### 10.2 Convenções do projeto

| Tema | Regra |
| --- | --- |
| Banco | Toda tabela com PK e ao menos uma FK (saída ou entrada); coluna de seguradora aponta para `seguradoras.codigo`; exceção só com justificativa no teste, na documentação técnica (4.1) e em `docs/MANUAL_DO_SISTEMA.md` |
| Índices | Toda FK nova com `index=True` (ou 1ª coluna de restrição única) |
| Consultas | Listas e relatórios com `selectinload` ou somas agrupadas; nunca uma consulta por linha |
| Mudança de chave no SQLite | `python -m scripts.reconstruir_banco_sqlite` |
| Colunas novas | `ajustar_banco_existente()` em `app/main.py` |
| Linguagem | Python 3.12; código, mensagens e nomes de domínio em português |
| Dinheiro | `Decimal` / `Numeric(12,2)`; percentuais `Pct = Numeric(5,2)` com `parse_pct` |
| Documentos e telefones | Só dígitos no banco; formatar na exibição |
| Datas | UTC no banco; exibir com o filtro Jinja2 `dt` |
| Formulários | `csrf_token` + `Depends(validar_csrf)` em todo POST |
| Permissão | Dependência da área (`exigir_*`); CLIENTE com escopo da administradora |
| Auditoria | `auditoria.registrar` em toda rota que cria, altera, exclui, exibe ou baixa dado restrito |
| E-mail | Sempre `email.enfileirar(db, ...)` na mesma transação; nunca enviar direto |
| Log | Sem tokens, segredos, CPF completo ou payloads pessoais |
| Segredos | Só em variáveis de ambiente ou criptografados; `FERNET_KEY` imutável |
| Menu | Item novo em `templates/partials/menu.html`, usando as listas `PERFIS_*` |
| Antes do commit | `pytest -q` |

## 11. Pendências técnicas e backlog

| Tema | Pendência |
| --- | --- |
| Pottencial | Atualizar cotação (locador, plano), biometria, carta, reanálise, minuta, proposta, emissão, renovação; credenciais de produção; confirmar unidade de desconto/agravo, validade do token, limites, regras de parcelas e se todo 422 é recusa |
| Too | Credenciais de homologação e primeiro teste real; URL de produção confirmada; ligar à tela anexos, reanálise, pendência, PDF com biometria, contratação (passos 7 a 9), apólice, parcelas, boletos e webhook; os 18 pontos da seção 11 do guia V2 |
| Junto | A Junto indicar a operação que cota Fiança Locatícia (grupo Financeiro); confirmar produção × homologação; primeiro login real |
| Porto, Tokio, Allianz | Documentação da API de fiança |
| Pós-cotação | Enviar a contratação à seguradora e baixar automaticamente proposta e apólice (hoje a apólice é registrada à mão) |
| Banco | Migrações Alembic no lugar de `create_all` + `ajustar_banco_existente`; testes também em Postgres |
| Processamento | Fila assíncrona se as seguradoras demorarem (hoje a requisição espera até 100 s) |
| Integração | API JSON (`/api/...`) para o projeto maior |
| Financeiro | Layout de importação de baixas e consulta de pagamentos nas seguradoras; formas de pagamento reais por seguradora; `parcelas_max` limitando as opções |
| PDF | Logo da Fedcorp; mostrar os ajustes por seguradora |
| E-mail | SPF/DKIM/DMARC do domínio remetente |
| LGPD | Validar prazos de retenção com o encarregado; prazo próprio para apólices |
| Ambiente | `SECRET_KEY` própria por ambiente; no Render conferir `DATABASE_URL` (Postgres) e `SESSION_HTTPS_ONLY=true` |
| Sinistros | Decidir se as telas locais saem quando o SSO estiver validado |

A lista de trabalho atualizada fica em `docs/PENDENCIAS.md`.

## Apêndice A. Divergências entre documentação e código (10/12/2026)

Neste manual vale o código. Pontos a corrigir nos outros documentos:

| Documento | Diz | Código |
| --- | --- | --- |
| `CLAUDE.md` §2 | Too: "endpoint de cotação pendente" | Fiança V2 implementada (`too/adapter.py`, `too/api.py`), com `real_com_credencial` |
| `CLAUDE.md` §6 e `DOCUMENTACAO_TECNICA.md` §2 | Limite de 60 s por seguradora | `TIMEOUT_POR_SEGURADORA = 100` |
| `CLAUDE.md` §6 e `DOCUMENTACAO_TECNICA.md` §2 | Routers: auth, home, cotacoes, documentos, cadastros; poucos serviços e modelos | 13 routers, 14 serviços e 26 tabelas (seção 3.2) |
| `CLAUDE.md` §5 | Só a Pottencial tem bloco próprio na tela | Também há "Dados exigidos pela Too" (`too/formulario.py`, `_campos_too.html`) |
| `DOCUMENTACAO_TECNICA.md` §1 | 118 testes | 182 testes passando em 10/12/2026 |
| `DOCUMENTACAO_TECNICA.md` §4.1 | Tabela de chaves sem `email_fila`, `reset_senha` e `limites`; "Referenciada por" sem `contratacoes`, `email_fila` e `reset_senha` | `contratacoes` referencia `cotacoes`, `cotacao_resultados` e `usuarios`; `email_fila` e `reset_senha` referenciam `usuarios` |
| `DOCUMENTACAO_TECNICA.md` §3 | Sem `MARCA_DAGUA`, `SMTP_TLS`, `SMTP_SECURE` e os nomes alternativos | Lidos em `config.py` (seção 9.1) |
| `DOCUMENTACAO_TECNICA.md` §5.3 | "Testar" só para Too e Junto | Pottencial também (lista os planos) |
| `DOCUMENTACAO_TECNICA.md` §6-B | Retenção de logs: auditoria e consultas | Também apaga `notificacoes` |
| `DOCUMENTACAO_TECNICA.md` §8 | Preencher `JUNTO_*` no Render | Nenhum código lê essas variáveis; não estão no `render.yaml` |
| `app/seguradoras/README.md` | Pottencial aguardando credenciais; Too só com autenticação | Pottencial testada na homologação; Too V2 programada |
| `app/seguradoras/pagamento.py` (docstring) | Registrar em `POR_SEGURADORA` | O registro é o dicionário dentro de `formas_da_seguradora` |
| `pytest.ini` (comentário) | Client incorporado em `app/seguradoras/clients` | Fica em `app/seguradoras/too/cliente/` |
