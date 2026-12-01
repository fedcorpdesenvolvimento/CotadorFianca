"""Perfis de usuário: o que cada um enxerga no menu e o que o servidor permite."""

from datetime import date, timedelta

import pytest

from app.database import SessionLocal
from app.enums import Perfil, Seguradora, StatusResultado
from app.models import Administradora, Apolice, Cotacao, Usuario
from app.security import hash_senha, verificar_senha

from .conftest import COTACAO_VALIDA, SENHA, csrf, login

AREAS = {  # uma página de cada área
    "fianca": "/cotacoes", "cadastros": "/cadastros/corretores", "usuarios": "/cadastros/usuarios",
    "financeiro": "/financeiro/contas-a-pagar", "relatorios": "/relatorios/producao",
    "administrativo": "/auditoria", "sinistros": "/sinistros",
}
ACESSO = {  # perfil -> áreas liberadas
    "admin@demo.local": {"fianca", "cadastros", "usuarios", "financeiro", "relatorios", "administrativo", "sinistros"},
    "fedcorp@demo.local": {"fianca", "cadastros", "relatorios", "sinistros"},
    "financeiro@demo.local": {"financeiro", "relatorios"},
    "cliente@demo.local": {"fianca", "usuarios", "sinistros"},
}
GRUPOS = {  # perfil -> grupos do menu, na ordem
    "admin@demo.local": ["Fiança locatícia", "Cadastros", "Financeiro", "Relatórios", "Administrativo", "Sinistro"],
    "fedcorp@demo.local": ["Fiança locatícia", "Cadastros", "Relatórios", "Sinistro"],
    "financeiro@demo.local": ["Financeiro", "Relatórios"],
    "cliente@demo.local": ["Fiança locatícia", "Cadastros", "Sinistro"],
}


def _sair(client):
    client.post("/logout", data={"csrf_token": csrf(client, "/login")})


@pytest.mark.parametrize("email", list(ACESSO))
def test_cada_perfil_acessa_so_as_suas_areas_no_servidor_e_no_menu(client, email):
    login(client, email)
    for area, url in AREAS.items():
        esperado = 200 if area in ACESSO[email] else 403
        assert client.get(url).status_code == esperado, f"{email} em {area}"
    pagina = client.get(AREAS[sorted(ACESSO[email])[0]]).text
    menu = pagina.split('class="menu"')[1].split("menu-rodape")[0]
    grupos = [g.split("<span>")[1].split("</span>")[0] for g in menu.split("<summary>")[1:]]
    assert grupos == GRUPOS[email]


def test_financeiro_cai_no_contas_a_pagar_e_nao_ve_cotacoes(client):
    login(client, "financeiro@demo.local")
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/financeiro/contas-a-pagar"
    html = client.get("/financeiro/contas-a-pagar").text
    assert 'id="sino"' not in html and "/cotacoes/nova" not in html
    for url in ("/cotacoes/nova", "/documentos", "/sinistros/novo", "/cadastros/administradoras"):
        assert client.get(url).status_code == 403, url
    assert client.post("/api/consultas/cep", data={"cep": "01310100", "csrf_token": csrf(
        client, "/financeiro/contas-a-pagar")}).status_code == 403


def test_fedcorp_emite_a_apolice_mas_nao_ve_comissoes_nem_o_financeiro(client):
    login(client, "fedcorp@demo.local")
    with SessionLocal() as db:
        adm_id = db.query(Usuario).filter_by(email="cliente@demo.local").one().administradora_id
        cor_id = db.get(Administradora, adm_id).corretora_padrao_id
    r = client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, administradora_id=str(adm_id), corretora_id=str(cor_id),
                                                seguradoras=[s.value for s in Seguradora],
                                                csrf_token=csrf(client, "/cotacoes/nova")), follow_redirects=False)
    pagina = r.headers["location"]
    cot_id = int(pagina.rsplit("/", 1)[1])
    with SessionLocal() as db:
        resultado_id = next(x.id for x in db.get(Cotacao, cot_id).resultados if x.status == StatusResultado.ACEITA)
    html = client.get(pagina).text
    assert "Registrar apólice emitida" in html and "Comissões e apólice" not in html and "Repasse total" not in html
    hoje = date.today()
    r = client.post(f"{pagina}/apolice", data={
        "resultado_id": str(resultado_id), "numero": "AP-PERFIL-1", "parcelas": "2",
        "primeiro_vencimento": hoje.isoformat(), "inicio_vigencia": hoje.isoformat(),
        "fim_vigencia": (hoje + timedelta(days=365)).isoformat(), "csrf_token": csrf(client, pagina)})
    assert "Apólice registrada com 2 parcela(s)" in r.text and r.url.path == pagina  # volta para a cotação
    assert "AP-PERFIL-1" in r.text and "/financeiro/apolices/" not in r.text
    with SessionLocal() as db:
        ap_id = db.query(Apolice).filter_by(numero="AP-PERFIL-1").one().id
    assert client.get(f"/financeiro/apolices/{ap_id}").status_code == 403
    for url in (f"/financeiro/apolices/{ap_id}/quitar", f"/financeiro/apolices/{ap_id}/renovar",
                f"/cotacoes/{cot_id}/corretores"):
        assert client.post(url, data={"csrf_token": csrf(client, pagina)}).status_code == 403, url
    assert "/financeiro/apolices/" not in client.get("/relatorios/producao").text
    _sair(client)
    login(client, "financeiro@demo.local")  # o Financeiro abre a apólice, mas não a cotação
    apolice = client.get(f"/financeiro/apolices/{ap_id}")
    assert apolice.status_code == 200 and f'href="/cotacoes/{cot_id}"' not in apolice.text
    assert client.get(f"/cotacoes/{cot_id}").status_code == 403


