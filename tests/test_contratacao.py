"""Contratação: segunda tela, com a seguradora escolhida e os dados obrigatórios do proprietário."""

from datetime import date
from decimal import Decimal

from app.database import SessionLocal
from app.config import get_settings
from app.enums import Seguradora
from app.models import Auditoria, Contratacao, Cotacao, EmailFila
from app.seguradoras import pagamento
from app.services import email
from app.services import retencao

from .conftest import COTACAO_VALIDA, csrf, login

SO_MIOLO = {"X-Requested-With": "fetch"}
PROPRIETARIO = {
    "pagamento": "BOLETO:3",
    "documento": "111.444.777-35", "nome": "Paulo Roberto Lopes", "nascimento": "1961-02-06",
    "email": "Paulo@Example.com", "telefone": "(21) 99999-9781", "cep": "20040-020", "logradouro": "Rua da Assembleia",
    "numero": "10", "complemento": "sala 5", "bairro": "Centro", "cidade": "Rio de Janeiro", "uf": "RJ",
}


def _cotacao_aceita(client) -> tuple[int, int]:
    """Cotação nova e o id de um resultado que aceitou (CPF que o simulador aprova)."""
    r = client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, seguradoras=["TOO", "PORTO", "TOKIO", "ALLIANZ"],
                                                csrf_token=csrf(client, "/cotacoes/nova")), follow_redirects=False)
    cot_id = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        return cot_id, db.get(Cotacao, cot_id).resultados_aceitos[0].id


def test_contratacao_exige_todos_os_dados_do_proprietario(client):
    login(client, "cliente@demo.local")
    cot_id, res_id = _cotacao_aceita(client)
    assert f'href="/cotacoes/{cot_id}/contratar?resultado_id={res_id}"' in client.get(f"/cotacoes/{cot_id}").text
    tela = client.get(f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}")
    assert tela.status_code == 200 and "Proprietário do imóvel (locador)" in tela.text and "Data de nascimento *" in tela.text
    token = csrf(client, f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}")
    r = client.post(f"/cotacoes/{cot_id}/contratar", data={"resultado_id": str(res_id), "csrf_token": token})
    assert r.status_code == 422
    for msg in ("CPF ou CNPJ inválido", "Informe o nome completo", "Informe a data de nascimento", "E-mail inválido",
                "Telefone com DDD", "CEP com 8 dígitos", "Logradouro obrigatório", "Número obrigatório",
                "Bairro obrigatório", "Cidade obrigatório", "Selecione a UF"):
        assert msg in r.text, msg
    r = client.post(f"/cotacoes/{cot_id}/contratar",
                    data=dict(PROPRIETARIO, nascimento="2999-01-01", resultado_id=str(res_id), csrf_token=token))
    assert r.status_code == 422 and "Informe a data de nascimento" in r.text
    with SessionLocal() as db:
        assert db.query(Contratacao).filter_by(cotacao_id=cot_id).count() == 0


def test_contratacao_grava_aparece_na_cotacao_na_proposta_e_no_painel(client):
    login(client, "cliente@demo.local")
    cot_id, res_id = _cotacao_aceita(client)
    token = csrf(client, f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}")
    r = client.post(f"/cotacoes/{cot_id}/contratar", follow_redirects=False,
                    data=dict(PROPRIETARIO, resultado_id=str(res_id), csrf_token=token))
    assert r.status_code == 303 and r.headers["location"] == f"/cotacoes/{cot_id}"
    with SessionLocal() as db:
        k = db.query(Contratacao).filter_by(cotacao_id=cot_id).one()
        assert k.resultado_id == res_id and k.proprietario_documento == "11144477735"
        assert k.proprietario_nascimento == date(1961, 2, 6) and k.proprietario_email == "paulo@example.com"
        assert k.proprietario_telefone == "21999999781" and k.cep == "20040020" and k.uf == "RJ"
        seguradora = k.resultado.seguradora.rotulo
        trilha = db.query(Auditoria).filter_by(entidade="Contratacao", entidade_id=k.id).one()
        assert trilha.acao == "CRIAR" and "Paulo" not in trilha.detalhe and "11144477735" not in trilha.detalhe
    detalhe = client.get(f"/cotacoes/{cot_id}").text
    assert f"Contratação solicitada · {seguradora}" in detalhe and "Paulo Roberto Lopes" in detalhe
    miolo = client.get(f"/cotacoes/{cot_id}/proposta", headers=SO_MIOLO).text
    for trecho in ("Dados do proprietário", "PAULO ROBERTO LOPES", "111.444.777-35", "06/02/1961", "Rua da Assembleia",
                   "CONTRATAÇÃO SOLICITADA"):
        assert trecho in miolo, trecho
    assert "Contratação solicitada: falta registrar a apólice" in client.get("/").text
    # alterar: a tela volta preenchida e grava por cima (continua uma por cotação)
    tela = client.get(f"/cotacoes/{cot_id}/contratar").text
    assert 'value="Paulo Roberto Lopes"' in tela and 'value="1961-02-06"' in tela and "Salvar contratação" in tela
    client.post(f"/cotacoes/{cot_id}/contratar",
                data=dict(PROPRIETARIO, nome="Paulo R. Lopes", resultado_id=str(res_id), csrf_token=token))
    with SessionLocal() as db:
        assert db.query(Contratacao).filter_by(cotacao_id=cot_id).one().proprietario_nome == "Paulo R. Lopes"


