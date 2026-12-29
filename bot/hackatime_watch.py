import json
import logging

import config
from bot import hackatime

logger = logging.getLogger("noodle")

# every full hour matthias's all-time hackatime total for a project crosses gets a plain
# line in LOGS_CHANNEL_ID, and a persona post in the channels subscribed to it (bot/sailors_log.py)


def _load() -> dict | None:
    """{project: hours already reported}, or None on the very first run (no state yet)."""
    if not config.HACKATIME_SEEN_PATH.exists():
        return None
    try:
        return json.loads(config.HACKATIME_SEEN_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        logger.exception("failed to load hackatime seen-state, starting fresh")
        return None


def _save(seen: dict) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.HACKATIME_SEEN_PATH.write_text(json.dumps(seen), encoding="utf-8")


def new_milestones() -> list[tuple[str, int, int]]:
    """[(project, hours before, hours now)] for projects that crossed a full hour since
    the last check, and marks them reported. like the github watcher, the first run
    ever only baselines (an existing 300h project shouldn't announce 300 hours)."""
    totals = hackatime.project_totals()
    seen = _load()
    if seen is None:
        _save({name: int(seconds // 3600) for name, seconds in totals.items()})
        logger.info("hackatime watcher: baselined %d project(s)", len(totals))
        return []
    crossed = []
    for name, seconds in totals.items():
        hours, before = int(seconds // 3600), seen.get(name, 0)
        if hours > before:
            crossed.append((name, before, hours))
            seen[name] = hours
        # hackatime can recount a project slightly lower; never re-announce an hour
    if crossed:
        _save(seen)
    return crossed


def log_line(name: str, before: int, hours: int) -> str:
    jump = f" (was {before}h at the last check)" if hours - before > 1 else ""
    return f"hackatime: matthias hit {hours}h on `{name}`{jump}"
