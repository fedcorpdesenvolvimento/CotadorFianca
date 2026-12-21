# Padrão visual Fedcorp: temas parametrizáveis

Documento comum aos sistemas da Fedcorp (Portal de Fiança e Sistema de Sinistros; os próximos seguem o mesmo
padrão). Este mesmo arquivo existe nos dois repositórios: ao mudar um, copie para o outro.

## 1. Objetivo

Trocar o visual (cores, fontes, raios, sombras e logos) de qualquer sistema **só com configuração**, sem mexer
nas telas. Um tema novo é um arquivo JSON. Os dois sistemas usam **os mesmos nomes de variáveis**: o mesmo
arquivo de tema serve para os dois.

Situação em dezembro de 2026: cada sistema tem o tema `fedcorp` com os valores que já usava (nada mudou na
tela). O tema `fedcorp-noite` é um exemplo para testar a troca (azul marinho noturno, marfim pérola e ouro
envelhecido nos destaques).

## 2. Como trocar o tema

1. Coloque o arquivo `<nome>.json` na pasta de temas do sistema:
   - Fiança: `app/temas/`
   - Sinistros: `temas/`
2. Defina a variável de ambiente `TEMA=<nome>` e reinicie. Sem a variável vale `fedcorp`.
3. Tema inexistente ou incompleto: o sistema avisa no log e usa `fedcorp` (nunca deixa de subir).

O servidor gera `/tema.css` a partir do JSON (`:root { --cor-...; --fonte-...; ... }`). As telas carregam
`/tema.css` antes do CSS do sistema; o CSS do sistema só usa `var(--...)`, nunca cor fixa.

## 3. Formato do arquivo de tema

```json
{
  "nome": "Fedcorp",
  "descricao": "Padrão cromático Fedcorp (Pantone 648 C e Process Blue C)",
  "cores":   { "primaria": "#104D7F", "...": "..." },
  "fontes":  { "titulos": "'Montserrat', 'Segoe UI', Arial, sans-serif", "texto": "...", "arquivo": "fontes.css" },
  "medidas": { "raio": "8px", "raio-controle": "6px", "raio-cartao": "10px", "sombra-leve": "...", "sombra": "...",
               "sombra-forte": "...", "sombra-janela": "...", "tamanho-texto": "14px" },
  "logos":   { "topo": "...", "simbolo": "...", "login": "...", "favicon": "..." },
  "pdf":     { "primaria": "#1F3A5F", "...": "..." },
  "email":   { "primaria": "#104D7F", "...": "..." },
  "extras":  { "--st-ABERTO": "#2563eb" }
}
```

Regras:

- Cada chave de `cores` vira `--cor-<chave>`; de `fontes`, `--fonte-<chave>`; de `medidas`, `--<chave>`.
- `fontes.arquivo` (opcional): CSS com os `@font-face`, servido pelo próprio sistema. **Fontes sempre locais**,
  nunca de servidores de terceiros (LGPD e CSP).
- `logos`: caminhos dentro da pasta de arquivos estáticos do sistema.
- `pdf` e `email`: cores para os PDFs e os e-mails (que não leem CSS). Faltando uma chave, vale a cor de mesmo
  nome de `cores`.
- `extras`: variáveis próprias de um sistema, com o nome completo (`--...`). Usar pouco.
- Valores aceitos: cor `#rgb`/`#rrggbb`/`rgb()`/`rgba()`; medidas em `px`, `em`, `rem` ou `%`; nada com `url(`,
  `;`, `{`, `}` ou `<` (o servidor recusa o valor e usa o do tema padrão).

## 4. Variáveis obrigatórias (contrato comum)

Todo tema define TODAS as chaves abaixo. O teste automático de cada sistema confere isso.

### Cores (`--cor-*`)

