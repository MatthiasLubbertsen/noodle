import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"missing required environment variable: {name}")
    return value


# --- slack ---
SLACK_USER_TOKEN = _require("SLACK_USER_TOKEN")
SLACK_APP_TOKEN = _require("SLACK_APP_TOKEN")
# optional: noodle's web-client session (xoxc token + `d` cookie of ITS account). with both
# set, noodle connects like a real slack client: always online (green dot) and shows
# "typing..." while it works on a reply. see bot/rtm.py.
SLACK_WEB_TOKEN = os.getenv("SLACK_WEB_TOKEN", "")
SLACK_WEB_COOKIE = os.getenv("SLACK_WEB_COOKIE", "")

# --- security ---
# only this slack user id is allowed to talk to noodle via direct message
USER_ID = _require("USER_ID")

# --- ai / openrouter ---
OPENAI_API_KEY = _require("OPENAI_API_KEY")

# openrouter exposes an openai-compatible api at <base>/v1
AI_ENDPOINT = os.getenv("AI_ENDPOINT", "https://openrouter.ai/api")
if not AI_ENDPOINT.endswith("/v1"):
    AI_ENDPOINT = AI_ENDPOINT.rstrip("/") + "/v1"

MODEL = os.getenv("MODEL", "gpt-4o-mini")

# embeddings model for semantic memory search, via the ai endpoint's
# /embeddings route (see bot/embeddings.py). qwen3-embedding-8b: cheap
# (~$0.01/1M tokens), multilingual, 32k context - deliberately not a :free
# model (those come with retention/quality tradeoffs not worth it here).
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "qwen/qwen3-embedding-8b")
# cheap, fast model that writes the "on it" line when a slow tool call takes a while and the main
# model didn't write one itself (bot/progress.py). small and non-reasoning on purpose: it must be quick
ONIT_MODEL = os.getenv("ONIT_MODEL", "upstage/solar-mini-4-5")

# --- channels ---
# comma separated channel ids where noodle replies to mentions.
# leave empty to disable channel replies, or set to "*" to allow any channel.
ALLOWED_CHANNELS_RAW = os.getenv("ALLOWED_CHANNELS", "")
ALLOWED_CHANNELS = [c.strip() for c in ALLOWED_CHANNELS_RAW.split(",") if c.strip()]
ALLOW_CHANNEL_WILDCARD = "*" in ALLOWED_CHANNELS

# --- chunking / pacing ---
CHUNK_DELAY_SECONDS = float(os.getenv("CHUNK_DELAY_SECONDS", "0.5"))

# minimum gap between unprompted (no-mention) replies in the same channel, so
# noodle doesn't chime into a busy channel over and over back to back.
UNPROMPTED_COOLDOWN_SECONDS = float(os.getenv("UNPROMPTED_COOLDOWN_SECONDS", "300"))

# --- daily DMs ---
# everything runs in Europe/Amsterdam time - not configurable, matthias lives there.
# "HH:MM" time noodle DMs USER_ID a reminder to send today's @matthias-day ping
DAILY_PING_REMINDER = os.getenv("DAILY_PING_REMINDER", "19:00")
# "HH:MM" time noodle DMs USER_ID the wakey-wakey / special-day / news digest.
# only used without the web session (SLACK_WEB_TOKEN + SLACK_WEB_COOKIE): with it, the morning
# dm goes out when USER_ID first comes online instead (see bot/wakeup.py), or at
# MORNING_FALLBACK_DM if he hasn't by then
DAILY_MORNING_DM = os.getenv("DAILY_MORNING_DM", "08:00")
# "HH:MM": with presence mode, send the morning dm anyway at this time if he never came online
MORNING_FALLBACK_DM = os.getenv("MORNING_FALLBACK_DM", "12:00")
# "HH:MM": presence mode never sends the morning dm before this (slack presence can flicker "active"
# in the middle of the night without him being around, real incident: a dm at 03:00)
MORNING_EARLIEST_DM = os.getenv("MORNING_EARLIEST_DM", "06:00")

# "HH:MM" time noodle DMs a short end-of-day wrap-up (slack messages, commits,
# tracks played). it never drafts the @matthias-day recap - matthias writes that.
DAILY_WRAPUP_DM = os.getenv("DAILY_WRAPUP_DM", "21:30")
# weekly jobs, "<mon|tue|wed|thu|fri|sat|sun> HH:MM" (amsterdam time):
# a recap of the week's @matthias-day journal entries...
WEEKLY_JOURNAL = os.getenv("WEEKLY_JOURNAL", "sun 18:00")
# ...and a music insights recap from last.fm (needs LASTFM_*)
WEEKLY_MUSIC = os.getenv("WEEKLY_MUSIC", "sun 18:30")

