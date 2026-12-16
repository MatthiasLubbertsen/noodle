import logging

import config
from bot import github, listenbrainz
from bot.oneshot import complete, remember_facts
from bot.stats import average_per_day, messages_sent_today

logger = logging.getLogger("noodle")


def build_wrapup_message() -> str | None:
    """a tiny end-of-day wrap-up from whatever numbers are available, or None
    if there are none. deliberately never drafts or mentions the
    @matthias-day recap - matthias writes that himself."""
    facts = []
    # the fallback if the model is down: a sentence to him, not a list of raw facts. real
    # incident: during a model outage he got "- his usual average is about 56 slack messages
    # a day (last 14 days)" as a bullet list every evening for a week.
    plain = []
    sent = messages_sent_today(config.USER_ID)
    if sent >= 0:
        facts.append(f"slack messages sent today: {sent}")
        avg = average_per_day(config.USER_ID)
        if avg is not None:
            facts.append(f"his usual average is about {avg:.0f} slack messages a day (all time)")
            plain.append(f"{sent} slack messages today (you usually send about {avg:.0f})")
        else:
            plain.append(f"{sent} slack messages today")
    if github.configured():
        try:
            count, repos = github.commits_today()
            facts.append(
                f"github commits today: {count}" + (f" (in {', '.join(repos)})" if repos else "")
            )
            if count:
                plain.append(f"{count} commit{'' if count == 1 else 's'}")
        except Exception:  # noqa: BLE001
            logger.exception("wrap-up: github commit count failed")
    tracks = listenbrainz.listens_today()
    if tracks is not None:
        facts.append(f"tracks played today: {tracks}")
        if tracks:
            plain.append(f"{tracks} track{'' if tracks == 1 else 's'} played")
    if not facts:
        return None
    remember_facts("end-of-day stats", "\n".join(facts))

    text = complete(
        "it's the end of the day. write ONE short wrap-up message for matthias in "
        "your own voice, 2-3 sentences max, using only the facts below. be warm, "
        "not a report; always say how many slack messages he sent today (his average is just context you can use creatively, or ignore), and mention the other numbers too, but skip any other stat that is zero or boring. do NOT mention, "
        "remind about or draft his @matthias-day recap - he writes that himself.\n\n"
        "facts:\n" + "\n".join(facts),
        max_tokens=200,
    )
    if text:
        return text
    if not plain:
        return None
    joined = ", ".join(plain[:-1]) + " and " + plain[-1] if len(plain) > 1 else plain[0]
    return f"day's done: {joined}."
