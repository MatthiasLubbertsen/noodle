import collections
import datetime
import logging
import time
import urllib.parse

import config
from bot import features
from bot.httpjson import get_json
from bot.tz import AMSTERDAM_TZ

logger = logging.getLogger("noodle")

API_URL = "https://api.listenbrainz.org/1"
# the listens endpoint returns at most 1000 per call; 20 pages is far more than a week of music
PAGE_SIZE = 1000
MAX_PAGES = 20

# listenbrainz's own stats ranges. this_* = the current week/month/year so far, week/month/year =
# the previous full one. stats are computed by listenbrainz about once a day, so they lag a bit
RANGES = ("this_week", "this_month", "this_year", "week", "month", "quarter", "half_yearly", "year", "all_time")
# kind -> (stats endpoint, payload key)
_TOP = {"artists": ("artists", "artists"), "tracks": ("recordings", "recordings"), "albums": ("releases", "releases")}


def configured() -> bool:
    return features.enabled("listenbrainz")


def _user_url(path: str) -> str:
    return f"{API_URL}/user/{urllib.parse.quote(config.LISTENBRAINZ_USER, safe='')}/{path}"


def _track_line(listen: dict) -> str:
    meta = listen.get("track_metadata") or {}
    line = f"{meta.get('track_name') or '?'} by {meta.get('artist_name') or '?'}"
    album = meta.get("release_name")
    return f"{line} ({album})" if album else line


def now_playing() -> str:
    """what matthias is listening to right now (or last played), via his listenbrainz
    listens - his server pushes spotify's playing-now and listens there."""
    if not configured():
        return "listenbrainz isn't configured (LISTENBRAINZ_USER missing)"
    try:
        playing = get_json(_user_url("playing-now"))["payload"]["listens"]
        recent = get_json(_user_url("listens"), {"count": 5})["payload"]["listens"]
    except Exception:  # noqa: BLE001
        logger.exception("listenbrainz lookup failed")
        return "listenbrainz lookup failed, check logs"
    if not playing and not recent:
        return "no listens found on listenbrainz"
    head = f"playing right now: {_track_line(playing[0])}" if playing else "nothing playing right now"
    lines = [f"- {_track_line(t)}" for t in recent[:4]]
    return head + ("\nrecently played:\n" + "\n".join(lines) if lines else "")


def listens_between(start_ts: int, end_ts: int) -> list[dict]:
    """every listen with start_ts <= listened_at < end_ts (unix seconds), newest first.
    raises on failure. pages backwards with max_ts, which listenbrainz treats as exclusive."""
    out: list[dict] = []
    max_ts = end_ts
    for _ in range(MAX_PAGES):
        page = get_json(_user_url("listens"), {"max_ts": max_ts, "count": PAGE_SIZE})["payload"]["listens"]
        out.extend(t for t in page if t.get("listened_at", 0) >= start_ts)
        if len(page) < PAGE_SIZE or page[-1].get("listened_at", 0) <= start_ts:
            return out
        max_ts = page[-1]["listened_at"]
    logger.warning("listenbrainz: stopped after %d pages of listens", MAX_PAGES)
    return out


def listen_count(start_ts: int, end_ts: int) -> int | None:
    """tracks played in [start_ts, end_ts) (unix seconds), or None."""
    if not configured():
        return None
    try:
        return len(listens_between(start_ts, end_ts))
    except Exception:  # noqa: BLE001
        logger.exception("listenbrainz listen count failed")
        return None


def listens_today() -> int | None:
    """how many tracks played today (amsterdam), or None if unavailable."""
    midnight = datetime.datetime.now(AMSTERDAM_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return listen_count(int(midnight.timestamp()), int(time.time()) + 1)


def top(kind: str, stats_range: str = "this_week", limit: int = 10) -> list[str] | None:
    """top artists/tracks/albums for a listenbrainz stats range as 'name (N plays)'
    lines. [] = listenbrainz hasn't computed that range yet, None = not configured / failed."""
    if not configured() or kind not in _TOP or stats_range not in RANGES:
        return None
    endpoint, key = _TOP[kind]
    try:
        data = get_json(
            f"{API_URL}/stats/user/{urllib.parse.quote(config.LISTENBRAINZ_USER, safe='')}/{endpoint}",
            {"range": stats_range, "count": limit},
            allow_empty=True,  # 204: no stats for this range yet
        )
        items = [] if data is None else data["payload"][key]
    except Exception:  # noqa: BLE001
        logger.exception("listenbrainz top %s failed", kind)
        return None
    lines = []
    for i in items:
        name = i.get("artist_name") if kind == "artists" else i.get("track_name" if kind == "tracks" else "release_name")
        name = name or "?"
        if kind != "artists":
            name += f" by {i.get('artist_name') or '?'}"
        lines.append(f"{name} ({i.get('listen_count', '?')} plays)")
    return lines


def top_of(listens: list[dict], kind: str, limit: int = 5) -> list[str]:
    """top artists or tracks counted straight from a list of listens (exact for any
    window, unlike the stats api which is per calendar week and a day behind)."""
    counts: collections.Counter = collections.Counter()
    for t in listens:
        meta = t.get("track_metadata") or {}
        artist = meta.get("artist_name") or "?"
        counts[artist if kind == "artists" else f"{meta.get('track_name') or '?'} by {artist}"] += 1
    return [f"{name} ({n} plays)" for name, n in counts.most_common(limit)]
