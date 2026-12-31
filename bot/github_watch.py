import json
import time
import logging

import config
from bot import github
from bot.oneshot import complete, one_message, remember_facts

logger = logging.getLogger("noodle")

# "subscribed" = merely watching a repo; far too noisy to dm about
IGNORED_REASONS = {"subscribed"}
MAX_LINES = 8
# github's reason "manual" = he subscribed to that thread by hand. next to "closed" the bare
# word reads as "manually closed", which is what a real dm said (dec 31)
REASON_WORDS = {"manual": "he follows this thread"}


def _load_seen() -> dict | None:
    """{thread id: updated_at already dmed/baselined}, or None on the very
    first run (no state file yet)."""
    if not config.GITHUB_SEEN_PATH.exists():
        return None
    try:
        return json.loads(config.GITHUB_SEEN_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        logger.exception("failed to load github seen-state, starting fresh")
        return None


def _save_seen(seen: dict) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.GITHUB_SEEN_PATH.write_text(json.dumps(seen), encoding="utf-8")


def _is_own_pr(n: dict) -> bool:
    """a pull request matthias opened himself: he made it, he doesn't need a dm about it
    (merged, closed, comments, bot reviews). ci failures are separate notifications
    (`ci_activity`, a CheckSuite/WorkflowRun subject), so those still come through."""
    subject = n.get("subject") or {}
    if subject.get("type") != "PullRequest" or n.get("reason") == "ci_activity":
        return False
    author = github.subject_author(n)
    return bool(author) and author.lower() == (config.GITHUB_USER or "").lower()


def new_notifications() -> list[dict]:
    """unread notifications not yet reported. like the hack club news feed,
    the first run ever just baselines everything currently unread and
    reports nothing. notifications on his own prs are marked seen right away
    without a dm, so they aren't looked up again every poll."""
    items = github.notifications()
    seen = _load_seen()
    if seen is None:
        _save_seen({n["id"]: n["updated_at"] for n in items})
        logger.info("github watcher: baselined %d existing notification(s)", len(items))
        return []
    fresh = [
        n for n in items
        if n["reason"] not in IGNORED_REASONS and seen.get(n["id"]) != n["updated_at"]
    ]
    own = [n for n in fresh if _is_own_pr(n)]
    repeat = [n for n in fresh if n not in own and _ci_repeat(n, seen)]
    skip = own + repeat
    if skip:
        mark_seen(skip)
        logger.info("github watcher: skipped %d own-pr and %d repeated ci notification(s)", len(own), len(repeat))
    return [n for n in fresh if n not in skip]


CI_REPEAT_SECONDS = 3 * 3600


def _ci_repeat(n: dict, seen: dict) -> bool:
    """the same ci failure again (same repo + title, e.g. "CI workflow run failed for main
    branch") within a few hours: one dm is enough. real incidents: a failed deploy dm'd at
    21:36 and 21:46, a branch's failure at 18:33 and 19:39. remembers when each was told."""
    if n.get("reason") != "ci_activity":
        return False
    key = "ci:" + n["repository"]["full_name"] + ":" + n["subject"].get("title", "")
    now = time.time()
    last = seen.get(key)
    if isinstance(last, (int, float)) and now - last < CI_REPEAT_SECONDS:
        return True
    seen[key] = now
    _save_seen(seen)
    return False


def mark_seen(items: list[dict]) -> None:
    seen = _load_seen() or {}
    for n in items:
        seen[n["id"]] = n["updated_at"]
    _save_seen(seen)


def format_facts(items: list[dict]) -> str:
    lines = []
    for n in items[:MAX_LINES]:
        repo = n["repository"]["full_name"]
        url = github.html_url(n["subject"].get("url"), repo)
        if n["reason"] == "ci_activity" and not n["subject"].get("url"):
            # a failed run's subject has no url: the actions page beats the repo's front page
            url = f"https://github.com/{repo}/actions"
        reason = REASON_WORDS.get(n["reason"]) or n["reason"].replace("_", " ")
        detail = github.subject_detail(n)
        lines.append(f"- {repo}: {n['subject']['title']} ({reason}{'; now ' + detail if detail else ''}) {url}")
    if len(items) > MAX_LINES:
        lines.append(f"...and {len(items) - MAX_LINES} more")
    return "\n".join(lines)


def compose_message(items: list[dict]) -> str:
    """the dm about new notifications: persona-written from the facts (not a
    templated line), links kept verbatim. the raw facts are saved to memory too."""
    facts = format_facts(items)
    remember_facts("github notifications", facts)
    text = complete(
        "new github notifications just came in for matthias. tell him about them in "
        "your own voice, short and casual: what each one is and why it matters "
        "(review requested, ci failed, mention...). be concrete about what happened: say "
        "'merged' or 'closed' when the facts say so, never a vague 'something changed'. "
        "when the facts say the whole repo is archived, lead with that: it matters more than "
        "one pr or issue being closed, and is probably why it was. "
        "keep every link exactly as given. "
        "use ONLY these facts.\n\nfacts:\n" + facts,
        max_tokens=350,
    )
    text = one_message(text)
    if text and all(url in text for url in _urls(facts)):
        return text
    return "github, new notifications:\n" + facts


def _urls(facts: str) -> list[str]:
    return [w for line in facts.splitlines() for w in line.split() if w.startswith("https://")]
