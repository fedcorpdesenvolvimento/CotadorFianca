"""Esqueci minha senha amarrado: regra de senha, só o link mais recente vale, aviso "Foi você?",
reversão "Não fui eu" (restaura/trava, derruba sessões, avisa a TI) e liberação só pela TI."""

import re

import pytest
from fastapi.testclient import TestClient

from app.config import EMAIL_TI_PADRAO
from app.database import SessionLocal
from app.main import app
from app.models import Auditoria, EmailFila, Limite, ResetSenha, Usuario
from app.security import hash_senha, problema_na_senha, verificar_senha

from .conftest import SENHA, csrf, login

EMAIL = "cliente@demo.local"
TI = [e.strip() for e in EMAIL_TI_PADRAO.split(",")]


@pytest.fixture(autouse=True)
def _limpo():
    def limpar():
        with SessionLocal() as db:
            for modelo in (EmailFila, ResetSenha, Limite):
                db.query(modelo).delete()
            u = db.query(Usuario).filter_by(email=EMAIL).one()
            u.senha_hash, u.tentativas_login, u.bloqueado_ate, u.senha_revertida_em = hash_senha(SENHA), 0, None, None
            db.commit()
    limpar()
    yield
    limpar()


def _fila(para=None):
    with SessionLocal() as db:
        q = db.query(EmailFila).order_by(EmailFila.id)
        return (q.filter_by(para=para) if para else q).all()


def _pedir(client):
    return client.post("/senha/esqueci", data={"email": EMAIL, "csrf_token": csrf(client, "/senha/esqueci")})


def _link(mensagem, caminho):
    return re.search(rf"{caminho}\?token=([0-9a-f]{{64}})", mensagem.html).group(1)


def _redefinir(client, nova="NovaSenha@1"):
    _pedir(client)
    token = _link(_fila(EMAIL)[-1], "/senha/redefinir")
    r = client.post("/senha/redefinir", data={"token": token, "senha": nova, "repetir": nova,
                                              "csrf_token": csrf(client, "/senha/esqueci")})
    assert "Senha definida" in r.text
    return token


def _reverter(client, token):
    return client.post("/senha/reverter", data={"token": token, "csrf_token": csrf(client, "/senha/esqueci")})


def _ultima(acao):
    with SessionLocal() as db:
        return db.query(Auditoria).filter_by(acao=acao).order_by(Auditoria.id.desc()).first()


# ---------- regra de senha ----------

@pytest.mark.parametrize("senha, trecho", [
    ("curta1", "mínimo"), ("somenteletras", "letras e números"), ("1234567890", "letras e números"),
    ("Senha123", "fácil"), ("Fianca2026x", None), ("password1", "fácil"), ("aaaa1111", "fácil"), ("x" * 70 + "1é", "máximo"),
    ("cliente2026", "e-mail"),
])
def test_regra_de_senha(senha, trecho):
    problema = problema_na_senha(senha, EMAIL)
    assert (problema is None) if trecho is None else (trecho in problema)


def test_redefinicao_recusa_senha_fraca_ou_igual_a_atual(client):
    _pedir(client)
    token = _link(_fila(EMAIL)[0], "/senha/redefinir")
    dados = {"token": token, "csrf_token": csrf(client, "/senha/esqueci")}
    r = client.post("/senha/redefinir", data={**dados, "senha": SENHA, "repetir": SENHA})
    assert r.status_code == 422 and "diferente da atual" in r.text
    r = client.post("/senha/redefinir", data={**dados, "senha": "cliente2026", "repetir": "cliente2026"})
    assert r.status_code == 422 and "e-mail" in r.text
    assert r.headers["Referrer-Policy"] == "no-referrer"  # o token da URL não vaza para outro site


def test_so_o_link_mais_recente_vale(client):
    _pedir(client)
    primeiro = _link(_fila(EMAIL)[0], "/senha/redefinir")
    with SessionLocal() as db:  # pula a espera de 2 minutos entre e-mails ao mesmo destinatário
        db.query(Limite).delete()
        db.commit()
    _pedir(client)
    segundo = _link(_fila(EMAIL)[-1], "/senha/redefinir")
    assert client.get(f"/senha/redefinir?token={primeiro}").status_code == 400
    assert client.get(f"/senha/redefinir?token={segundo}").status_code == 200


# ---------- "Foi você?" e "Não fui eu" ----------

