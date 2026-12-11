# SlackBrain: Engineering & Incident Knowledge Hub

A Slack bot that turns the findings engineers drop in Slack into a searchable knowledge base, and answers questions from it.

Engineers post things like *"auth-service returned 502s during the EU rollout because `db.pool.max` was 20"* or *"staging migrations need `ANALYZE` afterwards"*. A few weeks later someone asks *"why did auth fail last month?"* and the answer is buried in scrollback. This bot files every message as it arrives and answers questions in the thread, citing the notes and runbooks it used.

![Architecture](docs/architecture.svg)

## What it does

**1. Capture.** Every message in the hub channel is:
1. saved raw to SQLite first (`status = pending`), so an API error never loses it;
2. sent to Claude, which returns a title, cleaned content, a category and service tags as schema-validated JSON;
3. updated in place (`status = processed`, or `failed` for later reprocessing) and confirmed in the thread:
   > Saved as *incident*: auth-service 502s in EU rollout from low db.pool.max #auth-service #eu #rollout

| Category | Meaning |
|---|---|
| `incident` | something broke or degraded, with cause or fix |
| `architecture` | a design decision or why the system is built a certain way |
| `runbook` | how to do or debug something |
| `til` | a lesson learned, gotcha or tip |
| `question` | someone wants an answer (triggers Q&A, below) |

**2. Answer.** When a message is classified as a `question`, a second Claude call runs a tool loop (max 6 turns):

| Tool | Does |
|---|---|
| `search_entries` | SQLite FTS5 full-text search over logged notes, BM25-ranked (title and tag hits weigh most), word stemming, exact phrases; optional category/tag filter, top 10 |
| `list_docs` | lists the files in `knowledge/` |
| `read_doc` | reads one file from `knowledge/` (exact file names only, so no `../` escapes) |

The answer is posted in the thread and ends with a `Sources:` line.

## Repository layout

```
SlackBrain/
├── bot.py               Slack listener, storage, Claude filing + Q&A agent
├── seed.py              loads 8 example engineer posts through the real pipeline
├── knowledge/           team docs the agent can read
│   ├── architecture-overview.md
│   ├── on-call-guide.md
│   ├── onboarding-checklist.md
│   ├── postmortem-2026-11-eu-auth-502.md
│   ├── runbook-gateway-5xx.md
│   └── runbook-staging-db-migration.md
├── docs/
│   └── architecture.svg
├── data/                SQLite database (git-ignored, created on start)
├── .claude/
│   └── settings.json    blocks Claude Code from reading .env and data/
├── .env.example
└── pyproject.toml       managed with uv
```

## Setup

1. **Clone:** `git clone https://github.com/yugalrk/SlackBrain.git && cd SlackBrain`
2. **Slack app:** enable Socket Mode; bot scopes `channels:history` and `chat:write`; subscribe to the bot event `message.channels`. Create a channel such as `#eng-knowledge-hub` and `/invite` the bot.
3. **Config:** `cp .env.example .env` and fill in the Slack tokens, the channel ID and `ANTHROPIC_API_KEY`.
4. **Run:**
   ```bash
   uv sync
   uv run seed.py     # optional: pre-load example history
   uv run bot.py
   ```

Model and effort are configurable in `.env` (`CLAUDE_MODEL`, default `claude-sonnet-5-5`; `CLAUDE_EFFORT`, default `medium`).

## Demo script

Post these in the channel after seeding. Most answers need both logged notes and `knowledge/` docs:

| Ask | Should combine |
|---|---|
| Why did auth fail during the EU rollout, and is it fully fixed? | incident note + postmortem (the CI check action item is still open) |
| What should I watch out for when migrating staging? | migration runbook + `ANALYZE` TIL + "snapshot looks stuck" tip |
| offers-service pods keep restarting after a deploy, what do I check? | OOMKilled incident note + 5xx runbook (503 section) + ConfigMap gotcha |
| Has PayPay ever paid someone twice? | payouts note (only in Slack) + ADR-015 in the architecture overview |
| Who do I page for a SEV1 on payouts? | on-call guide |

Then post a new finding (for example *"TIL redis 7.2 upgrade needs the new ACL config, old one is ignored silently"*) and ask about it right away.

## Design choices

- **Save first, enrich second.** The raw row is written before any model call; `slack_ts` is unique, so Slack's retries never create duplicates.
- **Structured output via JSON schema**, with the category as an `enum`, so every row has a valid category without parsing free text.
- **One process, one file.** Small enough to read in one sitting; the Slack handler, storage and agent are separate functions.
- **Read-only, contained tools.** The agent can search notes and read files in `knowledge/`, nothing else.

## Production path

| Today | Next |
|---|---|
| SQLite, tags as JSON text | Postgres (e.g. Supabase) with `text[]` tags, service-role key server-side only |
| FTS5 full-text search (no synonyms) | Hybrid search: full-text plus pgvector embeddings |
| Claude calls inside the Slack handler | Background queue with retries, so bursts don't block event handling |
| One channel | Several channels (`#incidents`, `#eng-til`), per-channel access rules |
| Text only | File attachments (logs, screenshots, PDFs) processed into the hub |
| Checked by hand | Eval set of real questions with expected sources, run on every prompt or model change |
