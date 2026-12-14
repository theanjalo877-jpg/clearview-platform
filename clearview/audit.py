"""Append-only audit log with a SHA-256 hash chain per workspace.

Tamper-evident, not tamper-proof: someone with direct database access could rewrite the whole chain.
verify_chain() detects an edited, deleted or reordered row.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy import select, text

from .db import audit_log

GENESIS = "0" * 64


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=False)


def _digest(prev: str, workspace_id, at: str, actor: str, action: str, detail: dict) -> str:
    body = canonical({"w": workspace_id, "at": at, "actor": actor, "action": action, "detail": detail})
    return hashlib.sha256((prev + body).encode()).hexdigest()


def reserve_writer(conn):
    # sqlite3 legacy mode does not begin a transaction on SELECT. Take the
    # writer slot before reading a decision or the previous audit hash.
    if conn.dialect.name == "sqlite" and not conn.connection.driver_connection.in_transaction:
        conn.exec_driver_sql("BEGIN IMMEDIATE")


def record(conn, workspace_id: int | None, actor: str, action: str, detail: dict | None = None) -> str:
    reserve_writer(conn)
    detail = json.loads(canonical(detail or {}))
    if conn.dialect.name == "postgresql":
        # Serialise writers per workspace until commit: two people saving at once must not both
        # chain onto the same previous hash (that would read as tampering in verify_chain).
        conn.execute(text("SELECT pg_advisory_xact_lock(71234002, :w)"), {"w": workspace_id or 0})
    last = conn.execute(select(audit_log.c.hash).where(audit_log.c.workspace_id == workspace_id)
                        .order_by(audit_log.c.id.desc()).limit(1)).scalar()
    prev = last or GENESIS
    at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    h = _digest(prev, workspace_id, at, actor, action, detail)
    conn.execute(audit_log.insert().values(workspace_id=workspace_id, at=at, actor=actor, action=action,
                                           detail_json=detail, prev_hash=prev, hash=h))
    return h


def entries(conn, workspace_id: int, limit: int | None = None) -> list[dict]:
    q = select(audit_log).where(audit_log.c.workspace_id == workspace_id).order_by(audit_log.c.id.desc())
    if limit:
        q = q.limit(limit)
    return [dict(r._mapping) for r in conn.execute(q)]


def verify_chain(conn, workspace_id: int) -> tuple[bool, str]:
    rows = conn.execute(select(audit_log).where(audit_log.c.workspace_id == workspace_id).order_by(audit_log.c.id)
                        .execution_options(yield_per=500))
    count = 0
    prev = GENESIS
    for count, r in enumerate(rows, 1):
        if r.prev_hash != prev or _digest(prev, r.workspace_id, r.at, r.actor, r.action, r.detail_json) != r.hash:
            return False, f"Entry #{r.id} ({r.action}, {r.at}) does not match the chain."
        prev = r.hash
    return True, f"All {count} entries verified."
