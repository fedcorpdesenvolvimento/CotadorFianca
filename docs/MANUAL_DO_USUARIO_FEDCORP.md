# Fedcorp Fiança — Manual do Usuário (perfil Usuário Fedcorp)

| Item | Descrição |
| --- | --- |
| Versão | 10/12/2026 |
| Público | Operadores da Fedcorp (perfil "Usuário Fedcorp") |
| Sistema | Portal Fedcorp Fiança: cotação de seguro fiança locatícia em várias seguradoras ao mesmo tempo |

Este manual explica, passo a passo, tudo o que o Usuário Fedcorp faz no portal: entrar, cotar, acompanhar as
respostas das seguradoras, gerar o PDF, registrar a contratação, registrar a apólice emitida, acompanhar
vencimentos, cadastrar sinistros e consultar relatórios e cadastros. Ele vale para o perfil Usuário Fedcorp.
Os perfis Administrador, Financeiro e Cliente têm telas a mais ou a menos e não são tratados aqui.

> **Atenção:** enquanto aparecer no alto da tela a faixa amarela **"Modo de teste: as respostas das seguradoras
> são SIMULADAS"**, nenhum valor mostrado é oferta real de seguradora. Use esse período para treinar.

[TOC]

## Visão geral

### Para que serve o portal

O portal recebe um pedido de seguro fiança locatícia e o envia, de uma vez, a várias seguradoras (Porto Seguro,
Too Seguros, Pottencial, Tokio Marine, Junto Seguros e Allianz). Cada seguradora responde no seu tempo. O portal
mostra as respostas lado a lado, gera um PDF comparativo, guarda os documentos e acompanha a cotação até a
apólice e a renovação.

### O caminho de uma cotação

1. **Nova cotação**: você preenche os dados do pretendente, do imóvel, do contrato e dos valores.
2. **Resultado**: cada seguradora aparece num card (Aceita, Recusada, Em análise ou Erro).
3. **Ajustes**: se preciso, use "Alterar e cotar" para mudar as condições de uma seguradora só.
4. **PDF**: marque as seguradoras que aceitaram e gere o PDF para a imobiliária.
5. **Contratação**: escolhida a seguradora, informe o pagamento e os dados do proprietário. A equipe de fiança
   recebe um e-mail.
6. **Apólice**: quando a seguradora emitir, registre a apólice na tela da cotação e anexe o documento.
7. **Acompanhamento**: vencimentos, renovação ou declaração de não renovação, e sinistros.

### O que o Usuário Fedcorp pode e não pode fazer

| Área | O que você pode fazer |
| --- | --- |
| Fiança locatícia | Tudo: cotar para qualquer administradora e corretora, consultar, gerar PDF, contratar, anexar documentos, registrar a apólice emitida |
| Cadastros | Só consultar as listas de Administradoras, Corretoras, Corretores e Gerentes comerciais. Não há botão de editar nem de incluir |
| Relatórios | Apólices a vencer, Produção e Comissão dos gerentes |
| Sinistro | Cadastrar e consultar sinistros e atualizar a situação e o número do sinistro na seguradora |
| Financeiro | Sem acesso (contas a pagar, parcelas, baixas, quitação, renovação) |
| Administrativo | Sem acesso (auditoria, fila de e-mails) |
| Conexões e usuários | Sem acesso (credenciais das seguradoras, cadastro de usuários e de seguradoras) |

Na tela da cotação você **não vê** os percentuais de comissão nem os corretores vinculados à cotação. No bloco
da Pottencial você não vê o campo de comissão. Se tentar abrir uma área sem acesso, aparece "Erro 403 — Acesso
não permitido para o seu perfil".

> **Atenção:** os relatórios "Produção" e "Comissão dos gerentes" e as listas de cadastro mostram valores e
> percentuais de comissão. São informações internas: não as repasse a imobiliárias nem a pretendentes.

## Acesso ao sistema

### Entrar

![Tela de login](img/login.png)

1. Abra o endereço do portal no navegador.
2. Em **E-mail**, digite o e-mail do seu usuário.
3. Em **Senha**, digite a sua senha. Para conferir o que digitou, clique no **olho** à direita do campo. Clique
   de novo para esconder.
4. Clique em **Entrar**.

Depois de entrar, o topo da tela mostra o seu nome e o perfil "Usuário Fedcorp".

### Primeiro acesso

1. Quando o administrador cadastra você, chega um e-mail com o endereço do portal, o seu login e um link para
   **definir a sua senha**.
2. O link vale **48 horas** e só pode ser usado uma vez.
3. Na tela "Nova senha", digite a senha duas vezes (mínimo de **8 caracteres**) e clique em **Salvar nova senha**.
4. Entre com o e-mail e a nova senha.

A senha nunca é enviada por e-mail. Se o link vencer, use "Esqueci minha senha".

### Esqueci minha senha

1. Na tela de login, clique em **Esqueci minha senha**.
2. Digite o seu e-mail e clique em **Enviar link**.
3. A tela responde sempre a mesma coisa: "Se o e-mail estiver cadastrado, enviaremos em instantes um link...".
4. Abra o e-mail e clique no link. Ele vale **1 hora** e só pode ser usado uma vez.
5. Defina a nova senha (mínimo de 8 caracteres, digitada duas vezes).

> **Dica:** não chegou? Confira a caixa de spam. Pedidos repetidos têm limite: um e-mail a cada 2 minutos e no
> máximo 3 por hora para o mesmo endereço. Depois de 5 pedidos em 15 minutos do mesmo computador, a tela pede
> para aguardar 15 minutos.

Ao trocar a senha, todas as sessões abertas com a senha antiga são encerradas, em qualquer computador.

### Bloqueio por senha errada

- Três senhas erradas seguidas, do mesmo computador ou rede, **bloqueiam o usuário ali por 10 minutos**. A
  mensagem é "Acesso bloqueado por 10 minutos após 3 tentativas inválidas. Aguarde ou redefina a senha." e o
  dono da conta recebe um aviso por e-mail. De outro lugar, o dono continua entrando.
- Dez senhas erradas a partir da mesma rede, em qualquer conta, **bloqueiam a rede por 30 minutos** no login e
  no "Esqueci minha senha". A equipe de TI e os administradores recebem um alerta. Num escritório, isso atinge
  todos os colegas da mesma rede; quem já está logado continua trabalhando.
- Dez erros seguidos na mesma conta, de lugares diferentes, **bloqueiam a conta inteira por 10 minutos**.
- Para liberar antes: redefina a senha por "Esqueci minha senha" ou peça a um administrador para desbloquear.
- Para e-mail errado ou senha errada a mensagem é a mesma ("E-mail ou senha inválidos."). Isso é proposital.

### Sair

Clique em **Sair**, no canto superior direito. Sempre saia ao terminar, principalmente em computador
compartilhado. A sessão também termina sozinha cerca de 10 horas depois do login.

