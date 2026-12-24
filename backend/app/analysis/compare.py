"""Predict, then compare: the model says what a click should do, code checks what it did.

The model only guesses the intention (one word from EXPECTATIONS). The facts come from the saved
step record (see app/agent/devtools.diff). `compare` is yours to write; until it is written the
free-form analyst pass keeps running.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.aggregator import Finding, norm_page
from app.models import PersonaRun, Step

EXPECTATIONS = ("opens_page", "goes_back", "saves", "deletes", "submits", "shows_more",
                "changes_setting", "nothing")


@dataclass
class Verdict:
    category: str  # "misleading_label", "data_loss", "broken_navigation" or "vague_error"
    description: str  # one sentence a site owner can act on


def compare(expected: str, record: dict, control: str) -> Verdict | None:
    """Did the click do what was expected? Return None if it did, or if you cannot tell.

    expected: one of EXPECTATIONS.
    control:  what was clicked, e.g. 'button "Save changes"'.
    record:   {"url": [from, to] or None, "history": int, "storage": [changed key names],
               "requests": [{"method", "path", "status"}], "text_added": [...],
               "text_removed": [...], "alerts": [...], "filled": [...], "emptied": [...]}

    Run the tests:  python -m pytest exercises -q

    Hints, one level at a time (stop reading as soon as you can continue):
      1. Start with "did anything at all happen?" Which keys tell you that? Write it as a helper.
      2. Then one rule per category: what would you EXPECT to see in the record for "saves",
         and what would prove the opposite happened?
      3. A dictionary from expectation to a small function reads better than a long if chain.
      4. When in doubt return None. A false alarm costs more than a miss.
    """
    raise NotImplementedError("compare() is your exercise")


def predicted_findings(db: Session, test_run_id: int) -> list[Finding] | None:
    """Findings from comparing predictions with records, or None while compare() is unwritten."""
    findings = []
    runs = db.scalars(select(PersonaRun.id).where(PersonaRun.test_run_id == test_run_id))
    for run_id in list(runs):
        for step in db.scalars(select(Step).where(Step.persona_run_id == run_id).order_by(Step.idx)):
            signals = step.signals or {}
            expected, record = signals.get("expect"), signals.get("devtools")
            if step.action.get("type") != "click" or expected not in EXPECTATIONS or not record:
                continue
            target = signals.get("target") or {}
            control = f'{target.get("role", "control")} "{target.get("name", "")}"'
            try:
                verdict = compare(expected, record, control)
            except NotImplementedError:
                return None
            if verdict:
                findings.append(Finding(run_id, step.id, norm_page(step.url), verdict.category,
                                        control, verdict.description, control.lower()))
    return findings
