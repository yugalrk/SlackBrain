import json
import logging
import os
import re
import sqlite3
import sys
from pathlib import Path

import truststore

# Verify TLS with the OS certificate store (works behind corporate TLS proxies,
# which Python's stricter default verification can reject).
truststore.inject_into_ssl()

import anthropic
from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")

load_dotenv()

REQUIRED = [
    "SLACK_BOT_TOKEN",
    "SLACK_APP_TOKEN",
    "SLACK_CHANNEL_ID",
    "ANTHROPIC_API_KEY",
]
missing = [k for k in REQUIRED if not os.getenv(k)]
if missing:
    sys.exit(f"Missing env vars in .env: {', '.join(missing)}")

# --- AI config (override in .env) ---
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
CLAUDE_EFFORT = os.getenv("CLAUDE_EFFORT", "medium")  # low | medium | high | xhigh | max
if CLAUDE_EFFORT not in {"low", "medium", "high", "xhigh", "max"}:
    sys.exit(f"CLAUDE_EFFORT must be low/medium/high/xhigh/max, got {CLAUDE_EFFORT!r}")

# Engineering & Incident Knowledge Hub: what a captured message can be.
# "question" is not stored knowledge; it routes the message to the Q&A agent.
CATEGORIES = ["incident", "architecture", "runbook", "til", "question"]

CHANNEL_ID = os.environ["SLACK_CHANNEL_ID"]
app = App(token=os.environ["SLACK_BOT_TOKEN"])
claude = anthropic.Anthropic()
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DB_PATH", BASE_DIR / "data" / "eng-hub.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
db = sqlite3.connect(DB_PATH, check_same_thread=False)
_cat_list = ",".join(f"'{c}'" for c in CATEGORIES)
db.execute(
    f"""create table if not exists entries (
        id            integer primary key autoincrement,
        created_at    text default current_timestamp,
        slack_ts      text unique,          -- idempotency key: Slack retries never duplicate
        slack_channel text,
        slack_user    text,
        raw_text      text not null,
        title         text,
        content       text,
        category      text check (category in ({_cat_list})),
        tags          text default '[]',    -- JSON array (SQLite has no text[])
        status        text default 'pending' -- pending | processed | failed
    )"""
)
db.commit()


def clean_text(text: str) -> str:
    """Keep only letters, digits and spaces; each run of other chars becomes one space."""
    text = re.sub(r"[^A-Za-z0-9\s]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def save_raw(ts: str, user: str, raw: str, cleaned: str, channel: str = "") -> bool:
    """Insert the message before any AI processing so nothing is lost.
    Returns True only if a new row was inserted."""
    try:
        db.execute(
            "insert into entries (slack_ts, slack_channel, slack_user, raw_text, content, status) "
            "values (?, ?, ?, ?, ?, 'pending')",
            (ts, channel, user, raw, cleaned),
        )
        db.commit()
        log.info("saved ts=%s raw=%r cleaned=%r", ts, raw, cleaned)
        return True
    except sqlite3.IntegrityError:
        log.info("duplicate ts=%s, ignored", ts)
    except Exception as e:
        log.error("failed to save ts=%s: %s", ts, e)
    return False


PROCESS_SYSTEM = (
    "You file engineers' Slack messages into the team's Engineering & Incident Knowledge Hub. "
    "For each message: write a short searchable title (max ~8 words, name the service and "
    "symptom); rewrite the content cleanly (fix typos, keep every technical detail: numbers, "
    "config keys, commands, error codes, links; don't add facts); pick exactly one category; "
    "give 2 to 5 short lowercase tags (service names like auth-service, tech like postgres or "
    "redis, environment like staging or eu, plus a topic like rollout or migration).\n"
    "Categories:\n"
    "- incident: something broke or degraded (outage, errors, latency), with cause or fix\n"
    "- architecture: a design decision, system structure, or why something is built a way\n"
    "- runbook: how to do or debug something, step by step or a check to run\n"
    "- til: a lesson learned, gotcha, or tip worth remembering\n"
    "- question: the person is asking something and wants an answer"
)

ENTRY_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "content": {"type": "string"},
        "category": {"type": "string", "enum": CATEGORIES},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "content", "category", "tags"],
    "additionalProperties": False,
}


