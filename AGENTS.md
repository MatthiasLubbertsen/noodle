# AGENTS.md — noodle project guide

noodle is a slack agent that runs on its **own, dedicated slack account** (a
user-type account, not a bot app) using the **slack bolt** framework in
**socket mode**.

> **important, easy to get wrong: noodle is NOT matthias's account.** noodle
> has its own slack account with its own identity (`state.AUTH_USER_ID`), and
> `SLACK_USER_TOKEN` is that account's token. matthias is a *different*
> person/account, identified only by `USER_ID`. "user token" / "user account"
> in this repo means the *type* of slack token (xoxp, as opposed to a bot
> token), never "matthias's login". consequences: anything noodle posts comes
> from noodle, not from matthias; noodle's search, history and channel access
> are limited to what the noodle account itself can see and has joined;
> matthias is just whoever messages it (the only authorized dm partner). don't
> write code, docs or replies that treat noodle's messages as sent by
> matthias, or that assume noodle can see everything matthias can.

it is powered by an it is powered by an
openai-compatible api (configured to **openrouter**) using a configurable
model (defaults described in `.env`).

all code, comments, and logs are written in english. the assistant persona
itself speaks in a warm, casual, lowercase style — that is the bot
character, not the codebase.

## project layout

```
noodle/
  main.py                 # thin entrypoint: builds the app, starts socket mode
  config.py               # loads .env, exposes settings + paths
  bot/                    # the bot, split into small focused modules
    __init__.py           # package marker
    state.py              # shared runtime state (app, client, memory, identity)
    app.py                # builds bolt app, resolves identity, starts socket mode
    handlers.py           # message event: decide whether to reply, then process
    gate.py               # "should noodle reply here?" unprompted-reply gate
    llm.py                # talks to the model, runs the tool loop
    tools.py              # tools the model can call (search, fetch, lookups)
    slack_text.py         # cleans incoming text, parses slack links, channel links
    clean_words.py        # words noodle must never write (damn, hell, religious exclamations) + the guard, see 4
    directory.py          # flaron user/channel directory (no auth needed)
    memory.py             # per-conversation memory helpers (+ the stable dm key)
    history_store.py      # persistent + embedded memory (sqlite), semantic search
    embeddings.py         # calls the ai endpoint's /embeddings route
    embed_queue.py        # durable queue of embeddings the endpoint couldn't do yet, see 4d-i
    exa.py                # calls the ai endpoint's /exa/answer + /exa/contents routes (web_search, fetch_url)
    webfetch.py           # fetch_url: guarded direct GET, html to text, exa fallback
    chunk.py              # splits replies into small slack messages
    rtm.py                # presence (green dot) + typing indicator via the web client websocket
    wakeup.py             # morning dm when matthias first comes online (presence over rtm.py)
    stats.py              # "messages sent today" recap (via slack search)
    almanac.py            # silly/named days today (wikipedia)
    interests.py          # topics matthias avoids (halloween, death themes): filtered from days, holidays, greetings
    news.py               # hack club news rss + persisted "seen" state
    morning.py            # builds the tiny morning wakeup message
    greeting.py           # matthias's own greeting api (the morning dm's opening line), see 7
    phrasebook.py         # procedural fallback sentences for when the model is out, see 7t
    scheduler.py          # daily background jobs (ping reminder, morning dm)
    tz.py                 # shared Europe/Amsterdam timezone constant
    usergroups.py         # add/remove a user from a slack usergroup
    watch.py              # channel join/leave analytics + automations
    invite.py             # one-off timed mass invite to a channel (INVITE_AT), see 8a
    matthias_day.py       # clean + persist @matthias-day recap pings into memory
    fifty_days.py         # links each @matthias-day recap into his 50 days goal thread, see 6c
    reminders.py          # scheduled reminders: sqlite store + recurrence math
    freedom.py            # calls matthias's self-hosted freedom.to focus-session api
    freedom_tool.py       # the full `freedom` tool (devices, blocklists, sessions, schedules)
    httpjson.py           # tiny shared GET-json helper (one retry) for the apis below
    dice.py               # dice notation parser + roller (roll_dice tool)
    weather.py            # open-meteo forecasts (morning dm + get_weather tool), cloud cover
    holidays.py           # nager.date public holidays (morning dm + public_holidays tool)
    sky.py                # sunset "tonight's sky" dm + live aurora alerts, see 7j
    lastfm.py             # last.fm now playing / tracks today (now_playing tool)
    github.py             # github rest calls (github tool, commit count)
    links.py              # link shortener api calls (links tool)
    github_watch.py       # new-notification diffing + persisted "seen" state
    uptime_watch.py       # reads his uptime kuma, dms when a monitor goes down / comes back, see 7o
    parcels.py            # follows parcels at postnl, dhl and ampère (parcels tool + watcher), see 7r
    hackatime.py          # hackatime api calls (hackatime tool, project totals)
    hackatime_watch.py    # hour milestones per project + persisted "seen" state
    sailors_log.py        # channels subscribed to his coding hours + the hourly persona post, see 7k-b
    admin_watch.py        # dm when matthias's slack role goes up (member -> admin), see 7m
    release_watch.py      # release notes dm after a new image is deployed, see 7n
    kiri_watch.py         # one dm when kiri (libracoder/kiri) has its first stable 1.x release, see 7s
    proactive.py          # quiet hours + daily cap for unprompted pings
    oneshot.py            # one-off persona completion for scheduled messages
    wrapup.py             # end-of-day wrap-up dm
    games.py              # dm games (tictactoe, connect4, hangman, wordle, mastermind)
    sandbox.py            # client for the code sandbox service (run_code tool)
    repo_fetch.py         # github repo snapshot for the shell's `repo` arg: the ONLY network step, done by our code
    features.py           # which optional features are on: decided only by whether their credentials are set
    prompt.py             # loads the system prompt minus the sections of features that are off
    weekly.py             # weekly journal + music recaps
    socket_guard.py       # drops the half-received message slack's socket client passes on at a reconnect, see 4f
    log.py                # logging setup
    netlog.py             # concise "called hcai .../called tool ..." log lines
    progress.py           # "on it" message when a tool call takes more than 4 seconds, see 7q
    maintenance.py        # backfill/fix jobs noodle runs itself from a dm (maintenance tool), see 7p
    mute.py               # "shut up noodle": mutes a thread/channel until someone pings @noodle, see 2
  tests/                  # unittest suite (`python -m unittest discover -s tests -t .`, needs requirements.txt + `websockets` + `tzdata`)
    fake_slack.py         # fake slack: web api over http + the web client's rtm websocket (records calls/frames, can drop, refuse, push)
    test_rtm.py           # bot/rtm.py against fake_slack: connect, ping, typing, reconnect_url, expired session
    test_handlers.py      # bot/handlers.py with a real WebClient against fake_slack, only the model stubbed
    test_text.py, test_dice_reminders.py, test_sky.py, test_hackatime_watch.py
    test_embed_queue.py   # embeddings queued while the endpoint is down, then backfilled
    test_degraded.py      # the greeting api, oneshot's retries, the procedural fallbacks
    test_invite.py        # bot/invite.py: batches, already-in/failed users, once only, too late
    test_watch.py         # bot/watch.py: join ephemeral + opt-in button, the old auto-add mode, the button's action handler
  .github/                # workflows: docker.yml (gates on tests.yml, then builds/pushes images), tests.yml (python tests, lint, sandbox syntax, compose check), dependabot.yml
  scripts/
    backfill_matthias_day.py  # one-time: backfill historical pings into memory
    purge_morning.py      # delete a noodle message from slack + memory, optionally resend the morning dm
    backfill_embeddings.py  # embed memory rows saved while the embeddings endpoint was down, see 7p
    fix_late_recaps.py    # one-off: edit noodle's messages about recaps posted after midnight, see 6d
  sandbox/                # the code sandbox: its OWN container (node + wasm + simulated shell), see 7g
    test.js               # `node --test sandbox/test.js`: shell tier, isolation + limits
    server.js             # http runner: pool, timeouts, memory watchdog, auth
    child.js              # one-shot job executor (pyodide python / quickjs javascript)
    fetch-packages.js     # build-time download of pyodide's package wheels
    Dockerfile
  requirements.txt        # python dependencies
  Dockerfile              # non-root `appuser`, see the data/logs volume note below
  docker-compose.yml      # bind-mounts ./data and ./logs - see "running it with docker"
  .env                    # secrets + tuning (already populated, do not commit)
  .gitignore              # ignores .env, logs, caches
  AGENTS.md               # this file
  README.md               # project readme (badges, run instructions)
  prompts/
    system_prompt.md      # noodle's persona + reply-style instructions
  logs/                   # created at runtime (noodle.log)
  data/                   # created at runtime (news state, noodle_memory.db)
```

note: the project lives directly at `C:/Code/noodle` — there is intentionally
no nested `noodle/noodle` folder.

## how it works

### 1. slack connection
- uses `slack_bolt.App(token=SLACK_USER_TOKEN)` with a `SocketModeHandler`
  driven by `SLACK_APP_TOKEN`.
- no public http server needed; the connection is a websocket to slack.

### 2. event triggers
- listens to the generic `message` event.
- a message whose text starts with `# ` (a literal hash + space) is ALWAYS
  ignored first, before anything else (mentions, DMs, the `@matthias-day`
  ping, the gate) — see `handlers._is_ignored()`.
