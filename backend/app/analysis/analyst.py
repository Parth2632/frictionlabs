"""Optional LLM pass for the one family of issues rules cannot see: labels that lie."""

import re

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent import prompts
from app.analysis.aggregator import MISLEADING, Finding, norm_page
from app.llm.client import LLMClient, LLMError
from app.models import PersonaRun, Step

MAX_TRACE_LINES = 70  # keeps the prompt inside the free tier's tokens-per-minute budget


class AnalystFinding(BaseModel):
    persona: int
    step: int
    element: str
    description: str


class AnalystOutput(BaseModel):
    findings: list[AnalystFinding] = []


def _describe(step: Step) -> str:
    tgt = (step.signals or {}).get("target") or {}
    a = step.action
    what = a.get("type", "?")
    if tgt.get("name") or tgt.get("role"):
        what += f' {tgt.get("role", "")} "{tgt.get("name", "")}"'
    if a.get("type") == "type":
        what += f' text "{a.get("text", "")[:20]}"'
    return what


_NOT_PROMISING = {"textbox", "searchbox", "combobox", "listbox", "disclosure", "summary", "tab"}


def _without_ids(text: str) -> str:
    """Models quote the agent's internal element numbers ("Clicked [6]"); they mean nothing
    to a person reading the report."""
    return re.sub(r"\s*\[\d+\]", " the control", text)


async def llm_findings(db: Session, llm: LLMClient, test_run_id: int) -> list[Finding]:
    runs = list(db.scalars(select(PersonaRun).where(PersonaRun.test_run_id == test_run_id)
                           .order_by(PersonaRun.id)))
    lines: list[str] = []
    seen_after: set[tuple[int, int]] = set()
    index: dict[tuple[int, int], tuple[int, Step]] = {}  # (persona no, step no) -> step
    for p_no, run in enumerate(runs, start=1):
        steps = list(db.scalars(select(Step).where(Step.persona_run_id == run.id).order_by(Step.idx)))
        for i, s in enumerate(steps):
            if s.action.get("type") in ("scroll", "wait", "done", "give_up", "blocked"):
                continue
            after = ((steps[i + 1].signals or {}).get("text_excerpt", "") if i + 1 < len(steps)
                     else "")
            lines.append(f"P{p_no} step {s.idx + 1} | {norm_page(s.url)} | {_describe(s)} | "
                         f'{s.outcome[:40]} | next page text: "{after[:160]}"')
            index[(p_no, s.idx + 1)] = (run.id, s)
            if after.strip():
                seen_after.add((p_no, s.idx + 1))
    if not lines:
        return []
    messages = [
        {"role": "system", "content": prompts.load("analyst_v1")},
        {"role": "user", "content": "\n".join(lines[:MAX_TRACE_LINES])},
    ]
    try:
        out, _calls = await llm.complete_structured(messages, AnalystOutput,
                                                    temperature=0.1, max_tokens=1500)
    except LLMError:
        return []  # the analyst is a bonus: a failed pass must never fail the whole run
    # Steps that were followed by a page with readable text.
    followed = {(run_id, s.idx) for (p, n), (run_id, s) in index.items()
                if (p, n) in seen_after}
    findings = []
    for f in out.findings:
        hit = index.get((f.persona, f.step))
        if hit is None:  # cites a step that does not exist: a hallucination, drop it
            continue
        run_id, step = hit
        # Typing into a box, opening an expander or choosing from a dropdown cannot "contradict
        # its label": a text box not being echoed back, or hidden text not being in the page
        # excerpt, is not a bug. Only controls that promise an outcome qualify.
        # With no page seen afterwards there is nothing for the label to contradict.
        if (run_id, step.idx) not in followed:
            continue
        role = ((step.signals or {}).get("target") or {}).get("role", "")
        if step.action.get("type") == "type" or role in _NOT_PROMISING:
            continue
        findings.append(Finding(run_id, step.id, norm_page(step.url), MISLEADING, f.element,
                                _without_ids(f.description), f.element.lower()))
    return findings
