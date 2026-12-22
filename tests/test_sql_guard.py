import pytest

from app.sql_guard import GuardError, guard


@pytest.mark.parametrize("sql", [
    "DROP TABLE loans",
    "UPDATE loans SET dpd = 0",
    "DELETE FROM payments",
    "INSERT INTO loans SELECT * FROM loans",
    "SELECT * FROM loans; DROP TABLE loans",
    "SELECT 1; SELECT 2",
    "SELECT * FROM secret_table",
    "SELECT * FROM loans /* harmless */ ; DELETE FROM loans -- trick",
    "SELECT * FROM loans -- comment\n; DROP TABLE customers",
    "CREATE TABLE x AS SELECT * FROM loans",
    "ALTER TABLE loans ADD COLUMN x INT",
    "WITH x AS (SELECT * FROM loans) DELETE FROM loans",
    "SELECT * FROM read_csv('C:/secrets.csv')",
    "SELECT * FROM information_schema.tables",
    "ATTACH 'other.db' AS o",
    "COPY loans TO 'out.csv'",
    "",
])
def test_blocks(sql):
    with pytest.raises(GuardError):
        guard(sql)


def test_allows_cte_and_adds_limit():
    r = guard("WITH od AS (SELECT loan_id, dpd FROM loans WHERE dpd > 0) SELECT COUNT(*) FROM od")
    assert r.tables == ["loans"]
    assert "LIMIT 200" in r.sql


def test_caps_large_limit():
    assert "LIMIT 200" in guard("SELECT * FROM loans LIMIT 100000").sql


def test_keeps_small_limit():
    assert "LIMIT 10" in guard("SELECT loan_id FROM loans ORDER BY dpd DESC LIMIT 10").sql


def test_string_literal_with_keyword_is_fine():
    assert guard("SELECT * FROM payments WHERE bounce_reason = 'drop table'").tables == ["payments"]


def test_join_tables_reported():
    r = guard("SELECT b.branch_name, COUNT(*) FROM loans l JOIN branches b ON l.branch_id = b.branch_id GROUP BY 1")
    assert r.tables == ["branches", "loans"]
