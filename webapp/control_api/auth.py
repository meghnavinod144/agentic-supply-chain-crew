"""Sessions and sign-in protection.

After someone signs in, the server gives the browser a signed "session" cookie holding
their email and an expiry time. The signature (HMAC-SHA256 with a secret key) means the
cookie can't be edited, for example to become someone else, without the server noticing.

Too many failed sign-ins from one address, and that address waits before trying again.

Sign-in is on by default. SCM_REQUIRE_LOGIN=0 switches it off, which the tests use.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time

COOKIE = "scm_session"
SESSION_SECONDS = 8 * 60 * 60
MAX_FAILURES = 8
LOCKOUT_SECONDS = 15 * 60

# If no secret is set, a random one is made. Sessions then end when the server restarts.
_fallback_secret = secrets.token_hex(32)
_failures: dict[str, list[float]] = {}


def sign_in_required() -> bool:
    return os.getenv("SCM_REQUIRE_LOGIN", "1") != "0"


def _secret() -> bytes:
    return (os.getenv("SCM_SESSION_SECRET") or _fallback_secret).encode()


def locked_out(client: str, now: float | None = None) -> bool:
    now = now or time.time()
    recent = [t for t in _failures.get(client, []) if now - t < LOCKOUT_SECONDS]
    _failures[client] = recent
    return len(recent) >= MAX_FAILURES


def record_failure(client: str, now: float | None = None) -> None:
    _failures.setdefault(client, []).append(now or time.time())


def clear_failures(client: str) -> None:
    _failures.pop(client, None)


def make_session(email: str, now: float | None = None) -> str:
    expires = int((now or time.time()) + SESSION_SECONDS)
    body = base64.urlsafe_b64encode(f"{email}|{expires}".encode()).decode()
    signature = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{signature}"


def read_session(token: str | None, now: float | None = None) -> str | None:
    """Return the signed-in email, or None if the cookie is missing, edited or expired."""
    if not token or "." not in token:
        return None
    body, signature = token.rsplit(".", 1)
    expected = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        email, expires = base64.urlsafe_b64decode(body.encode()).decode().rsplit("|", 1)
        if int(expires) < (now or time.time()):
            return None
    except (ValueError, UnicodeDecodeError):
        return None
    return email
