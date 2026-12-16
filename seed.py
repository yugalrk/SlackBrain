"""Seed the knowledge hub with messages the data & BI team 'posted' over the last weeks.

Runs each one through the same pipeline as a live Slack message
(save raw -> Claude -> update row), so the demo starts with history.
Usage: uv run seed.py
"""
import bot

SEED_MESSAGES = [
    "sales dashboard was showing tuesday's numbers until thursday. scheduled refresh had been failing since IT "
    "rotated the svc-pbi-gateway password on 12 nov. updated creds in dataset settings > data source credentials, "
    "manual refresh ok at 10:20",
    "TIL if a refresh fails with 'contains a duplicate value ... one side of a many-to-one relationship' check "
    "dim_customer first. the CRM merge on 20 nov created duplicate customer_ids, we now dedupe in "
    "rpt.vw_dim_customer with row_number()",
    "power automate 'Daily KPI email' flow broke because its outlook + sharepoint connections belonged to someone "
    "who left. rebuilt them on svc-automate. shared flows should always use the service account",
    "heads up: our Net Revenue measure counts refunds by order date, finance counts them by refund date, so "
    "month end numbers differ 1-3%. both are right, check metric definitions before escalating",
    "Orders dataset refresh hit the 2h timeout on shared capacity after the 2024 backfill. turned on incremental "
    "refresh (keep 5 years, refresh last 10 days), full refresh now takes 12 min",
    "gotcha: sharepoint 'when a file is created' trigger does NOT fire when someone overwrites the existing file. "
    "the finance forecast upload flow needs 'when a file is created or modified'",
    "update on DEC-004: moving the inventory report from directquery to import is pushed to january, the nightly "
    "load still finishes after 6am too often",
    "flows calling the warehouse API get 429s when the apply to each runs in parallel. set concurrency control "
    "to 1 on the loop and it's fine",
]

if __name__ == "__main__":
    for i, raw in enumerate(SEED_MESSAGES, 1):
        ts = f"seed-{i}"
        if bot.save_raw(ts, "seed", raw, bot.clean_text(raw), bot.CHANNEL_ID):
            d = bot.process_entry(ts, raw)
            print(f"{i}. {d['category']:<12} {d['title']}  {d['tags']}" if d else f"{i}. FAILED")
        else:
            print(f"{i}. already seeded")
