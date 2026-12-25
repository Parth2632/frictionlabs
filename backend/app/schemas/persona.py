from typing import Literal

from pydantic import BaseModel, Field


class PersonaTraits(BaseModel):
    tech_literacy: Literal["low", "medium", "high"]
    patience: int = Field(ge=1, le=5)
    device: Literal["desktop", "mobile"] = "desktop"
    reading_style: Literal["skims", "reads_carefully"]
    accessibility_needs: Literal["none", "screen_reader", "keyboard_only"] = "none"
    language_comfort: Literal["native", "comfortable", "limited"] = "native"
    # "explorer" tries side paths (edit buttons, tabs, odd links, Back), not just the goal
    curiosity: Literal["focused", "explorer"] = "focused"
    background: str


class PersonaSpec(BaseModel):
    name: str
    traits: PersonaTraits

    # Patience changes real behaviour here, in code, not only in the prompt wording.
    def step_budget(self, max_steps: int) -> int:
        """Patience 5 gets the full step budget, patience 1 gets a fifth of it (min 5)."""
        return max(5, round(max_steps * self.traits.patience / 5))

    def max_replans(self) -> int:
        """How many times the persona will re-think its plan when stuck before giving up."""
        return self.traits.patience // 2 + 1
