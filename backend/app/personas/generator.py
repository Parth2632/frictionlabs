"""Audience description -> 3-5 validated personas."""

from pydantic import BaseModel, Field, field_validator

from app.agent import prompts
from app.llm.client import LLMClient
from app.schemas.persona import PersonaSpec


class GeneratedPersonas(BaseModel):
    personas: list[PersonaSpec] = Field(min_length=3, max_length=5)

    @field_validator("personas")
    @classmethod
    def _distinct_names(cls, v: list[PersonaSpec]) -> list[PersonaSpec]:
        if len({p.name for p in v}) != len(v):
            raise ValueError("persona names must be distinct")
        return v


async def generate_personas(llm: LLMClient, audience: str, count: int = 4) -> list[PersonaSpec]:
    """One LLM call (plus the client's single validation retry). Raises LLMValidationError if
    the model cannot produce a valid set, so the caller can fall back to presets."""
    count = max(3, min(5, count))
    messages = [
        {"role": "system", "content": prompts.load("persona_gen_v1", count=str(count))},
        {"role": "user", "content": f"Audience: {audience}"},
    ]
    result, _calls = await llm.complete_structured(
        messages, GeneratedPersonas, temperature=0.7, max_tokens=1500
    )
    return result.personas
