"""A keyboard-only persona cannot use a control that the Tab key never reaches."""

from types import SimpleNamespace

from app.agent.graph import _accessibility_block
from app.agent.perception import perceive
from app.analysis.aggregator import MOUSE_ONLY, detect
from app.personas.presets import PRESETS
from app.schemas.actions import Click

PAGE = """
<div role="button">Save</div>
<div role="button" tabindex="0">Cancel</div>
<button>Help</button>
<div role="tablist"><div role="tab" tabindex="-1">Second tab</div></div>
"""


async def test_only_controls_the_tab_key_skips_are_mouse_only(page):
    await page.set_content(PAGE)
    obs = await perceive(page)
    # Tabs are moved between with the arrow keys, so a tab index of -1 is right for them.
    assert [e.name for e in obs.elements if e.mouse_only] == ["Save"]


async def test_the_keyboard_persona_is_stopped_in_code_and_others_are_not(page):
    await page.set_content(PAGE)
    obs = await perceive(page)
    click = Click(type="click", id=1)
    blocked = _accessibility_block(click, obs, PRESETS["keyboard_user"])
    assert blocked and "keyboard" in blocked.message
    assert _accessibility_block(click, obs, PRESETS["first_year_student"]) is None
    assert _accessibility_block(Click(type="click", id=3), obs, PRESETS["keyboard_user"]) is None


def test_being_stopped_becomes_a_finding():
    step = SimpleNamespace(
        id=1, idx=0, url="http://localhost/p", action={"type": "click", "id": 1},
        outcome='failed: You use only the keyboard: the Tab key never reaches [1] (button).',
        signals={"target": {"role": "button", "name": "Save"}})
    [found] = [f for f in detect(0, [step]) if f.category == MOUSE_ONLY]
    assert 'button "Save"' == found.element
