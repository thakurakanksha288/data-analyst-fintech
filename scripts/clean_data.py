"""
clean_data.py
Cleans the three raw CSVs and writes cleaned outputs to data/processed/.

Cleaning rules implemented (per Day-2 task spec):

nav_history.csv
  - parse 'date' column (multiple inbound formats) -> datetime
  - sort by amfi_code, date
  - reindex each fund to a full daily calendar and forward-fill NAV
    (covers weekends/holidays with no published NAV)
  - drop duplicate (amfi_code, date) rows
  - validate nav > 0 (negatives are treated as data errors -> dropped,
    logged to a rejects file)

investor_transactions.csv
  - standardise transaction_type -> {SIP, Lumpsum, Redemption}
  - parse date -> datetime
  - validate amount > 0 (negatives dropped, logged)
  - standardise kyc_status -> {Verified, Pending, Rejected}; anything
    that can't be mapped is set to 'Unknown' and logged
  - drop exact duplicate rows

scheme_performance.csv
  - coerce return_pct to numeric (strip '%', 'N/A' -> NaN)
  - flag rows where |return_pct| > 100 as anomalies (kept, but flagged)
  - validate expense_ratio within [0.1, 2.5]; out-of-range flagged
"""
import pandas as pd
import numpy as np

RAW = "/home/claude/project/data/raw"
OUT = "/home/claude/project/data/processed"

log_lines = []
def log(msg):
    print(msg)
    log_lines.append(msg)

# =================================================================
# 1. nav_history.csv
# =================================================================
log("\n=== Cleaning nav_history.csv ===")
nav = pd.read_csv(f"{RAW}/nav_history.csv")
log(f"Raw rows: {len(nav)}")

# parse mixed date formats robustly
nav["date"] = pd.to_datetime(nav["date"], dayfirst=False, errors="coerce", format="mixed")
bad_dates = nav["date"].isna().sum()
log(f"Rows with unparseable dates dropped: {bad_dates}")
nav = nav.dropna(subset=["date"])

# drop exact duplicates first
before = len(nav)
nav = nav.drop_duplicates(subset=["amfi_code", "date", "nav"])
log(f"Exact duplicate rows removed: {before - len(nav)}")

# for (amfi_code, date) dupes with conflicting NAV, keep the last one seen
before = len(nav)
nav = nav.sort_values(["amfi_code", "date"]).drop_duplicates(subset=["amfi_code", "date"], keep="last")
log(f"Conflicting (amfi_code,date) duplicate rows removed: {before - len(nav)}")

# validate nav > 0 -> reject negatives/zeros (log them, don't silently fix)
invalid_nav = nav[nav["nav"] <= 0]
if len(invalid_nav):
    invalid_nav.to_csv(f"{OUT}/nav_history_rejects.csv", index=False)
log(f"Invalid NAV (<=0) rows moved to nav_history_rejects.csv: {len(invalid_nav)}")
nav = nav[(nav["nav"] > 0) | (nav["nav"].isna())]

# reindex to full daily calendar per fund + forward-fill for weekends/holidays
filled_frames = []
for code, grp in nav.groupby("amfi_code"):
    grp = grp.set_index("date").sort_index()
    full_range = pd.date_range(grp.index.min(), grp.index.max(), freq="D")
    grp = grp.reindex(full_range)
    grp["amfi_code"] = code
    grp["nav"] = grp["nav"].ffill()
    grp.index.name = "date"
    filled_frames.append(grp.reset_index())

nav_clean = pd.concat(filled_frames, ignore_index=True)
nav_clean = nav_clean.dropna(subset=["nav"])  # in case first day itself was missing
nav_clean = nav_clean[["amfi_code", "date", "nav"]].sort_values(["amfi_code", "date"]).reset_index(drop=True)
nav_clean["nav"] = nav_clean["nav"].round(4)
nav_clean.to_csv(f"{OUT}/nav_history_clean.csv", index=False)
log(f"Final clean rows: {len(nav_clean)} -> data/processed/nav_history_clean.csv")

# =================================================================
# 2. investor_transactions.csv
# =================================================================
log("\n=== Cleaning investor_transactions.csv ===")
txn = pd.read_csv(f"{RAW}/investor_transactions.csv")
log(f"Raw rows: {len(txn)}")