## Tela inicial (painel)

![Painel inicial](img/painel.png)

A tela inicial ("Olá, seu nome") mostra as 500 cotações mais recentes de todas as administradoras.

### Cartões de situação

Cada cartão mostra quantas cotações estão naquela situação. Clique num cartão para ver só aquela situação.
Clique de novo para voltar a ver todas.

| Situação | Significado |
| --- | --- |
| Orçamento solicitado | Ainda sem resposta útil das seguradoras (processando ou só erros) |
| Em análise na seguradora | Alguma seguradora ficou de responder depois |
| Aprovado | Ao menos uma seguradora aceitou e a apólice ainda não foi registrada |
| Recusado | As seguradoras que responderam recusaram |
| Vigente | Há apólice registrada dentro da vigência |
| Vencido | A vigência da apólice terminou |

### Lista de cotações

| Coluna | O que mostra |
| --- | --- |
| Pretendente | Nome (link para a cotação), documento e número da cotação (ex.: COT-2026-000123) |
| Imobiliária | Administradora da cotação |
| Status | Situação, na cor do cartão |
| Dt. última atualização | Data da última resposta de seguradora ou da apólice |
| Pendências | Quantidade de pendências; passe o mouse ou leia o texto abaixo do número |
| Dias p/ venc. | Dias até o fim da vigência da apólice ou até a cotação aprovada perder a validade. Em vermelho, "vencido há N" |
| Ações | Ícones descritos abaixo |

Pendências possíveis: "Seguradora: aguardando resposta", "Seguradora: erro na consulta", "Apólice ainda não
registrada", "Contratação solicitada: falta registrar a apólice" e "Apólice vencida sem renovação".

**Ícones da coluna Ações:**

- **Prancheta**: abre "Visualizar proposta" numa janela, sem sair do painel.
- **Olho**: abre a cotação.
- **Escudo** (só com apólice): abre o cadastro de sinistro já com a apólice escolhida.
- **opções**: "Anexos" (leva aos documentos da cotação) e "Observações" (lê e altera o texto livre da cotação
  numa janela).

**Outros recursos do painel:**

- **Filtrar nos resultados**: procura por nome, documento, imobiliária ou número da cotação, sem acento.
- **Atualizar**: recarrega o painel. Entre parênteses aparece quantas respostas de seguradora estão em espera.
- **+ Nova cotação**: abre o formulário de cotação.

### Menu lateral

O menu fica à esquerda, em grupos que abrem ao clicar. O grupo da tela atual já vem aberto.

| Grupo | Itens para o Usuário Fedcorp |
| --- | --- |
| Início | Painel inicial |
| Fiança locatícia | Nova cotação, Consultar cotações, Documentos, Novidades |
| Cadastros | Administradoras, Corretoras, Corretores, Gerentes comerciais (só consulta) |
| Relatórios | Apólices a vencer, Produção, Comissão dos gerentes |
| Sinistro | Cadastro de sinistro, Consultar sinistros e, se configurado, Sistema de sinistros (login) |

### Sino de novidades

O **sino** no topo avisa quando uma seguradora responde depois (por exemplo, depois de uma análise de crédito)
ou quando o prazo de espera acaba sem resposta.

- O número vermelho mostra os avisos não lidos. Ele se atualiza sozinho a cada minuto.
- Clique no sino (ou em Fiança locatícia > **Novidades**) para ver a lista. Abrir a lista marca tudo como lido.
- Cada aviso tem o botão **Abrir cotação**.
- O aviso traz só o número da cotação, a seguradora e a situação, nunca dados pessoais.

> **Atenção:** o sino avisa apenas **quem criou a cotação**. Se você acompanha uma cotação criada por outro
> colega, confira o painel e o botão "Atualizar".

## Nova cotação

Menu **Fiança locatícia > Nova cotação**, ou o botão **+ Nova cotação** no painel.

![Formulário de nova cotação](img/nova_cotacao.png)

Campos com asterisco (*) são obrigatórios. Se algo estiver errado, a tela volta com o aviso "Corrija os campos
destacados (N)" e a mensagem embaixo de cada campo.

### Administradora e corretora

| Campo | Regra |
| --- | --- |
| Administradora * | Escolha a imobiliária cliente. Só aparecem administradoras ativas |
| Corretora * | Escolha a corretora titular das conexões com as seguradoras. Só aparecem corretoras ativas |

A corretora define com quais credenciais o portal fala com cada seguradora. Na dúvida, use a corretora padrão
da administradora (veja em Cadastros > Administradoras).

### Pretendente (locatário)

| Campo | Regra |
| --- | --- |
| CPF ou CNPJ * | Dígito verificador conferido. Digite só os números; a máscara é aplicada sozinha |
| Nome completo / razão social * | Mínimo de 3 caracteres |
| Telefone * | Com DDD: 10 ou 11 dígitos |
| E-mail * | Formato válido de e-mail |

**Consulta automática (BigData).** Se a administradora escolhida tiver a consulta automática liberada no
cadastro, ao sair do campo CPF/CNPJ o portal:

- preenche o **nome** (ou a razão social), se o campo estiver vazio;
- mostra abaixo a **situação do documento na Receita** (ex.: "Situação do CPF na Receita: ...").

Sem a liberação, ou se o documento não for encontrado, preencha o nome à mão. Cada consulta fica registrada
com o documento mascarado. Há limite de 60 consultas por usuário por hora.

> **Dica:** escolha a administradora **antes** de digitar o CPF/CNPJ. A consulta automática depende da
> administradora selecionada.

### Endereço do imóvel em análise

| Campo | Regra |
| --- | --- |
| CEP * | 8 dígitos. Ao sair do campo, logradouro, bairro, cidade e UF são preenchidos (ViaCEP) |
| Logradouro * | Obrigatório |
| Número * | Obrigatório |
| Finalidade * | Residencial ou Comercial |
| Complemento | Opcional |
| Bairro * | Obrigatório |
| Cidade * | Obrigatório |
| UF * | Escolha na lista |

O preenchimento pelo CEP só ocupa campos vazios. Se o ViaCEP não responder e a administradora tiver a consulta
automática, o portal tenta preencher ao menos cidade e UF. Confira sempre e complete número e complemento.

### Contrato

| Campo | Regra |
| --- | --- |
| Vigência (meses) * | De 1 a 60. O formulário já vem com 30 |
| Início da vigência * | Data válida. Vem com a data de hoje |
| Índice de reajuste * | IGP-M, IGP-DI, IPC, IPCA, INPC, ICV, SALMIN, TJSP, IVAR, INCC ou IPC-FGV. Vem com IGP-M |

### Garantia e condições comerciais

| Campo | Regra |
| --- | --- |
| Múltiplo da garantia | 12, 15, 18, 24, 30 ou 45 vezes o valor mensal. Padrão: 30 |
| Desconto (%) | De 0 a 100. Opcional |
| Agravo (%) | De 0 a 100. Opcional |
| O locatário já ocupa o imóvel | Marque se o locatário já mora ou funciona no imóvel |