def classify(raw: str) -> dict:
    """Ask Claude for title, cleaned content, category and tags as JSON."""
    resp = claude.beta.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=16000,
        system=PROCESS_SYSTEM,
        messages=[{"role": "user", "content": raw}],
        output_config={
            "effort": CLAUDE_EFFORT,
            "format": {"type": "json_schema", "schema": ENTRY_SCHEMA},
        },
        # if a safety classifier declines, the API retries on a fallback model
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"model refused: {resp.stop_details}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("hit max_tokens before finishing")
    text = next(b.text for b in resp.content if b.type == "text")
    data = json.loads(text)
    # normalise tags: lowercase, no '#', unique, max 5
    tags = []
    for t in data["tags"]:
        t = t.strip().lstrip("#").lower()
        if t and t not in tags:
            tags.append(t)
    data["tags"] = tags[:5]
    return data


def process_entry(ts: str, raw: str) -> dict | None:
    """Run Claude on a saved row and update it. Returns the result or None on failure."""
    try:
        data = classify(raw)
        db.execute(
            "update entries set title=?, content=?, category=?, tags=?, status='processed' "
            "where slack_ts=?",
            (data["title"], data["content"], data["category"], json.dumps(data["tags"]), ts),
        )
        db.commit()
        log.info("processed ts=%s category=%s title=%r tags=%s",
                 ts, data["category"], data["title"], data["tags"])
        return data
    except Exception as e:
        db.execute("update entries set status='failed' where slack_ts=?", (ts,))
        db.commit()
        log.error("failed to process ts=%s: %s", ts, e)
        return None


# ---------------- Q&A: answer questions from logged notes + knowledge/ ----------------

DOCS_DIR = BASE_DIR / "knowledge"
MAX_TOOL_TURNS = 6

ANSWER_SYSTEM = (
    "You are the on-call assistant for an engineering team's Incident & Knowledge Hub. "
    "Sources: notes engineers logged in Slack (search_entries: incidents, architecture "
    "decisions, runbook tips, TILs) and the team's knowledge/ folder (list_docs, read_doc: "
    "postmortems, runbooks, architecture overview, on-call guide). Search the notes and "
    "read the relevant docs before answering; they are connected, so follow leads across "
    "them (service names, error codes, config keys, dates). Lead with the direct answer, "
    "then concrete steps or checks (commands, config values, dashboards) when relevant. "
    "Answer briefly in Slack "
    "mrkdwn: *bold* with single asterisks, bullet lists with '•'; no tables or headings. End with a 'Sources:' line naming the notes (by title) "
    "and doc files you used. If nothing relevant is found, say so plainly; don't invent facts."
)

QA_TOOLS = [
    {
        "name": "search_entries",
        "description": "Search saved notes. Matches any of the words in `query` against title, "
                       "content and raw text; optionally filter by category or tag. "
                       "Returns up to 10 notes, best matches first. Use an empty query with a "
                       "category or tag to list notes.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "keywords, e.g. 'japan payout'"},
                "category": {"type": "string", "enum": CATEGORIES},
                "tag": {"type": "string", "description": "a single lowercase tag"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_docs",
        "description": "List the files in the knowledge/ folder with their sizes.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "read_doc",
        "description": "Read one file from knowledge/ by its file name, e.g. 'on-call-guide.md'.",
        "input_schema": {
            "type": "object",
            "properties": {"filename": {"type": "string"}},
            "required": ["filename"],
        },
    },
]


def search_entries(query: str, category: str | None = None, tag: str | None = None,
                   exclude_ts: str | None = None) -> list[dict]:
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2]
    sql = ("select slack_ts, created_at, title, content, raw_text, category, tags "
           "from entries where 1=1")
    params: list = []
    if exclude_ts:
        sql += " and slack_ts != ?"
        params.append(exclude_ts)
    if category:
        sql += " and category = ?"
        params.append(category)
    if tag:
        sql += " and tags like ?"
        params.append(f'%"{tag.lower()}"%')
    rows = db.execute(sql, params).fetchall()
    results = []
    for ts, created, title, content, raw, cat, tags in rows:
        haystack = f"{title or ''} {content or ''} {raw} {tags}".lower()
        score = sum(w in haystack for w in words)
        if words and score == 0:
            continue
        results.append((score, {"created_at": created, "title": title, "category": cat,
                                "tags": json.loads(tags or "[]"), "content": content or raw}))
    results.sort(key=lambda r: r[0], reverse=True)
    return [r for _, r in results[:10]]


