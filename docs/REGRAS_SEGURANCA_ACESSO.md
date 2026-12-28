# Regras de segurança de acesso — especificação para levar a outro sistema

Atualizado em 14/12/2026. Implementado no portal de fiança e pensado para ser levado ao **Sistema de Sinistros
FedCorp**. Este documento descreve O QUE as regras fazem, com os números, para que o outro sistema implemente o
mesmo comportamento na linguagem dele.

## Como migrar

1. **Regras puras** (sem banco): `app/protecao/`.
   - `ip.py`: IP real.
   - `links.py`: links em campos de texto.
   - `arquivos.py`: conferência de arquivos.

   São funções da biblioteca padrão do Python, sem FastAPI. Num sistema Python, copie a pasta. Num sistema
   em Node/TypeScript, traduza as funções; os padrões e listas estão comentados no código.
2. **Casos de teste portáveis:** `app/protecao/casos_de_teste.json`. Cada caso tem a entrada e o resultado
   esperado. O sistema de destino deve ler esse arquivo no próprio teste automatizado e passar em todos os casos.
   Aqui eles rodam em `tests/test_protecao.py`.
3. **Regras com banco** (contadores e bloqueios do login): estão descritas abaixo. No portal ficam em
   `app/services/bloqueios.py` e `app/services/limites.py`, sobre uma tabela `limites` com três colunas:
   - `chave`: texto, chave primária;
   - `contagem`: inteiro;
   - `janela_fim`: data e hora.

   Os testes de comportamento estão em `tests/test_bloqueios.py`; sirvam de roteiro para os testes do outro sistema.
4. **Configuração** (variáveis de ambiente): `IP_CABECALHO_CONFIAVEL`, `IP_PROXIES_EXTRAS`,
   `LIMITE_REQUISICOES_MINUTO` e `EMAIL_TI_SEGURANCA`.

## 1. IP real

**Problema:** atrás de um proxy (Render e Cloudflare), o IP do usuário vem no cabeçalho `X-Forwarded-For`. Cada
proxy acrescenta um IP no **fim** da lista, mas não apaga o que o navegador mandou, então o **começo** da lista
pode ser inventado. Por isso o uvicorn com `--forwarded-allow-ips="*"` não é confiável: ele usa o primeiro IP.

**Regra:**
1. Se `IP_CABECALHO_CONFIAVEL` estiver configurado, use o IP desse cabeçalho. Só configure um cabeçalho que
   a hospedagem escreve sozinha, como `True-Client-IP` ou `CF-Connecting-IP` com Cloudflare próprio.
2. Senão, leia o `X-Forwarded-For` **da direita para a esquerda**, pulando:
   - redes internas: privadas, loopback, link-local, reservadas e 100.64.0.0/10;
   - as faixas publicadas do Cloudflare;
   - as redes de `IP_PROXIES_EXTRAS`.

   O primeiro IP que sobra é o do usuário. Valores que não são IP são ignorados.
3. Se todos forem proxies, use o mais à esquerda. Sem cabeçalho, use o IP da conexão.

**Depois de publicar:** em Administrativo > Bloqueios de acesso, a tela mostra "Seu IP, como o sistema
enxerga". Confira se é o IP do seu computador. Se aparecer um IP de servidor, todos os usuários pareceriam vir
do mesmo endereço e o bloqueio por IP pegaria todo mundo. Nesse caso, configure `IP_PROXIES_EXTRAS`.

## 2. Bloqueio do login

| Regra | Conta | Bloqueio | Onde vale | Avisa |
| --- | --- | --- | --- | --- |
| Conta neste IP | 3 senhas erradas na mesma conta, do mesmo IP, em 10 min | a conta, só naquele IP, por 10 min | login | o dono da conta |
| IP | 10 senhas erradas em 15 min, em qualquer conta (cadastrada ou não) | o IP por 30 min | login e "Esqueci minha senha" | TI, ADMINs e donos das contas tentadas |
| Conta (geral) | 10 senhas erradas seguidas, de qualquer IP | a conta inteira por 10 min | login | o dono, TI e ADMINs |

- **Ordem no login:**
  1. Se o IP está bloqueado, recusa (429) sem conferir a senha e sem contar.
  2. Se a conta está bloqueada neste IP, recusa (429).
  3. Se a conta tem bloqueio geral, recusa (429).
  4. Confere a senha.
