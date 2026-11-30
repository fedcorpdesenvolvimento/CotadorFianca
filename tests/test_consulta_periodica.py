"""Consulta periódica das seguradoras que ficaram de responder depois, e o sino de novidades."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.database import SessionLocal
from app.enums import Seguradora, StatusResultado
from app.models import Cotacao, CotacaoResultado, Notificacao, agora
from app.seguradoras.base import RespostaCotacao
from app.services import cotacao_service, retencao

from .conftest import COTACAO_VALIDA, csrf, login

EMAIL = "cliente@demo.local"
CNPJ = "11.222.333/0001-81"


class _Falsa:
    """Seguradora de mentira: devolve, a cada cotação, a próxima resposta da fila."""

    def __init__(self, respostas):
        self.respostas, self.chamadas = list(respostas), 0

    def cotar(self, pedido, credencial):
        self.chamadas += 1
        return self.respostas.pop(0)


def _pendente(mensagem="Tomador em análise"):
    return RespostaCotacao(Seguradora.JUNTO, StatusResultado.EM_ANALISE, mensagem=mensagem, reconsultar=True)


def _aceita():
    return RespostaCotacao(Seguradora.JUNTO, StatusResultado.ACEITA, premio_total=Decimal("900.00"),
                           premio_mensal=Decimal("30.00"), protocolo="J-1")


@pytest.fixture
def junto(monkeypatch):
    """Troca o adapter da Junto por uma seguradora de mentira com respostas programadas."""
    falsa = _Falsa([])
    original = cotacao_service.get_adapter
    monkeypatch.setattr(cotacao_service, "get_adapter",
                        lambda s: falsa if s == Seguradora.JUNTO else original(s))
    yield falsa
    with SessionLocal() as db:  # nada fica pendente para os outros testes
        db.query(CotacaoResultado).update({CotacaoResultado.proxima_consulta_em: None})
        db.query(Notificacao).delete()
        db.commit()


def _cotar(client) -> int:
    login(client, EMAIL)
    r = client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, cpf=CNPJ, seguradoras=["TOO", "JUNTO"],
                                                csrf_token=csrf(client, "/cotacoes/nova")), follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def _resultado(db, cot_id) -> CotacaoResultado:
    return db.query(CotacaoResultado).filter_by(cotacao_id=cot_id, seguradora=Seguradora.JUNTO).one()


def _vencer(cot_id, **campos):
    """Faz a próxima consulta 'chegar a hora' (e ajusta outros campos, se pedidos)."""
    with SessionLocal() as db:
        r = _resultado(db, cot_id)
        r.proxima_consulta_em = agora() - timedelta(minutes=1)
        for k, v in campos.items():
            setattr(r, k, v)
        db.commit()


def _avisos(cot_id) -> list[str]:
    with SessionLocal() as db:
        return [n.mensagem for n in db.query(Notificacao).filter_by(cotacao_id=cot_id).order_by(Notificacao.id)]


def test_resultado_pendente_e_consultado_de_novo_ate_a_seguradora_responder(client, junto):
    junto.respostas = [_pendente(), _pendente("Ainda em análise"), _aceita()]
    cot_id = _cotar(client)
    with SessionLocal() as db:
        r = _resultado(db, cot_id)
        assert r.status == StatusResultado.EM_ANALISE and r.proxima_consulta_em and r.consultar_ate
        # só a Junto ficou pendente; a simulada (Too) não é consultada de novo
        assert db.query(CotacaoResultado).filter(CotacaoResultado.cotacao_id == cot_id,
                                                 CotacaoResultado.proxima_consulta_em.is_not(None)).count() == 1
    assert "Próxima consulta automática" in client.get(f"/cotacoes/{cot_id}").text

    # ainda não chegou a hora: nada é consultado
    with SessionLocal() as db:
        assert cotacao_service.reconsultar_pendentes(db) == 0
    assert junto.chamadas == 1

    # chegou a hora, mas a seguradora continua analisando: reagenda, sem avisar
    _vencer(cot_id)
    with SessionLocal() as db:
        assert cotacao_service.reconsultar_pendentes(db) == 1
        r = _resultado(db, cot_id)
        assert r.status == StatusResultado.EM_ANALISE and r.mensagem == "Ainda em análise" and r.consultas == 1
        assert r.proxima_consulta_em is not None
    assert _avisos(cot_id) == []

    # a seguradora respondeu: resultado atualizado, consulta encerrada e aviso no sino
    _vencer(cot_id)
    with SessionLocal() as db:
        cotacao_service.reconsultar_pendentes(db)
        r = _resultado(db, cot_id)
        assert r.status == StatusResultado.ACEITA and r.premio_total == Decimal("900.00")
        assert r.proxima_consulta_em is None and r.consultar_ate is None
        codigo = db.get(Cotacao, cot_id).codigo
    assert _avisos(cot_id) == [f"Cotação {codigo}: Junto Seguros respondeu — Aceita."]
    assert junto.chamadas == 3


def test_prazo_de_espera_esgotado_encerra_e_avisa(client, junto):
    junto.respostas = [_pendente()]
    cot_id = _cotar(client)
    _vencer(cot_id, consultar_ate=agora() - timedelta(minutes=1))
    with SessionLocal() as db:
        cotacao_service.reconsultar_pendentes(db)
        r = _resultado(db, cot_id)
        assert r.proxima_consulta_em is None and "Prazo de espera esgotado" in r.mensagem
    assert junto.chamadas == 1 and "não respondeu dentro do prazo" in _avisos(cot_id)[0]


def test_cotacao_anonimizada_deixa_de_ser_consultada(client, junto):
    junto.respostas = [_pendente()]
    cot_id = _cotar(client)
    with SessionLocal() as db:
        retencao.anonimizar_cotacao(db, db.get(Cotacao, cot_id), None, "teste")
        assert _resultado(db, cot_id).proxima_consulta_em is None
        assert cotacao_service.reconsultar_pendentes(db) == 0
    assert junto.chamadas == 1


def test_sino_mostra_e_zera_as_novidades_so_do_proprio_usuario(client, junto):
    junto.respostas = [_pendente(), _aceita()]
    cot_id = _cotar(client)
    html = client.get("/").text
    assert 'id="sino"' in html and 'id="sino-n" hidden' in html
    assert client.get("/api/notificacoes/contagem").json() == {"nao_lidas": 0}

    _vencer(cot_id)
    with SessionLocal() as db:
        cotacao_service.reconsultar_pendentes(db)
    assert client.get("/api/notificacoes/contagem").json() == {"nao_lidas": 1}
    assert 'id="sino-n">1<' in client.get("/").text

    pagina = client.get("/notificacoes").text  # abrir a lista marca como lido
    assert "Junto Seguros respondeu" in pagina and f"/cotacoes/{cot_id}" in pagina and "Nova" in pagina
    assert "Maria da Silva" not in pagina and "11222333000181" not in pagina  # aviso sem dado pessoal
    assert client.get("/api/notificacoes/contagem").json() == {"nao_lidas": 0}

    # outro usuário não vê os avisos deste
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    login(client, "fedcorp@demo.local")
    assert "Junto Seguros respondeu" not in client.get("/notificacoes").text
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    assert client.get("/api/notificacoes/contagem", follow_redirects=False).status_code == 303  # exige login
