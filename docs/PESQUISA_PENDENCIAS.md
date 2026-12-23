# Fedcorp Fiança — Pesquisa de mercado para as pendências

Registro das pesquisas feitas fora do expediente sobre os itens abertos de `docs/PENDENCIAS.md`.
Uma entrada por pesquisa: data, item, o que foi encontrado, fontes, grau de confiança e próximo passo.
As buscas usam só os nomes públicos das seguradoras; nenhum dado do projeto ou de pessoas.

## 01/12/2026 — Item 1.3 Porto Seguro: existe API de fiança locatícia?

**Resultado: não encontrei documentação pública de API nem portal de desenvolvedor da Porto para fiança
locatícia.** Cinco buscas, nenhuma com endpoint, autenticação ou manual de integração.

O que foi encontrado:

- A Porto atende corretores e imobiliárias por portais próprios, não por API pública: o **Portal das
  Imobiliárias** (Porto Bank), com gestão da carteira e contratação de fiança, e a plataforma
  **Soluções para Locação**, com parametrização, análise cadastral do inquilino, contratação e sinistro.
- Uma matéria fala em "integração de sistemas com o corretor" para levar a aprovação cadastral à
  imobiliária. É declaração de intenção, sem detalhe técnico, mas indica que a integração existe sob
  acordo comercial.
- Outras seguradoras publicam portal de APIs aberto (Bradesco Seguros, Pottencial, allseg). A ausência
  de um equivalente da Porto nas buscas sugere que, se houver API de fiança, ela é fechada e liberada
  caso a caso.
- Não apareceu nenhum multicálculo ou agregador que cote fiança locatícia da Porto por API. Os
  multicálculos citados (ex.: Agger) tratam de outros ramos.

Achados que servem a outros itens:

- **Tokio Marine (1.4):** matéria cita integração por "API e Web Service" para cotação e emissão de
  fiança em tempo real para corretores e imobiliárias. Confirma que o serviço existe; falta o caminho.
- **Junto Seguros (1.5):** matéria diz que a Junto construiu APIs de fiança locatícia para as
  imobiliárias se conectarem. Reforça que a cotação da modalidade 123 passa por outra API, não pelo
  conector MCP de garantia.

Fontes:

- https://www.revistaapolice.com.br/2023/05/porto-bank-oferece-portal-de-contratacao-para-corretores-e-imobiliarias/
- https://revistaapolice.com.br/?p=96146
- https://revistaapolice.com.br/?p=76327
- https://www.portoseguro.com.br/sites/institucional/seguro-fianca
- https://revistaapolice.com.br/?p=122236
- https://cqcs.com.br/noticia/tokio-marine-atualiza-portfolio-e-reforca-presenca-no-segmento-imobiliario/
- https://www.baguete.com.br/noticias/junto-seguros-novo-mercado-com-tecnologia-de-casa
- https://www.bradescoseguros.com.br/portalapis/Portal/assets/img/ONBOARDING_PARCEIRO_BS_v2.pdf
- https://www.baguete.com.br/noticias/pottencial-adota-solucao-da-sensedia
- https://monitormercantil.com.br/tres-perguntas-agger-e-a-plataforma-de-multicalculo-de-seguros/

Grau de confiança: **médio** de que não há API pública; **baixo** sobre haver ou não API fechada para
parceiros. A conclusão vem dos resumos das buscas; as matérias não foram lidas na íntegra, e o que não
aparece em busca pode existir sob contrato.

Próximo passo sugerido:

1. Na conversa com a Nona, perguntar de forma direta: existe API ou web service de fiança locatícia para
   corretoras com sistema próprio (análise cadastral, cotação, proposta)? Quem é o contato técnico e
   qual é o processo de credenciamento?
2. Perguntar se o Portal das Imobiliárias ou o Soluções para Locação têm integração sistema a sistema.
3. Se a resposta for "só portal", decidir entre deixar a Porto fora da cotação automática (com atalho
   para o portal dela) ou avaliar automação do portal, que depende de autorização da Porto.

## 02/12/2026 — Item 1.5 Junto Seguros: existe API para a Fiança Locatícia?

**Resultado: há indícios consistentes de que a Junto tem API própria de fiança locatícia, mas não
encontrei a documentação técnica pública** (endpoints, autenticação ou cadastro de desenvolvedor).

O que foi encontrado:

- Matéria de tecnologia diz que a Junto desenvolveu internamente uma plataforma de fiança locatícia e
  "construiu APIs onde as imobiliárias podem se conectar", com as mesmas funções da plataforma. O
  gerenciador de APIs citado é o da Sensedia (o mesmo fornecedor da Pottencial).
- O site da Junto tem no rodapé um item "API Junto Seguros", e matérias de 2026 falam na expansão do
  "canal API Junto". O conteúdo dessa página não apareceu nas buscas.
- Em 2025 a Junto lançou uma plataforma para assessorias que atende Fiança Locatícia e Seguro Garantia,
  com integração de sistemas.
- Uma matéria descreve a fiança da Junto como produto para empresas ("de todos os portes"). Bate com a
  pendência registrada ("só faz pessoa jurídica"): o locatário pessoa física pode estar fora do produto.

Isso confirma a leitura dos testes de 30/11/2026: a modalidade 123 não é cotada pelo conector MCP de
garantia; o caminho é a API da plataforma de fiança, liberada pelo canal de APIs da Junto.

Fontes:

- https://www.baguete.com.br/noticias/junto-seguros-novo-mercado-com-tecnologia-de-casa
- https://www.juntoseguros.com/storage/2024/08/Politica-de-Privacidade-Junto-Seguros-2024.pdf
- https://revistaapolice.com.br/2026/05/junto-seguros-apoia-corretores-que-desejam-atuar-em-seguro-garantia/
- https://revistaapolice.com.br/2026/01/estamos-estruturados-para-um-novo-ciclo-do-mercado-em-2026-afirma-ceo-da-junto/
- https://revistaapolice.com.br/2025/05/junto-seguros-lanca-plataforma-para-assessorias-e-reforca-foco-em-tecnologia/
- https://legismap.com.br/conteudos/artigos-e-noticias/junto-seguros-amplia-atuacao-em-fianca-locaticia-e-atende-empresas-de-todos-os-portes-com-solucoes-modulares

