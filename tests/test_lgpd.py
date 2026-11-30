"""Redefinição de senha por e-mail, trilha de auditoria e política de retenção/exclusão (LGPD)."""

import re
from datetime import timedelta

import pytest

from app.database import SessionLocal
from app.models import Auditoria, Cotacao, Documento, Usuario, agora
from app.routers import auth
from app.security import hash_senha, verificar_senha
from app.services import email, retencao

from .conftest import COTACAO_VALIDA, SENHA, csrf, login

EMAIL = "cliente@demo.local"
CPF = "52998224725"


def _ultimo(acao: str) -> Auditoria:
    with SessionLocal() as db:
        return db.query(Auditoria).filter_by(acao=acao).order_by(Auditoria.id.desc()).first()


def _nova_cotacao(client) -> int:
    login(client, EMAIL)
    r = client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, seguradoras=["TOO"], observacoes="ligar para o fiador",
                                                csrf_token=csrf(client, "/cotacoes/nova")), follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def _sair(client):
    client.post("/logout", data={"csrf_token": csrf(client, "/")})


# ---------- redefinição de senha ----------

@pytest.fixture
def caixa(monkeypatch):
    """Captura os e-mails em vez de enviar; restaura a senha de demonstração no fim."""
    enviados = []
    monkeypatch.setattr(email, "enviar", lambda para, assunto, texto: enviados.append((para, assunto, texto)) or True)
    yield enviados
    with SessionLocal() as db:
        u = db.query(Usuario).filter_by(email=EMAIL).one()
        u.senha_hash, u.tentativas_login, u.bloqueado_ate = hash_senha(SENHA), 0, None
        db.query(Auditoria).filter_by(acao="SENHA_PEDIDO").delete()
        db.commit()


def _pedir(client, endereco):
    return client.post("/senha/esqueci", data={"email": endereco, "csrf_token": csrf(client, "/senha/esqueci")})


def test_redefinir_senha_por_email(client, caixa):
    assert "Esqueci minha senha" in client.get("/login").text
    r = _pedir(client, EMAIL)
    assert r.status_code == 200 and "Se o e-mail estiver cadastrado" in r.text
    assert len(caixa) == 1 and caixa[0][0] == EMAIL
    token = re.search(r"/senha/redefinir\?token=(\S+)", caixa[0][2]).group(1)
    assert client.get(f"/senha/redefinir?token={token}").status_code == 200

    dados = {"token": token, "csrf_token": csrf(client, f"/senha/redefinir?token={token}")}
    assert client.post("/senha/redefinir", data={**dados, "senha": "curta", "repetir": "curta"}).status_code == 422
    assert client.post("/senha/redefinir", data={**dados, "senha": "NovaSenha@1", "repetir": "outra"}).status_code == 422
    r = client.post("/senha/redefinir", data={**dados, "senha": "NovaSenha@1", "repetir": "NovaSenha@1"})
    assert "Senha redefinida" in r.text
    with SessionLocal() as db:
        assert verificar_senha("NovaSenha@1", db.query(Usuario).filter_by(email=EMAIL).one().senha_hash)
    assert _ultimo("SENHA_REDEFINIDA").usuario_email == EMAIL
    # o link é de uso único: depois de trocar a senha deixa de valer
    assert client.get(f"/senha/redefinir?token={token}").status_code == 400
    assert client.post("/senha/redefinir", data={**dados, "senha": "OutraSenha@2", "repetir": "OutraSenha@2"}).status_code == 400


def test_pedido_para_email_desconhecido_tem_a_mesma_resposta_e_nao_envia(client, caixa):
    r = _pedir(client, "ninguem@exemplo.com")
    assert r.status_code == 200 and "Se o e-mail estiver cadastrado" in r.text and not caixa


def test_link_vencido_ou_adulterado_e_limite_de_pedidos(client, caixa, monkeypatch):
    with SessionLocal() as db:
        token = auth.gerar_token_senha(db.query(Usuario).filter_by(email=EMAIL).one())
    assert client.get(f"/senha/redefinir?token={token}x").status_code == 400
    assert client.get("/senha/redefinir").status_code == 400
    monkeypatch.setattr(auth, "MINUTOS_LINK_SENHA", -1)  # qualquer link já está vencido
    assert client.get(f"/senha/redefinir?token={token}").status_code == 400
    for _ in range(auth.MAX_PEDIDOS_SENHA_HORA + 2):
        _pedir(client, EMAIL)
    assert len(caixa) == auth.MAX_PEDIDOS_SENHA_HORA


def test_redefinir_a_senha_libera_usuario_bloqueado(client, caixa):
    for _ in range(auth.MAX_TENTATIVAS):
        client.post("/login", data={"email": EMAIL, "senha": "errada", "csrf_token": csrf(client)})
    assert _ultimo("LOGIN_BLOQUEADO").usuario_email == EMAIL
    _pedir(client, EMAIL)
    token = re.search(r"token=(\S+)", caixa[0][2]).group(1)
    client.post("/senha/redefinir", data={"token": token, "senha": "NovaSenha@1", "repetir": "NovaSenha@1",
                                          "csrf_token": csrf(client, f"/senha/redefinir?token={token}")})
    login(client, EMAIL, "NovaSenha@1")


