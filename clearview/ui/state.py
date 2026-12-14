"""Session state: who is signed in, which workspace, which page. Roles are always re-read from the database."""
from __future__ import annotations

from queue import Empty, SimpleQueue
from sqlalchemy.exc import SQLAlchemyError
import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

import streamlit as st

from .. import db, services

PAGES = ["Decision Desk", "Data & Mapping", "Operations", "Reports", "Governance", "Guide"]


@st.cache_resource(show_spinner=False)
def startup():
    eng = db.engine()
    ready = SimpleQueue()
    try:
        with eng.begin() as conn:
            if not services.counts(conn)["workspaces"]:
                ready.put((today(), services.create_sandbox(conn, today())))
    except SQLAlchemyError:
        if eng.dialect.name != "postgresql":
            raise
        logging.warning("PostgreSQL sandbox seed failed, using SQLite")
        eng = db.engine(db.local_url())
        with eng.begin() as conn:
            ready.put((today(), services.create_sandbox(conn, today())))
    return eng, ready


def engine():
    if st.session_state.get("local_demo"):
        return db.engine(db.local_url())
    return startup()[0]


def today() -> date:
    return datetime.now(ZoneInfo("Asia/Dubai")).date()


def go(page: str):
    st.session_state["page"] = page


def page() -> str:
    return st.session_state.get("page", "Decision Desk")


def signed_in() -> bool:
    return bool(st.session_state.get("uid") and st.session_state.get("wid"))


def current() -> tuple[dict, dict, str]:
    """(user, workspace, role) — re-validated on every run."""
    with engine().begin() as conn:
        user = services.user(conn, st.session_state["uid"])
        ws = services.workspace(conn, st.session_state["wid"])
        role = services.role_of(conn, ws["id"], user["id"])
    if role is None:
        sign_out()
        st.rerun()
    return user, ws, role


def enter_sandbox():
    eng, ready = startup()
    # A pre-seeded workspace can be claimed exactly once, never shared.
    try:
        day, (wid, people) = ready.get_nowait()
        if day != today():
            raise Empty
        with eng.connect() as conn:
            services.workspace(conn, wid)
    except (Empty, SQLAlchemyError, LookupError):
        try:
            with eng.begin() as conn:
                wid, people = services.create_sandbox(conn, today())
        except SQLAlchemyError:
            if eng.dialect.name != "postgresql":
                raise
            logging.warning("PostgreSQL unavailable at sandbox entry, using local demo")
            st.session_state["local_demo"] = True
            with engine().begin() as conn:
                wid, people = services.create_sandbox(conn, today())
    st.session_state.update(uid=people["owner"]["id"], wid=wid, sandbox=True, page="Decision Desk",
                            people={role: p["id"] for role, p in people.items()}, flash="sandbox")


def switch_persona(role: str):
    people = st.session_state.get("people") or {}
    if st.session_state.get("sandbox") and role in people:
        st.session_state["uid"] = people[role]
        with engine().begin() as conn:
            from ..audit import record
            u = services.user(conn, people[role])
            record(conn, st.session_state["wid"], u["email"], "sandbox.persona", {"role": role})


def sign_in(email: str, password: str) -> str | None:
    with engine().begin() as conn:
        try:
            user = services.authenticate(conn, email, password)
        except services.Denied as exc:
            return str(exc)
        if user is None:
            return "Email or password is not right."
        spaces = services.workspaces_for(conn, user["id"])
    if not spaces:
        return "This account is not a member of any workspace yet."
    st.session_state.update(uid=user["id"], wid=spaces[0]["id"], sandbox=False, page="Decision Desk", people=None)
    return None


def register(name: str, email: str, password: str, company: str) -> str | None:
    try:
        with engine().begin() as conn:
            uid = services.create_user(conn, email, name, password)
            wid = services.create_workspace(conn, company, uid)
    except ValueError as exc:
        return str(exc)
    st.session_state.update(uid=uid, wid=wid, sandbox=False, page="Data & Mapping", people=None)
    return None


def sign_out():
    for key in ("local_demo", "uid", "wid", "sandbox", "people", "upload", "scenario", "briefing_ai"):
        st.session_state.pop(key, None)
    st.session_state["page"] = "Decision Desk"
