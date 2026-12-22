# LoanQuery: interview notes

Every part of the project, why it was chosen, its limits, and likely questions. Data is **synthetic**; nothing here is Mahindra Finance data.

## The parts

| Part | What it does | Why this choice | Limits |
|---|---|---|---|
| `data/generate.py` | Seeded (42) generator for 12 NBFC tables: customers, KYC, loans, EMIs, payments, collections, etc. | Real loan data is confidential (RBI rules, DPDP Act 2023). A seeded generator gives reproducible data with known edge cases (late EMIs, NACH bounces, expired KYC, NPA). | Distributions are hand-picked, not calibrated to real portfolios. Rules are simplified (e.g. NPA = DPD > 90 at loan level). |
| `dictionary/data_dictionary.yaml` | One file describing every table, column, type, PK/FK, PII flag and business term. | One source of truth feeds the generator column order, the Neo4j graph, the guard's table allowlist, the prompt and the Excel export. A test fails if the generated tables drift from it. | Business terms are matched by keyword; synonyms must be maintained by hand. |
| `dictionary/export_excel.py` | Formatted xlsx: Tables, Columns (PII in red), Joins, Business Terms. | Auditors and business users read Excel, not YAML. | Export only; edits must go back into the YAML. |
| `graph/build_graph.py` | Loads the dictionary into Neo4j: `Table`, `Column`, `BusinessTerm`; `HAS_COLUMN`, `JOINS_TO {on}`, `MEANS`. | Join paths are a graph problem. Cypher `shortestPath` finds the bridge tables between two tables the question mentions. | Not yet run against a cloud Neo4j instance (pending credentials). |
| `graph/schema_retriever.py` | Question -> matched terms/tables -> shortest join paths -> compact schema text. Two backends behind one interface: Neo4j and an in-memory networkx fallback (offline dev/tests only). Plus `full_schema` mode for the ablation. | Smaller prompt = less for the LLM to get wrong, and the same code can be measured against "send everything". | Keyword matching misses paraphrases with no shared words. |
| `app/sql_guard.py` | sqlglot AST check: one statement, SELECT/CTE only, no DDL/DML node anywhere, only known tables, no file-reading table functions, LIMIT enforced (max 200). | The LLM is untrusted input. Parsing sees the real structure; keyword filters do not. | Guard is one layer. The DB connection is also read-only (DuckDB `read_only=True`; Databricks SELECT-only grants). |
| `app/audit.py` | Every request -> SQLite row: time, question, tables, SQL, status, rows, latency, SHA-256 of the result. | Regulated lenders must show who asked what and what data came back. The hash proves a result was not altered later. | Single-node SQLite; no user identity yet (no auth). |
| `eval/` | 60 held-out test questions + 15 practice, each with gold SQL; `run_eval.py` compares result sets. | Accuracy must come from a measured run, not a claim. | 60 questions is small; gold SQL written by one person. |
| `databricks/load_delta.py` | PySpark notebook: CSV -> 12 Delta tables + SELECT-only grants. | Matches the target stack (Databricks/Delta/Unity Catalog). | Written, not yet run on a workspace. |

## Likely questions

1. **Why a graph for schema retrieval instead of sending the full schema?**
   With 12 tables the full schema fits in a prompt, but real lenders have hundreds. Sending only the relevant tables plus the join path shortens the prompt and removes distracting tables. The `full_schema` mode exists so the claim is measured, not assumed: `run_eval.py --mode graph` vs `--mode full_schema` on the same questions.

2. **Why Neo4j and not just a Python dict of joins?**
   For 12 tables a dict works, which is why the networkx fallback exists. Neo4j earns its place as the metadata grows: lineage, owners, PII tags and term definitions become queryable with Cypher, and shortest paths come built in.

3. **Why an AST guard instead of keyword matching?**
   Keyword filters fail both ways. They miss `SELECT 1; DROP TABLE x` hidden behind comments or odd spacing, and they block safe queries like `WHERE bounce_reason = 'drop table'`. sqlglot parses the SQL into a tree; I check the node types, so a string literal is a literal and a second statement is a second statement. Tests cover DROP, UPDATE, stacked statements, comment tricks, unknown tables, `read_csv`, and allow CTEs.

4. **What if the guard has a bug?**
   Defence in depth: the DuckDB connection is opened `read_only=True`, and on Databricks the service principal only has SELECT grants. The guard stops bad SQL early and logs it as `blocked`.

5. **How is accuracy measured?**
   Execution match: run the gold SQL and the generated SQL on the same database and compare result sets, order-insensitive unless the question says order matters, floats rounded to 2 dp, column names ignored. This is stricter than "looks right" and looser than exact SQL text match (two correct queries can be written differently).

6. **How do you avoid overfitting the eval?**
   The 60 test questions and gold SQL were written before any prompt tuning, and the file header says never to tune on them. Prompt changes are allowed only from the 15 practice questions.

7. **Why synthetic data?**
   Real borrower data is confidential and covered by RBI guidelines and the DPDP Act. Synthetic data with a fixed seed is reproducible: anyone can regenerate the exact same tables and re-run the eval.

8. **What does the audit log store and why the hash?**
   Timestamp, question, tables used, final SQL, status (ok/blocked/error), row count, latency, SHA-256 of the returned result. If someone later disputes a number, re-running the logged SQL and comparing the hash shows whether the data changed.

9. **Why enforce LIMIT?**
   Caps cost and accidental bulk export of PII. Aggregates are unaffected; detail queries are capped at 200 rows.

10. **Why DuckDB locally and Databricks in production?**
    DuckDB runs in-process with no server, so tests and the eval run on a laptop in seconds. Databricks is the target warehouse (Delta tables, Unity Catalog grants). The gold SQL is kept ANSI-style so it runs on both; the guard uses the matching sqlglot dialect.

11. **Why can the LLM be local (Ollama)?**
    No data leaves the machine and no API key is needed to reproduce the eval. Groq or Gemini can be switched in via `.env` for a larger model.

12. **What are the main failure modes?**
    Wrong filter value (e.g. `'NPA'` vs `'npa'`), wrong grain (counting EMIs instead of loans), missing join, and paraphrases the keyword matcher does not catch. The eval JSON lists every failure with gold and predicted SQL so these can be grouped.

13. **How would you handle PII?**
    PII columns are flagged in the dictionary. Next step: mask or drop flagged columns in the retriever so the LLM never sees them, and add column-level masking in Unity Catalog.

14. **What would you do next?**
    Run on Databricks + Neo4j Aura, add user identity to the audit log, add embedding-based term matching for paraphrases, and grow the test set with questions from real audit checklists.
