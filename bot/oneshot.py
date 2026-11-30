import logging
import time

import datetime

from bot import state
from bot.history_store import append_message_async
from bot.llm import _call_chat
from bot.slack_text import _clean_reply
from bot.tz import AMSTERDAM_TZ

logger = logging.getLogger("noodle")

# these are scheduled messages: nothing is waiting on the reply, so a second
# try costs nobody anything and clears the usual transient blips (a timeout, a
# 502 from the proxy, one bad gateway). same shape as bot/embeddings.py.
# a 4xx is not retried - a rejected request or an out-of-credit account stays
# rejected, and the caller's procedural fallback (bot/phrasebook.py) is what
# actually helps there.
_MAX_ATTEMPTS = 2
_RETRY_DELAY_SECONDS = 3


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
    retries once after a transient failure; returns None (never raises) only
    once every attempt has failed or the reply came back empty - callers then
    fall back, scheduled ones via bot/phrasebook.py."""
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            resp = _call_chat(
                [
                    {"role": "system", "content": state.SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                detail=detail or " ".join(prompt.split()[:4]),
                max_tokens=max_tokens,
            )
            return _clean_reply(resp.choices[0].message.content or "") or None
        except Exception as exc:  # noqa: BLE001
            logger.exception("one-off completion failed (attempt %d/%d)", attempt, _MAX_ATTEMPTS)
            if _permanent(exc) or attempt == _MAX_ATTEMPTS:
                return None
            time.sleep(_RETRY_DELAY_SECONDS)
    return None


def remember_facts(label: str, facts: str) -> None:
    """persist the raw numbers behind an AI-written message (embedded, so
    search_memory finds them: "how much music did i play on tuesday").
    the message itself is persisted separately when it's delivered, but the
    model may leave details out of it - this keeps the facts verbatim.
    one conv_key per day, kind "daily_facts"; never part of live context."""
    today = datetime.datetime.now(AMSTERDAM_TZ).strftime("%Y-%m-%d")
    append_message_async(f"facts:{today}", "daily_facts", "assistant", f"{label} ({today}):\n{facts}")
