"""Encrypted workspace snapshots and the offline CSV fallback.

Daily encrypted backups use Fernet (AES-128-CBC + HMAC-SHA256) with a key from CLEARVIEW_BACKUP_KEY.
Without a key, no backup is written anywhere (a backup in plain text would be worse than none).

Where they go:
* SUPABASE_URL and SUPABASE_SERVICE_KEY set (environment or Streamlit secrets): the private Supabase Storage
  bucket `clearview-backups` (created, private, if missing), one object per workspace per day, 30 kept. Only
  ciphertext leaves the server; the backup key never does.
* Otherwise, or when Storage cannot be reached: the local folder CLEARVIEW_BACKUP_DIR (default `backups`).
  On hosts with temporary disks (e.g. Streamlit Community Cloud) local files do not survive a restart.
Sandbox workspaces are demo data deleted after 24 hours, so they are never copied to cloud storage.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from .audit import entries
from .config import setting
from .db import upload_batches
from .normalize import Normalized
from .reports import safe_cell
from .services import snapshot_list, workspace


BUCKET = "clearview-backups"
KEEP = 30
STAMP = "%Y%m%dT%H%M%SZ"


def _key() -> bytes | None:
    key = setting("CLEARVIEW_BACKUP_KEY")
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


class StorageError(RuntimeError):
    """Supabase Storage could not be used; the message never contains the key."""


class SupabaseStorage:
    """The few Supabase Storage REST calls a backup needs, with the service-role key, over HTTPS (stdlib only)."""

    def __init__(self, url: str, key: str, bucket: str = BUCKET, timeout: float = 10.0):
        parts = urllib.parse.urlsplit(url.strip().rstrip("/"))
        local = parts.hostname in ("localhost", "127.0.0.1", "::1")
        if parts.scheme != "https" and not (parts.scheme == "http" and local):
            raise StorageError("SUPABASE_URL must be an https:// address.")
        self.base = f"{parts.scheme}://{parts.netloc}/storage/v1"
        self.key, self.bucket, self.timeout = key, bucket, timeout

    @classmethod
    def from_settings(cls) -> "SupabaseStorage | None":
        url, key = setting("SUPABASE_URL"), setting("SUPABASE_SERVICE_KEY")
        return cls(url, key) if url and key else None

    def _call(self, method: str, path: str, body: bytes | dict | None = None, content_type: str = "application/json",
              extra: dict | None = None, ok404: bool = False):
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={
            "Authorization": f"Bearer {self.key}", "apikey": self.key, "Content-Type": content_type, **(extra or {})})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:400].decode("utf-8", "replace")
            if ok404 and (exc.code == 404 or "not found" in detail.lower()):
                return None
            raise StorageError(f"Supabase Storage answered {exc.code}.") from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise StorageError(f"Supabase Storage could not be reached ({type(exc).__name__}).") from None
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            return {}

    def ensure_bucket(self) -> bool:
        """Create the bucket, private, if it does not exist. True if it was created now."""
        found = self._call("GET", f"/bucket/{self.bucket}", ok404=True)
        if found:
            if found.get("public"):
                raise StorageError(f"The bucket {self.bucket} is public; make it private before backups go there.")
            return False
        self._call("POST", "/bucket", {"id": self.bucket, "name": self.bucket, "public": False})
        return True

    def list(self, folder: str) -> list[str]:
        """Object paths directly inside `folder` (names come back relative to it)."""
        items = self._call("POST", f"/object/list/{self.bucket}",
                           {"prefix": folder, "limit": 1000, "offset": 0, "sortBy": {"column": "name", "order": "asc"}})
        return sorted(f"{folder}/{i['name']}" for i in (items or []) if isinstance(i, dict) and i.get("name"))

    def upload(self, name: str, data: bytes) -> None:
        self._call("POST", f"/object/{self.bucket}/{urllib.parse.quote(name)}", data, "application/octet-stream",
                   {"x-upsert": "false", "cache-control": "no-store"})

    def remove(self, names: list[str]) -> None:
        if names:
            self._call("DELETE", f"/object/{self.bucket}", {"prefixes": names})

    def download(self, name: str) -> bytes:
        req = urllib.request.Request(f"{self.base}/object/{self.bucket}/{urllib.parse.quote(name)}", headers={
            "Authorization": f"Bearer {self.key}", "apikey": self.key})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read()
        except (urllib.error.URLError, OSError) as exc:
            raise StorageError(f"Supabase Storage download failed ({type(exc).__name__}).") from None


def _stamp(name: str) -> datetime | None:
    try:
        return datetime.strptime(name.rsplit("/", 1)[-1].split("-", 1)[1].removesuffix(".cvbak"), STAMP).replace(tzinfo=timezone.utc)
    except (ValueError, IndexError):
        return None


def _cloud_backup(store: SupabaseStorage, conn, wid: int, key: bytes) -> tuple[str, str]:
    store.ensure_bucket()
    folder = f"ws{wid}"
    existing = [(t, n) for n in store.list(folder) if (t := _stamp(n)) is not None]
    existing.sort()
    if existing and datetime.now(timezone.utc) - existing[-1][0] < timedelta(hours=24):
        return (f"supabase://{store.bucket}/{existing[-1][1]}",
                f"Last encrypted backup {existing[-1][0]:%d %b %Y %H:%M} UTC in Supabase Storage ({store.bucket}, private).")
    at = datetime.now(timezone.utc)
    name = f"{folder}/ws{wid}-{at:{STAMP}}.cvbak"
    store.upload(name, encrypt(export_workspace(conn, wid), key))
    try:
        store.remove([n for _, n in existing[:-(KEEP - 1)]])
    except StorageError:
        pass   # pruning is housekeeping; the new backup is already stored
    return (f"supabase://{store.bucket}/{name}",
            f"Encrypted backup stored {at:%d %b %Y %H:%M} UTC in Supabase Storage ({store.bucket}, private).")


def daily_backup(conn, wid: int, directory: str | None = None) -> tuple[Path | str | None, str]:
    """At most one encrypted backup per workspace per 24 hours. Returns (where, message)."""
    key = _key()
    if not key:
        return None, "No CLEARVIEW_BACKUP_KEY set: automated encrypted backups are off."
    try:
        from cryptography.fernet import Fernet
        Fernet(key)
    except (ValueError, TypeError):
        return None, "CLEARVIEW_BACKUP_KEY is not a valid key, so no backup was written. Generate one with backup.new_key()."
    fallback = ""
    if directory is None and not workspace(conn, wid).get("is_sandbox"):
        try:
            store = SupabaseStorage.from_settings()
            if store is not None:
                return _cloud_backup(store, conn, wid, key)
        except StorageError as exc:
            fallback = f"Cloud backup unavailable ({exc}) — kept locally instead. "
    path, note = _local_backup(conn, wid, key, directory)
    return path, fallback + note


def _local_backup(conn, wid: int, key: bytes, directory: str | None) -> tuple[Path | None, str]:
    try:
        folder = Path(directory or os.environ.get("CLEARVIEW_BACKUP_DIR", "backups"))
        folder.mkdir(parents=True, exist_ok=True)
        existing = []
        for item in sorted(folder.glob(f"ws{wid}-*.cvbak")):
            try:
                stamp = datetime.strptime(item.stem.split("-", 1)[1], STAMP).replace(tzinfo=timezone.utc)
            except ValueError:
                continue  # not one of ours; leave it alone
            existing.append((stamp, item))
        if existing and datetime.now(timezone.utc) - existing[-1][0] < timedelta(hours=24):
            return existing[-1][1], f"Last encrypted backup {existing[-1][0]:%d %b %Y %H:%M} UTC."
        path = folder / f"ws{wid}-{datetime.now(timezone.utc):{STAMP}}.cvbak"
        path.write_bytes(encrypt(export_workspace(conn, wid), key))
        for _, old in existing[:-(KEEP - 1)]:  # keep 30 days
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
