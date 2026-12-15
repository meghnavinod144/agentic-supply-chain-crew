"""User accounts: create an account with name, email and password, then sign in.

Passwords are never stored. Only a scrypt "hash" is kept: a scrambled fingerprint that
can check a password but can't be turned back into it. Each password gets its own random
"salt", so two people with the same password still get different hashes.

Accounts live in their own database file (SCM_ACCOUNTS_DB), separate from the sample
factory, so resetting the factory never deletes anyone's account.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 10
SCRYPT = {"n": 2**14, "r": 8, "p": 1}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    full_name     TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('owner', 'member')),
    created_at    TEXT NOT NULL
);
"""


class AccountError(ValueError):
    """The details can't be used. The message is safe to show to the person."""


def _path() -> str:
    return os.getenv("SCM_ACCOUNTS_DB", str(ROOT / "data" / "accounts.db"))


def _connect() -> sqlite3.Connection:
    path = _path()
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${salt.hex()}${digest.hex()}"


def password_matches(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, expected = stored.split("$")
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), dklen=32,
                                n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), expected)


# Checked against when an email isn't registered, so a wrong email takes as long as a wrong
# password. Otherwise the timing would reveal which emails have accounts.
_DECOY = hash_password(secrets.token_hex(16))


def clean_email(email: str) -> str:
    cleaned = str(email or "").strip().lower()
    if len(cleaned) > 254 or not EMAIL.match(cleaned):
        raise AccountError("Enter a valid email address.")
    return cleaned


def clean_name(name: str) -> str:
    cleaned = " ".join(str(name or "").split())
    if not 2 <= len(cleaned) <= 60 or not cleaned.isprintable():
        raise AccountError("Enter your name (2 to 60 characters).")
    return cleaned


def check_password_rules(password: str, email: str) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise AccountError(f"Use at least {MIN_PASSWORD} characters for your password.")
    if len(password) > 200:
        raise AccountError("That password is too long.")
    if password.lower() == email.lower() or len(set(password)) < 4:
        raise AccountError("Choose a password that's harder to guess.")


def create_account(name: str, email: str, password: str) -> dict:
    """Create an account. The first account becomes the owner."""
    full_name, address = clean_name(name), clean_email(email)
    check_password_rules(password, address)
    with _connect() as conn:
        role = "owner" if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0 \
            else "member"
        try:
            conn.execute(
                "INSERT INTO users (email, full_name, password_hash, role, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (address, full_name, hash_password(password), role,
                 datetime.now().isoformat(timespec="seconds")),
            )
        except sqlite3.IntegrityError as exc:
            raise AccountError("An account with that email already exists. Sign in instead.") \
                from exc
    return {"email": address, "name": full_name, "role": role}


def sign_in(email: str, password: str) -> dict | None:
    """Return the account if the email and password match, otherwise None."""
    try:
        address = clean_email(email)
    except AccountError:
        password_matches(str(password or ""), _DECOY)
        return None
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (address,)).fetchone()
    if row is None:
        password_matches(str(password or ""), _DECOY)
        return None
    if not password_matches(str(password or ""), row["password_hash"]):
        return None
    return {"email": row["email"], "name": row["full_name"], "role": row["role"]}


def find(email: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    return None if row is None else {"email": row["email"], "name": row["full_name"],
                                     "role": row["role"]}