def test_proprietario_pessoa_juridica_dispensa_nascimento(client):
    login(client, "cliente@demo.local")
    cot_id, res_id = _cotacao_aceita(client)
    token = csrf(client, f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}")
    r = client.post(f"/cotacoes/{cot_id}/contratar", follow_redirects=False,
                    data=dict(PROPRIETARIO, documento="11.222.333/0001-81", nascimento="", resultado_id=str(res_id),
                              csrf_token=token))
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        k = db.query(Contratacao).filter_by(cotacao_id=cot_id).one()
        assert k.proprietario_documento == "11222333000181" and k.proprietario_nascimento is None


def test_so_contrata_seguradora_que_aceitou_e_antes_da_apolice(client):
    login(client, "cliente@demo.local")
    cot_id, res_id = _cotacao_aceita(client)
    outra, _ = _cotacao_aceita(client)
    token = csrf(client, f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}")
    # resultado de outra cotação não serve
    r = client.post(f"/cotacoes/{outra}/contratar", data=dict(PROPRIETARIO, resultado_id=str(res_id), csrf_token=token))
    assert r.status_code == 400
    assert client.get(f"/cotacoes/{cot_id}/contratar?resultado_id=999999").status_code == 400
    assert client.get("/cotacoes/999999/contratar").status_code == 404
    assert client.post(f"/cotacoes/{cot_id}/contratar", data=dict(PROPRIETARIO, resultado_id=str(res_id))).status_code == 400  # sem CSRF
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    login(client, "financeiro@demo.local")
    assert client.get(f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}").status_code == 403


def test_exclusao_dos_dados_pessoais_apaga_a_contratacao(client):
    login(client, "cliente@demo.local")
    cot_id, res_id = _cotacao_aceita(client)
    token = csrf(client, f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}")
    client.post(f"/cotacoes/{cot_id}/contratar", data=dict(PROPRIETARIO, resultado_id=str(res_id), csrf_token=token))
    with SessionLocal() as db:
        retencao.anonimizar_cotacao(db, db.get(Cotacao, cot_id), None, "teste")
        assert db.query(Contratacao).filter_by(cotacao_id=cot_id).count() == 0
    assert client.get(f"/cotacoes/{cot_id}/contratar").status_code == 409


DESTINO = "segurofianca@grupofedcorp.com.br"


def _avisos(cot_id: int) -> list[EmailFila]:
    with SessionLocal() as db:
        codigo = db.get(Cotacao, cot_id).codigo
        return db.query(EmailFila).filter(EmailFila.para == DESTINO, EmailFila.assunto.contains(codigo)).order_by(EmailFila.id).all()


def test_contratacao_confirmada_avisa_a_equipe_por_email_com_os_dados(client):
    login(client, "cliente@demo.local")
    cot_id, res_id = _cotacao_aceita(client)
    token = csrf(client, f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}")
    # com erro de preenchimento nada é enviado
    client.post(f"/cotacoes/{cot_id}/contratar", data=dict(PROPRIETARIO, email="x", resultado_id=str(res_id), csrf_token=token))
    assert _avisos(cot_id) == []
    client.post(f"/cotacoes/{cot_id}/contratar",
                data=dict(PROPRIETARIO, estado_civil="Casado(a)", resultado_id=str(res_id), csrf_token=token))
    (aviso,) = _avisos(cot_id)
    assert aviso.assunto.startswith("Contratação confirmada: COT-") and aviso.sensivel and aviso.enviado_em is None
    for trecho in ("Seguradora escolhida", "Paulo Roberto Lopes", "111.444.777-35", "06/02/1961", "Casado(a)",
                   "paulo@example.com", "(21) 99999-9781", "Rua da Assembleia, 10, sala 5", "Maria da Silva",
                   "529.982.247-25", "Av. Paulista", "cliente@demo.local", f"/cotacoes/{cot_id}"):
        assert trecho in aviso.html, trecho
    # alterar a contratação avisa de novo, como alteração
    client.post(f"/cotacoes/{cot_id}/contratar",
                data=dict(PROPRIETARIO, nome="Paulo R. Lopes", resultado_id=str(res_id), csrf_token=token))
    assert [a.assunto.split(":")[0] for a in _avisos(cot_id)] == ["Contratação confirmada", "Contratação alterada"]
    # depois do envio o conteúdo com dados pessoais sai da fila
    with SessionLocal() as db:
        email.processar_fila(db)
    assert all(a.enviado_em and a.html == email.CORPO_REMOVIDO for a in _avisos(cot_id))