Grau de confiança: **médio** de que existe API de fiança separada do conector de garantia; **baixo**
sobre o que ela cobre (pessoa física ou só jurídica, cotação ou só emissão). A conclusão vem dos
resumos das buscas; as matérias não foram lidas na íntegra.

Próximo passo sugerido:

1. Abrir o item "API Junto Seguros" no site da Junto e ver se há cadastro ou documentação.
2. Perguntar ao contato comercial da Junto: qual API cota a Fiança Locatícia (modalidade 123), se ela
   atende locatário pessoa física e como se obtém acesso de homologação.
3. Se o produto for só para pessoa jurídica, no portal a Junto deve aparecer apenas para pretendente
   com CNPJ, o que hoje o formulário de cotação não tem (o pretendente é sempre CPF).

## 03/12/2026 — Item 1.4 Tokio Marine: caminho do serviço de fiança locatícia

**Resultado: a API de fiança existe, mas não encontrei nada público sobre o caminho do serviço**
(endpoints, autenticação, homologação). Não há portal de desenvolvedor aberto da Tokio Marine.

O que foi encontrado:

- Matéria de 2025 afirma que a Tokio desenvolveu "integração via API e Web Service" para corretores e
  imobiliárias, com cotação e emissão de fiança em tempo real. Outras matérias repetem a integração por
  API entre as iniciativas do segmento imobiliário.
- A contratação da fiança passou a exigir **biometria facial** (2025). A integração terá essa etapa,
  como na Pottencial.
- O cadastro de imobiliárias foi refeito: o corretor cadastra e configura a imobiliária parceira numa
  jornada única. É provável que a imobiliária precise estar cadastrada na Tokio antes de cotar pela API.
- A Tokio também oferece portais de cotação "que podem ser integrados aos sites dos parceiros": uma
  alternativa de menor esforço se a API demorar, embora fora da cotação comparativa.
- Os documentos técnicos ficam no portal do corretor (área logada); nenhum apareceu nas buscas.

Fontes:

- https://revistaapolice.com.br/?p=122236
- https://cqcs.com.br/noticia/tokio-marine-atualiza-portfolio-e-reforca-presenca-no-segmento-imobiliario/
- https://cqcs.com.br/noticia/tokio-marine-anuncia-novidades-em-produtos/
- https://revistaapolice.com.br/2025/06/expertise-tokio-marine-apresenta-novidades-no-seguro-imobiliario/
- https://revistaapolice.com.br/?p=77759

Grau de confiança: **alto** de que existe API de cotação e emissão de fiança; **nenhuma informação
confiável** sobre o caminho do serviço. A conclusão vem dos resumos das buscas; as matérias não foram
lidas na íntegra.

Próximo passo sugerido:

1. Pedir ao gerente comercial da Tokio a documentação da "integração via API e Web Service" do produto
   Aluguel/Fiança, citando que a de condomínio já é conhecida, e o contato do suporte de integração.
2. Perguntar se a instabilidade atual atinge também a homologação e se há janela prevista de retorno.
3. Perguntar como a biometria facial e o cadastro da imobiliária entram no fluxo por API.

## 04/12/2026 — Item 1.2 Too Seguros: endpoints de fiança locatícia

**Resultado: não encontrei nada confiável.** Nenhuma documentação pública dos endpoints de fiança da Too,
nem menção na imprensa a API de fiança para corretores ou imobiliárias. O que o projeto já tem
(autenticação em homologação no portal `openapi-uat`) continua sendo a melhor informação disponível.

O que apareceu, de valor limitado:

- O produto de fiança da Too é chamado comercialmente de **"Fiança Fácil"**; as condições gerais na
  SUSEP têm versão de dezembro de 2025. Pode ser o nome do produto na especificação da API.
- Uma matéria cita a Too entre as garantidoras parceiras de uma plataforma gratuita para imobiliárias
  (Plek), paga pelas garantidoras. Sugere que a Too já integra com plataformas de terceiros, mas não há
  detalhe técnico, e não confirmei se a integração é por API.
- Não há multicálculo de fiança que publique integração com a Too.

Fontes:

- https://pordentrodeminas.com.br/?p=270050
- https://www2.susep.gov.br/safe/menumercado/REP2/Produto.aspx/DownloadConsultaPublica/483899
- https://www.revistaapolice.com.br/2022/08/too-seguros-lanca-campanha-para-promover-o-seguro-fianca-locaticia/

Grau de confiança: **baixo**. A conclusão vem dos resumos das buscas; as matérias não foram lidas na
íntegra, e a ausência de resultado não prova que a API não exista (o portal de homologação existe).

Próximo passo sugerido:

1. Entrar no portal de desenvolvedor da Too com o acesso de homologação e procurar a lista de APIs do
   produto Fiança Fácil; se não houver, é sinal de que a liberação é por produto.
2. Na cobrança à Too, pedir pelo nome do produto: especificação da API do Fiança Fácil (análise
   cadastral, cotação, proposta, emissão), endereço de produção e limites de uso.

Com esta, todas as seguradoras da seção 1 têm pesquisa registrada (a Pottencial já tem documentação).

## 07/12/2026 — Seção 3: layout do arquivo de baixa de parcelas e consulta de pagamentos

**Resultado: não existe um layout padrão de mercado para o extrato de comissões das seguradoras.** Cada
seguradora entrega o extrato do jeito dela, em geral pelo portal do corretor; não achei especificação
pública de nenhuma das cinco.

O que foi encontrado:

- Os sistemas de gestão de corretoras resolvem isso com **importação do extrato de comissões por
  seguradora**: o sistema lê o arquivo de cada uma, aponta divergências e dá baixa nas comissões (a
  Agger anuncia esse módulo). É o mesmo desenho já previsto no portal: um leitor por seguradora
  alimentando a baixa de `comissoes_pagar`.
- A Tokio Marine tem extrato de comissões no portal do corretor, com resumo por tipo de comissão,
  síntese mensal para emissão de nota e as antecipações numa linha só. O formato de exportação não
  aparece nas fontes.
