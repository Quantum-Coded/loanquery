"""Load the data dictionary into Neo4j.

Nodes: (:Table {name, description}), (:Column {id, name, type, description, pii}), (:BusinessTerm {name, definition, synonyms})
Edges: (Table)-[:HAS_COLUMN]->(Column), (Table)-[:JOINS_TO {on}]->(Table), (BusinessTerm)-[:MEANS]->(Column)
Needs NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD in .env (e.g. a free Neo4j AuraDB instance).
Run: python -m graph.build_graph
"""
from __future__ import annotations

import os

from dotenv import load_dotenv

from dictionary.loader import join_edges, load_dictionary


def build(driver) -> dict:
    d = load_dictionary()
    with driver.session() as s:
        s.run("MATCH (n) WHERE n:Table OR n:Column OR n:BusinessTerm DETACH DELETE n")
        s.run("CREATE CONSTRAINT table_name IF NOT EXISTS FOR (t:Table) REQUIRE t.name IS UNIQUE")
        s.run("CREATE CONSTRAINT column_id IF NOT EXISTS FOR (c:Column) REQUIRE c.id IS UNIQUE")
        for t, spec in d["tables"].items():
            s.run("MERGE (t:Table {name:$t}) SET t.description=$desc, t.primary_key=$pk",
                  t=t, desc=spec["description"], pk=spec["primary_key"])
            s.run("""UNWIND $cols AS c
                     MATCH (t:Table {name:$t})
                     MERGE (col:Column {id: $t + '.' + c.name})
                     SET col.name=c.name, col.type=c.type, col.description=c.description, col.pii=c.pii, col.table=$t
                     MERGE (t)-[:HAS_COLUMN]->(col)""", t=t, cols=spec["columns"])
        for a, b, on in join_edges():
            s.run("MATCH (a:Table {name:$a}), (b:Table {name:$b}) MERGE (a)-[j:JOINS_TO]->(b) SET j.on=$on", a=a, b=b, on=on)
        for bt in d["business_terms"]:
            s.run("""MERGE (b:BusinessTerm {name:$n}) SET b.definition=$definition, b.synonyms=$syn
                     WITH b UNWIND $cols AS cid MATCH (c:Column {id: cid}) MERGE (b)-[:MEANS]->(c)""",
                  n=bt["term"], syn=bt.get("synonyms", []), cols=bt["maps_to"], definition=bt["definition"])
        counts = s.run("""MATCH (t:Table) WITH count(t) AS tables
                          MATCH (c:Column) WITH tables, count(c) AS columns
                          MATCH (b:BusinessTerm) WITH tables, columns, count(b) AS terms
                          MATCH ()-[j:JOINS_TO]->() RETURN tables, columns, terms, count(j) AS joins""").single()
    return dict(counts)


if __name__ == "__main__":
    load_dotenv()
    from neo4j import GraphDatabase
    drv = GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"]))
    print("Loaded into Neo4j:", build(drv))
    drv.close()
