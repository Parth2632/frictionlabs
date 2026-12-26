"""Runs personas on a site and records everything in Postgres.

This is the glue between the (database-free) graph and the tables:
  create_test_run  -> project + test_run rows
  run_persona      -> one persona_run row, one `steps` row per step, final outcome
  finish_test_run  -> totals and status
  run_test         -> all of the above for several personas, then friction aggregation
Personas run one after another, not in parallel: the free LLM tier is rate-limited, and a
single browser at a time also keeps us polite to the site under test.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.browser import BrowserSession
from app.agent.graph import AgentDeps, StepRecord, build_graph
from app.agent.memory import Memory
from app.agent.pagecheck import page_checks
from app.agent.perception import perceive
from app.agent.prober import probe
from app.agent.quick import crawl
from app.agent.recheck import CHECKED, proof_of
from app.agent.replay import may_replay, replay
from app.core.config import Settings
from app.core.redact import real_url
from app.llm.client import LLMClient
from app.models import (
    FrictionPoint,
    Job,
    Persona,
    PersonaOutcome,
    PersonaRun,
    PersonaSource,
    Project,
    RunStatus,
    Step,
    TestRun,
)
from app.schemas.persona import PersonaSpec, PersonaTraits

_OUTCOME = {
    "done": PersonaOutcome.completed,
    "give_up": PersonaOutcome.gave_up,
    "blocked": PersonaOutcome.blocked,
    "budget_exceeded": PersonaOutcome.budget_exceeded,
}


@dataclass
class RunResult:
    test_run_id: int
    persona_run_id: int
    persona_name: str
    outcome: PersonaOutcome
    reason: str
    steps: int
    tokens: int
    final_url: str
    final_text: str  # visible text of the last page, used to check a goal's success condition


def spec_of(persona: Persona) -> PersonaSpec:
    return PersonaSpec(name=persona.name, traits=PersonaTraits(**persona.traits))


def get_or_create_project(
    db: Session, url: str, goal: str, name: str | None = None, audience: str | None = None
) -> Project:
    project = db.scalar(select(Project).where(Project.base_url == url))
    if project is None:
        project = Project(
            name=name or urlsplit(url).netloc,
            base_url=url,
            audience_description=audience or f"(CLI run) {goal}",
        )
        db.add(project)
        db.flush()
    return project


def get_or_create_preset(db: Session, spec: PersonaSpec) -> Persona:
    persona = db.scalar(
        select(Persona).where(
            Persona.name == spec.name,
            Persona.source == PersonaSource.preset,
            Persona.project_id.is_(None),
        )
    )
    if persona is None:
        persona = Persona(
            name=spec.name, source=PersonaSource.preset, traits=spec.traits.model_dump()
        )
        db.add(persona)
        db.flush()
    return persona


def save_generated(db: Session, project: Project, specs: list[PersonaSpec]) -> list[Persona]:
    rows = [
        Persona(
            project_id=project.id,
            name=s.name,
            source=PersonaSource.generated,
            traits=s.traits.model_dump(),
        )
        for s in specs
    ]
    db.add_all(rows)
    db.flush()
    return rows


def create_test_run(
    db: Session, project: Project, goal: str, llm: LLMClient, strategy: str = "persona_rules"
) -> TestRun:
    test_run = TestRun(
        project_id=project.id,
        goal=goal,
        model=llm.primary_model,
        prompt_strategy=strategy,
        status=RunStatus.running,
        started_at=datetime.now(UTC),
    )
    db.add(test_run)
    db.commit()
    return test_run


def finish_test_run(db: Session, test_run: TestRun, status: RunStatus = RunStatus.done) -> None:
    runs = db.scalars(select(PersonaRun).where(PersonaRun.test_run_id == test_run.id)).all()
    test_run.total_tokens = sum(r.tokens for r in runs)
    test_run.status = status
    test_run.finished_at = datetime.now(UTC)
    db.commit()


async def replay_verdicts(db: Session, settings: Settings, test_run_id: int, url: str) -> list:
    """Replay each persona's steps once and give every finding of the run its verdict."""
    from app.analysis.replay_check import best, judge, tally

    originals, replays, run_of = {}, {}, {}
    for run_id in db.scalars(select(PersonaRun.id).where(PersonaRun.test_run_id == test_run_id)):
        steps = list(db.scalars(select(Step).where(Step.persona_run_id == run_id)
                                .order_by(Step.idx)))
        originals[run_id], replays[run_id] = steps, await replay(steps, url, settings)
        run_of.update({s.id: run_id for s in steps})
    results = []
    for point in db.scalars(select(FrictionPoint).where(FrictionPoint.test_run_id == test_run_id)):
        verdicts = [judge(originals[run_of[i]], replays[run_of[i]], i, point.page_url,
                          point.category)
                    for i in point.evidence_step_ids or [] if i in run_of]
        point.replay = tally(verdicts)
        results.append((point, best(verdicts)))
    return results


