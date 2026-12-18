"""Editar UMA conexão de corretora com seguradora (Cadastros > Corretoras > Conexões > Editar), só ADMIN."""

import json

from app.database import SessionLocal
from app.enums import Ambiente, Seguradora
from app.models import Auditoria, CredencialSeguradora, Corretora
from app.security import criptografar, criptografar_json, descriptografar, descriptografar_json

from .conftest import csrf, login

SEGREDO = "segredo-de-teste-nao-exibir"
CHAVE_EXTRA = "chave-extra-secreta-nao-exibir"


def _nova_conexao(seguradora=Seguradora.ALLIANZ, ambiente=Ambiente.HOMOLOGACAO, extras=None) -> int:
    with SessionLocal() as db:
        cor_id = db.query(Corretora).first().id
        db.query(CredencialSeguradora).filter_by(corretora_id=cor_id, seguradora=seguradora).delete()
        cred = CredencialSeguradora(corretora_id=cor_id, seguradora=seguradora, ambiente=ambiente,
                                    client_id="cliente-1234", client_secret_enc=criptografar(SEGREDO),
                                    codigo_corretor="C1", ativa=True,
                                    extras_enc=criptografar_json(extras) if extras else None)
        db.add(cred)
        db.commit()
        return cred.id


def _apagar(cred_id):
    with SessionLocal() as db:
        db.query(CredencialSeguradora).filter_by(id=cred_id).delete()
        db.commit()


def _form(client, cred_id, **campos):
    url = f"/cadastros/credenciais/{cred_id}/editar"
    base = {"ambiente": "HOMOLOGACAO", "base_url": "", "client_id": "cliente-1234", "client_secret": "",
            "codigo_corretor": "C1", "extras": "", "ativa": "on"}
    return dict(base, **campos, csrf_token=csrf(client, url))


def test_editar_conexao_preenche_a_tela_sem_mostrar_segredos(client):
    cred_id = _nova_conexao(extras={"produto": "123", "subscription_key": CHAVE_EXTRA})
    try:
        login(client, "admin@demo.local")
        html = client.get(f"/cadastros/corretoras/{_corretora(cred_id)}").text
        assert f"/cadastros/credenciais/{cred_id}/editar" in html
        r = client.get(f"/cadastros/credenciais/{cred_id}/editar")
        assert r.status_code == 200
        assert 'value="cliente-1234"' in r.text and 'value="C1"' in r.text and "123" in r.text
        assert SEGREDO not in r.text and CHAVE_EXTRA not in r.text and "••••••" in r.text
    finally:
        _apagar(cred_id)


def test_editar_conexao_altera_campos_mantem_segredos_e_audita_so_nomes(client):
    cred_id = _nova_conexao(extras={"produto": "123", "subscription_key": CHAVE_EXTRA})
    try:
        login(client, "admin@demo.local")
        extras = json.dumps({"produto": "456", "subscription_key": "••••••"})
        r = client.post(f"/cadastros/credenciais/{cred_id}/editar", follow_redirects=False,
                        data=_form(client, cred_id, ambiente="PRODUCAO", codigo_corretor="C2",
                                   base_url="https://api.exemplo.com.br", extras=extras))
        assert r.status_code == 303
        with SessionLocal() as db:
            cred = db.get(CredencialSeguradora, cred_id)
            assert cred.ambiente == Ambiente.PRODUCAO and cred.codigo_corretor == "C2"
            assert cred.base_url == "https://api.exemplo.com.br"
            assert descriptografar(cred.client_secret_enc) == SEGREDO          # em branco: mantido
            assert descriptografar_json(cred.extras_enc) == {"produto": "456", "subscription_key": CHAVE_EXTRA}
            reg = (db.query(Auditoria).filter_by(acao="ALTERAR", entidade="CredencialSeguradora")
                   .order_by(Auditoria.id.desc()).first())
        assert set(reg.campos.split(", ")) == {"ambiente", "base_url", "codigo_corretor", "extras.produto"}
        assert "HOMOLOGACAO -> PRODUCAO" in reg.detalhe
        texto = str(vars(reg))
        assert SEGREDO not in texto and CHAVE_EXTRA not in texto and "456" not in texto

        # Novo segredo e conexão desativada
        dados = _form(client, cred_id, ambiente="PRODUCAO", codigo_corretor="C2", client_secret="novo",
                      base_url="https://api.exemplo.com.br", extras=extras)
        dados.pop("ativa")  # caixa desmarcada: o navegador não envia o campo
        client.post(f"/cadastros/credenciais/{cred_id}/editar", data=dados)
        with SessionLocal() as db:
            cred = db.get(CredencialSeguradora, cred_id)
            assert descriptografar(cred.client_secret_enc) == "novo" and cred.ativa is False
    finally:
        _apagar(cred_id)


