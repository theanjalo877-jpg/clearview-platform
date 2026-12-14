"""Passwords (scrypt) and a small in-process sign-in throttle."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

N, R, P = 2**14, 8, 1


def hash_password(password: str) -> str:
    if len(password) < 10:
        raise ValueError("Use at least 10 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        hashlib.scrypt(b"x", salt=b"0" * 16, n=N, r=R, p=P, dklen=32)  # same work either way
        return False
    try:
        _, n, r, p, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got, base64.b64decode(digest))
    except Exception:
        return False


class Throttle:
    """At most `limit` failed attempts per key within `window` seconds."""

    def __init__(self, limit: int = 5, window: int = 900, max_keys: int = 10_000):
        self.limit, self.window, self.fails, self.max_keys = limit, window, {}, max_keys

    def blocked(self, key: str) -> bool:
        stamps = [t for t in self.fails.get(key, []) if time.time() - t < self.window]
        self.fails[key] = stamps
        return len(stamps) >= self.limit

    def fail(self, key: str) -> None:
        if len(self.fails) > self.max_keys:   # keep memory bounded when many addresses are tried
            cutoff = time.time() - self.window
            self.fails = {k: v for k, v in self.fails.items() if v and v[-1] >= cutoff}
        self.fails.setdefault(key, []).append(time.time())

    def clear(self, key: str) -> None:
        self.fails.pop(key, None)


THROTTLE = Throttle()
