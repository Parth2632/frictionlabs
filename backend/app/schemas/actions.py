"""What the LLM is allowed to answer. Every model reply is validated against `Decision`;
anything else is rejected (and retried once, see LLMClient.complete_structured).

A closed action set is what keeps the agent site-agnostic: the model never writes selectors or
code, it only picks an element id from the current observation.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator


class Click(BaseModel):
    type: Literal["click"]
    id: int


class Type(BaseModel):
    type: Literal["type"]
    id: int
    text: str = Field(max_length=200)
    enter: bool = False  # press Enter afterwards: many search boxes have no button


class FormValue(BaseModel):
    id: int
    text: str = Field(max_length=200)  # "yes" or "no" for a checkbox or radio button


class FillForm(BaseModel):
    """Every field of a form in one reply, so a form costs one step instead of one per field."""

    type: Literal["fill_form"]
    fields: list[FormValue] = Field(min_length=1, max_length=12)


class Scroll(BaseModel):
    type: Literal["scroll"]
    direction: Literal["up", "down"]


class GoBack(BaseModel):
    type: Literal["go_back"]


class Wait(BaseModel):
    type: Literal["wait"]


class Done(BaseModel):
    type: Literal["done"]
    reason: str


class GiveUp(BaseModel):
    type: Literal["give_up"]
    reason: str


# The "type" field tells Pydantic which class to build, so errors say "bad click" not "no
# union member matched".
Action = Annotated[
    Click | Type | FillForm | Scroll | GoBack | Wait | Done | GiveUp, Field(discriminator="type")
]


class VisualIssue(BaseModel):
    """A problem the persona SAW in the screenshot (vision runs only)."""

    kind: Literal["low_contrast", "obscured_element", "fake_affordance", "layout_overflow",
                  "small_target"]
    element: str = Field(max_length=300)
    description: str = Field(max_length=600)


class GoalCheck(BaseModel):
    """The one question asked when the page says something worked."""

    finished: bool


class Decision(BaseModel):
    # Not asked for any more: writing the reply is most of a step's time on a local model.
    subgoal: str = ""
    intent: str  # what the persona is trying to do, in their own words
    action: Action
    confusion: int = Field(default=0, ge=0, le=3)  # 0 clear .. 3 completely lost
    confusion_reason: str = ""

    @field_validator("confusion_reason", "expect", mode="before")
    @classmethod
    def _blank_not_null(cls, value):  # a small model often sends null for "nothing to say"
        return value or ""

    expect: str = ""  # what the persona thinks a click will do, see analysis/compare.py
    visual_issues: list[VisualIssue] = Field(default_factory=list, max_length=3)


class Plan(BaseModel):
    subgoals: list[str] = Field(min_length=1, max_length=6)
