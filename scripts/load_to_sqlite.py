"""
load_to_sqlite.py
Creates bluestock_mf.db from schema.sql, then loads all cleaned CSVs
using SQLAlchemy create_engine + df.to_sql(), and verifies row counts
against the source CSVs.
"""
import pandas as pd
from sqlalchemy import create_engine, text
import os

PROC = "/home/claude/project/data/processed"
DB_PATH = "/home/claude/project/bluestock_mf.db"
SCHEMA_PATH = "/home/claude/project/schema.sql"

# start fresh each run
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

engine = create_engine(f"sqlite:///{DB_PATH}")

# ---------------------------------------------------------------
# 1. Apply schema.sql (CREATE TABLE statements + indexes)
# ---------------------------------------------------------------
with open(SCHEMA_PATH) as f:
    schema_sql = f.read()

with engine.begin() as conn:
    conn.execute(text("PRAGMA foreign_keys = ON"))
    for stmt in schema_sql.split(";"):
        stmt = stmt.strip()
        if stmt:
            conn.execute(text(stmt))

print("Schema applied.")

# ---------------------------------------------------------------
# 2. Load dim_fund
# ---------------------------------------------------------------
fund_master = pd.read_csv(f"{PROC}/fund_master_clean.csv")
fund_master.to_sql("dim_fund", engine, if_exists="append", index=False)
print(f"dim_fund loaded: {len(fund_master)} rows")

# ---------------------------------------------------------------
# 3. Build dim_date from the full span of dates seen across sources
# ---------------------------------------------------------------
nav = pd.read_csv(f"{PROC}/nav_history_clean.csv", parse_dates=["date"])
txn = pd.read_csv(f"{PROC}/investor_transactions_clean.csv", parse_dates=["date"])

min_date = min(nav["date"].min(), txn["date"].min())
max_date = max(nav["date"].max(), txn["date"].max())
all_dates = pd.date_range(min_date, max_date, freq="D")

dim_date = pd.DataFrame({"full_date": all_dates})
dim_date["date_key"] = dim_date["full_date"].dt.strftime("%Y%m%d").astype(int)
dim_date["year"] = dim_date["full_date"].dt.year
dim_date["month"] = dim_date["full_date"].dt.month
dim_date["month_name"] = dim_date["full_date"].dt.strftime("%B")
dim_date["day"] = dim_date["full_date"].dt.day
dim_date["quarter"] = dim_date["full_date"].dt.quarter
dim_date["day_of_week"] = dim_date["full_date"].dt.strftime("%A")
dim_date["is_weekend"] = dim_date["full_date"].dt.weekday.isin([5, 6]).astype(int)
dim_date["full_date"] = dim_date["full_date"].dt.strftime("%Y-%m-%d")
dim_date = dim_date[["date_key", "full_date", "year", "month", "month_name",
                     "day", "quarter", "day_of_week", "is_weekend"]]
dim_date.to_sql("dim_date", engine, if_exists="append", index=False)
print(f"dim_date loaded: {len(dim_date)} rows ({min_date.date()} to {max_date.date()})")

# ---------------------------------------------------------------
# 4. Load fact_nav
# ---------------------------------------------------------------
nav["date_key"] = nav["date"].dt.strftime("%Y%m%d").astype(int)
fact_nav = nav[["amfi_code", "date_key", "nav"]]
fact_nav.to_sql("fact_nav", engine, if_exists="append", index=False)
print(f"fact_nav loaded: {len(fact_nav)} rows")

# ---------------------------------------------------------------
# 5. Load fact_transactions
# ---------------------------------------------------------------
txn["date_key"] = txn["date"].dt.strftime("%Y%m%d").astype(int)
fact_txn = txn[["transaction_id", "investor_id", "amfi_code", "date_key",
                "transaction_type", "amount", "state", "kyc_status"]]
fact_txn.to_sql("fact_transactions", engine, if_exists="append", index=False)
print(f"fact_transactions loaded: {len(fact_txn)} rows")

# ---------------------------------------------------------------
# 6. Load fact_performance
# ---------------------------------------------------------------
perf = pd.read_csv(f"{PROC}/scheme_performance_clean.csv")
fact_perf = perf[["amfi_code", "period", "return_pct", "return_anomaly_flag",
                   "expense_ratio", "expense_ratio_valid"]].copy()
fact_perf["return_anomaly_flag"] = fact_perf["return_anomaly_flag"].astype(int)
fact_perf["expense_ratio_valid"] = fact_perf["expense_ratio_valid"].astype(int)
fact_perf.to_sql("fact_performance", engine, if_exists="append", index=False)
print(f"fact_performance loaded: {len(fact_perf)} rows")

# ---------------------------------------------------------------
# 7. Derive & load fact_aum
#    AUM isn't in the raw data, so it's derived as a monthly running
#    balance per fund: cumulative (SIP + Lumpsum - Redemption) amounts
#    up to and including that month, valued at that month's average NAV.
#    This is a simplification documented in data_dictionary.md.
# ---------------------------------------------------------------
txn["year_month"] = txn["date"].dt.strftime("%Y-%m")
txn["signed_amount"] = txn.apply(
    lambda r: -r["amount"] if r["transaction_type"] == "Redemption" else r["amount"], axis=1
)
monthly_flow = (txn.groupby(["amfi_code", "year_month"])["signed_amount"]
                .sum().reset_index())
monthly_flow = monthly_flow.sort_values(["amfi_code", "year_month"])
monthly_flow["cum_flow"] = monthly_flow.groupby("amfi_code")["signed_amount"].cumsum()

nav["year_month"] = nav["date"].dt.strftime("%Y-%m")
avg_nav = nav.groupby(["amfi_code", "year_month"])["nav"].mean().reset_index()
avg_nav = avg_nav.rename(columns={"nav": "avg_nav"})

fact_aum = monthly_flow.merge(avg_nav, on=["amfi_code", "year_month"], how="left")
fact_aum["avg_nav"] = fact_aum.groupby("amfi_code")["avg_nav"].ffill()
fact_aum["aum_value"] = (fact_aum["cum_flow"] * fact_aum["avg_nav"] / 100).round(2)
fact_aum = fact_aum[["amfi_code", "year_month", "aum_value"]].dropna()
fact_aum.to_sql("fact_aum", engine, if_exists="append", index=False)
print(f"fact_aum loaded (derived): {len(fact_aum)} rows")

# ---------------------------------------------------------------
# 8. Verify row counts against source CSVs
# ---------------------------------------------------------------
print("\n=== Row count verification ===")
checks = [
    ("dim_fund", len(fund_master)),
    ("fact_nav", len(fact_nav)),
    ("fact_transactions", len(fact_txn)),
    ("fact_performance", len(fact_perf)),
    ("fact_aum", len(fact_aum)),
]
with engine.connect() as conn:
    all_ok = True
    for table, expected in checks:
        actual = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
        status = "OK" if actual == expected else "MISMATCH"
        if actual != expected:
            all_ok = False
        print(f"  {table:22s} expected={expected:6d}  actual={actual:6d}  [{status}]")

print("\nAll row counts match." if all_ok else "\nWARNING: some row counts do not match!")
print(f"\nDatabase written to {DB_PATH}")
