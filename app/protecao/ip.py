"""IP real de quem chamou.

Atrás do proxy do Render (e do Cloudflare que fica na frente dele), a conexão chega de um IP interno e o IP do
usuário vem no cabeçalho X-Forwarded-For. Cada proxy ACRESCENTA um IP no fim da lista, mas não apaga o que o
navegador mandou: o começo da lista pode ser inventado por quem faz o ataque. Por isso a leitura é da DIREITA
para a esquerda, pulando os proxies conhecidos (redes internas e as faixas publicadas do Cloudflare); o
primeiro IP que sobra é o do usuário.

Se a hospedagem tiver um cabeçalho confiável com o IP do usuário (por exemplo `True-Client-IP` ou
`CF-Connecting-IP`, quando o tráfego passa por um Cloudflare próprio), ele pode ser usado no lugar.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable

# Faixas publicadas em https://www.cloudflare.com/ips/ (conferir de tempos em tempos)
CLOUDFLARE = (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18",
    "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17",
    "162.158.0.0/15", "104.16.0.0/13", "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22",
    "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32", "2405:8100::/32",
    "2a06:98c0::/29", "2c0f:f248::/32",
)
_REDES_PROXY = tuple(ipaddress.ip_network(r) for r in CLOUDFLARE)

DESCONHECIDO = "desconhecido"


def _ip(valor: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    valor = (valor or "").strip().strip('"')
    if valor.startswith("[") and "]" in valor:          # [2001:db8::1]:443
        valor = valor[1:valor.index("]")]
    elif valor.count(":") == 1:                         # 203.0.113.7:51234
        valor = valor.split(":")[0]
    try:
        ip = ipaddress.ip_address(valor)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip


def _e_proxy(ip, extras: tuple) -> bool:
    """Rede interna (do Render ou de qualquer proxy) ou faixa do Cloudflare."""
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
        return True
    if isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network("100.64.0.0/10"):  # CGNAT
        return True
    return any(ip in rede for rede in _REDES_PROXY + extras if ip.version == rede.version)


def ip_real(ip_conexao: str | None, x_forwarded_for: str | None = None, cabecalho_confiavel: str | None = None,
            proxies_extras: Iterable[str] = ()) -> str:
    """IP do usuário, como texto.

    - `ip_conexao`: o IP de quem abriu a conexão (o proxy, quando há um).
    - `x_forwarded_for`: o cabeçalho como chegou.
    - `cabecalho_confiavel`: o valor de um cabeçalho que SÓ a hospedagem consegue escrever (opcional).
    - `proxies_extras`: outras redes de proxy em formato CIDR (opcional).
    """
    confiavel = _ip(cabecalho_confiavel)
    if confiavel is not None:
        return str(confiavel)
    extras = tuple(ipaddress.ip_network(r, strict=False) for r in proxies_extras)
    lista = [ip for ip in (_ip(parte) for parte in (x_forwarded_for or "").split(",")) if ip is not None]
    for ip in reversed(lista):
        if not _e_proxy(ip, extras):
            return str(ip)
    if lista:   # todos são proxies (acesso interno): o mais distante
        return str(lista[0])
    conexao = _ip(ip_conexao)
    return str(conexao) if conexao is not None else ((ip_conexao or "").strip() or DESCONHECIDO)