- Informe **desconto ou agravo, nunca os dois**. Com os dois preenchidos, a tela recusa: "Informe desconto ou
  agravo, nunca os dois."
- Com os dois em branco, vale o desconto cadastrado para cada seguradora.
- Percentuais aceitam vírgula (ex.: 5,50).

### Valores mensais da locação

| Campo | Regra |
| --- | --- |
| Aluguel * | Maior que zero |
| Condomínio, IPTU, Água, Energia, Gás canalizado | Opcionais. Em branco valem zero |

O **Total mensal** é somado na tela enquanto você digita.

### Coberturas opcionais

A cobertura básica (aluguel e encargos) está sempre incluída. Marque, se for o caso:

- Danos ao imóvel;
- Multa contratual (rescisória);
- Pintura interna.

### Seguradoras a consultar

![Seguradoras e blocos próprios](img/nova_cotacao_seguradoras.png)

Todas vêm marcadas. Desmarque as que não devem ser consultadas. É preciso deixar ao menos uma.

- **Junto Seguros** só atende **pessoa jurídica**. Com CPF ela fica desabilitada na tela. Se chegar a ser
  enviada com CPF, o portal não a consulta e avisa: "Junto Seguros não foi consultada: só atende pessoa jurídica."
- **Too Seguros** só cota **pessoa física**. Com CNPJ, o card da Too volta como Recusada com esse motivo.

### Observações

Texto livre que acompanha a cotação. Pode ser lido e alterado depois, pelo painel (opções > Observações).

> **Atenção:** não escreva senhas, números de documentos de terceiros nem dados de saúde nas observações.

### Dados exigidos pela Too

Este bloco aparece no fim da tela **só com a Too marcada**. A Too analisa o crédito do pretendente antes de
cotar e pede estes dados na ficha.

| Campo | Regra |
| --- | --- |
| Data de nascimento | O pretendente deve ter 18 anos ou mais |
| Renda mensal (R$) | Maior que zero |
| Vínculo empregatício | CLT, Autônomo, Empresário, Funcionário público, Aposentado, Renda de aluguel ou Estudante |
| Profissão | Até 40 caracteres |

Na tela os campos são opcionais. Na cotação simulada eles não são usados. Na integração real, **sem eles a Too
não cota**: o card da Too mostra o que falta e você completa em "Alterar e cotar".

### Dados exigidos pela Pottencial

Este bloco aparece no fim da tela **só com a Pottencial marcada**. Tudo é opcional: em branco, vale o que está
cadastrado na conexão da corretora com a Pottencial.

| Campo | Regra |
| --- | --- |
| Estipulante (CNPJ) | CNPJ válido. Em branco: o da conexão |
| Forma de pagamento | Boleto, Fatura ou Débito em conta. Em branco: o da conexão (padrão: boleto) |
| Parcelas | De 1 a 12 |
| Múltiplo: Danos ao imóvel | De 1 a 60. Padrão 6. Só vale com a cobertura de danos marcada |
| Múltiplo: Multa por rescisão | De 1 a 60. Padrão 3. Só vale com a cobertura de multa marcada |
| Múltiplo: Pintura | De 1 a 60. Padrão 3. Só vale com a cobertura de pintura marcada |
| Cobertura nacional | Marque se a cotação deve ter cobertura nacional |

Os múltiplos de danos, multa e pintura multiplicam o valor do aluguel. O campo de comissão da corretora não
aparece para o Usuário Fedcorp: vale o que está cadastrado.

### Enviar a cotação

1. Clique em **Enviar cotação**.
2. A tela fica coberta pelo **símbolo da Fedcorp girando**, com a frase "Consultando as seguradoras..." e o
   **tempo decorrido** em segundos.
3. **Não feche nem recarregue a página.** Algumas seguradoras levam até 1 minuto. A Pottencial leva cerca de
   40 a 50 segundos.
4. Ao terminar, abre a tela da cotação com a mensagem "Cotação COT-... processada: N de M seguradora(s)
   aceitaram."

> **Dica:** a camada que cobre a tela também evita o clique duplo. Não clique de novo em "Enviar cotação".

## Resultado da cotação (cards)

![Resultado em cards](img/resultado_cards.png)

A tela da cotação mostra no alto o número (ex.: COT-2026-000123) e uma etiqueta com a situação do
processamento: **Processando**, **Concluida** (todas responderam), **Parcial** (alguma falhou) ou **Erro**.

### Cards das seguradoras

Cada seguradora aparece num **card**. As aceitas vêm primeiro, da menor para a maior pelo prêmio mensal.

Cada card mostra, de cima para baixo:

- caixa para incluir a seguradora no PDF (só nas aceitas; já vem marcada);
- logotipo da seguradora (ou as iniciais, se não houver logotipo);
- etiqueta da situação;
- nome da seguradora e, quando for o caso, a etiqueta **simulado**;
- valores (nas aceitas) ou um quadro com a situação (nas não aceitas);
- número do protocolo na seguradora ("Nº ...");
- "Condições próprias", se a seguradora tiver ajustes feitos em "Alterar e cotar";
- botões de ação;
- mensagens da seguradora (alertas, motivo da recusa, situação da análise ou detalhes do erro).

### Situações do card

| Situação | O que significa | O que fazer |
| --- | --- | --- |
| **Aceita** | A seguradora ofereceu o seguro | Confira os valores, inclua no PDF e, escolhida, clique em Contratar |
| **Recusada** | "Não aceita: recusada pela seguradora" | Leia o "Motivo da recusa". Se for condição (múltiplo, cobertura, desconto), use "Alterar e cotar de novo" |
| **Em análise** | "Ainda não aceita: em análise". A seguradora responde depois | Aguarde. O portal consulta sozinho e avisa no sino |
| **Erro** | "Não aceita: erro na consulta". Falha na seguradora ou na conexão | Leia "Detalhes do erro". Use "Reprocessar seguradoras com erro" ou "Alterar e cotar de novo" |

A etiqueta **simulado** indica resposta do simulador: os valores servem só para treinar e testar o fluxo.

### Valores do card aceito

| Valor | Significado |
| --- | --- |
| Prêmio mensal | Valor do seguro por mês |
| Total | Prêmio total da vigência |
| Em até Nx | Parcelamento máximo informado pela seguradora ("Parcelas na contratação" quando ela não informou) |
| LMI total | Soma dos limites máximos de indenização das coberturas |
| Validade N dias | Prazo de validade da cotação, quando a seguradora informa |

Nos cards aceitos as mensagens ficam recolhidas em "Ver alertas da seguradora". Abra sempre: ali aparecem
avisos importantes, como a necessidade de biometria.

### Botões do card

