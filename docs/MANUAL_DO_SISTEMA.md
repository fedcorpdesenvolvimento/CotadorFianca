# Fedcorp Fiança — Manual do sistema

Versão de 01/12/2026. Este manual explica como usar o portal. Os detalhes de programação e de
integração com as seguradoras estão em `DOCUMENTACAO_TECNICA.md`.

## 1. Para que serve

O portal cota seguro fiança locatícia em várias seguradoras de uma vez, guarda as cotações e os
documentos, registra as apólices emitidas, controla as comissões a pagar e acompanha vencimentos,
renovações e sinistros.

Enquanto aparecer a faixa "Modo de teste" no alto da tela, as respostas das seguradoras são
simuladas e não representam oferta real.

## 2. Acesso

| Situação | O que fazer |
| --- | --- |
| Entrar | Informe e-mail e senha na tela de login |
| Esqueci a senha | Clique em "Esqueci minha senha". Chega um e-mail com um link que vale 1 hora e só pode ser usado uma vez |
| Primeiro acesso | Ao ser cadastrado, você recebe um e-mail com o endereço do portal, o seu login e um link (48 horas) para definir a sua senha |
| Acesso bloqueado | Três senhas erradas seguidas na mesma conta, do mesmo computador ou rede, bloqueiam a conta ali por 10 minutos, e o dono recebe um aviso por e-mail. Dez senhas erradas a partir de uma mesma rede, em qualquer conta, bloqueiam essa rede por 30 minutos e avisam a TI. Dez erros seguidos de lugares diferentes bloqueiam a conta inteira por 10 minutos. Aguarde, redefina a senha ou peça a um administrador para desbloquear |
| Link recusado | Os campos de texto não aceitam links nem endereços de sites (por exemplo www.algo.com.br), para ninguém usar o portal para espalhar link de vírus ou golpe. E-mails continuam valendo. Retire o endereço e envie de novo |
| Arquivo recusado | Só entram PDF, JPG e PNG nos documentos, e XLSX ou CSV na importação, conferidos pelo conteúdo. Programas, scripts, instaladores, planilhas com macro e PDF com JavaScript ou arquivo embutido são recusados |
| Sair | Botão "Sair" no alto da tela |

### Perfis

| Perfil | Quem é | O que acessa |
| --- | --- | --- |
| Administrador | TI e gestão da Fedcorp | Todas as áreas |
| Usuário Fedcorp | Operadores da Fedcorp | Fiança locatícia, cadastros (só consulta), relatórios e sinistros. Não acessa o Financeiro nem o Administrativo. Registra a apólice emitida, sem ver comissões |
| Financeiro | Equipe financeira | Só o Financeiro e os relatórios. Ao entrar, cai direto no contas a pagar |
| Cliente | Usuário de uma administradora | Fiança locatícia e sinistros da sua administradora, e o cadastro dos usuários dela |

O menu mostra apenas as áreas do perfil de quem entrou.

### Usuários da administradora

O usuário de perfil Cliente encontra em Cadastros > Usuários os colegas da sua própria administradora.
Ali ele cadastra novos usuários, troca senha, desativa e desbloqueia. Todos nascem com o perfil
Cliente e ligados à mesma administradora; ele não vê nem altera usuários de outra administradora ou
da Fedcorp, e não consegue desativar o próprio acesso.

## 3. Tela inicial

Mostra as cotações mais recentes, cada uma com a sua situação.

| Situação | Significado |
| --- | --- |
| Orçamento solicitado | Ainda sem resposta útil das seguradoras |
| Em análise na seguradora | Alguma seguradora ficou de responder depois |
| Aprovado | Ao menos uma seguradora aceitou e a apólice ainda não foi registrada |
| Recusado | As seguradoras recusaram |
| Vigente | Há apólice registrada dentro da vigência |
| Vencido | A vigência da apólice terminou |

