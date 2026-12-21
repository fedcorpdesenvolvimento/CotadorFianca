"""Comercial e financeiro: gerentes, corretores, comissões, apólice, contas a pagar e importação por planilha."""

import io
from datetime import date, timedelta
from decimal import Decimal

import pytest
from openpyxl import Workbook, load_workbook

from app.database import SessionLocal
from app.enums import Seguradora, StatusResultado
from app.models import (
    Administradora, AdministradoraCorretor, Apolice, ApoliceNaoRenovacao, ComissaoPagar, Corretor, Cotacao,
    CotacaoCorretor,
    GerenteComercial, Parcela, SeguradoraComercial, Usuario,
)

from .conftest import COTACAO_VALIDA, csrf, login

CNPJ_CORRETOR = "45.997.418/0001-53"
CPF_CORRETOR = "111.444.777-35"


@pytest.fixture(scope="module", autouse=True)
def _limpar_depois():
    """Os cadastros comerciais criados aqui não devem interferir nos outros arquivos de teste."""
    yield
    with SessionLocal() as db:
        for modelo in (ComissaoPagar, Parcela, ApoliceNaoRenovacao, Apolice, CotacaoCorretor, AdministradoraCorretor,
                       SeguradoraComercial):
            db.query(modelo).delete()
        db.query(Administradora).update({Administradora.gerente_id: None, Administradora.comissao_pct: 0})
        db.query(Administradora).filter(Administradora.cnpj.in_(["45997418000153", "04252011000110"])).delete()
        db.query(Corretor).delete()
        db.query(GerenteComercial).delete()
        db.commit()


def _adm_do_cliente() -> int:
    with SessionLocal() as db:
        return db.query(Usuario).filter_by(email="cliente@demo.local").one().administradora_id


def _post(client, url, pagina=None, **dados):
    return client.post(url, data={**dados, "csrf_token": csrf(client, pagina or url)})


def _sair(client):
    client.post("/logout", data={"csrf_token": csrf(client, "/")})


def _preparar(client):
    """Gerente, corretor, comissão da Too e administradora com 12% + corretor com 10% (repasse 22%)."""
    login(client, "admin@demo.local")
    with SessionLocal() as db:
        tem_gerente = db.query(GerenteComercial).filter_by(nome="Gerente Um").count()
        tem_corretor = db.query(Corretor).filter_by(documento="45997418000153").count()
    if not tem_gerente:
        _post(client, "/cadastros/gerentes/novo", nome="Gerente Um", email="gerente@exemplo.com", ativo="on")
    if not tem_corretor:
        _post(client, "/cadastros/corretores/novo", nome="Corretor Um", documento=CNPJ_CORRETOR, comissao_pct="8,5",
              ativo="on")
    with SessionLocal() as db:
        gerente_id = db.query(GerenteComercial).filter_by(nome="Gerente Um").one().id
        corretor_id = db.query(Corretor).filter_by(documento="45997418000153").one().id
        adm = db.get(Administradora, _adm_do_cliente())
        dados = {"razao_social": adm.razao_social, "cnpj": adm.cnpj, "ativa": "on",
                 "corretora_padrao_id": str(adm.corretora_padrao_id)}
    adm_id = _adm_do_cliente()
    return adm_id, gerente_id, corretor_id, dados


def test_cadastro_de_gerente_e_corretor_e_permissoes(client):
    login(client, "admin@demo.local")
    assert client.get("/cadastros/gerentes/novo").status_code == 200
    assert client.get("/cadastros/corretores/novo").status_code == 200
    r = _post(client, "/cadastros/gerentes/novo", nome="Gerente Um", email="gerente@exemplo.com", ativo="on")
    assert "Gerente comercial salvo" in r.text and "Gerente Um" in r.text
    assert _post(client, "/cadastros/corretores/novo", nome="X", documento="123", comissao_pct="150").status_code == 422
    r = _post(client, "/cadastros/corretores/novo", nome="Corretor Um", documento=CNPJ_CORRETOR, comissao_pct="8,5",
              ativo="on")
    assert "Corretor salvo" in r.text and "8,50%" in r.text and "45.997.418/0001-53" in r.text
    with SessionLocal() as db:
        corretor_id = db.query(Corretor).one().id
    _sair(client)
    login(client, "fedcorp@demo.local")  # vê as listas, não edita
    assert client.get("/cadastros/corretores").status_code == 200 and client.get("/cadastros/gerentes").status_code == 200
    assert client.get(f"/cadastros/corretores/{corretor_id}").status_code == 403
    assert client.get("/cadastros/corretores/importar").status_code == 403
    _sair(client)
    login(client, "cliente@demo.local")
    assert client.get("/cadastros/corretores").status_code == 403
    assert client.get("/financeiro/contas-a-pagar").status_code == 403


