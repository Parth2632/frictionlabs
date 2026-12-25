"""Three things that made testers miss that they were done, or waste their steps."""

from types import SimpleNamespace

from app.agent.actions import execute
from app.agent.graph import confirmation
from app.agent.perception import perceive
from app.schemas.actions import Click, Decision


def test_a_reply_without_a_confusion_score_is_still_usable():
    reply = {"intent": "save", "action": {"type": "click", "id": 1}, "confusion_reason": None}
    assert Decision.model_validate(reply).confusion == 0
    assert Decision.model_validate(reply).confusion_reason == ""


async def test_clicking_a_dropdown_says_how_to_choose(page, agent_settings):
    await page.set_content('<select aria-label="Use"><option>Study</option><option>Work</option></select>')
    await perceive(page)
    result = await execute(page, Click(type="click", id=1), agent_settings)
    assert result.ok and 'type' in result.message and "Study | Work" in result.message


def test_a_new_confirmation_is_pointed_out_and_old_text_is_not():
    def obs(text, alerts=()):
        return SimpleNamespace(text=text, alerts=list(alerts), headings=[])

    before = obs("Subscribe\nThanks for reading our blog")
    after = obs("Thanks for reading our blog\nYou're subscribed")
    assert confirmation(before, after) == "You're subscribed"
    assert confirmation(before, obs("Subscribe", ["Your changes have been saved."]))
    assert confirmation(before, before) is None
    assert confirmation(None, after) is None
    assert confirmation(before, obs("Enter your email address")) is None