- **Senha errada:**
  - Conta a tentativa nas três regras. A tentativa que atinge o limite já responde 429 com a mensagem do bloqueio.
  - Para e-mail não cadastrado, a mensagem é a mesma de senha errada ("E-mail ou senha inválidos"), para não
    revelar quem tem cadastro.
- **Login certo:** zera o contador da conta e o da conta neste IP.
- **Resposta 429:** sempre com o cabeçalho `Retry-After`, em segundos.
- **Alertas:**
  - Um por bloqueio criado, nunca um por tentativa. Assim o ataque não vira uma enxurrada de e-mails.
  - Nunca levam a senha digitada.
  - Saem pela fila de e-mails, marcados como sensíveis: o corpo é apagado depois do envio.
  - O alerta do IP traz:
    - o IP e a cadeia X-Forwarded-For;
    - o navegador e a data e hora;
    - as contas cadastradas que foram tentadas;
    - quantas tentativas foram com e-mail não cadastrado.
- **Destinatários "segurança":** `EMAIL_TI_SEGURANCA` (separados por vírgula) mais todos os usuários ADMIN ativos,
  sem repetir.
- **Auditoria:**
  - `LOGIN_RECUSADO`, inclusive para e-mail não cadastrado, sem gravar o e-mail;
  - `LOGIN_BLOQUEADO`, para a conta neste IP e para a conta geral;
  - `LOGIN_IP_BLOQUEADO`;
  - `DESBLOQUEAR`.
- **Desbloqueio:**
  - Administrativo > Bloqueios de acesso, só ADMIN: lista os bloqueios em vigor e libera um por um.
  - O "Desbloquear" do cadastro de usuários também libera os bloqueios da conta por IP.
- **Rede compartilhada:** escritórios costumam sair por um único IP, então um bloqueio de IP atinge todos daquela
  rede. Quem já está logado continua trabalhando, porque o bloqueio vale só para entrar.

Chaves usadas na tabela `limites` (o `{ip}` é o IP real):

```
login:conta:{id_usuario}:{ip}   contador da conta neste IP (janela de 10 min)
bloq:conta:{id_usuario}:{ip}    bloqueio da conta neste IP (10 min)
login:ip:{ip}                   contador do IP (janela de 15 min)
bloq:ip:{ip}                    bloqueio do IP (30 min)
```

O bloqueio geral da conta fica no próprio usuário: `tentativas_login` e `bloqueado_ate`.

## 3. Limite geral de requisições

- 300 requisições por minuto por IP (`LIMITE_REQUISICOES_MINUTO`; 0 desliga), contadas na memória do servidor.
- Não contam `/static` nem `/healthz`.
- Acima do limite: 429 com `Retry-After`.
- Na memória, o limite vale por instância. Com uma instância só, que é o caso do Render hoje, é o limite inteiro.
- **Ataque de volume (DDoS):** não se resolve no código. O Render tem proteção básica na borda; para mais,
  coloque o Cloudflare na frente quando houver domínio próprio.

## 4. Links nos campos de texto

- **Por quê:** o texto aparece escapado nas telas, mas Outlook e Gmail transformam sozinhos um endereço digitado
  em link clicável. A regra impede que alguém use o sistema para espalhar link de vírus ou de golpe.
- **Onde vale:** todo POST de formulário, na mesma etapa do CSRF (`validar_csrf` → `recusar_links`), e cada
  célula da importação por planilha.
- **O que é link:**
  - protocolo (`http://`, `https://`, `ftp://`, `file://`, `smb://`, `javascript:`, `vbscript:`);
  - `www.`;
  - IP com porta ou caminho;
  - domínio com terminação comum (`.com`, `.net`, `.org`, `.xyz`, `.com.br`, `.net.br`… a lista está em `links.py`).
- **O que não é link:**
  - e-mail (`joao@empresa.com.br`);
  - abreviações como "Av.Br", "Ltda.ME" e "Rod.BR-116";
  - valores e datas.
- **Campos liberados:** `csrf_token`, `next`, `voltar`, `base_url`, `extras`, e todo campo cujo nome contenha
  `senha`, `secret`, `token`, `email` ou `url`.
