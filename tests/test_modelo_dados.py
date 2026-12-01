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

# Tabelas que podem ficar sem nenhuma FK (de saída ou de entrada), com o motivo.
TABELAS_SOLTAS_JUSTIFICADAS: dict[str, str] = {
    "limites": "contador técnico do limitador de requisições; a chave é texto livre (IP ou e-mail digitado, "
               "que pode nem ser de usuário cadastrado), então não há tabela para a qual apontar",
}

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


# ---------- índices, restrições e número de consultas ----------

def test_toda_chave_estrangeira_tem_indice():
    """Sem índice na FK, listar os filhos de um registro vira varredura da tabela inteira."""
    sem_indice = []
    for t in Base.metadata.tables.values():
        primeiras = {i.expressions[0].name for i in t.indexes}
        primeiras |= {list(c.columns)[0].name for c in t.constraints
                      if type(c).__name__ in ("UniqueConstraint", "PrimaryKeyConstraint") and list(c.columns)}
        primeiras |= {c.name for c in t.columns if c.unique}
        sem_indice += [f"{t.name}.{fk.parent.name}" for fk in t.foreign_keys if fk.parent.name not in primeiras]
    assert not sem_indice, f"chaves estrangeiras sem índice: {sorted(sem_indice)}"


def test_indices_existem_no_banco_e_sao_usados(client):
    insp = inspect(engine)
    for nome, tabela in Base.metadata.tables.items():
        assert {i.name for i in tabela.indexes} <= {i["name"] for i in insp.get_indexes(nome)}, nome
    with SessionLocal() as db:
        for sql in ("SELECT * FROM cotacoes WHERE administradora_id = 1",
                    "SELECT * FROM cotacao_resultados WHERE cotacao_id = 1",
                    "SELECT * FROM documentos WHERE cotacao_id = 1",
                    "SELECT * FROM parcelas WHERE apolice_id = 1",
                    "SELECT * FROM comissoes_pagar WHERE parcela_id = 1",
                    "SELECT * FROM cotacoes WHERE cpf = '52998224725'"):
            plano = " ".join(str(linha[-1]) for linha in db.execute(text("EXPLAIN QUERY PLAN " + sql)))
            assert "USING INDEX" in plano.upper() and "SCAN" not in plano.upper(), f"{sql} -> {plano}"


def test_banco_recusa_resultado_duplicado_e_comissao_incoerente(client):
    from datetime import date

    from app.models import Apolice, ComissaoPagar, Cotacao, Parcela

    from .conftest import COTACAO_VALIDA, csrf, login
    login(client, "cliente@demo.local")  # garante ao menos uma cotação, mesmo rodando este arquivo sozinho
    client.post("/cotacoes/nova", data=dict(COTACAO_VALIDA, seguradoras=["TOO"], csrf_token=csrf(client, "/cotacoes/nova")))
    with SessionLocal() as db:
        resultado = db.query(CotacaoResultado).first()
        db.add(CotacaoResultado(cotacao_id=resultado.cotacao_id, seguradora=resultado.seguradora, status="ERRO"))
        with pytest.raises(IntegrityError):  # uma resposta por seguradora em cada cotação
            db.commit()
        db.rollback()

        cotacao = db.query(Cotacao).first()
        apolice = Apolice(cotacao_id=cotacao.id, seguradora=Seguradora.TOO, numero="AP-CHECK", premio_total=100,
                          parcelas_qtd=1)
        parcela = Parcela(numero=1, vencimento=date.today(), valor=100)
        apolice.itens.append(parcela)
        db.add(apolice)
        db.commit()
        try:
            for incoerente in (dict(tipo_beneficiario="CORRETOR", administradora_id=cotacao.administradora_id),
                               dict(tipo_beneficiario="ADMINISTRADORA"),
                               dict(tipo_beneficiario="OUTRO", administradora_id=cotacao.administradora_id)):
                db.add(ComissaoPagar(parcela_id=parcela.id, beneficiario_nome="x", percentual=1, valor=1, **incoerente))
                with pytest.raises(IntegrityError):
                    db.commit()
                db.rollback()
        finally:
            db.delete(db.get(Apolice, apolice.id))
            db.commit()


def test_relatorios_fazem_poucas_consultas_qualquer_que_seja_o_volume(client):
    from datetime import date

    from sqlalchemy import event

    from app.models import GerenteComercial
    from app.services import comissoes

    def contar(funcao) -> int:
        consultas = []
        ouvir = lambda *a: consultas.append(a[2])  # noqa: E731
        event.listen(engine, "before_cursor_execute", ouvir)
        try:
            funcao()
        finally:
            event.remove(engine, "before_cursor_execute", ouvir)
        return len([c for c in consultas if c.lstrip().upper().startswith("SELECT")])

    with SessionLocal() as db:
        criados = [GerenteComercial(nome=f"Gerente de carga {i}") for i in range(12)]
        db.add_all(criados)
        db.commit()
        try:
            assert contar(lambda: comissoes.resultado_gerentes(db, date(2020, 1, 1), date(2099, 1, 1))) <= 4
        finally:
            for g in criados:
                db.delete(g)
            db.commit()
