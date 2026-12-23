import pytest
from alembic import command
from sqlalchemy.exc import IntegrityError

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


def _make_run(db) -> tuple[TestRun, PersonaRun]:
    project = Project(name="demo", base_url="http://x.test", audience_description="students")
    db.add(project)
    db.flush()
    persona = Persona(
        project_id=project.id,
        name="Asha",
        source=PersonaSource.generated,
        traits={"patience": 2, "tech_literacy": "low"},
    )
    run = TestRun(project_id=project.id, goal="buy a laptop", model="m")
    db.add_all([persona, run])
    db.flush()
    pr = PersonaRun(test_run_id=run.id, persona_id=persona.id)
    db.add(pr)
    db.flush()
    return run, pr


def test_full_chain_roundtrip(db):
    run, pr = _make_run(db)
    step = Step(
        persona_run_id=pr.id,
        idx=0,
        url="http://x.test",
        observation_summary="home page",
        action={"type": "click", "id": 3},
        confusion=2,
    )
    db.add(step)
    db.flush()
    fp = FrictionPoint(
        test_run_id=run.id,
        page_url="http://x.test",
        element_desc="icon button",
        category="unlabelled",
        severity=3,
        description="no accessible name",
        evidence_step_ids=[step.id],
    )
    db.add(fp)
    db.flush()
    db.expire_all()

    assert run.status is RunStatus.queued  # column default
    assert pr.outcome is None
    assert db.get(Step, step.id).action == {"type": "click", "id": 3}  # JSONB roundtrip
    assert db.get(FrictionPoint, fp.id).evidence_step_ids == [step.id]  # ARRAY roundtrip
    pr.outcome = PersonaOutcome.gave_up
    db.flush()


def test_confusion_out_of_range_rejected(db):
    _, pr = _make_run(db)
    bad = Step(persona_run_id=pr.id, idx=0, url="u", observation_summary="o", action={})
    bad.confusion = 7
    db.add(bad)
    with pytest.raises(IntegrityError):
        db.flush()


def test_step_index_unique_per_persona_run(db):
    _, pr = _make_run(db)
    for _ in range(2):
        db.add(Step(persona_run_id=pr.id, idx=0, url="u", observation_summary="o", action={}))
    with pytest.raises(IntegrityError):
        db.flush()


def test_one_job_per_run(db):
    run, _ = _make_run(db)
    db.add(Job(test_run_id=run.id))
    db.flush()
    db.add(Job(test_run_id=run.id))
    with pytest.raises(IntegrityError):
        db.flush()


def test_migrations_match_models(engine, alembic_cfg):
    # Fails if someone edits a model but forgets to write a migration.
    command.check(alembic_cfg)
