"""Build the audience-aware report for one test run (a plain dict, so the API, the CLI and the
dashboard all render the same data) and a Markdown rendering of it."""

from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.aggregator import (
    FAKE_AFFORDANCE,
    LOW_CONTRAST,
    MISLEADING,
    OBSCURED,
    norm_page,
    unnamed_finding,
)
from app.analysis.fixes import suggested_fix
from app.models import (
    FrictionPoint,
    Job,
    Persona,
    PersonaOutcome,
    PersonaRun,
    Project,
    Step,
    TestRun,
)


def _shot_url(step: Step) -> str | None:
    """Screenshots are served by the API, never by file path (the path is a server detail)."""
    return f"/steps/{step.id}/screenshot" if step.screenshot_path else None


_TRAITS = ("tech_literacy", "reading_style", "accessibility_needs", "language_comfort")


def _trait_note(hitters: list[dict], everyone: list[dict]) -> str:
    """Which persona traits do the people who hit an issue share, that not everyone shares?
    This is what makes the report 'audience-aware' rather than a flat bug list."""
    if not hitters or len(hitters) == len(everyone):
        return "Affected every persona." if hitters and len(everyone) > 1 else ""
    shared = []
    for t in _TRAITS:
        values = {h["traits"].get(t) for h in hitters}
        all_values = {p["traits"].get(t) for p in everyone}
        if len(values) == 1 and len(all_values) > 1:
            shared.append(f"{t.replace('_', ' ')} = {values.pop().replace('_', ' ')}")
    return (("Affected personas share: " + " and ".join(shared) + " (a hint from a small sample).")
            if shared else "")


# Findings in these categories come from a model reading the trace or a screenshot, not from a
# rule over what actually happened. They are wrong more often, so the report says so.
_MODEL_JUDGED = {MISLEADING, LOW_CONTRAST, FAKE_AFFORDANCE, OBSCURED}


def _judged_by_model(category: str, evidence: list[dict], description: str = "") -> bool:
    if description.startswith("Page check:"):  # axe-core measured it
        return False
    # A click that the browser saw land on something else is proof, not opinion.
    if category == OBSCURED and any("covered by" in e["outcome"] for e in evidence):
        return False
    return category in _MODEL_JUDGED


def _found_by(f: dict, total: int) -> str:
    """Who saw it. The prober and the page checks have no persona behind them."""
    if not f["persona_hits"]:
        return ("Found by a page check" if f["description"].startswith("Page check:")
                else "Found by the prober")
    note = f". {f['audience_note']}" if f["audience_note"] else ""
    return f"Hit by {f['persona_hits']} of {total}:** {', '.join(f['personas'])}{note}"


def stuck_note(steps: list) -> str:
    """One sentence on where an unfinished persona ended up: the page, and what it kept doing."""
    if not steps:
        return "Stopped before taking a step."
    page = norm_page(steps[-1].url)
    done: Counter = Counter()
    for s in steps:
        kind = s.action.get("type")
        name = ((s.signals or {}).get("target") or {}).get("name")
        if norm_page(s.url) == page and kind in ("click", "type") and name:
            done[(kind, name)] += 1
    if not done:
        return f"Stopped on {page}."
    (kind, name), times = done.most_common(1)[0]
    verb = "clicking" if kind == "click" else "typing into"
    if times < 2:
        return f"Stopped on {page}."
    return f'Stopped on {page} after {verb} "{name}" {times} times.'


def box_for(element: str, boxes: list[dict]) -> list[float] | None:
    """Where the finding's control is on a screenshot, or None when that is not certain."""
    if "with no accessible name" in element:  # any quoted words are a neighbour's, not its own
        found = [b for b in boxes if not b["name"] and element == unnamed_finding(b)[0]]
    else:
        found = [b for b in boxes if b["name"] and f'"{b["name"]}"' in element]
        found = [b for b in found if b["role"] in element] or found
    return found[0]["box"] if len(found) == 1 else None


def covered_pages(urls: list[str]) -> list[str]:
    """The pages that were looked at, once each. Paths only: query strings can hold private data."""
    return list(dict.fromkeys(norm_page(u) for u in urls if u.startswith("http")))


