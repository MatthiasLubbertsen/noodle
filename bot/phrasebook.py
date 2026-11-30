"""procedural "sounds like noodle" sentences, assembled without a model.

when a scheduled message's model call has used up its retries (see
bot/oneshot.py), the message still has to go out - it used to go out as a
clunky one-off line like "(i had trouble putting today's update together,
sorry)". instead these pick a template and fill it from small word pools, so
the result is short, varied and still in noodle's voice (lowercase, warm, a
little dry) without a single token of model involved.

scope, deliberately: scheduled and proactive messages only - the morning dm,
the wrap-up, the recaps. NOT chat replies. when matthias actually talks to
noodle and the model is down, faking a conversational answer would be
pretending to have understood him; handlers.py still says plainly that the
brain is the thing that's down.
"""
import random

# what's wrong, from noodle's point of view. kept silly on purpose: the model
# being out of credit is not a crisis and shouldn't read like one.
_BRAIN = [
    "my brain's buffering",
    "my brain's offline",
    "my thinking bit is down",
    "my words are on a break",
    "my brain took the day off",
    "running on vibes right now",
    "my brain's in the shop",
    "the thinky part of me is napping",
    "i'm doing this one from memory",
    "brain's rebooting",
]

# how long it'll last. never a promise with a time in it - nobody knows.
_SOON = [
    "back soon",
    "it'll pass",
    "give it a bit",
    "should sort itself out",
    "i'll be my usual self later",
    "nothing broken, just slow",
    "normal service shortly",
]

# the bit that hands over to the raw facts underneath.
_HANDOVER = [
    "so here's {topic}, plain",
    "so {topic} as-is",
    "so {topic}, unpolished",
    "so, {topic}, no frills",
    "here's {topic} raw",
]


def aside() -> str:
    """one short "the model is down" clause, e.g. "my brain's buffering, back soon"."""
    return f"{random.choice(_BRAIN)}, {random.choice(_SOON)}"


def note() -> str:
    """the aside as a whole tiny message, for when there are no facts to carry."""
    return f"{aside()}."


def with_facts(topic: str, facts: str) -> str:
    """the aside, then the raw facts underneath.

    used where the message exists to deliver numbers or links (the weather,
    the wrap-up, the news): the prose is what's missing, the facts are not,
    and dropping them would lose the only part that matters.
    """
    handover = random.choice(_HANDOVER).format(topic=topic)
    return f"{random.choice(_BRAIN)}, {handover}:\n{facts}"


def greeting(opener: str) -> str:
    """a greeting that still greets. `opener` is the real greeting line (from
    matthias's greeting api, or the plain local one) - only the apology after
    it is assembled here, and it stays to one short clause."""
    opener = opener.rstrip(" .!,-")
    return f"{opener} - {aside()}."
