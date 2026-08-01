-- ================================================================
-- Bluestock Mutual Fund Analytics — Analytical Queries
-- Run against bluestock_mf.db
-- ================================================================

-- ----------------------------------------------------------------
-- Q1. Top 5 funds by latest AUM
-- ----------------------------------------------------------------
SELECT f.amfi_code, f.scheme_name, a.year_month, a.aum_value
FROM fact_aum a
JOIN dim_fund f ON f.amfi_code = a.amfi_code
WHERE a.year_month = (SELECT MAX(year_month) FROM fact_aum)
ORDER BY a.aum_value DESC
LIMIT 5;

-- ----------------------------------------------------------------
-- Q2. Average NAV per month (across all funds)
-- ----------------------------------------------------------------
SELECT d.year, d.month, d.month_name, ROUND(AVG(n.nav), 4) AS avg_nav
FROM fact_nav n
JOIN dim_date d ON d.date_key = n.date_key
GROUP BY d.year, d.month
ORDER BY d.year, d.month;

-- ----------------------------------------------------------------
-- Q3. SIP Year-over-Year (YoY) growth in total invested amount
-- ----------------------------------------------------------------
WITH sip_by_year AS (
    SELECT d.year, SUM(t.amount) AS total_sip
    FROM fact_transactions t
    JOIN dim_date d ON d.date_key = t.date_key
    WHERE t.transaction_type = 'SIP'
    GROUP BY d.year
)
SELECT year,
       total_sip,
       LAG(total_sip) OVER (ORDER BY year) AS prev_year_sip,
       ROUND(
         100.0 * (total_sip - LAG(total_sip) OVER (ORDER BY year))
         / LAG(total_sip) OVER (ORDER BY year), 2
       ) AS yoy_growth_pct
FROM sip_by_year
ORDER BY year;

-- ----------------------------------------------------------------
-- Q4. Transactions by state
-- ----------------------------------------------------------------
SELECT state, COUNT(*) AS num_transactions, ROUND(SUM(amount), 2) AS total_amount
FROM fact_transactions
GROUP BY state
ORDER BY total_amount DESC;

-- ----------------------------------------------------------------
-- Q5. Funds with expense_ratio < 1% (latest period per fund)
-- ----------------------------------------------------------------
SELECT f.amfi_code, f.scheme_name, p.period, p.expense_ratio
FROM fact_performance p
JOIN dim_fund f ON f.amfi_code = p.amfi_code
WHERE p.expense_ratio < 1.0
ORDER BY p.expense_ratio ASC;

-- ----------------------------------------------------------------
-- Q6. Fund category-level performance summary (avg 1Y return, avg expense ratio)
-- ----------------------------------------------------------------
SELECT f.category,
       ROUND(AVG(CASE WHEN p.period = '1Y' THEN p.return_pct END), 2) AS avg_1y_return,
       ROUND(AVG(p.expense_ratio), 3) AS avg_expense_ratio,
       COUNT(DISTINCT f.amfi_code) AS num_funds
FROM dim_fund f
JOIN fact_performance p ON p.amfi_code = f.amfi_code
GROUP BY f.category
ORDER BY avg_1y_return DESC;

-- ----------------------------------------------------------------
-- Q7. Investor KYC status breakdown (share of transactions by KYC status)
-- ----------------------------------------------------------------
SELECT kyc_status,
       COUNT(*) AS num_transactions,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM fact_transactions), 2) AS pct_of_total
FROM fact_transactions
GROUP BY kyc_status
ORDER BY num_transactions DESC;

-- ----------------------------------------------------------------
-- Q8. Top 5 investors by total invested amount (SIP + Lumpsum, excluding Redemptions)
-- ----------------------------------------------------------------
SELECT investor_id, ROUND(SUM(amount), 2) AS total_invested, COUNT(*) AS num_transactions
FROM fact_transactions
WHERE transaction_type IN ('SIP', 'Lumpsum')
GROUP BY investor_id
ORDER BY total_invested DESC
LIMIT 5;

-- ----------------------------------------------------------------
-- Q9. Month-over-month NAV growth rate per fund (using window function)
-- ----------------------------------------------------------------
WITH monthly_nav AS (
    SELECT f.amfi_code, f.scheme_name, d.year, d.month,
           ROUND(AVG(n.nav), 4) AS avg_nav
    FROM fact_nav n
    JOIN dim_fund f ON f.amfi_code = n.amfi_code
    JOIN dim_date d ON d.date_key = n.date_key
    GROUP BY f.amfi_code, d.year, d.month
)
SELECT amfi_code, scheme_name, year, month, avg_nav,
       ROUND(
         100.0 * (avg_nav - LAG(avg_nav) OVER (PARTITION BY amfi_code ORDER BY year, month))
         / LAG(avg_nav) OVER (PARTITION BY amfi_code ORDER BY year, month), 2
       ) AS mom_growth_pct
FROM monthly_nav
ORDER BY amfi_code, year, month;

-- ----------------------------------------------------------------
-- Q10. Net fund flow (SIP + Lumpsum - Redemption) per fund per year
-- ----------------------------------------------------------------
SELECT f.scheme_name, d.year,
       ROUND(SUM(CASE WHEN t.transaction_type IN ('SIP','Lumpsum') THEN t.amount ELSE 0 END), 2) AS inflow,
       ROUND(SUM(CASE WHEN t.transaction_type = 'Redemption' THEN t.amount ELSE 0 END), 2) AS outflow,
       ROUND(
         SUM(CASE WHEN t.transaction_type IN ('SIP','Lumpsum') THEN t.amount ELSE 0 END)
         - SUM(CASE WHEN t.transaction_type = 'Redemption' THEN t.amount ELSE 0 END), 2
       ) AS net_flow
FROM fact_transactions t
JOIN dim_fund f ON f.amfi_code = t.amfi_code
JOIN dim_date d ON d.date_key = t.date_key
GROUP BY f.scheme_name, d.year
ORDER BY d.year, net_flow DESC;
