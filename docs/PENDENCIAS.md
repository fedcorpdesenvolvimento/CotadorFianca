# Fedcorp Fiança — Pendências

Atualizado em 28/12/2026. Marque com `[x]` o que for concluído e registre a data ao lado.

## 1. Conseguir as APIs das seguradoras

| # | Seguradora | Situação | Próximo passo |
| --- | --- | --- | --- |
| 1.1 | Pottencial | Cotação, consulta e reanálise funcionando na homologação (credenciais recebidas em 08/12/2026) | Programar as etapas seguintes (locador, plano, pagamento, biometria, proposta, emissão), repetir a conexão no Render e pedir as credenciais de produção. Depende de nós e da Pottencial |
| 1.2 | Too Seguros | Fiança V2 programada em 10/12/2026; credenciais de homologação em uso; o token é emitido, mas as rotas de proposta respondem 401 "issuer is invalid" (erro do lado da Too) | Abrir ou acompanhar o chamado no suporte da Too (perguntas abaixo); depois, os testes do guia (seção 12) e a contratação. Depende da Too |
| 1.3 | Porto Seguro | Sem API confirmada; aguardando tirar dúvidas com a Nona | Confirmar se há API de fiança ou só o portal do corretor. Depende da Porto |
| 1.4 | Tokio Marine | Sistema de API fora do ar; só o caminho do serviço de condomínio é conhecido | Continuar testando; conseguir o caminho do serviço de fiança e a documentação. Depende da Tokio |
| 1.5 | Junto Seguros | Conector conectado, mas a Fiança Locatícia (modalidade 123, grupo Financeiro) é recusada com "Domínio não permitido para esta modalidade" | A Junto indicar qual operação ou API cota essa modalidade e como o limite do tomador é liberado. Depende da Junto |

Sem confirmação até 28/12/2026: se o chamado da Too foi aberto e se houve resposta da Nona (Porto), da Tokio ou da Junto.

- [ ] 1.1 Pottencial
- [ ] 1.2 Too Seguros
- [ ] 1.3 Porto Seguro
- [ ] 1.4 Tokio Marine
- [ ] 1.5 Junto Seguros

Passos da Pottencial (1.1) quando as credenciais chegarem:

- [x] Criar a conexão Pottencial / Homologação da Peaga com client_id e client_secret — feito no
      computador local em 08/12/2026.
- [x] Testar a conexão (token e lista de planos) — 08/12/2026.
- [x] Ligar a Pottencial real (`SEGURADORAS_REAIS=POTTENCIAL`) e fazer cotações de teste — 08/12/2026:
      CPFs aprovados aceitos, CPF reprovado recusado, as demais seguradoras seguem simuladas.
- [ ] Repetir no Render: criar a mesma conexão em Cadastros > Corretoras (com os Extras do estipulante e da
      comissão por múltiplo) e conferir `SEGURADORAS_REAIS=POTTENCIAL` nas variáveis.
- [ ] Logotipo da Junto Seguros para os cards do resultado (pasta `app/static/img/seguradoras/`, arquivo
      `junto.png`; instruções no LEIA-ME). Porto, Too, Pottencial, Tokio e Allianz já estão lá (08/12/2026).
- [ ] PDF da cotação: mostrar as condições próprias de cada seguradora quando houver "Alterar e cotar"
      (hoje o PDF traz só as condições gerais da cotação).
- [ ] Decidir de onde vêm os valores pré-preenchidos do bloco "Dados exigidos pela Pottencial" da tela da
      cotação (corretora × administradora ou corretora × seguradora). Hoje os campos vêm em branco e, vazios,
      valem os Extras da conexão.
- [ ] Confirmar com a Pottencial: parcelas aceitas em cada forma de pagamento (com o estipulante de teste a
      fatura só aceitou 12; a fatura em 12 deu 502 após 62 s); se todo HTTP 422 é recusa cadastral; unidade do desconto e do agravo;
      validade do token; se o tempo de 40 a 52 s por cotação é normal; em produção, quem é o estipulante;
      onde a API devolve a franquia de cada cobertura; qual a comissão para o múltiplo 45.
- [ ] Programar as etapas seguintes: atualizar cotação (locador, plano e pagamento), biometria facial,
      carta de aprovação ou recusa, reanálise, proposta e emissão.

Perguntas para o chamado da Too (1.2), sobre o erro 401 "issuer is invalid" (28/12/2026):

- O token de `POST /authentication` da homologação vale para a API de Fiança V2?
- Qual emissor (`iss`) e qual audiência a API de fiança espera?
- O cliente de homologação está habilitado para o produto fiança? Há outro endereço de autenticação para ele?

Passos da Too (1.2), a retomar quando o erro 401 for resolvido:

