from decimal import Decimal

import responses

from app.database import SessionLocal
from app.enums import Ambiente, Seguradora
from app.models import Administradora, Corretora, Cotacao, CredencialSeguradora
from app.security import descriptografar
from app.services.conexoes import obter_ambiente
from app.services.cotacao_service import carregar_credencial
from app.validators import cnpj_valido, cpf_valido, parse_moeda

from .conftest import COTACAO_VALIDA, csrf, login


# ---------- validadores ----------

def test_validadores():
    assert cpf_valido("529.982.247-25") and not cpf_valido("111.111.111-11")
    assert cnpj_valido("11.222.333/0001-81") and not cnpj_valido("11.222.333/0001-80")
    assert parse_moeda("1.234,56") == Decimal("1234.56")
    assert parse_moeda("") == Decimal("0")


# ---------- autenticação ----------

def test_redireciona_para_login(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_admin_inicial_criado_pelo_env(client):
    login(client, "admin@teste.local", "Admin@1234")
    assert "Usuários" in client.get("/").text


def test_login_invalido(client):
    r = client.post("/login", data={"email": "admin@demo.local", "senha": "errada", "csrf_token": csrf(client)})
    assert r.status_code == 401


def test_post_sem_csrf_recusado(client):
    r = client.post("/login", data={"email": "admin@demo.local", "senha": "x"})
    assert r.status_code == 400


def test_botao_sair_na_tela_de_login(client):
    assert 'action="/encerrar"' in client.get("/login").text
    login(client, "admin@demo.local")
    r = client.post("/encerrar", data={"csrf_token": csrf(client, "/")})
    assert r.status_code == 200 and "Sessão encerrada" in r.text
    assert client.get("/", follow_redirects=False).status_code == 303  # sessão foi limpa


def test_encerrar_sem_csrf_recusado(client):
    assert client.post("/encerrar").status_code == 400


# ---------- permissões ----------

def test_cliente_nao_acessa_cadastros(client):
    login(client, "cliente@demo.local")
    assert client.get("/cadastros/corretoras").status_code == 403
    assert client.get("/cadastros/seguradoras").status_code == 403
    assert client.get("/cadastros/usuarios").status_code == 200  # só os usuários da própria administradora


def test_fedcorp_ve_mas_nao_edita_corretora(client):
    login(client, "fedcorp@demo.local")
    assert client.get("/cadastros/corretoras").status_code == 200
    with SessionLocal() as db:
        cid = db.query(Corretora).first().id
    assert client.get(f"/cadastros/corretoras/{cid}").status_code == 403


# ---------- cotação ----------

def _ids():
    with SessionLocal() as db:
        return db.query(Administradora).first().id, db.query(Corretora).first().id


def test_cotacao_fedcorp_multiplas_seguradoras_e_pdf(client):
    login(client, "fedcorp@demo.local")
    adm_id, cor_id = _ids()
    dados = dict(COTACAO_VALIDA, administradora_id=str(adm_id), corretora_id=str(cor_id),
                 csrf_token=csrf(client, "/cotacoes/nova"))
    dados["seguradoras"] = [s.value for s in Seguradora]
    r = client.post("/cotacoes/nova", data=dados, follow_redirects=False)
    assert r.status_code == 303, r.text
    cot_id = int(r.headers["location"].rsplit("/", 1)[1])

    with SessionLocal() as db:
        c = db.get(Cotacao, cot_id)
        # pretendente pessoa física: a Junto (só pessoa jurídica) não é consultada
        assert {r.seguradora for r in c.resultados} == set(Seguradora) - {Seguradora.JUNTO}
        assert c.total_mensal == Decimal("3310.00")
        assert c.cob_danos_imovel and c.cob_multa_contratual and not c.cob_pintura_interna
        aceitos = [r.id for r in c.resultados_aceitos]
    assert len(aceitos) >= 2, "o mock deveria aceitar em mais de uma seguradora para este CPF"

    pagina = client.get(f"/cotacoes/{cot_id}").text
    assert "Gerar PDF" in pagina
    r = client.post(f"/cotacoes/{cot_id}/pdf",
                    data={"resultado_ids": [str(i) for i in aceitos[:2]], "incluir_demais": "on",
                          "csrf_token": csrf(client, f"/cotacoes/{cot_id}")})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and len(r.content) > 3000
    assert "Documentos" in client.get("/documentos").text

    # Modelo do relatório: capa, grade por seguradora, franquias e dados da cotação
    from io import BytesIO

    from pypdf import PdfReader
    paginas = [pg.extract_text() for pg in PdfReader(BytesIO(r.content)).pages]
    assert len(paginas) >= 4
    assert "FIANÇA" in paginas[0] and "ADMINISTRADORA" in paginas[0] and "TELEFONE" in paginas[0]
    assert "LIMITE TOTAL (LMI)" in paginas[1] and "DANOS AO IMÓVEL" in paginas[1]
    assert "Franquias" in paginas[2]
    # sem franquia na cotação (simulador): vale a regra das condições gerais, com os avisos e a nota da SUSEP
    assert "Informações importantes sobre as franquias" in paginas[2] and "Circular SUSEP nº 621/2021" in paginas[2]
    assert "Conforme apólice" in paginas[2] or "Sem participação" in paginas[2]
    assert "Nota SUSEP" in "".join(paginas) and "não representa aprovação" in "".join(paginas)
    assert "Demais seguradoras consultadas" in paginas[-1]


def test_pdf_franquia_da_cotacao_das_condicoes_gerais_ou_nao_informada():
    """Ordem: franquia da cotação; sem ela, a regra das condições gerais; sem as duas, "Não informada"."""
    from types import SimpleNamespace as NS

    from app.seguradoras import franquias_cg as cg
    from app.services.pdf_cotacao import _avisos_franquia, _cobertura, _coberturas_em_ordem, _franquia, _lmi
    a = NS(seguradora=Seguradora.PORTO,
           coberturas=[{"nome": "Aluguel", "lmi": "1000.00", "incluida": True, "franquia": "Sem franquia"},
                       {"nome": "Danos ao imóvel", "lmi": None, "incluida": True}])
    b = NS(seguradora=Seguradora.ALLIANZ, coberturas=[{"nome": "aluguel", "lmi": "900.00", "incluida": True}])
    assert _coberturas_em_ordem([a, b]) == [("aluguel", "Aluguel"), ("danos ao imóvel", "Danos ao imóvel")]
    assert _franquia(a, _cobertura(a, "aluguel")) == "<b>Sem franquia</b>"
    assert _franquia(a, _cobertura(a, "danos ao imóvel")).startswith("20% da indenização")
    assert _franquia(b, _cobertura(b, "aluguel")).getPlainText() == "Não informada"  # CG da Allianz não lida
    assert _franquia(b, _cobertura(b, "danos ao imóvel")) == "-" == _lmi(_cobertura(b, "danos ao imóvel"))
    assert _lmi(_cobertura(a, "danos ao imóvel")) == "Incluída" and "1.000,00" in _lmi(_cobertura(a, "aluguel"))

    assert cg.tipo_cobertura("Pintura Externa") == cg.PINTURA_EXTERNA
    assert cg.tipo_cobertura("Aluguel e encargos (básica)") == cg.BASICA
    assert cg.franquia_cg(Seguradora.TOO, "Multa contratual") == cg.CONFORME_APOLICE
    assert cg.franquia_cg(Seguradora.JUNTO, "Aluguel") is None
    # teto de multa moratória não é franquia: nenhuma regra da básica fala em 10%
    assert all("10%" not in ref.coberturas[cg.BASICA] for ref in cg.REFERENCIAS.values())
    c = NS(seguradora=Seguradora.TOKIO, coberturas=[])
    avisos = " ".join(p.getPlainText() for p in _avisos_franquia([a, b, c]))
    assert "3º aluguel" in avisos and "15414.602624/2020-23" in avisos and "Allianz" in avisos


def test_cotacao_validacao(client):
    login(client, "fedcorp@demo.local")
    adm_id, cor_id = _ids()
    dados = dict(COTACAO_VALIDA, cpf="123.456.789-00", vigencia_meses="61", valor_aluguel="",
                 administradora_id=str(adm_id), corretora_id=str(cor_id), seguradoras=["TOO"],
                 csrf_token=csrf(client, "/cotacoes/nova"))
    r = client.post("/cotacoes/nova", data=dados)
    assert r.status_code == 422
    assert "CPF ou CNPJ inválido" in r.text and "entre 1 e 60" in r.text and "valor do aluguel" in r.text


def test_cliente_cota_so_para_sua_administradora(client):
    login(client, "cliente@demo.local")
    with SessionLocal() as db:
        outra = Administradora(razao_social="Outra Adm", cnpj="11444777000161")
        db.add(outra)
        db.commit()
        outra_id = outra.id
    # mesmo enviando outra administradora, o servidor usa a do usuário
    dados = dict(COTACAO_VALIDA, administradora_id=str(outra_id), seguradoras=["TOO", "PORTO"],
                 csrf_token=csrf(client, "/cotacoes/nova"))
    r = client.post("/cotacoes/nova", data=dados, follow_redirects=False)
    assert r.status_code == 303
    cot_id = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        c = db.get(Cotacao, cot_id)
        assert c.administradora.cnpj == "98765432000198"
        outra_cot = Cotacao(**{**{k: getattr(c, k) for k in (
            "corretora_id", "usuario_id", "nome", "cpf", "telefone", "email", "finalidade", "cep", "logradouro",
            "numero", "bairro", "cidade", "uf", "vigencia_meses", "inicio_vigencia", "indice_reajuste",
            "valor_aluguel")}, "administradora_id": outra_id})
        db.add(outra_cot)
        db.commit()
        outra_cot_id = outra_cot.id
    assert client.get(f"/cotacoes/{outra_cot_id}").status_code == 404


# ---------- credenciais ----------

def test_credencial_salva_criptografada(client):
    login(client, "admin@demo.local")
    _, cor_id = _ids()
    r = client.post(f"/cadastros/corretoras/{cor_id}/credenciais", data={
        "seguradora": "TOO", "ambiente": "HOMOLOGACAO", "client_id": "meu-id", "client_secret": "super-secreto",
        "csrf_token": csrf(client, f"/cadastros/corretoras/{cor_id}")}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        cred = db.query(CredencialSeguradora).filter_by(corretora_id=cor_id).first()
        assert cred.client_secret_enc != "super-secreto"
        assert descriptografar(cred.client_secret_enc) == "super-secreto"
    assert "super-secreto" not in client.get(f"/cadastros/corretoras/{cor_id}").text


# ---------- seguradoras: parâmetros de conexão por ambiente ----------

UAT = "https://openapi-uat.tooseguros.com.br"


def _salvar_ambiente(client, seguradora="TOO", ambiente="HOMOLOGACAO", **campos):
    dados = {"base_url": UAT, "token_path": "/authentication", "timeout_segundos": "30",
             "token_skew_segundos": "300", "ativo": "on", **campos,
             "csrf_token": csrf(client, f"/cadastros/seguradoras/{seguradora}")}
    return client.post(f"/cadastros/seguradoras/{seguradora}/ambientes/{ambiente}", data=dados)


def test_seguradoras_so_admin(client):
    login(client, "fedcorp@demo.local")
    assert client.get("/cadastros/seguradoras").status_code == 403
    assert client.get("/cadastros/seguradoras/TOO").status_code == 403


def test_ambiente_padrao_da_too_criado_no_start(client):
    login(client, "admin@demo.local")
    assert client.get("/cadastros/seguradoras").status_code == 200
    assert UAT in client.get("/cadastros/seguradoras/TOO").text
    assert client.get("/cadastros/seguradoras/XPTO").status_code == 404


def test_salvar_ambiente_valida_e_grava(client):
    login(client, "admin@demo.local")
    assert "https://" in _salvar_ambiente(client, "PORTO", "PRODUCAO", base_url="http://inseguro").text
    with SessionLocal() as db:
        assert obter_ambiente(db, Seguradora.PORTO, Ambiente.PRODUCAO) is None
    _salvar_ambiente(client, "PORTO", "PRODUCAO", base_url="https://api.portoseguro.com.br/", timeout_segundos="20")
    with SessionLocal() as db:
        amb = obter_ambiente(db, Seguradora.PORTO, Ambiente.PRODUCAO)
        assert amb.base_url == "https://api.portoseguro.com.br" and amb.timeout_segundos == 20 and amb.ativo


@responses.activate
def test_testar_conexao_too_usa_parametros_do_ambiente(client):
    login(client, "admin@demo.local")
    _, cor_id = _ids()
    client.post(f"/cadastros/corretoras/{cor_id}/credenciais", data={
        "seguradora": "TOO", "ambiente": "HOMOLOGACAO", "client_id": "meu-id", "client_secret": "segredo",
        "csrf_token": csrf(client, f"/cadastros/corretoras/{cor_id}")})
    _salvar_ambiente(client, token_path="/auth-teste")
    responses.post(f"{UAT}/auth-teste", json={"access_token": "abc", "token_type": "Bearer", "expires_in": 100})
    responses.get(f"{UAT}/fianca/credito/motivos-reanalise", json=[{"codigo": 1}])
    try:
        with SessionLocal() as db:
            cred_id = db.query(CredencialSeguradora).filter_by(
                corretora_id=cor_id, seguradora=Seguradora.TOO, ambiente=Ambiente.HOMOLOGACAO).first().id
        r = client.post(f"/cadastros/credenciais/{cred_id}/testar", data={
            "voltar": "/cadastros/seguradoras/TOO", "csrf_token": csrf(client, "/cadastros/seguradoras/TOO")})
        assert r.url.path == "/cadastros/seguradoras/TOO" and "conexão OK" in r.text
        assert responses.calls[-1].request.url.endswith("/fianca/credito/motivos-reanalise")  # confere a API de fiança
        assert responses.calls[-1].request.headers["clientid"] == "meu-id"
    finally:
        _salvar_ambiente(client)  # volta o caminho padrão


def test_ambiente_inativo_nao_e_usado_na_cotacao(client):
    login(client, "admin@demo.local")
    _, cor_id = _ids()
    client.post(f"/cadastros/corretoras/{cor_id}/credenciais", data={
        "seguradora": "TOO", "ambiente": "HOMOLOGACAO", "client_id": "meu-id", "client_secret": "segredo",
        "csrf_token": csrf(client, f"/cadastros/corretoras/{cor_id}")})
    with SessionLocal() as db:
        cred = carregar_credencial(db, cor_id, Seguradora.TOO)
        assert cred.base_url == UAT and cred.token_path == "/authentication"
    dados = {"base_url": UAT, "token_path": "/authentication", "timeout_segundos": "30",
             "token_skew_segundos": "300", "csrf_token": csrf(client, "/cadastros/seguradoras/TOO")}  # sem "ativo"
    client.post("/cadastros/seguradoras/TOO/ambientes/HOMOLOGACAO", data=dados)
    try:
        with SessionLocal() as db:
            assert carregar_credencial(db, cor_id, Seguradora.TOO) is None
    finally:
        _salvar_ambiente(client)


def test_telas_de_novo_cadastro_abrem(client):
    login(client, "admin@demo.local")
    for url in ("/cadastros/administradoras/nova", "/cadastros/corretoras/nova", "/cadastros/usuarios/novo"):
        assert client.get(url).status_code == 200, url
    # POST inválido cai na validação do formulário (422 com a tela), não em erro de rota
    r = client.post("/cadastros/corretoras/nova", data={"razao_social": "", "cnpj": "1",
                                                        "csrf_token": csrf(client, "/cadastros/corretoras/nova")})
    assert r.status_code == 422 and "CNPJ inválido" in r.text


def test_cotacao_aceita_pretendente_pessoa_juridica(client):
    login(client, "fedcorp@demo.local")
    adm_id, cor_id = _ids()
    base = dict(COTACAO_VALIDA, administradora_id=str(adm_id), corretora_id=str(cor_id), seguradoras=["TOO"])
    r = client.post("/cotacoes/nova", data=dict(base, cpf="11.222.333/0001-81", nome="Empresa Locatária Ltda",
                                                csrf_token=csrf(client, "/cotacoes/nova")))
    assert r.status_code == 200 and "11.222.333/0001-81" in r.text and "CNPJ" in r.text
    with SessionLocal() as db:
        assert db.query(Cotacao).filter_by(cpf="11222333000181").count() == 1
    r = client.post("/cotacoes/nova", data=dict(base, cpf="11.222.333/0001-80",
                                                csrf_token=csrf(client, "/cotacoes/nova")))
    assert r.status_code == 422 and "CPF ou CNPJ inválido" in r.text


def test_anexar_documento_a_cotacao(client):
    login(client, "fedcorp@demo.local")
    adm_id, cor_id = _ids()
    r = client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, administradora_id=str(adm_id), corretora_id=str(cor_id),
                                                seguradoras=["TOO"], csrf_token=csrf(client, "/cotacoes/nova")),
                    follow_redirects=False)
    pagina = r.headers["location"]
    r = client.post(f"{pagina}/documentos", data={"tipo": "PROPOSTA", "descricao": "Proposta assinada",
                                                  "csrf_token": csrf(client, pagina)},
                    files={"arquivo": ("proposta.pdf", b"%PDF-1.4 teste", "application/pdf")})
    assert "Documento anexado" in r.text and "proposta.pdf" in r.text
    r = client.post(f"{pagina}/documentos", data={"csrf_token": csrf(client, pagina)},
                    files={"arquivo": ("virus.exe", b"MZ", "application/octet-stream")})
    assert "Arquivo não anexado" in r.text and "recusado por segurança" in r.text


