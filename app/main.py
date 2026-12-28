"""Ponto de entrada: uvicorn app.main:app"""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from .config import banco_temporario, get_settings, problema_na_configuracao
from .database import Base, SessionLocal, engine
from .enums import Perfil
from .models import Usuario
from .routers import (
    auditoria, auth, cadastros, comercial, consultas, cotacoes, documentos, financeiro, home, notificacoes,
    bloqueios, emails, relatorios, sinistros,
)
from .security import NaoAutenticado, hash_senha
from .services.conexoes import garantir_ambientes_padrao, garantir_seguradoras
from .services.cotacao_service import reconsultar_pendentes
from .services import auditoria as servico_auditoria
from .services import contexto, email
from .services.retencao import aplicar_retencao
from .seguradoras import eventos as eventos_seguradoras
from .templating import render

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("fianca")
settings = get_settings()
if problema_na_configuracao(settings):
    raise RuntimeError(problema_na_configuracao(settings))


def criar_admin_inicial() -> None:
    """Cria o primeiro ADMIN a partir de ADMIN_EMAIL/ADMIN_PASSWORD se não houver usuários."""
    with SessionLocal() as db:
        if db.query(Usuario).count() > 0:
            return
        if not (settings.admin_email and settings.admin_password):
            logger.warning("Nenhum usuário no banco e ADMIN_EMAIL/ADMIN_PASSWORD não definidos.")
            return
        db.add(Usuario(nome="Administrador", email=settings.admin_email.lower(),
                       senha_hash=hash_senha(settings.admin_password), perfil=Perfil.ADMIN))
        db.commit()
        logger.info("Usuário ADMIN inicial criado: %s", settings.admin_email)


