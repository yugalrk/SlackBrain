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

# Data & BI Knowledge Hub: what a captured message can be.
# "question" is not stored knowledge; it routes the message to the Q&A agent.
CATEGORIES = ["incident", "definition", "runbook", "til", "question"]

CHANNEL_ID = os.environ["SLACK_CHANNEL_ID"]
app = App(token=os.environ["SLACK_BOT_TOKEN"])
claude = anthropic.Anthropic()
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DB_PATH", BASE_DIR / "data" / "data-hub.db"))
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

# Full-text index over entries (SQLite FTS5). "External content": the text lives once,
# in entries; the index only stores search data. porter = match word forms
# (migrating ~ migration); triggers keep the index in step with every insert/update/delete.
_fts_exists = db.execute(
    "select 1 from sqlite_master where type='table' and name='entries_fts'").fetchone()
db.executescript("""
    create virtual table if not exists entries_fts using fts5(
        title, content, raw_text, tags,
        content='entries', content_rowid='id', tokenize='porter unicode61');
    create trigger if not exists entries_fts_ai after insert on entries begin
        insert into entries_fts(rowid, title, content, raw_text, tags)
        values (new.id, new.title, new.content, new.raw_text, new.tags);
    end;
    create trigger if not exists entries_fts_ad after delete on entries begin
        insert into entries_fts(entries_fts, rowid, title, content, raw_text, tags)
        values ('delete', old.id, old.title, old.content, old.raw_text, old.tags);
    end;
    create trigger if not exists entries_fts_au after update on entries begin
        insert into entries_fts(entries_fts, rowid, title, content, raw_text, tags)
        values ('delete', old.id, old.title, old.content, old.raw_text, old.tags);
        insert into entries_fts(rowid, title, content, raw_text, tags)
        values (new.id, new.title, new.content, new.raw_text, new.tags);
    end;
""")
if not _fts_exists:  # first start after upgrade: index the rows already saved
    db.execute("insert into entries_fts(entries_fts) values ('rebuild')")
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
    "You file a data & BI team's Slack messages into their Data & BI Knowledge Hub "
    "(Power BI, Power Automate, the data warehouse and its pipelines). "
    "For each message: write a short searchable title (max ~8 words, name the report, dataset "
    "or flow and the symptom); rewrite the content cleanly (fix typos, keep every technical "
    "detail: numbers, error messages, table and column names, DAX, settings, links; don't add "
    "facts); pick exactly one category; give 2 to 5 short lowercase tags (the tool like "
    "power-bi or power-automate, the report, dataset, table or flow like sales-dashboard or "
    "dim-customer, plus a topic like refresh, gateway, dax, data-quality or connections).\n"
    "Categories:\n"
    "- incident: something broke or was wrong (failed refresh, stale or wrong numbers, broken "
    "flow), with cause or fix\n"
    "- definition: how a metric or field is defined, which table is the source of truth, or a "
    "design decision about the data model or reports\n"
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
    "You are the support assistant for a data & BI team's Knowledge Hub (Power BI, Power "
    "Automate, the data warehouse). Sources: notes the team logged in Slack (search_entries: "
    "incidents, metric definitions, runbook tips, TILs) and the team's knowledge/ folder "
    "(list_docs, read_doc: data platform overview, metric definitions, runbooks, postmortems, "
    "support guide). Always call search_entries FIRST, then read the relevant docs; they are "
    "connected, so follow leads across them (report, dataset, table and flow names, error "
    "messages, decision IDs, dates). "
    "Structure every answer in this order: "
    "(1) one line with the direct answer; "
    "(2) '*From past team discussions:*' with bullets of what the team logged in Slack, each "
    "with its date (YYYY-MM-DD from created_at), newest first, or 'Nothing logged on this "
    "yet.' if no note is relevant; "
    "(3) '*From the docs:*' with bullets of what the knowledge/ files add (definitions, "
    "runbook steps, decisions, open action items), or 'No doc covers this.' if none do; "
    "(4) '*Next steps:*' with concrete checks (settings to change, queries, where to look in "
    "Power BI or Power Automate), only when relevant. "
    "Answer briefly in Slack "
    "mrkdwn: *bold* with single asterisks, bullet lists with '•'; no tables or headings. End with a 'Sources:' line naming the notes (by title) "
    "and doc files you used. If nothing relevant is found, say so plainly; don't invent facts."
)

