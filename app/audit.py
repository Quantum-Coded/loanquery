"""Append-only audit log in a separate SQLite file (never in the queried database)."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT_PATH = Path(os.getenv("AUDIT_DB_PATH", ROOT / "data" / "out" / "audit.sqlite"))

DDL = """CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts_utc TEXT NOT NULL,
  question TEXT NOT NULL,
  tables_used TEXT,
  sql TEXT,
  status TEXT NOT NULL CHECK (status IN ('ok','blocked','error')),
  row_count INTEGER,
  latency_ms INTEGER,
  result_sha256 TEXT,
  detail TEXT
)"""


def result_hash(columns: list, rows: list) -> str:
    payload = json.dumps({"columns": columns, "rows": rows}, default=str, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _con(path: Path | None = None):
    p = Path(path or AUDIT_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p)
    con.execute(DDL)
    return con


def write(question, tables, sql, status, row_count, latency_ms, sha, detail=None, path=None) -> None:
    con = _con(path)
    with con:
        con.execute("INSERT INTO audit_log (ts_utc, question, tables_used, sql, status, row_count, latency_ms, result_sha256, detail) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (datetime.now(timezone.utc).isoformat(timespec="seconds"), question, ",".join(tables or []), sql,
                     status, row_count, latency_ms, sha, detail))
    con.close()


def recent(limit: int = 50, path=None) -> list[dict]:
    con = _con(path)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))]
    con.close()
    return rows
