"""Regras de proteção do portal, em código puro (sem banco, sem FastAPI, só a biblioteca padrão).

Feito para ser levado a outro sistema (o Sistema de Sinistros FedCorp): copie a pasta ou traduza as funções
e rode os casos de `casos_de_teste.json` no sistema de destino. A especificação completa, com os números do
bloqueio de login (que dependem de banco e ficam em `app/services/bloqueios.py`), está em
`docs/REGRAS_SEGURANCA_ACESSO.md`.

- `ip.ip_real`: o IP de quem chamou, sem aceitar o que o próprio navegador escreve no X-Forwarded-For.
- `links.procurar_link`: acha links e endereços de sites em texto livre.
- `urls.problema_na_url`: URL de serviço externo só em https e só nos domínios autorizados.
- `arquivos.conferir`: confere o tipo REAL do arquivo (pelos bytes), recusa executáveis, planilhas com macro e
  PDF com conteúdo ativo (JavaScript, abrir programa, arquivo embutido).
"""

from .arquivos import ArquivoRecusado, conferir, conferir_pdf  # noqa: F401
from .ip import ip_real  # noqa: F401
from .links import campo_aceita_link, procurar_link  # noqa: F401
from .urls import problema_na_url  # noqa: F401
