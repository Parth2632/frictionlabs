"""Starting runs, watching them live (SSE) and reading the finished report."""

import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.runner import spec_of
from app.analysis.report import build_report
from app.core.config import get_settings
from app.db.session import _session_factory, get_db
from app.models import Job, Persona, PersonaRun, Project, RunStatus, Step, TestRun

router = APIRouter(tags=["test-runs"])
STRATEGIES = {"persona_rules", "baseline"}


class TestRunIn(BaseModel):
    __test__ = False
    project_id: int
    goal: str = Field(min_length=3, max_length=500)
    persona_ids: list[int] = Field(max_length=5)
    quick: bool = False  # code checks only, no testers
    strategy: str = "persona_rules"
    max_steps: int | None = Field(default=None, ge=3)
    vision: bool = False  # send screenshots to a multimodal model


class TestRunOut(BaseModel):
    __test__ = False
    id: int
    project_id: int
    goal: str
    status: str
    model: str
    prompt_strategy: str
    total_tokens: int
    personas: list[dict]


def _out(db: Session, run: TestRun) -> TestRunOut:
    rows = db.execute(
        select(PersonaRun, Persona).join(Persona, Persona.id == PersonaRun.persona_id)
        .where(PersonaRun.test_run_id == run.id).order_by(PersonaRun.id)).all()
    # The worker's job holds the step setting; runs started from the command line have no job.
    job = db.scalars(select(Job).where(Job.test_run_id == run.id)).first()
    max_steps = job.payload.get("max_steps") if job else None
    return TestRunOut(
        id=run.id, project_id=run.project_id, goal=run.goal, status=run.status.value,
        model=run.model, prompt_strategy=run.prompt_strategy, total_tokens=run.total_tokens,
        personas=[{"persona_run_id": pr.id, "name": p.name, "steps": pr.steps_count,
                   "step_limit": spec_of(p).step_budget(max_steps) if max_steps else None,
                   "outcome": pr.outcome.value if pr.outcome else None} for pr, p in rows])


@router.post("/test-runs", response_model=TestRunOut, status_code=201)
def create_test_run(body: TestRunIn, db: Session = Depends(get_db)) -> TestRunOut:
    settings = get_settings()
    project = db.get(Project, body.project_id)
    if project is None:
        raise HTTPException(404, "project not found")
    if not body.quick and not body.persona_ids:
        raise HTTPException(422, "choose at least one persona, or ask for a quick check")
    if body.quick and body.persona_ids:
        raise HTTPException(422, "a quick check takes no personas")
    if body.strategy not in STRATEGIES:
        raise HTTPException(422, f"strategy must be one of {sorted(STRATEGIES)}")
    personas = list(db.scalars(select(Persona).where(Persona.id.in_(body.persona_ids))))
    if len(personas) != len(set(body.persona_ids)):
        raise HTTPException(422, "unknown persona id")
    if any(p.project_id not in (None, project.id) for p in personas):
        raise HTTPException(422, "a persona belongs to a different project")
    # The model name is filled in by the worker, which is the one that picks the provider.
    run = TestRun(project_id=project.id, goal=body.goal, model=settings.active_model,
                  prompt_strategy=body.strategy, status=RunStatus.queued)
    db.add(run)
    db.flush()
    max_steps = min(body.max_steps or settings.max_steps_per_persona, settings.max_steps_per_persona)
    db.add(Job(test_run_id=run.id, status=RunStatus.queued,
               payload={"persona_ids": body.persona_ids, "max_steps": max_steps,
                        "vision": body.vision, **({"quick": True} if body.quick else {})}))
    db.commit()
    return _out(db, run)


@router.get("/test-runs")
def list_test_runs(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(select(TestRun, Project).join(Project, Project.id == TestRun.project_id)
                      .order_by(TestRun.id.desc()).limit(20)).all()
    return [{"id": r.id, "goal": r.goal, "url": p.base_url, "status": r.status.value,
             "model": r.model, "created_at": r.created_at.isoformat()} for r, p in rows]


def _run(db: Session, test_run_id: int) -> TestRun:
    run = db.get(TestRun, test_run_id)
    if run is None:
        raise HTTPException(404, "test run not found")
    return run


@router.get("/test-runs/{test_run_id}", response_model=TestRunOut)
def get_test_run(test_run_id: int, db: Session = Depends(get_db)) -> TestRunOut:
    return _out(db, _run(db, test_run_id))


@router.get("/test-runs/{test_run_id}/report")
def get_report(test_run_id: int, db: Session = Depends(get_db)) -> dict:
    _run(db, test_run_id)
    return build_report(db, test_run_id)


def _poll(test_run_id: int, after_step_id: int) -> tuple[list[dict], str, list[dict]]:
    """New steps since `after_step_id`, the run status, and each persona's progress."""
    with _session_factory()() as db:
        run = db.get(TestRun, test_run_id)
        rows = db.execute(
            select(Step, PersonaRun, Persona).join(PersonaRun, PersonaRun.id == Step.persona_run_id)
            .join(Persona, Persona.id == PersonaRun.persona_id)
            .where(PersonaRun.test_run_id == test_run_id, Step.id > after_step_id)
            .order_by(Step.id)).all()
        steps = [{
            "id": s.id, "persona": p.name, "persona_run_id": pr.id, "step": s.idx + 1, "url": s.url,
            "intent": s.intent, "action": s.action, "outcome": s.outcome, "confusion": s.confusion,
            "screenshot_url": f"/steps/{s.id}/screenshot" if s.screenshot_path else None,
        } for s, pr, p in rows]
        return steps, run.status.value, _out(db, run).personas


async def _events(test_run_id: int):
    last_id, last_progress = 0, None
    while True:
        steps, status, personas = await asyncio.to_thread(_poll, test_run_id, last_id)
        for s in steps:
            last_id = s["id"]
            yield f"event: step\ndata: {json.dumps(s)}\n\n"
        if personas != last_progress:
            last_progress = personas
            yield f"event: progress\ndata: {json.dumps({'status': status, 'personas': personas})}\n\n"
        if status in ("done", "failed") and not steps:
            yield f"event: end\ndata: {json.dumps({'status': status})}\n\n"
            return
        yield ": keep-alive\n\n"
        await asyncio.sleep(1.0)


@router.get("/test-runs/{test_run_id}/stream")
async def stream(test_run_id: int, db: Session = Depends(get_db)) -> StreamingResponse:
    _run(db, test_run_id)
    return StreamingResponse(_events(test_run_id), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/steps/{step_id}/screenshot")
def screenshot(step_id: int, db: Session = Depends(get_db)) -> FileResponse:
    step = db.get(Step, step_id)
    if step is None or not step.screenshot_path:
        raise HTTPException(404, "no screenshot")
    path = Path(step.screenshot_path).resolve()
    root = Path(get_settings().screenshot_dir).resolve()
    # Only ever serve files under the screenshot directory, whatever the DB row says.
    if root not in path.parents or not path.is_file():
        raise HTTPException(404, "no screenshot")
    return FileResponse(path)