@pytest.fixture
def outra_administradora():
    """Outra administradora com um usuário Cliente, para conferir que um cliente não alcança o outro."""
    with SessionLocal() as db:
        adm = Administradora(razao_social="Outra Administradora Ltda", cnpj="04252011000110")
        db.add(adm)
        db.flush()
        outro = Usuario(nome="Usuário de Outra", email="outro@outra.local", senha_hash=hash_senha(SENHA),
                        perfil=Perfil.CLIENTE, administradora_id=adm.id)
        db.add(outro)
        db.commit()
        ids = adm.id, outro.id
    yield ids
    with SessionLocal() as db:
        db.query(Usuario).filter(Usuario.email.in_(["outro@outra.local", "novo@imobiliaria.local"])).delete()
        db.query(Administradora).filter_by(cnpj="04252011000110").delete()
        db.commit()


def test_cliente_gerencia_so_os_usuarios_cliente_da_propria_administradora(client, outra_administradora):
    outra_adm_id, outro_id = outra_administradora
    with SessionLocal() as db:
        eu = db.query(Usuario).filter_by(email="cliente@demo.local").one()
        meu_id, minha_adm = eu.id, eu.administradora_id
        admin_id = db.query(Usuario).filter_by(email="admin@demo.local").one().id
    login(client, "cliente@demo.local")
    lista = client.get("/cadastros/usuarios").text
    assert "cliente@demo.local" in lista and "admin@demo.local" not in lista and "outro@outra.local" not in lista
    # não abre usuário de outra administradora nem da Fedcorp
    for alheio in (outro_id, admin_id):
        assert client.get(f"/cadastros/usuarios/{alheio}").status_code == 404
        assert client.post(f"/cadastros/usuarios/{alheio}", data={
            "nome": "Invadido", "email": "x@x.com", "senha": "NovaSenha@1", "ativo": "on",
            "csrf_token": csrf(client, "/cadastros/usuarios")}).status_code == 404
        assert client.post(f"/cadastros/usuarios/{alheio}/desbloquear", data={
            "csrf_token": csrf(client, "/cadastros/usuarios")}).status_code == 404
    formulario = client.get("/cadastros/usuarios/novo").text
    assert 'name="perfil"' not in formulario and 'name="administradora_id"' not in formulario

    # mesmo forçando perfil e administradora no envio, o novo usuário nasce Cliente da administradora de quem cadastra
    r = client.post("/cadastros/usuarios/novo", data={
        "nome": "Novo Colega", "email": "novo@imobiliaria.local", "senha": "Senha@1234", "ativo": "on",
        "perfil": "ADMIN", "administradora_id": str(outra_adm_id), "csrf_token": csrf(client, "/cadastros/usuarios/novo")})
    assert "Usuário salvo" in r.text and "novo@imobiliaria.local" in r.text
    with SessionLocal() as db:
        novo = db.query(Usuario).filter_by(email="novo@imobiliaria.local").one()
        assert novo.perfil == Perfil.CLIENTE and novo.administradora_id == minha_adm
        assert verificar_senha("Senha@1234", novo.senha_hash)
        novo_id = novo.id
    # edita o colega, mas não desativa a si mesmo
    r = client.post(f"/cadastros/usuarios/{novo_id}", data={
        "nome": "Novo Colega Editado", "email": "novo@imobiliaria.local", "csrf_token": csrf(client, "/cadastros/usuarios")})
    assert "Usuário salvo" in r.text
    with SessionLocal() as db:
        assert db.get(Usuario, novo_id).nome == "Novo Colega Editado" and not db.get(Usuario, novo_id).ativo
    r = client.post(f"/cadastros/usuarios/{meu_id}", data={
        "nome": "Cliente Imobiliária", "email": "cliente@demo.local", "csrf_token": csrf(client, "/cadastros/usuarios")})
    assert r.status_code == 422 and "desativar o próprio acesso" in r.text
    with SessionLocal() as db:
        assert db.get(Usuario, meu_id).ativo and db.get(Usuario, outro_id).nome == "Usuário de Outra"


def test_admin_cria_usuario_do_perfil_financeiro(client):
    login(client, "admin@demo.local")
    assert 'value="FINANCEIRO"' in client.get("/cadastros/usuarios/novo").text
    r = client.post("/cadastros/usuarios/novo", data={
        "nome": "Pessoa do Financeiro", "email": "fin2@demo.local", "senha": "Senha@1234", "perfil": "FINANCEIRO",
        "ativo": "on", "csrf_token": csrf(client, "/cadastros/usuarios/novo")})
    try:
        assert "Usuário salvo" in r.text and "Financeiro" in r.text
        with SessionLocal() as db:
            u = db.query(Usuario).filter_by(email="fin2@demo.local").one()
            assert u.perfil == Perfil.FINANCEIRO and u.administradora_id is None
    finally:
        with SessionLocal() as db:
            db.query(Usuario).filter_by(email="fin2@demo.local").delete()
            db.commit()


def test_nome_da_administradora_ao_lado_da_marca_so_para_usuario_de_administradora(client):
    with SessionLocal() as db:
        nome = db.query(Usuario).filter_by(email="cliente@demo.local").one().administradora.nome
    login(client, "cliente@demo.local")
    topo = client.get("/").text.split('class="topo"')[1].split("</header>")[0]
    assert f'<span class="topo-adm">{nome}</span>' in topo
    assert topo.index("topo-adm") < topo.index('class="quem"')  # logo depois da marca
    _sair(client)
    login(client, "admin@demo.local")
    assert "topo-adm" not in client.get("/").text
