"""End-to-end flows through the real Streamlit app (streamlit.testing.v1.AppTest) on a private SQLite file.

These drive the redesigned UI the way a visitor does: landing → sandbox → every page → actions, and check
that state, numbers and messages come out right and that no traceback ever reaches the page.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError
from streamlit.testing.v1 import AppTest

from clearview import db, services

APP = str(Path(__file__).resolve().parents[1] / "app.py")
PAGES = ["Decision Desk", "Data & Mapping", "Operations", "Reports", "Governance", "Guide"]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("CLEARVIEW_DB_PATH", str(tmp_path / "app.db"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    logging.disable(logging.WARNING)
    yield lambda: AppTest.from_file(APP, default_timeout=180)
    logging.disable(logging.NOTSET)


def local():
    return db.engine(db.local_url())


def texts(at) -> str:
    parts = []
    for kind in ("markdown", "error", "warning", "info", "success", "caption", "toast"):
        parts += [str(getattr(e, "value", "")) for e in getattr(at, kind)]
    return "\n".join(parts)


def clean(at, contained: bool = False):
    """No uncaught exception, no traceback text, and (unless a test expects it) no contained page error either:
    the safety net must not hide a real failure from these tests."""
    assert not at.exception, [e.value for e in at.exception]
    body = texts(at)
    assert "Traceback" not in body
    if not contained:
        assert "Something went wrong while drawing this page" not in body


def enter(at):
    at.run()
    clean(at)
    at.button[0].click().run()   # "Open Live Demo (1 Click)"
    clean(at)
    assert at.session_state["uid"] and at.session_state["wid"]
    return at


def button(at, label):
    return next(b for b in at.button if b.label == label)


# ---- UI & regression ---------------------------------------------------------------

def test_landing_shows_db_pill_and_forms(app):
    at = app().run()
    clean(at)
    assert ":gray-badge[DB: Local Fallback]" in [m.value for m in at.markdown]
    assert at.button[0].label == "Open Live Demo (1 Click)"   # the one primary action on the landing
    assert {"Sign in", "Create workspace"} <= {b.label for b in at.button}


def test_sandbox_every_page_renders(app):
    at = enter(app())
    assert at.session_state["page"] == "Decision Desk" and at.session_state["bound_email"].endswith("@sandbox.clearview")
    for page in PAGES:
        at.session_state["page"] = page
        at.run()
        clean(at)
        assert ":gray-badge[DB: Local Fallback]" in [m.value for m in at.markdown], page
    at.session_state["page"] = "Decision Desk"
    at.run()
    body = texts(at)
    assert "What needs my attention this week?" in body and "30-day cash buffer forecast" in body


def test_signoff_double_click_records_once(app):
    at = enter(app())
    at.checkbox[0].check().run()
    button(at, "Sign off this week's desk").click().run()
    clean(at)
    button(at, "Sign off this week's desk").click().run()   # second click on the same figures
    clean(at)
    with local().connect() as c:
        n = c.execute(select(func.count()).select_from(db.snapshots).where(
            db.snapshots.c.workspace_id == at.session_state["wid"], db.snapshots.c.kind == "signoff")).scalar()
    assert n == 1
    assert "already signed off" in texts(at)


def test_scenario_flow_and_single_save(app):
    at = enter(app())
    button(at, "Run test").click().run()
    clean(at)
    saved = at.session_state["scenario_result"]
    assert saved["wid"] == at.session_state["wid"] and saved["result"].label.startswith("Assume")
    assert "Scenario (not real)" in texts(at)
    button(at, "Save this test to the audit trail").click().run()
    button(at, "Save this test to the audit trail").click().run()
    clean(at)
    with local().connect() as c:
        n = c.execute(select(func.count()).select_from(db.scenario_runs)
                      .where(db.scenario_runs.c.workspace_id == at.session_state["wid"])).scalar()
    assert n == 1


def test_scenario_never_leaks_into_another_session(app):
    at = enter(app())
    button(at, "Run test").click().run()
    assert at.session_state["scenario_result"]
    button(at, "Sign out").click().run()
    clean(at)
    assert "scenario_result" not in at.session_state and "bound_email" not in at.session_state


def test_expired_sandbox_signs_out_and_never_adopts_new_visitor(app):
    at = enter(app())
    old_wid, old_uid = at.session_state["wid"], at.session_state["uid"]
    with local().begin() as c:
        c.execute(update(db.workspaces).where(db.workspaces.c.id == old_wid).values(expires_at=db.now() - timedelta(hours=1)))
        new_wid, people = services.create_sandbox(c)   # purges the expired one
    assert (new_wid, people["owner"]["id"]) != (old_wid, old_uid)   # ids are never reused
    at.run()
    clean(at)
    assert "uid" not in at.session_state
    assert "Your session ended" in texts(at)


def test_reused_ids_cannot_take_over_another_workspace(app):
    """Even if a database did hand the same ids to someone else, the bound email stops the takeover."""
    at = enter(app())
    at.session_state["bound_email"] = "someone.else@example.com"
    at.run()
    clean(at)
    assert "uid" not in at.session_state


def test_register_and_sign_in_validation(app):
    at = app().run()
    button(at, "Create workspace").click().run()
    clean(at)
    assert "Enter your name and your business name." in texts(at)
    at.text_input[2].input("Amira")
    at.text_input[3].input("Amira Trading")
    at.text_input[4].input("amira@example.com")
    at.text_input[5].input("short")
    button(at, "Create workspace").click().run()
    clean(at)
    assert "at least 10 characters" in texts(at)
    at.text_input[5].input("a-long-enough-pass")
    button(at, "Create workspace").click().run()
    clean(at)
    assert at.session_state["page"] == "Data & Mapping"
    button(at, "Sign out").click().run()
    at.text_input[0].input("amira@example.com")
    at.text_input[1].input("wrong-password!!")
    button(at, "Sign in").click().run()
    clean(at)
    assert "Email or password is not right." in texts(at)
    at.text_input[1].input("a-long-enough-pass")
    button(at, "Sign in").click().run()
    clean(at)
    assert at.session_state["uid"] and at.session_state["page"] == "Decision Desk"
    for page in PAGES:   # an empty, brand-new workspace must work on every page
        at.session_state["page"] = page
        at.run()
        clean(at)


def test_opening_balance_is_bounded_and_saved(app):
    at = enter(app())
    box = next(n for n in at.number_input if n.label.startswith("Today's bank balance"))
    assert box.max == 999_999_999_999.0
    box.set_value(123456.0)
    next(b for b in at.button if b.label == "Save balance").click().run()
    clean(at)
    with local().connect() as c:
        assert services.workspace(c, at.session_state["wid"])["opening_balance"] == "123456.0"


# ---- failure & chaos through the UI ------------------------------------------------

def test_database_drop_mid_session_shows_plain_message(app, monkeypatch):
    at = enter(app())

    def down(*a, **k):
        raise OperationalError("SELECT 1", {}, Exception("server closed the connection unexpectedly"))
    with monkeypatch.context() as m:
        m.setattr(services, "find_user", down)
        at.run()
        clean(at)
        body = texts(at)
        assert "cannot reach its database" in body and "server closed" not in body
        assert any(b.label == "Try again" for b in at.button)
    assert at.session_state["uid"]   # the outage did not sign anyone out
    at.run()
    clean(at)
    assert "cannot reach its database" not in texts(at)   # recovers on the next run


def test_write_failure_is_friendly_and_does_not_count_as_done(app, monkeypatch):
    at = enter(app())
    at.checkbox[0].check().run()

    def down(*a, **k):
        raise OperationalError("INSERT", {}, Exception("timeout"))
    with monkeypatch.context() as m:
        m.setattr(services, "sign_off", down)
        button(at, "Sign off this week's desk").click().run()
        clean(at)
        assert "cannot reach its database" in texts(at)
    button(at, "Sign off this week's desk").click().run()   # the retry really runs
    clean(at)
    with local().connect() as c:
        assert c.execute(select(func.count()).select_from(db.snapshots).where(
            db.snapshots.c.workspace_id == at.session_state["wid"], db.snapshots.c.kind == "signoff")).scalar() == 1


def test_unexpected_page_error_is_contained(app, monkeypatch):
    at = enter(app())
    from clearview.ui import desk_page
    monkeypatch.setattr(desk_page, "kpi_card", lambda *a, **k: 1 / 0)
    at.run()
    clean(at, contained=True)
    assert "Something went wrong while drawing this page" in texts(at)
    assert "ZeroDivisionError" not in texts(at)


def test_unreachable_postgres_falls_back_and_pauses_accounts(app, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://cv@127.0.0.1:1/clearview?connect_timeout=1")
    at = app().run()
    clean(at)
    assert ":gray-badge[DB: Local Fallback]" in [m.value for m in at.markdown]
    at.text_input[0].input("someone@example.com")
    at.text_input[1].input("a-long-enough-pass")
    button(at, "Sign in").click().run()
    clean(at)
    assert "Sign-in is paused" in texts(at)        # not a misleading "wrong password"
    at.button[0].click().run()                     # the sandbox still works, locally
    clean(at)
    assert at.session_state["local_demo"] is True and at.session_state["uid"]