- Outras seguradoras (ex.: Mitsui) também só oferecem o extrato na área logada do corretor, com acesso
  separado para o financeiro.
- Na especificação da Pottencial guardada no projeto não há operação de parcelas pagas nem de
  comissões; só uma simulação de pagamento, e de outro produto (mensalizado PF).
- Para parcelas pagas pelo segurado não apareceu nenhuma API de consulta. Os padrões bancários (CNAB
  240/400, OFX) servem para conciliar o que a Fedcorp recebe no banco, não o que o segurado paga à
  seguradora.

Fontes:

- https://www.agger.com.br/?p=391
- https://revistaapolice.com.br/?p=29601
- https://www4.msig.com.br/kitonline/manuais/administracaoUsuarios.pdf
- https://www.portoseguro.com.br/consulta-de-clientes/comissao-para-corretor
- `app/seguradoras/pottencial/referencia/openapi-fianca-locaticia.json` (consulta local)

Grau de confiança: **médio-alto** de que não há padrão único e de que o caminho é um leitor por
seguradora; **baixo** sobre o formato de cada extrato. A conclusão vem dos resumos das buscas; as
páginas não foram lidas na íntegra.

Próximo passo sugerido:

1. Pedir ao financeiro um extrato de comissões real de cada seguradora, baixado do portal do corretor
   (Excel, CSV ou PDF), com os dados pessoais removidos. O layout de importação sai desses arquivos.
2. Enquanto isso, definir um layout próprio simples (CSV: seguradora, apólice, parcela, data do
   pagamento, prêmio líquido, comissão) para a baixa em lote; cada leitor de seguradora converte para ele.
3. Nas conversas de API com cada seguradora, incluir a pergunta: há consulta de parcelas pagas e de
   extrato de comissões por API?

Itens ainda sem pesquisa: Alembic, SPF/DKIM/DMARC.

## 08/12/2026 — Item 1.1 Pottencial: etapas depois da cotação (proposta, biometria, emissão)

**Resultado: não há documentação pública nova; o caminho completo já está na especificação guardada no
projeto.** A busca na web só trouxe notícias, nenhuma página do portal de desenvolvedores.

O que foi encontrado:

- Na especificação local (`openapi-fianca-locaticia.json`) o fluxo inteiro já existe:
  1. `PUT /insurance/v1/fianca-locaticia/quotes/{quote_id}` — atualizar cotação (locador, plano, pagamento);
  2. `GET /riskobject/v1/products/fianca-locaticia/plans` — consultar planos;
  3. `GET .../quotes/{quote_id}/draft` (minuta) e `.../letters` (carta de aprovação/recusa);
  4. `POST /insurance/v1/fianca-locaticia/proposals`, depois `POST .../proposals/{proposal_id}/accept`,
     com consulta e documento da proposta;
  5. `POST /policiesmanagement/v1/policies` — emitir apólice; consulta e documento em
     `.../fianca-locaticia/policies/{policy_id}`;
  6. extras: reanálise de cotação recusada (`POST .../quotes/reanalysis`) e cotação de renovação.
- A biometria facial na especificação só aparece no produto **mensalizado PF**
  (`.../fianca-locaticia-mensalizado-pf/quotes/facial-biometrics/{quote_id}`). Não está claro se o
  produto tradicional usado aqui também exige biometria.
- Notícias confirmam que a Pottencial usa biometria facial do locatário em novos contratos de fiança
  desde 2023/2024, que o portal de APIs roda sobre o gateway da Sensedia e que as apólices são registradas
  na B3 (InsurConnect) para a SUSEP. Em nov/2026 a seguradora anunciou ajustes nos fluxos de aprovação e
  contratação para encurtar o tempo entre cotação e emissão.
- As condições gerais da fiança da Pottencial foram revisadas pela Lei 15.040/2024 (vale para riscos a
  partir de 11/12/2025).

Fontes:

- `app/seguradoras/pottencial/referencia/openapi-fianca-locaticia.json` (consulta local)
- https://economicnewsbrasil.com.br/2024/04/21/biometria-facial-e-utilizada-em-fianca-locaticia/
- https://www.baguete.com.br/noticias/pottencial-adota-solucao-da-sensedia
- https://www.b3.com.br/pt_br/noticias/b3-e-pottencial-seguradora-registram-apolices-do-seu-seguro-fianca-locaticia-junto-a-susep.htm
- https://cqcs.com.br/noticia/pottencial-cresce-mais-de-50-em-seguro-fiancalocaticia-e-amplia-atuacao-para-pessoa-juridica/

Grau de confiança: **alto** quanto às operações existentes (vêm da especificação oficial guardada);
**baixo** sobre a biometria no produto tradicional e sobre a ordem exata exigida (só as notícias, lidas
pelos resumos da busca).

Próximo passo sugerido:

1. Implementar no adapter, nessa ordem e só em homologação: atualizar cotação → enviar proposta → aceitar
   proposta → emitir apólice → baixar documentos (o envio da contratação já tem os dados do locador).
2. Perguntar à Pottencial: o produto tradicional exige biometria facial? Se sim, por qual operação vem o
   link? A emissão é síncrona ou precisa de consulta periódica? Há webhook?
3. Usar a reanálise de cotação recusada como opção no card "Alterar e cotar" das recusadas.

Itens ainda sem pesquisa: Alembic, SPF/DKIM/DMARC.

## 09/12/2026 — Seção 3: SPF/DKIM/DMARC do domínio remetente (e-mails pela Brevo)

**Resultado: o caminho é padrão e bem documentado.** Para os e-mails do portal não caírem em spam, o domínio
do remetente (`MAIL_FROM`) precisa estar **autenticado na Brevo**, com DKIM e um registro DMARC publicados no DNS.

O que foi encontrado:

- Na Brevo, o domínio é adicionado em *Senders & IP > Domains* (ou pela API `POST /v3/senders/domains`). Ela
  devolve os registros a publicar no DNS: o código de verificação da Brevo, o **DKIM** e uma sugestão de
  **DMARC**. Depois de publicar, aparece uma marca verde ao lado de DKIM e DMARC. A propagação pode levar até 48 h.
- O DMARC passa pelo **DKIM alinhado**. Sem subdomínio próprio, o SPF passa pelo domínio da Brevo e não pelo
  nosso, mas isso basta para o DMARC.
