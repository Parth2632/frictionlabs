import pytest
from pydantic import ValidationError

from app.llm.client import LLMValidationError
from app.personas.generator import GeneratedPersonas, generate_personas
from app.personas.presets import PRESETS
from app.schemas.persona import PersonaSpec, PersonaTraits
from tests.fakes import FakeLLM, _resp, click_unnamed, give_up
from tests.test_agent_graph import run, steps_of


def spec(name, **kw):
    traits = dict(tech_literacy="medium", patience=3, reading_style="skims", background="b")
    traits.update(kw)
    return PersonaSpec(name=name, traits=PersonaTraits(**traits))


def test_four_presets_differ_on_the_behaviour_axes():
    assert len(PRESETS) == 7  # six desktop personas (explorer and keyboard included) + one phone
    assert {p.traits.patience for p in PRESETS.values()} >= {1, 3, 4}
    assert sum(p.traits.accessibility_needs == "screen_reader" for p in PRESETS.values()) == 1


def test_generated_set_must_have_3_to_5_distinct_personas():
    with pytest.raises(ValidationError):
        GeneratedPersonas(personas=[spec("A"), spec("B")])
    with pytest.raises(ValidationError):
        GeneratedPersonas(personas=[spec("A"), spec("A"), spec("C")])
    assert len(GeneratedPersonas(personas=[spec("A"), spec("B"), spec("C")]).personas) == 3


def test_trait_values_are_validated():
    with pytest.raises(ValidationError):
        spec("X", patience=9)
    with pytest.raises(ValidationError):
        spec("X", tech_literacy="expert")


class OneShot:
    def __init__(self, result):
        self.result, self.seen = result, None

    async def complete_structured(self, messages, schema, **kw):
        self.seen = messages
        if isinstance(self.result, Exception):
            raise self.result
        return self.result, [_resp()]


async def test_generator_returns_validated_personas_and_sends_the_audience():
    out = GeneratedPersonas(personas=[spec("A"), spec("B"), spec("C"), spec("D")])
    llm = OneShot(out)
    personas = await generate_personas(llm, "college students, first-time shoppers", count=4)
    assert [p.name for p in personas] == ["A", "B", "C", "D"]
    assert "college students" in llm.seen[1]["content"] and "4" in llm.seen[0]["content"]


async def test_generator_failure_propagates_so_the_caller_can_fall_back():
    with pytest.raises(LLMValidationError):
        await generate_personas(OneShot(LLMValidationError("bad json")), "anyone")


async def test_screen_reader_persona_cannot_use_unnamed_controls_but_others_can(
    db, site_url, agent_settings
):
    # Same scripted action (click the unlabelled password-visibility button), two personas.
    meera = await run(db, FakeLLM([click_unnamed(), give_up()]), agent_settings, site_url,
                      spec=PRESETS["screen_reader_user"])
    priya = await run(db, FakeLLM([click_unnamed(), give_up()]), agent_settings, site_url,
                      spec=PRESETS["first_year_student"])
    blocked = steps_of(db, meera)[0]
    allowed = steps_of(db, priya)[0]
    assert blocked.outcome.startswith("failed:") and "screen-reader" in blocked.outcome
    assert allowed.outcome.startswith("ok:")


def test_persona_prompt_reflects_traits():
    from app.agent import prompts
    meera = prompts.persona_block(PRESETS["screen_reader_user"], "persona_rules")
    ramesh = prompts.persona_block(PRESETS["older_first_time_shopper"], "persona_rules")
    assert "screen reader" in meera and "screen reader" not in ramesh
    assert "Low tech skill" in ramesh and "not your first language" in ramesh


def test_explorer_persona_gets_exploration_rules_and_focused_ones_do_not():
    from app.agent.prompts import persona_block
    from app.personas.presets import PRESETS

    explorer = persona_block(PRESETS["curious_explorer"], "persona_rules")
    focused = persona_block(PRESETS["first_year_student"], "persona_rules")
    assert "side paths" in explorer and "side paths" not in focused
    assert "side paths" not in persona_block(PRESETS["curious_explorer"], "baseline")
