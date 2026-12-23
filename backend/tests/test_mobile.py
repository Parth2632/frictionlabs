from app.agent import prompts
from app.agent.browser import BrowserSession
from app.agent.perception import perceive
from app.analysis import aggregator as agg
from app.personas.presets import PRESETS
from tests.test_aggregator import step


async def observe(url, device):
    async with BrowserSession(device=device) as b:
        await b.page.goto(url)
        return await perceive(b.page)


async def test_phone_viewport_and_layout_metrics(site_url):
    phone = await observe(site_url + "/mobile/delivery.html", "mobile")
    desktop = await observe(site_url + "/mobile/delivery.html", "desktop")
    assert phone.viewport_w <= 480 and desktop.viewport_w == 1280
    assert phone.h_overflow and not desktop.h_overflow  # the 560px row only breaks a phone
    assert {"change", "remove", "edit"} <= set(phone.small_targets)
    assert desktop.small_targets == []


async def test_navigation_hides_behind_an_unnamed_hamburger_on_phones_only(site_url):
    phone = await observe(site_url + "/mobile/", "mobile")
    desktop = await observe(site_url + "/mobile/", "desktop")
    assert any(e.role == "button" and not e.name for e in phone.elements)
    assert not any(e.name == "Delivery" for e in phone.elements)  # hidden until the menu opens
    assert any(e.name == "Delivery" for e in desktop.elements)
    assert not any(not e.name for e in desktop.elements)


async def test_clean_control_site_has_no_layout_problems_on_a_phone(site_url):
    for path in ("/control/", "/control/thanks.html"):
        obs = await observe(site_url + path, "mobile")
        assert not obs.h_overflow and obs.small_targets == [], path


def test_layout_findings_only_apply_to_phone_sized_screens():
    bad = dict(h_overflow=True, small_targets=["a", "b", "c"])
    phone = agg.detect(1, [step(0, viewport_w=412, **bad)])
    desktop = agg.detect(1, [step(0, viewport_w=1280, **bad)])
    assert sorted(f.category for f in phone) == ["layout_overflow", "small_target"]
    assert desktop == []
    one_small = agg.detect(1, [step(0, viewport_w=412, h_overflow=False, small_targets=["x"])])
    assert one_small == []  # a single small link is noise


def test_mobile_persona_gets_phone_rules():
    block = prompts.persona_block(PRESETS["mobile_commuter"], "persona_rules")
    assert "phone" in block and "sideways" in block
    assert PRESETS["mobile_commuter"].traits.device == "mobile"
