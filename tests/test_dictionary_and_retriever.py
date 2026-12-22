import duckdb
import pytest

from app.db import DUCKDB_PATH
from dictionary.loader import join_edges, load_dictionary
from graph.schema_retriever import NetworkxBackend, match_terms, retrieve_schema


@pytest.fixture(scope="module")
def con():
    if not DUCKDB_PATH.exists():
        pytest.skip("run python data/generate.py first")
    c = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    yield c
    c.close()


def test_twelve_tables():
    assert len(load_dictionary()["tables"]) == 12


def test_generated_columns_match_dictionary_exactly(con):
    for t, spec in load_dictionary()["tables"].items():
        db_cols = [r[0] for r in con.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ? ORDER BY ordinal_position", [t]).fetchall()]
        assert db_cols == [c["name"] for c in spec["columns"]], t


def test_foreign_keys_valid(con):
    for t, rt, on in join_edges():
        col = on.split(" = ")[0].split(".")[1]
        rcol = on.split(" = ")[1].split(".")[1]
        orphans = con.execute(f"SELECT COUNT(*) FROM {t} WHERE {col} IS NOT NULL AND {col} NOT IN (SELECT {rcol} FROM {rt})").fetchone()[0]
        assert orphans == 0, on


def test_business_terms_point_to_real_columns():
    d = load_dictionary()
    for bt in d["business_terms"]:
        for tc in bt["maps_to"]:
            t, c = tc.split(".")
            assert c in [x["name"] for x in d["tables"][t]["columns"]], tc


def test_term_matching():
    m = match_terms("How many NACH bounces happened per branch?")
    assert "bounce" in m["terms"] and "payments" in m["tables"]


def test_graph_mode_adds_join_path():
    r = retrieve_schema("NACH bounce count by branch region", mode="graph", backend=NetworkxBackend())
    assert {"payments", "branches"} <= set(r["tables"])
    assert len(r["tables"]) < 12


def test_full_schema_mode():
    assert len(retrieve_schema("anything", mode="full_schema")["tables"]) == 12
