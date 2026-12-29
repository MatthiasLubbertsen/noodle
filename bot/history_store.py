import datetime
import json
import re
import logging
import sqlite3
import threading

import config
from bot import embed_queue
from bot.embeddings import embed_text
from bot.tz import AMSTERDAM_TZ

logger = logging.getLogger("noodle")


def init_db() -> None:
    """create the persistent memory db/table if they don't exist yet."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.MEMORY_DB_PATH)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conv_key TEXT NOT NULL,
                kind TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                user_id TEXT,
                embedding TEXT,
                created_at TEXT NOT NULL,
                permalink TEXT,
                tools TEXT
            )
            """
        )
        # lightweight migration for dbs created before "permalink" existed
        existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(messages)")}
        if "permalink" not in existing_cols:
            conn.execute("ALTER TABLE messages ADD COLUMN permalink TEXT")
        if "tools" not in existing_cols:  # the tool calls behind a reply, see tool_record()
            conn.execute("ALTER TABLE messages ADD COLUMN tools TEXT")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_conv_key ON messages (conv_key, id)"
        )
        conn.commit()
    finally:
        conn.close()


def append_message(
    conv_key: str,
    kind: str,
    role: str,
    content: str,
    user_id: str | None = None,
    created_at: str | None = None,
    permalink: str | None = None,
    require_embedding: bool = False,
    embedding: list[float] | None = None,
    tools: list[dict] | None = None,
) -> None:
    """persist one turn (and its embedding, if that succeeds).

    user_id is the slack id of whoever actually said this - only meaningful
    for "user" turns (noodle's own "assistant" turns pass None, since role
    already disambiguates those). created_at overrides the recorded
    timestamp - used for backfilling a message to the day it actually
    happened instead of now(). permalink is an optional link back to the
    original slack message (e.g. for @matthias-day ping entries, see
    bot/matthias_day.py); if given and already stored, this is a no-op, so
    a backfill script can be re-run safely without duplicating rows.
    require_embedding skips the insert entirely if embedding fails, instead
    of storing a row with a NULL embedding - for rows that exist ONLY to be
    semantically searched (e.g. @matthias-day entries, never hydrated into
    live context), a dead, never-searchable row is worse than no row: with
    require_embedding + a permalink, a failed attempt leaves no trace, so
    re-running the backfill actually retries it instead of silently
    skipping it forever (a stored permalink is what the dedup check above
    keys on). never raises - a storage or embedding hiccup shouldn't break
    chat.

    whichever way the embedding fails, the work is handed to bot/embed_queue.py
    rather than dropped: a NULL-embedding row is queued to be filled in, and a
    require_embedding row is queued whole (text and all) to be inserted once
    the provider is back. embedding= passes a vector that's already been
    computed - that's the queue worker coming back around, so nothing in that
    path re-queues itself.
    """
    if not content:
        return
    try:
        conn = sqlite3.connect(config.MEMORY_DB_PATH)
        try:
            if permalink and conn.execute(
                "SELECT 1 FROM messages WHERE permalink = ? LIMIT 1", (permalink,)
            ).fetchone():
                return
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("failed to check for a duplicate permalink")

    from_queue = embedding is not None  # already embedded = the queue worker coming back
    if embedding is None:
        embedding = embed_text(content)
    timestamp = created_at or datetime.datetime.now(AMSTERDAM_TZ).isoformat()
    if embedding is None and require_embedding:
        logger.warning(
            "embedding failed for conv_key=%s - queued whole, nothing stored yet", conv_key
        )
        if not from_queue:
            embed_queue.queue_insert(
                {
                    "conv_key": conv_key,
                    "kind": kind,
                    "role": role,
                    "content": content,
                    "user_id": user_id,
                    "created_at": timestamp,
                    "permalink": permalink,
                    "tools": tools,
                }
            )
        return
    embedding_json = json.dumps(embedding) if embedding is not None else None
    try:
        conn = sqlite3.connect(config.MEMORY_DB_PATH)
        try:
            cur = conn.execute(
                "INSERT INTO messages (conv_key, kind, role, content, user_id, embedding, created_at, permalink, tools) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (conv_key, kind, role, content, user_id, embedding_json, timestamp, permalink,
                 json.dumps(tools, ensure_ascii=False) if tools else None),
            )
            conn.commit()
            row_id = cur.lastrowid
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("failed to persist message (conv_key=%s role=%s)", conv_key, role)
        return
    if embedding is None and not from_queue:
        # stored, but unsearchable until the embedding lands - queue the column fill-in
        embed_queue.queue_row(row_id, content)


