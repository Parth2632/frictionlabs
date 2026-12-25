from types import SimpleNamespace

from app.agent.actions import execute
from app.agent.perception import perceive
from app.analysis.aggregator import detect
from app.core.config import Settings
from app.schemas.actions import FillForm

FORM = ('<label>Name <input></label><label>Plan <select><option>Free</option>'
        '<option>Paid</option></select></label><label><input type="checkbox"> Agree</label>')


async def test_one_action_fills_every_field_and_reports_each(page):
    await page.set_content(FORM)
    await perceive(page)
    action = FillForm(type="fill_form", fields=[
        {"id": 1, "text": "Sam"}, {"id": 2, "text": "Paid"}, {"id": 3, "text": "yes"},
        {"id": 9, "text": "nothing there"}])
    result = await execute(page, action, Settings(action_delay_seconds=0))
    assert [f["ok"] for f in result.fields] == [True, True, True, False]
    assert not result.ok and result.message.startswith("Filled 3 of 4 fields.")
    assert await page.input_value("input") == "Sam"
    assert await page.input_value("select") == "Paid"
    assert await page.is_checked("input[type=checkbox]")


def test_text_lost_from_a_filled_form_is_still_detected():
    def step(n, url, action, **signals):
        return SimpleNamespace(id=n, url=url, outcome="ok: x", action=action, signals=signals)

    field = {"role": "textbox", "name": "Email", "state": "empty", "text": "a@b.test", "ok": True}
    fill = {"type": "fill_form", "fields": []}
    steps = [step(1, "http://x.test/a", fill, fields=[field]),
             step(2, "http://x.test/a", {"type": "click"}, target={"role": "link", "name": "Next"}),
             step(3, "http://x.test/b", {"type": "go_back"}),
             step(4, "http://x.test/a", fill, fields=[field])]
    assert "data_loss" in {f.category for f in detect(1, steps)}
