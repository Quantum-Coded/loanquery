"""Load the data dictionary (single source of truth) and expose helpers."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

DICT_PATH = Path(__file__).resolve().parent / "data_dictionary.yaml"


@lru_cache(maxsize=1)
def load_dictionary(path: str | None = None) -> dict:
    return yaml.safe_load(Path(path or DICT_PATH).read_text(encoding="utf-8"))


def table_names() -> list[str]:
    return list(load_dictionary()["tables"])


def join_edges() -> list[tuple[str, str, str]]:
    """(from_table, to_table, on_clause) for every FK in the dictionary."""
    edges = []
    for t, spec in load_dictionary()["tables"].items():
        for fk in spec.get("foreign_keys", []):
            rt, rc = fk["references"].split(".")
            edges.append((t, rt, f"{t}.{fk['column']} = {rt}.{rc}"))
    return edges
