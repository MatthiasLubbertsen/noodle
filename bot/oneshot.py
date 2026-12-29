import logging
import re
import time

import datetime

from bot import state
from bot.history_store import append_message_async
from bot.llm import _call_chat
from bot.clean_words import RETRY_NOTE, find_banned
from bot.slack_text import _clean_reply, strip_reasoning
from bot.tz import AMSTERDAM_TZ

logger = logging.getLogger("noodle")

# these are scheduled messages: nothing is waiting on the reply, so a second
# try costs nobody anything and clears the usual transient blips (a timeout, a
# 502 from the proxy, one bad gateway). same shape as bot/embeddings.py.
# a 4xx is not retried - a rejected request or an out-of-credit account stays
# rejected, and the caller's procedural fallback (bot/phrasebook.py) is what
# actually helps there.
_MAX_ATTEMPTS = 2
_RETRY_DELAY_SECONDS = 5


def _permanent(exc: Exception) -> bool:
    """is trying again pointless? a rejected request or an out-of-credit account
    (4xx) comes back the same way, and no client at all means there's nothing to
    call - only a transient failure is worth a second attempt."""
    if state.client is None:
        return True
    status = getattr(exc, "status_code", None)
    return isinstance(status, int) and 400 <= status < 500


def complete(prompt: str, max_tokens: int = 400, detail: str = "") -> str | None:
    """one-off persona completion (not part of any conversation's memory).
    tried twice (a scheduled dm can wait a few seconds; a blip shouldn't turn it into the
    plain fallback), except after a permanent failure (see _permanent()). returns None
    (never raises) if that fails, comes back empty or was cut off at the token limit - callers then fall back, scheduled
    ones via bot/phrasebook.py. a reply with a banned word (bot/clean_words.py) gets one
    extra try without it, and is scrubbed if it slips again (real incident, dec 18: the
    promotion dm opened with "damn")."""
    messages = [
        {"role": "system", "content": state.SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    swear_retried = False
    attempt = 0
    while attempt < _MAX_ATTEMPTS:
        try:
            resp = _call_chat(
                messages,
                detail=detail or " ".join(prompt.split()[:4]),
                max_tokens=max_tokens,
            )
            raw = resp.choices[0].message.content or ""
            if resp.choices[0].finish_reason == "length":  # cut off mid-sentence: never post half a message
                logger.warning("one-off completion was cut off at the token limit (attempt %d)", attempt + 1)
                raw = ""
            banned = find_banned(strip_reasoning(raw))
            if banned and not swear_retried:
                swear_retried = True
                logger.warning("one-off completion used a banned word (%s) - retrying once", ", ".join(banned))
                messages = messages + [{"role": "system", "content": RETRY_NOTE}]
                continue
            text = _clean_reply(raw)
            if text:
                return text
        except Exception as exc:  # noqa: BLE001
            logger.exception("one-off completion failed (attempt %d)", attempt + 1)
            if _permanent(exc):
                return None
        if attempt == 0:
            time.sleep(_RETRY_DELAY_SECONDS)
        attempt += 1
    return None


def one_message(text: str | None) -> str | None:
    """blank lines start a new slack message, so a dm that should be ONE message gets them
    collapsed. real incidents: a github dm and a release note each went out as 3 messages."""
    return re.sub(r"\n\s*\n", "\n", text).strip() if text else text


def remember_facts(label: str, facts: str) -> None:
    """persist the raw numbers behind an AI-written message (embedded, so
    search_memory finds them: "how much music did i play on tuesday").
    the message itself is persisted separately when it's delivered, but the
    model may leave details out of it - this keeps the facts verbatim.
    one conv_key per day, kind "daily_facts"; never part of live context."""
    today = datetime.datetime.now(AMSTERDAM_TZ).strftime("%Y-%m-%d")
    append_message_async(f"facts:{today}", "daily_facts", "assistant", f"{label} ({today}):\n{facts}")