# --- proactivity guardrails ---
# unprompted pings (the github watcher, sky/aurora dms) are held during quiet hours
# ("HH:MM-HH:MM", may wrap past midnight) and capped per day. fixed-time dms
# (morning, wrap-up, weekly) are exempt.
QUIET_HOURS = os.getenv("QUIET_HOURS", "23:00-07:30")
# the live aurora alert is only useful when it's dark, which is mostly inside quiet hours, so
# by default it ignores them (it still counts against the daily cap). 0 = respect them
AURORA_IN_QUIET_HOURS = os.getenv("AURORA_IN_QUIET_HOURS", "1").strip().lower() not in ("0", "false", "no")
PROACTIVE_DAILY_CAP = int(os.getenv("PROACTIVE_DAILY_CAP", "10"))

# --- weather (open-meteo, no key needed) ---
# PRIVATE (this is where matthias lives): set these in .env only, never
# hardcode a default here. the get_weather tool's default when no place is given
WEATHER_DEFAULT_LOCATION = os.getenv("WEATHER_DEFAULT_LOCATION", "").strip()
# places covered by the morning dm
WEATHER_LOCATIONS = [
    n.strip() for n in os.getenv("WEATHER_LOCATIONS", "").split(",") if n.strip()
]
# places for the morning dm on saturdays and sundays (just his primary place). unset =
# WEATHER_DEFAULT_LOCATION, else the first of WEATHER_LOCATIONS
WEEKEND_WEATHER_LOCATIONS = [
    n.strip() for n in os.getenv("WEEKEND_WEATHER_LOCATIONS", "").split(",") if n.strip()
]

# --- last.fm (now playing; spotify can scrobble to it, no oauth app needed) ---
# both optional - unset just disables the now_playing tool / wrap-up line
LASTFM_API_KEY = os.getenv("LASTFM_API_KEY", "")
LASTFM_USER = os.getenv("LASTFM_USER", "")

# --- github (tool + notification watcher) ---
# a CLASSIC personal access token (scopes: repo, notifications) - the
# notifications api doesn't work with fine-grained tokens. optional: unset
# disables the tool, the watcher and the wrap-up commit count.
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
GITHUB_USER = os.getenv("GITHUB_USER", "MatthiasLubbertsen")
# how often the watcher checks for new notifications
GITHUB_POLL_SECONDS = int(os.getenv("GITHUB_POLL_SECONDS", "300"))

# --- uptime watcher (bot/uptime_watch.py) ---
# reads matthias's uptime kuma over its socket.io feed, nothing is probed by noodle itself. KUMA_URL = a base url
# noodle can reach kuma on directly (an internal address like http://uptime-kuma:3001 is best: a login proxy in
# front of the public url would block noodle too). set = on. kuma with auth disabled needs nothing else; with auth
# on, KUMA_USERNAME + KUMA_PASSWORD (no 2fa). a monitor is only announced once it has been
# down for UPTIME_DOWN_MINUTES in a row (0 = right away), so restarts and short blips send nothing.
KUMA_URL = os.getenv("KUMA_URL", "").strip().rstrip("/")
KUMA_USERNAME = os.getenv("KUMA_USERNAME", "").strip()
KUMA_PASSWORD = os.getenv("KUMA_PASSWORD", "")
UPTIME_POLL_SECONDS = max(30, int(os.getenv("UPTIME_POLL_SECONDS", "60")))
UPTIME_DOWN_MINUTES = max(0.0, float(os.getenv("UPTIME_DOWN_MINUTES", "5")))

# --- hackatime (hack club's wakatime: coding time) ---
# his hackatime username (or slack id). set = the public `hackatime` tool + the hour
# milestone posts (every hour in LOGS_CHANNEL_ID and the channels he subscribed).
# the api key (hackatime settings page) is only needed if his stats aren't public.
HACKATIME_USERNAME = os.getenv("HACKATIME_USERNAME", "").strip()
HACKATIME_API_KEY = os.getenv("HACKATIME_API_KEY", "")
HACKATIME_POLL_SECONDS = int(os.getenv("HACKATIME_POLL_SECONDS", "600"))

# repo the release notes read their changes from (bot/release_watch.py); the commit this image
# was built from comes from the GIT_SHA build arg, there is no env var for it
GITHUB_REPO = os.getenv("GITHUB_REPO", "MatthiasLubbertsen/noodle")