def test_estado_civil_e_opcional_e_so_aceita_a_lista(client):
    login(client, "cliente@demo.local")
    cot_id, res_id = _cotacao_aceita(client)
    tela = client.get(f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}").text
    assert "Estado civil" in tela and "Não informado" in tela and "União estável" in tela
    token = csrf(client, f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}")
    r = client.post(f"/cotacoes/{cot_id}/contratar",
                    data=dict(PROPRIETARIO, estado_civil="Enrolado", resultado_id=str(res_id), csrf_token=token))
    assert r.status_code == 422 and "Selecione um estado civil da lista" in r.text
    client.post(f"/cotacoes/{cot_id}/contratar", data=dict(PROPRIETARIO, resultado_id=str(res_id), csrf_token=token))
    with SessionLocal() as db:
        assert db.query(Contratacao).filter_by(cotacao_id=cot_id).one().proprietario_estado_civil is None
    client.post(f"/cotacoes/{cot_id}/contratar",
                data=dict(PROPRIETARIO, estado_civil="Viúvo(a)", resultado_id=str(res_id), csrf_token=token))
    with SessionLocal() as db:
        assert db.query(Contratacao).filter_by(cotacao_id=cot_id).one().proprietario_estado_civil == "Viúvo(a)"
    assert "Viúvo(a)" in client.get(f"/cotacoes/{cot_id}/proposta", headers=SO_MIOLO).text


def test_sem_destinatario_configurado_a_contratacao_grava_sem_avisar(client, monkeypatch):
    monkeypatch.setenv("EMAIL_CONTRATACAO", "")
    get_settings.cache_clear()
    try:
        login(client, "cliente@demo.local")
        cot_id, res_id = _cotacao_aceita(client)
        token = csrf(client, f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}")
        r = client.post(f"/cotacoes/{cot_id}/contratar", follow_redirects=False,
                        data=dict(PROPRIETARIO, resultado_id=str(res_id), csrf_token=token))
        assert r.status_code == 303 and _avisos(cot_id) == []
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()



def _resultado_da(cot_id: int, seguradora: Seguradora):
    with SessionLocal() as db:
        r = next(r for r in db.get(Cotacao, cot_id).resultados_aceitos if r.seguradora == seguradora)
        return r.id, r.premio_total


def _cotacao_com(client, seguradora: Seguradora, **extra) -> tuple[int, int, Decimal]:
    """Cotação em que a seguradora pedida aceitou (troca o CPF até o simulador aprovar)."""
    for cpf in ("529.982.247-25", "111.444.777-35", "123.456.789-09", "935.411.347-80", "390.533.447-05"):
        r = client.post("/cotacoes/nova", follow_redirects=False,
                        data=dict(COTACAO_VALIDA, cpf=cpf, seguradoras=[seguradora.value], **extra,
                                  csrf_token=csrf(client, "/cotacoes/nova")))
        cot_id = int(r.headers["location"].rsplit("/", 1)[1])
        with SessionLocal() as db:
            if db.get(Cotacao, cot_id).resultados_aceitos:
                return (cot_id, *_resultado_da(cot_id, seguradora))
    raise AssertionError("nenhum CPF de teste foi aceito")


