"""Sign-in for the online version: a person's name plus a shared access code.

How it works:
1. You choose an access code and store it as a hidden setting, SCM_ACCESS_CODE, on the
   hosting service. It is never in the code or on GitHub.
2. A visitor enters their name and the code. The server compares the code safely.
3. If it matches, the server gives the browser a signed "session" cookie. The signature
   means the cookie can't be edited, for example to change the name, without the server
   noticing.
4. Too many wrong codes from one address, and that address waits before trying again.

On your own laptop, with no SCM_ACCESS_CODE set, there's no sign-in at all.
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
MAX_FAILURES = 5
LOCKOUT_SECONDS = 15 * 60

# If no secret is set, a random one is made. Sessions then end when the server restarts.
_fallback_secret = secrets.token_hex(32)
_failures: dict[str, list[float]] = {}


def access_code() -> str:
    return os.getenv("SCM_ACCESS_CODE", "")


def sign_in_required() -> bool:
    return bool(access_code())


def _secret() -> bytes:
    return (os.getenv("SCM_SESSION_SECRET") or _fallback_secret).encode()


def clean_name(name: str) -> str | None:
    cleaned = " ".join(str(name or "").split())
    if not 2 <= len(cleaned) <= 60 or not cleaned.isprintable():
        return None
    return cleaned


def locked_out(client: str, now: float | None = None) -> bool:
    now = now or time.time()
    recent = [t for t in _failures.get(client, []) if now - t < LOCKOUT_SECONDS]
    _failures[client] = recent
    return len(recent) >= MAX_FAILURES


def check_code(client: str, code: str, now: float | None = None) -> bool:
    """Compare the code in constant time, so timing can't reveal how much was right."""
    ok = hmac.compare_digest(str(code or "").encode(), access_code().encode())
    if ok:
        _failures.pop(client, None)
    else:
        _failures.setdefault(client, []).append(now or time.time())
    return ok


def make_session(name: str, now: float | None = None) -> str:
    expires = int((now or time.time()) + SESSION_SECONDS)
    body = base64.urlsafe_b64encode(f"{name}|{expires}".encode()).decode()
    signature = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{signature}"


def read_session(token: str | None, now: float | None = None) -> str | None:
    """Return the signed-in name, or None if the cookie is missing, edited or expired."""
    if not token or "." not in token:
        return None
    body, signature = token.rsplit(".", 1)
    expected = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        name, expires = base64.urlsafe_b64decode(body.encode()).decode().rsplit("|", 1)
    except (ValueError, UnicodeDecodeError):
        return None
    if int(expires) < (now or time.time()):
        return None
    return name