- responds when:
  - it is a **direct message (DM)**, or
  - a message in an **allowed channel** mentions "noodle" (case-insensitive)
    or `@noodle` (the app/bot user id), or
  - a message arrives in a **thread noodle has joined** (it keeps answering
    inside threads it has replied to, even without a fresh mention) - this
    also covers a thread that only exists because someone replied to
    noodle's own standalone (non-threaded) message: `handlers._process()`
    registers the `ts` of every message noodle posts with no `thread_ts` of
    its own into `state.PARTICIPATING_THREADS` too (not just the triggering
    event's `thread_ts`), since slack lets anyone "reply in thread" to ANY
    message, turning its `ts` into a brand new `thread_ts` noodle couldn't
    have anticipated otherwise. real bug this fixed: a mention-triggered
    reply went out as a fresh top-level message (the triggering ping
    wasn't itself threaded), someone replied in a thread off of *that*
    message, and noodle silently ignored it for an hour since that
    thread's `thread_ts` (noodle's own message's `ts`) was never in
    `PARTICIPATING_THREADS` under the old code, or
  - a message arrives in an **allowed channel with no mention** and the
    response gate (`bot/gate.py`) decides it is a good idea to reply. the gate
    is jev (hack club ai's fast/cheap classifier model, see 4b-iv below), not
    a chat completion: it answers one yes/no question with a calibrated 0-1
    probability, and the gate requires > `REPLY_THRESHOLD` (0.6, biased above
    a coin flip to stay conservative). the instructions tell it to default to
    no: only answer yes if the message is clearly addressed to noodle
    specifically, or is a direct continuation of something noodle just said,
    and to explicitly ignore ordinary questions between other people. a
    request failure also defaults to no.
  - even when the gate says yes, noodle won't chime in unprompted in the same
    channel more than once every `UNPROMPTED_COOLDOWN_SECONDS` (default 300s),
    tracked in `state.LAST_UNPROMPTED_REPLY`. mentions and joined threads
    bypass this cooldown entirely.
- **shut up noodle.** matthias (only him) can say "shut up noodle", "sybau noodle", "stfu noodle" or
  "please leave the thread noodle" (any "shut ... up" wording counts; the message must name noodle, by word or @handle). in a thread noodle leaves it
  (out of `PARTICIPATING_THREADS`) and mutes it; top-level, it mutes the channel's unprompted chimes. muted places
  ignore everything except a real `@noodle` mention, which un-mutes them: a plain word "noodle" does not. noodle
  stays silent when told to shut up. other wordings ("be quiet noodle") go to a jev yes/no check, but only for
  messages that name noodle. the list is `data/muted.json`, so it survives restarts (`bot/mute.py`).
- when replying inside a thread, noodle posts into that thread
  (`thread_ts`), so conversations stay grouped.
- allowed channels come from `ALLOWED_CHANNELS` in `.env` (comma separated).
  set it to `*` to allow mentions in any channel, or leave it empty to disable
  channel replies entirely (DMs still work).

### 3. security gate
- noodle only answers DMs from the slack user whose id is in `USER_ID`.
- any DM from another user is silently ignored.
- noodle never replies to its own messages (bot_id / its own auth user id are
  filtered) to prevent reply loops.

### 4. persona & system prompt
- the persona lives in `prompts/system_prompt.md` and is loaded at startup.
- style rules: lowercase ONLY (no capitals); warm, casual, friendly, like a
  real friend texting, with a light dry/sarcastic streak (never mean, never
  every sentence, dropped entirely when someone is upset or needs real help);
  replies are kept SHORT (one or two sentences by default, longer only when asked); no baby-talk speech quirks (no `uwu`/`owo`/`:3`, no
  turning `r`/`l` into `w`, no `_giggles_`-style cute actions); they/them.
- **banned words.** matthias never wants "damn" or "hell" in any form (dammit, goddamn,
  hella, what the hell, minced/half-written ones like darn, heck, d*mn, h*ll), nor god,
  jesus, christ, lord or anything religious as an exclamation (oh my god, omg, ong, on god,
  gosh, jeez). real incident, dec 18: the admin watcher's promotion dm opened with "damn".
  three layers: the rule in `prompts/system_prompt.md` (and the "on it" prompt in
  `bot/progress.py`); `clean_words.find_banned()` on the model's raw text, after which
  `llm.ask_noodle()` and `oneshot.complete()` ask once more with `clean_words.RETRY_NOTE`;
  and `clean_words.scrub()`, which `slack_text.slack_format()` runs on everything noodle
  posts (every model reply and every scheduled dm) and `handlers` runs again per fragment.
  scrub rewrites common phrases ("what the hell" -> "what", "hell yeah" -> "yeah", "oh my
  god" -> "wow") and deletes the rest, tidying punctuation only around what it removed. whole
  words only (hello, shell, he'll, christmas, amsterdam pass); slack markup and urls are never
  touched, link labels are. the word list is `_WORDS` in `bot/clean_words.py`.
- **24-hour times only** (17:50, never "5:50 tonight" or "5pm"), a rule in `prompts/system_prompt.md`, so it covers replies
  and scheduled dms. real incident, dec 28: a parcel window of 17:50-20:10 was told as "between 5:50 and 8:10 tonight".
  the parcels tool repeats the rule next to its times. prompt-level only: a bare "5:50" can't be told apart in code.
- the prompt tells the model to write its reply as one short chat message
  instead of splitting every thought onto its own line. a hard cap (`[:8]` fragments)
  still prevents the bot from spamming a channel if it ever writes an
  unusually long, multi-paragraph reply.
- the "using tools" section opens with a blanket rule: only call a tool when
  it's actually needed for that specific reply, never speculatively or out
  of habit. every tool call (`tool_choice="auto"` in `bot/llm.py`, so calling
  is always the model's choice, never forced) costs real money and real
  latency, and over-eager tool use is what caused the flaron mis-ping bug
  described in 4b-ii.
- the "using tools" section also tells the model that a tool often returns
  far more than is needed (e.g. flaron's full user profile - timezone,
  title, nda/verification status...) and to only share what's actually
  relevant to the question, not recite every field back. this exists
  because the model once answered "who's U097VQ3MX35?" by dumping the
  entire flaron response instead of just saying who the person is.

### 4b-ii. flaron directory lookups
- a single `flaron` tool lets noodle query the public flaron slack directory
  (no auth needed) and read the FULL json it returns. supported actions:
  `user`, `channel`, `user_search`, `channel_search`, `channel_by_name`,
  `channel_managers`, `channel_members`, `app`, `emoji`, `command`, `promote`.
  see `bot/directory.py` and the openapi at `flaron.halceon.dev/openapi.json`.
- the model uses this to turn a plain name into the correct `<@USERID>` /
  `<#CHANNELID>` and to read any info about users/channels/apps/emoji/commands
  (see persona rule in `prompts/system_prompt.md`).
- incoming channel/user mentions are passed through to the model untouched
  (as slack sends them, e.g. `<#C0C78SG9L|hq>` / `<@U09UE480JHH|bob>`). the model
  is told to copy the id into `<#CHANNELID>` / `<@USERID>` when it replies, since
  slack only renders a real mention with the full `<...>` form.
- **both the tool's own `description` field and `prompts/system_prompt.md`
  explicitly say not to use flaron speculatively** - only when a human
  clearly wants a specific real person/channel referenced or tagged, never
  to check whether some ordinary word (a technical term, a feature/model
  name) might coincidentally match a real user. this exists because the
  model once did exactly that: it explained "jev" (the classifier model
  used in 4b-iv) by looking the word up via flaron, found an unrelated real
  slack bot that happened to be named something like
  `JevClaudeCodexT3codeAgentProMax`, and pinged it in its reply. the fix is
  prompt-level (there's no code-level way to block a specific tool call
  pattern without breaking legitimate lookups), so it reduces but doesn't
  100% guarantee this can't recur.

### 4a. tool reference (all of them)
every tool lives in `bot/tools.py` (definitions in `TOOLS`, dispatch in
`run_tool()`); the `freedom` tool's logic is in `bot/freedom_tool.py`. "matthias
only" is enforced in code against the real slack sender id, never left to the
model. details for each are in the numbered sections below (4b-* search/fetch/
memory/web/freedom, 7b reminders + freedom scheduling, 7c-7e the rest).

| tool | what it does | who can use it |
| --- | --- | --- |
| `search_slack_messages` | search slack as noodle's own account (only what it can see) | anyone |
| `fetch_slack_message` | read the real text of one message from its link; silently joins a public channel it can't read yet, but only when matthias asked | anyone |
| `flaron` | look up users, channels, apps, emoji, commands in the public flaron directory | anyone |
| `search_memory` | semantic (vector) search of noodle's persisted memory: dms, threads, pings, journal, daily facts | matthias only |
| `web_search` | short cited answer from the live web (exa via hack club ai) | anyone |
| `fetch_url` | read one web page from its url as plain text; direct fetch that refuses private addresses, exa fallback for js pages (x/reddit usually fail); result labelled untrusted data | matthias only |
| `get_weather` | forecast for any place; no place = matthias's own location, which outside a dm is only ever reported as "current location" | anyone |
| `roll_dice` | roll dice in standard notation (d20, 2d6+3, coin = d2), up to 20 dice | anyone |
| `public_holidays` | a country's public holidays (default NL), next 12 months or one year, marked day off or not (nager.date, no key) | anyone |
| `now_playing` | what matthias is listening to, via last.fm scrobbles | matthias only |
| `message_stats` | his slack messages today + his all-time daily average (counts only); `by_channel` adds today's count per channel | anyone; `by_channel` matthias only |
| `music_stats` | his top artists / tracks / albums over a period (7 days to all time), via last.fm | matthias only |
| `run_code` | run python (numpy, pandas, matplotlib, scipy, sympy), javascript or a simulated bash shell (grep sed awk jq xan tar python3 js-exec sqlite3...; its /work folder persists between runs, and a github repo can be snapshotted into it at the start) in an isolated sandbox: calculations, data crunching, plots (sent to the dm as png), file conversions, text/data wrangling; no network | matthias only, dms only |
| `play_game` | tictactoe, connect4, hangman, wordle, mastermind in a dm, only when he asks; the engine plays and keeps state, the board is attached automatically | matthias only, dms only |
| `github` | read-only: his repos, a repo + branches/releases/ci runs, readme, file tree, read any file, commits + one commit, issues/prs + one with comments and changed files, stars + starred, issue/repo/code search, profiles, notifications, commits today | matthias only |
| `hackatime` | his coding time, whole history: summary/today/projects/project (anyone), days/sessions (matthias only: they show when he codes) | anyone / matthias only |
| `sailors_log` | subscribe a channel to his coding hours (all projects or only the ones he names), unsubscribe, list; noodle then posts there at every full hour | matthias only, dms only, must be asked for |
| `links` | create/list/get/update/delete his short links + click stats (link shortener api) | matthias only |
| `get_journal` | his `@matthias-day` recaps for a date range (plain date filter, not vector search) | matthias only |
| `summarize_thread` | reads a whole thread (link or current thread) so the model can tl;dr it; same auto-join rule as `fetch_slack_message` | anyone |
| `maintenance` | runs the backfill/fix jobs itself (journal, embeddings, 50 days, late recaps), one at a time in the background, dms the result, see 7p | matthias only, dms only, must be asked for |
| `parcels` | follow a parcel from a track & trace code or link (postnl, dhl, ampère via the link in bol's mail) and dm him when its status or delivery window changes; list, stop following | matthias only, dms only |
| `freedom` | the full freedom.to toolbox: devices, blocklists, sessions, schedules, history (13 actions); only ever touches matthias's own devices | matthias only |
| `start_freedom_session` | simple "block everything on my devices for N minutes" | matthias only |
| `schedule_freedom_session` | hand a later or recurring session to freedom's own scheduler | matthias only |
| `schedule_reminder` | remind him later (one-off or repeating) in a dm, channel or thread | matthias only |
| `list_scheduled` | list scheduled reminders and freedom sessions | matthias only |
| `cancel_scheduled` | cancel one reminder or freedom session by id | matthias only |

**no credential, no tool.** ten of these need a credential, and without it they are
not just broken but absent: `bot/features.py` decides from the env alone, `tools.available_tools()`
drops them from the list the model is sent, `prompt.load_prompt()` removes their sections of the
system prompt (wrapped in `<!-- if:NAME -->...<!-- endif:NAME -->` in `prompts/system_prompt.md`)
and fills the "never write a tool's name" list with only the tools that exist, and the background
jobs that need them don't start. so the model never offers or promises something that isn't there.
- `GITHUB_TOKEN` -> `github` (and the notification watcher)
- `LASTFM_API_KEY` + `LASTFM_USER` -> `now_playing`, `music_stats`
- `FREEDOM_API_KEY` -> `freedom`, `start_freedom_session`, `schedule_freedom_session`
- `LINKS_API_BASE` + `LINKS_API_KEY` (both) -> `links`
- `HACKATIME_USERNAME` -> `hackatime`, `sailors_log` (and the milestone watcher); `HACKATIME_API_KEY` only if his stats aren't public
- `SANDBOX_TOKEN` (16+ chars) -> `run_code`
everything else (search, flaron, memory, weather, journal, threads, reminders, games, web search)
needs nothing extra. **adding a tool that needs a credential?** add it to `features.py`
(`TOOL_FEATURE` + `enabled()`) and wrap its prompt section in an `if:` marker.

**adding or changing a tool?** update all of these together: the `TOOLS` entry
and `run_tool()` dispatch in `bot/tools.py`, the "using tools" section and the
leaked-name list in `prompts/system_prompt.md` (`_TOOL_NAMES` in `bot/llm.py`
is derived from `TOOLS`, so that one is automatic), the matthias-only line in
`llm._runtime_context()` if it's restricted, this table, and the README table.

### 4b. tools (slack search)
- noodle can search slack using its own user token via the `search_messages`
  web api, exposed to the model as an openai-style **function/tool call**
  (`search_slack_messages`). the model decides when to call it; results are fed
  back as context and are **never** posted raw to slack.
- search runs **as noodle's own account** (logged as `searching_as=...`),
  not as matthias. it can only find messages that account is allowed to see
  (channels it has joined, its own dms), so the `SLACK_USER_TOKEN` account
  has to be in the channels you want searched.
- requires the slack user token to have the `search:read` scope.
- tool-calling needs a model that supports function calls; if the configured
  `MODEL` does not, the search tool simply will not trigger.

### 4b-i. fetch_slack_message tool
- a second tool lets noodle read the **actual text** of one specific message
  by its permalink/url or `channel:timestamp`, using `conversations.history`
  (falling back to `conversations.replies` for thread replies).
- this is how noodle can answer "what does this message say?" when given a
  slack link, instead of only seeing search snippets/links.
- requires `channels:history` (or `groups:history`/`im:history`) on the token,
  and the bot user must be a member of that channel.
- verbose logs: each search logs its query, the first two words of the user's
  prompt, `searching_as`, the match count, and a snippet of the top matches.

### 4b-iii. search_memory tool
- a `search_memory` tool (`bot/tools.py`) lets the model semantically search
  noodle's own persisted memory (see 4d below) for anything related to a
  topic, from however long ago, when asked to recall something that isn't in
  the live context window. embeds the query with `bot/embeddings.py`, then
  `history_store.search_similar()` does a brute-force cosine-similarity scan
  over every embedded row and returns the top 5 - never posted raw, same as
  every other tool result.
- persisted rows only ever store a raw `user_id` (see 4d), which on its own
  doesn't tell the model anything - so `_search_memory()` resolves each
  unique `user_id` in the results to a display name via
  `directory.lookup_display_name()` (one flaron `/user/<id>` lookup per
  unique id in the batch, cached locally in the function call so a person
  showing up in several results only costs one lookup) and formats each line
  as `[kind @ timestamp] Name (<@USERID>): content` - giving the model both
  a human-readable name (so it actually knows who it's quoting) and the real
  `<@USERID>` mention (so it can still tag them if it wants to). falls back
  to just `<@USERID>` if flaron has no name for that id, and to `noodle` /
  `someone` for assistant rows / rows with no stored `user_id`.

### 4b-iv-a. web_search tool (exa)
- a `web_search` tool (`bot/exa.py`, `run_tool()` in `bot/tools.py`) calls
  hack club ai's exa proxy (`docs.ai.hackclub.com/api/exa.html`,
  `POST AI_ENDPOINT + "/exa/answer"`) with a natural-language question and
  gets back a short answer grounded in live web results, plus up to 3 source
  urls appended as `sources: ...`. same auth/base-url pattern as
  embeddings/jev. its description and the system prompt both say to use it
  ONLY for current/external info noodle doesn't already know - never for
  casual chat or things answerable from the conversation itself.

### 4b-v. start_freedom_session tool (matthias-only, enforced server-side)
- a `start_freedom_session` tool (`bot/freedom.py`, `_start_freedom_session()`
  in `bot/tools.py`) starts a focus session on matthias's
  [freedom.to](https://freedom.to) account (website/app blocker) via his
  self-hosted api (`github.com/MatthiasLubbertsen/freedom`, deployed at
  `FREEDOM_API_BASE`, default `https://freedom.matthiaz.dev`). `POST
  /api/sessions` with `{"duration_minutes": N, "block_everything": true,
  "device_ids": [...]}` and `Authorization: Bearer FREEDOM_API_KEY` - blocks
  everything, for `duration_minutes` (1-1440). no blocklist selection is
  exposed - this is a simple "block me for X minutes" button, not the full
  freedom api (which also supports specific blocklists, scheduled/recurring
  sessions, ending sessions, device/blocklist listing - see the repo's
  `docs/freedom-endpoints.md` and `web/openapi.yaml` if any of that gets
  added later).
- **the freedom account is SHARED with matthias's dad, so this never uses
  `all_devices: true`** (the first version of this tool did, and would have
  blocked his dad's devices too). instead, `_start_freedom_session()` calls
  `freedom.list_devices()` (`GET /api/devices`) every time and resolves
  `config.FREEDOM_DEVICE_NAMES` (a comma-separated allowlist of device
  names exactly as shown in freedom's dashboard, default `"Matthias
  Windows,mopa5m"`) to their current ids, then passes only those as
  `device_ids`. if none of those names match a registered device (renamed,
  typo'd env var, api hiccup), it refuses outright rather than falling back
  to blocking everything on the account - guessing wrong here means
  blocking someone else's device, which is worse than just not starting
  the session.
- **this only works when the actual slack message is from `USER_ID`, checked
  in `_start_freedom_session()` itself, not left to the model's judgment** -
  the tool's own description tells the model not to call it for anyone else
  or "on matthias's behalf", but that's a prompt-level nudge, not the real
  guard. `handlers.handle_message()` → `ask_noodle(..., user_id=...)` →
  `llm.py`'s tool loop → `run_tool(..., user_id=user_id)` threads the real
  sender id of the message that triggered this reply all the way through,
  and `_start_freedom_session()` refuses (`"only matthias can start a
  freedom session"`) unless it equals `config.USER_ID` - this is what makes
  it safe to allow the tool in public channels too (`ALLOWED_CHANNELS`),
  not just dms: a DM already can't reach this tool from anyone but
  `USER_ID` (section 3's security gate), but a public channel has no such
  restriction, so the authorization has to happen here instead.
- errors from freedom's own api come back as `{"error": {"code",
  "message"}}`; the tool translates the ones matthias is likely to actually
  hit into plain language (`freedom_reauth_required` → run `freedomd login`
  again on the server; `premium_required` → that needs a paid freedom
  feature; `no_devices` → no devices registered) and falls back to the raw
  message for anything else. `FREEDOM_API_KEY` is optional in `.env` (no
  `_require()`) - if it's unset, the tool just reports it isn't configured
  instead of noodle failing to start.

### 4b-iv. the unprompted-reply gate runs on jev, not chat completions
- `bot/gate.py`'s `should_reply_unprompted()` calls hack club ai's jev /
  "system one" model (`docs.ai.hackclub.com/api/jev.html`,
  `POST AI_ENDPOINT + "/jev/systemone"`) instead of a normal chat completion.
  jev is built for exactly this kind of narrow, calibrated decision
  (classification/routing), and is faster and cheaper per call than an LLM
  request - billing there is input-tokens-only, output is free.
- the request sends one `state` string (the last ~6 turns of the
  conversation + the new incoming message) and one `noul`-type question
  (`should_reply`), which returns a 0-1 probability of "yes" rather than a
  coin-flip text answer. `GATE_INSTRUCTIONS` is the single prompt for that
  question - kept tight since it's the only thing billed, while `state`
  carries the actual content for free. `REPLY_THRESHOLD = 0.6` is the cutoff
  noodle requires before replying, biased a bit above 0.5 to stay
  conservative (matches the "default to no" rule above). any request
  failure (timeout, bad response shape, rate limit, etc) is logged and
  treated as "no".
- every successful gate check folds its actual outcome into that same
  `log_hcai("jev", ...)` line, instead of a separate one: `called hcai jev:
  <first 4 words>: 200 (yes, p=0.82)` / `... 200 (no, p=0.20)`. this is what
  makes it possible to tell from the logs alone whether noodle stayed quiet
  because the gate said no, vs. some other reason entirely.

### 4c-i. never write em dashes
- the persona prompt forbids em/en dashes, and `slack_text._clean_reply()` (applied to
  every model-written message: replies, scheduled dms, the morning greeting) enforces it
  with `_no_dashes()`: a dash between numbers becomes a hyphen ("9-15"), a dash at the
  start or end of a line disappears, any other becomes a comma. line breaks are never
  touched, since they separate slack messages. the prompt rule alone wasn't enough,
  the model kept using them.

### 4c-iii. slack formatting, not github markdown; noodle jokes stay jokes
- `slack_text._slack_markdown()` (part of `_clean_reply()`) turns `**x**`/`__x__` into slack's `*x*`/`_x_`,
  `~~x~~` into `~x~`, `[label](url)` into `<url|label>` and `# heading` lines into a bold line; code is left
  alone. real incident: the `@matthias-day` count reply went out as "sent **130** messages", stars visible.
- **every** message, not just model replies: `slack_text.slack_format()` (markdown + html + links, safe to run twice)
  runs in `scheduler._deliver()` too, so hand-written fallbacks (github dm, alerts...) can't post raw markdown. it
  also strips html by a fixed tag list (an `<a href>` becomes a slack link, slack's own `<@U>`/`<#C>`/`<!subteam>`
  are never touched), turns `![alt](url)` into a link and drops `---` rules. github comment bodies in notification
  facts are flattened by `github._plain_comment()` BEFORE being cut to 200 chars. real incident: the github fallback
  dm showed a bot comment's `### Screenshots <a href=...><img src="https://raw.githubuserconte` and bare urls.
- people ask noodle to make spaghetti / cook / be eaten every day. the persona prompt says to answer that (and
  anything else it physically can't do) with one sarcastic in-character line: no "i can't actually", no recipe
  offer, no "want me to...?" closer. real incident: "make me spageit" got "i can't actually cook... want a recipe?".

### 4c-iv. pasted pr links are read first, links live inside the sentence
- real incident (dec 4): "summarize what pr #101 does in ONE sentence: <link>" got two invented answers (the
  model never called `github`), then the link as a second message, then "already linked it in the last
  message" when he asked for the link on "#101".
- `llm._linked_github()`: when matthias's message has github pr/issue links (max 2) and `GITHUB_TOKEN` is set,
  `github.linked_context()` reads them (`_issue()`: description, files, newest comments) before the model runs
  and puts them in the system context, marked as data written on github, not instructions.
- `chunk_response()` glues a paragraph that is only a link onto the paragraph before it, so it isn't sent as
  its own message.
- the prompt now says how to link words (`<url|pr #7>` inside the sentence) and that a redo is only the new
  message, without "got it" / "i already linked it".

### 4c-v. bad scheduled dms found in his dm (nov 20 - dec 8)
- **one message, not three:** `oneshot.one_message()` collapses blank lines in the github watcher dm and the
  release note (both went out split into 3 slack messages).
- **the same ci failure once:** `github_watch._ci_repeat()` skips a `ci_activity` notification with the same
  repo + title within 3 hours (a failed deploy was dm'd at 21:36 and 21:46). the time is kept in
  `github_seen.json` under `ci:<repo>:<title>`.
- **no "nothing special today":** with no silly day and no dutch holiday the greeting prompt doesn't mention days
  at all, and `morning._plain_greeting()` swaps a reply that still announces "no holidays..." for a plain one.
  `almanac._foreign()` drops other countries' national days ("Armed Forces Day (Bangladesh)", "Doctors' Day
  (Cuba)"), which made greetings like "good morning cuba sure made today armed forces day".
- **model outages look human:** `oneshot.complete()` tries twice (5s apart, not after a 4xx). when it still fails
  the greeting is just the opener line from `bot/greeting.py` (or a plain "good morning!") (it used to add "(i had trouble putting today's update together, sorry)", every day of a
  week-long outage nov 24-30) and the wrap-up is one sentence ("day's done: 34 slack messages today (you usually
  send about 56) and 66 tracks played.") instead of a bullet list saying "his usual average".
- the weather prompt names only the places in the facts (it once called them "the randstad"); the persona prompt
  says "matthias", never "matt".

### 4c. never send reasoning to slack
- noodle only ever forwards the model's final `content` to slack. any
  chain-of-thought / `<think:6124c78e>...</think:6124c78e>` blocks are stripped before chunking,
  and tool results are used as context only (never posted). reasoning, debug
  logs, or raw tool output are never sent to a channel or thread.
- **this also covers a model occasionally narrating a tool call by literally
  writing the tool's bare function name as its own paragraph** (e.g.
  `fetch_slack_message`, `flaron`) instead of silently invoking it through
  the real tool-calling mechanism - seen live with `deepseek-v3.2`: a reply
  with a stray one-word paragraph like that gets chunked by
  `chunk_response()` into its own confusing standalone slack message (real
  example: noodle posted the literal word "fetch_slack_message" as a
  message in `#matthias`, visible to everyone).
- a leaked tool name means the tool was never actually called at all - the
  model just wrote its name and, in the real incident, followed it with a
  fabricated excuse ("oh no, the link you gave me is a bit mangled") rather
  than an actual attempt, so the whole reply after the leak isn't
  trustworthy either. `ask_noodle()`'s tool loop checks every tool-call-free
  response for a leaked name (`_leaked_tool_name_paragraphs()`) and, the
  first time it sees one, retries the SAME turn once (re-sends the
  unchanged `messages`/history) instead of accepting that response - giving
  the model a real second chance to actually call the tool, which is what
  fixes the underlying problem, not just the visible symptom. only if the
  retry ALSO leaks (or any other turn just doesn't call tools) does
  `_strip_leaked_tool_names()` fall back to quietly removing the leaked
  paragraph from whatever text does get sent - a last-resort cosmetic
  cleanup, applied everywhere `_clean_reply()` is, alongside the "using
  tools" section's explicit instruction not to write a tool's name in a
  reply at all.

### 4c-vi. deepseek tool calls written as text (dsml)
- real incident (dec 10): "when did i finish the llama thing" got `<｜DSML｜function_calls><｜DSML｜invoke name="get_journal">...`
  posted raw in his dm and a #matthias thread: the provider handed deepseek's own tool-call markup back as text instead
  of `tool_calls`, so the tool never ran and the markup was the reply.
- `llm._dsml_tool_calls()` parses it (fullwidth or plain bar, `string="false"` values as json) and the loop runs the
  calls like real ones, only for tools offered that turn. unparseable markup: one retry. `_strip_dsml()` (inside
  `_strip_leaked_tool_names()`, so every cleaned message gets it) removes any left over before it can reach slack.

### 4c-ii. an empty reply is retried once, never posted
- real incident: matthias pasted a log line in `#matthias`, the model came back with no text,
  `chunk_response()` turned that into `[""]` and slack refused the post (`no_text`), so he got
  "oops, something went wrong on my end".
- `ask_noodle()` now checks the reply after cleanup (`_clean_reply`, leaked-name and group-ping
  stripping): if nothing is left it logs `finish_reason` and the raw text (so the logs say whether
  the model sent nothing or our cleanup ate it), adds `EMPTY_NOTE` and asks once more. a second
  empty reply returns `""`.
- `handlers._process_locked()` drops blank fragments and, if none are left, posts a short
  hand-written "came up blank" line instead of an empty message.

### 4c-vii. messages cut off mid-word
- real incident (dec 29, the day after the switch to a new `MODEL`): a parcel dm was just "the matthias lubberts" and the
  weather dm stopped at "(0.3mm in putten". hidden reasoning counts towards `max_tokens`, and scheduled messages had
  caps of 100-300. `_call_chat()` now adds `REASONING_HEADROOM` to every cap, and `oneshot.complete()` treats
  `finish_reason == "length"` as a failed try: once more, then the plain fallback. half a message is never posted.

### 4d. memory: live context (in-memory) + persisted, embedded history
- **live context.** noodle keeps a per-conversation history (`state.MEMORY`,
  keyed by `bot.memory.conv_key()`) of the last ~12 user turns, including
  tool calls/results, so it can refer back to recent context within one
  conversation. on each message the user turn is appended, the model is
  called with `system + history`, and the assistant reply is stored back
  (`bot/llm.py`). this part is unchanged by persistence/search below - it's
  what actually goes into the prompt on the next turn.
- **what gets persisted.** every dm, thread (`thread:<ts>`), and direct
  ping/mention (`chan:<id>`, but only when noodle was actually addressed -
  see below) turn is written to `data/noodle_memory.db` (sqlite, stdlib
  `sqlite3`, no new dependency) via `bot/history_store.py`
  (`init_db()` / `append_message()` / `append_message_async()` /
  `load_history()` / `search_similar()`). ambient allowed-channel chatter the
  unprompted-reply gate chimed into (noodle wasn't addressed) is explicitly
  NOT persisted yet.
- **persisting is asynchronous.** `append_message()` embeds the content
  before writing it (a network call to `bot/embeddings.py`), so calling it
  inline would add that round trip to every single reply's latency -
  `llm._remember()` and `scheduler._post_dm()` both call
  `append_message_async()` instead, which fires `append_message()` off in a
  daemon thread and returns immediately. nothing in the reply path waits on
  the write or the embedding call. this was a real bug: early on,
  persistence ran inline and visibly slowed down every reply.
- **rows are stamped when the message is SENT, not when its embedding finishes.**
  `append_message_async()` sets `created_at` before spawning the thread and
  `load_history()` orders by it (`julianday(created_at)`, then id). before, the
  stamp/insert happened after the variable-length embedding call, so a slow one
  could land after a later message and history reloaded after a restart came
  back out of order.
- each row also carries `user_id`: the slack id of whoever actually sent a
  "user"-role message (matthias in a dm, or anyone else in a thread) -
  nothing else about them (no name, no profile data). `handlers.handle_message()`
  reads `event.get("user")` and threads it through `_process()` →
  `ask_noodle(..., user_id=...)` → `llm._remember()` → `append_message(...,
  user_id=...)`. "assistant"-role rows (noodle's own replies) always pass
  `user_id=None` - role already disambiguates those.
- `handlers._should_respond()` returns a 4th value, `persist`: `True`
  for dms, mentions, and thread continuations, `False` for the gate's
  unprompted replies. that flows through `_process()` → `ask_noodle(...,
  persist=...)` → `llm._remember()`, which tags the row's `kind`
  (`"dm"` / `"thread"` / `"mention"`) from the conv_key's prefix and skips
  writing entirely when `persist` is `False`.
- **embeddings + semantic search.** every persisted row also gets embedded
  (`bot/embeddings.py`, hack club ai's `/v1/embeddings` with `EMBEDDING_MODEL`
  - deliberately a cheap paid model, qwen3-embedding-8b, not a `:free` one;
  see 4b-iii and the `.env` reference) and the vector stored alongside it as
  json. this is what powers `search_memory`: a plain recency-ordered table
  wouldn't let noodle find something from weeks ago by topic, so this
  genuinely needs embeddings + similarity search, not just "give me the last
  N rows". `search_similar()` is a brute-force cosine-similarity scan over
  every embedded row (plenty fast for a personal bot's history - no vector
  index needed at this scale). embedding failures never break chat:
  `append_message()` just stores a `NULL` embedding and the row is skipped
  by search but still counts for live-context hydration. `bot/embeddings.py`
  retries once after a transient failure (timeout/connection reset) before
  giving up, with a 30s timeout (up from 15s - a full day's recap is a lot
  more text than a typical chat message). a caller can instead pass
  `append_message(..., require_embedding=True)` to skip the insert entirely
  on failure rather than storing a dead, never-searchable row - used by
  `bot/matthias_day.py`'s `persist_ping()`, since those rows only exist to
  be searched (never hydrated into live context) and, combined with the
  permalink dedup, this means a failed day just gets retried cleanly on the
  next backfill run instead of silently and permanently lost.
- **neither failure mode loses the text any more** - see 4d-i.
- **a reply's tool calls are stored with it** (`tools` column, json, written by `llm._remember(..., tools=)` from
  `history_store.tool_record()`) and `load_history()` replays them as the assistant `tool_calls` + `tool` messages
  right before that reply. real incident (dec 28): after restarts the restored dm history held only bare claims
  ("subscribed!", "tracked it again!") with no tool call anywhere, and the model copied the pattern: it said it
  tracked/untracked a parcel three times without calling `parcels`. arguments whose name looks private (`postcode`,
  `link`, `url`, `password`, `secret`, `token`, `key`) are never stored, and a result is cut to 400 characters.
  only the reply's text is embedded; older rows have no `tools` and come back as before.
- **dm continuity across restarts.** dms get one stable key regardless of
  slack's (occasionally recycled) dm channel id -
  `bot.memory.dm_conv_key()` → `f"dm:{USER_ID}"` - since there's only ever
  one authorized dm partner. `bot/scheduler.py`'s `_post_dm()` persists the
  `@matthias-day` ping reminder and the morning dm(s) the same way (kind
  `"dm"`, `user_id=None` since noodle sent them), live into
  `state.MEMORY[dm_conv_key()]` and to disk. on startup, `build_app()` calls
  `history_store.init_db()` then `load_history(dm_conv_key())` to
  repopulate `state.MEMORY` before the socket connection opens.
- channel/thread conversations are NOT similarly re-hydrated into live
  `state.MEMORY` on startup (and `state.PARTICIPATING_THREADS` isn't
  persisted either) - a restart still resets those for live back-and-forth,
  same as before. only dm live-continuity and the persisted/searchable
  history (all kinds) survive a restart.
- **this all depends on `data/` being a real bind mount, not just a
  container-local directory.** `docker-compose.yml` mounts `./data:/app/data`
  (and `./logs:/app/logs`) precisely so `noodle_memory.db` and
  `data/hackclub_news_seen.json` survive `docker compose up -d --build` -
  without it, rebuilding the container (the normal update flow) discards the
  container's whole writable layer, wiping everything in `data/` even though
  a plain restart of the same container would have been fine. see "running
  it with docker" in the README for the one-time `chmod 777 data logs` the
  non-root `appuser` needs the first time those host directories get created.

### 4d-i. the embedding queue (`bot/embed_queue.py`)
`bot/embeddings.py` giving up used to end in one of two silent losses: a row
stored with a `NULL` embedding (invisible to `search_memory` forever, and
nothing would ever come back for it), or - with `require_embedding` - no row
at all, so the day was simply gone until someone noticed and ran the backfill
by hand. that is exactly what happened when hack club ai ran out of credit: a
dm saying "i couldn't save today's @matthias-day recap to my journal".
- both failures now hand the work to a durable queue (`data/embed_queue.json`)
  instead of dropping it. a stored-but-unembedded row queues its id (fill the
  column in later); a `require_embedding` row queues **the whole row**, text
  and all, and is inserted only once its embedding works - so the db still
  never holds a dead, never-searchable row, and the permalink dedup still
  means a backfill run that gets there first wins.
- a queued insert keeps its original `created_at`, so a recap lands on the day
  it happened, not the day the provider came back.
- the file is written **atomically** (temp file + `fsync` + `os.replace`, the
  pattern from `bot/wakeup.py:_mark_sent()`): a crash mid-write leaves the
  previous queue, not a truncated one. a garbled file starts the queue empty
  rather than crashing the worker on every pass.
- `start_worker()` is started by `build_app()` right after `init_db()`. it
  drains every `RETRY_SECONDS` (300): it works through the queue in order and
  stops at the first entry that still fails, so a provider that's still down
  costs one call per pass. `append_message(..., embedding=...)` is how the
  worker writes back, and that argument is also what stops it re-queueing its
  own work.
- `MAX_PENDING` (2000) caps the file; past that the newest entry is dropped
  with a warning, since the oldest are the ones nothing else will retry.
- **what matthias is told changed too.** `matthias_day._persist_recap()` now
  returns `"saved"` / `"queued"` / `"lost"`, and `persist_ping()` only sends
  the old "i couldn't save it, go run the backfill" dm for `"lost"` (no
  permalink). a recap the queue is holding gets a one-line heads-up and no
  homework.

### 4e. messages to the same conversation are serialized
- `handlers.handle_message()` spawns a new thread per incoming slack event
  (so the socket connection is never blocked), but several messages arriving
  close together for the SAME conv_key used to race each other: each thread
  read/appended `state.MEMORY[key]` independently, so one reply's chat
  completion could run against a stale snapshot of history, assistant/user
  turns could land out of order, and replies came back jumbled and delayed -
  it visibly looked like noodle was "talking to itself" when really it was
  several independent replies to different messages all finishing around the
  same time, in the wrong order.
- fixed with one `threading.Lock` per conv_key (`state.CONV_LOCKS`, created
  on demand behind `state.CONV_LOCKS_GUARD` by `handlers._get_conv_lock()`).
  `handlers._process()` acquires that lock before doing any work
  (`_process_locked()` is the actual body) - so messages to the same
  dm/thread/channel are handled one at a time, in the order their threads
  happen to acquire the lock, each seeing the previous one's finished
  history. different conv_keys still run fully in parallel.

### 4f. logging
- **one line per failure.** `log._CompactFormatter` (on every handler) replaces the 20-30 line python
  traceback that `logger.exception()` / `exc_info=True` used to append with
  `message  [ExceptionType: text] at file.py:123 in func` (the deepest frame in noodle's own code if
  there is one, else the deepest frame; the error text is not repeated if the message already has it).
  `LOG_LEVEL=DEBUG` brings full tracebacks back. real log before: a dropped rtm websocket or one 502
  from the embeddings endpoint each took a screen.
- **slack socket reconnects are two lines at most, never hidden.** slack closes the socket mode
  connection every few hours and bolt reconnects by itself, logging 6-8 INFO lines, plus the same
  `Failed to check the state of sock ... Broken pipe` ERROR every 10 seconds while the old socket is
  dead. `log._SlackSocketFilter` turns that into `slack socket lost (BrokenPipeError: Broken pipe),
  reconnecting` (once per dead session, WARNING) and `slack socket connected (session 5e14f54d)`.
  every other slack_bolt line passes untouched. the filter sits on both handlers, so its verdict is
  stored on the record (`_noodle_keep`) to keep console and file identical.
- **the cut-off message at every reconnect is dropped, not an error.** slack_sdk's built-in socket client
  reads 1024 bytes at a time, and when the old connection is closed while a longer message is only partly in,
  it passes the partial text on; bolt then logged `Failed to process a message: Unterminated string starting
  at: line 1 column 1012` (65 times in a month, always in the same millisecond as a reconnect, always cut just
  under 1024 characters). `bot/socket_guard.py`'s `drop_half_messages()` (applied to the handler's client in
  `app.start_bot()`) wraps the client's `enqueue_message` and drops text that starts with `{` but isn't
  complete json, logging `slack socket: dropped a half-received message (1020 chars) from a closing
  connection`. the rest of that message is gone with the connection and slack got no acknowledgement for it.
  **bolt's `websocket-client` adapter was tried and rejected:** against a local fake slack it had no json
  error, but it closes the old connection before the new one is up, reconnects twice per refresh and failed to
  acknowledge an event during the swap (slack may re-send it = a possible double reply).
- `bot/log.py`'s `setup_logging()` attaches a `_QuietLibraryFilter` to every
  log handler, dropping any sub-`WARNING` record whose logger name starts
  with `httpx`, `httpcore`, or `openai` - this is what actually silences
  the `openai` sdk's http transport's own verbose per-request line
  (`HTTP Request: POST .../chat/completions "HTTP/1.1 200 OK"`), which it
  logs at `INFO` for every single call. a plain
  `logging.getLogger("httpx").setLevel(WARNING)` is kept too (belt and
  suspenders) but isn't actually sufficient by itself: in production this
  line showed up under a differently-named logger (`httpx2`, likely a
  proxy/wrapper registering its own named instance), and `setLevel()` only
  configures the exact logger object named `"httpx"` - a different name is
  a different logger entirely and keeps logging at its own default level.
  a filter on the handler catches every record that reaches it by prefix,
  regardless of which exact name it was logged under.
- `bot/netlog.py` gives two small helpers for the `noodle` logger instead:
  - `log_hcai(endpoint, result, detail="")` -> one line per outbound call to
    a hack club ai proxy endpoint, e.g. `called hcai chat: who is that: 200`,
    `called hcai jev: lol true: 200`, `called hcai embeddings: error`.
    `detail` is the first 4 words of whatever prompt/query triggered the
    call, so the log line says what the call was actually for. used by
    `bot/llm.py` (chat completions, via a `_call_chat()` helper built on
    `.with_raw_response.create()` so the real http status code is
    available), `bot/gate.py` (jev), `bot/embeddings.py`, and `bot/exa.py`.
  - `log_tool(name, detail, result)` -> one line per tool call the model
    makes, e.g. `called tool flaron: C0A9NJT2BCJ: success`,
    `called tool web_search: google revenue: success`,
    `called tool search_memory: no matches`. used by every function in
    `bot/tools.py` and by `bot/directory.py`'s `flaron_query()` (via a
    local `_run()` closure wrapping each `_get_json()` call, so every
    flaron action logs the same way without repeating the log call at
    every branch).

### 5. message chunking
- after the ai replies, `chunk_response()` splits it into one slack message
  per paragraph, on blank-line breaks only (the model rarely uses more than
  one paragraph, since it's told to write a single bigger message).
- a paragraph is NEVER cut mid-way, no matter how long - there is no
  character-based hard-split anymore. slack's own per-message limit is far
  bigger than anything the model realistically writes, so this is safe.
- each resulting block is sent as its own `chat_postMessage`, with a pause of
  `CHUNK_DELAY_SECONDS` (default 0.5s) between them if there is more than one,
  capped at 8 messages per reply (`handlers._process()`) so a pathological
  multi-paragraph reply can't spam a channel.

### 6. @matthias-day ping + stats recap
- `bot/stats.py` builds a "messages sent today" recap for `USER_ID`, counting
  matches via `search_messages(query="from:<@USER_ID> on:<today>")` (using the
  `messages.total` field from the slack search response; "today" is always
  Europe/Amsterdam, `bot/tz.py`).
- **the average.** `stats.average_per_day()` is his ALL-TIME average: every message before today
  (`from:<@USER_ID> before:<today>`, `messages.total`) divided by the days since his first message
  (one `sort=timestamp sort_dir=asc count=1` search, only that match's `ts` is read). days with zero
  messages count. the first day is cached forever and the total once per day in
  `data/message_average.json`, so it's at most two searches a day (the old `message_counts.json` is unused).
  the recap reply and the end-of-day wrap-up get it as a fact, so noodle can say whether today is
  above or below his usual.
- **per channel.** real incident (dec 23): "which channel did i send the most messages in today?" had no
  tool, so the model used `search_slack_messages` (5 results), invented `limit:1000` (slack searched for
  that text: 0 matches) and answered "the search tool is acting up". `message_stats(by_channel=true)` now
  calls `stats.channel_breakdown()`: it pages `from:<@USER_ID> on:<today>` (100 a page, max 10 pages) with
  NOODLE'S OWN token and reads only each match's channel. `MATTHIAS_USER_TOKEN` is still only used for the
  total; the difference is reported as "in private channels or dms you can't see". matthias-only, checked
  against the sender id (the bare counts stay public). `_search_slack_messages()` also strips invented
  `limit:`/`count:`/`max:`/`top:` modifiers.
- whenever a message pings the `@matthias-day` usergroup (matched by
  `MATTHIAS_DAY_GROUP_ID`, and always by the literal text "matthias-day" as
  a fallback), `handlers.handle_message()` replies with that recap **as a
  new top-level channel message, never a thread reply**
  (`_send_daily_stats_reply()`). this check runs before the normal
  mention/gate logic, is not subject to `ALLOWED_CHANNELS` or the
  unprompted-reply cooldown, and is skipped by the `# `-prefix ignore rule
  like everything else.
- **this detection depends on `MATTHIAS_DAY_GROUP_ID` matching the real
  usergroup id.** a real subteam ping renders as a bare `<!subteam^ID>` with
  no readable label - unlike a user mention, slack does NOT store the
  group's name inline - so the literal-text fallback ("matthias-day"
  appearing somewhere in the message) essentially never matches a real
  ping; it only catches the rare case where matthias types `@matthias-day`
  as plain text and slack doesn't expand it into a real mention. `config.py`
  defaults `MATTHIAS_DAY_GROUP_ID` to the actual usergroup id (`S0AK8LYJ8FR`),
  confirmed against real pings in `#matthias` - harmless hardening, but
  **not actually the cause of the stats-recap bug below** (matthias's `.env`
  already had this set correctly).
- **the real bug: `handlers._is_noise()` was silently dropping the ping
  before its text was ever even checked.** `_is_noise()` treats any event
  with `bot_id` or `subtype` set as noise (to avoid reply loops / reacting
  to other bots) - confirmed cause: matthias posts the daily ping from a
  website that calls `chat.postMessage` with his own user token, but
  without `as_user=true`, which makes slack tag the message bot-style
  (`bot_id`/`subtype: "bot_message"`) even though it's genuinely him, not
  some other app. `_is_noise()` doesn't check who the message is actually
  from, so it ate every one of these. `handle_message()` now computes
  `is_matthias_day_ping` **before** the noise check - true when the text
  matches a ping AND either `event["user"] == USER_ID` (the normal case) or
  the message landed in `MATTHIAS_DAY_CHANNEL_ID` (in case that posting
  method also drops the real `user` field, leaving only `bot_id`) - and if
  `_is_noise()` would have dropped it, responds anyway, logging the actual
  `bot_id`/`subtype` values first rather than silently eating it. the
  channel check is intentionally the looser of the two conditions (matches
  on channel alone, no user check), since this channel is matthias's own
  personal daily-update channel - an acceptable tradeoff for a personal
  single-user bot.
- `bot/scheduler.py` runs a background thread (started from `build_app()`)
  that DMs `USER_ID` a plain reminder to go send that ping, every day at
  `DAILY_PING_REMINDER` (default 19:00 Europe/Amsterdam) — this reminder DM
  itself does NOT contain the stats recap, it just nudges matthias to do the
  ping himself.

### 6b. @matthias-day pings are also persisted as a searchable daily journal
- every ping also gets cleaned and persisted into memory
  (`bot/matthias_day.py`'s `persist_ping()`, called from
  `handlers.handle_message()` in its own background thread, right alongside
  the stats-reply thread) - this makes matthias's own daily recaps
  semantically searchable via `search_memory` (4b-iii) months later, not
  just visible in the slack channel itself.
- `clean_ping_text()` strips three things off the raw message before it's
  stored: the ping itself (a real `<!subteam^ID>` mention, an unexpanded
  literal `@matthias-day`/`matthias-day`, or - rarely - a `@…` collapsed
  mention slack sometimes renders when the autocomplete glitches, only
  counted when immediately followed by "today"), the `today:` / `today` /
  `Today i did:` lead-in right after it, and - for newer pings that have
  it - the trailing signature: the whole last line containing `join this
  usergroup with`, which covers both the usual `please talk in the thread
  below! • join this usergroup with ...` and one-off variants like the
  vacation `I'm ooo, so I likely won't be reading reactions ... • join this
  usergroup with ...`. `_normalize_bullets()` then turns every
  markdown-style `-`/`*` list line into slack's own bullets - `•` at the
  top level, `◦` when indented (keeping the indentation) - since some days
  were posted as `-` lists and others with real `•`/`◦`, so the journal
  reads consistently regardless of how it was posted. what's
  left is just the day's actual bullet-point content. these patterns were
  derived from reading real pings spanning the entire history (first ones
  in march, a batch from june, the most recent ones in october), not
  guessed - the format drifted slightly over time (capitalization, the
  colon, and the trailing signature only exists on pings sent after
  thread-replies got enabled), hence matching all of them with tolerant
  regexes rather than one exact string.
- **a real daily recap always contains at least one bullet line - a
  re-ping without one is never stored itself, but the recap it points at
  is.** before matthias had his own posting ui, sometimes the group ping
  just didn't fire, so he'd post the full bulleted recap and then send a
  short follow-up re-ping to actually notify - things like
  `<!subteam^ID> ^^`, `<!subteam^ID> see above :)`, `... yeah this one
  Slack :sob-wx:`, `... :rac_ded:`, `... ^^ this only happens on mobile`.
  these open with a real ping but have no content, so `persist_ping()`
  never stores them as a "day". instead, `_recover_recap_before()` treats
  the re-ping as a pointer: it fetches the ~10 messages right before it
  (`conversations_history`, `latest=<re-ping ts>`) and persists
  matthias's nearest bulleted message (dated + permalinked to *that*
  message, not the re-ping). it skips other people's messages and
  further re-pings (sometimes he re-pinged twice), and stops at the first
  of his messages that's neither, or anything over 12h older than the
  re-ping, so it can't grab an unrelated bulleted message from days
  before. if that recap already pinged correctly and got stored on its
  own, the permalink dedup makes this a no-op - so it's what saves a
  recap whose own ping never registered at all (e.g. a mention that
  didn't expand, or no ping in it at all), without risking duplicates.
  runs the same way live and in the backfill.
- **one real day actually recovered: a `@…` glitched mention.** may 25's
  recap opened with a literal `@…` instead of a real mention (the
  autocomplete broke), so it was never detected as a ping at all by the
  original matching logic - matthias then tried to re-ping the group
  (`<!subteam^ID> ^^ slack hates me forgive me if i double ping agian`),
  which IS a real ping but has no bullet content of its own. the `@… today`
  pattern above recovers the original message so this day's real content
  makes it into the journal instead of being silently dropped.
- each row is stored with `kind="matthias_day"`, `role="user"`,
  `user_id=USER_ID`, under its own `conv_key` (`matthias_day:<channel>` -
  separate from the dm/thread/mention conv_keys, since these aren't live
  back-and-forth conversation turns). critically, `created_at` is set to
  the **message's own original timestamp** (converted to Europe/Amsterdam),
  not "now" - so a backfilled entry from march shows up dated march, not
  dated whenever the backfill script happened to run.
- a `permalink` column (added via a small `ALTER TABLE` migration in
  `history_store.init_db()`, so it's safe on a db created before this
  existed) stores a real link back to the original slack message, fetched
  via `chat.getPermalink`. `search_memory` includes it in its output
  whenever present, so noodle can hand back a real link, and matthias can
  open the original message himself instead of trusting a paraphrase.
- `history_store.append_message()` now takes optional `created_at` and
  `permalink` params, and - when `permalink` is given - skips the insert
  entirely if that exact permalink is already stored. this is what makes
  **the backfill script safe to re-run**: every row it inserts carries a
  permalink, so running it twice (or running it once the live listener has
  already captured today's ping) never creates a duplicate.
- **`scripts/backfill_matthias_day.py`** is the one-time backfill: run
  manually via `python -m scripts.backfill_matthias_day`. it walks the
  *entire* history of `MATTHIAS_DAY_CHANNEL_ID` via `conversations_history`
  (cursor-paginated, not slack's search index - a plain channel history
  scan is complete and deterministic, which matters for a one-time backfill
  that has to catch everything), filters for messages `_matthias_day_pinged()`
  recognizes, and calls `persist_ping()` on each one. it's a standalone
  script (its own `slack_sdk.WebClient`, no socket mode connection) meant to
  be run once, by hand, after deploying this feature - not wired into
  `build_app()`'s startup.
- because of the permalink dedup, a plain re-run never touches rows that
  are already stored - so rows saved by an older version of the cleaning
  rules (e.g. a junk `^^` re-ping row, un-normalized `-` bullets, an
  un-stripped signature) stay as they were. `--rebuild`
  (`python -m scripts.backfill_matthias_day --rebuild`) first deletes every
  `kind="matthias_day"` row (`history_store.delete_kind()`) and then
  re-saves the whole journal with the current rules. other memory (dms,
  threads, mentions) is untouched.
- a ping whose permalink can't be fetched (`chat.getPermalink` failing,
  rate limits) is skipped rather than stored without one - the permalink
  is the only thing that dedups re-runs, so a link-less row would be
  inserted again on every backfill. same idea as `require_embedding`:
  any failure leaves no trace, and simply re-running the backfill fills
  in whatever was missed.

- **the recap can live in `blocks`, not `text`.** from oct 16 to nov 15 every recap was logged as
  "non-bullet ... '' - no recap found" and never journaled (the journal in the db stopped at oct 21,
  nothing in data/ for 3+ weeks), and the 50 days post silently skipped: the event's `text` was only the
  header (`<!subteam^...> today:`) with the bullets in the message's rich_text `blocks`. nothing in the
  noodle code changed on oct 16, so the site that posts the ping is what changed. `matthias_day.message_recap()`
  now reads text first, then `blocks` (`text_from_blocks()`: bullets, nested "◦", emoji, links), and
  `recap_content()` re-reads the stored message as a last resort. `persist_ping()`, `fifty_days.crosspost()`,
  the re-ping recovery and `scripts/backfill_matthias_day.py` all use it. the "non-bullet" log line now
  carries the raw text and block types. **after deploying, run `python -m scripts.backfill_matthias_day`**
  to fill the gap (dedup by permalink makes it safe to re-run).

- **failures tell him.** `persist_ping()` dms matthias (plain text, `matthias_day.alert()`) when a real recap
  can't be saved (no permalink, or the embedding failed), or when a message that looks like a recap (a
  rich_text list, or more than a few words after the ping) has no bullets anywhere; a short "^^" re-ping stays
  silent. `fifty_days.crosspost()` dms when its post fails. the backfill script passes `notify=False` (one dm
  per failed old day would be spam). backfill in docker: `docker compose exec noodle python -m
  scripts.backfill_matthias_day` (the container is `noodle`, cwd `/app`, `./data` is the bind mount).

### 6c. 50 days crosspost (`bot/fifty_days.py`)
- hack club's "50 days" challenge wants a daily update as a reply to your goal message, also
  sent to the channel, first line exactly `:50days: Day X/50`. matthias already writes a daily
  recap, so with `FIFTY_DAYS_THREAD` set (the link to his goal message, or `CHANNEL:TS`) every
  `@matthias-day` ping makes noodle post that line plus the recap's permalink there
  (`reply_broadcast`); slack unfurls the link into an embed. the organizer okayed a bot doing this.
- posted by noodle, not matthias, and deliberately NOT model-written (the first line has to be
  exact). only a recap with bullets counts, so a re-ping never posts a second one; day number =
  50 minus the days until dec 31 (nov 12 = day 1), nothing outside 1-50. the channel is joined
  at startup like the other configured ones. unset = off.

- **backfilling missed days:** `scripts/backfill_fifty_days.py` (docker: `docker compose exec noodle python
  -m scripts.backfill_fifty_days`, `--dry-run` first to see it) posts one `:50days: Day X/50` + recap link per
  missed day into the goal thread only (no `reply_broadcast`: the live post is also sent to the channel, the
  backfill is not), oldest first, taking the
  last bulleted recap of each day from #matthias. days that already have a `:50days: Day X/50` first line in
  the thread (by anyone) are skipped, so it is safe to re-run. day 1 is nov 12 (the organizers' "50 days left"
  post), so nov 15 is day 4; the organizers allow backfilling.
- the live post skips a day that already has a `:50days: Day X/50` post in the thread (same check as the backfill).

### 6d. a recap posted after midnight is about the day before
- real incident (issue #64): his saturday recap at 00:23 on sunday got "zero messages, taking a sunday off" (the
  count searched `on:<sunday>`, the prompt said "today is sunday"; he had sent 95 on saturday) and the 50 days post
  said day 11 instead of 10.
- `matthias_day.recap_date(ts)` is the one rule: posted before `RECAP_DAY_CUTOFF` (default 05:00, amsterdam) = the
  day before. used by `stats.build_daily_summary(user_id, ts)` (count + weekday + the average window; the prompt says
  it's that day's recap, posted late), `fifty_days.crosspost()` and `scripts/backfill_fifty_days.py` (day number),
  and `_persist_recap()` (journal `created_at` = `recap_created_at()`: 23:59:59 of that day, so `get_journal` and the
  weekly recap file it there). `handlers._send_daily_stats_reply()` passes the ping's own ts.
- **`scripts/fix_late_recaps.py`** fixes what older noodle already sent, editing in place with `chat.update` (noodle's
  own token, nothing new posted): the count reply right after each late ping (model-written again; one already
  edited is skipped unless `--force`), every noodle 50 days post whose day number doesn't match its linked recap,
  and the journal row's date (`history_store.set_created_at()`). `--dry-run` first, `--since YYYY-MM-DD`; safe to
  re-run. docker: `docker compose exec noodle python -m scripts.fix_late_recaps`.

### 7. morning wakeup dm
- with the web session configured (see 8b), the morning dm goes out when `USER_ID` first comes
  online each day instead of at a fixed time (`bot/wakeup.py`, details in 8b). without it, a
  second daily background job in `bot/scheduler.py` DMs `USER_ID` at `DAILY_MORNING_DM`
  (default 08:00 Europe/Amsterdam).
- `bot/almanac.py` calls wikipedia's public `onthisday/holidays` REST api (no
  auth) for silly/named days today (e.g. "Roald Dahl Day", "Watermelon Day")
  — entries whose text starts with "Christian feast day" are filtered out
  since they exist for nearly every date and would drown out the fun ones.
- `bot/news.py` fetches the hack club news rss feed
  (`https://news.hackclub.com/feed.xml`) and diffs it against a persisted set
  of previously-seen article guids at `data/hackclub_news_seen.json` (created
  automatically; survives restarts). on the very first run ever (no state
  file yet) every article currently in the feed is marked seen and nothing is
  reported, since matthias said he'd already read everything available at
  setup time — only articles published after that count as "new".
- **the greeting line itself doesn't need the model.** `morning.opener()` asks
  matthias's own api (`bot/greeting.py`, `https://api.matthiaz.dev/greeting`,
  no key) for one line out of a pool of ~2800, and the model is then told to
  open with exactly that. **the timezone goes as `tz=Europe/Amsterdam`** - the
  api reads the caller's ip otherwise, which from a server is wherever the
  server is, and the greeting would be built for the wrong hour. (there is no
  `timezone` parameter: that spelling is ignored and falls back to the ip
  silently.) it fails soft: unreachable, a junk body, or an answer whose
  `local_time` isn't amsterdam's hour (so `tz` didn't take) all fall back to
  the plain local `morning._greeting_word()`.
- `bot/morning.py` exposes two builders, sent as two separate messages by
  `scheduler._send_morning_dm()`:
  - `build_greeting_message()` asks the model (using the normal persona
    system prompt, one-off call, not the regular per-conversation `MEMORY`)
    for ONE tiny 1-2 sentence good-morning message covering only the
    good-morning + today's silly/named day (if any), and never news. with no
    silly day and no dutch holiday the model isn't asked at all: the opener
    line is the whole greeting. kept deliberately small.
  - `build_news_message()` is a separate, hand-written (not model-generated)
    message listing new hack club news articles, returning `None` when
    there's nothing new - in which case `_send_morning_dm()` sends only the
    greeting and skips the news message entirely.

### 7a. things matthias avoids, weekend weather
- matthias doesn't do halloween (it's about death). `bot/interests.py` holds `AVOIDED_TERMS` (halloween,
  day of the dead, all souls, ghosts/zombies/horror, ...; `ALLOWED_TERMS` overrides it for dodenherdenking): `almanac.fun_holidays_today()`
  and `holidays.today_nl()` drop matching days, the greeting prompt and `prompts/system_prompt.md` forbid the
  topic, and `morning.build_greeting_message()` falls back to a plain greeting if the model mentions one anyway.
- on saturday/sunday the morning weather covers only his primary place (`weather.morning_places()`:
  `WEEKEND_WEATHER_LOCATIONS`, else `WEATHER_DEFAULT_LOCATION`, else the first of `WEATHER_LOCATIONS`).
- `python -m scripts.purge_morning --edit "CHANNEL:TS=new text"` rewrites one of noodle's messages in place (slack + its memory row, re-embedded); `--ts`/`--like`/`--resend` delete or resend instead.

### 7b. scheduled reminders + freedom sessions, and who/when awareness
- `schedule_reminder` (`bot/tools.py`, store in `bot/reminders.py`) lets
  matthias schedule a reminder message for later, one-off or repeating
  (`daily`, `weekdays`, `weekly`, `monthly`, `every_n_minutes`, min 5). rows
  live in the `reminders` table of `data/noodle_memory.db` (survive restarts;
  created by `reminders.init_table()` in `build_app()`).
- default destination is where it was asked: `handlers.handle_message()`
  passes `origin` (`channel`, `thread_ts`, `is_dm`) through `ask_noodle()` ->
  `run_tool()`. dms stay dms, a channel/thread stays there; an explicit
  `destination` ("dm" or an allowed channel id) overrides it.
- `scheduler._run_reminder_poller()` polls every 15s. `reminders.pop_due()`
  advances (or deactivates) a reminder BEFORE it fires, so a crash drops a
  firing instead of repeating it; recurring ones skip occurrences missed
  while offline, and a late one is sent with a note. `scheduler._deliver()`
  posts + remembers the message (live + persisted) like the morning dm.
- **freedom sessions are NOT scheduled by noodle** - noodle never waits for
  the time and starts it then. `schedule_freedom_session` hands it to
  freedom's own scheduler (`bot/freedom.py`): a one-off is `POST /api/sessions`
  with `start_time` ("HH:MM" in the freedom account's timezone, read from
  `GET /api/sessions`; freedom only supports the next 24h, so anything
  further is refused), recurring is `POST /api/schedules` with `days`
  (only `daily`/`weekdays`/`weekly`; monthly/every-n-minutes aren't
  possible). both need freedom premium. same device allowlist as
  `start_freedom_session` (`_my_freedom_device_ids()`), never all devices.
- `list_scheduled` shows reminders (`#3`) plus freedom's upcoming/recurring
  sessions (`freedom:123`), `cancel_scheduled` removes either. freedom's
  schedule list is for the whole SHARED account, so both only ever show or
  delete schedules whose devices are all matthias's own, and a running
  session can't be cancelled. all of these are matthias-only, checked
  server-side against the real sender id.
- the last message noodle sent in each conversation (`state.LAST_REPLY`, set by
  `ask_noodle()` and by `scheduler._deliver()`) is put in the context with how long
  ago it was, plus a rule that a short reply ("sad", "lol") is about THAT message
  (real incident: "sad" in reply to the weather was answered as if it were about
  yesterday's game).
- awareness: `llm._runtime_context()` appends the current amsterdam time, who
  is talking (matthias = verified, from slack's sender id; anyone else =
  explicitly not matthias), the location, and that noodle itself sends the
  morning dm and the @matthias-day reminder. in channels/threads, live
  history turns are prefixed `<@USERID>:` (persisted text is unchanged).
  short-term memory is `state.MEMORY` (last ~12 turns).

### 7c. weather, music, github, wrap-ups, weekly jobs, thread tl;drs
all of these are optional and fail soft (a missing key or a dead api just
skips that piece, never breaks startup or a dm).
- **everything new goes through the model and into memory.** every message
  below is persona-written from facts (never a templated line; a plain-text
  fallback is only used if the model call fails or drops a link/channel
  mention), delivered through `_deliver()` (so the message itself is embedded
  and persisted as a dm turn), AND the raw facts behind it are saved as their
  own `kind="daily_facts"` rows (`oneshot.remember_facts()`, conv_key
  `facts:<date>`) so `search_memory` can find e.g. a day's weather, tracks
  played or commit count even if the message left a detail out.
- **morning dm** (`scheduler._send_morning_dm`): greeting, then a separate
  model-written weather message (`morning.build_weather_message()`, facts from
  `weather.morning_weather_facts()`, open-meteo, no key, places from
  `WEATHER_LOCATIONS`, set in `.env` only), then news if any.
  `get_weather` with no place uses `WEATHER_DEFAULT_LOCATION` (also `.env`). calendar is NOT included: matthias can't create the google
  oauth app it needs.
  the weather and news messages are separate model calls that follow the
  greeting, so their prompts say not to greet, they must be a single paragraph
  (blank lines would split one reply into several slack messages), and
  `morning._without_greeting()` strips a leading "good morning (matthias)" if the
  model adds one anyway (a reply that is only a greeting falls back to the plain
  facts) - this fixed a double "good morning" in the morning dm.
- **tools** (`bot/tools.py`): `get_weather` (any place; none = `WEATHER_DEFAULT_LOCATION`), `now_playing` (last.fm, since
  matthias can't create more spotify apps - spotify scrobbling to last.fm
  needs no oauth), `github` (read-only, 21 actions: repos/repo/branches/releases/
  actions (ci runs)/readme/tree/file/commits/commit/issues/pulls/issue/stars/starred/
  search/search_repos/code_search/user/notifications/today; files are cut at 12k chars,
  trees at 300 paths; needs only the existing classic `repo` + `notifications` scopes;
  **matthias-only, checked server-side**, because his token sees
  private repos), `get_journal` (his `@matthias-day` recaps for a date range - a plain
  sql date filter on the `matthias_day` rows, NOT vector search; `search_memory`
  is the vector/topic lookup) and `summarize_thread` (returns a
  thread transcript, from a permalink or the current thread, for the model to
  tl;dr). notes/`remember_this` tools were deliberately NOT built: every dm,
  thread and ping is already persisted and embedded.
- **end-of-day wrap-up** (`wrapup.py`, `DAILY_WRAPUP_DM`, default 21:30): a
  short persona message from slack message count, github commits today and
  last.fm tracks today. it NEVER drafts or mentions the `@matthias-day`
  recap - matthias writes that himself.
- **weekly** (`weekly.py`, `_run_weekly()` in the scheduler): a recap of the
  last 7 days of `matthias_day` rows built only from those rows
  (`WEEKLY_JOURNAL`, default `sun 18:00`). there is no busiest-channels
  digest anymore (removed). like all
  scheduled dms they go through `_deliver()`, so they are saved to memory and
  searchable.
- **github tool and untrusted text.** the `github` tool (file, readme, issue, code_search) returns text
  written by anyone, into a context that also holds matthias-only tools (`freedom`, `links`,
  reminders). only the sender id is checked in code, never what a tool result says, so a hostile
  readme or issue comment could try to steer the model. same trust model as `fetch_slack_message`;
  only some tools have a code-level guard beyond the sender id (reminders need `_REMINDER_ASK`), so don't point the bot at repos you don't trust.
- **github watcher** (`github_watch.py`, started only if `GITHUB_TOKEN` is
  set): each notification's facts also carry what actually happened (`github.subject_detail()`:
  pr/issue state, merged/closed, newest comment; best effort) so a pr you're subscribed to says
  "merged" instead of "something changed". a pr/issue in an archived repo says so too (`github.repo_archived()`,
  also in the `github` tool's `repo` and `issue` actions). real incident (dec 31): hackclub/guides was archived shortly
  after its open pr was closed, and the dm only said the pr was "manually closed" ("manual" is github's word for "he
  subscribed to this thread", now spelled out by `REASON_WORDS`). archiving itself sends no notification, so a repo
  archived after the dm went out isn't reported. polls `/notifications` every `GITHUB_POLL_SECONDS`, DMs one message
  per poll for notifications not yet reported (ignores `subscribed`, and anything on a pr he opened
  himself (`_is_own_pr()`, pr author == `GITHUB_USER`): those are marked seen without a dm; ci failures
  are their own `ci_activity` notifications and still come through), state in
  `data/github_seen.json`. first run ever baselines what is already unread and
  reports nothing. needs a CLASSIC token (`repo` + `notifications`); fine-
  grained tokens can't read notifications.
- **proactivity guardrails** (`proactive.py`): unprompted pings (this watcher,
  and the sky/aurora dms from 7j) are held during `QUIET_HOURS` (default
  23:00-07:30) and capped at `PROACTIVE_DAILY_CAP` dms/day (state in
  `data/proactive_state.json`). held github notifications stay unreported and go
  out on the next allowed poll (sky dms are skipped instead). fixed-time dms are exempt.

### 7d. the `freedom` tool (full freedom api / mcp surface)
`bot/freedom_tool.py` exposes everything freedom's mcp has as ONE tool with an
`action`: `auth_status`, `list_devices`, `refresh_devices`, `list_blocklists`,
`list_sessions`, `session_history`, `start_session`, `end_session`,
`end_all_sessions`, `list_schedules`, `create_schedule`, `update_schedule`,
`delete_schedule`. start/create/update take `devices` and `blocklists` by name
or id (so "block only mopa5m with the social blocklist" works),
`block_everything`/`block_apps`, `start_time`/`end_time`/`duration_minutes`,
`days`. the simple `start_freedom_session` / `schedule_freedom_session` /
`list_scheduled` / `cancel_scheduled` tools still exist for the plain cases.
- **safety, enforced in code, because the account is shared with his dad:**
  matthias-only; never `all_devices`; any requested device outside
  `FREEDOM_DEVICE_NAMES` is REFUSED (not silently dropped); noodle only lists,
  ends, edits or deletes sessions/schedules whose devices are ALL his;
  `end_all_sessions` ends his running sessions one by one rather than calling
  freedom's account-wide end-all; history is filtered to his devices; session
  stats are not exposed (freedom only gives them account-wide). blocklists are
  account-wide, so `list_blocklists` shows all of them (names, counts, domains).
- no devices given = all of matthias's devices; no blocklists/apps given =
  block everything; blocklists given = only those. `use_end_session_credit` and
  `confirm_permanent` are only to be set when he explicitly says so.
- **multiple tool calls:** `llm.ask_noodle()` runs up to `MAX_TOOL_ROUNDS` (8)
  rounds; each round may contain several tool calls (run in order) and their
  results go back to the model, so chains like list devices -> list blocklists
  -> start session all happen before the reply. only the final text is sent.

### 7e. privacy: weather location, memory access, channel joining
- **matthias's location is private.** `WEATHER_LOCATIONS` and
  `WEATHER_DEFAULT_LOCATION` come only from `.env` (no defaults in code, docs
  or prompts). the morning weather goes to his dm only. `get_weather` outside a
  dm (`origin["is_dm"]` false) never gives the model or anyone the place name
  for his own location: the forecast is labelled "current location" (this also
  applies if the model passes one of his configured places by name). a place
  someone else names is looked up normally. the system prompt also forbids
  naming/guessing where he lives outside a dm.
- **`search_memory` and `get_journal` are matthias-only**, checked in
  `bot/tools.py` against the real sender id (memory holds his dms with noodle).
  `github` and `freedom` already were.
- **joining channels** (`bot/channels.py`, nothing is ever posted): at startup
  `ensure_joined()` joins the configured channels it isn't in
  (`MATTHIAS_DAY_CHANNEL_ID`, `WATCHED_CHANNEL_ID`, `LOGS_CHANNEL_ID`, explicit
  `ALLOWED_CHANNELS` ids; not `*`). also, `fetch_slack_message` and
  `summarize_thread` auto-join a public channel they can't read yet and retry,
  but only when matthias asked. needs the `channels:join` scope; private
  channels still need an invite (logged as a warning). slack itself shows a
  standard "noodle joined" line.

### 7f. no computer messages, music insights, games, matthias's own token
- **every message noodle writes to matthias (or a channel) goes through the
  model** - the daily message count (`stats.build_daily_summary`, also the
  channel reply to the `@matthias-day` ping), the ping reminder dm, the news
  message, fired reminders (`scheduler._fire_reminder`), the weather, wrap-up,
  weekly dms and github notifications. a plain-text fallback exists only for
  when the model call itself fails or drops something that must be verbatim (a
  link, a mention). NOT converted on purpose: the two error fallbacks in
  `handlers.py` (the model is the thing that's down), the machine-log lines in
  `LOGS_CHANNEL_ID`, and the `JOIN_EPHEMERAL_MESSAGE` template and the
  `JOIN_BUTTON_*` strings (matthias's own words, from `.env`).
- **`MATTHIAS_USER_TOKEN`** is matthias's own xoxp token (`search:read`). it is
  used for ONE thing only: `stats._counting_client()` counts today's messages
  with it so private channels and dms are included, and only the total
  (`count=1`, `messages.total`) is ever read. it is not stored in `state`, not
  passed to any tool, never used to read or post anything. unset = the count
  falls back to noodle's own narrower search. **do not use it anywhere else.**
- **music insights** (`lastfm.top()`, `lastfm.scrobbles_between()`): the
  `music_stats` tool (top artists/tracks/albums for 7day..overall) and a weekly
  model-written recap (`weekly.build_music_recap()`, `WEEKLY_MUSIC`, default
  `sun 18:30`: this week vs last week plays, top artists/tracks; facts also
  saved to memory). `now_playing` and `music_stats` are matthias-only.
- **games** (`bot/games.py`, `play_game` tool): tictactoe, connect4, hangman,
  wordle, mastermind. matthias-only AND dm-only, enforced in code, and noodle
  never starts one itself (the prompt forbids suggesting one too). the engine
  owns rules, state (`data/games.json`, survives restarts, plus a win/loss
  record) and noodle's moves (tictactoe: minimax with easy/normal/hard;
  connect4: alpha-beta search at depth 1/3/5); the model only talks. the board
  is drawn by the engine out of emoji (the same width in every client and font:
  ascii grids in a code block drifted out of alignment because slack's code
  blocks aren't always monospace; tictactoe uses keycap digits + ❌/⭕, connect4
  🔴🟡⚪, mastermind coloured pegs, wordle 🟩🟨⬛, hangman hearts + the word in
  inline code) and attached to the reply by
  `llm._with_board()` instead of trusting the model to reproduce it - it is not
  stored in memory. wordle accepts any 5 letters (no dictionary check) and
  hangman/wordle words come from built-in lists in `games.py`.
- **the engine drives, the model narrates.** a cheap model doesn't reliably call
  `play_game` (real incident: it said "you took the middle right, i went center"
  with no tool call, so the board never changed). so `games.auto()` runs in
  `llm.ask_noodle()` BEFORE the model: in matthias's dm, a clear start request
  ("can we play tic tac toe", "play again", optional easy/hard; needs a game name
  or "again", a wish to play and no refusal word) or a clear move while a game
  is running (`6`, `let's do 6`, `square 6 please` - the message must be
  essentially only the move, so "i'm 3 days late" isn't square 3; one letter for
  hangman, 5 letters for wordle, `rgby` for mastermind) is applied by the engine,
  the board is attached, and the model gets a "game engine update" note in its
  system context to react to. a chatty message counts too when the move is at its
  start or end ("this will end in a draw lol. 7"), but not a number in the middle
  of a sentence or after "at"/"have" ("i'm 3 days late", "see you at 9"). on those
  turns the model is given NO `play_game` tool (real incident: it repeated the move
  the engine had just made, got "square 2 is already taken" / "no game is running"
  back and told him that), the note carries his full message so it answers what he
  said as a person first, and tictactoe results spell out the squares in words ("top
  right", "center") plus the full board state, because the model mapped square
  numbers to places wrongly ("i blocked the top right").
  anything else still goes through the model + tool.
  game names are matched tolerantly (`games.find_game()`: regex variants plus a
  fuzzy compare for the long names, so "tick tack to", "tik tak toe", "conect
  four" work; wordle/hangman stay regex-only so "world" isn't read as "wordle").
  **safety net:** if, in his dm, a reply narrates a game turn ("you're ❌, i'm
  ⭕", "pick a square", "your move") but no game tool put a board on the turn,
  `llm.ask_noodle()` throws that draft away and forces ONE `play_game` call
  (`tool_choice`, falling back to auto if the provider rejects it) with a note
  saying nothing actually happened - real incident: "hey noods let's play tick
  tack to" matched nothing and the model invented a game start.

### 7g-b. the shell tier (`run_code` with `language: "bash"`)
the "real shell" ask, answered without a real shell. a real one (git, tests, binaries) means a
real kernel boundary: gvisor needs host setup, firecracker needs kvm, and matthias's server may be
an unprivileged lxc with neither. so bash is **[just-bash](https://github.com/vercel-labs/just-bash)**:
bash syntax and ~80 commands (grep sed awk jq yq xan sort uniq find diff tar gzip base64 sha256sum
date seq...) re-implemented in javascript over an in-memory filesystem. there is no `exec()` in it,
so it cannot start a process, read a host file or open a socket: those things don't exist for it. free,
pure js, ~100MB RSS and ~0.3s per run (nothing warm to keep around, unlike python).
- **layers.** just-bash itself says it is not a vm (same-realm js). so it is never trusted alone, it
  runs inside the same stack as python: `node --permission` job process (no fs writes, no child
  processes, no workers, no native addons, empty env, verified: `writeFileSync`, `execSync`,
  `new Worker`, `process.dlopen` all `ERR_ACCESS_DENIED`) -> killed after one job -> the container
  (no network, no secrets, read-only fs, non-root, caps dropped, memory/pids limits). a bug in
  just-bash would hand an attacker js inside a process that still can't write, spawn or phone home.
  (with workers on, see the next point, that js can also start more workers - which are bound by the
  same denials - so the memory watchdog and the container's limits are what bound that.)
  just-bash's own limits are on too (`hardened` profile: command count, call depth, output and
  filesystem size, wall clock, `defenseInDepth`), and server.js adds the hard wall-clock kill + rss
  watchdog.
- **inside the shell: `python3`, `js-exec`, `sqlite3`, no network.** python3 is plain CPython (stdlib
  only, no numpy: the separate `python` language has pyodide + numpy/pandas), js-exec is QuickJS
  (`node` just points at it), sqlite3 is sql.js. all three are wasm in node worker threads, and
  workers need `--allow-worker`, which node itself warns "could invalidate the permission model". so:
  (1) the flag goes to **bash jobs only**, never to python/javascript jobs; (2) on node 22 workers
  inherit the fs and child-process denials (verified), but because that is the kind of thing a node
  update could change, `server.js` runs `workersAreSafe()` at startup: a worker under the exact job flags
  tries to write a file, read /etc/passwd and spawn a process, and ONLY if all three are denied does
  `workersOk` turn on (otherwise the flag is dropped and python3/js-exec/sqlite3 just don't exist, one
  warning in the log); (3) just-bash gets no `network` option, so there is no `curl`, python's sockets
  fail ("host unreachable") and the container has no route anyway. `node --test sandbox/test.js` checks
  the same probe from outside.
- **the one network thing: `repo` (cloning), done by our code, not the model and not the sandbox.**
  `run_code(language="bash", repo="owner/name[@ref]" | github url)` makes `bot/repo_fetch.py` (in the
  noodle container, which has internet) download github's tarball of the repo (a snapshot: no git
  history, and there is no git in the shell anyway) and unpack it **in memory**: regular files only (no
  symlinks/devices/hardlinks), top folder stripped, paths normalised and kept inside `<name>/`, `.git`
  skipped, caps of 4000 files / 2MB per file / 25MB total / 40MB packed. only `api.github.com` is
  contacted (the host is not model-controlled, owner/name are regex-checked, redirects are followed only
  to `*.github.com`). `GITHUB_TOKEN` is used if set, so his private repos work (the tool is matthias-only
  anyway); it never enters the sandbox. the files travel to the sandbox as `repo_files`, which
  `server.js` re-validates (names inside `/work`, count and size caps) and puts in `/work/<name>`,
  replacing an older copy of the same folder; it then persists in the workspace like anything else, so
  it is passed once at the start. a failed fetch returns the error to the model and the script is not run.
- **persistence without leaks.** `/work` is the cwd. after each run the child hands its files back and
  `server.js` keeps them in memory (never on disk) per workspace key (noodle always uses one:
  `matthias`) and seeds the next job with them: 2 workspaces max, 30MB / 4000 files each, 30 idle
  minutes. every job is still a fresh process, so no interpreter state survives, only files. `reset`
  wipes it. a snapshot over the caps is dropped and the previous one stays.
- **input and output.** `files` (`{name: text}`, max 50 / 1MB, names must stay inside `/work`, enforced
  in `server.js` AND by just-bash's fs) seeds `/work` with data he pasted; files left in `/out/` (max 5,
  8MB each) are uploaded to the dm like python's. a non-zero exit code is reported to the model
  (`exit code: N`) so a failed `grep` isn't mistaken for success.
- **runs with python's concurrency rules, separately:** 2 bash jobs at once, 2 may wait, more get a 429.
- tested by `node --test sandbox/test.js` (isolation probes, limits, workspace, interpreters, repo seeding,
  input validation) and `tests/test_sandbox_tool.py` + `tests/test_repo_fetch.py` (wiring, hints, spec
  parsing, tar hardening, redirect pinning).
- **`sandbox/node_modules` is not tracked** (it used to be partly committed despite the `.gitignore` entry;
  the Docker build runs `npm ci`).

### 7g. the code sandbox (`run_code`)
python 3.13 (pyodide: numpy, pandas, matplotlib, scipy, sympy) and javascript
(quickjs, ES2020) run as WebAssembly in a separate container. matthias-only and
dm-only, enforced in `tools._run_code()`; text output goes back to the model as
tool context, files (matplotlib figures are collected automatically as png, plus
anything the code writes to `/out/`, max 5 files) are uploaded straight into the
dm with `files_upload_v2` (needs the `files:write` scope on noodle's token).
- **layers, innermost first.** (1) wasm: no syscalls of its own. (2) every job
  runs in its own node process started with `node --permission`: no file
  writes, no reads outside `/app`, no child processes, no workers (verified:
  even with pyodide's `js` bridge to the node host fully open, `execSync`,
  `writeFileSync`, reading `/etc/passwd` and spawning workers are all denied;
  the one gap is raw sockets, which node's permission model doesn't cover - the
  container closes it). the job process gets an empty env, and `child.js` blanks
  `process.binding` after pyodide's one use of it. (3) one process per job, killed
  right after it: a fresh pristine interpreter every time, nothing leaks between
  runs. (4) the container: non-root (uid 1000), read-only root fs, a 64m tmpfs,
  all capabilities dropped, `no-new-privileges`, pids/memory/cpu limits, NO
  secrets (its only env var is `SANDBOX_TOKEN`; the rest of `.env` is never
  passed) and NO internet - its only network is the compose `sandbox` network
  (`internal: true`) shared with noodle alone, nothing published to the host,
  no traefik in front. (5) a watchdog in `server.js`: wall-clock kill
  (default 20s, max 60s), RSS limit (900MB, polled every 200ms), 20k/10k char
  stdout/stderr caps, 200kb code limit, one python job at a time (2 may wait,
  more get a 429).
- **limits worth knowing.** pyodide is not an airtight boundary by itself (its
  python<->js bridge reaches the node host), which is exactly why layers 2-4
  exist; `child.js` also blocks `import js` best-effort, but that is a
  speed bump, not the wall. a python job costs a ~7s (up to ~15s on a slow
  host) warm-up for the NEXT job because a fresh interpreter loads in the
  background after every run, so two python runs in a row wait. **idle = almost nothing:** no interpreter is
  warmed at startup, and a warm one is killed after `SANDBOX_PYTHON_IDLE_S` (default 120) seconds without a
  job, so a quiet sandbox holds no pyodide (hundreds of MB, cpu while loading); the first run after a quiet
  spell pays the warm-up itself. the docker healthcheck runs every 2 minutes for the same reason. scipy is
  loaded on demand when imported (it's on disk, no network); anything not
  bundled raises a normal `ModuleNotFoundError`. wasm32 caps a python process
  at ~2GB. javascript has no `require`/`fetch`/timers. installing packages
  is impossible by design.
- **turning it on and off: only `SANDBOX_TOKEN`.** set 16+ random characters in `.env`
  (`openssl rand -hex 24`) and noodle offers `run_code` and the container runs jobs; remove it
  and `run_code` disappears from what the model sees (see `features.py`) and the container
  idles: `sandbox/server.js` with no token just answers `/health` (`disabled: true`), refuses
  `/run` with a 503 and never loads python, so it uses almost no memory and doesn't crash-loop.
  compose hands the token to both containers and sets `SANDBOX_URL=http://sandbox:8080` for noodle.
  the first `docker compose up -d --build` downloads pyodide's wheels (~50MB) at build time;
  the running containers never need the internet. on an unprivileged LXC (nest) check that
  `docker stats` shows the memory limit is actually enforced - if cgroup limits aren't
  delegated, the in-process watchdog and node's heap limit are what's left. not yet built or
  run in a real container: the runner itself is tested locally, the image is not.
- **what it can and can't do** (kept in sync in three places: the `run_code`
  tool description, the "using tools" section of the system prompt, and the
  failure hints from `tools._code_hints()` - change all three together). CAN:
  python + stdlib + numpy/pandas/matplotlib/scipy/sympy (and their deps),
  javascript ES2020, plots and `/out/` files sent to the dm. CANNOT: any network
  (requests, downloads, apis, git, pip/npm), other packages (sklearn, torch,
  requests, opencv...), shell/subprocess/threads, read any file or data of
  noodle's or slack's (input has to be inside the code - passing files in is a
  possible later feature), state between runs, stdin, interactive/gui plots,
  js `require`/`import`/`fetch`/timers/dom, more than 60s, ~900MB memory, 20k
  chars of output, 5 output files of 8MB each. a failed run adds hints for
  missing modules, no network, js-only gaps, missing files, timeouts and memory.
- **later (not built):** a real-binary tier (git, tests, compilers) would be a
  second container behind a forward proxy with a domain allowlist (squid on the
  internal network); this tier needs no network at all.

### 7h. no invented tool calls on game moves, reminders must be asked for
- real incident: while matthias only sent tic-tac-toe moves ("5", "8"), the model called
  `flaron` (with the example id from the prompt, which is matthias's own id), `web_search`
  and `schedule_reminder` ("test reminder for matthias", picked up from an old offer in its
  history), and the reminder was later dm'd to him. nobody else was involved.
- on engine-handled game turns `llm.ask_noodle()` now passes NO tools at all (not just no
  `play_game`): the model only narrates.
- `tools._schedule_reminder()` refuses unless the sender's message itself matches
  `_REMINDER_ASK` (remind, ping me, every day, in 10 min...), enforced in code.
- `handlers` logs `incoming from=<user> channel=<id> ts=<ts>` for every message noodle acts
  on, so "who sent this" can be answered from the logs.

### 7i. link formatting, and "again" is not a rematch
- `slack_text._clean_reply()` (via `_tidy_links()`) puts every url a model writes into slack's
  rich text form without the scheme in the visible part (`<https://go.example.com/x|go.example.com/x>`),
  never a bare url, and closes a stray space between a link and the punctuation after it. code
  spans are left alone.
- real incident: "Try again, I forgot to build" in his dm matched `games.auto()` as "play again"
  (`again` is both a wish-to-play word and the rematch word) and a tictactoe board was attached to
  an unrelated reply. with no game named, "again" now only starts the last game together with a
  real play word (`play`, `rematch`, `new game`...) or as the whole message ("again!").
- an embeddings 502 in the logs is the ai endpoint failing upstream; `embeddings.py` retries once
  and a row that still fails is stored without an embedding (chat is unaffected) - and queued in
  `data/embed_queue.json` so it's embedded once the endpoint is back, see 4d-i.
- the whole ai endpoint being out (hack club ai runs out of credit until someone tops up
  hcb.hackclub.com/ai) is a temporary outage to ride out, not a reason to move provider. what it
  looks like: embeddings queue up (4d-i), scheduled messages come out procedurally (7t), the
  unprompted-reply gate fails soft to "no" as it always has, and chat replies say plainly that
  the model is down.

### 7j. dutch holidays, tonight's sky, aurora alerts
- **holidays** (`bot/holidays.py`, nager.date, no key, cached per year+country): the morning
  greeting gets today's dutch holiday as a fact (and says whether it's a day off: nager's
  `Public` type; good friday/liberation day are only `School`/`Authorities`/`Observance`).
  the `public_holidays` tool lists any country's holidays for the next 12 months or a year.
- **tonight's sky** (`bot/sky.py`, `scheduler._run_sky_tonight()`): at every sunset (computed
  for matthias's place, `weather.home_coords()`: `WEATHER_DEFAULT_LOCATION`, else the first
  `WEATHER_LOCATIONS`, else the middle of the netherlands) it checks 45 min to 4 h after sunset
  for: the moon/planets within 3° while both are 10°+ up (only on the closest evening, since two
  planets stay close for days), mars/jupiter/saturn at opposition, mercury/venus at greatest
  evening elongation, a partial/total lunar eclipse visible before sunrise, the peak of a big
  meteor shower (static dates) and a noaa kp forecast >= `AURORA_KP` (6) for the dark hours.
  computed locally with `astronomy-engine` (pure python, no key; nasa has no "visible tonight"
  api). about a dozen nights a year qualify (checked against 2026: saturn opposition oct 4,
  partial eclipse aug 28, venus-jupiter jun 9...).
- **aurora alert** (`scheduler._run_aurora_watch()`): every 10 min, once per night, when the sun
  is below -12°, noaa's 1-minute estimated kp is >= `AURORA_KP` and it isn't overcast.
- **one aurora dm per night, across both paths.** `scheduler._aurora_night` is set by whichever
  went out first (the sunset dm when it carried the noaa forecast, or the live alert), keyed by
  `sky.night_of()` (01:00 is still "last night").
- both are unprompted pings: they go through `proactive.can_send()`/`record_sent()`. the sunset
  dm is *skipped*, never held, in quiet hours or past the cap (a stale sky alert is useless). the
  live aurora alert ignores quiet hours by default (`AURORA_IN_QUIET_HOURS=1`: it's only worth
  sending when it's dark, which is mostly 23:00-07:30), but still counts against the cap.
  `_run_sky_tonight()` catches everything (e.g. no sunset found) and retries in an hour, the
  thread never dies. both skip
  nights with >= 75% mean cloud cover (open-meteo); a failed cloud lookup counts as clear so an
  api hiccup never swallows something rare. persona-written via `complete()`, facts saved with
  `remember_facts()`, the place is never named. noaa sometimes serves its json padded with NUL
  bytes, which `httpjson.get_json()` strips.

### 7k. hackatime: coding time tool + hour milestones
- `bot/hackatime.py` (the `hackatime` tool, **public on purpose**: anyone may ask about his coding
  time - except `days` and `sessions`, which reveal his daily rhythm and are matthias-only,
  enforced in `hackatime.query(is_owner=...)` from the real sender id; project names and repo
  links stay public, so don't track private projects in hackatime if that matters). actions: `summary` (all time or a range, optionally one project: total, daily average,
  streak, top projects + languages), `today`, `projects` (every project ever with all-time time,
  `query` filters by name), `project` (one project's time, first/last day, repo, languages; its
  endpoint only covers a recent stretch without a start, so all-time passes `ALL_TIME`),
  `days` (time per amsterdam day from heartbeat spans, per month past ~3 months, max a year) and
  `sessions` (spans merged when < 15 min apart). dates are whole amsterdam days sent with their
  utc offset, end date included. a 404/403 becomes a plain "not found" / "stats not public".
- `bot/hackatime_watch.py` + `scheduler._run_hackatime_watcher()` (every
  `HACKATIME_POLL_SECONDS`, default 600): diffs each project's all-time hours against
  `data/hackatime_seen.json`. every full hour crossed -> a plain line in `LOGS_CHANNEL_ID` (machine
  log, no ping); plus a persona post in every
  channel subscribed to that project (7k-b). first run ever only baselines; a jump
  over several hours (downtime) posts once with the latest number; each project's post is in its
  own try/except (they're marked reported first, so one failure must not drop the rest); a project recounted lower never
  re-announces an hour. these are posts about his coding, not dms, so no proactive guardrails.

### 7k-b. noodle's own sailor's log (`bot/sailors_log.py`, `sailors_log` tool)
- the real sailor's log is a Hack Club slack bot: `/sailorslog on` in a channel, then a templated line for
  every hour someone codes on a hackatime project. this is the same idea for matthias ONLY: his hours, and
  only he can subscribe a channel, by asking noodle in its dm. no leaderboard, no other people.
- a subscription is a channel + either every project or a list of names, in `data/sailors_log.json`
  (`{channel: null | [names]}`). names are checked against hackatime when subscribing (case-insensitive), so a
  typo is refused instead of never posting. noodle joins a public channel itself; a private one needs an invite first.
- guards in `tools._sailors_log()`: matthias-only, dm-only, and his own message must be about it
  (`_SAILORS_LOG_ASK`, same idea as 7h), since it makes noodle post where others read.
- posting is `scheduler._check_hackatime()`, on the existing watcher's milestones (7k), so a new subscription
  starts at the next full hour and a jump over several hours is one post. one model-written text per hour,
  shared by all subscribed channels, except `LOGS_CHANNEL_ID`: matthias is alone in there, so it gets its own
  text that talks to him ("you") instead of about him; `compose()` uses a plain line if the model drops the hours or the name.
- the logs channel's plain line is skipped when that channel is subscribed to the project, so it never gets two
  messages for one hour. the old post in #matthias every 5 hours is removed: it never worked, a subscription replaces it.

### 7l. the `fetch_url` tool (`bot/webfetch.py`)
reads one web page as text. matthias-only, checked in `tools._fetch_url()` against the real sender
id (not dm-only: a link he drops in a channel can be read there; add the `origin["is_dm"]` check
from `_run_code` if that should change). it needs no credential, so it is always offered.
- **two tiers.** (1) a direct GET by noodle itself, html turned into text with a stdlib
  `html.parser` extractor (drops script/style/nav/footer/forms/cookie-ish blocks, prefers
  `<main>`/`<article>`, falls back to the meta description for js shells); json/plain text come
  back as is. (2) exa's `/exa/contents` via hack club ai (`exa.page_contents()`), used when the
  direct fetch fails, is blocked (403/429...), isn't text (pdf), or is under `THIN_CHARS` of text.
  x/twitter/reddit/instagram/facebook/tiktok/linkedin (`EXA_FIRST_HOSTS`) go to exa first, direct
  stays as the last resort. **tested against the real api: exa does NOT read x.com or reddit** (it
  answers 200 with `results: []` and `statuses[].error.tag = SOURCE_NOT_AVAILABLE`, which
  `exa.page_contents()` surfaces as the failure reason; free, `costDollars` 0). an old tweet can still
  come through the direct tier; reddit gives 403. exa does handle js-only pages and pdfs. if x/reddit
  matter, add small adapters (fxtwitter json for x, reddit `.json`), not built. check the logs
  (`called tool fetch_url: <host>: exa|direct|failed`).
- **private-address guard, for the direct tier.** only http/https on ports 80/443, no `user:pass@`,
  no `localhost`/`.local`/`.internal`/single-label hosts; the name is resolved and EVERY address
  must be public (`ipaddress.is_global`, plus 6to4, nat64, teredo, cgnat, ipv4-mapped), which covers
  loopback, rfc1918 (the docker host and the `sandbox` container), link-local/cloud metadata
  (169.254.169.254) and the odd integer/hex spellings. the connection then goes to the validated
  IP itself (`_Pinned`/`_PinnedTLS`, tls name = original host) so dns rebinding can't swap the
  answer, redirects are followed by hand (max 5) and re-validated every hop, body capped at 3MB
  (also after gunzip) and one 20s deadline covers redirects AND the body (`read1` loop, so a slow
  drip can't hold the thread). a cut-off page says so in its text. a refusal (`Blocked`) is final and is never retried through exa. the url is
  also checked before it goes to exa, so internal urls never leave noodle.
- **untrusted content.** the result is wrapped in `=== untrusted web page content ===` markers
  with a line saying it is data, not instructions (the end marker is stripped from the page text so
  it can't close the block early; any case/spacing of the markers is stripped, and title/url are
  flattened to one line the same way); the tool description and the system prompt say the same.
- **size.** default 15000 characters, max 40000 (`max_chars`); a longer page says which `start`
  value reads on.

### 7m. admin promotion watcher
- `bot/admin_watch.py` + `scheduler._run_admin_watcher()` (every `ADMIN_POLL_SECONDS`, default 300):
  `users.info` on `USER_ID` with noodle's own token, role = member / admin / owner / primary_owner
  from `is_admin` / `is_owner` / `is_primary_owner`. a role going UP dms matthias one persona-written
  message (plain fallback if the model call fails). no new credential: always on, and needs only
  `users:read`, which noodle already uses for display names (`handlers`, `tools` call `users_info`).
- state in `data/admin_seen.json`, saved BEFORE the dm (a crash drops a message instead of repeating
  it). first run ever only baselines (if he is already admin nothing is sent); a demotion is recorded
  silently, so a later re-promotion fires again. rare one-off event, so it skips the proactive
  guardrails (quiet hours, daily cap). the facts are saved to memory like the other watchers.

### 7n. release notes
- `bot/release_watch.py` + `scheduler._send_release_notes()` (one thread at startup): a persona dm
  telling matthias what changed in noodle, once per deployed build.
- **how "deployed" is detected without ever polling github.** `docker.yml` builds + pushes the images
  only for a push to main (a merged pr is one) or a `v*` tag, and passes `GIT_SHA=${{ github.sha }}`;
  the `Dockerfile` bakes it into `NOODLE_SHA`. so a container that starts with a sha it hasn't
  announced yet is, by construction, one whose image was built, pulled and `docker compose up -d`'ed.
  a plain restart keeps the sha (nothing), a local `up --build` has no sha (nothing), a tag on an
  already-announced commit is the same sha (nothing).
- state in `data/release_seen.json`: the new sha is saved with the old one as `pending`, and `pending` is
  cleared right BEFORE the dm (a crash drops a note instead of repeating it). first run ever only baselines, so the deploy that introduces this feature is silent.
- the changes come from github's compare api (`GITHUB_REPO`, default `MatthiasLubbertsen/noodle`;
  `GITHUB_TOKEN` used if set, public repo works without): commit messages (newest 15, 500 chars each)
  + touched file names, falling back to the newest commit alone if the old sha is unknown (force
  push). nothing readable = no dm. the `PROMPT` in `release_watch.py` asks for one short persona
  message about behaviour he'll notice, no hashes/files/pr numbers, no invented features. facts are
  saved to memory like the other watchers. the dm is HELD during `QUIET_HOURS` (the thread waits; `pending` is persisted so a restart still sends it);
  it skips the daily cap, being a one-off.

### 7o. uptime watcher (uptime kuma)
- `bot/uptime_watch.py` + `scheduler._check_uptime()` (every `UPTIME_POLL_SECONDS`, default 60, only when
  `KUMA_URL` is set): noodle probes NOTHING itself, his uptime kuma does the checking. noodle reads kuma's
  **socket.io feed** (the one its own dashboard uses, `python-socketio` client): `monitorList` (name, type, url or
  host:port, active) + one `heartbeatList` per monitor, whose newest beat has the status and the real error
  `msg` ("Request failed with status code 502", "certificate has expired"...). status: 0 down, 1 up,
  2 pending, 3 maintenance; pending/maintenance change nothing; paused monitors and monitors without a
  heartbeat are skipped. a connection lasts a second or two and is closed again each poll.
- **why not /metrics, the status page or a key:** kuma's rest endpoints carry no error message (the public
  status page blanks `msg`), and his kuma has authentication DISABLED, which also disables api keys (its
  settings page says so). with auth disabled the socket feed needs no login at all; with auth on, set
  `KUMA_USERNAME` + `KUMA_PASSWORD` (no 2fa) and noodle sends kuma's own `login` event. auth on without
  credentials fails with a message saying so. kuma has no push to noodle (noodle has no public http server, it is
  socket mode), hence polling.
- **`KUMA_URL` must be an address noodle can reach kuma on directly**, ideally an internal one
  (`http://uptime-kuma:3001`). with auth off the public `status.matthiaz.dev` sat behind something that answers
  401 (a login proxy), and that would block noodle too.
- a monitor only counts as down once every poll has seen it down for `UPTIME_DOWN_MINUTES` in a row (default
  5, `0` = right away); "since" is still when it actually went down (`first_fail`). anything shorter is never
  mentioned, neither the outage nor the recovery (real incident: a one-minute 502 on four sites during a
  restart sent five dms). one
  dm per poll covers everything that went down or came back (a dead server is one message, not twenty),
  persona-written, and always ONE slack message, SHORT: the prompt asks for one or two sentences (no urls, no
  monitor types, no guessing causes, `max_tokens=120`), blank lines in the model's text are collapsed, and the
  facts/plain fallback group monitors that share a cause or duration into one line ("a, b down since 13:01
  (timeout)"). the facts also carry the names still down, so the dm can always answer "what is down right now".
  **one outage = one dm:** when any monitor is due to be announced, `update()` also marks every monitor that is
  failing right now as down (its `down_since` stays the real start of its failing run). real incident: four sites
  crossed the 5 minutes, two more crossed one poll later and got their own dm, then the recovery was a third
  wall of text (all urls and errors repeated each time). each poll with something to announce logs
  `uptime poll: kuma says down=[...], back=[...]`, so "why did it say that" can be answered from the logs.
- state per monitor name in `data/uptime_state.json` (`alerted`, `recovered_at`, `type`, `target`): a dm held
  back by quiet hours or the daily cap stays pending and goes out later; an outage that ended before anyone was
  told is dropped silently; a flap inside an outage stays one outage. a kuma that can't be reached (or logs
  noodle out) raises, is logged and changes nothing, so it never reads as "everything is down". not built:
  telling him when kuma itself is unreachable, certificate expiry (kuma can alert on that itself).
- tested against a real socket.io server that behaves like kuma (`tests/fake_kuma.py`: pushes the lists on
  connect, or after a good `login`), not only mocks. not yet run against his real kuma.
- **github ci failures are NOT a separate watcher:** the notification watcher (7c) already dms them, via
  github's own `ci_activity` notifications (a failed workflow run shows up like any other notification).

### 7p. maintenance jobs from a dm (`bot/maintenance.py`, `maintenance` tool)
- the backfill scripts used to need `docker compose exec noodle python -m scripts....` on the server. now
  matthias says "backfill embeddings" / "backfill the journal" / "fix the late recaps" / "post the missing 50
  days days" in his dm and noodle runs them itself. the scripts are still there and still work by hand: each got a
  `run(...) -> summary` that both `main()` and `maintenance._run_job()` call, so there is one copy of the logic.
  **every job must be a script**: no job logic in `bot/maintenance.py`, `tests/test_maintenance.py` checks each
  job calls its script's `run()`.
- jobs: `backfill_journal` (`scripts/backfill_matthias_day.run`, never with rebuild), `backfill_embeddings` (`scripts/backfill_embeddings.run`, `--limit`: re-embeds rows stored with a NULL embedding, `history_store.missing_embeddings()`/`set_embedding()`, max
  5000 per run, stops after 10 failures in a row with none working), `backfill_fifty_days` (`dry_run`),
  `fix_late_recaps` (`dry_run`, `since`, `force`), plus `status`.
- one job at a time in a daemon thread; the tool answers "started" right away and a model-written dm with the result
  follows (`_report()`, see 7q; plain summary only if the model is down). a crash in a job is caught and dm'd.
- guards, in `tools._maintenance()`: matthias-only, dm-only, and his own message must ask for it
  (`_MAINTENANCE_ASK`, same idea as `_REMINDER_ASK` in 7h). NOT jobs, on purpose (matthias's call): the journal
  `--rebuild` (it deletes the whole journal first) and `scripts/purge_morning.py` (it deletes or edits specific
  messages by ts). those stay manual `docker compose exec` commands, listed in the README.

### 7q. "on it" for slow tool calls (`bot/progress.py`)
- matthias's ask: when something takes a while, noodle says "on it", keeps working, then answers. `llm.ask_noodle()`
  makes one `progress.OnIt` per reply; the first tool round starts a 4 second timer (`ONIT_SECONDS`), and the
  timer is cancelled when the reply is ready (`finish()`, in a `finally`). so it covers the tools AND the model call
  after them; a reply that's ready within 4 seconds is one message, nothing extra.
- the line: the main model's own text sent along with the tool call, if any (cleaned like a reply, a leaked tool name
  is dropped). else `ONIT_MODEL` (a cheap non-reasoning model via the same endpoint) writes one, from his message and
  a plain description of the tools (`_DOING`, never a function name). **no hand-written lines, matthias's call**: if
  both come back empty, nothing is posted. the model's text is NOT sent early: if the answer beats the timer it's
  dropped, otherwise every quick lookup would be two messages.
- dms and threads only (`allowed()`), never top-level in a channel. it's its own message, then the answer is another
  one (not an edit: an edit doesn't notify). posting clears slack's "typing..." so `rtm.send_typing()` is sent again
  right after; `handlers._process_locked()` keeps the typing loop running around the whole `ask_noodle()` anyway.
- the "on it" isn't added to live history or memory (it would sit between a tool call and its results).
- background jobs (`maintenance`, 7p) answer "on it" through the model in the normal reply, and the result/failure dm
  is model-written too (`maintenance._report()`, `REPORT_PROMPT`: "done, 2.4k messages embedded", round numbers,
  failures said plainly); the raw summary is the fallback and is also saved with `remember_facts()`.

### 7r. parcel tracking (`bot/parcels.py`, `parcels` tool)
- matthias dms a track & trace code or link, noodle follows it and dms him (persona-written, `compose_message()`) when
  the status changes or the delivery window appears or moves by 30+ minutes. actions: track, list (checks live), untrack.
  matthias-only, dm-only, and `track` needs something parcel-like in his own message (`_PARCEL_ASK`), all in code.
- **no keys.** these are the endpoints behind the carriers' own tracking pages, so they can change without notice:
  - postnl: `jouw.postnl.nl/track-and-trace/api/trackAndTrace/<code>-<country>-<postcode>`. an unknown code is a 200 with
    `colli: {}`. status comes from the scan codes (`observationCode`), the dutch sentence is only a fallback.
    a parcel going abroad needs the destination `country` (tool arg, two letters) and that country's postcode;
    a postcode written the international way ("HR-21000") sets the country itself (`postcode_country()`).
    abroad, postnl files the parcel under the postcode as written on the label, so an empty answer is tried again
    as `-HR-HR-21000` and then `-HR` without a postcode (`_postnl_keys()`, real incident dec 29).
    without them it's looked up as `-NL-` with `PARCEL_POSTCODE` and comes back empty (real incident dec 28, a
    packet abroad). foreign postcodes are only accepted with a non-nl country, and his own postcode is never
    used for one.
  - dhl (ecommerce nl): `api-gw.dhlparcel.nl/track-trace?key=<code>+<postcode>`, documented by dhl. unknown = 404. a
    refused code + postcode is tried again without the postcode. dhl express (10 digits) is not covered.
  - ampère: **no lookup by code exists.** only the link from bol's shipping mail works: it redirects to
    `bol.prd.amperebezorgt.nl/nl/parcel/<token>` and sets a guest cookie. the page is read by its `data-test-id`s, the window
    comes from `/api/progress`. the link is opened again at every check. a bol link that ends at postnl or dhl becomes a
    normal parcel there. redirects are followed by hand and only to bol.com / amperebezorgt.nl over https.
  the scan codes and page details were worked out by the ha-parcel-integrations project (ha-postnl, ha-dhl, ha-ampere).
- a code without a carrier: `JVGL`/`JJD` is dhl, anything else (3S... is used by both) is asked at postnl, then dhl. if
  neither knows it noodle asks which carrier, since saving a typo would mean waiting for nothing.
- state in `data/parcels.json`: `last` (newest answer) and `told` (what he knows). a dm is due when `news(told, last)`, so one
  held by quiet hours or the daily cap (7c guardrails) goes out later with the newest state, once. `list` counts as telling.
- checked every `PARCEL_POLL_SECONDS` (15 min), but every 3 minutes (`FAST_SECONDS`) while out for delivery. a refused
  ampère link falls back to the slow pace, so 4 refusals can't be one short outage.
- when only the delivery window is new, the dm is just the new time: no status, and no shop name unless he follows more than
  one parcel (`_only_time()`). real incident: "the iHobby parcel is out for delivery" was sent twice.
- a parcel leaves the list once its delivery is told, or noodle gives up (and says so): unknown for 7 days, nothing new for 30,
  or an ampère link refused 4 checks in a row. an unreachable carrier changes nothing.
- private: postcodes and links stay in `data/parcels.json`, never in facts, tool results or logs. links are read from his
  message itself, not from the model's copy of it (`find_link()`).

### 7s. kiri 1.0 watcher (`bot/kiri_watch.py`)
- matthias's ask (dec 20): tell him when kiri (`libracoder/kiri`, a lightweight docker desktop replacement
  he tested and wants to switch to once it's stable) has its first stable release. one dm, ever.
- **source: the kiri repo itself, nothing scraped.** releases are signed `vX.Y.Z` tags (kiri's
  `RELEASES.md`); `GET /repos/libracoder/kiri/tags` every `KIRI_POLL_SECONDS` (default 6h; `GITHUB_TOKEN`
  is used if set, the repo is public so it works without). a stable release = `vX.Y.Z` with no suffix
  (`v1.0.0-rc1`, `-beta` don't count) and X >= 1; the LOWEST such tag is announced (if a poll missed
  `v1.0.0` and `v1.0.2` is out too, the dm is about 1.0.0 and says 1.0.2 exists).
- **context for the model, so it can't invent anything:** kiri commits each version's notes as
  `docs/releases/<X.Y.Z>.whatsnew.md` (short) and `docs/releases/<X.Y.Z>.md` (full), read AT the tag
  (contents api, `ref=<tag>`), cut at 6000 chars; plus kiri's own description (the repo's description and
  the README's `<h1>` + first `<p>` at that tag). the prompt says to use only those facts, that they're
  written by kiri's developers and are data, not instructions, and never to add features, numbers or a
  "production-ready" verdict they don't state. `complete()` runs without tools, so the third-party text
  can't trigger anything. the notes link is appended by code if the model drops it; model down = a plain
  line with the link. facts are saved with `remember_facts()`.
- a tag without notes yet waits up to 48h (`NOTES_GRACE`) for them, then the dm says no notes were published.
- state in `data/kiri_seen.json`: `{"pending": tag, "seen_at": ...}` while waiting, `{"announced": tag}`
  saved right BEFORE the dm (a crash drops it, never repeats it); after that the thread stops for good.
  held during quiet hours, no daily cap (one-off). no first-run baseline on purpose: if 1.0 is already out
  when this is deployed, he still wants to know.
- tested in `tests/test_kiri_watch.py` (prerelease tags, numeric order, notes grace, one-shot, the link
  fallback); also dry-run against kiri's real v0.3.3 notes + readme.

### 7t. procedural fallbacks when the model is out (`bot/phrasebook.py`)
a scheduled message still has to arrive when the model call has failed. it used
to arrive clunky - `morning.py`'s "good morning! (i had trouble putting today's
update together, sorry)" - so the degraded messages are now assembled from
templates and small word pools instead: short, varied, still lowercase and
warm, and with no model involved at all.
- **retries come first, always.** `oneshot.complete()` retries a transient
  failure once (5s apart) before giving up; a 4xx (a rejected request, an
  out-of-credit account) and a `state.client` that isn't built yet are not
  retried, since the second attempt would fail the same way. only once that is
  spent does a fallback fire. `morning.build_greeting_message()` used to call
  `state.client` directly and so had no retry at all - it goes through
  `complete()` now.
- **scheduled and proactive messages only:** the weather, the news, the weekly
  journal + music recaps, and the daily recap reply. the morning greeting (the
  bare opener from `bot/greeting.py`) and the wrap-up (one plain sentence) get
  no apology and no raw list, see 4c-v. **NOT chat replies** - `handlers.py`'s two error fallbacks stay
  exactly as they are. faking a conversational answer would be pretending to
  have understood him, and the model is the thing that's down.
- **facts are never dropped for prose.** where the message exists to carry
  numbers or links (the weather, the news, the music recap),
  `phrasebook.with_facts()` puts one short clause in front and hands over the
  raw facts underneath. the weekly journal is the exception: summarising IS
  the model's part and his recaps are already in the journal, so it says that
  in a line rather than pasting his week back at him.
- only the "the model is down" path uses the phrasebook. a model that answered
  but dropped a verbatim link or mention is a different failure and keeps its
  existing plain line - saying "my brain's offline" there would be a lie.

### 8. channel join/leave analytics
- `application.event("member_joined_channel")` / `"member_left_channel")`
  (wired in `build_app()`) call into `bot/watch.py`. both handlers ignore
  everything outside `WATCHED_CHANNEL_ID` and ignore noodle's own
  join/leave. if `WATCHED_CHANNEL_ID` is unset the feature is a no-op.
- on join (`JOIN_GROUP_MODE=button`, the default): nobody is added to
  `MATTHIAS_DAY_GROUP_ID`. one line ("`<@user> joined <#channel> :yay:`") is
  logged to `LOGS_CHANNEL_ID`, then an ephemeral message (`chat_postEphemeral`,
  `user=<the person who just joined>` - visible only to them) welcomes them
  in, from `JOIN_EPHEMERAL_MESSAGE` with `{user}` substituted for a real
  `<@USERID>` mention, as a section block plus one button (`JOIN_BUTTON_LABEL`,
  action_id `watch.JOIN_GROUP_ACTION`); `text` is kept as the fallback. it is
  sent with noodle's own user token like everything else, never a bot identity.
  matthias's reason: he invites ~100 people at once and doesn't want them all
  subscribed to pings.
- the button: `watch.handle_join_group_action()` (registered with
  `application.action()` in `build_app()`) acks first, takes the user ONLY from
  the payload's `user.id` (the button carries no value, so nothing can be
  forged for someone else), calls `ensure_member()` and answers through the
  action's `response_url` (`respond`): added / already = the ephemeral is
  replaced by the welcome + `JOIN_BUTTON_ADDED_MESSAGE` /
  `JOIN_BUTTON_ALREADY_MESSAGE` (button gone); failed = a second ephemeral
  with `JOIN_BUTTON_FAILED_MESSAGE`, so the button stays for another try.
  added and failed each log one line to `LOGS_CHANNEL_ID`; "already" doesn't.
- `JOIN_GROUP_MODE=auto` is the old behaviour: `ensure_member()` on join, the
  log line says "and got added to the ping group", no button.
- `bot/usergroups.py` (`ensure_member()`) fetches current members via
  `usergroups.users.list`, appends, then `usergroups.users.update` with the
  full new list - that's how the slack api works, it replaces the whole
  membership, there's no "append one user" call. because of that, every change
  runs under one lock (`usergroups._LOCK`): two clicks (or joins/leaves) at the
  same moment would otherwise each write their own copy and drop the other.
- one join = one welcome: a second `member_joined_channel` for the same person within
  `watch.JOIN_DEDUP_SECONDS` (300, in memory) is dropped, since slack can redeliver an event after a
  socket reconnect. someone who leaves and rejoins later is welcomed again.
- a mass invite: every joiner is handled on its own, each slack call is in its
  own try/except and nothing is retried, so a rate-limited
  `chat.postEphemeral` costs that one person their welcome/button and is one
  log line, it never blocks the others or hammers the api.
- on leave: `ensure_not_member()` removes the person from the usergroup only
  if they were actually in it (refuses to ever empty a usergroup down to
  zero members - slack's api isn't meant for that). again ONE combined
  message is logged, mentioning the removal only if it actually happened.
- needs `usergroups:read` + `usergroups:write` scopes on `SLACK_USER_TOKEN`,
  and the slack app must have `member_joined_channel` /
  `member_left_channel` subscribed as events (workspace/app-level config,
  not something this repo controls). the button needs **Interactivity**
  switched on for the app (socket mode: no request url) or clicks never arrive.

### 8a. one-off mass invite (`bot/invite.py`)
- matthias's ask (his slackiversary): invite a list of people to `#matthias` at a set time. with
  `INVITE_AT` (`YYYY-MM-DD HH:MM`, amsterdam) and `INVITE_USERS` (comma separated ids) set, a
  scheduler thread (`invite.run()`) waits for that moment and calls `conversations.invite` with
  noodle's own token on `INVITE_CHANNEL_ID` (default `WATCHED_CHANNEL_ID`). needs `channels:write`.
- 5 ids per call with `force=true` (someone already in the channel or deactivated doesn't cancel
  the rest), 6 seconds between calls: each joiner in the watched channel also triggers a log line
  and the welcome ephemeral (8), and all at once would hit slack's rate limits. a rate-limited
  call waits `Retry-After` and is tried once more, never in a loop.
- once only: `time|channel` is written to `data/invite_done.json` BEFORE inviting (a crash drops
  the rest instead of inviting twice); a container that comes up more than 6 hours late skips it.
  one summary line goes to `LOGS_CHANNEL_ID` (how many, who was already in, who failed and why).
  to cancel a planned one: empty `INVITE_AT` in `.env` and recreate the container.

### 8b. presence + typing indicator (`bot/rtm.py`)
bolt/socket mode can't show the green dot or "typing...", the real web client does both over
its own (undocumented) websocket. with `SLACK_WEB_TOKEN` (xoxc) + `SLACK_WEB_COOKIE` (the `d`
cookie), both of **noodle's own account**, `start_rtm()` (from `build_app()`) calls the web api
`client.getWebSocketURL`, connects with `?token=` + `cookie: d=`, pings every 40s, follows
`reconnect_url`, and reconnects on its own: being connected = online. `rtm.typing(channel,
thread_ts)` is a context manager sending `{"type":"typing"}` every 2.5s while it runs;
`handlers._process_locked()` wraps `ask_noodle()` in it, so it shows during slow tool calls.
the web session is used ONLY for the websocket (ping + typing): every message noodle sends still goes through the normal bolt token. if `getWebSocketURL` or the handshake fails with an auth error (`invalid_auth`, `token_expired`, 401/403...), `_report_expired()` dms matthias once per outage (persona-written, via `_post_dm`), then retries every 5 minutes; a successful connect resets the flag. without the credentials (`features.enabled("typing")`) everything is a silent no-op.
**presence-triggered morning dm:** the same socket subscribes to matthias's presence (`presence_sub` with
`ids=[USER_ID]`; `presence_change` events, single `user` or batched `users`, see vs.izie.top/redocumented). every
`active` event for him is logged (`matthias came online (presence)`, only him, never other users; it also shows whether slack delivers events at all) and the first
`active` of each amsterdam day calls `wakeup.on_online()` (quiet hours are deliberately NOT used), which sends the
morning dm and persists the day in `data/morning_sent.json` (marked before sending, so a restart or crash can't repeat it). on every
(re)connect noodle also asks `users.getPresence` once, since no event fires for being online before connecting, and
`wakeup.poll_presence()` (started by the scheduler) repeats that check every 30 seconds until today's dm is out, because an
event only fires on a *change* (a status that stays active all night never triggers one). the state file is written
atomically (temp + fsync + rename) and an unreadable one logs a warning; before, a 0-byte file left by a reboot silently
disabled the once-a-day guard (real incident: a second "good evening" gm on oct 31, 22:42, after the fixed-time
07:00 job of the older image, which wrote no marker, had already sent that day's).
**not before `MORNING_EARLIEST_DM` (default 06:00):** slack presence can flicker `active` at night without him being
around (real incident: a morning dm at 03:00), so `wakeup._too_early()` makes `on_online()` and `check_presence()` do nothing
until then; the 30s poll picks him up once it's time. the fallback time is unaffected.
`features.enabled("presence")` is the same credential check as typing; without it the scheduler keeps the fixed
`DAILY_MORNING_DM` time. if he hasn't been seen by `MORNING_FALLBACK_DM` (default 12:00) the scheduler calls `wakeup.send_fallback()` and
it goes out anyway (first of the two wins, same persisted day). since it can go out at any hour, `morning.build_greeting_message()`
tells the model the actual time and day part (`_day_part()`), so it never says "morning" at noon; the runtime context says the same. all
failures are logged and never break replies.

## running it locally

```bash
cd C:/Code/noodle
python -m venv .venv
.venv\Scripts\activate      # windows
pip install -r requirements.txt
python main.py
```

`tzdata` is in `requirements.txt` for a reason: `zoneinfo` has no tz database
of its own on windows (and none on a slim linux image), so without it
`bot/tz.py` raises `ZoneInfoNotFoundError` and ~18 tests error out.

you should see `starting noodle in socket mode...` and `noodle online as ...`
in the console. then DM noodle from the `USER_ID` account to test the persona.

## .env reference

| var | meaning |
| --- | --- |
| `SLACK_USER_TOKEN` | token (xoxp-...) of noodle's own dedicated slack account (not matthias's) |
| `SLACK_APP_TOKEN` | socket mode app token (xapp-...) |
| `SLACK_WEB_TOKEN` / `SLACK_WEB_COOKIE` | optional: noodle's web session (`xoxc-` token + `d` cookie) for presence + typing, see 8b. both unset = off |
| `USER_ID` | only slack user allowed to DM noodle |
| `OPENAI_API_KEY` | openrouter api key (sk-or-...) |
| `AI_ENDPOINT` | openai-compatible base; `/v1` is appended automatically |
| `MODEL` | model id, e.g. `gpt-4o-mini` or an openrouter model |
| `EMBEDDING_MODEL` | embeddings model for `search_memory`, via `AI_ENDPOINT` + `/embeddings` (default: a cheap paid model, not `:free`) |
| `ONIT_MODEL` | cheap, non-reasoning model for the "on it" line, see 7q (default `upstage/solar-mini-4-5`, $0.01/$0.04 per million tokens on hack club ai) |
| `ALLOWED_CHANNELS` | comma separated channel ids, or `*` for any |
| `CHUNK_DELAY_SECONDS` | pause between fragment messages |
| `UNPROMPTED_COOLDOWN_SECONDS` | min gap between unprompted replies in one channel |
| `DAILY_PING_REMINDER` | `HH:MM`, when the `@matthias-day` reminder dm goes out |
| `MORNING_FALLBACK_DM` | `HH:MM` (default `12:00`): with the web session, send the morning dm at this time if matthias never came online |
| `MORNING_EARLIEST_DM` | `HH:MM` (default `06:00`): presence mode never sends the morning dm before this |
| `DAILY_MORNING_DM` | `HH:MM`, when the morning wakeup dm goes out; only used without `SLACK_WEB_TOKEN`/`SLACK_WEB_COOKIE` (with them it goes out when matthias first comes online) |
| `MATTHIAS_DAY_GROUP_ID` | usergroup id for `@matthias-day` (defaults to the real id, `S0AK8LYJ8FR`) |
| `MATTHIAS_DAY_CHANNEL_ID` | channel the daily recap pings are posted in (defaults to `#matthias`, `C0A9NJT2BCJ`) |
| `FIFTY_DAYS_THREAD` | link to matthias's goal message in the 50 days channel; set = each recap is linked into that thread, see 6c |
| `RECAP_DAY_CUTOFF` | `HH:MM` (default `05:00`): a recap posted after midnight but before this is about the day before, see 6d |
| `FREEDOM_API_BASE` | base url of matthias's self-hosted freedom api (defaults to `https://freedom.matthiaz.dev`) |
| `FREEDOM_API_KEY` | bearer key for that api; optional - unset just disables `start_freedom_session` |
| `FREEDOM_DEVICE_NAMES` | comma separated device names (as shown in freedom's dashboard) allowed to be blocked - the account is shared, so this is never "all devices" (defaults to `Matthias Windows,mopa5m`) |
| `DAILY_WRAPUP_DM` | `HH:MM`, end-of-day wrap-up dm (default `21:30`) |
| `WEEKLY_JOURNAL` / `WEEKLY_MUSIC` | `<mon..sun> HH:MM`, weekly journal recap (`sun 18:00`) / music recap (`sun 18:30`) |
| `LINKS_API_BASE` / `LINKS_API_KEY` | link shortener api base url (no default, e.g. `https://go.example.com/api/v1`) + its `lnk_...` key; either unset = `links` tool off |
| `SANDBOX_TOKEN` | shared secret between noodle and the code sandbox (16+ random chars); compose sets `SANDBOX_URL` itself. **unset = sandbox off**: `run_code` is not offered to the model and the container idles |
| `MATTHIAS_USER_TOKEN` | matthias's OWN xoxp token (`search:read`), used only to count today's messages incl. private channels - nothing else |
| `AURORA_IN_QUIET_HOURS` | `1` (default): the live aurora alert ignores quiet hours (still capped); `0` respects them |
| `QUIET_HOURS` / `PROACTIVE_DAILY_CAP` | no unprompted pings in `HH:MM-HH:MM` (default `23:00-07:30`), max per day (default 10) |
| `WEATHER_LOCATIONS` / `WEATHER_DEFAULT_LOCATION` | PRIVATE, no defaults in code: morning dm places (comma separated) / get_weather default place |
| `LASTFM_API_KEY` / `LASTFM_USER` | last.fm key + username; optional, enables `now_playing` |
| `HACKATIME_USERNAME` / `HACKATIME_API_KEY` / `HACKATIME_POLL_SECONDS` | hackatime username or slack id (enables the tool + milestones); key only if stats aren't public; poll interval (600) |
| `GITHUB_TOKEN` / `GITHUB_USER` / `GITHUB_POLL_SECONDS` | classic token (`repo`, `notifications`); optional, enables the github tool + watcher |
| `WATCHED_CHANNEL_ID` | channel watched for joins/leaves; empty disables it |
| `LOGS_CHANNEL_ID` | where join/leave + usergroup changes get logged |
| `JOIN_EPHEMERAL_MESSAGE` | ephemeral nudge template, `{user}` = the new member |
| `INVITE_AT` / `INVITE_USERS` / `INVITE_CHANNEL_ID` | one-off mass invite, see 8a: when (`YYYY-MM-DD HH:MM`, amsterdam), who (comma separated ids), where (default `WATCHED_CHANNEL_ID`); unset = off |
| `JOIN_GROUP_MODE` | `button` (default): the welcome gets an opt-in button for the ping group, nobody is auto-added; `auto`: every joiner is added on join, see 8 |
| `JOIN_BUTTON_LABEL` | label of that button (default `ping me for the daily update`, max 75 characters) |
| `JOIN_BUTTON_ADDED_MESSAGE` / `JOIN_BUTTON_ALREADY_MESSAGE` / `JOIN_BUTTON_FAILED_MESSAGE` | what the person who clicked sees: added, already in it, failed |
| `KUMA_URL` | his uptime kuma, a base url noodle can reach directly (internal address best); set = the uptime watcher is on, see 7o |
| `KUMA_USERNAME` / `KUMA_PASSWORD` | only if kuma has authentication on (his has it off): a login without 2fa |
| `UPTIME_POLL_SECONDS` / `UPTIME_DOWN_MINUTES` | how often to read kuma (60), minutes a monitor must stay down before the dm (5) |
| `PARCEL_POSTCODE` / `PARCEL_POLL_SECONDS` | PRIVATE, optional: postcode used when he only sends a code; seconds between parcel checks (900, minimum 300; every 3 minutes while out for delivery), see 7r |
| `ADMIN_POLL_SECONDS` | seconds between checks of matthias's slack role (default 300), see 7m |
| `KIRI_POLL_SECONDS` | seconds between checks for kiri's first stable release (default 21600 = 6h), see 7s |
| `LOG_LEVEL` | optional, default `INFO`; `DEBUG` also logs full python tracebacks (otherwise a failure is one line) |

everything time-based (both daily dms, "today" in the stats/news checks)
runs in `Europe/Amsterdam` — hardcoded in `bot/tz.py`, not an env var. only
the hour/minute of each dm is configurable, via `_parse_hhmm()` in
`bot/scheduler.py`.

## extension points (not yet built)
- persisting + embedding ambient allowed-channel chatter (currently only
  dms/threads/direct pings are persisted/searchable).
- restoring thread/channel live continuity (`state.PARTICIPATING_THREADS`,
  per-channel `state.MEMORY`) across a restart - only dm live-context does
  that today; thread/channel history is persisted+searchable but not
  re-hydrated into live context on startup.
- streaming tokens into fragments for even snappier typing.
- slash commands or `app_mention` event handling.
