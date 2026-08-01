# Data Dictionary — Bluestock Mutual Fund Analytics

**Database:** `bluestock_mf.db` (SQLite)
**Schema type:** Star schema — 2 dimension tables, 4 fact tables
**Source raw files:** `nav_history.csv`, `investor_transactions.csv`, `scheme_performance.csv`, `fund_master.csv`
**Cleaned files:** `data/processed/*_clean.csv`
**Generated:** Day 2 — Cleaning + SQLite Database Design

---

## 1. dim_fund — Fund/Scheme Master (Dimension)

| Column       | Type    | Nullable | Description | Source |
|---|---|---|---|---|
| amfi_code    | INTEGER (PK) | No | Unique scheme identifier assigned by AMFI (Association of Mutual Funds in India). Natural key for the dimension. | fund_master.csv |
| scheme_name  | TEXT | No | Full display name of the mutual fund scheme/plan. | fund_master.csv |
| category     | TEXT | Yes | Fund category: Equity, Debt, Hybrid, ELSS, or Index. | fund_master.csv |
| amc_name     | TEXT | Yes | Asset Management Company that manages the fund. | fund_master.csv |

---

## 2. dim_date — Calendar Dimension

| Column       | Type    | Nullable | Description |
|---|---|---|---|
| date_key     | INTEGER (PK) | No | Surrogate key in YYYYMMDD integer format, e.g. 20260201. |
| full_date    | TEXT | No | ISO-format date string 'YYYY-MM-DD'. |
| year         | INTEGER | No | Calendar year. |
| month        | INTEGER | No | Calendar month (1–12). |
| month_name   | TEXT | No | Full month name (e.g. 'January'). |
| day          | INTEGER | No | Day of month (1–31). |
| quarter      | INTEGER | No | Calendar quarter (1–4). |
| day_of_week  | TEXT | No | Full weekday name (e.g. 'Monday'). |
| is_weekend   | INTEGER | No | 1 if Saturday/Sunday, else 0. |

Generated programmatically to span the full date range covered by `nav_history` and `investor_transactions`.

---

## 3. fact_nav — Daily NAV (Fact)

**Grain:** one row per fund per calendar day.

| Column     | Type | Nullable | Description | Business rule |
|---|---|---|---|---|
| nav_id     | INTEGER (PK, autoincrement) | No | Surrogate key. | |
| amfi_code  | INTEGER (FK → dim_fund) | No | Fund the NAV belongs to. | |
| date_key   | INTEGER (FK → dim_date) | No | Date of the NAV value. | |
| nav        | REAL | No | Net Asset Value per unit, in ₹. | Must be > 0 (enforced by CHECK constraint). |

**Cleaning rules applied (source: nav_history.csv):**
- Dates parsed from multiple inbound formats (`YYYY-MM-DD`, `DD-MM-YYYY`, `DD/MM/YYYY`, `YYYY/MM/DD`) into a single datetime type.
- Sorted by `amfi_code`, then `date`.
- Reindexed to a full daily calendar per fund; missing NAVs on weekends/holidays are forward-filled from the last published value.
- Duplicate `(amfi_code, date)` rows resolved by keeping the last-seen value.
- Rows with NAV ≤ 0 are rejected and written to `nav_history_rejects.csv` (not forward-filled or silently corrected).

---

## 4. fact_transactions — Investor Transactions (Fact)

**Grain:** one row per investor transaction.

| Column           | Type | Nullable | Description | Business rule |
|---|---|---|---|---|
| transaction_id   | TEXT (PK) | No | Unique transaction identifier from the source system. | |
| investor_id      | TEXT | No | Unique investor identifier. | |
| amfi_code        | INTEGER (FK → dim_fund) | No | Fund the transaction applies to. | |
| date_key         | INTEGER (FK → dim_date) | No | Transaction date. | |
| transaction_type | TEXT | No | Standardised to one of: `SIP`, `Lumpsum`, `Redemption`. | CHECK constraint enforces enum. |
| amount           | REAL | No | Transaction amount in ₹. | Must be > 0 (enforced by CHECK); redemption amounts are stored as positive values with type = 'Redemption', not negative numbers. |
| state            | TEXT | Yes | Indian state of the investor at time of transaction. | |
| kyc_status       | TEXT | No | Standardised to one of: `Verified`, `Pending`, `Rejected`, `Unknown`. | `Unknown` used where the source value could not be mapped to a valid enum member (data-quality flag, not a business status). |

