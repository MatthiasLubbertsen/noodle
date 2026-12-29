import logging
import threading
import time

import config
from bot import state
from bot.usergroups import ensure_member, ensure_not_member

logger = logging.getLogger("noodle")

# action_id of the opt-in button on the join ephemeral, registered in bot/app.py
JOIN_GROUP_ACTION = "join_ping_group"
# slack refuses a button label over 75 characters
_BUTTON_LABEL_MAX = 75

# slack can deliver the same join event twice (a redelivery after a socket reconnect). one join
# = one log line and one welcome, so a second join event for the same person within this many
# seconds is dropped. leaving and coming back later still gets a fresh welcome.
JOIN_DEDUP_SECONDS = 300
_recent_joins: dict[str, float] = {}
_recent_joins_lock = threading.Lock()


def _already_handled(user: str) -> bool:
    now = time.monotonic()
    with _recent_joins_lock:
        for uid in [u for u, t in _recent_joins.items() if now - t > JOIN_DEDUP_SECONDS]:
            del _recent_joins[uid]
        if user in _recent_joins:
            return True
        _recent_joins[user] = now
        return False


def _log(text: str) -> None:
    if not config.LOGS_CHANNEL_ID:
        logger.warning("not logging %r: LOGS_CHANNEL_ID is empty", text)
        return
    try:
        state.app.client.chat_postMessage(channel=config.LOGS_CHANNEL_ID, text=text)
        logger.info("logged to %s: %s", config.LOGS_CHANNEL_ID, text)
    except Exception:  # noqa: BLE001
        logger.exception("failed to post to logs channel %s", config.LOGS_CHANNEL_ID)


def handle_member_joined_channel(event: dict) -> None:
    channel = event.get("channel")
    user = event.get("user")
    if not config.WATCHED_CHANNEL_ID or channel != config.WATCHED_CHANNEL_ID:
        # slack delivers these for every channel the user token can see; ignore the rest quietly
        logger.debug("ignoring member_joined_channel for unwatched channel %s", channel)
        return
    logger.info("member_joined_channel event: user=%s channel=%s", user, channel)
    if not user or user == state.AUTH_USER_ID:
        return
    if _already_handled(user):
        logger.info("duplicate member_joined_channel for %s, already welcomed", user)
        return

    # "button" (default): nobody is added on join, the ephemeral carries an opt-in button.
    # "auto": the old behaviour, every joiner is added right away.
    button = config.JOIN_GROUP_MODE != "auto" and bool(config.MATTHIAS_DAY_GROUP_ID)

    group_note = ""
    if config.MATTHIAS_DAY_GROUP_ID and not button:
        result = ensure_member(config.MATTHIAS_DAY_GROUP_ID, user)
        if result == "added":
            group_note = " and got added to the ping group"
        elif result == "already":
            group_note = " (already in the @matthias-day ping group)"
        elif result == "failed":
            group_note = " (couldn't add them to the @matthias-day ping group, check logs)"

    _log(f"<@{user}> joined <#{channel}>{group_note} :yay:")

    text = _welcome_text(user)
    if not text and not button:
        return
    kwargs = {"channel": channel, "user": user, "text": text or _button_label()}
    if button:
        kwargs["blocks"] = _join_blocks(text)
    # one joiner's failure (rate limit during a mass invite, they left again...) is logged and
    # never retried, so it can't hold up or hammer the api for the others
    try:
        state.app.client.chat_postEphemeral(**kwargs)
    except Exception:  # noqa: BLE001
        logger.exception("failed to post join ephemeral message to %s", user)


def _welcome_text(user: str) -> str:
    if not config.JOIN_EPHEMERAL_MESSAGE:
        return ""
    try:
        return config.JOIN_EPHEMERAL_MESSAGE.format(user=f"<@{user}>")
    except (KeyError, IndexError, ValueError):
        # a stray "{" in the template from .env: send it as written rather than nothing
        logger.warning("JOIN_EPHEMERAL_MESSAGE has a placeholder other than {user}")
        return config.JOIN_EPHEMERAL_MESSAGE


def _button_label() -> str:
    return (config.JOIN_BUTTON_LABEL or "join the ping group")[:_BUTTON_LABEL_MAX]


def _section(text: str) -> dict:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def _join_blocks(text: str) -> list[dict]:
    blocks = [_section(text)] if text else []
    blocks.append({
        "type": "actions",
        "elements": [{
            "type": "button",
            "action_id": JOIN_GROUP_ACTION,
            "text": {"type": "plain_text", "text": _button_label(), "emoji": True},
        }],
    })
    return blocks


def handle_join_group_action(ack, body, respond) -> None:
    """the opt-in button on the join ephemeral: add whoever clicked to the ping group."""
    ack()
    # only ever the person slack says clicked, never anything carried in the button itself
    user = (body.get("user") or {}).get("id")
    channel = (body.get("channel") or {}).get("id") or (body.get("container") or {}).get("channel_id")
    logger.info("join group button: user=%s channel=%s", user, channel)
    if not user:
        return

    try:
        result = ensure_member(config.MATTHIAS_DAY_GROUP_ID, user) if config.MATTHIAS_DAY_GROUP_ID else "failed"
    except Exception:  # noqa: BLE001
        logger.exception("join group button failed for %s", user)
        result = "failed"

    if result == "added":
        _log(f"<@{user}> opted into the @matthias-day ping group with the join button :yay:")
        note = config.JOIN_BUTTON_ADDED_MESSAGE
    elif result == "already":
        note = config.JOIN_BUTTON_ALREADY_MESSAGE
    else:
        _log(f"<@{user}> clicked the join button but adding them to the @matthias-day ping group failed, check logs")
        note = config.JOIN_BUTTON_FAILED_MESSAGE

    welcome = _welcome_text(user)
    try:
        if result == "failed":
            # a separate ephemeral, so the button stays and they can try again
            respond(text=note, response_type="ephemeral", replace_original=False)
        else:
            # same message, button swapped for the result
            respond(
                text=f"{welcome}\n{note}" if welcome else note,
                blocks=([_section(welcome)] if welcome else []) + [_section(note)],
                response_type="ephemeral",
                replace_original=True,
            )
    except Exception:  # noqa: BLE001
        logger.exception("failed to answer the join group button for %s", user)
        if not channel:
            return
        try:
            state.app.client.chat_postEphemeral(channel=channel, user=user, text=note)
        except Exception:  # noqa: BLE001
            logger.exception("failed to post the join group result to %s", user)


def handle_member_left_channel(event: dict) -> None:
    channel = event.get("channel")
    user = event.get("user")
    if not config.WATCHED_CHANNEL_ID or channel != config.WATCHED_CHANNEL_ID:
        # slack delivers these for every channel the user token can see; ignore the rest quietly
        logger.debug("ignoring member_left_channel for unwatched channel %s", channel)
        return
    logger.info("member_left_channel event: user=%s channel=%s", user, channel)
    if not user or user == state.AUTH_USER_ID:
        return

    group_note = ""
    if config.MATTHIAS_DAY_GROUP_ID:
        result = ensure_not_member(config.MATTHIAS_DAY_GROUP_ID, user)
        if result == "removed":
            group_note = " and got removed from the @matthias-day ping group"
        elif result == "failed":
            group_note = " (they were in the @matthias-day ping group but removing them failed, check logs)"
        # "not_member" -> they weren't in the group, nothing to note

    _log(f"<@{user}> left <#{channel}>{group_note}.")
