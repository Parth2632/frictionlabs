"""Projects (a site + its target audience) and the personas that test them."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.runner import get_or_create_preset, save_generated
from app.core.config import get_settings
from app.core.urlcheck import check_target_url
from app.db.session import get_db
from app.llm.client import LLMClient, LLMError
from app.models import Persona, Project
from app.personas.generator import generate_personas
from app.personas.presets import PRESETS
from app.schemas.persona import PersonaTraits

router = APIRouter(tags=["projects"])


class ProjectIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    base_url: str = Field(max_length=2000)
    audience_description: str = Field(min_length=3, max_length=2000)
    name: str | None = Field(default=None, max_length=200)


class ProjectOut(BaseModel):
    id: int
    name: str
    base_url: str
    audience_description: str


class PersonaOut(BaseModel):
    id: int
    name: str
    source: str
    project_id: int | None
    traits: dict


class PersonaIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    traits: PersonaTraits


class GenerateIn(BaseModel):
    count: int = Field(default=4, ge=3, le=5)


def _persona_out(p: Persona) -> PersonaOut:
    return PersonaOut(id=p.id, name=p.name, source=p.source.value, project_id=p.project_id,
                      traits=p.traits)


def _project(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "project not found")
    return project


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectIn, db: Session = Depends(get_db)) -> Project:
    if any(c.isspace() for c in body.base_url):
        raise HTTPException(422, "A web address cannot contain spaces.")
    error = check_target_url(body.base_url, get_settings().allow_private_targets)
    if error:
        raise HTTPException(422, error)
    from urllib.parse import urlsplit

    project = Project(name=body.name or urlsplit(body.base_url).netloc, base_url=body.base_url,
                      audience_description=body.audience_description)
    db.add(project)
    db.commit()
    return project


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db)) -> list[Project]:
    return list(db.scalars(select(Project).order_by(Project.id.desc()).limit(50)))


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, db: Session = Depends(get_db)) -> Project:
    return _project(db, project_id)


@router.get("/personas/presets", response_model=list[PersonaOut])
def list_presets(db: Session = Depends(get_db)) -> list[PersonaOut]:
    rows = [get_or_create_preset(db, spec) for spec in PRESETS.values()]
    db.commit()
    return [_persona_out(p) for p in rows]


@router.get("/projects/{project_id}/personas", response_model=list[PersonaOut])
def list_personas(project_id: int, db: Session = Depends(get_db)) -> list[PersonaOut]:
    """The project's own personas plus the shared presets."""
    _project(db, project_id)
    for spec in PRESETS.values():
        get_or_create_preset(db, spec)
    db.commit()
    rows = db.scalars(select(Persona).where(
        (Persona.project_id == project_id) | Persona.project_id.is_(None)).order_by(Persona.id))
    return [_persona_out(p) for p in rows]


@router.post("/projects/{project_id}/personas/generate", response_model=list[PersonaOut])
async def generate(project_id: int, body: GenerateIn | None = None,
                   db: Session = Depends(get_db)) -> list[PersonaOut]:
    project = _project(db, project_id)
    llm = LLMClient(get_settings())
    try:
        specs = await generate_personas(llm, project.audience_description,
                                        (body or GenerateIn()).count)
    except LLMError as e:
        raise HTTPException(503, f"The language model is unavailable: {e}") from e
    finally:
        await llm.aclose()
    rows = save_generated(db, project, specs)
    db.commit()
    return [_persona_out(p) for p in rows]


@router.put("/personas/{persona_id}", response_model=PersonaOut)
def edit_persona(persona_id: int, body: PersonaIn, db: Session = Depends(get_db)) -> PersonaOut:
    persona = db.get(Persona, persona_id)
    if persona is None:
        raise HTTPException(404, "persona not found")
    if persona.project_id is None:
        raise HTTPException(409, "Preset personas are shared and cannot be edited.")
    persona.name = body.name
    persona.traits = body.traits.model_dump()
    db.commit()
    return _persona_out(persona)
