"""Background worker: takes queued test runs off the Postgres `jobs` table and runs them.

    python -m app.worker

Why a table and not Redis/Celery: Postgres is already here, and `SELECT ... FOR UPDATE SKIP
LOCKED` lets any number of workers pull jobs without two of them taking the same one.
"""

import asyncio
import logging
import threading
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.agent.runner import finish_test_run, run_quick, run_test
from app.core.config import Settings, get_settings
from app.db.session import _session_factory
from app.llm.client import LLMClient
from app.models import FrictionPoint, Job, Persona, PersonaRun, Project, RunStatus, TestRun

log = logging.getLogger("frictionlabs.worker")
MAX_ATTEMPTS = 2


def claim_job(db: Session) -> Job | None:
    """Atomically take the oldest queued job. Rows locked by another worker are skipped."""
    job = db.scalar(
        select(Job).where(Job.status == RunStatus.queued).order_by(Job.id)
        .limit(1).with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = RunStatus.running
    job.locked_at = datetime.now(UTC)
    job.attempts += 1
    db.commit()  # commit releases the row lock; status=running now keeps others away
    return job


def beat(db: Session, job_id: int) -> None:
    """Says this job's worker is still alive. locked_at is the time of the last such signal."""
    db.execute(update(Job).where(Job.id == job_id, Job.status == RunStatus.running)
               .values(locked_at=datetime.now(UTC)))
    db.commit()


@contextmanager
def alive(job_id: int, every: float, sessions=None):
    """Beats from a thread of its own, so slow work on the event loop cannot silence it."""
    stop = threading.Event()

    def signal() -> None:
        while not stop.wait(every):
            try:
                with (sessions or _session_factory())() as db:
                    beat(db, job_id)
            except Exception:  # a database hiccup must not end the run; the next beat retries
                log.warning("could not signal that job %s is alive", job_id, exc_info=True)

    thread = threading.Thread(target=signal, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()


def requeue_stale_jobs(db: Session, older_than_seconds: int) -> int:
    """A worker that died mid-run leaves its job 'running' forever. Retry it once, then fail it."""
    cutoff = datetime.now(UTC) - timedelta(seconds=older_than_seconds)
    stale = db.scalars(select(Job).where(Job.status == RunStatus.running, Job.locked_at < cutoff)
                       .with_for_update(skip_locked=True)).all()
    for job in stale:
        if job.attempts < MAX_ATTEMPTS:
            job.status = RunStatus.queued
        else:
            job.status = RunStatus.failed
            tr = db.get(TestRun, job.test_run_id)
            tr.status = RunStatus.failed
    db.commit()
    return len(stale)


async def process_job(db: Session, job: Job, settings: Settings) -> None:
    test_run = db.get(TestRun, job.test_run_id)
    project = db.get(Project, test_run.project_id)
    payload = job.payload or {}
    personas = [db.get(Persona, pid) for pid in payload.get("persona_ids", [])]
    # A retry starts over: visits left by a worker that died would be counted a second time.
    db.execute(delete(PersonaRun).where(PersonaRun.test_run_id == test_run.id))
    # Findings of a quick run have no visit to go with them, so they are cleared here too.
    db.execute(delete(FrictionPoint).where(FrictionPoint.test_run_id == test_run.id))
    db.commit()
    llm = LLMClient(settings)
    try:
        with alive(job.id, settings.heartbeat_seconds):
            if payload.get("quick"):
                await run_quick(db, settings, test_run, project.base_url)
            else:
                await run_test(
                    db, llm, settings, project, personas, url=project.base_url, goal=test_run.goal,
                    strategy=test_run.prompt_strategy, max_steps=payload.get("max_steps"),
                    test_run=test_run, vision=bool(payload.get("vision")),
                )
        job.status = RunStatus.done
        if llm.models_used:
            test_run.model = ", ".join(llm.models_used)[:100]
    except Exception:
        log.exception("test run %s failed", test_run.id)
        db.rollback()
        finish_test_run(db, db.get(TestRun, test_run.id), RunStatus.failed)
        job.status = RunStatus.failed
    finally:
        await llm.aclose()
        db.commit()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    log.info("worker started")
    while True:
        with _session_factory()() as db:
            requeue_stale_jobs(db, settings.stale_job_seconds)
            job = claim_job(db)
            if job is None:
                await asyncio.sleep(settings.worker_poll_seconds)
                continue
            log.info("running job %s (test run %s)", job.id, job.test_run_id)
            await process_job(db, job, settings)


if __name__ == "__main__":
    asyncio.run(main())
