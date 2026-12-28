import logging

logger = logging.getLogger("noodle")


def log_hcai(endpoint: str, result: str, detail: str = "") -> None:
    """one line per outbound call to a hack club ai proxy endpoint.

    detail is a short bit of context (e.g. the first few words of the
    prompt/query that triggered the call) so the log line says what the
    call was actually for, not just that it happened.
    """
    if detail:
        logger.info("called hcai %s: %s: %s", endpoint, detail, result)
    else:
        logger.info("called hcai %s: %s", endpoint, result)


def _count(obj, name: str) -> int:
    """a number from the sdk's usage object. cache_write_tokens isn't in every sdk version, so
    it can sit in the extra fields; anything missing or odd counts as 0."""
    value = getattr(obj, name, None)
    if value is None:
        value = (getattr(obj, "model_extra", None) or {}).get(name)
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def usage_text(usage) -> str:
    """what a chat call used: ", 9120 in (8704 cached, 210 written), 38 out, $0.00021". "" if the
    endpoint sent no usage. never raises: a log line must not cost a reply."""
    try:
        if usage is None:
            return ""
        details = getattr(usage, "prompt_tokens_details", None)
        text = (
            f", {_count(usage, 'prompt_tokens')} in ({_count(details, 'cached_tokens')} cached, "
            f"{_count(details, 'cache_write_tokens')} written), {_count(usage, 'completion_tokens')} out"
        )
        cost = getattr(usage, "cost", None) or (getattr(usage, "model_extra", None) or {}).get("cost")
        return text + (f", ${cost:.5f}" if isinstance(cost, (int, float)) else "")
    except Exception:  # noqa: BLE001
        return ""


def log_tool(name: str, detail: str, result: str) -> None:
    """one line per tool call the model makes, summarizing input + outcome."""
    if detail:
        logger.info("called tool %s: %s: %s", name, detail, result)
    else:
        logger.info("called tool %s: %s", name, result)
