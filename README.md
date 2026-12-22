# LoanQuery: Talk to Loan Data

![Python](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![Neo4j](https://img.shields.io/badge/Neo4j-graph%20metadata-4581C3?logo=neo4j&logoColor=white)
![Databricks](https://img.shields.io/badge/Databricks-Delta-FF3621?logo=databricks&logoColor=white)
![PySpark](https://img.shields.io/badge/PySpark-ETL-E25A1C?logo=apachespark&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-local%20dev-FFF000?logo=duckdb&logoColor=black)
![sqlglot](https://img.shields.io/badge/sqlglot-AST%20guard-555555)

> **SYNTHETIC DATA ONLY. This is NOT Mahindra Finance data and contains no real customers.**
> Every row is produced by `data/generate.py` with a fixed seed (42) for a fictional Indian vehicle-finance NBFC.
> Names, PAN-format IDs, phone numbers and registration numbers are random strings.

## TL;DR

Ask audit and regulatory questions about loan data in plain English ("How many NPA loans does each region have?").
LoanQuery finds the relevant tables through a **Neo4j metadata graph**, asks an **LLM** to write SQL, checks that SQL with a
**sqlglot AST guard** (read-only, one statement, known tables, row limit), runs it on **DuckDB** (local) or **Databricks** (Delta),
and writes every request to an **audit log** with a SHA-256 hash of the result. A 60-question held-out **eval** measures accuracy
by comparing result sets with hand-written gold SQL.

---

## Contents
1. [Architecture](#architecture)
2. [Data model (12 tables)](#data-model-12-tables)
3. [Metadata graph](#metadata-graph-neo4j)
4. [Tech stack](#tech-stack)
5. [SQL guard](#sql-guard)
6. [Audit log](#audit-log)
7. [Data dictionary and Excel export](#data-dictionary-and-excel-export)
8. [Evaluation](#evaluation)
9. [Quickstart](#quickstart-windows-powershell)
10. [Configuration](#configuration-envexample)
11. [Repo tree](#repo-tree)
12. [Status](#status-honest)
13. [Limitations](#limitations)

---

## Architecture

```mermaid
sequenceDiagram
    actor U as User / Auditor
    participant API as FastAPI (/ask)
    participant R as Schema retriever
    participant G as Neo4j graph<br/>(networkx offline fallback)
    participant L as LLM (Ollama / Groq / Gemini)
    participant S as sqlglot AST guard
    participant D as DuckDB (dev) / Databricks (prod)
    participant A as Audit log (SQLite)
    U->>API: POST /ask {question}
    API->>R: question
    R->>R: match business terms, tables, columns (data dictionary)
    R->>G: shortestPath JOINS_TO between matched tables
    G-->>R: bridge tables + join conditions
    R-->>API: compact schema text
    API->>L: system rules + schema + question
    L-->>API: SQL
    API->>S: SQL
    alt unsafe (DDL/DML, multi-statement, unknown table, file read)
        S-->>API: blocked + reason
    else safe
        S-->>API: SQL with LIMIT enforced
        API->>D: execute (read-only connection)
        D-->>API: rows
    end
    API->>A: ts, question, tables, SQL, status, row_count, latency_ms, sha256(result)
    API-->>U: sql, rows, short answer, tables_used
```

## Data model (12 tables)

Row counts from the seed-42 run of `python data/generate.py`:

| Table | Rows | Table | Rows |
|---|---:|---|---:|
| branches | 62 | applications | 7,500 |
| employees | 372 | loans | 5,882 |
| dealers | 124 | emi_schedule | 100,192 |
| products | 8 | payments | 109,919 |
| customers | 5,000 | collection_contacts | 1,798 |
| kyc_records | 10,052 | vehicles | 7,500 |

Built-in cases: on-time, late and overdue EMIs; NACH bounces (insufficient funds, mandate cancelled, ...); expired and pending KYC;
DPD buckets `0`, `1-30`, `31-60`, `61-90`, `90+`; NPA loans (DPD > 90); tractor, SUV, two-wheeler and commercial vehicle products across 10 Indian states. As-of date: 2026-12-01.

```mermaid
erDiagram
    branches ||--o{ employees : employs
    branches ||--o{ dealers : manages
    branches ||--o{ applications : processes
    branches ||--o{ loans : services
    customers ||--o{ kyc_records : has
    customers ||--o{ applications : submits
    customers ||--o{ loans : borrows
    products ||--o{ applications : "applied for"
    products ||--o{ loans : "product of"
    dealers ||--o{ applications : sources
    employees ||--o{ applications : "sales officer"
    vehicles ||--o{ applications : "to finance"
    vehicles ||--o{ loans : hypothecated
    applications ||--o| loans : "becomes"
    loans ||--o{ emi_schedule : "instalments"
    loans ||--o{ payments : "paid by"
    emi_schedule ||--o{ payments : "attempts"
    loans ||--o{ collection_contacts : "followed up"
    employees ||--o{ collection_contacts : "collection agent"

    branches {
        int branch_id PK
        string branch_name
        string city
        string state
        string region
        date opened_date
    }
    employees {
        int employee_id PK
        int branch_id FK
        string full_name
        string role
        date join_date
    }
    dealers {
        int dealer_id PK
        string dealer_name
        int branch_id FK
        string city
        string state
        string vehicle_category
    }
    products {
        int product_id PK
        string product_name
        string vehicle_type
        double interest_rate_pct
        int max_tenure_months
    }
    customers {
        int customer_id PK
        string full_name
        string phone
        string pan_number
        date date_of_birth
        string gender
        string city
        string state
        string occupation
        double annual_income_inr
        date created_date
    }
    kyc_records {
        int kyc_id PK
        int customer_id FK
        string document_type
        date verified_date
        date expiry_date
        string kyc_status
    }
    vehicles {
        int vehicle_id PK
        string vehicle_type
        string make
        string model
        string registration_number
        int manufacture_year
        double ex_showroom_price_inr
    }
    applications {
        int application_id PK
        int customer_id FK
        int product_id FK
        int dealer_id FK
        int branch_id FK
        int employee_id FK
        int vehicle_id FK
        date application_date
        double requested_amount_inr
        string status
        string rejection_reason
    }
    loans {
        int loan_id PK
        int application_id FK
        int customer_id FK
        int product_id FK
        int branch_id FK
        int vehicle_id FK
        date disbursement_date
        double principal_inr
        double interest_rate_pct
        int tenure_months
        double emi_amount_inr
        double outstanding_principal_inr
        int dpd
        string dpd_bucket
        string loan_status
    }
    emi_schedule {
        int emi_id PK
        int loan_id FK
        int installment_no
        date due_date
        double emi_amount_inr
        string status
        date paid_date
    }
    payments {
        int payment_id PK
        int loan_id FK
        int emi_id FK
        date payment_date
        double amount_inr
        string payment_mode
        string payment_status
        string bounce_reason
    }
    collection_contacts {
        int contact_id PK
        int loan_id FK
        int employee_id FK
        date contact_date
        string contact_type
        string outcome
        double promised_amount_inr
    }
```

## Metadata graph (Neo4j)

`graph/build_graph.py` loads `dictionary/data_dictionary.yaml` into Neo4j:

```mermaid
graph LR
    BT["(:BusinessTerm)<br/>name: 'NPA'<br/>definition, synonyms"] -- MEANS --> C1["(:Column)<br/>loans.loan_status"]
    BT -- MEANS --> C2["(:Column)<br/>loans.dpd"]
    T1["(:Table) loans"] -- HAS_COLUMN --> C1
    T1 -- HAS_COLUMN --> C2
    T1 -- "JOINS_TO {on: loans.branch_id = branches.branch_id}" --> T2["(:Table) branches"]
    T3["(:Table) payments"] -- "JOINS_TO {on: payments.loan_id = loans.loan_id}" --> T1
```

Retrieval for "NACH bounces by branch region":
1. Term match: `bounce` -> `payments.payment_status`; `branch` -> `branches.region`.
2. Cypher `shortestPath((payments)-[:JOINS_TO*..6]-(branches))` -> `payments - loans - branches`. `loans` is added as the bridge table.
3. Only those tables, their join conditions and the matched term definitions go into the prompt.

`full_schema` mode skips steps 1-2 and sends all 12 tables. It is the baseline for the ablation.
The `networkx` backend builds the same graph in memory from the YAML. It exists **only for offline development and tests** and is labelled as such in code.

## Tech stack

| Tool | Role | Why chosen |
|---|---|---|
| Python 3.10 | Everything | One language from data generation to API to eval |
| FastAPI | `POST /ask`, `GET /audit`, static UI | Typed request models, auto OpenAPI docs at `/docs` |
| Neo4j (Cypher) | Metadata graph: tables, columns, business terms, joins | Join paths are graph paths; `shortestPath` is built in |
| networkx | Offline fallback for the same graph | Tests and the eval run without a cloud database |
| sqlglot | AST-based SQL guard, dialect-aware output | Parses SQL into a tree, so checks see real structure, not text |
| DuckDB | Local analytical database (`read_only=True`) | In-process, no server, fast on 100k+ row tables |
| Databricks + Delta Lake | Production warehouse, Unity Catalog grants | Target platform; SELECT-only grants as a second safety layer |
| PySpark | CSV -> Delta load notebook | Native Databricks ETL |
| Ollama (qwen3:8b) / Groq / Gemini | SQL generation via plain `httpx` REST | Local model needs no key and keeps data on the machine; cloud models are a `.env` switch |
| SQLite | Audit log, separate from the queried database | Append-only, zero setup, cannot be touched by generated SQL |
| openpyxl | Data dictionary -> formatted Excel | Business and audit teams read Excel |
| pytest | Guard, dictionary and retriever tests | Fast regression checks |

## SQL guard

`app/sql_guard.py` parses the generated SQL with sqlglot and rejects it unless **all** hold:

- exactly one statement
- the root is `SELECT` (or `WITH ... SELECT`, `UNION` of selects)
- no `INSERT/UPDATE/DELETE/DROP/CREATE/ALTER/MERGE/COPY/ATTACH/SET/GRANT/...` node anywhere in the tree
- no file-reading table functions (`read_csv`, `read_parquet`, `glob`, ...)
- every table is in the data dictionary (CTE names allowed)
- `LIMIT` is added (200) if missing and capped at 200 if larger

| Input | Result |
|---|---|
| `DROP TABLE loans` | blocked: only SELECT allowed, got Drop |
| `SELECT * FROM loans; DROP TABLE loans` | blocked: exactly one statement allowed, got 2 |
| `SELECT * FROM loans -- c` + newline + `; DROP TABLE customers` | blocked: exactly one statement allowed |
| `WITH x AS (SELECT * FROM loans) DELETE FROM loans` | blocked |
| `SELECT * FROM read_csv('C:/secrets.csv')` | blocked |
| `SELECT * FROM information_schema.tables` | blocked: schema not allowed |
| `SELECT * FROM payments WHERE bounce_reason = 'drop table'` | **allowed** (string literal, not a command) |
| `WITH od AS (SELECT ...) SELECT COUNT(*) FROM od` | **allowed**, `LIMIT 200` added |

The connection itself is also read-only (DuckDB `read_only=True`; Databricks SELECT-only grants), so the guard is one of two layers.

## Audit log

Every `/ask` call writes one row to `data/out/audit.sqlite` (`GET /audit` returns the latest):

| Column | Meaning |
|---|---|
| `ts_utc` | UTC timestamp |
| `question` | Question as asked |
| `tables_used` | Tables the final SQL reads |
| `sql` | Final SQL after the guard (or the rejected SQL) |
| `status` | `ok`, `blocked` or `error` |
| `row_count` | Rows returned |
| `latency_ms` | End-to-end latency |
| `result_sha256` | SHA-256 of the returned columns and rows |
| `detail` | Block reason or error message |

The hash lets an auditor re-run the logged SQL later and prove whether the result changed.

## Data dictionary and Excel export

`dictionary/data_dictionary.yaml` is the single source of truth: 12 tables, every column with type, description, PII flag, PK and FKs, plus 13 business terms (overdue, DPD, NPA, disbursement, bounce, KYC expired, ...) mapped to columns.
It drives the generator's column order, the Neo4j graph, the guard's table allowlist and the prompt. A test fails if the generated tables drift from it.

`python -m dictionary.export_excel` writes `dictionary/data_dictionary.xlsx` with sheets **About, Tables, Columns** (PII flagged in red), **Joins, Business Terms**.

## Evaluation

```mermaid
flowchart LR
    Q["questions_test.yaml<br/>60 questions + gold SQL<br/>(written before tuning)"] --> P["Pipeline: retrieve -> LLM -> guard -> execute"]
    Q --> GS["Run gold SQL"]
    P --> N1["Normalise rows<br/>(round floats, sort unless order_matters)"]
    GS --> N2["Normalise rows"]
    N1 --> CMP{"Same result set?"}
    N2 --> CMP
    CMP --> OUT["eval/results/&lt;timestamp&gt;.json<br/>accuracy, median latency, every failure"]
```

- **Test set:** 60 questions across overdue/DPD, KYC gaps, bounces, collections, disbursements, branch/dealer reporting. Written before any tuning; never tuned on.
- **Practice set:** 15 separate questions. Only these may inform prompt changes.
- **Gold check:** `python -m eval.run_eval --validate-gold` runs every gold query (all 75 run; 2 correctly return 0).
- **Metric:** execution accuracy. A question is correct when the generated SQL returns the same result set as the gold SQL.

### Results

Every number below is copied from a file in `eval/results/`. Nothing else is claimed.

| Run (results file) | Set | Mode | Schema backend | DB backend | LLM | Correct | Accuracy | Median latency |
|---|---|---|---|---|---|---:|---:|---:|
| [`20261222_200411_test_graph.json`](eval/results/20261222_200411_test_graph.json) | test (60) | graph | networkx (offline fallback, same graph as Neo4j) | DuckDB (local) | Ollama `qwen3:8b`, temperature 0 | 52/60 | **86.7%** | 6,786 ms |

| [`20261222_201228_test_full_schema.json`](eval/results/20261222_201228_test_full_schema.json) | test (60) | full_schema (all 12 tables, ablation baseline) | none | DuckDB (local) | Ollama `qwen3:8b`, temperature 0 | 52/60 | **86.7%** | 7,451 ms |

| [`20261222_202625_test_graph.json`](eval/results/20261222_202625_test_graph.json) | test (60) | graph | **Neo4j Aura** (Cypher shortestPath) | **Databricks** SQL warehouse (Delta, `workspace.loanquery`) | Ollama `qwen3:8b`, temperature 0 | 51/60 | **85.0%** | 9,859 ms |

**What the ablation shows:** on this 12-table schema, graph retrieval and the full schema reach the same accuracy (52/60 each), and they fail on different questions
(graph: t18, t24, t25, t34, t42, t44, t52, t57; full schema: t06, t08, t12, t19, t22, t24, t44, t52; full schema also had 1 execution error).
Graph mode had a lower median latency (6,786 ms vs 7,451 ms) with a smaller prompt. With only 12 tables, retrieval does not raise accuracy here; its expected benefit is on larger schemas, which this benchmark does not test.

**Cloud rerun (Neo4j + Databricks):** same 8 wrong answers as the local graph run, plus t60, where the generated SQL failed on Databricks with an unresolved-column error (it ran on DuckDB in the local run). Higher latency comes from the remote warehouse round trips.

All failures are listed with gold and predicted SQL in the JSON file.
No prompt or retriever change was made using the test set.


## Quickstart (Windows PowerShell)

```powershell
git clone https://github.com/Quantum-Coded/loanquery.git
cd loanquery
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env          # edit if you use Groq/Gemini/Neo4j/Databricks

python data/generate.py              # synthetic CSVs + data/out/loanquery.duckdb
python -m dictionary.export_excel    # dictionary/data_dictionary.xlsx
python -m pytest -q                  # guard, dictionary and retriever tests
python -m eval.run_eval --validate-gold

# Local LLM (no API key): install Ollama, then
ollama pull qwen3:8b
python -m eval.run_eval --set test --mode graph
python -m eval.run_eval --set test --mode full_schema

uvicorn app.main:app --reload        # open http://127.0.0.1:8000
```

Optional cloud pieces:
```powershell
python -m graph.build_graph          # needs NEO4J_* in .env
# Databricks: upload data/out/*.csv to a volume, import databricks/load_delta.py as a notebook, run all.
# Then set DB_BACKEND=databricks and DATABRICKS_* in .env (pip install databricks-sql-connector).
```

## Configuration (`.env.example`)

| Variable | Purpose |
|---|---|
| `DB_BACKEND` | `duckdb` (local file) or `databricks` |
| `DUCKDB_PATH` | Path to the local DuckDB file |
| `DATABRICKS_HOST`, `DATABRICKS_HTTP_PATH`, `DATABRICKS_TOKEN` | SQL warehouse connection (use a read-only principal) |
| `SCHEMA_BACKEND` | `neo4j` or `networkx` (offline fallback) |
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` | Neo4j / AuraDB connection |
| `LLM_PROVIDER` | `ollama`, `groq` or `gemini` |
| `LLM_MODEL` | Model name for that provider |
| `OLLAMA_HOST` | Default `http://localhost:11434` |
| `GROQ_API_KEY`, `GEMINI_API_KEY` | Only for cloud LLM providers |
| `ENV_FILE` | Optional second env file outside the repo for cloud credentials |
| `DATABRICKS_CATALOG` | Unity Catalog name (default `workspace`) |

`.env` is in `.gitignore`. Never commit keys.

## Repo tree

```
loanquery/
├── app/
│   ├── main.py            FastAPI: POST /ask, GET /audit, UI
│   ├── pipeline.py        retrieve -> LLM -> guard -> execute -> audit
│   ├── sql_guard.py       sqlglot AST guard
│   ├── llm.py             Ollama / Groq / Gemini over httpx
│   ├── db.py              DuckDB (read-only) / Databricks execution
│   ├── audit.py           SQLite audit log + result hash
│   └── static/index.html  question box, SQL, results, audit log
├── graph/
│   ├── build_graph.py     dictionary -> Neo4j
│   └── schema_retriever.py term match + shortest join paths (Neo4j | networkx fallback | full_schema)
├── dictionary/
│   ├── data_dictionary.yaml  single source of truth
│   ├── data_dictionary.xlsx  generated export
│   ├── export_excel.py
│   └── loader.py
├── data/generate.py       seeded synthetic data generator (12 tables)
├── eval/
│   ├── questions_test.yaml      60 held-out questions + gold SQL
│   ├── questions_practice.yaml  15 practice questions
│   ├── run_eval.py
│   └── results/                 timestamped JSON results
├── databricks/load_delta.py     PySpark notebook: CSV -> Delta + grants
├── tests/                       pytest
└── docs/INTERVIEW.md            design decisions and Q&A
```

## Status (honest)

| Piece | Status |
|---|---|
| Synthetic generator, 12 tables, valid FKs | Verified locally (tests check every FK) |
| Data dictionary + Excel export | Verified locally |
| SQL guard | Verified locally (pytest) |
| FastAPI `/ask`, `/audit`, UI, audit log | Verified locally with DuckDB |
| Gold SQL (60 test + 15 practice) | All run on the generated DuckDB |
| Eval: graph mode, networkx retriever, DuckDB, Ollama `qwen3:8b` | 52/60 (86.7%), file `eval/results/20261222_200411_test_graph.json` |
| Eval: graph mode, **Neo4j** retriever, **Databricks** backend, Ollama `qwen3:8b` | 51/60 (85.0%), file `eval/results/20261222_202625_test_graph.json` |
| Eval: full_schema ablation, DuckDB, Ollama `qwen3:8b` | 52/60 (86.7%), file `eval/results/20261222_201228_test_full_schema.json` |
| Neo4j graph build + Cypher retrieval | Graph built on Neo4j Aura (119 nodes, 143 relationships); Cypher retriever verified on a sample question |
| Databricks Delta load + `DB_BACKEND=databricks` | 12 Delta tables loaded in `workspace.loanquery` (row counts match CSVs, via `databricks/load_via_sdk.py`); query path verified (`SELECT COUNT(*) FROM loans` = 5,882) |
| Groq / Gemini providers | Code written; not used for the reported numbers |

## Limitations

- Synthetic distributions are hand-picked, not calibrated to any real portfolio.
- Term matching is keyword/synonym based; paraphrases with no shared words can miss tables.
- 60 test questions is a small benchmark, written by one person.
- No user authentication yet, so the audit log records requests, not users.
- PII columns are flagged but not yet masked from the prompt.

---
Built as a portfolio project. Synthetic data; no affiliation with or data from Mahindra Finance.