before = len(txn)
txn = txn.drop_duplicates()
log(f"Exact duplicate rows removed: {before - len(txn)}")

# standardise transaction_type
def norm_txn_type(v):
    s = str(v).strip().lower().replace(".", "").replace("-", " ").replace("_", " ")
    if "sip" in s or "systematic" in s:
        return "SIP"
    if "lump" in s or "one time" in s:
        return "Lumpsum"
    if "redeem" in s or "redem" in s:
        return "Redemption"
    return "Unknown"

txn["transaction_type"] = txn["transaction_type"].apply(norm_txn_type)
unknown_txn = (txn["transaction_type"] == "Unknown").sum()
log(f"Unmapped transaction_type values: {unknown_txn}")

# parse date
txn["date"] = pd.to_datetime(txn["date"], errors="coerce", format="mixed")
bad_txn_dates = txn["date"].isna().sum()
txn = txn.dropna(subset=["date"])
log(f"Rows with unparseable dates dropped: {bad_txn_dates}")

# validate amount > 0
invalid_amt = txn[txn["amount"] <= 0]
if len(invalid_amt):
    invalid_amt.to_csv(f"{OUT}/investor_transactions_rejects.csv", index=False)
log(f"Invalid amount (<=0) rows moved to investor_transactions_rejects.csv: {len(invalid_amt)}")
txn = txn[txn["amount"] > 0]

# standardise KYC status
def norm_kyc(v):
    s = str(v).strip().lower()
    mapping = {
        "verified": "Verified", "verifed": "Verified", "kyc_done": "Verified",
        "pending": "Pending",
        "rejected": "Rejected",
    }
    return mapping.get(s, "Unknown")

txn["kyc_status"] = txn["kyc_status"].apply(norm_kyc)
unknown_kyc = (txn["kyc_status"] == "Unknown").sum()
log(f"KYC values not in enum {{Verified,Pending,Rejected}} set to 'Unknown': {unknown_kyc}")

txn_clean = txn[["transaction_id", "investor_id", "amfi_code", "transaction_type",
                  "amount", "date", "state", "kyc_status"]].sort_values("date").reset_index(drop=True)
txn_clean.to_csv(f"{OUT}/investor_transactions_clean.csv", index=False)
log(f"Final clean rows: {len(txn_clean)} -> data/processed/investor_transactions_clean.csv")

# =================================================================
# 3. scheme_performance.csv
# =================================================================
log("\n=== Cleaning scheme_performance.csv ===")
perf = pd.read_csv(f"{RAW}/scheme_performance.csv")
log(f"Raw rows: {len(perf)}")

def coerce_return(v):
    s = str(v).strip().replace("%", "")
    try:
        return float(s)
    except ValueError:
        return np.nan

perf["return_pct"] = perf["return_pct"].apply(coerce_return)
non_numeric = perf["return_pct"].isna().sum()
log(f"Non-numeric return_pct values coerced to NaN: {non_numeric}")

# flag anomalies: |return| > 100% treated as suspicious for these periods
perf["return_anomaly_flag"] = perf["return_pct"].abs() > 100

# expense ratio range check: 0.1 - 2.5
perf["expense_ratio_valid"] = perf["expense_ratio"].between(0.1, 2.5)
out_of_range = (~perf["expense_ratio_valid"]).sum()
log(f"expense_ratio rows outside [0.1, 2.5] flagged: {out_of_range}")

perf_clean = perf[["amfi_code", "scheme_name", "period", "return_pct",
                    "return_anomaly_flag", "expense_ratio", "expense_ratio_valid"]]
perf_clean.to_csv(f"{OUT}/scheme_performance_clean.csv", index=False)
log(f"Final clean rows: {len(perf_clean)} -> data/processed/scheme_performance_clean.csv "
    f"({perf_clean['return_anomaly_flag'].sum()} return anomalies, {out_of_range} expense-ratio flags kept, not dropped)")

# =================================================================
# Also carry through fund_master.csv unchanged (needed for dim_fund)
# =================================================================
fund_master = pd.read_csv(f"{RAW}/fund_master.csv")
fund_master.to_csv(f"{OUT}/fund_master_clean.csv", index=False)

with open(f"{OUT}/cleaning_log.txt", "w") as f:
    f.write("\n".join(log_lines))

log("\nAll cleaning complete. Log saved to data/processed/cleaning_log.txt")
