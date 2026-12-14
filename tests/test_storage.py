from sqlalchemy import inspect
from clearview import db, services


def test_unreachable_postgres_seeds_private_workspace(monkeypatch, tmp_path):
    monkeypatch.setenv("CLEARVIEW_DB_PATH", str(tmp_path / "local.db"))
    engine = db.engine("postgres://user@127.0.0.1:1/example")
    assert engine.dialect.name == "sqlite"
    assert set(inspect(engine).get_table_names()) == set(db.metadata.tables)
    assert all(name.startswith("cv_") for name in db.metadata.tables)
    with engine.begin() as conn:
        wid, people = services.create_sandbox(conn)
        assert len(people) == 3
        assert services.workspace(conn, wid)["is_sandbox"]
    db.engine.cache_clear()


def test_upgrade_preserves_workspace(tmp_path):
    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    engine = db.engine(url)
    with engine.begin() as conn:
        wid, _ = services.create_sandbox(conn)
        for table in db.metadata.sorted_tables:
            conn.exec_driver_sql(f'ALTER TABLE "{table.name}" RENAME TO "{table.name[3:]}"')
    db.engine.cache_clear()
    with db.engine(url).connect() as conn:
        assert services.workspace(conn, wid)["is_sandbox"]
