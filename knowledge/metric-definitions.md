# Metric definitions

The agreed definitions for the numbers in our reports (see DEC-007 in `data-platform-overview.md`).
If a report shows a different number, the report is wrong, or it is using a different definition on purpose and says so.

## Net Revenue
- **Definition:** gross sales − discounts − refunds. Excludes tax, shipping fees and intercompany sales.
- **Refund timing:** refunds count in the month of the **original order** (order date).
- **DAX measure:** `[Net Revenue]` in the Sales model.
- **Source:** `rpt.vw_fact_sales`.
- **Known difference with Finance:** the Finance P&L (general ledger) books refunds in the month of the **refund**.
  Month-end Net Revenue in the Sales dashboard and the Finance P&L can differ by 1–3% for this reason.
  Both are correct for their purpose. Use the Finance P&L for anything external.

## Active Customer
- **Definition:** a customer with at least one paid order in the last 90 days, counted at the end of the period.
- **DAX measure:** `[Active Customers]` in the Sales model.
- **Source:** `rpt.vw_dim_customer` joined to `rpt.vw_fact_sales`. `customer_id` must be unique in `vw_dim_customer`.

## Gross Margin %
- **Definition:** (Net Revenue − cost of goods sold) ÷ Net Revenue.
- **DAX measure:** `[Gross Margin %]` in the Finance model, using `DIVIDE()` so empty months show blank, not an error.

## Order Lead Time
- **Definition:** working days from order placed to order shipped. Cancelled orders are excluded.
- **DAX measure:** `[Avg Lead Time (days)]` in the Orders model.
