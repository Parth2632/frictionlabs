from app.agent.actions import execute
from app.agent.perception import perceive
from app.core.config import Settings
from app.schemas.actions import Type


async def test_scrolling_shows_what_was_further_down(page):
    menu = "".join(f'<a href="#">Menu {i}</a><br>' for i in range(100))
    await page.set_content(f'<nav>{menu}</nav><div style="height:1500px"></div>'
                           '<p>The answer is 42.</p><a href="#">Answer link</a>')
    top = await perceive(page)
    assert "Answer link" not in [e.name for e in top.elements]
    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    bottom = await perceive(page)
    assert bottom.elements[0].name != "Menu 0"
    assert "Answer link" in [e.name for e in bottom.elements]
    assert "The answer is 42." in bottom.text


async def test_enter_submits_a_search_box_with_no_button(page):
    await page.set_content('<form onsubmit="document.title=\'sent\'; return false">'
                           '<input aria-label="Search"></form>')
    await perceive(page)
    result = await execute(page, Type(type="type", id=1, text="ipad", enter=True),
                           Settings(action_delay_seconds=0))
    assert result.ok and await page.title() == "sent"
