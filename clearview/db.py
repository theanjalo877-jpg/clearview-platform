"""Storage. SQLite file locally; PostgreSQL (e.g. Supabase) when DATABASE_URL is set.

Tables: users, workspaces, memberships, upload_batches, snapshots, scenario_runs, audit_log.
Uploaded originals are stored as-is (bytes + SHA-256) and never modified.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import (JSON, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, MetaData, String, Table,
                        Text, UniqueConstraint, create_engine, event)
from sqlalchemy.engine import Engine

metadata = MetaData()


def now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True),
    Column("email", String(254), nullable=False, unique=True),
    Column("name", String(120), nullable=False),
    Column("password_hash", String(255)),          # null for sandbox personas (no password, no login)
    Column("is_sandbox", Boolean, nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)

workspaces = Table(
    "workspaces", metadata,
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
    "memberships", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("role", String(20), nullable=False),
    UniqueConstraint("workspace_id", "user_id"),
)

upload_batches = Table(
    "upload_batches", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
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
    Column("uploaded_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("uploaded_at", DateTime(timezone=True), nullable=False, default=now),
    Column("verified_by", Integer, ForeignKey("users.id")),
    Column("verified_at", DateTime(timezone=True)),
    Column("note", Text),
)

snapshots = Table(
    "snapshots", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("kind", String(12), nullable=False),     # verified | frozen | signoff | revert
    Column("payload_json", JSON, nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("created_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)

scenario_runs = Table(
    "scenario_runs", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("scenario_json", JSON, nullable=False),
    Column("result_json", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)

audit_log = Table(
    "audit_log", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE")),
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
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]  # psycopg 3 driver
    if not url:
        path = Path(os.environ.get("CLEARVIEW_DB_PATH", Path(__file__).resolve().parent.parent / "data" / "clearview.db"))
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{path}"
    return url


@lru_cache(maxsize=4)
def engine(url: str | None = None) -> Engine:
    url = url or database_url()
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
    metadata.create_all(eng)
    return eng


def backend_name(eng: Engine) -> str:
    return {"sqlite": "SQLite (local file)", "postgresql": "PostgreSQL"}.get(eng.dialect.name, eng.dialect.name)