- O endereço remetente precisa ser **do domínio autenticado ou de um subdomínio dele**. Sem DKIM, a Brevo pode
  trocar o remetente por um endereço genérico dela (fonte de terceiro, não confirmada).
- **Sem DMARC, a Microsoft (outlook.com, hotmail.com, live.com) marca como spam ou rejeita** (Brevo). Gmail e Yahoo
  exigem SPF/DKIM/DMARC de quem manda em volume desde fev/2024; a Microsoft, desde 05/05/2025. O limite de "volume"
  citado é cerca de 5.000 e-mails/dia, muito acima do portal, mas a autenticação já melhora a entrega.
- O domínio só pode ter **um** registro DMARC. Se ele já existir (por causa do e-mail corporativo), não criar outro.
- Se já houver SPF do e-mail corporativo, também deve existir um único registro SPF; acrescentar o da Brevo nele,
  se for usado, em vez de criar outro.
- Descadastro com um clique (List-Unsubscribe) é exigido para e-mail de marketing em volume; os e-mails do portal são
  transacionais (contratação, senha), então não se aplica por enquanto.

Fontes:

- https://www.brevo.com/pt/ai/dkim-and-domain-setup/
- https://www.brevo.com/pt/ai/email-deliverability-for-developers/
- https://help.brevo.com/hc/es/articles/14925263522578-Cumplir-los-requisitos-de-Gmail-Yahoo-y-Microsoft-para-remitentes-de-email
- https://www.suped.com/learn/dmarc/how-to-set-up-dmarc-dkim-spf-for-brevo
- https://www.captaindns.com/pt/blog/brevo-transactional-email-technical-guide
- https://easydmarc.com/blog/google-yahoo-microsoft-icloud/
- https://redsift.com/guides/bulk-email-sender-requirements

Grau de confiança: **alto** no procedimento geral (documentação da própria Brevo); **médio** nos detalhes de cada
provedor (vêm de blogs de fornecedores, lidos pelos resumos da busca).

Próximo passo sugerido:

1. No painel da Brevo, abrir *Senders & IP > Domains* e ver se o domínio do `MAIL_FROM` já aparece como autenticado.
2. Se não, pedir a quem cuida do DNS do domínio para publicar os registros que a Brevo mostrar, **sem** duplicar
   SPF ou DMARC que já existam para o e-mail corporativo.
3. Conferir com um verificador de DMARC/SPF público (só o domínio, sem dados pessoais) e mandar um e-mail de teste
   para uma conta Gmail e uma Outlook; no Gmail, "Mostrar original" deve indicar SPF, DKIM e DMARC = PASS.

Itens ainda sem pesquisa: nenhum da seção 3 (Alembic pesquisado em 11/12/2026).

## 11/12/2026 — Seção 3: adotar migrações de banco (Alembic) antes de entrarem dados reais

**Resultado: há um caminho padrão para adotar o Alembic num banco já criado por `create_all`.** É uma pendência de
software, não de seguradora; as buscas não usaram nenhum dado do projeto.

O que foi encontrado:

- **Banco que já existe:** a receita oficial do Alembic é criar a primeira migração com o esquema atual e
  **"carimbar"** o banco existente como atualizado, com `alembic stamp head` ou `command.stamp(cfg, "head")`, em vez
  de rodar a migração nele. Em seguida, `alembic revision --autogenerate` deve sair **vazio**; se não sair, o modelo
  e o banco já divergem e isso precisa ser resolvido antes.
- **Autogenerate:** o `env.py` precisa apontar `target_metadata` para o `Base.metadata` dos modelos; sem isso, o
  Alembic tenta recriar tabelas que já existem.
- **SQLite (ambiente local):** o SQLite só aceita `ADD COLUMN` no `ALTER TABLE`. O resto (mudar FK, CHECK, tipo,
  apagar coluna) exige o **modo batch** (`render_as_batch=True` no `env.py`), que recria a tabela copiando os
  dados. Isso faz o mesmo que o `scripts/reconstruir_banco_sqlite` faz hoje à mão. Para apagar ou trocar
  restrições, elas precisam ter **nome**; o recomendado é definir um `naming_convention` no `MetaData` antes da
  primeira migração. Há relato de restrições perdidas com o modo batch, então é preciso testar com uma cópia de
  banco real.
- **Render:** o lugar recomendado para `alembic upgrade head` é o **Pre-Deploy Command** (roda uma vez por deploy
  e cancela o deploy se falhar), mas ele **só existe nos planos pagos**. No plano free há duas saídas:
  - colocar `alembic upgrade head && uvicorn ...` no comando de início, aceitável com uma instância só;
  - chamar o `command.upgrade` no início da aplicação, no lugar do `create_all`.
- **O que muda no projeto:**
  - `create_all` e `ajustar_banco_existente()` (em `app/main.py`) dão lugar às migrações;
  - a regra "coluna nova em banco existente" passa a ser "gerar uma migração";
  - o teste `tests/test_modelo_dados.py` pode ganhar uma verificação de que o autogenerate sai vazio
    (o Alembic tem o comando `alembic check` para isso).

Fontes:

- https://alembic.sqlalchemy.org/en/latest/cookbook.html
- https://alembic.sqlalchemy.org/en/latest/batch.html
- https://alembic.sqlalchemy.org/en/latest/_sources/autogenerate.rst
- https://blog.miguelgrinberg.com/post/how-to-add-flask-migrate-to-an-existing-project/page/0
- https://botmonster.com/posts/automate-database-migrations-alembic-sqlalchemy
- https://render.com/changelog/predeploy-command.md
- https://dev.to/pawamoy/how-to-add-alembic-migrations-to-an-existing-fastapi-ormar-project-33f

Grau de confiança: **alto** no procedimento (documentação oficial do Alembic); **médio** no Pre-Deploy só nos planos
pagos (vem do resumo da busca; conferir no painel do Render) e no relato de restrições perdidas no modo batch
(relato isolado).

Próximo passo sugerido (quando for decidido fazer, antes dos dados reais):

