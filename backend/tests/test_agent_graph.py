"""End-to-end agent tests: real Chromium, real benchmark pages, scripted fake LLM, real database.

They prove the loop's mechanics (plan, perceive, act, log, budgets, loops, bad model output).
Whether a *real* model is smart enough is measured separately by the eval in Phase 5.
"""

from pathlib import Path

from sqlalchemy import select

from app.agent.runner import (
    create_test_run,
    finish_test_run,
    get_or_create_preset,
    get_or_create_project,
    run_persona,
)
from app.llm.client import LLMValidationError
from app.models import PersonaOutcome, PersonaRun, Step, TestRun
from app.personas.presets import PRESETS
from tests.fakes import FakeLLM, click, click_unnamed, done, give_up, scroll, type_into

SPEC = PRESETS["first_year_student"]  # patience 3 -> 15-step budget, 2 replans


async def run(db, llm, settings, site_url, path="/signup/", spec=SPEC, **kw):
    url, goal = site_url + path, "create an account"
    project = get_or_create_project(db, url, goal)
    test_run = create_test_run(db, project, goal, llm)
    persona = get_or_create_preset(db, spec)
    result = await run_persona(db, llm, settings, test_run, persona, url=url, **kw)
    finish_test_run(db, test_run)
    return result


def steps_of(db, result):
    return list(db.scalars(select(Step).where(Step.persona_run_id == result.persona_run_id)
                           .order_by(Step.idx)))


async def test_signup_happy_path_is_logged_end_to_end(db, site_url, agent_settings):
    llm = FakeLLM([
        type_into("Email address", "priya@example.com"),
        type_into("Password", "correct-horse-battery!"),
        click("Create account"),
        type_into("Full name", "Priya Test"),
        click("Additional options"),
        click("I agree to the data processing terms (required)"),
        click("Finish"),
        done("The welcome page is showing"),
    ])
    result = await run(db, llm, agent_settings, site_url)

    assert result.outcome is PersonaOutcome.completed
    assert result.final_url.endswith("/signup/done.html")
    assert "Welcome to Acme Notes" in result.final_text

    steps = steps_of(db, result)
    assert [s.idx for s in steps] == list(range(8))
    assert steps[0].action["type"] == "type"
    assert steps[-1].action["type"] == "done"
    assert "1 unnamed" in steps[0].observation_summary  # the planted unlabelled button, seen
    assert all(s.tokens == 120 for s in steps)  # 100 prompt + 20 completion per fake call
    assert all(s.latency_ms >= 0 and s.url for s in steps)
    # One screenshot per step, taken before acting, and the path is stored.
    assert all(s.screenshot_path and Path(s.screenshot_path).is_file() for s in steps)

    pr = db.get(PersonaRun, result.persona_run_id)
    assert pr.outcome is PersonaOutcome.completed and pr.steps_count == 8
    assert pr.tokens == 8 * 120 + 120  # 8 decisions + 1 plan
    assert db.get(TestRun, result.test_run_id).status.value == "done"


async def test_step_budget_ends_the_run(db, site_url, agent_settings):
    # Alternating scrolls neither repeat 3x nor fail, so only the budget can stop this.
    llm = FakeLLM([scroll("down"), scroll("up")] * 3)
    result = await run(db, llm, agent_settings, site_url, max_steps=5)
    assert result.outcome is PersonaOutcome.budget_exceeded
    assert result.steps == 5  # patience 3 of 5 -> round(5*3/5)=3, floored at 5


async def test_patience_changes_the_step_budget():
    low = PRESETS["first_year_student"].model_copy(deep=True)
    low.traits.patience = 1
    high = low.model_copy(deep=True)
    high.traits.patience = 5
    assert low.step_budget(25) == 5 and high.step_budget(25) == 25
    assert low.max_replans() == 1 and high.max_replans() == 3


async def test_a_loop_triggers_replans_then_gives_up(db, site_url, agent_settings):
    llm = FakeLLM([click_unnamed()])  # clicks the same password-toggle forever
    result = await run(db, llm, agent_settings, site_url)
    assert result.outcome is PersonaOutcome.gave_up
    assert result.reason.startswith("Stuck")
    assert llm.plans == 1 + SPEC.max_replans()  # the initial plan + one per allowed replan
    assert result.steps == 9  # 3 repeats before each of: replan, replan, give up


async def test_invalid_model_output_is_a_failed_step_not_a_crash(db, site_url, agent_settings):
    llm = FakeLLM([LLMValidationError("not json"), give_up("lost")])
    result = await run(db, llm, agent_settings, site_url)
    steps = steps_of(db, result)
    assert steps[0].action == {"type": "invalid"}
    assert steps[0].outcome.startswith("failed:")
    assert result.outcome is PersonaOutcome.gave_up and result.steps == 2


async def test_wrong_element_id_is_reported_back_not_raised(db, site_url, agent_settings):
    from app.schemas.actions import Click
    from tests.fakes import decision

    llm = FakeLLM([decision(Click(type="click", id=999)), give_up()])
    result = await run(db, llm, agent_settings, site_url)
    first = steps_of(db, result)[0]
    assert first.outcome.startswith("failed:") and "999" in first.outcome


async def test_token_budget_ends_the_run(db, site_url, agent_settings):
    agent_settings.max_tokens_per_run = 300  # plan (120) + 2 decisions (240) exceeds it
    llm = FakeLLM([scroll("down"), scroll("up")] * 3)
    result = await run(db, llm, agent_settings, site_url)
    assert result.outcome is PersonaOutcome.budget_exceeded
    assert result.steps == 2


async def test_baseline_strategy_has_no_persona_rules():
    from app.agent import prompts
    assert "How you behave" in prompts.persona_block(SPEC, "persona_rules")
    assert "How you behave" not in prompts.persona_block(SPEC, "baseline")


JOINED = {"index.html": '<title>Join</title><h1>News</h1><a href="/thanks.html">Subscribe</a>',
          "thanks.html": '<title>Done</title><h1>You\'re subscribed</h1><a href="/">Back</a>'}


async def test_a_success_message_is_checked_with_one_question_and_ends_the_visit(
        db, serve_dir, agent_settings):
    llm = FakeLLM([click("Subscribe"), click("Back")])
    llm.finished = True
    result = await run(db, llm, agent_settings, serve_dir(JOINED), path="/")
    steps = steps_of(db, result)
    assert [s.action["type"] for s in steps] == ["click", "done"]
    assert "subscribed" in steps[-1].action["reason"]
    assert len(llm.calls) == 1 and len(llm.goal_checks) == 1


async def test_the_visit_goes_on_when_the_message_is_not_the_end(db, serve_dir, agent_settings):
    llm = FakeLLM([click("Subscribe"), click("Back"), give_up("enough")])
    result = await run(db, llm, agent_settings, serve_dir(JOINED), path="/")
    assert [s.action["type"] for s in steps_of(db, result)] == ["click", "click", "give_up"]
