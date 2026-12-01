"""E-mails: fila com novas tentativas, provedores, recuperação de senha e boas-vindas. Nada é enviado de verdade."""

import hashlib
import re
from datetime import timedelta
from types import SimpleNamespace

import pytest
import responses
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import SessionLocal
from app.main import app
from app.models import EmailFila, Limite, ResetSenha, Usuario, agora
from app.routers import auth
from app.security import hash_senha, verificar_senha
from app.services import acesso, email, retencao

from .conftest import SENHA, csrf, login

EMAIL = "cliente@demo.local"
NOVOS = ["nova.pessoa@teste.local", "sem.email@teste.local", "colega@teste.local"]


@pytest.fixture(autouse=True)
def _limpo():
    """Cada teste começa e termina sem fila, sem links, sem contadores e com a senha de demonstração."""
    def limpar():
        with SessionLocal() as db:
            for modelo in (EmailFila, ResetSenha, Limite):
                db.query(modelo).delete()
            db.query(Usuario).filter(Usuario.email.in_(NOVOS)).delete(synchronize_session=False)
            u = db.query(Usuario).filter_by(email=EMAIL).one()
            u.senha_hash, u.tentativas_login, u.bloqueado_ate = hash_senha(SENHA), 0, None
            db.commit()
    limpar()
    yield
    limpar()


def _fila(para=None) -> list[EmailFila]:
    with SessionLocal() as db:
        q = db.query(EmailFila).order_by(EmailFila.id)
        return (q.filter_by(para=para) if para else q).all()


def _pedir(client, endereco):
    return client.post("/senha/esqueci", data={"email": endereco, "csrf_token": csrf(client, "/senha/esqueci")})


def _token(mensagem: EmailFila) -> str:
    return re.search(r"/senha/redefinir\?token=([0-9a-f]{64})", mensagem.html).group(1)


def _definir(client, token, senha, repetir=None):
    return client.post("/senha/redefinir", data={"token": token, "senha": senha, "repetir": repetir or senha,
                                                 "csrf_token": csrf(client, "/senha/esqueci")})


# ---------- recuperação de senha ----------

def test_recuperacao_de_senha_ponta_a_ponta(client):
    with TestClient(app) as outra_sessao:  # o mesmo usuário já logado em outro navegador
        login(outra_sessao, EMAIL)
        assert outra_sessao.get("/cotacoes").status_code == 200

        assert "Esqueci minha senha" in client.get("/login").text
        r = _pedir(client, EMAIL)
        assert r.status_code == 200 and "Se o e-mail estiver cadastrado" in r.text and "1 hora" in r.text
        (mensagem,) = _fila(EMAIL)
        assert "Redefinição de senha" in mensagem.assunto and mensagem.sensivel and mensagem.enviado_em is None
        assert "http://testserver/static/img/logo-fedcorp.png" in mensagem.html and "Definir nova senha" in mensagem.html
        token = _token(mensagem)
        with SessionLocal() as db:  # no banco fica só o hash do token
            (registro,) = db.query(ResetSenha).all()
            assert registro.token_hash == hashlib.sha256(token.encode()).hexdigest() and registro.token_hash != token
            assert not registro.usado and registro.tipo == "RESET"

        assert client.get(f"/senha/redefinir?token={token}").status_code == 200
        assert _definir(client, token, "curta").status_code == 422
        assert _definir(client, token, "NovaSenha@1", "outra").status_code == 422
        assert "Senha definida" in _definir(client, token, "NovaSenha@1").text
        with SessionLocal() as db:
            assert verificar_senha("NovaSenha@1", db.query(Usuario).filter_by(email=EMAIL).one().senha_hash)
        # uso único, e os logins antigos caem
        assert client.get(f"/senha/redefinir?token={token}").status_code == 400
        assert _definir(client, token, "OutraSenha@2").status_code == 400
        assert outra_sessao.get("/cotacoes", follow_redirects=False).status_code == 303
    login(client, EMAIL, "NovaSenha@1")