- **Resposta:** 400 com a mensagem "Não é permitido incluir links ou endereços de sites… (campo X)".

## 5. Arquivos

- O servidor **não abre nem executa** documentos: guarda os bytes e entrega como download (`attachment`, com
  `X-Content-Type-Options: nosniff`). Um PDF infectado não afeta o servidor; o risco é de quem abre o arquivo no
  próprio computador. As regras abaixo reduzem esse risco.
- **Lista de permitidos por tela**, nunca lista de proibidos:
  - documentos da cotação: PDF, JPG e PNG, até 10 MB;
  - logo da administradora: PNG e JPEG, até 500 KB;
  - importação: XLSX e CSV, até 5 MB.
- **O tipo vale pelo conteúdo** (primeiros bytes) e precisa bater com a extensão. O que o navegador informa é ignorado.
- **Executáveis, scripts, instaladores e arquivos com macro** são recusados pela assinatura dos bytes (MZ, ELF,
  Mach-O, OLE/MSI, `#!`, atalho .lnk) e pela extensão. O nome duplo também é conferido: "nota.pdf.exe" e
  "nota.exe.pdf" são recusados.
- **PDF com conteúdo ativo é recusado:**
  - JavaScript (`/JavaScript`, `/JS`);
  - comando para abrir programa (`/Launch`);
  - arquivo embutido (`/EmbeddedFile`, `/EmbeddedFiles`, `/GoToE`);
  - mídia (`/RichMedia`);
  - `/ImportData`.

  Também valem os nomes disfarçados com `#xx` (por exemplo `/J#61vaScript`) e o conteúdo dos fluxos compactados
  com Flate, lido até 50 MB no total, para não travar com uma bomba de compactação.
  **Limite conhecido:** num PDF criptografado, os fluxos não são lidos.
- **XLSX:**
  - precisa ser um pacote válido (`[Content_Types].xml` e `xl/workbook.xml`);
  - sem macro (`vbaProject.bin`, conteúdo "macroEnabled") e sem ActiveX;
  - até 100 MB descompactado e até 10.000 arquivos dentro do pacote.
- **Leitura segura de XML:** o `defusedxml` está no `requirements.txt` e é usado pelo openpyxl para ler XML sem as
  "bombas de entidades".
- **Documentos baixados das APIs das seguradoras** passam pela mesma conferência de PDF antes de serem gravados.
- **Antivírus (ClamAV):** fica para quando houver plano pago, porque precisa de cerca de 1 GB de memória e de um
  serviço à parte. Não usar antivírus online (VirusTotal e similares): eles levariam documentos com dados pessoais
  a terceiros (LGPD).
- **Nos computadores da equipe:** antivírus ativo e leitor de PDF atualizado continuam sendo a principal defesa.

## 6. URLs de serviços externos e endereço público (28/12/2026)

- **URL que recebe token ou segredo só em domínio autorizado.** Função pura `problema_na_url(url, dominios)` em
  `app/protecao/urls.py`. Aceita só `https://host[:443][/caminho]` em que o host é um dos domínios ou um subdomínio
  deles. Recusa:
  - outro esquema (`http`, `ftp`);
  - usuário e senha na URL, ou `@` no endereço;
  - endereço IP, de qualquer faixa;
  - porta diferente de 443;
  - espaço, caractere de controle ou barra invertida;
  - domínio parecido (`dominio.com.br.outro.exemplo`, `falsodominio.com.br`).
- **Lista de domínios fixa no código**, uma por serviço. Quem administra o sistema não muda a lista pela tela.
- **Conferir ao salvar e de novo ao usar**, para valer também para o que já estava gravado.
- **Chamadas sem redirecionamento** (`allow_redirects=False`): resposta 3xx é erro.
- **Endereço público só da configuração** (`APP_BASE_URL`), nunca do cabeçalho Host: vale para links de e-mail
  (redefinição de senha) e para URL de retorno de login externo. Sem a configuração, só o endereço local é aceito.
- **Erro de serviço externo na tela:** só o status HTTP. O corpo da resposta não vai para a tela nem para o log.
- **Cookie de sessão com Secure:** o sistema não sobe com endereço público em https e cookie sem Secure.

