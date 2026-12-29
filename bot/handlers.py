import logging
import threading
import random
import time

import config
from openai import APIConnectionError

from bot import fifty_days, matthias_day, mute, state
from bot.chunk import chunk_response
from bot.clean_words import scrub
from bot.gate import should_reply_unprompted
from bot.llm import ask_noodle
from bot.memory import conv_key
from bot.rtm import typing
from bot.slack_text import (
    _channel_link,
    _clean_text,
    _is_dm,
    _matthias_day_pinged,
    _mention_in_text,
)
from bot.stats import build_daily_summary

logger = logging.getLogger("noodle")


def _user_display(uid: str) -> str:
    # prefer slack's own users_info for a friendly name
    try:
        info = state.app.client.users_info(user=uid)
        if info.get("ok"):
            u = info.get("user", {}) or {}
            prof = u.get("profile", {}) or {}
            return (
                prof.get("display_name")
                or u.get("real_name")
                or u.get("name")
                or uid
            )
    except Exception:  # noqa: BLE001
        logger.exception("users_info failed for %s", uid)
    return uid


def location_label(event: dict) -> str:
    """describe where noodle is right now, including the channel/dm name."""
    channel = event.get("channel")
    if _is_dm(event):
        try:
            info = state.app.client.conversations_info(channel=channel)
            if info.get("ok"):
                ch = info.get("channel", {}) or {}
                uid = ch.get("user")
                if uid:
                    return f"you are in a direct message with {_user_display(uid)} (id {uid})."
        except Exception:  # noqa: BLE001
            logger.exception("dm info failed for %s", channel)
        return "you are in a direct message."
    return f"you are in {_channel_link(channel)}."


def _get_conv_lock(key: str) -> threading.Lock:
    with state.CONV_LOCKS_GUARD:
        lock = state.CONV_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            state.CONV_LOCKS[key] = lock
        return lock


def _is_noise(event: dict) -> bool:
    # our own messages and system/bot noise -> prevents reply loops
    if event.get("bot_id") or event.get("subtype"):
        return True
    if event.get("user") == state.AUTH_USER_ID:
        return True
    return False


def _should_respond(event: dict):
    """returns (ok, prompt, thread_ts, persist).

    persist is True for dms, direct pings (mentions), and thread
    continuations - noodle was actually addressed. it's False for the
    unprompted-reply gate chiming into ambient allowed-channel chatter
    noodle wasn't addressed in - not persisted/embedded (yet).
    """
    if _is_noise(event):
        return False, None, None, False

    user = event.get("user")
    text = event.get("text", "")
    channel = event.get("channel")
    thread_ts = event.get("thread_ts")

    if _is_dm(event):
        if user != config.USER_ID:
            logger.info("ignored DM from unauthorized user %s", user)
            return False, None, None, False
        return True, _clean_text(text), thread_ts, True

    # "shut up noodle" from matthias: go quiet here. checked before the mention/gate logic,
    # since the phrase itself names noodle. see bot/mute.py.
    place = thread_ts or channel
    if user == config.USER_ID and (mute.is_stop(text) or mute.stop_by_model(text)):
        mute.silence(channel, thread_ts)
        return False, None, None, False
    if _mention_in_text(text):
        # only a real @noodle ping brings a muted place back
        mute.unmute(place)
    elif place in state.MUTED:
        logger.info("ignored message in muted %s", place)
        return False, None, None, False

    mentioned = ("noodle" in text.lower()) or _mention_in_text(text)
    if mentioned:
        if (
            not config.ALLOW_CHANNEL_WILDCARD
            and channel not in config.ALLOWED_CHANNELS
        ):
            logger.info("ignored mention in non-allowed channel %s", channel)
            return False, None, None, False
        return True, _clean_text(text), thread_ts, True

    # inside threads noodle has joined, a message without a mention is only answered when the
    # gate says it makes sense (a continuation of what noodle just said), not every time.
    # no channel cooldown here: this is a live conversation noodle is already part of.
    if thread_ts and thread_ts in state.PARTICIPATING_THREADS:
        if should_reply_unprompted(text, conv_key(event)):
            logger.info("gate allowed a reply in joined thread %s", thread_ts)
            return True, _clean_text(text), thread_ts, True
        return False, None, None, False

    # allowed channels, no mention: let the gate decide if we should chime in,
    # but not more than once per UNPROMPTED_COOLDOWN_SECONDS in the same
    # channel, so noodle doesn't jump into every other message back to back.
    if config.ALLOW_CHANNEL_WILDCARD or channel in config.ALLOWED_CHANNELS:
        now = time.time()
        last = state.LAST_UNPROMPTED_REPLY.get(channel, 0.0)
        if now - last < config.UNPROMPTED_COOLDOWN_SECONDS:
            return False, None, None, False
        key = conv_key(event)
        if should_reply_unprompted(text, key):
            logger.info("gate allowed unprompted reply in %s", channel)
            state.LAST_UNPROMPTED_REPLY[channel] = now
            return True, _clean_text(text), thread_ts, False

    return False, None, None, False


