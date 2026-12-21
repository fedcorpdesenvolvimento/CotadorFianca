"""Tela do resultado em cards e o "Alterar e cotar" de UMA seguradora."""

from decimal import Decimal

from app.database import SessionLocal
from app.enums import Seguradora, StatusResultado
from app.models import Administradora, Contratacao, Cotacao
from app.services import ajustes_seguradora
from app.services.cotacao_service import montar_pedido, pedido_da_seguradora

from .conftest import COTACAO_VALIDA, csrf, login


def _criar(client, seguradoras=("TOO", "PORTO", "TOKIO"), **extra):
    with SessionLocal() as db:
        adm = db.query(Administradora).filter(Administradora.corretora_padrao_id.isnot(None)).first()
        adm_id, cor_id = str(adm.id), str(adm.corretora_padrao_id)
    dados = dict(COTACAO_VALIDA, administradora_id=adm_id, corretora_id=cor_id, seguradoras=list(seguradoras),
                 csrf_token=csrf(client, "/cotacoes/nova"), **extra)
    r = client.post("/cotacoes/nova", data=dados, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def _resultados(cot_id):
    with SessionLocal() as db:
        c = db.get(Cotacao, cot_id)
        return {r.seguradora.value: (r.id, r.status, r.premio_total) for r in c.resultados}, c.parametros_seguradoras


def _form_ajuste(client, cot_id, codigo, **campos):
    base = {"multiplo_garantia": "30", "desconto_pct": "", "agravo_pct": "", "cob_danos_imovel": "on",
            "cob_multa_contratual": "on"}
    return dict(base, **campos, csrf_token=csrf(client, f"/cotacoes/{cot_id}/seguradoras/{codigo}/alterar"))


def test_resultado_em_cards_com_botoes_por_seguradora(client):
    login(client, "admin@demo.local")
    cot_id = _criar(client)
    html = client.get(f"/cotacoes/{cot_id}").text
    assert html.count('class="seg-card') == 3
    assert f"/cotacoes/{cot_id}/seguradoras/TOO/alterar" in html and "Alterar e cotar" in html
    assert 'name="resultado_ids"' in html  # caixa do PDF continua no card das aceitas


def test_alterar_cota_so_a_seguradora_escolhida(client):
    login(client, "admin@demo.local")
    cot_id = _criar(client)
    antes, _ = _resultados(cot_id)
    alvo = next(s for s, (_, st, _p) in antes.items() if st == StatusResultado.ACEITA)  # o mock decide pelo CPF
    outras = [s for s in antes if s != alvo]
    rotulo = Seguradora(alvo).rotulo

    html = client.get(f"/cotacoes/{cot_id}/seguradoras/{alvo}/alterar").text
    assert f"só para a {rotulo}" in html and "Dados exigidos pela Pottencial" not in html

    r = client.post(f"/cotacoes/{cot_id}/seguradoras/{alvo}/alterar", follow_redirects=False,
                    data=_form_ajuste(client, cot_id, alvo, multiplo_garantia="24", cob_pintura_interna="on"))
    assert r.status_code == 303 and r.headers["location"].endswith(f"#seguradora-{alvo}")
    depois, params = _resultados(cot_id)
    assert params == {alvo: {"ajustes": {"multiplo_garantia": 24, "cob_pintura_interna": True}}}
    assert depois[alvo][0] == antes[alvo][0]              # mesmo registro, atualizado
    assert depois[alvo][2] > antes[alvo][2]               # pintura incluída só nela: prêmio maior
    assert all(depois[s] == antes[s] for s in outras)     # as demais não foram cotadas de novo

    html = client.get(f"/cotacoes/{cot_id}").text
    assert "Condições próprias: Garantia 24x · Com pintura interna" in html

    # Voltar às condições da cotação
    client.post(f"/cotacoes/{cot_id}/seguradoras/{alvo}/alterar",
                data=_form_ajuste(client, cot_id, alvo, acao="restaurar"))
    final, params = _resultados(cot_id)
    assert params is None and final[alvo][2] == antes[alvo][2]


def test_pedido_aplica_os_ajustes_so_da_propria_seguradora(client):
    login(client, "admin@demo.local")
    cot_id = _criar(client)
    with SessionLocal() as db:
        c = db.get(Cotacao, cot_id)
        c.parametros_seguradoras = {"TOO": {"ajustes": {"multiplo_garantia": 12, "desconto_pct": "5.00"}},
                                    "POTTENCIAL": {"parcelas": 2, "ajustes": {"cob_pintura_interna": True}}}
        pedido = montar_pedido(c)  # sem commit: só monta o pedido
    too = pedido_da_seguradora(pedido, None, Seguradora.TOO)
    assert too.multiplo_garantia == 12 and too.desconto_pct == Decimal("5.00")
    porto = pedido_da_seguradora(pedido, None, Seguradora.PORTO)
    assert porto.multiplo_garantia == pedido.multiplo_garantia and porto.desconto_pct == pedido.desconto_pct
    pot = pedido_da_seguradora(pedido, None, Seguradora.POTTENCIAL)
    assert pot.cob_pintura_interna is True
    assert pedido.parametros(Seguradora.POTTENCIAL) == {"parcelas": 2}  # "ajustes" não vai para os Extras


def test_ler_guarda_so_o_que_difere_e_valida(client):
    login(client, "admin@demo.local")
    cot_id = _criar(client)
    with SessionLocal() as db:
        c = db.get(Cotacao, cot_id)
        a, e = ajustes_seguradora.ler({"multiplo_garantia": "30", "cob_danos_imovel": "on",
                                       "cob_multa_contratual": "on"}, c)
        assert (a, e) == ({}, {})
        a, e = ajustes_seguradora.ler({"multiplo_garantia": "7", "desconto_pct": "5", "agravo_pct": "3"}, c)
        assert set(e) == {"multiplo_garantia", "agravo_pct"}

    r = client.post(f"/cotacoes/{cot_id}/seguradoras/TOO/alterar",
                    data=_form_ajuste(client, cot_id, "TOO", desconto_pct="5", agravo_pct="3"))
    assert r.status_code == 422 and "nunca os dois" in r.text


def test_nao_altera_seguradora_contratada_nem_de_outra_administradora(client):
    login(client, "admin@demo.local")
    cot_id = _criar(client)
    ids, _ = _resultados(cot_id)
    alvo = next(s for s, (_, st, _p) in ids.items() if st == StatusResultado.ACEITA)
    outra = next(s for s in ids if s != alvo)
    assert client.get(f"/cotacoes/{cot_id}/seguradoras/JUNTO/alterar").status_code == 404  # não consultada
    with SessionLocal() as db:
        c = db.get(Cotacao, cot_id)
        db.add(Contratacao(cotacao_id=cot_id, resultado_id=ids[alvo][0], forma_pagamento="BOLETO", parcelas=1,
                           proprietario_documento="52998224725", proprietario_nome="Fulano de Tal",
                           proprietario_email="f@example.com", proprietario_telefone="11987654321",
                           cep=c.cep, logradouro=c.logradouro, numero=c.numero, bairro=c.bairro, cidade=c.cidade,
                           uf=c.uf))
        db.commit()
    assert client.get(f"/cotacoes/{cot_id}/seguradoras/{alvo}/alterar").status_code == 409
    assert client.get(f"/cotacoes/{cot_id}/seguradoras/{outra}/alterar").status_code == 200

    # Cliente de outra administradora: 404
    login(client, "cliente@demo.local")
    with SessionLocal() as db:
        outra = db.get(Cotacao, cot_id).administradora_id
        from app.models import Usuario
        dono = db.query(Usuario).filter_by(email="cliente@demo.local").one().administradora_id
    if outra != dono:
        assert client.get(f"/cotacoes/{cot_id}/seguradoras/{outra}/alterar").status_code == 404


def test_fedcorp_altera_pottencial_sem_perder_a_comissao(client):
    login(client, "admin@demo.local")
    cot_id = _criar(client, seguradoras=("POTTENCIAL",), pot_comissao_pct="20", pot_parcelas="2")
    login(client, "fedcorp@demo.local")
    html = client.get(f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/alterar").text
    assert "Dados exigidos pela Pottencial" in html and "Comissão da corretora (%)" not in html
    client.post(f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/alterar",
                data=_form_ajuste(client, cot_id, "POTTENCIAL", pot_parcelas="3", multiplo_garantia="12"))
    _, params = _resultados(cot_id)
    assert params["POTTENCIAL"] == {"comissao_pct": "20.00", "parcelas": 3, "ajustes": {"multiplo_garantia": 12}}


def test_nao_aceita_mostra_a_situacao_e_permite_alterar_e_cotar(client):
    login(client, "admin@demo.local")
    cot_id = _criar(client)
    ids, _ = _resultados(cot_id)
    alvo = next(iter(ids))
    with SessionLocal() as db:
        r = next(x for x in db.get(Cotacao, cot_id).resultados if x.seguradora.value == alvo)
        r.status, r.premio_mensal, r.premio_total, r.mensagem = StatusResultado.RECUSADA, None, None, "Renda insuficiente."
        db.commit()
    html = client.get(f"/cotacoes/{cot_id}").text
    card = html.split(f'id="seguradora-{alvo}"', 1)[1].split("</article>", 1)[0]
    assert "Não aceita: recusada pela seguradora" in card and "Renda insuficiente." in card
    assert f"/seguradoras/{alvo}/alterar" in card and "Alterar e cotar de novo" in card
    assert "Contratar" not in card and 'name="resultado_ids"' not in card
    assert client.get(f"/cotacoes/{cot_id}/seguradoras/{alvo}/alterar").status_code == 200


# ---------------- comissão por seguradora no "Alterar e cotar" ----------------

def test_admin_informa_a_comissao_da_too_dentro_da_faixa(client):
    login(client, "admin@demo.local")
    cot_id = _criar(client)
    html = client.get(f"/cotacoes/{cot_id}/seguradoras/TOO/alterar").text
    assert 'name="comissao_pct"' in html and "aceita comissão de 10,00% a 40,00%" in html

    r = client.post(f"/cotacoes/{cot_id}/seguradoras/TOO/alterar",
                    data=_form_ajuste(client, cot_id, "TOO", comissao_pct="45"))
    assert r.status_code == 422 and "a Too Seguros aceita de 10,00% a 40,00%" in r.text

    r = client.post(f"/cotacoes/{cot_id}/seguradoras/TOO/alterar", follow_redirects=False,
                    data=_form_ajuste(client, cot_id, "TOO", comissao_pct="25,5"))
    assert r.status_code == 303
    _, params = _resultados(cot_id)
    assert params["TOO"]["ajustes"] == {"comissao_pct": "25.50"}
    assert 'value="25,50"' in client.get(f"/cotacoes/{cot_id}/seguradoras/TOO/alterar").text
    # Os cards (vistos também pelo Cliente) não mostram a comissão.
    assert "25,50" not in client.get(f"/cotacoes/{cot_id}").text

    # A comissão ajustada vale sobre a cadastrada, só para a Too.
    from app.models import SeguradoraComercial
    with SessionLocal() as db:
        pedido = montar_pedido(db.get(Cotacao, cot_id))
    comercial = SeguradoraComercial(seguradora=Seguradora.TOO, comissao_pct=Decimal("15"), desconto_pct=Decimal(0))
    assert pedido_da_seguradora(pedido, comercial, Seguradora.TOO).comissao_pct == Decimal("25.50")
    porto = SeguradoraComercial(seguradora=Seguradora.PORTO, comissao_pct=Decimal("15"), desconto_pct=Decimal(0))
    assert pedido_da_seguradora(pedido, porto, Seguradora.PORTO).comissao_pct == Decimal("15")

    # Em branco volta a valer a cadastrada.
    client.post(f"/cotacoes/{cot_id}/seguradoras/TOO/alterar", data=_form_ajuste(client, cot_id, "TOO"))
    _, params = _resultados(cot_id)
    assert params is None


def test_fedcorp_nao_ve_a_comissao_e_nao_apaga_a_ajustada(client):
    login(client, "admin@demo.local")
    cot_id = _criar(client)
    client.post(f"/cotacoes/{cot_id}/seguradoras/TOO/alterar",
                data=_form_ajuste(client, cot_id, "TOO", comissao_pct="30"))
    login(client, "fedcorp@demo.local")
    assert 'name="comissao_pct"' not in client.get(f"/cotacoes/{cot_id}/seguradoras/TOO/alterar").text
    client.post(f"/cotacoes/{cot_id}/seguradoras/TOO/alterar",
                data=_form_ajuste(client, cot_id, "TOO", multiplo_garantia="24", comissao_pct="11"))
    _, params = _resultados(cot_id)
    assert params["TOO"]["ajustes"] == {"multiplo_garantia": 24, "comissao_pct": "30.00"}


def test_pottencial_mantem_a_comissao_no_bloco_proprio(client):
    login(client, "admin@demo.local")
    cot_id = _criar(client, seguradoras=("POTTENCIAL",))
    html = client.get(f"/cotacoes/{cot_id}/seguradoras/POTTENCIAL/alterar").text
    assert "Comissão da corretora nesta seguradora" not in html


# ---------------- comissão mínima da seguradora e campo na nova cotação ----------------

def test_comissao_zerada_vira_o_minimo_da_faixa_da_seguradora():
    """Too exige 10% a 40%: com a comissão cadastrada zerada, o pedido vai com o mínimo, não com erro."""
    from dataclasses import replace as _replace
    from decimal import Decimal as D

    from app.enums import Seguradora as S
    from app.models import SeguradoraComercial
    from app.services.cotacao_service import pedido_da_seguradora
    from .test_too_cotacao import _pedido  # pedido válido para a Too

    base = _replace(_pedido(), comissao_pct=D(0), parametros_seguradoras={})
    zerada = SeguradoraComercial(seguradora=S.TOO, comissao_pct=D(0), desconto_pct=D(0))
    assert pedido_da_seguradora(base, zerada, S.TOO).comissao_pct == D(10)
    assert pedido_da_seguradora(base, None, S.TOO).comissao_pct == D(10)
    cadastrada = SeguradoraComercial(seguradora=S.TOO, comissao_pct=D("15.50"), desconto_pct=D(0))
    assert pedido_da_seguradora(base, cadastrada, S.TOO).comissao_pct == D("15.50")
    ajustado = _replace(base, parametros_seguradoras={"TOO": {"ajustes": {"comissao_pct": "25.00"}}})
    assert pedido_da_seguradora(ajustado, zerada, S.TOO).comissao_pct == D("25.00")
    # seguradora sem faixa conhecida: a comissão zerada continua zerada
    assert pedido_da_seguradora(base, None, S.PORTO).comissao_pct == D(0)


def test_nova_cotacao_tem_o_campo_de_comissao_da_too_so_para_quem_ve_comissao(client):
    login(client, "admin@demo.local")
    html = client.get("/cotacoes/nova").text
    assert 'name="too_comissao_pct"' in html and 'data-comissao-min="10"' in html and 'data-comissao-max="40"' in html
    client.post("/logout", data={"csrf_token": csrf(client, "/cotacoes/nova")})
    login(client, "fedcorp@demo.local")
    assert 'name="too_comissao_pct"' not in client.get("/cotacoes/nova").text


def test_nova_cotacao_grava_a_comissao_da_too_e_recusa_fora_da_faixa(client):
    from app.database import SessionLocal as _S
    from app.models import Cotacao as _C

    login(client, "admin@demo.local")
    nova = client.get("/cotacoes/nova").text
    import re as _re
    ids = {k: _re.search(rf'name="{k}"[^>]*>.*?<option value="(\d+)"', nova, _re.S).group(1)
           for k in ("administradora_id", "corretora_id")}
    dados = dict(COTACAO_VALIDA, **ids, seguradoras=["TOO"])
    r = client.post("/cotacoes/nova", data=dict(dados, too_comissao_pct="5", csrf_token=csrf(client, "/cotacoes/nova")))
    assert r.status_code == 422 and "a Too Seguros aceita de" in r.text
    r = client.post("/cotacoes/nova", follow_redirects=False,
                    data=dict(dados, too_comissao_pct="12,5", csrf_token=csrf(client, "/cotacoes/nova")))
    assert r.status_code == 303
    with _S() as db:
        c = db.get(_C, int(r.headers["location"].rsplit("/", 1)[1]))
        assert c.parametros_seguradoras["TOO"]["ajustes"] == {"comissao_pct": "12.50"}
    # o "Alterar e cotar" mostra a comissão gravada e os dados da pergunta do mínimo
    tela = client.get(f"/cotacoes/{c.id}/seguradoras/TOO/alterar").text
    assert 'value="12,50"' in tela and 'data-comissao-min="10"' in tela
