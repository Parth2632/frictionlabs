"""Predict, then compare: the model says what a click should do, code checks what it did.

The model only guesses the intention (one word from EXPECTATIONS). The facts come from the saved
step record (see app/agent/devtools.diff). A verdict needs proof in the record: when the record
cannot settle it, stay silent.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.aggregator import _ERRORISH, Finding, norm_page
from app.models import PersonaRun, Step

EXPECTATIONS = ("opens_page", "goes_back", "saves", "deletes", "submits", "shows_more",
                "changes_setting", "nothing")


@dataclass
class Verdict:
    category: str  # "misleading_label", "data_loss", "broken_navigation" or "vague_error"
    description: str  # one sentence a site owner can act on


# Words a page uses once something is gone, and words a control uses when that is its job.
_GONE = re.compile(r"\b(removed|deleted|cancelled|canceled|discarded|no items)\b|\bis (now )?empty\b",
                   re.IGNORECASE)
_REMOVES = re.compile(r"\b(remove|delete|cancel|clear|discard|empty|reset)", re.IGNORECASE)


def _nothing_happened(record: dict) -> bool:
    """No move, no stored change, no new or lost text, no field change and no request that worked."""
    changed = ("url", "history", "storage", "text_added", "text_removed", "filled", "emptied")
    # A request with no response has no number: None, or "failed".
    worked = any(isinstance(r.get("status"), int) and r["status"] < 400 for r in record.get("requests", []))
    return not worked and not any(record.get(key) for key in changed)


def _silent(record: dict, control: str) -> Verdict | None:
    answered = record.get("alerts") or record.get("blocked_fields")  # the latter: a browser popup
    if _nothing_happened(record) and not answered:
        return Verdict("vague_error", f"Pressing the {control} changed nothing and said nothing.")
    return None


def _lost_input(record: dict, control: str) -> Verdict | None:
    """A cleared form is normal after success. It is lost data next to an error, or alone."""
    if not record.get("emptied"):
        return None
    said = record.get("text_added", []) + record.get("alerts", [])
    alone = not record.get("text_added") and not record.get("url") and not record.get("requests")
    if not alone and not any(_ERRORISH.search(line) for line in said):
        return None
    fields = ", ".join(record["emptied"])
    return Verdict("data_loss", f"Pressing the {control} emptied what was typed in: {fields}.")


def _removed_instead(record: dict, control: str) -> Verdict | None:
    deleted = any(r["method"] == "DELETE" for r in record.get("requests", []))
    gone = record.get("text_removed") and any(map(_GONE.search, record.get("text_added", [])))
    if (deleted or gone) and not _REMOVES.search(control):
        return Verdict("misleading_label",
                       f"The {control} does not say it removes anything, but something was removed.")
    return None


def _stayed(record: dict, control: str) -> Verdict | None:
    if _nothing_happened(record):
        return Verdict("broken_navigation", f"Pressing the {control} did not go back anywhere.")
    return None


# Which checks apply to which expectation, in order. "nothing" has none. Changing a setting,
# showing more and opening a page are never "silent": the record cannot see a colour change or a
# new tab, so an empty record proves nothing there.
_RULES: dict[str, tuple[Callable[[dict, str], Verdict | None], ...]] = {
    "saves": (_removed_instead, _lost_input, _silent),
    "submits": (_removed_instead, _lost_input, _silent),
    "deletes": (_silent,),
    "changes_setting": (_removed_instead,),
    "shows_more": (_removed_instead,),
    "opens_page": (_removed_instead,),
    "goes_back": (_stayed,),
}


def compare(expected: str, record: dict, control: str) -> Verdict | None:
    """Did the click do what was expected? Return None if it did, or if you cannot tell.

    expected: one of EXPECTATIONS.
    control:  what was clicked, e.g. 'button "Save changes"'.
    record:   {"url": [from, to] or None, "history": int, "storage": [changed key names],
               "requests": [{"method", "path", "status"}], "text_added": [...],
               "text_removed": [...], "alerts": [...], "filled": [...], "emptied": [...]}
    """
    if not record:
        return None
    for rule in _RULES.get(expected, ()):
        if verdict := rule(record, control):
            return verdict
    return None


def control_name(target: dict) -> str:
    """The control as a finding names it. One without a name is said to have none."""
    role = target.get("role", "control")
    if target.get("name"):
        return f'{role} "{target["name"]}"'
    near = f' near "{target["context"]}"' if target.get("context") else ""
    return f"{role} with no accessible name{near}"


def predicted_findings(db: Session, test_run_id: int) -> list[Finding]:
    """Findings from comparing predictions with records."""
    findings = []
    runs = db.scalars(select(PersonaRun.id).where(PersonaRun.test_run_id == test_run_id))
    for run_id in list(runs):
        for step in db.scalars(select(Step).where(Step.persona_run_id == run_id).order_by(Step.idx)):
            signals = step.signals or {}
            expected, record = signals.get("expect"), signals.get("devtools")
            # A click that failed (refused, or the element could not be pressed) proves nothing.
            clicked = step.action.get("type") == "click" and not step.outcome.startswith("failed:")
            if not clicked or expected not in EXPECTATIONS or not record:
                continue
            target = signals.get("target") or {}
            control = control_name(target)
            if verdict := compare(expected, record, control):
                findings.append(Finding(run_id, step.id, norm_page(step.url), verdict.category,
                                        control, verdict.description, control.lower()))
    return findings
