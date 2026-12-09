"""database.py helpers."""
import database


def test_init_db_creates_tables_without_printing(capsys):
    database.init_db()

    assert capsys.readouterr().out == ""
    tables = set(database.Base.metadata.tables)
    assert {"fact_checks", "api_usage"} <= tables
    with database.engine.connect() as connection:
        existing = set(database.engine.dialect.get_table_names(connection))
    assert {"fact_checks", "api_usage"} <= existing
