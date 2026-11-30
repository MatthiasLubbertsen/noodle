"""matthias's own greeting api - the opening line of the morning dm.

`https://api.matthiaz.dev/greeting` returns one greeting out of a pool of
~2800 ("and we're back, matthias", "matthias, the legend returns"), plus the
period and local time it picked it for. it's his api, no key, and it means the
greeting itself doesn't depend on the model being up.

**the timezone must be passed as `tz`** (an IANA name). without it the api
reads the caller's ip, which from a server is wherever the server is - and the
answer would be a cheerful "good morning" at the wrong end of his day. (there
is no `timezone` parameter; that spelling is ignored and silently falls back
to the ip.)

fail soft, like everything else optional here: a dead api, a timeout, an
unexpected body or a greeting built for the wrong hour all return None and the
caller uses the plain local `morning._greeting_word()` instead.
"""
import logging

import datetime

from bot.httpjson import get_json
from bot.tz import AMSTERDAM_TZ

logger = logging.getLogger("noodle")

GREETING_URL = "https://api.matthiaz.dev/greeting"
TIMEZONE = "Europe/Amsterdam"
_TIMEOUT_SECONDS = 8
_MAX_LENGTH = 120


def fetch(now: datetime.datetime | None = None) -> str | None:
    """one greeting line for matthias, or None if the api can't be trusted this time."""
    now = now or datetime.datetime.now(AMSTERDAM_TZ)
    try:
        data = get_json(
            GREETING_URL,
            params={"name": "matthias", "tz": TIMEZONE},
            timeout=_TIMEOUT_SECONDS,
        )
    except Exception:  # noqa: BLE001
        logger.warning("greeting api unreachable, using the plain greeting", exc_info=True)
        return None
    if not isinstance(data, dict):
        return None
    text = str(data.get("greeting") or "").strip()
    if not text or len(text) > _MAX_LENGTH:
        return None
    if not _same_hour(data.get("local_time"), now):
        # the api answered for a different hour than amsterdam's: `tz` didn't take
        # (an ip guess, a deploy against an older build), so its idea of the time
        # of day is wrong and a greeting built on it would be too
        logger.warning(
            "greeting api said local_time=%r but it's %s here, using the plain greeting",
            data.get("local_time"),
            now.strftime("%H:%M"),
        )
        return None
    return text


def _same_hour(local_time, now: datetime.datetime) -> bool:
    """does the api's "HH:MM" match amsterdam's hour? one hour of slack, for a
    reply that crosses the top of the hour."""
    try:
        hour = int(str(local_time).split(":")[0])
    except Exception:  # noqa: BLE001
        return False
    return (hour - now.hour) % 24 in (0, 1, 23)