def test_troca_de_senha_avisa_e_nao_fui_eu_restaura_a_anterior_e_avisa_a_ti(client):
    with TestClient(app) as invasor:
        _redefinir(invasor)
        login(invasor, EMAIL, "NovaSenha@1")
        aviso = _fila(EMAIL)[-1]
        assert "A sua senha foi alterada" in aviso.assunto and aviso.sensivel
        assert "Esqueci minha senha" in aviso.html and "Não fui eu" in aviso.html and "IP de origem" in aviso.html
        token = _link(aviso, "/senha/reverter")
        with SessionLocal() as db:
            registro = db.query(ResetSenha).filter_by(tipo="REVERTER").one()
            assert registro.senha_anterior_hash and registro.troca_meio == "Esqueci minha senha"

        # Abrir o link (ou o leitor de e-mail abrir sozinho) não muda nada: só a confirmação muda.
        r = client.get(f"/senha/reverter?token={token}")
        assert r.status_code == 200 and "Não fui eu" in r.text and r.headers["Referrer-Policy"] == "no-referrer"
        with SessionLocal() as db:
            assert verificar_senha("NovaSenha@1", db.query(Usuario).filter_by(email=EMAIL).one().senha_hash)

        r = _reverter(client, token)
        assert r.status_code == 200 and "senha <b>anterior</b> voltou a valer" in r.text
        # a sessão aberta com a senha nova caiu; a senha anterior vale de novo
        assert invasor.get("/cotacoes", follow_redirects=False).status_code == 303
    login(client, EMAIL, SENHA)
    with SessionLocal() as db:
        u = db.query(Usuario).filter_by(email=EMAIL).one()
        assert u.senha_revertida_em is not None and not verificar_senha("NovaSenha@1", u.senha_hash)
        registro = db.query(ResetSenha).filter_by(tipo="REVERTER").one()
        assert registro.usado and registro.senha_anterior_hash is None  # hash da senha anterior apagado
    alertas = [m for m in _fila() if m.para in TI]
    assert sorted(m.para for m in alertas) == sorted(TI)
    assert all("[Segurança]" in m.assunto and m.sensivel and EMAIL in m.html for m in alertas)
    auditoria = _ultima("SENHA_REVERTIDA")
    assert auditoria.resultado == "OK" and "restaurada" in auditoria.detalhe and auditoria.navegador
    assert _reverter(client, token).status_code == 400  # uso único


def test_conta_revertida_nao_recebe_link_ate_a_ti_desbloquear(client):
    _redefinir(client)
    _reverter(client, _link(_fila(EMAIL)[-1], "/senha/reverter"))
    with SessionLocal() as db:
        db.query(Limite).delete()
        db.commit()
    antes = len(_fila(EMAIL))
    r = _pedir(client)
    assert "Se o e-mail estiver cadastrado" in r.text and len(_fila(EMAIL)) == antes  # resposta igual, nada enviado
    assert _ultima("SENHA_PEDIDO_BLOQUEADO").resultado == "RECUSADO"

    with SessionLocal() as db:
        uid = db.query(Usuario).filter_by(email=EMAIL).one().id
    # o próprio gestor da administradora (CLIENTE) não libera
    login(client, EMAIL)
    r = client.post(f"/cadastros/usuarios/{uid}/desbloquear", data={"csrf_token": csrf(client, "/cadastros/usuarios")})
    assert "só pode ser liberado pela equipe de TI" in r.text
    r = client.post(f"/cadastros/usuarios/{uid}/enviar-acesso", data={"csrf_token": csrf(client, "/cadastros/usuarios")})
    assert "precisa desbloqueá-la" in r.text
    with SessionLocal() as db:
        assert db.get(Usuario, uid).senha_revertida_em is not None
    # ADMIN (TI) libera
    with TestClient(app) as ti:
        login(ti, "admin@demo.local")
        assert "Senha revertida" in ti.get("/cadastros/usuarios").text
        ti.post(f"/cadastros/usuarios/{uid}/desbloquear", data={"csrf_token": csrf(ti, "/cadastros/usuarios")})
    with SessionLocal() as db:
        assert db.get(Usuario, uid).senha_revertida_em is None


def test_reversao_de_troca_antiga_trava_a_conta(client):
    _redefinir(client, "NovaSenha@1")
    token_antigo = _link(_fila(EMAIL)[-1], "/senha/reverter")
    with SessionLocal() as db:
        db.query(Limite).delete()
        db.commit()
    _redefinir(client, "OutraSenha@2")  # a senha mudou de novo depois
    r = _reverter(client, token_antigo)
    assert r.status_code == 200 and "sem senha válida" in r.text
    with SessionLocal() as db:
        u = db.query(Usuario).filter_by(email=EMAIL).one()
        assert not verificar_senha("OutraSenha@2", u.senha_hash) and not verificar_senha(SENHA, u.senha_hash)


def test_troca_pelo_cadastro_tambem_avisa_o_dono(client):
    login(client, "admin@demo.local")
    with SessionLocal() as db:
        alvo = db.query(Usuario).filter_by(email=EMAIL).one()
    url = f"/cadastros/usuarios/{alvo.id}"
    r = client.post(url, data={"nome": alvo.nome, "email": EMAIL, "perfil": "CLIENTE",
                               "administradora_id": str(alvo.administradora_id), "ativo": "on",
                               "senha": "TrocadaPelaTi9", "csrf_token": csrf(client, url)})
    assert "Usuário salvo" in r.text
    aviso = _fila(EMAIL)[-1]
    assert "A sua senha foi alterada" in aviso.assunto and "cadastro de usuários" in aviso.html
    assert _ultima("SENHA_ALTERADA").usuario_email == "admin@demo.local"