# hand-written (the model is what just failed), in noodle's own voice
BLANK_REPLIES = [
    "uhh, my brain came up blank on that one. try again?",
    "i opened my mouth and nothing came out. say that again?",
    "oops, i stared at that and forgot how words work. one more time?",
    "huh, i totally blanked. poke me again?",
]


def _process(channel: str, prompt: str, thread_ts: str | None, key: str,
             location: str | None = None, persist: bool = False,
             user_id: str | None = None, origin: dict | None = None) -> None:
    # serialize everything for this conv_key: without this, several messages
    # arriving close together each run in their own thread and race on the
    # same state.MEMORY[key] list, which both corrupts the conversation
    # history and makes replies come out jumbled/delayed, looking like
    # noodle is answering several different messages at once in the wrong
    # order. this just makes them wait their turn, in order, instead.
    with _get_conv_lock(key):
        _process_locked(channel, prompt, thread_ts, key, location, persist, user_id, origin)


def _process_locked(channel: str, prompt: str, thread_ts: str | None, key: str,
                     location: str | None, persist: bool, user_id: str | None,
                     origin: dict | None = None) -> None:
    try:
        if thread_ts:
            # remember this thread so we keep answering in it
            state.PARTICIPATING_THREADS.add(thread_ts)
        with typing(channel, thread_ts):
            reply = ask_noodle(
                key, prompt, location=location, persist=persist, user_id=user_id, origin=origin
            )
        # cap fragments so noodle never spams the channel
        # never post an empty message: slack rejects it (no_text) and the reply turned
        # into "oops, something went wrong". ask_noodle already retried once.
        # scrub again right before posting: the board a game adds after the reply, or any
        # future path that skips _clean_reply, still can't carry a banned word
        fragments = [f for f in (scrub(c) for c in chunk_response(reply)) if f.strip()][:8]
        if not fragments:
            logger.warning("empty reply for %s, sending a fallback instead", key)
            fragments = [random.choice(BLANK_REPLIES)]
        for fragment in fragments:
            payload = {"channel": channel, "text": fragment}
            if thread_ts:
                payload["thread_ts"] = thread_ts
            resp = state.app.client.chat_postMessage(**payload)
            if not thread_ts:
                # this reply wasn't itself posted inside a thread, but
                # anyone can still hit "reply in thread" on it afterwards -
                # slack then uses ITS OWN ts as the new thread_ts, which
                # noodle would otherwise never recognize as a thread it
                # joined (a real case: someone replied to noodle's own
                # standalone mention-reply and got ignored for an hour).
                sent_ts = resp.get("ts")
                if sent_ts:
                    state.PARTICIPATING_THREADS.add(sent_ts)
            time.sleep(config.CHUNK_DELAY_SECONDS)
    except APIConnectionError:
        logger.exception("ai backend unreachable (network/proxy issue)")
        try:
            state.app.client.chat_postMessage(
                channel=channel,
                text="i can't reach my brain right now, the network is being weird",
            )
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        logger.exception("failed to handle message in %s", channel)
        try:
            state.app.client.chat_postMessage(
                channel=channel, text="oops, something went wrong on my end"
            )
        except Exception:  # noqa: BLE001
            pass