def test_editar_conexao_valida_ambiente_repetido_url_e_json(client):
    cred_id = _nova_conexao()
    outra = None
    try:
        with SessionLocal() as db:
            outra_cred = CredencialSeguradora(corretora_id=_corretora(cred_id), seguradora=Seguradora.ALLIANZ,
                                              ambiente=Ambiente.PRODUCAO, client_id="x")
            db.add(outra_cred)
            db.commit()
            outra = outra_cred.id
        login(client, "admin@demo.local")
        url = f"/cadastros/credenciais/{cred_id}/editar"
        r = client.post(url, data=_form(client, cred_id, ambiente="PRODUCAO"))
        assert r.status_code == 422 and "já tem uma conexão" in r.text
        r = client.post(url, data=_form(client, cred_id, base_url="http://inseguro.exemplo"))
        assert r.status_code == 422 and "https://" in r.text
        r = client.post(url, data=_form(client, cred_id, extras="{sem aspas}"))
        assert r.status_code == 422 and "JSON válido" in r.text
        r = client.post(url, data=_form(client, cred_id, extras=json.dumps({"api_key": "••••••"})))
        assert r.status_code == 422 and "api_key" in r.text
    finally:
        _apagar(cred_id)
        if outra:
            _apagar(outra)


def test_editar_conexao_too_mantem_as_opcoes_proprias(client):
    cred_id = _nova_conexao(Seguradora.TOO, extras={"x_tenant": "11222333000181", "rota_status": "sem_v3"})
    try:
        login(client, "admin@demo.local")
        html = client.get(f"/cadastros/credenciais/{cred_id}/editar").text
        assert "Só para a Too Seguros" in html and 'value="11222333000181"' in html
        assert '<option value="sem_v3" selected>' in html
        client.post(f"/cadastros/credenciais/{cred_id}/editar",
                    data=_form(client, cred_id, too_cx_x_tenant="11222333000181", too_cx_rota_status="sem_v3",
                               too_cx_pdf_cotacao="get"))
        with SessionLocal() as db:
            extras = descriptografar_json(db.get(CredencialSeguradora, cred_id).extras_enc)
        assert extras == {"x_tenant": "11222333000181", "rota_status": "sem_v3", "pdf_cotacao": "get"}
    finally:
        _apagar(cred_id)


def test_so_admin_edita_conexao(client):
    cred_id = _nova_conexao()
    try:
        for email in ("fedcorp@demo.local", "financeiro@demo.local", "cliente@demo.local"):
            login(client, email)
            r = client.get(f"/cadastros/credenciais/{cred_id}/editar", follow_redirects=False)
            assert r.status_code in (403, 404), (email, r.status_code)
            assert SEGREDO not in r.text and "cliente-1234" not in r.text
            r = client.post(f"/cadastros/credenciais/{cred_id}/editar", follow_redirects=False,
                            data={"ambiente": "PRODUCAO", "csrf_token": csrf(client, "/")})
            assert r.status_code in (403, 404), (email, r.status_code)
        with SessionLocal() as db:
            assert db.get(CredencialSeguradora, cred_id).ambiente == Ambiente.HOMOLOGACAO
    finally:
        _apagar(cred_id)


def _corretora(cred_id) -> int:
    with SessionLocal() as db:
        return db.get(CredencialSeguradora, cred_id).corretora_id
