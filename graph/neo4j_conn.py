"""Create a Neo4j driver. Works around 'self-signed certificate in chain' on some Windows Pythons by
validating the server certificate against certifi's CA bundle instead of the OS store (still encrypted + verified)."""
from __future__ import annotations

import os


def make_driver(uri: str | None = None, user: str | None = None, password: str | None = None):
    import certifi
    import neo4j
    uri = uri or os.environ["NEO4J_URI"]
    auth = (user or os.environ["NEO4J_USER"], password or os.environ["NEO4J_PASSWORD"])
    if uri.startswith("neo4j+s://"):
        return neo4j.GraphDatabase.driver("neo4j://" + uri[len("neo4j+s://"):], auth=auth, encrypted=True,
                                          trusted_certificates=neo4j.TrustCustomCAs(certifi.where()))
    return neo4j.GraphDatabase.driver(uri, auth=auth)
