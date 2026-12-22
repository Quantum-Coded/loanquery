"""question -> schema retrieval -> LLM SQL -> AST guard -> execute -> audit. Shared by the API and the eval."""
from __future__ import annotations

import time

from app import audit
from app.db import run_query, sql_dialect
from app.llm import generate_sql
from app.sql_guard import GuardError, guard
from graph.schema_retriever import retrieve_schema


def answer_text(columns, rows) -> str:
    if not rows:
        return "No rows matched."
    if len(rows) == 1 and len(columns) == 1:
        return f"{columns[0]} = {rows[0][0]}"
    return f"{len(rows)} row(s) returned (showing up to 200). Columns: {', '.join(columns)}."


def ask(question: str, mode: str = "graph", sql_override: str | None = None, write_audit: bool = True) -> dict:
    t0 = time.perf_counter()
    sql, tables, status, detail = None, [], "error", None
    columns, rows = [], []
    try:
        ret = retrieve_schema(question, mode=mode)
        raw = sql_override if sql_override is not None else generate_sql(question, ret["schema"])
        sql = raw
        try:
            g = guard(raw, dialect=sql_dialect())
        except GuardError as e:
            status, detail = "blocked", str(e)
            raise
        sql, tables = g.sql, g.tables
        columns, rows = run_query(sql)
        status = "ok"
    except GuardError:
        pass
    except Exception as e:  # noqa: BLE001
        status, detail = "error", f"{type(e).__name__}: {e}"[:500]
    latency = int((time.perf_counter() - t0) * 1000)
    sha = audit.result_hash(columns, rows) if status == "ok" else None
    if write_audit:
        audit.write(question, tables, sql, status, len(rows) if status == "ok" else None, latency, sha, detail)
    return {"question": question, "sql": sql, "status": status, "detail": detail, "columns": columns, "rows": rows,
            "answer": answer_text(columns, rows) if status == "ok" else detail, "tables_used": tables,
            "latency_ms": latency, "result_sha256": sha, "mode": mode}