def test_resposta_neutra_e_limites_por_destinatario_e_por_ip(client):
    r = _pedir(client, "ninguem@exemplo.com")  # e-mail sem cadastro: mesma tela, nada na fila
    assert r.status_code == 200 and "Se o e-mail estiver cadastrado" in r.text and _fila() == []
    _pedir(client, EMAIL)
    r = _pedir(client, EMAIL)  # 2º pedido em menos de 2 minutos: aceita, mas não envia de novo
    assert r.status_code == 200 and "Se o e-mail estiver cadastrado" in r.text and len(_fila(EMAIL)) == 1
    for i in range(auth.PEDIDOS_POR_IP - 3):
        assert _pedir(client, f"outro{i}@exemplo.com").status_code == 200
    r = _pedir(client, "mais.um@exemplo.com")  # 6º pedido do mesmo IP em 15 minutos
    assert r.status_code == 429 and "Muitos pedidos" in r.text and int(r.headers["Retry-After"]) > 0


def test_link_vencido_adulterado_ou_de_usuario_inativo_nao_vale(client):
    _pedir(client, EMAIL)
    token = _token(_fila(EMAIL)[0])
    adulterado = token[:-1] + ("0" if token[-1] != "0" else "1")
    assert client.get(f"/senha/redefinir?token={adulterado}").status_code == 400
    assert client.get("/senha/redefinir?token=" + "0" * 64).status_code == 400
    assert client.get("/senha/redefinir").status_code == 400
    with SessionLocal() as db:
        db.query(ResetSenha).update({ResetSenha.expira_em: agora() - timedelta(minutes=1)})
        db.commit()
    assert client.get(f"/senha/redefinir?token={token}").status_code == 400
    assert _definir(client, token, "NovaSenha@1").status_code == 400
    with SessionLocal() as db:
        assert verificar_senha(SENHA, db.query(Usuario).filter_by(email=EMAIL).one().senha_hash)


# ---------- boas-vindas ----------

def _criar(client, **campos):
    dados = {"nome": "Nova Pessoa", "email": NOVOS[0], "perfil": "FEDCORP", "ativo": "on", **campos,
             "csrf_token": csrf(client, "/cadastros/usuarios/novo")}
    return client.post("/cadastros/usuarios/novo", data=dados)


def test_usuario_novo_recebe_email_com_o_link_do_portal_e_define_a_propria_senha(client):
    login(client, "admin@demo.local")
    assert 'name="enviar_email" checked' in client.get("/cadastros/usuarios/novo").text
    r = _criar(client, enviar_email="on")  # sem senha: o usuário define pelo link
    assert "Usuário salvo" in r.text and "entrou na fila de envio" in r.text
    (mensagem,) = _fila(NOVOS[0])
    assert mensagem.assunto.startswith("Seu acesso ao") and mensagem.sensivel
    assert 'href="http://testserver"' in mensagem.html and NOVOS[0] in mensagem.html  # portal e login
    assert "Definir minha senha" in mensagem.html and "senha temporária" not in mensagem.html.lower()
    with SessionLocal() as db:
        novo = db.query(Usuario).filter_by(email=NOVOS[0]).one()
        registro = db.query(ResetSenha).filter_by(usuario_id=novo.id).one()
        assert registro.tipo == "BOAS_VINDAS" and mensagem.usuario_id == novo.id
    client.post("/logout", data={"csrf_token": csrf(client, "/")})

    token = _token(mensagem)
    assert "Senha definida" in _definir(client, token, "MinhaSenha@1").text
    login(client, NOVOS[0], "MinhaSenha@1")


def test_sem_senha_e_sem_email_nao_cria_e_com_senha_o_email_e_opcional(client):
    login(client, "admin@demo.local")
    r = _criar(client, email=NOVOS[1])  # nem senha, nem e-mail de acesso: ninguém conseguiria entrar
    assert r.status_code == 422 and "Informe uma senha ou deixe marcado" in r.text
    r = _criar(client, email=NOVOS[1], senha="Senha@1234")
    assert "Usuário salvo" in r.text and "fila de envio" not in r.text and _fila(NOVOS[1]) == []
    with SessionLocal() as db:
        assert verificar_senha("Senha@1234", db.query(Usuario).filter_by(email=NOVOS[1]).one().senha_hash)


