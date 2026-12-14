"""Segurança e LGPD: bloqueio de login, cabeçalhos e proteção das telas de cotação."""

from datetime import timedelta

from app.database import SessionLocal
from app.models import Limite, Usuario, agora
from app.routers.auth import MAX_TENTATIVAS

from .conftest import SENHA, csrf, login

EMAIL = "cliente@demo.local"


def _tentar(client, senha):
    return client.post("/login", data={"email": EMAIL, "senha": senha, "csrf_token": csrf(client), "next": "/"},
                       follow_redirects=False)


def _liberar_usuario(**campos):
    with SessionLocal() as db:
        u = db.query(Usuario).filter_by(email=EMAIL).one()
        u.tentativas_login, u.bloqueado_ate = 0, None
        for k, v in campos.items():
            setattr(u, k, v)
        db.commit()


def test_login_bloqueia_apos_senhas_erradas_e_libera_depois(client):
    try:
        for _ in range(MAX_TENTATIVAS - 1):
            assert _tentar(client, "errada").status_code == 401
        # a 3ª senha errada já bloqueia a conta neste IP
        r = _tentar(client, "errada")
        assert r.status_code == 429 and "Acesso bloqueado por 10 minutos após 3 tentativas" in r.text
        # bloqueado: nem a senha certa entra
        r = _tentar(client, SENHA)
        assert r.status_code == 429 and "Acesso bloqueado por" in r.text and int(r.headers["Retry-After"]) > 0
        # passado o prazo, volta a entrar e o contador zera
        with SessionLocal() as db:
            db.query(Limite).filter(Limite.chave.startswith("bloq:")).update(
                {Limite.janela_fim: agora() - timedelta(minutes=1)}, synchronize_session=False)
            db.commit()
        assert _tentar(client, SENHA).status_code == 303
        with SessionLocal() as db:
            u = db.query(Usuario).filter_by(email=EMAIL).one()
            assert u.tentativas_login == 0 and u.bloqueado_ate is None
    finally:
        _liberar_usuario()


def test_login_certo_zera_as_tentativas(client):
    try:
        for _ in range(MAX_TENTATIVAS - 1):
            _tentar(client, "errada")
        assert _tentar(client, SENHA).status_code == 303
        with SessionLocal() as db:
            assert db.query(Usuario).filter_by(email=EMAIL).one().tentativas_login == 0
    finally:
        _liberar_usuario()


def test_cabecalhos_de_seguranca(client):
    r = client.get("/login")
    assert r.headers["Cache-Control"] == "no-store" and r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "no-store" not in client.get("/static/style.css").headers.get("Cache-Control", "")


def test_telas_de_cotacao_sao_marcadas_como_protegidas(client):
    from app import templating
    login(client, EMAIL)
    for url in ("/cotacoes/nova", "/cotacoes", "/"):
        html = client.get(url).text
        assert 'class="protegido"' in html and "data-marca=" not in html, url  # marca d'água desligada (padrão)
    assert 'class="protegido"' not in client.get("/notificacoes").text

    templating.templates.env.globals["marca_dagua"] = True  # MARCA_DAGUA=true
    try:
        assert f'data-marca="{EMAIL}"' in client.get("/cotacoes").text
    finally:
        templating.templates.env.globals["marca_dagua"] = False


def test_aviso_de_banco_temporario_quando_hospedado_sem_postgres():
    from app.config import banco_temporario
    assert banco_temporario("sqlite:///./fianca.db", {"RENDER": "true"})
    assert not banco_temporario("postgresql+psycopg://u:p@h/db", {"RENDER": "true"})
    assert not banco_temporario("sqlite:///./fianca.db", {})  # desenvolvimento local
