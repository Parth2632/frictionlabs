"""Compares a replay with the original run. Pure functions over step records."""

from app.analysis.aggregator import detect, norm_page

CONFIRMED, DROPPED, UNCONFIRMED = "confirmed", "dropped", "unconfirmed"


def _result(steps: list, i: int) -> tuple:
    """What a person saw right after step i."""
    after = steps[i + 1]
    signals = after.signals or {}
    return norm_page(after.url), tuple(signals.get("alerts", [])), signals.get("text_excerpt", "")


def judge(original: list, replayed: list, step_id: int, page: str, category: str) -> str:
    """Verdict for one finding whose evidence is `step_id` in this persona's run."""
    at = next((i for i, s in enumerate(original) if s.id == step_id), None)
    if at is None or at >= len(replayed):
        return UNCONFIRMED  # the replay stopped before reaching the evidence

    # A replay has no model and no eyes, so it cannot see these again either way.
    if (original[at].signals or {}).keys() & {"blocker", "visual_issues"}:
        return UNCONFIRMED

    def reports(steps):
        return any(f.page == page and f.category == category for f in detect(0, steps))

    if reports(original):  # a rule found it, so the same rule must find it again
        return CONFIRMED if reports(replayed) else (
            DROPPED if len(replayed) == len(original) else UNCONFIRMED)
    # A model's judgement has no rule to rerun: the same click must lead to the same screen.
    if at + 1 >= len(original) or at + 1 >= len(replayed):
        return UNCONFIRMED
    return CONFIRMED if _result(original, at) == _result(replayed, at) else DROPPED


def tally(verdicts: list[str]) -> str | None:
    """"2/2": how many of the replayed personas saw the finding again, for the report's badge."""
    return f"{verdicts.count(CONFIRMED)}/{len(verdicts)}" if verdicts else None


def best(verdicts: list[str]) -> str:
    """One persona reproducing it is enough; dropped only if every replay says so."""
    if CONFIRMED in verdicts:
        return CONFIRMED
    return UNCONFIRMED if UNCONFIRMED in verdicts or not verdicts else DROPPED