def _send_daily_stats_reply(channel: str, ts: str | None = None) -> None:
    # always a fresh top-level message, never a thread reply. `ts` is the ping's own, so a
    # recap posted after midnight counts the day it is about (see stats.build_daily_summary)
    try:
        summary = build_daily_summary(config.USER_ID, ts)
        state.app.client.chat_postMessage(channel=channel, text=summary)
    except Exception:  # noqa: BLE001
        logger.exception("failed to send daily stats reply in %s", channel)


def _is_ignored(text: str) -> bool:
    # a message starting with "# " is always ignored, no matter what
    return text.lstrip().startswith("# ")


def handle_message(event: dict) -> None:
    text = event.get("text", "") or ""
    # a @matthias-day ping always gets the stats recap, even if this
    # particular event got flagged as "noise" (bot_id/subtype set) -
    # confirmed cause: matthias posts it from a website that calls
    # chat.postMessage with his user token but without as_user=true, which
    # makes slack tag it bot-style even though it's genuinely him. gated on
    # EITHER event["user"] matching USER_ID (the normal case) OR the "user"
    # field being entirely missing while it lands in MATTHIAS_DAY_CHANNEL_ID
    # (in case that posting method also drops the real user field, leaving
    # only bot_id/username) - deliberately NOT "any message in that channel",
    # so someone else's message (even one that starts with a real ping-style
    # mention, however unlikely) never gets misattributed as matthias's own.
    is_matthias_day_ping = _matthias_day_pinged(text) and (
        event.get("user") == config.USER_ID
        or (event.get("user") is None and event.get("channel") == config.MATTHIAS_DAY_CHANNEL_ID)
    )
    if _is_noise(event):
        if not is_matthias_day_ping:
            return
        logger.info(
            "@matthias-day ping had bot_id=%r subtype=%r (would've been "
            "filtered as noise) - responding anyway",
            event.get("bot_id"),
            event.get("subtype"),
        )

    if _is_ignored(text):
        return

    # pinging the @matthias-day usergroup always gets today's stats recap,
    # regardless of mentions/allowed-channels/the unprompted-reply gate.
    if is_matthias_day_ping:
        channel = event.get("channel")
        threading.Thread(
            target=_send_daily_stats_reply,
            args=(channel, event.get("ts")),
            daemon=True,
        ).start()
        # also persist the cleaned ping into memory (see bot/matthias_day.py)
        # so it's searchable later and linked back to the original message.
        threading.Thread(
            target=matthias_day.persist_ping,
            args=(state.app.client, channel, event.get("ts"), text, event.get("blocks")),
            daemon=True,
        ).start()
        # and link it into his 50 days goal thread (no-op unless configured)
        threading.Thread(
            target=fifty_days.crosspost,
            args=(state.app.client, channel, event.get("ts"), text, event.get("blocks")),
            daemon=True,
        ).start()
        return

    ok, prompt, thread_ts, persist = _should_respond(event)
    if not ok:
        return
    channel = event.get("channel")
    key = conv_key(event)
    location = location_label(event)
    sender_id = event.get("user")
    logger.info(
        "incoming from=%s channel=%s ts=%s thread_ts=%s text=%r",
        sender_id, channel, event.get("ts"), thread_ts, (prompt or "")[:40],
    )
    # where this message came from, so scheduled reminders can default to
    # being delivered back to the same dm/channel/thread
    origin = {"channel": channel, "thread_ts": thread_ts, "is_dm": _is_dm(event)}
    # run the (slow) ai call + chunked sending off the socket thread
    threading.Thread(
        target=_process,
        args=(channel, prompt, thread_ts, key, location, persist, sender_id, origin),
        daemon=True,
    ).start()
