from app.agent.blockers import detect_blocker
from app.agent.browser import BrowserSession
from app.agent.netguard import guard_context
from app.agent.perception import perceive


async def test_card_form_stops_the_run(page):
    for field in ('<label>Card number<input></label>', '<input autocomplete="cc-number">',
                  '<input placeholder="CVV">'):
        await page.set_content(f"<main><h1>Payment</h1>{field}<button>Pay</button></main>")
        blocker = detect_blocker(await perceive(page), "buy a laptop")
        assert blocker and blocker.kind == "payment_form", field


async def test_gift_card_and_hidden_card_fields_do_not_stop_the_run(page):
    await page.set_content('<main><label>Gift card number<input></label>'
                           '<input autocomplete="cc-number" style="display:none"></main>')
    assert detect_blocker(await perceive(page), "buy a laptop") is None


def _no_secret(url: str) -> str | None:
    return "private" if "/secret" in url else None


# The test server redirects a folder asked for without its slash ("/a" -> "/a/"), which gives a
# real HTTP redirect to check.
async def test_guard_checks_redirect_targets(serve_dir, tmp_path):
    for name in ("open", "secret"):
        (tmp_path / name).mkdir()
    base = serve_dir({"index.html": "<h1>Home</h1>", "open/index.html": "<h1>Open</h1>",
                      "secret/index.html": "<h1>Secret</h1>"})
    async with BrowserSession() as browser:
        await guard_context(browser.page.context, _no_secret)
        page = browser.page

        await page.goto(base + "/open")
        await page.wait_for_url(base + "/open/")
        assert await page.inner_text("h1") == "Open"

        await page.goto(base + "/index.html")
        # Both a plain request and a redirecting one from page script must be refused.
        for path in ("/secret/", "/secret"):
            got = await page.evaluate(
                "p => fetch(p).then(r => r.text()).catch(() => 'refused')", path)
            assert got == "refused", path


async def test_private_addresses_are_refused_when_not_allowed(serve_dir):
    base = serve_dir({"index.html": "<h1>Home</h1>"})
    async with BrowserSession(allow_private=False) as browser:
        try:
            await browser.page.goto(base + "/index.html")
        except Exception as e:  # noqa: BLE001
            assert "BLOCKED_BY_CLIENT" in str(e)
        else:
            raise AssertionError("a loopback address was opened")
