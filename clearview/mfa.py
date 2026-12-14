"""2-step sign-in with an authenticator app (TOTP, RFC 6238) for registered accounts.

* Setup: a new secret is kept as *pending* until the person proves their app works by entering a 6-digit code;
  only then is 2-step sign-in switched on, and ten single-use recovery codes are shown once.
* Sign-in: after the password, a current code (±30 s) or one unused recovery code. A code is never accepted
  twice, and failures share the sign-in throttle (5 per 15 minutes per account).
* Sandbox personas have no password and no 2-step sign-in: the demo stays one click.
Every change is written to the audit chain in the same transaction.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time

import pyotp
from sqlalchemy import delete, select, update

from . import audit
from .config import setting
from .db import mfa, now
from .security import THROTTLE

ISSUER = "ClearView"
RECOVERY_CODES = 10
CODE = re.compile(r"^\d{6}$")
RECOVERY = re.compile(r"^[0-9a-f]{5}-?[0-9a-f]{5}$")


class MfaError(ValueError):
    """A plain message for the person (wrong code, not set up, ...)."""


# ---- secrets at rest ---------------------------------------------------------------

def _fernet():
    key = setting("CLEARVIEW_MFA_KEY")
    if not key:
        return None
    from cryptography.fernet import Fernet
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError):
        return None


def _seal(secret: str) -> str:
    f = _fernet()
    return "f:" + f.encrypt(secret.encode()).decode() if f else "p:" + secret


def _open(stored: str | None) -> str | None:
    if not stored:
        return None
    kind, _, body = stored.partition(":")
    if kind == "p":
        return body
    if kind == "f":
        f = _fernet()
        if f is None:
            raise MfaError("2-step sign-in is configured with an encryption key this server does not have. "
                           "Ask the administrator to restore CLEARVIEW_MFA_KEY.")
        from cryptography.fernet import InvalidToken
        try:
            return f.decrypt(body.encode()).decode()
        except InvalidToken:
            raise MfaError("2-step sign-in data could not be decrypted with this server's CLEARVIEW_MFA_KEY.") from None
    return None


def _hash(code: str) -> str:
    return hashlib.sha256(code.replace("-", "").lower().encode()).hexdigest()


def _new_recovery_codes() -> list[str]:
    codes = []
    for _ in range(RECOVERY_CODES):
        raw = secrets.token_hex(5)
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes


def _row(conn, uid: int):
    return conn.execute(select(mfa).where(mfa.c.user_id == uid)).first()


def _registered(user: dict) -> None:
    if user.get("is_sandbox") or not user.get("password_hash"):
        raise MfaError("2-step sign-in is for registered accounts. Sandbox personas have no password to protect.")


# ---- status --------------------------------------------------------------------------

def enabled(conn, uid: int) -> bool:
    row = _row(conn, uid)
    return bool(row is not None and row.enabled_at is not None and row.secret)


def status(conn, uid: int) -> dict:
    row = _row(conn, uid)
    on = bool(row is not None and row.enabled_at is not None and row.secret)
    return {"enabled": on, "enabled_at": row.enabled_at if on else None,
            "pending": bool(row is not None and row.pending),
            "recovery_left": len(row.recovery_json or []) if on else 0}


# ---- setup ---------------------------------------------------------------------------

def begin(conn, user: dict) -> tuple[str, str]:
    """A new secret for this user's authenticator app: (setup key, otpauth:// URI for the QR code).

    Nothing changes for sign-in until `activate` succeeds. Starting again replaces an unfinished setup.
    """
    _registered(user)
    if enabled(conn, user["id"]):
        raise MfaError("2-step sign-in is already on for this account.")
    secret = pyotp.random_base32()   # 160 bits
    sealed = _seal(secret)
    if _row(conn, user["id"]) is None:
        conn.execute(mfa.insert().values(user_id=user["id"], pending=sealed, recovery_json=[], last_step=0))
    else:
        conn.execute(update(mfa).where(mfa.c.user_id == user["id"]).values(pending=sealed))
    audit.record(conn, None, user["email"], "mfa.setup_started", {})
    uri = pyotp.TOTP(secret).provisioning_uri(name=user["email"], issuer_name=ISSUER)
    return secret, uri


def _match(secret: str, code: str, after_step: int, at: float | None = None) -> int | None:
    """The time step this code belongs to (current one ±1), if it is later than `after_step`."""
    totp = pyotp.TOTP(secret)
    current = int((at if at is not None else time.time()) // totp.interval)
    for step in (current - 1, current, current + 1):
        if step > after_step and hmac.compare_digest(totp.at(step * totp.interval), code):
            return step
    return None


def activate(conn, user: dict, code: str) -> list[str]:
    """Switch 2-step sign-in on once the app's code matches. Returns the recovery codes, shown once."""
    _registered(user)
    code = (code or "").strip().replace(" ", "")
    row = _row(conn, user["id"])
    if row is None or not row.pending:
        raise MfaError("Start the setup first: choose “Set up authenticator app”.")
    if not CODE.match(code):
        raise MfaError("Enter the 6-digit code from your authenticator app.")
    secret = _open(row.pending)
    step = _match(secret, code, 0)
    if step is None:
        raise MfaError("That code does not match. Check the time on your phone and try the newest code.")
    codes = _new_recovery_codes()
    conn.execute(update(mfa).where(mfa.c.user_id == user["id"]).values(
        secret=row.pending, pending=None, enabled_at=now(), last_step=step, recovery_json=[_hash(c) for c in codes]))
    audit.record(conn, None, user["email"], "mfa.enabled", {"recovery_codes": len(codes)})
    return codes