# ---------- auditoria ----------

def test_movimentacoes_ficam_na_trilha_sem_dados_pessoais(client):
    cot_id = _nova_cotacao(client)
    client.get(f"/cotacoes/{cot_id}")
    with SessionLocal() as db:
        registros = db.query(Auditoria).filter_by(entidade="Cotacao", entidade_id=cot_id).all()
        assert {"CRIAR", "VISUALIZAR"} <= {r.acao for r in registros}
        assert all(r.usuario_email == EMAIL and r.criado_em and r.ip for r in registros)
        tudo = " ".join(f"{r.detalhe}" for r in db.query(Auditoria).all())
        assert CPF not in tudo and "Maria da Silva" not in tudo
    assert _ultimo("LOGIN").usuario_email == EMAIL


def test_tela_de_auditoria_so_admin_e_sem_edicao(client):
    login(client, "fedcorp@demo.local")
    assert client.get("/auditoria").status_code == 403
    _sair(client)
    login(client, "admin@demo.local")
    html = client.get("/auditoria?acao=LOGIN").text
    assert "Política de retenção" in html and "admin@demo.local" in html
    assert client.post("/auditoria/1/excluir", data={"csrf_token": csrf(client, "/auditoria")}).status_code in (404, 405)


def test_admin_desbloqueia_usuario(client):
    with SessionLocal() as db:
        u = db.query(Usuario).filter_by(email=EMAIL).one()
        u.bloqueado_ate, uid = agora() + timedelta(minutes=10), u.id
        db.commit()
    login(client, "admin@demo.local")
    assert "Bloqueado até" in client.get("/cadastros/usuarios").text
    client.post(f"/cadastros/usuarios/{uid}/desbloquear", data={"csrf_token": csrf(client, "/cadastros/usuarios")})
    with SessionLocal() as db:
        assert db.get(Usuario, uid).bloqueado_ate is None
    assert _ultimo("DESBLOQUEAR").entidade_id == uid


# ---------- retenção e exclusão ----------

def _conferir_anonimizada(cot_id: int):
    with SessionLocal() as db:
        c = db.get(Cotacao, cot_id)
        assert c.anonimizada_em and c.nome == retencao.ANONIMO and c.cpf == "0" * 11
        assert not c.telefone and not c.email and not c.observacoes and c.logradouro == retencao.ANONIMO
        assert c.valor_aluguel and c.cidade and c.resultados  # números e resultados ficam
        assert all(r.resposta_bruta is None for r in c.resultados)
        assert db.query(Documento).filter_by(cotacao_id=cot_id).count() == 0


def test_exclusao_manual_dos_dados_pessoais_so_admin(client):
    cot_id = _nova_cotacao(client)
    with SessionLocal() as db:  # um documento anexo, que também precisa sumir
        db.add(Documento(cotacao_id=cot_id, tipo="OUTRO", nome_arquivo="rg.pdf", conteudo=b"%PDF"))
        db.commit()
    url = f"/cotacoes/{cot_id}/anonimizar"
    assert client.post(url, data={"csrf_token": csrf(client, f"/cotacoes/{cot_id}")}).status_code == 403
    _sair(client)
    login(client, "admin@demo.local")
    r = client.post(url, data={"csrf_token": csrf(client, f"/cotacoes/{cot_id}")})
    assert "Dados pessoais excluídos em" in r.text and "Maria da Silva" not in r.text
    _conferir_anonimizada(cot_id)
    reg = _ultimo("ANONIMIZAR")
    assert reg.entidade_id == cot_id and reg.usuario_email == "admin@demo.local" and "manual" in reg.detalhe
    # sem PDF depois de anonimizada
    r = client.post(f"/cotacoes/{cot_id}/pdf", data={"csrf_token": csrf(client, f"/cotacoes/{cot_id}")})
    assert "anonimizada" in r.text


def test_retencao_automatica_anonimiza_cotacoes_vencidas_e_apaga_logs_antigos(client):
    antiga, recente = _nova_cotacao(client), None
    _sair(client)
    recente = _nova_cotacao(client)
    with SessionLocal() as db:
        db.get(Cotacao, antiga).criado_em = agora() - timedelta(days=1826)
        db.add(Auditoria(acao="LOGIN", entidade="Usuario", criado_em=agora() - timedelta(days=1826), detalhe="velho"))
        db.commit()
        resultado = retencao.aplicar_retencao(db)
    assert resultado["cotacoes_anonimizadas"] == 1 and resultado["logs_apagados"] == 1
    _conferir_anonimizada(antiga)
    with SessionLocal() as db:
        assert db.get(Cotacao, recente).anonimizada_em is None and db.get(Cotacao, recente).cpf == CPF
        assert db.query(Auditoria).filter_by(detalhe="velho").count() == 0
        assert retencao.aplicar_retencao(db)["cotacoes_anonimizadas"] == 0  # repetir não refaz
    assert _ultimo("RETENCAO").usuario_email is None  # execução automática: "sistema"
