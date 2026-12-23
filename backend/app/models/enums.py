"""String enums shared by the tables. Member names equal their values, so what SQLAlchemy
stores in the DB (the name) is the same string the API shows (the value)."""

import enum


class PersonaSource(enum.StrEnum):
    preset = "preset"
    generated = "generated"


class RunStatus(enum.StrEnum):
    # Used by both test_runs and jobs: the lifecycle is identical.
    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"


class PersonaOutcome(enum.StrEnum):
    completed = "completed"
    gave_up = "gave_up"
    blocked = "blocked"  # login wall / CAPTCHA: we never bypass these
    budget_exceeded = "budget_exceeded"


class EvalSuite(enum.StrEnum):
    planted = "planted"
    real = "real"
