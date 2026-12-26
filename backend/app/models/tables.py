"""All tables, matching the Phase 0 schema.

Enums are stored as VARCHAR with a CHECK constraint (not native Postgres ENUM types):
adding a value later is a one-line constraint change instead of an ALTER TYPE migration.
"""

from datetime import datetime
from decimal import Decimal
from enum import Enum as PyEnum

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.redact import scrub
from app.db.base import Base
from app.models.enums import EvalSuite, PersonaOutcome, PersonaSource, RunStatus


def str_enum(enum_cls: type[PyEnum], name: str) -> Enum:
    return Enum(enum_cls, name=name, native_enum=False, create_constraint=True, length=20)


def created_at_col() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    base_url: Mapped[str] = mapped_column(String(2000))
    audience_description: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()


class Persona(Base):
    __tablename__ = "personas"

    id: Mapped[int] = mapped_column(primary_key=True)
    # NULL project_id = a preset persona shared by every project.
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    source: Mapped[PersonaSource] = mapped_column(str_enum(PersonaSource, "persona_source"))
    # tech_literacy, patience, device, reading_style, accessibility_needs, language_comfort,
    # background. JSONB (not columns) because Phase 4 will tune the trait set; validated by a
    # Pydantic model at the API boundary instead.
    traits: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_col()


class TestRun(Base):
    __tablename__ = "test_runs"
    __test__ = False  # stop pytest mistaking this class for a test class

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    goal: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(100))
    prompt_strategy: Mapped[str] = mapped_column(String(50), default="persona_rules")
    status: Mapped[RunStatus] = mapped_column(
        str_enum(RunStatus, "test_run_status"), default=RunStatus.queued
    )
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    # Numeric, not Float: money should not accumulate binary rounding error.
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("0"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()


class PersonaRun(Base):
    __tablename__ = "persona_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    test_run_id: Mapped[int] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), index=True
    )
    persona_id: Mapped[int] = mapped_column(ForeignKey("personas.id"))
    # NULL while the persona is still running.
    outcome: Mapped[PersonaOutcome | None] = mapped_column(
        str_enum(PersonaOutcome, "persona_outcome")
    )
    steps_count: Mapped[int] = mapped_column(Integer, default=0)
    tokens: Mapped[int] = mapped_column(Integer, default=0)


class Step(Base):
    __tablename__ = "steps"
    __table_args__ = (
        UniqueConstraint("persona_run_id", "idx", name="uq_steps_persona_run_idx"),
        CheckConstraint("confusion BETWEEN 0 AND 3", name="confusion_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    persona_run_id: Mapped[int] = mapped_column(
        ForeignKey("persona_runs.id", ondelete="CASCADE"), index=True
    )
    idx: Mapped[int] = mapped_column(Integer)
    url: Mapped[str] = mapped_column(String(2000))
    observation_summary: Mapped[str] = mapped_column(Text)
    subgoal: Mapped[str | None] = mapped_column(Text)
    intent: Mapped[str | None] = mapped_column(Text)
    action: Mapped[dict] = mapped_column(JSONB)
    outcome: Mapped[str | None] = mapped_column(Text)
    confusion: Mapped[int] = mapped_column(SmallInteger, default=0)
    confusion_reason: Mapped[str | None] = mapped_column(Text)
    screenshot_path: Mapped[str | None] = mapped_column(String(500))
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    # Machine-readable page facts (alerts, unnamed controls, content hashes): what the friction
    # detectors read. Added in migration 0002.
    signals: Mapped[dict | None] = mapped_column(JSONB)


class FrictionPoint(Base):
    __tablename__ = "friction_points"
    __table_args__ = (CheckConstraint("severity BETWEEN 1 AND 4", name="severity_range"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    test_run_id: Mapped[int] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), index=True
    )
    page_url: Mapped[str] = mapped_column(String(2000))
    element_desc: Mapped[str] = mapped_column(Text)
    # Free text for now; Phase 4 fixes the category taxonomy.
    category: Mapped[str] = mapped_column(String(50))
    severity: Mapped[int] = mapped_column(SmallInteger)
    description: Mapped[str] = mapped_column(Text)
    persona_hits: Mapped[int] = mapped_column(Integer, default=1)
    # Plain int array instead of a join table: evidence is read-only and always loaded together
    # with the friction point. Trade-off: no FK enforcement on these ids.
    evidence_step_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    # "2/2": replays that saw it again, out of those tried. Empty if it was never replayed.
    replay: Mapped[str | None] = mapped_column(String(20), default=None)


class Job(Base):
    """The work queue. A worker claims a row with SELECT ... FOR UPDATE SKIP LOCKED (Phase 6)."""

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    test_run_id: Mapped[int] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), unique=True
    )
    status: Mapped[RunStatus] = mapped_column(
        str_enum(RunStatus, "job_status"), default=RunStatus.queued, index=True
    )
    # locked_at lets us detect a crashed worker: a "running" job locked long ago can be requeued.
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    # {"persona_ids": [...], "max_steps": int | None}
    payload: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_col()


class EvalResult(Base):
    __tablename__ = "eval_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    suite: Mapped[EvalSuite] = mapped_column(str_enum(EvalSuite, "eval_suite"))
    model: Mapped[str] = mapped_column(String(100))
    prompt_strategy: Mapped[str] = mapped_column(String(50))
    # The planted suite fills recall/precision/fp_rate; the real-sites suite fills
    # completion_rate. So all metrics are nullable.
    recall: Mapped[float | None] = mapped_column(Float)
    precision: Mapped[float | None] = mapped_column(Float)
    fp_rate: Mapped[float | None] = mapped_column(Float)
    completion_rate: Mapped[float | None] = mapped_column(Float)
    avg_cost: Mapped[float | None] = mapped_column(Float)
    avg_steps: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = created_at_col()


def _scrub_addresses(mapper, connection, row) -> None:
    """Every way of saving these rows goes through here, so no query string is stored."""
    for column in mapper.columns:
        value = getattr(row, column.key)
        if isinstance(value, str | dict | list):
            clean = scrub(value)
            if clean != value:
                setattr(row, column.key, clean)


for _model in (Step, FrictionPoint, Job):
    event.listen(_model, "before_insert", _scrub_addresses)
    event.listen(_model, "before_update", _scrub_addresses)
