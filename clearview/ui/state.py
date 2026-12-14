"""Session state: who is signed in, which workspace, which page. Roles are always re-read from the database.

Everything here runs on Streamlit's own Python session channel: there is no browser API, cookie or fetch.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import date, datetime
from queue import Empty, SimpleQueue
from zoneinfo import ZoneInfo

import streamlit as st
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from .. import db, services

PAGES = ["Decision Desk", "Data & Mapping", "Operations", "Reports", "Governance", "Guide"]
DB_ERRORS = (SQLAlchemyError, db.Unavailable)
UNREACHABLE = ("ClearView cannot reach its database right now, so nothing was changed. "
               "Please try again in a minute.")
ACCOUNTS_DOWN = ("Sign-in is paused because the database cannot be reached. Please try again in a minute; "
                 "the Live Sandbox still works.")
ENDED = "Your session ended: the sandbox expired or your access changed. Start again below."
SESSION_KEYS = ("local_demo", "uid", "wid", "sandbox", "people", "upload", "scenario", "scenario_result",
                "briefing_ai", "bound_email", "_done")


# ---- engines ------------------------------------------------------------------

@st.cache_resource(show_spinner=False)
def _engine(url: str) -> Engine:
    """One engine (and connection pool, pool_pre_ping on) per database for the whole process.

    A failure raises and is not cached, so an unreachable PostgreSQL is tried again later
    (at most once a minute, see db.RETRY_AFTER) instead of being remembered until a restart.
    """
    return db.create(url)


def remote_configured() -> bool:
    return db.is_remote(db.database_url())


def _resolve() -> Engine:
    """PostgreSQL when it is configured and reachable, otherwise the local SQLite file."""
    url = db.database_url()
    if db.is_remote(url):
        try:
            return _engine(url)
        except db.Unavailable:
            pass
    return _engine(db.local_url())


@st.cache_resource(show_spinner=False)
def _ready() -> SimpleQueue:
    return SimpleQueue()


@st.cache_resource(show_spinner=False)
def _seed(url: str) -> bool:
    """On a brand-new database, prepare one sandbox so the first visitor does not wait for it."""
    eng = _engine(url)
    with eng.begin() as conn:
        if not services.counts(conn)["workspaces"]:
            _ready().put((today(), str(eng.url), services.create_sandbox(conn, today())))
    return True


def startup() -> tuple[Engine, SimpleQueue]:
    eng = _resolve()
    try:
        _seed(eng.url.render_as_string(hide_password=False))
    except DB_ERRORS as exc:
        logging.warning("ClearView sandbox seed skipped (%s)", type(exc).__name__)
        if eng.dialect.name == "postgresql":
            db.mark_down()
    return eng, _ready()


def engine() -> Engine:
    """The database this session's data lives in."""
    if st.session_state.get("local_demo"):
        return _engine(db.local_url())
    eng = _resolve()
    if signed_in() and eng.dialect.name != "postgresql" and remote_configured():
        # This session's workspace is in PostgreSQL; never show it local data that merely shares its ids.
        raise db.Unavailable(UNREACHABLE)
    return eng


def badge_label() -> str:
    """Text of the top status pill. Never raises."""
    try:
        if st.session_state.get("local_demo"):
            return "Local Fallback"
        eng = _resolve()
    except Exception:
        return "Local Fallback"
    if eng.dialect.name == "postgresql":
        return "Supabase PostgreSQL" if ".supabase." in (eng.url.host or "") else "PostgreSQL"
    return "Local Fallback"


def backend_key(eng: Engine) -> str:
    return eng.url.render_as_string(hide_password=True)


@st.cache_data(ttl=3600, max_entries=256, show_spinner=False)
def _normalized(backend: str, bid: int, sha256: str, uploaded_at: str, _conn) -> dict:
    # Stored uploads are never edited after they are saved, so their rows can be cached by identity.
    # `_conn` is not part of the cache key (leading underscore).
    return services.stored_normalized(_conn, bid)


def load_data(conn, wid: int, include_pending: bool = False):
    key = backend_key(conn.engine)
    return services.load_data(conn, wid, include_pending,
                              loader=lambda c, row: _normalized(key, row.id, row.sha256, str(row.uploaded_at), c))


# ---- guarded writes -------------------------------------------------------------

def _fingerprint(parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:32]


def act(action: str, fn, fingerprint=None, repeat: str = "Already done: that was a repeat, so nothing was saved twice."):
    """Run one database write for a user action.

    * Known problems (permission, validation) show their own message; database outages show a plain one.
      No traceback reaches the page either way.
    * With a fingerprint, the same action on the same input runs once per session: a double click or a
      resubmitted form shows `repeat` and returns the first result instead of writing again.
    Returns the result of `fn`, or None if it did not run.
    """
    done = st.session_state.setdefault("_done", {})
    key = None
    if fingerprint is not None:
        key = _fingerprint([action, st.session_state.get("wid"), fingerprint])
        if key in done:
            st.info(repeat)
            return done[key][1]
    try:
        result = fn()
    except services.Denied as exc:
        st.error(str(exc))
        return None
    except ValueError as exc:
        st.error(str(exc))
        return None
    except DB_ERRORS as exc:
        logging.warning("ClearView %s failed (%s)", action, type(exc).__name__)
        st.error(UNREACHABLE)
        return None
    if key is not None:
        done[key] = (time.time(), result)
        if len(done) > 200:
            for k in sorted(done, key=lambda k: done[k][0])[:100]:
                done.pop(k, None)
    return result


