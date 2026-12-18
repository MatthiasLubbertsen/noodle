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


def complete(prompt: str, max_tokens: int = 400, detail: str = "") -> str | None:
    """one-off persona completion (not part of any conversation's memory).
    tried twice (a scheduled dm can wait a few seconds; a blip shouldn't turn it into the
    plain fallback). returns None if both fail or come back empty. a reply with a banned word
    (bot/clean_words.py) gets one extra try without it, and is scrubbed if it slips again
    (real incident, dec 18: the promotion dm opened with "damn")."""
    messages = [
        {"role": "system", "content": state.SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    swear_retried = False
    attempt = 0
    while attempt < 2:
        try:
            resp = _call_chat(
                messages,
                detail=detail or " ".join(prompt.split()[:4]),
                max_tokens=max_tokens,
            )
            raw = resp.choices[0].message.content or ""
            banned = find_banned(strip_reasoning(raw))
            if banned and not swear_retried:
                swear_retried = True
                logger.warning("one-off completion used a banned word (%s) - retrying once", ", ".join(banned))
                messages = messages + [{"role": "system", "content": RETRY_NOTE}]
                continue
            text = _clean_reply(raw)
            if text:
                return text
        except Exception:  # noqa: BLE001
            logger.exception("one-off completion failed (attempt %d)", attempt + 1)
        if attempt == 0:
            time.sleep(5)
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