1. Definir o `naming_convention` no `MetaData` e conferir se as restrições atuais têm nome.
2. `alembic init`, apontar `target_metadata` e `render_as_batch=True`, gerar a migração inicial a partir de um banco
   vazio e conferir se ela recria o esquema atual (comparar com `create_all`).
3. Nos bancos que já existem (local e Render), rodar `alembic stamp head`, e confirmar que `alembic check` não acusa
   diferença.
4. Trocar `create_all` e `ajustar_banco_existente()` pelo `upgrade head` no início, ou pelo Pre-Deploy se o plano
   do Render mudar, e atualizar a seção 8 do CLAUDE.md e a documentação técnica.

## 14/12/2026 — Item 1.3 Porto Seguro: novos caminhos de integração (Open Insurance, Nido, agregadores)

Segunda pesquisa sobre a Porto. A de 01/12 não achou API pública. Desta vez procurei três outros caminhos: o Open
Insurance (fase 3, cotação e contratação), os sistemas de imobiliárias ligados à Porto e plataformas de terceiros que
cotem a fiança da Porto. Fiz cinco buscas.

**Resultado: continua sem API pública da Porto para fiança.** Apareceram duas pistas novas, ainda sem confirmação.

O que foi encontrado:

- **Open Insurance (OPIN), fase 3:**
  - A fase 3 prevê jornadas de cotação, contratação, endosso e aviso de sinistro iniciadas por terceiros autorizados.
  - Um boletim de 2024 cita os testes da jornada de cotação e contratação no ambiente simulado ("Mock Insurance").
  - O manual de escopo da SUSEP tem uma seção própria para o seguro fiança locatícia (3.2.4.1). Só li o
    sumário, não o conteúdo.
  - Não achei prova de que a Porto (ou outra seguradora) já ofereça a cotação de fiança por essa via.
  - Se oferecer, o portal teria de se credenciar como participante do OPIN (iniciador de serviço de seguro), um processo
    regulado e pesado. Para este projeto não é um atalho realista a curto prazo.
- **Nido (sistema de imobiliárias):**
  - A Porto comprou a Nido Tecnologia em 2022, uma empresa de CRM e ERP para imobiliárias, junto com o lançamento do
    Olho Mágico, a plataforma de anúncios de aluguel dela.
  - Na época, as matérias diziam que a fiança entraria nessa plataforma.
  - Indica que a Porto integra a fiança a sistemas próprios ou comprados, não por API aberta a corretoras.
  - Não confirmei se essa integração está no ar hoje.
- **Portal do Corretor:**
  - A análise cadastral passou a responder na hora no Portal do Corretor.
  - A mesma matéria repete que isso "poderá estar na imobiliária através de integração de sistemas com o corretor",
    sem detalhe técnico.
  - O credenciamento de parceiros é por formulário no Corretor Online (material de 2020).
- **Agregadores:**
  - Nenhum multicálculo de fiança com a Porto apareceu. A Agger cobre outros ramos. O multicotador do Sicredi é de
    condomínio (Allianz, HDI, Tokio). A Acoy reúne seguradoras para o seguro garantia, não para a fiança.
  - Um material de outra plataforma de fiança para imobiliárias diz que a parceria com o ERP da imobiliária é
    "essencial para integração via API". Ou seja, no mercado a integração costuma seguir o caminho ERP ↔
    seguradora, não corretora ↔ seguradora.

Fontes:

- https://revistaapolice.com.br/?p=76327
- https://corretoronlinenoticias.com.br/image/media/_03400/3423/original/passo_a_passo_-_formulrio_de_credenciamento_-.pdf
- https://br-openinsurance.github.io/areadesenvolvedor/files/OPIN_Guia_de_Experiencia_do_Usuario.pdf
- https://br-openinsurance.github.io/areadesenvolvedor/files/notifications/2024/report-card/Boletim_OPIN_B24-017.pdf
- https://www.gov.br/susep/pt-br/assuntos/open-insurance/arquivos/ManualdeEscopodeDadoseServicosv6.21.pdf/@@display-file/file
- https://startups.com.br/negocios/porto-seguro-entra-em-aluguel-e-competicao-aumenta-entre-proptechs/
- https://revistaapolice.com.br/2022/04/porto-aposta-no-mercado-de-locacao-e-lanca-portal-de-anuncios/
- https://monitormercantil.com.br/tres-perguntas-agger-e-a-plataforma-de-multicalculo-de-seguros/
- https://www.oliberal.com/estudio/sicredi-lanca-multicotador-para-seguros-de-condominio-1.1073366
- https://revistaapolice.com.br/2026/09/acoy-tecnologia-encurta-caminho-do-seguro-garantia/
- https://segimob.com/guias/Playbook-Comercial-Zurich-SegImob.pdf

Grau de confiança:

- **Médio** de que não há API pública nem agregador com a Porto.
- **Baixo** sobre o estado atual da integração Nido/Olho Mágico, porque as matérias são de 2022.
- **Baixo** sobre a fiança da Porto no OPIN fase 3, porque não li a seção do manual.
- As conclusões vêm de resumos de busca, não da leitura integral das fontes.

Próximo passo sugerido:

1. Na conversa com a Nona, além das perguntas de 01/12, perguntar:
   - se a Porto tem web service de fiança para corretoras com sistema próprio ou se a integração existe só pelo
     ERP da imobiliária (Nido ou parceiros);
   - se a cotação de fiança já está disponível na fase 3 do Open Insurance.
2. Se a resposta for "só portal", manter a Porto fora da cotação automática, com um atalho para o portal dela, e
   reavaliar quando houver API.
3. Em uma pesquisa futura, ler a seção 3.2.4.1 do manual de escopo do OPIN e as especificações da fase 3 no portal
   de desenvolvedor do OPIN para ver se há cotação de fiança padronizada.

## 15/12/2026 — Item 1.5 Junto Seguros: público da fiança (PF ou PJ) e acesso à API

Segunda pesquisa sobre a Junto. A primeira, de 02/12, achou indícios de uma API de fiança separada do conector MCP.
Desta vez o foco foi confirmar se o produto atende pessoa física e se há documentação ou cadastro público da API.
Foram três buscas.

**Resultado:**

- **Público do produto.** Há uma confirmação nova, de fonte jornalística, de que a fiança locatícia da Junto é só para
  empresas.
