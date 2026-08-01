-- ================================================================
-- Bluestock Mutual Fund Analytics — Star Schema
-- SQLite DDL
-- ================================================================
-- Design notes:
--   * dim_fund and dim_date are the shared dimension tables.
--   * fact_nav, fact_transactions, fact_performance, fact_aum are
--     fact tables at different grains, each referencing dim_fund
--     and dim_date via surrogate/natural keys.
--   * amfi_code is used as the natural key for dim_fund (AMFI's own
--     scheme code is already unique and stable, so no surrogate key
--     is introduced).
--   * dim_date uses an integer YYYYMMDD surrogate key (date_key) —
--     standard practice so fact tables join on a compact integer.
-- ================================================================

PRAGMA foreign_keys = ON;

-- ----------------------------------------------------------------
-- DIMENSION: dim_fund
-- ----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_fund (
    amfi_code     INTEGER PRIMARY KEY,      -- natural key, AMFI scheme code
    scheme_name   TEXT NOT NULL,
    category      TEXT,                     -- Equity / Debt / Hybrid / ELSS / Index
    amc_name      TEXT                      -- Asset Management Company
);

-- ----------------------------------------------------------------
-- DIMENSION: dim_date
-- ----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_date (
    date_key      INTEGER PRIMARY KEY,      -- YYYYMMDD, e.g. 20260201
    full_date     TEXT NOT NULL,            -- ISO date 'YYYY-MM-DD'
    year          INTEGER NOT NULL,
    month         INTEGER NOT NULL,
    month_name    TEXT NOT NULL,
    day           INTEGER NOT NULL,
    quarter       INTEGER NOT NULL,
    day_of_week   TEXT NOT NULL,
    is_weekend    INTEGER NOT NULL          -- 0 / 1
);

-- ----------------------------------------------------------------
-- FACT: fact_nav  (grain: 1 row per fund per calendar day)
-- ----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_nav (
    nav_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    amfi_code     INTEGER NOT NULL,
    date_key      INTEGER NOT NULL,
    nav           REAL NOT NULL CHECK (nav > 0),
    FOREIGN KEY (amfi_code) REFERENCES dim_fund(amfi_code),
    FOREIGN KEY (date_key)  REFERENCES dim_date(date_key),
    UNIQUE (amfi_code, date_key)
);

-- ----------------------------------------------------------------
-- FACT: fact_transactions  (grain: 1 row per investor transaction)
-- ----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_transactions (
    transaction_id   TEXT PRIMARY KEY,       -- natural key from source system
    investor_id      TEXT NOT NULL,
    amfi_code        INTEGER NOT NULL,
    date_key         INTEGER NOT NULL,
    transaction_type TEXT NOT NULL CHECK (transaction_type IN ('SIP','Lumpsum','Redemption')),
    amount           REAL NOT NULL CHECK (amount > 0),
    state             TEXT,
    kyc_status       TEXT CHECK (kyc_status IN ('Verified','Pending','Rejected','Unknown')),
    FOREIGN KEY (amfi_code) REFERENCES dim_fund(amfi_code),
    FOREIGN KEY (date_key)  REFERENCES dim_date(date_key)
);

-- ----------------------------------------------------------------
-- FACT: fact_performance  (grain: 1 row per fund per return period)
-- ----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_performance (
    performance_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    amfi_code           INTEGER NOT NULL,
    period               TEXT NOT NULL,        -- '1M','3M','6M','1Y','3Y','5Y'
    return_pct           REAL,                  -- NULL if source value was unparseable
    return_anomaly_flag  INTEGER NOT NULL DEFAULT 0,   -- 1 if |return_pct| > 100
    expense_ratio        REAL,
    expense_ratio_valid  INTEGER NOT NULL DEFAULT 1,   -- 1 if within [0.1, 2.5]
    FOREIGN KEY (amfi_code) REFERENCES dim_fund(amfi_code),
    UNIQUE (amfi_code, period)
);

-- ----------------------------------------------------------------
-- FACT: fact_aum  (grain: 1 row per fund per month — derived table)
-- AUM (Assets Under Management) is derived here as a monthly
-- snapshot built from net transaction flow, since no separate
-- aum.csv was supplied in the raw data. See data_dictionary.md for
-- the exact derivation formula.
-- ----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_aum (
    aum_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    amfi_code     INTEGER NOT NULL,
    year_month    TEXT NOT NULL,            -- 'YYYY-MM'
    aum_value     REAL NOT NULL,
    FOREIGN KEY (amfi_code) REFERENCES dim_fund(amfi_code),
    UNIQUE (amfi_code, year_month)
);

-- ----------------------------------------------------------------
-- Helpful indexes for common analytical query patterns
-- ----------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_fact_nav_fund_date        ON fact_nav (amfi_code, date_key);
CREATE INDEX IF NOT EXISTS idx_fact_txn_fund              ON fact_transactions (amfi_code);
CREATE INDEX IF NOT EXISTS idx_fact_txn_date               ON fact_transactions (date_key);
CREATE INDEX IF NOT EXISTS idx_fact_txn_type               ON fact_transactions (transaction_type);
CREATE INDEX IF NOT EXISTS idx_fact_perf_fund              ON fact_performance (amfi_code);
CREATE INDEX IF NOT EXISTS idx_fact_aum_fund_month         ON fact_aum (amfi_code, year_month);
