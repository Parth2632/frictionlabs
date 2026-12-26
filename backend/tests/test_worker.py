from sqlalchemy import select
from sqlalchemy.orm import Session

from app import worker
from app.agent.runner import get_or_create_preset
from app.models import Job, PersonaRun, Project, RunStatus, TestRun
from app.personas.presets import PRESETS
from tests.fakes import FakeLLM, give_up


def queue(db, url="http://x/", n=1) -> list[Job]:
    project = Project(name="p", base_url=url, audience_description="a")
    db.add(project)
    db.flush()
    persona = get_or_create_preset(db, PRESETS["first_year_student"])
    jobs = []
    for _ in range(n):
        run = TestRun(project_id=project.id, goal="create an account", model="m",
                      status=RunStatus.queued)
        db.add(run)
        db.flush()
        job = Job(test_run_id=run.id, status=RunStatus.queued,
                  payload={"persona_ids": [persona.id], "max_steps": 6})
        db.add(job)
        jobs.append(job)
    db.flush()
    return jobs


def test_claim_takes_oldest_queued_job_once(db):
    first, second = queue(db, n=2)
    got = worker.claim_job(db)
    assert got.id == first.id and got.status is RunStatus.running and got.attempts == 1
    assert worker.claim_job(db).id == second.id
    assert worker.claim_job(db) is None


def test_two_workers_never_claim_the_same_job(engine):
    """Real concurrency: worker A holds a row lock mid-claim, worker B must skip to the next row."""
    setup = Session(engine)
    jobs = queue(setup, n=2)
    ids = [j.id for j in jobs]
    project_id = setup.get(TestRun, jobs[0].test_run_id).project_id
    setup.commit()
    a, b = Session(engine), Session(engine)
    try:
        locked = a.scalar(select(Job).where(Job.status == RunStatus.queued).order_by(Job.id)
                          .limit(1).with_for_update(skip_locked=True))
        assert locked.id == ids[0]  # A holds the lock (no commit yet)
        claimed = worker.claim_job(b)
        assert claimed.id == ids[1]  # B skipped the locked row instead of waiting or doubling up
    finally:
        a.rollback()
        b.rollback()
        for s in (a, b):
            s.close()
        setup.delete(setup.get(Project, project_id))
        setup.commit()
        setup.close()


def test_stale_running_jobs_are_retried_once_then_failed(db):
    from datetime import UTC, datetime, timedelta

    (job,) = queue(db)
    job.status, job.attempts = RunStatus.running, 1
    job.locked_at = datetime.now(UTC) - timedelta(hours=2)
    db.flush()
    assert worker.requeue_stale_jobs(db, 600) == 1 and job.status is RunStatus.queued
    job.status, job.attempts = RunStatus.running, 2
    job.locked_at = datetime.now(UTC) - timedelta(hours=2)
    db.flush()
    worker.requeue_stale_jobs(db, 600)
    assert job.status is RunStatus.failed
    assert db.get(TestRun, job.test_run_id).status is RunStatus.failed


class _Client:
    def __init__(self, script):
        self.llm = FakeLLM(script)

    async def aclose(self):
        pass

    def __getattr__(self, name):
        return getattr(self.llm, name)


async def test_process_job_runs_the_personas_and_marks_done(db, site_url, agent_settings, monkeypatch):
    (job,) = queue(db, url=site_url + "/signup/")
    monkeypatch.setattr(worker, "LLMClient", lambda settings: _Client([give_up("nope")]))
    claimed = worker.claim_job(db)
    await worker.process_job(db, claimed, agent_settings)
    run = db.get(TestRun, job.test_run_id)
    assert job.status is RunStatus.done and run.status is RunStatus.done
    assert run.started_at and run.finished_at
    assert db.query(PersonaRun).filter_by(test_run_id=run.id).one().outcome.value == "gave_up"


async def test_process_job_marks_run_failed_when_the_model_dies(db, site_url, agent_settings,
                                                                monkeypatch):
    from app.llm.client import ProviderUnavailable

    class Dead(_Client):
        async def complete_structured(self, *a, **k):
            raise ProviderUnavailable("quota")

    (job,) = queue(db, url=site_url + "/signup/")
    monkeypatch.setattr(worker, "LLMClient", lambda settings: Dead([]))
    await worker.process_job(db, worker.claim_job(db), agent_settings)
    assert job.status is RunStatus.failed
    assert db.get(TestRun, job.test_run_id).status is RunStatus.failed


async def test_a_retried_job_does_not_keep_the_crashed_attempts_visits(db, site_url, agent_settings,
                                                                       monkeypatch):
    (job,) = queue(db, url=site_url + "/signup/")
    persona_id = job.payload["persona_ids"][0]
    db.add(PersonaRun(test_run_id=job.test_run_id, persona_id=persona_id))  # left by a dead worker
    db.flush()
    monkeypatch.setattr(worker, "LLMClient", lambda settings: _Client([give_up("nope")]))
    await worker.process_job(db, worker.claim_job(db), agent_settings)
    assert db.query(PersonaRun).filter_by(test_run_id=job.test_run_id).one().outcome is not None


def test_a_beat_marks_only_a_running_job_as_alive(db):
    from datetime import UTC, datetime, timedelta

    (job,) = queue(db)
    old = datetime.now(UTC) - timedelta(hours=1)
    job.status, job.locked_at = RunStatus.running, old
    db.commit()
    worker.beat(db, job.id)
    db.refresh(job)
    assert job.locked_at > old and worker.requeue_stale_jobs(db, 120) == 0

    job.status, job.locked_at = RunStatus.failed, old
    db.commit()
    worker.beat(db, job.id)
    db.refresh(job)
    assert job.locked_at == old


def test_the_signal_continues_while_the_run_blocks_and_stops_with_it(monkeypatch):
    import time
    from contextlib import nullcontext

    beats = []
    monkeypatch.setattr(worker, "beat", lambda db, job_id: beats.append(job_id))
    with worker.alive(7, every=0.02, sessions=lambda: nullcontext()):
        time.sleep(0.3)  # blocks this thread, as slow page work would
    seen = len(beats)
    time.sleep(0.1)
    assert seen >= 3 and len(beats) == seen and set(beats) == {7}


def test_a_dead_run_is_noticed_within_minutes_not_half_an_hour():
    from app.core.config import Settings

    settings = Settings()
    assert settings.stale_job_seconds <= 180
    assert settings.stale_job_seconds >= 4 * settings.heartbeat_seconds