| Chave | Uso |
| --- | --- |
| `primaria` | marca: títulos, botões principais, links |
| `primaria-escura` | hover/realce da primária, texto sobre fundo claro |
| `primaria-clara` | fundo claro da primária (item ativo, cabeçalho de tabela) |
| `destaque` | segunda cor da marca: filetes, foco, ícones ativos |
| `destaque-escura` | destaque com contraste AA para texto |
| `destaque-clara` | fundo claro do destaque |
| `fundo` | fundo da página |
| `superficie` | cartões, formulários, tabelas, janelas |
| `superficie-alt` | linha em hover, rodapé de cartão, áreas secundárias |
| `fundo-destaque` | faixas e grades de agrupamento (ex.: grade de resultados) |
| `borda` | bordas comuns |
| `borda-forte` | bordas de campos de busca, filetes de menu |
| `divisoria` | divisórias internas de cartões |
| `texto` | texto principal |
| `texto-suave` | rótulos, dicas, texto secundário |
| `texto-icone` | ícones e textos de menu |
| `sobre-primaria` | texto e ícones sobre a cor primária |
| `topo-fundo`, `topo-texto` | barra do topo |
| `login-marca-fundo`, `login-form-fundo` | as duas metades da tela de login |
| `sucesso`, `sucesso-fundo`, `sucesso-forte` | situação positiva (texto, fundo, marcador) |
| `alerta`, `alerta-fundo`, `alerta-forte` | situação de atenção |
| `erro`, `erro-fundo`, `erro-forte` | erro, recusa grave, exclusão |
| `neutro`, `neutro-fundo`, `neutro-forte` | situação neutra (recusada, cancelada, inativa) |
| `info`, `info-fundo` | avisos informativos |
| `notificacao` | contador do sino de novidades |
| `sobreposicao` | fundo escurecido atrás de janelas e bloqueios (`rgba`) |

### Fontes (`--fonte-*`)

`titulos`, `texto`.

### Medidas

`raio` (padrão), `raio-controle` (botões e campos), `raio-cartao` (cartões e janelas), `sombra-leve` (cartões
simples), `sombra` (cartões em destaque), `sombra-forte` (menus suspensos, hover), `sombra-janela` (janelas,
login e bloqueios), `tamanho-texto` (corpo do texto).

### Logos

`topo` (marca pequena da barra do topo), `simbolo` (símbolo da animação de espera), `login` (logo completo:
tela de login, rodapé do menu e e-mails), `favicon`.

## 5. Regras para quem desenvolve

1. **Nenhuma cor, fonte ou raio fixo** no CSS das telas, nos templates ou no JavaScript: sempre `var(--...)`.
   A única exceção é o arquivo de tema. Os testes procuram cores fixas (`#...`, `rgb(`, `rgba(`) no CSS e falham
   se acharem. Transparências usam `color-mix(in srgb, var(--cor-...) 15%, transparent)`.
2. Precisa de uma cor nova? Use uma do contrato. Se nenhuma servir, acrescente a chave **nos dois sistemas e em
   todos os temas**, e neste documento.
3. PDFs e e-mails usam as funções de tema do sistema (`tema.cor_pdf(...)`, `tema.cor_email(...)` ou equivalente),
   nunca a cor escrita no código.
4. Mudanças de layout que um tema precise (não só de cor) ficam no CSS do sistema, controladas por variável, e
   não num CSS por tema.
5. Contraste mínimo WCAG AA (4,5:1) para texto: `texto` e `texto-suave` sobre `fundo` e `superficie`;
   `sobre-primaria` sobre `primaria`; `topo-texto` sobre `topo-fundo`.

## 6. Como criar um tema novo (passo a passo)

1. Copie `fedcorp.json` para `<nome>.json` e troque os valores.
2. Confira o contraste das combinações da seção 5.
3. Rode os testes do sistema (conferem as chaves e os valores).
4. Teste localmente com `TEMA=<nome>`: login, tela inicial, formulário, lista, resultado e um PDF.
5. Copie o mesmo arquivo para o outro sistema (o contrato é o mesmo) e repita os passos 3 e 4.
6. Em produção: defina `TEMA=<nome>` no painel de hospedagem. Para voltar, `TEMA=fedcorp`.