- Clique num cartão para ver só aquela situação; clique de novo para voltar a ver todas.
- A caixa "Filtrar nos resultados" procura por nome, documento, imobiliária ou número da cotação.
- **Pendências** indica o que falta resolver; passe o mouse ou leia o texto abaixo do número.
- **Dias p/ venc.** são os dias até o fim da vigência da apólice ou até a cotação perder a validade.
- Os ícones à direita abrem a cotação, a apólice e o cadastro de sinistro.
- O ícone de **prancheta** abre "Visualizar proposta", uma janela com todos os dados: situação, imobiliária,
  resposta de cada seguradora, vigência, apólice, coberturas, imóvel, pretendente e, quando há apólice,
  o pagamento. O percentual de comissão só aparece para quem tem a área Financeiro.
- Em **opções** ficam os Anexos (documentos da cotação) e as Observações, que podem ser lidas e alteradas
  ali mesmo.

O **sino** no alto da tela avisa quando uma seguradora responde depois (por exemplo, após analisar
o cadastro do cliente).

## 4. Fiança locatícia

### Nova cotação

1. Escolha a administradora e a corretora (o usuário Cliente já vem com as suas).
2. Digite o CPF ou CNPJ do pretendente. Se a administradora tiver a consulta automática liberada,
   o nome é preenchido sozinho e aparece a situação do documento na Receita.
3. Digite o CEP: logradouro, bairro, cidade e UF são preenchidos; complete número e complemento.
4. Informe vigência, início, índice de reajuste e os valores mensais.
5. Em "Garantia e condições comerciais", escolha o múltiplo da garantia (quantas vezes o valor mensal
   fica garantido; o padrão é 30) e, se for o caso, o percentual de desconto ou de agravo. Só um dos
   dois pode ser preenchido; em branco, vale o desconto cadastrado para cada seguradora. Marque também
   se o locatário já ocupa o imóvel.
6. Marque as coberturas opcionais e as seguradoras a consultar.
7. Com a Pottencial marcada, aparece no fim da tela o bloco **"Dados exigidos pela Pottencial"**, todo
   opcional: estipulante (CNPJ), comissão da corretora (%), forma de pagamento (boleto, fatura ou débito em
   conta), parcelas, os múltiplos das coberturas de danos, multa e pintura, e cobertura nacional. Em branco,
   vale o que está cadastrado na conexão da corretora com a Pottencial. A comissão só aparece para o
   Administrador; o estipulante não aparece para o usuário Cliente.
   Com a Too marcada, aparece o bloco **"Dados exigidos pela Too"**: data de nascimento, renda mensal,
   vínculo empregatício e profissão do pretendente. A Too analisa o crédito antes de cotar e só cota com
   esses dados; se faltarem, o quadro da Too avisa e dá para completar em "Alterar e cotar".
8. Envie. Enquanto as seguradoras respondem, a tela mostra o símbolo da Fedcorp girando e o tempo
   decorrido. A Pottencial leva cerca de 40 a 50 segundos: aguarde sem fechar nem recarregar a página.

A Junto Seguros só atende pessoa jurídica: com CPF ela fica desabilitada.

**Too Seguros.** Enquanto a corretora não tiver a conexão da Too com Client ID e Client secret, a Too é
simulada. Com as credenciais cadastradas (Cadastros > Corretoras > Conexões), as cotações passam a ir para a
Too. A Too primeiro analisa o crédito do pretendente:

- se a análise automática responder em poucos segundos, a cotação já aparece no quadro;
- se cair na mesa de crédito (até 2 horas úteis), o quadro fica "Em análise" e o sistema consulta sozinho,
  avisando no sino quando houver resposta;
- crédito pré-aprovado traz o aviso de que o locatário precisa fazer a biometria facial antes da contratação.

A homologação da Too só funciona de segunda a sexta, das 8h30 às 20h.

### Resultado e PDF

Na tela da cotação, cada seguradora aparece num **card**, lado a lado: as aceitas primeiro, da menor para a
maior. Cada card mostra, de cima para baixo:

- o logotipo (ou as iniciais) da seguradora, a situação e, nas aceitas, a caixa para incluí-la no PDF;
- prêmio mensal, prêmio total, parcelas e LMI total;
- nas não aceitas, no lugar dos valores, um quadro com a situação ("Não aceita: recusada pela seguradora",
  "Ainda não aceita: em análise" ou "Não aceita: erro na consulta");
- os botões **Alterar e cotar** e **Contratar** (este só nas aceitas). Nas não aceitas o botão vira
  **Alterar e cotar de novo**, em destaque: uma recusa por condição (múltiplo, cobertura, desconto) pode
  virar aceite depois do ajuste;
- o protocolo e as pendências ou erros que a seguradora devolveu.

Marque as aceitas que devem entrar no PDF e clique em "Gerar PDF". Os PDFs e anexos ficam em "Documentos".

**Alterar e cotar** abre uma tela para mudar as condições **só daquela seguradora**: múltiplo da garantia,
desconto ou agravo, imóvel já ocupado e coberturas opcionais (na Pottencial, também os dados exigidos por
ela). Ao salvar, só aquela seguradora é cotada de novo e a resposta dela é substituída; as demais não mudam.
O card passa a mostrar "Condições próprias" com o que foi alterado, e a mesma tela tem o botão para voltar às
condições da cotação. Pretendente, imóvel, vigência e valores da locação não mudam por seguradora. Não dá
para alterar a seguradora que já tem contratação solicitada nem cotação com apólice registrada.

Quando uma seguradora fica de responder depois, o card mostra "Em análise" e a data da próxima consulta
automática; o sino avisa quando a resposta chegar.

Os logotipos ficam em `app/static/img/seguradoras/` (instruções no LEIA-ME da pasta); sem o arquivo, o card
mostra as iniciais.

### Visualizar proposta

Reúne numa só tela tudo sobre a cotação. Abre pela prancheta no painel inicial ou pelo botão
"Visualizar proposta" na tela da cotação.

| Bloco | O que mostra |
| --- | --- |
| Seguro fiança | Código, situação, se é seguro novo ou renovação e data de cadastro |
| Dados da imobiliária | Nome, telefone, e-mail e corretora |
| Seguradora(s) | Um cartão por seguradora: situação, valor total, parcelas estimadas, protocolo e apólice |
| Dados do seguro | Vigência, índice de reajuste, seguradora contratada, proposta e apólice |
| Coberturas | Valores mensais, coberturas opcionais e desconto ou agravo pedido |
| Imóvel | Endereço, finalidade e se já está ocupado |
| Dados do pretendente | Nome, documento, e-mail e telefone |
| Dados do proprietário | Preenchidos na contratação |
| Dados do pagamento | Só quando há apólice: parcelas, valores e o que já foi pago |

O parcelamento dos cartões é uma estimativa; as condições finais saem na emissão da apólice. A tela
não tem impressão, pela mesma regra das demais telas de cotação. O percentual de comissão só aparece
para quem tem a área Financeiro.

### Anexos e observações

No painel, o botão **opções** de cada linha leva aos anexos da cotação e abre as observações, que
podem ser lidas e alteradas ali mesmo. Não registre senhas nem documentos nas observações.

### Contratação

Depois de escolher a seguradora, clique em **Contratar** no card dela (tela da cotação). A segunda tela
mostra a seguradora e os valores escolhidos e pede o **pagamento** e os dados do proprietário do imóvel
(locador). No pagamento, uma única lista traz a forma e o parcelamento, com o valor estimado de cada parcela:

| Seguradora | Formas e parcelas |
| --- | --- |
| Todas, por enquanto | Cartão de crédito, débito em conta corrente e boleto: à vista ou em até 12 vezes |
| Porto Seguro | Cartão Porto Seguro: até 10 vezes com 10% de desconto, ou de 11 a 60 vezes. Débito em conta: até 12 vezes. Boleto: até 4 vezes com 10% de desconto, ou de 5 a 12 vezes. Fatura mensal (só imobiliárias cadastradas na Porto): até 4 vezes com 10% de desconto, ou de 5 a 60 vezes |