def test_enviar_acesso_pela_lista_respeita_o_alcance_do_cliente(client):
    with SessionLocal() as db:
        eu = db.query(Usuario).filter_by(email=EMAIL).one()
        meu_id, admin_id = eu.id, db.query(Usuario).filter_by(email="admin@demo.local").one().id
    login(client, EMAIL)
    pagina = "/cadastros/usuarios"
    assert "Enviar acesso" in client.get(pagina).text
    r = client.post(f"{pagina}/{meu_id}/enviar-acesso", data={"csrf_token": csrf(client, pagina)})
    assert "entrou na fila de envio" in r.text and len(_fila(EMAIL)) == 1
    assert client.post(f"{pagina}/{admin_id}/enviar-acesso", data={"csrf_token": csrf(client, pagina)}).status_code == 404
    assert _fila("admin@demo.local") == []


# ---------- worker e provedores ----------

def _com_provedor(monkeypatch, **campos):
    cfg = SimpleNamespace(**{**get_settings().__dict__, **campos})
    monkeypatch.setattr(email, "get_settings", lambda: cfg)


def _enfileirar(sensivel=False) -> int:
    with SessionLocal() as db:
        m = email.enfileirar(db, "Destino@Teste.Local", "Assunto de teste", "<p>corpo</p>", sensivel=sensivel)
        db.commit()
        return m.id


def test_simulacao_marca_como_enviada_e_apaga_o_corpo_com_link(client):
    comum, com_link = _enfileirar(), _enfileirar(sensivel=True)
    assert email.provedor() == email.SIMULACAO
    with SessionLocal() as db:
        assert email.processar_fila(db) == {"enviados": 2, "falhas": 0}
        assert db.get(EmailFila, comum).html == "<p>corpo</p>" and db.get(EmailFila, comum).para == "destino@teste.local"
        assert db.get(EmailFila, com_link).html == email.CORPO_REMOVIDO and db.get(EmailFila, com_link).enviado_em
        assert email.processar_fila(db) == {"enviados": 0, "falhas": 0}  # nada sai duas vezes


@responses.activate
def test_brevo_falha_tenta_de_novo_com_espera_crescente_e_admin_reenvia(client, monkeypatch):
    _com_provedor(monkeypatch, brevo_api_key="chave-brevo", mail_from='"Fedcorp Fiança" <chamados@teste.local>')
    assert email.provedor() == email.BREVO
    mid = _enfileirar()
    responses.post(email.BREVO_URL, status=401, json={"message": "Key not found"})
    with SessionLocal() as db:
        assert email.processar_fila(db) == {"enviados": 0, "falhas": 1}
        m = db.get(EmailFila, mid)
        assert m.tentativas == 1 and m.erro.startswith("Brevo 401") and m.enviado_em is None
        espera = (m.proxima_em.replace(tzinfo=None) - agora().replace(tzinfo=None)).total_seconds()
        assert 30 < espera <= 60  # 1ª falha: 1 minuto
        assert email.processar_fila(db) == {"enviados": 0, "falhas": 0}  # ainda não chegou a hora
        m.tentativas, m.proxima_em = email.MAX_TENTATIVAS, agora() - timedelta(minutes=1)
        db.commit()
        assert email.processar_fila(db) == {"enviados": 0, "falhas": 0}  # esgotou: fica parada
    pedido = responses.calls[0].request
    assert pedido.headers["api-key"] == "chave-brevo"
    assert b'"sender": {"name": "Fedcorp Fian' in pedido.body and b'"email": "chamados@teste.local"' in pedido.body

    login(client, "admin@demo.local")
    tela = client.get("/administrativo/emails").text
    assert "Brevo" in tela and "Parada" in tela and "Brevo 401" in tela and "destino@teste.local" in tela
    r = client.post(f"/administrativo/emails/{mid}/reenviar", data={"csrf_token": csrf(client, "/administrativo/emails")})
    assert "volta para a fila" in r.text
    responses.replace(responses.POST, email.BREVO_URL, status=201, json={"messageId": "abc"})
    with SessionLocal() as db:
        assert email.processar_fila(db) == {"enviados": 1, "falhas": 0}
        assert db.get(EmailFila, mid).enviado_em and db.get(EmailFila, mid).erro is None
    r = client.post(f"/administrativo/emails/{mid}/reenviar", data={"csrf_token": csrf(client, "/administrativo/emails")})
    assert "já foi enviada" in r.text


