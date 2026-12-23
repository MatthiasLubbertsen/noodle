import datetime
import json
import logging
import time

import config
from bot import state
from bot.tz import AMSTERDAM_TZ as AMSTERDAM
from bot.watch import _log

logger = logging.getLogger("noodle")

# a one-off, timed mass invite: at INVITE_AT noodle invites INVITE_USERS to INVITE_CHANNEL_ID
# with its own account. small batches with a pause in between, because every joiner in the
# watched channel also costs a log line and a welcome ephemeral (bot/watch.py), and all of
# them at once would run into slack's rate limits.
BATCH_SIZE = 5
BATCH_PAUSE_SECONDS = 6
# a container that only comes up long after the planned time doesn't invite anyone anymore
MAX_LATE = datetime.timedelta(hours=6)


def parse_at(value: str) -> datetime.datetime | None:
    """ "YYYY-MM-DD HH:MM" in amsterdam time, or None if empty/unreadable."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        return datetime.datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=AMSTERDAM)
    except ValueError:
        logger.warning("INVITE_AT %r is not 'YYYY-MM-DD HH:MM', not inviting anyone", value)
        return None


def users() -> list[str]:
    """the configured ids, in order, without duplicates and without noodle itself."""
    seen: list[str] = []
    for uid in (config.INVITE_USERS or "").replace("\n", ",").split(","):
        uid = uid.strip()
        if uid and uid != state.AUTH_USER_ID and uid not in seen:
            seen.append(uid)
    return seen


def _done() -> list[str]:
    try:
        return list(json.loads(config.INVITE_DONE_PATH.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return []
    except Exception:  # noqa: BLE001
        logger.exception("failed to load invite state, treating as nothing done yet")
        return []


def _mark_done(key: str) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.INVITE_DONE_PATH.write_text(json.dumps(_done() + [key]), encoding="utf-8")


def _invite_batch(channel: str, batch: list[str]) -> dict[str, str]:
    """invite one batch; returns {user_id: error} for everyone who did NOT get invited."""
    for attempt in (1, 2):
        try:
            # force: the valid ones are invited even if some can't be (already in, deactivated)
            resp = state.app.client.conversations_invite(channel=channel, users=",".join(batch), force=True)
            return {e.get("user", "?"): e.get("error", "?") for e in (resp.get("errors") or []) if not e.get("ok")}
        except Exception as exc:  # noqa: BLE001
            response = getattr(exc, "response", None)
            error = (response.get("error") if response is not None else None) or type(exc).__name__
            if error == "ratelimited" and attempt == 1:
                # slack says how long to wait; one more try after that, never a loop
                wait = min(int((getattr(response, "headers", None) or {}).get("Retry-After", 30)), 60)
                logger.warning("invite rate limited, waiting %ss and trying this batch once more", wait)
                time.sleep(wait)
                continue
            failed = {e.get("user", "?"): e.get("error", "?") for e in ((response.get("errors") if response is not None else None) or [])}
            if not failed:
                failed = {uid: error for uid in batch}
            logger.warning("invite batch failed: %s %s", error, failed)
            # with several ids slack reports per user; anyone it didn't name was fine
            return failed
    return {uid: "ratelimited" for uid in batch}


def invite_all(channel: str, ids: list[str]) -> tuple[int, dict[str, str]]:
    """returns (how many were invited, {user_id: error} for the rest)."""
    failed: dict[str, str] = {}
    for start in range(0, len(ids), BATCH_SIZE):
        if start:
            time.sleep(BATCH_PAUSE_SECONDS)
        failed.update(_invite_batch(channel, ids[start:start + BATCH_SIZE]))
    return len(ids) - len(failed), failed


def _summary(channel: str, invited: int, failed: dict[str, str]) -> str:
    text = f"invited {invited} people to <#{channel}> :yay:"
    already = [u for u, e in failed.items() if e == "already_in_channel"]
    other = {u: e for u, e in failed.items() if e != "already_in_channel"}
    if already:
        text += f" ({len(already)} were already in it)"
    if other:
        text += " couldn't invite: " + ", ".join(f"<@{u}> ({e})" for u, e in other.items())
    return text


def run() -> None:
    """scheduler thread: wait for INVITE_AT, invite once, log one line. never raises."""
    try:
        at = parse_at(config.INVITE_AT)
        channel = config.INVITE_CHANNEL_ID
        ids = users()
        if not at or not channel or not ids:
            return
        key = f"{config.INVITE_AT.strip()}|{channel}"
        if key in _done():
            logger.info("mass invite %s already done, skipping", key)
            return
        logger.info("mass invite planned: %d people to %s at %s", len(ids), channel, at.isoformat())
        while (remaining := (at - datetime.datetime.now(AMSTERDAM)).total_seconds()) > 0:
            time.sleep(min(remaining, 30))
        if datetime.datetime.now(AMSTERDAM) - at > MAX_LATE:
            logger.warning("mass invite %s is more than %s late, not sending it", key, MAX_LATE)
            return
        # marked before inviting: a crash halfway drops the rest instead of inviting everyone twice
        _mark_done(key)
        invited, failed = invite_all(channel, ids)
        logger.info("mass invite done: %d invited, %d not: %s", invited, len(failed), failed)
        _log(_summary(channel, invited, failed))
    except Exception:  # noqa: BLE001
        logger.exception("mass invite failed")
