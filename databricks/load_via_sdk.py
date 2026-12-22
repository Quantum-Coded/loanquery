"""Load LoanQuery CSVs (and optionally bank-full.csv) into Databricks Delta tables.

Steps: upload each CSV to a Unity Catalog volume with databricks-sdk, then
CREATE OR REPLACE TABLE ... AS SELECT * FROM read_files(...) on the SQL warehouse,
then print row counts.

Env vars (read from ../../.env.shared or the environment; nothing secret in this file):
  DATABRICKS_HOST, DATABRICKS_HTTP_PATH, DATABRICKS_TOKEN
Optional: DATABRICKS_CATALOG (default "workspace")

Usage: python load_via_sdk.py [--campaign]
"""
import os
import sys
from pathlib import Path

from databricks import sql
from databricks.sdk import WorkspaceClient

ROOT = Path(__file__).resolve().parents[1]          # loanquery/
REPO_PARENT = ROOT.parent                           # resume_optimization/


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


load_env(REPO_PARENT / ".env.shared")
load_env(ROOT / ".env")

HOST = os.environ["DATABRICKS_HOST"].rstrip("/")
if not HOST.startswith("http"):
    HOST = "https://" + HOST
HTTP_PATH = os.environ["DATABRICKS_HTTP_PATH"]
TOKEN = os.environ["DATABRICKS_TOKEN"]
CATALOG = os.environ.get("DATABRICKS_CATALOG", "workspace")

w = WorkspaceClient(host=HOST, token=TOKEN)
conn = sql.connect(server_hostname=HOST.replace("https://", ""), http_path=HTTP_PATH, access_token=TOKEN)


def run(q: str):
    with conn.cursor() as c:
        c.execute(q)
        try:
            return c.fetchall()
        except Exception:
            return None


def load_dir(schema: str, files: list[Path], table_name=lambda p: p.stem) -> None:
    run(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{schema}")
    run(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{schema}.raw")
    for f in files:
        vol_path = f"/Volumes/{CATALOG}/{schema}/raw/{f.name}"
        with open(f, "rb") as fh:
            w.files.upload(vol_path, fh, overwrite=True)
        tbl = f"{CATALOG}.{schema}.{table_name(f)}"
        run(
            f"CREATE OR REPLACE TABLE {tbl} AS SELECT * FROM read_files('{vol_path}', "
            f"format => 'csv', header => true, inferSchema => true)"
        )
        n = run(f"SELECT COUNT(*) FROM {tbl}")[0][0]
        print(f"{tbl}: {n} rows")


if __name__ == "__main__":
    csvs = sorted((ROOT / "data" / "out").glob("*.csv"))
    load_dir("loanquery", csvs)
    if "--campaign" in sys.argv:
        bank = REPO_PARENT / "campaign-response" / "data" / "raw" / "bank-full.csv"
        # bank-full.csv is ';'-separated (UCI Bank Marketing)
        run(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.campaign")
        run(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.campaign.raw")
        vol = f"/Volumes/{CATALOG}/campaign/raw/bank-full.csv"
        with open(bank, "rb") as fh:
            w.files.upload(vol, fh, overwrite=True)
        run(
            f"CREATE OR REPLACE TABLE {CATALOG}.campaign.bank_full AS SELECT * FROM read_files('{vol}', "
            f"format => 'csv', header => true, inferSchema => true, sep => ';')"
        )
        print("campaign.bank_full:", run(f"SELECT COUNT(*) FROM {CATALOG}.campaign.bank_full")[0][0], "rows")
    conn.close()