# --- parcel tracking (bot/parcels.py) ---
# how often the followed parcels are checked at postnl / dhl / ampere (seconds, at least 5 minutes)
PARCEL_POLL_SECONDS = max(300, int(os.getenv("PARCEL_POLL_SECONDS", "900")))
# PRIVATE, optional: the postcode his parcels go to, used when he only sends a code. postnl mostly
# needs one. no default, and it never reaches the model or the logs.
PARCEL_POSTCODE = os.getenv("PARCEL_POSTCODE", "")

# how often to check whether matthias got promoted to workspace admin (bot/admin_watch.py)
ADMIN_POLL_SECONDS = int(os.getenv("ADMIN_POLL_SECONDS", "300"))

# how often to check whether kiri (libracoder/kiri) has its first stable 1.x release (bot/kiri_watch.py)
KIRI_POLL_SECONDS = int(os.getenv("KIRI_POLL_SECONDS", "21600"))

# the "@matthias-day" usergroup: pinging it triggers a "messages sent today" recap.
# matched by id (<!subteam^ID>); the label "matthias-day" is always matched
# too as a fallback (catches a plain, unexpanded "@matthias-day" typed as
# text). defaults to the real usergroup id - a real subteam mention never
# contains the literal text "matthias-day" (slack renders it as a bare
# <!subteam^ID>, no readable label), so without this id configured the
# fallback alone essentially never matches and the ping goes undetected.
MATTHIAS_DAY_GROUP_ID = os.getenv("MATTHIAS_DAY_GROUP_ID", "S0AK8LYJ8FR")

# the one channel matthias posts his daily @matthias-day recap in - used by
# bot/matthias_day.py (the live listener) and scripts/backfill_matthias_day.py.
MATTHIAS_DAY_CHANNEL_ID = os.getenv("MATTHIAS_DAY_CHANNEL_ID", "C0A9NJT2BCJ")
# "HH:MM": a @matthias-day recap posted after midnight but before this is the PREVIOUS
# day's recap (message count, 50 days day number, journal date). real incident: his
# saturday recap at 00:23 got "zero messages, sunday off" and a 50 days post one day ahead.
RECAP_DAY_CUTOFF = os.getenv("RECAP_DAY_CUTOFF", "05:00")

# hack club's "50 days" challenge: link to matthias's goal message there. when
# set, every @matthias-day recap is linked into that thread (bot/fifty_days.py).
FIFTY_DAYS_THREAD = os.getenv("FIFTY_DAYS_THREAD", "")

# --- freedom.to focus sessions ---
# matthias's self-hosted link shortener - see bot/links.py.
# optional: the tool is only offered when BOTH the base url and the key are set
# (no default base, since others run this project too), e.g. https://go.example.com/api/v1
LINKS_API_BASE = os.getenv("LINKS_API_BASE", "").strip()
LINKS_API_KEY = os.getenv("LINKS_API_KEY", "")
# matthias's self-hosted api for his freedom.to account
# (github.com/MatthiasLubbertsen/freedom) - see bot/freedom.py. empty key
# means the start_freedom_session tool just reports it's not configured,
# rather than this being a _require()d startup failure (it's optional).
FREEDOM_API_BASE = os.getenv("FREEDOM_API_BASE", "https://freedom.matthiaz.dev")
FREEDOM_API_KEY = os.getenv("FREEDOM_API_KEY", "")
# comma-separated device NAMES (exactly as shown in freedom's dashboard) -
# ONLY these may ever be blocked. the freedom account is SHARED with
# matthias's dad, so "every device on the account" is never safe here - it
# would block his dad's devices too. resolved to ids at call time via
# GET /api/devices, so renaming a device in freedom just means updating
# this list, not redeploying code.
FREEDOM_DEVICE_NAMES = [
    n.strip() for n in os.getenv("FREEDOM_DEVICE_NAMES", "Matthias Windows,mopa5m").split(",") if n.strip()
]

# --- matthias's OWN slack user token (xoxp-..., scope search:read) ---
# used for exactly ONE thing: counting how many messages matthias sent today
# (bot/stats.py), so private channels and dms are counted too - noodle's own
# token can only see what noodle has joined. only the total count is ever read.
# NEVER use this anywhere else (not for reading messages, not for posting, not
# for any tool). unset = the count falls back to noodle's own, narrower search.
MATTHIAS_USER_TOKEN = os.getenv("MATTHIAS_USER_TOKEN", "")

# --- code sandbox (python + javascript in wasm, separate container) ---
# base url of the sandbox service and its shared secret. NO TOKEN = NO SANDBOX: the run_code
# tool is not offered to the model at all (see bot/features.py) and the sandbox container idles.
SANDBOX_URL = os.getenv("SANDBOX_URL", "http://sandbox:8080").rstrip("/")
SANDBOX_TOKEN = os.getenv("SANDBOX_TOKEN", "")