async def replay_findings(db: Session, settings: Settings, test_run: TestRun, url: str) -> None:
    """Drop what does not happen again; the rest keep a count of the replays that saw it."""
    from app.analysis.replay_check import DROPPED

    for point, verdict in await replay_verdicts(db, settings, test_run.id, url):
        if verdict == DROPPED:
            db.delete(point)
    db.commit()


async def recheck_points(db: Session, settings: Settings, test_run: TestRun, url: str) -> None:
    """Mark what a fresh, untouched load of the page still shows. Read-only, so any site."""
    points = [p for p in db.scalars(
        select(FrictionPoint).where(FrictionPoint.test_run_id == test_run.id))
        if not p.replay or p.replay.startswith("0/")]
    pages = []
    for p in points:  # the recorded address keeps what the short page name drops
        step = db.get(Step, p.evidence_step_ids[0]) if p.evidence_step_ids else None
        pages.append((p.category, real_url(step.url) if step else urljoin(url, p.page_url), p.element_desc))
    for point, proof in zip(points, await proof_of(
            pages, allow_private=settings.allow_private_targets), strict=True):
        point.replay = proof or point.replay
    db.commit()


def _pages_seen(db: Session, test_run: TestRun) -> list[str]:
    query = (select(Step.url).join(PersonaRun, PersonaRun.id == Step.persona_run_id)
             .where(PersonaRun.test_run_id == test_run.id).order_by(Step.id))
    return [real_url(url).split("#")[0] for url in db.scalars(query)]


async def add_page_checks(db: Session, settings: Settings, test_run: TestRun,
                          pages: list[str] | None = None) -> None:
    """axe-core on the pages reached. Definite violations only, so they are proved."""
    from app.analysis.aggregator import BASE_SEVERITY

    found = await page_checks(pages or _pages_seen(db, test_run),
                              allow_private=settings.allow_private_targets,
                              safe_hosts=settings.replay_safe_hosts)
    db.add_all([FrictionPoint(
        test_run_id=test_run.id, page_url=f["page"], element_desc=f["element"],
        category=f["category"], description=f["description"], persona_hits=0,
        severity=BASE_SEVERITY[f["category"]], evidence_step_ids=[], replay=CHECKED,
    ) for f in found])
    db.commit()


async def add_probe_findings(db: Session, settings: Settings, test_run: TestRun,
                             pages: list[str] | None = None) -> None:
    """Probe the pages the personas reached. Kept apart from persona findings: no persona did
    any of it, so these count no personas and say "Found by probe"."""
    from app.analysis.aggregator import BASE_SEVERITY
    from app.analysis.probe_checks import probe_findings

    records = await probe(pages or _pages_seen(db, test_run), allow_private=settings.allow_private_targets,
                          safe_hosts=settings.replay_safe_hosts)
    seen = list(db.scalars(
        select(FrictionPoint).where(FrictionPoint.test_run_id == test_run.id)))
    db.add_all([FrictionPoint(
        test_run_id=test_run.id, page_url=f["page"], element_desc=f["element"],
        category=f["category"], description=f["description"], persona_hits=0,
        severity=BASE_SEVERITY.get(f["category"], 2), evidence_step_ids=[],
    ) for f in probe_findings(
        records, already=[p.description for p in seen],
        reported=[(p.page_url, p.category, p.element_desc) for p in seen])])
    db.commit()
