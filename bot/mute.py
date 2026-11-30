""""shut up noodle": go quiet in a thread or channel until someone pings the @noodle handle.

matthias says it (or "sybau noodle", "please leave the thread noodle"), noodle drops the thread
from the ones it keeps answering and mutes that place: no joined-thread replies, no unprompted
gate chimes, and a plain word "noodle" doesn't count either. only a real @noodle mention clears
the mute again. a top-level "shut up" mutes the whole channel (its top-level messages), a
"shut up" inside a thread mutes just that thread. the list is persisted, so a deploy doesn't
un-mute it.

only matthias can silence noodle: a stranger saying "shut up noodle" is just a message.
"""
import json
import logging
import re
import threading

import config
from bot import state
from bot.slack_text import _mention_in_text

logger = logging.getLogger("noodle")

_STOP = re.compile(
    r"\b(?:"
    r"shut\s+(?:the\s+)?(?:fuck\s+)?up"
    r"|shut\s+(?:yo|your|ur)\s+(?:bitch\s+)?ass\s+up"
    r"|sybau"
    r"|stfu"
    r"|leave\s+(?:the|this)\s+thread"
    r")\b",
    re.IGNORECASE,
)
_NAMED = re.compile(r"\bnoodle\b", re.IGNORECASE)
_LOCK = threading.Lock()


def is_stop(text: str) -> bool:
    """a shut-up phrase aimed at noodle: the phrase AND the name (the word or the @handle).
    "shut up" on its own is about someone else, so it doesn't count."""
    if not text or not _STOP.search(text):
        return False
    return bool(_NAMED.search(text)) or _mention_in_text(text)


def load() -> set:
    try:
        return set(json.loads(config.MUTED_PATH.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return set()
    except Exception:  # noqa: BLE001
        logger.exception("failed to load muted state, starting unmuted")
        return set()


def _save() -> None:
    config.MUTED_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = config.MUTED_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(state.MUTED)), encoding="utf-8")
    tmp.replace(config.MUTED_PATH)


def silence(channel: str, thread_ts: str | None) -> str:
    """mute the thread (or, top-level, the channel). returns the key it muted."""
    key = thread_ts or channel
    with _LOCK:
        if thread_ts:
            state.PARTICIPATING_THREADS.discard(thread_ts)
        state.MUTED.add(key)
        _save()
    logger.info("shut up: muted %s", key)
    return key


def unmute(key: str) -> None:
    with _LOCK:
        if key in state.MUTED:
            state.MUTED.discard(key)
            _save()
            logger.info("pinged @noodle: unmuted %s", key)
