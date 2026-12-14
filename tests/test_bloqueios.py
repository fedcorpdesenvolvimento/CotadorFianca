"""Bloqueio do login por IP e por conta, alertas, tela de bloqueios, IP real, recusa de links e de arquivos."""

import dataclasses
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.enums import Perfil
from app.main import app
from app.models import Administradora, Auditoria, Corretora, EmailFila, Limite, Usuario
from app.services import bloqueios

from .conftest import COTACAO_VALIDA, SENHA, csrf, login

CLIENTE = "cliente@demo.local"
FEDCORP = "fedcorp@demo.local"


@pytest.fixture(autouse=True)
def _sem_alertas_pendentes():
    """Os alertas criados aqui saem da fila no fim: não podem ocupar o lote do worker nos outros testes."""
    marco = _ultimo_email()
    yield
    with SessionLocal() as db:
        db.query(EmailFila).filter(EmailFila.id > marco).delete()
        db.commit()


def _cliente_no_ip(ip: str) -> TestClient:
    """Cliente cujo IP real (o último público do X-Forwarded-For) é `ip`."""
    return TestClient(app, headers={"X-Forwarded-For": ip})


SENHA_ERRADA = "Chute#Secreto-7781"


def _tentar(c: TestClient, email: str, senha: str = SENHA_ERRADA):
    return c.post("/login", data={"email": email, "senha": senha, "csrf_token": csrf(c), "next": "/"},
                  follow_redirects=False)


def _zerar_contas():
    with SessionLocal() as db:
        for u in db.query(Usuario).all():
            u.tentativas_login, u.bloqueado_ate = 0, None
        db.query(Limite).delete()
        db.commit()


def _emails_desde(marco: int) -> list[EmailFila]:
    with SessionLocal() as db:
        return db.query(EmailFila).filter(EmailFila.id > marco).all()


def _ultimo_email() -> int:
    with SessionLocal() as db:
        ultimo = db.query(EmailFila).order_by(EmailFila.id.desc()).first()
        return ultimo.id if ultimo else 0


def test_tres_erros_bloqueiam_a_conta_so_naquele_ip():
    try:
        marco = _ultimo_email()
        with _cliente_no_ip("200.10.10.1") as atacante:
            assert _tentar(atacante, CLIENTE).status_code == 401
            assert _tentar(atacante, CLIENTE).status_code == 401
            r = _tentar(atacante, CLIENTE)
            assert r.status_code == 429 and "Acesso bloqueado por 10 minutos" in r.text
            assert _tentar(atacante, CLIENTE, SENHA).status_code == 429  # nem a senha certa, daquele IP
        # o dono, de outro lugar, entra normalmente: ninguém trava a conta alheia de longe
        with _cliente_no_ip("200.10.10.2") as dono:
            assert _tentar(dono, CLIENTE, SENHA).status_code == 303
        avisos = [m for m in _emails_desde(marco) if m.para == CLIENTE]
        assert len(avisos) == 1 and "Tentativas de acesso" in avisos[0].assunto
        assert SENHA_ERRADA not in avisos[0].html  # a senha digitada nunca vai no alerta
    finally:
        _zerar_contas()


def test_ip_inventado_no_cabecalho_nao_escapa_do_bloqueio():
    """O atacante troca o 1º IP do X-Forwarded-For a cada tentativa; o IP real (o último) é o mesmo."""
    try:
        for n in range(3):
            with TestClient(app, headers={"X-Forwarded-For": f"9.9.9.{n}, 200.10.10.3"}) as c:
                r = _tentar(c, CLIENTE)
        assert r.status_code == 429
        with SessionLocal() as db:
            assert db.get(Limite, bloqueios.chave_conta_ip(
                db.query(Usuario).filter_by(email=CLIENTE).one().id, "200.10.10.3")) is not None
    finally:
        _zerar_contas()


