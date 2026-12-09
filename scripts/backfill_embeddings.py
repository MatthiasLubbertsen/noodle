"""embed the memory rows that were saved without an embedding (the embeddings endpoint was
down when they were stored, e.g. the nov 24-30 outage). such rows still count for live
context but search_memory can't find them. nothing is read from slack: only rows already in
data/noodle_memory.db, and only their own text is sent to the embeddings endpoint.

noodle can also run this itself: ask it in its dm ("backfill embeddings", see bot/maintenance.py).

run from the project root (docker: `docker compose exec noodle python -m scripts.backfill_embeddings`):

    python -m scripts.backfill_embeddings             # up to 5000 rows
    python -m scripts.backfill_embeddings --limit 100

safe to re-run: rows that already have an embedding are never touched.
"""
import argparse
import logging

from bot import history_store
from bot.embeddings import embed_text
from bot.log import setup_logging

logger = logging.getLogger("noodle")

EMBED_MAX = 5000  # one run never embeds more than this; run it again for the rest


def run(limit: int = EMBED_MAX) -> str:
    """the backfill itself, also called by noodle (bot/maintenance.py). returns a summary."""
    history_store.init_db()
    before = history_store.count_missing_embeddings()
    done = failed = 0
    for row_id, content in history_store.missing_embeddings(limit):
        vector = embed_text(content)
        if vector is None:
            failed += 1
            if failed >= 10 and done == 0:
                return (f"embedding backfill: the embeddings endpoint keeps failing (10 tries, none worked), "
                        f"stopped. {before} row(s) still have no embedding")
            continue
        history_store.set_embedding(row_id, vector)
        done += 1
    if failed and not done:
        return f"embedding backfill: the embeddings endpoint is failing (none of {failed} worked), {before} row(s) still have no embedding"
    left = history_store.count_missing_embeddings()
    summary = f"embedding backfill: {done} of {before} row(s) embedded"
    if failed:
        summary += f", {failed} failed"
    if left:
        summary += f"; {left} still without an embedding (run it again)"
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=EMBED_MAX, help=f"max rows this run (default {EMBED_MAX})")
    args = parser.parse_args()
    setup_logging()
    logger.info(run(args.limit))


if __name__ == "__main__":
    main()
