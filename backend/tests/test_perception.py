from app.agent.perception import perceive

PAGE = """
<main>
  <h1>Demo</h1>
  <button id="icon"><svg width="10" height="10"></svg></button>
  <button aria-label="Close notice"><svg width="10" height="10"></svg></button>
  <label for="e">Email address</label><input id="e" type="email">
  <label>Remember me <input type="checkbox"></label>
  <span id="lbl">Quantity</span><input aria-labelledby="lbl" type="text">
  <input id="pw" type="password">
  <details><summary>More options</summary><input type="text" aria-label="Hidden field"></details>
  <div style="display:none"><button>Invisible</button></div>
  <button data-bug-id="secret-bug-123">Planted</button>
</main>
"""


async def test_names_states_and_visibility(page):
    await page.set_content(PAGE)
    obs = await perceive(page)
    text = obs.render()

    assert 'button (unnamed)' in text  # icon-only button has no accessible name
    assert 'button "Close notice"' in text  # aria-label
    assert 'textbox "Email address"' in text  # <label for>
    assert 'checkbox "Remember me"' in text  # wrapping label
    assert 'textbox "Quantity"' in text  # aria-labelledby
    assert 'disclosure "More options" (collapsed)' in text
    assert "Hidden field" not in text  # inside a closed <details>: a person can't see it
    assert "Invisible" not in text  # display:none


async def test_open_details_become_visible(page):
    await page.set_content(PAGE)
    await page.click("summary")
    assert "Hidden field" in (await perceive(page)).render()


async def test_bug_markers_never_reach_the_agent(page):
    await page.set_content(PAGE)
    text = (await perceive(page)).render()
    assert "secret-bug-123" not in text
    assert "data-bug-id" not in text
    assert "data-fl-id" not in text  # our own tagging attribute must not leak either


async def test_password_value_is_hidden(page):
    await page.set_content(PAGE)
    await page.fill("#pw", "hunter2-secret")
    text = (await perceive(page)).render()
    assert "hunter2-secret" not in text
    assert "filled, 14 characters" in text


async def test_ids_are_reassigned_each_time(page):
    await page.set_content(PAGE)
    first = await perceive(page)
    await page.evaluate("document.querySelector('#icon').remove()")
    second = await perceive(page)
    ids = [e.id for e in second.elements]
    assert ids == list(range(1, len(second.elements) + 1))
    assert len(second.elements) == len(first.elements) - 1
    # Exactly the observed elements carry a tag; stale tags were cleared.
    assert await page.locator("[data-fl-id]").count() == len(second.elements)


async def test_every_benchmark_page_fits_the_token_budget(page, site_url):
    pages = ["/signup/", "/signup/profile.html", "/checkout/", "/checkout/shipping.html",
             "/checkout/review.html", "/settings/", "/control/"]
    for path in pages:
        await page.goto(site_url + path)
        rendered = (await perceive(page)).render()
        approx_tokens = len(rendered) / 4  # rough rule of thumb: 4 characters per token
        assert approx_tokens < 3000, f"{path}: ~{approx_tokens:.0f} tokens"


async def test_alerts_are_surfaced(page, site_url):
    await page.goto(site_url + "/control/")
    await page.fill("#email", "nope")
    await page.click("button[type=submit]")
    obs = await perceive(page)
    assert any("name@example.com" in a for a in obs.alerts)


async def test_planted_hidden_field_is_really_hidden_from_the_agent(page, site_url):
    # signup-02 only works as a benchmark bug if the agent cannot see the required checkbox
    # until it opens the collapsed section.
    await page.goto(site_url + "/signup/profile.html")
    before = (await perceive(page)).render()
    assert "data processing" not in before
    await page.click("summary")
    assert 'checkbox "I agree to the data processing terms (required)"' in (
        await perceive(page)
    ).render()
