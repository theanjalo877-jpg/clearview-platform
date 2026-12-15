"""Workspace rules: who may do what, maker-checker sign-off, snapshots, revert and freeze.

Every state change writes an audit entry in the same transaction.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import delete, func, select, update

from . import audit
from .audit import canonical
from .db import memberships, now, scenario_runs, snapshots, upload_batches, users, workspaces
from .kpi import CYCLES, DEFAULT_SETTINGS, settings_with_defaults
from .normalize import Normalized
from .security import THROTTLE, hash_password, verify_password

ROLES = {
    "owner": "Owner / CFO",
    "accountant": "Accountant / Maker",
    "operations": "Operations Lead",
}
PERMISSIONS = {
    "owner": {"view", "upload", "verify", "settings", "members", "freeze", "revert", "signoff", "scenario", "export", "opening"},
    "accountant": {"view", "upload", "scenario", "export", "opening"},
    "operations": {"view", "upload_jobs", "scenario", "export"},
}
SANDBOX_HOURS = 24


class Denied(PermissionError):
    pass


def can(role: str | None, permission: str) -> bool:
    return bool(role) and permission in PERMISSIONS.get(role, set())


def require(role: str | None, permission: str) -> None:
    if not can(role, permission):
        raise Denied(f"{ROLES.get(role, 'This role')} cannot do this ({permission}).")


# ---- users & workspaces --------------------------------------------------------

def create_user(conn, email: str, name: str, password: str | None, sandbox: bool = False) -> int:
    email = email.strip().lower()
    if "@" not in email or len(email) > 254:
        raise ValueError("Enter a valid email address.")
    if conn.execute(select(users.c.id).where(users.c.email == email)).first():
        raise ValueError("An account with that email already exists.")
    if not sandbox and (not password or len(password) > 1024):
        raise ValueError("Use a password of 10 to 1024 characters.")
    pw = hash_password(password) if password else None
    uid = conn.execute(users.insert().values(email=email, name=name.strip()[:120] or email, password_hash=pw,
                                             is_sandbox=sandbox, created_at=now())).inserted_primary_key[0]
    audit.record(conn, None, email, "user.created", {"sandbox": sandbox})
    return uid


def authenticate(conn, email: str, password: str) -> dict | None:
    key = email.strip().lower()
    if THROTTLE.blocked(key):
        raise Denied("Too many attempts. Wait 15 minutes and try again.")
    row = conn.execute(select(users).where(users.c.email == key, users.c.is_sandbox.is_(False))).first()
    ok = verify_password(password, row.password_hash if row is not None else None)
    if row is None or not ok:
        THROTTLE.fail(key)
        audit.record(conn, None, key, "signin.failed", {})
        return None
    THROTTLE.clear(key)
    audit.record(conn, None, key, "signin.ok", {})
    return dict(row._mapping)


def user(conn, user_id: int) -> dict:
    return dict(conn.execute(select(users).where(users.c.id == user_id)).one()._mapping)


def find_user(conn, user_id) -> dict | None:
    row = conn.execute(select(users).where(users.c.id == user_id)).first()
    return dict(row._mapping) if row is not None else None


def create_workspace(conn, name: str, owner_id: int, sandbox: bool = False, settings: dict | None = None) -> int:
    values = dict(name=name.strip()[:160] or "My business", settings_json=settings_with_defaults(settings),
                  active_json={}, is_sandbox=sandbox, created_at=now(), base_currency="AED")
    if sandbox:
        values["expires_at"] = now() + timedelta(hours=SANDBOX_HOURS)
    wid = conn.execute(workspaces.insert().values(**values)).inserted_primary_key[0]
    conn.execute(memberships.insert().values(workspace_id=wid, user_id=owner_id, role="owner"))
    audit.record(conn, wid, user(conn, owner_id)["email"], "workspace.created", {"name": values["name"], "sandbox": sandbox})
    return wid


def workspace(conn, wid: int) -> dict:
    return dict(conn.execute(select(workspaces).where(workspaces.c.id == wid)).one()._mapping)


def find_workspace(conn, wid) -> dict | None:
    row = conn.execute(select(workspaces).where(workspaces.c.id == wid)).first()
    return dict(row._mapping) if row is not None else None


def role_of(conn, wid: int, uid: int, *, writing=False) -> str | None:
    # Serialise the entire read/decide/write transaction, before the audit append.
    if writing:
        audit.reserve_writer(conn)
    query = select(memberships.c.role).join(workspaces).where(
        memberships.c.workspace_id == wid, memberships.c.user_id == uid,
        workspaces.c.is_sandbox.is_(False) | (workspaces.c.expires_at > now()))
    if writing:
        query = query.with_for_update(of=workspaces)
    return conn.scalar(query)


def members(conn, wid: int) -> list[dict]:
    q = (select(users.c.id, users.c.email, users.c.name, memberships.c.role)
         .join(memberships, memberships.c.user_id == users.c.id).where(memberships.c.workspace_id == wid)
         .order_by(memberships.c.id))
    return [dict(r._mapping) for r in conn.execute(q)]


def workspaces_for(conn, uid: int) -> list[dict]:
    q = (select(workspaces.c.id, workspaces.c.name, memberships.c.role)
         .join(memberships, memberships.c.workspace_id == workspaces.c.id).where(memberships.c.user_id == uid))
    return [dict(r._mapping) for r in conn.execute(q)]


def add_member(conn, wid: int, actor: dict, email: str, role: str) -> None:
    require(role_of(conn, wid, actor["id"], writing=True), "members")
    if role not in ROLES:
        raise ValueError("Unknown role.")
    target = conn.execute(select(users).where(users.c.email == email.strip().lower())).first()
    if target is None:
        raise ValueError("That person needs to create an account first.")
    if target.is_sandbox or workspace(conn, wid)["is_sandbox"]:
        raise ValueError("Sandbox memberships are fixed.")
    if target.id == actor["id"] and role != "owner":
        raise ValueError("Another owner must change your role.")
    if role_of(conn, wid, target.id):
        conn.execute(update(memberships).where(memberships.c.workspace_id == wid, memberships.c.user_id == target.id)
                     .values(role=role))
    else:
        conn.execute(memberships.insert().values(workspace_id=wid, user_id=target.id, role=role))
    audit.record(conn, wid, actor["email"], "member.set", {"email": target.email, "role": role})


# ---- settings & opening balance ----------------------------------------------

def update_settings(conn, wid: int, actor: dict, changes: dict) -> dict:
    require(role_of(conn, wid, actor["id"], writing=True), "settings")
    ws = workspace(conn, wid)
    merged = settings_with_defaults(ws["settings_json"])
    clean = {}
    for k, v in changes.items():
        if k not in DEFAULT_SETTINGS:
            continue
        if k in ("margin_floor_pct", "discount_ceiling_pct"):
            v = float(v)
            if not 0 <= v <= 100:
                raise ValueError("Percentages must be between 0 and 100.")
        if k == "min_cash_buffer" and v is not None:
            v = float(v)
            if not 0 <= v < 10**14:
                raise ValueError("Use a non-negative buffer below 100 trillion.")
        if k in ("week_days", "horizon_days"):
            v = int(v)
            if not (1 <= v <= (14 if k == "week_days" else 90)):
                raise ValueError("Out of range.")
        if k == "collection_cycle":
            if v not in CYCLES:
                raise ValueError("Choose one of the listed collection cycles.")
            if CYCLES[v]["days"] and "horizon_days" not in changes:
                # A 60–90 day cycle must never have its payouts cut off at day 30.
                clean_h = CYCLES[v]["days"]
                if merged.get("horizon_days") != clean_h:
                    clean["horizon_days"] = clean_h
        if k == "maker_checker":
            v = bool(v)
        if merged.get(k) != v:
            clean[k] = v
    if clean:
        before = {k: merged.get(k) for k in clean}
        merged.update(clean)
        conn.execute(update(workspaces).where(workspaces.c.id == wid).values(settings_json=merged))
        audit.record(conn, wid, actor["email"], "settings.changed", {"before": before, "after": clean})
    return merged


def set_opening_balance(conn, wid: int, actor: dict, amount, on: date) -> None:
    require(role_of(conn, wid, actor["id"], writing=True), "opening")
    try:
        value = Decimal(str(amount))
    except InvalidOperation:
        raise ValueError("Enter the bank balance as a number.")
    if not value.is_finite() or value.copy_abs() >= 10**12:
        raise ValueError("Enter the bank balance as a number.")
    conn.execute(update(workspaces).where(workspaces.c.id == wid)
                 .values(opening_balance=str(value), opening_balance_on=on.isoformat()))
    audit.record(conn, wid, actor["email"], "opening_balance.set", {"amount": str(value), "on": on.isoformat()})


# ---- uploads, maker-checker --------------------------------------------------

def save_upload(conn, wid: int, actor: dict, dataset: str, data: bytes, filename: str, n: Normalized,
                note: str = "") -> int:
    role = role_of(conn, wid, actor["id"], writing=True)
    if not (can(role, "upload") or (dataset == "jobs" and can(role, "upload_jobs"))):
        raise Denied(f"{ROLES.get(role, 'This role')} cannot upload {dataset.replace('_', ' ')} data.")
    digest = hashlib.sha256(data).hexdigest()
    # A double click or a resubmitted form must not create a second identical pending upload.
    same = conn.execute(select(upload_batches.c.id, upload_batches.c.mapping_json).where(
        upload_batches.c.workspace_id == wid, upload_batches.c.dataset == dataset, upload_batches.c.sha256 == digest,
        upload_batches.c.sheet == n.sheet[:120], upload_batches.c.header_row == n.header_row,
        upload_batches.c.uploaded_by == actor["id"], upload_batches.c.status == "pending")).all()
    for row in same:
        if canonical(row.mapping_json) == canonical(n.mapping):
            return row.id
    bid = conn.execute(upload_batches.insert().values(
        workspace_id=wid, dataset=dataset, filename=filename[:255], sheet=n.sheet[:120], header_row=n.header_row,
        sha256=digest, original=data, mapping_json=n.mapping, normalized_json=n.to_json(),
        rows_total=n.total_rows, rows_used=len(n.records), rows_excluded=len(n.problems), status="pending",
        uploaded_by=actor["id"], uploaded_at=now(), note=note[:500])).inserted_primary_key[0]
    audit.record(conn, wid, actor["email"], "upload.mapped", {
        "batch": bid, "dataset": dataset, "file": filename, "sheet": n.sheet, "sha256": digest,
        "mapping": n.mapping, "rows": n.total_rows, "used": len(n.records), "excluded": len(n.problems)})
    return bid


def pending_count(conn, wid):
    u = upload_batches.c
    return conn.scalar(select(func.count()).select_from(upload_batches).where(
        u.workspace_id == wid, u.status == "pending"))


def batches(conn, wid: int, status: str | None = None, limit: int | None = 200) -> list[dict]:
    q = select(*[c for c in upload_batches.c if c.name not in ("original", "normalized_json")]).where(
        upload_batches.c.workspace_id == wid)
    if status:
        q = q.where(upload_batches.c.status == status)
    q = q.order_by(upload_batches.c.id.desc())
    if limit:
        q = q.limit(limit)
    return [dict(r._mapping) for r in conn.execute(q)]


def batch(conn, wid: int, bid: int) -> dict:
    row = conn.execute(select(upload_batches).where(upload_batches.c.id == bid, upload_batches.c.workspace_id == wid)).first()
    if row is None:
        raise ValueError("Upload not found in this workspace.")
    return dict(row._mapping)


def _decision_row(conn, wid, bid):
    u = upload_batches.c
    row = conn.execute(select(u.status, u.uploaded_by, u.dataset).where(
        u.id == bid, u.workspace_id == wid)).mappings().first()
    if row is None:
        raise ValueError("Upload not found in this workspace.")
    return row


def verify_batch(conn, wid: int, actor: dict, bid: int) -> None:
    require(role_of(conn, wid, actor["id"], writing=True), "verify")
    b = _decision_row(conn, wid, bid)
    if b["status"] != "pending":
        raise ValueError(f"This upload is already {b['status']}.")
    sole = len(conn.execute(select(memberships.c.id).where(memberships.c.workspace_id == wid).limit(2)).all()) == 1
    ws = workspace(conn, wid)
    review = settings_with_defaults(ws["settings_json"])["maker_checker"]
    if b["uploaded_by"] == actor["id"] and not sole and review:
        raise Denied("Someone other than the uploader must verify it (maker-checker).")
    active = dict(ws["active_json"] or {})
    if active.get(b["dataset"]):
        conn.execute(update(upload_batches).where(upload_batches.c.id == active[b["dataset"]]).values(status="superseded"))
    active[b["dataset"]] = bid
    conn.execute(update(upload_batches).where(upload_batches.c.id == bid)
                 .values(status="verified", verified_by=actor["id"], verified_at=now()))
    conn.execute(update(workspaces).where(workspaces.c.id == wid).values(active_json=active))
    audit.record(conn, wid, actor["email"], "upload.verified", {"batch": bid, "dataset": b["dataset"],
                                                               "self_verified_sole_member": b["uploaded_by"] == actor["id"] and sole,
                                                               "self_verified_review_off": b["uploaded_by"] == actor["id"] and not sole})
    _snapshot(conn, wid, actor, "verified")


def apply_import(conn, wid: int, actor: dict, data: bytes, filename: str, found: list, note: str = "") -> list[dict]:
    """The one-click "Apply to Decision Desk": store every recognised sheet and promote it when the rules allow.

    Each sheet becomes an ordinary upload (same fingerprint, mapping record and audit entries as a manual one).
    It is verified at once when the person may verify it themselves — a sole Owner, or a team whose Owner has
    turned Maker-Checker review off; otherwise it waits for a second person, exactly as before.
    All sheets are saved in one transaction: either all of them are stored or none.
    """
    out = []
    found, skipped = _merge_breakdowns(conn, wid, found)
    for f in found:
        if not getattr(f, "ok", False):
            continue
        bid = save_upload(conn, wid, actor, f.dataset, data, filename, f.result,
                          note or "Recognised automatically by the one-drop importer")
        status = "pending"
        if can(role_of(conn, wid, actor["id"]), "verify"):
            try:
                verify_batch(conn, wid, actor, bid)
                status = "verified"
            except Denied:
                status = "pending"
        out.append({"dataset": f.dataset, "sheet": f.sheet, "batch": bid, "status": status,
                    "rows": len(f.result.records), "excluded": len(f.result.excluded),
                    **({"skipped": skipped} if f.dataset == "breakdowns" and skipped else {})})
    if not out and skipped:
        raise ValueError("Nothing new in this file: every table in it is already on the Decision Desk. " + " ".join(skipped))
    if not out:
        raise ValueError("No sheet in this file was recognised. Open the Advanced manual column mapper.")
    return out


def _merge_breakdowns(conn, wid: int, found: list) -> list:
    """All breakdown tables live in one dataset: this file's tables join the ones already stored (from other
    files), each table once. A table repeating one already stored is not stored again.

    Returns the sheets to store and a plain note per table left out as a repeat."""
    from types import SimpleNamespace

    from . import breakdown
    parts = [f for f in found if getattr(f, "ok", False) and f.dataset == "breakdowns"]
    if not parts:
        return found, []
    current, _ = load_data(conn, wid)
    merged, skipped = breakdown.combine([f.result for f in parts], current.get("breakdowns"))
    rest = [f for f in found if f not in parts]
    if merged is None:
        return rest, skipped
    one = SimpleNamespace(ok=True, dataset="breakdowns", sheet=merged.sheet, result=merged)
    return rest + [one], skipped


def reject_batch(conn, wid: int, actor: dict, bid: int, reason: str) -> None:
    require(role_of(conn, wid, actor["id"], writing=True), "verify")
    b = _decision_row(conn, wid, bid)
    if b["status"] != "pending":
        raise ValueError(f"This upload is already {b['status']}.")
    conn.execute(update(upload_batches).where(upload_batches.c.id == bid).values(status="rejected", note=reason[:500]))
    audit.record(conn, wid, actor["email"], "upload.rejected", {"batch": bid, "reason": reason[:500]})


def stored_normalized(conn, bids) -> dict[int, dict]:
    """The normalised rows saved with these uploads, in one query. They never change after an upload is saved."""
    bids = list(bids)
    if not bids:
        return {}
    return dict(conn.execute(select(upload_batches.c.id, upload_batches.c.normalized_json)
                             .where(upload_batches.c.id.in_(bids))).all())


def load_data(conn, wid: int, include_pending: bool = False, loader=None) -> tuple[dict[str, Normalized | None], dict[str, dict]]:
    """Active (verified) data per dataset; optionally the newest pending upload instead, for preview.

    A fixed number of queries whatever the number of datasets: the workspace, the upload rows, their stored
    rows. `loader(conn, rows)` returns {batch id: normalised JSON} for those upload rows; the app passes a
    cached one.
    """
    loader = loader or (lambda c, rows: stored_normalized(c, [r.id for r in rows]))
    ws = workspace(conn, wid)
    ids = dict(ws["active_json"] or {})
    if include_pending:
        u = upload_batches.c
        latest = select(u.dataset, func.max(u.id)).where(
            u.workspace_id == wid, u.status == "pending").group_by(u.dataset)
        for dataset, bid in conn.execute(latest):
            ids[dataset] = bid
    out: dict[str, Normalized | None] = {k: None for k in ("receivables", "payables", "cash_plan", "jobs")}
    meta: dict[str, dict] = {}
    if not ids:
        return out, meta
    cols = [c for c in upload_batches.c if c.name not in ("original", "normalized_json")]
    rows = {r.id: r for r in conn.execute(select(*cols).where(upload_batches.c.id.in_(list(ids.values())),
                                                             upload_batches.c.workspace_id == wid))}
    found = [rows[bid] for bid in dict.fromkeys(ids.values()) if bid in rows]
    stored = loader(conn, found) if found else {}
    for dataset, bid in ids.items():
        row = rows.get(bid)
        if row is not None:
            out[dataset] = Normalized.from_json(stored[bid])
            meta[dataset] = {k: getattr(row, k) for k in ("id", "filename", "sheet", "sha256", "status", "uploaded_at",
                                                           "verified_at", "uploaded_by", "verified_by")}
    return out, meta


# ---- snapshots: verified state, revert, freeze, sign-off ----------------------

def _snapshot(conn, wid: int, actor: dict, kind: str, extra: dict | None = None) -> int:
    ws = workspace(conn, wid)
    payload = {"active": ws["active_json"], "settings": ws["settings_json"], "opening_balance": ws["opening_balance"],
               "opening_balance_on": ws["opening_balance_on"], **(extra or {})}
    digest = hashlib.sha256(canonical(payload).encode()).hexdigest()
    sid = conn.execute(snapshots.insert().values(workspace_id=wid, kind=kind, payload_json=payload, sha256=digest,
                                                 created_by=actor["id"], created_at=now())).inserted_primary_key[0]
    audit.record(conn, wid, actor["email"], f"snapshot.{kind}", {"snapshot": sid, "sha256": digest})
    return sid


def snapshot_list(conn, wid: int, limit: int = 20) -> list[dict]:
    q = (select(snapshots.c.id, snapshots.c.kind, snapshots.c.sha256, snapshots.c.created_at, users.c.name)
         .join(users, users.c.id == snapshots.c.created_by).where(snapshots.c.workspace_id == wid)
         .order_by(snapshots.c.id.desc()).limit(limit))
    return [dict(r._mapping) for r in conn.execute(q)]


def last_verified(conn, wid: int) -> dict | None:
    row = conn.execute(select(snapshots).where(snapshots.c.workspace_id == wid, snapshots.c.kind == "verified")
                       .order_by(snapshots.c.id.desc()).limit(1)).first()
    return dict(row._mapping) if row else None


def revert_to_last_verified(conn, wid: int, actor: dict) -> dict:
    require(role_of(conn, wid, actor["id"], writing=True), "revert")
    snap = last_verified(conn, wid)
    if snap is None:
        raise ValueError("There is no verified snapshot yet.")
    p = snap["payload_json"]
    conn.execute(update(workspaces).where(workspaces.c.id == wid).values(
        active_json=p["active"], settings_json=p["settings"], opening_balance=p["opening_balance"],
        opening_balance_on=p["opening_balance_on"], frozen_json=None))
    u = upload_batches.c
    pending = conn.scalars(update(upload_batches).where(u.workspace_id == wid, u.status == "pending")
                           .values(status="rejected", note="Discarded by revert to last verified snapshot")
                           .returning(u.id)).all()
    for bid in p["active"].values():
        conn.execute(update(upload_batches).where(upload_batches.c.id == bid).values(status="verified"))
    audit.record(conn, wid, actor["email"], "workspace.reverted", {"snapshot": snap["id"], "sha256": snap["sha256"],
                                                                   "discarded_pending": sorted(pending)})
    return snap


def freeze_forecast(conn, wid: int, actor: dict, frozen: dict) -> None:
    require(role_of(conn, wid, actor["id"], writing=True), "freeze")
    frozen = {**frozen, "frozen_by": actor["name"], "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    conn.execute(update(workspaces).where(workspaces.c.id == wid).values(frozen_json=frozen))
    _snapshot(conn, wid, actor, "frozen", {"forecast": frozen})


def unfreeze_forecast(conn, wid: int, actor: dict) -> None:
    require(role_of(conn, wid, actor["id"], writing=True), "freeze")
    conn.execute(update(workspaces).where(workspaces.c.id == wid).values(frozen_json=None))
    audit.record(conn, wid, actor["email"], "forecast.unfrozen", {})


def sign_off(conn, wid: int, actor: dict, desk_digest: str, summary: dict, *, reviewed=None) -> int:
    require(role_of(conn, wid, actor["id"], writing=True), "signoff")
    if reviewed is not None:
        current = workspace(conn, wid)
        fields = ("id", "active_json", "settings_json", "opening_balance", "opening_balance_on", "frozen_json")
        if any(current[k] != reviewed[k] for k in fields):
            raise ValueError("The workspace changed. Review the latest figures before signing off.")
    previous = last_signoff(conn, wid)
    if previous and previous["payload_json"].get("desk_sha256") == desk_digest:
        return previous["id"]
    return _snapshot(conn, wid, actor, "signoff", {"desk_sha256": desk_digest, "summary": summary})


def last_signoff(conn, wid: int) -> dict | None:
    row = conn.execute(select(snapshots, users.c.name).join(users, users.c.id == snapshots.c.created_by)
                       .where(snapshots.c.workspace_id == wid, snapshots.c.kind == "signoff")
                       .order_by(snapshots.c.id.desc()).limit(1)).first()
    return dict(row._mapping) if row else None


def save_scenario(conn, wid: int, actor: dict, scenario: dict, result: dict) -> int:
    require(role_of(conn, wid, actor["id"], writing=True), "scenario")
    sid = conn.execute(scenario_runs.insert().values(workspace_id=wid, user_id=actor["id"], scenario_json=scenario,
                                                     result_json=result, created_at=now())).inserted_primary_key[0]
    audit.record(conn, wid, actor["email"], "scenario.saved", {"run": sid, "scenario": scenario,
                                                              "low_change": result.get("low_change")})
    return sid


def scenarios(conn, wid: int, limit: int = 10) -> list[dict]:
    q = (select(scenario_runs, users.c.name).join(users, users.c.id == scenario_runs.c.user_id)
         .where(scenario_runs.c.workspace_id == wid).order_by(scenario_runs.c.id.desc()).limit(limit))
    return [dict(r._mapping) for r in conn.execute(q)]


# ---- sandbox ----------------------------------------------------------------

def purge_expired_sandboxes(conn) -> int:
    expired = [r.id for r in conn.execute(select(workspaces.c.id).where(
        workspaces.c.is_sandbox.is_(True), workspaces.c.expires_at <= now()).order_by(workspaces.c.id)
        .limit(100).with_for_update(skip_locked=True))]
    if not expired:
        return 0
    uids = [r.user_id for r in conn.execute(select(memberships.c.user_id).where(memberships.c.workspace_id.in_(expired)))]
    for table in (scenario_runs, snapshots, upload_batches, memberships):
        conn.execute(delete(table).where(table.c.workspace_id.in_(expired)))
    from .db import audit_log
    conn.execute(delete(audit_log).where(audit_log.c.workspace_id.in_(expired)))
    conn.execute(delete(workspaces).where(workspaces.c.id.in_(expired)))
    if uids:
        conn.execute(delete(users).where(users.c.id.in_(uids), users.c.is_sandbox.is_(True)))
    return len(expired)


def claim_sandbox(conn, wid: int) -> bool:
    """A pre-built sandbox's 24 hours start when a visitor takes it, not when it was built.

    One statement. False if the sandbox is gone (purged after sitting unclaimed past its expiry).
    """
    result = conn.execute(update(workspaces).where(workspaces.c.id == wid, workspaces.c.is_sandbox.is_(True),
                                                   workspaces.c.expires_at > now())
                          .values(expires_at=now() + timedelta(hours=SANDBOX_HOURS)))
    return result.rowcount == 1


def create_sandbox(conn, today: date | None = None) -> tuple[int, dict[str, dict]]:
    """A private, pre-loaded workspace for one visitor. No password, removed after 24 hours."""
    from . import ingest, sandbox
    from .normalize import normalize

    today = today or date.today()
    purge_expired_sandboxes(conn)
    tag = secrets.token_hex(4)
    people = {}
    for email, name, role in sandbox.PEOPLE:
        local, domain = email.split("@")
        uid = create_user(conn, f"{local}+{tag}@{domain}", name, None, sandbox=True)
        people[role] = user(conn, uid)
    wid = create_workspace(conn, sandbox.COMPANY, people["owner"]["id"], sandbox=True,
                           settings={"min_cash_buffer": sandbox.MIN_BUFFER})
    for role in ("accountant", "operations"):
        conn.execute(memberships.insert().values(workspace_id=wid, user_id=people[role]["id"], role=role))
    data = sandbox.workbook(today)
    for dataset in ("receivables", "payables", "cash_plan", "jobs"):
        sheet, mapping = sandbox.mapping(dataset)
        table = ingest.read_sheet(data, sandbox.FILENAME, sheet)
        maker = people["operations"] if dataset == "jobs" else people["accountant"]
        bid = save_upload(conn, wid, maker, dataset, data, sandbox.FILENAME, normalize(table, dataset, mapping),
                          note="Sample mapping prepared for the sandbox")
        verify_batch(conn, wid, people["owner"], bid)
    set_opening_balance(conn, wid, people["accountant"], sandbox.OPENING_BALANCE, today)
    _snapshot(conn, wid, people["owner"], "verified")
    return wid, people


def counts(conn) -> dict:
    return {"workspaces": conn.execute(select(func.count()).select_from(workspaces)).scalar()}