**Cleaning rules applied (source: investor_transactions.csv):**
- `transaction_type` free-text variants (e.g. "S.I.P", "sip", "systematic investment plan" → `SIP`; "Lump-sum", "One Time" → `Lumpsum`; "REDEEM", "redemption" → `Redemption`) standardised via pattern matching.
- Dates parsed from mixed formats into datetime.
- Rows with `amount ≤ 0` rejected to `investor_transactions_rejects.csv`.
- `kyc_status` free-text variants standardised; anything unmappable set to `Unknown` (kept, not dropped, and flagged for follow-up).
- Exact duplicate rows dropped.

---

## 5. fact_performance — Scheme Performance (Fact)

**Grain:** one row per fund per return period.

| Column               | Type | Nullable | Description | Business rule |
|---|---|---|---|---|
| performance_id       | INTEGER (PK, autoincrement) | No | Surrogate key. | |
| amfi_code            | INTEGER (FK → dim_fund) | No | Fund being measured. | |
| period               | TEXT | No | Return period: `1M`, `3M`, `6M`, `1Y`, `3Y`, `5Y`. | |
| return_pct           | REAL | Yes | Trailing return over the period, in percent. | NULL if the source value could not be parsed as numeric. |
| return_anomaly_flag  | INTEGER | No | 1 if `|return_pct| > 100`, else 0. | Anomalies are flagged, not removed — a capstone reviewer may want to inspect them. |
| expense_ratio        | REAL | Yes | Annual expense ratio, in percent. | |
| expense_ratio_valid  | INTEGER | No | 1 if `expense_ratio` is within the valid industry range [0.1, 2.5], else 0. | Values outside range are flagged, not dropped, since some legitimately fall outside typical ranges (e.g. very small niche funds) and warrant manual review rather than automatic deletion. |

**Cleaning rules applied (source: scheme_performance.csv):**
- `return_pct` coerced to numeric: `%` signs stripped, non-numeric text (e.g. `"N/A"`) converted to NULL.
- `expense_ratio` checked against the valid range 0.1%–2.5%; out-of-range rows flagged via `expense_ratio_valid = 0`.

---

## 6. fact_aum — Assets Under Management (Fact, derived)

**Grain:** one row per fund per calendar month.

| Column      | Type | Nullable | Description |
|---|---|---|---|
| aum_id      | INTEGER (PK, autoincrement) | No | Surrogate key. |
| amfi_code   | INTEGER (FK → dim_fund) | No | Fund being measured. |
| year_month  | TEXT | No | Month in `YYYY-MM` format. |
| aum_value   | REAL | No | Estimated Assets Under Management for that fund at month-end, in ₹. |

> **Derivation note:** No raw `aum.csv` was supplied in the source data for this capstone. `fact_aum` is therefore **derived**, not loaded directly: it is computed as the cumulative net transaction flow per fund (`SIP + Lumpsum − Redemption`, running total) valued at that month's average NAV, scaled per 100 units. This is a simplified proxy for AUM suitable for this exercise; a production system would instead source AUM directly from a fund's disclosed monthly report. This derivation is documented here so the number is traceable and not mistaken for a directly-sourced fact.

---

## 7. Rejected / flagged records

| File | Contents |
|---|---|
| `data/processed/nav_history_rejects.csv` | NAV rows with `nav ≤ 0`, excluded from `fact_nav`. |
| `data/processed/investor_transactions_rejects.csv` | Transaction rows with `amount ≤ 0`, excluded from `fact_transactions`. |
| `data/processed/cleaning_log.txt` | Full run log: row counts in/out of each cleaning step, for audit purposes. |

---

## 8. Entity relationship summary

```
dim_fund (amfi_code PK) ─┬──< fact_nav (amfi_code FK, date_key FK)
                         ├──< fact_transactions (amfi_code FK, date_key FK)
                         ├──< fact_performance (amfi_code FK)
                         └──< fact_aum (amfi_code FK)

dim_date (date_key PK) ──┬──< fact_nav
                         └──< fact_transactions
```
