# Databricks notebook source
# MAGIC %md
# MAGIC # LoanQuery: load SYNTHETIC CSVs into Delta tables
# MAGIC Synthetic data from `data/generate.py` (seed 42). **Not Mahindra Finance data.**
# MAGIC 1. Upload `data/out/*.csv` to a Unity Catalog volume, e.g. `/Volumes/workspace/loanquery/raw/`.
# MAGIC 2. Set `CATALOG` and `RAW_PATH` below, run all cells.
# MAGIC Status: written, NOT yet run on a Databricks workspace.

# COMMAND ----------

CATALOG = "workspace"
SCHEMA = "loanquery"
RAW_PATH = f"/Volumes/{CATALOG}/{SCHEMA}/raw"
TABLES = ["branches", "employees", "dealers", "products", "customers", "kyc_records", "vehicles",
          "applications", "loans", "emi_schedule", "payments", "collection_contacts"]

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")  # noqa: F821

# COMMAND ----------

counts = {}
for t in TABLES:
    df = (spark.read.option("header", True).option("inferSchema", True)  # noqa: F821
          .csv(f"{RAW_PATH}/{t}.csv"))
    df.write.format("delta").mode("overwrite").option("overwriteSchema", True).saveAsTable(f"{CATALOG}.{SCHEMA}.{t}")
    counts[t] = spark.table(f"{CATALOG}.{SCHEMA}.{t}").count()  # noqa: F821
print(counts)

# COMMAND ----------

# MAGIC %sql
# MAGIC -- Read-only access for the LoanQuery service principal / analysts: SELECT only, no MODIFY.
# MAGIC -- Create the group `loanquery_readers` in the account console first (groups are account-level in Unity Catalog).
# MAGIC GRANT USE CATALOG ON CATALOG workspace TO `loanquery_readers`;
# MAGIC GRANT USE SCHEMA ON SCHEMA workspace.loanquery TO `loanquery_readers`;
# MAGIC GRANT SELECT ON SCHEMA workspace.loanquery TO `loanquery_readers`;
# MAGIC SHOW GRANTS ON SCHEMA workspace.loanquery;