| Botão | Onde aparece | O que faz |
| --- | --- | --- |
| Alterar e cotar | Cards aceitos | Muda as condições só desta seguradora e cota de novo |
| Alterar e cotar de novo | Cards não aceitos (em destaque) | Mesmo recurso; uma recusa por condição pode virar aceite |
| Contratar | Cards aceitos | Abre a tela de contratação com esta seguradora |
| Contratação solicitada | Card da seguradora escolhida | Abre a contratação para conferir ou alterar |
| Proposta da seguradora (PDF) | Cards aceitos de resposta real (não aparece nas simuladas) | Baixa o documento que a própria seguradora disponibiliza (na Pottencial, a minuta da cotação enquanto não há proposta; na Too, o PDF da cotação com o link da biometria). O portal não cria esse documento: se a seguradora ainda não o disponibilizou, aparece um aviso. Uma cópia fica em Documentos |

Os botões somem quando a cotação já tem apólice registrada ou teve os dados pessoais excluídos. No card com
contratação solicitada, "Alterar e cotar" não aparece: altere a contratação em vez de cotar de novo.

### Botões do alto da tela

- **Reprocessar seguradoras com erro**: só aparece se alguma seguradora deu Erro. Envia de novo o pedido a
  todas as que deram erro.
- **Visualizar proposta**: abre a consulta completa da cotação.
- **Voltar**: volta para a lista de cotações.

### Demais blocos da tela da cotação

| Bloco | O que mostra |
| --- | --- |
| Contratação solicitada | Só depois da contratação: seguradora, pagamento escolhido e dados do proprietário |
| Pretendente e imóvel | Nome, documento, telefone, e-mail, endereço, finalidade, administradora, corretora, quem criou e quando |
| Contrato e valores | Vigência, reajuste, valores mensais, total mensal, garantia, desconto ou agravo, opcionais e observações |
| Apólice | Registro da apólice emitida (veja "Registrar a apólice emitida") |
| Documentos | PDFs gerados e anexos, com download, e o formulário para anexar |

### Consulta periódica (respostas que chegam depois)

Quando uma seguradora fica de responder depois, o card mostra "Em análise" e, em "Situação da análise", a
**data da próxima consulta automática** e quantas consultas já foram feitas.

- O portal pergunta de novo à seguradora, sozinho, em intervalos (padrão: a cada 30 minutos).
- Quando a situação muda, o card é atualizado e quem criou a cotação recebe um aviso no sino.
- Se a seguradora não decidir dentro do prazo de espera (padrão: 7 dias), o portal encerra a espera, registra
  "Prazo de espera esgotado sem resposta definitiva" e avisa no sino.

> **Atenção:** a consulta periódica só roda com o sistema no ar. No ambiente de testes, o sistema pode "dormir"
> sem uso e a consulta atrasa até o próximo acesso.

### Particularidades de cada seguradora

**Pottencial**

- A cotação leva cerca de **40 a 50 segundos**. Aguarde sem fechar a página.
- A cotação é sempre no plano tradicional.
- Aceita os múltiplos 12, 15, 18, 24, 30 e 45.
- Não aceita desconto e agravo juntos.
- Recusa na análise cadastral chega como Recusada, sem motivo: "Não aprovada pela Pottencial na análise
  cadastral (a seguradora não informa o motivo)."
- "Pré-aprovada: falta a biometria facial do locatário." significa que o locatário precisa fazer a biometria
  antes da contratação.
