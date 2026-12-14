"""Speed over a remote database, and the footer build tag.

Supabase is a network hop away from Streamlit Cloud, so what a click costs is mostly its number of round
trips. These tests count statements (and commits) with SQLAlchemy events and add a fixed delay to each one,
the way a remote connection would, so "Open Live Demo (1 Click)" is checked against its 0.5 s budget.
"""
from __future__ import annotations

import time
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import event, update
from streamlit.testing.v1 import AppTest

from clearview import build, db, services
from clearview.ui import state
from conftest import TODAY
from test_chaos import _rls, create_engine, needs_pg, pg  # noqa: F401  (pg is a fixture)

APP = str(Path(__file__).resolve().parents[1] / "app.py")


class RoundTrips:
    """Counts statements and commits on one engine, sleeping `delay` seconds for each, like a remote link."""

    def __init__(self, eng, delay: float = 0.0):
        self.eng, self.delay, self.statements = eng, delay, []
        event.listen(eng, "before_cursor_execute", self._stmt)
        event.listen(eng, "commit", self._commit)

    def _stmt(self, conn, cursor, statement, *args):
        self.statements.append(statement)
        time.sleep(self.delay)

    def _commit(self, conn):
        self.statements.append("COMMIT")
        time.sleep(self.delay)

    def close(self):
        event.remove(self.eng, "before_cursor_execute", self._stmt)
        event.remove(self.eng, "commit", self._commit)


@pytest.fixture
def eng(tmp_path):
    e = db.create(f"sqlite:///{tmp_path / 'speed.db'}")
    yield e
    e.dispose()


def _wait_ready(pool, e, seconds=60):
    end = time.monotonic() + seconds
    while not pool.ready(e) and time.monotonic() < end:
        time.sleep(0.05)
    assert pool.ready(e), "the background pre-warm never finished"


# ---- the pre-warmed sandbox ------------------------------------------------------------------

def test_prewarm_builds_one_sandbox_in_the_background_and_hands_it_out_once(eng):
    pool = state.Pool()
    pool.warm(eng)
    pool.warm(eng)                                   # already on its way: no second build
    _wait_ready(pool, eng)
    pool.warm(eng)                                   # one is ready: still no second build
    time.sleep(0.2)
    with eng.connect() as c:
        assert services.counts(c)["workspaces"] == 1
    first = pool.take(eng)
    assert first is not None and first[1]["owner"]["name"] == "Mariam Haddad"
    assert pool.take(eng) is None                    # never handed to two visitors


def test_a_click_while_the_sandbox_is_still_building_waits_for_it_instead_of_building_another(eng):
    pool = state.Pool()
    pool.warm(eng)
    item = pool.take(eng, wait=60)
    assert item is not None
    with eng.connect() as c:
        assert services.counts(c)["workspaces"] == 1


def test_claiming_the_prewarmed_sandbox_is_two_round_trips_and_under_half_a_second(eng, monkeypatch):
    pool = state.Pool()
    monkeypatch.setattr(state, "pool", lambda: pool)
    pool.warm(eng)
    _wait_ready(pool, eng)
    trips = RoundTrips(eng, delay=0.1)               # 100 ms per round trip
    try:
        start = time.perf_counter()
        item = state._claim(eng, wait=0)
        elapsed = time.perf_counter() - start
    finally:
        trips.close()
    assert item is not None
    assert len(trips.statements) == 2, trips.statements          # one UPDATE, one COMMIT
    assert trips.statements[0].lstrip().upper().startswith("UPDATE")
    assert elapsed < 0.5, f"claim took {elapsed:.2f}s"
    with eng.connect() as c:
        left = services.workspace(c, item[0])["expires_at"].replace(tzinfo=None) - db.now().replace(tzinfo=None)
    assert timedelta(hours=23, minutes=59) <= left <= timedelta(hours=24)


def test_a_prewarmed_sandbox_that_expired_unclaimed_is_never_handed_out(eng, monkeypatch):
    pool = state.Pool()
    monkeypatch.setattr(state, "pool", lambda: pool)
    pool.warm(eng)
    _wait_ready(pool, eng)
    wid = pool._ready[str(eng.url)][1][0]
    with eng.begin() as c:
        c.execute(update(db.workspaces).where(db.workspaces.c.id == wid).values(expires_at=db.now() - timedelta(minutes=1)))
    assert state._claim(eng, wait=0) is None
    with eng.begin() as c:
        assert services.claim_sandbox(c, wid) is False


def test_a_prewarmed_sandbox_from_yesterday_is_not_used(eng, monkeypatch):
    pool = state.Pool()
    pool.warm(eng)
    _wait_ready(pool, eng)
    monkeypatch.setattr(state, "today", lambda: TODAY + timedelta(days=400))
    assert pool.take(eng) is None


