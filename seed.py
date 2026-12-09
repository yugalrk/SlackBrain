"""Seed the knowledge hub with messages engineers 'posted' over the last weeks.

Runs each one through the same pipeline as a live Slack message
(save raw -> Claude -> update row), so the demo starts with history.
Usage: uv run seed.py
"""
import bot

SEED_MESSAGES = [
    "auth-service 502s in the EU rollout were because db.pool.max was still 20 (copied from staging values). "
    "bumped to 80 in values-eu.yaml, errors gone at 09:44",
    "TIL after a migration on the offers db you MUST run ANALYZE.. we skipped it on staging 28 nov, "
    "planner went to seq scans and the offers page timed out for ~20 min",
    "3 dec: offers-service pods OOMKilled right after the recommender model bump to v2.3. raised memory "
    "limit 1Gi -> 2Gi, smart_offers_v2 flag stays at 10% until we profile it",
    "payouts heads up!! a retry in payouts-service generated a NEW Idempotency-Key and PayPay paid one "
    "user twice (3000 yen). fix is PR #4812, always reuse the key on retries",
    "if gateway shows 504s in EU but auth looks healthy, check eu-nat-1 connection count first. "
    "we hit 52k yesterday during the push campaign",
    "gotcha: kubectl rollout undo does NOT roll back configmaps, you have to re-apply the old one from git",
    "update on ADR-014: redis session migration pushed to feb, blocked on redis cluster upgrade to 7.2 in eu-central",
    "make db-snapshot for the offers db on staging takes ~6 min, it looks stuck but it isn't, don't ctrl-c it",
]

if __name__ == "__main__":
    for i, raw in enumerate(SEED_MESSAGES, 1):
        ts = f"seed-{i}"
        if bot.save_raw(ts, "seed", raw, bot.clean_text(raw), bot.CHANNEL_ID):
            d = bot.process_entry(ts, raw)
            print(f"{i}. {d['category']:<12} {d['title']}  {d['tags']}" if d else f"{i}. FAILED")
        else:
            print(f"{i}. already seeded")
