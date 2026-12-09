"""maintenance jobs noodle runs itself, so matthias can say "backfill embeddings" in his dm
instead of `docker compose exec noodle python -m scripts....` on the server.

every job is a script in scripts/ and runs that script's own run() (which returns a
one-line summary), so the dm job and the docker command can't drift apart. keep it that way:
no job logic in this file. one job at a time, in a background thread: the reply says it started,
and a dm with the summary follows when it's done (or failed). matthias-only, dm-only and
only when his own message asks for it: enforced in tools._maintenance(), not left to the
model. scripts/purge_morning.py is NOT here: it deletes/edits specific messages by ts,
which stays a deliberate manual step, and so does the journal rebuild (it deletes the journal first).
"""
import datetime
import logging
import threading
import time

import config
from bot import state

logger = logging.getLogger("noodle")

JOBS = {
    "backfill_journal": "re-read #matthias and save every @matthias-day recap missing from the journal",
    "backfill_embeddings": "embed memory rows that were saved without an embedding (endpoint was down)",
    "backfill_fifty_days": "post the 50 days updates that are missing from the goal thread",
    "fix_late_recaps": "fix count replies, journal dates and 50 days posts for recaps posted after midnight",
}

_lock = threading.Lock()
_running: dict | None = None  # {"job", "started"}
_last: dict | None = None  # {"job", "finished", "summary"}


def _run_job(job: str, opts: dict) -> str:
    client = state.app.client
    if job == "backfill_embeddings":
        from scripts.backfill_embeddings import run

        return run()
    if job == "backfill_journal":
        from scripts.backfill_matthias_day import run

        return run(client)  # never rebuild from here: that wipes the journal, it stays a manual command
    if job == "backfill_fifty_days":
        from scripts.backfill_fifty_days import run

        return run(client, dry=bool(opts.get("dry_run")))
    if job == "fix_late_recaps":
        from scripts.fix_late_recaps import run

        since = opts.get("since") or datetime.date(2026, 1, 1)
        return run(client, state.AUTH_USER_ID, since=since, dry=bool(opts.get("dry_run")), force=bool(opts.get("force")))
    raise ValueError(f"unknown job {job}")


def _report(text: str) -> None:
    """plain dm with the result: it's a machine report (like matthias_day.alert)."""
    try:
        from bot.scheduler import _post_dm  # late import: scheduler imports half the bot

        _post_dm(text)
    except Exception:  # noqa: BLE001
        logger.exception("could not dm the maintenance result")


def _worker(job: str, opts: dict) -> None:
    global _running, _last
    started = time.monotonic()
    try:
        summary = _run_job(job, opts)
    except Exception as exc:  # noqa: BLE001
        logger.exception("maintenance job %s failed", job)
        summary = f"{job} failed: {type(exc).__name__}: {exc}"[:500]
    minutes = (time.monotonic() - started) / 60
    took = f" (took {minutes:.0f} min)" if minutes >= 1 else ""
    logger.info("maintenance job %s finished: %s", job, summary)
    with _lock:
        _running = None
        _last = {"job": job, "finished": time.time(), "summary": summary}
    _report(summary + took)


def start(job: str, opts: dict | None = None) -> str:
    """start `job` in the background. returns what to tell matthias right now."""
    global _running
    opts = opts or {}
    if job not in JOBS:
        return f"unknown job {job}. jobs: {', '.join(JOBS)}"
    with _lock:
        if _running:
            ago = int((time.time() - _running["started"]) / 60)
            return f"{_running['job']} is still running (started {ago} min ago), only one job at a time. try again when its dm arrives."
        _running = {"job": job, "started": time.time()}
    threading.Thread(target=_worker, args=(job, opts), daemon=True, name=f"maint-{job}").start()
    logger.info("maintenance job %s started (%s) by %s", job, opts, config.USER_ID)
    return f"started {job}{' (dry run)' if opts.get('dry_run') else ''}. a dm with the result follows when it's done; say that, don't make up a result."


def status() -> str:
    with _lock:
        running, last = _running, _last
    parts = []
    if running:
        parts.append(f"running: {running['job']} (started {int((time.time() - running['started']) / 60)} min ago)")
    else:
        parts.append("nothing running")
    if last:
        parts.append(f"last finished: {last['summary']}")
    parts.append("jobs: " + "; ".join(f"{k}: {v}" for k, v in JOBS.items()))
    return "\n".join(parts)
