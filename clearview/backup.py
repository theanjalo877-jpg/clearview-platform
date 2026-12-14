"""Encrypted workspace snapshots and the offline CSV fallback.

Daily encrypted backups use Fernet (AES-128-CBC + HMAC-SHA256) with a key from CLEARVIEW_BACKUP_KEY.
Without a key, no backup file is written (a backup in plain text would be worse than none).
On hosts with temporary disks (e.g. Streamlit Community Cloud) files written here do not survive a restart;
point CLEARVIEW_BACKUP_DIR at durable storage for real use.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import os
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from .audit import entries
from .db import upload_batches
from .normalize import Normalized
from .reports import safe_cell
from .services import snapshot_list, workspace


def _key() -> bytes | None:
    key = os.environ.get("CLEARVIEW_BACKUP_KEY", "").strip()
    return key.encode() if key else None


def new_key() -> str:
    from cryptography.fernet import Fernet
    return Fernet.generate_key().decode()


def export_workspace(conn, wid: int) -> dict:
    ws = workspace(conn, wid)
    rows = conn.execute(select(upload_batches).where(upload_batches.c.workspace_id == wid)).all()
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "workspace": {k: ws[k] for k in ("id", "name", "base_currency", "settings_json", "opening_balance",
                                         "opening_balance_on", "active_json", "frozen_json")},
        "batches": [{**{k: getattr(r, k) for k in ("id", "dataset", "filename", "sheet", "sha256", "status",
                                                    "mapping_json", "normalized_json")},
                     "original_b64": base64.b64encode(r.original or b"").decode()} for r in rows],
        "snapshots": snapshot_list(conn, wid, 1000),
        "audit": entries(conn, wid),
    }


def encrypt(payload: dict, key: bytes) -> bytes:
    from cryptography.fernet import Fernet
    return Fernet(key).encrypt(json.dumps(payload, default=str).encode())


def decrypt(blob: bytes, key: bytes) -> dict:
    from cryptography.fernet import Fernet
    return json.loads(Fernet(key).decrypt(blob))


def daily_backup(conn, wid: int, directory: str | None = None) -> tuple[Path | None, str]:
    key = _key()
    if not key:
        return None, "No CLEARVIEW_BACKUP_KEY set: automated encrypted backups are off."
    try:
        from cryptography.fernet import Fernet
        Fernet(key)
    except (ValueError, TypeError):
        return None, "CLEARVIEW_BACKUP_KEY is not a valid key, so no backup was written. Generate one with backup.new_key()."
    try:
        folder = Path(directory or os.environ.get("CLEARVIEW_BACKUP_DIR", "backups"))
        folder.mkdir(parents=True, exist_ok=True)
        existing = []
        for item in sorted(folder.glob(f"ws{wid}-*.cvbak")):
            try:
                stamp = datetime.strptime(item.stem.split("-", 1)[1], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            except ValueError:
                continue  # not one of ours; leave it alone
            existing.append((stamp, item))
        if existing and datetime.now(timezone.utc) - existing[-1][0] < timedelta(hours=24):
            return existing[-1][1], f"Last encrypted backup {existing[-1][0]:%d %b %Y %H:%M} UTC."
        path = folder / f"ws{wid}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.cvbak"
        path.write_bytes(encrypt(export_workspace(conn, wid), key))
        for _, old in existing[:-29]:  # keep 30 days
            old.unlink(missing_ok=True)
    except OSError as exc:
        return None, f"The encrypted backup could not be written ({type(exc).__name__}); the workspace itself is unaffected."
    return path, f"Encrypted backup written {datetime.now(timezone.utc):%d %b %Y %H:%M} UTC."


def csv_fallback(datasets: dict[str, Normalized | None]) -> bytes:
    """A zip of plain CSVs (records + excluded rows) that opens in Excel with no connection."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, n in datasets.items():
            if n is None:
                continue
            keys = sorted({k for r in n.records for k in r.values})
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["source_file", "sheet", "sheet_row", "currency"] + keys)
            for r in n.records:
                w.writerow([safe_cell(n.file), safe_cell(n.sheet), r.row, r.currency] +
                           [safe_cell(r.values.get(k)) for k in keys])
            z.writestr(f"{name}_records.csv", out.getvalue())
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["source_file", "sheet", "sheet_row", "kind", "reasons"])
            for e in n.excluded:
                w.writerow([safe_cell(n.file), safe_cell(n.sheet), e.row, e.kind, safe_cell("; ".join(e.reasons))])
            z.writestr(f"{name}_excluded.csv", out.getvalue())
        z.writestr("README.txt", "ClearView offline fallback export. Plain CSV; amounts are as confirmed in the mapping.\n"
                                 "Excluded rows are unknown values, not zero.\n")
    return buf.getvalue()
