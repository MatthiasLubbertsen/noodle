""""shut up noodle": go quiet in a thread or channel until someone pings the @noodle handle.

matthias says it, noodle drops the thread from the ones it keeps answering and mutes that place:
no joined-thread replies, no unprompted gate chimes, and a plain word "noodle" doesn't count either.
only a real @noodle mention clears the mute again. a top-level stop mutes the whole channel (its
top-level messages), a stop inside a thread mutes just that thread. the list is persisted, so a
deploy doesn't un-mute it.

two ways to recognise a stop, both only for matthias and only when the message names noodle:
  - a pattern for the usual phrasings (shut up, sybau, stfu, leave the thread), free and instant
  - a jev yes/no check for everything else ("be quiet noodle"), which only runs on messages
    that name noodle, so an ordinary "shut up" aimed at a person never costs a call.
"""
import json
import logging
import re
import threading

import config
from bot import state
from bot.gate import ask_jev
from bot.slack_text import _mention_in_text

logger = logging.getLogger("noodle")

# "shut up" with up to three words in between covers "shut the heck up", "shut your mouth up"
# and the like without spelling out any of them.
_STOP = re.compile(
    r"\b(?:shut(?:\s+\w+){0,3}\s+up|sybau|stfu|leave\s+(?:the|this)\s+thread)\b",
    re.IGNORECASE,
)
_NAMED = re.compile(r"\bnoodle\b", re.IGNORECASE)
_LOCK = threading.Lock()

STOP_INSTRUCTIONS = (
    "the state is one slack message from matthias, in a conversation the assistant 'noodle' is "
    "part of. is he telling noodle itself to stop talking, go quiet or leave the conversation? "
    "say yes only when the message is aimed at noodle and asks it to stop or be quiet, in any "
    "wording (e.g. 'be quiet noodle', 'go away noodle', 'you can leave this thread noodle'). "
    "say no if he is talking about noodle, asking it something, telling a person (not noodle) to "
    "stop, quoting someone, or joking. default to no."
)
STOP_THRESHOLD = 0.6


def names_noodle(text: str) -> bool:
    return bool(_NAMED.search(text or "")) or _mention_in_text(text or "")


def is_stop(text: str) -> bool:
    """a stop phrase aimed at noodle: the pattern AND the name (the word or the @handle).
    "shut up" on its own is about someone else, so it doesn't count."""
    return bool(text) and bool(_STOP.search(text)) and names_noodle(text)


def stop_by_model(text: str) -> bool:
    """jev's read of a stop in other wording. only called for messages that name noodle, so the
    model never gets a say on anything else. any failure means no (noodle keeps talking)."""
    text = (text or "").strip()
    if not text or not names_noodle(text):
        return False
    detail = " ".join(text.split()[:4])
    probability = ask_jev(f"new message:\n{text}", STOP_INSTRUCTIONS, detail, STOP_THRESHOLD)
    return probability is not None and probability > STOP_THRESHOLD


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
