import logging

import config
from bot import github, lastfm, phrasebook
from bot.oneshot import complete, remember_facts
from bot.stats import average_fact, messages_sent_today

logger = logging.getLogger("noodle")


def build_wrapup_message() -> str | None:
    """a tiny end-of-day wrap-up from whatever numbers are available, or None
    if there are none. deliberately never drafts or mentions the
    @matthias-day recap - matthias writes that himself."""
    facts = []
    sent = messages_sent_today(config.USER_ID)
    if sent >= 0:
        facts.append(f"slack messages sent today: {sent}")
        avg = average_fact(config.USER_ID)
        if avg:
            facts.append(avg)
    if github.configured():
        try:
            count, repos = github.commits_today()
            facts.append(
                f"github commits today: {count}" + (f" (in {', '.join(repos)})" if repos else "")
            )
        except Exception:  # noqa: BLE001
            logger.exception("wrap-up: github commit count failed")
    tracks = lastfm.scrobbles_today()
    if tracks is not None:
        facts.append(f"tracks played today: {tracks}")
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
    # the model is out (retries spent, see bot/oneshot.py) - the numbers are the
    # point of this message, so they still go out, with a short line around them
    return phrasebook.with_facts("today by the numbers", "\n".join(f"- {f}" for f in facts))
