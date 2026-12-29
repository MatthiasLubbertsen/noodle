"""durable queue of embeddings the ai endpoint couldn't do yet.

bot/embeddings.py retries once and then gives up, which used to mean one of
two silent losses: a row stored with a NULL embedding (invisible to
search_memory forever), or - with require_embedding, e.g. a @matthias-day
recap - no row at all, so the day was simply gone until someone noticed and
re-ran the backfill by hand. this is the "noticed" part, done by the bot: the
pending text is written to disk, and a background worker backfills it once
the provider is back.

the file (`data/embed_queue.json`) is rewritten atomically - temp file, fsync,
os.replace - so a crash mid-write leaves the previous queue intact rather than
a truncated file (same pattern as bot/wakeup.py's morning state).

two kinds of entry, because there are two ways to fail:
- "row": the row IS in the db with a NULL embedding; the worker embeds its
  content and fills the column in.
- "insert": the row was never written (require_embedding); the worker embeds
  and inserts it then, carrying the original created_at so it lands on the day
  it actually happened, not the day the provider came back.
"""
import datetime
import json
import logging
import os
import threading
import time
import uuid

import config
from bot.embeddings import embed_text
from bot.tz import AMSTERDAM_TZ

logger = logging.getLogger("noodle")

_lock = threading.RLock()

# how often the worker looks again while the provider is down. the outage this
# was written for is measured in days, so there's no point hammering it.
RETRY_SECONDS = 300

# a cap, so a long outage can't grow the file without bound. the oldest entries
# are kept: they're the ones nothing else will ever retry.
MAX_PENDING = 2000


def _read() -> list[dict]:
    try:
        raw = config.EMBED_QUEUE_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except Exception:  # noqa: BLE001
        logger.warning("could not read %s", config.EMBED_QUEUE_PATH, exc_info=True)
        return []
    try:
        entries = json.loads(raw).get("pending", [])
    except Exception:  # noqa: BLE001
        # garbled (a crash before the atomic write landed, an old format): better to
        # start clean than to crash the worker on every pass forever
        logger.warning("%s is unreadable (%r), starting the queue empty", config.EMBED_QUEUE_PATH, raw[:60])
        return []
    return [e for e in entries if isinstance(e, dict)]


def _write(entries: list[dict]) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = config.EMBED_QUEUE_PATH
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps({"pending": entries}, ensure_ascii=False))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def pending() -> list[dict]:
    with _lock:
        return _read()


def count() -> int:
    return len(pending())


def _add(entry: dict) -> None:
    entry["id"] = uuid.uuid4().hex
    entry["queued_at"] = datetime.datetime.now(AMSTERDAM_TZ).isoformat()
    with _lock:
        entries = _read()
        if len(entries) >= MAX_PENDING:
            logger.warning("embed queue is full (%d), dropping the newest entry", len(entries))
            return
        entries.append(entry)
        try:
            _write(entries)
        except Exception:  # noqa: BLE001
            logger.exception("could not write the embed queue - this embedding is lost")
            return
    logger.info("queued an embedding for later (%d pending)", len(entries))


def queue_row(row_id: int, content: str) -> None:
    """a stored row whose embedding failed: fill the column in later."""
    if row_id and content:
        _add({"row_id": int(row_id), "content": content})


def queue_insert(row: dict) -> None:
    """a row that was never inserted because its embedding failed
    (require_embedding): write it once the embedding works."""
    if row.get("content"):
        _add({"insert": row})


def holds_permalink(permalink: str) -> bool:
    """is this slack message waiting in the queue? bot/matthias_day.py asks before
    telling matthias a recap was lost - "queued" and "gone" are different news."""
    return any((e.get("insert") or {}).get("permalink") == permalink for e in pending())


def _drop(entry_id: str) -> None:
    with _lock:
        entries = [e for e in _read() if e.get("id") != entry_id]
        try:
            _write(entries)
        except Exception:  # noqa: BLE001
            logger.exception("could not shrink the embed queue")


def _apply(entry: dict) -> bool:
    """embed one entry and put it where it belongs. False = still failing."""
    from bot import history_store  # avoid a circular import

    row = entry.get("insert")
    content = row["content"] if row else entry.get("content", "")
    vector = embed_text(content)
    if vector is None:
        return False
    if row:
        history_store.append_message(
            row["conv_key"],
            row["kind"],
            row["role"],
            row["content"],
            user_id=row.get("user_id"),
            created_at=row.get("created_at"),
            permalink=row.get("permalink"),
            embedding=vector,
            tools=row.get("tools"),
        )
    else:
        history_store.store_embedding(int(entry["row_id"]), vector)
    return True


def drain() -> int:
    """work through the queue until it's empty or the provider fails again.
    returns how many entries were cleared."""
    done = 0
    for entry in pending():
        try:
            if not _apply(entry):
                break  # still down: leave this and the rest for the next pass
        except Exception:  # noqa: BLE001
            logger.exception("could not apply a queued embedding, dropping it")
        _drop(entry["id"])
        done += 1
    if done:
        logger.info("backfilled %d queued embedding(s), %d left", done, count())
    return done


def _loop() -> None:
    while True:
        try:
            if count():
                drain()
        except Exception:  # noqa: BLE001
            logger.exception("embed queue drain failed")
        time.sleep(RETRY_SECONDS)


def start_worker() -> None:
    """start the background drainer (daemon, like every other watcher here)."""
    threading.Thread(target=_loop, name="embed-queue", daemon=True).start()
    waiting = count()
    if waiting:
        logger.info("embed queue worker started with %d embedding(s) waiting", waiting)
