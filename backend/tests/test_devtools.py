from types import SimpleNamespace

from app.agent.devtools import FAILED_REQUEST, SCRIPT_ERROR, ErrorLog
from app.analysis.aggregator import CODE_ERROR, FAILED_REQ, detect

SITE = "http://shop.example.test/"


async def test_script_errors_and_failed_requests_of_the_site_are_recorded(page):
    async def serve(route):
        url = route.request.url
        if url == SITE:
            await route.fulfill(content_type="text/html", body=(
                '<button onclick="fetch(\'/api/save?token=secret\'); missing()">Save</button>'
                '<script src="http://ads.other.test/a.js"></script>'))
        elif "other.test" in url:
            await route.fulfill(content_type="text/javascript", body="throw new Error('ad broke')")
        else:
            await route.fulfill(status=500, body="")

    log = ErrorLog(page)
    await page.route("**/*", serve)
    await page.goto(SITE)
    assert log.drain() == []  # the advert's error is not the site's
    async with page.expect_response("**/api/save*"):
        await page.click("button")
    await page.wait_for_timeout(200)
    errors = {e["kind"]: e["text"] for e in log.drain()}
    assert "missing is not defined" in errors[SCRIPT_ERROR]
    assert errors[FAILED_REQUEST] == "GET /api/save answered 500"


def test_errors_become_findings_that_name_the_control():
    step = SimpleNamespace(
        id=1, url=SITE, outcome="ok: clicked", action={"type": "click"},
        signals={"target": {"role": "button", "name": "Save"},
                 "errors": [{"kind": SCRIPT_ERROR, "text": "TypeError: x"},
                            {"kind": FAILED_REQUEST, "text": "GET /a answered 500"}]})
    found = {f.category: f.description for f in detect(1, [step])}
    assert found[CODE_ERROR] == 'The page raised an error: TypeError: x (seen around using button "Save").'
    assert FAILED_REQ in found
