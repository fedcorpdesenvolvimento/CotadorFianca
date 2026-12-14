"""Links em campos de texto.

Nas telas o texto aparece como texto (o Jinja escapa tudo), mas os programas de e-mail (Outlook, Gmail)
transformam sozinhos um endereço digitado em link clicável. Para ninguém usar o portal para espalhar um link
de vírus ou de golpe, os campos de texto não aceitam links nem endereços de sites. Os campos que precisam de
endereço (URL das APIs das seguradoras, Extras da conexão, e-mail, senha) ficam de fora.
"""

from __future__ import annotations

import re

# Endereço com protocolo (http://, https://, ftp://, file://) ou com protocolo de script
_ESQUEMA = re.compile(r"(?i)\b(?:https?|ftps?|file|smb)\s*:\s*/\s*/|\b(?:javascript|vbscript)\s*:")
# www.algo / www2.algo
_WWW = re.compile(r"(?i)(?<![\w@.-])www\d{0,3}\.[a-z0-9-]+")
# Endereço IP com porta ou caminho: 203.0.113.7/x, 203.0.113.7:8080
_IP = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?::\d{2,5}|/)")
# Domínio sem protocolo: exemplo.com, exemplo.com.br/x. Só com terminações comuns, para não pegar
# abreviações ("Av.Br", "Ltda.ME"). Não vale dentro de e-mail (o @ fica antes).
_TERMINACOES = (r"(?:com|net|org|info|biz|io|xyz|top|site|online|link|app|dev|ly|gl|ru|cn|tk|shop|store|live|"
                r"click|zip|mov|pw|cc|ws|su|icu|buzz|cyou|lat|cfd|sbs)")
_TERMINACOES_BR = r"(?:com|net|org|gov|edu|art|blog|app|dev|tec|ind|inf|log|eco|ong|adv|med|adm|eng|arq)\.br"
_DOMINIO = re.compile(
    r"(?i)(?<![\w@.-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:" + _TERMINACOES_BR + "|" + _TERMINACOES + r")"
    r"(?=$|[\s/:?#),;!\]>\"']|\.(?:\s|$))")

_PADROES = (_ESQUEMA, _WWW, _IP, _DOMINIO)

# Campos que podem ter endereço: nome exato ou trecho do nome
CAMPOS_COM_LINK_EXATOS = frozenset({"csrf_token", "next", "voltar", "base_url", "extras"})
CAMPOS_COM_LINK_TRECHOS = ("senha", "secret", "token", "email", "url")


def procurar_link(texto: str | None) -> str | None:
    """O primeiro link ou endereço de site encontrado no texto, ou None."""
    if not texto:
        return None
    for padrao in _PADROES:
        achado = padrao.search(texto)
        if achado:
            return achado.group(0).strip()
    return None


def campo_aceita_link(nome: str) -> bool:
    nome = (nome or "").lower()
    return nome in CAMPOS_COM_LINK_EXATOS or any(trecho in nome for trecho in CAMPOS_COM_LINK_TRECHOS)