def guarded(callback):
    """For on_click callbacks, which run before the page: keep failures as a message for the next run."""
    def wrapper(*args, **kwargs):
        try:
            return callback(*args, **kwargs)
        except DB_ERRORS as exc:
            logging.warning("ClearView %s failed (%s)", callback.__name__, type(exc).__name__)
            st.session_state["flash_error"] = UNREACHABLE
        except (services.Denied, ValueError, LookupError) as exc:
            st.session_state["flash_error"] = str(exc) or UNREACHABLE
    wrapper.__name__ = callback.__name__
    return wrapper


# ---- session ----------------------------------------------------------------------

def today() -> date:
    return datetime.now(ZoneInfo("Asia/Dubai")).date()


def go(page: str):
    st.session_state["page"] = page


def page() -> str:
    return st.session_state.get("page", "Decision Desk")


def signed_in() -> bool:
    return bool(st.session_state.get("uid") and st.session_state.get("wid"))


def _bind(eng: Engine, user: dict, wid: int, **extra) -> None:
    """Tie this browser session to one user row. The email (unique, random for sandboxes) is checked on every
    run, so a session can never wander into another person's workspace if ids are ever reused."""
    for key in ("scenario_result", "_done"):
        st.session_state.pop(key, None)
    st.session_state.update(uid=user["id"], wid=wid, bound_email=user["email"],
                            local_demo=eng.dialect.name != "postgresql", **extra)


def current() -> tuple[dict, dict, str]:
    """(user, workspace, role) — re-validated on every run."""
    with engine().begin() as conn:
        user = services.find_user(conn, st.session_state["uid"])
        ws = services.find_workspace(conn, st.session_state["wid"])
        role = services.role_of(conn, ws["id"], user["id"]) if user and ws else None
    if role is None or user["email"] != st.session_state.get("bound_email"):
        sign_out()
        st.session_state["flash_error"] = ENDED
        st.rerun()
    return user, ws, role


@guarded
def enter_sandbox():
    eng, ready = startup()
    wid = people = None
    # A pre-seeded workspace can be claimed exactly once, never shared.
    try:
        day, backend, (wid, people) = ready.get_nowait()
        if day != today() or backend != str(eng.url):
            raise Empty
        with eng.begin() as conn:
            services.workspace(conn, wid)
            services.claim_sandbox(conn, wid)
    except (Empty, SQLAlchemyError, LookupError):
        wid = people = None
    if wid is None:
        try:
            with eng.begin() as conn:
                wid, people = services.create_sandbox(conn, today())
        except SQLAlchemyError:
            if eng.dialect.name != "postgresql":
                raise
            logging.warning("PostgreSQL unavailable at sandbox entry, using local demo")
            db.mark_down()
            eng = _engine(db.local_url())
            with eng.begin() as conn:
                wid, people = services.create_sandbox(conn, today())
    _bind(eng, people["owner"], wid, sandbox=True, page="Decision Desk",
          people={role: p["id"] for role, p in people.items()}, flash="sandbox")


@guarded
def switch_persona(role: str):
    people = st.session_state.get("people") or {}
    if st.session_state.get("sandbox") and role in people:
        with engine().begin() as conn:
            from ..audit import record
            u = services.user(conn, people[role])
            if services.role_of(conn, st.session_state["wid"], u["id"]) is None:
                raise LookupError(ENDED)
            record(conn, st.session_state["wid"], u["email"], "sandbox.persona", {"role": role})
        st.session_state.update(uid=u["id"], bound_email=u["email"])
        st.session_state.pop("_done", None)


def _accounts_engine() -> Engine:
    eng = _resolve()
    if remote_configured() and eng.dialect.name != "postgresql":
        # Accounts live in PostgreSQL. Signing in or registering against the temporary local file would
        # say "wrong password" or create an account that disappears on restart.
        raise db.Unavailable(ACCOUNTS_DOWN)
    return eng


def sign_in(email: str, password: str) -> str | None:
    if not email.strip() or not password:
        return "Enter your email and password."
    try:
        eng = _accounts_engine()
        with eng.begin() as conn:
            try:
                user = services.authenticate(conn, email[:254], password[:1024])
            except services.Denied as exc:
                return str(exc)
            if user is None:
                return "Email or password is not right."
            spaces = services.workspaces_for(conn, user["id"])
    except DB_ERRORS as exc:
        logging.warning("ClearView sign-in failed (%s)", type(exc).__name__)
        return ACCOUNTS_DOWN
    if not spaces:
        return "This account is not a member of any workspace yet."
    _bind(eng, user, spaces[0]["id"], sandbox=False, page="Decision Desk", people=None)
    return None


def register(name: str, email: str, password: str, company: str) -> str | None:
    if not name.strip() or not company.strip():
        return "Enter your name and your business name."
    if len(password or "") > 1024:
        return "That password is too long."
    try:
        eng = _accounts_engine()
        with eng.begin() as conn:
            uid = services.create_user(conn, email, name, password)
            wid = services.create_workspace(conn, company, uid)
            user = services.user(conn, uid)
    except ValueError as exc:
        return str(exc)
    except DB_ERRORS as exc:
        logging.warning("ClearView registration failed (%s)", type(exc).__name__)
        return ACCOUNTS_DOWN
    _bind(eng, user, wid, sandbox=False, page="Data & Mapping", people=None)
    return None


def sign_out():
    for key in SESSION_KEYS:
        st.session_state.pop(key, None)
    st.session_state["page"] = "Decision Desk"
