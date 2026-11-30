"""Integridade do modelo de dados: toda tabela tem PK e está ligada a outra por FK.

Se este teste falhar ao criar uma tabela ou coluna nova, ligue-a por chave estrangeira ou
acrescente a exceção abaixo COM a justificativa, e repita a justificativa em
docs/DOCUMENTACAO_TECNICA.md (seção "Modelo de dados") e docs/MANUAL_DO_SISTEMA.md.
"""

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.database import Base, SessionLocal, engine
from app.enums import Seguradora
from app.models import CotacaoResultado, SeguradoraRegistro

# Tabelas que podem ficar sem nenhuma FK (de saída ou de entrada). Hoje: nenhuma.
TABELAS_SOLTAS_JUSTIFICADAS: dict[str, str] = {}

# Colunas terminadas em "_id" que NÃO são chave estrangeira, com o motivo.
COLUNAS_ID_SEM_FK: dict[str, str] = {
    "auditoria.entidade_id": "aponta para tabelas diferentes conforme a coluna `entidade` (referência polimórfica)",
    "credenciais_seguradora.client_id": "não é referência: é o identificador de cliente (login) na API da seguradora",
}


def test_toda_tabela_tem_pk_e_esta_ligada_por_fk():
    tabelas = Base.metadata.tables
    referenciadas = {fk.column.table.name for t in tabelas.values() for fk in t.foreign_keys}
    sem_pk = [t.name for t in tabelas.values() if not t.primary_key.columns]
    soltas = [t.name for t in tabelas.values()
              if not t.foreign_keys and t.name not in referenciadas and t.name not in TABELAS_SOLTAS_JUSTIFICADAS]
    assert not sem_pk, f"tabelas sem chave primária: {sem_pk}"
    assert not soltas, f"tabelas sem nenhuma chave estrangeira (soltas): {soltas}"


def test_colunas_de_referencia_tem_fk_ou_justificativa():
    sem_fk = {f"{t.name}.{c.name}" for t in Base.metadata.tables.values() for c in t.columns
              if c.name.endswith("_id") and not c.foreign_keys and not c.primary_key}
    assert sem_fk == set(COLUNAS_ID_SEM_FK), f"revisar: {sem_fk ^ set(COLUNAS_ID_SEM_FK)}"
    # toda coluna que guarda uma seguradora aponta para a tabela de seguradoras
    for t in Base.metadata.tables.values():
        if "seguradora" in t.columns:
            assert {fk.column.table.name for fk in t.columns["seguradora"].foreign_keys} == {"seguradoras"}, t.name


def test_banco_criado_confere_com_o_modelo_e_faz_valer_as_fks(client):
    insp = inspect(engine)
    for nome, tabela in Base.metadata.tables.items():
        assert insp.get_pk_constraint(nome)["constrained_columns"], nome
        no_banco = {(fk["constrained_columns"][0], fk["referred_table"]) for fk in insp.get_foreign_keys(nome)}
        no_modelo = {(fk.parent.name, fk.column.table.name) for fk in tabela.foreign_keys}
        assert no_banco == no_modelo, nome
    with SessionLocal() as db:
        assert {s.codigo for s in db.query(SeguradoraRegistro)} == {s.value for s in Seguradora}
        assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert db.execute(text("PRAGMA foreign_key_check")).fetchall() == []  # nenhum registro órfão
        # registro apontando para uma cotação inexistente é recusado pelo banco
        db.add(CotacaoResultado(cotacao_id=999_999, seguradora=Seguradora.TOO, status="ERRO"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
