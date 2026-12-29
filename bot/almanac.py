import datetime
import json
import logging
import re
import urllib.error
import urllib.request

from bot.interests import is_avoided
from bot.tz import AMSTERDAM_TZ

logger = logging.getLogger("noodle")

BASE_URL = "https://en.wikipedia.org/api/rest_v1/feed/onthisday"
HEADERS = {"User-Agent": "noodle-slack-bot/1.0 (+https://github.com/MatthiasLubbertsen/noodle)"}


def _get_json(path: str):
    req = urllib.request.Request(BASE_URL + path, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=8) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _today_month_day() -> tuple[int, int]:
    now = datetime.datetime.now(AMSTERDAM_TZ)
    return now.month, now.day


# "Armed Forces Day (Bangladesh)", "Doctors' Day (Cuba)", "Labor Thanksgiving Day (Japan)":
# another country's national day, which made greetings like "good morning cuba sure made today
# armed forces day". international/world days and dutch ones stay.
_PLACE_SUFFIX = re.compile(r"\(([^)]*)\)\s*$")
_KEEP_PLACES = ("netherlands", "dutch", "international", "worldwide")


def _foreign(name: str) -> bool:
    m = _PLACE_SUFFIX.search(name)
    if not m:
        return False
    where = m.group(1).lower()
    return not any(w in where for w in _KEEP_PLACES)


def fun_holidays_today() -> list[str]:
    """quirky/named 'days' today (e.g. 'Roald Dahl Day'), via wikipedia.

    religious feast days are filtered out since they exist for nearly every
    date and drown out the actually fun/notable ones.
    """
    month, day = _today_month_day()
    try:
        data = _get_json(f"/holidays/{month}/{day}")
    except Exception:  # noqa: BLE001
        logger.exception("failed to fetch onthisday holidays")
        return []
    names = []
    for entry in data.get("holidays", []):
        text = (entry.get("text") or "").strip()
        if not text or text.lower().startswith("christian feast day"):
            continue
        # matthias doesn't do halloween / death-themed days (bot/interests.py)
        if is_avoided(text):
            continue
        # some entries are "label:\nname" - keep just the name
        name = text.splitlines()[-1].strip()
        if _foreign(name):
            continue
        names.append(name)
    return names
