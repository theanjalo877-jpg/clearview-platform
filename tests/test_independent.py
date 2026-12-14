"""Regression tests using real storage, including concurrent independent transactions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import socket
import threading

import pytest
from sqlalchemy import select, update

from clearview import audit, db, desk, ingest, sandbox, services, values
from clearview.normalize import normalize
from clearview.ui import state
from conftest import TODAY
from test_app_flows import app, clean, enter, local
from test_chaos import needs_pg, pg
from test_reports import sandbox_desk
from test_speed import _wait_ready


@pytest.fixture(params=["sqlite", pytest.param("postgresql", marks=needs_pg)])
def storage(request, tmp_path):
    url = request.getfixturevalue("pg") if request.param == "postgresql" else f"sqlite:///{tmp_path}/audit.db"
    eng = db.create(url)
    try:
        yield eng
    finally:
        eng.dispose()


def race(fn):
    barrier = threading.Barrier(4, timeout=15)

    def run(i):
        barrier.wait()
        return fn(i)

    with ThreadPoolExecutor(max_workers=4) as workers:
        return list(workers.map(run, range(4)))


def test_parallel_visitors(storage, monkeypatch):
    pool = state.Pool()
    monkeypatch.setattr(state, "pool", lambda: pool)
    pool.warm(storage)
    _wait_ready(pool, storage)

    def visit(i):
        claimed = state._claim(storage, 0)
        if claimed:
            return True, claimed
        with storage.begin() as c:
            return False, services.create_sandbox(c, TODAY)

    visitors = race(visit)
    assert sum(warm for warm, _ in visitors) == 1
    assert len({wid for _, (wid, _) in visitors}) == 4
    assert len({u["id"] for _, (_, people) in visitors for u in people.values()}) == 12
    with storage.connect() as c:
        for _, (wid, people) in visitors:
            assert len(services.batches(c, wid, "verified")) == 4
            assert audit.verify_chain(c, wid)[0]
            for _, (other, _) in visitors:
                if other != wid:
                    assert services.role_of(c, other, people["owner"]["id"]) is None


def test_competing_submissions(storage):
    with storage.begin() as c:
        wid, people = services.create_sandbox(c, TODAY)
        before = len(audit.entries(c, wid))
    data = sandbox.workbook(TODAY)
    sheet, mapping = sandbox.mapping("jobs")
    n = normalize(ingest.read_sheet(data, sandbox.FILENAME, sheet), "jobs", mapping)

    def submit(i):
        with storage.begin() as c:
            return services.save_upload(c, wid, people["accountant"], "jobs", data, sandbox.FILENAME, n)

    bids = race(submit)
    assert len(set(bids)) == 1

    def decide(i):
        with storage.begin() as c:
            try:
                if i % 2:
                    services.verify_batch(c, wid, people["owner"], bids[0])
                    return "verified"
                services.reject_batch(c, wid, people["owner"], bids[0], "duplicate")
                return "rejected"
            except ValueError as exc:
                assert "already" in str(exc)
                return None

    results = list(filter(None, race(decide)))
    assert len(results) == 1
    with storage.connect() as c:
        assert services.batch(c, wid, bids[0])["status"] == results[0]
        expected = ["upload.mapped", "upload." + results[0]]
        if results[0] == "verified":
            expected.append("snapshot.verified")
        assert [e["action"] for e in reversed(audit.entries(c, wid))][before:] == expected
        assert audit.verify_chain(c, wid)[0]


def test_expiry_without_cleanup(app):
    at = enter(app())
    _wait_ready(state.pool(), local())
    wid = at.session_state["wid"]
    with local().begin() as c:
        c.execute(update(db.workspaces).where(db.workspaces.c.id == wid).values(
            expires_at=db.now() - timedelta(minutes=1)))
    at.run()
    clean(at)
    assert "uid" not in at.session_state
    with local().connect() as c:
        assert services.find_workspace(c, wid)


def test_revert_beyond_list_limit(conn):
    wid, people = services.create_sandbox(conn, TODAY)
    rows = conn.execute(select(db.upload_batches).where(db.upload_batches.c.workspace_id == wid)
                        .order_by(db.upload_batches.c.id)).mappings().all()
    def pending(row):
        return {**{k: v for k, v in row.items() if k != "id"}, "status": "pending",
                "verified_at": None, "verified_by": None}

    first = conn.execute(db.upload_batches.insert().values(**pending(rows[0]))).inserted_primary_key[0]
    # Historical rows are metadata-only here. The latest row holds the full workbook.
    history = dict(pending(rows[1]), original=b"", normalized_json={})
    conn.execute(db.upload_batches.insert(), [history] * 199 + [pending(rows[1])])
    assert services.pending_count(conn, wid) == 201
    _, meta = services.load_data(conn, wid, include_pending=True)
    assert meta[rows[0]["dataset"]]["id"] == first
    services.revert_to_last_verified(conn, wid, people["owner"])
    assert not services.batches(conn, wid, "pending")
    assert len(services.batches(conn, wid, "rejected", limit=None)) == 201


@pytest.mark.parametrize("raw", ["(-50)", "$€100", "1_000", "1,2,345", "1e9999999", Decimal("1e20")])
def test_ambiguous_or_oversized_amount(raw):
    amount, _, error = values.parse_amount(raw)
    assert amount is None and error


def test_stalled_database_handshake():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        url = f"postgresql://test@127.0.0.1:{sock.getsockname()[1]}/test?connect_timeout=2"
        with pytest.raises(db.Unavailable, match="unreachable"):
            db.create(url)
        with pytest.raises(db.Unavailable, match="retrying shortly"):
            db.create(url)


def test_live_throttle_bucket_limit():
    from clearview.security import Throttle
    throttle = Throttle(max_keys=20, window=900)
    for i in range(500):
        throttle.fail(str(i))
        assert not throttle.blocked("unused")
    assert len(throttle.fails) == 20
    for _ in range(10):
        throttle.fail("499")
    assert throttle.blocked("499") and len(throttle.fails["499"]) == throttle.limit


def test_changed_counterparty_with_same_totals():
    first, data = sandbox_desk()
    data["receivables"].records[0].values["party"] = "Changed customer"
    second = desk.build(data, {"min_cash_buffer": sandbox.MIN_BUFFER}, Decimal(sandbox.OPENING_BALANCE), TODAY)
    assert [k.value for k in first.kpis.values()] == [k.value for k in second.kpis.values()]
    assert first.digest() != second.digest()


def test_parallel_signoff_and_stale_review(storage):
    with storage.begin() as c:
        wid, people = services.create_sandbox(c, TODAY)
        ws = services.workspace(c, wid)
    owner = people["owner"]

    def sign(i):
        with storage.begin() as c:
            return services.sign_off(c, wid, owner, "same", {}, reviewed=ws)

    assert len(set(race(sign))) == 1
    with storage.begin() as c:
        services.update_settings(c, wid, owner, {"week_days": 4})
        with pytest.raises(ValueError, match="workspace changed"):
            services.sign_off(c, wid, owner, "same", {}, reviewed=ws)
        assert len([e for e in audit.entries(c, wid) if e["action"] == "snapshot.signoff"]) == 1


def test_review_checkbox_resets_when_another_session_changes_figures(app):
    at = enter(app())
    at.checkbox[0].check().run()
    assert at.checkbox[0].value
    with local().begin() as c:
        services.set_opening_balance(c, at.session_state["wid"], services.user(c, at.session_state["uid"]),
                                     123456, state.today())
    at.run()
    clean(at)
    assert not at.checkbox[0].value


def test_invalid_loan_scenarios():
    from clearview.cashdesk import Scenario, run_scenario
    fc = sandbox_desk()[0].forecast
    for amount, rate, months, date in [
        ("NaN", 9, 6, TODAY), ("1e999", 9, 6, TODAY), ("10000", float("inf"), 6, TODAY),
        ("10000", 9, 10**8, TODAY), ("10000", 9, 6, fc.end.day + timedelta(days=1)),
    ]:
        with pytest.raises(ValueError):
            run_scenario(fc, Scenario("short_term_loan", "loan", amount=Decimal(amount),
                                      rate=rate, months=months, on=date))


def test_optional_service_timeout(monkeypatch):
    import sys
    from types import SimpleNamespace
    from clearview import briefing
    seen = {}

    def offline(**kwargs):
        seen.update(kwargs)
        raise TimeoutError("private details")

    monkeypatch.setenv("CLEARVIEW_AI", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "offline-test")
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=offline))
    dk = sandbox_desk()[0]
    text, note = briefing.ai_briefing(dk)
    assert text is None and "TimeoutError" in note and "private details" not in note
    assert seen == {"timeout": 8, "max_retries": 0}
    assert "AED 18,000" in briefing.template(dk)
    assert not briefing.guard("AED −500", {"cash": "500"})[0]
    assert not briefing.guard("30 days", {"horizon_days": 14})[0]


@needs_pg
def test_cooldown_even_with_warm_engine(pg, monkeypatch, tmp_path):
    url = pg
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("CLEARVIEW_DB_PATH", str(tmp_path / "fallback.db"))
    remote = state._resolve()
    assert remote.dialect.name == "postgresql"
    db.mark_down(url)
    try:
        assert state._resolve().dialect.name == "sqlite"
    finally:
        db._down_until.pop(url)
        remote.dispose()


def test_accounts_and_invalid_settings(conn):
    with pytest.raises(ValueError):
        services.create_user(conn, "empty@example.com", "Empty", "")
    uid = services.create_user(conn, "real@example.com", "Real", "a long test passphrase")
    owner = services.user(conn, uid)
    wid = services.create_workspace(conn, "Real", uid)
    _, people = services.create_sandbox(conn, TODAY)
    with pytest.raises(ValueError):
        services.add_member(conn, wid, owner, people["owner"]["email"], "owner")
    with pytest.raises(ValueError):
        services.add_member(conn, wid, owner, owner["email"], "operations")
    for amount in ["NaN", "Infinity", "1e9999999"]:
        with pytest.raises(ValueError):
            services.update_settings(conn, wid, owner, {"min_cash_buffer": amount})
        with pytest.raises(ValueError):
            services.set_opening_balance(conn, wid, owner, amount, TODAY)


@needs_pg
def test_postgres_session_signoff(app, pg, monkeypatch):
    from test_app_flows import button, texts
    monkeypatch.setenv("DATABASE_URL", pg)
    at = enter(app())
    assert not at.session_state["local_demo"]
    assert "DB: PostgreSQL" in texts(at)
    at.checkbox[0].check().run()
    button(at, "Sign off this week's desk").click().run()
    clean(at)
    wid = at.session_state["wid"]
    at.run()
    assert wid == at.session_state["wid"]
    eng = state._resolve()
    _wait_ready(state.pool(), eng)
    with eng.connect() as c:
        assert services.last_signoff(c, wid)["created_by"] == at.session_state["uid"]
        assert audit.verify_chain(c, wid)[0]
    eng.dispose()


def test_atomic_rollback_on_audit_failure(storage, monkeypatch):
    with storage.begin() as c:
        wid, people = services.create_sandbox(c, TODAY)
        original = services.workspace(c, wid)["opening_balance"]

    def fail(*args):
        raise RuntimeError("injected audit failure")

    monkeypatch.setattr(audit, "record", fail)
    with pytest.raises(RuntimeError, match="injected audit failure"):
        with storage.begin() as c:
            services.set_opening_balance(c, wid, people["owner"], 23456, TODAY)
    with storage.connect() as c:
        assert services.workspace(c, wid)["opening_balance"] == original
        assert audit.verify_chain(c, wid)[0]