- [ ] Cadastrar em Cadastros > Corretoras > Conexões: Too / Homologação, com Client ID e Client secret. A partir
      daí as cotações dessa corretora deixam de ser simuladas na Too. Se houver Assessor Digital, informar o
      X-Tenant no bloco "Só para a Too Seguros".
- [ ] Clicar em "Testar" na conexão: confere o token e uma leitura na API de fiança.
- [ ] Cotar em dia útil, entre 8h30 e 20h: CEP de SP ou MG aprova o crédito; CEP de PE reprova. Usar os CPFs de
      teste da Too e preencher o bloco "Dados exigidos pela Too".
- [ ] Conferir na primeira resposta real os pontos da seção 11 do guia (rota da situação, formato da comissão e das
      datas, formato da resposta da cotação). As opções já estão na tela da conexão.
- [ ] Programar a contratação na Too (atualizar proposta, PDF, transmitir) e o webhook; as chamadas já existem em
      `app/seguradoras/too/api.py`.
- [ ] Cadastrar a mesma conexão no Render.

Observações sobre a Junto (1.5), dos testes de 30/11/2026:

- O conector está conectado para a Peaga, e o portal já segue o fluxo tomador → limite → cotação.
- A cotação de Fiança Locatícia (modalidade 123) foi recusada com "Domínio não permitido para esta
  modalidade": ela pertence ao grupo "Financeiro" da Junto, e o conector só cota os grupos
  Tradicional, Judicial e Fiscal. Perguntar à Junto qual operação cota essa modalidade.
- Tomador novo é cadastrado sem limite e depende de análise da Junto. Perguntar como o limite é liberado.

## 2. Testar a integração com o Sistema de Sinistros, usando a Ramaj como exemplo

A chave de integração já foi criada no sistema de sinistros. O lado do portal de fiança já está
programado (entrada sem novo login, seção 6-F da documentação técnica); falta configurar e testar.

- [ ] Informar no `.env` o endereço do sistema de sinistros (`SINISTROS_BASE_URL`) e reiniciar o portal.
- [ ] Cadastrar a Ramaj como administradora no portal de fiança, se ainda não estiver.
- [ ] Colar a chave em Cadastros > Administradoras > Ramaj > "Sistema de sinistros".
- [ ] Criar um usuário de perfil Cliente da Ramaj, com o mesmo e-mail que ele tem no sistema de
      sinistros (ou marcar "Cria automaticamente o usuário" na chave).
- [ ] Entrar com esse usuário e abrir Sinistro > Cadastro de sinistro, Consultar sinistros e Painel.
- [ ] Conferir os casos de falha: usuário sem cadastro no sistema de sinistros e chave desativada.
- [ ] Conferir no sistema de sinistros se a chave está restrita à Ramaj e com "Permite emitir links
      de entrada sem login" marcado.

## 3. Outras pendências já conhecidas

Levantadas durante o desenvolvimento; não fazem parte da lista acima.

- [x] Configurar o provedor de e-mail no Render (`BREVO_API_KEY`, `MAIL_FROM`, `APP_BASE_URL`) — feito em
      01/12/2026; a equipe de fiança confirmou o recebimento do e-mail de contratação enviado pela homologação.
- [ ] Conferir SPF/DKIM/DMARC do domínio remetente, para os e-mails não caírem em spam.
- [ ] Configurar o e-mail também no computador local, se for preciso testar envio fora do Render
      (sem as variáveis, o ambiente local fica em simulação).
- [ ] Validar com o encarregado de dados os prazos de retenção (hoje 5 anos).
- [ ] Adotar migrações de banco (Alembic) antes de entrarem dados reais.
- [ ] Definir o layout do arquivo de baixa de parcelas e a consulta de pagamentos nas seguradoras
      (hoje a baixa é manual).
- [ ] Decidir se as telas locais de sinistro saem do portal quando a integração com o sistema de
      sinistros estiver validada.
- [ ] Colocar o logo da Fedcorp no PDF da cotação.
- [ ] Formas de pagamento da contratação: hoje valem a regra provisória (cartão, débito em conta e boleto,
      à vista ou em até 12 vezes) e a tabela da Porto Seguro. Ajustar quando as APIs informarem as condições
      reais; confirmar com a Porto as faixas da fatura mensal.
- [x] Publicar no Render — no ar em https://cotadorfianca.onrender.com (01/12/2026).
- [ ] No Render: conferir `DATABASE_URL` (Postgres) e `SESSION_HTTPS_ONLY=true` (`APP_BASE_URL` já está), e cadastrar
      de novo corretora, administradoras, usuários, conexões das seguradoras e a chave de sinistros
      (o banco de lá começa vazio e a `FERNET_KEY` é outra).
