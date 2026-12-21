"""Tema visual parametrizável (cores, fontes, medidas e logos).

O padrão é comum a todos os sistemas da Fedcorp (docs/PADRAO_VISUAL.md): um tema é um arquivo
app/temas/<nome>.json com as chaves do contrato, escolhido pela variável de ambiente TEMA (padrão "fedcorp").

- `/tema.css` (routers/home.py) entrega o `:root { --cor-...; --fonte-...; ... }` gerado daqui; o style.css
  só usa essas variáveis, nunca cor fixa.
- PDFs e e-mails não leem CSS: usam `cor_pdf()` e `cor_email()`.
- Tema inexistente, chave faltando ou valor suspeito: vale o valor do tema padrão, com aviso no log. O
  sistema nunca deixa de subir por causa do tema.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .config import get_settings

log = logging.getLogger(__name__)

PASTA_TEMAS = Path(__file__).parent / "temas"
TEMA_PADRAO = "fedcorp"

# Contrato comum (docs/PADRAO_VISUAL.md, seção 4). Mudou aqui, muda no Sistema de Sinistros e no documento.
CORES = (
    "primaria", "primaria-escura", "primaria-clara", "destaque", "destaque-escura", "destaque-clara",
    "fundo", "superficie", "superficie-alt", "fundo-destaque", "borda", "borda-forte", "divisoria",
    "texto", "texto-suave", "texto-icone", "sobre-primaria", "topo-fundo", "topo-texto",
    "login-marca-fundo", "login-form-fundo",
    "sucesso", "sucesso-fundo", "sucesso-forte", "alerta", "alerta-fundo", "alerta-forte",
    "erro", "erro-fundo", "erro-forte", "neutro", "neutro-fundo", "neutro-forte", "info", "info-fundo",
    "notificacao", "sobreposicao",
)
FONTES = ("titulos", "texto")
MEDIDAS = ("raio", "raio-controle", "raio-cartao", "sombra-leve", "sombra", "sombra-forte", "sombra-janela",
           "tamanho-texto")
LOGOS = ("topo", "simbolo", "login", "favicon")

_NOME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_CHAVE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_EXTRA = re.compile(r"^--[A-Za-z0-9_-]{1,60}$")
_COR = re.compile(r"^(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|rgba?\(\s*[0-9.,\s%]+\))$")
_FONTE = re.compile(r"^[A-Za-z0-9 ,'\"-]{1,200}$")
_MEDIDA = re.compile(r"^[A-Za-z0-9 .,%()#-]{1,200}$")      # números, unidades, rgba() de sombras
_LOGO = re.compile(r"^[A-Za-z0-9_/.-]{1,120}$")
_PROIBIDO = ("url(", "expression(", "@", "\\", ";", "{", "}", "<", ">", "..")


def _valido(valor: object, padrao: re.Pattern) -> bool:
    if not isinstance(valor, str):
        return False
    baixo = valor.lower()
    return bool(padrao.fullmatch(valor.strip())) and not any(p in baixo for p in _PROIBIDO)


def _ler(nome: str) -> dict:
    if not _NOME.fullmatch(nome):
        raise ValueError(f"nome de tema inválido: {nome!r}")
    return json.loads((PASTA_TEMAS / f"{nome}.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Tema:
    nome: str
    titulo: str
    cores: dict[str, str]
    fontes: dict[str, str]
    medidas: dict[str, str]
    logos: dict[str, str]
    pdf: dict[str, str] = field(default_factory=dict)
    email: dict[str, str] = field(default_factory=dict)
    extras: dict[str, str] = field(default_factory=dict)
    avisos: tuple[str, ...] = ()

    @property
    def css(self) -> str:
        linhas = [f"/* Tema {self.nome} ({self.titulo}): gerado de app/temas/{self.nome}.json. Não edite. */",
                  ":root {"]
        linhas += [f"  --cor-{k}: {v};" for k, v in self.cores.items()]
        linhas += [f"  --fonte-{k}: {v};" for k, v in self.fontes.items()]
        linhas += [f"  --{k}: {v};" for k, v in self.medidas.items()]
        linhas += [f"  {k}: {v};" for k, v in self.extras.items()]
        linhas.append("}")
        return "\n".join(linhas) + "\n"

    @property
    def versao(self) -> str:
        """Muda quando o tema muda: entra no endereço do /tema.css para o navegador não usar o antigo."""
        return hashlib.sha256(self.css.encode()).hexdigest()[:12]

    def logo(self, chave: str) -> str:
        return "/static/" + self.logos[chave]

    def cor_pdf(self, chave: str) -> str:
        """Cor para os PDFs: a do bloco "pdf" do tema ou, sem ela, a de mesmo nome em "cores"."""
        return self.pdf.get(chave) or self.cores[chave]

    def cor_email(self, chave: str) -> str:
        """Cor para os e-mails: a do bloco "email" do tema ou, sem ela, a de mesmo nome em "cores"."""
        return self.email.get(chave) or self.cores[chave]


def _bloco(dados: dict, base: dict, grupo: str, chaves, padrao_valor: re.Pattern, avisos: list[str]) -> dict:
    """Pega as chaves obrigatórias do grupo; faltando ou inválida, usa o valor do tema padrão."""
    recebido = dados.get(grupo) if isinstance(dados.get(grupo), dict) else {}
    saida = {}
    for k in chaves:
        v = recebido.get(k)
        if _valido(v, padrao_valor):
            saida[k] = v.strip()
        else:
            avisos.append(f"{grupo}.{k} {'inválido' if v is not None else 'faltando'}")
            saida[k] = base[grupo][k]
    return saida


def _opcional(dados: dict, grupo: str, chave_ok: re.Pattern, valor_ok: re.Pattern, avisos: list[str]) -> dict:
    recebido = dados.get(grupo) if isinstance(dados.get(grupo), dict) else {}
    saida = {}
    for k, v in recebido.items():
        if isinstance(k, str) and chave_ok.fullmatch(k) and _valido(v, valor_ok):
            saida[k] = v.strip()
        else:
            avisos.append(f"{grupo}.{k} ignorado")
    return saida


def montar(dados: dict, nome: str, base: dict | None = None) -> Tema:
    """Valida um tema (dicionário já lido) contra o contrato; o que faltar vem de `base` (tema padrão)."""
    base = base if base is not None else _ler(TEMA_PADRAO)
    avisos: list[str] = []
    cores = _bloco(dados, base, "cores", CORES, _COR, avisos)
    fontes = _bloco(dados, base, "fontes", FONTES, _FONTE, avisos)
    medidas = _bloco(dados, base, "medidas", MEDIDAS, _MEDIDA, avisos)
    logos = _bloco(dados, base, "logos", LOGOS, _LOGO, avisos)
    pdf = _opcional(dados, "pdf", _CHAVE, _COR, avisos)
    email = _opcional(dados, "email", _CHAVE, _COR, avisos)
    extras = _opcional(dados, "extras", _EXTRA, _MEDIDA, avisos)
    for grupo, d in (("pdf", pdf), ("email", email)):
        for k in list(d):
            if k not in CORES:
                avisos.append(f"{grupo}.{k} não é cor do contrato")
    titulo = dados.get("nome") if isinstance(dados.get("nome"), str) else nome
    return Tema(nome=nome, titulo=re.sub(r"[^\w .,()-]", "", titulo)[:60], cores=cores, fontes=fontes,
                medidas=medidas, logos=logos, pdf=pdf, email=email, extras=extras, avisos=tuple(avisos))


@lru_cache(maxsize=8)
def carregar(nome: str) -> Tema:
    """Tema pelo nome. Arquivo inexistente ou ilegível: tema padrão (com aviso no log)."""
    base = _ler(TEMA_PADRAO)
    try:
        dados = _ler(nome)
    except (OSError, ValueError) as exc:
        log.warning("Tema %r indisponível (%s); usando %r.", nome, exc.__class__.__name__, TEMA_PADRAO)
        return montar(base, TEMA_PADRAO, base)
    tema = montar(dados, nome, base)
    if tema.avisos:
        log.warning("Tema %r: %s (valores do tema padrão no lugar).", nome, "; ".join(tema.avisos))
    return tema


def ativo() -> Tema:
    """Tema da variável TEMA."""
    return carregar(get_settings().tema)