# Actions that change the page, so whose result somebody still has to look at.
_ACTS = ("click", "type", "fill_form", "go_back")


async def record_last_page(deps: AgentDeps, state: dict) -> None:
    """Each step records the page BEFORE acting, so when the run ends nothing has read what the
    last action led to: its error message would go unseen. Look once more and store it as a
    closing entry. It is not a step: no model call, and it does not count against anyone."""
    decision = state.get("decision")
    if state.get("done_reason") == "blocked" or decision is None or decision.action.type not in _ACTS:
        return
    started = time.monotonic()
    obs = await perceive(deps.page)
    shot = None
    if deps.screenshot_dir is not None:
        path = deps.screenshot_dir / f"{state['step_count']:03d}.png"
        await deps.page.screenshot(path=str(path))
        shot = str(path)
    deps.save_step(StepRecord(
        idx=state["step_count"], url=obs.url, observation_summary=obs.summary(), subgoal=None,
        intent=None, action={"type": "end"}, outcome="ok: where the visit ended", confusion=0,
        confusion_reason=None, screenshot_path=shot, tokens=0,
        latency_ms=int((time.monotonic() - started) * 1000),
        signals=obs.signals() | {"errors": deps.drain_errors()},
    ))


async def run_persona(
    db: Session,
    llm: LLMClient,
    settings: Settings,
    test_run: TestRun,
    persona: Persona,
    *,
    url: str,
    strategy: str = "persona_rules",
    headless: bool = True,
    max_steps: int | None = None,
    on_step: Callable[[StepRecord], None] | None = None,
    vision: bool = False,
) -> RunResult:
    spec = spec_of(persona)
    persona_run = PersonaRun(test_run_id=test_run.id, persona_id=persona.id)
    db.add(persona_run)
    db.commit()

    def save_step(rec: StepRecord) -> None:
        db.add(Step(persona_run_id=persona_run.id, **rec.__dict__))
        db.commit()

    def record_step(rec: StepRecord) -> None:
        # Commit per step so progress is visible to other processes while the run is live
        # (Phase 6's SSE stream reads these rows).
        persona_run.steps_count = rec.idx + 1
        save_step(rec)
        if on_step:
            on_step(rec)

    step_budget = spec.step_budget(max_steps or settings.max_steps_per_persona)
    deps = AgentDeps(
        page=None,  # type: ignore[arg-type]  # set once the browser is open, just below
        llm=llm,
        settings=settings,
        spec=spec,
        goal=test_run.goal,
        strategy=strategy,
        vision=vision,
        step_budget=step_budget,
        record_step=record_step,
        save_step=save_step,
        screenshot_dir=Path(settings.screenshot_dir) / str(test_run.id) / str(persona_run.id),
        started=time.monotonic(),
    )

    # A fresh, isolated browser per persona; phone personas get a phone-sized touch screen.
    async with BrowserSession(headless=headless, device=spec.traits.device,
                              allow_private=settings.allow_private_targets,
                              safe_hosts=settings.replay_safe_hosts) as browser:
        deps.page = browser.page
        deps.take_held = browser.take_held
        deps.drain_errors = browser.errors.drain
        deps.recorder = browser.errors
        await browser.open(url)
        graph = build_graph(deps)
        state = await graph.ainvoke(
            {
                "subgoals": [],
                "memory": Memory(),
                "step_count": 0,
                "tokens": 0,
                "cycle_tokens": 0,
                "replans": 0,
                "overlays": 0,
                "done_reason": None,
            },
            # Each step is up to 5 graph nodes; LangGraph's default limit (25) would cut a run short.
            {"recursion_limit": step_budget * 5 + 20},
        )
        await record_last_page(deps, state)
        final_url = browser.page.url
        final_text = await browser.page.inner_text("body")

    outcome = _OUTCOME[state["done_reason"]]
    persona_run.outcome = outcome
    persona_run.tokens = state["tokens"]
    db.commit()
    return RunResult(
        test_run_id=test_run.id,
        persona_run_id=persona_run.id,
        persona_name=persona.name,
        outcome=outcome,
        reason=state.get("final_reason", ""),
        steps=state["step_count"],
        tokens=state["tokens"],
        final_url=final_url,
        final_text=final_text,
    )