def test_pdf_logos_configuraveis_no_cadastro_da_administradora(client):
    """Topo do PDF: logo da Fedcorp e, ao lado, o da administradora — os dois, um só ou nenhum."""
    from io import BytesIO

    from PIL import Image
    from pypdf import PdfReader

    from app.services.pdf_cotacao import gerar_pdf_cotacao

    login(client, "fedcorp@demo.local")
    adm_id, cor_id = _ids()
    dados = dict(COTACAO_VALIDA, administradora_id=str(adm_id), corretora_id=str(cor_id),
                 csrf_token=csrf(client, "/cotacoes/nova"))
    dados["seguradoras"] = [s.value for s in Seguradora]
    r = client.post("/cotacoes/nova", data=dados, follow_redirects=False)
    assert r.status_code == 303, r.text
    cot_id = int(r.headers["location"].rsplit("/", 1)[1])
    png = BytesIO()
    Image.new("RGB", (120, 40), (200, 30, 30)).save(png, "PNG")

    def imagens_na_capa(fedcorp, administradora, com_logo=True):
        with SessionLocal() as db:
            c = db.get(Cotacao, cot_id)
            adm = c.administradora
            adm.pdf_logo_fedcorp, adm.pdf_logo_administradora = fedcorp, administradora
            adm.logo, adm.logo_mime = (png.getvalue(), "image/png") if com_logo else (None, None)
            pdf = gerar_pdf_cotacao(c, c.resultados_aceitos[:1])
            db.rollback()  # nada disto fica gravado
        return len(PdfReader(BytesIO(pdf)).pages[0].images)

    # Fedcorp no topo + símbolo no rodapé = 2 imagens; o logo da administradora soma 1
    assert imagens_na_capa(True, True) == 3
    assert imagens_na_capa(True, False) == 2
    assert imagens_na_capa(False, True) == 1
    assert imagens_na_capa(False, False) == 0
    assert imagens_na_capa(True, True, com_logo=False) == 2  # marcado, mas sem logo enviado

    # As duas opções são gravadas pela tela do cadastro (só ADMIN) e nascem marcadas
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    login(client, "admin@demo.local")
    url = f"/cadastros/administradoras/{adm_id}"
    pagina = client.get(url).text
    assert 'name="pdf_logo_fedcorp" checked' in pagina and 'name="pdf_logo_administradora" checked' in pagina
    with SessionLocal() as db:
        adm = db.get(Administradora, adm_id)
        campos = {"razao_social": adm.razao_social, "cnpj": adm.cnpj, "ativa": "on",
                  "corretora_padrao_id": str(adm.corretora_padrao_id or ""), "gerente_id": str(adm.gerente_id or "")}
    r = client.post(url, data={**campos, "pdf_logo_administradora": "on", "csrf_token": csrf(client, url)},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        adm = db.get(Administradora, adm_id)
        assert adm.pdf_logo_fedcorp is False and adm.pdf_logo_administradora is True
        adm.pdf_logo_fedcorp = True
        db.commit()