O número de parcelas nunca passa dos meses de vigência do contrato. Essas regras são provisórias e serão
ajustadas quando as seguradoras informarem as condições pela integração. Os dados do proprietário são todos
obrigatórios: CPF ou CNPJ, nome, data de nascimento (só para pessoa física), e-mail, telefone e endereço
completo. O estado civil é opcional. Ao confirmar, a equipe de fiança recebe um e-mail com os dados da
contratação (seguradora, valores, contrato, pretendente e proprietário); se a contratação for alterada,
recebe outro. Enquanto a apólice não for registrada, a contratação pode ser alterada, inclusive para trocar de
seguradora. No painel, a cotação passa a mostrar a pendência "Contratação solicitada: falta registrar a
apólice". Os dados do proprietário aparecem na cotação e em "Visualizar proposta".

### Telas protegidas

As telas com dados de pretendentes (início e cotações) não permitem copiar nem imprimir, e trazem
ao fundo o e-mail do usuário com data e hora. Isso inibe e identifica capturas de tela, mas não
consegue impedi-las.

## 5. Cadastros (equipe interna)

| Cadastro | Para que serve |
| --- | --- |
| Administradoras | Imobiliárias clientes: dados, gerente comercial, % de comissão, corretores vinculados, logo, quais logos saem no topo do PDF da cotação (Fedcorp, administradora, os dois ou nenhum) e liberação da consulta automática |
| Corretoras | Titulares das conexões com as seguradoras (ex.: Peaga), com login e segredo de cada seguradora |
| Corretores | Quem recebe comissão nas cotações, com o percentual padrão |
| Gerentes comerciais | Responsáveis por carteiras de administradoras, com o percentual sobre o resultado |
| Seguradoras | Endereços de conexão por ambiente (homologação e produção), % de comissão recebida e % de desconto padrão. O botão "Testar" confere a conexão da Too, da Junto e da Pottencial |
| Usuários | Quem acessa o portal e com qual perfil |

Administradoras e corretores podem ser **importados por planilha** (.xlsx ou .csv); a tela de
importação tem um modelo para baixar e mostra as linhas com erro.

Se a soma das comissões da administradora e dos corretores passar da comissão que a corretora
recebe de uma seguradora, o sistema mostra um alerta. Ele não impede a gravação.

## 6. Apólices, comissões e financeiro (equipe interna)

1. Na tela da cotação, em "Registrar apólice emitida", informe a seguradora, o número, o prêmio
   líquido, as parcelas (1 = à vista), o primeiro vencimento e a vigência.
2. O sistema cria as parcelas e lança as comissões: **prêmio líquido × percentual, dividido pelas
   parcelas**.
3. Em "Contas a pagar" cada comissão aparece como:
   - **Prevista**: o cliente ainda não pagou a parcela;
   - **Liberada**: a parcela foi baixada, ou a seguradora quitou toda a comissão de uma vez;
   - **Paga**: o repasse foi feito.
4. Na tela da apólice: "Dar baixa" na parcela paga, "Registrar quitação antecipada" quando a
   seguradora adianta toda a comissão, e "Renovar apólice" ao fim da vigência. A apólice renovada
   fica marcada como renovação, não como seguro novo.

### Apólice vencida

Quando uma apólice chega ao fim da vigência sem renovação, um quadro vermelho cobre a tela. Para
continuar, renove a apólice ou escreva a declaração de que ela não será renovada e de que o cliente
está ciente. A declaração fica gravada com o seu usuário, a data e a hora.

## 7. Relatórios (equipe interna)

