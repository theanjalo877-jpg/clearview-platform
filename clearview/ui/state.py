"""Session state: who is signed in, which workspace, which page. Roles are always re-read from the database.

Everything here runs on Streamlit's own Python session channel: there is no browser API, cookie or fetch.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import streamlit as st
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from .. import db, mfa, services

PAGES = ["Decision Desk", "Data & Mapping", "Operations", "Reports", "Governance", "Guide"]
DB_ERRORS = (SQLAlchemyError, db.Unavailable)
UNREACHABLE = ("ClearView cannot reach its database right now, so nothing was changed. "
               "Please try again in a minute.")
ACCOUNTS_DOWN = ("Sign-in is paused because the database cannot be reached. Please try again in a minute; "
                 "the Live Sandbox still works.")
ENDED = "Your session ended: the sandbox expired or your access changed. Start again below."
SESSION_KEYS = ("local_demo", "uid", "wid", "sandbox", "people", "upload", "scenario", "scenario_result",
                "briefing_ai", "bound_email", "_done", "mfa_pending", "mfa_setup", "mfa_codes")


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
    if db.is_remote(url) and not db.cooling_down(url):
        try:
            return _engine(url)
        except db.Unavailable:
            pass
    return _engine(db.local_url())


class Pool:
    """One pre-built, unclaimed sandbox per database, kept ready so "Enter Live Sandbox" only has to claim it.

    Building a sandbox takes about a hundred statements, which is seconds over a remote connection. That work
    happens here, in a background thread, between clicks. The thread only touches the database: no Streamlit
    call, no session state. Each ready sandbox is handed to exactly one visitor.
    """

    WAIT = 20.0      # a click while the next one is still being built waits for it rather than building a second
    BACKOFF = 60.0   # after a failed build, page runs do not start another for this long

    def __init__(self):
        self._lock = threading.Lock()
        self._ready: dict[str, tuple] = {}
        self._building: dict[str, threading.Event] = {}
        self._failed: dict[str, float] = {}

    def warm(self, eng: Engine) -> None:
        """Start building one sandbox in the background unless one is ready or on its way. Never blocks."""
        key = str(eng.url)
        with self._lock:
            if key in self._ready or key in self._building or time.monotonic() < self._failed.get(key, 0):
                return
            done = self._building[key] = threading.Event()
        threading.Thread(target=self._build, args=(eng, key, done), name="clearview-prewarm", daemon=True).start()

    def _build(self, eng: Engine, key: str, done: threading.Event) -> None:
        day = today()
        try:
            with eng.begin() as conn:
                item = services.create_sandbox(conn, day)
            with self._lock:
                self._ready[key] = (day, item)
        except Exception as exc:   # a background helper: log it, the click falls back to building directly
            logging.warning("ClearView sandbox pre-warm failed (%s)", type(exc).__name__)
            with self._lock:
                self._failed[key] = time.monotonic() + self.BACKOFF
        finally:
            with self._lock:
                self._building.pop(key, None)
            done.set()

    def take(self, eng: Engine, wait: float = 0.0):
        """The ready (wid, people) for this database and today, or None. Optionally waits for one being built."""
        key = str(eng.url)
        with self._lock:
            pending = self._building.get(key)
        if pending is not None and wait:
            pending.wait(wait)
        with self._lock:
            day, item = self._ready.pop(key, (None, None))
        return item if day == today() else None

    def ready(self, eng: Engine) -> bool:
        with self._lock:
            return str(eng.url) in self._ready


@st.cache_resource(show_spinner=False)
def pool() -> Pool:
    return Pool()


def startup() -> Engine:
    """Every run: the engine for new visitors, and a sandbox warming up for the next one (non-blocking)."""
    eng = _resolve()
    pool().warm(eng)
    return eng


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
def _normalized(backend: str, uploads: tuple, _conn) -> dict:
    # Stored uploads are never edited after they are saved, so their rows can be cached by identity
    # (id, sha256, upload time). All of a desk's uploads come back in one query. `_conn` is not part of the
    # cache key (leading underscore).
    return services.stored_normalized(_conn, [bid for bid, _, _ in uploads])


def load_data(conn, wid: int, include_pending: bool = False):
    key = backend_key(conn.engine)
    return services.load_data(conn, wid, include_pending, loader=lambda c, rows: _normalized(
        key, tuple((r.id, r.sha256, str(r.uploaded_at)) for r in rows), c))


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
    for key in ("scenario_result", "_done", "mfa_pending", "mfa_setup", "mfa_codes"):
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


OPENING = "Opening Mariam Haddad's live workspace…"


def _claim(eng: Engine, wait: float) -> tuple[int, dict] | None:
    """Take the pre-built sandbox: one UPDATE, one round trip. None if there is none or it was purged meanwhile."""
    item = pool().take(eng, wait)
    if item is None:
        return None
    wid, people = item
    with eng.begin() as conn:
        claimed = services.claim_sandbox(conn, wid)
    return item if claimed else None


@guarded
def enter_sandbox():
    if signed_in():
        return
    eng = startup()
    try:
        # A pre-built workspace can be claimed exactly once, never shared.
        item = _claim(eng, Pool.WAIT)
        if item is None:
            with eng.begin() as conn:
                item = services.create_sandbox(conn, today())
    except SQLAlchemyError:
        if eng.dialect.name != "postgresql":
            raise
        logging.warning("PostgreSQL unavailable at sandbox entry, using local demo")
        db.mark_down()
        eng = _engine(db.local_url())
        with eng.begin() as conn:
            item = services.create_sandbox(conn, today())
    wid, people = item
    pool().warm(eng)   # the next visitor's sandbox, built while this one looks around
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
    if len(email) > 254 or len(password) > 1024:
        return "Email or password is not right."
    if not email.strip() or not password:
        return "Enter your email and password."
    try:
        eng = _accounts_engine()
        with eng.begin() as conn:
            try:
                user = services.authenticate(conn, email, password)
            except services.Denied as exc:
                return str(exc)
            if user is None:
                return "Email or password is not right."
            spaces = services.workspaces_for(conn, user["id"])
            second_step = bool(spaces) and mfa.enabled(conn, user["id"])
    except DB_ERRORS as exc:
        logging.warning("ClearView sign-in failed (%s)", type(exc).__name__)
        return ACCOUNTS_DOWN
    if not spaces:
        return "This account is not a member of any workspace yet."
    if second_step:
        # Password accepted, but nothing is bound until the authenticator code is verified.
        st.session_state["mfa_pending"] = {"uid": user["id"], "email": user["email"], "wid": spaces[0]["id"],
                                           "until": time.time() + MFA_WINDOW}
        return None
    _bind(eng, user, spaces[0]["id"], sandbox=False, page="Decision Desk", people=None)
    return None


MFA_WINDOW = 300   # seconds to enter the authenticator code after a correct password


def mfa_pending() -> dict | None:
    pending = st.session_state.get("mfa_pending")
    if pending and time.time() > pending["until"]:
        st.session_state.pop("mfa_pending", None)
        st.session_state["flash_error"] = "The 2-step sign-in timed out. Enter your password again."
        return None
    return pending


def cancel_mfa() -> None:
    st.session_state.pop("mfa_pending", None)


def verify_mfa(code: str) -> str | None:
    """Second sign-in step. None when signed in, else a message for the person."""
    pending = mfa_pending()
    if not pending:
        return "Enter your email and password first."
    if not (code or "").strip() or len(code) > 32:
        return "Enter the 6-digit code from your authenticator app, or a recovery code."
    try:
        eng = _accounts_engine()
        with eng.begin() as conn:
            user = services.find_user(conn, pending["uid"])
            if user is None or user["email"] != pending["email"]:
                st.session_state.pop("mfa_pending", None)
                return "Enter your email and password again."
            try:
                ok = mfa.verify(conn, user, code)
            except mfa.MfaError as exc:
                return str(exc)
            if ok and services.role_of(conn, pending["wid"], user["id"]) is None:
                st.session_state.pop("mfa_pending", None)
                return "This account is not a member of that workspace any more."
    except DB_ERRORS as exc:
        logging.warning("ClearView 2-step sign-in failed (%s)", type(exc).__name__)
        return ACCOUNTS_DOWN
    if not ok:
        return "That code is not right, or it was already used. Try the newest code from your app."
    st.session_state.pop("mfa_pending", None)
    _bind(eng, user, pending["wid"], sandbox=False, page="Decision Desk", people=None)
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
