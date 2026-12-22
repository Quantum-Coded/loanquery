"""Question -> compact schema string for the LLM prompt.

Step 1 (term matching, both backends): match the question's words against business terms + synonyms,
table names and column names in the data dictionary -> set of seed tables.
Step 2 (join paths): connect the seed tables via shortest JOINS_TO paths.
  - Neo4jBackend: Cypher shortestPath over (:Table)-[:JOINS_TO]-(:Table) in Neo4j (production path).
  - NetworkxBackend: OFFLINE DEV/TEST FALLBACK ONLY. Same graph built in memory from the YAML.
Modes: "graph" (retrieved subset) or "full_schema" (every table; the ablation baseline).
"""
from __future__ import annotations

import itertools
import os
import re
from typing import Protocol

import networkx as nx

from dictionary.loader import join_edges, load_dictionary

STOP = {"the", "a", "an", "of", "in", "by", "for", "and", "or", "to", "with", "how", "many", "what", "which",
        "is", "are", "list", "show", "per", "each", "all", "top", "count", "total", "number", "id", "date",
        "name", "type", "status", "amount", "inr", "who", "have", "has", "than", "more", "less", "from", "on"}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9+ ]", " ", s.lower().replace("_", " ").replace("-", " "))


def _contains(text: str, phrase: str) -> bool:
    phrase = _norm(phrase).strip()
    return bool(phrase) and re.search(rf"(?<![a-z0-9]){re.escape(phrase)}s?(?![a-z0-9])", text) is not None


def match_terms(question: str) -> dict:
    """Return {'tables': set, 'terms': [term names], 'columns': set('t.c')}."""
    d = load_dictionary()
    q = _norm(question)
    tables, terms, cols = set(), [], set()
    for bt in d["business_terms"]:
        if any(_contains(q, p) for p in [bt["term"], *bt.get("synonyms", [])]):
            terms.append(bt["term"])
            for tc in bt["maps_to"]:
                cols.add(tc)
                tables.add(tc.split(".")[0])
    for t, spec in d["tables"].items():
        singular = t[:-1] if t.endswith("s") else t
        if _contains(q, t) or _contains(q, singular):
            tables.add(t)
        for c in spec["columns"]:
            cn = c["name"]
            if cn in STOP or cn.endswith("_id"):
                continue
            words = _norm(cn).split()
            meaningful = [w for w in words if w not in STOP and w not in {"inr", "pct", "no"}]
            if meaningful and _contains(q, " ".join(meaningful)):
                cols.add(f"{t}.{cn}")
                tables.add(t)
    return {"tables": tables, "terms": terms, "columns": cols}


class JoinBackend(Protocol):
    name: str

    def shortest_path(self, a: str, b: str) -> list[str]: ...


class NetworkxBackend:
    """OFFLINE DEV/TEST FALLBACK. In-memory copy of the join graph from the YAML (no Neo4j needed)."""
    name = "networkx-offline-fallback"

    def __init__(self):
        self.g = nx.Graph()
        for a, b, on in join_edges():
            self.g.add_edge(a, b, on=on)

    def shortest_path(self, a, b):
        return nx.shortest_path(self.g, a, b)

    def edge_on(self, a, b):
        return self.g[a][b]["on"]


class Neo4jBackend:
    """Production backend: shortest JOINS_TO path in Neo4j (graph built by graph/build_graph.py)."""
    name = "neo4j"

    def __init__(self, uri=None, user=None, password=None):
        from neo4j import GraphDatabase
        self.driver = GraphDatabase.driver(uri or os.environ["NEO4J_URI"],
                                           auth=(user or os.environ["NEO4J_USER"], password or os.environ["NEO4J_PASSWORD"]))
        self._on = {}
        with self.driver.session() as s:
            for r in s.run("MATCH (a:Table)-[j:JOINS_TO]->(b:Table) RETURN a.name AS a, b.name AS b, j.on AS on"):
                self._on[frozenset((r["a"], r["b"]))] = r["on"]

    def shortest_path(self, a, b):
        q = ("MATCH (x:Table {name:$a}), (y:Table {name:$b}), p = shortestPath((x)-[:JOINS_TO*..6]-(y)) "
             "RETURN [n IN nodes(p) | n.name] AS names")
        with self.driver.session() as s:
            rec = s.run(q, a=a, b=b).single()
        if rec is None:
            raise nx.NetworkXNoPath(f"{a}->{b}")
        return rec["names"]

    def edge_on(self, a, b):
        return self._on[frozenset((a, b))]


def get_backend() -> JoinBackend:
    """Neo4j if NEO4J_URI is set and reachable, else the clearly-labelled offline fallback."""
    if os.getenv("NEO4J_URI") and os.getenv("SCHEMA_BACKEND", "neo4j") == "neo4j":
        try:
            return Neo4jBackend()
        except Exception as e:  # noqa: BLE001
            print(f"[schema_retriever] Neo4j unavailable ({e}); using networkx OFFLINE fallback")
    return NetworkxBackend()


def _table_block(t: str, highlight: set[str]) -> str:
    spec = load_dictionary()["tables"][t]
    cols = []
    for c in spec["columns"]:
        mark = "*" if f"{t}.{c['name']}" in highlight else ""
        cols.append(f"{c['name']}{mark} {c['type']} -- {c['description']}")
    return f"TABLE {t} ({spec['description']})\n  " + "\n  ".join(cols)


def retrieve_schema(question: str, mode: str = "graph", backend: JoinBackend | None = None) -> dict:
    d = load_dictionary()
    all_tables = list(d["tables"])
    m = match_terms(question)
    if mode == "full_schema":
        tables, joins = all_tables, [on for _, _, on in join_edges()]
    else:
        backend = backend or get_backend()
        seeds = sorted(m["tables"]) or ["loans"]
        tables, joins = set(seeds), set()
        for a, b in itertools.combinations(seeds, 2):
            try:
                path = backend.shortest_path(a, b)
            except Exception:  # noqa: BLE001
                continue
            tables.update(path)
            for x, y in zip(path, path[1:]):
                joins.add(backend.edge_on(x, y))
        # include direct FK joins among selected tables
        for x, y, on in join_edges():
            if x in tables and y in tables:
                joins.add(on)
        tables, joins = sorted(tables), sorted(joins)
    terms = [bt for bt in d["business_terms"] if bt["term"] in m["terms"]]
    parts = [_table_block(t, m["columns"]) for t in tables]
    parts.append("JOINS:\n  " + "\n  ".join(joins) if joins else "JOINS: (none)")
    if terms:
        parts.append("BUSINESS TERMS:\n  " + "\n  ".join(f"{t['term']}: {t['definition']}" for t in terms))
    parts.append(f"AS_OF_DATE: {d['dataset']['as_of_date']}")
    return {"schema": "\n\n".join(parts), "tables": list(tables), "terms": m["terms"], "mode": mode}
