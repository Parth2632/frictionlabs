from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models import EvalResult

router = APIRouter(tags=["meta"])


@router.get("/config")
def config() -> dict:
    s = get_settings()
    return {"benchmark_base_url": s.benchmark_base_url, "max_steps": s.max_steps_per_persona,
            "model": s.groq_model if s.llm_provider == "groq" else s.ollama_model}


@router.get("/eval/results")
def eval_results(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(EvalResult).order_by(EvalResult.suite, EvalResult.model))
    return [{"suite": r.suite.value, "model": r.model, "strategy": r.prompt_strategy,
             "recall": r.recall, "precision": r.precision, "fp_rate": r.fp_rate,
             "completion_rate": r.completion_rate, "avg_steps": r.avg_steps,
             "avg_cost": r.avg_cost} for r in rows]
