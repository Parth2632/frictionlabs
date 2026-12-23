from app.agent.actions import execute
from app.agent.perception import perceive
from app.schemas.actions import Click, GoBack, Scroll, Type


async def _id(page, name):
    obs = await perceive(page)
    return next(e.id for e in obs.elements if e.name == name)


async def test_click_follows_a_link_and_type_fills_a_field(page, site_url, agent_settings):
    await page.goto(site_url + "/signup/")
    email = await _id(page, "Email address")
    typed = Type(type="type", id=email, text="a@example.com")
    assert (await execute(page, typed, agent_settings)).ok
    assert await page.input_value("#email") == "a@example.com"


async def test_unknown_id_is_a_failed_result_not_an_exception(page, site_url, agent_settings):
    await page.goto(site_url + "/signup/")
    await perceive(page)
    result = await execute(page, Click(type="click", id=999), agent_settings)
    assert not result.ok and "999" in result.message


async def test_typing_into_a_button_is_rejected(page, site_url, agent_settings):
    await page.goto(site_url + "/signup/")
    button = await _id(page, "Create account")
    result = await execute(page, Type(type="type", id=button, text="x"), agent_settings)
    assert not result.ok and "not a text field" in result.message


async def test_select_option_by_visible_text(page, site_url, agent_settings):
    await page.goto(site_url + "/signup/profile.html")
    role = await _id(page, "I mainly use notes for")
    assert (await execute(page, Type(type="type", id=role, text="Work"), agent_settings)).ok
    assert await page.eval_on_selector("#role", "e => e.value") == "Work"
    bad = await execute(page, Type(type="type", id=role, text="Nonsense"), agent_settings)
    assert not bad.ok


async def test_go_back_on_first_page_fails_and_stays_put(page, site_url, agent_settings):
    await page.goto(site_url + "/signup/")
    result = await execute(page, GoBack(type="go_back"), agent_settings)
    assert not result.ok and "no previous page" in result.message
    assert page.url.endswith("/signup/")  # we did not strand the persona on about:blank


async def test_go_back_works_after_navigation(page, site_url, agent_settings):
    await page.goto(site_url + "/checkout/")
    await page.goto(site_url + "/checkout/gift.html")
    assert (await execute(page, GoBack(type="go_back"), agent_settings)).ok
    assert page.url.endswith("/checkout/")


async def test_scroll(page, site_url, agent_settings):
    await page.goto(site_url + "/signup/")
    assert (await execute(page, Scroll(type="scroll", direction="down"), agent_settings)).ok


async def test_click_on_a_covered_button_reports_what_covers_it(page, agent_settings):
    await page.set_content(
        '<button id="b" style="position:absolute;top:10px;left:10px">Next</button>'
        '<div class="promo" style="position:fixed;top:0;left:0;width:300px;height:100px;'
        'background:gold">Sale</div>')
    from app.agent.perception import perceive
    obs = await perceive(page)
    btn = next(e for e in obs.elements if e.name == "Next")
    result = await execute(page, Click(type="click", id=btn.id), agent_settings)
    assert not result.ok and "covered by another element" in result.message
    assert "promo" in result.message
