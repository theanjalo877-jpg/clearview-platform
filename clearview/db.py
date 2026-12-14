"""Storage. SQLite file locally; PostgreSQL (e.g. Supabase) when DATABASE_URL is set.

Tables: users, workspaces, memberships, upload_batches, snapshots, scenario_runs, audit_log.
Uploaded originals are stored as-is (bytes + SHA-256) and never modified.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import (JSON, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, MetaData, String, Table,
                        Text, UniqueConstraint, create_engine, event)
from sqlalchemy.engine import Engine, make_url
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

metadata = MetaData()
# SQLite would otherwise reuse the ids of deleted rows, so a purged sandbox's ids could point an old session
# at a new visitor's workspace. AUTOINCREMENT keeps every id unique for the life of the database.
NO_REUSE = {"sqlite_autoincrement": True}


@event.listens_for(metadata, "after_create")
def protect_new_tables(metadata, connection, tables, **kwargs):
    # Supabase can expose public-schema tables via its Data API. Only the
    # server-side table owner should have access by default.
    if connection.dialect.name == "postgresql":
        for table in tables:
            connection.exec_driver_sql(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY')





def now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


users = Table(
    "cv_users", metadata,
    Column("id", Integer, primary_key=True),
    Column("email", String(254), nullable=False, unique=True),
    Column("name", String(120), nullable=False),
    Column("password_hash", String(255)),          # null for sandbox personas (no password, no login)
    Column("is_sandbox", Boolean, nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    **NO_REUSE,
)

# Authenticator-app (TOTP) 2-step sign-in for registered accounts. One row per user who started or finished setup.
# `secret`/`pending` are encrypted with CLEARVIEW_MFA_KEY when it is set ("f:" prefix); recovery codes are stored
# only as SHA-256 hashes; `last_step` stops a code from being used twice.
mfa = Table(
    "cv_mfa", metadata,
    Column("user_id", Integer, ForeignKey("cv_users.id"), primary_key=True, autoincrement=False),
    Column("secret", String(255)),
    Column("pending", String(255)),
    Column("enabled_at", DateTime(timezone=True)),
    Column("recovery_json", JSON, nullable=False, default=list),
    Column("last_step", Integer, nullable=False, default=0),
)

workspaces = Table(
    "cv_workspaces", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(160), nullable=False),
    Column("base_currency", String(3), nullable=False, default="AED"),
    Column("settings_json", JSON, nullable=False, default=dict),
    Column("opening_balance", String(32)),          # Decimal as text; null until a person enters it
    Column("opening_balance_on", String(10)),
    Column("active_json", JSON, nullable=False, default=dict),   # dataset -> verified batch id in use
    Column("frozen_json", JSON),                    # frozen forecast, if any
    Column("is_sandbox", Boolean, nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    Column("expires_at", DateTime(timezone=True)),
    **NO_REUSE,
)

memberships = Table(
    "cv_memberships", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("cv_workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("cv_users.id", ondelete="CASCADE"), nullable=False),
    Column("role", String(20), nullable=False),
    UniqueConstraint("workspace_id", "user_id"),
    **NO_REUSE,
)

upload_batches = Table(
    "cv_upload_batches", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("cv_workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("dataset", String(20), nullable=False),
    Column("filename", String(255), nullable=False),
    Column("sheet", String(120), nullable=False),
    Column("header_row", Integer, nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("original", LargeBinary),                # the uploaded file, unchanged
    Column("mapping_json", JSON, nullable=False),
    Column("normalized_json", JSON, nullable=False),
    Column("rows_total", Integer, nullable=False),
    Column("rows_used", Integer, nullable=False),
    Column("rows_excluded", Integer, nullable=False),
    Column("status", String(12), nullable=False, default="pending"),   # pending | verified | rejected | superseded
    Column("uploaded_by", Integer, ForeignKey("cv_users.id"), nullable=False),
    Column("uploaded_at", DateTime(timezone=True), nullable=False, default=now),
    Column("verified_by", Integer, ForeignKey("cv_users.id")),
    Column("verified_at", DateTime(timezone=True)),
    Column("note", Text),
    **NO_REUSE,
)

snapshots = Table(
    "cv_snapshots", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("cv_workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("kind", String(12), nullable=False),     # verified | frozen | signoff | revert
    Column("payload_json", JSON, nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("created_by", Integer, ForeignKey("cv_users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    **NO_REUSE,
)

scenario_runs = Table(
    "cv_scenario_runs", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("cv_workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("cv_users.id"), nullable=False),
    Column("scenario_json", JSON, nullable=False),
    Column("result_json", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    **NO_REUSE,
)

audit_log = Table(
    "cv_audit_log", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("cv_workspaces.id", ondelete="CASCADE")),
    Column("at", String(32), nullable=False),
    Column("actor", String(254), nullable=False),
    Column("action", String(60), nullable=False),
    Column("detail_json", JSON, nullable=False),
    Column("prev_hash", String(64), nullable=False),
    Column("hash", String(64), nullable=False),
    **NO_REUSE,
)


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        try:  # Streamlit secrets, when running under Streamlit
            import streamlit as st
            url = str(st.secrets.get("DATABASE_URL", "")).strip()
        except Exception:
            url = ""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url or local_url()


def local_url():
    path = Path(os.environ.get("CLEARVIEW_DB_PATH", Path(__file__).resolve().parent.parent / "data" / "clearview.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path}"


CONNECT_ERRORS = (SQLAlchemyError, ImportError, ValueError, OSError)
RETRY_AFTER = 60          # seconds between attempts to reach PostgreSQL once it has failed
_down_until: dict[str, float] = {}


class Unavailable(RuntimeError):
    """The database a session's data lives in cannot be reached right now."""