# ---- sign-in and changes ---------------------------------------------------------------

def verify(conn, user: dict, code: str) -> bool:
    """Second step of sign-in: a current app code or an unused recovery code. Raises MfaError when throttled."""
    key = "mfa:" + user["email"]
    if THROTTLE.blocked(key):
        raise MfaError("Too many attempts. Wait 15 minutes and try again.")
    code = (code or "").strip().replace(" ", "").lower()
    row = _row(conn, user["id"])
    ok, how = False, None
    if row is not None and row.enabled_at is not None and row.secret:
        if CODE.match(code):
            step = _match(_open(row.secret), code, row.last_step or 0)
            if step is not None:
                # Only one request can move last_step past this step: a replayed code finds it already used.
                done = conn.execute(update(mfa).where(mfa.c.user_id == user["id"], mfa.c.last_step < step)
                                    .values(last_step=step))
                ok, how = done.rowcount == 1, "app"
        elif RECOVERY.match(code):
            hashes = list(row.recovery_json or [])
            digest = _hash(code)
            if digest in hashes:
                hashes.remove(digest)
                conn.execute(update(mfa).where(mfa.c.user_id == user["id"]).values(recovery_json=hashes))
                ok, how = True, "recovery"
    if not ok:
        THROTTLE.fail(key)
        audit.record(conn, None, user["email"], "mfa.failed", {})
        return False
    THROTTLE.clear(key)
    audit.record(conn, None, user["email"], "mfa.ok", {"method": how})
    return True


def regenerate(conn, user: dict, code: str) -> list[str]:
    """New recovery codes (the old ones stop working). Needs a current code from the app."""
    if not CODE.match((code or "").strip()):
        raise MfaError("Enter the current 6-digit code from your authenticator app.")
    if not verify(conn, user, code):
        raise MfaError("That code does not match.")
    codes = _new_recovery_codes()
    conn.execute(update(mfa).where(mfa.c.user_id == user["id"]).values(recovery_json=[_hash(c) for c in codes]))
    audit.record(conn, None, user["email"], "mfa.recovery_regenerated", {"recovery_codes": len(codes)})
    return codes


def disable(conn, user: dict, code: str) -> None:
    """Turn 2-step sign-in off. Needs a current app code or a recovery code."""
    if not enabled(conn, user["id"]):
        raise MfaError("2-step sign-in is not on for this account.")
    if not verify(conn, user, code):
        raise MfaError("That code does not match.")
    conn.execute(delete(mfa).where(mfa.c.user_id == user["id"]))
    audit.record(conn, None, user["email"], "mfa.disabled", {})


def qr_png(uri: str) -> bytes:
    """The otpauth:// URI as a PNG QR code (drawn locally; the secret never leaves the server)."""
    import io

    import segno
    buf = io.BytesIO()
    segno.make(uri, error="m").save(buf, kind="png", scale=5, border=2, dark="#0B1F2A", light="#FFFFFF")
    return buf.getvalue()
