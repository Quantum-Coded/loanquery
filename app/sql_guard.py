"""AST-based SQL guard (sqlglot). Rejects anything that is not a single read-only SELECT over known tables.

Why AST and not keyword matching: keywords miss comment tricks ("DR/**/OP"), string literals cause false
positives ("WHERE note = 'drop'"), and stacked statements hide after ';'. Parsing gives the real tree.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

from dictionary.loader import table_names

MAX_LIMIT = 200
FORBIDDEN = tuple(getattr(exp, n) for n in [
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "Merge", "Command", "TruncateTable",
    "Grant", "Revoke", "Copy", "Use", "Set", "Pragma", "Attach", "Detach", "Transaction", "Commit", "Rollback",
    "LoadData", "Describe",
] if hasattr(exp, n))
FORBIDDEN_FUNCS = {"read_csv", "read_csv_auto", "read_parquet", "read_json", "read_json_auto", "glob",
                   "read_text", "read_blob", "query", "query_table", "sniff_csv"}


class GuardError(ValueError):
    pass


@dataclass
class GuardResult:
    sql: str
    tables: list[str] = field(default_factory=list)


def guard(sql: str, dialect: str = "duckdb", allowed: set[str] | None = None, max_limit: int = MAX_LIMIT) -> GuardResult:
    allowed = allowed or set(table_names())
    sql = (sql or "").strip().strip(";").strip()
    if not sql:
        raise GuardError("empty SQL")
    try:
        stmts = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except sqlglot.errors.ParseError as e:
        raise GuardError(f"unparseable SQL: {str(e).splitlines()[0]}") from e
    if len(stmts) != 1:
        raise GuardError(f"exactly one statement allowed, got {len(stmts)}")
    tree = stmts[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise GuardError(f"only SELECT allowed, got {type(tree).__name__}")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN):
            raise GuardError(f"forbidden operation in tree: {type(node).__name__}")
        if isinstance(node, exp.Anonymous) and str(node.name).lower() in FORBIDDEN_FUNCS:
            raise GuardError(f"forbidden function: {node.name}")
        if isinstance(node, exp.Func) and node.sql_name().lower() in FORBIDDEN_FUNCS:
            raise GuardError(f"forbidden function: {node.sql_name()}")
    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    used = set()
    for t in tree.find_all(exp.Table):
        if not t.name:  # table function e.g. read_csv('x')
            raise GuardError("table functions are not allowed")
        if t.args.get("db") or t.args.get("catalog"):
            # allow schema-qualified names only for the loanquery schema (Databricks)
            if (t.db or "").lower() not in {"loanquery", "main"}:
                raise GuardError(f"schema not allowed: {t.db}")
        name = t.name.lower()
        if name in cte_names:
            continue
        if name not in allowed:
            raise GuardError(f"unknown table: {t.name}")
        used.add(name)
    if not used:
        raise GuardError("query must read at least one known table")
    # enforce LIMIT on the outermost query
    limit = tree.args.get("limit")
    if limit is None:
        tree = tree.limit(max_limit)
    else:
        try:
            n = int(limit.expression.this)
        except (AttributeError, TypeError, ValueError):
            raise GuardError("LIMIT must be a literal integer") from None
        if n > max_limit:
            tree = tree.limit(max_limit)
    return GuardResult(sql=tree.sql(dialect=dialect), tables=sorted(used))
