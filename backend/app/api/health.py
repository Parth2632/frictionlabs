from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db

router = APIRouter()


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    # Actually touch the DB: a health check that can't see a dead database is useless to
    # docker-compose / the hosting platform.
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as e:
        raise HTTPException(status_code=503, detail="database unavailable") from e

    s = get_settings()
    return {
        "status": "ok",
        "db": "up",
        "llm_provider": s.llm_provider,
        "groq_key_configured": bool(s.groq_api_key.get_secret_value()),
        "gemini_key_configured": bool(s.gemini_api_key.get_secret_value()),
    }