async def run_test(
    db: Session,
    llm: LLMClient,
    settings: Settings,
    project: Project,
    personas: list[Persona],
    *,
    url: str,
    goal: str,
    strategy: str = "persona_rules",
    headless: bool = True,
    max_steps: int | None = None,
    on_step: Callable[[StepRecord], None] | None = None,
    on_persona_done: Callable[[RunResult], None] | None = None,
    use_analyst: bool = False,
    test_run: TestRun | None = None,
    vision: bool = False,
) -> tuple[TestRun, list[RunResult]]:
    """All personas on one site, then friction aggregation. A persona that crashes marks the
    whole run failed (and re-raises): partial reports would silently skew persona_hits."""
    from app.analysis.aggregator import aggregate  # local imports: analysis depends on models only
    from app.analysis.analyst import llm_findings
    from app.analysis.compare import predicted_findings

    if test_run is None:
        test_run = create_test_run(db, project, goal, llm, strategy)
    else:  # queued by the API: the worker picks it up and starts it now
        test_run.status = RunStatus.running
        test_run.started_at = datetime.now(UTC)
        test_run.model = llm.primary_model
        db.commit()
    results: list[RunResult] = []
    try:
        for persona in personas:
            result = await run_persona(
                db, llm, settings, test_run, persona, url=url, strategy=strategy,
                headless=headless, max_steps=max_steps, on_step=on_step, vision=vision,
            )
            results.append(result)
            if on_persona_done:
                on_persona_done(result)
        # Predict-then-compare replaced the free-form analyst, the main source of false alarms.
        extra = predicted_findings(db, test_run.id)
        if use_analyst:
            extra += await llm_findings(db, llm, test_run.id)
        aggregate(db, test_run.id, extra=extra)
        if settings.replay_findings and may_replay(url, settings.replay_safe_hosts):
            await replay_findings(db, settings, test_run, url)
        if settings.probe_pages:
            await add_probe_findings(db, settings, test_run)
        if settings.recheck_findings:
            await recheck_points(db, settings, test_run, url)
        if settings.page_checks:
            await add_page_checks(db, settings, test_run)
    except BaseException:
        finish_test_run(db, test_run, RunStatus.failed)
        raise
    finish_test_run(db, test_run)
    return test_run, results


async def run_quick(db: Session, settings: Settings, test_run: TestRun, url: str) -> None:
    """The code checks alone: no tester, no model."""
    from app.analysis.aggregator import BASE_SEVERITY
    from app.analysis.report import covered_pages

    pages, found = await crawl(url, settings)
    job = db.scalar(select(Job).where(Job.test_run_id == test_run.id))
    if job:  # the report says what was looked at
        job.payload = {**(job.payload or {}), "pages": covered_pages(pages)}
    db.add_all([FrictionPoint(
        test_run_id=test_run.id, page_url=f["page"], element_desc=f["element"],
        category=f["category"], description=f["description"], persona_hits=0,
        severity=BASE_SEVERITY[f["category"]], evidence_step_ids=[], replay=CHECKED,
    ) for f in found])
    db.commit()
    await add_page_checks(db, settings, test_run, pages)
    await add_probe_findings(db, settings, test_run, pages)
    finish_test_run(db, test_run)