- **Documentação da API.** Continuo sem achar documentação técnica pública.

O que foi encontrado:

- **Só pessoa jurídica.** Matéria da Revista Apólice de maio de 2026: a Junto atua há quatro anos no segmento de fiança
  locatícia "voltado exclusivamente a clientes corporativos", com crescimento de quase 200% na carteira em um ano.
  - Outra matéria diz que a Junto deixou de exigir faturamento mínimo e passou a aceitar empresas de todos os portes.
  - A cotação, a negociação e a emissão são digitais.
  - Isso confirma a observação da pendência ("só faz pessoa jurídica").
- **API usada por corretores.** Matéria de 2026: cerca de 30% das apólices da Junto nascem de integrações via API,
  principalmente de corretores.
  - Os números são da companhia toda, sem separar garantia e fiança.
  - Mostram que a API é um canal comercial ativo e liberado a corretores.
- **Sem documentação pública.**
  - Nenhuma busca trouxe portal de desenvolvedor, catálogo de APIs, sandbox ou a página "API Junto Seguros" do site
    (só o título dela aparece).
  - A plataforma para assessorias (2025) fala em "integração com sistemas" para fiança e garantia, sem detalhe técnico.

Fontes:

- https://revistaapolice.com.br/2026/05/junto-seguros-apoia-corretores-que-desejam-atuar-em-seguro-garantia/
- https://legismap.com.br/conteudos/artigos-e-noticias/junto-seguros-amplia-atuacao-em-fianca-locaticia-e-atende-empresas-de-todos-os-portes-com-solucoes-modulares
- https://revistaapolice.com.br/2026/01/estamos-estruturados-para-um-novo-ciclo-do-mercado-em-2026-afirma-ceo-da-junto/
- https://revistaapolice.com.br/2026/06/junto-seguros-cresce-20-e-amplia-base-de-corretores/
- https://revistaapolice.com.br/2025/05/junto-seguros-lanca-plataforma-para-assessorias-e-reforca-foco-em-tecnologia/
- https://www.baguete.com.br/noticias/junto-seguros-novo-mercado-com-tecnologia-de-casa

Grau de confiança:

- **Médio-alto** de que a fiança da Junto é só para pessoa jurídica: duas matérias de 2026 dizem isso, mas não li as
  condições gerais registradas na SUSEP.
- **Médio** de que existe API de fiança liberada a corretores.
- **Nenhum dado confiável** sobre os endpoints ou sobre como pedir o acesso.

Próximo passo sugerido:

1. Ao falar com a Junto, perguntar:
   - qual API cota a modalidade 123 (Fiança Locatícia, grupo Financeiro);
   - se é a mesma usada pelos corretores integrados;
   - como obter as credenciais de homologação.
2. Decisão de produto para o portal. Hoje o pretendente é sempre pessoa física (CPF). Com a Junto só para empresas, há
   duas opções:
   - deixar a Junto fora das cotações de pretendente com CPF, mostrando-a como "não atende pessoa física" em vez de
     ERRO;
   - ou incluir no formulário o pretendente pessoa jurídica (CNPJ), o que vale também para as outras seguradoras que
     aceitam empresas.
3. Conferir nas condições gerais da Junto na SUSEP quem pode ser o locatário.

## 17/12/2026 — Item 1.4 Tokio Marine: documentação da API e alternativa por automação do portal

Segunda pesquisa sobre a Tokio. A de 03/12 confirmou que existe uma API de fiança, mas não achou o caminho do serviço.
Desta vez procurei três coisas: um portal de desenvolvedor, integrações com sistemas de imobiliárias e se automatizar
o portal do corretor (RPA) seria uma saída. Foram três buscas.

**Resultado:**

- **Caminho do serviço:** continuo sem achar nada público, nem endpoints nem processo de homologação.
- **Automação do portal:** achei uma restrição concreta que **descarta** usar robôs no portal do corretor.

O que foi encontrado:

- **Robôs proibidos no portal.**
  - O termo de aceite do corretor de 2025, no portal da Tokio, proíbe compartilhar a senha com terceiros, "bem como
    com aceleradores/Robôs de cálculo", sob pena de suspensão do acesso.
  - Ou seja, automatizar o Portal Nosso Corretor para cotar a fiança viola o termo e arrisca o acesso da corretora.
    Na Tokio, o único caminho é a API oficial.
- **Sem portal de desenvolvedor.**
  - Os canais digitais da Tokio para corretores são o Portal Nosso Corretor, o Brokertech (reformulado em 2023) e o
    aplicativo "Tokio Corretor".
  - Nenhum deles tem documentação aberta de API.
- **A API continua só anunciada.**
  - As matérias repetem a "integração via API e Web Service" para cotação e emissão em tempo real.
  - Uma matéria de abril de 2026 diz que a Tokio e o Porto Bank investem na integração com o mercado imobiliário, sem
    citar parceiros ou ERPs.
  - Nada sobre autenticação ou homologação.

Fontes:

- https://portal.tokiomarine.com.br/portal_static/manuais/pdf/TERMOS_DE_ACEITE_CORRETOR_2025_01.pdf
- https://revistaapolice.com.br/2023/11/tokio-marine-reformula-ferramenta-que-reune-solucoes-digitais-para-corretores/
- https://apps.apple.com/us/app/id6450320793
- https://revistaapolice.com.br/?p=122236
- https://revistaapolice.com.br/2025/06/expertise-tokio-marine-apresenta-novidades-no-seguro-imobiliario/
- https://cqcs.com.br/noticia/corretores-puxam-crescimento-do-seguro-fianca-que-avanca-com-forca-no-brasil/

Grau de confiança:

- **Alto** sobre a proibição de robôs: está no termo oficial de 2025. Só li o trecho que apareceu na busca; vale
  conferir se há versão mais nova.
- **Nenhuma informação confiável** sobre o caminho do serviço de fiança.

Próximo passo sugerido:

1. Manter o pedido ao comercial da Tokio:
   - a documentação da API e do Web Service de Aluguel/Fiança;
   - o contato do suporte de integração;
   - se a API está de volta.