def test_smtp_usa_starttls_login_e_remetente_configurado(client, monkeypatch):
    chamadas = []

    class ServidorFalso:
        def __init__(self, host, porta, timeout):
            chamadas.append(("conectar", host, porta))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context):
            chamadas.append(("starttls",))

        def login(self, usuario, senha):
            chamadas.append(("login", usuario, senha))

        def send_message(self, msg):
            chamadas.append(("enviar", msg["From"], msg["To"], msg["Subject"], msg.get_body(("html",)).get_content()))

    monkeypatch.setattr(email.smtplib, "SMTP", ServidorFalso)
    _com_provedor(monkeypatch, smtp_host="smtp.teste.local", smtp_port=587, smtp_user="chamados@teste.local",
                  smtp_password="senha-de-app", smtp_tls=True, smtp_secure=False,
                  mail_from="Fedcorp <chamados@teste.local>")
    assert email.provedor() == email.SMTP
    _enfileirar()
    with SessionLocal() as db:
        assert email.processar_fila(db) == {"enviados": 1, "falhas": 0}
    assert [c[0] for c in chamadas] == ["conectar", "starttls", "login", "enviar"]
    assert chamadas[0][1:] == ("smtp.teste.local", 587) and chamadas[2][1:] == ("chamados@teste.local", "senha-de-app")
    de, para, assunto, corpo = chamadas[3][1:]
    assert "chamados@teste.local" in de and para == "destino@teste.local" and assunto == "Assunto de teste"
    assert "<p>corpo</p>" in corpo


def test_tela_da_fila_so_admin_e_avisa_quando_e_simulacao(client):
    _enfileirar()
    login(client, "fedcorp@demo.local")
    assert client.get("/administrativo/emails").status_code == 403
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    login(client, "admin@demo.local")
    tela = client.get("/administrativo/emails").text
    assert "Simulação" in tela and "não chegam a ninguém" in tela and "Na fila" in tela and "Reenviar" in tela
    assert "Fila de e-mails" in tela.split('class="menu"')[1]


def test_retencao_apaga_emails_antigos_links_vencidos_e_contadores(client):
    antigo, recente = _enfileirar(), _enfileirar()
    with SessionLocal() as db:
        u = db.query(Usuario).filter_by(email=EMAIL).one()
        db.get(EmailFila, antigo).criado_em = agora() - timedelta(days=91)
        vencido, valido = acesso.criar_token(db, u), acesso.criar_token(db, u)
        db.flush()
        db.get(ResetSenha, hashlib.sha256(vencido.encode()).hexdigest()).expira_em = agora() - timedelta(days=2)
        db.add(Limite(chave="reset:ip:antigo", contagem=3, janela_fim=agora() - timedelta(days=2)))
        db.add(Limite(chave="reset:ip:atual", contagem=1, janela_fim=agora() + timedelta(minutes=5)))
        db.commit()
        retencao.aplicar_retencao(db)
        assert db.get(EmailFila, antigo) is None and db.get(EmailFila, recente) is not None
        assert db.query(ResetSenha).count() == 1 and acesso.token_valido(db, valido)
        assert [x.chave for x in db.query(Limite)] == ["reset:ip:atual"]