def test_a_failed_prewarm_backs_off_instead_of_retrying_on_every_page_run(eng, monkeypatch):
    pool = state.Pool()
    calls = []

    def broken(conn, day):
        calls.append(day)
        raise RuntimeError("boom")
    monkeypatch.setattr(services, "create_sandbox", broken)
    pool.warm(eng)
    pool.take(eng, wait=10)
    for _ in range(5):
        pool.warm(eng)
    time.sleep(0.2)
    assert len(calls) == 1 and not pool.ready(eng)


def test_desk_data_is_a_fixed_number_of_queries_whatever_the_number_of_uploads(conn):
    wid, _ = services.create_sandbox(conn, TODAY)
    trips = RoundTrips(conn.engine)
    try:
        data, meta = services.load_data(conn, wid)
    finally:
        trips.close()
    assert set(meta) == {"receivables", "payables", "cash_plan", "jobs"}
    assert all(data[k] is not None for k in meta)
    assert len(trips.statements) == 3, trips.statements      # workspace, upload rows, stored rows


# ---- through the real app --------------------------------------------------------------------

@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("CLEARVIEW_DB_PATH", str(tmp_path / "app.db"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    yield lambda: AppTest.from_file(APP, default_timeout=180)


def test_landing_prewarms_and_the_click_takes_that_sandbox(app):
    at = app()
    at.run()
    assert not at.exception
    eng = db.engine(db.local_url())
    _wait_ready(state.pool(), eng)
    ready_wid = state.pool()._ready[str(eng.url)][1][0]
    at.button[0].click().run()                       # "Open Live Demo (1 Click)"
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["wid"] == ready_wid
    assert "Mariam Haddad" in "\n".join(str(m.value) for m in at.markdown)
    _wait_ready(state.pool(), eng)                   # and the next visitor's is already on its way
    assert state.pool()._ready[str(eng.url)][1][0] != ready_wid


def test_footer_shows_the_build_tag(app):
    at = app()
    at.run()
    captions = [str(c.value) for c in at.caption]
    assert f"ClearView · {build.tag()}" in captions


# ---- row-level security only when it is missing ----------------------------------------------

@needs_pg
def test_restart_on_a_protected_database_issues_no_alter_and_repairs_a_gap(pg):
    eng = db.create(pg)
    eng.dispose()
    probe = create_engine(pg)
    trips = RoundTrips(probe)
    try:
        with probe.begin() as c:
            db.initialise(c)                         # what every later process start does
    finally:
        trips.close()
    assert not [s for s in trips.statements if "ALTER" in s.upper()], trips.statements
    assert not [s for s in trips.statements if "CREATE TABLE" in s.upper()]
    with probe.begin() as c:
        c.exec_driver_sql('ALTER TABLE "cv_audit_log" DISABLE ROW LEVEL SECURITY')
        assert db.protect(c) == ["cv_audit_log"]
        assert db.protect(c) == []
    probe.dispose()
    assert _rls(pg) == {t: True for t in db.metadata.tables}


@needs_pg
def test_entering_the_sandbox_never_touches_row_level_security(pg, monkeypatch):
    eng = db.create(pg)
    pool = state.Pool()
    monkeypatch.setattr(state, "pool", lambda: pool)
    pool.warm(eng)
    _wait_ready(pool, eng)
    trips = RoundTrips(eng)
    try:
        assert state._claim(eng, wait=0) is not None
    finally:
        trips.close()
    assert len(trips.statements) == 2 and not [s for s in trips.statements if "SECURITY" in s.upper()]
    eng.dispose()


# ---- build tag -------------------------------------------------------------------------------

SHA = "0123456789abcdef0123456789abcdef01234567"


def test_build_tag_from_a_loose_ref(tmp_path):
    (tmp_path / ".git/refs/heads").mkdir(parents=True)
    (tmp_path / ".git/HEAD").write_text("ref: refs/heads/main\n")
    (tmp_path / ".git/refs/heads/main").write_text(SHA + "\n")
    assert build.commit(tmp_path) == SHA


def test_build_tag_from_packed_refs(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git/HEAD").write_text("ref: refs/heads/main\n")
    (tmp_path / ".git/packed-refs").write_text(f"# pack-refs with: peeled\n{SHA} refs/heads/main\n")
    assert build.commit(tmp_path) == SHA


def test_build_tag_from_a_detached_head(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git/HEAD").write_text(SHA + "\n")
    assert build.commit(tmp_path) == SHA


def test_build_tag_without_git_or_with_junk(tmp_path):
    assert build.commit(tmp_path) is None
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git/HEAD").write_text("ref: refs/heads/gone\n")
    assert build.commit(tmp_path) is None


def test_build_tag_override_is_sanitised(monkeypatch):
    build.tag.cache_clear()
    monkeypatch.setenv("CLEARVIEW_BUILD", "v1.2 <script>")
    try:
        assert build.tag() == "build v1.2script"
    finally:
        monkeypatch.delenv("CLEARVIEW_BUILD")
        build.tag.cache_clear()
    assert build.tag().startswith("build ") and len(build.tag()) <= 46
