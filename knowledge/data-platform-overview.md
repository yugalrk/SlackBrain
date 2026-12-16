# Data platform overview

How data gets from source systems into the reports people use. Owner: Data & BI team.

## Flow

```
CRM, ERP, web shop  →  nightly loads  →  warehouse (SQL)  →  Power BI semantic models  →  reports & dashboards
                                              ↑                          ↓
                                    Power Automate flows        email/Teams alerts, file uploads
```

- **Warehouse:** SQL database, schemas `stg` (raw loads), `dw` (cleaned tables) and `rpt` (views for Power BI).
  The nightly load starts at 01:00 and normally finishes by 05:30.
- **On-premises data gateway:** `gw-bi-prod` connects the Power BI service to the warehouse.
  It signs in with the service account `svc-pbi-gateway`.
- **Power BI workspaces:** `BI - Prod` (certified content only), `BI - Dev`, and one workspace per business area.
- **Power Automate:** shared flows live in the `Data & BI` environment and run on the service account `svc-automate`.

## Main semantic models

| Model | Mode | Refresh | Main reports | Source views |
|---|---|---|---|---|
| Sales | Import | 06:30 and 12:30 | Sales dashboard, Regional sales | `rpt.vw_fact_sales`, `rpt.vw_dim_customer` |
| Orders | Import, incremental refresh | 06:45 | Order tracking | `rpt.vw_fact_orders` |
| Finance | Import | 07:00 | Monthly P&L, Net revenue bridge | `rpt.vw_fact_gl` |
| Inventory | DirectQuery | live | Inventory report | `dw.inventory_snapshot` |

Refreshes are scheduled after the nightly load. If the load runs late, the 06:30 refresh picks up yesterday's data.

## Decisions

- **DEC-002: one certified Sales model.** All sales reports connect to the certified Sales model in `BI - Prod`.
  Reports must not import their own copy of the sales tables.
- **DEC-004: move Inventory from DirectQuery to Import.** DirectQuery makes the Inventory report slow (8–15 s per visual).
  Planned for when the nightly load reliably finishes before 06:00.
- **DEC-006: service accounts own shared things.** Gateway data sources, Power BI dataset credentials and the connections
  of any flow used by more than one person must use service accounts (`svc-pbi-gateway`, `svc-automate`), never a
  personal account. Personal connections break when the person leaves or changes their password.
- **DEC-007: definitions live in one place.** Metric definitions are in `metric-definitions.md`. DAX measures in the
  Sales and Finance models must match them.
