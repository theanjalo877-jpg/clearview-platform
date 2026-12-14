"""Authenticator-app 2-step sign-in, encrypted backups to Supabase Storage, and the Governance & Control Standards copy.

Supabase Storage is played by a small local HTTP server that speaks the same REST calls (bucket get/create,
object list/upload/delete), so the real upload code runs end to end without a network or real credentials.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import pyotp
import pytest
from sqlalchemy import select
from streamlit.testing.v1 import AppTest

from clearview import audit, backup, db, mfa, services
from clearview.security import THROTTLE
from conftest import TODAY

APP = str(Path(__file__).resolve().parents[1] / "app.py")
PASSWORD = "a-long-enough-pass"
STANDARDS = [
    "Advisory Forecast Discipline — Cash-buffer projections model confirmed ledger entries and scheduled due dates; "
    "final sign-off remains strictly human-controlled.",
    "Strict Currency Isolation — Non-AED items are isolated and flagged automatically rather than blended using "
    "unverified FX assumptions.",
    "Tamper-Evident Audit Ledger — Every upload verification, balance update, and sign-off is sealed in a SHA-256 "
    "hash-chained audit trail.",
    "Enterprise Data Protection — Secured by role-based Maker-Checker controls, optional 2-step authenticator MFA, "
    "PostgreSQL Row-Level Security, and encrypted cloud backups.",
    "Deterministic Accounting Engine — All financial figures are computed by strict accounting rules; optional "
    "narrative summaries are disabled by default and number-locked to verified totals.",
]


@pytest.fixture(autouse=True)
def fresh_throttle():
    THROTTLE.fails.clear()
    yield
    THROTTLE.fails.clear()


def registered(conn, email="owner@example.com") -> dict:
    uid = services.create_user(conn, email, "Layla Owner", PASSWORD)
    services.create_workspace(conn, "Layla Trading", uid)
    return services.user(conn, uid)


def code_after(secret: str, step_offset: int = 0) -> str:
    totp = pyotp.TOTP(secret)
    return totp.at(time.time() + step_offset * totp.interval)


def enable(conn, user) -> tuple[str, list[str]]:
    secret, uri = mfa.begin(conn, user)
    return secret, mfa.activate(conn, user, code_after(secret))


# ---- TOTP setup and verification ---------------------------------------------------------------

def test_setup_stays_off_until_a_code_from_the_app_is_verified(conn):
    user = registered(conn)
    secret, uri = mfa.begin(conn, user)
    assert len(secret) == 32 and uri.startswith("otpauth://totp/ClearView:") and f"secret={secret}" in uri
    assert "issuer=ClearView" in uri
    assert not mfa.enabled(conn, user["id"]) and mfa.status(conn, user["id"])["pending"]
    with pytest.raises(mfa.MfaError, match="does not match"):
        mfa.activate(conn, user, "000000" if code_after(secret) != "000000" else "111111")
    with pytest.raises(mfa.MfaError, match="6-digit"):
        mfa.activate(conn, user, "12ab")
    assert not mfa.enabled(conn, user["id"])
    codes = mfa.activate(conn, user, code_after(secret))
    assert len(codes) == 10 and len(set(codes)) == 10
    assert all(len(c) == 11 and c[5] == "-" for c in codes)
    info = mfa.status(conn, user["id"])
    assert info["enabled"] and info["recovery_left"] == 10 and not info["pending"]
    stored = conn.execute(select(db.mfa)).one()
    assert not any(c in json.dumps(stored.recovery_json) for c in codes)       # hashes only
    actions = [e["action"] for e in audit.entries(conn, None)]
    assert "mfa.setup_started" in actions and "mfa.enabled" in actions
    with pytest.raises(mfa.MfaError, match="already on"):
        mfa.begin(conn, user)


def test_restarting_setup_replaces_the_unfinished_secret(conn):
    user = registered(conn)
    first, _ = mfa.begin(conn, user)
    second, _ = mfa.begin(conn, user)
    assert first != second
    if code_after(first) != code_after(second):
        with pytest.raises(mfa.MfaError):
            mfa.activate(conn, user, code_after(first))
    mfa.activate(conn, user, code_after(second))
    assert mfa.enabled(conn, user["id"])


def test_sign_in_code_works_once_and_adjacent_window_is_accepted(conn):
    user = registered(conn)
    secret, _ = enable(conn, user)
    # The activation code's time step is used up; the next step's code (30 s clock drift) is accepted once.
    nxt = code_after(secret, 1)
    assert mfa.verify(conn, user, nxt)
    assert not mfa.verify(conn, user, nxt)                     # replayed
    assert not mfa.verify(conn, user, code_after(secret))      # older step than the last one used
    assert not mfa.verify(conn, user, code_after(secret, 3))   # 90 s ahead is outside the window
    assert not mfa.verify(conn, user, "")


def test_recovery_codes_work_once_and_can_be_regenerated(conn):
    user = registered(conn)
    secret, codes = enable(conn, user)
    assert mfa.verify(conn, user, codes[0].upper())            # case and dash tolerant
    assert not mfa.verify(conn, user, codes[0])
    assert mfa.verify(conn, user, codes[1].replace("-", ""))
    assert mfa.status(conn, user["id"])["recovery_left"] == 8
    with pytest.raises(mfa.MfaError):
        mfa.regenerate(conn, user, codes[2])                  # needs the app, not a recovery code
    new = mfa.regenerate(conn, user, code_after(secret, 1))
    assert len(new) == 10 and mfa.status(conn, user["id"])["recovery_left"] == 10
    assert not mfa.verify(conn, user, codes[3])               # old codes no longer work
    assert mfa.verify(conn, user, new[0])


def test_wrong_codes_are_throttled_and_audited(conn):
    user = registered(conn)
    secret, _ = enable(conn, user)
    for _ in range(5):
        assert not mfa.verify(conn, user, "999999" if code_after(secret, 1) != "999999" else "888888")
    with pytest.raises(mfa.MfaError, match="Too many attempts"):
        mfa.verify(conn, user, code_after(secret, 1))
    assert [e["action"] for e in audit.entries(conn, None)].count("mfa.failed") == 5


def test_disable_needs_a_valid_code(conn):
    user = registered(conn)
    secret, codes = enable(conn, user)
    with pytest.raises(mfa.MfaError):
        mfa.disable(conn, user, "123")
    assert mfa.enabled(conn, user["id"])
    mfa.disable(conn, user, codes[0])
    assert not mfa.enabled(conn, user["id"]) and conn.execute(select(db.mfa)).first() is None
    assert "mfa.disabled" in [e["action"] for e in audit.entries(conn, None)]


def test_secret_is_encrypted_at_rest_when_a_key_is_set(conn, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("CLEARVIEW_MFA_KEY", Fernet.generate_key().decode())
    user = registered(conn)
    secret, _ = enable(conn, user)
    stored = conn.execute(select(db.mfa.c.secret)).scalar_one()
    assert stored.startswith("f:") and secret not in stored
    assert mfa.verify(conn, user, code_after(secret, 1))
    monkeypatch.setenv("CLEARVIEW_MFA_KEY", Fernet.generate_key().decode())   # a different key
    with pytest.raises(mfa.MfaError, match="decrypted"):
        mfa.verify(conn, user, code_after(secret, 1))


def test_sandbox_personas_cannot_and_need_not_set_up_mfa(conn):
    wid, people = services.create_sandbox(conn, TODAY)
    with pytest.raises(mfa.MfaError, match="registered accounts"):
        mfa.begin(conn, people["owner"])
    assert not mfa.enabled(conn, people["owner"]["id"])


def test_qr_code_is_a_png_drawn_locally():
    png = mfa.qr_png(pyotp.TOTP(pyotp.random_base32()).provisioning_uri("a@b.c", issuer_name="ClearView"))
    assert png.startswith(b"\x89PNG") and len(png) > 200


# ---- through the app -------------------------------------------------------------------------

@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("CLEARVIEW_DB_PATH", str(tmp_path / "app.db"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    logging.disable(logging.WARNING)
    yield lambda: AppTest.from_file(APP, default_timeout=180)
    logging.disable(logging.NOTSET)


def local():
    return db.engine(db.local_url())


def texts(at) -> str:
    parts = []
    for kind in ("markdown", "error", "warning", "info", "success", "caption", "toast", "code"):
        parts += [str(getattr(e, "value", "")) for e in getattr(at, kind)]
    return "\n".join(parts)


def clean(at):
    assert not at.exception, [e.value for e in at.exception]
    assert "Traceback" not in texts(at) and "Something went wrong while drawing this page" not in texts(at)


def field(at, label):
    return next(t for t in at.text_input if t.label == label)


def button(at, label):
    return next(b for b in at.button if b.label == label)


def sign_in(at, email="owner@example.com"):
    field(at, "Email").input(email)
    field(at, "Password").input(PASSWORD)
    button(at, "Sign in").click().run()
    clean(at)


def test_password_alone_does_not_sign_in_when_mfa_is_on(app):
    with local().begin() as c:
        user = registered(c)
        secret, codes = enable(c, user)
    at = app().run()
    sign_in(at)
    assert "uid" not in at.session_state
    assert "2-step verification" in texts(at)
    field(at, "Authentication code").input("000000" if code_after(secret, 1) != "000000" else "111111")
    button(at, "Verify").click().run()
    clean(at)
    assert "That code is not right" in texts(at) and "uid" not in at.session_state
    field(at, "Authentication code").input(code_after(secret, 1))
    button(at, "Verify").click().run()
    clean(at)
    assert at.session_state["uid"] == user["id"] and at.session_state["page"] == "Decision Desk"
    assert "mfa_pending" not in at.session_state


def test_recovery_code_signs_in_and_cancel_starts_over(app):
    with local().begin() as c:
        user = registered(c)
        _, codes = enable(c, user)
    at = app().run()
    sign_in(at)
    button(at, "Cancel").click().run()
    clean(at)
    assert "mfa_pending" not in at.session_state and "2-step verification" not in texts(at)
    sign_in(at)
    field(at, "Authentication code").input(codes[4])
    button(at, "Verify").click().run()
    clean(at)
    assert at.session_state["uid"] == user["id"]


def test_expired_second_step_asks_for_the_password_again(app):
    with local().begin() as c:
        user = registered(c)
        secret, _ = enable(c, user)
    at = app().run()
    sign_in(at)
    at.session_state["mfa_pending"] = {**at.session_state["mfa_pending"], "until": time.time() - 1}
    at.run()
    clean(at)
    assert "mfa_pending" not in at.session_state and "uid" not in at.session_state


def test_accounts_without_mfa_sign_in_with_the_password_as_before(app):
    with local().begin() as c:
        user = registered(c)
    at = app().run()
    sign_in(at)
    assert at.session_state["uid"] == user["id"] and "2-step verification" not in texts(at)


def test_sandbox_stays_one_click_with_no_mfa_prompt(app):
    at = app().run()
    button(at, "Open Live Demo (1 Click)").click().run()
    clean(at)
    assert at.session_state["uid"] and at.session_state["sandbox"]
    assert "2-step verification" not in texts(at)
    at.session_state["page"] = "Governance"
    at.run()
    clean(at)
    assert "Sandbox personas have no password" in texts(at)
    assert not any(b.label == "Set up authenticator app" for b in at.button)


def test_governance_setup_turns_on_mfa_and_shows_recovery_codes_once(app):
    with local().begin() as c:
        user = registered(c)
    at = app().run()
    sign_in(at)
    at.session_state["page"] = "Governance"
    at.run()
    clean(at)
    assert "2-step sign-in: **off**" in texts(at)
    button(at, "Set up authenticator app").click().run()
    clean(at)
    setup = at.session_state["mfa_setup"]
    assert at.image and " ".join(setup["secret"][i:i + 4] for i in range(0, 32, 4)) in texts(at)
    assert setup["uri"] in texts(at)
    field(at, "6-digit code").input("12")
    button(at, "Verify & turn on").click().run()
    clean(at)
    assert "6-digit code" in texts(at)
    with local().connect() as c:
        assert not mfa.enabled(c, user["id"])
    field(at, "6-digit code").input(code_after(setup["secret"]))
    button(at, "Verify & turn on").click().run()
    clean(at)
    with local().connect() as c:
        assert mfa.enabled(c, user["id"])
    shown = at.session_state["mfa_codes"]["codes"]
    assert len(shown) == 10 and shown[0] in texts(at) and "2-step sign-in: **on**" in texts(at)
    button(at, "I have saved them").click().run()
    clean(at)
    assert shown[0] not in texts(at)
    # and the next sign-in asks for a code
    button(at, "Sign out").click().run()
    sign_in(at)
    assert "2-step verification" in texts(at) and "uid" not in at.session_state


# ---- encrypted backups to Supabase Storage ------------------------------------------------------

class FakeStorage(BaseHTTPRequestHandler):
    """Just enough of the Supabase Storage REST API: /storage/v1/bucket, /object/list, upload, delete."""

    buckets: dict
    objects: dict
    calls: list
    key: str

    def log_message(self, *args):
        pass

    def _send(self, status, body=None):
        raw = json.dumps(body if body is not None else {}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authorised(self):
        ok = self.headers.get("Authorization") == f"Bearer {self.key}" and self.headers.get("apikey") == self.key
        if not ok:
            self._send(403, {"error": "Unauthorized"})
        return ok

    def _body(self):
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def do_GET(self):
        self.calls.append(("GET", self.path))
        if not self._authorised():
            return
        name = self.path.removeprefix("/storage/v1/bucket/")
        if name in self.buckets:
            return self._send(200, self.buckets[name])
        self._send(400, {"statusCode": "404", "error": "Bucket not found", "message": "Bucket not found"})

    def do_POST(self):
        self.calls.append(("POST", self.path))
        if not self._authorised():
            return
        body = self._body()
        if self.path == "/storage/v1/bucket":
            spec = json.loads(body)
            self.buckets[spec["id"]] = {"id": spec["id"], "name": spec["name"], "public": spec["public"]}
            return self._send(200, {"name": spec["id"]})
        if self.path.startswith("/storage/v1/object/list/"):
            folder = json.loads(body)["prefix"].rstrip("/") + "/"
            return self._send(200, [{"name": k[len(folder):]} for k in sorted(self.objects) if k.startswith(folder)])
        if self.path.startswith("/storage/v1/object/clearview-backups/"):
            name = unquote(self.path.removeprefix("/storage/v1/object/clearview-backups/"))
            if "clearview-backups" not in self.buckets:
                return self._send(400, {"error": "Bucket not found"})
            self.objects[name] = body
            return self._send(200, {"Key": f"clearview-backups/{name}"})
        self._send(404, {"error": "not found"})

    def do_DELETE(self):
        self.calls.append(("DELETE", self.path))
        if not self._authorised():
            return
        for name in json.loads(self._body())["prefixes"]:
            self.objects.pop(name, None)
        self._send(200, [])


@pytest.fixture
def storage(monkeypatch, tmp_path):
    handler = type("Handler", (FakeStorage,), {"buckets": {}, "objects": {}, "calls": [], "key": "service-role-test"})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("SUPABASE_URL", f"http://127.0.0.1:{server.server_address[1]}")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", handler.key)
    monkeypatch.setenv("CLEARVIEW_BACKUP_KEY", backup.new_key())
    monkeypatch.setenv("CLEARVIEW_BACKUP_DIR", str(tmp_path / "local-backups"))
    yield handler
    server.shutdown()
    server.server_close()


def test_backup_creates_the_private_bucket_and_uploads_only_ciphertext(conn, storage):
    user = registered(conn)
    wid = services.workspaces_for(conn, user["id"])[0]["id"]
    where, note = backup.daily_backup(conn, wid)
    assert storage.buckets["clearview-backups"]["public"] is False
    assert str(where).startswith(f"supabase://clearview-backups/ws{wid}/ws{wid}-") and "Supabase Storage" in note
    (name, blob), = storage.objects.items()
    assert b"Layla Trading" not in blob and b"owner@example.com" not in blob
    restored = backup.decrypt(blob, backup._key())
    assert restored["workspace"]["name"] == "Layla Trading"
    assert not (Path(backup.os.environ["CLEARVIEW_BACKUP_DIR"])).exists()     # nothing written locally
    # a second run the same day uploads nothing new
    again, note2 = backup.daily_backup(conn, wid)
    assert again == where and "Last encrypted backup" in note2 and len(storage.objects) == 1
    assert sum(1 for m, p in storage.calls if m == "POST" and p == "/storage/v1/bucket") == 1


def test_backup_keeps_thirty_days_in_storage(conn, storage):
    user = registered(conn)
    wid = services.workspaces_for(conn, user["id"])[0]["id"]
    storage.buckets["clearview-backups"] = {"id": "clearview-backups", "name": "clearview-backups", "public": False}
    start = datetime.now(timezone.utc) - timedelta(days=40)
    for d in range(35):
        storage.objects[f"ws{wid}/ws{wid}-{start + timedelta(days=d):%Y%m%dT%H%M%SZ}.cvbak"] = b"old"
    storage.objects["ws999/ws999-20260101T000000Z.cvbak"] = b"other workspace"
    backup.daily_backup(conn, wid)
    mine = [k for k in storage.objects if k.startswith(f"ws{wid}/")]
    assert len(mine) == 30 and "ws999/ws999-20260101T000000Z.cvbak" in storage.objects
    assert min(mine) == f"ws{wid}/ws{wid}-{start + timedelta(days=6):%Y%m%dT%H%M%SZ}.cvbak"


def test_backup_falls_back_to_local_when_storage_is_unreachable(conn, storage, monkeypatch, tmp_path):
    user = registered(conn)
    wid = services.workspaces_for(conn, user["id"])[0]["id"]
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:9")            # nothing listens there
    where, note = backup.daily_backup(conn, wid)
    assert isinstance(where, Path) and where.exists() and where.parent == tmp_path / "local-backups"
    assert note.startswith("Cloud backup unavailable") and "kept locally" in note
    assert storage.key not in note
    assert backup.decrypt(where.read_bytes(), backup._key())["workspace"]["id"] == wid


def test_backup_falls_back_on_a_wrong_key_or_a_public_bucket(conn, storage, monkeypatch):
    user = registered(conn)
    wid = services.workspaces_for(conn, user["id"])[0]["id"]
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "wrong")
    where, note = backup.daily_backup(conn, wid)
    assert isinstance(where, Path) and "403" in note and "wrong" not in note and not storage.objects
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", storage.key)
    storage.buckets["clearview-backups"] = {"id": "clearview-backups", "name": "clearview-backups", "public": True}
    _, note = backup.daily_backup(conn, wid)
    assert "is public" in note and not storage.objects


def test_backup_without_supabase_settings_stays_local(conn, storage, monkeypatch, tmp_path):
    monkeypatch.delenv("SUPABASE_URL")
    user = registered(conn)
    wid = services.workspaces_for(conn, user["id"])[0]["id"]
    where, note = backup.daily_backup(conn, wid)
    assert isinstance(where, Path) and where.exists() and not storage.calls
    assert not note.startswith("Cloud backup unavailable")


def test_sandbox_workspaces_are_never_copied_to_cloud_storage(conn, storage):
    wid, _ = services.create_sandbox(conn, TODAY)
    where, _ = backup.daily_backup(conn, wid)
    assert isinstance(where, Path) and not storage.objects and not storage.calls


def test_only_https_supabase_urls_are_used(monkeypatch):
    with pytest.raises(backup.StorageError, match="https"):
        backup.SupabaseStorage("http://project.supabase.co", "k")
    assert backup.SupabaseStorage("https://project.supabase.co/", "k").base == "https://project.supabase.co/storage/v1"


def test_no_backup_key_means_no_upload(conn, storage, monkeypatch):
    monkeypatch.delenv("CLEARVIEW_BACKUP_KEY")
    user = registered(conn)
    wid = services.workspaces_for(conn, user["id"])[0]["id"]
    assert backup.daily_backup(conn, wid) == (None, "No CLEARVIEW_BACKUP_KEY set: automated encrypted backups are off.")
    assert not storage.calls


def test_governance_page_reports_the_cloud_backup(app, storage):
    with local().begin() as c:
        registered(c)
    at = app().run()
    sign_in(at)
    at.session_state["page"] = "Governance"
    at.run()
    clean(at)
    assert "Backups: Encrypted backup stored" in texts(at) and "clearview-backups" in texts(at)
    assert len(storage.objects) == 1


# ---- Governance & Control Standards copy ----------------------------------------------------------

def test_landing_shows_governance_and_control_standards(app):
    at = app().run()
    clean(at)
    body = texts(at).replace("**", "")
    assert "### Governance & Control Standards" in body
    for line in STANDARDS:
        assert f"- {line}" in body, line
    for gone in ("Honest limits", "There is no MFA yet", "no independent security test", "not tamper-proof"):
        assert gone not in body