- Situações intermediárias aparecem como Em análise ("Em análise pela subscrição da Pottencial", "Pendente na
  subscrição da Pottencial") e são consultadas de novo sozinhas.

**Too Seguros**

- A Too **analisa o crédito primeiro** e só depois cota. Por isso exige o bloco "Dados exigidos pela Too".
- Se a análise automática responder em poucos segundos, a cotação já aparece no card.
- Se cair na **mesa de crédito**, o card fica "Em análise". A mesa responde em **até 2 horas úteis**; o portal
  consulta sozinho e avisa no sino.
- "Análise pendenciada pela mesa de crédito da Too": a Too pediu um documento. Envie à Too o que ela pediu; o
  portal continua acompanhando.
- Crédito **pré-aprovado** traz o aviso de que o locatário precisa fazer a **biometria facial** antes de
  contratar (link único, válido por 30 dias, no PDF da cotação da Too).
- Crédito reprovado traz "Dá para pedir reanálise à Too (até 2 vezes)."
- Regras da Too que geram Recusada na hora: só pessoa física; contrato de 4 a 60 meses; garantia de 12, 15, 18,
  24 ou 30 vezes (45 não); aluguel de pelo menos R$ 200,00; aluguel mais encargos até R$ 24.999,00; cada
  encargo informado de pelo menos R$ 15,00; índices aceitos IGP-M, IGP-DI, IPCA, INPC, ICV, SALMIN, TJSP e IVAR.
- A **homologação** (ambiente de testes) da Too só funciona de **segunda a sexta, das 8h30 às 20h** (Brasília).
  Fora desse horário, o card da Too pode voltar com Erro.
- Enquanto a corretora não tiver as credenciais da Too cadastradas, a Too responde de forma simulada.

**Junto Seguros**

- Só atende **pessoa jurídica** (CNPJ).
- Hoje a Junto ainda não cota fiança locatícia pelo conector. O card informa: "A Junto não cota Fiança
  Locatícia por este conector... Aguardando a Junto informar a operação correta."

**Porto Seguro, Tokio Marine e Allianz**

- Integração real ainda pendente. Fora do modo de teste, o card dessas seguradoras volta com Erro e uma
  mensagem clara, sem atrapalhar as demais.

## Alterar e cotar (condições de uma seguradora)

![Alterar e cotar](img/alterar_cotar.png)

Use quando quiser mudar as condições **só de uma seguradora**, sem refazer a cotação inteira.

1. No card da seguradora, clique em **Alterar e cotar** (ou **Alterar e cotar de novo**).
2. Na tela "Alterar e cotar de novo · Seguradora", ajuste o que precisar:
   - múltiplo da garantia (a opção da cotação vem marcada com "(cotação)");
   - desconto ou agravo (nunca os dois);
   - "O locatário já ocupa o imóvel";
   - coberturas opcionais;
   - na Pottencial, o bloco "Dados exigidos pela Pottencial";
   - na Too, o bloco "Dados exigidos pela Too".
3. Clique em **Salvar e cotar [seguradora] de novo**.
4. Aguarde a animação ("Cotando ... de novo...").
5. A tela volta ao card daquela seguradora com a mensagem "[Seguradora] cotada de novo: [situação]".

Regras:

- Pretendente, imóvel, vigência e valores da locação **não mudam** aqui. Para mudá-los, faça uma nova cotação.
- Só aquela seguradora é cotada de novo. A resposta anterior dela é substituída. As demais não mudam.
- O card passa a mostrar "Condições próprias: ..." com o que foi alterado.
- Para desfazer, abra de novo a tela e clique em **Voltar às condições da cotação e cotar**.
- Numa seguradora real, cada nova cotação cria outra cotação no sistema da seguradora.

Não é possível usar "Alterar e cotar" quando:

- já há contratação solicitada com aquela seguradora (altere a contratação);
- a cotação já tem apólice registrada;
- os dados pessoais da cotação foram excluídos.

> **Dica:** o PDF da cotação mostra as condições gerais da cotação, não os ajustes de cada seguradora. Se
> alterou condições, informe isso à imobiliária junto com o PDF.

## PDF da cotação

1. Na tela da cotação, deixe marcada a caixa no canto de cada card **aceito** que deve entrar no PDF.
   Desmarque as que não devem entrar.
2. A opção **"Listar também as demais seguradoras consultadas"** vem marcada. Desmarque se não quiser a lista
   das outras seguradoras no PDF.
3. Clique em **Gerar PDF com as seguradoras marcadas**.
4. O download começa na hora. O PDF também fica guardado em Documentos.

Sem nenhuma aceita marcada, a tela avisa: "Selecione ao menos uma seguradora que aceitou a cotação." Se nenhuma
seguradora aceitou, não há PDF.

### O que o PDF contém

| Parte | Conteúdo |
| --- | --- |
| Cabeçalho | "Cotação de Seguro Fiança Locatícia", número, data e hora de emissão, validade (a menor entre as seguradoras escolhidas; 30 dias se nenhuma informar) e quem emitiu |
| Aviso de teste | "AMBIENTE DE TESTE: esta cotação contém valores SIMULADOS", quando houver resposta simulada |
| Administradora e corretora | Nomes e contatos |
| Pretendente | Nome, documento, telefone e e-mail |
| Imóvel em análise | Endereço e finalidade |
| Contrato de locação | Vigência, início, término e índice de reajuste |
| Composição mensal | Cada valor mensal e o total |
| Coberturas solicitadas | Básica e opcionais |
| Propostas das seguradoras | Comparativo: prêmio mensal, prêmio total, parcelas, LMI total e protocolo, do menor para o maior prêmio |
| Coberturas e limites | Para cada seguradora escolhida, as coberturas e o LMI de cada uma |
| Demais seguradoras consultadas | As outras e a situação delas (se a opção estiver marcada) |
| Condições importantes | A cotação não garante a contratação; valores podem mudar se os dados divergirem; definição de LMI; base de cálculo |

O nome do arquivo segue o padrão `COT-2026-000123_20261210.pdf` (número da cotação e data).

## Contratação

![Tela de contratação](img/contratacao.png)

A contratação é a segunda tela do fluxo. Ela registra a seguradora escolhida, o pagamento e os dados do
proprietário do imóvel (locador). Só seguradoras que **aceitaram** podem ser contratadas.

### Solicitar a contratação

1. Na tela da cotação, clique em **Contratar** no card da seguradora escolhida.
2. Confira o quadro "Seguradora e cotação escolhidas": seguradora, prêmio total, prêmio mensal, garantia total
   (LMI), pretendente, documento e imóvel. Se houver outra aceita, o link "Outra seguradora" troca a escolha.
3. Em **Pagamento**, escolha numa única lista a forma e o parcelamento. Cada opção mostra o valor estimado da
   parcela.
4. Preencha os dados do **proprietário** e o **endereço do proprietário** (tabela abaixo).
5. Clique em **Solicitar contratação**.
6. A tela volta para a cotação com a mensagem "Contratação da cotação ... com a [seguradora] solicitada. Falta
   registrar a apólice emitida."

### Formas de pagamento

| Seguradora | Formas e parcelas |
| --- | --- |
| Todas, por enquanto | Cartão de crédito, débito em conta corrente e boleto: à vista ou em até 12 vezes |
| Porto Seguro | Cartão Porto Seguro: até 10 vezes com 10% de desconto, ou de 11 a 60 vezes. Débito em conta: até 12 vezes. Boleto: até 4 vezes com 10% de desconto, ou de 5 a 12 vezes. Fatura mensal (só imobiliárias cadastradas na Porto): até 4 vezes com 10% de desconto, ou de 5 a 60 vezes |

- O número de parcelas nunca passa dos meses de vigência do contrato.
- Os valores são **estimativas** sobre o prêmio total. As condições finais são confirmadas pela seguradora na
  emissão.
- Essas regras são provisórias e mudam quando as seguradoras informarem as condições pela integração.

### Dados do proprietário (locador)

| Campo | Regra |
| --- | --- |
| CPF ou CNPJ * | Dígito verificador conferido |
| Nome completo / razão social * | Mínimo de 3 caracteres |
| Data de nascimento * | Só para pessoa física. Para CNPJ, fica em branco |
| E-mail * | Formato válido |
| Telefone * | Com DDD: 10 ou 11 dígitos |
| Estado civil | Opcional: Solteiro(a), Casado(a), União estável, Divorciado(a) ou Viúvo(a) |
| CEP * | 8 dígitos; preenche o endereço como na nova cotação |
| Logradouro, Número, Bairro, Cidade * | Obrigatórios |
| Complemento | Opcional |
| UF * | Escolha na lista |

### E-mail para a equipe de fiança

Ao confirmar a contratação, o portal envia um e-mail para a caixa da equipe de fiança com a seguradora, os
valores, o pagamento escolhido, o contrato, o pretendente e o proprietário. Ao alterar a contratação, sai outro
e-mail ("Contratação alterada"). O e-mail sai por uma fila; pode levar alguns instantes.

> **Atenção:** esse e-mail contém dados pessoais. Não o encaminhe para fora da equipe. No portal, o conteúdo é
> apagado da fila depois do envio.

### Alterar a contratação

- Enquanto a apólice não for registrada, a contratação pode ser alterada, inclusive para **trocar de
  seguradora**.
- Para alterar: no card, clique em **Contratação solicitada**, ou use o link "Alterar dados da contratação" no
  bloco "Contratação solicitada" da tela da cotação.
- O botão passa a se chamar **Salvar contratação**.
- Ao trocar de seguradora, escolha de novo a forma de pagamento.
- Depois de registrada a apólice, a contratação não pode mais ser alterada.

No painel, a cotação passa a mostrar a pendência "Contratação solicitada: falta registrar a apólice".

> **Atenção:** a contratação ainda **não é enviada à seguradora** pelo portal. A equipe de fiança conclui a
> contratação com a seguradora a partir do e-mail.

## Visualizar proposta

![Visualizar proposta](img/proposta.png)

Reúne numa só tela tudo sobre a cotação. Abra pela **prancheta** no painel (abre numa janela) ou pelo botão
**Visualizar proposta** na tela da cotação.

| Bloco | O que mostra |
| --- | --- |
| Seguro fiança | Código, status, tipo (NOVO ou RENOVAÇÃO) e data de cadastro |
| Dados da imobiliária | Nome, telefone, e-mail e corretora |
| Seguradora(s) | Um cartão por seguradora: status, valor total, parcelas estimadas, LMI, protocolo e apólice |
| Dados do seguro | Início e fim da vigência, meses, índice, seguradora contratada, código da proposta e da apólice, múltiplo |
| Coberturas | Valores mensais, total, opcionais (Sim/Não) e desconto ou agravo pedido |
| Imóvel | Endereço, finalidade e ocupação |
| Dados do pretendente | Nome, documento, e-mail e telefone |
| Dados do proprietário | Preenchidos na contratação (ou o link "Contratar") |
| Pagamento escolhido | Antes da apólice: o pagamento escolhido na contratação |
| Dados do pagamento | Depois da apólice: parcelas, valor da parcela, valor total, parcelas pagas, próximo vencimento |
| Observações | Texto livre da cotação |

Status possíveis no cartão de cada seguradora: Pré-aprovado, Recusado, Em análise, Erro na consulta, Expirado
(aceita com a validade vencida), Contratação solicitada, Vigente e Vencido.

No rodapé: **Abrir cotação completa** e **Anexos (N)**. O parcelamento é uma estimativa; as opções finais saem
na emissão da apólice. O percentual de comissão não aparece para o Usuário Fedcorp.

## Consultar cotações

![Lista de cotações](img/lista_cotacoes.png)

Menu **Fiança locatícia > Consultar cotações**.

### Filtros

| Filtro | Como funciona |
| --- | --- |
| CPF/CNPJ | Documento completo ou parte dele |
| Administradora | Todas ou uma administradora ativa |
| Situação | Processando, Concluida, Parcial ou Erro (situação do processamento, não a do painel) |
| De / Até | Período da data de criação da cotação |

Clique em **Filtrar**. **Limpar** volta à lista completa. A lista traz até 200 cotações, das mais novas para as
mais antigas.

### Colunas

Nº (link para a cotação), Data, Pretendente, CPF/CNPJ, Administradora, Total mensal, Aceitas (aceitas /
consultadas) e Situação.

> **Dica:** para achar uma cotação pela situação de negócio (Aprovado, Vigente, Vencido...), use os cartões do
> painel inicial.

## Documentos e anexos

### Lista de documentos

Menu **Fiança locatícia > Documentos**. Mostra os documentos de todas as cotações: PDFs gerados e anexos.

- Filtros: **CPF/CNPJ do pretendente** e **Tipo** (Cotacao pdf, Proposta, Apolice, Outro).
- Colunas: data, cotação (link), pretendente, tipo, descrição e o botão com o nome do arquivo para **baixar**.
- A lista traz até 200 documentos.

### Anexar um documento à cotação

1. Abra a cotação e desça até o bloco **Documentos**.
2. Escolha o **Tipo**: Proposta, Apolice ou Outro.
3. Escreva uma **Descrição** curta (ex.: "Apólice emitida pela seguradora").
4. Escolha o **Arquivo**: PDF, JPG ou PNG, até 10 MB.
5. Clique em **Anexar**.

Arquivo de outro formato ou maior que 10 MB é recusado: "Arquivo inválido: apenas PDF, JPG ou PNG até 10 MB."

Cada download e cada anexo ficam registrados na trilha de auditoria.

## Registrar a apólice emitida

Quando a seguradora emitir a apólice, registre-a na tela da cotação, no bloco **Apólice** ("visível só para a
equipe interna"). O formulário só aparece se houver seguradora que aceitou e a cotação ainda não tiver apólice.

1. Abra a cotação.
2. No bloco **Apólice**, em "Registrar apólice emitida", preencha:

| Campo | Regra |
| --- | --- |
| Seguradora | Escolha a seguradora que emitiu (a lista mostra só as aceitas, com o prêmio total) |
| Número da apólice | Mínimo de 3 caracteres. Não pode repetir um número já registrado na mesma seguradora |
| Prêmio líquido | Opcional. Em branco, vale o prêmio total. Não pode ser maior que o prêmio total |
| Parcelas | De 1 a 60 (1 = à vista). Vem com 12 |
| 1º vencimento | Data da primeira parcela. Vem com a data de hoje |
| Início da vigência | Vem com o início da cotação |
| Fim da vigência | Vem com o início mais os meses de vigência. Deve ser depois do início |

3. Clique em **Registrar apólice**.
4. A tela volta para a cotação com a mensagem de sucesso. O bloco passa a listar a apólice: número, seguradora,
   "seguro novo" ou "renovação", prêmio total e parcelas.
5. Anexe o PDF da apólice no bloco **Documentos**, com o tipo "Apolice".

> **Atenção:** confira a seguradora antes de registrar. A lista vem com a primeira seguradora aceita
> selecionada, que pode não ser a da contratação.

O registro gera as parcelas e as comissões no Financeiro. O Usuário Fedcorp não vê esses valores. Depois de
registrada a apólice:

- a contratação não pode mais ser alterada;
- "Alterar e cotar" e "Contratar" deixam de aparecer;
- a cotação passa para **Vigente** no painel.

> **Dica:** fora do modo de teste, resposta simulada não gera apólice ("Resultado simulado não gera apólice.").

## Vencimento, renovação e não renovação

### Acompanhar vencimentos

- No painel, a coluna **Dias p/ venc.** mostra quantos dias faltam para o fim da vigência da apólice.
- O relatório **Apólices a vencer** lista as apólices por período de vencimento (veja "Relatórios").

### Renovação

A renovação da apólice é feita pela equipe do **Financeiro**, na tela da apólice. O Usuário Fedcorp não renova.
Quando uma apólice precisar ser renovada, avise o Financeiro antes do vencimento. A apólice renovada fica
marcada como "renovação".

### Tela travada por apólice vencida sem renovação

Quando uma apólice chega ao fim da vigência sem renovação e sem declaração, um **quadro vermelho cobre a tela**
de todos os usuários internos: "Apólice vencida sem renovação".

O quadro lista cada apólice: número, seguradora, administradora e data em que venceu. Para continuar:

1. No campo **Declaração**, escreva com as suas palavras que a apólice não será renovada e que o cliente está
   ciente (mínimo de **15 caracteres**). Exemplo: "Apólice não será renovada; o cliente foi informado."
2. Clique em **Registrar não renovação**.
3. Repita para cada apólice listada.

A declaração fica gravada com o seu usuário, a data e a hora, e não pode ser desfeita pela tela.

> **Atenção:** só registre a não renovação se ela for verdadeira. Se a apólice vai ser renovada, peça ao
> Financeiro que registre a renovação. O botão "Renovar esta apólice" não aparece para o Usuário Fedcorp.

## Sinistros

Menu **Sinistro**. O Usuário Fedcorp usa as telas de sinistro do próprio portal.

### Cadastrar um sinistro

1. Clique em **Sinistro > Cadastro de sinistro** (ou no ícone de escudo da cotação no painel, que já traz a
   apólice escolhida).
2. Preencha:

| Campo | Regra |
| --- | --- |
| Apólice * | Escolha na lista (número, seguradora e administradora). O sinistro é sempre ligado a uma apólice |
| Tipo * | Falta de pagamento de aluguel e encargos, Danos ao imóvel, Multa por rescisão contratual, Pintura ou Outro |
| Data da ocorrência * | Não pode ser futura |
| Valor reclamado | Opcional |
| Descrição do ocorrido * | Mínimo de 10 caracteres, até 2.000 |

3. Clique em **Cadastrar sinistro**. A mensagem confirma o número do sinistro e a apólice.

Sem nenhuma apólice registrada, a tela avisa que é preciso registrar a apólice primeiro.

### Consultar e atualizar sinistros

1. Clique em **Sinistro > Consultar sinistros**.
2. Filtre pela **Situação**, se quiser.
3. Na coluna **Atualizar**, escolha a nova situação, informe o **Nº na seguradora** e clique em **Salvar**.

| Situação | Significado |
| --- | --- |
| Aberto | Cadastrado no portal |
| Em análise na seguradora | Enviado e em análise |
| Indenizado | A seguradora pagou |
| Negado | A seguradora negou |
| Encerrado sem indenização | Encerrado sem pagamento |

### Sistema de Sinistros FedCorp

Se estiver configurado, o menu Sinistro mostra também **Sistema de sinistros (login)**. Ele abre, em outra aba,
a tela de login do Sistema de Sinistros FedCorp. Use o seu usuário e senha **daquele** sistema. A entrada
automática, sem senha, vale só para usuários de administradora.

## Relatórios

Menu **Relatórios**. Cada abertura de relatório fica registrada na auditoria.

| Relatório | Filtros | O que mostra |
| --- | --- | --- |
| Apólices a vencer | Vencimento de / até; Situação (Pendente, Renovada, Não será renovada) | Fim da vigência (com "em N dias", "vence hoje" ou "venceu há N dias"), apólice, tipo, seguradora, administradora, gerente, prêmio total e situação |
| Produção | Início da vigência de / até; seguradora; administradora; corretor; gerente comercial; tipo (novo ou renovação) | Apólices do período com prêmio líquido, valor a receber, repasse e resultado |
| Comissão dos gerentes | Período de / até | Por gerente e por administradora: recebido, pago, resultado e comissão |

O número da apólice aparece como texto, sem link: a tela da apólice é do Financeiro.

> **Atenção:** os relatórios de Produção e de Comissão dos gerentes têm valores de comissão. Não os envie para
> fora da Fedcorp.

## Cadastros (somente consulta)

Menu **Cadastros**. O Usuário Fedcorp vê as listas, mas não inclui, não edita e não importa. Para qualquer
mudança, peça a um administrador.

| Cadastro | Colunas |
| --- | --- |
| Administradoras | Nome, CNPJ, cidade/UF, corretora padrão, gerente comercial, comissão e situação |
| Corretoras | Nome, CNPJ, SUSEP, seguradoras conectadas e situação |
| Corretores | Nome, CPF/CNPJ, SUSEP, e-mail, comissão padrão e situação |
| Gerentes comerciais | Nome, e-mail, telefone, quantidade de administradoras, comissão e situação |

Use as listas para conferir, antes de cotar:

- se a administradora está ativa e qual é a corretora padrão dela;
- se a corretora tem conexão com as seguradoras que você quer consultar ("Seguradoras conectadas").

Administradora ou corretora inativa não aparece no formulário de nova cotação.

## Segurança e LGPD

### Telas protegidas

As telas com dados de pretendentes (painel inicial e todas as telas de cotação) têm proteção:

- não é possível **copiar**, **recortar**, arrastar nem abrir o menu do botão direito;
- o atalho de **impressão** (Ctrl+P) não funciona;
- a tecla Print Screen tenta limpar a área de transferência;
- quando ligada pela administração, aparece ao fundo uma **marca d'água** com o seu e-mail, a data e a hora.

Essas medidas inibem e identificam capturas, mas não as impedem. A regra continua valendo: não fotografe nem
capture telas com dados pessoais.

### Trilha de auditoria

O portal registra quem fez o quê e quando: logins, tentativas recusadas, bloqueios, saídas, abertura de
cotação e de proposta, criação de cotação, PDF gerado, nova cotação de seguradora, contratação, anexos,
downloads, apólice registrada, declaração de não renovação, sinistros e relatórios. A auditoria não guarda
nome, CPF nem senha. Os registros não podem ser alterados.

### Regras para o operador

- Use apenas o seu usuário. Não compartilhe a senha.
- Saia do portal ao terminar.
- Não envie dados de pretendentes ou proprietários por canais não autorizados (WhatsApp pessoal, e-mail
  particular).
- Não escreva dados pessoais desnecessários nas observações.
- Só baixe os documentos que for usar e apague as cópias locais depois do uso.
- Não repasse relatórios com comissões para fora da Fedcorp.

### Retenção e anonimização

- Os dados pessoais de cotações com mais de 5 anos são removidos automaticamente. Ficam cidade, UF, valores,
  datas e resultados.
- A remoção também apaga observações, documentos anexos, dados da contratação (proprietário) e os dados exigidos
  pela Too.
- Pedido do titular para excluir os dados: encaminhe a um administrador. Só ele tem o botão "Excluir dados
  pessoais".
- Cotação anonimizada mostra "Dados pessoais excluídos em ..." e não permite gerar PDF, alterar observações,
  contratar, cotar de novo nem registrar apólice.

### Modo de teste

- A faixa **"Modo de teste: as respostas das seguradoras são SIMULADAS"** indica respostas do simulador.
- No simulador, o mesmo CPF sempre traz o mesmo resultado, e CPF terminado em 00 é recusado por todas.
- Cards e PDFs simulados trazem a etiqueta **simulado** ou o aviso "AMBIENTE DE TESTE".
- Mesmo fora do modo de teste, uma seguradora pode responder simulada enquanto a integração real dela não
  estiver ativa. Confira sempre a etiqueta no card.
- Se aparecer a faixa vermelha "ATENÇÃO: este ambiente está gravando em um banco TEMPORÁRIO", tudo o que for
  cadastrado será apagado. Avise a TI.

## Perguntas frequentes e solução de problemas

| Mensagem ou situação | Causa provável | O que fazer |
| --- | --- | --- |
| "E-mail ou senha inválidos." | E-mail ou senha errados, ou usuário inativo | Confira o e-mail; use o olho para ver a senha; se persistir, use "Esqueci minha senha" |
| "Acesso bloqueado por 10 minutos..." | Três senhas erradas seguidas | Aguarde 10 minutos, redefina a senha ou peça desbloqueio ao administrador |
| "Muitas tentativas de acesso a partir da sua rede..." | Dez senhas erradas na mesma rede | Aguarde 30 minutos ou peça ao administrador (Administrativo > Bloqueios de acesso) |
| "Não é permitido incluir links..." | Um campo de texto tinha um link ou endereço de site | Volte, retire o endereço e envie de novo; e-mails são aceitos |
| "Arquivo não anexado..." | Arquivo fora da lista (PDF, JPG, PNG), com conteúdo diferente da extensão, programa ou PDF com conteúdo ativo | Envie o documento em PDF comum; se veio assim da seguradora, peça outro ou imprima em PDF de novo |
| "Link inválido, vencido ou já utilizado." | Link de senha com mais de 1 hora (ou 48 horas no primeiro acesso) ou já usado | Clique em "Pedir um novo link" |
| "Formulário expirado. Recarregue a página." | A página ficou aberta muito tempo ou a sessão mudou | Recarregue a página e preencha de novo |
| Voltou para a tela de login sozinho | Sessão encerrada (tempo, troca de senha ou usuário desativado) | Entre de novo |
| "Erro 403 — Acesso não permitido para o seu perfil." | A área é de outro perfil | Peça a quem tem o perfil certo (Financeiro ou Administrador) |
| "Erro 404" ao abrir uma cotação | Cotação ou documento inexistente | Confira o número; procure pela lista |
| "Corrija os campos destacados (N)." | Campos inválidos no formulário | Leia a mensagem vermelha embaixo de cada campo |
| "CPF ou CNPJ inválido." | Dígito verificador não confere | Confira o documento |
| "Telefone com DDD (10 ou 11 dígitos)." | Telefone incompleto | Inclua o DDD |
| "Informe desconto ou agravo, nunca os dois." | Os dois campos preenchidos | Apague um deles |
| "Selecione ao menos uma seguradora que atenda pessoa física." | Pretendente com CPF e só a Junto marcada | Marque outra seguradora |
| O nome não foi preenchido pelo CPF | Administradora sem consulta automática, documento não encontrado ou limite de 60 por hora | Preencha o nome à mão |
| O endereço não foi preenchido pelo CEP | CEP inexistente ou serviço fora do ar | Preencha o endereço à mão |
| A animação de "Consultando" demora | Pottencial leva 40 a 50 s; outras até 1 minuto | Aguarde sem recarregar |
| Card com "Tempo esgotado" | A seguradora não respondeu a tempo | Use "Reprocessar seguradoras com erro" |
| Card da Too com erro fora do horário | Homologação da Too só de segunda a sexta, 8h30 às 20h | Tente no horário de funcionamento |
| Card da Too: "Faltam dados do pretendente exigidos pela Too" | Bloco "Dados exigidos pela Too" vazio | Use "Alterar e cotar de novo" e preencha o bloco |
| Card da Too recusado por múltiplo | A Too não aceita 45 vezes | Use "Alterar e cotar" e escolha até 30 vezes |
| Card da Pottencial: "A Pottencial exige o percentual de comissão da corretora" | Comissão não cadastrada para a Pottencial | Peça a um administrador ou ao Financeiro para cadastrar a comissão |
| Card da Junto: "não cota Fiança Locatícia por este conector" | Integração da Junto pendente | Nada a fazer por enquanto |
| Card "Em análise" há muito tempo | Seguradora ainda decidindo | Veja a "Próxima consulta automática"; o prazo máximo padrão é 7 dias |
| "Selecione ao menos uma seguradora que aceitou a cotação." | Nenhum card aceito marcado para o PDF | Marque a caixa no canto do card |
| "Já há contratação solicitada com a [seguradora]..." | Tentou cotar de novo a seguradora contratada | Altere a contratação |
| "Esta cotação já tem apólice registrada..." | Ações bloqueadas depois da apólice | Normal; faça nova cotação se precisar |
| "Já existe apólice com este número nesta seguradora." | Número repetido | Confira o número da apólice |
| "O prêmio líquido não pode ser maior que o prêmio total." | Valor digitado errado | Corrija o prêmio líquido ou deixe em branco |
| "Arquivo inválido: apenas PDF, JPG ou PNG até 10 MB." | Formato ou tamanho não aceito | Converta o arquivo para PDF ou reduza o tamanho |
| Quadro vermelho "Apólice vencida sem renovação" | Apólice vencida sem renovação e sem declaração | Peça a renovação ao Financeiro ou registre a declaração de não renovação |
| O sino não avisou uma resposta | O sino avisa só quem criou a cotação | Consulte o painel e use "Atualizar" |
| Não consigo copiar um dado da cotação | Proteção das telas com dados pessoais | Comportamento esperado |

## Glossário

| Termo | Significado |
| --- | --- |
| Administradora | Imobiliária cliente da Fedcorp |
| Agravo | Percentual que aumenta o prêmio. Não pode ser usado junto com desconto |
| Anonimização | Remoção definitiva dos dados pessoais de uma cotação; ficam só valores e resultados |
| Apólice | Documento que formaliza o seguro emitido pela seguradora |
| Biometria facial | Validação do rosto do locatário pedida por algumas seguradoras (Too, Pottencial) antes da contratação |
| Card | Quadro com a resposta de uma seguradora na tela da cotação |
| Corretora | Empresa titular das conexões com as seguradoras (credenciais) |
| Corretor | Pessoa ou empresa que recebe comissão nas cotações (diferente de corretora) |
| Cotação | Pedido de preço enviado às seguradoras; tem número no formato COT-ano-número |
| Desconto | Percentual que reduz o prêmio. Não pode ser usado junto com agravo |
| Estipulante | Quem contrata o seguro em favor de terceiros; na Pottencial, normalmente a imobiliária (CNPJ) |
| Homologação | Ambiente de testes da seguradora; não gera seguro real |
| Índice de reajuste | Índice que corrige o aluguel no contrato (IGP-M, IPCA etc.) |
| LMI | Limite Máximo de Indenização: o máximo que a seguradora paga numa cobertura |
| Locador | Proprietário do imóvel |
| Locatário / pretendente | Quem vai alugar o imóvel e é analisado pela seguradora |
| Mesa de crédito | Análise manual do crédito do pretendente pela seguradora (na Too, até 2 horas úteis) |
| Múltiplo da garantia | Quantas vezes o valor mensal da locação fica garantido (ex.: 30 vezes) |
| Prêmio | Preço do seguro |
| Prêmio líquido | Prêmio sem impostos e encargos; base de cálculo das comissões |
| Prêmio total | Prêmio de toda a vigência, com impostos |
| Protocolo | Número da cotação ou da proposta no sistema da seguradora |
| Renovação | Nova apólice que continua uma apólice que venceu |
| Simulado | Resposta gerada pelo simulador do portal, sem valor real |
| Sinistro | Ocorrência coberta pelo seguro que gera pedido de indenização (ex.: aluguel não pago) |
| Vigência | Período em que o contrato ou a apólice vale |