def store_embedding(row_id: int, embedding: list[float]) -> bool:
    """fill in one row's embedding after the fact - bot/embed_queue.py draining
    what the provider couldn't do at the time. False if the row is gone (it was
    deleted while the queue waited), so the queue can stop carrying it."""
    try:
        conn = sqlite3.connect(config.MEMORY_DB_PATH)
        try:
            cur = conn.execute(
                "UPDATE messages SET embedding = ? WHERE id = ?", (json.dumps(embedding), row_id)
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("failed to store a backfilled embedding (id=%s)", row_id)
        return False


def rows_missing_embedding(content: str) -> list[int]:
    """ids of the rows with this exact content and no embedding yet - how
    replace_content() finds what to queue after a failed re-embed."""
    try:
        conn = sqlite3.connect(config.MEMORY_DB_PATH)
        try:
            return [
                row[0]
                for row in conn.execute(
                    "SELECT id FROM messages WHERE content = ? AND embedding IS NULL", (content,)
                )
            ]
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("failed to look up rows missing an embedding")
        return []


def delete_kind(kind: str) -> int:
    """delete every row of one kind, returning how many were removed - used
    by scripts/backfill_matthias_day.py --rebuild to start the journal
    over from scratch.
    """
    conn = sqlite3.connect(config.MEMORY_DB_PATH)
    try:
        cur = conn.execute("DELETE FROM messages WHERE kind = ?", (kind,))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def delete_containing(text: str) -> int:
    """delete every row whose content contains `text` (case-insensitive), returning how
    many were removed - used by scripts/purge_morning.py to forget a message."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    conn = sqlite3.connect(config.MEMORY_DB_PATH)
    try:
        cur = conn.execute(
            "DELETE FROM messages WHERE content LIKE ? ESCAPE '\\'", (f"%{escaped}%",)
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def replace_content(old: str, new: str) -> int:
    """rewrite the rows whose content is exactly `old` to `new` and re-embed them (the old
    embedding describes the old text), returning how many were changed - used by
    scripts/purge_morning.py --edit to fix a message in memory instead of deleting it."""
    embedding = embed_text(new)
    conn = sqlite3.connect(config.MEMORY_DB_PATH)
    try:
        cur = conn.execute(
            "UPDATE messages SET content = ?, embedding = ? WHERE content = ?",
            (new, json.dumps(embedding) if embedding else None, old),
        )
        conn.commit()
        changed = cur.rowcount
    finally:
        conn.close()
    if changed and embedding is None:
        # the new text is stored but unsearchable; queue the re-embed instead of
        # leaving the edited row dead until someone edits it again
        for row_id in rows_missing_embedding(new):
            embed_queue.queue_row(row_id, new)
    return changed


def set_created_at(permalink: str, created_at: str) -> int:
    """re-date the rows stored with this permalink, returning how many changed - used by
    scripts/fix_late_recaps.py to move a recap posted after midnight to the day it is about."""
    conn = sqlite3.connect(config.MEMORY_DB_PATH)
    try:
        cur = conn.execute(
            "UPDATE messages SET created_at = ? WHERE permalink = ? AND created_at != ?",
            (created_at, permalink, created_at),
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def missing_embeddings(limit: int = 500) -> list[tuple[int, str]]:
    """(id, content) of rows stored without an embedding (the endpoint failed when they were
    saved), oldest first - used by the "backfill embeddings" maintenance job."""
    conn = sqlite3.connect(config.MEMORY_DB_PATH)
    try:
        return conn.execute(
            "SELECT id, content FROM messages WHERE embedding IS NULL ORDER BY id LIMIT ?", (limit,)
        ).fetchall()
    finally:
        conn.close()


def count_missing_embeddings() -> int:
    conn = sqlite3.connect(config.MEMORY_DB_PATH)
    try:
        return conn.execute("SELECT COUNT(*) FROM messages WHERE embedding IS NULL").fetchone()[0]
    finally:
        conn.close()


def set_embedding(row_id: int, embedding: list[float]) -> None:
    conn = sqlite3.connect(config.MEMORY_DB_PATH)
    try:
        conn.execute("UPDATE messages SET embedding = ? WHERE id = ?", (json.dumps(embedding), row_id))
        conn.commit()
    finally:
        conn.close()


def has_permalink(permalink: str) -> bool:
    """is a row with this permalink stored? (append_message never raises or returns
    anything, so this is how a caller finds out whether a save actually happened)"""
    try:
        conn = sqlite3.connect(config.MEMORY_DB_PATH)
        try:
            return bool(
                conn.execute(
                    "SELECT 1 FROM messages WHERE permalink = ? LIMIT 1", (permalink,)
                ).fetchone()
            )
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("failed to check for a stored permalink")
        return False


def append_message_async(
    conv_key: str, kind: str, role: str, content: str, user_id: str | None = None,
    tools: list[dict] | None = None,
) -> None:
    """fire-and-forget append_message() in the background.

    append_message() embeds the content, which is a network call - doing it
    inline would add that round trip to every single reply's latency. this
    runs it off the critical path instead; nothing waits on it.
    """
    # stamp the time NOW: the row is inserted only after the (variable-length) embedding
    # call finishes, so stamping it there made rows land out of order - a reply could
    # end up before the question it answered when history was reloaded after a restart.
    sent_at = datetime.datetime.now(AMSTERDAM_TZ).isoformat()
    threading.Thread(
        target=append_message,
        args=(conv_key, kind, role, content),
        kwargs={"user_id": user_id, "created_at": sent_at, "tools": tools},
        daemon=True,
    ).start()


# arguments that never go into memory, for any tool (parcels' postcode and link, credentials)
_PRIVATE_ARGS = re.compile(r"postcode|link|url|password|secret|token|key", re.I)
TOOL_RESULT_CHARS = 400


def tool_record(name: str, args: dict, result: str) -> dict:
    """one tool call as it is stored with the reply: private arguments dropped, the result cut short.
    replayed by load_history() so the restored context shows noodle calling tools instead of a bare
    "subscribed!" (real incident dec 28: after restarts the history held only claims, and the model
    copied them: it said it tracked a parcel three times without calling the tool)."""
    safe = {k: v for k, v in (args or {}).items() if not _PRIVATE_ARGS.search(str(k))}
    result = str(result or "")
    if len(result) > TOOL_RESULT_CHARS:
        result = result[:TOOL_RESULT_CHARS] + " [...]"
    return {"name": name, "args": safe, "result": result}


def _replay(row_id: int, tools_json: str | None) -> list[dict]:
    """the stored tool calls of one reply as the assistant tool_calls + tool messages before it."""
    try:
        tools = json.loads(tools_json) if tools_json else []
    except (TypeError, ValueError):
        return []
    tools = [t for t in tools if isinstance(t, dict) and t.get("name")]
    if not tools:
        return []
    ids = [f"stored_{row_id}_{i}" for i in range(len(tools))]
    call = {"role": "assistant", "content": "", "tool_calls": [
        {"id": i, "type": "function",
         "function": {"name": t["name"], "arguments": json.dumps(t.get("args") or {}, ensure_ascii=False)}}
        for i, t in zip(ids, tools)]}
    return [call] + [{"role": "tool", "tool_call_id": i, "content": str(t.get("result") or "")}
                     for i, t in zip(ids, tools)]


def load_history(conv_key: str, limit: int = 48) -> list[dict]:
    """load the most recent persisted turns for one conversation, oldest first. a reply that was
    made with tools comes back with those calls before it (see tool_record())."""
    try:
        conn = sqlite3.connect(config.MEMORY_DB_PATH)
        try:
            rows = conn.execute(
                "SELECT id, role, content, tools FROM messages WHERE conv_key = ? "
                "ORDER BY julianday(created_at) DESC, id DESC LIMIT ?",
                (conv_key, limit),
            ).fetchall()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("failed to load persisted history (conv_key=%s)", conv_key)
        return []
    rows.reverse()
    out: list[dict] = []
    for row_id, role, content, tools in rows:
        if role == "assistant":
            out.extend(_replay(row_id, tools))
        out.append({"role": role, "content": content})
    return out


def load_assistant_replies(conv_key: str, limit: int = 300) -> list[dict]:
    """noodle's own stored messages for one conversation, newest first. unlike
    load_history() this is not the live context window: it reaches back to
    everything persisted, so a repeat of an old scheduled dm is still caught."""
    try:
        conn = sqlite3.connect(config.MEMORY_DB_PATH)
        try:
            rows = conn.execute(
                "SELECT content FROM messages WHERE conv_key = ? AND role = 'assistant' "
                "ORDER BY julianday(created_at) DESC, id DESC LIMIT ?",
                (conv_key, limit),
            ).fetchall()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("failed to load stored replies (conv_key=%s)", conv_key)
        return []
    return [{"role": "assistant", "content": content} for (content,) in rows]


def load_kind_between(kind: str, start_date: str, end_date: str) -> list[dict]:
    """rows of one kind whose local date is in [start_date, end_date]
    (inclusive, 'YYYY-MM-DD'), oldest first. created_at is stored as an
    amsterdam iso timestamp, so comparing its date prefix is a local-date
    compare and the cet/cest offset can't skew it."""
    try:
        conn = sqlite3.connect(config.MEMORY_DB_PATH)
        try:
            rows = conn.execute(
                "SELECT created_at, content, permalink FROM messages WHERE kind = ? "
                "AND substr(created_at, 1, 10) >= ? AND substr(created_at, 1, 10) <= ? "
                "ORDER BY created_at",
                (kind, start_date, end_date),
            ).fetchall()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("failed to load %s rows between %s and %s", kind, start_date, end_date)
        return []
    return [{"created_at": c, "content": t, "permalink": p} for c, t, p in rows]


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(x * x for x in b) ** 0.5
    if not norm_a or not norm_b:
        return 0.0
    return dot / (norm_a * norm_b)


def search_similar(query_embedding: list[float], limit: int = 5) -> list[dict]:
    """brute-force semantic search over every embedded message.

    fine for a personal bot's history (thousands of short messages, not
    millions) - no vector index needed, just a linear cosine-similarity scan.
    """
    try:
        conn = sqlite3.connect(config.MEMORY_DB_PATH)
        try:
            rows = conn.execute(
                "SELECT kind, role, content, user_id, embedding, created_at, permalink FROM messages "
                "WHERE embedding IS NOT NULL"
            ).fetchall()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("failed to query persisted memory for search")
        return []

    scored = []
    for kind, role, content, user_id, embedding_json, created_at, permalink in rows:
        try:
            vector = json.loads(embedding_json)
        except (TypeError, ValueError):
            continue
        score = _cosine(query_embedding, vector)
        scored.append((score, kind, role, content, user_id, created_at, permalink))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [
        {
            "score": score,
            "kind": kind,
            "role": role,
            "content": content,
            "user_id": user_id,
            "created_at": created_at,
            "permalink": permalink,
        }
        for score, kind, role, content, user_id, created_at, permalink in scored[:limit]
    ]