def test_dez_erros_bloqueiam_o_ip_e_avisam_ti_admin_e_donos():
    try:
        marco = _ultimo_email()
        with _cliente_no_ip("200.10.10.4") as c:
            for n in range(8):
                assert _tentar(c, f"nao-existe-{n}@x.local").status_code == 401
            assert _tentar(c, CLIENTE).status_code == 401
            r = _tentar(c, FEDCORP)                                  # 10º erro
            assert r.status_code == 429 and "bloqueado por 30 minutos" in r.text
            # bloqueado: login (nem confere a senha) e "Esqueci minha senha"
            assert _tentar(c, FEDCORP, SENHA).status_code == 429
            r = c.post("/senha/esqueci", data={"email": CLIENTE, "csrf_token": csrf(c, "/senha/esqueci")})
            assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
        with _cliente_no_ip("200.10.10.5") as outro:                 # outro IP não é afetado
            assert _tentar(outro, FEDCORP, SENHA).status_code == 303
        mensagens = _emails_desde(marco)
        alertas = [m for m in mensagens if m.assunto.startswith("[Segurança] IP bloqueado")]
        with SessionLocal() as db:
            admins = {u.email for u in db.query(Usuario).filter_by(perfil=Perfil.ADMIN, ativo=True)}
        destinos = {m.para for m in alertas}
        assert {"suporte.ti@grupofedcorp.com.br", "ti@grupofedcorp.com.br"} <= destinos and admins <= destinos
        assert len(alertas) == len(destinos)                          # um alerta por destinatário, não por tentativa
        corpo = alertas[0].html
        assert "200.10.10.4" in corpo and CLIENTE in corpo and FEDCORP in corpo and ">8<" in corpo
        donos = {m.para for m in mensagens if m.assunto.startswith("Tentativas de acesso")}
        assert {CLIENTE, FEDCORP} <= donos
        with SessionLocal() as db:
            assert db.query(Auditoria).filter_by(acao="LOGIN_IP_BLOQUEADO", ip="200.10.10.4").count() == 1
    finally:
        _zerar_contas()


def test_dez_erros_de_ips_diferentes_bloqueiam_a_conta_inteira():
    try:
        marco = _ultimo_email()
        for n in range(5):  # 2 erros por IP: nenhum IP nem conta-IP chega ao limite
            with _cliente_no_ip(f"200.10.20.{n}") as c:
                _tentar(c, CLIENTE)
                r = _tentar(c, CLIENTE)
        assert r.status_code == 429 and "Conta bloqueada por 10 minutos após 10 tentativas" in r.text
        with _cliente_no_ip("200.10.20.99") as dono:
            r = _tentar(dono, CLIENTE, SENHA)
            assert r.status_code == 429 and "Conta bloqueada por segurança" in r.text
        assuntos = {(m.para, m.assunto.split(" — ")[0]) for m in _emails_desde(marco)}
        assert (CLIENTE, "Sua conta foi bloqueada por segurança") in assuntos
        assert ("ti@grupofedcorp.com.br", "[Segurança] Conta bloqueada") in assuntos
    finally:
        _zerar_contas()


def test_admin_ve_e_libera_bloqueios(client):
    try:
        with _cliente_no_ip("200.10.30.1") as c:
            for n in range(10):
                _tentar(c, f"ninguem-{n}@x.local")
        login(client, "admin@demo.local")
        pagina = client.get("/administrativo/bloqueios")
        assert pagina.status_code == 200 and "200.10.30.1" in pagina.text and "Seu IP, como o sistema enxerga" in pagina.text
        r = client.post("/administrativo/bloqueios/desbloquear",
                        data={"chave": bloqueios.chave_ip("200.10.30.1"), "csrf_token": csrf(client, "/administrativo/bloqueios")})
        assert "Bloqueio liberado" in r.text and "Nenhum bloqueio em vigor" in r.text
        with _cliente_no_ip("200.10.30.1") as c:
            assert _tentar(c, FEDCORP, SENHA).status_code == 303
        with SessionLocal() as db:
            assert db.query(Auditoria).filter_by(acao="DESBLOQUEAR", entidade="IP").count() >= 1
    finally:
        _zerar_contas()


def test_tela_de_bloqueios_so_para_admin(client):
    login(client, FEDCORP)
    assert client.get("/administrativo/bloqueios", follow_redirects=False).status_code in (403, 404)


