# Importing the tables registers them on Base.metadata, which Alembic reads.
from app.models.enums import EvalSuite, PersonaOutcome, PersonaSource, RunStatus
from app.models.tables import (
    EvalResult,
    FrictionPoint,
    Job,
    Persona,
    PersonaRun,
    Project,
    Step,
    TestRun,
)

__all__ = [
    "EvalResult",
    "EvalSuite",
    "FrictionPoint",
    "Job",
    "Persona",
    "PersonaOutcome",
    "PersonaRun",
    "PersonaSource",
    "Project",
    "RunStatus",
    "Step",
    "TestRun",
]
