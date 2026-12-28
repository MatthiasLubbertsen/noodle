"""noodle's own take on sailor's log (hack club's slack bot that posts in a channel every time
someone passes another hour on a hackatime project). only ever about matthias's coding, and only
he can subscribe a channel, from his dm (enforced in tools._sailors_log()). a subscription follows
every project or just the ones he named. the hours come from bot/hackatime_watch.py.
"""
import json
import logging
import os
import re
import threading

import config
from bot import channels, hackatime
from bot.oneshot import complete, one_message

logger = logging.getLogger("noodle")

# tool calls (reply threads) and the hackatime watcher both use the file
_lock = threading.Lock()

_CHANNEL_ID = re.compile(r"\b([CG][A-Z0-9]{7,})\b")


def _load() -> dict[str, list[str] | None]:
    """{channel id: [project names], or None for every project}. an unreadable file raises, so a
    subscribe can never overwrite the other subscriptions with an empty list."""
    if not config.SAILORS_LOG_PATH.exists():
        return {}
    return json.loads(config.SAILORS_LOG_PATH.read_text(encoding="utf-8"))


def _save(subs: dict[str, list[str] | None]) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.SAILORS_LOG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(subs), encoding="utf-8")
    os.replace(tmp, config.SAILORS_LOG_PATH)


def channels_for(project: str) -> list[str]:
    """channels that want to hear about an hour on this project."""
    with _lock:
        subs = _load()
    return [cid for cid, projects in subs.items() if projects is None or project in projects]


def _match_projects(wanted: list[str]) -> tuple[list[str], str | None]:
    """(real hackatime names, None), or ([], what to tell him). names have to exist: a typo would
    otherwise be a subscription that silently never posts."""
    known = list(hackatime.project_totals())
    found = []
    for name in wanted:
        hits = [k for k in known if k == name] or [k for k in known if k.lower() == name.lower()]
        if len(hits) != 1:
            close = hits or [k for k in known if name.lower() in k.lower()][:8]
            hint = f"did he mean one of: {', '.join(close)}?" if close else "the hackatime tool's projects action lists them."
            return [], f"no single hackatime project is called {name!r}, so nothing was changed. {hint}"
        found.append(hits[0])
    return list(dict.fromkeys(found)), None


def _ensure_in(channel: str) -> str | None:
    """join the channel if needed. returns what's wrong, or None when noodle can post there."""
    is_member, is_private = channels._membership(channel)
    if is_member:
        return None
    result = "private" if is_private else channels.join(channel)
    if result == "joined":
        return None
    return (f"noodle isn't in <#{channel}> and can't join it ({result}), so nothing was changed. "
            "if it's private he has to invite noodle first.")


def _describe(channel: str, projects: list[str] | None) -> str:
    return f"<#{channel}>: " + ("every project" if projects is None else ", ".join(projects))


def _subscribe(channel: str, wanted: list[str]) -> str:
    projects = None
    if wanted:
        projects, problem = _match_projects(wanted)
        if problem:
            return problem
    problem = _ensure_in(channel)
    if problem:
        return problem
    with _lock:
        subs = _load()
        if projects is not None:
            # naming projects adds to the ones already followed; on a channel that followed
            # everything it narrows it down to these
            projects = list(dict.fromkeys((subs.get(channel) or []) + projects))
        subs[channel] = projects
        _save(subs)
    return f"saved. now following {_describe(channel, projects)}. a post goes out at every next full hour on a project."


def _unsubscribe(channel: str, wanted: list[str]) -> str:
    with _lock:
        subs = _load()
        if channel not in subs:
            return f"<#{channel}> isn't subscribed, nothing to stop."
        current = subs[channel]
        if wanted:
            if current is None:
                return (f"<#{channel}> follows every project, so one can't be taken out. nothing was changed. "
                        "he can subscribe it to only the projects he does want.")
            drop = {w.lower() for w in wanted}
            missing = drop - {p.lower() for p in current}
            if missing:
                return f"<#{channel}> doesn't follow {', '.join(sorted(missing))}, nothing was changed. it follows: {', '.join(current)}."
            left = [p for p in current if p.lower() not in drop]
            if left:
                subs[channel] = left
                _save(subs)
                return f"saved. now following {_describe(channel, left)}."
        del subs[channel]
        _save(subs)
    return f"saved. <#{channel}> gets no more coding posts."


def manage(args: dict) -> str:
    """the `sailors_log` tool's backend. returns plain text for the model."""
    action = args.get("action") or ""
    try:
        if action == "list":
            with _lock:
                subs = _load()
            return "\n".join(_describe(c, p) for c, p in subs.items()) or "no channels are subscribed."
        if action not in ("subscribe", "unsubscribe"):
            return f"unknown action {action!r}, use subscribe, unsubscribe or list."
        m = _CHANNEL_ID.search(args.get("channel") or "")
        if not m:
            return "need the channel's id (look it up by name first), nothing was changed."
        projects = args.get("projects") or []
        if isinstance(projects, str):
            projects = [projects]
        projects = [str(p).strip() for p in projects if str(p).strip()]
        return (_subscribe if action == "subscribe" else _unsubscribe)(m.group(1), projects)
    except Exception as exc:  # noqa: BLE001
        logger.exception("sailors log %s failed", action)
        return f"that failed, nothing was changed: {exc}"


def compose(name: str, hours: int, to_him: bool = False) -> str:
    """the post itself, in noodle's own voice. to_him: matthias is the only one reading (the logs
    channel), so noodle talks to him instead of telling other people about him."""
    audience = (
        "tell him in his private logs channel, where he's the only reader: talk straight to him as \"you\", "
        "never about him as \"matthias\" or \"he\","
        if to_him else "tell the people in a slack channel,"
    )
    text = one_message(complete(
        f"matthias just reached {hours} hour{'' if hours == 1 else 's'} of coding in total on his project "
        f"`{name}`. {audience} in your own voice: ONE short sentence, "
        "a little proud or a little teasing, worded your own way and not like an automated "
        f"\"has now coded for\" notification. write the number as {hours} and the project name exactly as "
        "given. it's his all-time total, not today's. use ONLY these facts, don't guess what the project "
        "is or what he did on it. no greeting, no @mentions.",
        max_tokens=100,
        detail=f"sailors log {name}",
    ))
    if text and name.lower() in text.lower() and re.search(rf"(?<!\d){hours}(?!\d)", text):
        return text
    who = "you're" if to_him else "matthias is"
    return f"{who} at {hours}h on {name} now"