def test_desbloquear_no_cadastro_libera_tambem_a_conta_por_ip(client):
    try:
        with _cliente_no_ip("200.10.40.1") as c:
            for _ in range(3):
                _tentar(c, CLIENTE)
        login(client, "admin@demo.local")
        with SessionLocal() as db:
            uid = db.query(Usuario).filter_by(email=CLIENTE).one().id
        client.post(f"/cadastros/usuarios/{uid}/desbloquear", data={"csrf_token": csrf(client, "/cadastros/usuarios")})
        with _cliente_no_ip("200.10.40.1") as c:
            assert _tentar(c, CLIENTE, SENHA).status_code == 303
    finally:
        _zerar_contas()


def test_limite_geral_de_requisicoes(monkeypatch):
    import app.main as principal
    original = principal.get_settings()
    monkeypatch.setattr(principal, "get_settings", lambda: dataclasses.replace(original, limite_requisicoes_minuto=5))
    principal.limite_geral.contagens.clear()
    try:
        with _cliente_no_ip("200.10.50.1") as c:
            codigos = [c.get("/login").status_code for _ in range(6)]
            assert codigos[:5] == [200] * 5 and codigos[5] == 429
            assert c.get("/static/style.css").status_code == 200   # arquivos estáticos não contam
        with _cliente_no_ip("200.10.50.2") as outro:
            assert outro.get("/login").status_code == 200
    finally:
        principal.limite_geral.contagens.clear()


def _nova_cotacao(client, **extra):
    with SessionLocal() as db:
        adm_id, cor_id = db.query(Administradora).first().id, db.query(Corretora).first().id
    dados = dict(COTACAO_VALIDA, administradora_id=str(adm_id), corretora_id=str(cor_id), seguradoras=["TOO"],
                 csrf_token=csrf(client, "/cotacoes/nova"), **extra)
    return client.post("/cotacoes/nova", data=dados, follow_redirects=False)


def test_campos_de_texto_nao_aceitam_links(client):
    login(client, FEDCORP)
    r = _nova_cotacao(client, observacoes="baixe o boleto em www.site-falso.com")
    assert r.status_code == 400 and "Não é permitido incluir links" in r.text and "observacoes" in r.text
    # e-mail continua valendo (não é link)
    assert _nova_cotacao(client, observacoes="Contato do locador: joao@empresa.com.br").status_code == 303


def test_pdf_com_javascript_nao_e_anexado(client):
    login(client, FEDCORP)
    pagina = _nova_cotacao(client).headers["location"]
    pdf = b"%PDF-1.7\n1 0 obj << /OpenAction << /S /JavaScript /JS (app.alert(1)) >> >> endobj"
    r = client.post(f"{pagina}/documentos", data={"tipo": "OUTRO", "csrf_token": csrf(client, pagina)},
                    files={"arquivo": ("proposta.pdf", pdf, "application/pdf")})
    assert "Arquivo não anexado" in r.text and "JavaScript" in r.text


def test_planilha_com_link_ou_macro_e_recusada(client):
    login(client, "admin@demo.local")
    csv = "nome;documento;email\nCorretor Teste;111.444.777-35;www.site-falso.com\n".encode()
    r = client.post("/cadastros/corretores/importar", data={"csrf_token": csrf(client, "/cadastros/corretores/importar")},
                    files={"arquivo": ("c.csv", csv, "text/csv")})
    assert r.status_code == 200  # a coluna email aceita endereço; o erro, se houver, é de validação de e-mail
    csv = "nome;documento\nVeja premio.xyz;111.444.777-35\n".encode()
    r = client.post("/cadastros/corretores/importar", data={"csrf_token": csrf(client, "/cadastros/corretores/importar")},
                    files={"arquivo": ("c.csv", csv, "text/csv")})
    assert "não é permitido incluir links" in r.text
    pacote = io.BytesIO()
    with zipfile.ZipFile(pacote, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/vbaProject.bin", b"\x00")
    r = client.post("/cadastros/corretores/importar", data={"csrf_token": csrf(client, "/cadastros/corretores/importar")},
                    files={"arquivo": ("c.xlsx", pacote.getvalue(), "application/octet-stream")})
    assert "contém macro" in r.text