def is_remote(url: str) -> bool:
    return url.startswith(("postgres:", "postgresql:", "postgresql+"))


def protect(conn) -> list[str]:
    """Row-level security on every ClearView table. Returns the tables it had to switch on.

    Supabase exposes public-schema tables through its Data API. With RLS on and no policies, only the
    server-side owner role this app connects with can read them: renamed legacy tables are covered too.
    One catalogue query finds tables still missing it, so a restart against a protected database issues
    no ALTER at all. This runs when an engine is created (once per process, see ui.state._engine),
    never on a page run or a sandbox click.
    """
    if conn.dialect.name != "postgresql":
        return []
    names = [t.name for t in metadata.sorted_tables]
    missing = [r[0] for r in conn.execute(text(
        "SELECT c.relname FROM pg_class c WHERE c.relnamespace = current_schema()::regnamespace "
        "AND c.relkind = 'r' AND NOT c.relrowsecurity AND c.relname = ANY(:names)"), {"names": names})]
    for name in sorted(missing, key=names.index):
        conn.exec_driver_sql(f'ALTER TABLE "{name}" ENABLE ROW LEVEL SECURITY')
    return missing


def initialise(conn):
    # Only migrate a complete legacy ClearView schema, never unrelated users tables.
    if conn.dialect.name == "postgresql":
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(71234001)")
    inspector = inspect(conn)
    existing = set(inspector.get_table_names())
    legacy = {t.name[3:]: t for t in metadata.sorted_tables}
    if legacy.keys() <= existing and not existing.intersection(metadata.tables):
        if all(set(table.c.keys()) <= {c["name"] for c in inspector.get_columns(name)}
               for name, table in legacy.items()):
            for name, table in legacy.items():
                conn.exec_driver_sql(f'ALTER TABLE "{name}" RENAME TO "{table.name}"')
            existing = set(inspect(conn).get_table_names())
    if not set(metadata.tables) <= existing:   # already there: skip create_all's one-query-per-table check
        metadata.create_all(conn)
    protect(conn)


def create(url: str) -> Engine:
    """A new, initialised engine for this URL. Raises if it cannot be reached; never falls back on its own."""
    if is_remote(url):
        if cooling_down(url):
            raise Unavailable("PostgreSQL was unreachable moments ago; retrying shortly.")
        remote = None
        try:
            parsed = make_url(url).set(drivername="postgresql+psycopg2")
            host = parsed.query.get("host", parsed.host)
            if host and host not in ("localhost", "127.0.0.1", "::1") and not str(host).startswith("/") and "sslmode" not in parsed.query:
                parsed = parsed.update_query_dict({"sslmode": "require"})
            remote = create_engine(parsed, pool_pre_ping=True, pool_recycle=1800, hide_parameters=True,
                                   connect_args={} if "connect_timeout" in parsed.query else {"connect_timeout": 6})
            with remote.begin() as conn:
                initialise(conn)
            _down_until.pop(url, None)
            return remote
        except CONNECT_ERRORS as exc:
            if remote is not None:
                remote.dispose()
            mark_down(url)
            # Only the error type is logged: the message could contain the host or user name.
            logging.warning("ClearView PostgreSQL unavailable (%s)", type(exc).__name__)
            raise Unavailable("PostgreSQL is unreachable.") from None
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _pragmas(conn, _):
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()
    with eng.begin() as conn:
        initialise(conn)
    return eng


def cooling_down(url: str) -> bool:
    return time.monotonic() < _down_until.get(url, 0)


def mark_down(url: str | None = None) -> None:
    """Remember that PostgreSQL failed, so the next RETRY_AFTER seconds do not each wait for a timeout."""
    url = url or database_url()
    if is_remote(url):
        _down_until[url] = time.monotonic() + RETRY_AFTER


@lru_cache(maxsize=4)
def engine(url: str | None = None) -> Engine:
    """Engine for scripts and tests: PostgreSQL when configured and reachable, else the local SQLite file.

    The Streamlit app does not use this cache; it keeps engines in st.cache_resource (ui/state.py) so a
    PostgreSQL outage at start-up is retried instead of being remembered for the life of the process.
    """
    url = url or database_url()
    try:
        return create(url)
    except Unavailable:
        return engine(local_url())


def backend_name(eng: Engine) -> str:
    return {"sqlite": "SQLite (local file)", "postgresql": "PostgreSQL"}.get(eng.dialect.name, eng.dialect.name)
