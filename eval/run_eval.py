"""Run the eval: each question through the full pipeline vs gold SQL on the same database.

Correct = same result set as gold (order-insensitive unless order_matters: true), after normalising
rows (floats rounded to 2 dp, column names ignored). Writes eval/results/<timestamp>.json.
Usage: python -m eval.run_eval --set test --mode graph
       python -m eval.run_eval --validate-gold   (checks every gold SQL runs and returns rows; no LLM)
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db import run_query  # noqa: E402
from app.llm import llm_configured  # noqa: E402
from app.pipeline import ask  # noqa: E402
from graph.schema_retriever import get_backend  # noqa: E402

SETS = {"test": ROOT / "eval" / "questions_test.yaml", "practice": ROOT / "eval" / "questions_practice.yaml"}


def norm_rows(rows, ordered=False):
    def cell(v):
        if isinstance(v, float):
            return round(v, 2)
        if isinstance(v, int) and not isinstance(v, bool):
            return round(float(v), 2)
        return v
    out = [tuple(cell(v) for v in r) for r in rows]
    return out if ordered else sorted(out, key=lambda r: tuple(str(x) for x in r))


def load(set_name):
    return yaml.safe_load(SETS[set_name].read_text(encoding="utf-8"))["questions"]


def validate_gold() -> int:
    bad = 0
    for s in SETS:
        qs = load(s)
        empty = 0
        for q in qs:
            try:
                _, rows = run_query(q["sql"])
                if not rows or rows == [[None]] or rows == [[0]]:
                    empty += 1
                    print(f"  EMPTY/ZERO {q['id']}: {q['question']}")
            except Exception as e:  # noqa: BLE001
                bad += 1
                print(f"  FAIL {q['id']}: {e}")
        print(f"{s}: {len(qs)} gold queries, {len(qs) - bad} ran, {empty} empty/zero")
    return bad


def main():
    load_dotenv()
    if os.getenv("ENV_FILE"):  # e.g. credentials kept outside the repo
        load_dotenv(os.getenv("ENV_FILE"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=list(SETS), default="test")
    ap.add_argument("--mode", choices=["graph", "full_schema"], default="graph")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--validate-gold", action="store_true")
    a = ap.parse_args()
    if a.validate_gold:
        sys.exit(1 if validate_gold() else 0)
    if not llm_configured():
        sys.exit("No LLM configured. Set LLM_PROVIDER=groq|gemini|ollama (+ API key for groq/gemini) in .env. "
                 "No accuracy is reported without a real run.")
    import os
    qs = load(a.set)[: a.limit or None]
    results = []
    for q in qs:
        _, gold = run_query(q["sql"])
        r = ask(q["question"], mode=a.mode, write_audit=False)
        ordered = bool(q.get("order_matters"))
        correct = r["status"] == "ok" and norm_rows(r["rows"], ordered) == norm_rows(gold, ordered)
        results.append({"id": q["id"], "question": q["question"], "gold_sql": q["sql"], "pred_sql": r["sql"],
                        "status": r["status"], "detail": r["detail"], "correct": correct, "latency_ms": r["latency_ms"],
                        "pred_rows_sample": r["rows"][:5], "gold_rows_sample": gold[:5]})
        print(f"{q['id']} {'OK ' if correct else 'BAD'} {r['status']:7s} {r['latency_ms']}ms  {q['question'][:60]}")
    n = len(results)
    summary = {"set": a.set, "mode": a.mode, "n": n, "correct": sum(r["correct"] for r in results),
               "accuracy": round(sum(r["correct"] for r in results) / n, 4) if n else None,
               "median_latency_ms": statistics.median(r["latency_ms"] for r in results) if n else None,
               "blocked": sum(r["status"] == "blocked" for r in results),
               "errors": sum(r["status"] == "error" for r in results),
               "llm_provider": os.getenv("LLM_PROVIDER"), "llm_model": os.getenv("LLM_MODEL"),
               "db_backend": os.getenv("DB_BACKEND", "duckdb"), "schema_backend": (get_backend().name if a.mode == "graph" else "full_schema (no retrieval)"), "timestamp": datetime.now().isoformat(timespec="seconds"),
               "dataset": "SYNTHETIC (not Mahindra Finance data)"}
    out_dir = ROOT / "eval" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{datetime.now():%Y%m%d_%H%M%S}_{a.set}_{a.mode}.json"
    path.write_text(json.dumps({"summary": summary, "failures": [r for r in results if not r["correct"]],
                                "results": results}, indent=2, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print("written:", path)


if __name__ == "__main__":
    main()