def build_report(db: Session, test_run_id: int) -> dict:
    run = db.get(TestRun, test_run_id)
    project = db.get(Project, run.project_id)
    persona_runs = list(db.scalars(
        select(PersonaRun).where(PersonaRun.test_run_id == test_run_id).order_by(PersonaRun.id)))
    personas = {p.id: p for p in db.scalars(
        select(Persona).where(Persona.id.in_([r.persona_id for r in persona_runs])))}

    steps_by_run: dict[int, list[Step]] = {}
    step_index: dict[int, tuple[PersonaRun, Step]] = {}
    for pr in persona_runs:
        steps = list(db.scalars(select(Step).where(Step.persona_run_id == pr.id).order_by(Step.idx)))
        steps_by_run[pr.id] = steps
        for s in steps:
            step_index[s.id] = (pr, s)

    persona_rows = [{
        "persona_run_id": pr.id, "name": personas[pr.persona_id].name,
        "source": personas[pr.persona_id].source.value, "traits": personas[pr.persona_id].traits,
        "outcome": pr.outcome.value if pr.outcome else None, "steps": pr.steps_count,
        "tokens": pr.tokens,
        "stuck_note": None if pr.outcome == PersonaOutcome.completed or pr.outcome is None
        else stuck_note(steps_by_run[pr.id]),
    } for pr in persona_runs]
    by_run = {row["persona_run_id"]: row for row in persona_rows}

    points = list(db.scalars(select(FrictionPoint).where(FrictionPoint.test_run_id == test_run_id)))
    points.sort(key=lambda p: (-p.severity, -p.persona_hits, p.id))
    friction = []
    for p in points:
        evidence, hitters = [], []
        for sid in p.evidence_step_ids:
            pr, s = step_index[sid]
            hitters.append(by_run[pr.id])
            evidence.append({
                "step_id": s.id, "persona": by_run[pr.id]["name"], "step_number": s.idx + 1,
                "url": s.url, "action": s.action, "outcome": s.outcome,
                "screenshot_path": s.screenshot_path, "screenshot_url": _shot_url(s),
                "box": box_for(p.element_desc, (s.signals or {}).get("boxes", [])),
            })
        friction.append({
            "id": p.id, "page": p.page_url, "element": p.element_desc, "category": p.category,
            "severity": p.severity, "description": p.description, "persona_hits": p.persona_hits,
            "personas": [h["name"] for h in hitters],
            "audience_note": _trait_note(hitters, persona_rows), "evidence": evidence,
            "judged_by_model": _judged_by_model(p.category, evidence, p.description),
            "fix": suggested_fix(p.category, p.description), "replay": p.replay,
        })

    n = len(persona_rows)
    completed = sum(1 for r in persona_rows if r["outcome"] == "completed")
    # A quick check has no steps, so its pages are noted on its job.
    job = db.scalar(select(Job).where(Job.test_run_id == test_run_id))
    visited = [s.url for steps in steps_by_run.values() for s in steps]
    coverage = {"pages": covered_pages(visited) or ((job and job.payload) or {}).get("pages", []),
                "steps": sum(r["steps"] or 0 for r in persona_rows)}
    return {
        "coverage": coverage,
        "test_run_id": run.id, "goal": run.goal, "url": project.base_url, "model": run.model,
        "strategy": run.prompt_strategy, "status": run.status.value,
        "total_tokens": run.total_tokens, "cost_usd": float(run.cost_usd),
        "summary": {
            "personas": n, "completed": completed,
            "completion_rate": round(completed / n, 2) if n else 0.0,
            "avg_steps": round(sum(r["steps"] for r in persona_rows) / n, 1) if n else 0.0,
            "friction_points": len(friction),
            "by_severity": {s: sum(1 for f in friction if f["severity"] == s) for s in (4, 3, 2, 1)},
        },
        "personas": persona_rows, "friction": friction,
        "timeline": {by_run[pid]["name"]: [{
            "step_id": s.id, "step": s.idx + 1, "url": s.url, "intent": s.intent, "action": s.action,
            "outcome": s.outcome, "confusion": s.confusion, "confusion_reason": s.confusion_reason,
            "screenshot_path": s.screenshot_path, "screenshot_url": _shot_url(s),
        } for s in steps] for pid, steps in steps_by_run.items()},
    }


_OUTCOME_TEXT = {"budget_exceeded": "ran out of steps", "gave_up": "gave up"}
_SEV = {4: "BLOCKER", 3: "MAJOR", 2: "MINOR", 1: "COSMETIC"}


def _proof(replay: str | None) -> str:
    """The same words as the badge in the web report."""
    if replay == "checked":
        return "Checked again on a fresh page"
    return f"Replayed {replay}" if replay and not replay.startswith("0/") else "Unconfirmed"


def render_markdown(r: dict) -> str:
    s = r["summary"]
    out = [f"# Friction report: {r['url']}", "", f"**Goal:** {r['goal']}",
           f"**Model:** {r['model']}  |  **Strategy:** {r['strategy']}  |  "
           f"**Tokens:** {r['total_tokens']}", "",
           f"{s['completed']}/{s['personas']} personas completed the goal "
           f"({s['completion_rate']:.0%}), average {s['avg_steps']} steps. "
           f"{s['friction_points']} friction points found.", "", "## Personas", ""]
    out += [f"- **{p['name']}**: {_OUTCOME_TEXT.get(p['outcome'], p['outcome'])} "
            f"after {p['steps']} steps "
            f"(tech literacy {p['traits']['tech_literacy']}, patience {p['traits']['patience']}, "
            f"{p['traits']['accessibility_needs'].replace('_', ' ')} access)"
            + (f". {p['stuck_note']}" if p.get("stuck_note") else "") for p in r["personas"]]
    out += ["", "## Friction points (worst first)", ""]
    for i, f in enumerate(r["friction"], 1):
        out += [f"### {i}. [{_SEV[f['severity']]}] {f['category'].replace('_', ' ')} on `{f['page']}`",
                f"- **Where:** {f['element']}", f"- **What:** {f['description']}",
                f"- **Proof:** {_proof(f.get('replay'))}",
                *([f"- **Suggested fix:** {f['fix']}"] if f.get("fix") else []),
                *(["- **Check this:** judged by the model, not proven by a rule."]
                  if f.get("judged_by_model") else []),
                f"- **{_found_by(f, s['personas'])}" + ("" if f["persona_hits"] else "**")]
        for e in f["evidence"][:3]:
            out.append(f"- Evidence: {e['persona']}, step {e['step_number']} "
                       f"({e['action'].get('type')}): {e['outcome']}"
                       + (f"  `{e['screenshot_path']}`" if e["screenshot_path"] else ""))
        out.append("")
    return "\n".join(out)