def list_docs() -> list[dict]:
    return [{"filename": p.name, "bytes": p.stat().st_size}
            for p in sorted(DOCS_DIR.iterdir()) if p.is_file()]


def read_doc(filename: str) -> str:
    # only plain file names that exist directly in knowledge/ (blocks ../ and absolute paths)
    allowed = {p.name for p in DOCS_DIR.iterdir() if p.is_file()}
    if filename not in allowed:
        raise ValueError(f"unknown doc {filename!r}; available: {sorted(allowed)}")
    return (DOCS_DIR / filename).read_text(encoding="utf-8", errors="replace")


def run_tool(name: str, args: dict, question_ts: str) -> str:
    if name == "search_entries":
        return json.dumps(search_entries(args.get("query", ""), args.get("category"),
                                         args.get("tag"), exclude_ts=question_ts))
    if name == "list_docs":
        return json.dumps(list_docs())
    if name == "read_doc":
        return read_doc(args["filename"])
    raise ValueError(f"unknown tool {name}")


def answer_question(question: str, question_ts: str) -> str:
    """Tool loop: Claude searches notes and docs until it can answer."""
    messages = [{"role": "user", "content": question}]
    for turn in range(MAX_TOOL_TURNS):
        resp = claude.beta.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=16000,
            system=ANSWER_SYSTEM,
            tools=QA_TOOLS,
            messages=messages,
            output_config={"effort": CLAUDE_EFFORT},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            return "Sorry, I can't help with that one."
        # keep the full content (incl. thinking blocks) so the next turn is valid
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            return "\n".join(b.text for b in resp.content if b.type == "text").strip()
        results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            log.info("tool %s %s", block.name, block.input)
            try:
                out = run_tool(block.name, block.input, question_ts)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": out})
            except Exception as e:
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": str(e), "is_error": True})
        messages.append({"role": "user", "content": results})
    return "I ran out of search steps before finding a full answer."


@app.event("message")
def handle_message(event, say):
    if event.get("channel") != CHANNEL_ID:
        return
    if event.get("bot_id") or event.get("subtype"):
        return
    raw = event.get("text", "")
    ts = event["ts"]
    if not save_raw(ts, event.get("user", ""), raw, clean_text(raw), event.get("channel", "")):
        return
    data = process_entry(ts, raw)
    if not data:
        say(text="Saved, but AI processing failed (will need a retry).", thread_ts=ts)
        return
    tags = " ".join(f"#{t}" for t in data["tags"])
    say(text=f"Saved as *{data['category']}*: {data['title']} {tags}", thread_ts=ts)
    if data["category"] == "question":
        try:
            say(text=answer_question(raw, ts), thread_ts=ts)
        except Exception as e:
            log.error("failed to answer ts=%s: %s", ts, e)
            say(text="I couldn't answer that right now (error logged).", thread_ts=ts)


if __name__ == "__main__":
    log.info("Starting bot in Socket Mode, listening on channel %s (model=%s, effort=%s)",
             CHANNEL_ID, CLAUDE_MODEL, CLAUDE_EFFORT)
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
