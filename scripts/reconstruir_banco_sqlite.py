"""Alinha um banco SQLite já existente ao modelo: recria as tabelas cujas chaves estrangeiras ou
regras CHECK não conferem (o SQLite não permite acrescentá-las a uma tabela pronta) e mantém os dados.

Uso:  python -m scripts.reconstruir_banco_sqlite

- Faz uma cópia de segurança do arquivo antes de mexer (fianca.db.bak-AAAAMMDD-HHMMSS).
- Tudo acontece numa única transação: se sobrar registro órfão, nada é alterado.
- Só é necessário em bancos SQLite criados antes de uma mudança de chaves. Banco novo
  (ou Postgres recém-criado) já nasce certo pelo `create_all`.
"""

from __future__ import annotations

import shutil
import sqlite3
import sys
from datetime import datetime

from sqlalchemy import CheckConstraint
from sqlalchemy.schema import CreateIndex, CreateTable

from app import models  # noqa: F401 — registra as tabelas
from app.database import Base, SessionLocal, engine
from app.services.conexoes import garantir_seguradoras


def _fks_do_banco(con: sqlite3.Connection, tabela: str) -> set[tuple[str, str]]:
    return {(r[3], r[2]) for r in con.execute(f'PRAGMA foreign_key_list("{tabela}")')}


def main() -> int:
    if engine.dialect.name != "sqlite":
        print("Este script é só para SQLite.")
        return 1
    caminho = engine.url.database
    copia = f"{caminho}.bak-{datetime.now():%Y%m%d-%H%M%S}"
    shutil.copy2(caminho, copia)
    print(f"Cópia de segurança: {copia}")

    Base.metadata.create_all(engine)  # cria tabelas que ainda não existem (ex.: seguradoras)
    with SessionLocal() as db:
        garantir_seguradoras(db)

    con = sqlite3.connect(caminho, isolation_level=None)
    con.execute("PRAGMA foreign_keys=OFF")  # precisa ser fora de transação
    con.execute("BEGIN IMMEDIATE")
    try:
        refeitas = []
        for tabela in Base.metadata.sorted_tables:
            modelo = {(fk.parent.name, fk.column.table.name) for fk in tabela.foreign_keys}
            sql_atual = con.execute("SELECT sql FROM sqlite_master WHERE name = ?", (tabela.name,)).fetchone()[0]
            regras = [c.name for c in tabela.constraints if isinstance(c, CheckConstraint) and c.name]
            if _fks_do_banco(con, tabela.name) == modelo and all(r in sql_atual for r in regras):
                continue
            nome, novo = tabela.name, f"novo_{tabela.name}"
            antigas = [r[1] for r in con.execute(f'PRAGMA table_info("{nome}")')]
            comuns = ", ".join(f'"{c.name}"' for c in tabela.columns if c.name in antigas)
            ddl = str(CreateTable(tabela).compile(engine)).replace(f"CREATE TABLE {nome} (", f"CREATE TABLE {novo} (", 1)
            antes = con.execute(f'SELECT count(*) FROM "{nome}"').fetchone()[0]
            con.execute(ddl)
            con.execute(f'INSERT INTO "{novo}" ({comuns}) SELECT {comuns} FROM "{nome}"')
            con.execute(f'DROP TABLE "{nome}"')  # leva junto os índices antigos
            con.execute(f'ALTER TABLE "{novo}" RENAME TO "{nome}"')
            for indice in tabela.indexes:
                con.execute(str(CreateIndex(indice).compile(engine)))
            depois = con.execute(f'SELECT count(*) FROM "{nome}"').fetchone()[0]
            if antes != depois:
                raise RuntimeError(f"{nome}: {antes} linhas antes, {depois} depois")
            refeitas.append(f"{nome} ({depois} linhas)")
        orfaos = con.execute("PRAGMA foreign_key_check").fetchall()
        if orfaos:
            raise RuntimeError(f"registros órfãos (tabela, linha, tabela referida): {[o[:3] for o in orfaos[:10]]}")
        con.execute("COMMIT")
    except Exception as exc:  # noqa: BLE001
        con.execute("ROLLBACK")
        print(f"NADA FOI ALTERADO. Motivo: {exc}")
        return 1
    finally:
        con.close()
    print("Tabelas refeitas:", ", ".join(refeitas) or "nenhuma (o banco já conferia com o modelo)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