2. Não considerar automação (RPA) do portal da Tokio como alternativa.
3. Ao falar com a Tokio, perguntar se a corretora precisa de um credenciamento próprio para usar a API, separado do
   acesso ao portal.

## 18/12/2026 — Seção 3: validar os prazos de retenção (hoje 5 anos)

Primeira pesquisa sobre este item. Objetivo: saber se os 5 anos de `RETENCAO_*_DIAS` têm base em norma do setor, para
levar ao encarregado de dados com fundamento. Foram cinco buscas, sem dados do projeto.

**Resultado:** os 5 anos batem com o **mínimo** da SUSEP para guarda de documentos das operações de seguro e de
intermediação, mas o prazo é contado do **fim do contrato**, e não da criação do registro. Para cotação que não virou
contrato, não achei regra específica: vale o princípio da necessidade da LGPD.

O que foi encontrado:

- **Circular SUSEP 605/2020** (em vigor desde 01/07/2020; revogou a Circular 74/1999):
  - prazo mínimo comum de **5 anos** para guarda de documentos de todas as operações supervisionadas, inclusive
    intermediação (corretoras), em papel ou digital;
  - contado a partir do ato, do término do contrato ou da sua extinção;
  - o prazo prescricional da pretensão do segurado ou de terceiros pode estender a obrigação;
  - documento digitalizado segue o mesmo prazo do original;
  - há uma proposta de alteração (quadro comparativo de 2026 de um escritório), sem confirmação de que foi aprovada.
- **Circular SUSEP 612/2020** (prevenção à lavagem de dinheiro): também exige guardar cadastros e registros de
  operações; não confirmei o prazo exato nas buscas (no mercado costuma ser 5 anos). Conferir no texto.
- **LGPD:** não fixa prazo. Manda guardar só pelo tempo necessário à finalidade, ressalvado o cumprimento de obrigação
  legal ou regulatória (art. 16). Nenhuma fonte oficial trata da cotação não contratada.
- **Prescrição:** a Lei 15.040/2024 (Marco Legal dos Seguros) entrou em vigor em 11/12/2025 e substituiu as regras de
  seguro do Código Civil (antes, 1 ano entre segurado e seguradora). Os novos prazos estão nos arts. 126 e 127 e
  chegam a 3 anos em alguns casos; ação de regresso da seguradora já teve prazo de 5 anos aplicado pelo STJ.
  Não conferi o texto da lei.

Fontes:

- https://www.demarest.com.br/circular-susep-no-605-2020-prazo-para-guarda-de-documentos-das-operacoes-de-seguro-cosseguro-resseguro-capitalizacao-retrocessao-previdencia-complementar-aberta-e-intermediacao/
- https://legismap.com.br/leis-e-normas/circular-susep-n-605-de-28-05-2020
- https://revistaapolice.com.br/2020/05/susep-publica-circular-sobre-guarda-de-documentos
- https://www.demarest.com.br/wp-content/uploads/2026/11/Quadro-Comparativo.pdf
- https://www.gov.br/susep/pt-br/media/arquivos-de-pldftp/CircularSUSEPn612de18deagostode2020.pdf
- https://confidata.com.br/blog/prazo-guarda-documentos-empresa-tabela-lgpd
- https://agenciagov.ebc.com.br/noticias/202512/lei-do-contrato-de-seguro-entra-em-vigor-trazendo-mais-clareza-e-seguranca-juridica-ao-mercado
- https://www.migalhas.com.br/depeso/440093/breve-analise-critica-das-regras-de-prescricao-na-nova-lei-de-seguros

Grau de confiança:

- **Alto** sobre o mínimo de 5 anos da Circular 605 e o início da contagem (várias fontes concordantes, incluindo o
  texto da norma). **Médio** sobre ela continuar sem alteração em 2026.
- **Baixo** sobre os prazos exatos da Lei 15.040 e da Circular 612: não li os textos.
- **Nenhuma informação confiável** sobre prazo específico para cotação não contratada.

Próximo passo sugerido (para levar ao encarregado de dados; não mexi no código):

1. Cotação **com apólice**: contar os 5 anos a partir do **fim da vigência** da apólice (ou do encerramento do
   último sinistro), e não da data da cotação. Hoje `services/retencao.py` conta da criação; vale revisar.
2. Cotação **sem contratação** (recusada, não aceita, abandonada): pedir ao encarregado um prazo menor, justificado
   pela finalidade (por exemplo, 6 a 12 meses para reaproveitar a análise), já que não há obrigação SUSEP.
3. Confirmar no site da SUSEP se a Circular 605 foi alterada e o prazo de guarda da Circular 612.
4. Conferir os arts. 126 e 127 da Lei 15.040/2024 para ver se algum prazo prescricional passa de 5 anos.

## 21/12/2026 — Item 1.2 Too Seguros: erro 401 "issuer is invalid" nas rotas de fiança e documentação pública

Segunda pesquisa sobre este item (a primeira foi em 04/12). Objetivo: entender o erro que a homologação devolve
nas rotas de proposta depois de o token ser emitido normalmente, e conferir se surgiu documentação pública da API.
Foram três buscas, sem dados do projeto.

**Resultado:** sobre a Too, **nada novo e nada confiável** (continua sem portal de desenvolvedor público e sem
menção a API de fiança). Sobre o erro, as fontes técnicas apontam para uma causa de configuração do lado de quem
publica a API, o que reforça que é assunto para o suporte da Too.

O que foi encontrado sobre o erro (genérico, de documentações de gateways e provedores de identidade):

- A mensagem "the issuer ... is invalid" significa que o campo `iss` do token não é o emissor em que a API confia.
  Causas comuns: o token veio de um servidor de autenticação diferente do configurado na API (outro ambiente,
  outro produto ou outro "tenant"), diferença de texto no endereço do emissor (barra no fim, domínio) ou emissor
  vazio na configuração da API.
- Depois do emissor, a segunda falha mais comum em tokens de `client_credentials` é a audiência: sem `aud`, o
  gateway confere o `client_id`, que precisa estar na lista de clientes autorizados daquela API.
- Há relatos de o mesmo erro aparecer de repente em integrações que funcionavam, por mudança no provedor.

O que foi encontrado sobre a Too:

