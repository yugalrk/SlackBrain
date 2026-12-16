# SlackBrain: Data & BI Knowledge Hub

A Slack bot for data and BI teams. It turns the fixes and tips people drop in Slack about Power BI, Power Automate and the data warehouse into a searchable knowledge base, and answers questions from it.

People post things like *"the Sales refresh failed because the gateway service account password was rotated"* or *"the SharePoint 'when a file is created' trigger doesn't fire on overwrite"*. A few weeks later someone asks *"why is my dashboard showing old numbers?"* and the answer is buried in scrollback. This bot files every message as it arrives and answers questions in the thread, citing the notes and docs it used.

![Architecture](docs/architecture.svg)

## What it does

**1. Capture.** Every message in the hub channel is:
1. saved raw to SQLite first (`status = pending`), so an API error never loses it;
2. sent to Claude, which returns a title, cleaned content, a category and tags (tool, report or flow, topic) as schema-validated JSON;
3. updated in place (`status = processed`, or `failed` for later reprocessing) and confirmed in the thread:
   > Saved as *incident*: Sales dashboard stale after gateway password rotation #power-bi #sales-dashboard #refresh #gateway

| Category | Meaning |
|---|---|
| `incident` | something broke or was wrong (failed refresh, stale numbers, broken flow), with cause or fix |
| `definition` | how a metric is defined, which table is the source of truth, or a data model decision |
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
├── seed.py              loads 8 example team posts through the real pipeline
├── knowledge/           team docs the agent can read
│   ├── bi-support-guide.md
│   ├── data-platform-overview.md
│   ├── metric-definitions.md
│   ├── postmortem-2026-11-sales-dashboard-stale.md
│   ├── runbook-power-automate-flow-failures.md
│   └── runbook-powerbi-refresh-failures.md
├── docs/
│   └── architecture.svg
├── deploy/              hosting on a Linux VM: setup, systemd service, daily backup, update
├── data/                SQLite database (git-ignored, created on start)
├── .claude/
│   └── settings.json    blocks Claude Code from reading .env and data/
├── .env.example
└── pyproject.toml       managed with uv
```

## Setup

1. **Clone:** `git clone https://github.com/yugalrk/SlackBrain.git && cd SlackBrain`
2. **Slack app:** enable Socket Mode; bot scopes `channels:history` and `chat:write`; subscribe to the bot event `message.channels`. Create a channel such as `#data-bi-hub` and `/invite` the bot.
3. **Config:** `cp .env.example .env` and fill in the Slack tokens, the channel ID and `ANTHROPIC_API_KEY`.
4. **Run:**
   ```bash
   uv sync
   uv run seed.py     # optional: pre-load example history
   uv run bot.py
   ```

Model and effort are configurable in `.env` (`CLAUDE_MODEL`, default `claude-sonnet-5-5`; `CLAUDE_EFFORT`, default `medium`).

## Host it free on Google Cloud

The bot needs no public URL (Socket Mode only connects outwards), so one small always-on VM is enough.
Google Cloud's free tier includes one **e2-micro** VM per month in `us-west1`, `us-central1` or `us-east1`.
No Docker needed: `uv` installs Python 3.14 and the locked dependencies, and systemd keeps the bot running.

1. **Account:** sign up at [cloud.google.com/free](https://cloud.google.com/free) (a card is needed for verification). Set a budget alert at $1 so any charge is noticed.
2. **VM:** Compute Engine → Create instance: machine type **e2-micro**, one of the regions above, a Debian image, a **standard** persistent disk of up to 30 GB. No firewall changes are needed.
3. **Set up:** click **SSH** on the VM, then run:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/yugalrk/SlackBrain/main/deploy/setup.sh | sudo bash
   ```
4. **Tokens:** `sudo nano /opt/slackbrain/.env` and fill in the four values (the file is readable only by the bot's user).
5. **Start:** `sudo systemctl enable --now slackbrain`. Optional seed: `cd /opt/slackbrain && sudo -u slackbrain .venv/bin/python seed.py`.
6. **Stop any other copy** (for example on your laptop). Slack splits events between connected copies.

| Task | Command |
|---|---|
| Watch the log | `sudo journalctl -u slackbrain -f` |
| Restart | `sudo systemctl restart slackbrain` |
| Deploy the latest code from GitHub | `sudo bash /opt/slackbrain/deploy/update.sh` |
| Backups | daily at 03:30 to `/opt/slackbrain/backups/`, last 7 kept |

Free-tier terms can change, and network traffic beyond the free allowance may cost a few cents. Check the billing page after the first month.

## Demo script

Post these in the channel after seeding. Most answers need both logged notes and `knowledge/` docs:

| Ask | Should combine |
|---|---|
| Why was the Sales dashboard showing old numbers last month, and is it fully fixed? | incident note + postmortem (the refresh-failure alert flow is still open) |
| My refresh fails with "contains a duplicate value", what do I do? | refresh runbook + `dim_customer` TIL from the CRM merge |
| Our Power Automate flow stopped working, what should I check? | flow runbook + "owner left" connections note + SharePoint trigger gotcha + 429 tip |
| Why doesn't our Net Revenue match the Finance P&L? | Slack heads-up + metric definitions |
| Who do I contact if the finance report is wrong during month-end? | support guide (P1, month-end freeze) |

Then post a new finding (for example *"TIL the Regional sales report needs the RLS role re-assigned after republishing"*) and ask about it right away.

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
| One channel | Several channels (`#bi-support`, `#data-platform`), per-channel access rules |
| Text only | File attachments (logs, screenshots, PDFs) processed into the hub |
| Checked by hand | Eval set of real questions with expected sources, run on every prompt or model change |
