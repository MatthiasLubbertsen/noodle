import logging
import re
import time

import datetime

from bot import state
from bot.history_store import append_message_async
from bot.llm import _call_chat
from bot.slack_text import _clean_reply
from bot.tz import AMSTERDAM_TZ

logger = logging.getLogger("noodle")


def complete(prompt: str, max_tokens: int = 400, detail: str = "") -> str | None:
    """one-off persona completion (not part of any conversation's memory).
    tried twice (a scheduled dm can wait a few seconds; a blip shouldn't turn it into the
    plain fallback). returns None if both fail or come back empty."""
    for attempt in range(2):
        try:
            resp = _call_chat(
                [
                    {"role": "system", "content": state.SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                detail=detail or " ".join(prompt.split()[:4]),
                max_tokens=max_tokens,
            )
            text = _clean_reply(resp.choices[0].message.content or "")
            if text:
                return text
        except Exception:  # noqa: BLE001
            logger.exception("one-off completion failed (attempt %d)", attempt + 1)
        if attempt == 0:
            time.sleep(5)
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