- Só as condições gerais na SUSEP (versão de dezembro de 2025) e matérias antigas de divulgação do produto.
- Nenhum multicálculo ou plataforma imobiliária publica integração por API com a Too.

Fontes:

- https://docs.pingidentity.com/pingone/authorization_using_pingone_authorize/p1az_aam_troubleshooting_external_token_sources.html
- https://cloud.google.com/endpoints/docs/openapi/troubleshoot-jwt
- https://docs.aws.amazon.com/pt_br/apigateway/latest/developerguide/http-api-troubleshooting-jwt.html
- https://learn.microsoft.com/en-us/answers/questions/1697335/error-invalid-token-error-description-the-issuer-h
- https://devforum.okta.com/t/invalid-issuer-error-with-okta-token-generated/31205
- https://www2.susep.gov.br/safe/menumercado/REP2/Produto.aspx/DownloadConsultaPublica/483899

Grau de confiança:

- **Alto** sobre o significado geral do erro (várias documentações oficiais concordam).
- **Baixo** sobre a causa no caso da Too: é inferência; não sei qual gateway ela usa nem como a API de fiança está
  configurada. A conclusão vem dos resumos das buscas; as páginas não foram lidas na íntegra.
- **Nenhuma informação confiável** sobre documentação pública da API de fiança da Too.

Próximo passo sugerido (não mexi no código):

1. No chamado à Too, perguntar de forma direta: o token de `POST /authentication` da homologação vale para a API
   de Fiança V2? Qual emissor (`iss`) e qual audiência a API de fiança espera? O cliente de homologação está
   habilitado para o produto fiança? Existe outro endereço de autenticação para esse produto?
2. Se o token for um JWT, dá para ler localmente só os campos `iss` e `aud` (sem gravar nem registrar o token) e
   mandar esses dois valores no chamado. Isso encurta o diagnóstico do lado deles.
3. Vale lembrar no chamado que a resposta do token traz dois prazos de validade diferentes (`expiresIn` e
   `expires_in`); pode ser sinal de dois emissores atrás do mesmo endereço.

## 22/12/2026 — Seção 3: formas de pagamento da contratação (condições reais de cada seguradora)

Primeira pesquisa sobre este item. Objetivo: conferir a tabela da Porto Seguro que o portal já usa e procurar as
condições públicas das demais, para trocar a regra provisória (cartão, débito e boleto, à vista ou até 12x).
Foram três buscas e a leitura de duas páginas públicas da Porto, sem dados do projeto.

**Resultado:** a tabela da **Porto Seguro confere com a página oficial** de perguntas frequentes. Para **Pottencial,
Too e Tokio Marine não encontrei nada confiável e atual** sobre formas e parcelas.

Porto Seguro (página oficial "Como devo pagar o Porto Seguro Aluguel?", lida na íntegra):

- Débito em conta: à vista ou em até 12x sem juros.
- Boleto: à vista ou em 4x sem juros com 10% de desconto, ou de 5x a 12x sem juros.
- Cartão de Crédito Porto Seguro: até 10x sem juros com 10% de desconto, ou de 11x a 60x sem juros e sem
  comprometer o limite.
- Fatura mensal, só para imobiliárias cadastradas: até 59x sem juros e sem entrada; ou até 4x sem juros com 10% de
  desconto, ou de 5x a 60x sem juros e com entrada.
- É o mesmo conteúdo de `app/seguradoras/porto/pagamento.py`. A dúvida das faixas da fatura continua: a página
  repete a mesma redação, com faixas que se sobrepõem.
- Diferença em relação ao portal: a página lista também um item genérico de cartão de crédito ("em até 11x ou 60x
  sem juros e sem comprometimento do limite"), com redação confusa. Pode ser repetição do cartão Porto; o portal
  só oferece o cartão Porto.
- A página não diz se as condições mudam entre os planos (Tradicional e Essencial) nem cita parcela mínima.
- Uma matéria de junho de 2025 fala em até 30x sem juros no Fiança Locatícia, número diferente da página oficial.
  Pode ser de um plano específico; fica a página oficial como referência.

Demais seguradoras:

- **Tokio Marine:** só um material para corretores de 2021 cita cartão de crédito e até 60x sem juros. Antigo
  demais para usar. Há notícia de uma nova modalidade de pagamento em 2025, sem detalhes no resultado.
- **Too Seguros:** as condições gerais (dezembro de 2025) têm uma seção de pagamento de prêmios, mas o conteúdo
  não apareceu na busca; condições gerais não costumam trazer número de parcelas.
- **Pottencial:** nenhuma página pública sobre pagamento. O que o projeto já sabe pela API (formas no pedido de
  cotação e a fatura que só aceitou 12 parcelas no teste) continua sendo a melhor informação.

Fontes:

- https://www.portoseguro.com.br/faqs/como-devo-pagar-o-porto-seguro-aluguel
- https://www.portoseguro.com.br/consulta-de-clientes/parcelamento-seguro-fianca (sem conteúdo útil)
- https://revistaapolice.com.br/2025/06/porto-bank-aposta-no-avanco-do-seguro-fianca-e-amplia-atuacao/
- https://www.tokiomarine.com.br/wp-content/uploads/2021/05/e-book-seguros-para-locacao-052021v1.pdf
- https://www2.susep.gov.br/safe/menumercado/REP2/Produto.aspx/DownloadConsultaPublica/483899

Grau de confiança:

- **Alto** para a Porto: página oficial lida na íntegra, igual à tabela informada pela Fedcorp. Não sei a data de
  atualização da página.
- **Baixo** para a Tokio (material de 2021, só o resumo da busca).
- **Nenhuma informação confiável** para Pottencial e Too.

Próximo passo sugerido (não mexi no código):

1. Porto: manter a tabela atual. Levar à Nona duas perguntas: como ler as faixas da fatura mensal (59x sem
   entrada e 60x com entrada) e se cartão de outra bandeira é aceito.
2. Pottencial e Too: as condições vêm da própria API (a Too tem o passo de formas de pagamento depois da
   cotação). Quando as respostas reais chegarem, usar o que a API devolver no lugar da regra provisória.
3. Tokio: pedir a tabela de pagamento junto com a documentação da API; não usar o material de 2021.
