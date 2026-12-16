# Runbook: Power BI refresh failures

Start in the Power BI service: open the semantic model → **Refresh history**, and read the error message.
Then find the matching section below.

## "The credentials provided ... are invalid"
1. Check whether the service account password changed (ask IT, or check the rotation notices).
2. Update it under the model's **Settings → Data source credentials**.
3. If the source goes through the gateway, also update it under **Manage connections and gateways** on `gw-bi-prod`.
4. Refresh manually, then refresh the other models that use the same source.
See `postmortem-2026-11-sales-dashboard-stale.md`.

## "The on-premises data gateway is offline" / "unreachable"
1. Check the gateway status under **Manage connections and gateways**.
2. If it is offline, ask IT to check that the server is up and the gateway service is running.
3. After it is back, refresh the models whose scheduled refresh was missed.

## "Column 'X' in Table 'Y' contains a duplicate value ... one side of a many-to-one relationship"
A dimension table has duplicate keys, so the relationship cannot be built.
1. Find the duplicates in the warehouse, for example:
   `select customer_id, count(*) from rpt.vw_dim_customer group by customer_id having count(*) > 1`
2. Fix it at the source or deduplicate in the `rpt` view. Do not just change the relationship to many-to-many.
3. Refresh again.

## Refresh timed out
- Refreshes on shared capacity (Pro) stop after 2 hours; on Premium capacity after 5 hours.
- For large fact tables, set up **incremental refresh** so only recent data reloads.
- Remove columns the reports don't use, especially high-cardinality text columns.

## Refresh succeeded but numbers are old
The refresh ran before the nightly warehouse load finished. Check the load end time, then refresh manually.
If this keeps happening, move the scheduled refresh later.