| Relatório | O que mostra |
| --- | --- |
| Apólices a vencer | Apólices com fim de vigência no período: pendentes, renovadas ou declaradas como não renovadas |
| Produção | Apólices do período por seguradora, administradora, corretor, gerente e tipo (novo ou renovação), com prêmio, comissão a receber, repasse e resultado |
| Comissão dos gerentes | No período, o recebido das seguradoras menos as comissões pagas, por gerente, e a comissão dele |

## 8. Sinistro

Quando a administradora tem a entrada automática configurada, as opções do menu Sinistro abrem o
**Sistema de Sinistros FedCorp** em outra aba, já com o usuário identificado, sem pedir senha de
novo. Se a entrada falhar, a tela explica o motivo e oferece o login do próprio sistema de sinistros.

Sem essa configuração, valem as telas do próprio portal: "Cadastro de sinistro" registra um sinistro numa apólice: tipo, data da ocorrência, valor reclamado
e descrição. "Consultar sinistros" lista os registros; a equipe interna atualiza a situação e o
número do sinistro na seguradora.

## 9. Auditoria e proteção de dados (administrador)

- **Fila de e-mails** mostra as mensagens enviadas, as pendentes e o erro da última tentativa, com o botão "Reenviar". Se a tela avisar que o envio está em simulação, nenhum e-mail está chegando.
- **Bloqueios de acesso** lista os IPs e as contas bloqueados por senhas erradas, com quanto tempo falta e o botão "Desbloquear". A tela também mostra o seu IP como o sistema enxerga: depois de cada publicação, confira se é o IP do seu computador.
- **Auditoria e LGPD** lista quem fez o quê e quando: criação, consulta, alteração e exclusão de
  dados, downloads, logins e trocas de senha. Os registros não podem ser alterados pela tela.
- Os dados pessoais de cotações com mais de cinco anos são removidos automaticamente; valores e
  resultados ficam, sem identificar ninguém.
- Para atender um pedido de exclusão do titular, use "Excluir dados pessoais" na tela da cotação.
  A exclusão alcança também as observações, os anexos e os dados do proprietário informados na
  contratação.
- O e-mail de aviso de contratação leva dados pessoais do pretendente e do proprietário. Depois do
  envio, o conteúdo é apagado da fila do portal; a cópia fica só na caixa da equipe de fiança.

## 10. Estrutura dos dados

O banco de dados do portal segue duas regras, conferidas automaticamente a cada alteração do sistema:

1. **Toda tabela tem um identificador único** (chave primária).
2. **Toda tabela está ligada a pelo menos outra** (chave estrangeira). Não existem tabelas soltas.

Na prática, isso garante que não haja informação "sem dono": toda cotação pertence a uma
administradora e a um usuário, toda parcela a uma apólice, toda comissão a uma parcela, e assim por
diante. O banco recusa a gravação de um registro que aponte para algo inexistente.

São 26 tabelas. Só uma não tem ligação com as outras: o contador que limita pedidos repetidos de redefinição de senha. Ele guarda o endereço de rede ou o e-mail digitado na tela, que pode nem ser de um usuário cadastrado; por isso não há a que ligá-lo. Dois campos parecem ligações, mas não
são, pelos motivos abaixo:

| Campo | Por que não é uma ligação com outra tabela |
| --- | --- |
| Identificador do item na auditoria | A auditoria registra ações sobre coisas diferentes (cotação, apólice, usuário, parcela...). Um mesmo campo não pode apontar para várias tabelas, e a auditoria precisa guardar também o registro de itens que já foram excluídos |
| "Client ID" da conexão com a seguradora | Não é referência interna: é o login da corretora no sistema da seguradora |

Um caso especial: o registro de auditoria está ligado ao usuário que fez a ação, mas, se esse
usuário for excluído, o registro é mantido com o e-mail dele. Apagar o histórico junto com o
usuário iria contra a finalidade da auditoria.

A lista completa das tabelas e das suas ligações está na seção 4.1 da documentação técnica.