def test_comissao_e_desconto_da_seguradora(client):
    login(client, "admin@demo.local")
    r = _post(client, "/cadastros/seguradoras/TOO/comercial", "/cadastros/seguradoras/TOO",
              comissao_pct="20", desconto_pct="5,5")
    assert "Condições comerciais da Too Seguros salvas" in r.text
    assert 'value="20.00"' in r.text and 'value="5.50"' in r.text
    lista = client.get("/cadastros/seguradoras").text
    assert "20,00%" in lista and "5,50%" in lista
    r = _post(client, "/cadastros/seguradoras/TOO/comercial", "/cadastros/seguradoras/TOO", comissao_pct="abc")
    assert "percentuais de 0 a 100" in r.text


def test_administradora_com_gerente_comissao_corretores_e_alerta_de_repasse(client):
    adm_id, gerente_id, corretor_id, dados = _preparar(client)
    url = f"/cadastros/administradoras/{adm_id}"
    # havendo gerente cadastrado, a administradora precisa de um
    r = _post(client, url, **dados, comissao_pct="12")
    assert r.status_code == 422 and "Selecione o gerente comercial" in r.text
    r = _post(client, url, **dados, comissao_pct="12", gerente_id=str(gerente_id))
    assert "Administradora salva" in r.text and "Gerente Um" in r.text and "12,00%" in r.text
    # 12% + 10% = 22% > 20% que a Peaga recebe da Too: alerta, mas grava
    r = _post(client, f"{url}/corretores", url, corretor_id=str(corretor_id), comissao_pct="10")
    assert "ATENÇÃO" in r.text and "Too Seguros: repasse de 22,00% é maior que a comissão recebida (20,00%)" in r.text
    with SessionLocal() as db:
        adm = db.get(Administradora, adm_id)
        assert adm.gerente_id == gerente_id and adm.comissao_pct == Decimal("12.00")
        assert [(v.corretor_id, v.comissao_pct) for v in adm.corretores] == [(corretor_id, Decimal("10.00"))]
    assert "Repasse acima da comissão" in client.get(url).text
    # dentro do limite não há alerta
    r = _post(client, f"{url}/corretores", url, corretor_id=str(corretor_id), comissao_pct="8")
    assert "ATENÇÃO" not in r.text and "Repasse acima da comissão" not in r.text
    _post(client, f"{url}/corretores", url, corretor_id=str(corretor_id), comissao_pct="10")  # volta aos 22%


def _cotacao_aceita(client) -> tuple[int, int]:
    """Cotação do usuário cliente com ao menos uma seguradora aceita (que passa a pagar 20% de comissão)."""
    login(client, "cliente@demo.local")
    r = client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, seguradoras=[s.value for s in Seguradora],
                                                csrf_token=csrf(client, "/cotacoes/nova")), follow_redirects=False)
    cot_id = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        aceito = next(x for x in db.get(Cotacao, cot_id).resultados if x.status == StatusResultado.ACEITA)
        assert aceito.premio_total > 1000
        cond = (db.query(SeguradoraComercial).filter_by(seguradora=aceito.seguradora).first()
                or SeguradoraComercial(seguradora=aceito.seguradora))
        cond.comissao_pct = Decimal("20.00")
        db.add(cond)
        db.commit()
        resultado_id = aceito.id
    _sair(client)
    return cot_id, resultado_id


