"""Shared by the crew's tools: read-only database access and the factory's current date."""
from __future__ import annotations

import os
import sqlite3

from scm.db import connect
from scm.seed import SCENARIO_TODAY


def current_date() -> str:
    """The factory's "today". The sample story is fixed, so its dates never go stale."""
    return os.getenv("SCM_TODAY", SCENARIO_TODAY)


def read_only_connection() -> sqlite3.Connection:
    conn = connect()
    conn.execute("PRAGMA query_only = ON")  # any attempt to change data now fails
    return conn


def material_exists(conn: sqlite3.Connection, material_id: str) -> bool:
    row = conn.execute("SELECT 1 FROM materials WHERE id = ?", (material_id,)).fetchone()
    return row is not None


def unknown_material(conn: sqlite3.Connection, material_id: str) -> dict:
    """People say "steel", not "M-STEEL", so the error tells the agent which ids it can use."""
    known = {row[0]: row[1] for row in conn.execute("SELECT id, name FROM materials ORDER BY id")}
    return {"error": f"Unknown material: {material_id}. Try again with one of these ids.",
            "materials": known}
