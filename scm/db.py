"""Opens the supply chain database and creates its tables."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def default_path() -> str:
    """Use SCM_DB_PATH if it is set, so tests and demos can use a separate database."""
    return os.getenv("SCM_DB_PATH", str(ROOT / "data" / "scm.db"))


def connect(path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or default_path())
    conn.row_factory = sqlite3.Row  # lets code use row["qty"] instead of row[3]
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite ignores foreign keys unless told
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
