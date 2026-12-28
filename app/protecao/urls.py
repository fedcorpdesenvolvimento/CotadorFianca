"""URL de serviço externo: só https e só nos domínios autorizados (regra pura, sem banco nem FastAPI).

Serve para os endereços que recebem tokens e segredos (APIs das seguradoras). Um endereço fora da lista pode
levar a credencial a um servidor de terceiros ou alcançar um serviço interno da rede (SSRF).
"""
from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit


def problema_na_url(url: str | None, dominios: tuple[str, ...] | list[str]) -> str | None:
    """Devolve o motivo da recusa, em português, ou None quando a URL pode ser usada.

    Aceita só `https://host[:443][/caminho]` em que `host` é um dos domínios ou um subdomínio deles.
    Recusa: outro esquema, usuário/senha embutidos, endereço IP, porta diferente de 443, caracteres de
    controle, espaço ou barra invertida, e qualquer domínio fora da lista.
    """
    texto = (url or "").strip()
    if not texto:
        return "Informe o endereço."
    if any(c.isspace() or ord(c) < 32 or c == "\\" for c in texto):
        return "O endereço tem caracteres inválidos."
    try:
        partes = urlsplit(texto)
        porta = partes.port
    except ValueError:
        return "O endereço é inválido."
    if partes.scheme != "https":
        return "O endereço deve começar com https://."
    if partes.username is not None or partes.password is not None or "@" in partes.netloc:
        return "O endereço não pode trazer usuário nem senha."
    host = (partes.hostname or "").lower().rstrip(".")
    if not host:
        return "O endereço não tem domínio."
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return "O endereço deve usar o domínio da seguradora, não um IP."
    if porta not in (None, 443):
        return "O endereço deve usar a porta padrão do https (443)."
    permitidos = [d.lower().strip(".") for d in dominios if d]
    if not any(host == d or host.endswith("." + d) for d in permitidos):
        return ("Domínio não autorizado. Permitidos: " + ", ".join(permitidos) + "."
                if permitidos else "Não há domínio autorizado para este endereço.")
    return None