def test_regra_padrao_cartao_debito_e_boleto_a_vista_ou_em_ate_12(client):
    login(client, "cliente@demo.local")
    cot_id, res_id, total = _cotacao_com(client, Seguradora.TOO)
    formas = pagamento.opcoes(Seguradora.TOO, total, 30)
    assert [(f.rotulo, len(lista)) for f, lista in formas] == [
        ("Cartão de crédito", 12), ("Débito em conta corrente", 12), ("Boleto", 12)]
    assert pagamento.opcoes(Seguradora.POTTENCIAL, total, 30)[0][1][-1].parcelas == 12
    assert pagamento.opcoes(Seguradora.TOO, total, 6)[0][1][-1].parcelas == 6  # nunca além da vigência
    tela = client.get(f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}").text
    for trecho in ("Forma de pagamento e parcelamento *", '<optgroup label="Cartão de crédito">', 'value="CARTAO_CREDITO:12"',
                   'value="DEBITO_AUTOMATICO:1"', 'value="BOLETO:12"', "À vista ou em até 12 vezes, sem juros"):
        assert trecho in tela, trecho
    assert "FATURA" not in tela and 'value="BOLETO:13"' not in tela
    token = csrf(client, f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}")
    for errado in ("", "PIX:1", "BOLETO:13", "BOLETO:0", "FATURA:2", "BOLETO"):
        r = client.post(f"/cotacoes/{cot_id}/contratar",
                        data=dict(PROPRIETARIO, pagamento=errado, resultado_id=str(res_id), csrf_token=token))
        assert r.status_code == 422 and "Selecione a forma de pagamento e o parcelamento" in r.text, errado
    client.post(f"/cotacoes/{cot_id}/contratar",
                data=dict(PROPRIETARIO, pagamento="DEBITO_AUTOMATICO:12", resultado_id=str(res_id), csrf_token=token))
    with SessionLocal() as db:
        k = db.query(Contratacao).filter_by(cotacao_id=cot_id).one()
        assert (k.forma_pagamento, k.parcelas, k.desconto_pagamento_pct) == ("DEBITO_AUTOMATICO", 12, 0)
        assert k.valor_parcela == (total / 12).quantize(Decimal("0.01"))
        resumo = k.pagamento_resumo
    assert resumo.startswith("Débito em conta corrente · 12 x R$") and "desconto" not in resumo
    assert resumo in client.get(f"/cotacoes/{cot_id}").text
    assert resumo in client.get(f"/cotacoes/{cot_id}/proposta", headers=SO_MIOLO).text
    (aviso,) = _avisos(cot_id)
    assert resumo in aviso.html
    assert 'value="DEBITO_AUTOMATICO:12" selected' in client.get(f"/cotacoes/{cot_id}/contratar").text


def test_porto_seguro_tem_tabela_propria_com_desconto_e_fatura(client):
    login(client, "cliente@demo.local")
    cot_id, res_id, total = _cotacao_com(client, Seguradora.PORTO, vigencia_meses="60")
    formas = {f.codigo: lista for f, lista in pagamento.opcoes(Seguradora.PORTO, total, 60)}
    assert [len(formas[c]) for c in ("CARTAO_CREDITO", "DEBITO_AUTOMATICO", "BOLETO", "FATURA")] == [60, 12, 12, 60]
    desconto = lambda codigo, n: next(o.desconto_pct for o in formas[codigo] if o.parcelas == n)  # noqa: E731
    assert (desconto("BOLETO", 4), desconto("BOLETO", 5)) == (10, 0)
    assert (desconto("CARTAO_CREDITO", 10), desconto("CARTAO_CREDITO", 11)) == (10, 0)
    assert (desconto("FATURA", 4), desconto("FATURA", 5)) == (10, 0)
    assert [o.nota for o in formas["FATURA"] if o.parcelas in (59, 60)] == ["sem juros e sem entrada", "sem juros, com entrada"]
    tela = client.get(f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}").text
    for trecho in ("Cartão de crédito Porto Seguro", "Não ocupa o limite do cartão", "Fatura mensal",
                   "Só para imobiliárias cadastradas na Porto Seguro", 'value="CARTAO_CREDITO:60"', 'value="FATURA:59"',
                   "com 10% de desconto"):
        assert trecho in tela, trecho
    assert 'value="BOLETO:13"' not in tela
    token = csrf(client, f"/cotacoes/{cot_id}/contratar?resultado_id={res_id}")
    client.post(f"/cotacoes/{cot_id}/contratar",
                data=dict(PROPRIETARIO, pagamento="BOLETO:4", resultado_id=str(res_id), csrf_token=token))
    with SessionLocal() as db:
        k = db.query(Contratacao).filter_by(cotacao_id=cot_id).one()
        assert (k.forma_pagamento, k.parcelas, k.desconto_pagamento_pct) == ("BOLETO", 4, 10)
        assert k.valor_parcela == (total * Decimal("0.9") / 4).quantize(Decimal("0.01"))
        assert "com 10,00% de desconto" in k.pagamento_resumo or "com 10% de desconto" in k.pagamento_resumo
