import logging
import threading

from openai import OpenAI
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

import config
from bot import mute, state
from bot.channels import ensure_joined
from bot.embed_queue import start_worker as start_embed_queue
from bot.handlers import handle_message
from bot.history_store import init_db, load_history
from bot.log import setup_logging
from bot.prompt import load_prompt
from bot.memory import dm_conv_key, trim_memory
from bot.scheduler import start_daily_scheduler
from bot.reminders import init_table as init_reminders_table
from bot.rtm import start as start_rtm
from bot.socket_guard import drop_half_messages
from bot.watch import (
    JOIN_GROUP_ACTION,
    handle_join_group_action,
    handle_member_joined_channel,
    handle_member_left_channel,
)

logger = logging.getLogger("noodle")


def build_app() -> App:
    setup_logging()

    application = App(token=config.SLACK_USER_TOKEN)
    client = OpenAI(api_key=config.OPENAI_API_KEY, base_url=config.AI_ENDPOINT)

    # resolve our own identity so we never reply to ourselves
    auth = application.client.auth_test()
    state.AUTH_USER_ID = auth.get("user_id")
    state.BOT_ID = auth.get("bot_id")
    state.MENTION_IDS = {mid for mid in (state.AUTH_USER_ID, state.BOT_ID) if mid}
    state.app = application
    state.client = client
    state.SYSTEM_PROMPT = load_prompt()
    state.MUTED = mute.load()

    # restore persisted dm history (dms only, for now) so conversations
    # survive a restart
    init_db()
    init_reminders_table()
    # backfill any embeddings the ai endpoint was too down to do earlier
    start_embed_queue()
    dm_key = dm_conv_key()
    dm_history = load_history(dm_key)
    trim_memory(dm_history)
    state.MEMORY[dm_key] = dm_history
    logger.info("restored %d persisted dm turn(s)", len(dm_history))

    # wire the message event handler
    application.event("message")(handle_message)

    # channel join/leave analytics + automations (@matthias-day opt-in button / removal)
    application.event("member_joined_channel")(handle_member_joined_channel)
    application.event("member_left_channel")(handle_member_left_channel)
    # the opt-in button on the join ephemeral (needs Interactivity on in the slack app settings)
    application.action(JOIN_GROUP_ACTION)(handle_join_group_action)

    # join the channels noodle is configured to work in (silently - sends nothing)
    threading.Thread(target=ensure_joined, daemon=True).start()

    # presence (green dot) + typing indicator, only when the web session is configured
    start_rtm()

    # daily @matthias-day ping reminder + morning wakeup dm
    start_daily_scheduler()

    logger.info(
        "noodle online as user=%s bot=%s", state.AUTH_USER_ID, state.BOT_ID
    )
    return application


def start_bot() -> None:
    application = build_app()
    logger.info("starting noodle in socket mode...")
    handler = SocketModeHandler(application, config.SLACK_APP_TOKEN)
    drop_half_messages(handler.client)
    handler.start()