def ajustar_banco_existente() -> None:
    """create_all cria tabelas novas mas não altera as existentes; aqui entram as colunas acrescentadas depois.

    Solução provisória até a adoção de migrações (Alembic).
    """
    pg = engine.dialect.name == "postgresql"
    falso, data_hora = ("FALSE", "TIMESTAMP WITH TIME ZONE") if pg else ("0", "DATETIME")
    novas = [
        ("administradoras", "consulta_automatica", f"BOOLEAN NOT NULL DEFAULT {falso}"),
        ("usuarios", "tentativas_login", "INTEGER NOT NULL DEFAULT 0"),
        ("usuarios", "bloqueado_ate", data_hora),
        ("cotacoes", "anonimizada_em", data_hora),
        ("administradoras", "comissao_pct", "NUMERIC(5, 2) NOT NULL DEFAULT 0"),
        ("administradoras", "gerente_id", "INTEGER REFERENCES gerentes_comerciais(id)"),
        ("administradoras", "logo", "BYTEA" if pg else "BLOB"),
        ("administradoras", "logo_mime", "VARCHAR(20)"),
        ("administradoras", "pdf_logo_fedcorp", f"BOOLEAN NOT NULL DEFAULT {'TRUE' if pg else '1'}"),
        ("administradoras", "pdf_logo_administradora", f"BOOLEAN NOT NULL DEFAULT {'TRUE' if pg else '1'}"),
        ("administradoras", "sinistros_chave_enc", "TEXT"),
        ("gerentes_comerciais", "comissao_pct", "NUMERIC(5, 2) NOT NULL DEFAULT 0"),
        ("apolices", "premio_liquido", "NUMERIC(12, 2)"),
        ("apolices", "inicio_vigencia", "DATE"),
        ("apolices", "fim_vigencia", "DATE"),
        ("apolices", "renovacao_de_id", "INTEGER REFERENCES apolices(id)"),
        ("apolices", "comissao_quitada_em", "DATE"),
        ("parcelas", "comissao_seguradora", "NUMERIC(12, 2) NOT NULL DEFAULT 0"),
        ("parcelas", "comissao_recebida_em", "DATE"),
        ("cotacao_resultados", "proxima_consulta_em", data_hora),
        ("cotacao_resultados", "consultar_ate", data_hora),
        ("cotacao_resultados", "consultas", "INTEGER NOT NULL DEFAULT 0"),
        ("cotacoes", "multiplo_garantia", "INTEGER NOT NULL DEFAULT 30"),
        ("contratacoes", "proprietario_estado_civil", "VARCHAR(20)"),
        ("contratacoes", "forma_pagamento", "VARCHAR(20)"),
        ("contratacoes", "parcelas", "INTEGER"),
        ("contratacoes", "desconto_pagamento_pct", "NUMERIC(5, 2) NOT NULL DEFAULT 0"),
        ("cotacoes", "imovel_habitado", f"BOOLEAN NOT NULL DEFAULT {falso}"),
        ("cotacoes", "desconto_pct", "NUMERIC(5, 2) NOT NULL DEFAULT 0"),
        ("cotacoes", "agravo_pct", "NUMERIC(5, 2) NOT NULL DEFAULT 0"),
        ("cotacoes", "parametros_seguradoras", "JSON"),
        ("auditoria", "usuario_perfil", "VARCHAR(20)"),
        ("auditoria", "ip_encaminhado", "VARCHAR(200)"),
        ("auditoria", "navegador", "VARCHAR(300)"),
        ("auditoria", "rota", "VARCHAR(200)"),
        ("auditoria", "origem", "VARCHAR(60)"),
        ("auditoria", "inicio_em", data_hora),
        ("auditoria", "duracao_ms", "INTEGER"),
        ("auditoria", "resultado", "VARCHAR(20)"),
        ("auditoria", "campos", "VARCHAR(500)"),
        ("usuarios", "senha_revertida_em", data_hora),
        ("reset_senha", "senha_anterior_hash", "VARCHAR(200)"),
        ("reset_senha", "senha_nova_marca", "VARCHAR(16)"),
        ("reset_senha", "troca_ip", "VARCHAR(45)"),
        ("reset_senha", "troca_navegador", "VARCHAR(300)"),
        ("reset_senha", "troca_meio", "VARCHAR(60)"),
    ]
    with engine.begin() as conn:
        inspetor = inspect(conn)
        for tabela, coluna, tipo in novas:
            if coluna not in {c["name"] for c in inspetor.get_columns(tabela)}:
                conn.execute(text(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}"))
                logger.info("Coluna %s.%s criada.", tabela, coluna)
        if pg:  # o documento do pretendente passou de 11 para 14 dígitos (SQLite não limita o tamanho)
            conn.execute(text("ALTER TABLE cotacoes ALTER COLUMN cpf TYPE VARCHAR(14)"))
        # create_all não cria índice novo em tabela que já existe
        inspetor = inspect(conn)
        for tabela in Base.metadata.sorted_tables:
            existentes = {i["name"] for i in inspetor.get_indexes(tabela.name)}
            for indice in tabela.indexes:
                if indice.name not in existentes:
                    indice.create(conn)
                    logger.info("Índice %s criado.", indice.name)


def _aplicar_retencao() -> None:
    with SessionLocal() as db:
        resultado = aplicar_retencao(db)
    if any(resultado.values()):
        logger.info("Política de retenção aplicada: %s", resultado)


async def _retencao_diaria() -> None:
    """Aplica a política de retenção (LGPD) na subida e depois uma vez por dia."""
    while True:
        try:
            await asyncio.to_thread(_aplicar_retencao)
        except Exception:  # noqa: BLE001 — a tarefa não pode morrer por uma falha pontual
            logger.exception("Falha ao aplicar a política de retenção.")
        await asyncio.sleep(24 * 60 * 60)


def _processar_fila_de_email() -> None:
    with SessionLocal() as db:
        email.processar_fila(db)


async def _worker_email(intervalo: int) -> None:
    """Envia os e-mails da fila. Um ciclo por vez: o próximo só começa depois que o anterior termina."""
    while True:
        try:
            await asyncio.to_thread(_processar_fila_de_email)
        except Exception:  # noqa: BLE001 — o worker não pode morrer por uma falha pontual
            logger.exception("Erro no worker de e-mail.")
        await asyncio.sleep(intervalo)


MINUTOS_ENTRE_VARREDURAS = 5


def _reconsultar_pendentes() -> None:
    with contexto.de_sistema("consulta periódica"), SessionLocal() as db:
        consultados = reconsultar_pendentes(db)
    if consultados:
        logger.info("Consulta periódica: %s resultado(s) consultado(s) de novo.", consultados)


async def _consulta_periodica() -> None:
    """A cada poucos minutos, consulta de novo as seguradoras que ficaram de responder depois.

    Cada resultado só é consultado quando chega a sua hora (CONSULTA_PERIODICA_MINUTOS).
    """
    while True:
        await asyncio.sleep(MINUTOS_ENTRE_VARREDURAS * 60)
        try:
            await asyncio.to_thread(_reconsultar_pendentes)
        except Exception:  # noqa: BLE001 — a tarefa não pode morrer por uma falha pontual
            logger.exception("Falha na consulta periódica das cotações pendentes.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # TODO: trocar por migrações Alembic antes de ir para produção.
    if banco_temporario(settings.database_url):
        logger.error("BANCO TEMPORÁRIO: DATABASE_URL não aponta para um Postgres. Os dados gravados neste "
                     "serviço serão APAGADOS a cada publicação ou reinício.")
    logger.info("Banco de dados: %s", engine.dialect.name)
    Base.metadata.create_all(engine)
    ajustar_banco_existente()
    criar_admin_inicial()
    with SessionLocal() as db:
        garantir_seguradoras(db)
        garantir_ambientes_padrao(db)
    tarefas = [asyncio.create_task(_retencao_diaria()), asyncio.create_task(_consulta_periodica())]
    if settings.email_worker_segundos > 0:
        logger.info("E-mail: provedor %s; worker a cada %s s.", email.provedor(), settings.email_worker_segundos)
        tarefas.append(asyncio.create_task(_worker_email(settings.email_worker_segundos)))
    yield
    for tarefa in tarefas:
        tarefa.cancel()


app = FastAPI(title=settings.app_name, lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, same_site="lax",
                   https_only=settings.session_https_only, max_age=60 * 60 * 10)
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")

for r in (auth.router, home.router, financeiro.router, cotacoes.router, documentos.router, comercial.router,
          cadastros.router, consultas.router, auditoria.router, notificacoes.router, relatorios.router,
          sinistros.router, emails.router, bloqueios.router):
    app.include_router(r)


# Toda chamada a uma seguradora (token, renovação, conector) vai para a trilha de auditoria.
eventos_seguradoras.registrar_ouvinte(servico_auditoria.registrar_evento_seguradora)


class _LimiteGeral:
    """Limite geral de requisições por IP e por minuto, na memória (não pesa no banco).

    Protege contra excesso de requisições de um mesmo endereço (robôs, scripts). Na memória vale por
    instância; com uma instância só (caso do Render hoje) é o limite inteiro. Ataque de volume (DDoS) se
    resolve na borda da hospedagem, não aqui.
    """

    def __init__(self) -> None:
        self.contagens: dict[str, tuple[float, int]] = {}

    def permitir(self, ip: str, maximo: int, agora_s: float) -> int:
        """0 = permitido; senão, segundos até liberar."""
        inicio, n = self.contagens.get(ip, (agora_s, 0))
        if agora_s - inicio >= 60:
            inicio, n = agora_s, 0
        self.contagens[ip] = (inicio, n + 1)
        if len(self.contagens) > 20000:  # limpeza das janelas vencidas
            self.contagens = {k: v for k, v in self.contagens.items() if agora_s - v[0] < 60}
        return 0 if n + 1 <= maximo else max(1, int(60 - (agora_s - inicio)))


limite_geral = _LimiteGeral()


@app.middleware("http")
async def _limite_de_requisicoes(request: Request, call_next):
    maximo = get_settings().limite_requisicoes_minuto
    caminho = request.url.path
    if maximo and not caminho.startswith("/static") and caminho != "/healthz":
        espera = limite_geral.permitir(contexto.ip_da_requisicao(request), maximo, time.monotonic())
        if espera:
            return HTMLResponse("<h1>Muitas requisições</h1><p>Aguarde um minuto e tente de novo.</p>",
                                status_code=429, headers={"Retry-After": str(espera), "Cache-Control": "no-store"})
    return await call_next(request)


@app.middleware("http")
async def _cabecalhos_de_seguranca(request: Request, call_next):
    marca = contexto.abrir(contexto.de_requisicao(request))  # quem/de onde, para a auditoria
    try:
        resposta = await call_next(request)
    finally:
        contexto.fechar(marca)
    resposta.headers.setdefault("X-Frame-Options", "DENY")            # não pode ser embutido em outro site
    resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
    resposta.headers.setdefault("Referrer-Policy", "same-origin")
    if not request.url.path.startswith("/static") and request.url.path != "/tema.css":
        # Páginas com dados pessoais não ficam no cache do navegador nem de proxies.
        resposta.headers["Cache-Control"] = "no-store"
    return resposta


@app.exception_handler(NaoAutenticado)
async def _nao_autenticado(request: Request, _exc: NaoAutenticado):
    return RedirectResponse(f"/login?next={request.url.path}", status_code=303)


@app.exception_handler(StarletteHTTPException)
async def _http_erro(request: Request, exc: StarletteHTTPException):
    if request.url.path.startswith("/api/"):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return render(request, "erro.html", status_code=exc.status_code, codigo=exc.status_code, detalhe=exc.detail)


@app.get("/healthz", response_class=HTMLResponse, include_in_schema=False)
def healthz():
    return "ok"
