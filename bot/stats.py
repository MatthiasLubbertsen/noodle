import datetime
import json
import logging

from slack_sdk import WebClient

import config
from bot import phrasebook, state
from bot.matthias_day import is_late, recap_date
from bot.oneshot import complete
from bot.tz import AMSTERDAM_TZ

logger = logging.getLogger("noodle")

_user_client: WebClient | None = None


def _today_str() -> str:
    return datetime.datetime.now(AMSTERDAM_TZ).strftime("%Y-%m-%d")


def _counting_client():
    """the slack client used to count today's messages. matthias's OWN token
    (MATTHIAS_USER_TOKEN) when set, so private channels and dms count too;
    otherwise noodle's own, narrower view. this is the ONLY place that token is
    ever used or even constructed into a client - never reuse it elsewhere."""
    global _user_client
    if not config.MATTHIAS_USER_TOKEN:
        return state.app.client
    if _user_client is None:
        _user_client = WebClient(token=config.MATTHIAS_USER_TOKEN)
    return _user_client


def messages_sent_on(user_id: str, day: str) -> int:
    """count how many slack messages `user_id` sent on `day` (YYYY-MM-DD, amsterdam),
    via slack search. only the total is read (`count=1`), never any message content.

    returns -1 if the search itself failed (so callers can tell "0 messages"
    apart from "couldn't check").
    """
    query = f"from:<@{user_id}> on:{day}"
    try:
        resp = _counting_client().search_messages(query=query, count=1)
        if not resp.get("ok"):
            logger.warning("daily stats search failed: %s", resp.get("error"))
            return -1
        messages = resp.get("messages") or {}
        total = messages.get("total")
        if total is None:
            total = len(messages.get("matches", []))
        return total
    except Exception:  # noqa: BLE001
        logger.exception("daily stats search failed")
        return -1


def messages_sent_today(user_id: str) -> int:
    return messages_sent_on(user_id, _today_str())


BREAKDOWN_PAGE = 100
BREAKDOWN_MAX_PAGES = 10


def channel_breakdown(user_id: str, day: str | None = None) -> dict | None:
    """how many messages `user_id` sent per channel on `day` (YYYY-MM-DD, default today).

    searched as NOODLE'S OWN account, never with MATTHIAS_USER_TOKEN (that token only ever
    reads a total, see _counting_client): so this covers what noodle can see (public
    channels, its own dm with him). only each match's channel is read, never its text.

    returns {"channels": [(label, count), ...] most first, "seen": n, "complete": bool},
    or None if the search failed. real incident (dec 23): "which channel did i send the
    most messages in today?" had no tool for it, so the model tried the 5-result search
    tool, invented a `limit:1000` modifier (0 matches) and said search was "acting up"."""
    day = day or _today_str()
    query = f"from:<@{user_id}> on:{day}"
    counts: dict[str, int] = {}
    seen = 0
    complete = False
    try:
        for page in range(1, BREAKDOWN_MAX_PAGES + 1):
            resp = state.app.client.search_messages(
                query=query, count=BREAKDOWN_PAGE, page=page, sort="timestamp",
            )
            if not resp.get("ok"):
                logger.warning("channel breakdown search failed: %s", resp.get("error"))
                return None
            messages = resp.get("messages") or {}
            matches = messages.get("matches") or []
            for m in matches:
                label = _channel_label(m.get("channel"))
                counts[label] = counts.get(label, 0) + 1
            seen += len(matches)
            pages = ((messages.get("paging") or {}).get("pages")) or 1
            if not matches or page >= pages:
                complete = True
                break
    except Exception:  # noqa: BLE001
        logger.exception("channel breakdown search failed")
        return None
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return {"channels": ranked, "seen": seen, "complete": complete}


def _channel_label(channel) -> str:
    """a slack channel mention for a search match's channel, or a plain word for dms."""
    if not isinstance(channel, dict):
        return f"<#{channel}>" if channel else "somewhere unknown"
    if channel.get("is_im") or channel.get("is_mpim"):
        return "dms"
    cid, name = channel.get("id"), channel.get("name")
    if cid and name:
        return f"<#{cid}|{name}>"
    return f"<#{cid}>" if cid else "somewhere unknown"


