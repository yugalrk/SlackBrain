# Runbook: running a database migration on staging

Staging is the dress rehearsal for production. Follow every step here so the prod run has no surprises.

## Before
1. Announce in #eng-deploys: service, migration ID, expected duration.
2. Check the migration is backwards-compatible (old code must run against the new schema): additive columns only, no renames in the same release.
3. Take a snapshot: `make db-snapshot ENV=staging DB=<db>`.

## Run
4. `make migrate ENV=staging SERVICE=<service>`
5. Watch lock waits: `Dashboards > Postgres > Locks`. Abort if any lock is held > 30s.

## After (do not skip)
6. **Run `ANALYZE` on every table the migration touched.** Large migrations leave planner statistics stale; the planner then picks sequential scans and endpoints time out. This caused the offers page timeouts on 2026-11-28.
   ```sql
   ANALYZE offers;
   ANALYZE offer_impressions;
   ```
7. Smoke test: `make smoke ENV=staging SERVICE=<service>`.
8. Compare p95 latency with the previous hour (`Dashboards > Service > Latency`). A jump > 30% usually means step 6 was missed.

## Rollback
- Run the down migration: `make migrate-down ENV=staging SERVICE=<service> TO=<previous_id>`.
- If that fails, restore the snapshot from step 3.
