"""
generate_raw_data.py
Generates realistic, deliberately messy mutual-fund CSVs so the Day-2
cleaning pipeline has real data to work on:
  - data/raw/nav_history.csv
  - data/raw/investor_transactions.csv
  - data/raw/scheme_performance.csv

NOTE: This is synthetic data used to stand in for the raw exports you'd
normally get from Day 1 of the capstone. If you already have real raw
CSVs, just drop them into data/raw/ with these same filenames/columns
and skip this script.
"""
import numpy as np
import pandas as pd
import random
from datetime import datetime, timedelta

random.seed(42)
np.random.seed(42)

RAW = "/home/claude/project/data/raw"

# ---------------------------------------------------------------
# Reference data: 15 fund schemes
# ---------------------------------------------------------------
fund_categories = ["Equity", "Debt", "Hybrid", "ELSS", "Index"]
amc_names = ["ABC Mutual Fund", "Bluechip AMC", "Nova Capital", "Zenith MF", "Prime Asset Mgmt"]

funds = []
for i in range(1, 16):
    funds.append({
        "amfi_code": 100000 + i,
        "scheme_name": f"{random.choice(amc_names)} {random.choice(fund_categories)} Fund - Plan {chr(64+i)}",
        "category": random.choice(fund_categories),
        "amc_name": random.choice(amc_names),
    })
funds_df = pd.DataFrame(funds)

# ---------------------------------------------------------------
# 1. nav_history.csv  (messy: missing weekends/holidays, dupes, bad dates)
# ---------------------------------------------------------------
date_formats = ["%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"]
start_date = datetime(2024, 1, 1)
end_date = datetime(2025, 12, 31)
all_dates = pd.date_range(start_date, end_date, freq="D")

nav_rows = []
for f in funds:
    base_nav = np.random.uniform(10, 200)
    nav = base_nav
    for d in all_dates:
        # simulate real fund behavior: NAV not published on weekends/holidays
        is_business_day = d.weekday() < 5
        if not is_business_day and random.random() > 0.03:
            continue  # most weekends simply missing (to be forward-filled)
        nav = max(1, nav + np.random.normal(0, base_nav * 0.004))
        row_date = d
        # randomly format the date differently to simulate messy source
        fmt = random.choice(date_formats)
        date_str = row_date.strftime(fmt)
        nav_rows.append({
            "amfi_code": f["amfi_code"],
            "date": date_str,
            "nav": round(nav, 4),
        })

nav_df = pd.DataFrame(nav_rows)

# inject some negative / zero NAV errors
bad_idx = nav_df.sample(frac=0.002, random_state=1).index
nav_df.loc[bad_idx, "nav"] = nav_df.loc[bad_idx, "nav"] * -1

# inject some exact duplicate rows
dupes = nav_df.sample(frac=0.01, random_state=2)
nav_df = pd.concat([nav_df, dupes], ignore_index=True)

# inject a few missing NAV values (blank cells -> to be forward-filled)
blank_idx = nav_df.sample(frac=0.005, random_state=3).index
nav_df.loc[blank_idx, "nav"] = np.nan

nav_df = nav_df.sample(frac=1, random_state=7).reset_index(drop=True)  # shuffle order (messy)
nav_df.to_csv(f"{RAW}/nav_history.csv", index=False)

# ---------------------------------------------------------------
# 2. investor_transactions.csv (messy: inconsistent categories, dates, KYC)
# ---------------------------------------------------------------
txn_type_variants = {
    "SIP": ["SIP", "sip", "Sip", "S.I.P", "systematic investment plan"],
    "Lumpsum": ["Lumpsum", "LUMP SUM", "lumpsum", "Lump-sum", "One Time"],
    "Redemption": ["Redemption", "redemption", "REDEEM", "Redeem"],
}
kyc_valid = ["Verified", "Pending", "Rejected"]
kyc_messy = kyc_valid + ["verified", "PENDING", "verifed", "NA", "", "kyc_done"]

states = ["Maharashtra", "Punjab", "Delhi", "Karnataka", "Tamil Nadu", "Gujarat",
          "Uttar Pradesh", "West Bengal", "Rajasthan", "Kerala"]

txn_rows = []
for t in range(6000):
    fund = random.choice(funds)
    txn_type_key = random.choice(list(txn_type_variants.keys()))
    txn_type_str = random.choice(txn_type_variants[txn_type_key])
    d = start_date + timedelta(days=random.randint(0, (end_date - start_date).days))
    fmt = random.choice(date_formats)
    amount = round(np.random.uniform(500, 500000), 2)
    # inject bad amounts
    if random.random() < 0.01:
        amount = -amount
    txn_rows.append({
        "transaction_id": f"TXN{100000+t}",
        "investor_id": f"INV{random.randint(1, 800):05d}",
        "amfi_code": fund["amfi_code"],
        "transaction_type": txn_type_str,
        "amount": amount,
        "date": d.strftime(fmt),
        "state": random.choice(states),
        "kyc_status": random.choice(kyc_messy),
    })

txn_df = pd.DataFrame(txn_rows)
# duplicate a few rows
txn_df = pd.concat([txn_df, txn_df.sample(frac=0.008, random_state=4)], ignore_index=True)
txn_df = txn_df.sample(frac=1, random_state=8).reset_index(drop=True)
txn_df.to_csv(f"{RAW}/investor_transactions.csv", index=False)

# ---------------------------------------------------------------
# 3. scheme_performance.csv (messy: non-numeric returns, bad expense ratios)
# ---------------------------------------------------------------
perf_rows = []
for f in funds:
    for period in ["1M", "3M", "6M", "1Y", "3Y", "5Y"]:
        ret = round(np.random.uniform(-15, 35), 2)
        # inject some non-numeric junk
        ret_val = ret
        if random.random() < 0.02:
            ret_val = "N/A"
        elif random.random() < 0.02:
            ret_val = f"{ret}%"  # string with percent sign
        expense_ratio = round(np.random.uniform(0.05, 3.0), 3)  # some out of valid 0.1-2.5 range
        perf_rows.append({
            "amfi_code": f["amfi_code"],
            "scheme_name": f["scheme_name"],
            "period": period,
            "return_pct": ret_val,
            "expense_ratio": expense_ratio,
        })

perf_df = pd.DataFrame(perf_rows)
perf_df.to_csv(f"{RAW}/scheme_performance.csv", index=False)

# also save fund master reference (needed for dim_fund) as a helper raw file
funds_df.to_csv(f"{RAW}/fund_master.csv", index=False)

print("Generated raw files:")
for fn in ["nav_history.csv", "investor_transactions.csv", "scheme_performance.csv", "fund_master.csv"]:
    df = pd.read_csv(f"{RAW}/{fn}")
    print(f"  {fn}: {len(df)} rows, columns={list(df.columns)}")