QA_TOOLS = [
    {
        "name": "search_entries",
        "description": "Full-text search over saved notes (title, content, raw text, tags). "
                       "Matches any of the words in `query`, including other forms of a word "
                       "(migrating finds migration); rare words and title/tag matches rank "
                       "highest. Put \"exact phrases\" in double quotes; joined tokens like "
                       "svc-pbi-gateway or rpt.vw_dim_customer are matched as phrases. Synonyms are NOT "
                       "matched, so if results are thin, search again with other words. "
                       "Optionally filter by category or tag. Returns up to 10 notes, best "
                       "first. Use an empty query with a category or tag to list the newest notes.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "keywords, e.g. 'sales refresh failed'"},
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
        "description": "Read one file from knowledge/ by its file name, e.g. 'metric-definitions.md'.",
        "input_schema": {
            "type": "object",
            "properties": {"filename": {"type": "string"}},
            "required": ["filename"],
        },
    },
]


STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "did", "do", "does", "for",
    "from", "has", "have", "how", "i", "if", "in", "is", "it", "me", "my", "of", "on",
    "or", "should", "so", "that", "the", "this", "to", "was", "we", "what", "when",
    "where", "which", "who", "why", "with", "you",
}

# column weights for bm25 ranking: title, content, raw_text, tags
BM25_WEIGHTS = "10.0, 4.0, 1.0, 6.0"


def fts_query(query: str) -> str:
    """Turn free text into a safe FTS5 query: terms ORed together, best matches ranked first.
    "quoted text" and joined tokens (svc-pbi-gateway, rpt.vw_dim_customer) become
    exact phrases; every term is quoted, so user text can't inject FTS5 syntax."""
    terms: list[str] = []
    phrases = re.findall(r'"([^"]*)"', query)
    rest = re.sub(r'"[^"]*"', " ", query).replace('"', " ")  # stray quote: keep its words
    for chunk in phrases + rest.split():
        toks = re.findall(r"[a-z0-9]+", chunk.lower())
        if len(toks) == 1 and toks[0] in STOPWORDS:
            continue
        term = '"' + " ".join(toks) + '"' if toks else ""
        if term and term not in terms:
            terms.append(term)
    return " OR ".join(terms)


def search_entries(query: str, category: str | None = None, tag: str | None = None,
                   exclude_ts: str | None = None) -> list[dict]:
    """Full-text search over notes, ranked by BM25 (rare words and title/tag hits count most).
    An empty query with a category or tag lists the newest matching notes instead."""
    match = fts_query(query)
    params: list = []
    if match:
        sql = ("select e.created_at, e.title, e.content, e.raw_text, e.category, e.tags "
               "from entries_fts join entries e on e.id = entries_fts.rowid "
               "where entries_fts match ?")
        params.append(match)
    elif category or tag:
        sql = ("select e.created_at, e.title, e.content, e.raw_text, e.category, e.tags "
               "from entries e where 1=1")
    else:
        return []
    if exclude_ts:
        sql += " and e.slack_ts != ?"
        params.append(exclude_ts)
    if category:
        sql += " and e.category = ?"
        params.append(category)
    if tag:
        sql += " and e.tags like ?"
        params.append(f'%"{tag.strip().lstrip("#").lower()}"%')
    sql += (f" order by bm25(entries_fts, {BM25_WEIGHTS})" if match
            else " order by e.created_at desc, e.id desc")
    sql += " limit 10"
    return [{"created_at": created, "title": title, "category": cat,
             "tags": json.loads(tags or "[]"), "content": content or raw}
            for created, title, content, raw, cat, tags in db.execute(sql, params)]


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
