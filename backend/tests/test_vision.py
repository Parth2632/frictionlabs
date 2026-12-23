from sqlalchemy import select

from app.agent.runner import (
    create_test_run,
    finish_test_run,
    get_or_create_preset,
    get_or_create_project,
    run_persona,
)
from app.analysis.aggregator import aggregate
from app.llm.client import _ollama_messages
from app.models import FrictionPoint
from app.personas.presets import PRESETS
from app.schemas.actions import Click, Decision, VisualIssue
from tests.fakes import FakeLLM, _find, give_up


def test_ollama_message_format_keeps_pictures_only_for_the_vision_model():
    msgs = [{"role": "system", "content": "sys"},
            {"role": "user", "content": [{"type": "text", "text": "look"},
                                         {"type": "image_url",
                                          "image_url": {"url": "data:image/png;base64,QUJD"}}]}]
    system = {"role": "system", "content": "sys"}
    assert _ollama_messages(msgs, keep_images=False) == [system, {"role": "user", "content": "look"}]
    assert _ollama_messages(msgs, keep_images=True) == [
        system, {"role": "user", "content": "look", "images": ["QUJD"]}]


async def test_vision_run_sends_the_screenshot_and_records_what_the_persona_saw(
    db, site_url, agent_settings
):
    saw = VisualIssue(kind="obscured_element", element="Next button",
                      description="A yellow promo bar covers the Next button.")

    def look_and_report(obs):
        return Decision(subgoal="s", intent="i", action=Click(type="click", id=_find(
            obs, r"\S+", "Next")), confusion=1, confusion_reason="covered", visual_issues=[saw])

    llm = FakeLLM([look_and_report, give_up("stop")])
    url = site_url + "/visual/"
    project = get_or_create_project(db, url, "book a session")
    run = create_test_run(db, project, "book a session", llm)
    persona = get_or_create_preset(db, PRESETS["first_year_student"])
    result = await run_persona(db, llm, agent_settings, run, persona, url=url, vision=True)
    finish_test_run(db, run)

    messages, kwargs = llm.calls[0]
    parts = messages[-1]["content"]
    assert [p["type"] for p in parts] == ["text", "image_url"]
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert kwargs["model"] == agent_settings.active_vision_model
    assert "screenshot" in messages[0]["content"]

    aggregate(db, run.id)
    points = list(db.scalars(select(FrictionPoint).where(FrictionPoint.test_run_id == run.id)))
    visual = [p for p in points if p.category == "obscured_element"]
    assert len(visual) == 1 and "promo bar" in visual[0].description
    assert result.persona_run_id


async def test_text_only_run_sends_no_image_and_no_vision_prompt(db, site_url, agent_settings):
    llm = FakeLLM([give_up("x")])
    url = site_url + "/visual/"
    project = get_or_create_project(db, url, "book")
    run = create_test_run(db, project, "book", llm)
    persona = get_or_create_preset(db, PRESETS["first_year_student"])
    await run_persona(db, llm, agent_settings, run, persona, url=url)
    messages, kwargs = llm.calls[0]
    assert isinstance(messages[-1]["content"], str) and "model" not in kwargs
    assert "visual_issues" not in messages[0]["content"]
