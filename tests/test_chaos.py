"""Failure & chaos: malformed files, extreme values, outages, double submits, concurrency.

PostgreSQL tests run against a real server when CLEARVIEW_TEST_PG_URL points at a disposable database
(for example postgresql://cv@127.0.0.1:55432/clearview); otherwise they are skipped.
"""
from __future__ import annotations

import io
import os
import threading
import time
import zipfile
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine as _create_engine, inspect, text, update
from sqlalchemy.engine import make_url

from clearview import audit, backup, db, ingest, sandbox, services
from clearview.normalize import normalize
from conftest import TODAY, xlsx

PG = os.environ.get("CLEARVIEW_TEST_PG_URL")


def create_engine(url, **kw):   # the same driver the app uses (SQLAlchemy 2.1 would default to psycopg 3)
    return _create_engine(make_url(url).set(drivername="postgresql+psycopg2"), **kw)
needs_pg = pytest.mark.skipif(not PG, reason="set CLEARVIEW_TEST_PG_URL to a disposable PostgreSQL database")


# ---- malformed and hostile files ---------------------------------------------------

def _truncated_xlsx() -> bytes:
    good = xlsx({"S": [["a", "b"], [1, 2]]})
    src, out = zipfile.ZipFile(io.BytesIO(good)), io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for item in src.infolist():
            data = src.read(item.filename)
            z.writestr(item, data[: len(data) // 2] if item.filename.startswith("xl/worksheets/") else data)
    return out.getvalue()


@pytest.mark.parametrize("data,name", [
    (b'a,b\n"' + b"x" * 200_000 + b'",1\n', "big-field.csv"),          # csv.Error: field larger than limit
    ("Name,Amount\nمؤسسة,100\n".encode("cp1256"), "arabic-ansi.csv"),  # not UTF-8
    (b"\x00\x01garbage" * 100, "fake.xlsx"),                            # not a zip
    (b"PK\x03\x04" + b"\x00" * 64, "broken.xlsx"),                     # broken zip header
    (_truncated_xlsx(), "truncated.xlsx"),                             # XML cut in half
    (b"\xd0\xcf\x11\xe0junk", "old.xls"),                              # broken legacy workbook
    (b"", "empty.xlsx"),
    (b"anything", "notes.pdf"),                                        # wrong type
])
def test_malformed_files_raise_plain_ingest_errors(data, name):
    with pytest.raises(ingest.IngestError) as err:
        sheets = ingest.list_sheets(data, name)
        ingest.read_sheet(data, name, sheets[0].name)
    message = str(err.value)
    assert "Traceback" not in message and len(message) < 200


def test_empty_csv_reads_as_no_rows():
    assert ingest.read_sheet(b"", "e.csv", "CSV").rows == []


def test_zip_bomb_is_refused_before_parsing():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/worksheets/sheet1.xml", b"0" * 70_000_000)
    with pytest.raises(ingest.IngestError, match="expands"):
        ingest.list_sheets(buf.getvalue(), "bomb.xlsx")


EXTREME = ["1e400", "Infinity", "NaN", "-0", "99999999999999999999", "AED USD 5", "1.234,56", "12,5", "١٢٣", "​500",
           "(—)", "5-5", "--5", "$", "AED", "0x10", "1_000", " ", None, True, float("nan"), float("inf")]


@pytest.mark.parametrize("cell", EXTREME)
def test_extreme_amount_cells_are_excluded_never_crash(cell):
    data = xlsx({"AR": [["Ref", "Party", "Due", "Amount"], ["R1", "Cust", TODAY + timedelta(days=3), cell]]})
    m = {"fields": {"reference": "Ref", "party": "Party", "due_date": "Due", "gross_amount": "Amount"},
         "currency": {"mode": "fixed", "value": "AED"}, "date_order": "dmy", "closed_statuses": []}
    n = normalize(ingest.read_sheet(data, "x.xlsx", "AR"), "receivables", m)
    for r in n.records:   # whatever was accepted must be a finite, sane number
        amount = r.values["open_amount"]
        assert amount.is_finite() and abs(amount) < Decimal(10) ** 14 and amount > 0
    assert n.total_rows == 1


# ---- database outages ------------------------------------------------------------------

def test_unreachable_postgres_is_not_retried_on_every_run(monkeypatch, tmp_path):
    monkeypatch.setenv("CLEARVIEW_DB_PATH", str(tmp_path / "l.db"))
    url = "postgresql://cv@127.0.0.1:1/none?connect_timeout=2"
    db._down_until.pop(url, None)
    with pytest.raises(db.Unavailable):
        db.create(url)
    started = time.monotonic()
    for _ in range(20):
        with pytest.raises(db.Unavailable):
            db.create(url)            # cooled down: no network wait
    assert time.monotonic() - started < 1
    db._down_until[url] = 0           # cooldown over: tried again
    with pytest.raises(db.Unavailable):
        db.create(url)


def test_unavailable_message_never_contains_connection_details():
    url = "postgresql://secret_user:secret_pw@127.0.0.1:1/x?connect_timeout=1"
    db._down_until.pop(url, None)
    with pytest.raises(db.Unavailable) as err:
        db.create(url)
    assert "secret" not in str(err.value) and err.value.__cause__ is None


def test_backup_with_bad_key_or_unwritable_folder_reports_not_crashes(conn, tmp_path, monkeypatch):
    wid, _ = services.create_sandbox(conn, TODAY)
    monkeypatch.setenv("CLEARVIEW_BACKUP_KEY", "not-a-fernet-key")
    path, note = backup.daily_backup(conn, wid, str(tmp_path))
    assert path is None and "not a valid key" in note
    monkeypatch.setenv("CLEARVIEW_BACKUP_KEY", backup.new_key())
    blocker = tmp_path / "file"
    blocker.write_text("x")
    path, note = backup.daily_backup(conn, wid, str(blocker / "sub"))   # a file where a folder should be
    assert path is None and "could not be written" in note
    path, note = backup.daily_backup(conn, wid, str(tmp_path / "ok"))
    assert path is not None and path.exists()


# ---- double submits and stale sessions ----------------------------------------------------

def _jobs(conn, wid, who):
    data = sandbox.workbook(TODAY)
    sheet, m = sandbox.mapping("jobs")
    n = normalize(ingest.read_sheet(data, sandbox.FILENAME, sheet), "jobs", m)
    return services.save_upload(conn, wid, who, "jobs", data, sandbox.FILENAME, n)


def test_resubmitted_upload_is_stored_once(conn):
    wid, p = services.create_sandbox(conn, TODAY)
    first, again = _jobs(conn, wid, p["accountant"]), _jobs(conn, wid, p["accountant"])
    assert first == again
    assert len(services.batches(conn, wid, "pending")) == 1
    other = _jobs(conn, wid, p["operations"])   # a second person is a separate maker, kept separately
    assert other != first


def test_second_reject_is_a_clear_error_not_a_crash(conn):
    wid, p = services.create_sandbox(conn, TODAY)
    bid = _jobs(conn, wid, p["accountant"])
    services.reject_batch(conn, wid, p["owner"], bid, "no")
    with pytest.raises(ValueError, match="already rejected"):
        services.reject_batch(conn, wid, p["owner"], bid, "no")


def test_sqlite_never_reuses_ids_of_purged_sandboxes(conn):
    wid, p = services.create_sandbox(conn, TODAY)
    conn.execute(update(db.workspaces).where(db.workspaces.c.id == wid).values(expires_at=db.now() - timedelta(hours=1)))
    wid2, p2 = services.create_sandbox(conn, TODAY)
    assert services.find_workspace(conn, wid) is None and services.find_user(conn, p["owner"]["id"]) is None
    assert wid2 > wid and p2["owner"]["id"] > max(x["id"] for x in p.values())


def test_claiming_a_sandbox_restarts_its_24_hours(conn):
    wid, _ = services.create_sandbox(conn, TODAY)
    conn.execute(update(db.workspaces).where(db.workspaces.c.id == wid).values(expires_at=db.now() + timedelta(minutes=5)))
    services.claim_sandbox(conn, wid)
    left = services.workspace(conn, wid)["expires_at"].replace(tzinfo=None) - db.now().replace(tzinfo=None)
    assert timedelta(hours=23, minutes=59) <= left <= timedelta(hours=24)


def test_row_limits_on_list_queries(conn):
    wid, p = services.create_sandbox(conn, TODAY)
    for i in range(5):
        services.reject_batch(conn, wid, p["owner"], _jobs(conn, wid, p["accountant"]), f"r{i}")
    assert len(services.batches(conn, wid, limit=3)) == 3
    assert len(services.snapshot_list(conn, wid, limit=2)) == 2


def test_throttle_memory_stays_bounded():
    from clearview.security import Throttle
    t = Throttle(max_keys=100, window=0)
    for i in range(1_000):
        t.fail(f"user{i}@example.com")
    assert len(t.fails) <= 101


# ---- real PostgreSQL ------------------------------------------------------------------------

@pytest.fixture
def pg():
    schema = "cvtest_" + uuid.uuid4().hex
    eng = create_engine(PG)
    with eng.begin() as c:
        c.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    url = make_url(PG).update_query_dict({"options": f"-csearch_path={schema}"})
    db._down_until.clear()
    db.engine.cache_clear()
    try:
        yield url.render_as_string(hide_password=False)
    finally:
        db.engine.cache_clear()
        with eng.begin() as c:
            c.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        eng.dispose()


def _rls(url) -> dict:
    eng = create_engine(url)
    with eng.connect() as c:
        rows = c.execute(text("SELECT relname, relrowsecurity FROM pg_class WHERE relnamespace = current_schema()::regnamespace AND relname LIKE 'cv\\_%' AND relkind = 'r'")).all()
    eng.dispose()
    return dict(rows)


@needs_pg
def test_postgres_tables_have_row_level_security(pg):
    eng = db.create(pg)
    assert eng.dialect.name == "postgresql"
    assert _rls(pg) == {t: True for t in db.metadata.tables}
    eng.dispose()


@needs_pg
def test_renamed_legacy_tables_get_row_level_security(pg):
    eng = db.create(pg)
    with eng.begin() as c:
        wid, _ = services.create_sandbox(c, TODAY)
        for t in db.metadata.sorted_tables:
            c.exec_driver_sql(f'ALTER TABLE "{t.name}" DISABLE ROW LEVEL SECURITY')
            c.exec_driver_sql(f'ALTER TABLE "{t.name}" RENAME TO "{t.name[3:]}"')
    eng.dispose()
    eng = db.create(pg)                       # start-up migrates and protects them
    with eng.connect() as c:
        assert services.workspace(c, wid)["is_sandbox"]
    assert all(_rls(pg).values()) and len(_rls(pg)) == len(db.metadata.tables)
    eng.dispose()


@needs_pg
def test_concurrent_writers_keep_the_audit_chain_valid(pg):
    eng = db.create(pg)
    with eng.begin() as c:
        wid, p = services.create_sandbox(c, TODAY)
    errors = []

    def writer(who):
        try:
            for i in range(15):
                with eng.begin() as c:
                    audit.record(c, wid, who, "stress.write", {"i": i})
                    audit.record(c, None, who, "stress.global", {"i": i})
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)
    threads = [threading.Thread(target=writer, args=(f"w{k}@x",)) for k in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    with eng.connect() as c:
        ok, msg = audit.verify_chain(c, wid)
        assert audit.verify_chain(c, None)[0]
        for scope, action in [(wid, "stress.write"), (None, "stress.global")]:
            events = [e for e in audit.entries(c, scope) if e["action"] == action]
            assert len(events) == 90
            assert {(e["actor"], e["detail_json"]["i"]) for e in events} == {
                (f"w{k}@x", i) for k in range(6) for i in range(15)}
    assert ok, msg
    eng.dispose()


@needs_pg
def test_pool_recovers_after_connections_are_killed(pg):
    eng = db.create(pg)
    with eng.begin() as c:
        wid, _ = services.create_sandbox(c, TODAY)
        pid = c.scalar(text("SELECT pg_backend_pid()"))
    admin = create_engine(PG, isolation_level="AUTOCOMMIT")
    with admin.connect() as a:
        assert a.scalar(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
    admin.dispose()
    with eng.connect() as c:     # pool_pre_ping replaces the dead connections transparently
        assert services.workspace(c, wid)["id"] == wid
    eng.dispose()


@needs_pg
def test_postgres_ids_are_unique_across_purges(pg):
    eng = db.create(pg)
    with eng.begin() as c:
        wid, p = services.create_sandbox(c, TODAY)
        c.execute(update(db.workspaces).where(db.workspaces.c.id == wid).values(expires_at=db.now() - timedelta(hours=1)))
        wid2, _ = services.create_sandbox(c, TODAY)
        assert wid2 != wid and services.find_workspace(c, wid) is None
    eng.dispose()


@needs_pg
def test_schema_matches_metadata(pg):
    eng = db.create(pg)
    names = set(inspect(eng).get_table_names())
    assert set(db.metadata.tables) <= names
    eng.dispose()
