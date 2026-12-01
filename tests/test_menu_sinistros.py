"""Menu lateral com grupos, logo da administradora e cadastro de sinistro."""

from datetime import date, timedelta
from decimal import Decimal

from app.database import SessionLocal
from app.enums import Seguradora, StatusResultado
from app.models import Administradora, Apolice, Cotacao, Sinistro, Usuario

from .conftest import COTACAO_VALIDA, csrf, login

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64  # basta a assinatura para o sistema reconhecer o tipo


def _sair(client):
    client.post("/logout", data={"csrf_token": csrf(client, "/")})


def _adm_do_cliente() -> int:
    with SessionLocal() as db:
        return db.query(Usuario).filter_by(email="cliente@demo.local").one().administradora_id


def test_menu_em_grupos_que_abrem_e_mostram_so_o_que_o_perfil_pode(client):
    login(client, "admin@demo.local")
    html = client.get("/cadastros/corretores").text
    assert html.count('<details class="menu-grupo"') == 6 and 'class="menu-rodape"' in html
    # só o grupo da página atual vem aberto, com o item marcado
    assert html.count('<details class="menu-grupo" open>') == 1
    aberto = html.split('<details class="menu-grupo" open>')[1].split("</details>")[0]
    assert "Cadastros" in aberto and 'href="/cadastros/corretores" class="ativo"' in aberto
    for texto in ("Fiança locatícia", "Financeiro", "Relatórios", "Administrativo", "Sinistro", "Cadastro de sinistro"):
        assert texto in html
    assert html.index("Administrativo") < html.index(">Sinistro<") < html.index("menu-rodape")  # Sinistro é o último
    assert "/static/img/logo-fedcorp.png" in html.split("menu-rodape")[1]
    _sair(client)
    login(client, "cliente@demo.local")
    html = client.get("/").text
    assert html.count('<details class="menu-grupo"') == 3  # Fiança locatícia, Cadastros (só Usuários) e Sinistro
    menu = html.split('class="menu"')[1].split("menu-rodape")[0]
    assert "/cadastros/usuarios" in menu and "/cadastros/corretoras" not in menu
    assert "Relatórios" not in menu and "Financeiro" not in menu and "Administrativo" not in menu


def test_logo_da_administradora_aparece_so_para_os_usuarios_dela(client):
    adm_id = _adm_do_cliente()
    url = f"/cadastros/administradoras/{adm_id}"
    login(client, "admin@demo.local")
    try:
        r = client.post(f"{url}/logo", data={"csrf_token": csrf(client, url)},
                        files={"arquivo": ("logo.svg", b"<svg onload=alert(1)>", "image/svg+xml")})
        assert "PNG ou JPEG" in r.text
        r = client.post(f"{url}/logo", data={"csrf_token": csrf(client, url)},
                        files={"arquivo": ("grande.png", PNG + b"\x00" * 600_000, "image/png")})
        assert "até 500 KB" in r.text
        r = client.post(f"{url}/logo", data={"csrf_token": csrf(client, url)},
                        files={"arquivo": ("logo.png", PNG, "image/png")})
        assert "Logo da administradora salvo" in r.text and "Remover logo" in r.text
        imagem = client.get(f"{url}/logo")
        assert imagem.status_code == 200 and imagem.headers["content-type"] == "image/png" and imagem.content == PNG
        assert "menu-logo-adm" not in client.get("/").text  # o admin não é da administradora
        _sair(client)
        login(client, "cliente@demo.local")
        rodape = client.get("/").text.split("menu-rodape")[1]
        assert "logo-fedcorp.png" in rodape and f"/cadastros/administradoras/{adm_id}/logo" in rodape
        assert client.get(f"{url}/logo").status_code == 200
        assert client.get("/cadastros/administradoras/999999/logo").status_code == 404
        _sair(client)
        login(client, "admin@demo.local")
        assert "Logo removido" in client.post(f"{url}/logo/remover", data={"csrf_token": csrf(client, url)}).text
        _sair(client)
        login(client, "cliente@demo.local")
        assert "menu-logo-adm" not in client.get("/").text and client.get(f"{url}/logo").status_code == 404
    finally:
        with SessionLocal() as db:
            adm = db.get(Administradora, adm_id)
            adm.logo, adm.logo_mime = None, None
            db.commit()


