"""Storage. SQLite file locally; PostgreSQL (e.g. Supabase) when DATABASE_URL is set.

Tables: users, workspaces, memberships, upload_batches, snapshots, scenario_runs, audit_log.
Uploaded originals are stored as-is (bytes + SHA-256) and never modified.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import (JSON, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, MetaData, String, Table,
                        Text, UniqueConstraint, create_engine, event)
from sqlalchemy.engine import Engine, make_url
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

metadata = MetaData()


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
)

memberships = Table(
    "cv_memberships", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("cv_workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("cv_users.id", ondelete="CASCADE"), nullable=False),
    Column("role", String(20), nullable=False),
    UniqueConstraint("workspace_id", "user_id"),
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
)

scenario_runs = Table(
    "cv_scenario_runs", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("cv_workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("cv_users.id"), nullable=False),
    Column("scenario_json", JSON, nullable=False),
    Column("result_json", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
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
    metadata.create_all(conn)


@lru_cache(maxsize=4)
def engine(url: str | None = None) -> Engine:
    url = url or database_url()
    if url.startswith(("postgres:", "postgresql:", "postgresql+")):
        remote = None
        try:
            parsed = make_url(url).set(drivername="postgresql+psycopg2")
            host = parsed.query.get("host", parsed.host)
            if host and host not in ("localhost", "127.0.0.1", "::1") and not str(host).startswith("/") and "sslmode" not in parsed.query:
                parsed = parsed.update_query_dict({"sslmode": "require"})
            remote = create_engine(parsed, pool_pre_ping=True, hide_parameters=True,
                                   connect_args={} if "connect_timeout" in parsed.query else {"connect_timeout": 6})
            with remote.begin() as conn:
                initialise(conn)
            return remote
        except (SQLAlchemyError, ImportError, ValueError) as exc:
            if remote is not None:
                remote.dispose()
            logging.warning("ClearView PostgreSQL unavailable (%s), using SQLite", type(exc).__name__)
            return engine(local_url())
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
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


def backend_name(eng: Engine) -> str:
    return {"sqlite": "SQLite (local file)", "postgresql": "PostgreSQL"}.get(eng.dialect.name, eng.dialect.name)