# --- channel join/leave analytics ---
# the one channel noodle watches for member_joined_channel/member_left_channel.
# leave empty to disable this feature entirely.
WATCHED_CHANNEL_ID = os.getenv("WATCHED_CHANNEL_ID", "")
# where join/leave (+ @matthias-day group changes) get logged
LOGS_CHANNEL_ID = os.getenv("LOGS_CHANNEL_ID", "")
# ephemeral message posted in the watched channel when someone joins,
# visible only to the person who just joined (welcoming them in). "{user}"
# is replaced with a real <@USERID> mention of that person.
JOIN_EPHEMERAL_MESSAGE = os.getenv(
    "JOIN_EPHEMERAL_MESSAGE", "hey {user}, welcome! say hi and introduce yourself :)"
)
# what happens with the @matthias-day ping group when someone joins the watched channel:
# "button" (default) = nobody is added, the ephemeral above gets a button to opt in;
# "auto" = the old behaviour, every joiner is added right away (no button).
JOIN_GROUP_MODE = os.getenv("JOIN_GROUP_MODE", "button").strip().lower()
# the button's label (slack cuts it off at 75 characters)
JOIN_BUTTON_LABEL = os.getenv("JOIN_BUTTON_LABEL", "ping me for the daily update")
# what the person who clicked gets to see (only them): added, already in it, or it failed
JOIN_BUTTON_ADDED_MESSAGE = os.getenv(
    "JOIN_BUTTON_ADDED_MESSAGE", "done, you're in the ping group now :)"
)
JOIN_BUTTON_ALREADY_MESSAGE = os.getenv(
    "JOIN_BUTTON_ALREADY_MESSAGE", "you're already in the ping group :)"
)
JOIN_BUTTON_FAILED_MESSAGE = os.getenv(
    "JOIN_BUTTON_FAILED_MESSAGE", "that didn't work, try the button again in a bit"
)

# --- one-off mass invite (bot/invite.py) ---
# at INVITE_AT ("YYYY-MM-DD HH:MM", amsterdam time) noodle invites INVITE_USERS (comma separated
# user ids) to INVITE_CHANNEL_ID (default: the watched channel) with its own account, once, in
# small batches. needs channels:write on SLACK_USER_TOKEN. any of the three empty = off.
INVITE_AT = os.getenv("INVITE_AT", "")
INVITE_USERS = os.getenv("INVITE_USERS", "")
INVITE_CHANNEL_ID = os.getenv("INVITE_CHANNEL_ID", "") or WATCHED_CHANNEL_ID

# --- paths ---
SYSTEM_PROMPT_PATH = BASE_DIR / "prompts" / "system_prompt.md"
LOG_DIR = BASE_DIR / "logs"
DATA_DIR = BASE_DIR / "data"
NEWS_SEEN_PATH = DATA_DIR / "hackclub_news_seen.json"
# persistent, embedded conversation history (dms, threads, direct pings) -
# sqlite, see bot/history_store.py.
MEMORY_DB_PATH = DATA_DIR / "noodle_memory.db"
GITHUB_SEEN_PATH = DATA_DIR / "github_seen.json"
UPTIME_STATE_PATH = DATA_DIR / "uptime_state.json"
PARCELS_PATH = DATA_DIR / "parcels.json"
HACKATIME_SEEN_PATH = DATA_DIR / "hackatime_seen.json"
# channels that get a post for every hour he codes, see bot/sailors_log.py
SAILORS_LOG_PATH = DATA_DIR / "sailors_log.json"
ADMIN_SEEN_PATH = DATA_DIR / "admin_seen.json"
# mass invites already sent (bot/invite.py), so a restart never invites twice
INVITE_DONE_PATH = DATA_DIR / "invite_done.json"
RELEASE_SEEN_PATH = DATA_DIR / "release_seen.json"
KIRI_SEEN_PATH = DATA_DIR / "kiri_seen.json"
PROACTIVE_STATE_PATH = DATA_DIR / "proactive_state.json"
MORNING_STATE_PATH = DATA_DIR / "morning_sent.json"
GAMES_STATE_PATH = DATA_DIR / "games.json"
MESSAGE_AVERAGE_PATH = DATA_DIR / "message_average.json"
# threads/channels matthias told noodle to shut up in, see bot/mute.py
MUTED_PATH = DATA_DIR / "muted.json"
# embeddings the ai endpoint couldn't do yet, kept until it can (bot/embed_queue.py)
EMBED_QUEUE_PATH = DATA_DIR / "embed_queue.json"
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
