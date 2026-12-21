from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.templating import Jinja2Templates

from . import enums
from sqlalchemy.orm import object_session

from .config import banco_temporario, get_settings
from .models import Notificacao
from .security import csrf_token
from .tema import ativo as tema_ativo
from .validators import fmt_cnpj, fmt_cpf_cnpj, fmt_moeda, fmt_pct, fmt_telefone, rotulo_documento

TZ = ZoneInfo("America/Sao_Paulo")


def fmt_data_hora(valor: datetime | None, formato: str = "%d/%m/%Y %H:%M") -> str:
    """Banco guarda UTC; exibe no horário de Brasília."""
    if not valor:
        return ""
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=timezone.utc)
    return valor.astimezone(TZ).strftime(formato)


PASTA_ESTATICOS = Path(__file__).parent / "static"
PASTA_LOGOS = PASTA_ESTATICOS / "img" / "seguradoras"


def estatico(nome: str) -> str:
    """Endereço de um arquivo de /static com a data de alteração no fim (?v=...). Quando o CSS ou o JS muda,
    o endereço muda junto e o navegador baixa a versão nova em vez de usar a do cache."""
    try:
        versao = int((PASTA_ESTATICOS / nome).stat().st_mtime)
    except OSError:
        versao = 0
    return f"/static/{nome}?v={versao}"


def logo_seguradora(codigo: str) -> str | None:
    """Endereço do logotipo da seguradora, se o arquivo existir em static/img/seguradoras/<codigo>.<ext>
    (ex.: pottencial.png). Sem arquivo, a tela mostra as iniciais."""
    for ext in ("svg", "png", "webp", "jpg"):
        if (PASTA_LOGOS / f"{codigo.lower()}.{ext}").is_file():
            return f"/static/img/seguradoras/{codigo.lower()}.{ext}"
    return None


templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.filters.update(moeda=fmt_moeda, pct=fmt_pct, cpf=fmt_cpf_cnpj, rotulo_doc=rotulo_documento, cnpj=fmt_cnpj, telefone=fmt_telefone,
                             zip=lambda a, b: zip(a, b), dt=fmt_data_hora)
templates.env.globals.update(
    enums=enums,
    Perfil=enums.Perfil,
    Seguradora=enums.Seguradora,
    StatusResultado=enums.StatusResultado,
    logo_seguradora=logo_seguradora,
    estatico=estatico,
    tema=tema_ativo,
    app_name=get_settings().app_name,
    modo_seguradoras=get_settings().seguradoras_modo,
    homologacao=get_settings().homologacao,
    marca_dagua=get_settings().marca_dagua,
    banco_temporario=banco_temporario(get_settings().database_url),
    sinistros_url=get_settings().sinistros_base_url.rstrip("/"),
)


def render(request: Request, template: str, status_code: int = 200, **ctx):
    ctx.setdefault("usuario", getattr(request.state, "usuario", None))
    ctx["csrf"] = csrf_token(request)
    usuario = ctx["usuario"]
    if usuario is not None and "notificacoes_nao_lidas" not in ctx:
        sessao = object_session(usuario)
        ctx["notificacoes_nao_lidas"] = (
            sessao.query(Notificacao).filter_by(usuario_id=usuario.id, lida_em=None).count() if sessao else 0)
    if usuario is not None and "apolices_vencidas" not in ctx:
        from .services.comissoes import apolices_vencidas_pendentes  # import tardio: evita ciclo
        sessao = object_session(usuario)
        ctx["apolices_vencidas"] = apolices_vencidas_pendentes(sessao, usuario) if sessao else []
    ctx["flash"] = request.session.pop("flash", None)
    return templates.TemplateResponse(request, template, ctx, status_code=status_code)


def flash(request: Request, mensagem: str, tipo: str = "ok") -> None:
    request.session["flash"] = {"msg": mensagem, "tipo": tipo}