def test_cadastro_de_sinistro_ligado_a_apolice(client):
    login(client, "cliente@demo.local")
    r = client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, seguradoras=[s.value for s in Seguradora],
                                                csrf_token=csrf(client, "/cotacoes/nova")), follow_redirects=False)
    cot_id = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        resultado_id = next(x.id for x in db.get(Cotacao, cot_id).resultados if x.status == StatusResultado.ACEITA)
    _sair(client)
    login(client, "fedcorp@demo.local")
    pagina, hoje = f"/cotacoes/{cot_id}", date.today()
    client.post(f"{pagina}/apolice", data={
        "resultado_id": str(resultado_id), "numero": "AP-SIN-1", "parcelas": "1", "primeiro_vencimento": hoje.isoformat(),
        "inicio_vigencia": hoje.isoformat(), "fim_vigencia": (hoje + timedelta(days=365)).isoformat(),
        "csrf_token": csrf(client, pagina)})
    with SessionLocal() as db:
        ap_id = db.query(Apolice).filter_by(numero="AP-SIN-1").one().id
    _sair(client)

    # a administradora cadastra o sinistro da sua apólice
    login(client, "cliente@demo.local")
    assert "AP-SIN-1" in client.get("/sinistros/novo").text
    dados = {"apolice_id": str(ap_id), "tipo": "ALUGUEL", "data_ocorrencia": hoje.isoformat(),
             "valor_reclamado": "5.000,00", "descricao": "Locatário não pagou os dois últimos aluguéis."}
    r = client.post("/sinistros/novo", data={**dados, "descricao": "curto", "csrf_token": csrf(client, "/sinistros/novo")})
    assert r.status_code == 422 and "Descreva o ocorrido" in r.text
    r = client.post("/sinistros/novo", data={**dados, "apolice_id": "999999", "csrf_token": csrf(client, "/sinistros/novo")})
    assert r.status_code == 422 and "Selecione a apólice" in r.text
    r = client.post("/sinistros/novo", data={**dados, "csrf_token": csrf(client, "/sinistros/novo")})
    assert "cadastrado para a apólice AP-SIN-1" in r.text and "R$ 5.000,00" in r.text and "Aberto" in r.text
    with SessionLocal() as db:
        sinistro = db.query(Sinistro).filter_by(apolice_id=ap_id).one()
        assert sinistro.valor_reclamado == Decimal("5000.00") and sinistro.situacao == "ABERTO"
        sinistro_id = sinistro.id
    # o cliente não altera a situação
    assert client.post(f"/sinistros/{sinistro_id}/situacao", data={
        "situacao": "PAGO", "csrf_token": csrf(client, "/sinistros")}).status_code == 403
    _sair(client)

    login(client, "fedcorp@demo.local")
    r = client.post(f"/sinistros/{sinistro_id}/situacao", data={
        "situacao": "EM_ANALISE", "numero_seguradora": "SIN-777", "csrf_token": csrf(client, "/sinistros")})
    assert "atualizado" in r.text and "Em análise na seguradora" in r.text and "SIN-777" in r.text
    assert "AP-SIN-1" not in client.get("/sinistros?situacao=PAGO").text.split("<tbody>")[-1]


def test_painel_inicial_com_cartoes_de_situacao_pendencias_e_acoes(client):
    from app.routers.home import situacao_da_cotacao
    login(client, "cliente@demo.local")
    client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, nome="Fulano do Painel", cpf="111.444.777-35",
                                            seguradoras=[s.value for s in Seguradora],
                                            csrf_token=csrf(client, "/cotacoes/nova")))
    hoje = date.today()
    with SessionLocal() as db:
        # o usuário de administradora só enxerga (e conta) as cotações dela
        cotacoes = db.query(Cotacao).filter(Cotacao.anonimizada_em.is_(None),
                                            Cotacao.administradora_id == _adm_do_cliente()).all()
        esperado = {}
        for c in cotacoes:
            s = situacao_da_cotacao(c, hoje)
            esperado[s] = esperado.get(s, 0) + 1
        nova = db.query(Cotacao).filter_by(nome="Fulano do Painel").one()
        assert situacao_da_cotacao(nova, hoje) == "APROVADO" and not nova.apolices
        com_apolice = db.query(Apolice).filter_by(numero="AP-SIN-1").one()
        assert situacao_da_cotacao(com_apolice.cotacao, hoje) == "VIGENTE"
        ap_id = com_apolice.id

    html = client.get("/").text
    assert html.count('class="painel-cartao"') == 6 and 'id="painel-filtro"' in html and "Atualizar" in html
    for codigo, rotulo in (("APROVADO", "Aprovado"), ("VIGENTE", "Vigente"), ("RECUSADO", "Recusado"),
                           ("EM_ANALISE", "Em análise na seguradora"), ("SOLICITADO", "Orçamento solicitado")):
        cartao = html.split(f'data-situacao="{codigo}" aria-pressed')[1].split("</button>")[0]
        assert rotulo in cartao and f'painel-numero">{esperado.get(codigo, 0)}<' in cartao
    linha = next(tr for tr in html.split("<tr ")[1:] if "Fulano do Painel" in tr)
    assert 'data-situacao="APROVADO"' in linha and "111.444.777-35" in linha
    assert "Apólice ainda não registrada" in linha and "painel-pend" in linha and "Abrir cotação" in linha
    assert "Cadastrar sinistro" not in linha  # só para quem já tem apólice
    assert f"/sinistros/novo?apolice_id={ap_id}" in html
    assert "/financeiro/apolices/" not in html.split('id="painel-linhas"')[1].split("</table>")[0]  # cliente não vê
    _sair(client)
    login(client, "fedcorp@demo.local")  # sem a área Financeiro: não há atalho para a apólice
    assert f"/financeiro/apolices/{ap_id}" not in client.get("/").text
    _sair(client)
    login(client, "admin@demo.local")
    assert f"/financeiro/apolices/{ap_id}" in client.get("/").text