def _load_average_state() -> dict:
    try:
        data = json.loads(config.MESSAGE_AVERAGE_PATH.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_average_state(data: dict) -> None:
    try:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        config.MESSAGE_AVERAGE_PATH.write_text(json.dumps(data))
    except OSError:
        logger.exception("could not save the message average")


def _first_message_day(user_id: str) -> str | None:
    """the amsterdam day of his oldest message slack search can find (YYYY-MM-DD), or None.
    reads only that one match's timestamp, never its text."""
    try:
        resp = _counting_client().search_messages(
            query=f"from:<@{user_id}>", count=1, sort="timestamp", sort_dir="asc",
        )
        if not resp.get("ok"):
            logger.warning("first-message search failed: %s", resp.get("error"))
            return None
        matches = (resp.get("messages") or {}).get("matches") or []
        if not matches or not matches[0].get("ts"):
            return None
        ts = float(matches[0]["ts"])
        return datetime.datetime.fromtimestamp(ts, AMSTERDAM_TZ).date().isoformat()
    except Exception:  # noqa: BLE001
        logger.exception("first-message search failed")
        return None


def _total_before(user_id: str, day: str) -> int:
    """all his messages ever sent before `day` (YYYY-MM-DD), -1 if the search failed."""
    try:
        resp = _counting_client().search_messages(query=f"from:<@{user_id}> before:{day}", count=1)
        if not resp.get("ok"):
            logger.warning("all-time count search failed: %s", resp.get("error"))
            return -1
        total = (resp.get("messages") or {}).get("total")
        return int(total) if total is not None else -1
    except Exception:  # noqa: BLE001
        logger.exception("all-time count search failed")
        return -1


def average_per_day(user_id: str, day: datetime.date | None = None) -> float | None:
    """his average slack messages per day over ALL TIME: every message before `day`
    (default today; `day` itself is excluded, it may not be finished) divided by the days
    from his first message up to the day before. two searches: the first day is looked up
    once and kept, the all-time total once per day (both in data/message_average.json).
    days without a single message count too. None if there's nothing to average."""
    today = day or datetime.datetime.now(AMSTERDAM_TZ).date()
    key = today.isoformat()
    state_ = _load_average_state()
    changed = False
    first = state_.get("first_day")
    if not first:
        first = _first_message_day(user_id)
        if first:
            state_["first_day"] = first
            changed = True
    totals = state_.get("totals") or {}
    total = totals.get(key)
    if total is None:
        n = _total_before(user_id, key)
        if n >= 0:
            total = n
            # a recap's day and today can both be asked for, keep a few
            totals = {d: totals[d] for d in sorted(totals)[-6:]}
            totals[key] = n
            state_["totals"] = totals
            changed = True
    if changed:
        _save_average_state(state_)
    if not first or total is None:
        return None
    days = (today - datetime.date.fromisoformat(first)).days
    if days < 1:
        return None
    return total / days


def average_fact(user_id: str, day: datetime.date | None = None) -> str | None:
    """the average as a fact line for the model, or None."""
    avg = average_per_day(user_id, day)
    if avg is None:
        return None
    return f"his usual average is about {avg:.0f} slack messages a day (all time)"


def build_daily_summary(user_id: str, ts: str | None = None) -> str:
    """the message count for the day a @matthias-day recap (posted at slack `ts`, default
    now) is about, written by the model (never a templated line). it is posted publicly in
    a channel, so it only ever contains the number.

    a recap posted after midnight (before RECAP_DAY_CUTOFF) is about YESTERDAY: real
    incident, his saturday recap at 00:23 was answered with sunday's count ("zero messages,
    taking a sunday off") while he had sent 95 on saturday."""
    day = recap_date(ts)
    late = is_late(ts)
    weekday = day.strftime("%A")
    count = messages_sent_on(user_id, day.isoformat())
    if count < 0:
        facts = "the search for the message count failed, so you don't know the number"
    elif late:
        facts = (
            f"the recap is for {weekday}: he posted it just after midnight, so it's technically "
            f"already the next day, but it's {weekday}'s recap and these are {weekday}'s numbers. "
            f"never say today is a different day or that he took the day off because of the hour\n"
            f"matthias sent {count} slack message{'' if count == 1 else 's'} on {weekday}"
        )
    else:
        facts = f"today is {weekday}\nmatthias has sent {count} slack message{'' if count == 1 else 's'} today"
    if count >= 0:
        avg = average_fact(user_id, day)
        if avg:
            facts += f"\n{avg}"
    when = f"{weekday}'s" if late else "today's"
    text = complete(
        f"someone just pinged matthias's daily recap group, so you're posting {when} "
        "message count in the channel for everyone to see. say it in your own voice, "
        "1-2 short sentences, a bit playful. mention the number. if you're given his "
        "average you may play with it however you like (above, below, right on it, "
        "or ignore it), be as creative as you want, no fixed format. nothing else "
        "about what he wrote or where. use ONLY these facts.\n\nfacts: " + facts,
        max_tokens=120,
    )
    if text:
        return text
    if count < 0:
        return "i couldn't count the messages, sorry"
    # the count is the whole point and it's fine - only the wording around it is missing
    counted = f"{count} messages on {weekday.lower()}" if late else f"{count} messages today"
    return f"{counted} - {phrasebook.aside()}"
