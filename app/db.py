"""Query execution. DB_BACKEND=duckdb (local dev, read_only connection) or databricks (SQL warehouse)."""
from __future__ import annotations

import os
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DUCKDB_PATH = Path(os.getenv("DUCKDB_PATH", ROOT / "data" / "out" / "loanquery.duckdb"))


def _clean(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def run_query(sql: str) -> tuple[list[str], list[list]]:
    backend = os.getenv("DB_BACKEND", "duckdb").lower()
    if backend == "duckdb":
        import duckdb
        con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
        try:
            cur = con.execute(sql)
            cols = [d[0] for d in cur.description]
            rows = [[_clean(v) for v in r] for r in cur.fetchall()]
        finally:
            con.close()
        return cols, rows
    if backend == "databricks":
        import certifi
        from databricks import sql as dbsql  # pip install databricks-sql-connector
        host = (os.getenv("DATABRICKS_SERVER_HOSTNAME") or os.environ["DATABRICKS_HOST"]).replace("https://", "").rstrip("/")
        with dbsql.connect(server_hostname=host, http_path=os.environ["DATABRICKS_HTTP_PATH"],
                           access_token=os.environ["DATABRICKS_TOKEN"],
                           _tls_trusted_ca_file=certifi.where()) as conn, conn.cursor() as cur:
            cur.execute(f"USE {os.getenv('DATABRICKS_CATALOG', 'workspace')}.loanquery")
            cur.execute(sql)
            cols = [d[0] for d in cur.description]
            rows = [[_clean(v) for v in r] for r in cur.fetchall()]
        return cols, rows
    raise ValueError(f"unknown DB_BACKEND {backend}")


def sql_dialect() -> str:
    return "databricks" if os.getenv("DB_BACKEND", "duckdb").lower() == "databricks" else "duckdb"