def _emitir(client, cot_id, resultado_id, numero, parcelas, inicio, fim, liquido="1.000,00"):
    pagina = f"/cotacoes/{cot_id}"
    return _post(client, f"{pagina}/apolice", pagina, resultado_id=str(resultado_id), numero=numero,
                 premio_liquido=liquido, parcelas=str(parcelas), primeiro_vencimento="2027-01-31",
                 inicio_vigencia=inicio, fim_vigencia=fim)


def _status(numero) -> list[str]:
    with SessionLocal() as db:
        ap = db.query(Apolice).filter_by(numero=numero).one()
        return sorted(k.status for p in ap.itens for k in p.comissoes)


def test_comissao_sobre_premio_liquido_parcelada_antecipacao_e_comissao_do_gerente(client):
    adm_id, gerente_id, corretor_id, _ = _preparar(client)
    _post(client, f"/cadastros/gerentes/{gerente_id}", nome="Gerente Um", comissao_pct="10", ativo="on")
    _sair(client)
    cot_id, resultado_id = _cotacao_aceita(client)
    login(client, "cliente@demo.local")
    assert "Comissões e apólice" not in client.get(f"/cotacoes/{cot_id}").text  # cliente não vê comissões
    with SessionLocal() as db:
        assert [(v.corretor_id, v.comissao_pct) for v in db.get(Cotacao, cot_id).corretores] == [
            (corretor_id, Decimal("10.00"))]
    _sair(client)

    login(client, "admin@demo.local")
    pagina = f"/cotacoes/{cot_id}"
    html = client.get(pagina).text
    assert "Comissões e apólice" in html and "22,00%" in html and "Registrar apólice emitida" in html
    assert "quantidade de parcelas" in _emitir(client, cot_id, resultado_id, "AP-001", 0, "2027-01-01", "2028-01-01").text
    assert "fim depois do início" in _emitir(client, cot_id, resultado_id, "AP-001", 3, "2027-01-01", "2026-01-01").text
    assert "não pode ser maior" in _emitir(client, cot_id, resultado_id, "AP-001", 3, "2027-01-01", "2028-01-01",
                                           liquido="99.999.999,00").text
    r = _emitir(client, cot_id, resultado_id, "AP-001", 3, "2027-01-01", "2028-01-01")
    assert "Apólice registrada com 3 parcela(s)" in r.text and "Seguro novo" in r.text
    with SessionLocal() as db:
        ap = db.query(Apolice).filter_by(numero="AP-001").one()
        assert ap.premio_liquido == Decimal("1000.00") and ap.renovacao_de_id is None
        assert sum(p.valor for p in ap.itens) == ap.premio_total
        assert [p.vencimento.isoformat() for p in ap.itens] == ["2027-01-31", "2027-02-28", "2027-03-31"]
        # comissão = prêmio líquido × %, dividida pelas parcelas (a sobra de centavos fica na última)
        por_tipo = {t: [k.valor for p in ap.itens for k in p.comissoes if k.tipo_beneficiario == t]
                    for t in ("ADMINISTRADORA", "CORRETOR")}
        assert por_tipo["ADMINISTRADORA"] == [Decimal("40.00")] * 3                      # 1000 × 12% / 3
        assert por_tipo["CORRETOR"] == [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")]  # 1000 × 10% / 3
        assert [p.comissao_seguradora for p in ap.itens] == [Decimal("66.67"), Decimal("66.67"), Decimal("66.66")]
        ap_id, parcela_id = ap.id, ap.itens[0].id
        comissao_id = next(k.id for k in ap.itens[0].comissoes if k.tipo_beneficiario == "CORRETOR")
    assert _status("AP-001") == ["PREVISTA"] * 6
    assert "não podem mais ser alteradas" in _post(client, f"{pagina}/corretores", pagina,
                                                    corretor_id=str(corretor_id), comissao_pct="1").text

    ap_url, hoje = f"/financeiro/apolices/{ap_id}", date.today().isoformat()
    assert "Só é possível pagar comissão liberada" in _post(
        client, f"/financeiro/comissoes/{comissao_id}/pagar", ap_url, data=hoje, voltar=ap_url).text
    assert "não pode ser futura" in _post(client, f"/financeiro/parcelas/{parcela_id}/pagar", ap_url, data="2099-01-01").text
    assert "2 comissão(ões) liberada(s)" in _post(client, f"/financeiro/parcelas/{parcela_id}/pagar", ap_url, data=hoje).text
    assert _status("AP-001") == ["LIBERADA"] * 2 + ["PREVISTA"] * 4
    # antecipação: a seguradora quita toda a comissão e as demais comissões são liberadas
    r = _post(client, f"{ap_url}/quitar", ap_url, data=hoje)
    assert "4 comissão(ões) liberada(s)" in r.text and "Quitada pela seguradora" in r.text
    assert _status("AP-001") == ["LIBERADA"] * 6
    assert "já estava quitada" in _post(client, f"{ap_url}/quitar", ap_url, data=hoje).text
    assert "Comissão de Corretor Um marcada como paga" in _post(
        client, f"/financeiro/comissoes/{comissao_id}/pagar", ap_url, data=hoje, voltar=ap_url).text
    contas = client.get("/financeiro/contas-a-pagar?status=PAGA").text
    assert "AP-001" in contas and "Corretor Um" in contas

    # gerente: (recebido 200,00 − pago 33,33) × 10% = 16,67
    rel = client.get(f"/relatorios/gerentes?de={hoje}&ate={hoje}").text
    assert "Gerente Um" in rel and "R$ 200,00" in rel and "R$ 33,33" in rel and "R$ 166,67" in rel and "R$ 16,67" in rel
    fora = client.get("/relatorios/gerentes?de=2020-01-01&ate=2020-12-31").text
    assert "Sem movimento no período" in fora and "R$ 16,67" not in fora


def test_pagamento_a_vista_gera_comissao_em_parcela_unica(client):
    _preparar(client)
    _sair(client)
    cot_id, resultado_id = _cotacao_aceita(client)
    login(client, "admin@demo.local")
    assert "Apólice registrada com 1 parcela(s)" in _emitir(client, cot_id, resultado_id, "AP-VISTA", 1,
                                                            "2027-01-01", "2028-01-01").text
    with SessionLocal() as db:
        ap = db.query(Apolice).filter_by(numero="AP-VISTA").one()
        assert len(ap.itens) == 1 and ap.itens[0].valor == ap.premio_total
        assert sorted(k.valor for k in ap.itens[0].comissoes) == [Decimal("100.00"), Decimal("120.00")]


def test_apolice_vencida_trava_a_tela_ate_declarar_ou_renovar_e_relatorios(client):
    _preparar(client)
    _sair(client)
    hoje = date.today()
    inicio, fim = (hoje - timedelta(days=365)).isoformat(), hoje.isoformat()
    cot1, res1 = _cotacao_aceita(client)
    cot2, res2 = _cotacao_aceita(client)
    login(client, "admin@demo.local")
    _emitir(client, cot1, res1, "AP-VENCE-1", 2, inicio, fim)
    _emitir(client, cot2, res2, "AP-VENCE-2", 2, inicio, fim)
    with SessionLocal() as db:
        id1 = db.query(Apolice).filter_by(numero="AP-VENCE-1").one().id
        id2 = db.query(Apolice).filter_by(numero="AP-VENCE-2").one().id

    # venceu hoje e não foi renovada: o alerta trava as telas (menos a da própria apólice, onde se renova)
    inicio_html = client.get("/").text
    assert "Apólice vencida sem renovação" in inicio_html and "AP-VENCE-1" in inicio_html and "AP-VENCE-2" in inicio_html
    assert "Apólice vencida sem renovação" not in client.get(f"/financeiro/apolices/{id1}").text
    rel = client.get(f"/relatorios/apolices-a-vencer?de={fim}&ate={fim}").text
    assert "AP-VENCE-1" in rel and "vence hoje" in rel and "Pendente" in rel

    # declaração curta não libera; com a frase, fica gravado quem declarou
    assert "mínimo de 15 caracteres" in _post(client, f"/apolices/{id1}/nao-renovacao", "/", frase="não", voltar="/").text
    r = _post(client, f"/apolices/{id1}/nao-renovacao", "/", voltar="/",
              frase="Apólice não será renovada; o cliente foi informado por telefone.")
    assert "Não renovação da apólice AP-VENCE-1 registrada" in r.text
    with SessionLocal() as db:
        decl = db.query(ApoliceNaoRenovacao).filter_by(apolice_id=id1).one()
        assert decl.usuario_email == "admin@demo.local" and "cliente foi informado" in decl.frase and decl.criado_em
    assert "AP-VENCE-1" not in client.get("/").text.split("bloqueio-caixa")[-1]  # a 1ª saiu do alerta; a 2ª continua
    assert "Apólice vencida sem renovação" in client.get("/").text

    # a outra é renovada: nasce marcada como renovação e o alerta some
    url2 = f"/financeiro/apolices/{id2}"
    assert "Renovar apólice" in client.get(url2).text
    r = _post(client, f"{url2}/renovar", url2, numero="AP-VENCE-2-R", premio_total="2.400,00", premio_liquido="2.000,00",
              parcelas="4", primeiro_vencimento=fim, inicio_vigencia=fim,
              fim_vigencia=(hoje + timedelta(days=365)).isoformat())
    assert "registrada como renovação de AP-VENCE-2" in r.text and "Renovação" in r.text
    with SessionLocal() as db:
        nova = db.query(Apolice).filter_by(numero="AP-VENCE-2-R").one()
        assert nova.renovacao_de_id == id2 and nova.premio_liquido == Decimal("2000.00") and len(nova.itens) == 4
        assert sum(k.valor for p in nova.itens for k in p.comissoes) == Decimal("440.00")  # 2000 × 22%
    assert "já foi renovada" in _post(client, f"{url2}/renovar", url2, numero="X-99", premio_total="1", parcelas="1",
                                      primeiro_vencimento=fim, inicio_vigencia=fim, fim_vigencia="2099-01-01").text
    assert "Apólice vencida sem renovação" not in client.get("/").text

    rel = client.get(f"/relatorios/apolices-a-vencer?de={fim}&ate={fim}").text
    assert "Não será renovada" in rel and "cliente foi informado por telefone" in rel and "Renovada" in rel
    assert "AP-VENCE-2" not in client.get(f"/relatorios/apolices-a-vencer?de={fim}&ate={fim}&situacao=NAO_RENOVADA").text
    # produção: filtros por tipo, gerente e corretor
    base = f"/relatorios/producao?de={inicio}&ate={(hoje + timedelta(days=1)).isoformat()}"
    renov = client.get(base + "&tipo=RENOVACAO").text
    assert "AP-VENCE-2-R" in renov and "AP-VENCE-1" not in renov and "R$ 2.000,00" in renov
    novos = client.get(base + "&tipo=NOVO").text
    assert "AP-VENCE-1" in novos and "AP-VENCE-2-R" not in novos
    with SessionLocal() as db:
        gerente_id, corretor_id = db.query(GerenteComercial).first().id, db.query(Corretor).first().id
    assert "AP-VENCE-2-R" in client.get(base + f"&gerente_id={gerente_id}&corretor_id={corretor_id}").text
    assert "AP-VENCE-2-R" not in client.get(base + "&gerente_id=999999").text
    _sair(client)
    login(client, "cliente@demo.local")  # relatórios são internos
    assert client.get("/relatorios/producao").status_code == 403


def test_cliente_tambem_e_avisado_da_apolice_vencida_da_sua_administradora(client):
    _preparar(client)
    _sair(client)
    hoje = date.today()
    cot_id, res_id = _cotacao_aceita(client)
    login(client, "admin@demo.local")
    _emitir(client, cot_id, res_id, "AP-VENCE-3", 1, (hoje - timedelta(days=30)).isoformat(), hoje.isoformat())
    with SessionLocal() as db:
        ap_id = db.query(Apolice).filter_by(numero="AP-VENCE-3").one().id
    _sair(client)
    login(client, "cliente@demo.local")
    html = client.get("/").text
    assert "Apólice vencida sem renovação" in html and "AP-VENCE-3" in html and "Renovar esta apólice" not in html
    r = _post(client, f"/apolices/{ap_id}/nao-renovacao", "/", voltar="/",
              frase="O locatário saiu do imóvel; não haverá renovação.")
    assert "Apólice vencida sem renovação" not in r.text


def _xlsx(linhas) -> bytes:
    wb = Workbook()
    for linha in linhas:
        wb.active.append(linha)
    saida = io.BytesIO()
    wb.save(saida)
    return saida.getvalue()


def _importar(client, tipo, nome, conteudo):
    url = f"/cadastros/{tipo}/importar"
    return client.post(url, data={"csrf_token": csrf(client, url)}, files={"arquivo": (nome, conteudo)})


def test_importacao_de_corretores_e_administradoras_por_planilha(client):
    _preparar(client)
    modelo = client.get("/cadastros/corretores/modelo.xlsx")
    assert modelo.status_code == 200
    assert [c.value for c in load_workbook(io.BytesIO(modelo.content)).active[1]][:2] == ["nome", "documento"]

    planilha = _xlsx([["Nome", "CPF/CNPJ", "SUSEP", "E-mail", "Comissão"],
                      ["Corretor Um Atualizado", CNPJ_CORRETOR, "S-1", "um@exemplo.com", "7,5"],
                      ["Corretor Pessoa Física", CPF_CORRETOR, "", "", "3"],
                      ["Corretor Ruim", "123", "", "sem-arroba", "200"]])
    r = _importar(client, "corretores", "corretores.xlsx", planilha)
    assert r.status_code == 200 and "1 linha(s) com erro" in r.text and "CPF/CNPJ inválido" in r.text
    with SessionLocal() as db:
        um = db.query(Corretor).filter_by(documento="45997418000153").one()
        assert um.nome == "Corretor Um Atualizado" and um.comissao_pct == Decimal("7.50") and um.codigo_susep == "S-1"
        assert db.query(Corretor).filter_by(documento="11144477735").one().comissao_pct == Decimal("3.00")
        assert db.query(Corretor).count() == 2

    csv = ("Razão Social;CNPJ;Cidade;UF;Comissão;Gerente\n"
           "Imobiliária Nova Ltda;45.997.418/0001-53;Curitiba;PR;9,5;Gerente Um\n"
           "Imobiliária Sem Gerente;04.252.011/0001-10;Recife;PE;;Fulano Inexistente\n").encode("utf-8")
    r = _importar(client, "administradoras", "adm.csv", csv)
    assert "1 criado(s)" in r.text and "gerente comercial não cadastrado" in r.text
    with SessionLocal() as db:
        nova = db.query(Administradora).filter_by(cnpj="45997418000153").one()
        assert (nova.cidade, nova.uf, nova.comissao_pct, nova.gerente.nome) == (
            "Curitiba", "PR", Decimal("9.50"), "Gerente Um")
        assert db.query(Administradora).filter_by(cnpj="04252011000110").count() == 0
    # arquivos inválidos são recusados com mensagem
    assert "Tipo de arquivo não aceito" in _importar(client, "corretores", "dados.txt", b"x").text
    assert "Coluna(s) obrigatória(s) ausente(s)" in _importar(client, "corretores", "c.csv", b"email\na@b.com\n").text


def test_tela_de_login_dividida_com_a_marca(client):
    html = client.get("/login").text
    assert 'class="publico-marca"' in html and "/static/img/logo-fedcorp.png" in html
    assert html.index("publico-marca") < html.index("publico-form") < html.index('action="/login"')
    assert client.get("/static/img/logo-fedcorp.png").status_code == 200
    assert "--cor-primaria: #104d7f;" in client.get("/tema.css").text  # a cor da marca vem do tema (app/temas/)
